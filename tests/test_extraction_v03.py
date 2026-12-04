import json, os, sys
from concurrent.futures import ThreadPoolExecutor
from threading import Event, Timer
from pathlib import Path
import pytest
from hoyo_audio_studio.extraction.checkpoint import CheckpointStore
from hoyo_audio_studio.extraction.engine import ExtractionEngine, _pid_alive
from hoyo_audio_studio.extraction.storage import guard_space, verified_copy
from hoyo_audio_studio.infrastructure.process.runner import ProcessRunner, ProcessFailure, ProcessTimeout
from hoyo_audio_studio.application.import_service import Cancelled


def job(database,tmp_path):
    with database.connect() as con:
        con.execute("INSERT INTO extraction_jobs(id,game_id,game_root,output_root,plan,status) VALUES('test','nexus_anima',?,?,?,'待执行')",(str(tmp_path/'game'),str(tmp_path/'output'),'{}'))
    return CheckpointStore(database,'test')

@pytest.mark.parametrize('change',['input','tool','parameter','missing','corrupt','incomplete'])
def test_checkpoint_rejects_stale_artifacts(database,tmp_path,change):
    store=job(database,tmp_path);out=tmp_path/'out';out.write_bytes(b'correct')
    store.start('decode','media',[1],'v1',['pcm']);store.finish('decode','media',{'done':1},[out])
    assert store.get('decode','media',[1],'v1',['pcm'])=={'done':1}
    inputs,tool,params=[1],'v1',['pcm']
    if change=='input':inputs=[2]
    if change=='tool':tool='v2'
    if change=='parameter':params=['float']
    if change=='missing':out.unlink()
    if change=='corrupt':out.write_bytes(b'corrupt')
    if change=='incomplete':store.start('decode','media',inputs,tool,params)
    assert store.get('decode','media',inputs,tool,params) is None


def test_recovery_queries_live_process_without_termination(database,tmp_path):
    job(database,tmp_path);engine=ExtractionEngine(database)
    assert _pid_alive(os.getpid())
    with database.connect() as con:con.execute("UPDATE extraction_jobs SET status='执行中',owner_pid=?",(os.getpid(),))
    engine.recover_interrupted();assert engine.history()[0]['status']=='执行中'
    with database.connect() as con:con.execute("UPDATE extraction_jobs SET owner_pid=NULL")
    engine.recover_interrupted();assert engine.history()[0]['status']=='等待恢复'


def test_disk_and_existing_output_protection(tmp_path):
    with pytest.raises(OSError):guard_space(tmp_path,2**63)
    src=tmp_path/'src';dst=tmp_path/'dst';src.write_bytes(b'a');dst.write_bytes(b'b')
    with pytest.raises(FileExistsError):verified_copy(src,dst)
    assert dst.read_bytes()==b'b'

@pytest.mark.parametrize('mode',['success','failure','timeout','cancel','missing'])
def test_real_qprocess_failure_and_cancellation(tmp_path,mode):
    token=Event();runner=ProcessRunner()
    program=sys.executable
    code="import sys;print('real stdout');print('real stderr',file=sys.stderr)"
    error=None;timeout=10
    if mode=='failure':code+=';sys.exit(7)';error=ProcessFailure
    if mode in ('timeout','cancel'):code+=';import time;time.sleep(30)'
    if mode=='timeout':timeout=.15;error=ProcessTimeout
    timer=None
    if mode=='cancel':timer=Timer(.2,token.set);timer.start();error=Cancelled
    if mode=='missing':program=str(tmp_path/'missing.exe');error=ProcessFailure
    def run():return runner.run(program,['-c',code],tmp_path,tmp_path/'log',timeout=timeout,cancel=token)
    try:
        with ThreadPoolExecutor(1) as pool:
            if error:
                with pytest.raises(error):pool.submit(run).result(timeout=15)
            else:
                result=pool.submit(run).result(timeout=15)
                assert result.exit_code==0 and 'real stdout' in result.stdout and 'real stderr' in result.stderr
    finally:
        if timer:timer.cancel()
    assert (tmp_path/'log').is_file()


