# Data sources and input preparation

The canonical bundle is [data/public_inputs/official-20261122](../data/public_inputs/official-20261122/), identified as `official-public-20261122-packaged`. It supplies **eleven tables**: nine independently prepared statistics and two unchanged project lookups. Patents and grants must be supplied separately. Its [manifest](../data/public_inputs/official-20261122/input_manifest.json) records table and provenance hashes, source vintages and retrieval dates; the adjacent `provenance/` records retain source URLs, raw hashes and conversion evidence.

## Required tables

Paths are relative to an input root. The years below are required source eligibility ranges for the configured calculation, rather than a promise that every measure is observed in every area-year.

| Contract ID | CSV path | Required years | Source |
|---|---|---|---|
| `business` | `ons_sources/business_demography.csv` | 2018–2023 | [ONS Business Demography](https://www.ons.gov.uk/businessindustryandtrade/business/activitysizeandlocation/datasets/businessdemographyreferencetable) |
| `business_2017` | `ons_sources/business_demography_active_business_2017_2023_lad.csv` | 2017 | ONS Business Demography, Table 3.1b |
| `productivity` | `ons_sources/labour_productivity_la.csv` | 2010–2023 | [ONS LA productivity](https://www.ons.gov.uk/employmentandlabourmarket/peopleinwork/labourproductivity/datasets/subregionalproductivitylabourproductivityindicesbylocalauthoritydistrict) |
| `earnings` | `ons_sources/nominal_wages.csv` | 2015–2023 | [ONS workplace ASHE Table 7](https://www.ons.gov.uk/employmentandlabourmarket/peopleinwork/earningsandworkinghours/datasets/placeofworkbylocalauthorityashetable7), [NISRA workplace ASHE](https://www.nisra.gov.uk/publications/ni-geographies-place-work-and-place-residence) |
| `population` | `ons_sources/population_estimates.csv` | 2016–2023 | [ONS UK mid-year estimates](https://www.ons.gov.uk/peoplepopulationandcommunity/populationandmigration/populationestimates/datasets/populationestimatesforukenglandandwalesscotlandandnorthernireland) |
| `housing` | `ons_sources/housebuilding_completions.csv` | 2016–2023 | [ONS LA housebuilding](https://www.ons.gov.uk/peoplepopulationandcommunity/housing/datasets/housebuildingukpermanentdwellingsstartedandcompletedbylocalauthority) |
| `migration` | `ons_sources/mye_components_uk_2011_2024.csv` | 2012–2023 | ONS UK mid-year estimates, MYEB3 |
| `nomis` | `ons_sources/nomis_aps_gb_2017_2023.csv` | 2017–2023 | [ONS APS via Nomis](https://www.nomisweb.co.uk/datasets/apsnew), NM_17_5 |
| `nisra` | `nisra_sources/nisra_lfs_ni_2017_2023.csv` | 2017–2023 | [NISRA LFS LGD tables](https://www.nisra.gov.uk/publications/labour-force-survey-tables-local-government-districts-2009-2025), annual workbooks |
| `geography` | `geo_sources/ITL_dict_2023.csv` | Lookup | Supplied 2023 LAD / 2021 ITL dictionary |
| `memberships` | `geo_sources/itlmapping_2025.csv` | Lookup | Supplied 2025 LAD / ITL / MCA memberships |
| `patents` | `patent_sources/orbis_ip_patents_lad_year.csv` | 2017–2022 | [Moody's Orbis IP](https://www.moodys.com/web/en/us/capabilities/company-reference-data/orbis.html); excluded |
| `grants` | `grant_sources/gtr_all_projects_fractional_participant_grants_lad_year.csv` | 2018–2023 | [UKRI Gateway to Research](https://gtr.ukri.org/); excluded |

The executable [input contracts](../smc_index/resources/input_contracts.json) specify every required column, type, unit, nullable field, unique key, year convention and geographical domain. Optional historical columns and ranges in those contracts describe the accepted exports; the public bundle need not contain unused fields or older history. Statistical inputs are grouped under `ons_sources/` and `nisra_sources/`; project lookups are under `geo_sources/`. No private TPI package is required.

Use UTF-8 CSV with headers, string geography codes and unique keys. Date fields use `YYYY-12-31` source-year labels; population still represents mid-year estimates. Preserve blank nullable values and source flags. Unknown coverage must not become zero. Patent and grant tables require assessed, complete LAD-year scaffolds, including genuine zero activity.

## Download and prepare official sources

Install the package as in the [README](../README.md). Use fresh staging destinations and preserve raw acquisition trees with the resulting input release.

```powershell
.\.venv\Scripts\python.exe -m smc_index.public_sources list
.\.venv\Scripts\python.exe -m smc_index.public_sources download --destination staging/official-01
.\.venv\Scripts\python.exe -m smc_index.public_sources prepare --manifest staging/official-01/downloads.json --destination staging/prepared-01 --split-recast-2021
.\.venv\Scripts\python.exe -m smc_index refresh nomis --geography staging/prepared-01/geo_sources/ITL_dict_2023.csv --staging-dir staging/nomis-01
.\.venv\Scripts\python.exe -m smc_index refresh nisra --staging-dir staging/nisra-01
.\.venv\Scripts\python.exe -m smc_index.public_sources assemble --prepared staging/prepared-01 --nomis staging/nomis-01 --nisra staging/nisra-01 --destination staging/assembled-01 --data-release-id my-official-inputs-v1
.\.venv\Scripts\python.exe -m smc_index.public_sources validate-assembly --inputs staging/assembled-01
```

The default download profile selects 30 historical sources, including 20 earnings archives. [The source catalogue](../smc_index/resources/source_catalogue.json) retains exact URLs, editions and historical SHA-256 values. `downloads.json` records original/final URLs, retrieval time, bytes and actual hashes; raw responses remain unmodified. `prepare` checks those records and produces seven statistical tables plus two official lookup candidates. Nomis and NISRA provide the other two statistical tables.

Without `--split-recast-2021`, the original 2017 business source leaves two split-area denominators unresolved, and complete preparation exits with status 2 while preserving diagnostic outputs. The option explicitly uses later published 2017 counts for those two areas; it is also the treatment in the bundled data.

Assembly verifies tables, preparation records and acquisition evidence before generating an observed-data manifest. Its default output contains nine statistical tables and lists geography, memberships, patents and grants as missing. `--include-lookup-candidates` explicitly includes the official lookup candidates, whose London classification and display names differ from the supplied membership lookup. It does not establish equivalence or permission to publish them. To reproduce the packaged geographical treatment, use the supplied lookups with their own declarations and provenance.

`--ids` selects download catalogue IDs; repeated `prepare --manifest` arguments combine separate downloads. `--sources` selects preparation outputs, although the three official lookup responses are still required by that entry point. Existing destinations are refused. Source failures and changed layouts require inspection; no automatic substitution supplies newer data.

### Revised source vintages

Downloads have no calendar restriction. A changed historical checksum is retained and reported. To prepare revised official bytes, assign an explicit new vintage in a separate directory:

```powershell
.\.venv\Scripts\python.exe -m smc_index.public_sources download --destination staging/updated-01 --data-vintage my-official-update-v1
.\.venv\Scripts\python.exe -m smc_index.public_sources prepare --manifest staging/updated-01/downloads.json --destination staging/updated-prepared-01 --split-recast-2021 --data-vintage my-official-update-v1
```

The records retain actual and historical hashes, original vintage and new identifier. Confirm the provider's release details before using revised data. A mutable URL cannot guarantee retrieval of the historical bytes. A new source vintage neither overwrites the bundled inputs nor changes the configured scoring period or reference year.

## Statistical preparation rules

### Business Demography

The converter uses the 2021 edition for 2018 and the 2023 edition for 2019–2023. Lettered `Table 1.1`, `2.1`, `3.1` and `7.1` sheets supply births, deaths, active enterprises and employment-based high-growth enterprises. High-growth enterprises have at least ten employees at the start of a three-year period and average annual employment growth above 20%. Counts retain source rounding to base five. Rates are births/active × 100, deaths/active × 100 and high-growth/**all active enterprises** × 1,000. Density is active enterprises/same-year all-age MYEB3 population × 10,000.

Complete predecessor counts are added using official code history, including successor-authority preparation. For 2017, the source is `businessdemographyexceltables2017.xlsx`, `Table 3.1b`. Fife and Perth and Kinross require the explicit 2021-edition recast because the original source does not resolve their boundary splits. This is a source-vintage choice, not an estimated population allocation. The original historical Scottish density denominator vintage and rate-export precision are not fully established; independently prepared values can differ from accepted inputs.

### Productivity and earnings

Productivity uses the **19 June 2025** ONS workbook: `A3` for smoothed current-price GVA per hour, `B3` for GVA per filled job, and the hours/jobs sheets for retained fields, covering 2002–2023. The scored field is `nominal_gvab_hour_smoothed`, in GBP/hour. The package performs no additional smoothing or deflation.

Earnings use annual 2015–2024 ONS/NISRA workplace archives: all-sex, full-time **median gross weekly pay**, in nominal GBP. ONS uses revised `Table 7.1a` editions through 2023 and the provisional 2024 edition. NISRA uses the corresponding workplace LGD full-time blocks; explicit NI values replace ONS NI rows. The converter records source sheets, excluded non-domain codes and counts, and suppression. Residence-based pay, means and annual earnings are different measures.

Predecessor medians are never added or averaged. Historical earnings backcasts across changed boundaries are not reconstructed. Some slopes therefore use fewer years or remain missing, invoking the documented scoring-year mean imputation. The public table omits older unused history and the accepted export's unused real-pay column. Later NI 2024 revisions lie outside the scoring period.

### Population, migration and housing

The **26 September 2025** ONS Mid-2011 to mid-2024 workbook, `myebtablesuk20112024.xlsx`, sheet `MYEB3`, supplies all-age population for 2011–2024 and signed components for 2012–2024 on April 2023 LA boundaries. Headers are on the second row. The population table omits older 1991–2010 history and unused age/sex fields. Keep constituent-country ONS/NRS/NISRA source acknowledgements.

Migration fields `internal_net`, `international_net` and matching `population` remain counts in persons. Readers divide each signed flow by its own year's population × 1,000. Housing uses the financial-year-ending-March-2026 ONS edition, sheet `UK_Completions`; a financial year is labelled by its ending year. `[low]` means fewer than five dwellings and maps to zero, `[x]` remains missing, and `[r]` is a revision flag. Other published housing counts are rounded to the nearest ten. The reader divides completions by same-year all-age population × 1,000 before MA5.

### GB and NI labour

Nomis uses APS dataset **NM_17_5**, measure **20599**, annual January–December periods 2017–2023 and 350 GB LADs: 296 English, 32 Scottish and 22 Welsh. The complete table has 14,700 rows. The [Nomis API guide](https://www.nomisweb.co.uk/api/v01/help) describes source access.

| Variable | Measure |
|---|---|
| `45` | Employment rate, ages 16–64 |
| `202` | Part-time share of employment, ages 16–64 |
| `1207` | Employment rate, ages 16–24 |
| `111` | Economic inactivity rate, ages 16–64 |
| `290` / `1902` | NVQ4+ through 2021 / RQF4+ from 2022, ages 16–64 |

Only status `A` contributes numeric indicator values; `B/F/Q` remain missing. Preserve confidence and status metadata. Downloads retain raw responses, request URLs, dataset revisions and checksums. The packaged retrieval date is **22 November 2026**; later queries can revise historical values.

NISRA uses 11 named workbooks to produce 385 rows: 11 councils × seven years × five measures. [The extraction specifications](../smc_index/nisra_extract.py) retain exact URLs, publication dates, filenames, sheets and cells. Annual LGD sheets supply employment, activity and qualifications; inactivity is 100 minus activity. Part-time uses table `1.4`; youth uses the 2019 `Age` blocks, `TblLFS999` and 2023 table `1.10`.

Preserve unavailable 2017 part-time and 2022 youth observations. Published shaded small-sample estimates stay numeric with reliability flags. Both GB and NI qualifications retain the unadjusted 2022 NVQ/RQF break. NI 2020 part-time retains its earlier survey-weight vintage. The packaged NISRA extraction date is **22 November 2026**.

For offline NISRA extraction, retain the filenames in `SOURCE_SPECS` and use the actual extraction date:

```powershell
.\.venv\Scripts\python.exe -m smc_index refresh nisra --raw-directory private_inputs/nisra-workbooks --staging-dir staging/nisra-offline-01 --extraction-date 2026-11-24
```

## Geographical provenance

`geography` is a long-format **2023 LAD / 2021 ITL** dictionary with 1,091 rows. `memberships` is a **2025** LA/ITL/MCA lookup with 362 rows and 361 unique LAs. Its ten columns include ITL2 metadata. Preserve distinct memberships and blank MCA code/name pairs.

**William Sarsfield supplied the updated membership mapping on 8 September 2026**, including Sheffield and Barnsley codes. The packaged `geo_sources/itlmapping_2025.csv` is byte-identical to that supplied mapping, with SHA-256 `1e67b6b73dd6cd096ef14a36b63e9051e8270db60f06b5f69a017514cf8e2397`. Both supplied lookups are included for private release-candidate review; public redistribution remains subject to final confirmation. Exact original official download versions are not recorded in this repository.

The catalogue identifies official LAD23/ITL21, LAD25/ITL25, LAD25/CAUTH25 and code-history services. These support independently prepared candidates, but the supplied membership lookup includes London classification and display conventions that differ from the official candidates. Use the [documented geographical treatment](methodology.md#geography-and-aggregation), including the Barnsley/Sheffield bridges and both North Ayrshire memberships. A current official lookup is not an interchangeable replacement.

Probable ONS sources for the supplied 2025 mapping are the [April 2025 LAD / January 2025 ITL lookup](https://www.data.gov.uk/dataset/290ca0ac-dc62-4b9a-a5f3-6065e46d7138/local-authority-district-april-2025-to-lau1-to-itl3-to-itl2-to-itl1-january-2025-lookup-in-the-) and [May 2025 LAD / Combined Authority lookup](https://www.data.gov.uk/dataset/b41b9490-ff42-42e6-a12d-60bc4672c10f/local-authority-district-to-combined-authority-may-2025-lookup-in-en). The [April 2023 LAD / January 2021 ITL lookup](https://www.data.gov.uk/dataset/e3a0a920-d0e0-49c0-b030-9db882eca78f/local-authority-district-april-2023-to-lau1-to-itl3-to-itl2-to-itl1-january-2021-lookup-in-the-) is a possible historical source for the older dictionary. These identifications await William's confirmation; they do not establish his original preparation steps or exact downloaded editions. See [geographical attribution and terms](data_licensing.md#geographical-lookups).

## The two additional inputs

For a software demonstration without these real inputs, use the separate [hybrid workflow](reproduction.md#hybrid-demonstration). Its two fabricated tables remain under `examples/`; the official bundle is unchanged. The instructions below concern genuine observed inputs.

Copy the eleven-table bundle as shown in the [README](../README.md#use-the-prepared-public-inputs), then add the two CSVs below. Under `sources` in the working `input_manifest.json`, add `patents` and `grants` declarations with their actual `source_vintage` and `preparation_evidence`. Copy structural fields (`counting_unit`, `year_basis`, `geography`, `column_units`) from the corresponding contracts. Set `data_kind` to `observed`; keep the overall `synthetic` value false. Declare `coverage: complete_for_declared_domain` only after assessing the required LAD-year domain. Assign a distinct data-release ID to the completed input set and retain the eleven existing source records and hashes.

### Patents

Required fields are `lad_code`, integer priority `year` and non-negative `fractional_patents`, for 2017–2022. The unit is **fractional patent publications**, identified by `publication_number`, allocated through applicant/company locations. It is not a family or invention count. The retained mapping vintage is the [February 2026 ONS Postcode Directory](https://www.data.gov.uk/dataset/23019134-41b6-4538-b055-28654b491d08/ons-postcode-directory-february-2026-for-the-uk).

Obtain authorised Orbis access and applicable export/derived-data permissions. The package consumes allocated LAD-year counts; it supplies no Orbis downloader, original applicant-link extract or complete weighting/location workflow. Do not infer an allocation formula from the target schema. Active-enterprise denominators use the additional 2017 table and the main business table for 2018–2022.

### Grants

Required fields are `lad_code`, integer project-start `year` and non-negative `fractional_grants`, for 2018–2023. The unit is **fractional project-participant counts**, rather than expenditure or whole awards at every partner.

The retained processing account selects `INCOME_ACTUAL` participant rows with valid `project_id` and `start_cy`, assigns each row `1 / project participant count`, and sums UK organisation shares by LAD and start year. The original RDS, query, participant universe, deduplication and location-conversion workflow are unavailable. No GtR extractor is supplied, and equivalence between that historical extract and current public fields is unresolved.

GtR is a public UKRI source; commercial restriction is not inferred. Official routes include [using GtR data](https://gtr.ukri.org/find-research-and-innovation/using-data-from-gtr), [bulk downloads](https://gtr.ukri.org/find-research-and-innovation/bulk-download) and [API guidance](https://gtr.ukri.org/find-research-and-innovation/accessing-the-gtr-api). A search CSV is limited to the first 10,000 results. Check current provider guidance before acquiring a new snapshot; public access alone does not recreate or clear the project's allocation table.

## Manifests and validation

Use real preparation records for observed data; the [synthetic manifest](../examples/input_manifest.synthetic.json) belongs only to fabricated examples. Each source declares units, year basis, geography, vintage, coverage and preparation evidence. Bundle/assembly records pin table and provenance bytes. Validation rejects inconsistent synthetic declarations, known demo markers and changed evidence hashes; it cannot infer authenticity or permission from numbers alone.

```powershell
.\.venv\Scripts\python.exe -m smc_index validate-table --source grants --file private_inputs/my-run/grant_sources/gtr_all_projects_fractional_participant_grants_lad_year.csv
.\.venv\Scripts\python.exe -m smc_index validate --inputs private_inputs/my-run
```

`validate-table` checks one table's schema, types, keys and year fields. `validate-assembly` checks the public subset and its evidence. Full `validate` requires all 13 tables, semantic declarations, source coverage, geography and cross-table denominators. A passing schema or subset check does not establish a complete build or exact accepted-release reproduction. Preserve raw evidence and immutable release IDs; see [execution and reproduction](reproduction.md) and [data licensing](data_licensing.md).
