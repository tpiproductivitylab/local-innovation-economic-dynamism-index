"""Offline, fabricated workbook and response fixtures; no observed data used."""
from io import BytesIO
import hashlib
import json
from pathlib import Path
from zipfile import ZipFile

import numpy as np
import pandas as pd
import pytest

from smc_index import source_io
from smc_index.public_sources import HISTORICAL, catalogue, parser
from smc_index.source_compare import compare_frames, compare_table
from smc_index.source_parsers import (arcgis_table, bridge_counts, business_counts,
                                     prepare_ashe_archive, prepare_housing, prepare_mye,
                                     productivity_sheet, source_numbers, _ashe_sheet)


def workbook(path, sheets):
    with pd.ExcelWriter(path, engine='openpyxl') as writer:
        for sheet, rows in sheets.items():
            pd.DataFrame(rows).to_excel(writer, sheet_name=sheet, header=False, index=False)


def test_catalogue_historical_identity_and_cli():
    sources = {s['id']: s for s in catalogue()}
    assert len(sources) == len(catalogue())
    assert set(HISTORICAL) <= set(sources)
    assert all(len(sources[k]['expected_sha256']) == 64 for k in HISTORICAL)
    assert '2025' in sources['productivity_2025']['vintage']
    assert not any('patent' in k or 'grant' in k for k in sources)
    args = parser().parse_args(['prepare','--manifest','example.json','--destination','private','--split-recast-2021'])
    assert args.split_recast_2021


@pytest.mark.parametrize('token', ['unknown', 'n/a not documented', 'infinity'])
def test_unknown_source_tokens_fail(token):
    with pytest.raises(ValueError):
        source_numbers(pd.Series([token]))


def test_productivity_uses_named_annual_columns_not_aggregate_rows(tmp_path):
    path = tmp_path/'synthetic.xlsx'
    workbook(path, {'A3': [['Notes',None,None], ['LAD_Code','NAME','nominal_2023'],
                          ['E06000001','Fabricated',31], ['E12000001','Region',999]]})
    frame = productivity_sheet(path,'A3','value')
    assert frame[['lad_code','year','value']].values.tolist() == [['E06000001',2023,31]]


def test_housing_flags_and_financial_end_year(tmp_path):
    path=tmp_path/'synthetic.xlsx'
    workbook(path, {'UK_Completions': [['Revised','Region or Country Name','Local Authority Code','Local Authority Name','2022-2023','2023-2024'],
                                      ['[r]','Fiction','E06000001','Synthetic','[low]','[x]']]})
    frame=prepare_housing(path)
    assert frame.year.tolist()==[2023,2024]
    assert frame.housebuilding_completions.iloc[0]==0
    assert np.isnan(frame.housebuilding_completions.iloc[1])
    assert frame.suppression_flag.tolist()==['[low]','[x]']
    assert frame.revised.all()


def test_business_headers_whitespace_and_no_unknown_suppression(tmp_path):
    path=tmp_path/'synthetic.xlsx'
    workbook(path, {'Table 3.1b': [['Notes',None,None],['Code','Name',2017],['E06000001  ','Synthetic',125]]})
    frame=business_counts(path,'Table 3.1')
    assert frame.source_code.tolist()==['E06000001']
    assert frame.value.tolist()==[125]


def test_bridge_adds_complete_counts_but_refuses_splits_and_partial_predecessors():
    frame=pd.DataFrame({'source_code':['E07000001','E07000002'], 'year':[2017,2017], 'value':[20,30]})
    edges=pd.DataFrame({'GEOGCD_P':['E07000001','E07000002'], 'GEOGCD':['E06000001','E06000001']})
    assert bridge_counts(frame,['E06000001'],edges,2017).value.iloc[0]==50
    assert bridge_counts(frame.iloc[:1],['E06000001'],edges,2017).value.isna().all()
    split=pd.concat([edges,pd.DataFrame({'GEOGCD_P':['E07000001'], 'GEOGCD':['E06000002']})])
    assert bridge_counts(frame,['E06000001','E06000002'],split,2017).value.isna().all()


def test_mye_all_years_signed_flows_and_original_units(tmp_path):
    path=tmp_path/'synthetic.xlsx'
    row={'ladcode23':'E06000001','laname23':'Synthetic','country':'Fiction','population_2011':1000}
    for year in range(2012,2025):
        for col in ['population','births','deaths','natchange','internal_in','internal_out','internal_net',
                    'international_in','international_out','international_net','other_change']:
            row[f'{col}_{year}']=1000 if col=='population' else -2
    workbook(path,{'MYEB3': [['Synthetic source'],list(row),list(row.values())]})
    population,migration=prepare_mye(path)
    assert len(population)==14 and len(migration)==13
    assert population.all_ages_total.eq(1000).all()
    assert migration.internal_net.eq(-2).all() and migration.natural_change.eq(-2).all()


