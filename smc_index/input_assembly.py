"""Assemble observed public statistics from verified preparation/acquisition records.

This helper never creates patents/grants, supplies permissions, or substitutes
synthetic observations for missing inputs. All destinations remain private.
"""
from datetime import datetime, timezone
import json
from pathlib import Path
import shutil
from urllib.parse import urlparse

import pandas as pd

from .source_io import private_destination, sha256, write_json
from .validation import (contracts, validate_table, check_manifest_identity,
                         check_declaration, check_table_identity, RESOURCES)
from .nomis_aps import read_aps_snapshot
from .nisra_lfs import read_nisra_snapshot


PUBLIC_STATISTICS = ['business', 'business_2017', 'productivity', 'earnings',
                     'population', 'migration', 'housing', 'nomis', 'nisra']
LOOKUPS = ['geography', 'memberships']


def _json(path):
    return json.loads(Path(path).read_text(encoding='utf-8'))


def _check_hash(path, expected, label):
    if not expected or not Path(path).is_file() or sha256(path) != expected:
        raise ValueError(f'{label}: missing evidence or checksum mismatch; preserve the original acquisition/preparation tree')


def _prepared_source(directory, key, spec):
    record_path = directory/f'{key}_preparation.json'
    record = _json(record_path)
    if record.get('source') != key or record.get('input_path') != spec['path']:
        raise ValueError(f'{key}: preparation record has the wrong source/path')
    if record.get('data_kind') != 'observed' or not record.get('validation', {}).get('valid_schema'):
        raise ValueError(f'{key}: require a validated observed preparation; strict unresolved denominators cannot be assembled')
    path = directory/spec['path']
    _check_hash(path, record.get('sha256'), key)
    provenance = record.get('provenance', {})
    if provenance.get('benchmark_observations_used') is not False:
        raise ValueError(f'{key}: missing independent official-source preparation evidence')
    sources = provenance.get('official_sources', {})
    if not sources:
        raise ValueError(f'{key}: no actual official source provenance')
    catalogue = {s['id']: s for s in _json(RESOURCES/'source_catalogue.json')['sources']}
    for source, evidence in sources.items():
        expected = catalogue.get(source, {})
        urls = [expected.get('url')] + expected.get('verified_historical_urls', [])
        separate = (provenance.get('data_vintage_id') and evidence.get('data_vintage_id') == provenance['data_vintage_id']
                    and evidence.get('historical_sha256') == expected.get('expected_sha256'))
        if (not expected.get('expected_sha256') or (evidence.get('sha256') != expected.get('expected_sha256') and not separate) or evidence.get('url') not in urls
                or not evidence.get('retrieved_at_utc') or not evidence.get('vintage')):
            raise ValueError(f'{key}: source provenance differs from the reviewed historical catalogue: {source}')
    return path, record, '; '.join(dict.fromkeys(s['vintage'] for s in sources.values()))


def _labour_source(directory, key):
    record = _json(directory/'acquisition.json')
    if record.get('source') != key or record.get('data_kind') != 'observed' or not record.get('extracted_at'):
        raise ValueError(f'{key}: require an actual observed acquisition record, not the synthetic manifest')
    name = 'nomis_aps_gb_2017_2023.csv' if key == 'nomis' else 'nisra_lfs_ni_2017_2023.csv'
    path = directory/name
    _check_hash(path, record.get('snapshot_sha256'), key)
    raw = Path(record.get('raw_directory', directory/'raw'))
    if not raw.is_absolute():
        raw = directory/raw
    if key == 'nomis':
        evidence = record.get('responses', [])
        if not evidence:
            raise ValueError('nomis: missing preserved API responses')
        for response in evidence:
            name = response['path']
            if Path(name).name != name or urlparse(response['url']).hostname != 'www.nomisweb.co.uk':
                raise ValueError('nomis: response path/URL is not the recorded official acquisition')
            _check_hash(raw/name, response.get('sha256'), 'nomis response')
        read_aps_snapshot(path)
        vintage = f'Nomis NM_17_5, retrieved {record["extracted_at"]}'
    else:
        files = record.get('metadata', {}).get('source_files', {})
        if not files:
            raise ValueError('nisra: missing preserved workbook provenance')
        for name, evidence in files.items():
            if Path(name).name != name or urlparse(evidence['url']).hostname != 'www.nisra.gov.uk':
                raise ValueError('nisra: workbook path/URL is not the recorded official acquisition')
            _check_hash(raw/name, evidence.get('sha256'), 'nisra workbook')
        read_nisra_snapshot(path)
        vintage = f'NISRA LFS, extracted {record["metadata"]["extraction_date"]}; named publication dates retained'
    return path, record, vintage


