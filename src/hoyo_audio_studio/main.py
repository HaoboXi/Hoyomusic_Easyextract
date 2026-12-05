import argparse
import logging
import sys
import os
from logging.handlers import RotatingFileHandler
from PySide6.QtCore import QLocale, QTimer
from PySide6.QtGui import QFont
from PySide6.QtWidgets import QApplication
from qfluentwidgets import Theme, setTheme, setThemeColor, FluentTranslator
from hoyo_audio_studio.config import AppPaths
from hoyo_audio_studio.infrastructure.database.database import Database


def main():
    parser = argparse.ArgumentParser(description='Hoyo Audio Studio V0.4.0')
    parser.add_argument('--import-path', help='启动后在后台导入现有工程或 BGM 目录')
    parser.add_argument('--smoke-ms', type=int, help='自动关闭时间，用于打包启动测试')
    parser.add_argument('--verification-spec',help='显式运行带外部资源清单的集成验证（JSON）')
    parser.add_argument('--extraction-spec',help='显式提供小包验收 JSON，含工具、游戏和输出路径')
    parser.add_argument('--lock-spec',help='显式提供独立版锁验收 JSON')
    args = parser.parse_args()
    if args.lock_spec:
        from .application.lock_verification import run_lock_verification
        return run_lock_verification(args.lock_spec)
    paths = AppPaths.default()
    paths.ensure()
    # Native codecs write through C stderr, including in a detached Windows GUI.
    # Reserve fd 2 before SQLite opens files so those logs cannot target a reused
    # descriptor. Keep this descriptor valid for the entire process lifetime.
    native_log=paths.logs/'native-audio.log'
    if native_log.exists() and native_log.stat().st_size>2_000_000:
        try:
            native_log.replace(paths.logs/'native-audio.previous.log')
        except OSError:
            pass
    native_fd=os.open(native_log,os.O_WRONLY|os.O_CREAT|os.O_APPEND)
    if native_fd!=2:
        os.dup2(native_fd,2)
        os.close(native_fd)
    logging.basicConfig(level=logging.INFO, handlers=[RotatingFileHandler(paths.logs / 'studio.log', maxBytes=2_000_000, backupCount=3, encoding='utf-8')], format='%(asctime)s %(levelname)s %(message)s')
    app = QApplication(sys.argv[:1])
    app.setApplicationName('HoyoAudioStudio')
    app.setOrganizationName('HoyoAudioStudio')
    app.setFont(QFont('Microsoft YaHei UI', 10))
    translator = FluentTranslator(QLocale(QLocale.Language.Chinese, QLocale.Country.China))
    app.installTranslator(translator)
    database = Database(paths.database)
    setTheme({'深色': Theme.DARK, '浅色': Theme.LIGHT, '跟随系统': Theme.AUTO}.get(database.setting('theme', '深色'), Theme.DARK))
    setThemeColor('#43baa5')
    from hoyo_audio_studio.ui.main_window import MainWindow
    window = MainWindow(database, paths)
    window.show()
    if args.import_path:
        QTimer.singleShot(200, lambda: window.start_import(args.import_path))
    if args.smoke_ms:
        QTimer.singleShot(args.smoke_ms, window.close)
    if args.verification_spec:
        import json
        from pathlib import Path
        from .application.verification_runtime import run_validation
        spec=json.loads(Path(args.verification_spec).read_text(encoding='utf-8'))
        QTimer.singleShot(200,lambda:run_validation(window,spec))
    if args.extraction_spec:
        import json
        from pathlib import Path
        from .application.extraction_verification import run_extraction_validation
        spec=json.loads(Path(args.extraction_spec).read_text(encoding='utf-8-sig'))
        QTimer.singleShot(200,lambda:run_extraction_validation(window,spec))
    code=app.exec()
    return getattr(window,'validation_status',code)


if __name__ == '__main__':
    raise SystemExit(main())
