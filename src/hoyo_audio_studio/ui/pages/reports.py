from pathlib import Path
from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QWidget, QVBoxLayout
from qfluentwidgets import TitleLabel, BodyLabel, TextEdit, PushButton,ComboBox


class ReportsPage(QWidget):
    def __init__(self, library, parent=None):
        super().__init__(parent)
        self.setObjectName('reports')
        self.library = library
        layout = QVBoxLayout(self)
        layout.setContentsMargins(30, 24, 30, 24)
        layout.addWidget(TitleLabel('资源报告'))
        layout.addWidget(BodyLabel('保留原始报告与命名证据，导入不会执行提取或重命名脚本。'))
        self.files=ComboBox()
        self.files.currentIndexChanged.connect(self.read_report)
        layout.addWidget(self.files)
        self.text = TextEdit()
        self.text.setReadOnly(True)
        layout.addWidget(self.text)
        button = PushButton('打开所选项目的报告目录')
        button.clicked.connect(self.open_report)
        layout.addWidget(button)

    def refresh(self):
        import json
        current=self.files.currentData()
        self.files.blockSignals(True)
        self.files.clear()
        self.files.addItem('数据库资源统计',userData='')
        from hoyo_audio_studio.adapters.games.nexus_anima.adapter import NexusAnimaAdapter
        paths=set()
        for project in self.library.projects():
            root=Path(project['root'])
            for folder in [root/'reports',NexusAnimaAdapter().evidence_directory(root)]:
                if folder.is_dir():
                    paths.update(str(p) for p in folder.rglob('*.md') if p.is_file())
        for path in sorted(paths):
            self.files.addItem(Path(path).name,userData=path)
        self.files.setCurrentIndex(max(0,self.files.findData(current)))
        self.files.blockSignals(False)
        self.text.setPlainText(json.dumps(self.library.stats(), ensure_ascii=False, indent=2) + '\n\n' + '\n'.join(str(Path(p['root']) / 'reports') for p in self.library.projects()))
        self.read_report()

    def read_report(self):
        path=self.files.currentData()
        if path:
            try:
                with Path(path).open(encoding='utf-8-sig') as stream:
                    text=stream.read(1024*1024)
                self.text.setPlainText(path+'\n\n'+text)
            except OSError as exc:
                self.text.setPlainText(str(exc))

    def open_report(self):
        projects = self.library.projects()
        if projects:
            root = Path(projects[0]['root'])
            path = root / 'reports' if (root / 'reports').exists() else root
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))
