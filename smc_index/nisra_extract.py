"""Retained official NISRA workbook download and extraction functions.

Exposed through ``smc-index refresh nisra`` with explicit staging/raw paths.
Source URLs, cells and accepted statistical treatments are preserved.
"""
from __future__ import annotations

import argparse
from datetime import date
import hashlib
import json
from pathlib import Path
import time
import urllib.error
import urllib.request

import pandas as pd
from openpyxl import load_workbook

from .nisra_lfs import (
    INDICATORS,
    MISSING_STATUS,
    NI_LAD_NAMES,
    PUBLISHED_STATUS,
    QUALIFICATION_FRAMEWORK_RQF,
    SMALL_SAMPLE_FLAG,
    SNAPSHOT_COLUMNS,
    SOURCE_YEARS,
    validate_nisra_snapshot,
)


SOURCE_NAME = "Northern Ireland Statistics and Research Agency Labour Force Survey"

SOURCE_SPECS = {
    "lfs_lgd_2009_2023.xlsx": {
        "url": "https://www.nisra.gov.uk/system/files/statistics/LFS-LGD-2009-2023.xlsx",
        "page_url": "https://www.nisra.gov.uk/publications/labour-force-survey-tables-local-government-districts-2009-2023",
        "publication_date": "2024-07-09",
    },
    "lfs_lgd_2009_2025.xlsx": {
        "url": "https://www.nisra.gov.uk/system/files/statistics/2026-09/Labour%20Force%20Survey%20-%20Tables%20for%20Local%20Government%20Districts%202009%20to%202025.xlsx",
        "page_url": "https://www.nisra.gov.uk/publications/labour-force-survey-tables-local-government-districts-2009-2025",
        "publication_date": "2026-07-30",
    },
    "labour_market_status_2017.xlsx": {
        "url": "https://www.nisra.gov.uk/system/files/statistics/LFSAR-1-Labour-market-structure-2017.XLSX",
        "page_url": "https://www.nisra.gov.uk/publications/annual-report-tables-2017",
        "publication_date": "2018-09-25",
    },
    "labour_market_status_2018.xlsx": {
        "url": "https://www.nisra.gov.uk/system/files/statistics/LFSAR-1-Labour-Market-Status-2018_0.XLSX",
        "page_url": "https://www.nisra.gov.uk/publications/annual-report-tables-2018",
        "publication_date": "2019-06-18",
    },
    "labour_market_status_2019.xlsx": {
        "url": "https://www.nisra.gov.uk/system/files/statistics/LFSAR-1-Labour-Market-Status-2019.XLSX",
        "page_url": "https://www.nisra.gov.uk/publications/annual-report-tables-2019",
        "publication_date": "2020-10-01",
    },
    "labour_market_status_2020.xlsx": {
        "url": "https://www.nisra.gov.uk/system/files/statistics/Labour-market-status-2020_1.XLSX",
        "page_url": "https://www.nisra.gov.uk/publications/labour-force-survey-annual-tables-2020",
        "publication_date": "2021-11-23",
    },
    "labour_market_structure_2021.xlsx": {
        "url": "https://www.nisra.gov.uk/system/files/statistics/Labour-Market-Structure-2021.XLSX",
        "page_url": "https://www.nisra.gov.uk/publications/labour-force-survey-annual-summary-report-2021",
        "publication_date": "2022-11-23",
    },
    "labour_market_status_2022.xlsx": {
        "url": "https://www.nisra.gov.uk/system/files/statistics/Labour-Market-Status-2022.XLSX",
        "page_url": "https://www.nisra.gov.uk/publications/labour-force-survey-annual-tables-2022",
        "publication_date": "2023-10-24",
    },
    "labour_market_structure_2023.xlsx": {
        "url": "https://www.nisra.gov.uk/system/files/statistics/labour-market-structure-2023.xlsx",
        "page_url": "https://www.nisra.gov.uk/publications/labour-force-survey-annual-tables-2023",
        "publication_date": "2024-07-09",
    },
    "employment_by_council_2019.xlsx": {
        "url": "https://www.nisra.gov.uk/system/files/statistics/Indicator-34-sub-population-tables-2019.XLSX",
        "page_url": "https://www.nisra.gov.uk/publications/annual-report-tables-2019",
        "publication_date": "2020-10-01",
    },
    "TblLFS999.xlsx": {
        "url": "https://www.nisra.gov.uk/system/files/statistics/TblLFS999.XLSX",
        "page_url": "https://www.nisra.gov.uk/statistics/labour-market-and-social-welfare/labour-force-survey",
        "publication_date": "2022-11-24",
    },
}

