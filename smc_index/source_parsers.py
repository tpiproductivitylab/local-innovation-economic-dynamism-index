"""Prepare public statistical candidates without reading accepted observations.

Parsers retain source missingness. Crosswalks must come from identified official
products; a missing geography is reported rather than filled from the benchmark.
"""
from io import BytesIO
import json
from pathlib import Path
import posixpath
import re
import xml.etree.ElementTree as ET
import zipfile

import numpy as np
import pandas as pd

from .source_io import private_destination, sha256, write_json
from .validation import contracts, validate_table


LAD_PATTERN = r'(?:E0[6789]|S12|W06|N09)\d{6}'
# The accepted code bridge is explicit and does not assert boundary equivalence.
INTERNAL_CODES = {'E08000038': 'E08000016', 'E08000039': 'E08000019'}


def source_numbers(values, missing=('', ':', '..', 'x', '[x]')):
    """Reject unknown tokens rather than silently turning extraction errors into gaps."""
    text = values.fillna('').astype(str).str.strip()
    numeric = pd.to_numeric(text, errors='coerce')
    if (numeric.isna() & ~text.str.lower().isin(missing)).any():
        raise ValueError('Unrecognised numeric or suppression token in official source')
    if not np.isfinite(numeric.dropna()).all():
        raise ValueError('Non-finite official observation')
    return numeric


def arcgis_table(path):
    document = json.loads(Path(path).read_text(encoding='utf-8'))
    if document.get('error') or document.get('exceededTransferLimit'):
        raise ValueError('Incomplete or failed ArcGIS response; do not use a truncated lookup')
    if 'features' not in document:
        raise ValueError('ArcGIS response has no features')
    return pd.DataFrame([row['attributes'] for row in document['features']])


def prepare_geographies(itl_2023, itl_2025, mca_2025):
    old, new, combined = map(arcgis_table, [itl_2023, itl_2025, mca_2025])
    frames = []
    for level in [1, 2, 3]:
        frame = old[['LAD23CD', 'LAD23NM', f'ITL{level}21CD', f'ITL{level}21NM']].copy()
        frame.columns = ['lad_code', 'lad_name', 'itl_code', 'itl_name']
        frame['itl_level'] = f'itl{level}'
        frames.append(frame)
    geography = pd.concat(frames, ignore_index=True).drop_duplicates()
    geography = geography[['lad_code', 'lad_name', 'itl_code', 'itl_level', 'itl_name']]
    membership = new.rename(columns={'LAD25CD': 'la', 'LAD25NM': 'laname',
                                      'ITL125CD': 'itl1', 'ITL125NM': 'itl1name',
                                      'ITL225CD': 'itl2', 'ITL225NM': 'itl2name',
                                      'ITL325CD': 'itl3', 'ITL325NM': 'itl3name'})
    combined = combined.rename(columns={'LAD25CD': 'la', 'CAUTH25CD': 'mca', 'CAUTH25NM': 'mcaname'})
    if combined.la.duplicated().any():
        raise ValueError('Combined-authority lookup has multiple memberships; review before joining')
    membership = membership.merge(combined[['la', 'mca', 'mcaname']], on='la', how='left', validate='many_to_one')
    membership = membership[['la', 'laname', 'itl1', 'itl1name', 'itl2', 'itl2name', 'itl3', 'itl3name', 'mca', 'mcaname']].drop_duplicates()
    return geography.sort_values(['lad_code', 'itl_level', 'itl_code']).reset_index(drop=True), membership.sort_values(['la', 'itl3']).reset_index(drop=True)


def _header_row(frame, label):
    for i, row in frame.iterrows():
        if row.astype(str).str.strip().eq(label).any():
            return i
    raise ValueError(f'Expected source header {label!r} was not found')


