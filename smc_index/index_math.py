"""Pure transform and index-construction math for the SMC Dynamism Index.
No I/O — every function takes and returns pandas objects, per D1
04_methodology.tex / A_technical_annex.tex.
"""
import numpy as np
import pandas as pd


# Methodological reference year, independent of the latest scoring period.
# Fits are still recalculated from the supplied 2023 data on each run: this fixes
# the year, not an immutable set of fitted parameters or source-data vintages.
BASE_PERIOD = 2023


def moving_average(df: pd.DataFrame, window: int) -> pd.DataFrame:
    """Mean of the latest `window` years of `value`, per lad_code."""
    cutoff = df.groupby('lad_code')['year'].transform('max') - window + 1
    return (df[df['year'] >= cutoff]
            .groupby('lad_code', as_index=False)['value'].mean())


def lagged_moving_average(df: pd.DataFrame, window: int) -> pd.DataFrame:
    """Mean of the latest `window` observed years after the caller applies a lag cutoff.

    In index construction this is used for patent publication/database lag: index year t
    passes data through t-1, so a 3-year window in 2023 uses 2020-2022.
    """
    return moving_average(df, window)


def regression_slope(df: pd.DataFrame) -> pd.DataFrame:
    """OLS slope of value on year, per lad_code (D1 Eq. 2)."""
    def _slope(g):
        if g['year'].nunique() < 2:
            return np.nan
        return np.polyfit(g['year'].to_numpy(dtype=float),
                           g['value'].to_numpy(dtype=float), 1)[0]
    return (df.groupby('lad_code')
              .apply(_slope, include_groups=False)
              .reset_index(name='value'))


def level(df: pd.DataFrame) -> pd.DataFrame:
    """Latest-year value, per lad_code (single-cohort/snapshot indicators)."""
    idx = df.groupby('lad_code')['year'].idxmax()
    return df.loc[idx, ['lad_code', 'value']].reset_index(drop=True)


def transform_period(panel: pd.DataFrame, config: pd.DataFrame, period: int) -> pd.DataFrame:
    """Apply the production temporal transforms; config is indexed by indicator name.

    Shared with reference-bundle preparation to keep the fitted source windows identical.
    Missing years retain the established latest-observation/window treatment.
    """
    transforms = {
        'moving_average': moving_average, 'lagged_moving_average': lagged_moving_average,
        'regression_slope': regression_slope, 'level': level,
    }
    cross_sectional = {}
    for indicator_name, row in config.iterrows():
        max_year = period - 1 if row['transform'] == 'lagged_moving_average' else period
        sub = panel.query(
            "indicator_name == @indicator_name and @row.start_year <= year <= @max_year"
        )[['lad_code', 'year', 'value']]
        if row['transform'] in {'moving_average', 'lagged_moving_average'}:
            result = transforms[row['transform']](sub, int(row['window']))
        else:
            result = transforms[row['transform']](sub)
        cross_sectional[indicator_name] = result.set_index('lad_code')['value']
    return pd.DataFrame(cross_sectional)


def robust_normalise(s: pd.Series, inverse: bool = False) -> pd.Series:
    """Median/IQR standardisation then percentile-rank to [0, 100] (D1 Annex A.1).
    Inverse indicators (higher = worse) are flipped to 100 - x after ranking.

    When IQR == 0 (a degenerate/near-constant indicator), the standardisation step is
    skipped and the raw values are ranked directly instead — dividing by a zero IQR would
    produce inf/NaN and corrupt the ranking. Percentile rank is invariant to any positive
    monotonic transform, so this only changes behaviour in the IQR == 0 edge case; the
    normal (IQR > 0) case is unaffected and matches D1 Annex A.1 exactly.
    """
    median = s.median()
    iqr = s.quantile(0.75) - s.quantile(0.25)
    z = s if iqr == 0 else (s - median) / iqr
    pct = 100 * (z.rank(method='average') - 1) / (len(z) - 1)
    return 100 - pct if inverse else pct


def robust_normalise_fit(s: pd.Series) -> dict:
    """Fit a fixed-base reference for `robust_normalise_apply` (D1 Annex A.1, fixed-base
    variant) — median/IQR standardisation, same IQR==0 degenerate-indicator guard as
    `robust_normalise`, plus the full sorted standardised distribution to rank future values
    against.
    """
    median = s.median()
    iqr = s.quantile(0.75) - s.quantile(0.25)
    z = s if iqr == 0 else (s - median) / iqr
    return {'median': median, 'iqr': iqr, 'reference_z': np.sort(z.to_numpy())}


def robust_normalise_apply(s: pd.Series, ref: dict, inverse: bool = False) -> pd.Series:
    """Score `s` against a fixed base-period reference from `robust_normalise_fit` (D1 Annex
    A.1, fixed-base variant). Ranks each standardised value against the base period's stored
    distribution (`ref['reference_z']`) rather than against `s` itself, so every period is
    scored on the same fixed scale. Values outside the base period's observed range are
    clipped to [0, 100] rather than extrapolated, keeping every period's percentile on the
    bounded scale the rest of the pipeline (PCA weighting, dimension averaging) assumes.

    Calling `robust_normalise_fit` then `robust_normalise_apply` on the *same* series
    reproduces `robust_normalise`'s output exactly (verified in tests) — this pair is the
    fixed-base generalisation of that function.
    """
    z = s if ref['iqr'] == 0 else (s - ref['median']) / ref['iqr']
    reference_z = ref['reference_z']
    n = len(reference_z)
    count_lt = np.searchsorted(reference_z, z, side='left')
    count_le = np.searchsorted(reference_z, z, side='right')
    pct = np.clip(100 * (count_lt + count_le - 1) / (2 * (n - 1)), 0, 100)
    pct = pd.Series(pct, index=s.index)
    return 100 - pct if inverse else pct