PART_TIME_FILES = {
    2018: "labour_market_status_2018.xlsx",
    2019: "labour_market_status_2019.xlsx",
    2020: "labour_market_status_2020.xlsx",
    2021: "labour_market_structure_2021.xlsx",
    2022: "labour_market_status_2022.xlsx",
    2023: "labour_market_structure_2023.xlsx",
}

NAME_TO_CODE = {name: code for code, name in NI_LAD_NAMES.items()}
NAME_ALIASES = {
    "Newry Mourne and Down": "Newry, Mourne and Down",
}


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _download(url: str, path: Path, *, attempts: int = 4) -> None:
    request = urllib.request.Request(
        url, headers={"User-Agent": "SMC-Dynamism-Index-NISRA-LFS/1.0"}
    )
    temporary = path.with_suffix(path.suffix + ".download")
    for attempt in range(1, attempts + 1):
        try:
            with urllib.request.urlopen(request, timeout=120) as response:
                data = response.read()
            temporary.write_bytes(data)
            temporary.replace(path)
            return
        except (urllib.error.URLError, TimeoutError):
            if temporary.exists():
                temporary.unlink()
            if attempt == attempts:
                raise
            time.sleep(attempt * 2)


def download_sources(source_dir: Path) -> None:
    source_dir.mkdir(parents=True, exist_ok=True)
    for filename, spec in SOURCE_SPECS.items():
        print(f"Downloading {filename}")
        _download(spec["url"], source_dir / filename)


def _canonical_name(value: object) -> str:
    name = str(value).strip()
    return NAME_ALIASES.get(name, name)


def _lad_code(value: object) -> str:
    name = _canonical_name(value)
    if name not in NAME_TO_CODE:
        raise ValueError(f"Unexpected NISRA council name: {value!r}")
    return NAME_TO_CODE[name]


def _small_sample_flag(cell) -> str:
    """Return NISRA's shaded-cell warning while retaining the numeric value."""
    fill = cell.fill
    if (
        fill.fill_type == "solid"
        and fill.fgColor.type == "theme"
        and float(fill.fgColor.tint or 0) < -0.05
    ):
        return SMALL_SAMPLE_FLAG
    return ""


def _row(
    *,
    lad_code: str,
    year: int,
    indicator: str,
    value: float | None,
    source_file: str,
    sheet: str,
    cell: str,
    extraction_date: str,
    source_header: str,
    methodological_notes: str,
    reliability_flag: str = "",
    qualification_framework: str = "",
    derivation: str = "",
    availability_status: str = PUBLISHED_STATUS,
) -> dict:
    spec = SOURCE_SPECS[source_file]
    return {
        "lad_code": lad_code,
        "lad_name": NI_LAD_NAMES[lad_code],
        "year": year,
        "indicator": indicator,
        "value": value,
        "unit": "percent",
        "availability_status": availability_status,
        "source": SOURCE_NAME,
        "source_url": spec["url"],
        "source_file": source_file,
        "sheet": sheet,
        "cell": cell or None,
        "publication_date": spec["publication_date"],
        "extraction_date": extraction_date,
        "reliability_flag": reliability_flag,
        "qualification_framework": qualification_framework,
        # Preserve the workbook's header wording while normalising layout-only
        # whitespace/newlines so each CSV record remains one physical line.
        "source_header": " ".join(str(source_header).split()),
        "derivation": derivation,
        "methodological_notes": methodological_notes,
    }


