import json
from pathlib import Path
import shutil

import numpy as np
import pandas as pd
import pytest

from smc_index import pipeline
from smc_index.cli import main, reproduce, stage1, stage2
from smc_index.input_paths import LEGACY_INPUT_PATHS
from smc_index.index_math import compute_periods
from smc_index.integrity import compare_csv, create_reference_bundle, frozen_qa
from smc_index.production_qa import load_production_qa
from smc_index.qa_math import leave_one_out, weight_perturbation
from smc_index.reference_fit import load_reference_bundle
from smc_index.validation import DEFAULT_CONFIG, canonical_hash, contracts, endpoint_coverage, read_release, validate_inputs, validate_table, verify_files


def copy_inputs(synthetic, tmp_path):
    destination = tmp_path / 'inputs'
    shutil.copytree(synthetic, destination)
    return destination


def test_end_to_end_and_saved_model_identity(baseline):
    model, scores, _ = load_production_qa(baseline, DEFAULT_CONFIG)
    assert len(model.weights) == 16
    assert model.reference_year == 2023
    assert len(scores) == 1444
    assert model.baseline_checks.rank_mismatches.eq(0).all()
    assert model.baseline_checks.max_absolute_score_residual.le(1e-10).all()
    assert model.baseline_checks.missing_percentile_cells.gt(0).all()
    assert (baseline / 'SYNTHETIC.txt').exists()
    assert not json.loads((baseline / 'run.json').read_text())['published_release_reproduction']
    for level in ['la', 'mca', 'itl3', 'itl1']:
        assert (baseline / f'index_scores/{level}.csv').exists()
    panel = pd.read_csv(baseline / 'indicators_panel.csv')
    assert panel.indicator_name.nunique() == 16


def test_scoring_imputes_but_published_percentile_stays_missing(baseline):
    model, scores, _ = load_production_qa(baseline, DEFAULT_CONFIG)
    group = scores.query('period==2023').set_index('area_code')
    columns = [f'{name}_percentile' for name in model.weights.index]
    observed = group[columns].rename(columns=lambda c: c.removesuffix('_percentile'))
    expected = observed.fillna(observed.mean())
    expected.columns.name = 'indicator_name'
    pd.testing.assert_frame_equal(model.scoring_matrices[2023], expected)
    assert observed.isna().any().any()


def test_reference_year_independent_of_period_extension():
    cfg = pd.read_csv(DEFAULT_CONFIG).query("status == 'available' and not provisional").set_index('indicator_name')
    cfg['end_year'] = 2024
    years, base = compute_periods(cfg)
    assert years[-1] == 2024 and base == 2023


def test_frozen_application_never_calls_pca_fit(baseline, synthetic, tmp_path, monkeypatch):
    fit = tmp_path / 'fit'
    create_reference_bundle(baseline, DEFAULT_CONFIG, fit, 'synthetic-2023-fit-v1', 'synthetic-demo-v1')
    output = tmp_path / 'frozen'
    output.mkdir()
    shutil.copyfile(baseline / 'indicators_panel.csv', output / 'indicators_panel.csv')
    def fail(*args, **kwargs):
        raise AssertionError('A frozen-fit application must not refit PCA')
    monkeypatch.setattr(pipeline, 'pca_weights', fail)
    monkeypatch.setattr(pipeline, 'robust_normalise_fit', fail)
    pipeline.construct_index(synthetic, output, DEFAULT_CONFIG, reference_bundle=fit)
    result = compare_csv(output / 'index_scores/la.csv', baseline / 'index_scores/la.csv', ['area_code', 'period'])
    assert result['maximum_absolute_numeric_residual'] <= 1e-10
    assert frozen_qa(output, DEFAULT_CONFIG, fit).baseline_checks.rank_mismatches.eq(0).all()


def test_bundle_integrity_overwrite_and_reserved_id(baseline, tmp_path):
    fit = tmp_path / 'fit'
    create_reference_bundle(baseline, DEFAULT_CONFIG, fit, 'synthetic-2023-fit-v1', 'synthetic-demo-v1')
    with pytest.raises(FileExistsError):
        create_reference_bundle(baseline, DEFAULT_CONFIG, fit, 'new', 'new')
    with pytest.raises(ValueError, match='new fit_id'):
        create_reference_bundle(baseline, DEFAULT_CONFIG, tmp_path / 'bad', 'smc-2023-v1', 'new')
    with pytest.raises(ValueError, match='identifiers differ'):
        create_reference_bundle(baseline, DEFAULT_CONFIG, tmp_path / 'bad-data', 'synthetic-2023-fit-v1', 'wrong-data-release')
    (fit / 'pca_weights.csv').write_text('tampered')
    with pytest.raises(ValueError, match='checksum'):
        load_reference_bundle(fit)


