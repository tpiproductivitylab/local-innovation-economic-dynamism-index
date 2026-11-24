import pytest
import pandas as pd
from smc_index.index_math import (moving_average, lagged_moving_average, regression_slope, level,
                        correlation_screen, apply_screen, pca_weights)


def test_moving_average_uses_latest_window_years():
    df = pd.DataFrame({
        'lad_code': ['E1'] * 5,
        'year': [2019, 2020, 2021, 2022, 2023],
        'value': [10, 20, 30, 40, 50],
    })
    result = moving_average(df, window=3)
    assert result.set_index('lad_code').loc['E1', 'value'] == 40  # mean(30,40,50)


def test_lagged_moving_average_uses_caller_supplied_lag_cutoff():
    df = pd.DataFrame({
        'lad_code': ['E1'] * 5,
        'year': [2018, 2019, 2020, 2021, 2022],
        'value': [10, 20, 30, 40, 50],
    })
    # In index construction for period 2023 the caller passes data only through 2022.
    result = lagged_moving_average(df, window=3)
    assert result.set_index('lad_code').loc['E1', 'value'] == 40  # mean(30,40,50)


def test_regression_slope_recovers_exact_linear_trend():
    df = pd.DataFrame({
        'lad_code': ['E1'] * 5,
        'year': [2019, 2020, 2021, 2022, 2023],
        'value': [2, 4, 6, 8, 10],
    })
    result = regression_slope(df)
    assert result.set_index('lad_code').loc['E1', 'value'] == pytest.approx(2.0)


def test_level_returns_latest_year_value():
    df = pd.DataFrame({
        'lad_code': ['E1', 'E1'],
        'year': [2022, 2023],
        'value': [100, 200],
    })
    result = level(df)
    assert result.set_index('lad_code').loc['E1', 'value'] == 200


def test_robust_normalise_maps_to_0_100_percentile_rank():
    from smc_index.index_math import robust_normalise
    s = pd.Series([1, 2, 3, 4, 5])
    result = robust_normalise(s)
    assert result.tolist() == [0.0, 25.0, 50.0, 75.0, 100.0]


def test_robust_normalise_inverse_flips_the_ranking():
    from smc_index.index_math import robust_normalise
    s = pd.Series([1, 2, 3, 4, 5])
    result = robust_normalise(s, inverse=True)
    assert result.tolist() == [100.0, 75.0, 50.0, 25.0, 0.0]


def test_robust_normalise_handles_zero_iqr_without_nan_or_inf():
    from smc_index.index_math import robust_normalise
    # Four tied values (median=Q25=Q75=1, IQR=0) plus one outlier — before the fix,
    # dividing by IQR=0 produced inf for the outlier and NaN for the ties.
    s = pd.Series([1, 1, 1, 1, 10])
    result = robust_normalise(s)
    assert result.notna().all()
    assert not result.isin([float('inf'), float('-inf')]).any()
    # ties get the average rank (2.5 of 5), the outlier gets rank 5
    assert result.iloc[0] == pytest.approx(37.5)  # 100*(2.5-1)/4
    assert result.iloc[4] == pytest.approx(100.0)  # 100*(5-1)/4


def test_robust_normalise_fit_apply_reproduces_robust_normalise_on_same_series():
    from smc_index.index_math import robust_normalise, robust_normalise_fit, robust_normalise_apply
    s = pd.Series([1, 2, 3, 4, 5])
    ref = robust_normalise_fit(s)
    result = robust_normalise_apply(s, ref)
    assert result.tolist() == pytest.approx(robust_normalise(s).tolist())


def test_robust_normalise_fit_apply_reproduces_on_tied_zero_iqr_series():
    from smc_index.index_math import robust_normalise, robust_normalise_fit, robust_normalise_apply
    s = pd.Series([1, 1, 1, 1, 10])
    ref = robust_normalise_fit(s)
    result = robust_normalise_apply(s, ref)
    assert result.tolist() == pytest.approx(robust_normalise(s).tolist())


def test_robust_normalise_apply_clips_out_of_range_values_to_0_100():
    from smc_index.index_math import robust_normalise_fit, robust_normalise_apply
    base = pd.Series([1, 2, 3, 4, 5])
    ref = robust_normalise_fit(base)
    later = pd.Series([-5, 10])  # below the base min, above the base max
    result = robust_normalise_apply(later, ref)
    assert result.tolist() == [0.0, 100.0]


def test_robust_normalise_apply_inverse_flips_the_ranking():
    from smc_index.index_math import robust_normalise_fit, robust_normalise_apply
    base = pd.Series([1, 2, 3, 4, 5])
    ref = robust_normalise_fit(base)
    result = robust_normalise_apply(base, ref, inverse=True)
    assert result.tolist() == [100.0, 75.0, 50.0, 25.0, 0.0]


def test_correlation_screen_flags_highly_correlated_pair():
    df = pd.DataFrame({
        'A': [1, 2, 3, 4, 5],
        'B': [1, 2, 3, 4, 5.1],       # near-identical to A
        'C': [5, 1, 4, 2, 3],         # r = -0.3 vs A, not flagged
    })
    corr, flagged = correlation_screen(df, threshold=0.85)
    flagged_pairs = {(a, b) for a, b, r in flagged}
    assert ('A', 'B') in flagged_pairs
    assert not any('C' in pair for pair in flagged_pairs)