def productivity_sheet(path, sheet, variable):
    raw = pd.read_excel(path, sheet_name=sheet, header=None)
    header = _header_row(raw.iloc[:15], 'LAD_Code')
    raw.columns = raw.iloc[header].astype(str).str.strip()
    frame = raw.iloc[header + 1:].copy()
    frame = frame.loc[frame.LAD_Code.astype(str).str.fullmatch(LAD_PATTERN)]
    years = [c for c in frame if re.search(r'_(19|20)\d{2}$', str(c))]
    if not years:
        raise ValueError(f'No annual columns in productivity sheet {sheet}')
    frame = frame.melt(id_vars=['LAD_Code'], value_vars=years, var_name='year', value_name=variable)
    frame['year'] = frame.year.str.extract(r'((?:19|20)\d{2})$')[0].astype(int)
    # Published blanks and suppression marks remain missing, never filled.
    frame[variable] = source_numbers(frame[variable])
    return frame.rename(columns={'LAD_Code': 'lad_code'})


def prepare_productivity(path):
    frames = [productivity_sheet(path, sheet, column) for sheet, column in
              [('A3', 'nominal_gvab_hour_smoothed'), ('B3', 'nominal_gvab_filledjob_smoothed'),
               ('Productivity Hours', 'prod_hours'), ('Productivity Jobs', 'prod_jobs')]]
    result = frames[0]
    for frame in frames[1:]:
        result = result.merge(frame, on=['lad_code', 'year'], how='outer', validate='one_to_one')
    result.lad_code = result.lad_code.replace(INTERNAL_CODES)
    result['date'] = result.year.astype(str) + '-12-31'
    return result.drop(columns='year').sort_values(['lad_code', 'date']).reset_index(drop=True)


def add_geography(frame, geography):
    names = geography.loc[geography.itl_level.eq('itl1'),
                          ['itl_level', 'itl_code', 'itl_name', 'lad_code', 'lad_name']].drop_duplicates()
    if names.lad_code.duplicated().any():
        raise ValueError('Official ITL1 name lookup is not unique by LAD')
    return names.merge(frame, on='lad_code', how='right', validate='one_to_many')


def prepare_mye(path):
    raw = pd.read_excel(path, sheet_name='MYEB3', header=1)
    if not {'ladcode23', 'laname23', 'country', 'population_2011'} <= set(raw):
        raise ValueError('Unexpected MYEB3 layout')
    raw = raw.loc[raw.ladcode23.astype(str).str.fullmatch(LAD_PATTERN)].copy()
    rename = {'ladcode23': 'lad_code', 'laname23': 'lad_name', 'natchange': 'natural_change'}
    populations, components = [], []
    for year in range(2011, 2025):
        column = f'population_{year}'
        if column not in raw:
            raise ValueError(f'MYEB3 lacks population for {year}')
        p = raw[['ladcode23', column]].rename(columns={'ladcode23': 'lad_code', column: 'all_ages_total'})
        p['date'] = f'{year}-12-31'
        p.all_ages_total = pd.to_numeric(p.all_ages_total, errors='raise')
        populations.append(p)
        if year == 2011:
            continue
        frame = raw[['ladcode23', 'laname23', 'country']].rename(columns=rename)
        frame['year'] = year
        for source in ['population', 'births', 'deaths', 'natchange', 'internal_in', 'internal_out',
                       'internal_net', 'international_in', 'international_out', 'international_net', 'other_change']:
            frame[rename.get(source, source)] = pd.to_numeric(raw[f'{source}_{year}'], errors='raise')
        components.append(frame)
    population = pd.concat(populations, ignore_index=True)[['lad_code', 'date', 'all_ages_total']]
    migration = pd.concat(components, ignore_index=True)
    return population.sort_values(['lad_code', 'date']).reset_index(drop=True), migration.sort_values(['lad_code', 'year']).reset_index(drop=True)


