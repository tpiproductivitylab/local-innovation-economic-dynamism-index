from pathlib import Path
import pytest

from smc_index.cli import build
from smc_index.synthetic import make_synthetic
from smc_index.validation import DEFAULT_CONFIG


@pytest.fixture(scope='session')
def synthetic(tmp_path_factory):
    path = tmp_path_factory.mktemp('demo') / 'inputs'
    make_synthetic(path)
    return path


@pytest.fixture(scope='session')
def baseline(synthetic, tmp_path_factory):
    path = tmp_path_factory.mktemp('baseline') / 'results'
    build(synthetic, path, DEFAULT_CONFIG, 'synthetic-2023-fit-v1', kind='synthetic')
    return path
