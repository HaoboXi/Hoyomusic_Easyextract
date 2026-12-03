"""Opt-in packaged integration diagnostics using caller-supplied resources."""
import json
import time
from pathlib import Path
from PySide6.QtCore import QTimer,QEventLoop
from PySide6.QtWidgets import QApplication


def run_validation(window,spec):
    report={'version':'0.2.0','started_at':time.time(),'status':'running'}
    report_path=Path(spec['report_path'])
    report_path.parent.mkdir(parents=True,exist_ok=True)
    screenshots=Path(spec['screenshot_dir'])
    screenshots.mkdir(parents=True,exist_ok=True)

    def write():
        report_path.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')

    def fail(error):
        report.update(status='failed',error=str(error))
        write()
        window.validation_status=1
        window.close()

    def work(progress,cancel):
        imports=[]
        for root in spec['import_paths']:
            imports.append(window.importer.run(root,progress,cancel))
        project=next(p for p in window.library.projects() if p['kind']=='bgm')
        scan=window.naming.service.scan(project['id'],spec['game_root'],progress,cancel)
        preview=window.naming.service.generate_name_candidates(project['id'],progress,cancel)
        from .version_service import VersionService
        VersionService(window.db).save_detection(project['id'],spec['game_root'],cancel)
        VersionService(window.db).capture(project['id'],'打包版真实业务验证')
        from .resource_service import ResourceService
        quick=ResourceService(window.db).check(project['id'],False,progress,cancel)
        return {'imports':imports,'scan':scan,'preview':preview,'project_id':project['id'],'quick':quick}

    def screenshot(name):
        loop=QEventLoop()
        QTimer.singleShot(300,loop.quit)
        loop.exec()
        window.grab().save(str(screenshots/name))

    def after_work(result):
        try:
            from collections import Counter
            window.refresh()
            window.resources.project.setCurrentIndex(window.resources.project.findData(result['project_id']))
            window.resources.show_report(result['quick'])
            report['quick_integrity_summary']=result['quick']['summary']
            project_index=window.naming.project.findData(result['project_id'])
            window.naming.project.setCurrentIndex(project_index)
            window.naming.set_preview(result['preview'])
            window.navigate('naming')
            window.naming.table.selectRow(0)
            QApplication.processEvents()
            screenshot('智能命名工作台.png')
            screenshot('命名证据详情.png')
            report['naming_counts']=dict(Counter(r['match_status'] for r in result['preview']['rows']))
            report['verified_configs']=result['scan']['verified']
            report['stats']=window.library.stats()
            with window.db.connect() as con:
                report['schema_version']=con.execute('PRAGMA user_version').fetchone()[0]
            report['migration_backups']=[str(p) for p in window.db.path.parent.glob('*.v1-*.bak')]
            for key,expected in spec.get('expected_stats',{}).items():
                assert report['stats'][key]==expected,(key,report['stats'][key],expected)
            track=min(window.bgm.model.rows,key=lambda r:abs(r['duration']-60))
            window.playback.output.setVolume(0)
            window.playback.play(track,[track])
            report['imports']=result['imports']
            report['playback_track']=track['name']
            QTimer.singleShot(2200,finish)
        except Exception as exc:
            fail(exc)

    def finish():
        try:
            report['playback_position_ms']=window.playback.player.position()
            report['playback_error']=window.playback.player.errorString()
            assert report['playback_position_ms']>100 and not report['playback_error']
            report['waveform_ready']=window.audio_bar.waveform.samples is not None
            playlist=window.playlists.service.create('独立版业务验证歌单')
            tracks=window.bgm.model.rows[:3]
            window.playlists.service.add(playlist,[r['id'] for r in tracks])
            window.playlists.refresh()
            window.playlists.combo.setCurrentIndex(window.playlists.combo.findData(playlist))
            window.navigate('playlists')
            QApplication.processEvents()
            screenshot('歌单管理.png')
            window.navigate('resources')
            window.resources.set_tab('versions')
            window.resources.project.setCurrentIndex(window.resources.project.findData(next(p['id'] for p in window.library.projects() if p['kind']=='bgm')))
            window.resources.load_snapshots()
            QApplication.processEvents()
            screenshot('版本管理.png')
            window.resources.set_tab('integrity')
            QApplication.processEvents()
            screenshot('资源校验.png')
            report.update(status='completed',elapsed_seconds=round(time.time()-report['started_at'],3))
            write()
            window.validation_status=0
            window.close()
        except Exception as exc:
            fail(exc)

    window.run_job(work,result_callback=after_work)
    window.active_job.signals.failed.connect(fail)
