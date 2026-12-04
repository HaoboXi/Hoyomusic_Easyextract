from pathlib import Path
from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QWidget, QVBoxLayout, QHBoxLayout, QFileDialog, QApplication
from qfluentwidgets import FluentWindow, FluentIcon as FIF, NavigationItemPosition, InfoBar, ProgressBar, CaptionLabel, PushButton, MessageBox, ComboBox, SystemThemeListener

from hoyo_audio_studio.application.job_manager import JobManager
from hoyo_audio_studio.application.import_service import ImportService
from hoyo_audio_studio.application.export_service import ExportService
from hoyo_audio_studio.application.library_service import LibraryService
from hoyo_audio_studio.application.playback_service import PlaybackService
from hoyo_audio_studio.ui.components.audio_player import AudioPlayer
from hoyo_audio_studio.ui.pages.dashboard import DashboardPage
from hoyo_audio_studio.ui.pages.library import LibraryPage
from hoyo_audio_studio.ui.pages.game_manager import GameManagerPage
from hoyo_audio_studio.ui.pages.reports import ReportsPage
from hoyo_audio_studio.ui.pages.settings import SettingsPage
from hoyo_audio_studio.ui.pages.naming import NamingPage
from hoyo_audio_studio.ui.pages.playlists import PlaylistsPage
from hoyo_audio_studio.ui.pages.resource_manager import ResourceManagerPage
from hoyo_audio_studio.ui.pages.workbench_helpers import ask_text,safe_call
from hoyo_audio_studio.ui.pages.extraction_page import ExtractionPage


