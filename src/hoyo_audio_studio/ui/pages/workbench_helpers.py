from PySide6.QtWidgets import QAbstractItemView
from qfluentwidgets import MessageBox, LineEdit, TableView


def safe_call(parent, callback):
    try:
        return callback()
    except Exception as exc:
        from qfluentwidgets import InfoBar
        InfoBar.error('操作未完成', str(exc), parent=parent.window(), duration=6500)


def ask_text(parent, title, text=''):
    dialog = MessageBox(title, '名称只保存到本地数据库，不改动源音频。', parent.window())
    edit = LineEdit(dialog)
    edit.setText(text)
    edit.setMinimumWidth(300)
    dialog.textLayout.addWidget(edit)
    return edit.text().strip() if dialog.exec() else None


def confirmed(parent, title, text):
    return bool(MessageBox(title, text, parent.window()).exec())


def table_for(model):
    table = TableView()
    table.setModel(model)
    table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
    table.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
    table.setBorderVisible(True)
    table.setBorderRadius(8)
    table.verticalHeader().hide()
    return table


def selected_rows(table, model):
    return [model.rows[index.row()] for index in table.selectionModel().selectedRows()]


def populate_projects(combo, library, bgm_only=False):
    current = combo.currentData()
    combo.blockSignals(True)
    combo.clear()
    for project in library.projects():
        if not bgm_only or project['kind'] == 'bgm':
            combo.addItem(project['name'] or project['root'], userData=project['id'])
    combo.setCurrentIndex(max(0, combo.findData(current)))
    combo.blockSignals(False)
