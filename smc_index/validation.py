"""Validate declared input semantics separately from reproducibility fingerprints."""
import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd

from .nomis_aps import read_aps_snapshot, read_gb_lad_codes
from .nisra_lfs import read_nisra_snapshot
from .input_paths import resolve_input_path

RESOURCES = Path(__file__).with_name('resources')
DEFAULT_CONFIG = RESOURCES / 'indicator_config.csv'
HYBRID_KIND = 'hybrid_demonstration'
HYBRID_NOTICE = 'HYBRID DEMONSTRATION — NOT OFFICIAL SMC INDEX RESULTS'


def contracts():
    return json.loads((RESOURCES / 'input_contracts.json').read_text(encoding='utf-8'))['tables']


def canonical_hash(path):
    """Hash UTF-8 content after only CRLF-to-LF conversion, without reserialising."""
    data = Path(path).read_bytes()
    data.decode('utf-8')
    return hashlib.sha256(data.replace(b'\r\n', b'\n')).hexdigest()


def read_release(path=None):
    path = Path(path) if path else RESOURCES / 'releases/accepted-2020-2023.json'
    release = json.loads(path.read_text(encoding='utf-8'))
    if release.get('schema_version') != 1 or release.get('reference_year') != 2023:
        raise ValueError('Release manifest must use supported schema 1 and reference year 2023')
    if not release.get('data_release_id') or not release.get('fit_id'):
        raise ValueError('Release manifest requires separate data_release_id and fit_id')
    return release


def verify_files(root, expected):
    for relative, digest in expected.items():
        path = resolve_input_path(root, relative)
        if not path.is_file():
            raise FileNotFoundError(f'Release evidence is missing: {relative}; supply the authorised artifact')
        if canonical_hash(path) != digest:
            raise ValueError(f'Release fingerprint mismatch: {relative}; matching columns do not establish reproduction')


def _require(condition, message):
    if not condition:
        raise ValueError(message)


def check_manifest_identity(root, declarations):
    """Reject detectable demonstration/observation mismatches, not prove authenticity."""
    _require(declarations.get('schema_version') == 1, 'Input manifest schema_version must be 1')
    _require(bool(declarations.get('data_release_id')), 'Input manifest needs a non-empty data_release_id')
    flag = declarations.get('synthetic')
    _require(type(flag) is bool, 'Input manifest synthetic must be an explicit boolean')
    kind = declarations.get('data_kind', 'synthetic' if flag else 'observed')
    hybrid = kind == HYBRID_KIND
    if hybrid:
        _require(flag is True, 'Hybrid demonstration must declare synthetic: true (contains fabricated inputs)')
        _require(str(declarations['data_release_id']).startswith('hybrid-demo-'),
                 'Hybrid demonstration needs a hybrid-demo- data-release ID')
        sources = declarations.get('sources', {})
        _require(set(sources) == set(contracts()), 'Hybrid demonstration requires all 13 source declarations')
        _require({key for key, item in sources.items() if item.get('data_kind') == 'synthetic'} == {'patents', 'grants'},
                 'Hybrid demonstration requires exactly patents and grants to be synthetic')
        _require(all(item.get('data_kind') == ('synthetic' if key in {'patents', 'grants'} else 'observed')
                     for key, item in sources.items()), 'Hybrid source data_kind must be explicit for every table')
    else:
        _require(kind == ('synthetic' if flag else 'observed'), 'Inconsistent synthetic/real data_kind declaration')
    _require(flag or not str(declarations['data_release_id']).lower().startswith('synthetic'),
             'Real inputs must not retain a synthetic data-release ID')
    _require(flag or not (Path(root) / 'SYNTHETIC.txt').exists(),
             'Real manifest conflicts with the SYNTHETIC marker')
    _require(hybrid or not (Path(root) / 'HYBRID_DEMONSTRATION.txt').exists(),
             'Manifest conflicts with the HYBRID DEMONSTRATION marker')
    for key, declaration in declarations.get('sources', {}).items():
        declared = declaration.get('data_kind')
        vintage_synthetic = str(declaration.get('source_vintage', '')).upper().startswith('SYNTHETIC')
        source_synthetic = declared == 'synthetic' if hybrid else flag
        if source_synthetic:
            _require(declared != 'observed' and vintage_synthetic,
                     f'{key}: synthetic manifest conflicts with real source provenance')
        else:
            _require(declared != 'synthetic' and not vintage_synthetic,
                     f'{key}: real manifest conflicts with synthetic source provenance')
    return flag


