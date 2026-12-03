from PySide6.QtCore import QUrl,Qt
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QWidget, QVBoxLayout, QFileDialog
from qfluentwidgets import TitleLabel, BodyLabel, SettingCard, PushSettingCard, ComboBox, Theme, setTheme, ScrollArea, SwitchButton, Slider, SpinBox, FluentIcon as FIF


class SettingsPage(QWidget):
    def __init__(self, database, paths, parent=None):
        super().__init__(parent)
        self.setObjectName('settings')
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
        layout.setContentsMargins(30, 24, 30, 24)
        layout.addWidget(TitleLabel('设置'))
        card = SettingCard(FIF.PALETTE, '外观主题', '默认深色，支持浅色与跟随系统')
        box = ComboBox()
        box.addItems(['深色', '浅色', '跟随系统'])
        themes = {'深色': Theme.DARK, '浅色': Theme.LIGHT, '跟随系统': Theme.AUTO}
        box.setCurrentText(database.setting('theme', '深色'))
        def change(value):
            setTheme(themes[value])
            database.set_setting('theme', value)
        box.currentTextChanged.connect(change)
        card.hBoxLayout.addWidget(box)
        card.hBoxLayout.addSpacing(16)
        layout.addWidget(card)
        volume_card=SettingCard(FIF.VOLUME,'默认音量','下次启动使用设定音量，当前播放音量仍可在底部调整')
        volume=Slider(Qt.Orientation.Horizontal)
        volume.setFixedWidth(190)
        volume.setRange(0,100)
        volume.setValue(round(database.setting('default_volume',.65)*100))
        def save_volume(value):
            database.set_setting('default_volume',value/100)
            database.set_setting('volume',value/100)
        volume.valueChanged.connect(save_volume)
        volume_card.hBoxLayout.addWidget(volume)
        volume_card.hBoxLayout.addSpacing(16)
        layout.addWidget(volume_card)
        for key,title,description in [('restore_project','启动时恢复上次项目','恢复上次打开的工作页面及项目选择；关闭后仍保留所有索引'),('restore_queue','启动时恢复播放队列','恢复引用，不会自动开始播放')]:
            card=SettingCard(FIF.HISTORY,title,description)
            switch=SwitchButton()
            switch.setChecked(database.setting(key,True))
            switch.checkedChanged.connect(lambda value,k=key:database.set_setting(k,value))
            card.hBoxLayout.addWidget(switch)
            card.hBoxLayout.addSpacing(16)
            layout.addWidget(card)
        limit_card=SettingCard(FIF.FOLDER,'波形缓存容量上限','MB；按最近使用时间清理超额缓存')
        limit=SpinBox()
        limit.setRange(16,8192)
        limit.setValue(database.setting('cache_limit_mb',256))
        def set_limit(value):
            database.set_setting('cache_limit_mb',value)
            from hoyo_audio_studio.application.cache_service import trim_cache
            trim_cache(paths.cache,value*1048576)
            update_cache_stats()
        limit.valueChanged.connect(set_limit)
        limit_card.hBoxLayout.addWidget(limit)
        limit_card.hBoxLayout.addSpacing(16)
        layout.addWidget(limit_card)
        for title, key in [('默认资源目录', 'source_directory'), ('默认导出目录', 'export_directory')]:
            row = PushSettingCard('选择目录', FIF.FOLDER, title, database.setting(key, '尚未设置'))
            def choose(_, row=row, key=key):
                folder = QFileDialog.getExistingDirectory(self, '选择目录', database.setting(key, ''))
                if folder:
                    database.set_setting(key, folder)
                    row.setContent(folder)
            row.clicked.connect(choose)
            layout.addWidget(row)
        for title, directory in [('日志目录', paths.logs), ('数据库目录', paths.root)]:
            row = PushSettingCard('打开', FIF.FOLDER, title, str(directory))
            row.clicked.connect(lambda _, p=directory: QDesktopServices.openUrl(QUrl.fromLocalFile(str(p))))
            layout.addWidget(row)
        cache = PushSettingCard('清理缓存', FIF.DELETE, '真实波形缓存', str(paths.cache))
        def update_cache_stats():
            from hoyo_audio_studio.application.cache_service import cache_stats
            stats=cache_stats(paths.cache)
            cache.setContent(f"{stats['files']} 个缓存 · {stats['bytes']/1048576:.2f} MB · {paths.cache}")
        def clear():
            for path in paths.cache.glob('*.json'):
                path.unlink(missing_ok=True)
            update_cache_stats()
        cache.clicked.connect(clear)
        layout.addWidget(cache)
        update_cache_stats()
        self.update_cache_stats=update_cache_stats
        layout.addWidget(BodyLabel('Hoyo Audio Studio V0.2.0\n本软件为独立开发的非官方工具，与 HoYoverse 无隶属关系。\n用户应遵守适用的版权及服务条款。\nQFluentWidgets 使用 GPLv3；许可证说明见项目 LICENSES 目录。'))
        layout.addStretch()
