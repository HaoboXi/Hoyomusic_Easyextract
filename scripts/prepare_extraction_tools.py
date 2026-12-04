"""Prepare verified local tools and an isolated CPython runtime; no game writes."""
import json
import shutil
import sys
from pathlib import Path

root=Path(__file__).resolve().parents[1]
reference=Path(r'E:\NexusAnima_AnimeStudio_Debug\wwise_extract\tools')
for name,source in [('audscan',reference/'audscan/audscan-v0.1.0'),('vgmstream',reference/'vgmstream')]:
    target=root/'tools/bin'/name
    target.mkdir(parents=True,exist_ok=True)
    for path in source.iterdir():
        if path.is_file() and path.name!='audscan-gui.exe':shutil.copy2(path,target/path.name)
    if (source/'licenses').is_dir():shutil.copytree(source/'licenses',target/'licenses',dirs_exist_ok=True)
runtime=root/'tools/runtime'
runtime.mkdir(parents=True,exist_ok=True)
base=Path(sys.base_prefix)
for name in ['python.exe','python3.dll','python312.dll','vcruntime140.dll','vcruntime140_1.dll','LICENSE.txt']:
    if (base/name).exists():shutil.copy2(base/name,runtime/name)
shutil.copytree(base/'DLLs',runtime/'DLLs',dirs_exist_ok=True)
shutil.copytree(base/'Lib',runtime/'Lib',dirs_exist_ok=True,ignore=shutil.ignore_patterns('site-packages','test','tests','__pycache__','idlelib','tkinter','ensurepip','venv'))
(runtime/'python312._pth').write_text('.\nLib\nDLLs\n',encoding='utf-8')
# Not copied into distribution: wwiser has no explicit redistribution license.
(root/'tools/local-tools.json').write_text(json.dumps({'wwiser':str(reference/'wwiser/wwiser.py')},indent=2),encoding='utf-8')
print('Prepared audscan, vgmstream, isolated Python; wwiser remains explicitly configured external source.')