def prepare_housing(path):
    raw = pd.read_excel(path, sheet_name='UK_Completions', header=None)
    header = _header_row(raw.iloc[:15], 'Local Authority Code')
    raw.columns = raw.iloc[header].astype(str).str.strip()
    raw = raw.iloc[header + 1:]
    raw = raw.loc[raw['Local Authority Code'].astype(str).str.fullmatch(LAD_PATTERN)].copy()
    annual = [c for c in raw if re.fullmatch(r'\d{4}[-–]\d{4}', str(c))]
    if not annual:
        raise ValueError('Housing financial-year columns were not found')
    frame = raw.melt(id_vars=['Revised', 'Region or Country Name', 'Local Authority Code', 'Local Authority Name'],
                     value_vars=annual, var_name='financial_year', value_name='_count')
    frame = frame.rename(columns={'Revised': 'revised', 'Region or Country Name': 'region_or_country_name',
                                  'Local Authority Code': 'lad_code_original', 'Local Authority Name': 'lad_name'})
    frame['revised'] = frame.revised.fillna('').astype(str).str.strip().eq('[r]')
    frame['lad_code'] = frame.lad_code_original.replace(INTERNAL_CODES)
    frame['year'] = frame.financial_year.str[-4:].astype(int)
    text = frame._count.fillna('').astype(str).str.strip()
    frame['suppression_flag'] = text.where(text.isin(['[low]', '[x]']), '')
    numeric = pd.to_numeric(frame._count, errors='coerce')
    if (numeric.isna() & ~text.isin(['', '[low]', '[x]'])).any():
        raise ValueError('Unrecognised housing suppression token')
    frame['housebuilding_completions'] = numeric.mask(text.eq('[low]'), 0)
    return frame[['lad_code', 'lad_code_original', 'lad_name', 'region_or_country_name', 'financial_year',
                  'year', 'housebuilding_completions', 'suppression_flag', 'revised']].sort_values(['lad_code', 'year']).reset_index(drop=True)


def code_changes(path):
    """Read official LAD predecessor edges, preserving genuinely ambiguous splits."""
    with zipfile.ZipFile(path) as archive:
        frame = pd.read_csv(archive.open('Changes.csv'), dtype=str, keep_default_na=False)
    mask = frame.ENTITYCD.isin(['E06', 'E07', 'E08', 'S12', 'W06', 'N09'])
    frame = frame.loc[mask & frame.GEOGCD.str.fullmatch(LAD_PATTERN) & frame.GEOGCD_P.str.fullmatch(LAD_PATTERN)]
    frame = frame.loc[frame.GEOGCD.ne(frame.GEOGCD_P), ['GEOGCD_P', 'GEOGCD', 'OPER_DATE']].drop_duplicates()
    return frame


def business_counts(path, prefix):
    book = pd.ExcelFile(path)
    frames = []
    for sheet in book.sheet_names:
        if not (re.fullmatch(re.escape(prefix) + r'[a-d]?', sheet)):
            continue
        raw = pd.read_excel(book, sheet_name=sheet, header=None)
        # Year headers occur above the first observation; counts below are not headers.
        header = next((i for i, row in raw.iloc[:9].iterrows()
                       if any(isinstance(v, (int, float)) and 2000 <= v <= 2026 for v in row)), None)
        if header is None:
            raise ValueError(f'No annual header in {sheet}')
        years = {j: int(v) for j, v in enumerate(raw.iloc[header])
                 if isinstance(v, (int, float)) and pd.notna(v) and 2000 <= v <= 2026}
        body = raw.iloc[header + 1:]
        body = body.copy()
        body.iloc[:, 0] = body.iloc[:, 0].astype(str).str.strip()
        body = body.loc[body.iloc[:, 0].str.fullmatch(LAD_PATTERN)]
        for column, year in years.items():
            frame = pd.DataFrame({'source_code': body.iloc[:, 0], 'source_name': body.iloc[:, 1],
                                  'year': year, 'value': source_numbers(body.iloc[:, column])})
            frames.append(frame)
    if not frames:
        raise ValueError(f'No business count sheets matching {prefix}')
    result = pd.concat(frames, ignore_index=True)
    if result.duplicated(['source_code', 'year']).any():
        raise ValueError('Duplicate business source keys')
    return result


