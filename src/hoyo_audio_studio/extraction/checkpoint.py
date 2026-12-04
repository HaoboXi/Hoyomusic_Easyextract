import json
from pathlib import Path
from .storage import fingerprint,dump
from hoyo_audio_studio.application.export_service import file_hash
from hoyo_audio_studio.application.import_service import checkpoint


class CheckpointStore:
    def __init__(self,database,job_id):self.db,self.job_id=database,job_id

    def get(self,stage,key,inputs,tool,parameters,cancel=None):
        signature=fingerprint(inputs)
        with self.db.connect() as con:
            row=con.execute('SELECT * FROM extraction_checkpoints WHERE job_id=? AND stage_id=? AND item_key=?',(self.job_id,stage,key)).fetchone()
            artifacts=con.execute('SELECT * FROM extraction_artifacts WHERE job_id=? AND stage_id=? AND item_key=?',(self.job_id,stage,key)).fetchall()
        if not row or row['status']!='completed' or row['input_fingerprint']!=signature or row['tool_signature']!=tool or json.loads(row['parameters'])!=parameters:return None
        for artifact in artifacts:
            checkpoint(cancel);path=Path(artifact['path'])
            if not path.is_file() or path.stat().st_size!=artifact['size'] or file_hash(path,cancel)!=artifact['sha256']:return None
        return json.loads(row['data'])

    def start(self,stage,key,inputs,tool,parameters):
        with self.db.connect() as con:
            con.execute("INSERT INTO extraction_checkpoints(job_id,stage_id,item_key,input_fingerprint,tool_signature,parameters,status,started_at) VALUES(?,?,?,?,?,?,'running',CURRENT_TIMESTAMP) ON CONFLICT(job_id,stage_id,item_key) DO UPDATE SET input_fingerprint=excluded.input_fingerprint,tool_signature=excluded.tool_signature,parameters=excluded.parameters,status='running',started_at=CURRENT_TIMESTAMP,error=''",(self.job_id,stage,key,fingerprint(inputs),tool,json.dumps(parameters)))

    def finish(self,stage,key,data,paths,cancel=None):
        artifacts=[]
        for path in dict.fromkeys(map(str,paths)):
            checkpoint(cancel);p=Path(path)
            if not p.is_file():raise FileNotFoundError(p)
            artifacts.append((self.job_id,stage,key,str(p),p.stat().st_size,file_hash(p,cancel)))
        with self.db.connect() as con:
            con.execute('DELETE FROM extraction_artifacts WHERE job_id=? AND stage_id=? AND item_key=?',(self.job_id,stage,key))
            con.executemany('INSERT INTO extraction_artifacts(job_id,stage_id,item_key,path,size,sha256) VALUES(?,?,?,?,?,?)',artifacts)
            con.execute("UPDATE extraction_checkpoints SET status='completed',data=?,finished_at=CURRENT_TIMESTAMP WHERE job_id=? AND stage_id=? AND item_key=?",(json.dumps(data,ensure_ascii=False),self.job_id,stage,key))

    def fail(self,stage,key,error):
        with self.db.connect() as con:
            con.execute("UPDATE extraction_checkpoints SET status='failed',error=?,finished_at=CURRENT_TIMESTAMP WHERE job_id=? AND stage_id=? AND item_key=?",(str(error),self.job_id,stage,key))
            con.execute('INSERT INTO extraction_errors(job_id,stage_id,item_key,kind,error) VALUES(?,?,?,?,?)',(self.job_id,stage,key,type(error).__name__,str(error)))