@pytest.mark.parametrize('fault,match', [
    ('missing_file', 'missing'), ('missing_column', 'missing columns'),
    ('units', 'column_units'), ('counting_unit', 'counting_unit'),
    ('duplicate', 'duplicate keys'), ('denominator', 'denominators'),
    ('geography', 'unknown LAD'), ('years', 'year coverage'),
    ('patent_coverage', 'incomplete required'), ('housing_flag', r'\[x\]'),
    ('ni_unit', 'percent units'), ('numeric', 'expected numeric'),
    ('unknown_coverage', 'source coverage'), ('financial_year', 'financial_year'),
    ('negative_count', 'must be non-negative'),
])
def test_invalid_prepared_inputs_fail_actionably(synthetic, tmp_path, fault, match):
    inputs = copy_inputs(synthetic, tmp_path)
    specs = contracts()
    if fault in ['units', 'counting_unit', 'unknown_coverage']:
        path = inputs / 'input_manifest.json'
        manifest = json.loads(path.read_text())
        if fault == 'units':
            manifest['sources']['grants']['column_units']['fractional_grants'] = 'GBP'
        elif fault == 'counting_unit':
            manifest['sources']['patents']['counting_unit'] = 'patent_families'
        else:
            manifest['sources']['grants']['coverage'] = 'unknown'
        path.write_text(json.dumps(manifest))
    else:
        key = {'patent_coverage': 'patents', 'housing_flag': 'housing', 'financial_year': 'housing', 'ni_unit': 'nisra'}.get(fault, 'business')
        path = inputs / specs[key]['path']
        frame = pd.read_csv(path)
        if fault == 'missing_file':
            path.unlink()
        elif fault == 'missing_column':
            frame = frame.drop(columns='count_active_business')
        elif fault == 'duplicate':
            frame = pd.concat([frame, frame.iloc[:1]], ignore_index=True)
        elif fault == 'denominator':
            frame.loc[0, 'count_active_business'] = 0
        elif fault == 'geography':
            frame.loc[0, 'lad_code'] = 'E99999999'
        elif fault == 'years':
            frame = frame.loc[~frame.date.str.startswith('2023')]
        elif fault == 'patent_coverage':
            frame = frame.iloc[1:]
        elif fault == 'housing_flag':
            frame['suppression_flag'] = frame.suppression_flag.astype(object)
            frame.loc[0, 'suppression_flag'] = '[x]'
        elif fault == 'financial_year':
            frame.loc[0, 'financial_year'] = '2023-2024'
        elif fault == 'ni_unit':
            frame.loc[0, 'unit'] = 'fraction'
        elif fault == 'numeric':
            frame['count_active_business'] = frame.count_active_business.astype(object)
            frame.loc[0, 'count_active_business'] = 'unavailable'
        elif fault == 'negative_count':
            frame.loc[0, 'count_new_business'] = -1
        if fault != 'missing_file':
            frame.to_csv(path, index=False)
    with pytest.raises((ValueError, FileNotFoundError), match=match):
        validate_inputs(inputs)


def test_missing_manifest_and_accepted_fingerprint_failure(synthetic, tmp_path):
    inputs = copy_inputs(synthetic, tmp_path)
    (inputs / 'input_manifest.json').unlink()
    with pytest.raises(FileNotFoundError, match='input_manifest'):
        validate_inputs(inputs)
    with pytest.raises(ValueError, match='fingerprint mismatch'):
        validate_inputs(synthetic, release=read_release())


def test_single_table_schema_is_useful_before_other_sources_exist(synthetic):
    result = validate_table(synthetic / contracts()['patents']['path'], 'patents')
    assert result['valid_schema']
    assert 'does not establish reproduction' in result['verification']


def test_single_table_schema_rejects_wrong_count_field(synthetic, tmp_path):
    frame = pd.read_csv(synthetic / contracts()['patents']['path']).rename(columns={'fractional_patents': 'patent_families'})
    path = tmp_path / 'patents.csv'
    frame.to_csv(path, index=False)
    with pytest.raises(ValueError, match='missing columns'):
        validate_table(path, 'patents')


def test_reproduce_fails_without_private_evidence(synthetic, tmp_path):
    with pytest.raises(FileNotFoundError, match='authorised reference bundle'):
        reproduce(synthetic, tmp_path / 'out', DEFAULT_CONFIG, tmp_path / 'absent', tmp_path / 'absent')
    assert not (tmp_path / 'out').exists()
    assert main(['verify-release', '--inputs', str(synthetic), '--expected-outputs', str(tmp_path)]) == 2


def test_synthetic_integrity_evidence_is_not_old_git_history(tmp_path):
    path = tmp_path / 'cleared.csv'
    path.write_bytes(b'a,b\r\n1,2\r\n')
    digest = canonical_hash(path)
    verify_files(tmp_path, {'cleared.csv': digest})
    path.write_bytes(b'a,b\n1,2\n')
    verify_files(tmp_path, {'cleared.csv': digest})
    path.write_bytes(b'a,b\n1,3\n')
    with pytest.raises(ValueError, match='fingerprint mismatch'):
        verify_files(tmp_path, {'cleared.csv': digest})
    with pytest.raises(FileNotFoundError, match='Release evidence is missing'):
        verify_files(tmp_path, {'missing.csv': digest})


