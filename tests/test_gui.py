from PySide6.QtCore import Qt
from qfluentwidgets import Theme, setTheme
from hoyo_audio_studio.config import AppPaths
from hoyo_audio_studio.ui.main_window import MainWindow
from hoyo_audio_studio.ui.models.audio_table_model import AudioTableModel, AudioFilterModel


def test_window_navigation_theme_and_shutdown(qtbot, database, tmp_path):
    paths = AppPaths(tmp_path / 'app')
    paths.ensure()
    window = MainWindow(database, paths)
    qtbot.addWidget(window)
    window.show()
    assert window.stackedWidget.mapTo(window, window.stackedWidget.rect().topLeft()).y() >= 48
    assert len(window.pages) == 11
    assert {'naming','playlists','resources'}.issubset(window.pages)
    player = window.playback.player
    window.playback.mode='随机播放'
    assert window.audio_bar.mode.currentText()=='随机播放'
    for name in window.pages:
        window.navigate(name)
        assert window.playback.player is player
    for theme in [Theme.LIGHT, Theme.DARK, Theme.AUTO]:
        setTheme(theme)
        qtbot.wait(20)
    window.resize(1100, 760)
    assert window.width() >= 1080
    window.close()


def test_export_cancel_does_not_start_job(qtbot, database, tmp_path, monkeypatch):
    import hoyo_audio_studio.ui.main_window as module
    paths = AppPaths(tmp_path / 'app')
    paths.ensure()
    window = MainWindow(database, paths)
    qtbot.addWidget(window)
    monkeypatch.setattr(module.QFileDialog, 'getExistingDirectory', lambda *args: str(tmp_path))
    monkeypatch.setattr(module.MessageBox, 'exec', lambda self: 0)
    window.choose_export([{'id': 1}])
    assert window.active_job is None
    window.close()


def test_numeric_sort_and_search(qapp):
    model = AudioTableModel()
    model.replace([{'media_id': '123', 'name': 'one', 'duration': 100, 'path': 'a'}, {'media_id': '456', 'name': 'two', 'duration': 20, 'path': 'b'}])
    proxy = AudioFilterModel()
    proxy.setSourceModel(model)
    proxy.sort(1, Qt.SortOrder.AscendingOrder)
    assert proxy.data(proxy.index(0, 0)) == '456'
    proxy.apply('123')
    assert proxy.rowCount() == 1
