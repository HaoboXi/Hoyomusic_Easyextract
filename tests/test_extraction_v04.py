import json,os,subprocess,sys
from pathlib import Path
from threading import Event
import pytest
from hoyo_audio_studio.infrastructure.process.extraction_lock import ExtractionLock,ExtractionBusy
from hoyo_audio_studio.infrastructure.process.windows_paths import fs_path,canonical_path,create_junction,ShortWorkspace,task_files,check_collisions,safe_filename
from hoyo_audio_studio.extraction.publication import Publication

HELPER='''import sys,json
from lock_impl import ExtractionLock,ExtractionBusy
sys.stdin.readline()
try:
 lock=ExtractionLock(sys.argv[1] if len(sys.argv)>1 else None).acquire('child-job','game')
except ExtractionBusy:
 print('BUSY',flush=True);sys.exit(23)
print('ACQUIRED',flush=True)
sys.stdin.readline()
lock.release()
'''

def child(install,locks):
 install.mkdir(parents=True,exist_ok=True)
 import hoyo_audio_studio.infrastructure.process.extraction_lock as module
 (install/'lock_impl.py').write_text(Path(module.__file__).read_text(encoding='utf-8'),encoding='utf-8')
 (install/'process.py').write_text(HELPER,encoding='utf-8')
 return subprocess.Popen([str(Path(sys.base_prefix)/'python.exe'),str(install/'process.py'),str(locks)],cwd=install,env=dict(os.environ,PYTHONPATH=str(Path('src').resolve())),stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,encoding='utf-8')

@pytest.mark.parametrize('ending',['normal','kill'])
def test_real_process_competition_and_release(tmp_path,ending):
 locks=tmp_path/'locks';a=child(tmp_path/'install-A',locks);b=child(tmp_path/'different-install-B',locks)
 try:
  for p in (a,b):p.stdin.write('GO\n');p.stdin.flush()
  answers=[p.stdout.readline().strip() for p in (a,b)]
  assert sorted(answers)==['ACQUIRED','BUSY']
  winner=(a,b)[answers.index('ACQUIRED')];loser=(a,b)[answers.index('BUSY')]
  assert loser.wait(timeout=10)==23
  state=ExtractionLock(locks).status();assert state['active'] and state['pid']==winner.pid
  if ending=='kill':winner.kill()
  else:winner.stdin.write('release\n');winner.stdin.flush()
  winner.wait(timeout=10)
  assert not ExtractionLock(locks).status()['active']
  again=child(tmp_path/'install-C',locks);again.stdin.write('GO\n');again.stdin.flush()
  assert again.stdout.readline().strip()=='ACQUIRED'
  again.stdin.write('release\n');again.stdin.flush();assert again.wait(timeout=10)==0
 finally:
  for p in (a,b):
   if p.poll() is None:p.kill();p.wait(timeout=10)


def test_stale_metadata_is_not_ownership(tmp_path):
 lock=ExtractionLock(tmp_path);tmp_path.joinpath('extraction.json').write_text('{"pid":999999,"status":"RUNNING"}')
 lock.acquire('new');assert lock.metadata['pid']==os.getpid();lock.release()


def test_default_lock_is_independent_of_install_and_data_dir(monkeypatch,tmp_path):
 expected=ExtractionLock().path
 monkeypatch.chdir(tmp_path);monkeypatch.setenv('HOYO_AUDIO_DATA',str(tmp_path/'other'))
 assert ExtractionLock().path==expected

@pytest.mark.parametrize('names',[['Name.txt','name.TXT'],['x.','x'],['é.txt','e\u0301.txt']])
def test_windows_name_collisions_are_rejected(names):
 with pytest.raises(ValueError):check_collisions(names)
 assert safe_filename('bad:name?.txt')!=safe_filename('bad/name?.txt')


def test_extended_path_and_owned_junction_never_delete_target(tmp_path):
 target=fs_path(tmp_path/('深层目录_'+'a'*50)/('嵌套_'+'b'*80)/('unicode_音楽_'+'c'*80))
 target.mkdir(parents=True);file=fs_path(target/'样本 & 音频.wav');file.write_bytes(b'original')
 assert len(str(file))>260 and file.read_bytes()==b'original'
 link=tmp_path/'alias';create_junction(link,target)
 assert (link/file.name).read_bytes()==b'original' and canonical_path(link)==canonical_path(target)
 link.rmdir();assert file.read_bytes()==b'original'


