import json
from pathlib import Path
from PySide6.QtWidgets import QWidget,QVBoxLayout,QHBoxLayout,QFileDialog,QStackedWidget
from qfluentwidgets import TitleLabel,CaptionLabel,ComboBox,PushButton,PrimaryPushButton,TextEdit,Pivot
from hoyo_audio_studio.application.resource_service import ResourceService
from hoyo_audio_studio.application.version_service import VersionService
from hoyo_audio_studio.ui.models.record_table_model import RecordTableModel
from .workbench_helpers import table_for,populate_projects,confirmed,safe_call,ask_text


class ResourceManagerPage(QWidget):
    def __init__(self,database,library,runner,refresh_all,parent=None):
        super().__init__(parent)
        self.setObjectName('resources')
        self.db,self.library,self.runner,self.refresh_all=database,library,runner,refresh_all
        self.integrity=ResourceService(database)
        self.versions=VersionService(database)
        self.last_report={}
        self.integrity_report={}
        self.version_report={}
        self.relocation=None
        layout=QVBoxLayout(self)
        layout.setContentsMargins(28,22,24,16)
        layout.addWidget(TitleLabel('资源管理'))
        row=QHBoxLayout()
        self.project=ComboBox()
        self.project.setMinimumWidth(240)
        self.project.currentIndexChanged.connect(self.project_changed)
        row.addWidget(self.project)
        self.pivot=Pivot()
        row.addWidget(self.pivot,1)
        layout.addLayout(row)
        self.stack=QStackedWidget()
        for key,title in [('integrity','资源校验与重关联'),('versions','版本与快照')]:
            self.pivot.addItem(routeKey=key,text=title,onClick=lambda k=key:self.set_tab(k))
        self.pivot.setCurrentItem('integrity')
        integrity=QWidget()
        il=QVBoxLayout(integrity)
        il.setContentsMargins(0,8,0,0)
        il.addWidget(CaptionLabel('下表保留上次校验状态；快速检查不会标记为完整性通过，完整校验需主动触发。'))
        buttons=QHBoxLayout()
        for text,callback in [('快速校验',lambda:self.check(False)),('完整 SHA256 校验',lambda:self.check(True)),('检查失效引用',self.availability),('预览目录搬迁',self.preview_move),('确认重新关联',self.apply_move),('导出报告',self.export_report)]:
            button=PushButton(text)
            button.clicked.connect(lambda checked=False,cb=callback:safe_call(self,cb))
            buttons.addWidget(button)
            if text=='确认重新关联':
                self.apply_move_button=button
                button.setEnabled(False)
        il.addLayout(buttons)
        self.summary=CaptionLabel('尚未校验。先选择项目。')
        il.addWidget(self.summary)
        self.model=RecordTableModel([('kind','类型'),('path','资源位置 / 关联预览'),('status','状态'),('level','校验等级'),('quick_ok','快速结构通过')])
        self.table=table_for(self.model)
        self.table.setColumnWidth(1,650)
        il.addWidget(self.table,1)
        self.stack.addWidget(integrity)
        versions=QWidget()
        vl=QVBoxLayout(versions)
        vl.setContentsMargins(0,8,0,0)
        vl.addWidget(CaptionLabel('游戏安装基底版本、资源版本、构建目录分别记录。当前快照未出现某个资源，不表示游戏已删除。'))
        buttons=QHBoxLayout()
        for text,callback in [('识别游戏版本',self.detect),('建立资源快照',self.capture),('比较快照',self.compare),('导出版本报告',self.export_report)]:
            button=PushButton(text)
            button.clicked.connect(lambda checked=False,cb=callback:safe_call(self,cb))
            buttons.addWidget(button)
        vl.addLayout(buttons)
        selectors=QHBoxLayout()
        self.old,self.new=ComboBox(),ComboBox()
        selectors.addWidget(self.old,1)
        selectors.addWidget(self.new,1)
        vl.addLayout(selectors)
        self.version_text=TextEdit()
        self.version_text.setReadOnly(True)
        vl.addWidget(self.version_text,1)
        self.stack.addWidget(versions)
        layout.addWidget(self.stack,1)

    def set_tab(self,key):
        self.stack.setCurrentIndex(0 if key=='integrity' else 1)
        self.pivot.setCurrentItem(key)

    def refresh(self):
        previous=self.project.currentData()
        populate_projects(self.project,self.library)
        if previous!=self.project.currentData():
            self.project_changed()
        if not self.model.rows and self.project.currentData() is not None:
            self.model.replace([dict(r,level=r['checked_level']) for r in self.integrity.locations(self.project.currentData())])
        self.load_snapshots()

    def project_changed(self):
        pid=self.project.currentData()
        self.model.replace([dict(r,level=r['checked_level']) for r in self.integrity.locations(pid)] if pid is not None else [])
        self.relocation=None
        self.integrity_report={}
        self.apply_move_button.setEnabled(False)
        self.load_snapshots()

    def check(self,full):
        pid=self.project.currentData()
        if pid is not None:
            self.runner(lambda p,c:self.integrity.check(pid,full,p,c),self.show_report)

    def show_report(self,result):
        self.last_report=result
        self.integrity_report=result
        self.model.replace([dict(r,path=r.get('path') or f"{r.get('old_path','')} → {r.get('new_path','未找到')}") for r in result.get('results',[])])
        self.summary.setText(' · '.join(f'{key}：{value}' for key,value in result.get('summary',{}).items()))
        self.refresh_all()

    def availability(self):
        self.runner(lambda p,c:self.library.scan_availability(p,c),lambda r:self.show_report(dict(r,summary=r)))

    def preview_move(self):
        pid=self.project.currentData()
        root=QFileDialog.getExistingDirectory(self,'选择该项目搬迁后的资源根目录')
        if pid is not None and root:
            def done(result):
                self.relocation=result
                self.apply_move_button.setEnabled(any(r['status']=='确认同一内容' for r in result['results']))
                self.show_report(result)
            self.runner(lambda p,c:self.integrity.preview_relocation(pid,root,p,c),done)

    def apply_move(self):
        if self.relocation and confirmed(self,'确认资源重新关联',json.dumps(self.relocation['summary'],ensure_ascii=False)+'\n只关联经过 SHA256 身份验证的文件，未找到的保留索引并标记失效。'):
            preview=self.relocation
            self.runner(lambda p,c:self.integrity.apply_relocation(preview,p,c),lambda r:(self.show_report(dict(r,summary=r)),setattr(self,'relocation',None),self.apply_move_button.setEnabled(False)))

    def detect(self):
        pid=self.project.currentData()
        root=QFileDialog.getExistingDirectory(self,'选择游戏安装目录，读取版本证据')
        if pid is not None and root:
            def done(result):
                self.version_text.setPlainText(json.dumps(result,ensure_ascii=False,indent=2))
                self.refresh_all()
            self.runner(lambda p,c:self.versions.save_detection(pid,root,c),done)

    def capture(self):
        pid=self.project.currentData()
        label=ask_text(self,'资源快照备注','手动资源快照')
        if pid is not None and label:
            self.runner(lambda p,c:self.versions.capture(pid,label),lambda r:self.load_snapshots())

    def load_snapshots(self):
        pid=self.project.currentData()
        rows=self.versions.list(pid) if pid is not None else []
        for combo in [self.old,self.new]:
            previous=combo.currentData()
            combo.clear()
            for r in rows:
                combo.addItem(f"#{r['id']} · {r['created_at']} · {r['label']} · {r['item_count']} 项",userData=r['id'])
            combo.setCurrentIndex(max(0,combo.findData(previous)))
        if len(rows)>1 and self.old.currentData()==self.new.currentData():
            self.old.setCurrentIndex(1)
        project=next((r for r in self.library.projects() if r['id']==pid),{})
        self.version_report={'项目':project,'快照':rows}
        lines=[f"项目：{project.get('name') or '尚未选择'}",f"游戏：Nexus Anima",f"安装基底版本：{project.get('version','未知')}",f"资源版本：{project.get('resource_version','未知')}",f"本地构建：{project.get('build_version','未知')}",f"资源目录：{project.get('root','')}",'','版本识别证据']
        evidence=json.loads(project.get('version_evidence') or '{}')
        for source in evidence.get('sources',[]):
            lines.extend([source.get('meaning',''),source.get('path',''),f"字段：{source.get('field','')}",''])
        lines.append('Manifest SHA256')
        for path,sha in evidence.get('manifest_hashes',{}).items():
            lines.extend([path,sha,''])
        lines.extend(['','资源快照'])
        for snapshot in rows:
            lines.append(f"#{snapshot['id']} · {snapshot['created_at']} UTC · {snapshot['label']} · {snapshot['item_count']} 项 · 安装版本 {snapshot['game_version']} / 构建 {snapshot['build_version']}")
        self.version_text.setPlainText('\n'.join(lines))

    def compare(self):
        old,new=self.old.currentData(),self.new.currentData()
        if old is not None and new is not None:
            def done(result):
                self.last_report=result
                self.version_report=result
                lines=[result.get('说明',''),'']
                for key,items in result.items():
                    if not isinstance(items,list):continue
                    lines.append(f'{key}：{len(items)} 项')
                    for item in items[:100]:
                        before,after=item.get('before'),item.get('after')
                        if isinstance(before,dict) and isinstance(after,dict):
                            lines.append(f"  {before.get('name') or before.get('media_id') or before.get('event_ids','')} → {after.get('name') or after.get('media_id') or after.get('event_ids','')}")
                        else:
                            lines.append(f"  {item.get('name') or item.get('media_id') or item.get('event_ids','')} · {item.get('sha256') or item.get('identity','')}")
                    if len(items)>100:lines.append('  更多条目请导出完整报告查看。')
                    lines.append('')
                self.version_text.setPlainText('\n'.join(lines))
            self.runner(lambda p,c:self.versions.compare(old,new),done)

    def export_report(self):
        path,_=QFileDialog.getSaveFileName(self,'导出资源报告','resource-report.json','JSON (*.json)')
        if path:
            report=self.integrity_report if self.stack.currentIndex()==0 else self.version_report
            Path(path).write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
