from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
import pytest

ROOT = Path(__file__).resolve().parents[1]
spec = spec_from_file_location('release_scan', ROOT / 'tools/scan_release.py')
module = module_from_spec(spec)
spec.loader.exec_module(module)


def test_observed_data_file_is_not_an_allowed_csv():
    with pytest.raises(ValueError, match='Unapproved data'):
        module.inspect_content('data/observations.csv', b'x\n1\n')


def test_large_table_cannot_be_relabelled_as_small_synthetic_example():
    with pytest.raises(ValueError, match='exceeds three'):
        module.inspect_content('examples/snippets/test.synthetic.csv', b'x\n1\n2\n3\n4\n')


def test_private_key_marker_is_detected():
    marker = ('-----BEGIN ' + 'PRIVATE KEY-----').encode()
    with pytest.raises(ValueError, match='private-key'):
        module.inspect_content('example.txt', marker)


def test_scanner_patterns_do_not_flag_their_own_source_code():
    assert module.inspect_content('tools/scan_release.py', (ROOT / 'tools/scan_release.py').read_bytes())


def test_mandatory_staged_gate_rejects_an_extra_observed_csv(tmp_path,monkeypatch):
    import hashlib
    import json
    import subprocess
    root=tmp_path/'fixture-repo';root.mkdir()
    subprocess.run(['git','init','--quiet',str(root)],check=True)
    content=b'Fixture documentation\n';(root/'README.md').write_bytes(content)
    (root/'release_allowlist.json').write_text(json.dumps({'files':{'README.md':hashlib.sha256(content).hexdigest()}}))
    (root/'unapproved.csv').write_text('fixture\n1\n')
    subprocess.run(['git','-C',str(root),'add','--','README.md','release_allowlist.json','unapproved.csv'],check=True)
    monkeypatch.setattr(module,'ROOT',root)
    with pytest.raises(ValueError,match='Staged paths differ'): module.scan(staged=True)


@pytest.mark.parametrize('current,legacy', [
    ('ons_sources/business_demography.csv', 'tpi_sources/business_demography.csv'),
    ('ons_sources/labour_productivity_la.csv', 'tpi_sources/labour_productivity_la.csv'),
    ('ons_sources/nominal_wages.csv', 'tpi_sources/nominal_wages.csv'),
    ('ons_sources/population_estimates.csv', 'tpi_sources/population_estimates.csv'),
    ('geo_sources/ITL_dict_2023.csv', 'tpi_sources/ITL_dict_2023.csv'),
])
def test_only_current_public_input_locations_are_allowed(current, legacy):
    assert module.inspect_content(module.PUBLIC_INPUT_ROOT + current, b'header\n')
    with pytest.raises(ValueError, match='Unapproved data CSV'):
        module.inspect_content(module.PUBLIC_INPUT_ROOT + legacy, b'header\n')


@pytest.mark.parametrize('name', ['patents', 'grants'])
def test_only_exact_fabricated_full_size_examples_are_allowed(name):
    path = f'examples/hybrid_demo/{name}.synthetic.csv'
    data = (ROOT / path).read_bytes()
    assert module.inspect_content(path, data)
    with pytest.raises(ValueError, match='Fabricated example fingerprint mismatch'):
        module.inspect_content(path, data + b'\n')
    with pytest.raises(ValueError, match='Unapproved data CSV'):
        module.inspect_content(f'examples/hybrid_demo/other-{name}.synthetic.csv', data)
