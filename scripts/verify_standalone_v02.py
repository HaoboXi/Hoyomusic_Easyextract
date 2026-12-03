import hashlib
import json
import os
import sqlite3
import subprocess
import tempfile
import time
from contextlib import closing
from pathlib import Path

project=Path('.').resolve()
binary=project/'dist/v0.2.0/run.dist/HoyoAudioStudio.exe'
if not binary.exists():raise SystemExit('Run packaging/build.ps1 first')
result={'binary':str(binary),'distribution_bytes':sum(p.stat().st_size for p in binary.parent.rglob('*') if p.is_file()),'checks':{},'clean_windows_vm':False}
env={key:value for key,value in os.environ.items() if key.upper() not in ['PATH','PYTHONPATH','PYTHONHOME','HOYO_AUDIO_DATA']}
env['PATH']=str(Path(os.environ.get('SystemRoot',r'C:\Windows'))/'System32')
with tempfile.TemporaryDirectory(prefix='hoyo-v02-standalone-') as folder:
    folder=Path(folder)
    empty=folder/'empty'
    env['HOYO_AUDIO_DATA']=str(empty)
    start=time.perf_counter()
    smoke=subprocess.run([str(binary),'--smoke-ms','1800'],cwd=folder,env=env,capture_output=True,timeout=60)
    with closing(sqlite3.connect(empty/'library.sqlite3')) as con:
        schema=con.execute('PRAGMA user_version').fetchone()[0]
        count=con.execute('SELECT count(*) FROM audio_files').fetchone()[0]
    result['checks']['first_start']={'exit_code':smoke.returncode,'schema_version':schema,'empty_audio_count':count,'elapsed_seconds':round(time.perf_counter()-start,3)}
    assert smoke.returncode==0 and schema==2 and count==0
    migrated=folder/'migrated';migrated.mkdir()
    with closing(sqlite3.connect(project/'backups/v0.1.0/library-v1.sqlite3')) as source,closing(sqlite3.connect(migrated/'library.sqlite3')) as target:source.backup(target)
    env['HOYO_AUDIO_DATA']=str(migrated)
    spec={'import_paths':[r'E:\NexusAnima_AnimeStudio_Debug\wwise_extract_v2',r'E:\NexusAnima_AnimeStudio_Debug\bgm_scene_named'],'game_root':r'E:\Program Files\Nexus Anima\games\NexusAnima Game','report_path':str(folder/'business.json'),'screenshot_dir':str(project/'screenshots/v0.2.0-packaged'),'expected_stats':{'媒体版本':12696,'BGM':163}}
    spec_path=folder/'verification.json';spec_path.write_text(json.dumps(spec,ensure_ascii=False),encoding='utf-8')
    business=subprocess.run([str(binary),'--verification-spec',str(spec_path)],cwd=folder,env=env,capture_output=True,timeout=180)
    business_result=json.loads((folder/'business.json').read_text(encoding='utf-8')) if (folder/'business.json').exists() else {'error':business.stderr.decode('utf-8',errors='replace')}
    result['checks']['actual_business']={'exit_code':business.returncode,**business_result}
    with closing(sqlite3.connect(migrated/'library.sqlite3')) as con:
        result['checks']['database_integrity']=con.execute('PRAGMA integrity_check').fetchone()[0]
        manual=con.execute("SELECT display_name,name_locked FROM bgm_tracks WHERE user_override!=''").fetchall()
        result['checks']['manual_names']=manual
        result['checks']['conflict_ids']=[list(r) for r in con.execute('SELECT m.media_id,count(v.id) FROM media_assets m JOIN media_versions v ON v.asset_id=m.id GROUP BY m.id HAVING count(v.id)>1')]
    assert business.returncode==0 and business_result.get('status')=='completed',business_result
    assert result['checks']['database_integrity']=='ok' and len(result['checks']['conflict_ids'])==6
    assert business_result['naming_counts']=={'完整匹配':156,'部分匹配':6,'未匹配':1}
    assert business_result['schema_version']==2 and business_result['migration_backups']
    assert business_result['waveform_ready']
result['python_removed_from_path']=True
result['isolated_working_directory']=True
baseline=json.loads((project/'backups/v0.1.0/baseline.json').read_text(encoding='utf-8'))
result['v01_binary_unchanged']=hashlib.sha256((project/'dist/run.dist/HoyoAudioStudio.exe').read_bytes()).hexdigest()==baseline['binary_sha256']
assert result['v01_binary_unchanged']
(project/'reports/standalone_v0.2_results.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps(result,ensure_ascii=False,indent=2))