class MainWindow(FluentWindow):
    def __init__(self, database, paths):
        super().__init__()
        self.db, self.paths = database, paths
        self.setWindowTitle('Hoyo Audio Studio · Hoyo 音乐专属提取器 V0.3.0')
        self.setMicaEffectEnabled(False)
        self.resize(1440, 940)
        self.setMinimumSize(1080, 740)
        self.jobs = JobManager()
        self.library = LibraryService(database)
        self.playback = PlaybackService(database, self)
        self.importer = ImportService(database)
        self.exporter = ExportService()
        self.active_job = None
        self.closing = False
        self.theme_listener = SystemThemeListener(self)
        self.theme_listener.start()
        # Keep Fluent navigation/stack intact; place shared player below the stack.
        self.widgetLayout.removeWidget(self.stackedWidget)
        content = QWidget()
        column = QVBoxLayout(content)
        column.setContentsMargins(0, 0, 12, 12)
        column.setSpacing(8)
        column.addWidget(self.stackedWidget, 1)
        task_row = QHBoxLayout()
        self.task_text = CaptionLabel('就绪')
        self.task_text.setMaximumWidth(560)
        task_row.addWidget(self.task_text, 1)
        self.progress = ProgressBar()
        self.progress.setFixedWidth(180)
        task_row.addWidget(self.progress)
        self.cancel_button = PushButton('取消任务')
        self.cancel_button.clicked.connect(self.cancel_job)
        self.cancel_button.setEnabled(False)
        task_row.addWidget(self.cancel_button)
        column.addLayout(task_row)
        self.audio_bar = AudioPlayer(self.playback, self.jobs, paths)
        column.addWidget(self.audio_bar)
        self.widgetLayout.addWidget(content, 1)
        self.pages = {}
        self.dashboard = DashboardPage(self.library, self.choose_import, self.navigate)
        self.game_manager = GameManagerPage(self.library, self.choose_import, self.refresh)
        self.bgm = LibraryPage(self.library, self.playback, self.choose_export, True)
        self.audio = LibraryPage(self.library, self.playback, self.choose_export)
        self.reports = ReportsPage(self.library)
        self.settings = SettingsPage(database, paths)
        runner=lambda function,callback=None:self.run_job(function,result_callback=callback)
        self.naming=NamingPage(database,self.library,runner,self.refresh,self.notify)
        self.playlists=PlaylistsPage(database,self.library,self.playback,self.choose_export)
        self.resources=ResourceManagerPage(database,self.library,runner,self.refresh)
        self.extraction=ExtractionPage(database,runner,self.refresh)
        for page, icon, label in [(self.dashboard, FIF.HOME, '首页'), (self.game_manager, FIF.GAME, '游戏管理'), (self.extraction, FIF.DOWNLOAD, '资源提取'), (self.audio, FIF.MUSIC, '完整音频库'), (self.bgm, FIF.ALBUM, 'BGM 音乐库'), (self.naming,FIF.EDIT,'智能命名'),(self.playlists,FIF.ALBUM,'我的歌单'),(self.resources,FIF.FOLDER,'资源管理'), (self.placeholder('events', 'Wwise 事件分析', '计划在 V0.5 完善。现有事件映射已作为原始证据导入。'), FIF.SEARCH, '事件分析'), (self.reports, FIF.DOCUMENT, '报告')]:
            self.pages[page.objectName()] = page
            self.addSubInterface(page, icon, label)
        self.pages['settings'] = self.settings
        self.addSubInterface(self.settings, FIF.SETTING, '设置', NavigationItemPosition.BOTTOM)
        self.navigationInterface.setExpandWidth(190)
        self.navigationInterface.setAcrylicEnabled(False)
        self.playback.error.connect(lambda error: self.notify(error, True))
        self.stackedWidget.currentChanged.connect(self._page_changed)
        self.refresh()
        if database.setting('restore_project',True):
            for combo,key in [(self.naming.project,'naming_project'),(self.resources.project,'resource_project'),(self.playlists.combo,'playlist')]:
                index=combo.findData(database.setting(key))
                if index>=0:
                    combo.setCurrentIndex(index)
            self.navigate(database.setting('last_page','dashboard') if database.setting('last_page','dashboard') in self.pages else 'dashboard')

    def placeholder(self, name, title, description):
        from qfluentwidgets import TitleLabel, BodyLabel
        page = QWidget()
        page.setObjectName(name)
        layout = QVBoxLayout(page)
        layout.setContentsMargins(32, 26, 32, 26)
        layout.addWidget(TitleLabel(title))
        layout.addWidget(BodyLabel(description))
        layout.addStretch()
        return page

    def navigate(self, name):
        self.switchTo(self.pages[name])
        if name=='naming':
            QTimer.singleShot(0,self.naming.load_saved_preview)

    def _page_changed(self,*_):
        self.dashboard.refresh()
        if self.stackedWidget.currentWidget().objectName()=='naming':
            QTimer.singleShot(0,self.naming.load_saved_preview)

    def refresh(self):
        for page in (self.dashboard, self.game_manager, self.bgm, self.audio, self.reports,self.naming,self.playlists,self.resources,self.extraction):
            page.refresh()

    def add_to_playlist(self,tracks):
        def action():
            playlists=self.playlists.service.list()
            if not playlists:
                self.playlists.create()
                playlists=self.playlists.service.list()
            if not playlists:
                return
            dialog=MessageBox('添加到歌单',f'添加选中的 {len(tracks)} 首音乐引用',self)
            combo=ComboBox(dialog)
            for row in playlists:
                combo.addItem(row['name'],userData=row['id'])
            dialog.textLayout.addWidget(combo)
            if dialog.exec():
                self.playlists.service.add(combo.currentData(),[r['id'] for r in tracks])
                self.playlists.refresh()
        safe_call(self,action)

    def edit_track_name(self,track):
        def action():
            value=ask_text(self,'编辑并锁定人工名称',track['name'])
            if value:
                self.naming.service.edit_name(track['id'],value)
                self.refresh()
                if self.naming.session is not None:
                    self.naming.set_preview({'session_id':self.naming.session,'rows':self.naming.service.preview_changes(self.naming.session)})
        safe_call(self,action)

    def notify(self, message, error=False):
        (InfoBar.error if error else InfoBar.success)('Hoyo Audio Studio', message, parent=self, duration=6500)

    def choose_import(self):
        root = QFileDialog.getExistingDirectory(self, '选择已提取工程或 BGM 文件夹', self.db.setting('source_directory', ''))
        if root:
            self.start_import(root)

    def start_import(self, root):
        self.run_job(lambda progress, cancel: self.importer.run(root, progress, cancel), self.refresh)

    def choose_export(self, tracks):
        destination = QFileDialog.getExistingDirectory(self, '选择导出目录', self.db.setting('export_directory', ''))
        if not destination:
            return
        dialog = MessageBox('导出音乐', f'导出 {len(tracks)} 个文件，复制后进行 SHA256 校验。', self)
        mode = ComboBox(dialog)
        mode.addItems(['类别 ___ 名称','仅音乐名称','类别目录 / 音乐名称','名称 + Event ID','原始文件名'])
        mode.setCurrentIndex(4)
        dialog.textLayout.addWidget(mode)
        dialog.yesButton.setText('开始导出')
        dialog.cancelButton.setText('取消')
        if not dialog.exec():
            return
        template=mode.currentIndex()
        self.run_job(lambda progress, cancel: self.exporter.run(tracks, destination, template==2, progress, cancel, template=template))

    def run_job(self, function, on_done=None,result_callback=None):
        if self.active_job:
            self.notify('已有导入或导出任务在执行，请等待完成或取消。', True)
            return
        job = self.jobs.create(function)
        self.active_job = job
        self.cancel_button.setEnabled(True)
        job.signals.progress.connect(self._progress)
        def finish(result):
            self._job_end()
            if on_done:
                on_done()
            if result_callback:
                safe_call(self,lambda:result_callback(result))
            self.notify('任务完成')
        job.signals.finished.connect(finish)
        job.signals.failed.connect(self._job_error)
        self.jobs.start(job)

    def _progress(self, done, total, message):
        self.progress.setRange(0, max(1, total))
        self.progress.setValue(done)
        self.task_text.setText(message)
        self.task_text.setToolTip(message)

    def _job_end(self):
        self.active_job = None
        self.cancel_button.setEnabled(False)
        self.task_text.setText('就绪')

    def _job_error(self, error):
        self._job_end()
        self.notify(error, True)

    def cancel_job(self):
        if self.active_job:
            self.active_job.cancel.set()
            self.task_text.setText('正在取消并清理任务…')

    def closeEvent(self, event):
        self.closing = True
        if not self.jobs.shutdown():
            event.ignore()
            QTimer.singleShot(100, self.close)
            return
        self.playback.save()
        self.db.set_setting('last_page',self.stackedWidget.currentWidget().objectName())
        for combo,key in [(self.naming.project,'naming_project'),(self.resources.project,'resource_project'),(self.playlists.combo,'playlist')]:
            self.db.set_setting(key,combo.currentData())
        self.theme_listener.terminate()
        self.theme_listener.wait(1000)
        super().closeEvent(event)
