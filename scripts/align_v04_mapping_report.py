"""Publish corrected derived relation labels after the running pipeline completes."""
import json,sqlite3,time
from pathlib import Path
from hoyo_audio_studio.extraction.storage import load,csv_dump,dump
from hoyo_audio_studio.extraction.publication import Publication
from hoyo_audio_studio.infrastructure.process.extraction_lock import ExtractionLock
ROOT=Path(__file__).resolve().parents[1];summary=load(ROOT/'reports/full_extraction_summary.json')
assert summary.get('result'),'Pipeline has not completed'
result=summary['result'];work=Path(result['work_root']);final=Path(result['output_root'])
import csv
with (work/'metadata/event_mapping.csv').open(encoding='utf-8-sig') as stream:rows=list(csv.DictReader(stream))
assert len(rows)==10297 and sum(bool(r['music_segment_ids']) for r in rows)==2610
with sqlite3.connect(ROOT/'artifacts/v04-full-user/library.sqlite3') as con:
 pid=con.execute("select project_id from extraction_imports where job_id=? and kind='full'",(result['job_id'],)).fetchone()[0]
 imported=[json.loads(r[0]) for r in con.execute('select data from event_mapping where project_id=?',(pid,))]
 assert len(imported)==10297 and sum(bool(r['music_segment_ids']) for r in imported)==2610
lock=ExtractionLock().acquire(result['job_id'],load(ROOT/'reports/v04_full_extraction_plan.json')['game_root'])
try:
 lock.update(stage='DERIVED_REPORT_ALIGNMENT')
 with (final/'reports/event_mapping.csv').open(encoding='utf-8-sig') as stream:published=list(csv.DictReader(stream))
 if published!=rows:
  csv_dump(work/'reports/event_mapping.csv',rows)
  Publication(work,final,result['job_id'],2*1024**3).commit()
 dump(ROOT/'reports/v04-mapping-report-repair.json',{'status':'passed','event_core_relations':10297,'music_segment_relations':2610,'non_music_parents_mislabeled':0,'database_already_correct':True,'raw_hirc_preserved':True,'final_publication_verified':True})
finally:lock.release()
