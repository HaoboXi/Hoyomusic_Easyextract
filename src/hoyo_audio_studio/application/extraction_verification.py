"""Explicit, caller-configured real-package acceptance run, also usable standalone."""
import json,time,sys,os
from pathlib import Path
from PySide6.QtCore import QTimer
from .export_service import file_hash
from hoyo_audio_studio.adapters.tools.registry import ToolRegistry
from hoyo_audio_studio.extraction.storage import dump


def run_extraction_validation(window,spec):
    page=window.extraction;engine=page.engine
    engine.registry=ToolRegistry(window.db,overrides=spec['tools'])
    report={'version':'0.4.0','status':'running','started_at':time.time(),'executable':sys.executable,'path':os.environ.get('PATH','')}
    screenshot_dir=Path(spec['screenshot_dir']);screenshot_dir.mkdir(parents=True,exist_ok=True)
    report_path=Path(spec['report_path'])
    state={'cancelled':False,'resumed':False,'progress_captured':False}
    window.navigate('extraction')
    def shot(name):window.grab().save(str(screenshot_dir/(name+'.png')))
    def failure(error):
        report.update(status='failed',error=str(error));dump(report_path,report);window.validation_status=1;window.close()
    def work(progress,cancel):
        engine.registry.probe(Path(window.db.path).parent/'tool-logs',cancel)
        return engine.scan_resources(spec['game_root'],progress,cancel)
    def scanned(scan):
        try:
            page.game.setText(scan['game_root']);page.output.setText(spec['output_parent']);page.scan_result=scan
            page.packages_model.replace([dict(p,name=Path(p['package_path']).name,selected=Path(p['package_path']).name in spec['package_names']) for p in scan['packages']])
            page.summary.setText(f"PCK {len(scan['packages'])} · Manifest {scan['resource_version']} · 缺失 {len(scan['missing'])}")
            page.details.setPlainText(json.dumps(scan['version_evidence'],ensure_ascii=False,indent=2));shot('游戏扫描界面')
            selected=[p['package_id'] for p in scan['packages'] if Path(p['package_path']).name in spec['package_names']]
            assert len(selected)==len(spec['package_names'])
            page.plan=engine.create_plan(scan,spec['output_parent'],selected,reserve_bytes=256*1024**2)
            page.details.setPlainText(page.plan_text(page.plan));shot('提取计划界面')
            report['plan']=page.plan
            job_id=engine.register(page.plan,confirmed=True);state['job_id']=job_id;page.active_job_id=job_id
            engine_job(False)
        except Exception as exc:failure(exc)
    def event(e):
        page.on_event(e)
        if spec.get('terminate_ready') and e.status!='日志' and e.stage_id=='WEM_DECODING':
            dump(spec['terminate_ready'],{'job_id':state['job_id'],'pid':os.getpid(),'stage':e.stage_id})
            return
        if e.status!='日志' and e.stage_id=='WEM_DECODING' and not state['cancelled']:
            shot('提取进度界面');state['cancelled']=True;engine.cancel(state['job_id'])
    page.signals.event.disconnect(page.on_event);page.signals.event.connect(event)
    def engine_job(resume):
        function=engine.resume if resume else engine.execute
        def execute(progress,cancel):return function(state['job_id'],page.signals.event.emit,cancel)
        window.run_job(execute,result_callback=done)
    def poll_cancel():
        if state.get('finished'):return
        if state.get('job_id') and state['cancelled'] and not state['resumed'] and window.active_job is None:
            status=engine.get_job_status(state['job_id'])['status']
            if status!='已取消':failure('取消状态不符: '+status);return
            report['cancel_status']=status;state['resumed']=True;engine_job(True)
        QTimer.singleShot(100,poll_cancel)
    def done(result):
        try:
            if not state['resumed']:raise AssertionError('未观察到真实取消与恢复')
            report['result']=result
            report['source_safety']=json.loads((Path(result['output_root'])/'source_safety.json').read_text(encoding='utf-8'))
            report['audio_hashes']={str(p.relative_to(result['output_root'])):file_hash(p) for p in Path(result['output_root']).rglob('*.wav')}
            assert result['decoded']==18 and result['bgm']==1 and result['naming']['auto_applied'] is False
            assert report['source_safety']['all_unchanged'] and result['skipped_checkpoints']>=3
            assert all(v['status']=='ready' for v in engine.registry.inventory.values())
            report['tools']=engine.registry.inventory
            page.details.setPlainText(json.dumps({k:v for k,v in result.items() if k!='failed'},ensure_ascii=False,indent=2));shot('任务日志界面')
            window.refresh();window.navigate(window.bgm.objectName());shot('完成后的BGM音乐库')
            state['finished']=True;report.update(status='passed',seconds=time.time()-report['started_at']);dump(report_path,report)
            window.validation_status=0;QTimer.singleShot(100,window.close)
        except Exception as exc:failure(exc)
    if spec.get('resume_job_id'):
        job_id=spec['resume_job_id'];job=engine.get_job_status(job_id)
        report['recovered_status']=job['status']
        report['cancel_status']='process_terminated'
        state.update(job_id=job_id,cancelled=True,resumed=True)
        engine_job(True)
    else:
        window.run_job(work,result_callback=scanned)
    QTimer.singleShot(100,poll_cancel)
    QTimer.singleShot(180000,lambda:failure('验收超时') if not state.get('finished') else None)
