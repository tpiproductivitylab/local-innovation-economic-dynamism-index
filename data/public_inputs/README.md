# Prepared public inputs

[official-20261122](official-20261122/) is the sole public input bundle: **eleven tables**, comprising nine official-source statistics and two unchanged project geographical lookups. The [input manifest](official-20261122/input_manifest.json) and `provenance/` records contain source vintages, retrieval dates and table/evidence checksums. Raw workbooks are not bundled.

Run `python -m smc_index.public_sources validate-assembly --inputs data/public_inputs/official-20261122` from the repository root after installation. Full Index construction also requires separately supplied Orbis patents and GtR grants.

The separate [hybrid demonstration](../../docs/reproduction.md#hybrid-demonstration) combines copies of these tables with fabricated patents and grants. It produces labelled, non-official demonstration results; no synthetic observations are added to this bundle.

See [data sources and preparation](../../docs/input_preparation.md), [source attribution and licensing](../../docs/data_licensing.md) and [run instructions](../../README.md#use-the-prepared-public-inputs). All eleven tables, including both geographical lookups, are included for private release-candidate review. Public redistribution remains subject to final source-data and institutional confirmation.
