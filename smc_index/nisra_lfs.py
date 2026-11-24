"""Validated NISRA LFS source support for Northern Ireland labour indicators.

The source snapshot is deliberately separate from the Great Britain Nomis APS
snapshot.  NISRA's shaded, small-sample estimates remain usable numeric values;
only rows explicitly recorded as not published remain missing.
"""
from __future__ import annotations

from pathlib import Path
from typing import Iterable

import pandas as pd


SOURCE_YEARS = tuple(range(2017, 2024))
INDICATORS = (
    "employment_rate",
    "part_time_employment_share",
    "youth_employment_rate",
    "l4_quals_trend",
    "econ_inactivity_trend",
)
NI_LAD_NAMES = {
    "N09000001": "Antrim and Newtownabbey",
    "N09000002": "Armagh City, Banbridge and Craigavon",
    "N09000003": "Belfast",
    "N09000004": "Causeway Coast and Glens",
    "N09000005": "Derry City and Strabane",
    "N09000006": "Fermanagh and Omagh",
    "N09000007": "Lisburn and Castlereagh",
    "N09000008": "Mid and East Antrim",
    "N09000009": "Mid Ulster",
    "N09000010": "Newry, Mourne and Down",
    "N09000011": "Ards and North Down",
}
EXPECTED_NUMERIC_COUNTS = {
    "employment_rate": 77,
    "part_time_employment_share": 66,
    "youth_employment_rate": 66,
    "l4_quals_trend": 77,
    "econ_inactivity_trend": 77,
}
PUBLISHED_STATUS = "published_numeric"
MISSING_STATUS = "not_published"
SMALL_SAMPLE_FLAG = "small_sample_shaded"
QUALIFICATION_FRAMEWORK_RQF = (
    "RQF (methodology note; workbook header says NVQ)"
)
SNAPSHOT_COLUMNS = (
    "lad_code",
    "lad_name",
    "year",
    "indicator",
    "value",
    "unit",
    "availability_status",
    "source",
    "source_url",
    "source_file",
    "sheet",
    "cell",
    "publication_date",
    "extraction_date",
    "reliability_flag",
    "qualification_framework",
    "source_header",
    "derivation",
    "methodological_notes",
)


