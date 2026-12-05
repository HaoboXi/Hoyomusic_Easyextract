"""Fresh V0.4 scan/gate and optional explicitly scoped full execution."""
import argparse,json,os,sqlite3,time
from pathlib import Path
from PySide6.QtCore import QCoreApplication
from hoyo_audio_studio.infrastructure.database.database import Database
from hoyo_audio_studio.adapters.tools.registry import ToolRegistry
from hoyo_audio_studio.extraction.engine import ExtractionEngine
from hoyo_audio_studio.extraction.preflight import manifest_inventory,compare_plan,safety_issues
from hoyo_audio_studio.extraction.storage import dump,load,csv_dump

parser=argparse.ArgumentParser()
parser.add_argument('--execute',action='store_true')
parser.add_argument('--allow-uninstalled-languages',action='store_true',help='Only after explicit scope authorization')
args=parser.parse_args();app=QCoreApplication([])
ROOT=Path(__file__).resolve().parents[1];reports=ROOT/'reports';start=time.time()
preflight=load(reports/'v04-packaged-preflight.json');assert preflight['status']=='passed'
assert load(reports/'v04-packaged-lock.json')['status']=='passed'
profile=ROOT/'artifacts/v04-full-user';profile.mkdir(parents=True,exist_ok=True);db_path=profile/'library.sqlite3'
original=Path(os.environ['LOCALAPPDATA'])/'HoyoAudioStudio/library.sqlite3'
if not db_path.exists() and original.exists():
 with sqlite3.connect(original.as_uri()+'?mode=ro',uri=True) as source,sqlite3.connect(db_path) as target:source.backup(target)
db=Database(db_path)
tools=load(ROOT/'tools/local-tools.json')
registry=ToolRegistry(db,root=ROOT/'dist/v0.4.0/run.dist',overrides=tools);engine=ExtractionEngine(db,registry)
registry.probe(profile/'tool-logs')
assert all(t['status']=='ready' for t in registry.inventory.values())
old=load(reports/'full_extraction_plan.json')
scan=engine.scan_resources(old['game_root'],lambda d,t,m:print(m,flush=True))
dump(reports/'v04-fresh-scan.json',scan);csv_dump(reports/'package_inventory.csv',manifest_inventory(scan))
differences=compare_plan(old,scan);csv_dump(reports/'v04-plan-diff.csv',differences)
plan=engine.create_plan(scan,ROOT/'HoyoAudio_Extracts')
dump(reports/'v04_full_extraction_plan.json',plan)
issues=safety_issues(scan,old,args.allow_uninstalled_languages)
if args.allow_uninstalled_languages:
 for missing in scan['missing']:
  if missing['language'] not in {'English(US)','Japanese(JA)','Korean(KR)'}:issues.append('Missing package outside authorized uninstalled-language scope: '+missing['name'])
if len(scan['packages'])!=15:issues.append(f"Expected reviewed 15 installed PCK, observed {len(scan['packages'])}")
if engine.global_status()['active']:issues.append('Another extraction owns the OS lock')
dump(reports/'tool_versions.json',registry.inventory)
status='BLOCKED' if issues else 'READY'
summary={'version':'0.4.0','status':status,'full_extraction_executed':False,'issues':issues,'installed_packages':len(scan['packages']),'manifest_missing':scan['missing'],'scope_allows_uninstalled_languages':args.allow_uninstalled_languages,'plan_path':str(reports/'v04_full_extraction_plan.json'),'scan_seconds':time.time()-start,'original_database_written':False,'isolated_database':str(db_path)}
dump(reports/'full_extraction_summary.json',summary)
text=f"# V0.4 全量提取计划\n\n状态：{status}\n\n游戏：{scan['game_root']}\n\nBuild：{scan['version_evidence']['build_version']}；资源版本：{scan['resource_version']}\n\n可用 PCK：{plan['package_count']}；Bank 包头条目：{plan['bank_count']}；Manifest 条目：{plan['manifest_entry_count']}；缺失：{plan['missing_count']}。\n\n输出：{plan['output_root']}\n\n短工作目录：{plan['work_root']}\n\n估算（保留工作区+最终副本）：{plan['estimate']['lower_bytes']/1024**3:.2f}–{plan['estimate']['upper_bytes']/1024**3:.2f} GiB；保护余量 2 GiB；可用 {plan['free_bytes']/1024**3:.2f} GiB。\n\n与 V0.3 计划变化：{sum(r['change']!='UNCHANGED' for r in differences)} 个 PCK。\n\n"
text+='\n'.join('- '+x for x in issues) if issues else '安全前置条件通过。'
(reports/'v0.4_full_extraction_plan.md').write_text(text,encoding='utf-8')
if issues:
 csv_dump(reports/'failed_files.csv',[dict(stage='PREFLIGHT',item=x['name'],language=x['language'],status='MISSING') for x in scan['missing']])
 print('BLOCKED: '+json.dumps(issues,ensure_ascii=False),flush=True)
 raise SystemExit(2)
if args.execute:
 job_id=engine.register(plan,True);db.set_setting('extraction_tools',tools)
 summary.update(status='RUNNING',full_extraction_executed=True,job_id=job_id,output_root=plan['output_root'],work_root=plan['work_root'])
 dump(reports/'full_extraction_summary.json',summary)
 def event(e):
  if e.status!='日志' and (e.completed%100==0 or e.completed==e.total):print(e.stage_id,e.completed,e.total,e.current_item,flush=True)
 result=engine.execute(job_id,event)
 summary.update(status=result['status'],full_extraction_executed=True,result=result,seconds=time.time()-start)
 dump(reports/'full_extraction_summary.json',summary)
 dump(profile/'last_result.json',result)
 print(json.dumps({k:v for k,v in result.items() if k!='failed'},ensure_ascii=False),flush=True)
