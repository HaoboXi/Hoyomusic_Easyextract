import json
import pytest
from hoyo_audio_studio.application.naming_service import BgmNamingService,encoded
from hoyo_audio_studio.domain.naming.hash_evidence import fnv,string_boundary,resolve
from hoyo_audio_studio.application.import_service import ImportService
from hoyo_audio_studio.application.library_service import LibraryService
from test_import import wav_file


def naming_fixture(database,tmp_path,manual=False):
    root=tmp_path/'bgm'
    root.mkdir()
    wav_file(root/'剧情 ___ 原名称.wav')
    ImportService(database).run(root)
    track=LibraryService(database).tracks(True)[0]
    gid,sid=fnv('StateGroup_Test'),fnv('State_Story_school_BGM')
    evidence={'mapping':{'state_conditions_json':json.dumps([{'group_id':gid,'state_id':sid}])}}
    with database.connect() as con:
        tid=con.execute('SELECT id FROM bgm_tracks').fetchone()[0]
        con.execute("INSERT INTO name_evidence(track_id,source,data) VALUES(?,'test',?) ON CONFLICT(track_id,source) DO UPDATE SET data=excluded.data",(tid,encoded(evidence)))
        con.execute('DELETE FROM name_evidence WHERE track_id=? AND source!=?',(tid,'test'))
        values=[{'id':gid,'name':'StateGroup_Test'},{'id':sid,'name':'State_Story_school_BGM'}]
        con.execute("INSERT INTO naming_configs(project_id,path,evidence,status) VALUES(?,'fixture.bin',?,'test fixture')",(track['project_id'],encoded(values)))
    service=BgmNamingService(database)
    if manual:
        service.edit_name(track['id'],'人工保护')
    return service,track


def test_fnv_protobuf_and_true_collision():
    assert fnv('EV_BGM_Play')==2487095916
    assert fnv('StateGroup_Master')==1819265446
    assert fnv('ABC')==fnv('abc')
    data=b'\x12\x04Test'
    assert string_boundary(data,2,6)==(0,2)
    assert string_boundary(b'junkTest',4,8) is None
    assert resolve({1:[{'name':'Alpha'},{'name':'Beta'}]},1)==('',True)


def test_preview_idempotent_apply_undo_and_reimport(database,tmp_path):
    service,track=naming_fixture(database,tmp_path)
    result=service.generate_name_candidates(track['project_id'])
    again=service.generate_name_candidates(track['project_id'])
    assert result['session_id']==again['session_id']
    candidate=result['rows'][0]
    assert candidate['match_status']=='完整匹配'
    assert candidate['suggested_name']=='剧情 ___ 学校'
    change={'session_id':result['session_id'],'candidate_ids':[candidate['candidate_id']]}
    assert service.apply_changes(change)['applied']==1
    assert service.apply_changes(change)['applied']==0
    assert LibraryService(database).tracks(True)[0]['name']=='剧情 ___ 学校'
    ImportService(database).run(tmp_path/'bgm')
    assert LibraryService(database).tracks(True)[0]['name']=='剧情 ___ 学校'
    service.undo_changes(result['session_id'])
    assert LibraryService(database).tracks(True)[0]['name']=='剧情 ___ 原名称'
    assert (tmp_path/'bgm/剧情 ___ 原名称.wav').exists()


def test_manual_lock_stale_preview_and_collision(database,tmp_path):
    service,track=naming_fixture(database,tmp_path)
    preview=service.generate_name_candidates(track['project_id'])
    sid=service.edit_name(track['id'],'逃跑刃的追逐')
    result=service.apply_changes({'session_id':preview['session_id'],'candidate_ids':[preview['rows'][0]['candidate_id']]})
    assert result['applied']==0 and result['protected_or_untrusted']==1
    ImportService(database).run(tmp_path/'bgm')
    assert LibraryService(database).tracks(True)[0]['name']=='逃跑刃的追逐'
    service.undo_changes(sid)
    with database.connect() as con:
        values=[{'id':fnv('StateGroup_Test'),'name':'StateGroup_Test'},{'id':fnv('State_Story_school_BGM'),'name':'State_Story_school_BGM'},{'id':fnv('State_Story_school_BGM'),'name':'collision'}]
        con.execute('UPDATE naming_configs SET evidence=?',(encoded(values),))
    assert service.generate_name_candidates(track['project_id'])['rows'][0]['match_status']=='哈希冲突'


def test_discovery_validates_boundaries_and_build_not_hardcoded(database,tmp_path):
    service,track=naming_fixture(database,tmp_path)
    data=tmp_path/'Game_Data/PersistentAssets/Bin/999999'
    data.mkdir(parents=True)
    names=[b'StateGroup_Test',b'State_Story_school_BGM']
    (data/'new-file.bin').write_bytes(b''.join(b'\x12'+bytes([len(n)])+n for n in names))
    scan=service.scan(track['project_id'],tmp_path/'Game_Data')
    assert scan['verified']==1
    assert scan['configs'][0]['build_version']=='999999'
    assert service.generate_name_candidates(track['project_id'])['rows'][0]['match_status']=='完整匹配'
    with database.connect() as con:
        original_id=con.execute('SELECT id FROM naming_configs WHERE path=?',(str(data/'new-file.bin'),)).fetchone()[0]
    (data/'aaa-added-before-existing.bin').write_bytes(b'unknown binary, no evidence')
    service.scan(track['project_id'],tmp_path/'Game_Data')
    with database.connect() as con:
        assert con.execute('SELECT id FROM naming_configs WHERE path=?',(str(data/'new-file.bin'),)).fetchone()[0]==original_id