def check_declaration(root, key, spec, declaration, synthetic):
    for field in ['counting_unit', 'year_basis', 'geography']:
        _require(declaration.get(field) == spec[field], f'{key}: declared {field} must be {spec[field]!r}, not {declaration.get(field)!r}')
    units = {c: d['unit'] for c, d in spec['columns'].items() if 'unit' in d}
    _require(declaration.get('column_units') == units, f'{key}: column_units differ from the contract; do not supply percentages as fractions, spend as counts or real values as nominal values')
    _require(declaration.get('coverage') == 'complete_for_declared_domain', f'{key}: source coverage must be assessed explicitly; unknown coverage must not become zero')
    _require(bool(declaration.get('source_vintage')) and bool(declaration.get('preparation_evidence')), f'{key}: record source_vintage and preparation_evidence, stating unresolved upstream details honestly')
    if declaration.get('table_sha256'):
        _require(hashlib.sha256(resolve_input_path(root, spec['path']).read_bytes()).hexdigest() == declaration['table_sha256'],
                 f'{key}: table checksum differs from its real-data provenance manifest')
    if declaration.get('provenance_file'):
        relative = Path(declaration['provenance_file'])
        _require(not relative.is_absolute() and '..' not in relative.parts, f'{key}: provenance_file must stay within input root')
        evidence = Path(root)/relative
        _require(evidence.is_file() and hashlib.sha256(evidence.read_bytes()).hexdigest() == declaration.get('provenance_sha256'),
                 f'{key}: provenance record missing or checksum differs')
        record = json.loads(evidence.read_text(encoding='utf-8'))
        _require(record.get('data_kind') != ('observed' if synthetic else 'synthetic'),
                 f'{key}: synthetic/real provenance record mismatch')


def check_table_identity(key, frame, synthetic):
    """Use explicit source markers; numerical values alone cannot establish origin."""
    if synthetic and key == 'geography':
        gb = frame.loc[~frame.lad_code.str.startswith('N')]
        _require(gb.itl_code.str.startswith('ZZ').all() or gb.lad_name.str.startswith('Synthetic').all(),
                 'Synthetic manifest paired with real geography; label sources truthfully rather than reusing the demo manifest')
    if not synthetic:
        for column in ['geography_type', 'urn', 'source', 'source_url', 'lad_name', 'itl_name']:
            if column in frame:
                text = frame[column].fillna('').astype(str)
                _require(not text.str.match(r'(?i)^synthetic|^https://example\.invalid/').any(),
                         f'{key}: observed declaration conflicts with synthetic source markers in {column}')


def _read_contract_table(path, key, spec):
    strings = {c: str for c, d in spec['columns'].items() if d['type'] == 'string'}
    frame = pd.read_csv(path, encoding='utf-8', dtype=strings)
    missing = set(spec['columns']) - set(frame)
    _require(not missing, f'{key}: missing columns {sorted(missing)} in {spec["path"]}')
    _require(not frame.empty, f'{key}: input table is empty')
    _require(not frame.duplicated(spec['unique_key']).any(), f'{key}: duplicate keys {spec["unique_key"]}; resolve upstream, do not aggregate duplicates silently')
    for column, rule in spec['columns'].items():
        values = frame[column]
        if not rule['nullable']:
            _require(values.notna().all(), f'{key}.{column}: blank values are not permitted')
        if rule['type'] in ['number', 'integer']:
            try:
                numeric = pd.to_numeric(values, errors='raise')
            except (ValueError, TypeError) as exc:
                raise ValueError(f'{key}.{column}: expected numeric values; retain suppression in the specified status columns') from exc
            _require(np.isfinite(numeric.dropna()).all(), f'{key}.{column}: infinity is not valid')
            if rule['type'] == 'integer':
                _require(numeric.dropna().mod(1).eq(0).all(), f'{key}.{column}: expected integer years')
            frame[column] = numeric
        elif rule['type'] == 'date':
            dates = pd.to_datetime(values, errors='coerce')
            _require(dates.notna().all() and dates.dt.strftime('%m-%d').eq('12-31').all(), f'{key}.{column}: use ISO YYYY-12-31 source-year labels, not a financial-year start or a current retrieval date')
    if 'date' in frame:
        frame['_year'] = pd.to_datetime(frame.date).dt.year
    elif 'year' in frame:
        frame['_year'] = frame.year.astype(int)
    if spec['required_years']:
        missing_years = set(spec['required_years']) - set(frame['_year'])
        _require(not missing_years, f'{key}: incompatible year coverage; required years absent: {sorted(missing_years)}')
    return frame


