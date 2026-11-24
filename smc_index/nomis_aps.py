"""Official Nomis APS source support for the SMC Dynamism Index.

The five Great Britain APS indicators are sourced directly from Nomis dataset
NM_17_5 through this module. Legacy upstream employment exports are excluded
from this standalone candidate.  The raw snapshot keeps
Nomis observation statuses; only status ``A`` observations may enter indicator
calculations.
"""
from __future__ import annotations

from io import BytesIO
import json
from pathlib import Path
import time
from typing import Iterable
import urllib.error
import urllib.parse
import urllib.request

import pandas as pd


DATASET_ID = "NM_17_5"
DATASET_MNEMONIC = "APSNEW"
DATA_API_URL = f"https://www.nomisweb.co.uk/api/v01/dataset/{DATASET_ID}.data.csv"
DATASET_DEFINITION_URL = (
    f"https://www.nomisweb.co.uk/api/v01/dataset/{DATASET_ID}.def.sdmx.json"
)
VARIABLE_DEFINITION_URL = (
    f"https://www.nomisweb.co.uk/api/v01/dataset/{DATASET_ID}/variable/"
    "45,202,1207,111,290,1902.def.sdmx.json"
)
STATUS_DEFINITION_URL = (
    "https://www.nomisweb.co.uk/api/v01/codelist/CL_OBS_STATUS.def.sdmx.json"
)
MEASURE_CODE = "20599"
SOURCE_YEARS = tuple(range(2017, 2024))
DATE_CODES = tuple(f"{year}-12" for year in SOURCE_YEARS)
VALID_STATUSES = frozenset({"A", "B", "F", "Q"})
MISSING_STATUSES = frozenset({"B", "F", "Q"})

VARIABLE_LABELS = {
    "45": "Employment rate - aged 16-64",
    "202": "% in employment working part-time - aged 16-64",
    "1207": "Employment rate - aged 16-24",
    "111": "% who are economically inactive - aged 16-64",
    "290": "% with NVQ4+ - aged 16-64",
    "1902": "% with RQF4+ - aged 16-64",
}
VARIABLE_CODES = tuple(VARIABLE_LABELS)
INDICATOR_VARIABLE_CODES = {
    "employment_rate": ("45",),
    "part_time_employment_share": ("202",),
    "youth_employment_rate": ("1207",),
    "econ_inactivity_trend": ("111",),
    "l4_quals_trend": ("290", "1902"),
}
QUALIFICATION_CLASSIFICATION = {"290": "NVQ", "1902": "RQF"}

API_SELECT = (
    "date,date_name,geography_code,geography_name,geography_type,"
    "geography_typecode,variable,variable_name,measures,measures_name,"
    "obs_value,obs_status,obs_status_name,obs_conf,obs_conf_name,urn"
)
API_TO_SNAPSHOT_COLUMNS = {
    "DATE": "date_code",
    "DATE_NAME": "date_name",
    "GEOGRAPHY_CODE": "lad_code",
    "GEOGRAPHY_NAME": "lad_name",
    "GEOGRAPHY_TYPE": "geography_type",
    "GEOGRAPHY_TYPECODE": "geography_typecode",
    "VARIABLE": "variable_code",
    "VARIABLE_NAME": "variable_name",
    "MEASURES": "measure_code",
    "MEASURES_NAME": "measure_name",
    "OBS_VALUE": "obs_value",
    "OBS_STATUS": "obs_status",
    "OBS_STATUS_NAME": "obs_status_name",
    "OBS_CONF": "obs_conf",
    "OBS_CONF_NAME": "obs_conf_name",
    "URN": "urn",
}
SNAPSHOT_COLUMNS = (
    "lad_code",
    "lad_name",
    "year",
    "date_code",
    "date_name",
    "geography_type",
    "geography_typecode",
    "variable_code",
    "variable_name",
    "source_classification",
    "measure_code",
    "measure_name",
    "obs_value",
    "obs_status",
    "obs_status_name",
    "obs_conf",
    "obs_conf_name",
    "urn",
)


def _read_url(url: str, *, attempts: int = 3, timeout: int = 120) -> bytes:
    """Read an official Nomis URL with short retries for transient failures."""
    request = urllib.request.Request(
        url,
        headers={"User-Agent": "SMC-Dynamism-Index-Nomis-APS/1.0"},
    )
    for attempt in range(1, attempts + 1):
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                return response.read()
        except (urllib.error.URLError, TimeoutError):
            if attempt == attempts:
                raise
            time.sleep(attempt)
    raise RuntimeError("unreachable")


