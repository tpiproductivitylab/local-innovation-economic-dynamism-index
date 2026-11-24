"""Fabricated offline fixtures for assembly and provenance errors, never source data."""
from datetime import datetime, timezone
import json

import pandas as pd
import pytest

from smc_index import input_assembly as assembly, source_io
from smc_index.source_io import sha256, write_json
from smc_index.validation import (contracts, check_manifest_identity, check_table_identity,
                                  validate_inputs)


@pytest.fixture
def mocked_public(tmp_path, synthetic, monkeypatch):
    # Simulate the already-verified-source boundary; the fixture itself is fabricated.
    directory=tmp_path/'fabricated_sources'; directory.mkdir()
    for key in assembly.PUBLIC_STATISTICS:
        path=synthetic/contracts()[key]['path']; frame=pd.read_csv(path)
        for column in ['geography_type','urn','source','source_url','lad_name','itl_name']:
            if column in frame:
                frame[column]=frame[column].astype(str).str.replace('SYNTHETIC','Fixture',regex=False).str.replace('Synthetic','Fixture',regex=False).str.replace('example.invalid','fixture.invalid',regex=False)
        target=directory/contracts()[key]['path'];target.parent.mkdir(parents=True,exist_ok=True);frame.to_csv(target,index=False)
    def verified(*args):
        key=args[1];path=directory/contracts()[key]['path']
        return path,{'data_kind':'observed','source':key,'fixture':'fabricated, not genuine acquisition evidence'},'Fixture reviewed vintage'
    monkeypatch.setattr(assembly,'_prepared_source',verified)
    monkeypatch.setattr(assembly,'_labour_source',verified)
    return directory


def test_assembly_copies_nine_and_generates_non_synthetic_manifest(tmp_path,mocked_public):
    destination=tmp_path/'assembled'
    result=assembly.assemble_public(mocked_public,tmp_path/'nomis',tmp_path/'nisra',destination,'fixture-public-v1')
    assert result['valid_public_assembly'] and not result['index_ready'] and not result['synthetic']
    assert set(result['tables'])==set(assembly.PUBLIC_STATISTICS)
    assert result['missing_required_sources']==['geography','grants','memberships','patents']
    manifest=json.loads((destination/'input_manifest.json').read_text())
    assert manifest['data_release_id']=='fixture-public-v1' and manifest['data_kind']=='observed'
    assert result['redistribution']==manifest['redistribution']
    for key,source in manifest['sources'].items():
        assert source['table_sha256']==sha256(destination/contracts()[key]['path'])
        assert source['source_vintage']=='Fixture reviewed vintage'
        assert source['provenance_sha256']==sha256(destination/source['provenance_file'])
    assert not (destination/contracts()['patents']['path']).exists()
    with pytest.raises(FileExistsError):
        assembly.assemble_public(mocked_public,tmp_path/'nomis',tmp_path/'nisra',destination,'fixture-public-v2')
    with pytest.raises(ValueError,match='non-synthetic'):
        assembly.assemble_public(mocked_public,tmp_path/'nomis',tmp_path/'nisra',tmp_path/'bad','synthetic-demo-v1')


@pytest.mark.parametrize('fault',['flag','id','table','provenance'])
def test_assembled_manifest_rejects_wrong_kind_id_or_fingerprints(tmp_path,mocked_public,fault):
    destination=tmp_path/'assembled'
    assembly.assemble_public(mocked_public,tmp_path/'nomis',tmp_path/'nisra',destination,'fixture-public-v1')
    path=destination/'input_manifest.json';manifest=json.loads(path.read_text())
    if fault=='flag': manifest['synthetic']=True
    elif fault=='id': manifest['data_release_id']='synthetic-demo-v1'
    elif fault=='table':
        table=destination/contracts()['business']['path'];table.write_bytes(table.read_bytes()+b'\n')
    else:
        record=destination/manifest['sources']['business']['provenance_file'];record.write_text('{}')
    write_json(path,manifest)
    with pytest.raises(ValueError): assembly.validate_public_assembly(destination)
    if fault in ['flag','id']:
        with pytest.raises(ValueError): validate_inputs(destination)


