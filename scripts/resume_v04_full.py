import json,shutil,time
from pathlib import Path
from PySide6.QtCore import QCoreApplication
from hoyo_audio_studio.extraction.storage import load,dump
from hoyo_audio_studio.infrastructure.database.database import Database
from hoyo_audio_studio.adapters.tools.registry import ToolRegistry
from hoyo_audio_studio.extraction.engine import ExtractionEngine
ROOT=Path(__file__).resolve().parents[1];app=QCoreApplication([])
summary=load(ROOT/'reports/full_extraction_summary.json');job_id=summary['job_id']
profile=ROOT/'artifacts/v04-full-user';db=Database(profile/'library.sqlite3')
engine=ExtractionEngine(db,ToolRegistry(db,root=ROOT/'dist/v0.4.0/run.dist',overrides=load(ROOT/'tools/local-tools.json')))
engine.recover_interrupted();job=engine.get_job_status(job_id);plan=json.loads(job['plan']);work=Path(plan['work_root'])
old=work/'logs/metadata/12156696540977562085__97ec70743da50db96c98ecde16f1c658332871b228c4eb9c39a7fa0fab887608.log'
if old.exists():
 target=work/'logs/recovery/first-fast-exit-failure.log';target.parent.mkdir(exist_ok=True);shutil.copy2(old,target)
summary.setdefault('recoveries',[]).append({'reason':'one metadata CLI exited before Windows job attachment; corrected executor and resumed verified checkpoints','recovered_status':job['status'],'same_job_id':job_id,'no_business_imports_before_recovery':True})
summary.update(status='RUNNING',full_extraction_executed=True)
dump(ROOT/'reports/full_extraction_summary.json',summary)
last=None

def event(e):
 global last
 if e.status!='日志' and (e.completed%100==0 or e.completed==e.total):print(e.stage_id,e.completed,e.total,e.current_item,flush=True)
start=time.time();result=engine.resume(job_id,event)
summary.update(status=result['status'],result=result,resume_seconds=time.time()-start)
dump(ROOT/'reports/full_extraction_summary.json',summary);dump(profile/'last_result.json',result)
print(json.dumps({k:v for k,v in result.items() if k!='failed'},ensure_ascii=False),flush=True)
