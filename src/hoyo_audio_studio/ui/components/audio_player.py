from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout
from PySide6.QtMultimedia import QMediaPlayer
from qfluentwidgets import CardWidget, BodyLabel, CaptionLabel, PushButton, Slider, ComboBox
from hoyo_audio_studio.ui.components.audio_waveform import AudioWaveformWidget


def timestamp(ms):
    seconds = int(ms / 1000)
    return f'{seconds // 60}:{seconds % 60:02}'


class AudioPlayer(CardWidget):
    def __init__(self, service, jobs, paths, parent=None):
        super().__init__(parent)
        self.service = service
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 10, 20, 10)
        row = QHBoxLayout()
        self.title = BodyLabel('尚未播放')
        self.title.setMinimumWidth(160)
        self.title.setMaximumWidth(330)
        row.addWidget(self.title, 1)
        for text, callback in [('上一首', lambda: service.step(-1)), ('播放', service.toggle), ('下一首', lambda: service.step(1)), ('停止', service.player.stop)]:
            button = PushButton(text)
            button.clicked.connect(callback)
            row.addWidget(button)
            if text == '播放':
                self.play_button = button
        self.mode = ComboBox()
        self.mode.addItems(['列表循环', '单曲循环', '随机播放'])
        self.mode.setCurrentText(service.mode)
        self.mode.currentTextChanged.connect(lambda value: setattr(service, 'mode', value))
        service.modeChanged.connect(self.mode.setCurrentText)
        row.addWidget(self.mode)
        mute = PushButton('静音')
        mute.setCheckable(True)
        mute.toggled.connect(service.output.setMuted)
        row.addWidget(mute)
        self.volume = Slider(Qt.Orientation.Horizontal)
        self.volume.setFixedWidth(95)
        self.volume.setRange(0, 100)
        self.volume.setValue(round(service.output.volume() * 100))
        self.volume.valueChanged.connect(lambda value: service.output.setVolume(value / 100))
        row.addWidget(self.volume)
        layout.addLayout(row)
        self.waveform = AudioWaveformWidget(jobs, paths.cache, database=service.db)
        self.waveform.seek.connect(service.player.setPosition)
        layout.addWidget(self.waveform)
        progress = QHBoxLayout()
        self.time = CaptionLabel('0:00 / 0:00')
        self.slider = Slider(Qt.Orientation.Horizontal)
        self.slider.setRange(0, 0)
        self.slider.sliderMoved.connect(service.player.setPosition)
        progress.addWidget(self.time)
        progress.addWidget(self.slider, 1)
        self.queue_label = CaptionLabel('队列 0 首')
        progress.addWidget(self.queue_label)
        layout.addLayout(progress)
        service.trackChanged.connect(self._track)
        service.player.positionChanged.connect(self._position)
        service.player.durationChanged.connect(self.slider.setMaximum)
        service.player.playbackStateChanged.connect(lambda state: self.play_button.setText('暂停' if state == QMediaPlayer.PlaybackState.PlayingState else '播放'))
        service.queueChanged.connect(lambda: self.queue_label.setText(f'队列 {len(service.queue)} 首'))

    def _track(self, track):
        self.title.setText(track['name'])
        self.title.setToolTip(track['path'])
        self.waveform.load(track)

    def _position(self, value):
        if not self.slider.isSliderDown():
            self.slider.setValue(value)
        self.time.setText(f'{timestamp(value)} / {timestamp(self.service.player.duration())}')
        self.waveform.set_position(value)