def _read_json_url(url: str) -> dict:
    return json.loads(_read_url(url).decode("utf-8-sig"))


def read_gb_lad_codes(geography_path: Path) -> list[str]:
    """Return the 350 England, Scotland and Wales LAD codes in the project lookup."""
    geography = pd.read_csv(geography_path, dtype={"lad_code": str})
    codes = sorted(
        code
        for code in geography["lad_code"].dropna().unique()
        if code.startswith(("E", "S", "W"))
    )
    nation_counts = pd.Series([code[0] for code in codes]).value_counts().to_dict()
    expected_counts = {"E": 296, "S": 32, "W": 22}
    if len(codes) != 350 or nation_counts != expected_counts:
        raise ValueError(
            "Expected 350 GB LADs (296 England, 32 Scotland, 22 Wales) in "
            f"{geography_path}; found {len(codes)} with {nation_counts}"
        )
    return codes


def _variable_metadata() -> tuple[dict[str, str], str]:
    definition = _read_json_url(VARIABLE_DEFINITION_URL)["structure"]
    codes = definition["codelists"]["codelist"][0]["code"]
    labels = {
        str(item["value"]): item["description"]["value"]
        for item in codes
    }
    prepared = definition["header"]["prepared"]
    if labels != VARIABLE_LABELS:
        raise ValueError(
            "Nomis APS variable metadata does not match the expected definitions: "
            f"{labels}"
        )
    return labels, prepared


def _dataset_metadata() -> dict:
    definition = _read_json_url(DATASET_DEFINITION_URL)["structure"]
    key_family = definition["keyfamilies"]["keyfamily"][0]
    annotations = {
        item["annotationtitle"]: item.get("annotationtext")
        for item in key_family["annotations"]["annotation"]
    }
    if annotations.get("Mnemonic", "").upper() != DATASET_MNEMONIC:
        raise ValueError(f"Unexpected Nomis dataset mnemonic: {annotations.get('Mnemonic')}")
    return {
        "name": key_family["name"]["value"],
        "prepared_at": definition["header"]["prepared"],
        "last_updated": annotations.get("LastUpdated"),
        "last_revised": annotations.get("LastRevised"),
        "status": annotations.get("Status"),
        "units": annotations.get("Units"),
    }


def _status_metadata() -> dict[str, str]:
    definition = _read_json_url(STATUS_DEFINITION_URL)["structure"]
    codes = definition["codelists"]["codelist"][0]["code"]
    descriptions: dict[str, str] = {}
    for item in codes:
        code = str(item["value"])
        if code in VALID_STATUSES and code not in descriptions:
            descriptions[code] = item.get("description", {}).get("value", "")
    if set(descriptions) != VALID_STATUSES:
        raise ValueError(f"Nomis status metadata is missing expected codes: {descriptions}")
    return descriptions


def _query_url(lad_codes: Iterable[str]) -> str:
    params = {
        "geography": ",".join(lad_codes),
        "date": ",".join(DATE_CODES),
        "variable": ",".join(VARIABLE_CODES),
        "measures": MEASURE_CODE,
        "select": API_SELECT,
    }
    return DATA_API_URL + "?" + urllib.parse.urlencode(params, safe=",")


def _normalise_api_frame(frame: pd.DataFrame) -> pd.DataFrame:
    missing_columns = set(API_TO_SNAPSHOT_COLUMNS) - set(frame.columns)
    if missing_columns:
        raise ValueError(f"Nomis response is missing columns: {sorted(missing_columns)}")

    out = frame.rename(columns=API_TO_SNAPSHOT_COLUMNS)[
        list(API_TO_SNAPSHOT_COLUMNS.values())
    ].copy()
    out["year"] = out["date_code"].str.slice(0, 4).astype(int)
    out["variable_code"] = out["variable_code"].astype(str)
    out["measure_code"] = out["measure_code"].astype(str)
    out["geography_typecode"] = pd.to_numeric(
        out["geography_typecode"], errors="raise"
    ).astype(int)
    out["obs_value"] = pd.to_numeric(out["obs_value"], errors="raise")
    out["source_classification"] = (
        out["variable_code"].map(QUALIFICATION_CLASSIFICATION).fillna("")
    )
    variable_order = {code: position for position, code in enumerate(VARIABLE_CODES)}
    out["_variable_order"] = out["variable_code"].map(variable_order)
    out = out.sort_values(["lad_code", "year", "_variable_order"]).drop(
        columns="_variable_order"
    )
    return out[list(SNAPSHOT_COLUMNS)].reset_index(drop=True)


