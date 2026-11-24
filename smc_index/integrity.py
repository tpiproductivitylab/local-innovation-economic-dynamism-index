"""Portable release evidence, numeric comparison and explicit frozen-fit QA."""
import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd

from .index_math import robust_normalise_fit, transform_period
from .production_qa import ProductionQA, load_production_qa, scoring_matrix
from .reference_fit import PAYLOADS, load_reference_bundle, normalise_frozen
from .validation import canonical_hash

TOLERANCE = 1e-10


def compare_csv(actual, expected, keys, indicators=None):
    left, right = pd.read_csv(actual), pd.read_csv(expected)
    if indicators is not None:
        left = left.loc[left.indicator_name.isin(indicators)]
        right = right.loc[right.indicator_name.isin(indicators)]
    if left.columns.tolist() != right.columns.tolist():
        raise ValueError(f'Output columns differ: {Path(actual).name}')
    for frame in [left, right]:
        if frame.duplicated(keys).any():
            raise ValueError(f'Duplicate comparison keys: {keys}')
    left, right = (frame.sort_values(keys).reset_index(drop=True) for frame in [left, right])
    if len(left) != len(right) or not left[keys].equals(right[keys]):
        raise ValueError(f'Output keys differ: {Path(actual).name}')
    if not left.isna().equals(right.isna()):
        raise ValueError(f'Output missingness differs: {Path(actual).name}')
    maximum = 0.0
    for column in left:
        a, b = left[column], right[column]
        if pd.api.types.is_numeric_dtype(a) and pd.api.types.is_numeric_dtype(b) and column not in keys + ['rank']:
            if not np.allclose(a, b, atol=TOLERANCE, rtol=0, equal_nan=True):
                raise ValueError(f'Output values differ beyond {TOLERANCE}: {Path(actual).name}.{column}')
            difference = (a - b).abs().max()
            maximum = max(maximum, float(difference) if pd.notna(difference) else 0)
        elif not a.equals(b):
            raise ValueError(f'Output labels, keys or ranks differ: {Path(actual).name}.{column}')
    return {'rows': len(left), 'maximum_absolute_numeric_residual': maximum,
            'keys_missingness_labels_ranks': 'exact', 'tolerance': TOLERANCE,
            'exact_compared_dataframe_contents': left.equals(right),
            'exact_bytes': Path(actual).read_bytes() == Path(expected).read_bytes(),
            'equal_utf8_lf_content': canonical_hash(actual) == canonical_hash(expected)}


def compare_release(output_dir, expected_dir, config_path):
    output_dir, expected_dir = Path(output_dir), Path(expected_dir)
    result = {}
    for level in ['la', 'mca', 'itl3', 'itl1']:
        relative = f'index_scores/{level}.csv'
        result[relative] = compare_csv(output_dir / relative, expected_dir / relative, ['area_code', 'period'])
    result['qa/pca_weights.csv'] = compare_csv(output_dir / 'qa/pca_weights.csv', expected_dir / 'qa/pca_weights.csv', ['indicator_name'])
    result['qa/correlation_screening_flags.csv'] = compare_csv(output_dir / 'qa/correlation_screening_flags.csv', expected_dir / 'qa/correlation_screening_flags.csv', ['indicator_a', 'indicator_b'])
    names = pd.read_csv(config_path).query("status == 'available' and not provisional").indicator_name
    result['scored_indicator_panel'] = compare_csv(output_dir / 'indicators_panel.csv', expected_dir / 'indicators_panel.csv', ['lad_code', 'indicator_name', 'year'], indicators=names)
    return result


