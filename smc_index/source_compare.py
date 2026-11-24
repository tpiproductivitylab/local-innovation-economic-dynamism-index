"""Full-range comparisons; accepted evidence is read only and never a parser input."""
import hashlib
from pathlib import Path

import numpy as np
import pandas as pd

from .validation import contracts
from .source_io import private_destination, write_json


def compare_frames(left, right, keys, atol=1e-10):
    """Summarise complete-key numeric comparisons without hiding absent observations."""
    for frame in [left, right]:
        if frame.duplicated(keys).any():
            raise ValueError('Duplicate comparison keys')
    left, right = [f.set_index(keys).sort_index() for f in [left, right]]
    common = left.index.intersection(right.index)
    result = {'candidate_rows': len(left), 'accepted_rows': len(right),
              'matching_keys': len(common), 'missing_keys': len(right.index.difference(left.index)),
              'extra_keys': len(left.index.difference(right.index)), 'columns': {}}
    for column in left.columns.intersection(right.columns):
        a, b = left.loc[common, column], right.loc[common, column]
        missing = a.isna().ne(b.isna())
        if (pd.api.types.is_numeric_dtype(a) and pd.api.types.is_numeric_dtype(b)
                and not pd.api.types.is_bool_dtype(a) and not pd.api.types.is_bool_dtype(b)):
            valid = a.notna() & b.notna()
            delta = (a[valid] - b[valid]).abs()
            result['columns'][column] = {'different': int((missing | (a-b).abs().gt(atol)).sum()),
                'missingness_different': int(missing.sum()),
                'maximum_absolute_difference': float(delta.max()) if len(delta) else None}
        else:
            result['columns'][column] = {'different': int((missing | (a.fillna('').astype(str).ne(b.fillna('').astype(str)))).sum()),
                                         'missingness_different': int(missing.sum())}
    result['missing_columns'] = sorted(set(right) - set(left))
    result['extra_columns'] = sorted(set(left) - set(right))
    return result


def compare_runs(candidate, accepted, destination):
    """Levels B/C on completed runs, using accepted arithmetic and explicit fit modes.

    Both run directories can contain restricted derived information. Only aggregate
    diagnostics are written; keep these internal pending disclosure review.
    """
    import json
    from .index_math import transform_period
    from .validation import DEFAULT_CONFIG
    candidate, accepted = Path(candidate), Path(accepted)
    destination = private_destination(destination)
    if destination.exists():
        raise FileExistsError('Comparison destination exists')
    config = pd.read_csv(DEFAULT_CONFIG).query("status == 'available' and not provisional").set_index('indicator_name')
    panels = [pd.read_csv(p/'indicators_panel.csv').query('indicator_name in @config.index') for p in [candidate, accepted]]
    result = {'atol': 1e-10, 'relative_tolerance': 0,
              'models': {k: json.loads((p/'model.json').read_text(encoding='utf-8')) for k,p in [('candidate',candidate),('accepted',accepted)]},
              'annual': {}, 'transformed': {}, 'scores': {}, 'qa': {}}
    for name in config.index:
        result['annual'][name] = compare_frames(*[p.loc[p.indicator_name.eq(name), ['lad_code', 'year', 'value']] for p in panels], ['lad_code','year'])
    for year in range(2020, 2024):
        frames = [transform_period(p, config, year).reset_index() for p in panels]
        result['transformed'][year] = compare_frames(*frames, ['lad_code'])
    for level in ['la','mca','itl3','itl1']:
        frames = [pd.read_csv(p/f'index_scores/{level}.csv') for p in [candidate,accepted]]
        result['scores'][level] = compare_frames(*frames, ['area_code','period'])
    for name, keys in [('pca_weights',['indicator_name']), ('correlation_screening_flags',['indicator_a','indicator_b']),
                       ('pca_reference_diagnostics',['component']), ('baseline_reconciliation',['period']),
                       ('leave_one_out',['period','indicator_name'])]:
        result['qa'][name] = compare_frames(*[pd.read_csv(p/f'qa/{name}.csv') for p in [candidate,accepted]], keys)
    destination.mkdir(parents=True)
    write_json(destination/'comparison.json', result)
    return result


