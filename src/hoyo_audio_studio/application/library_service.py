import json


class LibraryService:
    def __init__(self, database):
        self.db = database

    def tracks(self, bgm=False):
        with self.db.connect() as con:
            rows = con.execute("""SELECT a.*,COALESCE(b.display_name,m.media_id) AS name,
                COALESCE(b.category,'音频') AS category,b.original_name,b.event_ids,b.naming_status,b.user_override,b.media_ids,b.name_locked,b.match_status,b.auto_generated_name,b.naming_rule_version,
                m.media_id,v.payload_sha256,COALESCE(v.codec,'PCM WAV') AS codec,
                COALESCE(s.source_pck,'') AS source_pck,COALESCE(s.language,'') AS language,
                COALESCE(s.bank_id,'') AS bank_id,COALESCE(s.wem_path,'') AS wem_path,COALESCE(s.wem_paths_json,'[]') AS wem_paths_json,
                (f.audio_id IS NOT NULL) AS favorite
                FROM audio_files a LEFT JOIN bgm_tracks b ON b.audio_id=a.id
                LEFT JOIN media_versions v ON v.id=a.version_id LEFT JOIN media_assets m ON m.id=v.asset_id
                LEFT JOIN (SELECT version_id,group_concat(DISTINCT source_pck) source_pck,group_concat(DISTINCT language) language,
                group_concat(DISTINCT bank_id) bank_id,group_concat(DISTINCT wem_path) wem_path,json_group_array(DISTINCT wem_path) wem_paths_json FROM media_sources GROUP BY version_id) s ON s.version_id=v.id
                LEFT JOIN favorites f ON f.audio_id=a.id WHERE """ + ("b.id IS NOT NULL" if bgm else "a.version_id IS NOT NULL") + " ORDER BY a.id").fetchall()
        return [dict(r) for r in rows]

    def evidence(self, audio_id):
        with self.db.connect() as con:
            rows = con.execute("SELECT e.data FROM name_evidence e JOIN bgm_tracks b ON e.track_id=b.id WHERE b.audio_id=?", (audio_id,)).fetchall()
        return [json.loads(r[0]) for r in rows]

    def scan_availability(self, progress=lambda *a: None, cancel=None):
        from pathlib import Path
        from .import_service import checkpoint
        with self.db.connect() as con:
            rows = con.execute('SELECT id,path FROM audio_files').fetchall()
        results = []
        for i, row in enumerate(rows):
            checkpoint(cancel)
            results.append((int(Path(row['path']).is_file()), row['id']))
            if i % 100 == 0:
                progress(i, len(rows), '检查失效音频引用')
        with self.db.connect() as con:
            con.executemany('UPDATE audio_files SET available=? WHERE id=?', results)
        return {'missing': sum(not r[0] for r in results), 'checked': len(results)}

    def stats(self):
        queries = {"项目": "SELECT count(*) FROM library_projects", "PCK": "SELECT count(*) FROM packages", "BNK": "SELECT count(*) FROM banks", "媒体版本": "SELECT count(*) FROM media_versions", "BGM": "SELECT count(*) FROM bgm_tracks", "已匹配内部状态": "SELECT count(*) FROM bgm_tracks WHERE naming_status='verified_internal_music_state'", "未确认": "SELECT count(*) FROM bgm_tracks WHERE naming_status IN ('unresolved','filename_only')", "WAV 字节": "SELECT COALESCE(sum(size),0) FROM audio_files WHERE version_id IS NOT NULL", "最近导入 UTC": "SELECT max(imported_at) FROM library_projects"}
        with self.db.connect() as con:
            result = {k: con.execute(q).fetchone()[0] for k, q in queries.items()}
            result["最近播放"] = [r[0] for r in con.execute("SELECT COALESCE(b.display_name,a.path) FROM playback_history h JOIN audio_files a ON h.audio_id=a.id LEFT JOIN bgm_tracks b ON b.audio_id=a.id ORDER BY h.id DESC LIMIT 5")]
        return result

    def projects(self):
        with self.db.connect() as con:
            return [dict(r) for r in con.execute("SELECT * FROM library_projects")]

    def remove_project(self, project_id):
        with self.db.connect() as con:
            con.execute("DELETE FROM library_projects WHERE id=?", (project_id,))

    def favorite(self, audio_id):
        with self.db.connect() as con:
            if con.execute("SELECT 1 FROM favorites WHERE audio_id=?", (audio_id,)).fetchone():
                con.execute("DELETE FROM favorites WHERE audio_id=?", (audio_id,))
            else:
                con.execute("INSERT INTO favorites VALUES(?)", (audio_id,))
