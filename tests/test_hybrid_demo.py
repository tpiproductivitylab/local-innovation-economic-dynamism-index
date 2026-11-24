import csv
import hashlib
import json
from pathlib import Path
import shutil

import pandas as pd
import pytest

from smc_index.hybrid_demo import fabricated_counts, main, prepare_inputs
from smc_index.production_qa import load_production_qa
from smc_index.validation import DEFAULT_CONFIG, HYBRID_KIND, HYBRID_NOTICE, canonical_hash, contracts, validate_inputs, validate_table


ROOT = Path(__file__).resolve().parents[1]
PUBLIC = ROOT / 'data/public_inputs/official-20261122'
EXAMPLES = ROOT / 'examples/hybrid_demo'


@pytest.fixture(scope='module')
def hybrid_run(tmp_path_factory):
    output = tmp_path_factory.mktemp('hybrid') / 'run'
    main(['--output-dir', str(output)])
    return output


def test_complete_hybrid_workflow_and_truthful_output_labels(hybrid_run):
    inputs = hybrid_run / 'inputs'
    output = hybrid_run / 'HYBRID_DEMONSTRATION_RESULTS'
    manifest = json.loads((inputs / 'input_manifest.json').read_text(encoding='utf-8'))
    public_manifest = json.loads((PUBLIC / 'input_manifest.json').read_text(encoding='utf-8'))
    validation = validate_inputs(inputs)
    assert validation['valid'] and validation['synthetic'] and validation['data_kind'] == HYBRID_KIND
    assert manifest['observed_input_release_id'] == public_manifest['data_release_id']
    assert len(validation['tables']) == 13
    for key, declaration in public_manifest['sources'].items():
        assert manifest['sources'][key] == declaration
        for path in [contracts()[key]['path'], declaration['provenance_file']]:
            assert (inputs / path).read_bytes() == (PUBLIC / path).read_bytes()
    run = json.loads((output / 'run.json').read_text(encoding='utf-8'))
    assert run['data_kind'] == run['kind'] == HYBRID_KIND
    assert run['synthetic'] and not run['published_release_reproduction']
    assert run['result_status'] == HYBRID_NOTICE
    for path in output.rglob('*.csv'):
        with path.open(encoding='utf-8', newline='') as stream:
            reader = csv.DictReader(stream)
            assert 'result_status' in reader.fieldnames, path
            assert all(row['result_status'] == HYBRID_NOTICE for row in reader), path
        assert (path.parent / 'HYBRID_DEMONSTRATION.txt').read_text(encoding='utf-8').strip() == HYBRID_NOTICE
    for level, rows in [('la', 1444), ('mca', 64), ('itl3', 728), ('itl1', 48)]:
        frame = pd.read_csv(output / f'index_scores/{level}.csv')
        assert len(frame) == rows
        assert not frame.duplicated(['area_code', 'period']).any()
        assert frame.overall_score_pca.notna().all()
    model, _, _ = load_production_qa(output, DEFAULT_CONFIG)
    assert model.baseline_checks.rank_mismatches.eq(0).all()
    assert model.baseline_checks.max_absolute_score_residual.lt(1e-10).all()
    state = json.loads((output / 'stage1.json').read_text(encoding='utf-8'))
    assert state['indicator_panel_sha256'] == canonical_hash(output / 'indicators_panel.csv')
    with pytest.raises(FileExistsError):
        main(['--output-dir', str(hybrid_run)])


@pytest.mark.parametrize('key,column', [('patents', 'fractional_patents'), ('grants', 'fractional_grants')])
def test_examples_are_reproducible_complete_and_non_negative(key, column):
    specs = contracts()
    codes = set(pd.read_csv(PUBLIC / specs['geography']['path']).lad_code)
    path = EXAMPLES / f'{key}.synthetic.csv'
    assert path.read_bytes() == fabricated_counts(codes, key, specs[key])
    assert validate_table(path, key)['valid_schema']
    frame = pd.read_csv(path)
    assert set(frame.lad_code) == codes and len(codes) == 361
    assert len(frame) == 2166
    assert set(frame.year) == set(specs[key]['required_years'])
    assert frame[column].ge(0).all() and frame[column].eq(0).any()
    assert frame[column].mod(1).ne(0).any()


@pytest.mark.parametrize('fault,match', [
    ('observed', 'HYBRID DEMONSTRATION marker'),
    ('synthetic', 'real source provenance'),
    ('false_flag', 'synthetic: true'),
    ('wrong_source', 'exactly patents and grants'),
    ('table', 'table checksum'),
    ('provenance', 'provenance record mismatch'),
])
def test_hybrid_cannot_bypass_identity_or_provenance(hybrid_run, tmp_path, fault, match):
    inputs = tmp_path / 'inputs'
    shutil.copytree(hybrid_run / 'inputs', inputs)
    path = inputs / 'input_manifest.json'
    manifest = json.loads(path.read_text(encoding='utf-8'))
    if fault == 'observed':
        manifest.update(synthetic=False, data_kind='observed', data_release_id='mislabelled-observed')
    elif fault == 'synthetic':
        manifest.update(data_kind='synthetic')
        # Even if the directory marker is removed, real source declarations must
        # still prevent relabelling the mixed input set as wholly synthetic.
        (inputs / 'HYBRID_DEMONSTRATION.txt').unlink()
    elif fault == 'false_flag':
        manifest['synthetic'] = False
    elif fault == 'wrong_source':
        manifest['sources']['population']['data_kind'] = 'synthetic'
    elif fault == 'table':
        table = inputs / contracts()['patents']['path']
        frame = pd.read_csv(table)
        frame.loc[0, 'fractional_patents'] += 1
        frame.to_csv(table, index=False)
    else:
        declaration = manifest['sources']['patents']
        evidence = inputs / declaration['provenance_file']
        record = json.loads(evidence.read_text(encoding='utf-8'))
        record['data_kind'] = 'observed'
        evidence.write_text(json.dumps(record), encoding='utf-8')
        declaration['provenance_sha256'] = hashlib.sha256(evidence.read_bytes()).hexdigest()
    path.write_text(json.dumps(manifest), encoding='utf-8')
    with pytest.raises(ValueError, match=match):
        validate_inputs(inputs)


def test_helper_rejects_substituted_patent_examples(tmp_path):
    examples = tmp_path / 'examples'
    shutil.copytree(EXAMPLES, examples)
    path = examples / 'patents.synthetic.csv'
    path.write_bytes(path.read_bytes().replace(b'0.00', b'1.00', 1))
    with pytest.raises(ValueError, match='independent fabricated-count generator'):
        prepare_inputs(PUBLIC, examples, tmp_path / 'inputs')
    assert not (tmp_path / 'inputs').exists()
