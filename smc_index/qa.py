"""QA against saved production weights and the complete-case 2023 reference fit.

Run from the repository root. Use --output-dir for an isolated candidate QA run.
External validation remains a separate, release-specific procedure.
"""
import argparse
from pathlib import Path

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from .production_qa import load_production_qa
from .qa_math import leave_one_out, pca_vs_equal_weight_rho, weight_perturbation


def run_qa(root: Path, output_dir: Path, config_path: Path, model=None) -> str:
    if model is None:
        model, scores, _ = load_production_qa(root, config_path)
    else:
        scores = pd.read_csv(root / 'index_scores/la.csv')
    # Validate before making output files. Production inputs are read only.
    output_dir.mkdir(parents=True, exist_ok=True)
    model.baseline_checks.to_csv(output_dir / 'baseline_reconciliation.csv', index=False)
    model.pairwise_correlation.to_csv(output_dir / 'correlation_matrix.csv')
    model.complete_reference.corr().to_csv(output_dir / ('current_complete_case_correlation_descriptive.csv' if getattr(model, 'frozen', False) else 'pca_complete_case_correlation.csv'))
    eigenvalues = model.eigenvalues
    variance_explained = np.cumsum(eigenvalues) / eigenvalues.sum()
    retained = max(int((eigenvalues > 1).sum()), 1)
    pd.DataFrame({'component': range(1, len(eigenvalues) + 1), 'eigenvalue': eigenvalues,
                  'cumulative_variance': variance_explained,
                  'retained': [i < retained for i in range(len(eigenvalues))]}).to_csv(
                      output_dir / 'pca_reference_diagnostics.csv', index=False)
    fig, ax = plt.subplots()
    ax.plot(range(1, len(eigenvalues) + 1), eigenvalues, marker='o')
    ax.axhline(1, color='grey', linestyle='--', label='Kaiser criterion (lambda=1)')
    ax.set(xlabel='Component', ylabel='Eigenvalue',
           title=f'Production PCA: complete-case {model.reference_year} reference')
    ax.legend()
    fig.savefig(output_dir / 'scree_plot.png')
    plt.close(fig)

    sections, rows = [], []
    for period, matrix in model.scoring_matrices.items():
        loo = leave_one_out(matrix, model.weights)
        perturbation = weight_perturbation(matrix, model.weights)
        # Preserve the established QA rank-spread convention: average ties, sample SD.
        spread = perturbation.rank(axis=1, ascending=False, method='average').std().mean()
        selected = scores.loc[scores.period.eq(period)]
        rho = pca_vs_equal_weight_rho(selected.overall_score_pca, selected.overall_score_equal_weight)
        rows.extend({'period': period, 'indicator_name': key, 'spearman_rho': value}
                    for key, value in loo.items())
        sections.append(f"""### {period}
- Mean rank-position standard deviation, +/-10% indicator-weight perturbation: {spread:.2f}
- PCA vs equal-weight Spearman rho: {rho:.3f}{' -- FLAGGED (<0.90)' if rho < 0.90 else ''}
- Leave-one-out Spearman rho (fixed retained weights, renormalised):
{chr(10).join(f'  - {key}: {value:.3f}' for key, value in sorted(loo.items(), key=lambda item: item[1]))}
""")
    pd.DataFrame(rows).to_csv(output_dir / 'leave_one_out.csv', index=False)
    top3 = variance_explained[min(2, len(eigenvalues) - 1)]
    summary = f"""# Production-aligned index QA

## Reference model
- Reference year: {model.reference_year}
- Saved screened indicator weights used: {len(model.weights)}
- Complete reference cases: {getattr(model, 'reference_case_count', len(model.complete_reference))}
- Retained components (Kaiser >1, at least one): {retained}
- Top-three complete-case variance: {top3:.1%} (diagnostic target: >=60%)
- Retained-component variance: {variance_explained[retained - 1]:.1%}
- Pairwise Pearson screening flags: {len(model.flagged)}
- Maximum published-score reconciliation residual: {model.baseline_checks.max_absolute_score_residual.max():.3g}

## Sensitivity
Saved production weights and the production period-column mean-imputed scoring
matrix are used. Complete-case refitting only verifies the saved fit. The
pairwise correlation matrix is descriptive, not the production PCA matrix.
Leave-one-out removes one indicator and renormalises fixed remaining weights;
it does not refit PCA. Perturbation uses 100 uniform +/-10% draws with seed 0.
Rank spread retains average ties and sample standard deviation, as before;
published index ranks retain minimum ties.

{chr(10).join(sections)}
## External validation
Run separately for the selected data release with
the separately retained release-specific external-validation procedure. GVA/hour remains an
index input and is not a fully independent external comparator.
"""
    if getattr(model, 'frozen', False):
        summary += '\nExplicit frozen fit: eigenvalues and reference case count are from the verified bundle. Current correlation matrices are descriptive, not a refit.\n'
    (output_dir / 'sensitivity_summary.md').write_text(summary, encoding='utf-8')
    return summary