def validate_aps_snapshot(
    frame: pd.DataFrame,
    *,
    expected_lad_codes: Iterable[str] | None = None,
) -> None:
    """Validate coverage, definitions, uniqueness and Nomis status/value semantics."""
    missing_columns = set(SNAPSHOT_COLUMNS) - set(frame.columns)
    if missing_columns:
        raise ValueError(f"APS snapshot is missing columns: {sorted(missing_columns)}")

    duplicate_keys = frame.duplicated(["lad_code", "year", "variable_code"])
    if duplicate_keys.any():
        examples = frame.loc[
            duplicate_keys, ["lad_code", "year", "variable_code"]
        ].head().to_dict("records")
        raise ValueError(f"Duplicate APS LAD-year-variable rows: {examples}")

    statuses = set(frame["obs_status"].dropna().unique())
    if not statuses <= VALID_STATUSES or frame["obs_status"].isna().any():
        raise ValueError(f"Unexpected or missing Nomis observation statuses: {statuses}")
    invalid_numeric = frame["obs_status"].isin(MISSING_STATUSES) & frame["obs_value"].notna()
    if invalid_numeric.any():
        examples = frame.loc[
            invalid_numeric,
            ["lad_code", "year", "variable_code", "obs_status", "obs_value"],
        ].head().to_dict("records")
        raise ValueError(f"Suppressed/unavailable APS rows contain numeric values: {examples}")
    valid_missing = frame["obs_status"].eq("A") & frame["obs_value"].isna()
    if valid_missing.any():
        raise ValueError("Nomis status A rows must contain numeric OBS_VALUE values")
    if not frame.loc[frame["obs_status"].eq("A"), "obs_value"].between(0, 100).all():
        raise ValueError("Valid APS percentage values must lie between 0 and 100")

    if set(frame["year"].unique()) != set(SOURCE_YEARS):
        raise ValueError(f"APS snapshot must cover years {SOURCE_YEARS}")
    if set(frame["date_code"].unique()) != set(DATE_CODES):
        raise ValueError(f"APS snapshot must cover date codes {DATE_CODES}")
    if set(frame["variable_code"].unique()) != set(VARIABLE_CODES):
        raise ValueError(f"APS snapshot must contain variables {VARIABLE_CODES}")
    if set(frame["measure_code"].unique()) != {MEASURE_CODE}:
        raise ValueError(f"APS snapshot must use Nomis measure {MEASURE_CODE}")

    actual_labels = (
        frame[["variable_code", "variable_name"]]
        .drop_duplicates()
        .set_index("variable_code")["variable_name"]
        .to_dict()
    )
    if actual_labels != VARIABLE_LABELS:
        raise ValueError(f"Unexpected APS variable definitions: {actual_labels}")

    expected_classification = frame["variable_code"].map(
        QUALIFICATION_CLASSIFICATION
    ).fillna("")
    if not frame["source_classification"].fillna("").equals(expected_classification):
        raise ValueError("APS qualification classification metadata is inconsistent")

    actual_lad_codes = set(frame["lad_code"].unique())
    expected_codes = (
        set(expected_lad_codes) if expected_lad_codes is not None else actual_lad_codes
    )
    if len(expected_codes) != 350 or actual_lad_codes != expected_codes:
        missing = sorted(expected_codes - actual_lad_codes)[:10]
        extra = sorted(actual_lad_codes - expected_codes)[:10]
        raise ValueError(
            "APS snapshot must cover the expected 350 GB LADs; "
            f"missing={missing}, extra={extra}"
        )

    expected_index = pd.MultiIndex.from_product(
        [sorted(expected_codes), SOURCE_YEARS, VARIABLE_CODES],
        names=["lad_code", "year", "variable_code"],
    )
    actual_index = pd.MultiIndex.from_frame(
        frame[["lad_code", "year", "variable_code"]]
    )
    missing_keys = expected_index.difference(actual_index)
    extra_keys = actual_index.difference(expected_index)
    if len(missing_keys) or len(extra_keys):
        raise ValueError(
            "APS snapshot has incomplete or unexpected LAD-year-variable coverage; "
            f"missing={list(missing_keys[:5])}, extra={list(extra_keys[:5])}"
        )


