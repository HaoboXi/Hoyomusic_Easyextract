"""Start the packaged app from another directory with no Python on PATH."""
import json
import os
import subprocess
import tempfile
import time
from pathlib import Path

binary = Path('dist/run.dist/HoyoAudioStudio.exe').resolve()
if not binary.is_file():
    raise SystemExit('先运行 packaging/build.ps1')
with tempfile.TemporaryDirectory(prefix='hoyo-standalone-') as folder:
    env = os.environ.copy()
    env = {key: value for key, value in env.items() if key.upper() not in {'PATH', 'PYTHONHOME', 'PYTHONPATH'}}
    env['PATH'] = str(Path(os.environ.get('SystemRoot', r'C:\Windows')) / 'System32')
    env.pop('PYTHONHOME', None)
    env.pop('PYTHONPATH', None)
    env['HOYO_AUDIO_DATA'] = str(Path(folder) / 'userdata')
    start = time.perf_counter()
    result = subprocess.run([str(binary), '--smoke-ms', '1800'], cwd=folder, env=env, capture_output=True, timeout=60)
    seconds = time.perf_counter() - start
    created = (Path(folder) / 'userdata/library.sqlite3').is_file()
    report = {'executable': str(binary), 'exit_code': result.returncode, 'elapsed_seconds': round(seconds, 3), 'isolated_working_directory': True, 'python_removed_from_path': True, 'database_created': created, 'distribution_bytes': sum(p.stat().st_size for p in binary.parent.rglob('*') if p.is_file()), 'stderr': result.stderr.decode('utf-8', errors='replace')}
    Path('docs/standalone_results.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps(report, ensure_ascii=False, indent=2))
    if result.returncode or not created:
        raise SystemExit(1)
