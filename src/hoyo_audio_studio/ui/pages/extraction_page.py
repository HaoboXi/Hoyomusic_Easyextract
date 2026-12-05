import json
from pathlib import Path
from PySide6.QtCore import QObject,Signal,QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QWidget,QVBoxLayout,QHBoxLayout,QFileDialog,QSplitter
from qfluentwidgets import TitleLabel,CaptionLabel,LineEdit,PushButton,PrimaryPushButton,ComboBox,SpinBox,TextEdit,ProgressBar,MessageBox
from hoyo_audio_studio.extraction.engine import ExtractionEngine
from hoyo_audio_studio.extraction.events import STAGES
from hoyo_audio_studio.ui.models.record_table_model import RecordTableModel
from .workbench_helpers import table_for,selected_rows,safe_call,confirmed


class ExtractionSignals(QObject):
    event=Signal(object)


class ExtractionPage(QWidget):
    def __init__(self,database,runner,refresh_all,parent=None):
        super().__init__(parent)
        self.setObjectName('extraction');self.db,self.runner,self.refresh_all=database,runner,refresh_all
        self.engine=ExtractionEngine(database);self.engine.recover_interrupted()
        self.scan_result=None;self.plan=None;self.active_job_id=None
        self.signals=ExtractionSignals(self);self.signals.event.connect(self.on_event)
        layout=QVBoxLayout(self);layout.setContentsMargins(26,20,22,12)
        layout.addWidget(TitleLabel('音频提取工作台'))
        layout.addWidget(CaptionLabel('源目录只读。先扫描与审阅计划，再确认执行。取消后可恢复；命名结果只生成预览。'))
        for label,key in [('游戏目录','game'),('输出父目录','output')]:
            row=QHBoxLayout();row.addWidget(CaptionLabel(label));edit=LineEdit();setattr(self,key,edit)
            edit.setText(database.setting('extraction_'+key,''));row.addWidget(edit,1)
            button=PushButton('选择')
            button.clicked.connect(lambda checked=False,e=edit:self.choose_directory(e))
            row.addWidget(button);layout.addLayout(row)
        settings=QHBoxLayout()
        self.scope=ComboBox();self.scope.addItems(['全部可用 PCK','仅勾选的 PCK'])
        settings.addWidget(self.scope)
        settings.addWidget(CaptionLabel('磁盘保护 / GiB'))
        self.reserve=SpinBox();self.reserve.setRange(1,100);self.reserve.setValue(2);settings.addWidget(self.reserve)
        for text,callback in [('工具配置',self.configure_tools),('检测工具',self.probe_tools),('扫描资源',self.scan),('预览提取计划',self.preview_plan),('确认执行计划',self.execute),('取消计划',self.cancel_plan)]:
            button=PrimaryPushButton(text) if text=='确认执行计划' else PushButton(text)
            button.clicked.connect(lambda checked=False,cb=callback:safe_call(self,cb));settings.addWidget(button)
            if text=='确认执行计划':self.execute_button=button;button.setEnabled(False)
        layout.addLayout(settings)
        self.summary=CaptionLabel('尚未扫描。wwiser 未附带再分发许可证，独立版请显式配置 wwiser.py/.pyz 或 CLI，使用内置 Python 运行。')
        self.summary.setWordWrap(True);layout.addWidget(self.summary)
        self.packages_model=RecordTableModel([('selected','选择'),('name','PCK'),('package_size','字节'),('bank_count','Bank'),('language','语言'),('availability_status','状态')],check_key='selected')
        self.packages_model.dataChanged.connect(self.invalidate)
        self.packages=table_for(self.packages_model);self.packages.setColumnWidth(1,310)
        self.details=TextEdit();self.details.setReadOnly(True)
        split=QSplitter();split.addWidget(self.packages);split.addWidget(self.details);split.setSizes([700,480]);layout.addWidget(split,2)
        self.progress=ProgressBar();self.progress.setRange(0,1);self.progress.setValue(0);layout.addWidget(self.progress)
        self.stage_label=CaptionLabel('等待执行');layout.addWidget(self.stage_label)
        self.log=TextEdit();self.log.setReadOnly(True);self.log.document().setMaximumBlockCount(1000);layout.addWidget(self.log,1)
        history_row=QHBoxLayout()
        self.history=ComboBox();self.history.setMinimumWidth(220);self.history.currentIndexChanged.connect(self.show_history);history_row.addWidget(self.history,1)
        for text,callback in [('全局任务状态',self.show_global_status),('取消当前任务',self.cancel),('恢复所选任务',self.resume),('刷新历史',self.refresh),('打开输出',self.open_output),('查看完整报告',self.open_report)]:
            button=PushButton(text);button.clicked.connect(lambda checked=False,cb=callback:safe_call(self,cb));history_row.addWidget(button)
        layout.addLayout(history_row)
        self.game.textChanged.connect(self.invalidate_scan);self.output.textChanged.connect(self.invalidate);self.scope.currentIndexChanged.connect(self.invalidate);self.reserve.valueChanged.connect(self.invalidate)

    def choose_directory(self,edit):
        path=QFileDialog.getExistingDirectory(self,'选择目录',edit.text())
        if path:edit.setText(path)

    def invalidate_scan(self,*_):
        self.scan_result=None;self.invalidate()

    def invalidate(self,*_):self.plan=None;self.execute_button.setEnabled(False)

    def refresh(self):
        current=self.history.currentData();self.history.blockSignals(True);self.history.clear()
        for job in self.engine.history():self.history.addItem(f"{job['id'][:8]} · {job['status']} · {job['created_at']} UTC",userData=job['id'])
        self.history.setCurrentIndex(max(0,self.history.findData(current)));self.history.blockSignals(False)

    def configure_tools(self):
        dialog=MessageBox('提取工具配置','audscan/vgmstream 默认使用随包版本；wwiser 必须显式选择有权使用的工具。Python 脚本由内置运行时执行。',self.window())
        edits={}
        for name,path in self.engine.registry.paths.items():
            row=QHBoxLayout();row.addWidget(CaptionLabel(name));edit=LineEdit();edit.setText(path);row.addWidget(edit,1);edits[name]=edit
            button=PushButton('选择')
            def choose(checked=False,e=edit):
                selected,_=QFileDialog.getOpenFileName(dialog,'选择工具',e.text(),'Tools (*.exe *.py *.pyz)')
                if selected:e.setText(selected)
            button.clicked.connect(choose);row.addWidget(button);dialog.textLayout.addLayout(row)
        if dialog.exec():
            values={k:e.text() for k,e in edits.items()};self.db.set_setting('extraction_tools',values)
            from hoyo_audio_studio.adapters.tools.registry import ToolRegistry
            self.engine.registry=ToolRegistry(self.db);self.invalidate();self.probe_tools()

    def probe_tools(self):
        def done(result):self.details.setPlainText('\n\n'.join(f"{name} · {record['status']}\n{record.get('version','')}\n{record.get('path','')}\n{record.get('error','')}" for name,record in result.items()))
        self.runner(lambda p,c:self.engine.registry.probe(Path(self.db.path).parent/'tool-logs',c),done)

    def scan(self):
        self.invalidate();root=self.game.text()
        if not root:raise ValueError('请先选择游戏目录')
        def work(p,c):
            self.engine.registry.probe(Path(self.db.path).parent/'tool-logs',c)
            return self.engine.scan_resources(root,p,c)
        def done(scan):
            self.scan_result=scan
            self.packages_model.replace([dict(row,name=Path(row['package_path']).name,selected=row['availability_status']=='available') for row in scan['packages']])
            self.summary.setText(f"可见 PCK {len(scan['packages'])} · 缺失 {len(scan['missing'])} · 不支持/异常 {len(scan['unsupported'])} · 音频 Manifest 版本 {scan['resource_version']}")
            self.details.setPlainText(json.dumps({'游戏':scan['game_root'],'版本证据':scan['version_evidence'],'Manifest':scan['manifests'],'缺失资源':scan['missing']},ensure_ascii=False,indent=2))
            self.db.set_setting('extraction_game',root)
        self.runner(work,done)

    def preview_plan(self):
        if not self.scan_result:raise ValueError('请先扫描资源')
        if not self.output.text().strip():raise ValueError('请选择输出父目录')
        selected=[r['package_id'] for r in self.packages_model.rows if r['selected']] if self.scope.currentIndex()==1 else None
        self.plan=self.engine.create_plan(self.scan_result,self.output.text(),selected,self.reserve.value()*1024**3)
        history=self.engine.history();related=[j for j in history if j['game_root']==self.plan['game_root']]
        self.details.setPlainText(self.plan_text(self.plan)+f'\n\n历史任务 {len(related)} 个，恢复入口在下方。')
        self.execute_button.setEnabled(True);self.db.set_setting('extraction_output',self.output.text())

    @staticmethod
    def plan_text(plan):
        lines=[f"游戏：{plan['game_root']}",f"范围：{plan['scope']}",f"PCK {plan['package_count']} · Bank {plan['bank_count']} · Manifest 条目 {plan['manifest_entry_count']}",f"缺失 {plan['missing_count']} · 不支持 {plan['unsupported_count']}",f"输出：{plan['output_root']}",f"可用空间：{plan['free_bytes']/1024**3:.2f} GiB",f"估算：{plan['estimate']['lower_bytes']/1024**3:.2f}–{plan['estimate']['upper_bytes']/1024**3:.2f} GiB（不确定区间；解码前再按真实样本数检查）",f"保护阈值：{plan['reserve_bytes']/1024**3:.2f} GiB",'','工具']
        lines.extend(f"{k}：{v.get('version','未知')} · {v['status']}" for k,v in plan['tools'].items())
        return '\n'.join(lines)

    def execute(self):
        if self.window().active_job:raise RuntimeError("请等待当前后台任务完成或取消")
        if self.engine.global_status()['active']:
            self.show_global_status();return
        if not self.plan:raise ValueError('请重新生成并审阅计划')
        if not confirmed(self,'确认提取计划',self.plan_text(self.plan)+'\n\n开始后写入独立任务目录，原游戏资源只读。'):return
        self.start_registered(self.engine.register(self.plan,confirmed=True))

    def start_registered(self,job_id,resume=False):
        self.active_job_id=job_id;self.log.clear();self.invalidate();self.refresh()
        function=self.engine.resume if resume else self.engine.execute
        def work(progress,cancel):return function(job_id,self.signals.event.emit,cancel)
        def done(result):
            self.active_job_id=None;self.refresh_all();self.refresh();self.details.setPlainText(json.dumps(result,ensure_ascii=False,indent=2))
        self.runner(work,done)

    def on_event(self,event):
        if event.status=='日志':self.log.append(f'[{event.stage_id}/{event.unit}] {event.message}');return
        self.stage_label.setText(f'{event.stage_id} · {event.completed}/{event.total} {event.unit} · {event.current_item}')
        self.progress.setRange(0,max(1,event.total));self.progress.setValue(event.completed)
        self.log.append(f'[{event.stage_id}] {event.completed}/{event.total} {event.message}')

    def cancel(self):
        if self.active_job_id:self.engine.cancel(self.active_job_id)
        self.window().cancel_job()

    def cancel_plan(self):self.invalidate();self.details.setPlainText('计划已取消；未执行提取。')

    def resume(self):
        if self.window().active_job:raise RuntimeError("请等待当前后台任务完成或取消")
        if self.engine.global_status()['active']:
            self.show_global_status();return
        job_id=self.history.currentData()
        if job_id and confirmed(self,'恢复任务','将验证输入、工具参数和每个已完成产物哈希；不因文件存在就跳过。'):self.start_registered(job_id,True)

    def show_history(self):
        job=self.engine.get_job_status(self.history.currentData()) if self.history.currentData() else None
        if job:
            self.details.setPlainText(f"任务：{job['id']}\n状态：{job['status']}\n阶段：{job['stage']}\n输出：{job['output_root']}\n错误：{job['error']}")

    def show_global_status(self):
        status=self.engine.global_status()
        text=('检测到另一个 Hoyo Audio Studio 实例正在执行音频提取。' if status['active'] else '当前没有实例占用提取锁。')
        text+='\n\n'+'\n'.join(f'{key}: {status.get(key,"未知")}' for key in ('job_id','pid','game_root','started_at','stage'))
        self.details.setPlainText(text)
        dialog=MessageBox('全局提取任务',text,self.window())
        dialog.yesButton.setText('查看 / 刷新状态');dialog.cancelButton.setText('关闭')
        if dialog.exec():self.details.setPlainText(json.dumps(self.engine.global_status(),ensure_ascii=False,indent=2))

    def open_output(self):
        job=self.engine.get_job_status(self.history.currentData()) if self.history.currentData() else None
        if job:QDesktopServices.openUrl(QUrl.fromLocalFile(job['output_root']))

    def open_report(self):
        job=self.engine.get_job_status(self.history.currentData()) if self.history.currentData() else None
        if job:
            path=Path(job['output_root'])/'reports/extraction_report.md'
            if path.exists():self.details.setPlainText(path.read_text(encoding='utf-8'))
