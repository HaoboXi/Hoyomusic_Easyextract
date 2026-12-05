import json,os,subprocess,time,sqlite3
from pathlib import Path
from hoyo_audio_studio.extraction.storage import dump,load
from hoyo_audio_studio.infrastructure.process.extraction_lock import ExtractionLock
ROOT=Path(__file__).resolve().parents[1];EXE=ROOT/'dist/v0.4.0/run.dist/HoyoAudioStudio.exe'
from hoyo_audio_studio.application.export_service import file_hash
BASE=ROOT/'artifacts/v04-packaged-extraction'/file_hash(EXE)[:12];BASE.mkdir(parents=True,exist_ok=True)
source=load(ROOT/'artifacts/v04-long-spec.json');results={}

def launch(spec,name,data):
 path=BASE/(name+'.json');dump(path,spec)
 env=dict(os.environ,HOYO_AUDIO_DATA=str(data),PATH=os.environ['SystemRoot']+'\\System32')
 env.pop('PYTHONHOME',None);env.pop('PYTHONPATH',None)
 return subprocess.Popen([str(EXE),'--extraction-spec',str(path)],cwd=EXE.parent,env=env)

normal=dict(source,report_path=str(ROOT/'reports/v04-standalone-longpath.json'),screenshot_dir=str(ROOT/'screenshots/v0.4'))
p=launch(normal,'normal',BASE/'normal-user');assert p.wait(timeout=240)==0
report=load(normal['report_path']);assert report['status']=='passed' and not ExtractionLock().status()['active']
work=Path(report['result']['work_root']);assert len(list((work/'txtp/generated').glob('*.txtp')))==184
lengths=[]
for log in (work/'logs').rglob('*.log'):
 try:command=json.loads(log.read_text(encoding='utf-8').splitlines()[0])
 except (ValueError,IndexError):continue
 for arg in [command['program'],command['cwd'],*command['args']]:
  if len(arg)>2 and arg[1]==':':
   assert not arg.startswith('\\\\?\\') and len(arg)<240,(log,arg)
   lengths.append(len(arg))
results['normal']={'status':report['status'],'max_external_path_length':max(lengths),'input_length':len(source['game_root']),'output_length':len(source['output_parent']),'cancel_status':report['cancel_status'],'skipped_checkpoints':report['result']['skipped_checkpoints']}

marker=BASE/'terminate-ready.json'
crash=dict(source,report_path=str(ROOT/'reports/v04-standalone-crash.json'),screenshot_dir=str(ROOT/'screenshots/v0.4-crash'),terminate_ready=str(marker))
data=BASE/'crash-user';p=launch(crash,'crash',data)
end=time.monotonic()+120
while not marker.exists():
 if p.poll() is not None:raise RuntimeError('Crash acceptance exited early')
 if time.monotonic()>end:p.kill();raise TimeoutError('Crash readiness')
 time.sleep(.05)
ready=load(marker);assert ready['pid']==p.pid;p.kill();p.wait(timeout=15)
assert not ExtractionLock().status()['active']
with sqlite3.connect(data/'library.sqlite3') as con:
 assert con.execute('select status from extraction_jobs where id=?',(ready['job_id'],)).fetchone()[0]=='执行中'
resume=dict(crash,resume_job_id=ready['job_id']);resume.pop('terminate_ready')
p=launch(resume,'resume',data);assert p.wait(timeout=240)==0
report=load(crash['report_path']);assert report['status']=='passed' and report['recovered_status']=='等待恢复'
assert not ExtractionLock().status()['active']
results['terminated_and_resumed']={'status':'passed','job_id':ready['job_id'],'recovered_status':report['recovered_status'],'skipped_checkpoints':report['result']['skipped_checkpoints'],'decoded':report['result']['decoded'],'junction_cleanup_verified':not any((Path(report['result']['work_root'])/'i').glob('*'))}
dump(ROOT/'reports/v04-packaged-preflight.json',dict(status='passed',**results))
print(json.dumps(results,ensure_ascii=False))
