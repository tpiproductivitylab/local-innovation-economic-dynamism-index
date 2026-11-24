"""Current input locations and compatibility with immutable historical evidence."""
from pathlib import Path


LEGACY_INPUT_PATHS = {
    'ons_sources/business_demography.csv': 'tpi_sources/business_demography.csv',
    'ons_sources/labour_productivity_la.csv': 'tpi_sources/labour_productivity_la.csv',
    'ons_sources/nominal_wages.csv': 'tpi_sources/nominal_wages.csv',
    'ons_sources/population_estimates.csv': 'tpi_sources/population_estimates.csv',
    'geo_sources/ITL_dict_2023.csv': 'tpi_sources/ITL_dict_2023.csv',
}
_CURRENT_INPUT_PATHS = {legacy: current for current, legacy in LEGACY_INPUT_PATHS.items()}


def resolve_input_path(root, relative):
    """Prefer the current location for both reading and fingerprint verification.

    Fall back to the historical location for an unchanged external input tree.
    Using the same preference for both operations prevents checking a legacy
    copy while scoring a different current copy when both are present.
    """
    root = Path(root)
    relative = Path(relative).as_posix()
    current = _CURRENT_INPUT_PATHS.get(relative, relative)
    path = root / current
    if path.exists() or current not in LEGACY_INPUT_PATHS:
        return path
    legacy = root / LEGACY_INPUT_PATHS[current]
    return legacy if legacy.exists() else path
