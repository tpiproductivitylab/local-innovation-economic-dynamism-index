"""Sensitivity-analysis functions for Deliverable 2 QA (D1 05_qa.tex), stretch scope.
No I/O — every function takes and returns pandas objects.
"""
import numpy as np
import pandas as pd


def pca_vs_equal_weight_rho(pca_scores: pd.Series, equal_weight_scores: pd.Series) -> float:
    """Spearman rank correlation between two overall-score series, same LA index."""
    return pca_scores.corr(equal_weight_scores, method='spearman')


def leave_one_out(normalised: pd.DataFrame, weights: pd.Series) -> dict:
    """Re-weighted overall score dropping each indicator in turn; Spearman rho of the
    reduced ranking vs. the full-indicator ranking, per indicator (D1 05_qa.tex).
    Caller supplies the screened, period-mean-imputed production scoring matrix.

    Note: Spearman rho is invariant to positive scalar rescaling, and skipping the
    renormalisation below is exactly such a rescale — so rho cannot distinguish a
    correct renormalising implementation from a broken non-renormalising one. Test
    coverage for the renormalisation arithmetic must therefore check it directly
    (independently recomputed weights summing to 1.0), not via the rho output.
    """
    full_score = (normalised * weights).sum(axis=1)
    results = {}
    for col in normalised.columns:
        remaining = [c for c in normalised.columns if c != col]
        w = weights[remaining] / weights[remaining].sum()
        reduced_score = (normalised[remaining] * w).sum(axis=1)
        results[col] = full_score.corr(reduced_score, method='spearman')
    return results


def weight_perturbation(normalised: pd.DataFrame, weights: pd.Series,
                         pct: float = 0.10, n_draws: int = 100) -> pd.DataFrame:
    """Perturb each weight by +/- pct (uniform draw), renormalise, recompute overall score.
    Caller supplies the screened, period-mean-imputed production scoring matrix.
    Returns one row per draw, one column per LA — the rank spread this produces is the
    sensitivity measure (D1 05_qa.tex).
    """
    rng = np.random.default_rng(seed=0)
    rows = []
    for _ in range(n_draws):
        perturbed = weights * (1 + rng.uniform(-pct, pct, size=len(weights)))
        perturbed = perturbed / perturbed.sum()
        rows.append((normalised * perturbed).sum(axis=1))
    return pd.DataFrame(rows).reset_index(drop=True)
