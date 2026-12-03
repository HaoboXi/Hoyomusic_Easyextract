"""Incremental v1 → v2 migration. All statements run in one transaction."""
MIGRATION_2 = """
ALTER TABLE library_projects ADD COLUMN name TEXT NOT NULL DEFAULT '';
ALTER TABLE library_projects ADD COLUMN game_root TEXT NOT NULL DEFAULT '';
ALTER TABLE library_projects ADD COLUMN build_version TEXT NOT NULL DEFAULT '未知';
ALTER TABLE library_projects ADD COLUMN resource_version TEXT NOT NULL DEFAULT '未知';
ALTER TABLE library_projects ADD COLUMN version_evidence TEXT NOT NULL DEFAULT '{}';
ALTER TABLE bgm_tracks ADD COLUMN original_readable_name TEXT NOT NULL DEFAULT '';
ALTER TABLE bgm_tracks ADD COLUMN auto_generated_name TEXT NOT NULL DEFAULT '';
ALTER TABLE bgm_tracks ADD COLUMN name_locked INTEGER NOT NULL DEFAULT 0;
ALTER TABLE bgm_tracks ADD COLUMN naming_rule_version TEXT NOT NULL DEFAULT '';
ALTER TABLE bgm_tracks ADD COLUMN match_status TEXT NOT NULL DEFAULT '未匹配';
UPDATE bgm_tracks SET original_readable_name=display_name,name_locked=CASE WHEN COALESCE(user_override,'')!='' THEN 1 ELSE 0 END;
UPDATE bgm_tracks SET match_status='待重新验证' WHERE naming_status='verified_internal_music_state';
CREATE TABLE naming_configs(id INTEGER PRIMARY KEY,project_id INTEGER REFERENCES library_projects(id) ON DELETE CASCADE,path TEXT,sha256 TEXT,size INTEGER,build_version TEXT,status TEXT,evidence TEXT,scanned_at TEXT DEFAULT CURRENT_TIMESTAMP,UNIQUE(project_id,path));
CREATE TABLE naming_sessions(id INTEGER PRIMARY KEY,project_id INTEGER REFERENCES library_projects(id) ON DELETE CASCADE,fingerprint TEXT NOT NULL,rule_version TEXT,status TEXT NOT NULL,created_at TEXT DEFAULT CURRENT_TIMESTAMP,applied_at TEXT,UNIQUE(project_id,fingerprint));
CREATE TABLE name_candidates(id INTEGER PRIMARY KEY,session_id INTEGER REFERENCES naming_sessions(id) ON DELETE CASCADE,track_id INTEGER REFERENCES bgm_tracks(id) ON DELETE CASCADE,data TEXT NOT NULL,applied INTEGER NOT NULL DEFAULT 0,UNIQUE(session_id,track_id));
CREATE TABLE name_history(id INTEGER PRIMARY KEY,session_id INTEGER REFERENCES naming_sessions(id) ON DELETE CASCADE,track_id INTEGER REFERENCES bgm_tracks(id) ON DELETE CASCADE,before_json TEXT NOT NULL,after_json TEXT NOT NULL,operation TEXT NOT NULL,undone INTEGER NOT NULL DEFAULT 0,created_at TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE resource_locations(id INTEGER PRIMARY KEY,project_id INTEGER REFERENCES library_projects(id) ON DELETE CASCADE,kind TEXT NOT NULL,identity TEXT NOT NULL,path TEXT NOT NULL,relative_path TEXT,expected_sha256 TEXT NOT NULL DEFAULT '',expected_size INTEGER,status TEXT NOT NULL DEFAULT '尚未完整校验',checked_level TEXT NOT NULL DEFAULT '',UNIQUE(project_id,kind,identity));
CREATE TABLE resource_integrity_runs(id INTEGER PRIMARY KEY,project_id INTEGER REFERENCES library_projects(id) ON DELETE CASCADE,level TEXT,status TEXT,created_at TEXT DEFAULT CURRENT_TIMESTAMP,finished_at TEXT);
CREATE TABLE resource_integrity_records(id INTEGER PRIMARY KEY,run_id INTEGER REFERENCES resource_integrity_runs(id) ON DELETE CASCADE,location_id INTEGER REFERENCES resource_locations(id) ON DELETE CASCADE,status TEXT,data TEXT);
CREATE TABLE resource_snapshots(id INTEGER PRIMARY KEY,project_id INTEGER REFERENCES library_projects(id) ON DELETE CASCADE,fingerprint TEXT NOT NULL,label TEXT,game_id TEXT NOT NULL,game_version TEXT,resource_version TEXT,build_version TEXT,manifest_hashes TEXT,config_hashes TEXT,rule_version TEXT,created_at TEXT DEFAULT CURRENT_TIMESTAMP,UNIQUE(project_id,fingerprint));
CREATE TABLE snapshot_items(snapshot_id INTEGER REFERENCES resource_snapshots(id) ON DELETE CASCADE,identity TEXT NOT NULL,kind TEXT NOT NULL,data TEXT NOT NULL,PRIMARY KEY(snapshot_id,identity));
CREATE INDEX location_project ON resource_locations(project_id,kind);
CREATE INDEX candidate_session ON name_candidates(session_id);
CREATE INDEX history_track ON name_history(track_id,id);
PRAGMA user_version=2;
"""


def execute_statements(con, script):
    import sqlite3
    statement = ''
    for line in script.splitlines():
        statement += line + '\n'
        if sqlite3.complete_statement(statement):
            con.execute(statement)
            statement = ''
    if statement.strip():
        raise ValueError('Incomplete migration statement')
