# Index methodology

The SMC Local Innovation and Economic Dynamism Index measures relative local economic dynamism using 16 indicators across four dimensions. Scores cover 2020–2023. The fixed reference year is 2023; a default build estimates its reference distributions and PCA weights from the supplied 2023 data. Applying a saved reference bundle instead holds those fitted parameters fixed.

The [indicator configuration](../smc_index/resources/indicator_config.csv) defines the scored measures, directions and source eligibility. Its two provisional Data City location quotients are contextual and are excluded from construction.

## Indicators and temporal treatment

MA3 and MA5 denote three- and five-year moving averages. Slopes are ordinary least squares regressions of annual levels on calendar year, using available observations from the stated start year through the scoring year.

| Dimension | Indicator | Annual measure | Treatment | Direction |
|---|---|---|---|---|
| Business Dynamism | `firm_entry_rate` | Births per 100 active enterprises | MA3, from 2018 | Higher |
| Business Dynamism | `firm_exit_rate` | Deaths per 100 active enterprises | MA3, from 2018 | Higher |
| Business Dynamism | `high_growth_firm_rate` | High-growth enterprises per 1,000 active enterprises | MA3, from 2018 | Higher |
| Business Dynamism | `business_density_growth` | Active enterprises per 10,000 residents | Slope, from 2018 | Higher |
| Business Dynamism | `gva_hour_growth` | Smoothed nominal GVA per hour, GBP | Slope, from 2010 | Higher |
| Labour Market Fluidity | `employment_rate` | Employment rate, ages 16–64, % | MA3, from 2017 | Higher |
| Labour Market Fluidity | `part_time_employment_share` | Part-time share of employment, ages 16–64, % | MA3, from 2017 | Lower |
| Labour Market Fluidity | `youth_employment_rate` | Employment rate, ages 16–24, % | MA3, from 2017 | Higher |
| Labour Market Fluidity | `l4_quals_trend` | Level 4+ qualifications, ages 16–64, % | Slope, from 2017 | Higher |
| Labour Market Fluidity | `econ_inactivity_trend` | Inactivity rate, ages 16–64, % | Slope, from 2017 | Lower |
| Innovation and Knowledge | `patents_per_1000_firms` | Fractional patent publications per 1,000 active enterprises | MA3 through the preceding year, from 2017 | Higher |
| Innovation and Knowledge | `innovation_grants_per_1000_firms` | Fractional project-participant counts per 1,000 active enterprises | MA3, from 2018 | Higher |
| Housing, Earnings and Population Mobility | `housing_completions_per_1000` | Completed dwellings per 1,000 residents | MA5, from 2016 | Higher |
| Housing, Earnings and Population Mobility | `median_earnings_growth` | Full-time workplace median weekly pay, nominal GBP | Slope, from 2015 | Higher |
| Housing, Earnings and Population Mobility | `net_internal_migration_rate` | Net internal migration per 1,000 residents | MA3, from 2012 | Higher |
| Housing, Earnings and Population Mobility | `net_international_migration_rate` | Net international migration per 1,000 residents | MA3, from 2012 | Higher |

Moving averages use available values in the window ending at each area's latest available observation at or before the cutoff. They can therefore use fewer observations or a stale endpoint. Slopes require at least two distinct observed years. Patent observations stop at priority year 2022; a complete 2023 window uses 2020–2022. Configuration determines the scoring period; extra source-year rows do not enable later scores. `endpoint_coverage.json` reports source freshness separately.

The indicators named density, productivity and earnings “growth” are slopes of levels, rather than percentage growth. Firm exit contributes positively as a measure of churn. High-growth rates use **all active enterprises**, and density uses **all-age residents**. These denominators differ from some official headline measures.

## Fixed-reference normalisation

For each indicator, fit the median, interquartile range (IQR) and sorted standardised distribution to non-missing transformed 2023 observations. Standardise values as `(value − median) / IQR`; if IQR is zero, use the raw values. Apply the same fitted reference to every scoring year.

For a standardised value, let `L` be the number of reference observations strictly below it, `U` the number at or below it, and `n` the reference sample size. The percentile is:

```text
percentile = clip(100 × (L + U − 1) / (2 × (n − 1)), 0, 100)
```

This averages tied ranks and bounds values outside the reference range. Inverse indicators use `100 − percentile`. Missing observations remain missing. Floating-point values are compared exactly when locating ties, so small source or serialisation differences can change percentiles even when inputs agree within a numerical tolerance.

## Screening, weights and scores

Calculate pairwise Pearson correlations between the 2023 indicator percentiles. Flag pairs with absolute correlation **strictly above 0.85** and exclude the second-listed indicator in each flagged pair from the composite. Inspect the saved flags when assessing a fit.

Estimate PCA from the correlation matrix of complete 2023 cases after screening. Retain components with eigenvalue greater than one, retaining at least the leading component. For indicator `j`, its weight is the sum of `eigenvalue × squared eigenvector loading` across retained components, divided by their eigenvalue sum. Normalise weights to sum to one; they are non-negative and fixed across scoring years.

During scoring, replace missing screened percentiles with that indicator's observed mean in the scoring year. The headline score is their PCA-weighted sum. Dimension scores are unweighted means of the screened, imputed indicators within each dimension. The equal-weight alternative averages those dimension scores. Exported indicator percentile columns retain their original missing values, including for indicators removed by screening.

Scores are not rescaled to make the observed minimum and maximum zero and 100. Ranks descend by headline score, use minimum ranks for ties and skip subsequent positions. QA reports compare weighting and imputation choices; they do not change the headline construction.

## Geography and aggregation

The internal domain contains **361 local authorities: 350 in Great Britain and 11 Northern Ireland councils**. The name dictionary uses April 2023 LADs and January 2021 ITLs. Regional aggregation uses the supplied 2025 LA/ITL/MCA memberships, with 16 MCAs, 182 ITL3 areas and 12 ITL1 areas in the accepted release.

For joins, Barnsley `E08000038` and Sheffield `E08000039` map to internal codes `E08000016` and `E08000019`; LA exports use the newer codes. This is the implementation's geographical convention, not a claim that the corresponding boundaries are identical across vintages. The lookup assigns London boroughs to `E61000001`.

North Ayrshire (`S12000021`) belongs to both `TLM20` and `TLM93`. Its whole-LA score and population contribute to each ITL3 area; no population split is applied. Identical membership rows are removed separately for each aggregation level.

Regional scores and percentiles are population-weighted LA averages, using each area's latest available non-missing population at or before the scoring year. Each output column uses its own observed-value/population pairs. Regional ranks are calculated after aggregation. The two lookup vintages serve different purposes and must not be treated as interchangeable.

## Interpretation and limitations

Source vintages, rounding and geographical conversions affect results. The public input bundle includes an explicit later-edition recast of two 2017 business counts, uses MYEB3 population for business density, and does not reconstruct historical earnings medians across changed boundaries. Earnings gaps can affect slopes and scoring-year mean imputation. Medians are never aggregated to fill them.

Both GB and NI qualifications span an unadjusted NVQ4+/RQF4+ classification break in 2022. Housing `[low]` observations mean fewer than five dwellings and are treated as zero; `[x]` remains missing. Patent and grant source allocations require separately supplied evidence. See [data preparation](input_preparation.md) for source-specific rules and [reproduction](reproduction.md) for the distinction between independent construction and exact historical reproduction.
