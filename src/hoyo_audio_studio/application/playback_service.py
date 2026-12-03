import random
import sqlite3
from pathlib import Path
from PySide6.QtCore import QObject, Signal, QUrl, QTimer
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer


class PlaybackService(QObject):
    trackChanged = Signal(object)
    error = Signal(str)
    queueChanged = Signal()
    modeChanged = Signal(str)

    @property
    def mode(self):
        return self._mode

    @mode.setter
    def mode(self,value):
        value=value if value in ['列表循环','单曲循环','随机播放'] else '列表循环'
        previous=getattr(self,'_mode',None)
        self._mode=value
        if previous!=value:
            self.modeChanged.emit(value)

    def __init__(self, database, parent=None):
        super().__init__(parent)
        self.db = database
        self.player = QMediaPlayer(self)
        self.output = QAudioOutput(self)
        self.player.setAudioOutput(self.output)
        self.output.setVolume(database.setting('volume', database.setting('default_volume', 0.65)))
        self.queue = database.setting('queue', []) if database.setting('restore_queue', True) else []
        self.index = -1
        self.mode = database.setting('play_mode', '列表循环')
        self.player.errorOccurred.connect(lambda *_: self.error.emit(self.player.errorString()))
        self.player.mediaStatusChanged.connect(self._status)

    def play(self, track, queue=None):
        # Resolve current database identity so edits and relocated paths reach playlists/queues.
        try:
            with self.db.connect() as con:
                fresh = con.execute("SELECT a.*,COALESCE(b.display_name,a.path) AS name,COALESCE(b.category,'音频') category FROM audio_files a LEFT JOIN bgm_tracks b ON b.audio_id=a.id WHERE a.id=?", (track['id'],)).fetchone()
        except sqlite3.Error as exc:
            self.error.emit('资源数据库不可用：'+str(exc))
            return
        if fresh:
            track = dict(track, **dict(fresh))
        if not Path(track['path']).is_file():
            self.error.emit(f"音频文件不存在：{track['path']}")
            return
        if queue is not None:
            self.queue = list(queue)
        self.index = next((i for i, r in enumerate(self.queue) if r['id'] == track['id']), -1)
        if self.index < 0:
            self.queue.append(track)
            self.index = len(self.queue) - 1
        url=QUrl.fromLocalFile(track['path'])
        if self.player.source()==url:
            self.player.setSource(QUrl())
        self.player.setSource(url)
        self.player.play()
        try:
            with self.db.connect() as con:
                if con.execute('SELECT 1 FROM audio_files WHERE id=?', (track['id'],)).fetchone():
                    con.execute('INSERT INTO playback_history(audio_id) VALUES(?)', (track['id'],))
        except sqlite3.Error as exc:
            self.player.stop()
            self.player.setSource(QUrl())
            self.error.emit('无法记录播放历史：'+str(exc))
            return
        self.trackChanged.emit(track)
        self.queueChanged.emit()

    def toggle(self):
        if self.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState:
            self.player.pause()
        elif self.player.source().isEmpty() and self.queue:
            self.play(self.queue[0])
        else:
            self.player.play()

    def step(self, direction=1):
        if not self.queue:
            return
        if self.mode == '随机播放' and direction > 0:
            candidates = [i for i in range(len(self.queue)) if i != self.index]
            index = random.choice(candidates) if candidates else 0
        else:
            index = (self.index + direction) % len(self.queue)
        self.play(self.queue[index])

    def enqueue(self, tracks, next_up=False):
        offset = self.index + 1 if next_up else len(self.queue)
        self.queue[offset:offset] = tracks
        self.queueChanged.emit()

    def _status(self, status):
        if status == QMediaPlayer.MediaStatus.EndOfMedia:
            if self.mode == '单曲循环':
                self.player.setPosition(0)
                self.player.play()
            else:
                QTimer.singleShot(0, self.step)

    def save(self):
        self.db.set_setting('volume', self.output.volume())
        self.db.set_setting('queue', self.queue)
        self.db.set_setting('play_mode', self.mode)
        self.player.stop()
        self.player.setSource(QUrl())