def validate_inputs(root, manifest_path=None, release=None):
    """Validate prepared tables. An accepted release additionally requires exact hashes.

    Declarations record the supplier's assertions; schema/range checks cannot prove
    counting units or source completeness. Dense count domains prevent unknown
    coverage gaps from entering the accepted zero-on-unmatched scoring convention.
    """
    root = Path(root).resolve()
    specs = contracts()
    if release is not None:
        verify_files(root, release['inputs'])
        declarations = None
    else:
        path = Path(manifest_path) if manifest_path else root / 'input_manifest.json'
        if not path.exists():
            raise FileNotFoundError('Missing input_manifest.json: supply source vintages, units, year conventions and coverage declarations; see docs/input_preparation.md')
        declarations = json.loads(path.read_text(encoding='utf-8'))
        check_manifest_identity(root, declarations)
    frames = {}
    for key, spec in specs.items():
        path = resolve_input_path(root, spec['path'])
        if not path.exists():
            raise FileNotFoundError(f'{key}: missing {spec["path"]}; prepare the table described in the input contracts')
        if declarations is not None:
            declaration = declarations.get('sources', {}).get(key, {})
            source_synthetic = (declaration['data_kind'] == 'synthetic'
                                if declarations.get('data_kind') == HYBRID_KIND else declarations['synthetic'])
            check_declaration(root, key, spec, declaration, source_synthetic)
        frame = _read_contract_table(path, key, spec)
        if declarations is not None:
            check_table_identity(key, frame, source_synthetic)
        frames[key] = frame

    geo = frames['geography']
    codes = set(geo.lad_code)
    _require(len(codes) == 361, f'geography: expected the 361-LAD reference domain, found {len(codes)}')
    _require(all(pd.Series(sorted(codes)).str.fullmatch(r'[ESWN]\d{8}')), 'geography: LAD codes must be nine-character UK codes, not names or regional codes')
    _require(geo.groupby('lad_code').lad_name.nunique().eq(1).all(), 'geography: a LAD has inconsistent names')
    read_gb_lad_codes(resolve_input_path(root, specs['geography']['path']))
    names = geo.query("itl_level == 'itl1'")
    _require(set(names.lad_code) == codes and not names[['lad_code', 'lad_name']].drop_duplicates().lad_code.duplicated().any(), 'geography: every LAD needs one consistent name in the ITL1 name lookup')
    for key, frame in frames.items():
        column = 'la' if key == 'memberships' else 'lad_code'
        actual = set(frame[column].replace({'E08000038': 'E08000016', 'E08000039': 'E08000019'})) if key == 'memberships' else set(frame[column])
        _require(actual <= codes, f'{key}: unknown LAD codes or incompatible geographic vintage: {sorted(actual - codes)[:5]}')
        if key == 'memberships':
            _require(actual == codes, 'memberships: the 2025 lookup must cover all internal LADs after code bridging')
            _require(frame.mca.isna().eq(frame.mcaname.isna()).all(), 'memberships: MCA code/name must either both be present or both be missing')
        if specs[key]['dense_required_domain']:
            subset = frame.loc[frame['_year'].isin(specs[key]['required_years'])]
            expected = pd.MultiIndex.from_product([sorted(codes), specs[key]['required_years']], names=['lad_code', '_year'])
            actual_index = pd.MultiIndex.from_frame(subset[['lad_code', '_year']])
            _require(not len(expected.difference(actual_index)), f'{key}: incomplete required LAD-year coverage; establish genuine zeros from assessed source coverage, not absent records')
    for key, column in [('business', 'count_active_business'), ('business_2017', 'count_active_business'), ('migration', 'population')]:
        _require(frames[key][column].gt(0).all(), f'{key}.{column}: denominators must be present and strictly positive')
    _require(frames['population'].all_ages_total.dropna().gt(0).all(), 'population.all_ages_total: non-missing denominators must be positive')
    for key, column in [('patents', 'fractional_patents'), ('grants', 'fractional_grants'), ('housing', 'housebuilding_completions')]:
        _require(frames[key][column].dropna().ge(0).all(), f'{key}.{column}: counts cannot be negative; preserve signed migration separately')
    business = frames['business']
    for column in ['count_new_business', 'count_death_business', 'count_highgrowth_business', 'business_density']:
        _require(business[column].ge(0).all(), f'business.{column}: enterprise counts and density must be non-negative')
    _require(frames['earnings'].nominal_weekly_wage.dropna().ge(0).all(), 'earnings.nominal_weekly_wage: pay must be non-negative or missing')
    for output, numerator, scale in [('per_new_business', 'count_new_business', 100), ('per_death_business', 'count_death_business', 100), ('per_highgrowth_business', 'count_highgrowth_business', 1000)]:
        _require(np.allclose(business[output], business[numerator] / business.count_active_business * scale, atol=1e-8, rtol=1e-10), f'business.{output}: inconsistent numerator/active-enterprise denominator or scale {scale}')
    house = frames['housing']
    _require(set(house.suppression_flag.dropna()) <= {'[low]', '[x]'}, 'housing: unsupported suppression flag')
    _require(house.loc[house.suppression_flag.eq('[low]'), 'housebuilding_completions'].eq(0).all(), 'housing: [low] must retain the accepted zero convention')
    _require(house.loc[house.suppression_flag.eq('[x]'), 'housebuilding_completions'].isna().all(), 'housing: [x] must be missing, not zero')
    ending = pd.to_numeric(house.financial_year.str.extract(r'(\d{4})$', expand=False), errors='coerce')
    _require(ending.eq(house.year).all(), 'housing: financial_year must end in the supplied year (YYYY-YYYY)')
    housing_pop = house.merge(frames['population'][['lad_code', '_year', 'all_ages_total']], on=['lad_code', '_year'], how='left')
    required_housing = housing_pop._year.between(2016, 2023) & housing_pop.housebuilding_completions.notna()
    _require(housing_pop.loc[required_housing, 'all_ages_total'].gt(0).all(), 'housing: an eligible completion count has no matching same-year positive population denominator')
    read_aps_snapshot(root / specs['nomis']['path'], expected_lad_codes=read_gb_lad_codes(resolve_input_path(root, specs['geography']['path'])))
    read_nisra_snapshot(root / specs['nisra']['path'])
    return {'valid': True, 'tables': {key: len(frame) for key, frame in frames.items()},
            'verification': 'exact accepted-input fingerprints and contracts' if release else 'schema, declared semantics and cross-table checks; published-score reproduction not established',
            'synthetic': False if release else bool(declarations.get('synthetic', False)),
            'data_kind': 'observed' if release else declarations.get('data_kind', 'synthetic' if declarations['synthetic'] else 'observed'),
            'data_release_id': release['data_release_id'] if release else declarations['data_release_id']}


def endpoint_coverage(panel, config):
    """Report stale endpoints without changing accepted moving-average fallbacks."""
    rows = []
    codes = set(panel.lad_code)
    for period in range(2020, 2024):
        for name, item in config.iterrows():
            target = period - 1 if item['transform'] == 'lagged_moving_average' else period
            part = panel.loc[panel.indicator_name.eq(name) & panel.year.between(item.start_year, target)]
            latest = part.groupby('lad_code').year.max()
            rows.append({'period': period, 'indicator_name': name, 'nominal_endpoint': target,
                         'stale_lads': int(latest.lt(target).sum()), 'no_observed_lads': len(codes - set(latest.index))})
    return rows


def validate_table(path, source):
    """Check one table's schema before the complete input tree is available."""
    specs = contracts()
    if source not in specs:
        raise ValueError(f'Unknown input source: {source}')
    frame = _read_contract_table(Path(path), source, specs[source])
    return {'valid_schema': True, 'source': source, 'rows': len(frame),
            'verification': 'Single-table schema only. Counting-unit declarations, source semantics, geography and cross-table coverage still require full validate; this does not establish reproduction.'}
