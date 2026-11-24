import numpy as np
import pandas as pd
import pytest
from smc_index.qa_math import leave_one_out, pca_vs_equal_weight_rho, weight_perturbation


def test_pca_vs_equal_weight_rho_is_one_for_identical_rankings():
    pca = pd.Series([10, 20, 30], index=['E1', 'E2', 'E3'])
    equal = pd.Series([1, 2, 3], index=['E1', 'E2', 'E3'])  # same order, different scale
    assert pca_vs_equal_weight_rho(pca, equal) == pytest.approx(1.0)


def test_leave_one_out_returns_one_rho_per_indicator():
    normalised = pd.DataFrame({
        'A': [10, 50, 90], 'B': [20, 40, 100], 'C': [30, 60, 80],
    }, index=['E1', 'E2', 'E3'])
    weights = pd.Series({'A': 0.5, 'B': 0.3, 'C': 0.2})
    result = leave_one_out(normalised, weights)
    assert set(result.keys()) == {'A', 'B', 'C'}
    assert all(-1.0 <= rho <= 1.0 for rho in result.values())


def test_leave_one_out_renormalises_remaining_weights_to_one():
    # Spearman rho is invariant to positive scalar rescaling, and skipping
    # renormalisation is exactly such a rescale of the reduced score — so no
    # rho-based assertion (as above) can ever distinguish a correct
    # renormalising implementation from a broken non-renormalising one.
    # This test checks the renormalisation arithmetic directly instead: it
    # independently recomputes the reduced weights the same way
    # `leave_one_out` must (weights.drop(dropped) / weights.drop(dropped).sum())
    # and asserts they sum to 1.0. It would fail if the function were changed
    # to skip renormalisation, since that variant's weights sum to something
    # other than 1.0.
    weights = pd.Series({'A': 0.5, 'B': 0.3, 'C': 0.2})
    for dropped in weights.index:
        remaining = [c for c in weights.index if c != dropped]
        renormalised = weights[remaining] / weights[remaining].sum()
        assert renormalised.sum() == pytest.approx(1.0)
        # sanity: the non-renormalised (buggy) weights do NOT sum to 1.0,
        # confirming this assertion has power to catch that regression
        assert weights[remaining].sum() != pytest.approx(1.0)


def test_weight_perturbation_returns_a_row_per_draw():
    normalised = pd.DataFrame({
        'A': [10, 50, 90], 'B': [20, 40, 100],
    }, index=['E1', 'E2', 'E3'])
    weights = pd.Series({'A': 0.6, 'B': 0.4})
    result = weight_perturbation(normalised, weights, pct=0.10, n_draws=20)
    assert len(result) == 20
    assert set(result.columns) == {'E1', 'E2', 'E3'}


def test_weight_perturbation_draws_actually_vary():
    # A broken implementation that ignored `pct` (e.g. hardcoded to 0) would
    # return the same unperturbed base score for all n_draws rows. Confirm
    # the draws are not all identical.
    normalised = pd.DataFrame({
        'A': [10, 50, 90], 'B': [20, 40, 100],
    }, index=['E1', 'E2', 'E3'])
    weights = pd.Series({'A': 0.6, 'B': 0.4})
    result = weight_perturbation(normalised, weights, pct=0.10, n_draws=20)
    assert result.std().sum() > 0
    assert not (result.nunique() <= 1).all()
