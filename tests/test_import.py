import csv
import wave
from threading import Event
import pytest
from hoyo_audio_studio.application.import_service import ImportService, Cancelled
from hoyo_audio_studio.application.library_service import LibraryService


def write_csv(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('w', encoding='utf-8-sig', newline='') as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)


def wav_file(path):
    with wave.open(str(path), 'wb') as wav:
        wav.setparams((1, 2, 8000, 0, 'NONE', 'not compressed'))
        wav.writeframes(b'\x01\x02' * 800)


def test_variants_sources_and_idempotency(database, tmp_path):
    wav = tmp_path / 'sample.wav'
    wav_file(wav)
    rows = [dict(media_id='42', sha256=sha, wav_path=str(wav if sha == 'a' else tmp_path / 'missing.wav'), source_pck=pck, source_bank_id='1', language='chinese', size='16', duration_seconds='0.1', sample_rate='8000', channels='1') for sha, pck in [('a', 'one'), ('a', 'two'), ('b', 'one')]]
    write_csv(tmp_path / 'metadata/media_index.csv', rows)
    service = ImportService(database)
    service.run(tmp_path)
    service.run(tmp_path)
    with database.connect() as con:
        assert con.execute('SELECT count(*) FROM media_assets').fetchone()[0] == 1
        assert con.execute('SELECT count(*) FROM media_versions').fetchone()[0] == 2
        assert con.execute('SELECT count(*) FROM media_sources').fetchone()[0] == 3
        assert con.execute('SELECT count(*) FROM audio_files WHERE available=0').fetchone()[0] == 1
    tracks = LibraryService(database).tracks()
    assert len(tracks) == 2
    assert 'two' in tracks[0]['source_pck']


def test_manual_filename_preserved_and_cancel_rollback(database, tmp_path):
    wav_file(tmp_path / '逃跑刃的追逐.wav')
    ImportService(database).run(tmp_path)
    tracks = LibraryService(database).tracks(True)
    assert tracks[0]['name'] == '逃跑刃的追逐'
    event = Event()
    event.set()
    with pytest.raises(Cancelled):
        ImportService(database).run(tmp_path, cancel=event)
    assert len(LibraryService(database).tracks(True)) == 1
    with database.connect() as con:
        assert con.execute('SELECT status FROM import_jobs ORDER BY id DESC LIMIT 1').fetchone()[0] == 'cancelled'
    LibraryService(database).remove_project(tracks[0]['project_id'])
    assert (tmp_path / '逃跑刃的追逐.wav').exists()
    assert not LibraryService(database).tracks(True)
