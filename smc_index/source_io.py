"""Official-source downloads into private staging, with immutable evidence."""
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
import hashlib
from http.client import IncompleteRead
import json
from pathlib import Path
import time
from urllib.parse import urlparse
from urllib.request import Request, urlopen


PACKAGE_ROOT = Path(__file__).resolve().parents[1]
OFFICIAL_HOSTS = {'www.ons.gov.uk', 'ons.gov.uk', 'www.nisra.gov.uk',
                  'www.nomisweb.co.uk', 'services1.arcgis.com', 'www.arcgis.com'}


def private_destination(path):
    """Keep genuine data out of this checkout's distributable paths."""
    path = Path(path).resolve()
    if path == PACKAGE_ROOT:
        raise ValueError('Choose a private staging directory, not the package root')
    if PACKAGE_ROOT in path.parents:
        relative = path.relative_to(PACKAGE_ROOT)
        if relative.parts[0] not in {'staging', 'private_inputs', 'runs'}:
            raise ValueError('Genuine source data must remain outside release paths; use private or ignored staging')
    return path


def sha256(path):
    digest = hashlib.sha256()
    with Path(path).open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(chunk)
    return digest.hexdigest()


def write_json(path, data):
    Path(path).write_text(json.dumps(data, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')


def fetch(spec, raw_directory):
    """Preserve one response, final URL, time and checksum; refuse replacements."""
    url = spec['url']
    if urlparse(url).scheme != 'https' or urlparse(url).hostname not in OFFICIAL_HOSTS:
        raise ValueError('Only explicit official HTTPS sources are supported')
    name = spec['filename']
    if Path(name).name != name or '/' in name or '\\' in name:
        raise ValueError('Source filenames must be single safe path components')
    path = private_destination(raw_directory) / name
    if path.exists():
        raise FileExistsError(f'Source exists; use its recorded manifest rather than replacing {name}')
    last_error = None
    for attempt in range(3):
        try:
            request = Request(url, headers={'User-Agent': 'SMC-Official-Source-Reconstruction/1.0'})
            with urlopen(request, timeout=90) as response:
                if urlparse(response.url).hostname not in OFFICIAL_HOSTS:
                    raise ValueError('Download redirected outside the official source hosts')
                data = response.read()
                final_url = response.url
                content_type = response.headers.get('Content-Type', '')
            if not data:
                raise ValueError('Empty official response')
            if name.endswith(('.xls', '.xlsx', '.zip')) and not data.startswith((b'PK', b'\xd0\xcf\x11\xe0')):
                raise ValueError('Expected an Excel/ZIP response, not an error page')
            digest = hashlib.sha256(data).hexdigest()
            changed = bool(spec.get('expected_sha256') and digest != spec['expected_sha256'])
            vintage = {}
            if changed:
                path.write_bytes(data)
                if not spec.get('data_vintage_id'):
                    raise ValueError(f'Source bytes changed for {name}; response retained. To prepare a separate official-data vintage, '
                                     'download to a new directory with --data-vintage <new-id>. It is not the documented historical file.')
                vintage = {'historical_sha256': spec['expected_sha256'],
                           'historical_vintage': spec.get('vintage'), 'historical_checksum_matches': False,
                           'vintage': f'Updated official-source candidate {spec["data_vintage_id"]}; verify release details with the provider'}
                print(f'{spec["id"]}: changed source retained as {spec["data_vintage_id"]}; not the historical vintage', flush=True)
            path.write_bytes(data)
            return {**spec, **vintage, 'final_url': final_url, 'retrieved_at_utc': datetime.now(timezone.utc).isoformat(),
                    'bytes': len(data), 'sha256': digest, 'content_type': content_type}
        except (OSError, TimeoutError, IncompleteRead) as exc:
            last_error = exc
            if attempt < 2:
                time.sleep(2 ** attempt)
    raise RuntimeError(f'Official download failed for {name}: {last_error}')


def download_plan(specs, destination, workers=3):
    destination = private_destination(destination)
    destination.mkdir(parents=True, exist_ok=False)
    raw = destination / 'raw'
    raw.mkdir()
    record = {'purpose': 'Private official-source reconstruction; not an accepted release',
              'downloads': {}, 'failures': {}}
    write_json(destination / 'downloads.json', record)
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = {pool.submit(fetch, spec, raw): spec['id'] for spec in specs}
        for future in as_completed(futures):
            key = futures[future]
            try:
                record['downloads'][key] = future.result()
                print(f'Downloaded {key}', flush=True)
            except Exception as exc:
                spec = next(s for s in specs if s['id'] == key)
                failure = {**spec, 'error': str(exc), 'type': type(exc).__name__,
                           'recorded_at_utc': datetime.now(timezone.utc).isoformat()}
                retained = raw / spec['filename']
                if retained.is_file():
                    failure.update(retained_response_sha256=sha256(retained), bytes=retained.stat().st_size)
                record['failures'][key] = failure
                print(f'Failed {key}: {type(exc).__name__}', flush=True)
            write_json(destination / 'downloads.json', record)
    return record


def verified_sources(manifest):
    manifest = Path(manifest)
    data = json.loads(manifest.read_text(encoding='utf-8'))
    paths = {}
    for key, record in data['downloads'].items():
        path = manifest.parent / 'raw' / record['filename']
        if sha256(path) != record['sha256']:
            raise ValueError(f'Raw source differs from its download manifest: {key}')
        paths[key] = path
    return paths, data