def _extract_main_lgd(source_dir: Path, extraction_date: str) -> list[dict]:
    filename = "lfs_lgd_2009_2025.xlsx"
    workbook = load_workbook(source_dir / filename, data_only=True)
    rows = []
    for year in SOURCE_YEARS:
        sheet = str(year)
        worksheet = workbook[sheet]
        if "16 to 64" not in str(worksheet["A21"].value):
            raise ValueError(f"Unexpected working-age table title in {filename}:{sheet}")
        for row_number in range(23, 34):
            lad_code = _lad_code(worksheet.cell(row_number, 1).value)
            employment = worksheet.cell(row_number, 4)
            activity = worksheet.cell(row_number, 3)
            qualification = worksheet.cell(row_number, 5)
            rows.append(
                _row(
                    lad_code=lad_code,
                    year=year,
                    indicator="employment_rate",
                    value=float(employment.value),
                    source_file=filename,
                    sheet=sheet,
                    cell=employment.coordinate,
                    extraction_date=extraction_date,
                    reliability_flag=_small_sample_flag(employment),
                    source_header=str(worksheet["D22"].value),
                    methodological_notes=(
                        "Published employment rate for people aged 16 to 64."
                    ),
                )
            )
            framework = "NVQ" if year <= 2021 else QUALIFICATION_FRAMEWORK_RQF
            rows.append(
                _row(
                    lad_code=lad_code,
                    year=year,
                    indicator="l4_quals_trend",
                    value=float(qualification.value),
                    source_file=filename,
                    sheet=sheet,
                    cell=qualification.coordinate,
                    extraction_date=extraction_date,
                    reliability_flag=_small_sample_flag(qualification),
                    qualification_framework=framework,
                    source_header=str(worksheet["E22"].value),
                    methodological_notes=(
                        "Published level 4+ series used without harmonisation. The "
                        "education section changed to RQF in 2022, so 2022 onward "
                        "is not comparable with earlier years. The latest workbook's "
                        "2022-2023 column header still says NVQ."
                    ),
                )
            )
            rows.append(
                _row(
                    lad_code=lad_code,
                    year=year,
                    indicator="econ_inactivity_trend",
                    value=round(100.0 - float(activity.value), 10),
                    source_file=filename,
                    sheet=sheet,
                    cell=activity.coordinate,
                    extraction_date=extraction_date,
                    reliability_flag=_small_sample_flag(activity),
                    source_header=str(worksheet["C22"].value),
                    derivation="100 - economic activity rate (ages 16-64)",
                    methodological_notes=(
                        "Derived from the published economic activity rate for people "
                        "aged 16 to 64; no imputation or rounding adjustment."
                    ),
                )
            )
    return rows


def _validate_historical_lgd(source_dir: Path) -> None:
    """Confirm that the latest workbook did not revise the extracted 2017-2023 cells."""
    historical = load_workbook(
        source_dir / "lfs_lgd_2009_2023.xlsx", data_only=True
    )
    latest = load_workbook(source_dir / "lfs_lgd_2009_2025.xlsx", data_only=True)
    differences = []
    for year in SOURCE_YEARS:
        for row_number in range(23, 34):
            for column in (3, 4, 5):
                old = historical[str(year)].cell(row_number, column).value
                new = latest[str(year)].cell(row_number, column).value
                if old != new:
                    differences.append((year, row_number, column, old, new))
    if differences:
        raise ValueError(
            "The latest NISRA LGD workbook differs from the 2009-2023 "
            f"historical reference in extracted cells: {differences[:5]}"
        )


