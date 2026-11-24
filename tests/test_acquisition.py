from pathlib import Path
import pytest

from smc_index.acquisition import refresh
from smc_index.nomis_aps import _query_url, VARIABLE_CODES, DATE_CODES
from smc_index import acquisition


def test_refresh_queries_are_explicit():
    url = _query_url(['E06000001'])
    assert 'NM_17_5' in url and 'measures=20599' in url
    assert ','.join(VARIABLE_CODES) in url and ','.join(DATE_CODES) in url


def test_refresh_is_isolated_and_records_metadata(synthetic, tmp_path, monkeypatch):
    import pandas as pd
    monkeypatch.setattr(acquisition.nomis_aps, 'download_aps_snapshot', lambda codes: (pd.DataFrame({'synthetic': [1]}), {'dataset': 'mock-only'}))
    stage = tmp_path / 'staging'
    record = refresh('nomis', stage, synthetic / 'geo_sources/ITL_dict_2023.csv')
    assert record['purpose'].startswith('Unapproved')
    assert (stage / 'acquisition.json').exists()
    assert (stage / 'nomis_aps_gb_2017_2023.csv').exists()
    with pytest.raises(FileExistsError):
        refresh('nomis', stage, synthetic / 'geo_sources/ITL_dict_2023.csv')
