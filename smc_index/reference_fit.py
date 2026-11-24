"""Explicit reference-bundle application; no Git-history runtime dependency."""
import hashlib
import json
from pathlib import Path
import numpy as np
import pandas as pd
from .index_math import robust_normalise_apply
from .production_qa import scoring_matrix
PAYLOADS = {'configuration.csv', 'normalisation_references.json', 'pca_weights.csv',
            'correlation_screening_flags.csv', 'complete_case_lads.csv',
            'pca_diagnostics.json', 'provenance.json'}

def normalise_frozen(wide: pd.DataFrame, bundle: dict) -> pd.DataFrame:
    """Apply the stored fit, including directions; never estimate new parameters."""
    return pd.DataFrame({
        name: robust_normalise_apply(wide[name].dropna(), reference,
                                    inverse=bool(bundle['config'].loc[name, 'inverse']))
        for name, reference in bundle['references'].items()
    })


def score_frozen(wide: pd.DataFrame, bundle: dict) -> tuple:
    percentiles = normalise_frozen(wide, bundle)
    score = scoring_matrix(percentiles, bundle['weights']).mul(bundle['weights']).sum(axis=1)
    return percentiles, score


def load_reference_bundle(destination: Path) -> dict:
    manifest = json.loads((destination / 'manifest.json').read_text(encoding='utf-8'))
    if manifest['schema_version'] != 1 or manifest['reference_year'] != 2023:
        raise ValueError('Unsupported reference bundle schema/year')
    if set(manifest['payload_sha256']) != PAYLOADS:
        raise ValueError('Reference bundle has an unexpected payload list')
    for name, expected in manifest['payload_sha256'].items():
        if hashlib.sha256((destination / name).read_bytes()).hexdigest() != expected:
            raise ValueError(f'Reference bundle checksum mismatch: {name}')
    refs = json.loads((destination / 'normalisation_references.json').read_text(encoding='utf-8'))
    for ref in refs.values():
        ref['reference_z'] = np.asarray(ref['reference_z'], dtype=float)
    weights = pd.read_csv(destination / 'pca_weights.csv').set_index('indicator_name').weight
    config = pd.read_csv(destination / 'configuration.csv').set_index('indicator_name')
    if (weights.index.has_duplicates or not np.isfinite(weights).all()
            or (weights < 0).any() or not np.isclose(weights.sum(), 1, atol=1e-12, rtol=0)):
        raise ValueError('Invalid reference-bundle indicator weights')
    for name, ref in refs.items():
        values = ref['reference_z']
        if (len(values) < 2 or not np.isfinite(values).all()
                or not np.all(values[:-1] <= values[1:])
                or not np.isfinite(ref['median']) or not np.isfinite(ref['iqr']) or ref['iqr'] < 0):
            raise ValueError(f'Invalid reference distribution: {name}')
    return {'manifest': manifest, 'references': refs, 'weights': weights, 'config': config}