def _extract_part_time(source_dir: Path, extraction_date: str) -> list[dict]:
    rows = []
    missing_file = "labour_market_status_2017.xlsx"
    missing_workbook = load_workbook(source_dir / missing_file, data_only=True)
    missing_header = str(missing_workbook["1.4"]["A1"].value)
    for lad_code in NI_LAD_NAMES:
        rows.append(
            _row(
                lad_code=lad_code,
                year=2017,
                indicator="part_time_employment_share",
                value=None,
                source_file=missing_file,
                sheet="1.4",
                cell="",
                extraction_date=extraction_date,
                source_header=missing_header,
                availability_status=MISSING_STATUS,
                methodological_notes=(
                    "No exact-definition council-level percentage for employed people "
                    "aged 16 to 64 was published for 2017. The available 2017 material "
                    "must not be substituted because its part-time percentage is for "
                    "ages 16 and over."
                ),
            )
        )

    for year, filename in PART_TIME_FILES.items():
        workbook = load_workbook(source_dir / filename, data_only=True)
        worksheet = workbook["1.4"]
        if year <= 2019:
            if str(worksheet["K8"].value) != "16-64":
                raise ValueError(f"Unexpected age definition in {filename}:1.4")
            row_numbers, value_column, header_cell, multiplier = (
                range(11, 22),
                14,
                "N10",
                100.0,
            )
        else:
            if "16 to 64" not in str(worksheet["A21"].value):
                raise ValueError(f"Unexpected age definition in {filename}:1.4")
            row_numbers, value_column, header_cell = range(23, 34), 5, "E22"
            multiplier = 100.0 if year == 2020 else 1.0

        for row_number in row_numbers:
            lad_code = _lad_code(worksheet.cell(row_number, 5 if year <= 2019 else 1).value)
            value_cell = worksheet.cell(row_number, value_column)
            note = "Published share of employed people aged 16 to 64 working part time."
            if year == 2020:
                note += (
                    " Retained from the 2020 annual workbook; it predates the later "
                    "June 2022 non-response/weight revision used by some later tables."
                )
            rows.append(
                _row(
                    lad_code=lad_code,
                    year=year,
                    indicator="part_time_employment_share",
                    value=round(float(value_cell.value) * multiplier, 10),
                    source_file=filename,
                    sheet="1.4",
                    cell=value_cell.coordinate,
                    extraction_date=extraction_date,
                    reliability_flag=_small_sample_flag(value_cell),
                    source_header=str(worksheet[header_cell].value),
                    methodological_notes=note,
                )
            )
    return rows


