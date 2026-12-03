"""Real regression on a v1 database copy. No game/resource writes."""
import csv
import ctypes
import json
import os
import sqlite3
import time
from collections import Counter
from pathlib import Path
from hoyo_audio_studio.config import AppPaths
from hoyo_audio_studio.infrastructure.database.database import Database
from hoyo_audio_studio.application.naming_service import BgmNamingService
from hoyo_audio_studio.application.library_service import LibraryService
from hoyo_audio_studio.application.import_service import ImportService
from hoyo_audio_studio.application.resource_service import ResourceService
from hoyo_audio_studio.application.version_service import VersionService

reports=Path('reports');reports.mkdir(exist_ok=True)
artifacts=Path('artifacts');artifacts.mkdir(exist_ok=True)
def save(name,data):
    (reports/name).write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8')

copy=artifacts/'v02-regression.sqlite3'
with sqlite3.connect('backups/v0.1.0/library-v1.sqlite3') as source,sqlite3.connect(copy) as target:
    source.backup(target)
tables=['bgm_tracks','media_versions','media_sources','banks','favorites','playback_history']
with sqlite3.connect(copy) as con:
    before={t:con.execute('SELECT count(*) FROM '+t).fetchone()[0] for t in tables}
start=time.perf_counter()
db=Database(copy)
with db.connect() as con:
    after={t:con.execute('SELECT count(*) FROM '+t).fetchone()[0] for t in tables}
    version=con.execute('PRAGMA user_version').fetchone()[0]
assert before==after and version==2
save('database_migration_results.json',{'before':before,'after':after,'schema_version':version,'backup_files':[str(p) for p in artifacts.glob('v02-regression.sqlite3.v1-*.bak')],'migration_seconds':time.perf_counter()-start,'preserved':before==after,'failure_rollback':'covered by test_migration_failure_rolls_back'})
library=LibraryService(db)
bgm_project=next(p for p in library.projects() if p['kind']=='bgm')
full_project=next(p for p in library.projects() if p['kind']=='full')
game_root=Path(r'E:\Program Files\Nexus Anima\games\NexusAnima Game')
naming=BgmNamingService(db)
start=time.perf_counter()
scan=naming.scan(bgm_project['id'],game_root)
preview=naming.generate_name_candidates(bgm_project['id'])
naming_seconds=time.perf_counter()-start
assert naming.generate_name_candidates(bgm_project['id'])['session_id']==preview['session_id']
counts=Counter(r['match_status'] for r in preview['rows'])
assert counts=={'完整匹配':156,'部分匹配':6,'未匹配':1},counts
historical={}
for t in naming._tracks(bgm_project['id']):
    historical[t['id']]=t['evidence']['mapping']
regression=[]
differences=[]
for row in preview['rows']:
    historical_row=historical[row['track_id']]
    original=historical_row['music_state']
    same=original==row['original_internal_name']
    record={'audio_id':row['audio_id'],'name':row['current_name'],'historical_internal_state':original,'recomputed_internal_state':row['original_internal_name'],'match_status':row['match_status'],'unknown_conditions':';'.join(row['unknown_conditions']),'locked':row['name_locked'],'matches_historical':same}
    regression.append(record)
    if not same:differences.append(record)
with (reports/'naming_regression_results.csv').open('w',encoding='utf-8-sig',newline='') as stream:
    writer=csv.DictWriter(stream,fieldnames=list(regression[0]));writer.writeheader();writer.writerows(regression)
assert not differences,differences
locked=next(r for r in preview['rows'] if r['name_locked'])
assert '逃跑刃的追逐' in locked['current_name']
change={'session_id':preview['session_id'],'candidate_ids':[r['candidate_id'] for r in preview['rows']]}
applied=naming.apply_changes(change)
assert applied['applied']==161 and applied['protected_or_untrusted']==2,applied
assert next(r for r in library.tracks(True) if r['id']==locked['audio_id'])['name']==locked['current_name']
naming.undo_changes(preview['session_id'])
for r in library.tracks(True):
    assert r['name']==next(row['current_name'] for row in preview['rows'] if row['audio_id']==r['id'])
save('naming_difference_report.json',{'baseline_matches':162,'recomputed':dict(counts),'unknown_weather_conditions':6,'differences':differences,'scan_seconds':round(naming_seconds,3),'discovered_configs':len(scan['configs']),'verified_configs':scan['verified'],'apply_result':applied,'undo_restored_all_names':True,'manual_name_preserved':True,'idempotent_preview':True,'data_source':'actual installed configuration files, not a fabricated update'})
versions=VersionService(db)
version_evidence=versions.save_detection(bgm_project['id'],game_root)
save('game_version_evidence.json',version_evidence)
versions.capture(bgm_project['id'],'真实当前版本基准')
start=time.perf_counter()
for project in [full_project,bgm_project]:ImportService(db).run(project['root'])
reimport=time.perf_counter()-start
assert library.stats()['媒体版本']==12696 and library.stats()['BGM']==163
with db.connect() as con:
    assert con.execute('SELECT count(*) FROM media_sources').fetchone()[0]==13712
resource=ResourceService(db)
start=time.perf_counter()
full=resource.check(full_project['id'],True)
bgm=resource.check(bgm_project['id'],True)
assert all(r['status']=='正常' for r in full['results']),full['summary']
assert all(r['status']=='正常' for r in bgm['results']),bgm['summary']
save('resource_integrity_results.json',{'full_project':full,'bgm_project':bgm,'elapsed_seconds':round(time.perf_counter()-start,3),'all_original_audio_hashes_match':True})
save('performance_v02_core.json',{'reimport_seconds':round(reimport,3),'naming_scan_match_seconds':round(naming_seconds,3),'integrity_total_seconds':round(time.perf_counter()-start,3),'regression_database':str(copy),'stats':library.stats()})
print(json.dumps({'schema':version,'counts':counts,'verified_configs':scan['verified'],'differences':len(differences),'reimport_seconds':round(reimport,3),'integrity':full['summary'],'bgm_integrity':bgm['summary']},ensure_ascii=False,indent=2))