def test_synthetic_marker_cannot_be_relabelled_as_real(synthetic):
    manifest=json.loads((synthetic/'input_manifest.json').read_text())
    manifest['synthetic']=False;manifest['data_release_id']='observed-fixture'
    with pytest.raises(ValueError,match='SYNTHETIC marker'): check_manifest_identity(synthetic,manifest)


def test_synthetic_manifest_does_not_accept_real_geography():
    frame=pd.DataFrame({'lad_code':['E06000001'],'lad_name':['Fixture place'],'itl_code':['TLC11']})
    with pytest.raises(ValueError,match='real geography'): check_table_identity('geography',frame,True)


def test_observed_manifest_rejects_explicit_demo_source_markers():
    frame=pd.DataFrame({'source_url':['https://example.invalid/synthetic']})
    with pytest.raises(ValueError,match='synthetic source markers'): check_table_identity('nisra',frame,False)


def test_prepared_source_requires_actual_observed_record(tmp_path):
    write_json(tmp_path/'business_preparation.json',{'source':'business','input_path':contracts()['business']['path'],
                                                  'data_kind':'synthetic','validation':{'valid_schema':True}})
    with pytest.raises(ValueError,match='observed preparation'):
        assembly._prepared_source(tmp_path,'business',contracts()['business'])


def test_labour_raw_response_tampering_is_detected(tmp_path):
    path=tmp_path/'nomis_aps_gb_2017_2023.csv';path.write_text('fixture\n')
    raw=tmp_path/'raw';raw.mkdir();response=raw/'response-000.bin';response.write_bytes(b'changed')
    write_json(tmp_path/'acquisition.json',{'source':'nomis','data_kind':'observed','extracted_at':'2026-11-22',
        'snapshot_sha256':sha256(path),'responses':[{'path':response.name,'url':'https://www.nomisweb.co.uk/fixture','sha256':'0'*64}]})
    with pytest.raises(ValueError,match='nomis response'): assembly._labour_source(tmp_path,'nomis')


def test_productivity_download_remains_available_after_release_day(tmp_path,monkeypatch):
    from io import BytesIO
    class Clock:
        @staticmethod
        def now(tz): return datetime(2026,11,24,tzinfo=timezone.utc)
        fromisoformat=staticmethod(datetime.fromisoformat)
    monkeypatch.setattr(source_io,'datetime',Clock)
    class Response(BytesIO):
        url='https://www.ons.gov.uk/fixture'
        headers={'Content-Type':'application/vnd.ms-excel'}
    monkeypatch.setattr(source_io,'urlopen',lambda *a,**kw: Response(b'PK fixture'))
    spec={'id':'productivity_2025','url':'https://www.ons.gov.uk/fixture','filename':'fixture.xls',
          'download_before_utc':'2026-11-24T00:00:00+00:00'}
    assert source_io.fetch(spec,tmp_path)['bytes']==10


def test_earnings_exclusions_are_recorded_by_year_without_changing_values(monkeypatch):
    from smc_index import source_parsers
    geography=pd.DataFrame({'lad_code':['E06000001','N09000001'],'lad_name':['Fixture A','Fixture B'],
        'itl_level':['itl1','itl1'],'itl_code':['TLC','TLN'],'itl_name':['Fixture region','Fixture nation']})
    def extract(path,year,ni=False):
        codes=['N09000001'] if ni else ['E06000001','E07000001']
        return pd.DataFrame({'lad_code':codes,'date':[f'{year}-12-31']*len(codes),'nominal_weekly_wage':[500]*len(codes)})
    monkeypatch.setattr(source_parsers,'prepare_ashe_archive',extract)
    result=source_parsers.prepare_earnings({2020:'fixture',2021:'fixture'},{2020:'fixture',2021:'fixture'},geography)
    assert len(result)==4 and result.nominal_weekly_wage.eq(500).all()
    for year,record in result.attrs['source_audit']['non_LAD23_rows_by_year'].items():
        assert year in ['2020','2021'] and record['dropped_rows']==1
        assert record['dropped_source_codes']==['E07000001']
