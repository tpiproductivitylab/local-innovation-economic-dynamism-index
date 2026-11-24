"""Read-only reconciliation of QA inputs with the saved production model."""
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

from .index_math import compute_periods, correlation_screen, pca_weights


SCORE_TOLERANCE = 1e-10


@dataclass
class ProductionQA:
    weights: pd.Series
    reference_year: int
    complete_reference: pd.DataFrame
    eigenvalues: np.ndarray
    pairwise_correlation: pd.DataFrame
    flagged: list
    scoring_matrices: dict
    baseline_checks: pd.DataFrame


def scoring_matrix(percentiles: pd.DataFrame, weights: pd.Series) -> pd.DataFrame:
    """Select the accepted indicators and use production's period-column mean imputation."""
    selected = percentiles.loc[:, weights.index]
    result = selected.fillna(selected.mean())
    if not np.isfinite(result.to_numpy(dtype=float)).all():
        raise ValueError('QA scoring matrix has no finite mean for a required indicator')
    return result


def prepare_production_qa(scores, config, weights, flags, threshold=0.85) -> ProductionQA:
    """Validate saved weights/fit and reproduce every supplied scoring period.

    The complete-case refit is an integrity check only. Sensitivity always uses the
    saved production weights, never the refitted or pairwise-correlation weights.
    """
    scored = config.query("status == 'available' and not provisional").set_index('indicator_name')
    _, reference_year = compute_periods(scored)
    if scores.duplicated(['area_code', 'period']).any():
        raise ValueError('Duplicate production area-period keys')
    if (weights.index.has_duplicates or not np.isfinite(weights).all()
            or (weights < 0).any() or not np.isclose(weights.sum(), 1, atol=1e-12, rtol=0)):
        raise ValueError('Invalid saved production weights')
    reference = scores.loc[scores.period.eq(reference_year)].set_index('area_code')
    if reference.empty:
        raise ValueError(f'Missing {reference_year} production reference observations')
    percentiles = reference[[f'{key}_percentile' for key in scored.index]].rename(
        columns=lambda col: col.removesuffix('_percentile'))
    corr, flagged = correlation_screen(percentiles, threshold=threshold)
    expected_flags = [(a, b) for a, b, _ in flagged]
    saved_flags = list(flags[['indicator_a', 'indicator_b']].itertuples(index=False, name=None))
    if saved_flags != expected_flags:
        raise ValueError('Saved screening flags do not match the reference release')
    if flagged and not np.allclose(flags.pearson_r, [r for _, _, r in flagged], atol=1e-12, rtol=0):
        raise ValueError('Saved screening correlations do not match the reference release')
    expected = [key for key in scored.index if key not in {b for _, b, _ in flagged}]
    if weights.index.tolist() != expected:
        raise ValueError('Saved weight order/indicators do not match the screened model')
    complete = percentiles[expected].dropna()
    fitted = pca_weights(complete)
    if not np.allclose(weights.to_numpy(), fitted.to_numpy(), atol=1e-12, rtol=0):
        raise ValueError('Saved weights do not match the complete-case reference fit')
    eigenvalues = np.linalg.eigvalsh(complete.corr().to_numpy())[::-1]
    matrices, checks = {}, []
    for period, group in scores.groupby('period', sort=True):
        group = group.set_index('area_code')
        observed = group[[f'{key}_percentile' for key in expected]].rename(
            columns=lambda col: col.removesuffix('_percentile'))
        matrix = scoring_matrix(observed, weights)
        baseline = matrix.mul(weights).sum(axis=1)
        residual = baseline - group.overall_score_pca
        if (not np.isfinite(group.overall_score_pca).all()
                or residual.abs().max() > SCORE_TOLERANCE):
            raise ValueError(f'QA baseline does not reproduce published scores in {period}')
        # Avoid changing a tie because of a rounding residual: check published values' ranks.
        published_ranks = group.overall_score_pca.rank(ascending=False, method='min')
        if not published_ranks.eq(group['rank']).all():
            raise ValueError(f'Published ranks are inconsistent in {period}')
        matrices[int(period)] = matrix
        checks.append({'period': int(period), 'areas': len(group),
                       'missing_percentile_cells': int(observed.isna().sum().sum()),
                       'max_absolute_score_residual': float(residual.abs().max()),
                       'rank_mismatches': int((published_ranks != group['rank']).sum())})
    return ProductionQA(weights.copy(), reference_year, complete, eigenvalues, corr,
                        flagged, matrices, pd.DataFrame(checks))


def load_production_qa(root: Path, config_path: Path):
    config = pd.read_csv(config_path)
    scores = pd.read_csv(root / 'index_scores/la.csv')
    weights = pd.read_csv(root / 'qa/pca_weights.csv').set_index('indicator_name').weight
    flags = pd.read_csv(root / 'qa/correlation_screening_flags.csv')
    return prepare_production_qa(scores, config, weights, flags), scores, config
