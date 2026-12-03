import json
from PySide6.QtWidgets import QVBoxLayout
from qfluentwidgets import CardWidget, SubtitleLabel, TextEdit


class MetadataPanel(CardWidget):
    def __init__(self, library, parent=None):
        super().__init__(parent)
        self.library = library
        self.setMinimumWidth(240)
        self.setMaximumWidth(430)
        layout = QVBoxLayout(self)
        layout.addWidget(SubtitleLabel('资源详情'))
        self.text = TextEdit()
        self.text.setReadOnly(True)
        self.text.setPlainText('选中音乐后显示音频参数、来源和命名证据。')
        layout.addWidget(self.text)

    def show_track(self, track):
        from pathlib import Path
        labels = {'name': '当前名称', 'original_name': '内部音乐状态', 'category': '类别', 'duration': '时长 / 秒', 'sample_rate': '采样率', 'channels': '声道', 'size': '字节', 'codec': '源编码', 'naming_status': '命名状态', 'user_override': '人工命名记录', 'media_id': 'Media ID', 'media_ids': '关联 Media IDs', 'event_ids': 'Event IDs', 'source_pck': '来源 PCK', 'language': '语言', 'bank_id': 'Bank IDs', 'sha256': 'WAV SHA256', 'payload_sha256': 'WEM SHA256', 'path': 'WAV 路径', 'wem_path': 'WEM 路径', 'decode_status': '解码状态'}
        text = '\n\n'.join(f'{label}\n{track.get(key) or "—"}' for key, label in labels.items())
        text += '\n\n文件当前存在：' + ('是' if Path(track['path']).is_file() else '否')
        evidence = self.library.evidence(track['id'])
        if evidence:
            text += '\n\n命名证据（内部状态匹配，不是官方曲名）\n' + json.dumps(evidence, ensure_ascii=False, indent=2)
        text += f"\n\n自动生成名称\n{track.get('auto_generated_name') or '—'}\n\n匹配状态\n{track.get('match_status') or '—'}\n\n人工锁定\n{'是' if track.get('name_locked') else '否'}"
        self.text.setPlainText(text)