def test_stale_endpoint_is_reported_without_changing_transform(baseline):
    panel = pd.read_csv(baseline / 'indicators_panel.csv')
    cfg = pd.read_csv(DEFAULT_CONFIG).query("status == 'available' and not provisional").set_index('indicator_name')
    records = endpoint_coverage(panel, cfg)
    assert any(r['indicator_name'] == 'youth_employment_rate' and r['period'] == 2022 and r['stale_lads'] >= 11 for r in records)


def test_sensitivity_uses_actual_saved_weights(baseline):
    model, _, _ = load_production_qa(baseline, DEFAULT_CONFIG)
    matrix = model.scoring_matrices[2023]
    actual = weight_perturbation(matrix, model.weights)
    rng = np.random.default_rng(0)
    weights = model.weights * (1 + rng.uniform(-.1, .1, len(model.weights)))
    weights /= weights.sum()
    np.testing.assert_allclose(actual.iloc[0], matrix.mul(weights).sum(axis=1), atol=1e-12, rtol=0)
    assert len(leave_one_out(matrix, model.weights)) == len(model.weights)


def test_output_reuse_and_fit_identifier_mismatch(baseline, synthetic, tmp_path):
    with pytest.raises(FileExistsError):
        pipeline.construct_index(synthetic, baseline, DEFAULT_CONFIG)
    fit = tmp_path / 'fit'
    create_reference_bundle(baseline, DEFAULT_CONFIG, fit, 'synthetic-2023-fit-v1', 'synthetic-demo-v1')
    output = tmp_path / 'stage'
    output.mkdir()
    shutil.copyfile(baseline / 'stage1.json', output / 'stage1.json')
    shutil.copyfile(baseline / 'indicators_panel.csv', output / 'indicators_panel.csv')
    with pytest.raises(ValueError, match='fit_id differs'):
        stage2(synthetic, output, DEFAULT_CONFIG, 'wrong-fit', fit)


def test_validated_indicator_panel_cannot_be_changed_silently(baseline, synthetic, tmp_path):
    output = tmp_path / 'changed'
    output.mkdir()
    shutil.copyfile(baseline / 'stage1.json', output / 'stage1.json')
    (output / 'indicators_panel.csv').write_text('tampered\n')
    with pytest.raises(ValueError, match='Indicator panel changed'):
        stage2(synthetic, output, DEFAULT_CONFIG, 'new-2023-fit')


@pytest.mark.parametrize('layout', ['current', 'legacy'])
def test_historical_release_verification_and_scores_survive_input_moves(baseline, synthetic, tmp_path, layout):
    inputs = copy_inputs(synthetic, tmp_path)
    score_files = [f'index_scores/{level}.csv' for level in ['la', 'mca', 'itl3', 'itl1']]
    score_files += ['qa/pca_weights.csv', 'qa/correlation_screening_flags.csv']
    release = {
        'schema_version': 1, 'reference_year': 2023,
        'data_release_id': 'synthetic-demo-v1', 'fit_id': 'synthetic-2023-fit-v1',
        'inputs': {LEGACY_INPUT_PATHS.get(spec['path'], spec['path']): canonical_hash(inputs / spec['path'])
                   for spec in contracts().values()},
        'outputs': {name: canonical_hash(baseline / name) for name in score_files},
        'indicator_panel_sha256': canonical_hash(baseline / 'indicators_panel.csv'),
    }
    if layout == 'legacy':
        for current, legacy in LEGACY_INPUT_PATHS.items():
            destination = inputs / legacy
            destination.parent.mkdir(parents=True, exist_ok=True)
            (inputs / current).rename(destination)
    release_path = tmp_path / 'release.json'
    release_path.write_text(json.dumps(release), encoding='utf-8')
    assert main(['verify-release', '--inputs', str(inputs), '--expected-outputs', str(baseline),
                 '--release', str(release_path)]) == 0
    output = tmp_path / 'moved-layout-run'
    stage1(inputs, output, DEFAULT_CONFIG, release=release)
    stage2(inputs, output, DEFAULT_CONFIG, 'synthetic-2023-fit-v1')
    for name in ['indicators_panel.csv', *score_files]:
        assert (output / name).read_bytes() == (baseline / name).read_bytes(), name


def test_historical_fingerprint_cannot_verify_a_different_copy(synthetic, tmp_path):
    inputs = copy_inputs(synthetic, tmp_path)
    current = inputs / 'ons_sources/business_demography.csv'
    legacy = inputs / LEGACY_INPUT_PATHS['ons_sources/business_demography.csv']
    legacy.parent.mkdir(parents=True)
    shutil.copyfile(current, legacy)
    expected = {str(legacy.relative_to(inputs)): canonical_hash(legacy)}
    current.write_text('tampered\n', encoding='utf-8')
    with pytest.raises(ValueError, match='fingerprint mismatch'):
        verify_files(inputs, expected)
