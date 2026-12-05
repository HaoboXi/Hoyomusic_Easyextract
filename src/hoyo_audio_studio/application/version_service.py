import configparser
import hashlib
import json
from pathlib import Path
from hoyo_audio_studio.application.naming_service import data_root, fingerprint, encoded, RULE_VERSION
from hoyo_audio_studio.application.export_service import file_hash
from hoyo_audio_studio.application.import_service import checkpoint


class VersionService:
    def __init__(self, database):
        self.db = database

    def detect(self, game_root, cancel=None):
        from hoyo_audio_studio.infrastructure.process.windows_paths import fs_path
        root = fs_path(game_root).resolve()
        data = data_root(root)
        install = data.parent
        evidence = {'game_version': '未知', 'resource_version': '未知', 'build_version': '未知', 'manifest_hashes': {}, 'sources': []}
        ini = install / 'config.ini'
        if ini.is_file():
            parser = configparser.ConfigParser()
            parser.read(ini, encoding='utf-8-sig')
            # Values are read only from explicit config keys, never guessed from app version.
            for section in parser.sections():
                if parser.has_option(section, 'game_version'):
                    evidence['game_version'] = parser.get(section, 'game_version')
                    evidence['sources'].append({'path': str(ini), 'field': f'{section}.game_version', 'meaning': '安装基底版本'})
        builds = sorted(p.name for p in (data/'PersistentAssets/Bin').iterdir() if p.is_dir() and p.name.isdigit()) if (data/'PersistentAssets/Bin').is_dir() else []
        if builds:
            evidence['build_version'] = ';'.join(builds)
            evidence['sources'].append({'path': str(data/'PersistentAssets/Bin'), 'field': 'numeric build directories', 'meaning': '本地存在的资源构建目录；多目录不推断当前激活版本'})
        for name in ['pkg_version', 'sdk_pkg_version']:
            path = install/name
            if path.is_file():
                evidence['manifest_hashes'][str(path)] = file_hash(path, cancel)
        for folder in [data/'StreamingAssets', data/'PersistentAssets']:
            for path in folder.rglob('*Manifest*.bin'):
                checkpoint(cancel)
                if path.is_file() and 'ConfigV2Backup' not in path.parts:
                    evidence['manifest_hashes'][str(path)] = file_hash(path, cancel)
        return evidence

    def save_detection(self, project_id, game_root, cancel=None):
        result = self.detect(game_root, cancel)
        checkpoint(cancel)
        with self.db.connect() as con:
            con.execute('UPDATE library_projects SET game_root=?,version=?,build_version=?,resource_version=?,version_evidence=? WHERE id=?', (str(Path(game_root).resolve()), result['game_version'], result['build_version'], result['resource_version'], encoded(result), project_id))
        return result

    def capture(self, project_id, label='', audio_ids=None, con=None):
        if con is None:
            with self.db.connect() as connection:
                return self.capture(project_id, label, audio_ids, connection)
        project = dict(con.execute('SELECT * FROM library_projects WHERE id=?', (project_id,)).fetchone())
        configs = {r['path']: r['sha256'] for r in con.execute("SELECT path,sha256 FROM naming_configs WHERE project_id=? AND status!='本次未发现'", (project_id,))}
        metadata = json.loads(project['version_evidence'])
        rows = con.execute('SELECT a.*,m.media_id,v.payload_sha256,b.id AS track_id,b.display_name,b.original_name,b.event_ids,b.naming_rule_version FROM audio_files a LEFT JOIN media_versions v ON a.version_id=v.id LEFT JOIN media_assets m ON v.asset_id=m.id LEFT JOIN bgm_tracks b ON b.audio_id=a.id WHERE a.project_id=? ORDER BY a.id', (project_id,)).fetchall()
        chosen = set(audio_ids) if audio_ids is not None else None
        source_map={}
        for source in con.execute('SELECT s.version_id,s.source_pck,s.bank_id,s.language FROM media_sources s JOIN media_versions v ON s.version_id=v.id JOIN media_assets m ON v.asset_id=m.id WHERE m.project_id=? ORDER BY s.source_pck,s.bank_id,s.language',(project_id,)):
            source_map.setdefault(source['version_id'],[]).append({k:source[k] for k in ['source_pck','bank_id','language']})
        items = []
        for row in rows:
            if chosen is not None and row['id'] not in chosen:
                continue
            r = dict(row)
            if r['track_id']:
                ev = con.execute('SELECT data FROM name_evidence WHERE track_id=? ORDER BY id LIMIT 1', (r['track_id'],)).fetchone()
                mapping = json.loads(ev[0]).get('mapping', {}) if ev else {}
                conditions = json.loads(mapping.get('state_conditions_json') or '[]')
                pairs = sorted((str(p['group_id']), str(p['state_id'])) for p in conditions)
                identity = 'bgm:' + fingerprint([project['game_id'], r['event_ids'], pairs, r['sha256']])
                # Distinct playback versions sharing a payload and condition list still retain audio identity.
                selection = json.loads(ev[0]).get('selection', {}) if ev else {}
                identity += ':' + fingerprint([selection.get('file', ''), selection.get('bank_ids', ''), selection.get('media_ids', '')])
                item = {'kind': 'bgm', 'identity': identity, 'event_ids': r['event_ids'], 'conditions': pairs, 'sha256': r['sha256'], 'internal_name': r['original_name'], 'name': r['display_name'], 'rule_version': r['naming_rule_version']}
                if not selection.get('file') and not pairs:
                    # Independent unknown files must not collapse into one song.
                    # This fallback is deliberately local and makes no cross-version identity claim.
                    item['identity']+=f":local:{project_id}:{r['track_id']}"
                    item['identity_verified']=False
            else:
                sources = source_map.get(r['version_id'],[])
                identity = 'media:' + fingerprint([project['game_id'], r['media_id'], r['payload_sha256']])
                item = {'kind': 'media', 'identity': identity, 'media_id': r['media_id'], 'sha256': r['payload_sha256'], 'wav_sha256': r['sha256'], 'sources': sources}
            items.append(item)
        signature = fingerprint([project['game_id'], project['version'], project['resource_version'], project['build_version'], metadata, configs, items])
        existing=con.execute('SELECT id FROM resource_snapshots WHERE project_id=? AND fingerprint=?',(project_id,signature)).fetchone()
        if existing:
            return existing[0]
        con.execute('INSERT OR IGNORE INTO resource_snapshots(project_id,fingerprint,label,game_id,game_version,resource_version,build_version,manifest_hashes,config_hashes,rule_version) VALUES(?,?,?,?,?,?,?,?,?,?)', (project_id, signature, label or '资源导入快照', project['game_id'], project['version'], project['resource_version'], project['build_version'], encoded(metadata.get('manifest_hashes', {})), encoded(configs), RULE_VERSION))
        sid = con.execute('SELECT id FROM resource_snapshots WHERE project_id=? AND fingerprint=?', (project_id, signature)).fetchone()[0]
        con.executemany('INSERT OR IGNORE INTO snapshot_items VALUES(?,?,?,?)', [(sid, item['identity'], item['kind'], encoded(item)) for item in items])
        return sid

    def list(self, project_id):
        with self.db.connect() as con:
            return [dict(r) for r in con.execute('SELECT s.*,count(i.identity) AS item_count FROM resource_snapshots s LEFT JOIN snapshot_items i ON s.id=i.snapshot_id WHERE project_id=? GROUP BY s.id ORDER BY s.id DESC', (project_id,))]

    @staticmethod
    def compare_items(old, new):
        old_by = {r['identity']: r for r in old}
        new_by = {r['identity']: r for r in new}
        result = {'新增音频': [new_by[k] for k in new_by.keys()-old_by.keys()], '当前快照未出现': [old_by[k] for k in old_by.keys()-new_by.keys()], '名称变化': [], '新的音乐状态': [], 'Media ID 内容版本变化': [], '内容变化': []}
        for ident in old_by.keys() & new_by.keys():
            a, b = old_by[ident], new_by[ident]
            if a.get('name') != b.get('name'):
                result['名称变化'].append({'before': a, 'after': b})
        def aggregate(items, key):
            groups = {}
            for r in items:
                if r['kind'] == 'media':
                    groups.setdefault(r['media_id'], set()).add(r['sha256'])
            return groups
        old_media, new_media = aggregate(old, None), aggregate(new, None)
        for mid in old_media.keys() & new_media.keys():
            if old_media[mid] != new_media[mid]:
                change={'media_id': mid, 'before': sorted(old_media[mid]), 'after': sorted(new_media[mid])}
                result['Media ID 内容版本变化'].append(change)
                result['内容变化'].append(dict(change,kind='media'))
        old_states = {(r.get('event_ids'), encoded(r.get('conditions'))) for r in old if r['kind']=='bgm'}
        for r in new:
            if r['kind'] == 'bgm' and (r.get('event_ids'), encoded(r.get('conditions'))) not in old_states:
                result['新的音乐状态'].append(r)
        for r in result['新增音频']:
            for previous in result['当前快照未出现']:
                if r['kind'] == previous['kind'] == 'bgm' and r.get('event_ids') == previous.get('event_ids') and r.get('conditions') == previous.get('conditions') and r['sha256'] != previous['sha256']:
                    result['内容变化'].append({'before': previous, 'after': r})
        result['说明'] = '未出现只表示本次快照未收录，不证明游戏删除资源；比较依据包含游戏、状态条件和内容哈希。'
        return result

    def compare(self, old_id, new_id):
        with self.db.connect() as con:
            games = [con.execute('SELECT game_id FROM resource_snapshots WHERE id=?', (sid,)).fetchone() for sid in [old_id, new_id]]
            if not all(games) or games[0][0] != games[1][0]:
                raise ValueError('只能比较同一游戏的有效快照')
            items = [[json.loads(r[0]) for r in con.execute('SELECT data FROM snapshot_items WHERE snapshot_id=?', (sid,))] for sid in [old_id, new_id]]
        return self.compare_items(*items)