def test_workspace_cleans_only_owned_junctions(tmp_path):
 game=tmp_path/'game';game.mkdir();long=fs_path(game/('x'*90)/('y'*90));long.mkdir(parents=True);p=fs_path(long/'音频.pck');p.write_bytes(b'original')
 work=tmp_path/'w';w=ShortWorkspace({'job_id':'owned','work_root':str(work),'game_root':str(game)});w.prepare()
 alias=w.tool_input(p);assert len(str(alias))<240 and alias.read_bytes()==b'original'
 assert not any(x.name=='音频.pck' for x in task_files(work))
 w.close();assert p.read_bytes()==b'original'
 assert not alias.parent.exists()


def test_publication_long_unicode_paths_and_external_modification(tmp_path):
 work=tmp_path/'work';work.mkdir();(work/'txtp/resources').mkdir(parents=True);(work/'txtp/generated').mkdir()
 (work/'txtp/resources/1.wem').write_bytes(b'media')
 (work/'txtp/generated/long.txtp').write_text((work/'txtp/resources/1.wem').as_posix()+'\n# * full name: 完整状态 (1=2).txtp',encoding='utf-8')
 target=fs_path(tmp_path/('输出_'+'a'*100)/('音楽_'+'b'*100)/'job')
 pub=Publication(work,target,'one',0);pub.commit()
 text=(target/'txtp/generated/long.txtp').read_text(encoding='utf-8');assert '../resources/1.wem' in text and '完整状态' in text
 pub.commit()
 (target/'txtp/resources/1.wem').write_bytes(b'user modified')
 with pytest.raises(FileExistsError):pub.commit()
 assert (target/'txtp/resources/1.wem').read_bytes()==b'user modified'

@pytest.mark.parametrize('mode',['cancel','fail'])
def test_backend_lock_released_after_execution_error(database,tmp_path,monkeypatch,mode):
 monkeypatch.setenv('LOCALAPPDATA',str(tmp_path/'local'))
 from hoyo_audio_studio.extraction.engine import ExtractionEngine
 from hoyo_audio_studio.extraction.orchestrator import ExtractionOrchestrator
 from hoyo_audio_studio.application.import_service import Cancelled
 game=tmp_path/'game';game.mkdir()
 plan={'job_id':'test','game_id':'nexus_anima','game_root':str(game),'output_root':str(tmp_path/'final'),'work_root':str(tmp_path/'w'),'pipeline_version':'0.4.0','packages':[]}
 engine=ExtractionEngine(database);engine.register(plan,True)
 def broken(*a,**kw):raise Cancelled('cancel') if mode=='cancel' else RuntimeError('failed')
 monkeypatch.setattr(ExtractionOrchestrator,'execute',broken)
 with pytest.raises((Cancelled,RuntimeError)):engine.execute('test')
 assert not engine.global_status()['active']
 with pytest.raises((Cancelled,RuntimeError)):engine.resume('test')
 assert not engine.global_status()['active']

def test_backend_cannot_bypass_os_lock(database,tmp_path,monkeypatch):
 monkeypatch.setenv('LOCALAPPDATA',str(tmp_path/'local'))
 from hoyo_audio_studio.extraction.engine import ExtractionEngine
 engine=ExtractionEngine(database);game=tmp_path/'game';game.mkdir()
 plan={'job_id':'blocked','game_id':'nexus_anima','game_root':str(game),'output_root':str(tmp_path/'out'),'pipeline_version':'0.4.0','work_root':str(tmp_path/'work')}
 engine.register(plan,True)
 lock=ExtractionLock().acquire('other-job',str(game))
 try:
  with pytest.raises(ExtractionBusy) as error:engine.execute('blocked')
  assert error.value.owner['job_id']=='other-job'
  assert engine.get_job_status('blocked')['status']=='待执行' and not (tmp_path/'work').exists()
 finally:lock.release()

