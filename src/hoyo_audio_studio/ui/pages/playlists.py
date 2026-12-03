from PySide6.QtWidgets import QWidget, QVBoxLayout, QHBoxLayout
from qfluentwidgets import TitleLabel, CaptionLabel, ComboBox, PushButton, PrimaryPushButton, MessageBox, SearchLineEdit
from hoyo_audio_studio.application.playlist_service import PlaylistService
from hoyo_audio_studio.ui.models.record_table_model import RecordTableModel
from .workbench_helpers import ask_text, confirmed, table_for, selected_rows, safe_call


class PlaylistsPage(QWidget):
    def __init__(self,database,library,playback,export_callback,parent=None):
        super().__init__(parent)
        self.setObjectName('playlists')
        self.service, self.library, self.playback = PlaylistService(database),library,playback
        self.export_callback = export_callback
        layout=QVBoxLayout(self)
        layout.setContentsMargins(28,22,24,16)
        layout.addWidget(TitleLabel('我的歌单'))
        layout.addWidget(CaptionLabel('歌单只保存音乐引用；删除歌单或条目不会删除音频。名称修改后自动同步。'))
        row=QHBoxLayout()
        self.combo=ComboBox()
        self.combo.setMinimumWidth(210)
        self.combo.currentIndexChanged.connect(self.load)
        row.addWidget(self.combo)
        for text,callback in [('创建歌单',self.create),('改名',self.rename),('删除歌单',self.delete),('添加音乐',self.add)]:
            button=PushButton(text)
            button.clicked.connect(lambda checked=False,cb=callback:safe_call(self,cb))
            row.addWidget(button)
        row.addStretch()
        layout.addLayout(row)
        self.model=RecordTableModel([('name','音乐名称'),('category','类别'),('duration','时长'),('path','文件位置')])
        self.table=table_for(self.model)
        self.table.setColumnWidth(0,360)
        self.table.setColumnWidth(3,480)
        self.table.doubleClicked.connect(lambda *_:self.play())
        layout.addWidget(self.table,1)
        bottom=QHBoxLayout()
        for text,callback in [('播放整个歌单',self.play),('随机播放',self.shuffle),('移除选中',self.remove),('上移',lambda:self.move(-1)),('下移',lambda:self.move(1)),('收藏 / 取消',self.favorite),('导出歌单',lambda:self.export_callback(self.model.rows))]:
            button=PrimaryPushButton(text) if text=='播放整个歌单' else PushButton(text)
            button.clicked.connect(lambda checked=False,cb=callback:safe_call(self,cb))
            bottom.addWidget(button)
        layout.addLayout(bottom)

    def refresh(self):
        current=self.combo.currentData()
        self.combo.blockSignals(True)
        self.combo.clear()
        self.combo.addItem('收藏音乐',userData=-1)
        self.combo.addItem('最近播放',userData=-2)
        for row in self.service.list():
            self.combo.addItem(f"{row['name']} ({row['count']})",userData=row['id'])
        self.combo.setCurrentIndex(max(0,self.combo.findData(current)))
        self.combo.blockSignals(False)
        self.load()

    def load(self):
        pid=self.combo.currentData()
        self.model.replace(self.service.items(pid,special='favorites' if pid==-1 else 'recent' if pid==-2 else None))

    def create(self):
        name=ask_text(self,'创建歌单')
        if name:
            pid=self.service.create(name)
            self.refresh()
            self.combo.setCurrentIndex(self.combo.findData(pid))

    def rename(self):
        pid=self.combo.currentData()
        if pid and pid>0:
            name=ask_text(self,'修改歌单名称',self.combo.currentText().rsplit(' (',1)[0])
            if name:
                self.service.rename(pid,name)
                self.refresh()

    def delete(self):
        pid=self.combo.currentData()
        if pid and pid>0 and confirmed(self,'删除歌单','仅删除歌单引用，所有音乐原文件保持不变。'):
            self.service.delete(pid)
            self.refresh()

    def add(self):
        pid=self.combo.currentData()
        if not pid or pid<0:
            raise ValueError('请先选择或创建一个命名歌单')
        from hoyo_audio_studio.ui.models.audio_table_model import AudioTableModel,AudioFilterModel
        dialog=MessageBox('选择添加音乐','支持搜索与多选，也可以在音乐库右键批量添加。',self.window())
        search=SearchLineEdit(dialog)
        search.setPlaceholderText('搜索 BGM 名称')
        model=AudioTableModel(True,dialog)
        model.replace(self.library.tracks(True))
        proxy=AudioFilterModel(dialog)
        proxy.setSourceModel(model)
        table=table_for(proxy)
        table.setMinimumSize(680,290)
        table.setColumnWidth(0,330)
        search.textChanged.connect(lambda value:proxy.apply(value))
        dialog.textLayout.addWidget(search)
        dialog.textLayout.addWidget(table)
        if dialog.exec():
            ids=[model.rows[proxy.mapToSource(i).row()]['id'] for i in table.selectionModel().selectedRows()]
            self.service.add(pid,ids)
            self.refresh()

    def play(self):
        if self.model.rows:
            selection=selected_rows(self.table,self.model)
            self.playback.play(selection[0] if selection else self.model.rows[0],self.model.rows)

    def shuffle(self):
        self.playback.mode='随机播放'
        self.play()

    def remove(self):
        pid=self.combo.currentData()
        if pid and pid>0:
            self.service.remove(pid,[r['id'] for r in selected_rows(self.table,self.model)])
            self.refresh()

    def move(self,direction):
        pid=self.combo.currentData()
        rows=self.table.selectionModel().selectedRows()
        if pid and pid>0 and rows:
            i=rows[0].row()
            j=i+direction
            if 0<=j<len(self.model.rows):
                ids=[r['id'] for r in self.model.rows]
                ids[i],ids[j]=ids[j],ids[i]
                self.service.reorder(pid,ids)
                self.load()
                self.table.selectRow(j)

    def favorite(self):
        for row in selected_rows(self.table,self.model):
            self.library.favorite(row['id'])
        self.refresh()
