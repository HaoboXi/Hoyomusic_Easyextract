import wave
import pytest
from PySide6.QtCore import QEventLoop,QTimer
from PySide6.QtMultimedia import QMediaPlayer
from hoyo_audio_studio.application.playback_service import PlaybackService
from hoyo_audio_studio.application.import_service import ImportService
from hoyo_audio_studio.application.library_service import LibraryService
from hoyo_audio_studio.application.job_manager import JobManager
from hoyo_audio_studio.ui.components.audio_waveform import AudioWaveformWidget


def audio_tracks(database,tmp_path):
    for name in ['one.wav','two.wav']:
        with wave.open(str(tmp_path/name),'wb') as stream:
            stream.setparams((1,2,8000,0,'NONE','not compressed'))
            stream.writeframes(b'\x01\x02'*1600)
    ImportService(database).run(tmp_path)
    return LibraryService(database).tracks(True)


def test_real_eof_list_repeat_random_and_invalid(qtbot,database,tmp_path):
    tracks=audio_tracks(database,tmp_path)
    service=PlaybackService(database)
    service.output.setVolume(0)
    changes=[]
    service.trackChanged.connect(lambda row:changes.append(row['id']))
    service.play(tracks[0],tracks)
    qtbot.waitUntil(lambda:len(changes)>=3,timeout=6000)
    assert changes[:3]==[tracks[0]['id'],tracks[1]['id'],tracks[0]['id']]
    service.player.stop()
    service.mode='随机播放'
    previous=service.index
    service.step()
    assert service.index!=previous
    service.player.stop()
    service.mode='单曲循环'
    changes.clear()
    endings=[]
    service.player.mediaStatusChanged.connect(lambda state:endings.append(state) if state==QMediaPlayer.MediaStatus.EndOfMedia else None)
    service.play(tracks[0],tracks)
    qtbot.waitUntil(lambda:len(endings)>=2,timeout=6000)
    assert len(changes)==1
    service.save()
    qtbot.wait(100)
    from pathlib import Path
    path=Path(tracks[0]['path'])
    path.unlink()
    with qtbot.waitSignal(service.error,timeout=3000):
        service.play(tracks[0])
    path.write_bytes(b'broken PCM')
    with qtbot.waitSignal(service.error,timeout=6000):
        service.play(tracks[0])
    service.save()
    database.set_setting('restore_queue',False)
    restored=PlaybackService(database)
    assert restored.queue==[]
    restored.save()


def test_fast_switch_waveform_latest_result_and_cleanup(qtbot,database,tmp_path):
    tracks=audio_tracks(database,tmp_path)
    jobs=JobManager()
    widget=AudioWaveformWidget(jobs,tmp_path/'cache')
    qtbot.addWidget(widget)
    for i in range(12):
        widget.load(tracks[i%2])
    qtbot.waitUntil(lambda:widget.samples is not None,timeout=6000)
    from hoyo_audio_studio.application.export_service import file_hash
    assert widget.samples['sha256']==file_hash(tracks[1]['path'])
    assert jobs.pool.waitForDone(3000)
    widget.close()
