# Contributing

Keep calculation changes separate from data preparation and packaging. Changes to indicator definitions, the fixed 2023 reference year, normalisation, PCA, missing-data rules or geographical aggregation require methodological review. Identify input releases, fitted models and software versions separately.

Use synthetic fixtures for public tests. Keep real Orbis records, unapproved grant extracts, controlled reference distributions, private run outputs, credentials and personal paths out of release content. Use fresh output directories and preserve immutable expected evidence.

## Release checks

After installation, run:

```powershell
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe -m pytest -q tests
.\.venv\Scripts\python.exe -m smc_index.public_sources validate-assembly --inputs data/public_inputs/official-20261122
.\.venv\Scripts\python.exe tools/scan_release.py
.\.venv\Scripts\python.exe tools/scan_release.py --staged
git status --short
```

Update `release_allowlist.json` only for intended, reviewed files, then stage them before the mandatory `--staged` scan. It verifies the exact Git index paths and bytes. The working-content scan checks allowlisted files only, so inspect unexpected untracked files separately. Preserve bundle CSV bytes and their manifest checksums; `.gitattributes` prevents CSV newline conversion. Do not change expected hashes to conceal unintended data changes or weaken the scanner.

Confirm local documentation links and repeat the synthetic demo in a fresh destination. Retain the [software and source-data licence notices](docs/data_licensing.md) in each release. Tests and scans do not establish rights to additional material.