def assemble_public(prepared, nomis, nisra, destination, data_release_id, include_lookup_candidates=False):
    """Preflight all evidence, then copy nine tables and write actual provenance."""
    if not data_release_id.strip() or data_release_id.lower().startswith('synthetic'):
        raise ValueError('Observed assembly requires its own non-synthetic data-release ID')
    directories = [Path(p).resolve() for p in [prepared, nomis, nisra]]
    destination = private_destination(destination)
    if destination.exists():
        raise FileExistsError('Assembly destination exists; choose a new input root')
    if any(p in destination.parents or destination in p.parents for p in directories):
        raise ValueError('Input evidence and assembled destination must be separate trees')
    selected = PUBLIC_STATISTICS + (LOOKUPS if include_lookup_candidates else [])
    specs = contracts()
    manifest = {'schema_version': 1, 'data_release_id': data_release_id, 'synthetic': False,
                'data_kind': 'observed', 'scope': 'public_source_candidate',
                'created_at_utc': datetime.now(timezone.utc).isoformat(),
                'redistribution': 'Not assessed or granted by assembly; source and institutional approval remain required',
                'sources': {}}
    evidence = {}
    for key in selected:
        item = (_labour_source(directories[1 if key == 'nomis' else 2], key) if key in ['nomis','nisra']
                else _prepared_source(directories[0], key, specs[key]))
        path, record, vintage = item
        validate_table(path, key)
        check_table_identity(key, pd.read_csv(path), False)
        spec = specs[key]
        declaration = {f: spec[f] for f in ['counting_unit', 'year_basis', 'geography']}
        declaration.update(data_kind='observed', source_vintage=vintage,
            coverage='complete_for_declared_domain',
            coverage_note='Assessed contracted preparation domain; nullable gaps and unreconstructed historical boundaries remain in source evidence. Not a claim of complete original-source reconstruction.',
            column_units={c: d['unit'] for c,d in spec['columns'].items() if 'unit' in d},
            preparation_evidence=f'provenance/{key}.json; actual preparation/acquisition, not synthetic declarations',
            provenance_file=f'provenance/{key}.json', table_sha256=sha256(path),
            redistribution='Unconfirmed; no permissions inferred')
        manifest['sources'][key] = declaration
        evidence[key] = (path, record)
    destination.mkdir(parents=True)
    for key, (path, record) in evidence.items():
        target = destination/specs[key]['path']
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, target)
        evidence_path = destination/manifest['sources'][key]['provenance_file']
        evidence_path.parent.mkdir(parents=True, exist_ok=True)
        write_json(evidence_path, record)
        manifest['sources'][key]['provenance_sha256'] = sha256(evidence_path)
    write_json(destination/'input_manifest.json', manifest)
    result = validate_public_assembly(destination)
    write_json(destination/'assembly_validation.json', result)
    return result


def validate_public_assembly(directory):
    """Validate the nine real tables/evidence without inventing missing inputs."""
    directory = Path(directory).resolve()
    manifest = _json(directory/'input_manifest.json')
    synthetic = check_manifest_identity(directory, manifest)
    if synthetic:
        raise ValueError('Public assembly requires observed real-data provenance, not synthetic inputs')
    specs = contracts()
    selected = PUBLIC_STATISTICS + [key for key in LOOKUPS if key in manifest.get('sources', {})]
    tables = {}
    for key in selected:
        declaration = manifest.get('sources', {}).get(key, {})
        if not declaration.get('table_sha256') or not declaration.get('provenance_sha256'):
            raise ValueError(f'{key}: assembled real-data manifest requires table and provenance fingerprints')
        check_declaration(directory, key, specs[key], declaration, False)
        frame = pd.read_csv(directory/specs[key]['path'])
        check_table_identity(key, frame, False)
        tables[key] = validate_table(directory/specs[key]['path'], key)['rows']
    missing = sorted(set(specs)-set(manifest['sources']))
    return {'valid_public_assembly': True, 'data_release_id': manifest['data_release_id'],
            'synthetic': False, 'data_kind': 'observed', 'tables': tables,
            'missing_required_sources': missing, 'index_ready': False,
            'verification': 'Public table schemas, declared semantics, hashes and evidence only. Full validate is required after authorised remaining inputs and source declarations are supplied.',
            'redistribution': manifest.get('redistribution', 'Not assessed by validation; source-data terms apply')}