def _extract_youth(source_dir: Path, extraction_date: str) -> list[dict]:
    rows = []

    filename = "employment_by_council_2019.xlsx"
    worksheet = load_workbook(source_dir / filename, data_only=True)["Age"]
    title_anchors = [
        (3, 1),
        (3, 15),
        (18, 1),
        (18, 15),
        (33, 1),
        (33, 15),
        (48, 1),
        (48, 15),
        (63, 1),
        (63, 15),
        (78, 1),
    ]
    for title_row, year_column in title_anchors:
        title = str(worksheet.cell(title_row, year_column).value)
        if not title.startswith("Age - "):
            raise ValueError(f"Unexpected youth table title in {filename}:{title_row}")
        lad_code = _lad_code(title.removeprefix("Age - "))
        value_column = year_column + 2
        if str(worksheet.cell(title_row + 1, value_column).value) != "16-24":
            raise ValueError(f"Unexpected youth age header in {filename}:{title_row}")
        for year in (2017, 2018):
            matching_rows = [
                row_number
                for row_number in range(title_row + 3, title_row + 14)
                if worksheet.cell(row_number, year_column).value == year
            ]
            if len(matching_rows) != 1:
                raise ValueError(f"Could not locate {year} in {filename}:{title_row}")
            value_cell = worksheet.cell(matching_rows[0], value_column)
            rows.append(
                _row(
                    lad_code=lad_code,
                    year=year,
                    indicator="youth_employment_rate",
                    value=round(float(value_cell.value) * 100.0, 10),
                    source_file=filename,
                    sheet="Age",
                    cell=value_cell.coordinate,
                    extraction_date=extraction_date,
                    reliability_flag=_small_sample_flag(value_cell),
                    source_header=str(
                        worksheet.cell(title_row + 1, value_column).value
                    ),
                    methodological_notes=(
                        "Published employment-rate estimate for people aged 16 to 24; "
                        "a shaded numeric estimate is retained with its warning."
                    ),
                )
            )

    filename = "TblLFS999.xlsx"
    worksheet = load_workbook(source_dir / filename, data_only=True)["Employment"]
    for row_number in range(7, 18):
        lad_code = _lad_code(worksheet.cell(row_number, 1).value)
        for column, year in zip(range(2, 5), (2019, 2020, 2021), strict=True):
            value_cell = worksheet.cell(row_number, column)
            rows.append(
                _row(
                    lad_code=lad_code,
                    year=year,
                    indicator="youth_employment_rate",
                    value=round(float(value_cell.value) * 100.0, 10),
                    source_file=filename,
                    sheet="Employment",
                    cell=value_cell.coordinate,
                    extraction_date=extraction_date,
                    reliability_flag=_small_sample_flag(value_cell),
                    source_header=(
                        f"{worksheet['A5'].value} | {worksheet.cell(6, column).value}"
                    ),
                    methodological_notes=(
                        "Published employment-rate estimate for people aged 16 to 24; "
                        "a shaded numeric estimate is retained with its warning. The "
                        "workbook states that its 2020 figures were reweighted."
                    ),
                )
            )

    missing_file = "labour_market_status_2022.xlsx"
    missing_sheet = load_workbook(source_dir / missing_file, data_only=True)["1.10"]
    missing_header = str(missing_sheet["A6"].value)
    for lad_code in NI_LAD_NAMES:
        rows.append(
            _row(
                lad_code=lad_code,
                year=2022,
                indicator="youth_employment_rate",
                value=None,
                source_file=missing_file,
                sheet="1.10",
                cell="",
                extraction_date=extraction_date,
                source_header=missing_header,
                availability_status=MISSING_STATUS,
                methodological_notes=(
                    "No council-level youth employment rate was published for 2022. "
                    "The annual table provides youth inactivity, which is not a valid "
                    "substitute for the employment rate."
                ),
            )
        )

    filename = "labour_market_structure_2023.xlsx"
    worksheet = load_workbook(source_dir / filename, data_only=True)["1.10"]
    if "age 16 to 24" not in str(worksheet["A6"].value):
        raise ValueError(f"Unexpected youth table definition in {filename}:1.10")
    for row_number in range(8, 19):
        lad_code = _lad_code(worksheet.cell(row_number, 1).value)
        value_cell = worksheet.cell(row_number, 8)
        rows.append(
            _row(
                lad_code=lad_code,
                year=2023,
                indicator="youth_employment_rate",
                value=float(value_cell.value),
                source_file=filename,
                sheet="1.10",
                cell=value_cell.coordinate,
                extraction_date=extraction_date,
                reliability_flag=_small_sample_flag(value_cell),
                source_header=str(worksheet["H7"].value),
                methodological_notes=(
                    "Published employment-rate estimate for people aged 16 to 24; "
                    "a shaded numeric estimate is retained with its warning."
                ),
            )
        )
    return rows


def extract_snapshot(source_dir: Path, extraction_date: str) -> pd.DataFrame:
    missing_files = [
        filename for filename in SOURCE_SPECS if not (source_dir / filename).is_file()
    ]
    if missing_files:
        raise FileNotFoundError(
            f"Missing NISRA source files in {source_dir}: {missing_files}; "
            "run with --download"
        )
    _validate_historical_lgd(source_dir)
    frame = pd.DataFrame(
        _extract_main_lgd(source_dir, extraction_date)
        + _extract_part_time(source_dir, extraction_date)
        + _extract_youth(source_dir, extraction_date),
        columns=SNAPSHOT_COLUMNS,
    )
    indicator_order = {name: position for position, name in enumerate(INDICATORS)}
    frame["_indicator_order"] = frame["indicator"].map(indicator_order)
    frame = (
        frame.sort_values(["lad_code", "year", "_indicator_order"])
        .drop(columns="_indicator_order")
        .reset_index(drop=True)
    )
    validate_nisra_snapshot(frame)
    return frame


