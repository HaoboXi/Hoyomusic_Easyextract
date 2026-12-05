import json,os,subprocess,time
from pathlib import Path
from hoyo_audio_studio.extraction.storage import dump,load
from hoyo_audio_studio.infrastructure.process.extraction_lock import ExtractionLock
ROOT=Path(__file__).resolve().parents[1]
exe=ROOT/'dist/v0.4.0/run.dist/HoyoAudioStudio.exe'
full=load(ROOT/'reports/full_extraction_summary.json')
if full and full.get('result'):
 deadline=time.monotonic()+600
 while load(ROOT/'reports/v04-mapping-report-repair.json',{}).get('status')!='passed':
  if time.monotonic()>deadline:raise TimeoutError('Derived report alignment')
  time.sleep(.1)
from hoyo_audio_studio.application.export_service import file_hash
revision=file_hash(exe)[:12]
base=ROOT/'artifacts/v04-lock-acceptance'/revision;base.mkdir(parents=True,exist_ok=True)
second=ROOT/'artifacts/v04-second-install'/revision
for source in exe.parent.rglob('*'):
 if source.is_file():
  dest=second/source.relative_to(exe.parent);dest.parent.mkdir(parents=True,exist_ok=True)
  if not dest.exists():os.link(source,dest)

def wait_file(path,timeout=30):
 end=time.monotonic()+timeout
 while time.monotonic()<end:
  result=load(path)
  if result:return result
  time.sleep(.05)
 raise TimeoutError(path)

def start(number,program):
 folder=base/str(number);folder.mkdir(exist_ok=True)
 result=folder/'result.json';release=folder/'release'
 if result.exists() or release.exists():raise FileExistsError('Use fresh acceptance directory')
 spec={'job_id':'packaged-'+str(number),'result':str(result),'release':str(release)};dump(folder/'spec.json',spec)
 process=subprocess.Popen([str(program),'--lock-spec',str(folder/'spec.json')],cwd=program.parent)
 return process,wait_file(result),release

processes=[]
try:
 a,ra,release=start(1,exe);processes.append(a);assert ra['status']=='ACQUIRED'
 b,rb,_=start(2,second/exe.name);processes.append(b);assert rb['status']=='BUSY' and rb['owner']['pid']==a.pid;assert b.wait(timeout=15)==23
 release.touch();assert a.wait(timeout=15)==0
 c,rc,_=start(3,second/exe.name);processes.append(c);assert rc['status']=='ACQUIRED';c.kill();c.wait(timeout=15)
 assert not ExtractionLock().status()['active']
 d,rd,release=start(4,exe);processes.append(d);assert rd['status']=='ACQUIRED';release.touch();assert d.wait(timeout=15)==0
 dump(ROOT/'reports/v04-packaged-lock.json',{'status':'passed','different_installs':[str(exe),str(second/exe.name)],'competition':rb,'normal_release':True,'forced_termination_release':True,'stale_metadata_reacquired':True})
finally:
 for p in processes:
  if p.poll() is None:p.kill();p.wait(timeout=10)
