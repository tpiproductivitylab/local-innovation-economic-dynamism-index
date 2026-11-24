"""Fabricated observations for a complete demonstration, never an index release."""
import json
from pathlib import Path

import numpy as np
import pandas as pd

from . import nomis_aps as aps
from . import nisra_lfs as ni
from .validation import contracts


def make_synthetic(destination):
    destination = Path(destination)
    destination.mkdir(parents=True, exist_ok=False)
    rng = np.random.default_rng(734)
    codes = ([f'E0709{i:04d}' for i in range(296)] + [f'S1209{i:04d}' for i in range(32)]
             + [f'W0609{i:04d}' for i in range(22)] + sorted(ni.NI_LAD_NAMES))
    names = {code: ni.NI_LAD_NAMES.get(code, f'Synthetic place {i:03d}') for i, code in enumerate(codes)}
    frames = {}
    geography, memberships = [], []
    for i, code in enumerate(codes):
        itl1, itl3 = f'ZZ{i % 4}', f'ZZ{i % 20:03d}'
        geography.append({'lad_code': code, 'lad_name': names[code], 'itl_code': itl1,
                          'itl_level': 'itl1', 'itl_name': f'Synthetic region {itl1}'})
        memberships.append({'la': code, 'laname': names[code], 'itl1': itl1,
                            'itl1name': f'Synthetic region {itl1}', 'itl3': itl3,
                            'itl3name': f'Synthetic district {itl3}',
                            'mca': f'ZZM{i % 3}' if i % 2 else None,
                            'mcaname': f'Synthetic MCA {i % 3}' if i % 2 else None})
    frames['geography'], frames['memberships'] = pd.DataFrame(geography), pd.DataFrame(memberships)
    population, businesses, active2017, productivity, earnings, housing, migration, patents, grants = ([] for _ in range(9))
    for code in codes:
        pop0 = rng.integers(10000, 300000)
        prod0, prodtrend = rng.uniform(15, 70), rng.uniform(-1, 3)
        wage0, wagetrend = rng.uniform(300, 800), rng.uniform(-5, 30)
        for year in range(2010, 2025):
            population.append({'lad_code': code, 'date': f'{year}-12-31', 'all_ages_total': int(pop0 + (year - 2010) * 100)})
        for year in range(2017, 2024):
            active = int(rng.integers(100, 4000)) * 5
            if year == 2017:
                active2017.append({'lad_code': code, 'year': year, 'count_active_business': active})
            else:
                births, deaths = int(rng.integers(5, max(6, active // 30))) * 5, int(rng.integers(5, max(6, active // 30))) * 5
                high = int(rng.integers(0, max(2, active // 500))) * 5
                businesses.append({'lad_code': code, 'date': f'{year}-12-31', 'count_new_business': births,
                                   'count_death_business': deaths, 'count_active_business': active,
                                   'count_highgrowth_business': high, 'per_new_business': births / active * 100,
                                   'per_death_business': deaths / active * 100,
                                   'per_highgrowth_business': high / active * 1000,
                                   'business_density': active / (pop0 + (year - 2010) * 100) * 10000})
            if year <= 2022:
                patents.append({'lad_code': code, 'year': year, 'fractional_patents': float(rng.uniform(0, 200))})
            if year >= 2018:
                grants.append({'lad_code': code, 'year': year, 'fractional_grants': float(rng.uniform(0, 300))})
        for year in range(2010, 2024):
            productivity.append({'lad_code': code, 'date': f'{year}-12-31', 'nominal_gvab_hour_smoothed': prod0 + prodtrend * (year - 2010) + rng.normal()})
        for year in range(2015, 2024):
            earnings.append({'lad_code': code, 'date': f'{year}-12-31', 'nominal_weekly_wage': wage0 + wagetrend * (year - 2015) + rng.normal()})
        for year in range(2016, 2024):
            housing.append({'lad_code': code, 'year': year, 'financial_year': f'{year - 1}-{year}',
                            'housebuilding_completions': int(rng.integers(0, 1000)), 'suppression_flag': None})
        for year in range(2012, 2025):
            migration.append({'lad_code': code, 'year': year, 'population': int(pop0 + (year - 2010) * 100),
                              'internal_net': int(rng.integers(-1000, 1000)), 'international_net': int(rng.integers(-1000, 1000))})
    for key, rows in zip(['population', 'business', 'business_2017', 'productivity', 'earnings', 'housing', 'migration', 'patents', 'grants'],
                         [population, businesses, active2017, productivity, earnings, housing, migration, patents, grants], strict=True):
        frames[key] = pd.DataFrame(rows)
    rows = []
    for code in codes[:350]:
        for year in aps.SOURCE_YEARS:
            for variable in aps.VARIABLE_CODES:
                suppressed = variable == '1207' and code == codes[0]
                rows.append({'lad_code': code, 'lad_name': names[code], 'year': year,
                             'date_code': f'{year}-12', 'date_name': f'Jan {year}-Dec {year}',
                             'geography_type': 'SYNTHETIC', 'geography_typecode': '0',
                             'variable_code': variable, 'variable_name': aps.VARIABLE_LABELS[variable],
                             'source_classification': aps.QUALIFICATION_CLASSIFICATION.get(variable, ''),
                             'measure_code': aps.MEASURE_CODE, 'measure_name': 'Percent',
                             'obs_value': None if suppressed else float(rng.uniform(15, 90)),
                             'obs_status': 'B' if suppressed else 'A', 'obs_status_name': 'Synthetic missing' if suppressed else 'Synthetic numeric',
                             'obs_conf': '0', 'obs_conf_name': 'Synthetic', 'urn': 'SYNTHETIC'})
    frames['nomis'] = pd.DataFrame(rows)
    rows = []
    for code in ni.NI_LAD_NAMES:
        for year in ni.SOURCE_YEARS:
            for indicator in ni.INDICATORS:
                missing = (indicator == 'part_time_employment_share' and year == 2017) or (indicator == 'youth_employment_rate' and year == 2022)
                framework = ('NVQ' if year <= 2021 else ni.QUALIFICATION_FRAMEWORK_RQF) if indicator == 'l4_quals_trend' else ''
                rows.append({'lad_code': code, 'lad_name': names[code], 'year': year, 'indicator': indicator,
                             'value': None if missing else float(rng.uniform(15, 90)), 'unit': 'percent',
                             'availability_status': ni.MISSING_STATUS if missing else ni.PUBLISHED_STATUS,
                             'source': 'SYNTHETIC; not NISRA observations', 'source_url': 'https://example.invalid/synthetic',
                             'source_file': 'SYNTHETIC.xlsx', 'sheet': 'Synthetic', 'cell': '' if missing else 'A1',
                             'publication_date': '2000-01-01', 'extraction_date': '2000-01-01',
                             'reliability_flag': ni.SMALL_SAMPLE_FLAG if indicator == 'youth_employment_rate' and not missing else '',
                             'qualification_framework': framework, 'source_header': 'SYNTHETIC',
                             'derivation': '100 - economic activity rate (ages 16-64)' if indicator == 'econ_inactivity_trend' else '',
                             'methodological_notes': 'SYNTHETIC fabricated demonstration; not a source record'})
    frames['nisra'] = pd.DataFrame(rows)
    manifest = {'schema_version': 1, 'data_release_id': 'synthetic-demo-v1', 'synthetic': True, 'sources': {}}
    for key, spec in contracts().items():
        path = destination / spec['path']
        path.parent.mkdir(parents=True, exist_ok=True)
        frames[key].to_csv(path, index=False, lineterminator='\n')
        manifest['sources'][key] = {field: spec[field] for field in ['counting_unit', 'year_basis', 'geography']}
        manifest['sources'][key].update({'column_units': {c: d['unit'] for c, d in spec['columns'].items() if 'unit' in d},
                                         'coverage': 'complete_for_declared_domain', 'source_vintage': 'SYNTHETIC-v1',
                                         'preparation_evidence': 'Fabricated with fixed random seed 734; no observed source values used'})
    (destination / 'input_manifest.json').write_text(json.dumps(manifest, indent=2) + '\n', encoding='utf-8')
    (destination / 'SYNTHETIC.txt').write_text('SYNTHETIC observations and invented GB geography. Not accepted index results.\n', encoding='utf-8')
    return frames
