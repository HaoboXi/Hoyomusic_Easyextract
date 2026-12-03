from collections import Counter
from pathlib import Path
from PySide6.QtCore import Qt, QUrl, QTimer
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QWidget, QVBoxLayout, QHBoxLayout, QSplitter, QAbstractItemView, QHeaderView, QFileDialog
from qfluentwidgets import TitleLabel, CaptionLabel, SearchLineEdit, ComboBox, PushButton, PrimaryPushButton, TableView, RoundMenu, Action
from hoyo_audio_studio.ui.models.audio_table_model import AudioTableModel, AudioFilterModel
from hoyo_audio_studio.ui.components.metadata_panel import MetadataPanel


class LibraryPage(QWidget):
    def __init__(self, library, playback, export_callback, bgm=False, parent=None):
        super().__init__(parent)
        self.setObjectName('bgmLibrary' if bgm else 'audioLibrary')
        self.library, self.playback, self.export_callback, self.bgm = library, playback, export_callback, bgm
        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 22, 24, 16)
        layout.setSpacing(14)
        title = QHBoxLayout()
        title.addWidget(TitleLabel('BGM 音乐库' if bgm else '完整音频库'))
        title.addStretch()
        self.count = CaptionLabel('尚未导入')
        title.addWidget(self.count)
        layout.addLayout(title)
        layout.addWidget(CaptionLabel('保留每一个场景与命名线索。双击音乐开始试听。' if bgm else '按 Media ID 与内容哈希保留独立版本，可检索全部来源。'))
        toolbar = QHBoxLayout()
        self.search = SearchLineEdit()
        self.search.setPlaceholderText('搜索音乐、内部状态、Media ID 或 Event ID')
        toolbar.addWidget(self.search, 1)
        self.filters = {}
        keys = [('category', '全部分类')] if bgm else [('codec', '全部编码'), ('language', '全部语言'), ('source_pck', '全部 PCK')]
        for key, label in keys:
            box = ComboBox()
            box.setMinimumWidth(110)
            box.setMaximumWidth(210)
            box.addItem(label, userData='')
            box.currentIndexChanged.connect(self.filter)
            self.filters[key] = (box, label)
            toolbar.addWidget(box)
        export = PrimaryPushButton('导出选中')
        export.clicked.connect(self.export)
        toolbar.addWidget(export)
        toggle = PushButton('详情')
        toggle.clicked.connect(lambda: self.details.setVisible(not self.details.isVisible()))
        toolbar.addWidget(toggle)
        layout.addLayout(toolbar)
        self.table = TableView()
        self.model = AudioTableModel(bgm)
        self.proxy = AudioFilterModel(self)
        self.proxy.setSourceModel(self.model)
        self.table.setModel(self.proxy)
        self.table.setSortingEnabled(True)
        self.table.sortByColumn(-1,Qt.SortOrder.AscendingOrder)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.table.verticalHeader().hide()
        self.table.setBorderVisible(True)
        self.table.setBorderRadius(8)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        self.table.setColumnWidth(0, 330 if bgm else 170)
        self.table.doubleClicked.connect(lambda *_: self.play())
        self.table.selectionModel().selectionChanged.connect(self._selected)
        self.table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self.menu)
        self.details = MetadataPanel(library)
        split = QSplitter()
        split.addWidget(self.table)
        split.addWidget(self.details)
        split.setStretchFactor(0, 1)
        split.setSizes([850, 290])
        layout.addWidget(split, 1)
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.setInterval(150)
        self.timer.timeout.connect(self.filter)
        self.search.textChanged.connect(lambda: self.timer.start())

    def refresh(self):
        rows = self.library.tracks(self.bgm)
        self.model.replace(rows)
        for key, (box, label) in self.filters.items():
            value = box.currentData()
            box.blockSignals(True)
            box.clear()
            box.addItem(label, userData='')
            counts = Counter(str(r[key]) for r in rows if r.get(key))
            for name, count in sorted(counts.items()):
                box.addItem(f'{name} ({count})', userData=name)
            index = box.findData(value)
            box.setCurrentIndex(max(0, index))
            box.blockSignals(False)
        self.filter()

    def filter(self):
        self.proxy.apply(self.search.text(), **{key: box.currentData() for key, (box, _) in self.filters.items()})
        self.count.setText(f'{self.proxy.rowCount():,} / {self.model.rowCount():,} 首')

    def selected(self):
        return [self.model.rows[self.proxy.mapToSource(index).row()] for index in self.table.selectionModel().selectedRows()]

    def _selected(self, *_):
        rows = self.selected()
        if rows:
            self.details.show_track(rows[0])

    def play(self):
        rows = self.selected()
        if rows:
            queue = [self.model.rows[self.proxy.mapToSource(self.proxy.index(i, 0)).row()] for i in range(self.proxy.rowCount())]
            self.playback.play(rows[0], queue)

    def export(self):
        if self.selected():
            self.export_callback(self.selected())

    def menu(self, point):
        rows = self.selected()
        if not rows:
            return
        menu = RoundMenu(parent=self)
        callbacks = [('播放', self.play), ('下一首播放', lambda: self.playback.enqueue(rows, True)), ('添加到播放队列', lambda: self.playback.enqueue(rows)), ('收藏 / 取消收藏', self.favorite), ('导出音乐', self.export), ('查看详细信息', lambda: self.details.show()), ('打开文件位置', lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(Path(rows[0]['path']).parent))))]
        callbacks.append(('添加到命名歌单',lambda:self.window().add_to_playlist(rows)))
        if self.bgm:
            callbacks.append(('编辑并锁定名称',lambda:self.window().edit_track_name(rows[0])))
        else:
            import json
            paths=json.loads(rows[0].get('wem_paths_json') or '[]')
            if paths:
                callbacks.append(('打开 WEM 原始位置',lambda:QDesktopServices.openUrl(QUrl.fromLocalFile(str(Path(paths[0]).parent)))))
        for label, callback in callbacks:
            action = Action(label, menu)
            action.triggered.connect(callback)
            menu.addAction(action)
        menu.exec(self.table.viewport().mapToGlobal(point))

    def favorite(self):
        for row in self.selected():
            self.library.favorite(row['id'])
        self.refresh()
