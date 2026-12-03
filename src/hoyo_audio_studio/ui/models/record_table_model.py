import json
from PySide6.QtCore import QAbstractTableModel, QModelIndex, Qt


class RecordTableModel(QAbstractTableModel):
    def __init__(self, columns, parent=None, check_key=None, edit_key=None):
        super().__init__(parent)
        self.columns, self.rows = columns, []
        self.check_key, self.edit_key = check_key, edit_key

    def replace(self, rows):
        self.beginResetModel()
        self.rows = rows
        self.endResetModel()

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.rows)

    def columnCount(self, parent=QModelIndex()):
        return len(self.columns)

    def headerData(self, section, orientation, role=Qt.ItemDataRole.DisplayRole):
        if orientation == Qt.Orientation.Horizontal and role == Qt.ItemDataRole.DisplayRole:
            return self.columns[section][1]

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        if not index.isValid():
            return None
        key = self.columns[index.column()][0]
        value = self.rows[index.row()].get(key, '')
        if role==Qt.ItemDataRole.ToolTipRole and key=='status':
            row=self.rows[index.row()]
            return str(value)+'\n'+str(row.get('error') or row.get('note') or '')
        if role == Qt.ItemDataRole.CheckStateRole and key == self.check_key:
            return Qt.CheckState.Checked if value else Qt.CheckState.Unchecked
        if role in [Qt.ItemDataRole.DisplayRole, Qt.ItemDataRole.EditRole, Qt.ItemDataRole.ToolTipRole]:
            if key=='duration' and isinstance(value,(int,float)):
                seconds=int(value)
                return f'{seconds//60}:{seconds%60:02}'
            if key == self.check_key:
                return ''
            if isinstance(value, bool):
                return '是' if value else '否'
            if isinstance(value, (list, dict)):
                return json.dumps(value, ensure_ascii=False)
            return str(value if value is not None else '')
        if role == Qt.ItemDataRole.UserRole:
            return value

    def flags(self, index):
        flags = super().flags(index)
        if index.isValid():
            key = self.columns[index.column()][0]
            if key == self.check_key:
                flags |= Qt.ItemFlag.ItemIsUserCheckable
            if key == self.edit_key:
                flags |= Qt.ItemFlag.ItemIsEditable
        return flags

    def setData(self, index, value, role=Qt.ItemDataRole.EditRole):
        key = self.columns[index.column()][0]
        if key == self.check_key and role == Qt.ItemDataRole.CheckStateRole:
            self.rows[index.row()][key] = value == Qt.CheckState.Checked.value or value == Qt.CheckState.Checked
        elif key == self.edit_key and role == Qt.ItemDataRole.EditRole and str(value).strip():
            self.rows[index.row()][key] = str(value).strip()
        else:
            return False
        self.dataChanged.emit(index, index, [role])
        return True
