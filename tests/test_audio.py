from threading import Event
import pytest
from hoyo_audio_studio.application.export_service import ExportService, file_hash, safe_name
from hoyo_audio_studio.application.import_service import Cancelled
from hoyo_audio_studio.application.waveform_service import envelope
from test_import import wav_file


def test_export_collision_and_integrity(tmp_path):
    source = tmp_path / 'source.wav'
    wav_file(source)
    track = {'path': str(source), 'category': '战斗'}
    exporter = ExportService()
    first = exporter.run([track], tmp_path / 'out', True)[0]
    second = exporter.run([track], tmp_path / 'out', True)[0]
    assert first['exported'] != second['exported']
    assert file_hash(first['exported']) == file_hash(second['exported']) == file_hash(source)
    assert safe_name('CON') == '_CON'
    event = Event()
    event.set()
    with pytest.raises(Cancelled):
        exporter.run([track], tmp_path / 'out', cancel=event)
    assert not list((tmp_path / 'out').rglob('*.partial'))


def test_waveform_uses_pcm_and_invalidates_changed_content(tmp_path):
    source = tmp_path / 'source.wav'
    wav_file(source)
    result = envelope(source, tmp_path / 'cache', buckets=32)
    assert max(result['max']) == pytest.approx(513 / 32768)
    assert result['duration'] == .1
    data = bytearray(source.read_bytes())
    data[-1] ^= 0xff
    source.write_bytes(data)
    changed = envelope(source, tmp_path / 'cache', buckets=32)
    assert result['sha256'] != changed['sha256']
    assert len(list((tmp_path / 'cache').glob('*.json'))) == 2
