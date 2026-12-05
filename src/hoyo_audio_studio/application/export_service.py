import hashlib
import json
import re
import shutil
import uuid
from collections import defaultdict
from pathlib import Path
from hoyo_audio_studio.application.import_service import checkpoint


def file_hash(path, cancel=None):
    digest = hashlib.sha256()
    from hoyo_audio_studio.infrastructure.process.windows_paths import fs_path
    with fs_path(path).open("rb") as stream:
        while chunk := stream.read(1024 * 1024):
            checkpoint(cancel)
            digest.update(chunk)
    return digest.hexdigest()


def safe_name(name):
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', '_', name).rstrip('. ')
    if name.split('.')[0].upper() in {'CON', 'PRN', 'AUX', 'NUL', *(f'COM{i}' for i in range(1, 10)), *(f'LPT{i}' for i in range(1, 10))}:
        name = '_' + name
    return name[:180] or 'audio'


class ExportService:
    def run(self, tracks, destination, categorized=False, progress=lambda *args: None, cancel=None,template=None):
        destination = Path(destination).resolve()
        destination.mkdir(parents=True, exist_ok=True)
        exported = []
        tracks=list(tracks)
        planned={}
        if template is not None:
            # Deterministic variant assignment does not depend on table selection order.
            tracks.sort(key=lambda t:(str(t.get('event_ids') or ''),str(t.get('sha256') or ''),int(t.get('id') or 0),t['path']))
            groups=defaultdict(list)
            for i,track in enumerate(tracks):
                source=Path(track['path'])
                category=track.get('category') or '未确认'
                title=(track.get('name') or source.stem).split(' ___ ',1)[-1]
                name=f'{category} ___ {title}' if template==0 else title if template in [1,2] else f"{title} [Event {track.get('event_ids') or '未知'}]" if template==3 else source.stem
                folder=destination/safe_name(category) if categorized else destination
                groups[(str(folder).casefold(),safe_name(name).casefold(),source.suffix.casefold())].append((i,safe_name(name)))
            letters='甲乙丙丁戊己庚辛壬癸'
            for group in groups.values():
                for j,(index,name) in enumerate(group):
                    planned[index]=name+(f'（版本{letters[j] if j<len(letters) else str(j+1)}）' if len(group)>1 else '')
        for i, track in enumerate(tracks):
            checkpoint(cancel)
            source = Path(track['path'])
            if not source.is_file():
                raise FileNotFoundError(f'音频文件不存在：{source}')
            folder = destination / safe_name(track['category']) if categorized else destination
            folder.mkdir(parents=True, exist_ok=True)
            name=track.get('name') or source.stem
            title=name.split(' ___ ',1)[-1]
            category=track.get('category') or '未确认'
            if template==0:
                name=f'{category} ___ {title}'
            elif template in [1,2]:
                name=title
            elif template==3:
                name=f"{title} [Event {track.get('event_ids') or '未知'}]"
            elif template==4 or template is None:
                name=source.stem
            stem = safe_name(name)
            stem=planned.get(i,stem)
            target = folder / (stem + source.suffix)
            if template is not None and target.exists():
                expected=file_hash(source,cancel)
                if file_hash(target,cancel)==expected:
                    exported.append({'source':str(source),'exported':str(target),'sha256':expected,'status':'existing_identical'})
                    progress(i+1,len(tracks),f'已存在且校验一致 {i+1}/{len(tracks)}')
                    continue
                target=folder/f'{stem} [{expected[:16]}]{source.suffix}'
                if target.exists():
                    if file_hash(target,cancel)!=expected:
                        raise FileExistsError(f'稳定导出路径已有不同内容，未覆盖：{target}')
                    exported.append({'source':str(source),'exported':str(target),'sha256':expected,'status':'existing_identical'})
                    continue
            number = 2
            while target.exists():
                target = folder / f'{stem} ({number}){source.suffix}'
                number += 1
            partial = folder / f'.hoyo-{uuid.uuid4().hex}.partial'
            try:
                with source.open('rb') as src, partial.open('xb') as dst:
                    while chunk := src.read(1024 * 1024):
                        checkpoint(cancel)
                        dst.write(chunk)
                expected = file_hash(source, cancel)
                if file_hash(partial, cancel) != expected:
                    raise ValueError(f'导出校验失败：{source.name}')
                # Windows rename fails if a concurrent writer created target.
                partial.rename(target)
            finally:
                partial.unlink(missing_ok=True)
            exported.append({'source': str(source), 'exported': str(target), 'sha256': expected})
            progress(i + 1, len(tracks), f'导出并验证 {i + 1} / {len(tracks)}')
        index = destination / f'hoyo-export-{uuid.uuid4().hex[:8]}.json'
        index.write_text(json.dumps(exported, ensure_ascii=False, indent=2), encoding='utf-8')
        return exported
