import sqlite3
import pytest
from hoyo_audio_studio.infrastructure.database.database import Database,SCHEMA
from hoyo_audio_studio.infrastructure.database import migrations


def v1_fixture(path):
    with sqlite3.connect(path) as con:
        con.executescript(SCHEMA)
        con.execute("INSERT INTO library_projects(id,game_id,root,kind) VALUES(1,'nexus_anima','old','bgm')")
        con.execute("INSERT INTO audio_files(id,project_id,path) VALUES(1,1,'manual.wav')")
        con.execute("INSERT INTO bgm_tracks(audio_id,display_name,original_name,user_override) VALUES(1,'剧情 ___ 逃跑刃的追逐','Story_test','逃跑刃的追逐')")
        con.execute('INSERT INTO favorites VALUES(1)')
        con.execute('INSERT INTO playback_history(audio_id) VALUES(1)')


def test_migration_backup_and_preservation(tmp_path):
    path=tmp_path/'v1.sqlite3'
    v1_fixture(path)
    database=Database(path)
    backups=list(tmp_path.glob('*.bak'))
    assert len(backups)==2
    with sqlite3.connect(next(p for p in backups if '.v1-' in p.name)) as con:
        assert con.execute('PRAGMA user_version').fetchone()[0]==1
    with database.connect() as con:
        assert con.execute('PRAGMA user_version').fetchone()[0]==3
        row=con.execute('SELECT * FROM bgm_tracks').fetchone()
        assert row['name_locked']==1 and row['display_name']=='剧情 ___ 逃跑刃的追逐'
        assert row['original_name']=='Story_test'
        assert con.execute('SELECT count(*) FROM favorites').fetchone()[0]==1
        assert con.execute('SELECT count(*) FROM playback_history').fetchone()[0]==1
    Database(path)
    assert len(list(tmp_path.glob('*.bak')))==2


def test_migration_failure_rolls_back(tmp_path,monkeypatch):
    path=tmp_path/'v1.sqlite3'
    v1_fixture(path)
    monkeypatch.setattr(migrations,'MIGRATION_2',migrations.MIGRATION_2+'\nINVALID SQL;')
    with pytest.raises(sqlite3.OperationalError):
        Database(path)
    with sqlite3.connect(path) as con:
        assert con.execute('PRAGMA user_version').fetchone()[0]==1
        assert 'name_locked' not in [r[1] for r in con.execute('PRAGMA table_info(bgm_tracks)')]
        assert con.execute('SELECT display_name FROM bgm_tracks').fetchone()[0]=='剧情 ___ 逃跑刃的追逐'