def bridge_counts(frame, target_codes, changes, year):
    """Add complete predecessor counts only; reject one-to-many geographical splits."""
    successors = changes.groupby('GEOGCD_P').GEOGCD.agg(set).to_dict()
    predecessors = changes.groupby('GEOGCD').GEOGCD_P.agg(set).to_dict()
    selected = frame.loc[frame.year.eq(year)].set_index('source_code')
    values = selected.value.to_dict()
    def resolve(code, seen):
        if code in seen:
            return None
        if code in values and pd.notna(values[code]):
            return float(values[code]), [code]
        previous = sorted(predecessors.get(code, set()))
        if not previous or any(len(successors.get(p, set())) != 1 for p in previous):
            return None
        results = [resolve(p, seen | {code}) for p in previous]
        if any(r is None for r in results):
            return None
        return sum(r[0] for r in results), sum([r[1] for r in results], [])
    rows = []
    for code in sorted(target_codes):
        result = resolve(code, set())
        rows.append({'lad_code': code, 'year': year, 'value': np.nan if result is None else result[0],
                     'source_lad_codes': '' if result is None else ';'.join(result[1])})
    return pd.DataFrame(rows)


def prepare_business_2017(path, target_codes, changes):
    source = business_counts(path, 'Table 3.1')
    return bridge_counts(source, target_codes, changes, 2017).rename(columns={'value': 'count_active_business'})


def prepare_business(path_2018, path_2019_2023, target_codes, changes, population):
    metrics = {'Table 1.1': 'count_new_business', 'Table 2.1': 'count_death_business',
               'Table 3.1': 'count_active_business', 'Table 7.1': 'count_highgrowth_business'}
    yearly = []
    early = {column: business_counts(path_2018, prefix) for prefix, column in metrics.items()}
    late = {column: business_counts(path_2019_2023, prefix) for prefix, column in metrics.items()}
    for year in range(2018, 2024):
        result = None
        for column in metrics.values():
            source = early[column] if year == 2018 else late[column]
            part = bridge_counts(source, target_codes, changes, year)[['lad_code', 'year', 'value']].rename(columns={'value': column})
            result = part if result is None else result.merge(part, on=['lad_code', 'year'], validate='one_to_one')
        yearly.append(result)
    result = pd.concat(yearly, ignore_index=True)
    for output, numerator, scale in [('per_new_business', 'count_new_business', 100),
                                      ('per_death_business', 'count_death_business', 100),
                                      ('per_highgrowth_business', 'count_highgrowth_business', 1000)]:
        result[output] = result[numerator] / result.count_active_business * scale
    pop = population.copy()
    pop['year'] = pd.to_datetime(pop.date).dt.year
    result = result.merge(pop[['lad_code', 'year', 'all_ages_total']], on=['lad_code', 'year'], how='left', validate='one_to_one')
    result['business_density'] = result.count_active_business / result.all_ages_total * 10000
    result['date'] = result.year.astype(str) + '-12-31'
    return result.drop(columns=['year', 'all_ages_total']).sort_values(['lad_code', 'date']).reset_index(drop=True)


def _xlsx_values(data, sheet):
    """Read stored cell values when a publisher's stylesheet is invalid.

    No raw archive is modified. This intentionally ignores formatting and is used
    for ASHE values, never for NISRA LFS reliability shading.
    """
    ns = {'m': 'http://schemas.openxmlformats.org/spreadsheetml/2006/main'}
    rel_ns = '{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id'
    with zipfile.ZipFile(BytesIO(data)) as archive:
        workbook = ET.fromstring(archive.read('xl/workbook.xml'))
        relationships = ET.fromstring(archive.read('xl/_rels/workbook.xml.rels'))
        targets = {r.attrib['Id']: r.attrib['Target'] for r in relationships}
        record = next((s for s in workbook.findall('m:sheets/m:sheet', ns) if s.attrib['name'] == sheet), None)
        if record is None:
            raise ValueError(f'ASHE workbook lacks sheet {sheet}')
        target = targets[record.attrib[rel_ns]]
        target = target.lstrip('/') if target.startswith('/') else posixpath.normpath('xl/' + target)
        strings = []
        if 'xl/sharedStrings.xml' in archive.namelist():
            strings = [''.join(si.itertext()) for si in ET.fromstring(archive.read('xl/sharedStrings.xml')).findall('m:si', ns)]
        cells = {}
        for cell in ET.fromstring(archive.read(target)).findall('.//m:sheetData/m:row/m:c', ns):
            match = re.fullmatch(r'([A-Z]+)(\d+)', cell.attrib['r'])
            column = 0
            for letter in match[1]:
                column = column * 26 + ord(letter) - ord('A') + 1
            node = cell.find('m:v', ns)
            value = node.text if node is not None else None
            kind = cell.attrib.get('t')
            if kind == 's' and value is not None:
                value = strings[int(value)]
            elif kind == 'inlineStr':
                value = ''.join(cell.find('m:is', ns).itertext())
            elif value is not None and kind not in {'str', 'e'}:
                value = float(value)
            if value is not None:
                cells[int(match[2]) - 1, column - 1] = value
    if not cells:
        raise ValueError('ASHE worksheet contains no cached values')
    frame = pd.DataFrame(index=range(max(r for r, c in cells) + 1), columns=range(max(c for r, c in cells) + 1), dtype=object)
    for (row, column), value in cells.items():
        frame.iat[row, column] = value
    return frame


