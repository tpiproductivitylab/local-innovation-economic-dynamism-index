"""Accepted source-table readers. Call configure_input_root before extraction."""
from functools import lru_cache
from pathlib import Path

import pandas as pd

from .nisra_lfs import indicator_values as nisra_indicator_values, read_nisra_snapshot
from .input_paths import resolve_input_path
from .nomis_aps import (
    indicator_values as nomis_indicator_values,
    read_aps_snapshot,
    read_gb_lad_codes,
)

INPUT_ROOT = ONS_SOURCES_DIR = PATENT_SOURCES_DIR = GRANT_SOURCES_DIR = None
NISRA_SOURCES_DIR = NOMIS_APS_PATH = NISRA_LFS_PATH = None


def configure_input_root(root):
    """Set one explicit input tree and clear per-run source caches."""
    global INPUT_ROOT, ONS_SOURCES_DIR, PATENT_SOURCES_DIR, GRANT_SOURCES_DIR
    global NISRA_SOURCES_DIR, NOMIS_APS_PATH, NISRA_LFS_PATH
    root = Path(root).resolve()
    INPUT_ROOT = root
    ONS_SOURCES_DIR = root / 'ons_sources'
    PATENT_SOURCES_DIR = root / 'patent_sources'
    GRANT_SOURCES_DIR = root / 'grant_sources'
    NISRA_SOURCES_DIR = root / 'nisra_sources'
    NOMIS_APS_PATH = ONS_SOURCES_DIR / 'nomis_aps_gb_2017_2023.csv'
    NISRA_LFS_PATH = NISRA_SOURCES_DIR / 'nisra_lfs_ni_2017_2023.csv'
    for value in list(globals().values()):
        if callable(value) and hasattr(value, 'cache_clear'):
            value.cache_clear()



def _read_dated_source(name):
    return pd.read_csv(resolve_input_path(INPUT_ROOT, f'ons_sources/{name}.csv'), parse_dates=['date'])


@lru_cache(maxsize=None)
def _business_demography_raw():
    return _read_dated_source('business_demography').assign(year=lambda d: d['date'].dt.year)


@lru_cache(maxsize=None)
def _patent_business_denominator_raw():
    current = _business_demography_raw()[['lad_code', 'year', 'count_active_business']]
    active_2017 = pd.read_csv(
        ONS_SOURCES_DIR / 'business_demography_active_business_2017_2023_lad.csv'
    )[['lad_code', 'year', 'count_active_business']]
    return pd.concat([active_2017, current], ignore_index=True)


def get_firm_entry_rate():
    df = _business_demography_raw()
    return (df[['lad_code', 'year', 'per_new_business']]
            .rename(columns={'per_new_business': 'value'})
            .dropna(subset=['value']))


def get_high_growth_firm_rate():
    df = _business_demography_raw()
    return (df[['lad_code', 'year', 'per_highgrowth_business']]
            .rename(columns={'per_highgrowth_business': 'value'})
            .dropna(subset=['value']))


def get_business_density_growth():
    df = _business_demography_raw()
    return (df[['lad_code', 'year', 'business_density']]
            .rename(columns={'business_density': 'value'})
            .dropna(subset=['value']))


def get_firm_exit_rate():
    df = _business_demography_raw()
    return (df[['lad_code', 'year', 'per_death_business']]
            .rename(columns={'per_death_business': 'value'})
            .dropna(subset=['value']))


@lru_cache(maxsize=None)
def _labour_productivity_raw():
    return _read_dated_source('labour_productivity_la').assign(year=lambda d: d['date'].dt.year)


def get_gva_hour_growth():
    df = _labour_productivity_raw()
    return (df[['lad_code', 'year', 'nominal_gvab_hour_smoothed']]
            .rename(columns={'nominal_gvab_hour_smoothed': 'value'})
            .dropna(subset=['value']))




@lru_cache(maxsize=None)
def _nomis_aps_raw():
    gb_lad_codes = read_gb_lad_codes(resolve_input_path(INPUT_ROOT, 'geo_sources/ITL_dict_2023.csv'))
    return read_aps_snapshot(NOMIS_APS_PATH, expected_lad_codes=gb_lad_codes)


@lru_cache(maxsize=None)
def _nisra_lfs_raw():
    return read_nisra_snapshot(NISRA_LFS_PATH)


def _combined_labour_indicator(indicator_name):
    """Append official NI values to the unchanged official GB values."""
    gb = nomis_indicator_values(_nomis_aps_raw(), indicator_name)
    ni = nisra_indicator_values(_nisra_lfs_raw(), indicator_name)
    combined = pd.concat([gb, ni], ignore_index=True)
    duplicates = combined.duplicated(['lad_code', 'year'])
    if duplicates.any():
        examples = combined.loc[duplicates, ['lad_code', 'year']].head().to_dict('records')
        raise ValueError(
            f'Duplicate GB/NI rows for {indicator_name}: {examples}'
        )
    return combined.sort_values(['lad_code', 'year']).reset_index(drop=True)


