"""Integrity and relocation never mutate source audio or its identity baseline."""
import json
import struct
from collections import Counter
from pathlib import Path
from hoyo_audio_studio.application.export_service import file_hash
from hoyo_audio_studio.application.import_service import checkpoint
from hoyo_audio_studio.application.naming_service import encoded


def wav_structure(path):
    size = path.stat().st_size
    with path.open('rb') as stream:
        head = stream.read(12)
        if len(head) != 12 or head[:4] != b'RIFF' or head[8:] != b'WAVE':
            raise ValueError('无效的 PCM WAV RIFF 文件头')
        declared = struct.unpack_from('<I', head, 4)[0] + 8
        if declared > size:
            raise ValueError('RIFF 声明范围超过文件末尾')
        position, block, data_bytes = 12, None, None
        while position + 8 <= declared:
            stream.seek(position)
            tag, length = struct.unpack('<4sI', stream.read(8))
            if position + 8 + length > min(size, declared):
                raise ValueError('WAV 数据块越界或 PCM 数据被截断')
            if tag == b'fmt ':
                data = stream.read(min(length, 40))
                if len(data) < 16:
                    raise ValueError('fmt 数据不足')
                encoding, channels, rate, byte_rate, block, bits = struct.unpack('<HHIIHH', data[:16])
                if encoding == 65534 and len(data) >= 40:
                    encoding = struct.unpack_from('<H', data, 24)[0]
                if encoding != 1 or not channels or not rate or bits not in [8,16,24,32] or block != channels * bits // 8 or byte_rate != block * rate:
                    raise ValueError('PCM 音频参数异常或非受支持 PCM 格式')
            elif tag == b'data':
                data_bytes = length
            position += 8 + length + (length & 1)
        if not block or data_bytes is None or not data_bytes or data_bytes % block:
            raise ValueError('PCM 数据缺失或帧边界不完整')
    return {'data_bytes': data_bytes, 'frames': data_bytes // block, 'riff_bytes': declared}


class ResourceService:
    def __init__(self, database):
        self.db = database

    def sync_locations(self, project_id, con=None):
        if con is None:
            with self.db.connect() as connection:
                return self.sync_locations(project_id, connection)
        project = con.execute('SELECT root FROM library_projects WHERE id=?', (project_id,)).fetchone()
        root = Path(project[0])
        records = []
        for r in con.execute('SELECT * FROM audio_files WHERE project_id=?', (project_id,)):
            records.append(('WAV', str(r['id']), r['path'], r['sha256'] or '', r['size']))
        for r in con.execute('SELECT s.*,v.payload_sha256,v.size FROM media_sources s JOIN media_versions v ON s.version_id=v.id JOIN media_assets m ON v.asset_id=m.id WHERE m.project_id=?', (project_id,)):
            # One unique WEM content version can have several source rows; all references remain in media_sources.
            records.append(('WEM', str(r['version_id']), r['wem_path'], r['payload_sha256'], r['size']))
        for r in con.execute('SELECT * FROM banks WHERE project_id=?', (project_id,)):
            data = json.loads(r['data'])
            records.append(('BNK', str(r['id']), data.get('unique_path') or data.get('path', ''), r['sha256'], int(data.get('size') or 0)))
        for r in con.execute('SELECT * FROM naming_configs WHERE project_id=?', (project_id,)):
            records.append(('CONFIG', str(r['id']), r['path'], r['sha256'], r['size']))
        values = []
        for kind, identity, path, sha, size in records:
            try:
                relative = str(Path(path).relative_to(root))
            except ValueError:
                relative = ''
            values.append((project_id, kind, identity, path, relative, sha, size))
        con.executemany("INSERT INTO resource_locations(project_id,kind,identity,path,relative_path,expected_sha256,expected_size) VALUES(?,?,?,?,?,?,?) ON CONFLICT(project_id,kind,identity) DO UPDATE SET path=excluded.path,relative_path=excluded.relative_path", values)

    def locations(self, project_id):
        with self.db.connect() as con:
            return [dict(r) for r in con.execute('SELECT * FROM resource_locations WHERE project_id=? ORDER BY id', (project_id,))]

    def check(self, project_id, full=False, progress=lambda *a: None, cancel=None):
        self.sync_locations(project_id)
        locations = self.locations(project_id)
        with self.db.connect() as con:
            run = con.execute("INSERT INTO resource_integrity_runs(project_id,level,status) VALUES(?,?,'running')", (project_id, 'full' if full else 'quick')).lastrowid
        results = []
        try:
            for i, row in enumerate(locations):
                checkpoint(cancel)
                result = {'location_id': row['id'], 'kind': row['kind'], 'path': row['path'], 'status': '尚未完整校验', 'level': 'full' if full else 'quick', 'expected_sha256': row['expected_sha256'], 'expected_size': row['expected_size']}
                try:
                    path = Path(row['path'])
                    if not row['path'] or not path.is_absolute():
                        result['status'] = '路径失效'
                    elif not path.is_file():
                        result['status'] = '文件缺失'
                    else:
                        result['actual_size'] = path.stat().st_size
                        if row['expected_size'] is not None and result['actual_size'] != row['expected_size']:
                            result['status'] = '内容已变化'
                        elif row['kind'] == 'WAV':
                            result['structure'] = wav_structure(path)
                            result['quick_ok'] = True
                        else:
                            result['quick_ok'] = True
                        if full:
                            result['actual_sha256'] = file_hash(path, cancel)
                            if row['expected_sha256'] and result['actual_sha256'] != row['expected_sha256']:
                                result['status'] = '内容已变化'
                            elif row['expected_sha256'] and result.get('quick_ok'):
                                result['status'] = '正常'
                            elif not row['expected_sha256']:
                                result['note'] = '无可信预期哈希，仅记录实际哈希；未建立完整性通过结论'
                except (OSError, ValueError, struct.error) as exc:
                    result['status'] = '文件结构异常'
                    result['error'] = str(exc)
                results.append(result)
                progress(i + 1, len(locations), f"{'完整' if full else '快速'}校验 {i + 1:,}/{len(locations):,} · {result['status']}")
            checkpoint(cancel)
            with self.db.connect() as con:
                for result in results:
                    con.execute('INSERT INTO resource_integrity_records(run_id,location_id,status,data) VALUES(?,?,?,?)', (run, result['location_id'], result['status'], encoded(result)))
                    con.execute('UPDATE resource_locations SET status=?,checked_level=? WHERE id=?', (result['status'], result['level'], result['location_id']))
                missing = {r['location_id'] for r in results if r['status'] in ['路径失效','文件缺失']}
                for row in locations:
                    if row['kind'] == 'WAV':
                        con.execute('UPDATE audio_files SET available=? WHERE id=?', (int(row['id'] not in missing), int(row['identity'])))
                con.execute("UPDATE resource_integrity_runs SET status='completed',finished_at=CURRENT_TIMESTAMP WHERE id=?", (run,))
            hashes = Counter(r.get('actual_sha256') for r in results if r.get('actual_sha256'))
            with self.db.connect() as con:
                conflicts = [dict(r) for r in con.execute('SELECT m.media_id,count(v.id) AS versions FROM media_assets m JOIN media_versions v ON m.id=v.asset_id WHERE m.project_id=? GROUP BY m.id HAVING count(v.id)>1', (project_id,))]
            return {'run_id': run, 'level': 'full' if full else 'quick', 'summary': dict(Counter(r['status'] for r in results)), 'duplicate_hashes': {sha: count for sha, count in hashes.items() if count > 1}, 'media_conflicts': conflicts, 'results': results}
        except Exception as exc:
            from hoyo_audio_studio.application.import_service import Cancelled
            with self.db.connect() as con:
                con.execute('UPDATE resource_integrity_runs SET status=?,finished_at=CURRENT_TIMESTAMP WHERE id=?', ('cancelled' if isinstance(exc, Cancelled) else 'failed', run))
            raise

    def preview_relocation(self, project_id, new_root, progress=lambda *a: None, cancel=None):
        self.sync_locations(project_id)
        new_root = Path(new_root).resolve()
        locations = self.locations(project_id)
        result = []
        for i, row in enumerate(locations):
            checkpoint(cancel)
            relative = row['relative_path']
            item = {'location_id': row['id'], 'kind': row['kind'], 'identity': row['identity'], 'old_path': row['path'], 'status': '未找到'}
            if relative:
                target = (new_root/relative).resolve()
                if not target.is_relative_to(new_root):
                    raise ValueError('相对路径越出新的资源目录')
                item['new_path'] = str(target)
                if target.is_file():
                    if row['expected_size'] is not None and target.stat().st_size != row['expected_size']:
                        item['status'] = '内容不一致'
                    elif not row['expected_sha256']:
                        item['status'] = '缺少可信哈希，不能自动关联'
                    elif file_hash(target, cancel) != row['expected_sha256']:
                        item['status'] = '内容不一致'
                    else:
                        item['status'] = '确认同一内容'
                        item['sha256'] = row['expected_sha256']
                        item['size'] = target.stat().st_size
            else:
                item['status'] = '项目外部资源，保留原路径'
            result.append(item)
            progress(i + 1, len(locations), f'验证搬迁身份 {i + 1}/{len(locations)}')
        return {'project_id': project_id, 'new_root': str(new_root), 'results': result, 'summary': dict(Counter(r['status'] for r in result))}

    def apply_relocation(self, preview, progress=lambda *a: None, cancel=None):
        candidates = [r for r in preview['results'] if r['status'] == '确认同一内容']
        # Recheck after user preview: reject files changed during confirmation.
        for i, row in enumerate(candidates):
            checkpoint(cancel)
            if file_hash(row['new_path'], cancel) != row['sha256']:
                raise ValueError('预览后资源发生变化，未更新数据库')
            progress(i+1,len(candidates),'再次校验关联身份')
        with self.db.connect() as con:
            con.execute('BEGIN IMMEDIATE')
            for row in candidates:
                checkpoint(cancel)
                current = con.execute('SELECT * FROM resource_locations WHERE id=?', (row['location_id'],)).fetchone()
                if not current or current['project_id'] != preview['project_id'] or current['path'] != row['old_path'] or current['expected_sha256'] != row['sha256']:
                    raise ValueError('资源关联已变化，请重新预览')
                if row['kind'] == 'WAV':
                    con.execute('UPDATE audio_files SET path=?,available=1 WHERE id=?', (row['new_path'], int(row['identity'])))
                elif row['kind'] == 'WEM':
                    con.execute('UPDATE media_sources SET wem_path=? WHERE version_id=?', (row['new_path'], int(row['identity'])))
                elif row['kind'] == 'BNK':
                    bank = con.execute('SELECT data FROM banks WHERE id=?', (int(row['identity']),)).fetchone()
                    data = json.loads(bank[0])
                    data['unique_path'] = row['new_path']
                    con.execute('UPDATE banks SET data=? WHERE id=?', (encoded(data), int(row['identity'])))
                con.execute("UPDATE resource_locations SET path=?,status='尚未完整校验',checked_level='' WHERE id=?", (row['new_path'], row['location_id']))
            for row in preview['results']:
                if row['status'] in ['未找到','内容不一致','缺少可信哈希，不能自动关联']:
                    con.execute("UPDATE resource_locations SET status='路径失效' WHERE id=?", (row['location_id'],))
                    if row['kind'] == 'WAV':
                        con.execute('UPDATE audio_files SET available=0 WHERE id=?', (int(row['identity']),))
            checkpoint(cancel)
            con.execute('UPDATE library_projects SET root=? WHERE id=?', (preview['new_root'], preview['project_id']))
        return {'relinked': len(candidates), 'summary': preview['summary']}