def test_requires_review_and_isolated_output(database,tmp_path):
    engine=ExtractionEngine(database)
    with pytest.raises(PermissionError):engine.register({})
    with pytest.raises(ValueError):engine.register({'output_root':str(tmp_path/'game/out'),'game_root':str(tmp_path/'game')},True)


def test_v2_migration_failure_rolls_back(tmp_path,monkeypatch):
    import sqlite3
    from hoyo_audio_studio.infrastructure.database.database import Database,SCHEMA
    from hoyo_audio_studio.infrastructure.database import migrations
    path=tmp_path/'v2.sqlite3'
    with sqlite3.connect(path) as con:con.executescript(SCHEMA+migrations.MIGRATION_2)
    monkeypatch.setattr(migrations,'MIGRATION_3',migrations.MIGRATION_3+'\nINVALID SQL;')
    with pytest.raises(sqlite3.OperationalError):Database(path)
    with sqlite3.connect(path) as con:
        assert con.execute('PRAGMA user_version').fetchone()[0]==2
        assert not con.execute("SELECT 1 FROM sqlite_master WHERE name='extraction_jobs'").fetchone()

def test_import_batch_failure_is_atomic(database,tmp_path,monkeypatch):
    from hoyo_audio_studio.extraction.orchestrator import ExtractionOrchestrator
    from hoyo_audio_studio.application.import_service import ImportService
    store=job(database,tmp_path)
    orch=ExtractionOrchestrator(database,None);orch.root=tmp_path;orch.job_id='test';orch.cancel=Event();orch.failed=[]
    monkeypatch.setattr(ImportService,'_full',lambda *a,**k:(_ for _ in ()).throw(RuntimeError('injected import failure')))
    root=tmp_path/'project';(root/'metadata').mkdir(parents=True);(root/'metadata/media_index.csv').write_text('media_id\n')
    with pytest.raises(RuntimeError,match='injected'):orch.import_batch([root])
    with database.connect() as con:
        assert con.execute('select count(*) from library_projects').fetchone()[0]==0
        assert con.execute('select count(*) from extraction_imports').fetchone()[0]==0
        assert con.execute('select count(*) from extraction_objects').fetchone()[0]==0

def test_corrupt_task_asset_is_repaired_without_overwriting_external_files(database,tmp_path):
    from hoyo_audio_studio.extraction.orchestrator import ExtractionOrchestrator
    engine=ExtractionOrchestrator(database,None);engine.root=tmp_path/'task';engine.root.mkdir()
    source=tmp_path/'source';source.write_bytes(b'valid content')
    artifact=engine.root/'asset';artifact.write_bytes(b'corrupt')
    engine.copy_asset(source,artifact)
    assert artifact.read_bytes()==b'valid content'
    external=tmp_path/'external';external.write_bytes(b'user file')
    with pytest.raises(ValueError):engine.copy_asset(source,external)
    assert external.read_bytes()==b'user file'

def test_wwiser_relative_output_and_created_count_guard(database,tmp_path,monkeypatch):
    from types import SimpleNamespace
    from hoyo_audio_studio.extraction.orchestrator import ExtractionOrchestrator
    orch=ExtractionOrchestrator(database,None);orch.root=tmp_path;orch.cancel=Event()
    def command(tool,args,*a,**kw):
        assert '-te' in args and args[args.index('-tl')+1]=='40'
        assert args[args.index('-go')+1]=='txtp/generated'
        assert args[args.index('-gw')+1]==tmp_path/'txtp/resources'
        return SimpleNamespace(stdout='generator: done (created 2, 0 duplicates)',stderr='')
    monkeypatch.setattr(orch,'command',command)
    with pytest.raises(ValueError,match='TXTP'):orch.analyze_banks()
