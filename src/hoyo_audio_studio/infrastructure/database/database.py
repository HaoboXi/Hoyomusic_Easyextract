"""Connections belong to the calling thread; migrations are versioned."""
import json
import sqlite3
from contextlib import contextmanager, closing
from pathlib import Path

SCHEMA = """
CREATE TABLE games(id TEXT PRIMARY KEY, name TEXT NOT NULL);
INSERT INTO games VALUES('nexus_anima','Nexus Anima');
CREATE TABLE library_projects(id INTEGER PRIMARY KEY, game_id TEXT REFERENCES games(id), root TEXT UNIQUE NOT NULL, kind TEXT NOT NULL, version TEXT NOT NULL DEFAULT '未知', imported_at TEXT);
CREATE TABLE packages(id INTEGER PRIMARY KEY, project_id INTEGER REFERENCES library_projects(id) ON DELETE CASCADE, name TEXT, UNIQUE(project_id,name));
CREATE TABLE banks(id INTEGER PRIMARY KEY, project_id INTEGER REFERENCES library_projects(id) ON DELETE CASCADE, bank_id TEXT, sha256 TEXT, data TEXT, UNIQUE(project_id,bank_id,sha256));
CREATE TABLE media_assets(id INTEGER PRIMARY KEY, project_id INTEGER REFERENCES library_projects(id) ON DELETE CASCADE, media_id TEXT NOT NULL, UNIQUE(project_id,media_id));
CREATE TABLE media_versions(id INTEGER PRIMARY KEY, asset_id INTEGER REFERENCES media_assets(id) ON DELETE CASCADE, payload_sha256 TEXT NOT NULL, codec TEXT, sample_rate INTEGER, channels INTEGER, duration REAL, size INTEGER, UNIQUE(asset_id,payload_sha256));
CREATE TABLE media_sources(id INTEGER PRIMARY KEY, version_id INTEGER REFERENCES media_versions(id) ON DELETE CASCADE, source_pck TEXT, bank_id TEXT, language TEXT, wem_path TEXT, UNIQUE(version_id,source_pck,bank_id,language,wem_path));
CREATE TABLE event_mapping(id INTEGER PRIMARY KEY, project_id INTEGER REFERENCES library_projects(id) ON DELETE CASCADE, data TEXT NOT NULL, UNIQUE(project_id,data));
CREATE TABLE audio_files(id INTEGER PRIMARY KEY, project_id INTEGER REFERENCES library_projects(id) ON DELETE CASCADE, version_id INTEGER REFERENCES media_versions(id) ON DELETE CASCADE, path TEXT NOT NULL, format TEXT NOT NULL DEFAULT 'WAV', sha256 TEXT, size INTEGER, duration REAL, sample_rate INTEGER, channels INTEGER, available INTEGER, decode_status TEXT, UNIQUE(project_id,path));
CREATE TABLE bgm_tracks(id INTEGER PRIMARY KEY, audio_id INTEGER UNIQUE REFERENCES audio_files(id) ON DELETE CASCADE, display_name TEXT, original_name TEXT, category TEXT, event_ids TEXT, naming_status TEXT, user_override TEXT, media_ids TEXT);
CREATE TABLE name_evidence(id INTEGER PRIMARY KEY, track_id INTEGER REFERENCES bgm_tracks(id) ON DELETE CASCADE, source TEXT, data TEXT, UNIQUE(track_id,source));
CREATE TABLE import_jobs(id INTEGER PRIMARY KEY, root TEXT, started_at TEXT DEFAULT CURRENT_TIMESTAMP, finished_at TEXT, status TEXT, error TEXT);
CREATE TABLE favorites(audio_id INTEGER PRIMARY KEY REFERENCES audio_files(id) ON DELETE CASCADE);
CREATE TABLE playlists(id INTEGER PRIMARY KEY, name TEXT UNIQUE);
CREATE TABLE playlist_items(playlist_id INTEGER REFERENCES playlists(id) ON DELETE CASCADE, position INTEGER, audio_id INTEGER REFERENCES audio_files(id) ON DELETE CASCADE, PRIMARY KEY(playlist_id,position));
CREATE TABLE playback_history(id INTEGER PRIMARY KEY, audio_id INTEGER REFERENCES audio_files(id) ON DELETE CASCADE, played_at TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE app_settings(key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE INDEX media_id_search ON media_assets(media_id);
CREATE INDEX audio_version ON audio_files(version_id);
CREATE INDEX source_version ON media_sources(version_id);
CREATE INDEX bgm_category ON bgm_tracks(category);
PRAGMA user_version=1;
"""


class Database:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as con:
            version = con.execute("PRAGMA user_version").fetchone()[0]
            if version == 0:
                con.executescript("BEGIN;" + SCHEMA + "COMMIT;")
                version = 1
            if version == 1:
                from datetime import datetime
                import uuid
                from .migrations import MIGRATION_2, execute_statements
                backup = self.path.with_name(self.path.name + '.v1-' + datetime.now().strftime('%Y%m%d-%H%M%S') + '-' + uuid.uuid4().hex[:6] + '.bak')
                with closing(sqlite3.connect(backup)) as target:
                    con.backup(target)
                con.execute('BEGIN IMMEDIATE')
                execute_statements(con, MIGRATION_2)
                con.commit()
                version=2
            if version==2:
                from datetime import datetime
                import uuid
                from .migrations import MIGRATION_3,execute_statements
                backup=self.path.with_name(self.path.name+'.v2-'+datetime.now().strftime('%Y%m%d-%H%M%S')+'-'+uuid.uuid4().hex[:6]+'.bak')
                with closing(sqlite3.connect(backup)) as target:
                    con.backup(target)
                con.execute('BEGIN IMMEDIATE')
                execute_statements(con,MIGRATION_3)
            elif version != 3:
                raise RuntimeError(f"不支持的数据库版本：{version}")

    @contextmanager
    def connect(self):
        con = sqlite3.connect(self.path, timeout=30)
        con.row_factory = sqlite3.Row
        con.execute("PRAGMA foreign_keys=ON")
        con.execute("PRAGMA journal_mode=WAL")
        try:
            with con:
                yield con
        finally:
            con.close()

    def setting(self, key, default=None):
        with self.connect() as con:
            row = con.execute("SELECT value FROM app_settings WHERE key=?", (key,)).fetchone()
        return json.loads(row[0]) if row else default

    def set_setting(self, key, value):
        with self.connect() as con:
            con.execute("INSERT INTO app_settings VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, json.dumps(value, ensure_ascii=False)))
