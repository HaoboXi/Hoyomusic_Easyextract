from pathlib import Path
from hoyo_audio_studio.application.export_service import ExportService,file_hash
from test_import import wav_file


def test_stable_templates_variants_and_repeat_without_suffix_growth(tmp_path):
    wav_file(tmp_path/'one.wav');wav_file(tmp_path/'two.wav')
    tracks=[{'id':i+1,'path':str(tmp_path/name),'name':'剧情 ___ 相同译名','category':'剧情','event_ids':str(i+1)} for i,name in enumerate(['one.wav','two.wav'])]
    service=ExportService()
    first=service.run(tracks,tmp_path/'out',template=1)
    repeated=service.run(list(reversed(tracks)),tmp_path/'out',template=1)
    assert {r['exported'] for r in first}=={r['exported'] for r in repeated}
    assert len(list((tmp_path/'out').glob('*.wav')))==2
    assert all('版本' in r['exported'] for r in first)
    assert all(r['status']=='existing_identical' for r in repeated)
