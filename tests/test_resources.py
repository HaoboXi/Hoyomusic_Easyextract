import json
import shutil
from threading import Event
import pytest
from test_import import wav_file,write_csv
from hoyo_audio_studio.application.import_service import ImportService,Cancelled
from hoyo_audio_studio.application.resource_service import ResourceService
from hoyo_audio_studio.application.export_service import file_hash
from hoyo_audio_studio.application.library_service import LibraryService


def resource_fixture(database,tmp_path):
    root=tmp_path/'old'
    root.mkdir()
    wav_file(root/'sample.wav')
    write_csv(root/'metadata/media_index.csv',[{'media_id':'42','sha256':'payload','wav_path':str(root/'sample.wav'),'source_pck':'one'}])
    write_csv(root/'metadata/decode_results.csv',[{'media_id':'42','sha256':'payload','wav_path':str(root/'sample.wav'),'wav_sha256':file_hash(root/'sample.wav'),'wav_size':str((root/'sample.wav').stat().st_size)}])
    ImportService(database).run(root)
    return root,LibraryService(database).projects()[0]['id']


def test_quick_full_missing_changed_and_truncated(database,tmp_path):
    root,pid=resource_fixture(database,tmp_path)
    service=ResourceService(database)
    # Filter synthetic WEM reference absent in tiny fixture; the WAV must be fully checked.
    quick=next(r for r in service.check(pid)['results'] if r['kind']=='WAV')
    assert quick['status']=='尚未完整校验' and quick['quick_ok']
    assert next(r for r in service.check(pid,True)['results'] if r['kind']=='WAV')['status']=='正常'
    data=(root/'sample.wav').read_bytes()
    (root/'sample.wav').write_bytes(data[:-1]+bytes([data[-1]^255]))
    assert next(r for r in service.check(pid,True)['results'] if r['kind']=='WAV')['status']=='内容已变化'
    (root/'sample.wav').write_bytes(b'bad'+data[3:])
    assert next(r for r in service.check(pid)['results'] if r['kind']=='WAV')['status']=='文件结构异常'
    (root/'sample.wav').write_bytes(data[:-10])
    assert next(r for r in service.check(pid)['results'] if r['kind']=='WAV')['status']=='内容已变化'
    (root/'sample.wav').unlink()
    assert next(r for r in service.check(pid)['results'] if r['kind']=='WAV')['status']=='文件缺失'


def test_relocation_hash_identity_transaction_cancel_and_stale(database,tmp_path):
    root,pid=resource_fixture(database,tmp_path)
    target=tmp_path/'new'
    shutil.copytree(root,target)
    service=ResourceService(database)
    preview=service.preview_relocation(pid,target)
    event=Event();event.set()
    with pytest.raises(Cancelled):service.apply_relocation(preview,cancel=event)
    assert LibraryService(database).tracks()[0]['path']==str(root/'sample.wav')
    original=(target/'sample.wav').read_bytes()
    (target/'sample.wav').write_bytes(original[:-1]+bytes([original[-1]^255]))
    with pytest.raises(ValueError):service.apply_relocation(preview)
    assert any(r['status']=='内容不一致' for r in service.preview_relocation(pid,target)['results'])
    (target/'sample.wav').write_bytes(original)
    result=service.apply_relocation(service.preview_relocation(pid,target))
    assert result['relinked']==1
    assert LibraryService(database).tracks()[0]['path']==str(target/'sample.wav')
    assert (root/'sample.wav').exists()


def test_integrity_cancel_preserves_previous_results(database,tmp_path):
    root,pid=resource_fixture(database,tmp_path)
    service=ResourceService(database)
    service.check(pid,True)
    before=service.locations(pid)
    event=Event();event.set()
    with pytest.raises(Cancelled):service.check(pid,True,cancel=event)
    assert before==service.locations(pid)
