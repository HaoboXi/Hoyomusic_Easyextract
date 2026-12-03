from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QWidget
from qfluentwidgets import isDarkTheme
from hoyo_audio_studio.application.waveform_service import envelope


class AudioWaveformWidget(QWidget):
    seek = Signal(int)

    def __init__(self, jobs, cache, parent=None, database=None):
        super().__init__(parent)
        self.jobs, self.cache = jobs, cache
        self.database = database
        self.samples = None
        self.position = 0
        self.duration = 0
        self.job = None
        self.generation = 0
        self.message = '选择音乐，双击开始试听'
        self.setMinimumHeight(66)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def load(self, track):
        self.generation += 1
        generation = self.generation
        if self.job:
            self.job.cancel.set()
        self.samples = None
        self.duration = int(track['duration'] * 1000)
        self.position = 0
        self.message = '正在读取真实 PCM 波形…'
        self.update()
        limit = self.database.setting('cache_limit_mb',256)*1048576 if self.database else None
        self.job = self.jobs.create(lambda progress, cancel: envelope(track['path'], self.cache, cancel, cache_limit_bytes=limit))
        self.job.signals.finished.connect(lambda result: self._complete(generation, result))
        self.job.signals.failed.connect(lambda error: self._failed(generation, error))
        self.jobs.start(self.job)

    def _complete(self, generation, result):
        if generation == self.generation:
            self.samples = result
            self.update()

    def _failed(self, generation, error):
        if generation == self.generation:
            self.message = f'波形不可用：{error}'
            self.update()

    def set_position(self, position):
        self.position = position
        self.update()

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and self.duration:
            self.seek.emit(int(max(0, min(1, event.position().x() / max(1, self.width()))) * self.duration))

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        center = self.height() / 2
        painter.setPen(QColor('#7c8996'))
        if not self.samples:
            painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, self.message)
            return
        low, high = self.samples['min'], self.samples['max']
        position_x = self.position / max(1, self.duration) * self.width()
        for i in range(len(low)):
            x = i * self.width() / len(low)
            painter.setPen(QPen(QColor('#5bcbb7' if x <= position_x else ('#647a83' if isDarkTheme() else '#9caeb5')), 1))
            painter.drawLine(int(x), int(center - high[i] * center * .95), int(x), int(center - low[i] * center * .95))
        painter.setPen(QPen(QColor('#5bcbb7'), 2))
        painter.drawLine(int(position_x), 0, int(position_x), self.height())
