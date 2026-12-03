"""Real-time stability run; duration is wall time, never accelerated."""
import argparse
import json
import shutil
import time
from pathlib import Path
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication
from hoyo_audio_studio.config import AppPaths
from hoyo_audio_studio.infrastructure.database.database import Database
from hoyo_audio_studio.application.library_service import LibraryService
from hoyo_audio_studio.application.playback_service import PlaybackService

parser = argparse.ArgumentParser()
parser.add_argument('--seconds', type=int, default=3600)
args = parser.parse_args()
folder = Path('artifacts/soak')
folder.mkdir(parents=True, exist_ok=True)
import sqlite3
with sqlite3.connect(AppPaths.default().database) as source, sqlite3.connect(folder/'library.sqlite3') as target:
    source.backup(target)
db = Database(folder/'library.sqlite3')
app = QApplication([])
player = PlaybackService(db)
player.output.setVolume(0)  # muted output still decodes and advances real audio
tracks = sorted(LibraryService(db).tracks(True), key=lambda r: r['duration'])[:12]
errors, changes = [], []
start = time.monotonic()
last_position = [-1, time.monotonic()]
player.error.connect(errors.append)
player.trackChanged.connect(lambda t: changes.append({'seconds': round(time.monotonic()-start,2), 'id': t['id'], 'name': t['name']}))
report = Path('reports/playback_soak.json')
report.parent.mkdir(exist_ok=True)

def sample():
    elapsed = time.monotonic() - start
    pos = player.player.position()
    if pos != last_position[0]:
        last_position[:] = [pos, time.monotonic()]
    if time.monotonic() - last_position[1] > 30:
        errors.append('播放位置超过 30 秒未推进')
        last_position[1] = time.monotonic()
    result = {'requested_seconds': args.seconds, 'elapsed_seconds': round(elapsed,3), 'status': 'completed' if elapsed >= args.seconds else 'running', 'errors': errors, 'track_changes': changes, 'mode': player.mode, 'current_position_ms': pos, 'muted': True}
    report.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    if elapsed >= args.seconds:
        player.player.stop()
        app.quit()

timer = QTimer()
timer.timeout.connect(sample)
timer.start(1000)
player.play(tracks[0], tracks)
app.exec()
raise SystemExit(bool(errors))
