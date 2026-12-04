import pytest
from test_import import wav_file
from hoyo_audio_studio.application.import_service import ImportService
from hoyo_audio_studio.application.library_service import LibraryService
from hoyo_audio_studio.application.playlist_service import PlaylistService
from hoyo_audio_studio.application.naming_service import BgmNamingService
from hoyo_audio_studio.application.version_service import VersionService
from hoyo_audio_studio.adapters.games.nexus_anima.adapter import NexusAnimaAdapter
from hoyo_audio_studio.adapters.games.contracts import ExtractionOptions,ExtractionResult


def test_playlist_live_names_order_and_no_file_deletion(database,tmp_path):
    wav_file(tmp_path/'one.wav');wav_file(tmp_path/'two.wav')
    ImportService(database).run(tmp_path)
    tracks=LibraryService(database).tracks(True)
    service=PlaylistService(database)
    pid=service.create('测试歌单')
    ids=[r['id'] for r in tracks]
    service.add(pid,ids);service.add(pid,ids)
    assert len(service.items(pid))==2
    service.reorder(pid,list(reversed(ids)))
    assert service.items(pid)[0]['id']==ids[1]
    BgmNamingService(database).edit_name(ids[0],'新的人工名称')
    assert service.items(pid)[1]['name']=='新的人工名称'
    service.rename(pid,'重命名歌单')
    service.remove(pid,[ids[0]])
    service.delete(pid)
    assert all((tmp_path/name).exists() for name in ['one.wav','two.wav'])


def test_snapshot_diffs_are_explicit_test_data():
    old=[{'identity':'x','kind':'media','media_id':'1','sha256':'aaa'},{'identity':'b','kind':'bgm','name':'old','event_ids':'2','conditions':[['3','4']],'sha256':'ddd'}]
    new=[{'identity':'y','kind':'media','media_id':'1','sha256':'bbb'},{'identity':'b','kind':'bgm','name':'new','event_ids':'2','conditions':[['3','4']],'sha256':'ddd'},{'identity':'c','kind':'bgm','name':'new state','event_ids':'2','conditions':[['3','5']],'sha256':'eee'}]
    diff=VersionService.compare_items(old,new)
    assert len(diff['新增音频'])==2 and len(diff['当前快照未出现'])==1
    assert len(diff['Media ID 内容版本变化'])==1
    assert len(diff['名称变化'])==1 and len(diff['新的音乐状态'])==1
    assert '不证明' in diff['说明']


def test_adapter_discovery_inventory_requires_verified_execution_plan(tmp_path):
    game=tmp_path/'game/NexusAnima_Data'
    package=game/'StreamingAssets/Audio/Pck/example.pck'
    package.parent.mkdir(parents=True)
    package.write_bytes(b'AKPK fixture, not real extraction')
    (game/'StreamingAssets/Bin').mkdir()
    adapter=NexusAnimaAdapter()
    plan=adapter.create_extraction_plan(ExtractionOptions(game,tmp_path/'output'))
    assert not plan.execution_supported and len(plan.packages)==1
    with pytest.raises(ValueError):adapter.extract_audio(plan)
    with pytest.raises(ValueError):adapter.create_extraction_plan(ExtractionOptions(game,game/'output'))
    with pytest.raises(ValueError):adapter.analyze_events(ExtractionResult('other',tmp_path,True))
