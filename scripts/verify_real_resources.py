"""Integration checks against existing files; no extraction or source writes."""
import ctypes
import json
import os
import time
from pathlib import Path
from PySide6.QtCore import QEventLoop, QTimer
from PySide6.QtWidgets import QApplication
from qfluentwidgets import Theme, setTheme
from hoyo_audio_studio.config import AppPaths
from hoyo_audio_studio.infrastructure.database.database import Database
from hoyo_audio_studio.application.import_service import ImportService
from hoyo_audio_studio.ui.main_window import MainWindow


def pump(ms):
    loop = QEventLoop()
    QTimer.singleShot(ms, loop.quit)
    loop.exec()


out = Path('artifacts')
out.mkdir(exist_ok=True)
screenshots = Path('screenshots')
screenshots.mkdir(exist_ok=True)
paths = AppPaths.default()
paths.ensure()
database = Database(paths.database)
before = None
with database.connect() as con:
    before = {name: con.execute(f'SELECT count(*) FROM {name}').fetchone()[0] for name in ['media_versions', 'bgm_tracks', 'media_sources', 'banks', 'event_mapping']}
start = time.perf_counter()
for path in [r'E:\NexusAnima_AnimeStudio_Debug\wwise_extract_v2', r'E:\NexusAnima_AnimeStudio_Debug\bgm_scene_named']:
    ImportService(database).run(path)
reimport_seconds = time.perf_counter() - start
with database.connect() as con:
    after = {name: con.execute(f'SELECT count(*) FROM {name}').fetchone()[0] for name in before}
    conflicts = [dict(r) for r in con.execute('SELECT m.media_id,count(v.id) AS versions FROM media_assets m JOIN media_versions v ON v.asset_id=m.id GROUP BY m.id HAVING count(v.id)>1')]
    overrides = [dict(r) for r in con.execute("SELECT display_name,user_override FROM bgm_tracks WHERE user_override!=''")]
assert before == after, (before, after)
assert after['media_versions'] == 12696 and after['bgm_tracks'] == 163
assert len(conflicts) == 6 and all(r['versions'] == 2 for r in conflicts)
app = QApplication([])
setTheme(Theme.DARK)
start = time.perf_counter()
window = MainWindow(database, paths)
window.show()
pump(350)
startup_seconds = time.perf_counter() - start
assert window.stackedWidget.mapTo(window, window.stackedWidget.rect().topLeft()).y() >= 48
window.grab().save(str(screenshots / 'dashboard.png'))
window.navigate('bgmLibrary')
pump(250)
bgm = window.bgm.model.rows
track = min(bgm, key=lambda r: abs(r['duration'] - 60))
index = next(i for i, r in enumerate(bgm) if r['id'] == track['id'])
window.bgm.table.selectRow(window.bgm.proxy.mapFromSource(window.bgm.model.index(index, 0)).row())
window.playback.play(track, bgm)
pump(1800)
playing_position = window.playback.player.position()
error = window.playback.player.errorString()
assert playing_position > 0, (playing_position, error)
window.playback.player.pause()
pump(200)
paused_position = window.playback.player.position()
pump(200)
assert abs(window.playback.player.position() - paused_position) < 100
window.playback.player.setPosition(5000)
pump(200)
assert abs(window.playback.player.position() - 5000) < 300
window.playback.output.setVolume(.4)
assert abs(window.playback.output.volume() - .4) < .01
for _ in range(100):
    if window.audio_bar.waveform.samples is not None:
        break
    pump(100)
assert window.audio_bar.waveform.samples is not None
window.grab().save(str(screenshots / 'bgm-library-player-waveform.png'))
window.navigate('audioLibrary')
pump(250)
start = time.perf_counter()
window.audio.search.setText('710477505')
window.audio.filter()
search_ms = (time.perf_counter() - start) * 1000
assert window.audio.proxy.rowCount() == 2
window.audio.search.clear()
window.audio.filter()
window.grab().save(str(screenshots / 'audio-library.png'))
setTheme(Theme.LIGHT)
window.navigate('bgmLibrary')
pump(200)
window.grab().save(str(screenshots / 'light-theme.png'))
setTheme(Theme.DARK)
memory_mb = None
if os.name == 'nt':
    from ctypes import wintypes
    class MemoryCounters(ctypes.Structure):
        _fields_ = [('cb', wintypes.DWORD), ('PageFaultCount', wintypes.DWORD)] + [(name, ctypes.c_size_t) for name in ['PeakWorkingSetSize','WorkingSetSize','QuotaPeakPagedPoolUsage','QuotaPagedPoolUsage','QuotaPeakNonPagedPoolUsage','QuotaNonPagedPoolUsage','PagefileUsage','PeakPagefileUsage']]
    info = MemoryCounters()
    info.cb = ctypes.sizeof(info)
    kernel = ctypes.WinDLL('kernel32')
    kernel.GetCurrentProcess.restype = wintypes.HANDLE
    memory_info = ctypes.WinDLL('psapi').GetProcessMemoryInfo
    memory_info.argtypes = [wintypes.HANDLE, ctypes.POINTER(MemoryCounters), wintypes.DWORD]
    memory_info(kernel.GetCurrentProcess(), ctypes.byref(info), info.cb)
    memory_mb = round(info.WorkingSetSize / 1048576, 1)
result = {'counts': after, 'reimport_seconds': round(reimport_seconds, 3), 'window_create_show_seconds': round(startup_seconds, 3), 'search_ms': round(search_ms, 2), 'working_set_mb': memory_mb, 'conflicts': conflicts, 'manual_overrides': overrides, 'playback_position_ms': playing_position, 'playback_error': error, 'waveform_buckets': window.audio_bar.waveform.samples['buckets'], 'stats': window.library.stats()}
window.close()
pump(200)
(out / 'real-resource-results.json').write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
print(json.dumps(result, ensure_ascii=False, indent=2))
