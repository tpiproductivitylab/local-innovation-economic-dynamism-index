"""Inspect explicit release files, optionally the actual Git index bytes."""
import argparse
import csv
import hashlib
import io
import json
from pathlib import Path
import re
import subprocess

ROOT = Path(__file__).resolve().parents[1]
PUBLIC_INPUT_ROOT = 'data/public_inputs/official-20261122/'
PUBLIC_INPUT_CSVS = {PUBLIC_INPUT_ROOT + path for path in [
    'ons_sources/business_demography.csv',
    'ons_sources/business_demography_active_business_2017_2023_lad.csv',
    'ons_sources/labour_productivity_la.csv', 'ons_sources/nominal_wages.csv',
    'ons_sources/population_estimates.csv', 'ons_sources/housebuilding_completions.csv',
    'ons_sources/mye_components_uk_2011_2024.csv', 'ons_sources/nomis_aps_gb_2017_2023.csv',
    'nisra_sources/nisra_lfs_ni_2017_2023.csv', 'geo_sources/ITL_dict_2023.csv',
    'geo_sources/itlmapping_2025.csv',
]}
# Only these independently fabricated full-size examples are approved. A path or
# an edited allowlist alone cannot admit other patent/grant observations.
HYBRID_EXAMPLE_HASHES = {
    'examples/hybrid_demo/patents.synthetic.csv': 'ccce5cbd796fa79c17441a0e50b328c783f4f4b6cc8f700c2d442f39a2761944',
    'examples/hybrid_demo/grants.synthetic.csv': '158f3ed81f0f2505242ac22b01ede9b1f1f4cde91cf46a6124fa8820c89fca76',
}


def inspect_content(name, data):
    if Path(name).suffix.lower() not in {'.py', '.md', '.json', '.csv', '.toml', '.txt', '.gitignore'} and name not in {'.gitignore', '.gitattributes', 'LICENSE'}:
        raise ValueError(f'Unexpected release file type: {name}')
    text = data.decode('utf-8')
    patterns = {
        'personal or old workspace path': r'[A-Za-z]:' + r'[/\\](?:Users|github)[/\\]|' + '/' + 'Users' + '/' + r'|OneDrive[/\\]',
        'private-key header': '-----BEGIN ' + r'(?:RSA |EC |OPENSSH )?PRIVATE KEY-----',
        'credential token': r'gh[pousr]_[A-Za-z0-9]{30,}|AKIA[A-Z0-9]{16}',
        'literal secret assignment': r'''(?i)(?:api_key|password|access_token)\s*[:=]\s*["'][A-Za-z0-9_./+\-]{12,}["']''',
    }
    for label, pattern in patterns.items():
        if re.search(pattern, text):
            raise ValueError(f'{label} detected in {name}; inspect locally without printing sensitive content')
    if name.endswith('.csv'):
        if name in HYBRID_EXAMPLE_HASHES:
            if hashlib.sha256(data).hexdigest() != HYBRID_EXAMPLE_HASHES[name]:
                raise ValueError(f'Fabricated example fingerprint mismatch: {name}')
        elif not name.startswith('examples/snippets/') or not name.endswith('.synthetic.csv'):
            if name != 'smc_index/resources/indicator_config.csv' and name not in PUBLIC_INPUT_CSVS:
                raise ValueError(f'Unapproved data CSV: {name}')
        else:
            if len(list(csv.DictReader(io.StringIO(text)))) > 3:
                raise ValueError(f'Synthetic illustration exceeds three rows: {name}')
    return True


def scan(staged=False):
    manifest_bytes = subprocess.check_output(['git', 'show', ':release_allowlist.json'], cwd=ROOT) if staged else (ROOT / 'release_allowlist.json').read_bytes()
    manifest = json.loads(manifest_bytes)
    expected = set(manifest['files']) | {'release_allowlist.json'}
    if staged:
        actual = set(subprocess.check_output(['git', 'ls-files', '-z'], cwd=ROOT).decode().split('\0')) - {''}
        if actual != expected:
            raise ValueError(f'Staged paths differ from the allowlist; extra={sorted(actual - expected)}, missing={sorted(expected - actual)}')
    for name in sorted(expected):
        if Path(name).is_absolute() or '..' in Path(name).parts:
            raise ValueError('Invalid path in release allowlist')
        data = subprocess.check_output(['git', 'show', ':' + name], cwd=ROOT) if staged else (ROOT / name).read_bytes()
        if name != 'release_allowlist.json' and hashlib.sha256(data).hexdigest() != manifest['files'][name]:
            raise ValueError(f'Allowlist fingerprint mismatch: {name}')
        inspect_content(name, data)
    print(f'PASS: {len(expected)} release files inspected; ' + ('actual staged content verified' if staged else 'allowlisted working files verified'))
    return len(expected)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--staged', action='store_true')
    args = parser.parse_args()
    try:
        scan(args.staged)
    except (ValueError, OSError, subprocess.CalledProcessError) as exc:
        parser.exit(2, f'ERROR: {exc}\n')