def test_prior_version_job_is_read_only(database,tmp_path,monkeypatch):
 monkeypatch.setenv('LOCALAPPDATA',str(tmp_path/'local'))
 from hoyo_audio_studio.extraction.engine import ExtractionEngine
 engine=ExtractionEngine(database);game=tmp_path/'game';game.mkdir()
 plan={'job_id':'old','game_id':'nexus_anima','game_root':str(game),'output_root':str(tmp_path/'old-output')}
 engine.register(plan,True)
 before=engine.get_job_status('old')
 with pytest.raises(ValueError):engine.resume('old')
 assert engine.get_job_status('old')==before and not engine.global_status()['active']


def test_actual_distinct_sources_and_stable_safe_names(tmp_path):
 a=tmp_path/'source-A';b=tmp_path/'source-B';a.mkdir();b.mkdir()
 (a/'音楽.WEM').write_bytes(b'first source');(b/'音楽.wem').write_bytes(b'second source')
 with pytest.raises(ValueError):check_collisions([next(a.iterdir()).name,next(b.iterdir()).name])
 originals=['Music'+'x'*200+'-A.txtp','Music'+'x'*200+'-B.txtp','特殊:字符?.txtp']
 mapped=[safe_filename(x) for x in originals]
 assert len(set(mapped))==3
 for name in mapped:(tmp_path/name).write_bytes(b'mapped file')
 check_collisions(mapped)

def test_sound_parent_is_not_mislabeled_as_music_segment():
 from hoyo_audio_studio.extraction.analysis import map_events
 def obj(i,t,fields):return {'id':i,'bank_id':1,'type':t,'fields':fields,'names':{}}
 objects=[obj(1,'CAkEvent',{'ulActionID':[2,6]}),obj(2,'CAkActionPlay',{'idExt':[3]}),obj(3,'CAkSound',{'sourceID':[100],'ulPluginID':[0x40001],'DirectParentID':[99]}),obj(6,'CAkActionPlay',{'idExt':[7]}),obj(7,'CAkMusicTrack',{'sourceID':[200],'ulPluginID':[0x40001],'DirectParentID':[8]}),obj(8,'CAkMusicSegment',{}),obj(99,'CAkActorMixer',{})]
 result=map_events(objects,[{'media_id':100},{'media_id':200}])
 assert len(result)==2
 assert next(x for x in result if x['source_type']=='CAkSound')['music_segment_ids']==''
 assert next(x for x in result if x['source_type']=='CAkMusicTrack')['music_segment_ids']=='8'

@pytest.mark.parametrize('finishes',[True,False])
def test_process_exits_during_job_attachment(tmp_path,monkeypatch,finishes):
 import sys
 from concurrent.futures import ThreadPoolExecutor
 import hoyo_audio_studio.infrastructure.process.runner as module
 def denied(pid):raise module.ProcessFailure('Windows error 5 (attachment race)')
 monkeypatch.setattr(module,'ProcessTree',denied)
 code="print('finished')" if finishes else 'import time;time.sleep(30)'
 def run():return module.ProcessRunner().run(sys.executable,['-c',code],tmp_path,tmp_path/'race.log',timeout=10)
 with ThreadPoolExecutor(1) as pool:
  if finishes:
   result=pool.submit(run).result(timeout=15);assert result.exit_code==0 and 'finished' in result.stdout
  else:
   with pytest.raises(module.ProcessFailure):pool.submit(run).result(timeout=15)

def test_live_reused_pid_without_os_lock_is_interrupted(database,tmp_path,monkeypatch):
 from hoyo_audio_studio.extraction.engine import ExtractionEngine
 monkeypatch.setenv('LOCALAPPDATA',str(tmp_path/'local'))
 engine=ExtractionEngine(database);game=tmp_path/'game';game.mkdir()
 plan={'job_id':'stale','game_id':'nexus_anima','game_root':str(game),'output_root':str(tmp_path/'out'),'pipeline_version':'0.4.0'}
 engine.register(plan,True)
 with database.connect() as con:con.execute("update extraction_jobs set status='执行中',owner_pid=?",(os.getpid(),))
 engine.recover_interrupted()
 assert engine.get_job_status('stale')['status']=='等待恢复'
