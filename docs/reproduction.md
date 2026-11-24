# Execution and reproduction

Install the pinned Python 3.13 environment and run commands from the repository root, as in the [README](../README.md). Input and output trees must be separate. Choose fresh output and staging directories; the pipeline refuses to overwrite run evidence.

## Choose a workflow

| Workflow | Required material | Meaning |
|---|---|---|
| Synthetic demonstration | Installed package | Complete execution with fabricated observations |
| Hybrid demonstration | Repository's eleven public tables and two fabricated examples | Complete execution with genuine public inputs and synthetic patents/grants; no empirical Index results |
| Prepared-input construction | All 13 tables and a truthful input manifest | A new build, fitting the supplied 2023 data by default |
| Frozen-fit construction | Complete inputs and an explicit reference bundle | New observations scored with saved normalisation and weights |
| Accepted-release reproduction | Exact accepted inputs, frozen fit and immutable output evidence | Checked reproduction of the historical release |

The included eleven-table bundle is sufficient for public-subset validation. Genuine Index construction also requires authorised patents and grants. See [input preparation](input_preparation.md#the-two-additional-inputs).

## Hybrid demonstration

From the repository root, after installation:

```powershell
.\.venv\Scripts\python.exe -m smc_index.hybrid_demo --output-dir runs/hybrid-demo-01
```

The helper creates `inputs/` beside `HYBRID_DEMONSTRATION_RESULTS/` in a fresh working directory. It copies the eleven public tables and their provenance unchanged, verifies the two [fabricated examples](../examples/hybrid_demo/) against their deterministic generator, writes accurate declarations and runs full validation before the existing build and QA stages. No downloads, excluded inputs or accepted reference fit are used. It refits the supplied demonstration's 2023 observations under a separate demonstration fit ID.

The manifest uses `data_kind: hybrid_demonstration` and `synthetic: true`, meaning **contains fabricated inputs**. Each source separately declares `observed` or `synthetic`; only patents and grants may be synthetic in this workflow. Normal wholly observed and wholly synthetic validation remains separate. Table and provenance checksums, coverage and semantic checks still apply.

Every result CSV has a `result_status` column containing **HYBRID DEMONSTRATION — NOT OFFICIAL SMC INDEX RESULTS**; directories contain matching notices, and `run.json` records the hybrid status and `published_release_reproduction: false`. Numerical calculations are unchanged. Composite scores, PCA weights and rankings are demonstration artefacts, with no empirical interpretation. Authorised real patents and grants are required for genuine construction; the fully synthetic demo and accepted historical reproduction remain separate workflows.

## Run the pipeline

After copying the bundle and supplying the two missing tables and source declarations:

```powershell
.\.venv\Scripts\python.exe -m smc_index validate --inputs private_inputs/my-run
.\.venv\Scripts\python.exe -m smc_index build --inputs private_inputs/my-run --output-dir runs/my-run --fit-id my-2023-fit-v1
```

The default estimates the 2023 reference distributions, correlation screening and PCA weights, then scores 2020–2023 and runs QA. Give each completed input set a data-release ID and each newly fitted model a distinct fit ID. Fixing the reference year does not freeze revised data or fitted parameters.

For separate stages, use the same complete input root:

```powershell
.\.venv\Scripts\python.exe scripts/01_build_indicators.py --inputs private_inputs/my-run --output-dir runs/stages-01
.\.venv\Scripts\python.exe scripts/02_construct_index.py --inputs private_inputs/my-run --output-dir runs/stages-01 --fit-id my-2023-fit-v1
.\.venv\Scripts\python.exe scripts/03_qa_validation.py --output-dir runs/stages-01
```

Stage 1 validates inputs, constructs the annual indicator panel and records coverage and fingerprints. Stage 2 verifies those inputs, configuration and panel before scoring. Stage 3 produces QA and sensitivity results. The combined `build` command also writes `run.json`.

## Outputs and interpretation

The [output contract](../smc_index/resources/output_contract.json) specifies exact score CSV column names, ordering and types. The separately maintained dashboard consumes these files.

| File within a run | Key | Contents |
|---|---|---|
| `indicators_panel.csv` | `lad_code, indicator_name, year` | Annual source-reader values for the 16 scored measures, including available source-year tails |
| `index_scores/la.csv` | `area_code, period` | LA headline score, equal-dimension alternative, four dimension scores, 16 percentiles and rank |
| `index_scores/mca.csv` | `area_code, period` | Population-weighted combined-authority results |
| `index_scores/itl3.csv` | `area_code, period` | Population-weighted ITL3 results |
| `index_scores/itl1.csv` | `area_code, period` | Population-weighted ITL1 results |
| `qa/pca_weights.csv` | `indicator_name` | Non-negative fitted weights summing to one |
| `qa/correlation_screening_flags.csv` | `indicator_a, indicator_b` | Pairs above the absolute Pearson correlation threshold of 0.85; header-only is valid |
| `endpoint_coverage.json` | Indicator/period coverage records | Stale or absent endpoints, separate from the moving-average fallback |
| `run.json` | Run metadata | Data-release ID, fit ID, fit mode, scoring years and reproduction status |

CSV files are UTF-8. Annual panel values are not transformed percentiles. Missing published percentiles remain blank even where composite calculations use scoring-year mean imputation. Regional percentile columns average available LA percentiles independently. Scores are not stretched to force endpoints of zero and 100; rank 1 is the highest headline score, with minimum ranks for ties. See [methodology](methodology.md) for units, directions and limitations.

The accepted release has 361 LA, 16 MCA, 182 ITL3 and 12 ITL1 rows per year, giving 1,444 LA rows over four years. These are release-specific counts. Synthetic geography has different regional counts; the demo writes under `SYNTHETIC_RESULTS` and includes a conspicuous marker. Never interpret synthetic outputs as research results.

## Save and apply a frozen fit

Use a completed run and the same data-release ID declared in its input manifest. The destination must be new:

```powershell
.\.venv\Scripts\python.exe -m smc_index prepare-fit --output-dir runs/my-run --destination reference_fits/my-2023-fit-v1 --fit-id my-2023-fit-v1 --data-release-id my-complete-inputs-v1
.\.venv\Scripts\python.exe -m smc_index build --inputs private_inputs/my-run --output-dir runs/frozen-01 --fit-id my-2023-fit-v1 --reference-bundle reference_fits/my-2023-fit-v1
```

The bundle stores reference distributions, configuration, weights, diagnostics and provenance. It can contain restricted derived information and requires controlled storage. Frozen scoring loads the named bundle without estimating new PCA weights. QA uses its saved model; current correlations are descriptive. Revised fits need new IDs. The reserved `smc-2023-v1` ID requires the exact accepted bundle and cannot identify a refit.

## Reproduce the accepted historical release

The [accepted release manifest](../smc_index/resources/releases/accepted-2020-2023.json) contains fingerprints and identifiers, rather than observations or fitted distributions:

- Data release: `smc-2020-2023-3975c4b`.
- Source/output commit: `3975c4b1bb6e580f8dd8dd706839f2edb3046f7b`.
- Frozen fit: `smc-2023-v1`, reference year 2023.

The historical manifest retains its original input paths. Verification and scoring accept those original locations or the current `ons_sources/` and `geo_sources/` locations without changing the required fingerprints. If both copies are present, both operations use the current location.

Obtain authorised external access to all exact accepted inputs, the immutable original outputs including the indicator panel, and the controlled fit bundle. The paths below are illustrative external directories; they must contain that evidence.

```powershell
.\.venv\Scripts\python.exe -m smc_index verify-release --inputs ../authorised-accepted-inputs --expected-outputs ../authorised-accepted-outputs
.\.venv\Scripts\python.exe -m smc_index reproduce --inputs ../authorised-accepted-inputs --expected-outputs ../authorised-accepted-outputs --reference-bundle ../controlled-accepted-fit --output-dir ../accepted-reproduction-01
```

Reproduction checks all 13 input fingerprints, configuration, the fit manifest and payload hashes, and accepted output evidence. It compares the 16-indicator panel, every LA and regional score/percentile/rank, weights and screening flags. Numeric comparison uses absolute tolerance `1e-10` and zero relative tolerance; keys, labels, missingness and ranks must agree exactly. Two unscored contextual series are excluded from the panel comparison. Raw-byte and CRLF-normalised content comparisons are distinct.

Missing evidence causes failure; expected outputs are never regenerated to obtain a pass. A synthetic demo, a valid public bundle, or a new build using revised official inputs does not establish accepted-release reproduction. Applying the accepted frozen fit to different inputs is also a separate, newly identified run. Source/software origin identifiers are retained in [software provenance](../config/source_provenance.json); runtime execution does not require the original Git history.

## Verification

```powershell
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe -m pytest -q tests
.\.venv\Scripts\python.exe -m smc_index.public_sources validate-assembly --inputs data/public_inputs/official-20261122
```

The automated tests use fabricated offline fixtures for calculations, source preparation and integrity checks. Live acquisition is a separate operation: follow the [download workflow](input_preparation.md#download-and-prepare-official-sources), retain raw responses and command exit codes, and inspect the acquisition and validation records. Exact historical downloads require matching catalogue hashes; revised bytes require an explicit new vintage. A passing test or validation does not establish redistribution permission.