def compare_table(candidate, accepted, source, output=None, atol=1e-10):
    spec = contracts()[source]
    keys = spec['unique_key']
    left = pd.read_csv(candidate, dtype=str).fillna('')
    right = pd.read_csv(accepted, dtype=str).fillna('')
    if left.duplicated(keys).any() or right.duplicated(keys).any():
        raise ValueError('Comparison keys must be unique; no silent aggregation')
    left = left.set_index(keys).sort_index()
    right = right.set_index(keys).sort_index()
    common = left.index.intersection(right.index)
    missing = right.index.difference(left.index)
    extra = left.index.difference(right.index)
    details = {}
    differences = []
    for column in left.columns.intersection(right.columns):
        a, b = left.loc[common, column], right.loc[common, column]
        am, bm = a.eq(''), b.eq('')
        numeric_a, numeric_b = pd.to_numeric(a, errors='coerce'), pd.to_numeric(b, errors='coerce')
        declared_numeric = spec['columns'].get(column, {}).get('type') in {'number', 'integer'}
        if declared_numeric and ((~am & numeric_a.isna()).any() or (~bm & numeric_b.isna()).any()):
            raise ValueError(f'Non-numeric comparison value in {source}.{column}')
        is_numeric = declared_numeric or ((am | numeric_a.notna()).all() and (bm | numeric_b.notna()).all())
        if is_numeric:
            valid = numeric_a.notna() & numeric_b.notna()
            delta = (numeric_a[valid] - numeric_b[valid]).abs()
            mismatch = am.ne(bm) | (numeric_a.notna() & numeric_b.notna() & ~np.isclose(numeric_a, numeric_b, atol=atol, rtol=0))
            details[column] = {'kind': 'numeric', 'different': int(mismatch.sum()),
                               'missingness_different': int(am.ne(bm).sum()),
                               'maximum_absolute_difference': float(delta.max()) if len(delta) else None}
        else:
            mismatch = a.ne(b)
            details[column] = {'kind': 'text', 'different': int(mismatch.sum()), 'missingness_different': int(am.ne(bm).sum())}
        for key in common[mismatch]:
            values = key if isinstance(key, tuple) else (key,)
            differences.append({**dict(zip(keys, values)), 'column': column,
                                'candidate': a.loc[key], 'accepted': b.loc[key]})
    absent_columns = sorted(set(right.columns) - set(left.columns))
    extra_columns = sorted(set(left.columns) - set(right.columns))
    required_nonkeys = set(spec['columns']) - set(keys)
    required_equal = not len(missing) and not len(extra) and not (required_nonkeys - set(details)) and all(details[c]['different'] == 0 for c in required_nonkeys)
    result = {'source': source, 'candidate_rows': len(left), 'accepted_rows': len(right),
              'matching_keys': len(common), 'missing_keys': len(missing), 'extra_keys': len(extra),
              'missing_columns': absent_columns, 'extra_columns': extra_columns, 'columns': details,
              'required_columns_equal_full_range': required_equal,
              'all_shared_values_equal': all(v['different'] == 0 for v in details.values()),
              'complete_table_equal': not len(missing) and not len(extra) and not absent_columns and not extra_columns and all(v['different'] == 0 for v in details.values()),
              'byte_identical': Path(candidate).read_bytes() == Path(accepted).read_bytes(),
              'candidate_sha256': hashlib.sha256(Path(candidate).read_bytes()).hexdigest(),
              'accepted_sha256': hashlib.sha256(Path(accepted).read_bytes()).hexdigest(), 'atol': atol}
    if output is not None:
        output = private_destination(output)
        output.mkdir(parents=True, exist_ok=False)
        write_json(output / 'summary.json', result)
        pd.DataFrame(differences).to_csv(output / 'cell_differences.csv', index=False)
        missing.to_frame(index=False).to_csv(output / 'missing_keys.csv', index=False)
        extra.to_frame(index=False).to_csv(output / 'extra_keys.csv', index=False)
    return result
