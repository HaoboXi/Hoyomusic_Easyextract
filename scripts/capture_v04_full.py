"""Capture real read-only views of the isolated full-extraction library."""
import json,os,sys
from pathlib import Path
from PySide6.QtCore import QTimer,QLocale
from PySide6.QtGui import QFont
from PySide6.QtWidgets import QApplication
from qfluentwidgets import Theme,setTheme,FluentTranslator
from hoyo_audio_studio.config import AppPaths
from hoyo_audio_studio.infrastructure.database.database import Database
from hoyo_audio_studio.ui.main_window import MainWindow
from hoyo_audio_studio.extraction.storage import load
ROOT=Path(__file__).resolve().parents[1]
paths=AppPaths(ROOT/'artifacts/v04-full-user');paths.ensure()
app=QApplication([]);app.setFont(QFont('Microsoft YaHei UI',10));translator=FluentTranslator(QLocale(QLocale.Language.Chinese,QLocale.Country.China));app.installTranslator(translator);setTheme(Theme.DARK)
db=Database(paths.database);window=MainWindow(db,paths);window.show()
summary=load(ROOT/'reports/full_extraction_summary.json');plan=load(ROOT/'reports/v04_full_extraction_plan.json')
screens=ROOT/'screenshots/v0.4-full';screens.mkdir(parents=True,exist_ok=True)
page=window.extraction

def extraction():
 window.navigate('extraction');page.game.setText(plan['game_root']);page.output.setText(plan['output_parent']);page.scan_result=plan['scan']
 page.packages_model.replace([dict(p,name=Path(p['package_path']).name,selected=True) for p in plan['packages']])
 page.summary.setText('实际全量范围：15 个已安装 PCK；外语未安装包单列 MISSING。只读查看任务状态。')
 page.details.setPlainText(page.plan_text(plan))
 with db.connect() as con:
  stage=con.execute('SELECT * FROM extraction_stages WHERE job_id=? ORDER BY rowid DESC LIMIT 1',(summary.get('job_id',summary.get('result',{}).get('job_id')),)).fetchone()
  if stage:
   page.stage_label.setText(f"{stage['stage_id']} · {stage['completed']}/{stage['total']}");page.progress.setRange(0,max(1,stage['total']));page.progress.setValue(stage['completed'])
 log_path=ROOT/'artifacts/v04-full-resume.log' if (ROOT/'artifacts/v04-full-resume.log').exists() else ROOT/'artifacts/v04-full-extraction.log'
 encoding='utf-16' if log_path.read_bytes()[:2] in (b'\xff\xfe',b'\xfe\xff') else 'utf-8'
 page.log.setPlainText(log_path.read_text(encoding=encoding,errors='replace')[-8000:])
 QTimer.singleShot(600,lambda:shot('全量任务实际进度.png',library))
def shot(name,next_step):
 window.grab().save(str(screens/name));QTimer.singleShot(100,next_step)
def library():
 if not summary.get('result'):window.close();return
 window.refresh();window.navigate(window.bgm.objectName());QTimer.singleShot(600,lambda:shot('全量BGM音乐库.png',naming))
def naming():
 result=summary['result'];pid=next(x['project_id'] for x in result['imports'] if x['kind']=='bgm')
 window.navigate('naming');window.naming.project.setCurrentIndex(window.naming.project.findData(pid));window.naming.load_saved_preview()
 QTimer.singleShot(600,lambda:shot('全量待审命名预览.png',window.close))
QTimer.singleShot(600,extraction);QTimer.singleShot(15000,window.close)
raise SystemExit(app.exec())
