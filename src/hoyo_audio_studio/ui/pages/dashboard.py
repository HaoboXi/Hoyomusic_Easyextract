from PySide6.QtWidgets import QWidget, QVBoxLayout, QHBoxLayout, QGridLayout
from qfluentwidgets import TitleLabel, SubtitleLabel, BodyLabel, CaptionLabel, CardWidget, PrimaryPushButton, PushButton, ScrollArea


class DashboardPage(QWidget):
    def __init__(self, library, import_callback, navigate, parent=None):
        super().__init__(parent)
        self.setObjectName('dashboard')
        self.library = library
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = ScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setStyleSheet('QScrollArea { border: none; background: transparent; }')
        content = QWidget()
        content.setStyleSheet('background: transparent;')
        scroll.setWidget(content)
        outer.addWidget(scroll)
        layout = QVBoxLayout(content)
        layout.setContentsMargins(32, 26, 32, 24)
        layout.setSpacing(20)
        layout.addWidget(CaptionLabel('HOYO AUDIO STUDIO / 资源工作台'))
        layout.addWidget(TitleLabel('让每一段旋律，都有迹可循。'))
        layout.addWidget(BodyLabel('Nexus Anima · 已提取音频管理、命名证据与无损试听'))
        buttons = QHBoxLayout()
        for label, callback, primary in [('导入现有资源', import_callback, True), ('BGM 音乐库', lambda: navigate('bgmLibrary'), False), ('完整音频库', lambda: navigate('audioLibrary'), False), ('资源报告', lambda: navigate('reports'), False)]:
            button = (PrimaryPushButton if primary else PushButton)(label)
            button.clicked.connect(callback)
            buttons.addWidget(button)
        buttons.addStretch()
        layout.addLayout(buttons)
        self.empty = BodyLabel('欢迎使用。先导入已提取工程或 BGM 文件夹，建立你的本地音乐库。')
        layout.addWidget(self.empty)
        grid = QGridLayout()
        self.values = {}
        for i, key in enumerate(['PCK', 'BNK', '媒体版本', 'BGM', '已匹配内部状态', '未确认']):
            card = CardWidget()
            card.setMinimumHeight(108)
            box = QVBoxLayout(card)
            box.setContentsMargins(20, 18, 20, 18)
            box.addWidget(CaptionLabel(key))
            value = TitleLabel('—')
            self.values[key] = value
            box.addWidget(value)
            grid.addWidget(card, i // 3, i % 3)
        layout.addLayout(grid)
        self.summary = BodyLabel('')
        layout.addWidget(self.summary)
        layout.addWidget(SubtitleLabel('最近播放'))
        self.recent = BodyLabel('暂无播放记录')
        self.recent.setWordWrap(True)
        layout.addWidget(self.recent)
        layout.addStretch()
        layout.addWidget(CaptionLabel('V0.2.0 · 智能音乐识别与资源管理 · 不修改源音频'))

    def refresh(self):
        stats = self.library.stats()
        for key, widget in self.values.items():
            widget.setText(f'{stats[key]:,}')
        self.empty.setVisible(not stats['项目'])
        from datetime import datetime, timezone, timedelta
        imported = stats['最近导入 UTC']
        imported = datetime.fromisoformat(imported).astimezone(timezone(timedelta(hours=8))).strftime('%Y-%m-%d %H:%M:%S') if imported else '暂无'
        self.summary.setText(f"已解码音频容量 {stats['WAV 字节'] / 1e9:.2f} GB　·　最近导入 {imported}（北京时间）")
        self.recent.setText('\n'.join(stats['最近播放']) or '暂无播放记录')