def test_apply_screen_drops_second_indicator_in_each_flagged_pair():
    df = pd.DataFrame({'A': [1, 2, 3], 'B': [1, 2, 3], 'C': [3, 1, 2]})
    result = apply_screen(df, flagged=[('A', 'B', 0.99)])
    assert list(result.columns) == ['A', 'C']


def test_pca_weights_split_evenly_between_two_perfectly_correlated_indicators():
    # R = [[1,1],[1,1]] has eigenvalues 2 and 0; only lambda=2 clears the Kaiser
    # criterion (>1), and its eigenvector loads 0.5/0.5 on two identical columns.
    df = pd.DataFrame({'A': [1, 2, 3, 4, 5], 'B': [1, 2, 3, 4, 5]})
    weights = pca_weights(df)
    assert weights['A'] == pytest.approx(0.5, abs=1e-6)
    assert weights['B'] == pytest.approx(0.5, abs=1e-6)
    assert weights.sum() == pytest.approx(1.0)


def test_equal_weights_by_dimension_averages_within_then_across_dimensions():
    from smc_index.index_math import equal_weights_by_dimension
    normalised = pd.DataFrame({
        'a1': [0, 100], 'a2': [100, 0],   # Dimension A mean: [50, 50]
        'b1': [20, 80],                    # Dimension B mean: [20, 80]
    })
    dimension_map = {'a1': 'A', 'a2': 'A', 'b1': 'B'}
    result = equal_weights_by_dimension(normalised, dimension_map)
    assert result['A'].tolist() == [50.0, 50.0]
    assert result['B'].tolist() == [20.0, 80.0]
    assert result['overall_score_equal_weight'].tolist() == [35.0, 65.0]  # mean(50,20), mean(50,80)


def test_aggregate_population_weighted_computes_pop_weighted_mean():
    from smc_index.index_math import aggregate_population_weighted
    la_scores = pd.DataFrame({'score': [10, 20]}, index=pd.Index(['E1', 'E2'], name='lad_code'))
    population = pd.Series([100, 300], index=pd.Index(['E1', 'E2'], name='lad_code'))
    lookup = pd.DataFrame({
        'lad_code': ['E1', 'E2'],
        'area_code': ['R1', 'R1'],
        'area_name': ['Region 1', 'Region 1'],
    })
    result = aggregate_population_weighted(la_scores, population, lookup, score_cols=['score'])
    row = result.set_index('area_code').loc['R1']
    assert row['score'] == pytest.approx(17.5)  # (10*100 + 20*300) / 400


def test_aggregate_population_weighted_ignores_missing_scores_per_column():
    from smc_index.index_math import aggregate_population_weighted
    la_scores = pd.DataFrame(
        {'score_a': [10, 20], 'score_b': [30, float('nan')]},
        index=pd.Index(['E1', 'E2'], name='lad_code'),
    )
    population = pd.Series([100, 300], index=pd.Index(['E1', 'E2'], name='lad_code'))
    lookup = pd.DataFrame({
        'lad_code': ['E1', 'E2'],
        'area_code': ['R1', 'R1'],
        'area_name': ['Region 1', 'Region 1'],
    })
    result = aggregate_population_weighted(la_scores, population, lookup, score_cols=['score_a', 'score_b'])
    row = result.set_index('area_code').loc['R1']
    assert row['score_a'] == pytest.approx(17.5)
    assert row['score_b'] == pytest.approx(30.0)


def test_compute_periods_derives_earliest_ready_and_latest_year():
    from smc_index.index_math import compute_periods
    config = pd.DataFrame({
        'transform': ['moving_average', 'lagged_moving_average', 'regression_slope', 'level'],
        'window': [3, 3, None, None],
        'start_year': [2018, 2017, 2015, 2020],
        'end_year': [2024, 2024, 2024, 2023],
    })
    # moving_average: 2018+3-1=2020; regression_slope: 2015+1=2016; level: 2020
    # lagged_moving_average: 2017+3=2020; earliest_ready_year = max(2020, 2020, 2016, 2020) = 2020
    # latest_year = min(2024,2024,2024,2023) = 2023
    periods, base_period = compute_periods(config)
    assert periods == [2020, 2021, 2022, 2023]
    assert base_period == 2023


def test_compute_periods_keeps_2023_reference_when_scoring_extends_to_2024():
    from smc_index.index_math import compute_periods
    config = pd.DataFrame({
        'transform': ['moving_average'],
        'window': [3],
        'start_year': [2018],
        'end_year': [2024],
    })
    periods, base_period = compute_periods(config)
    assert periods == [2020, 2021, 2022, 2023, 2024]
    assert base_period == 2023


@pytest.mark.parametrize('start_year,end_year', [(2020, 2022), (2024, 2024)])
def test_compute_periods_rejects_configuration_without_reference_year(start_year, end_year):
    from smc_index.index_math import compute_periods
    config = pd.DataFrame({
        'transform': ['level'], 'window': [None],
        'start_year': [start_year], 'end_year': [end_year],
    })
    with pytest.raises(ValueError, match='Fixed reference year 2023'):
        compute_periods(config)


def test_compute_periods_honours_base_period_override():
    from smc_index import index_math
    from smc_index.index_math import compute_periods
    config = pd.DataFrame({
        'transform': ['level'],
        'window': [None],
        'start_year': [2020],
        'end_year': [2023],
    })
    original = index_math.BASE_PERIOD
    try:
        index_math.BASE_PERIOD = 2021
        periods, base_period = compute_periods(config)
        assert periods == [2020, 2021, 2022, 2023]
        assert base_period == 2021
    finally:
        index_math.BASE_PERIOD = original
