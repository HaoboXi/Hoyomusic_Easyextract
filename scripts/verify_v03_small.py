import argparse
import json
from pathlib import Path
from PySide6.QtCore import QCoreApplication
from hoyo_audio_studio.infrastructure.database.database import Database
from hoyo_audio_studio.adapters.tools.registry import ToolRegistry
from hoyo_audio_studio.extraction.engine import ExtractionEngine
from hoyo_audio_studio.extraction.storage import load,dump

parser=argparse.ArgumentParser();parser.add_argument('--resume',action='store_true');args=parser.parse_args()
app=QCoreApplication([])
db=Database(Path('artifacts/extraction-v03-test.sqlite3'))
registry=ToolRegistry(db);engine=ExtractionEngine(db,registry)
plan=load('artifacts/v03-small-plan.json')
registry.probe('artifacts/v03-tool-probe')
if not args.resume:engine.register(plan,confirmed=True)
def event(e):
    if e.status!='日志':print(e.stage_id,e.completed,e.total,e.current_item,flush=True)
result=engine.resume(plan['job_id'],event) if args.resume else engine.execute(plan['job_id'],event)
dump('reports/real_small_package_results.json',result)
print(json.dumps(result,ensure_ascii=False,indent=2))