def validate_nisra_snapshot(frame: pd.DataFrame) -> None:
    """Validate the complete 11-council, five-indicator source matrix."""
    missing_columns = set(SNAPSHOT_COLUMNS) - set(frame.columns)
    if missing_columns:
        raise ValueError(
            f"NISRA snapshot is missing columns: {sorted(missing_columns)}"
        )

    key = ["lad_code", "year", "indicator"]
    duplicates = frame.duplicated(key)
    if duplicates.any():
        examples = frame.loc[duplicates, key].head().to_dict("records")
        raise ValueError(f"Duplicate NISRA LAD-year-indicator rows: {examples}")

    expected_index = pd.MultiIndex.from_product(
        [sorted(NI_LAD_NAMES), SOURCE_YEARS, INDICATORS], names=key
    )
    actual_index = pd.MultiIndex.from_frame(frame[key])
    missing_keys = expected_index.difference(actual_index)
    extra_keys = actual_index.difference(expected_index)
    if len(missing_keys) or len(extra_keys):
        raise ValueError(
            "NISRA snapshot must contain the complete 11 x 7 x 5 source matrix; "
            f"missing={list(missing_keys[:5])}, extra={list(extra_keys[:5])}"
        )

    actual_names = (
        frame[["lad_code", "lad_name"]]
        .drop_duplicates()
        .set_index("lad_code")["lad_name"]
        .to_dict()
    )
    if actual_names != NI_LAD_NAMES:
        raise ValueError(f"Unexpected Northern Ireland LAD mapping: {actual_names}")

    statuses = set(frame["availability_status"].dropna().unique())
    if statuses != {PUBLISHED_STATUS, MISSING_STATUS}:
        raise ValueError(f"Unexpected NISRA availability statuses: {statuses}")
    published = frame["availability_status"].eq(PUBLISHED_STATUS)
    if frame.loc[published, "value"].isna().any():
        raise ValueError("Published NISRA rows must have numeric values")
    if frame.loc[~published, "value"].notna().any():
        raise ValueError("Not-published NISRA rows must remain missing")
    if not frame.loc[published, "value"].between(0, 100).all():
        raise ValueError("Published NISRA percentage values must lie between 0 and 100")
    if set(frame["unit"].unique()) != {"percent"}:
        raise ValueError("All NISRA labour indicators must use percent units")

    missing = frame.loc[~published, key]
    expected_missing = pd.MultiIndex.from_tuples(
        [
            (code, 2017, "part_time_employment_share")
            for code in sorted(NI_LAD_NAMES)
        ]
        + [
            (code, 2022, "youth_employment_rate")
            for code in sorted(NI_LAD_NAMES)
        ],
        names=key,
    )
    if not pd.MultiIndex.from_frame(missing).sort_values().equals(
        expected_missing.sort_values()
    ):
        raise ValueError(
            "NISRA missingness must be exactly 2017 part-time and 2022 youth "
            "employment for all 11 councils"
        )

    actual_counts = (
        frame.loc[published].groupby("indicator").size().to_dict()
    )
    if actual_counts != EXPECTED_NUMERIC_COUNTS:
        raise ValueError(
            f"Unexpected NISRA published-observation counts: {actual_counts}"
        )

    flags = set(frame["reliability_flag"].fillna("").unique())
    if not flags <= {"", SMALL_SAMPLE_FLAG}:
        raise ValueError(f"Unexpected NISRA reliability flags: {flags}")
    if frame.loc[~published, "reliability_flag"].fillna("").ne("").any():
        raise ValueError("Not-published NISRA rows cannot carry reliability flags")

    required_provenance = [
        "source",
        "source_url",
        "source_file",
        "sheet",
        "publication_date",
        "extraction_date",
        "source_header",
        "methodological_notes",
    ]
    if frame[required_provenance].isna().any().any():
        raise ValueError("NISRA snapshot contains incomplete source provenance")
    if frame.loc[published, "cell"].isna().any():
        raise ValueError("Published NISRA rows must record an exact source cell")

    l4 = frame["indicator"].eq("l4_quals_trend")
    expected_framework = pd.Series("", index=frame.index, dtype=object)
    expected_framework.loc[l4 & frame["year"].le(2021)] = "NVQ"
    expected_framework.loc[l4 & frame["year"].ge(2022)] = (
        QUALIFICATION_FRAMEWORK_RQF
    )
    if not frame["qualification_framework"].fillna("").astype(str).eq(
        expected_framework
    ).all():
        raise ValueError("NISRA qualification-framework metadata is inconsistent")

    inactivity = frame["indicator"].eq("econ_inactivity_trend")
    if not frame.loc[inactivity, "derivation"].eq(
        "100 - economic activity rate (ages 16-64)"
    ).all():
        raise ValueError("NISRA inactivity rows must use the working-age activity rate")


def read_nisra_snapshot(path: Path) -> pd.DataFrame:
    frame = pd.read_csv(
        path,
        dtype={
            "lad_code": str,
            "year": int,
            "indicator": str,
            "availability_status": str,
        },
        keep_default_na=True,
    )
    validate_nisra_snapshot(frame)
    return frame


def indicator_source_rows(frame: pd.DataFrame, indicator_name: str) -> pd.DataFrame:
    if indicator_name not in INDICATORS:
        raise KeyError(f"Unknown NISRA LFS indicator: {indicator_name}")
    return (
        frame.loc[frame["indicator"].eq(indicator_name)]
        .sort_values(["lad_code", "year"])
        .reset_index(drop=True)
    )


def indicator_values(frame: pd.DataFrame, indicator_name: str) -> pd.DataFrame:
    """Return published numeric values, retaining shaded estimates.

    The reliability warning remains available in ``indicator_source_rows`` and
    the source CSV.  It does not turn an official numeric estimate into a
    missing value.
    """
    selected = indicator_source_rows(frame, indicator_name)
    valid = selected[selected["availability_status"].eq(PUBLISHED_STATUS)]
    if valid["value"].isna().any():
        raise ValueError(f"{indicator_name} contains a published row without a value")
    return valid[["lad_code", "year", "value"]].reset_index(drop=True)


def expected_ni_lad_codes() -> Iterable[str]:
    return NI_LAD_NAMES.keys()
