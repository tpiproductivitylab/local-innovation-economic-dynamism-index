"""Portable entry points. Numerical construction is extracted from accepted code."""
from pathlib import Path
import pandas as pd
from . import indicator_readers as readers
from .index_math import (transform_period, robust_normalise_fit, robust_normalise_apply,
                         correlation_screen, pca_weights, equal_weights_by_dimension,
                         aggregate_population_weighted, compute_periods)
from .reference_fit import load_reference_bundle
from .input_paths import resolve_input_path
CORR_THRESHOLD = 0.85
LA_CODE_BRIDGE_2025_TO_2023 = {'E08000038': 'E08000016', 'E08000039': 'E08000019'}
LA_CODE_BRIDGE_2023_TO_2025 = {v: k for k, v in LA_CODE_BRIDGE_2025_TO_2023.items()}


def build_indicators(input_dir, output_dir, config_path):
    """Stage 1: run the accepted 16 source readers; contextual LQs are unnecessary."""
    readers.configure_input_root(input_dir)
    config = pd.read_csv(config_path)
    available = config.query("status == 'available' and not provisional")
    frames = [readers.EXTRACTORS[name]().assign(indicator_name=name)
              for name in available.indicator_name]
    panel = pd.concat(frames, ignore_index=True)
    geo = (pd.read_csv(resolve_input_path(input_dir, 'geo_sources/ITL_dict_2023.csv'))
           .query("itl_level == 'itl1'")[['lad_code', 'lad_name']].drop_duplicates())
    panel = panel.merge(geo, on='lad_code', how='left')[
        ['lad_code', 'lad_name', 'indicator_name', 'year', 'value']]
    if panel.lad_name.isna().any():
        raise ValueError('Unmapped LAD in indicator panel; check the geography input')
    path = Path(output_dir) / 'indicators_panel.csv'
    if path.exists():
        raise FileExistsError(f'Refusing to overwrite {path}')
    path.parent.mkdir(parents=True, exist_ok=True)
    panel.to_csv(path, index=False)
    return panel