def compute_periods(config: pd.DataFrame) -> tuple:
    """Derive the annual output periods and the resolved base period from indicator_config.csv
    rows for the scored indicators (callers pass config already restricted to
    `status == 'available' and not provisional`). `BASE_PERIOD` fixes the reference year
    independently of the latest scoring period. Both `02_construct_index.py` and `03_qa_validation.py` call
    this so they always agree on which period the fixed weights/normalisation were fit
    against — never duplicate this formula or the resolved value in either script.

    Readiness year per indicator: `moving_average` -> start_year + window - 1 (first year its
    window is fully populated); `lagged_moving_average` -> start_year + window (first index
    year whose t-1 window is fully populated); `regression_slope` -> start_year + 1 (needs
    >= 2 distinct years, matching `regression_slope`'s own `nunique() < 2` guard); `level` ->
    start_year. `EARLIEST_READY_YEAR` = max readiness year across indicators, so every period
    in the output has the full scored-indicator set. `LATEST_YEAR` = min `end_year` across
    indicators.
    These are configuration-derived dates, not observed-data coverage checks. Validate
    source freshness separately before enabling another scoring year.
    """
    readiness = []
    for _, row in config.iterrows():
        if row['transform'] == 'moving_average':
            readiness.append(int(row['start_year']) + int(row['window']) - 1)
        elif row['transform'] == 'lagged_moving_average':
            readiness.append(int(row['start_year']) + int(row['window']))
        elif row['transform'] == 'regression_slope':
            readiness.append(int(row['start_year']) + 1)
        else:  # level
            readiness.append(int(row['start_year']))
    earliest_ready_year = max(readiness)
    latest_year = int(config['end_year'].min())
    periods = list(range(earliest_ready_year, latest_year + 1))
    base_period = BASE_PERIOD
    if base_period not in periods:
        raise ValueError(
            f"Fixed reference year {base_period} is outside the configured scoring "
            f"periods {earliest_ready_year}-{latest_year}"
        )
    return periods, base_period


def correlation_screen(df: pd.DataFrame, threshold: float = 0.85):
    """Pairwise Pearson correlation; flags pairs with |r| > threshold (D1 Annex A.3, tau in [0.75, 0.90])."""
    corr = df.corr(method='pearson')
    cols = corr.columns
    flagged = [
        (cols[i], cols[j], corr.iloc[i, j])
        for i in range(len(cols)) for j in range(i + 1, len(cols))
        if abs(corr.iloc[i, j]) > threshold
    ]
    return corr, flagged


def apply_screen(df: pd.DataFrame, flagged: list) -> pd.DataFrame:
    """Default screening resolution: drop the second-listed indicator in each flagged pair.
    D1 QA calls for human review of `flagged` before accepting this default (Section 05_qa.tex).
    """
    to_drop = {b for _, b, _ in flagged}
    return df.drop(columns=list(to_drop))


def pca_weights(standardised: pd.DataFrame) -> pd.Series:
    """PCA weight derivation per D1 Annex A.3.
    `standardised` is a cross-sectional indicator matrix (rows=LA, cols=indicator).
    Retains components with eigenvalue > 1 (Kaiser criterion); weight for indicator j is
    sum_m(lambda_m * v_jm^2) / sum_m(lambda_m), normalised to sum to 1.
    """
    R = standardised.corr(method='pearson').to_numpy()
    eigvals, eigvecs = np.linalg.eigh(R)
    order = np.argsort(eigvals)[::-1]
    eigvals, eigvecs = eigvals[order], eigvecs[:, order]

    k = max(int((eigvals > 1).sum()), 1)
    lam_k, v_k = eigvals[:k], eigvecs[:, :k]

    w = (lam_k * v_k ** 2).sum(axis=1) / lam_k.sum()
    w = w / w.sum()
    return pd.Series(w, index=standardised.columns)


def equal_weights_by_dimension(normalised: pd.DataFrame, dimension_map: dict) -> pd.DataFrame:
    """Equal-weight robustness variant per D1 Annex A.4: mean within each dimension,
    then unweighted mean across dimensions.
    `dimension_map`: indicator_name -> dimension, restricted to columns present in `normalised`.
    """
    dims = {}
    for dim in sorted(set(dimension_map.values())):
        cols = [c for c, d in dimension_map.items() if d == dim and c in normalised.columns]
        dims[dim] = normalised[cols].mean(axis=1)
    dim_df = pd.DataFrame(dims)
    dim_df['overall_score_equal_weight'] = dim_df.mean(axis=1)
    return dim_df


def aggregate_population_weighted(la_scores: pd.DataFrame, population: pd.Series,
                                   lookup: pd.DataFrame, score_cols: list) -> pd.DataFrame:
    """Population-weighted spatial aggregation, LA -> target region (D1 Eq. 4).
    `la_scores`: index=lad_code, columns include score_cols.
    `population`: index=lad_code, mid-year population estimate (aggregation weight).
    `lookup`: columns lad_code, area_code, area_name (LA -> target region mapping).
    Generic over any LA-to-region lookup — the same function handles MCA aggregation
    once a LAD-to-Combined-Authority lookup is supplied (see docs/pending_indicators.md).
    """
    merged = (la_scores.join(population.rename('population'))
                        .join(lookup.set_index('lad_code')))

    def _wavg(g):
        values = {}
        for c in score_cols:
            valid = g[[c, 'population']].dropna()
            values[c] = (
                np.average(valid[c], weights=valid['population'])
                if not valid.empty else np.nan
            )
        return pd.Series(values)

    return (merged.groupby(['area_code', 'area_name'])
                   .apply(_wavg, include_groups=False)
                   .reset_index())
