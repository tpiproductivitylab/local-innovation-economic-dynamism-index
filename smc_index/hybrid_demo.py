"""Public inputs plus fabricated patents/grants; never an empirical Index release."""
import argparse
import csv
import hashlib
import io
import json
from pathlib import Path
import shutil

from .validation import HYBRID_KIND, HYBRID_NOTICE, contracts, validate_inputs


def fabricated_counts(codes, key, spec):
    """Version 1: SHA-256 of a fixed label, source, LAD and year; no activity data."""
    stream = io.StringIO(newline='')
    writer = csv.writer(stream, lineterminator='\n')
    writer.writerow(spec['columns'])
    for code in sorted(codes):
        for year in spec['required_years']:
            digest = hashlib.sha256(f'SMC-fabricated-counts-v1:{key}:{code}:{year}'.encode()).digest()
            value = 0 if digest[0] % 7 == 0 else int.from_bytes(digest[1:5], 'big') % 20000 / 100
            writer.writerow([code, year, f'{value:.2f}'])
    return stream.getvalue().encode('utf-8')


def prepare_inputs(public, examples, destination):
    """Copy verified public evidence and the two reproducibly fabricated tables."""
    from .input_assembly import validate_public_assembly

    public, examples, destination = (Path(p).resolve() for p in (public, examples, destination))
    if destination.exists():
        raise FileExistsError('Demonstration inputs exist; choose a fresh output directory')
    validate_public_assembly(public)
    specs = contracts()
    manifest = json.loads((public / 'input_manifest.json').read_text(encoding='utf-8'))
    expected = set(specs) - {'patents', 'grants'}
    if set(manifest['sources']) != expected:
        raise ValueError('Hybrid demonstration requires exactly the eleven public tables')
    with (public / specs['geography']['path']).open(encoding='utf-8', newline='') as stream:
        codes = {row['lad_code'] for row in csv.DictReader(stream)}
    if len(codes) != 361:
        raise ValueError('Hybrid demonstration requires the 361-LAD public geography')
    tables = {}
    for key in ('patents', 'grants'):
        data = (examples / f'{key}.synthetic.csv').read_bytes()
        if data != fabricated_counts(codes, key, specs[key]):
            raise ValueError(f'{key}: example differs from the independent fabricated-count generator')
        tables[key] = data
    destination.mkdir(parents=True)
    for key in expected:
        spec, declaration = specs[key], manifest['sources'][key]
        for relative in (spec['path'], declaration['provenance_file']):
            target = destination / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(public / relative, target)
    manifest.update(data_release_id='hybrid-demo-public-20261122-v1', synthetic=True,
                    data_kind=HYBRID_KIND, scope='demonstration_only', result_status=HYBRID_NOTICE,
                    observed_input_release_id=manifest['data_release_id'])
    for key, data in tables.items():
        spec = specs[key]
        target = destination / spec['path']
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        evidence = {
            'source': key, 'data_kind': 'synthetic', 'input_path': spec['path'],
            'sha256': hashlib.sha256(data).hexdigest(),
            'generator': 'smc_index.hybrid_demo.fabricated_counts, SMC-fabricated-counts-v1',
            'preparation': 'Only public LAD codes, required years and fixed SHA-256 arithmetic; no observed patent or grant values read.',
            'representativeness': 'None; arbitrary fabricated counts for software demonstration only.',
            'result_status': HYBRID_NOTICE,
        }
        relative = f'provenance/{key}.synthetic.json'
        evidence_bytes = (json.dumps(evidence, indent=2, ensure_ascii=False) + '\n').encode('utf-8')
        (destination / relative).write_bytes(evidence_bytes)
        declaration = {field: spec[field] for field in ('counting_unit', 'year_basis', 'geography')}
        declaration.update(
            data_kind='synthetic', source_vintage='SYNTHETIC-fabricated-counts-v1',
            coverage='complete_for_declared_domain',
            column_units={name: rule['unit'] for name, rule in spec['columns'].items() if 'unit' in rule},
            preparation_evidence=evidence['preparation'], table_sha256=evidence['sha256'],
            provenance_file=relative, provenance_sha256=hashlib.sha256(evidence_bytes).hexdigest())
        manifest['sources'][key] = declaration
    (destination / 'input_manifest.json').write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
    (destination / 'HYBRID_DEMONSTRATION.txt').write_text(HYBRID_NOTICE + '\n', encoding='utf-8')
    return validate_inputs(destination)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output-dir', type=Path, required=True, help='Fresh working directory for inputs and HYBRID_DEMONSTRATION_RESULTS')
    args = parser.parse_args(argv)
    from .cli import build
    from .validation import DEFAULT_CONFIG

    root = Path(__file__).resolve().parents[1]
    public = root / 'data/public_inputs/official-20261122'
    examples = root / 'examples/hybrid_demo'
    output = args.output_dir.resolve()
    if output == root or root in output.parents and output.relative_to(root).parts[0] not in {'runs', 'staging'}:
        parser.error('Use runs/, staging/ or an external working directory for demonstration outputs')
    if output in public.parents or output in examples.parents:
        parser.error('Demonstration output must be separate from bundled inputs and examples')
    output.mkdir(parents=True, exist_ok=False)
    (output / 'HYBRID_DEMONSTRATION.txt').write_text(HYBRID_NOTICE + '\n', encoding='utf-8')
    validation = prepare_inputs(public, examples, output / 'inputs')
    print(json.dumps(validation, indent=2))
    build(output / 'inputs', output / 'HYBRID_DEMONSTRATION_RESULTS', DEFAULT_CONFIG, 'hybrid-demo-2023-fit-v1')
    print(HYBRID_NOTICE)


if __name__ == '__main__':
    main()
