from PySide6.QtCore import QAbstractTableModel, QModelIndex, Qt, QSortFilterProxyModel


class AudioTableModel(QAbstractTableModel):
    def __init__(self, bgm=False, parent=None):
        super().__init__(parent)
        self.rows = []
        self.search_text=[]
        self.columns = [('name', '音乐名称' if bgm else 'Media ID'), ('category', '类别'), ('duration', '时长'), ('codec', '编码'), ('sample_rate', '采样率'), ('channels', '声道'), ('size', '文件大小'), ('favorite', '收藏')] if bgm else [('media_id', 'Media ID'), ('duration', '时长'), ('codec', '编码'), ('language', '语言'), ('source_pck', '来源 PCK'), ('bank_id', 'Bank ID'), ('sample_rate', '采样率'), ('channels', '声道'), ('size', 'WAV 大小')]
        if bgm:
            self.columns.insert(2, ('naming_status', '命名状态'))
            self.columns.insert(3, ('name_locked', '人工锁定'))
        self.columns.append(('available', '文件可用'))

    def replace(self, rows):
        self.beginResetModel()
        self.rows = rows
        self.search_text=[' '.join(str(row.get(k) or '') for k in ('name','media_id','original_name','event_ids','source_pck')).casefold() for row in rows]
        self.endResetModel()

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.rows)

    def columnCount(self, parent=QModelIndex()):
        return len(self.columns)

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        if not index.isValid():
            return None
        row = self.rows[index.row()]
        key = self.columns[index.column()][0]
        value = row.get(key)
        if role == Qt.ItemDataRole.UserRole:
            return value
        if role == Qt.ItemDataRole.ToolTipRole:
            return str(value or row['path'])
        if role == Qt.ItemDataRole.DisplayRole:
            if key == 'duration':
                return f'{int(value or 0) // 60}:{int(value or 0) % 60:02}'
            if key == 'size':
                return f'{(value or 0) / 1048576:.1f} MB'
            if key == 'favorite':
                return '★' if value else ''
            if key in ['name_locked', 'available']:
                return '是' if value else '否'
            return str(value or '')
        return None

    def headerData(self, section, orientation, role=Qt.ItemDataRole.DisplayRole):
        if orientation == Qt.Orientation.Horizontal and role == Qt.ItemDataRole.DisplayRole:
            return self.columns[section][1]
        return super().headerData(section, orientation, role)


class AudioFilterModel(QSortFilterProxyModel):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.search = ''
        self.filters = {}
        self.setSortRole(Qt.ItemDataRole.UserRole)

    def apply(self, search, **filters):
        self.beginFilterChange()
        self.search = search.casefold()
        self.filters = {k: v for k, v in filters.items() if v}
        self.endFilterChange()

    def filterAcceptsRow(self, row, parent):
        data = self.sourceModel().rows[row]
        if any(str(value) not in str(data.get(key, '')) for key, value in self.filters.items()):
            return False
        return self.search in self.sourceModel().search_text[row]

    def lessThan(self,left,right):
        model=self.sourceModel()
        key=model.columns[left.column()][0]
        a,b=model.rows[left.row()].get(key),model.rows[right.row()].get(key)
        if isinstance(a,(int,float)) and isinstance(b,(int,float)):
            return a<b
        return str(a or '').casefold()<str(b or '').casefold()
