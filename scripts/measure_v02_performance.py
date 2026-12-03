import argparse
import ctypes
import gc
import json
import statistics
import time
from pathlib import Path
from PySide6.QtCore import QEventLoop,QTimer
from PySide6.QtWidgets import QApplication
from qfluentwidgets import Theme,setTheme
from hoyo_audio_studio.config import AppPaths
from hoyo_audio_studio.infrastructure.database.database import Database
from hoyo_audio_studio.application.import_service import ImportService
from hoyo_audio_studio.ui.main_window import MainWindow

parser=argparse.ArgumentParser()
parser.add_argument('--data-dir',default='artifacts/performance-v02')
args=parser.parse_args()
paths=AppPaths(Path(args.data_dir))
paths.ensure()
database=Database(paths.database)
roots=[r'E:\NexusAnima_AnimeStudio_Debug\wwise_extract_v2',r'E:\NexusAnima_AnimeStudio_Debug\bgm_scene_named']
imports=[]
for root in roots:
    start=time.perf_counter();ImportService(database).run(root);imports.append(time.perf_counter()-start)
repeated=[]
for _ in range(3):
    start=time.perf_counter()
    for root in roots:ImportService(database).run(root)
    repeated.append(time.perf_counter()-start)
app=QApplication([])
setTheme(Theme.DARK)
gc.collect()
start=time.perf_counter()
window=MainWindow(database,paths)
window.show()
loop=QEventLoop();QTimer.singleShot(350,loop.quit);loop.exec()
startup=time.perf_counter()-start
search=[]
for _ in range(5):
    window.audio.search.clear();window.audio.filter()
    start=time.perf_counter()
    window.audio.search.setText('710477505');window.audio.filter()
    search.append((time.perf_counter()-start)*1000)
assert window.audio.proxy.rowCount()==2
from ctypes import wintypes
class MemoryCounters(ctypes.Structure):
    _fields_=[('cb',wintypes.DWORD),('PageFaultCount',wintypes.DWORD)]+[(name,ctypes.c_size_t) for name in ['PeakWorkingSetSize','WorkingSetSize','QuotaPeakPagedPoolUsage','QuotaPagedPoolUsage','QuotaPeakNonPagedPoolUsage','QuotaNonPagedPoolUsage','PagefileUsage','PeakPagefileUsage']]
info=MemoryCounters();info.cb=ctypes.sizeof(info)
kernel=ctypes.WinDLL('kernel32');kernel.GetCurrentProcess.restype=wintypes.HANDLE
memory=ctypes.WinDLL('psapi').GetProcessMemoryInfo
memory.argtypes=[wintypes.HANDLE,ctypes.POINTER(MemoryCounters),wintypes.DWORD]
memory(kernel.GetCurrentProcess(),ctypes.byref(info),info.cb)
current={'full_first_import_seconds':imports[0],'bgm_first_import_seconds':imports[1],'reimport_seconds':statistics.median(repeated),'search_ms':statistics.median(search),'window_create_show_seconds':startup,'working_set_mb':info.WorkingSetSize/1048576}
baseline={'full_first_import_seconds':2.322,'bgm_first_import_seconds':.500,'reimport_seconds':1.015,'search_ms':25.42,'window_create_show_seconds':1.913,'working_set_mb':231.6}
rows={key:{'v01':baseline[key],'v02':round(value,3),'change_percent':round((value/baseline[key]-1)*100,2),'over_25_percent':value>baseline[key]*1.25} for key,value in current.items()}
report={'metrics':rows,'samples':{'reimport_seconds':repeated,'search_ms':search},'investigation':'V0.2 imports now build composite-identity resource snapshots in the same transaction. Snapshot source rows are prefetched in one query and unchanged snapshots skip item insertion. Extra bookkeeping remains visible in repeated-import time; do not claim equal import cost. GUI work remains metadata-only; configuration scans and full integrity checks run in background tasks.','measurement_limits':'Same desktop and dataset, medians for repeat/search; first import metrics require a fresh artifacts/performance-v02 database. No cross-device or physical-DPI guarantee.'}
Path('reports/performance_comparison.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
window.close()
print(json.dumps(report,ensure_ascii=False,indent=2))