def get_employment_rate():
    return _combined_labour_indicator('employment_rate')


def get_l4_quals_trend():
    return _combined_labour_indicator('l4_quals_trend')


def get_part_time_employment_share():
    return _combined_labour_indicator('part_time_employment_share')


def get_youth_employment_rate():
    return _combined_labour_indicator('youth_employment_rate')




def get_econ_inactivity_trend():
    return _combined_labour_indicator('econ_inactivity_trend')


@lru_cache(maxsize=None)
def _nominal_wages_raw():
    return _read_dated_source('nominal_wages').assign(year=lambda d: d['date'].dt.year)


def get_median_earnings_growth():
    df = _nominal_wages_raw()
    return (df[['lad_code', 'year', 'nominal_weekly_wage']]
            .rename(columns={'nominal_weekly_wage': 'value'})
            .dropna(subset=['value']))


def get_housing_completions_per_1000():
    completions = pd.read_csv(ONS_SOURCES_DIR / 'housebuilding_completions.csv')
    population = pd.read_csv(resolve_input_path(INPUT_ROOT, 'ons_sources/population_estimates.csv'), parse_dates=['date'])
    population['year'] = population['date'].dt.year
    df = completions.merge(
        population[['lad_code', 'year', 'all_ages_total']],
        on=['lad_code', 'year'],
        how='left',
    )
    df['value'] = df['housebuilding_completions'] / df['all_ages_total'] * 1000
    return df[['lad_code', 'year', 'value']].dropna(subset=['value'])


@lru_cache(maxsize=None)
def _mye_components_raw():
    return pd.read_csv(ONS_SOURCES_DIR / 'mye_components_uk_2011_2024.csv')


def get_net_internal_migration_rate():
    df = _mye_components_raw().copy()
    df['value'] = df['internal_net'] / df['population'] * 1000
    return df[['lad_code', 'year', 'value']].dropna(subset=['value'])


def get_net_international_migration_rate():
    df = _mye_components_raw().copy()
    df['value'] = df['international_net'] / df['population'] * 1000
    return df[['lad_code', 'year', 'value']].dropna(subset=['value'])


@lru_cache(maxsize=None)
def _orbis_patents_lad_year_raw():
    return pd.read_csv(PATENT_SOURCES_DIR / 'orbis_ip_patents_lad_year.csv')


def get_patents_per_1000_firms():
    patents = _orbis_patents_lad_year_raw()
    businesses = _patent_business_denominator_raw()
    businesses = businesses.query("2017 <= year <= 2022")
    df = businesses.merge(
        patents[['lad_code', 'year', 'fractional_patents']],
        on=['lad_code', 'year'],
        how='left',
    )
    df['fractional_patents'] = df['fractional_patents'].fillna(0)
    df['value'] = df['fractional_patents'] / df['count_active_business'] * 1000
    return df[['lad_code', 'year', 'value']].dropna(subset=['value'])


@lru_cache(maxsize=None)
def _gtr_all_projects_grants_lad_year_raw():
    return pd.read_csv(GRANT_SOURCES_DIR / 'gtr_all_projects_fractional_participant_grants_lad_year.csv')


def get_innovation_grants_per_1000_firms():
    grants = _gtr_all_projects_grants_lad_year_raw()
    businesses = _business_demography_raw()[['lad_code', 'year', 'count_active_business']]
    businesses = businesses.query("2018 <= year <= 2023")
    df = businesses.merge(
        grants[['lad_code', 'year', 'fractional_grants']],
        on=['lad_code', 'year'],
        how='left',
    )
    df['fractional_grants'] = df['fractional_grants'].fillna(0)
    df['value'] = df['fractional_grants'] / df['count_active_business'] * 1000
    return df[['lad_code', 'year', 'value']].dropna(subset=['value'])






EXTRACTORS = {
    'firm_entry_rate': get_firm_entry_rate,
    'firm_exit_rate': get_firm_exit_rate,
    'high_growth_firm_rate': get_high_growth_firm_rate,
    'business_density_growth': get_business_density_growth,
    'gva_hour_growth': get_gva_hour_growth,
    'employment_rate': get_employment_rate,
    'part_time_employment_share': get_part_time_employment_share,
    'youth_employment_rate': get_youth_employment_rate,
    'l4_quals_trend': get_l4_quals_trend,
    'econ_inactivity_trend': get_econ_inactivity_trend,
    'patents_per_1000_firms': get_patents_per_1000_firms,
    'innovation_grants_per_1000_firms': get_innovation_grants_per_1000_firms,
    'housing_completions_per_1000': get_housing_completions_per_1000,
    'median_earnings_growth': get_median_earnings_growth,
    'net_internal_migration_rate': get_net_internal_migration_rate,
    'net_international_migration_rate': get_net_international_migration_rate,
}