def construct_index(input_dir, output_dir, config_path, reference_bundle=None):
    """Stage 2: default 2023 refit, or explicitly verified frozen-fit application."""
    input_dir, output_dir = Path(input_dir), Path(output_dir)
    if (output_dir / 'index_scores').exists() or (output_dir / 'qa/pca_weights.csv').exists():
        raise FileExistsError('Scoring output already exists; choose a fresh output directory')
    CONFIG_PATH = Path(config_path)
    PANEL_PATH = output_dir / 'indicators_panel.csv'
    OUTPUT_DIR = output_dir / 'index_scores'
    QA_DIR = output_dir / 'qa'
    GEOGRAPHY_LOOKUP_PATH = input_dir / 'geo_sources/itlmapping_2025.csv'
    config = pd.read_csv(CONFIG_PATH).query("status == 'available'").set_index('indicator_name')
    panel = pd.read_csv(PANEL_PATH)
    scored_indicators = config.query("not provisional").index.tolist()

    periods, base_period = compute_periods(config.loc[scored_indicators])
    print(f"Periods: {periods[0]}-{periods[-1]} ({len(periods)} years); base period: {base_period}")


    def build_period_wide(period: int) -> pd.DataFrame:
        """Time-period treatment, anchored at `period` instead of each indicator's own end_year:
        every transform's window ends at `period`, floored at the indicator's configured
        start_year. Called once per period plus once more for the base period fit."""
        return transform_period(panel, config, period)


    def _read_2025_geography_lookup() -> pd.DataFrame:
        """Project-supplied LA-to-ITL/MCA lookup, with LA codes bridged to the score panel."""
        lookup = pd.read_csv(GEOGRAPHY_LOOKUP_PATH, dtype=str)
        required = {'itl1', 'itl1name', 'itl3', 'itl3name', 'la', 'laname', 'mca', 'mcaname'}
        missing = required - set(lookup.columns)
        if missing:
            raise ValueError(f"{GEOGRAPHY_LOOKUP_PATH} is missing columns: {sorted(missing)}")

        lookup = lookup.assign(lad_code=lambda d: d['la'].replace(LA_CODE_BRIDGE_2025_TO_2023))
        missing_lads = sorted(set(panel['lad_code']) - set(lookup['lad_code']))
        if missing_lads:
            raise ValueError(f"{GEOGRAPHY_LOOKUP_PATH} does not cover score LAs: {missing_lads}")
        return lookup


    def _region_lookup(geo_lookup: pd.DataFrame, code_col: str, name_col: str) -> pd.DataFrame:
        # Accepted research-team decision: retain both North Ayrshire ITL3 memberships,
        # using the same whole-LA score and population in each. No component split is
        # applied; duplicate membership within the same ITL1 is removed below.
        return (geo_lookup[['lad_code', code_col, name_col]]
                .dropna(subset=[code_col, name_col])
                .drop_duplicates()
                .rename(columns={code_col: 'area_code', name_col: 'area_name'}))


    # ── Fit stage: normalisation reference, correlation screen, PCA weights — base period only ──
    if reference_bundle is None:
        base_wide = build_period_wide(base_period)
        base_refs = {ind: robust_normalise_fit(base_wide[ind].dropna()) for ind in scored_indicators}
        base_normalised = pd.DataFrame({
            ind: robust_normalise_apply(base_wide[ind].dropna(), base_refs[ind],
                                         inverse=bool(config.loc[ind, 'inverse']))
            for ind in scored_indicators
        })
        corr, flagged = correlation_screen(base_normalised, threshold=CORR_THRESHOLD)
        if flagged:
            print(f"Correlation screening flagged {len(flagged)} pair(s) above |r|={CORR_THRESHOLD}:")
            for a, b, r in flagged:
                print(f"  {a} vs {b}: r={r:.3f}")
        screened_cols = [c for c in base_normalised.columns if c not in {b for _, b, _ in flagged}]
        weights = pca_weights(base_normalised[screened_cols].dropna())
    else:
        bundle = load_reference_bundle(reference_bundle)
        expected = bundle['config'].query("status == 'available' and not provisional")
        if not config.loc[scored_indicators].equals(expected):
            raise ValueError('Reference bundle configuration does not match the scored configuration')
        base_refs = bundle['references']
        weights = bundle['weights']
        flags_frame = pd.read_csv(reference_bundle / 'correlation_screening_flags.csv')
        flagged = list(flags_frame.itertuples(index=False, name=None))
        screened_cols = weights.index.tolist()
        if set(base_refs) != set(scored_indicators):
            raise ValueError('Reference bundle indicator set differs from the configured model')
    dimension_map = config.loc[scored_indicators, 'dimension'].to_dict()

    QA_DIR.mkdir(parents=True, exist_ok=True)
    weights.rename('weight').rename_axis('indicator_name').reset_index().to_csv(
        QA_DIR / 'pca_weights.csv', index=False)
    pd.DataFrame(flagged, columns=['indicator_a', 'indicator_b', 'pearson_r']).to_csv(
        QA_DIR / 'correlation_screening_flags.csv', index=False)
    print("PCA weights:")
    for indicator_name, weight in weights.sort_values(ascending=False).items():
        print(f"  {indicator_name}: {weight:.4f}")

    # ── Apply stage: score every period against the fixed fit-stage artifacts ───────────────────
    geo = pd.read_csv(resolve_input_path(input_dir, 'geo_sources/ITL_dict_2023.csv'))
    geo_2025 = _read_2025_geography_lookup()
    population_la = pd.read_csv(resolve_input_path(input_dir, 'ons_sources/population_estimates.csv'), parse_dates=['date'])
    population_la['year'] = population_la['date'].dt.year
    lad_name_lookup = geo.query("itl_level == 'itl1'").drop_duplicates('lad_code').set_index('lad_code')['lad_name']
    region_lookups = {
        'mca': _region_lookup(geo_2025, 'mca', 'mcaname'),
        'itl3': _region_lookup(geo_2025, 'itl3', 'itl3name'),
        'itl1': _region_lookup(geo_2025, 'itl1', 'itl1name'),
    }

    la_frames, region_frames = [], {level_name: [] for level_name in region_lookups}
    for period in periods:
        wide = build_period_wide(period)
        # dropna() before scoring (matching the pre-panel script's robust_normalise(wide[ind].dropna(), ...)
        # pattern): robust_normalise_apply's searchsorted-based ranking treats NaN as greater than every
        # real value in the base-period reference distribution, so an un-dropna'd series would silently
        # score missing observations as ~100 instead of leaving them NaN for fillna(mean) to average out.
        normalised = pd.DataFrame({
            ind: robust_normalise_apply(wide[ind].dropna(), base_refs[ind], inverse=bool(config.loc[ind, 'inverse']))
            for ind in scored_indicators
        })
        screened = normalised[screened_cols]
        overall_pca = (screened.fillna(screened.mean()) * weights).sum(axis=1)
        equal_weight = equal_weights_by_dimension(screened.fillna(screened.mean()), dimension_map)
        equal_weight = equal_weight.rename(
            columns=lambda c: f'{c}_score' if c != 'overall_score_equal_weight' else c)

        la_scores = (pd.DataFrame({'overall_score_pca': overall_pca})
                     .join(equal_weight)
                     .join(normalised.add_suffix('_percentile')))
        la_scores['rank'] = la_scores['overall_score_pca'].rank(ascending=False, method='min').astype(int)

        # Per-LA latest available date at or before `period`, not a single global date:
        # England/Wales population data runs through 2024, Scotland/NI only through 2023 (a real
        # publication-lag gap between nations). Population is only ever used as an aggregation
        # weight here, not scored, so a one-year vintage gap between nations is immaterial.
        population = (population_la[population_la['year'] <= period]
                      .sort_values('date').groupby('lad_code')['all_ages_total'].last())

        score_cols = [c for c in la_scores.columns if c != 'rank']

        la_out = la_scores.reset_index(names='area_code')
        la_out.insert(1, 'area_name', la_out['area_code'].map(lad_name_lookup))
        la_out['area_code'] = la_out['area_code'].replace(LA_CODE_BRIDGE_2023_TO_2025)
        la_out.insert(2, 'geography_level', 'LA')
        la_out.insert(3, 'period', period)
        la_frames.append(la_out)

        for level_name, lookup in region_lookups.items():
            agg = aggregate_population_weighted(la_scores, population, lookup, score_cols)
            # Insert at fixed positions 2/3 (not append) so geography_level/period land right after
            # area_code/area_name, matching la.csv's column order.
            agg.insert(2, 'geography_level', level_name.upper())
            agg.insert(3, 'period', period)
            agg['rank'] = agg['overall_score_pca'].rank(ascending=False, method='min').astype(int)
            region_frames[level_name].append(agg)

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    la_panel = pd.concat(la_frames, ignore_index=True)
    la_panel.to_csv(OUTPUT_DIR / 'la.csv', index=False)
    for level_name, frames in region_frames.items():
        pd.concat(frames, ignore_index=True).to_csv(OUTPUT_DIR / f'{level_name}.csv', index=False)

    base_row = la_panel.query("period == @base_period")
    rho = base_row[['overall_score_pca', 'overall_score_equal_weight']].corr(method='spearman').iloc[0, 1]
    print(f"\nSpearman rho (PCA vs equal-weight), base period {base_period}: {rho:.3f}"
          + (" -- FLAGGED (<0.90)" if rho < 0.90 else ""))
    print(f"Wrote LA/MCA/ITL3/ITL1 index score panels ({len(periods)} periods each) to {OUTPUT_DIR}")