def _ashe_sheet(data, sheet):
    try:
        return pd.read_excel(BytesIO(data), sheet_name=sheet, header=None)
    except ValueError as exc:
        if not data.startswith(b'PK') or ('stylesheet' not in str(exc) and 'aRGB' not in str(exc)):
            raise
        return _xlsx_values(data, sheet)


def _sheet_names(data):
    if data.startswith(b'PK'):
        with zipfile.ZipFile(BytesIO(data)) as archive:
            return [s.attrib['name'] for s in ET.fromstring(archive.read('xl/workbook.xml')).find('{*}sheets')]
    return pd.ExcelFile(BytesIO(data)).sheet_names


def _ashe_numbers(frame, year):
    header = _header_row(frame, 'Code')
    labels = frame.iloc[header].fillna('').astype(str).str.strip()
    code_column = list(labels).index('Code')
    median_column = list(labels).index('Median')
    body = frame.iloc[header + 1:].copy()
    codes = body.iloc[:, code_column].fillna('').astype(str).str.strip()
    body = body.loc[codes.str.fullmatch(LAD_PATTERN)]
    tokens = body.iloc[:, median_column].fillna('').astype(str).str.strip()
    numeric = pd.to_numeric(body.iloc[:, median_column], errors='coerce')
    if (numeric.isna() & ~tokens.str.lower().isin(['', 'x', ':', '..', '[x]'])).any():
        raise ValueError('Unknown ASHE median suppression token')
    result = pd.DataFrame({'lad_code': codes.loc[body.index], 'nominal_weekly_wage': numeric})
    result['date'] = f'{year}-12-31'
    return result


def prepare_ashe_archive(path, year, ni=False):
    """Extract all-sex full-time workplace median gross weekly pay, not means."""
    with zipfile.ZipFile(path) as archive:
        members = [n for n in archive.namelist() if n.lower().endswith(('.xls', '.xlsx'))]
        if not ni:
            selected = [n for n in members if re.search(r'7\.1a\b', n, flags=re.I) and 'cv' not in n.lower()]
            if len(selected) != 1:
                raise ValueError('Expected exactly one ONS Table 7.1a weekly gross-pay workbook')
            frame = _ashe_sheet(archive.read(selected[0]), 'Full-Time')
        else:
            modern = [n for n in members if 'work lgd' in n.lower() and 'weekly pay - gross' in n.lower()]
            if len(modern) == 1:
                data = archive.read(modern[0])
                sheets = [s for s in _sheet_names(data) if re.fullmatch(r'Table\s*7\.1a Full-Time', s)]
                if len(sheets) != 1:
                    raise ValueError('Expected one NISRA all-sex full-time sheet')
                frame = _ashe_sheet(data, sheets[0])
            else:
                older = [n for n in members if ('work' in n.lower() and 'home' not in n.lower()
                           and ('lgd' in n.lower() or 'local government district' in n.lower()))]
                if len(older) != 1:
                    raise ValueError('Expected one NISRA workplace LGD archive member')
                data = archive.read(older[0])
                sheets = [s for s in _sheet_names(data) if s in ['1. Wkly pay-gross', '1 Weekly pay gross']]
                if len(sheets) != 1:
                    raise ValueError('Expected one NISRA weekly gross-pay sheet')
                frame = _ashe_sheet(data, sheets[0])
                header = _header_row(frame, 'Code')
                labels = frame.iloc[:, 0].fillna('').astype(str).str.strip().str.lower()
                starts = list(frame.index[labels.eq('full-time')])
                if len(starts) != 1:
                    raise ValueError('NISRA all-sex full-time gross-weekly block is ambiguous')
                start = starts[0]
                following = list(frame.index[(frame.index > start) & labels.eq('part-time')])
                if len(following) != 1:
                    raise ValueError('NISRA full-time block end is ambiguous')
                frame = pd.concat([frame.iloc[[header]], frame.iloc[start + 1:following[0]]], ignore_index=True)
        return _ashe_numbers(frame, year)