def build_metadata(
    frame: pd.DataFrame,
    source_dir: Path,
    output_path: Path,
    extraction_date: str,
) -> dict:
    published = frame["availability_status"].eq(PUBLISHED_STATUS)
    coverage = {}
    for indicator in INDICATORS:
        selected = frame[frame["indicator"].eq(indicator)]
        coverage[indicator] = {
            "published_observations": int(selected["value"].notna().sum()),
            "missing_observations": int(selected["value"].isna().sum()),
            "years_with_published_values": sorted(
                selected.loc[selected["value"].notna(), "year"].unique().tolist()
            ),
        }
    source_files = {}
    for filename, spec in SOURCE_SPECS.items():
        path = source_dir / filename
        source_files[filename] = {
            **spec,
            "byte_size": path.stat().st_size,
            "sha256": _sha256(path),
        }
    return {
        "source": SOURCE_NAME,
        "extraction_date": extraction_date,
        "coverage_period": [min(SOURCE_YEARS), max(SOURCE_YEARS)],
        "coverage": {
            "lad_count": int(frame["lad_code"].nunique()),
            "indicator_count": int(frame["indicator"].nunique()),
            "matrix_row_count": len(frame),
            "published_observation_count": int(published.sum()),
            "missing_observation_count": int((~published).sum()),
            "by_indicator": coverage,
        },
        "reliability_flags": {
            key: int(value)
            for key, value in frame.loc[published, "reliability_flag"]
            .fillna("")
            .replace({"": "none"})
            .value_counts()
            .sort_index()
            .items()
        },
        "methodological_decisions": {
            "historical_lgd_comparison": (
                "The 2017-2023 economic activity, employment and Level 4+ cells "
                "in the 2009-2025 workbook exactly match the 2009-2023 workbook."
            ),
            "published_shaded_values": (
                "Retained as numeric estimates; small-sample shading is recorded in "
                "reliability_flag."
            ),
            "missing_values": (
                "Remain missing; no zero substitution, interpolation, extrapolation "
                "or Northern Ireland average substitution."
            ),
            "part_time_2017": (
                "Missing because the available published percentage is not the required "
                "council-level ages 16-64 definition."
            ),
            "part_time_2020": (
                "Published value retained despite its earlier survey-weight revision "
                "vintage."
            ),
            "youth_2022": "Missing because no matching LGD employment-rate series was published.",
            "qualifications": (
                "Published NVQ4+/RQF4+ series spliced without harmonisation; the 2022 "
                "classification break and misleading NVQ header are retained in metadata."
            ),
            "inactivity": "Calculated as 100 minus the ages 16-64 economic activity rate.",
        },
        "cell_mappings": {
            "employment_rate": "Annual LGD sheets 2017-2023, D23:D33 (header D22).",
            "l4_quals_trend": "Annual LGD sheets 2017-2023, E23:E33 (header E22).",
            "econ_inactivity_trend": (
                "Annual LGD sheets 2017-2023, 100 minus C23:C33 (header C22)."
            ),
            "part_time_employment_share": (
                "Annual table 1.4: N11:N21 for 2018-2019; E23:E33 for 2020-2023."
            ),
            "youth_employment_rate": (
                "2019 sub-population Age blocks for 2017-2018; TblLFS999 Employment "
                "B7:D17 for 2019-2021; 2023 annual table 1.10 H8:H18."
            ),
        },
        "source_files": source_files,
        "snapshot_sha256": _sha256(output_path),
    }