def download_aps_snapshot(
    lad_codes: Iterable[str],
    *,
    chunk_size: int = 50,
) -> tuple[pd.DataFrame, dict]:
    """Download and validate the official 2017-2023 GB APS snapshot from Nomis."""
    codes = sorted(set(lad_codes))
    if len(codes) != 350:
        raise ValueError(f"Expected 350 unique GB LAD codes, found {len(codes)}")

    labels, variable_metadata_prepared = _variable_metadata()
    dataset_metadata = _dataset_metadata()
    status_metadata = _status_metadata()

    frames = []
    for offset in range(0, len(codes), chunk_size):
        chunk = codes[offset : offset + chunk_size]
        raw = pd.read_csv(
            BytesIO(_read_url(_query_url(chunk))),
            dtype={"DATE": str, "GEOGRAPHY_CODE": str, "VARIABLE": str},
        )
        frames.append(_normalise_api_frame(raw))

    snapshot = pd.concat(frames, ignore_index=True)
    variable_order = {code: position for position, code in enumerate(VARIABLE_CODES)}
    snapshot["_variable_order"] = snapshot["variable_code"].map(variable_order)
    snapshot = snapshot.sort_values(["lad_code", "year", "_variable_order"]).drop(
        columns="_variable_order"
    ).reset_index(drop=True)
    validate_aps_snapshot(snapshot, expected_lad_codes=codes)

    source_metadata = {
        "dataset": dataset_metadata,
        "official_variable_labels": labels,
        "variable_metadata_prepared_at": variable_metadata_prepared,
        "official_status_descriptions": status_metadata,
        "chunk_size": chunk_size,
    }
    return snapshot, source_metadata


def read_aps_snapshot(
    path: Path,
    *,
    expected_lad_codes: Iterable[str] | None = None,
) -> pd.DataFrame:
    frame = pd.read_csv(
        path,
        dtype={
            "lad_code": str,
            "date_code": str,
            "variable_code": str,
            "measure_code": str,
            "obs_status": str,
            "obs_conf": str,
        },
    )
    validate_aps_snapshot(frame, expected_lad_codes=expected_lad_codes)
    return frame


def indicator_source_rows(frame: pd.DataFrame, indicator_name: str) -> pd.DataFrame:
    """Return the raw source rows selected for one SMC APS indicator."""
    if indicator_name not in INDICATOR_VARIABLE_CODES:
        raise KeyError(f"Unknown Nomis APS indicator: {indicator_name}")

    if indicator_name == "l4_quals_trend":
        selected = frame[
            ((frame["year"] <= 2021) & frame["variable_code"].eq("290"))
            | ((frame["year"] >= 2022) & frame["variable_code"].eq("1902"))
        ].copy()
    else:
        variable_code = INDICATOR_VARIABLE_CODES[indicator_name][0]
        selected = frame[frame["variable_code"].eq(variable_code)].copy()
    return selected.sort_values(["lad_code", "year"]).reset_index(drop=True)


def indicator_values(frame: pd.DataFrame, indicator_name: str) -> pd.DataFrame:
    """Select status-A values for one SMC APS indicator.

    Qualifications use the official NVQ4+ series through 2021 and RQF4+ from
    2022.  This is an intentional unadjusted classification splice documented in
    ``docs/input_preparation.md``.
    """
    selected = indicator_source_rows(frame, indicator_name)

    invalid_numeric = selected["obs_status"].isin(MISSING_STATUSES) & selected[
        "obs_value"
    ].notna()
    if invalid_numeric.any():
        raise ValueError(
            f"{indicator_name} contains numeric B/F/Q observations; refusing to use them"
        )
    valid = selected[selected["obs_status"].eq("A")].copy()
    if valid["obs_value"].isna().any():
        raise ValueError(f"{indicator_name} has status A rows without numeric values")
    return (
        valid[["lad_code", "year", "obs_value"]]
        .rename(columns={"obs_value": "value"})
        .sort_values(["lad_code", "year"])
        .reset_index(drop=True)
    )
