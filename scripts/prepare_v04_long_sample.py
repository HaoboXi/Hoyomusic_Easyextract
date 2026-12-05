import json,shutil
from pathlib import Path
from hoyo_audio_studio.infrastructure.process.windows_paths import fs_path
from hoyo_audio_studio.extraction.storage import dump
old=json.load(open('reports/full_extraction_plan.json',encoding='utf-8'));small=json.load(open('artifacts/v03-source-spec.json',encoding='utf-8'))
base=Path('artifacts/v04-long-input').resolve()/('Unicode_音楽 & 测试_'+'a'*75)/('nested_'+'b'*85)/('deep_'+'c'*50)
game=fs_path(base/'Game');data=game/'NexusAnima_Data'
(data/'StreamingAssets/Bin').mkdir(parents=True,exist_ok=True)
original=Path(old['data_root'])
for row in old['packages']:
 p=Path(row['package_path'])
 if p.name in small['package_names']:
  target=fs_path(data/p.relative_to(original));target.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(p,target)
for m in old['scan']['manifests']:
 p=Path(m['path']);target=fs_path(data/p.relative_to(original));target.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(p,target)
for p in map(Path,old['scan']['config_files']):
 target=fs_path(data/p.relative_to(original));target.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(p,target)
shutil.copy2(Path(old['game_root'])/'config.ini',game/'config.ini')
out=fs_path(Path('artifacts/v04-long-output').resolve()/('最终输出 音楽_'+'d'*95)/('deep_'+'e'*100)/'results')
spec=dict(small,game_root=str(game),output_parent=str(out),report_path=str(Path('reports/v04-source-longpath.json').resolve()),screenshot_dir=str(Path('screenshots/v0.4-source').resolve()))
dump('artifacts/v04-long-spec.json',spec)
print('input chars',len(str(game)),'output chars',len(str(out)))
