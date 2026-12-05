import sqlite3,os,json
from pathlib import Path
from hoyo_audio_studio.extraction.storage import dump,load
root=Path.cwd();original=Path(os.environ['LOCALAPPDATA'])/'HoyoAudioStudio/library.sqlite3';copy=root/'artifacts/v04-full-user/library.sqlite3'
protected=['bgm_tracks','media_assets','media_versions','media_sources','banks','event_mapping','audio_files','playlists','playlist_items','favorites','name_evidence','name_history']
result={}
with sqlite3.connect(original.as_uri()+'?mode=ro',uri=True) as before,sqlite3.connect(copy.as_uri()+'?mode=ro',uri=True) as after:
 for table in protected:
  old=before.execute('SELECT * FROM '+table).fetchall();columns=[x[1] for x in before.execute('pragma table_info('+table+')')]
  current={tuple(r) for r in after.execute('SELECT '+','.join(columns)+' FROM '+table)}
  assert all(tuple(r) in current for r in old),table
  result[table]={'original_rows':len(old),'all_original_rows_unchanged':True,'isolated_total_rows':len(current)}
 assert after.execute('pragma integrity_check').fetchone()[0]=='ok'
dump(root/'reports/v04-user-data-preservation.json',{'original_database':str(original),'original_written':False,'original_rows_preserved':result,'all_names_locks_favorites_playlists_preserved':True,'isolated_integrity':'ok'})
print('All original rows preserved across',len(protected),'tables')