def frozen_qa(output_dir, config_path, reference_bundle):
    """Check the saved bundle and score arithmetic without refitting current inputs.

    A bundle has no original joint correlation matrix. Current pairwise/complete
    matrices are descriptive only; fitted eigenvalues and fit counts come from
    the checksum-verified stored diagnostics.
    """
    bundle = load_reference_bundle(Path(reference_bundle))
    output_dir = Path(output_dir)
    config = pd.read_csv(config_path).query("status == 'available' and not provisional").set_index('indicator_name')
    scores = pd.read_csv(output_dir / 'index_scores/la.csv')
    saved = pd.read_csv(output_dir / 'qa/pca_weights.csv').set_index('indicator_name').weight
    if saved.index.tolist() != bundle['weights'].index.tolist() or not np.allclose(saved, bundle['weights'], atol=1e-12, rtol=0):
        raise ValueError('Frozen-fit QA: saved weights differ from the specified bundle')
    matrices, checks = {}, []
    for period, group in scores.groupby('period'):
        group = group.set_index('area_code')
        observed = group[[f'{name}_percentile' for name in saved.index]].rename(columns=lambda c: c.removesuffix('_percentile'))
        matrix = scoring_matrix(observed, saved)
        residual = matrix.mul(saved).sum(axis=1) - group.overall_score_pca
        ranks = group.overall_score_pca.rank(ascending=False, method='min')
        if residual.abs().max() > TOLERANCE or not ranks.eq(group['rank']).all():
            raise ValueError(f'Frozen-fit QA baseline mismatch in {period}')
        matrices[int(period)] = matrix
        checks.append({'period': int(period), 'areas': len(group), 'missing_percentile_cells': int(observed.isna().sum().sum()),
                       'max_absolute_score_residual': float(residual.abs().max()), 'rank_mismatches': 0})
    reference = scores.loc[scores.period.eq(2023), [f'{name}_percentile' for name in saved.index]].rename(columns=lambda c: c.removesuffix('_percentile'))
    diagnostics = json.loads((Path(reference_bundle) / 'pca_diagnostics.json').read_text(encoding='utf-8'))
    flags = pd.read_csv(Path(reference_bundle) / 'correlation_screening_flags.csv')
    model = ProductionQA(saved, 2023, reference.dropna(), np.array(diagnostics['eigenvalues']), reference.corr(),
                         list(flags.itertuples(index=False, name=None)), matrices, pd.DataFrame(checks))
    model.reference_case_count = diagnostics['complete_cases']
    model.frozen = True
    return model


def create_reference_bundle(output_dir, config_path, destination, fit_id, data_release_id):
    """Create a NEW internal fit without old Git history or an implied accepted ID."""
    destination = Path(destination)
    if destination.exists():
        raise FileExistsError('Reference destination exists; immutable fits must not be overwritten')
    if fit_id == 'smc-2023-v1' or not fit_id or not data_release_id:
        raise ValueError('A deliberate refit needs a new fit_id and an identified data_release_id')
    state = json.loads((Path(output_dir) / 'stage1.json').read_text(encoding='utf-8'))
    model_state = json.loads((Path(output_dir) / 'model.json').read_text(encoding='utf-8'))
    if data_release_id != state['data_release_id'] or fit_id != model_state['fit_id']:
        raise ValueError('Requested data-release/fit identifiers differ from the recorded baseline run')
    if model_state['fit_mode'] != 'refit_on_supplied_2023':
        raise ValueError('A frozen application is not a new reference fit; retain its existing fit ID')
    if canonical_hash(config_path) != state['configuration_sha256'] or canonical_hash(Path(output_dir) / 'indicators_panel.csv') != state['indicator_panel_sha256']:
        raise ValueError('Configuration or indicator panel differs from the recorded baseline; prepare a new identified run')
    model, scores, cfg = load_production_qa(Path(output_dir), Path(config_path))
    config = cfg.query("status == 'available' and not provisional").set_index('indicator_name')
    panel = pd.read_csv(Path(output_dir) / 'indicators_panel.csv')
    wide = transform_period(panel, config, 2023)
    refs = {name: robust_normalise_fit(wide[name].dropna()) for name in config.index}
    serialised = {name: {k: (v.tolist() if isinstance(v, np.ndarray) else float(v)) for k, v in ref.items()} for name, ref in refs.items()}
    destination.mkdir(parents=True)
    payload = {
        'configuration.csv': Path(config_path).read_bytes(),
        'normalisation_references.json': (json.dumps(serialised, indent=2, allow_nan=False) + '\n').encode(),
        'pca_weights.csv': (Path(output_dir) / 'qa/pca_weights.csv').read_bytes(),
        'correlation_screening_flags.csv': (Path(output_dir) / 'qa/correlation_screening_flags.csv').read_bytes(),
        'complete_case_lads.csv': model.complete_reference.index.to_series().to_csv(index=False).encode(),
        'pca_diagnostics.json': json.dumps({'complete_cases': len(model.complete_reference), 'eigenvalues': model.eigenvalues.tolist(),
                                           'retained_components': max(int((model.eigenvalues > 1).sum()), 1)}).encode(),
        'provenance.json': json.dumps({'data_release_id': data_release_id, 'fit_id': fit_id,
                                      'configuration_sha256_utf8_lf': canonical_hash(config_path),
                                      'scored_input_panel_sha256_utf8_lf': canonical_hash(Path(output_dir) / 'indicators_panel.csv')}).encode()}
    for name, data in payload.items():
        (destination / name).write_bytes(data)
    manifest = {'schema_version': 1, 'reference_year': 2023, 'fit_id': fit_id, 'data_release_id': data_release_id,
                'access': 'internal only; may contain restricted derived information',
                'payload_sha256': {name: hashlib.sha256(data).hexdigest() for name, data in payload.items()}}
    (destination / 'manifest.json').write_text(json.dumps(manifest, indent=2) + '\n', encoding='utf-8')
    return load_reference_bundle(destination)
