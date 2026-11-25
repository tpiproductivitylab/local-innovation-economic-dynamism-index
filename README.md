# SMC Local Innovation and Economic Dynamism Index

Research software for measuring local innovation and economic dynamism across UK local authorities. The Index combines **16 indicators in four dimensions**, produces annual scores for **2020–2023**, and uses **2023 as its fixed reference year**. Regional results cover combined authorities, ITL3 and ITL1 areas.

This repository contains the calculation and source-preparation code, **eleven prepared input tables**, provenance records and synthetic examples. **Full construction with real data requires users to supply two further tables: Orbis IP patents and UKRI Gateway to Research (GtR) grants.** Neither is included.

## Install

Requires **Python 3.13**; the pinned environment has been tested on Windows with Python 3.13.6. Run commands from the repository root:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-lock.txt .
```

On macOS/Linux, replace `.\.venv\Scripts\python.exe` with `.venv/bin/python`. Those platforms have not been independently verified.

## Run the synthetic example

```powershell
.\.venv\Scripts\python.exe -m smc_index demo --output-dir runs/demo-01
```

This runs the complete pipeline on fabricated observations and labels the results synthetic. It does not reproduce published scores. Choose a fresh output directory for each run.

## Run the hybrid demonstration

```powershell
.\.venv\Scripts\python.exe -m smc_index.hybrid_demo --output-dir runs/hybrid-demo-01
```

This combines the eleven genuine public-source tables (including two geographical lookups) with [entirely fabricated patents and grants](examples/hybrid_demo/), validates all 13 inputs and runs the complete calculation. It needs no excluded data or downloads. Choose a fresh output directory.

Results appear in `runs/hybrid-demo-01/HYBRID_DEMONSTRATION_RESULTS/`. CSVs carry a `result_status` column: **HYBRID DEMONSTRATION — NOT OFFICIAL SMC INDEX RESULTS**. Its composite scores, PCA weights and rankings are not valid empirical results and must not be interpreted as the published Index. The fabricated counts are not statistically representative of innovation activity. Genuine Index construction requires authorised real patents and grants. This example is separate from the fully synthetic demo and accepted historical release.

## Use the prepared public inputs

The sole public input bundle is [data/public_inputs/official-20261122](data/public_inputs/official-20261122/). It contains nine official-source statistical tables and two project-supplied geographical lookups, with table hashes and provenance in [input_manifest.json](data/public_inputs/official-20261122/input_manifest.json).

William Sarsfield has confirmed the original ONS sources for the supplied 2025 membership mapping: the [April 2025 LAD / January 2025 ITL lookup](https://geoportal.statistics.gov.uk/datasets/6b9e75300d464335a4164b3da52f5ba1/explore) and [May 2025 LAD / Combined Authority lookup](https://geoportal.statistics.gov.uk/datasets/ba77701e67bd4f3e80a97fb9a5fd4885/explore).

Check the eleven included tables:

```powershell
.\.venv\Scripts\python.exe -m smc_index.public_sources validate-assembly --inputs data/public_inputs/official-20261122
```

For full construction, copy the bundle to a working input directory:

```powershell
New-Item -ItemType Directory -Force private_inputs | Out-Null
Copy-Item -Recurse -LiteralPath data/public_inputs/official-20261122 -Destination private_inputs/my-run
```

Supply these two authorised tables within `private_inputs/my-run`:

- `patent_sources/orbis_ip_patents_lad_year.csv`
- `grant_sources/gtr_all_projects_fractional_participant_grants_lad_year.csv`

Add their actual source and coverage declarations to `input_manifest.json`, following [input preparation](docs/input_preparation.md#the-two-additional-inputs). Then run:

```powershell
.\.venv\Scripts\python.exe -m smc_index validate --inputs private_inputs/my-run
.\.venv\Scripts\python.exe -m smc_index build --inputs private_inputs/my-run --output-dir runs/my-run --fit-id my-2023-fit-v1
```

The default build fits normalisation and PCA to the supplied 2023 observations and applies that fit to 2020–2023. The official-source reconstruction can differ from the original accepted historical release because of source vintages, boundary treatment and numerical precision. Original accepted scores and the frozen `smc-2023-v1` fit are separate, externally controlled material; exact reproduction requires those records and the original inputs.

## Documentation

| Guide | Contents |
|---|---|
| [Methodology](docs/methodology.md) | Indicators, temporal treatment, normalisation, weighting and geography |
| [Data sources and preparation](docs/input_preparation.md) | Official downloads, input requirements, provenance and limitations |
| [Execution and reproduction](docs/reproduction.md) | Pipeline stages, frozen fits, output interpretation and validation |
| [Data licensing and availability](docs/data_licensing.md) | Licence terms, attribution and excluded material |

The machine-readable [input contracts](smc_index/resources/input_contracts.json), [output contract](smc_index/resources/output_contract.json) and [source catalogue](smc_index/resources/source_catalogue.json) provide the detailed specifications. Legacy TPI reader names in the indicator configuration are provenance labels; no private TPI library is required. Dashboard application code is maintained separately.

## Licensing and checks

The code is owned by **The University of Manchester**. **TPI Data Lab** remains the research team responsible for the project. MIT is the [proposed software licence](LICENSE), subject to the required institutional approval; the corrected copyright notice and proposed licence text require review before public release. The eleven-table package is included for private release-candidate review; public redistribution remains subject to final source-data and institutional confirmation. ONS, Nomis and NISRA source terms, geographical lookup provenance and attribution are recorded in the licensing guide.

```powershell
.\.venv\Scripts\python.exe -m pytest -q tests
.\.venv\Scripts\python.exe tools/scan_release.py
.\.venv\Scripts\python.exe tools/scan_release.py --staged
```

See [Contributing](CONTRIBUTING.md) for release checks and [Authors](AUTHORS.md) for software attribution.
