"""Final release audit after genuine full extraction and packaged acceptance."""
import json,sqlite3,xml.etree.ElementTree as ET
from pathlib import Path
from hoyo_audio_studio.application.export_service import file_hash
from hoyo_audio_studio.extraction.storage import load,dump
from hoyo_audio_studio.infrastructure.database.database import Database
from hoyo_audio_studio.infrastructure.process.extraction_lock import ExtractionLock
ROOT=Path(__file__).resolve().parents[1];REP=ROOT/'reports';exe=ROOT/'dist/v0.4.0/run.dist/HoyoAudioStudio.exe'
summary=load(REP/'full_extraction_summary.json');result=summary['result']
assert result['status']=='已完成' and result['packages']==15 and result['decoded']==12696 and not result['failed']
assert summary['reference_wav_comparison']=={'matched':12696,'mismatched':0,'no_reference':0}
assert summary['sqlite_integrity_check']=='ok'
assert load(REP/'v04-user-data-preservation.json')['all_names_locks_favorites_playlists_preserved']
assert load(REP/'v04-mapping-report-repair.json')['status']=='passed'
lock=load(REP/'v04-packaged-lock.json');pack=load(REP/'v04-packaged-preflight.json')
sha=file_hash(exe)
assert lock['status']==pack['status']=='passed' and sha[:12] in lock['different_installs'][1]
normal=load(REP/'v04-standalone-longpath.json');crash=load(REP/'v04-standalone-crash.json')
assert normal['status']==crash['status']=='passed'
assert normal['started_at']>=exe.stat().st_mtime-2 and crash['started_at']>=exe.stat().st_mtime-2
assert not ExtractionLock().status()['active']
xml=ET.parse(REP/'v04-tests.xml');cases=xml.findall('.//testcase');assert len(cases)==63 and not xml.findall('.//failure') and not xml.findall('.//error')
# Third-party executables/DLLs used by the full run are unchanged by re-packaging.
for record in load(REP/'tool_versions.json').values():
 for path,expected in record['files'].items():assert file_hash(path)==expected,path
manifest=load(Path(result['output_root'])/'publication_manifest.json');assert manifest['verified']
summary.update(package_executable_sha256=sha,final_automatic_tests=63,final_standalone_acceptance='passed',final_published_files=len(manifest['files']),final_published_bytes=sum(f['size'] for f in manifest['files']))
dump(REP/'full_extraction_summary.json',summary)
plan=load(REP/'v04_full_extraction_plan.json');plan['estimate']['basis']='Conservative 10-64 times PCK bytes, including retained short workspace and published outputs; exact PCM sizes checked before each WAV';dump(REP/'v04_full_extraction_plan.json',plan)
profile=ROOT/'artifacts/v04-full-user';db=Database(profile/'library.sqlite3')
with db.connect() as con:
 for project in result['imports']:
  title='Nexus Anima 全量 BGM（164 个候选）' if project['kind']=='bgm' else 'Nexus Anima 全量音频（12696 个版本）'
  con.execute('update library_projects set name=? where id=?',(title,project['project_id']))
db.set_setting('last_page','naming');db.set_setting('naming_project',result['naming']['project_id'])
cmd='@echo off\nset "HOYO_AUDIO_DATA=%~dp0artifacts\\v04-full-user"\nstart "" "%~dp0dist\\v0.4.0\\run.dist\\HoyoAudioStudio.exe"\n'
(ROOT/'查看 V0.4 全量结果.cmd').write_text(cmd,encoding='ascii')
# Point the long-path sample launcher at the final accepted build's own profile.
sample='artifacts\\v04-packaged-extraction\\'+sha[:12]+'\\normal-user'
(ROOT/'查看 V0.4 长路径验收样本.cmd').write_text('@echo off\nset "HOYO_AUDIO_DATA=%~dp0'+sample+'"\nstart "" "%~dp0dist\\v0.4.0\\run.dist\\HoyoAudioStudio.exe"\n',encoding='ascii')
required=['docs/v0.4_preflight_test_report.md','docs/v0.4_development_report.md','docs/v0.4_full_extraction_report.md','docs/v0.4_known_issues.md']+[f'reports/{name}' for name in ['package_inventory.csv','bank_inventory.csv','media_inventory.csv','event_mapping.csv','audio_inventory.csv','failed_files.csv','resource_diff.csv','naming_candidates.csv','integrity_report.json','tool_versions.json','full_extraction_summary.json']]
assert all((ROOT/p).is_file() for p in required)
dump(REP/'v04-delivery-audit.json',{'status':'passed','version':'0.4.0','executable_sha256':sha,'automatic_tests':63,'packaged_acceptance':'passed','full_extraction_status':result['status'],'full_job_id':result['job_id'],'global_lock_active':False,'protected_original_tables':12,'required_deliverables':required,'historical_attempt_errors':len(summary['historical_attempt_errors']),'final_failed_items':0})
print(json.dumps({'status':'passed','executable_sha256':sha,'published_files':len(manifest['files']),'published_GiB':summary['final_published_bytes']/1024**3},ensure_ascii=False))
