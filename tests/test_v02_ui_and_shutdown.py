import json
from pathlib import Path
from PySide6.QtCore import Qt
from qfluentwidgets import Theme,setTheme
from hoyo_audio_studio.config import AppPaths
from hoyo_audio_studio.ui.main_window import MainWindow
from hoyo_audio_studio.application.import_service import ImportService
from hoyo_audio_studio.application.library_service import LibraryService
from test_import import wav_file
from test_naming import naming_fixture


def test_naming_ui_preview_check_edit_and_no_implicit_apply(qtbot,database,tmp_path):
    service,track=naming_fixture(database,tmp_path)
    paths=AppPaths(tmp_path/'userdata');paths.ensure()
    window=MainWindow(database,paths)
    qtbot.addWidget(window)
    window.show()
    preview=service.generate_name_candidates(track['project_id'])
    window.naming.set_preview(preview)
    window.navigate('naming')
    window.naming.table.selectRow(0)
    assert window.naming.model.rowCount()==1
    assert 'Protobuf' in window.naming.details.toPlainText()
    index=window.naming.model.index(0,2)
    assert window.naming.model.setData(index,'建议新名称')
    assert LibraryService(database).tracks(True)[0]['name']=='剧情 ___ 原名称'
    for mode in ['完整匹配','存在变化','人工锁定','全部']:
        window.naming.filter_box.setCurrentText(mode)
    for theme in [Theme.DARK,Theme.LIGHT]:
        setTheme(theme);qtbot.wait(30)
    window.close()


def test_close_cancels_large_export_without_partial_or_source_loss(qtbot,database,tmp_path):
    source=tmp_path/'large.wav'
    # Non-product stress fixture: copying does not interpret audio.
    with source.open('wb') as stream:
        for _ in range(96):stream.write(b'0123456789abcdef'*65536)
    paths=AppPaths(tmp_path/'userdata');paths.ensure()
    window=MainWindow(database,paths)
    qtbot.addWidget(window)
    window.show()
    started=[]
    def export(progress,cancel):
        started.append(True)
        return window.exporter.run([{'path':str(source),'category':'test'}],tmp_path/'out',cancel=cancel,progress=progress)
    window.run_job(export)
    qtbot.waitUntil(lambda:bool(started),timeout=3000)
    window.close()
    qtbot.waitUntil(lambda:not window.isVisible(),timeout=6000)
    assert source.exists() and source.stat().st_size==96*1048576
    assert not list((tmp_path/'out').rglob('*.partial'))
    assert window.jobs.pool.activeThreadCount()==0


def test_snapshot_idempotent_and_absent_keeps_history(database,tmp_path):
    from hoyo_audio_studio.application.version_service import VersionService
    wav_file(tmp_path/'one.wav');wav_file(tmp_path/'two.wav')
    ImportService(database).run(tmp_path)
    library=LibraryService(database)
    pid=library.projects()[0]['id']
    service=VersionService(database)
    before=service.capture(pid)
    assert service.capture(pid)==before
    (tmp_path/'two.wav').unlink()
    ImportService(database).run(tmp_path)
    after=service.list(pid)[0]['id']
    assert before!=after
    assert len(service.compare(before,after)['当前快照未出现'])==1
    assert len(library.tracks(True))==2
    library.scan_availability()
    assert sum(not r['available'] for r in library.tracks(True))==1


def test_external_filename_change_keeps_audio_reference_and_manual_name(database,tmp_path):
    wav_file(tmp_path/'old.wav')
    ImportService(database).run(tmp_path)
    library=LibraryService(database)
    before=library.tracks(True)[0]
    from hoyo_audio_studio.application.naming_service import BgmNamingService
    BgmNamingService(database).edit_name(before['id'],'人工名称保持')
    (tmp_path/'old.wav').rename(tmp_path/'new.wav')
    ImportService(database).run(tmp_path)
    after=library.tracks(True)
    assert len(after)==1 and after[0]['id']==before['id']
    assert after[0]['name']=='人工名称保持' and after[0]['path']==str(tmp_path/'new.wav')