@pytest.mark.parametrize('ni,modern', [(False,False),(True,False),(True,True)])
def test_ashe_selects_full_time_median_not_mean_or_part_time(tmp_path,ni,modern):
    book=tmp_path/'synthetic.xlsx'; archive=tmp_path/'synthetic.zip'
    header=['Description','Code','Jobs','Median','Mean']
    if ni and not modern:
        sheets={'1. Wkly pay-gross':[header,['All','','',1,90],['Synthetic','N09000001',1,1,90],
                 ['Full-time'],['Synthetic','N09000001',1,500,900],['Part-time'],['Synthetic','N09000001',1,10,90]]}
        name='Synthetic Work Local Government District.xlsx'
    else:
        sheets={('Table7.1a Full-Time' if ni else 'Full-Time'):[header,['Synthetic','N09000001' if ni else 'E06000001',1,500,900]]}
        name='Work LGD Table 7.1 Weekly pay - Gross.xlsx' if ni else 'Table 7.1a.xlsx'
    workbook(book,sheets)
    with ZipFile(archive,'w') as z: z.writestr(name,book.read_bytes())
    result=prepare_ashe_archive(archive,2023,ni)
    assert result.nominal_weekly_wage.tolist()==[500]


def test_ashe_invalid_stylesheet_fallback_reads_original_cached_values(tmp_path,monkeypatch):
    path=tmp_path/'synthetic.xlsx'
    workbook(path,{'Full-Time':[['Code','Median'],['E06000001',500]]})
    monkeypatch.setattr(pd,'read_excel',lambda *a,**kw: (_ for _ in ()).throw(ValueError('aRGB stylesheet')))
    frame=_ashe_sheet(path.read_bytes(),'Full-Time')
    assert frame.iloc[1].tolist()==['E06000001',500]


@pytest.mark.parametrize('document',[{'error':{'message':'failed'}},{'features':[],'exceededTransferLimit':True},{}])
def test_truncated_geography_fails(tmp_path,document):
    p=tmp_path/'synthetic.json';p.write_text(json.dumps(document))
    with pytest.raises(ValueError): arcgis_table(p)


def test_comparison_separates_absent_keys_missingness_and_numeric_change():
    left=pd.DataFrame({'key':['a','b','d'],'value':[1,np.nan,4]})
    right=pd.DataFrame({'key':['a','b','c'],'value':[2,3,4]})
    result=compare_frames(left,right,['key'])
    assert result['matching_keys']==2 and result['missing_keys']==1 and result['extra_keys']==1
    assert result['columns']['value']['different']==2
    assert result['columns']['value']['missingness_different']==1


def test_comparison_treats_qa_boolean_flags_as_labels():
    left=pd.DataFrame({'component':[1,2],'retained':[True,False]})
    right=pd.DataFrame({'component':[1,2],'retained':[True,True]})
    assert compare_frames(left,right,['component'])['columns']['retained']['different']==1


def test_numeric_contract_comparison_rejects_unparseable_values(tmp_path):
    path=tmp_path/'synthetic.csv'
    pd.DataFrame({'lad_code':['E06000001'],'year':[2017],'count_active_business':['broken']}).to_csv(path,index=False)
    with pytest.raises(ValueError,match='Non-numeric'):
        compare_table(path,path,'business_2017')


def test_download_preserves_evidence_and_checksum_failure(tmp_path,monkeypatch):
    content=b'PK synthetic archive response'
    class Response(BytesIO):
        url='https://www.ons.gov.uk/synthetic'
        headers={'Content-Type':'application/zip'}
    monkeypatch.setattr(source_io,'urlopen',lambda *a,**kw:Response(content))
    spec={'id':'synthetic','url':Response.url,'filename':'synthetic.zip', 'expected_sha256':hashlib.sha256(content).hexdigest()}
    result=source_io.download_plan([spec],tmp_path/'good',1)
    assert result['downloads']['synthetic']['sha256']==spec['expected_sha256']
    assert source_io.verified_sources(tmp_path/'good/downloads.json')[0]['synthetic'].read_bytes()==content
    with pytest.raises(FileExistsError): source_io.download_plan([spec],tmp_path/'good',1)
    result=source_io.download_plan([{**spec,'expected_sha256':'0'*64}],tmp_path/'bad',1)
    assert not result['downloads']
    assert result['failures']['synthetic']['retained_response_sha256']==spec['expected_sha256']
    # An explicit ID permits new source bytes while retaining the historical pin.
    changed={**spec,'expected_sha256':'0'*64,'data_vintage_id':'fixture-update-v1','vintage':'Fixture historical edition'}
    result=source_io.download_plan([changed],tmp_path/'updated',1)
    record=result['downloads']['synthetic']
    assert record['sha256']==spec['expected_sha256'] and record['historical_sha256']=='0'*64
    assert record['data_vintage_id']=='fixture-update-v1' and record['historical_checksum_matches'] is False


def test_source_download_rejects_release_paths_and_nonofficial_hosts(tmp_path):
    with pytest.raises(ValueError): source_io.private_destination(source_io.PACKAGE_ROOT/'data/real')
    with pytest.raises(ValueError): source_io.fetch({'url':'https://example.org/x','filename':'x.zip'},tmp_path)
    with pytest.raises(ValueError): source_io.fetch({'url':'https://www.ons.gov.uk/x','filename':'../x.zip'},tmp_path)
