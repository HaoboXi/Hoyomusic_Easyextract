import json
from pathlib import Path
from collections import Counter
from PySide6.QtWidgets import QWidget, QVBoxLayout, QHBoxLayout, QSplitter, QFileDialog
from qfluentwidgets import TitleLabel, CaptionLabel, BodyLabel, ComboBox, LineEdit, PushButton, PrimaryPushButton, TextEdit
from hoyo_audio_studio.application.naming_service import BgmNamingService
from hoyo_audio_studio.ui.models.record_table_model import RecordTableModel
from .workbench_helpers import table_for, selected_rows, populate_projects, ask_text, confirmed,safe_call


class NamingPage(QWidget):
    def __init__(self, database, library, runner, refresh_all, notify, parent=None):
        super().__init__(parent)
        self.setObjectName('naming')
        self.db, self.library, self.runner, self.refresh_all, self.notify = database, library, runner, refresh_all, notify
        self.service = BgmNamingService(database)
        self.session = None
        self.all_rows = []
        layout = QVBoxLayout(self)
        layout.setContentsMargins(26, 20, 22, 12)
        layout.addWidget(TitleLabel('智能命名工作台'))
        layout.addWidget(CaptionLabel('配置字符串 → Protobuf 边界 → Wwise FNV-1 → 组/状态条件。内部状态名称不等于官方曲名。'))
        row = QHBoxLayout()
        self.project = ComboBox()
        self.project.setMinimumWidth(180)
        self.project.currentIndexChanged.connect(self.project_changed)
        row.addWidget(self.project)
        self.game_root = LineEdit()
        self.game_root.setPlaceholderText('选择游戏安装目录或 *_Data 目录（只读）')
        row.addWidget(self.game_root, 1)
        choose = PushButton('游戏目录')
        choose.clicked.connect(self.choose_root)
        row.addWidget(choose)
        layout.addLayout(row)
        tools = QHBoxLayout()
        for text, callback in [('扫描配置资源', self.scan), ('导入已有命名证据', self.import_evidence), ('开始智能识别', self.identify)]:
            button = PrimaryPushButton(text) if text == '开始智能识别' else PushButton(text)
            button.clicked.connect(lambda checked=False,cb=callback:safe_call(self,cb))
            tools.addWidget(button)
        self.filter_box = ComboBox()
        self.filter_box.addItems(['全部', '完整匹配', '部分匹配', '未匹配', '哈希冲突', '人工锁定', '存在变化'])
        self.filter_box.currentTextChanged.connect(self.filter)
        tools.addWidget(self.filter_box)
        tools.addStretch()
        layout.addLayout(tools)
        self.config_summary = CaptionLabel('尚未扫描配置')
        self.config_summary.setWordWrap(True)
        layout.addWidget(self.config_summary)
        self.stats = BodyLabel('先导入 BGM 与原始命名证据，再扫描配置或导入经过重新验证的证据。')
        self.stats.setWordWrap(True)
        layout.addWidget(self.stats)
        self.model = RecordTableModel([('apply','应用'),('current_name','当前名称'),('suggested_name','建议名称（可编辑）'),('original_internal_name','内部音乐状态'),('category','类别'),('event_ids','Event ID'),('match_status','匹配状态'),('unknown_conditions','未知条件'),('name_locked','人工锁定')], check_key='apply', edit_key='suggested_name')
        self.table = table_for(self.model)
        self.table.setColumnWidth(1, 230)
        self.table.setColumnWidth(2, 250)
        self.table.selectionModel().selectionChanged.connect(self.show_evidence)
        self.details = TextEdit()
        self.details.setReadOnly(True)
        self.details.setMinimumWidth(230)
        self.details.setMaximumWidth(430)
        split = QSplitter()
        split.addWidget(self.table)
        split.addWidget(self.details)
        split.setSizes([900,300])
        layout.addWidget(split, 1)
        bottom = QHBoxLayout()
        for text, callback in [('应用勾选结果', self.apply_selected), ('应用可信匹配', self.apply_trusted), ('编辑人工名称', self.edit_manual), ('锁定', lambda: self.lock(True)), ('解锁', lambda: self.lock(False)), ('历史', self.history), ('撤销最近操作', self.undo), ('导出报告', self.export_report)]:
            button = PushButton(text)
            button.clicked.connect(lambda checked=False,cb=callback:safe_call(self,cb))
            bottom.addWidget(button)
        layout.addLayout(bottom)

    def refresh(self):
        previous=self.project.currentData()
        populate_projects(self.project, self.library, True)
        if previous!=self.project.currentData():
            self.project_changed()
        if not self.game_root.text():
            project=next((r for r in self.library.projects() if r['id']==self.project.currentData()),{})
            self.game_root.setText(project.get('game_root',''))
        self.update_config_summary()
        self.load_saved_preview()

    def project_changed(self):
        self.session = None
        self.all_rows = []
        self.model.replace([])
        self.stats.setText('请选择 BGM 项目并识别生成预览。')
        project = next((r for r in self.library.projects() if r['id'] == self.project.currentData()), {})
        self.game_root.setText(project.get('game_root', ''))
        self.update_config_summary()
        self.load_saved_preview()

    def load_saved_preview(self):
        if self.isVisible() and self.session is None and self.project.currentData() is not None:
            with self.db.connect() as con:
                row=con.execute('SELECT id FROM naming_sessions WHERE project_id=? AND EXISTS(SELECT 1 FROM name_candidates WHERE session_id=naming_sessions.id) ORDER BY id DESC LIMIT 1',(self.project.currentData(),)).fetchone()
            if row:
                self.set_preview({'session_id':row['id'],'rows':self.service.preview_changes(row['id'])})

    def update_config_summary(self):
        with self.db.connect() as con:
            rows = [dict(r) for r in con.execute("SELECT path,sha256,status,build_version,scanned_at FROM naming_configs WHERE project_id=? AND status!='本次未发现'", (self.project.currentData(),))]
        self.config_summary.setText(f"配置 {len(rows)} 个 · 已验证 {sum(r['status'] != '未知配置' for r in rows)} 个 · 资源构建 {','.join(sorted({r['build_version'] or '未知' for r in rows})) or '未知'} · 最近扫描 {max((r['scanned_at'] or '' for r in rows),default='暂无')}")
        self.config_summary.setToolTip('\n'.join(f"{r['path']}\nSHA256 {r['sha256']}" for r in rows))

    def choose_root(self):
        root = QFileDialog.getExistingDirectory(self, '选择只读游戏目录', self.game_root.text())
        if root:
            self.game_root.setText(root)

    def scan(self):
        pid, root = self.project.currentData(), self.game_root.text()
        if pid is not None and root:
            self.runner(lambda p,c: self.service.scan(pid,root,p,c), lambda _: self.update_config_summary())

    def import_evidence(self):
        directory = QFileDialog.getExistingDirectory(self,'选择含 verified_name_candidates.csv 的证据目录')
        pid = self.project.currentData()
        if directory and pid is not None:
            self.runner(lambda p,c: self.service.import_evidence(pid,directory,p,c), lambda _: self.update_config_summary())

    def identify(self):
        pid = self.project.currentData()
        if pid is not None:
            self.runner(lambda p,c: self.service.generate_name_candidates(pid,p,c), self.set_preview)

    def set_preview(self, result):
        self.session = result['session_id']
        self.all_rows = result['rows']
        for row in self.all_rows:
            row['apply'] = row['match_status'] in ['完整匹配','部分匹配'] and not row['name_locked'] and row['current_name'] != row['suggested_name'] and not row['applied'] and not row.get('stale')
        counts = Counter(r['match_status'] for r in self.all_rows)
        self.stats.setText(f"总 BGM {len(self.all_rows)} · 完整匹配 {counts['完整匹配']} · 部分匹配 {counts['部分匹配']} · 未匹配 {counts['未匹配']} · 哈希冲突 {counts['哈希冲突']} · 人工锁定 {sum(r['name_locked'] for r in self.all_rows)}")
        if any(r.get('stale') for r in self.all_rows):
            self.stats.setText(self.stats.text()+' · 部分预览已过期，请重新识别')
        self.filter()

    def filter(self):
        value = self.filter_box.currentText()
        self.model.replace([r for r in self.all_rows if value == '全部' or r['match_status'] == value or value == '人工锁定' and r['name_locked'] or value == '存在变化' and r['current_name'] != r['suggested_name']])

    def show_evidence(self, *_):
        rows = selected_rows(self.table,self.model)
        if rows:
            row=rows[0]
            refs=row['evidence']
            relevant=next((r for r in refs if r['name'].startswith('State_') and r['name'].endswith('_BGM')),refs[0] if refs else {})
            text=f"命名证据 · {row['match_status']}\n内部状态：{row['original_internal_name']}\nEvent ID：{row['event_ids']}\n规则：{row['naming_rule_version']}\n\n"
            text+='配置与 Protobuf 字段\n'+json.dumps(relevant,ensure_ascii=False,indent=2)+'\n\n完整 Group/State 条件\n'+json.dumps(row['state_conditions'],ensure_ascii=False,indent=2)+'\n\n全部证据\n'+json.dumps(row,ensure_ascii=False,indent=2)
            self.details.setPlainText(text)

    def apply_selected(self):
        self.apply([r for r in self.model.rows if r.get('apply')])

    def apply_trusted(self):
        self.apply([r for r in self.all_rows if r['match_status'] in ['完整匹配','部分匹配'] and not r['name_locked'] and not r['applied'] and not r.get('stale')])

    def apply(self, rows):
        if not rows or self.session is None:
            return
        if not confirmed(self,'确认应用预览',f'将应用 {len(rows)} 条建议，只修改数据库显示名称。人工名称受保护，WAV 文件名不变。'):
            return
        for row in rows:
            self.service.edit_candidate(row['candidate_id'],row['suggested_name'])
        change_set = {'session_id':self.session,'candidate_ids':[r['candidate_id'] for r in rows]}
        def done(result):
            self.notify(f"应用 {result['applied']} 条；保护或不可信结果 {result['protected_or_untrusted']} 条")
            self.refresh_all()
            self.set_preview({'session_id':self.session,'rows':self.service.preview_changes(self.session)})
        self.runner(lambda p,c:self.service.apply_changes(change_set,p,c),done)

    def edit_manual(self):
        rows = selected_rows(self.table,self.model)
        if rows:
            value = ask_text(self,'编辑并锁定人工名称',rows[0]['current_name'])
            if value:
                self.service.edit_name(rows[0]['audio_id'],value)
                self.refresh_all()
                self.identify()

    def lock(self, value):
        rows = selected_rows(self.table,self.model)
        if not value and rows and not confirmed(self,'解锁名称','将释放人工名称优先级，允许后续确认应用自动建议；原人工名称保留在历史中。'):
            return
        for row in rows:
            self.service.edit_name(row['audio_id'],locked=value)
        self.refresh_all()
        self.identify()

    def history(self):
        self.details.setPlainText(json.dumps(self.service.history(self.project.currentData()),ensure_ascii=False,indent=2))

    def undo(self):
        history = [r for r in self.service.history(self.project.currentData()) if not r['undone']]
        if history and confirmed(self,'撤销最近命名操作','将恢复该次操作前的名称与锁定信息；不会修改音频。'):
            self.service.undo_changes(history[0]['session_id'])
            self.refresh_all()
            self.identify()

    def export_report(self):
        path,_ = QFileDialog.getSaveFileName(self,'导出命名报告','naming-report.json','JSON (*.json)')
        if path:
            Path(path).write_text(json.dumps({'session_id':self.session,'rows':self.all_rows},ensure_ascii=False,indent=2),encoding='utf-8')
