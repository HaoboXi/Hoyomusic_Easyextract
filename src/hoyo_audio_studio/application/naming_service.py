"""Evidence-driven naming with previews, optimistic concurrency, and undo."""
import hashlib
import json
import mmap
import re
import uuid
from collections import defaultdict
from pathlib import Path

from hoyo_audio_studio.application.export_service import file_hash
from hoyo_audio_studio.application.import_service import checkpoint
from hoyo_audio_studio.domain.naming.hash_evidence import STRING_PATTERN, fnv, string_boundary, resolve
from hoyo_audio_studio.domain.naming.readable_rules import core_name, LETTERS

RULE_VERSION = 'nexus-fnv1-protobuf-readable/2.0'
NAME_FIELDS = ('display_name', 'original_name', 'category', 'auto_generated_name', 'user_override', 'name_locked', 'naming_status', 'match_status', 'naming_rule_version')


def encoded(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'))


def fingerprint(value):
    return hashlib.sha256(encoded(value).encode('utf-8')).hexdigest()


def data_root(game_root):
    from hoyo_audio_studio.infrastructure.process.windows_paths import fs_path
    root = fs_path(game_root).resolve()
    if (root / 'StreamingAssets/Bin').is_dir() or (root / 'PersistentAssets/Bin').is_dir():
        return root
    roots = [p for p in root.glob('*_Data') if p.is_dir()]
    if len(roots) == 1:
        return roots[0]
    raise ValueError('未识别游戏数据目录：需要 *_Data 下的 StreamingAssets/Bin 或 PersistentAssets/Bin。')


class BgmNamingService:
    def __init__(self, database):
        self.db = database

    def _tracks(self, project_id):
        with self.db.connect() as con:
            tracks = [dict(r) for r in con.execute('SELECT b.*,a.path,a.sha256 FROM bgm_tracks b JOIN audio_files a ON b.audio_id=a.id WHERE a.project_id=? ORDER BY b.id', (project_id,))]
            for track in tracks:
                rows = con.execute('SELECT data FROM name_evidence WHERE track_id=?', (track['id'],)).fetchall()
                evidence = [json.loads(r[0]) for r in rows]
                track['evidence'] = max(evidence,key=lambda ev:bool(ev.get('mapping',{}).get('state_conditions_json'))+bool(ev.get('selection',{}).get('file')),default={})
        return tracks

    def discover_configs(self, game_root, progress=lambda *a: None, cancel=None):
        root = data_root(game_root)
        files = []
        for sub in ['StreamingAssets/Bin', 'PersistentAssets/Bin']:
            for path in sorted((root / sub).rglob('*.bin')):
                checkpoint(cancel)
                if 'ConfigV2Backup' in path.parts or path.name in ['ConfigDownloadManifest.bin', 'ConfigLoadManifest.bin']:
                    continue
                rel = path.relative_to(root).parts
                build = rel[2] if rel[0] == 'PersistentAssets' and len(rel) > 3 and rel[2].isdigit() else '未知'
                files.append({'path': str(path), 'size': path.stat().st_size, 'build_version': build, 'status': '未知配置'})
        if not files:
            raise ValueError('没有发现可读取的 .bin 配置；不会尝试猜测解密。')
        for i, item in enumerate(files):
            item['sha256'] = file_hash(item['path'], cancel)
            progress(i + 1, len(files), f"发现配置 {i + 1}/{len(files)} · {Path(item['path']).name}")
        return files

    def build_state_index(self, config_files, needed=None, progress=lambda *a: None, cancel=None):
        index = defaultdict(list)
        for i, config in enumerate(config_files):
            checkpoint(cancel)
            path = Path(config['path'])
            matches = 0
            if path.stat().st_size:
                with path.open('rb') as stream, mmap.mmap(stream.fileno(), 0, access=mmap.ACCESS_READ) as data:
                    for count, match in enumerate(STRING_PATTERN.finditer(data)):
                        if count % 1024 == 0:
                            checkpoint(cancel)
                        name = match.group().decode('ascii')
                        ident = fnv(name)
                        if needed is not None and ident not in needed:
                            continue
                        boundary = string_boundary(data, match.start(), match.end())
                        if boundary:
                            index[ident].append({'id': ident, 'hash_id': ident, 'name': name, 'path': str(path), 'sha256': config['sha256'], 'offset': match.start(), 'protobuf_tag_offset': boundary[0], 'field': boundary[1], 'rule': RULE_VERSION})
                            matches += 1
            config['status'] = '已验证配置' if matches else '未知配置'
            config['matched_strings'] = matches
            progress(i + 1, len(config_files), f"验证 Protobuf 字符串 {i + 1}/{len(config_files)} · {matches} 条证据")
        if not index:
            raise ValueError('配置中未发现经 Protobuf 边界与目标 Hash ID 双重验证的音乐证据。')
        return dict(index)

    def scan(self, project_id, game_root, progress=lambda *a: None, cancel=None):
        tracks = self._tracks(project_id)
        if not tracks:
            raise ValueError('请先选择含 BGM 的项目。')
        needed = set()
        for t in tracks:
            mapping = t['evidence'].get('mapping', {})
            for pair in json.loads(mapping.get('state_conditions_json') or '[]'):
                needed.update([int(pair['group_id']), int(pair['state_id'])])
            needed.update(int(e) for e in (t.get('event_ids') or '').split(';') if e.isdigit())
        if not needed:
            raise ValueError('项目缺少 TXTP 组/状态条件；请先导入原始命名证据。')
        configs = self.discover_configs(game_root, progress, cancel)
        index = self.build_state_index(configs, needed, progress, cancel)
        checkpoint(cancel)
        with self.db.connect() as con:
            con.execute("UPDATE naming_configs SET status='本次未发现' WHERE project_id=?", (project_id,))
            for c in configs:
                rows = [row for values in index.values() for row in values if row['path'] == c['path']]
                con.execute('INSERT INTO naming_configs(project_id,path,sha256,size,build_version,status,evidence) VALUES(?,?,?,?,?,?,?) ON CONFLICT(project_id,path) DO UPDATE SET sha256=excluded.sha256,size=excluded.size,build_version=excluded.build_version,status=excluded.status,evidence=excluded.evidence,scanned_at=CURRENT_TIMESTAMP', (project_id, c['path'], c['sha256'], c['size'], c['build_version'], c['status'], encoded(rows)))
            con.execute('UPDATE library_projects SET game_root=? WHERE id=?', (str(Path(game_root).resolve()), project_id))
        return {'configs': configs, 'verified': sum(c['status'] == '已验证配置' for c in configs), 'evidence_rows': sum(map(len, index.values()))}

    def import_evidence(self, project_id, directory, progress=lambda *a: None, cancel=None):
        """Revalidate bytes and boundaries before accepting an old evidence CSV."""
        from hoyo_audio_studio.adapters.games.nexus_anima.adapter import csv_rows, json_file
        directory = Path(directory)
        rows = csv_rows(directory / 'verified_name_candidates.csv')
        expected = json_file(directory / 'source_config_sha256.json', {})
        groups = defaultdict(list)
        for row in rows:
            if row.get('source') in expected:
                groups[row['source']].append(row)
        configs = []
        for i, (source, values) in enumerate(groups.items()):
            checkpoint(cancel)
            sha = file_hash(source, cancel)
            if sha != expected[source]:
                raise ValueError(f'配置哈希与历史证据不符：{source}')
            verified = []
            with Path(source).open('rb') as stream, mmap.mmap(stream.fileno(), 0, access=mmap.ACCESS_READ) as data:
                for row in values:
                    checkpoint(cancel)
                    start = int(row['offset'])
                    name = row['name']
                    end = start + len(name.encode('utf-8'))
                    boundary = string_boundary(data, start, end)
                    if data[start:end] != name.encode('utf-8') or not boundary or fnv(name) != int(row['id']) or boundary[1] != int(row['protobuf_field']):
                        raise ValueError(f'历史证据字段校验失败：{source}:{start}')
                    verified.append({'id': int(row['id']), 'hash_id': int(row['id']), 'name': name, 'path': source, 'sha256': sha, 'offset': start, 'protobuf_tag_offset': boundary[0], 'field': boundary[1], 'rule': RULE_VERSION})
            configs.append((source, sha, Path(source).stat().st_size, verified))
            progress(i + 1, len(groups), f'重新验证历史配置证据 {i + 1}/{len(groups)}')
        if not configs:
            raise ValueError('未找到可验证的命名候选 CSV 和配置 SHA256 清单。')
        with self.db.connect() as con:
            con.execute("UPDATE naming_configs SET status='本次未发现' WHERE project_id=?",(project_id,))
            for source, sha, size, verified in configs:
                con.execute("INSERT INTO naming_configs(project_id,path,sha256,size,build_version,status,evidence) VALUES(?,?,?,?,'未知','已验证历史证据',?) ON CONFLICT(project_id,path) DO UPDATE SET sha256=excluded.sha256,size=excluded.size,status=excluded.status,evidence=excluded.evidence,scanned_at=CURRENT_TIMESTAMP", (project_id, source, sha, size, encoded(verified)))
        return {'verified': len(configs)}

    def _index(self, project_id, cancel=None):
        index = defaultdict(list)
        with self.db.connect() as con:
            configs=con.execute("SELECT path,sha256,evidence FROM naming_configs WHERE project_id=? AND status!='本次未发现'", (project_id,)).fetchall()
            for r in configs:
                if r['sha256'] and json.loads(r['evidence']) and file_hash(r['path'],cancel)!=r['sha256']:
                    raise ValueError('配置在扫描后发生变化，请重新扫描：'+r['path'])
                for row in json.loads(r['evidence']):
                    index[int(row['id'])].append(row)
        if not index:
            raise ValueError('请先扫描配置资源或重新验证导入历史命名证据。')
        return dict(index)

    def match_bgm_states(self, project_id, progress=lambda *a: None, cancel=None):
        index = self._index(project_id,cancel)
        tracks = self._tracks(project_id)
        result = []
        for i, t in enumerate(tracks):
            checkpoint(cancel)
            mapping = t['evidence'].get('mapping', {})
            pairs = json.loads(mapping.get('state_conditions_json') or '[]')
            if not pairs:
                selection = t['evidence'].get('selection', {})
                pairs = [{'group_id': int(a), 'state_id': int(b)} for a, b in re.findall(r'(\d+)=(\d+)', selection.get('file', ''))]
            resolved, states, unknown, collisions, refs = [], [], [], [], []
            for p in pairs:
                gid, sid = int(p['group_id']), int(p['state_id'])
                gn, gc = resolve(index, gid)
                sn, sc = resolve(index, sid)
                if gc or sc:
                    collisions.extend([v for v, collision in [(gid, gc), (sid, sc)] if collision])
                if not gn or not sn:
                    unknown.append(f'{gid}={sid}')
                resolved.append({'group_id': gid, 'group_name': gn, 'state_id': sid, 'state_name': sn})
                if sn.startswith('State_') and sn.endswith('_BGM'):
                    states.append(sn[6:-4])
                refs.extend(row for ident in [gid, sid] for row in index.get(ident, []))
            for e in (t.get('event_ids') or '').split(';'):
                if e.isdigit():
                    _, collision = resolve(index, int(e))
                    if collision:
                        collisions.append(int(e))
                    refs.extend(index.get(int(e), []))
            internal = '__'.join(dict.fromkeys(states))
            status = '哈希冲突' if collisions else '未匹配' if not internal else '部分匹配' if unknown else '完整匹配'
            category = next((cat for prefix, cat in [('Scene', '探索场景'), ('TutorialLevel', '探索场景'), ('Combat', '战斗'), ('Story', '剧情'), ('Menu', '菜单'), ('SmallTown', '小镇玩法'), ('Gameplay', '玩法'), ('Emotion', '情绪配乐')] if internal.startswith(prefix)), '未确认')
            base = core_name(internal, resolved) if internal else '未命名音乐'
            representatives={}
            seen=set()
            for ref in refs:
                key=(ref.get('hash_id',ref.get('id')),ref['name'],ref.get('path'),ref.get('sha256'))
                occurrence=(key,ref.get('offset'))
                if occurrence in seen:
                    continue
                seen.add(occurrence)
                if key not in representatives:
                    representatives[key]=dict(ref,occurrences=0,evidence_scope='代表偏移；完整原始字段偏移保存在 naming_configs')
                representatives[key]['occurrences']+=1
            refs=list(representatives.values())
            result.append({'track_id': t['id'], 'audio_id': t['audio_id'], 'current_name': t['display_name'], 'suggested_name': f'{category} ___ {base}', 'original_internal_name': internal, 'category': category, 'event_ids': t['event_ids'], 'match_status': status, 'unknown_conditions': unknown, 'hash_collisions': sorted(set(collisions)), 'name_locked': bool(t['name_locked']), 'user_override': t['user_override'], 'state_conditions': resolved, 'evidence': refs, 'naming_rule_version': RULE_VERSION, 'sha256': t['sha256'], 'before': {k: t[k] for k in NAME_FIELDS}})
            progress(i + 1, len(tracks), f'匹配音乐状态 {i + 1}/{len(tracks)}')
        # Stable ordering uses content + complete state identity, never translated filename.
        duplicates = defaultdict(list)
        for row in result:
            duplicates[row['suggested_name'].casefold()].append(row)
        for group in duplicates.values():
            if len(group) > 1:
                for i, row in enumerate(sorted(group, key=lambda r: (r['event_ids'] or '', encoded(r['state_conditions']), r['sha256'], r['track_id']))):
                    row['suggested_name'] += f'（版本{LETTERS[i] if i < len(LETTERS) else str(i + 1)}）'
        return result

    def generate_name_candidates(self, project_id, progress=lambda *a: None, cancel=None):
        rows = self.match_bgm_states(project_id, progress, cancel)
        signature = fingerprint({'rule': RULE_VERSION, 'rows': rows})
        checkpoint(cancel)
        with self.db.connect() as con:
            con.execute("INSERT OR IGNORE INTO naming_sessions(project_id,fingerprint,rule_version,status) VALUES(?,?,?,'preview')", (project_id, signature, RULE_VERSION))
            session = con.execute('SELECT id FROM naming_sessions WHERE project_id=? AND fingerprint=?', (project_id, signature)).fetchone()[0]
            for row in rows:
                con.execute('INSERT OR IGNORE INTO name_candidates(session_id,track_id,data) VALUES(?,?,?)', (session, row['track_id'], encoded(row)))
        return {'session_id': session, 'rows': self.preview_changes(session)}

    def preview_changes(self, session_id):
        with self.db.connect() as con:
            rows=con.execute('SELECT c.*,b.display_name AS latest_name,b.name_locked AS latest_locked,b.user_override AS latest_override FROM name_candidates c JOIN bgm_tracks b ON c.track_id=b.id WHERE c.session_id=? ORDER BY c.track_id',(session_id,)).fetchall()
        result=[]
        for r in rows:
            data=json.loads(r['data'])
            before=data['before']
            stale=not r['applied'] and (before['display_name']!=r['latest_name'] or before['name_locked']!=r['latest_locked'] or before['user_override']!=r['latest_override'])
            result.append(dict(data,candidate_id=r['id'],applied=bool(r['applied']),current_name=r['latest_name'],name_locked=bool(r['latest_locked']),user_override=r['latest_override'],stale=stale))
        return result

    def edit_candidate(self, candidate_id, name):
        if not name.strip():
            raise ValueError('建议名称不能为空')
        with self.db.connect() as con:
            row = con.execute('SELECT data,applied FROM name_candidates WHERE id=?', (candidate_id,)).fetchone()
            if not row or row['applied']:
                raise ValueError('该候选不存在或已应用，请重新预览')
            data = json.loads(row['data'])
            data['suggested_name'] = name.strip()
            con.execute('UPDATE name_candidates SET data=? WHERE id=?', (encoded(data), candidate_id))

    def _write(self, con, track_id, state):
        con.execute('UPDATE bgm_tracks SET ' + ','.join(k + '=?' for k in NAME_FIELDS) + ' WHERE id=?', tuple(state[k] for k in NAME_FIELDS) + (track_id,))

    def apply_changes(self, change_set, progress=lambda *a: None, cancel=None):
        session_id = change_set['session_id']
        chosen = set(change_set.get('candidate_ids', []))
        configs={}
        for candidate in self.preview_changes(session_id):
            if candidate['candidate_id'] in chosen and not candidate['applied']:
                for ref in candidate['evidence']:
                    if ref.get('sha256'):
                        configs[ref['path']]=ref['sha256']
        for path,expected in configs.items():
            if file_hash(path,cancel)!=expected:
                raise ValueError('预览后配置已变化，请重新扫描并预览：'+path)
        applied, skipped = 0, 0
        with self.db.connect() as con:
            con.execute('BEGIN IMMEDIATE')
            for row in con.execute('SELECT * FROM name_candidates WHERE session_id=?', (session_id,)).fetchall():
                checkpoint(cancel)
                if row['id'] not in chosen or row['applied']:
                    continue
                candidate = json.loads(row['data'])
                current_row = con.execute('SELECT * FROM bgm_tracks WHERE id=?', (row['track_id'],)).fetchone()
                current = {k: current_row[k] for k in NAME_FIELDS}
                if current['name_locked'] or current['user_override'] or candidate['match_status'] not in ['完整匹配', '部分匹配']:
                    skipped += 1
                    continue
                if current != candidate['before']:
                    raise ValueError('预览后名称已发生变化，请重新识别并预览。')
                after = dict(current, display_name=candidate['suggested_name'], auto_generated_name=candidate['suggested_name'], category=candidate['category'], match_status=candidate['match_status'], naming_status='verified_internal_music_state', naming_rule_version=RULE_VERSION)
                # Never destroy original internal identity imported in v1.
                after['original_name'] = current['original_name'] or candidate['original_internal_name']
                self._write(con, row['track_id'], after)
                con.execute('INSERT INTO name_history(session_id,track_id,before_json,after_json,operation) VALUES(?,?,?,?,?)', (session_id, row['track_id'], encoded(current), encoded(after), '自动命名'))
                con.execute('UPDATE name_candidates SET applied=1 WHERE id=?', (row['id'],))
                applied += 1
                progress(applied, len(chosen), f'应用命名 {applied}/{len(chosen)}')
            con.execute("UPDATE naming_sessions SET status='applied',applied_at=CURRENT_TIMESTAMP WHERE id=?", (session_id,))
        return {'applied': applied, 'protected_or_untrusted': skipped}

    def edit_name(self, audio_id, name=None, locked=None):
        with self.db.connect() as con:
            con.execute('BEGIN IMMEDIATE')
            row = con.execute('SELECT b.*,a.project_id FROM bgm_tracks b JOIN audio_files a ON b.audio_id=a.id WHERE b.audio_id=?', (audio_id,)).fetchone()
            if not row:
                raise ValueError('请选择 BGM 音乐')
            before = {k: row[k] for k in NAME_FIELDS}
            after = dict(before)
            if name is not None:
                if not name.strip():
                    raise ValueError('人工名称不能为空')
                after.update(display_name=name.strip(), user_override=name.strip(), name_locked=1)
            if locked is not None:
                after['name_locked'] = int(locked)
                if not locked:
                    # Explicit unlock releases override priority; history retains it.
                    after['user_override'] = ''
            session = con.execute("INSERT INTO naming_sessions(project_id,fingerprint,rule_version,status,applied_at) VALUES(?,?,?,'applied',CURRENT_TIMESTAMP)", (row['project_id'], uuid.uuid4().hex, RULE_VERSION)).lastrowid
            self._write(con, row['id'], after)
            con.execute('INSERT INTO name_history(session_id,track_id,before_json,after_json,operation) VALUES(?,?,?,?,?)', (session, row['id'], encoded(before), encoded(after), '人工编辑或锁定'))
        return session

    def history(self, project_id):
        with self.db.connect() as con:
            return [dict(r) for r in con.execute('SELECT h.*,s.created_at AS session_time FROM name_history h JOIN naming_sessions s ON h.session_id=s.id WHERE s.project_id=? ORDER BY h.id DESC', (project_id,))]

    def undo_changes(self, session_id):
        with self.db.connect() as con:
            con.execute('BEGIN IMMEDIATE')
            rows = con.execute('SELECT * FROM name_history WHERE session_id=? AND undone=0 ORDER BY id DESC', (session_id,)).fetchall()
            if not rows:
                raise ValueError('该操作没有可撤销的修改')
            for row in rows:
                current = con.execute('SELECT * FROM bgm_tracks WHERE id=?', (row['track_id'],)).fetchone()
                if {k: current[k] for k in NAME_FIELDS} != json.loads(row['after_json']):
                    raise ValueError('名称存在后续修改；请先撤销较新的操作。')
                before=json.loads(row['before_json'])
                before['original_name']=before['original_name'] or current['original_name']
                self._write(con, row['track_id'], before)
                con.execute('UPDATE name_history SET undone=1 WHERE id=?', (row['id'],))
            con.execute('UPDATE name_candidates SET applied=0 WHERE session_id=?', (session_id,))
            con.execute("UPDATE naming_sessions SET status='undone' WHERE id=?", (session_id,))
        return {'undone': len(rows)}
