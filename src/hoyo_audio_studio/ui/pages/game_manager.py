from pathlib import Path
from PySide6.QtWidgets import QWidget, QVBoxLayout, QHBoxLayout
from qfluentwidgets import TitleLabel, BodyLabel, PrimaryPushButton, PushButton, ComboBox, TextEdit


class GameManagerPage(QWidget):
    def __init__(self, library, import_callback, refresh_callback, parent=None):
        super().__init__(parent)
        self.setObjectName('gameManager')
        self.library, self.refresh_callback = library, refresh_callback
        layout = QVBoxLayout(self)
        layout.setContentsMargins(30, 24, 30, 24)
        layout.addWidget(TitleLabel('游戏与资源项目'))
        layout.addWidget(BodyLabel('Nexus Anima：支持已提取资源导入　·　原神：计划支持'))
        row = QHBoxLayout()
        add = PrimaryPushButton('添加资源项目')
        add.clicked.connect(import_callback)
        row.addWidget(add)
        self.projects = ComboBox()
        row.addWidget(self.projects, 1)
        rename=PushButton('项目名称')
        def rename_project():
            from .workbench_helpers import ask_text,safe_call
            def action():
                value=ask_text(self,'修改项目名称',self.projects.currentText())
                if value and self.projects.currentData() is not None:
                    with self.library.db.connect() as con:
                        con.execute('UPDATE library_projects SET name=? WHERE id=?',(value,self.projects.currentData()))
                    self.refresh_callback()
            safe_call(self,action)
        rename.clicked.connect(rename_project)
        row.addWidget(rename)
        remove = PushButton('移除所选索引')
        remove.clicked.connect(self.remove)
        row.addWidget(remove)
        layout.addLayout(row)
        self.info = TextEdit()
        self.info.setReadOnly(True)
        layout.addWidget(self.info)

    def refresh(self):
        rows = self.library.projects()
        self.projects.clear()
        for r in rows:
            self.projects.addItem(r['name'] or Path(r['root']).name, userData=r['id'])
        self.info.setPlainText('\n\n'.join(f"项目：{r['name'] or Path(r['root']).name}\nNexus Anima / 安装基底版本：{r['version']}\n资源版本：{r['resource_version']}\n资源构建：{r['build_version']}\n目录：{r['root']}\n类型：{r['kind']}\n目录存在：{'是' if Path(r['root']).is_dir() else '否'}\n关联报告：{Path(r['root']) / 'reports'}" for r in rows) or '尚未添加项目。移除索引只操作数据库，保留所有原始音频文件。')

    def remove(self):
        project = self.projects.currentData()
        if project is not None:
            self.library.remove_project(project)
            self.refresh_callback()
