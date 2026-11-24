"""Explicit public refresh into a new staging directory, never scoring inputs."""
from datetime import date, datetime, timezone
import hashlib
import json
from pathlib import Path

from . import nomis_aps
from . import nisra_extract


def refresh(source, staging, geography=None, raw_directory=None, extraction_date=None):
    staging = Path(staging)
    staging.mkdir(parents=True, exist_ok=False)
    records = {'purpose': 'Unapproved source-refresh staging; not an accepted release',
               'data_kind': 'observed',
               'extracted_at': datetime.now(timezone.utc).isoformat(), 'source': source,
               'redistribution': 'Awaiting approval; a public endpoint is not a redistribution clearance'}
    if source == 'nomis':
        if geography is None:
            raise ValueError('Nomis refresh requires --geography with the 350 real GB LAD codes')
        raw = staging / 'raw'
        raw.mkdir()
        responses = []
        original = nomis_aps._read_url

        def capture(url, **kwargs):
            data = original(url, **kwargs)
            path = raw / f'response-{len(responses):03d}.bin'
            path.write_bytes(data)
            responses.append({'url': url, 'path': path.name, 'sha256': hashlib.sha256(data).hexdigest()})
            return data

        try:
            nomis_aps._read_url = capture
            frame, metadata = nomis_aps.download_aps_snapshot(nomis_aps.read_gb_lad_codes(Path(geography)))
        finally:
            nomis_aps._read_url = original
        path = staging / 'nomis_aps_gb_2017_2023.csv'
        frame.to_csv(path, index=False, lineterminator='\n')
        records.update({'metadata': metadata, 'responses': responses, 'snapshot_sha256': hashlib.sha256(path.read_bytes()).hexdigest()})
    elif source == 'nisra':
        if raw_directory is None:
            raw = staging / 'raw'
            nisra_extract.download_sources(raw)
        else:
            raw = Path(raw_directory)
        day = extraction_date or date.today().isoformat()
        frame = nisra_extract.extract_snapshot(raw, day)
        path = staging / 'nisra_lfs_ni_2017_2023.csv'
        frame.to_csv(path, index=False, lineterminator='\n')
        records['metadata'] = nisra_extract.build_metadata(frame, raw, path, day)
    else:
        raise ValueError(f'Unsupported source refresh: {source}')
    records['snapshot_sha256'] = hashlib.sha256(path.read_bytes()).hexdigest()
    records['raw_directory'] = str(raw.resolve())
    (staging / 'acquisition.json').write_text(json.dumps(records, indent=2) + '\n', encoding='utf-8')
    return records