def prepare_earnings(ons_archives, ni_archives, geography):
    target_codes = set(geography.lad_code)
    frames = []
    for year, path in sorted(ons_archives.items()):
        gb = prepare_ashe_archive(path, year)
        gb = gb.loc[~gb.lad_code.str.startswith('N')]
        frames.append(gb)
        if year not in ni_archives:
            raise ValueError(f'Explicit NI ASHE archive is required for {year}')
        ni = prepare_ashe_archive(ni_archives[year], year, ni=True)
        frames.append(ni.loc[ni.lad_code.str.startswith('N')])
    result = pd.concat(frames, ignore_index=True)
    original_codes = result.lad_code.copy()
    result.lad_code = result.lad_code.replace(INTERNAL_CODES)
    # Never average or aggregate predecessor medians. Unknown historical boundary
    # conversions remain absent and are exposed by the full-key comparison.
    dropped = result.loc[~result.lad_code.isin(target_codes)].copy()
    dropped['source_code'] = original_codes.loc[dropped.index]
    audit = {str(year): {'dropped_rows': len(part), 'dropped_source_codes': sorted(part.source_code.unique()),
                         'dropped_internal_codes': sorted(part.lad_code.unique())}
             for year, part in dropped.groupby(dropped.date.str[:4])}
    for year in ons_archives:
        audit.setdefault(str(year), {'dropped_rows': 0, 'dropped_source_codes': [], 'dropped_internal_codes': []})
    result = result.loc[result.lad_code.isin(target_codes)]
    if result.duplicated(['lad_code', 'date']).any():
        raise ValueError('ASHE output has duplicate LAD-year keys')
    result = add_geography(result, geography).sort_values(['lad_code', 'date']).reset_index(drop=True)
    result.attrs['source_audit'] = {'non_LAD23_rows_by_year': dict(sorted(audit.items())),
                                  'rule': 'Rows outside the explicit LAD23 domain are excluded; medians are never aggregated.'}
    return result


def save_candidate(frame, source, directory, provenance):
    """Write a separately identified candidate and record validation failures honestly."""
    directory = private_destination(directory)
    spec = contracts()[source]
    path = directory / spec['path']
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        raise FileExistsError('Candidate exists; choose a new preparation directory')
    frame.to_csv(path, index=False, lineterminator='\n')
    try:
        validation = validate_table(path, source)
    except ValueError as exc:
        validation = {'valid_schema': False, 'error': str(exc)}
    record = {'source': source, 'rows': len(frame), 'columns': list(frame), 'sha256': sha256(path),
              'data_kind': 'observed',
              'input_path': spec['path'], 'validation': validation, 'provenance': provenance,
              'status': 'Unapproved reconstruction candidate; not accepted release data'}
    if frame.attrs.get('source_audit'):
        record['provenance']['extraction_audit'] = frame.attrs['source_audit']
    write_json(directory / f'{source}_preparation.json', record)
    return record
