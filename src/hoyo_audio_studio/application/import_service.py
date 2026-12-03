import logging
import wave
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
import json

from hoyo_audio_studio.adapters.games.nexus_anima.adapter import NexusAnimaAdapter, csv_rows, json_file


class Cancelled(Exception):
    pass


def checkpoint(cancel):
    if cancel and cancel.is_set():
        raise Cancelled("任务已取消")


class ImportService:
    def __init__(self, database):
        self.db = database
        self.adapter = NexusAnimaAdapter()

    def run(self, root, progress=lambda *args: None, cancel=None):
        root = Path(root).resolve()
        kind = self.adapter.validate(root)
        with self.db.connect() as con:
            job_id = con.execute("INSERT INTO import_jobs(root,status) VALUES(?,'running')", (str(root),)).lastrowid
        try:
            with self.db.connect() as con:
                con.execute("INSERT INTO library_projects(game_id,root,kind) VALUES('nexus_anima',?,?) ON CONFLICT(root) DO UPDATE SET kind=excluded.kind", (str(root), kind))
                project = con.execute("SELECT id FROM library_projects WHERE root=?", (str(root),)).fetchone()[0]
                if kind == "full":
                    imported_ids = self._full(con, project, root, progress, cancel)
                else:
                    imported_ids = self._bgm(con, project, root, progress, cancel)
                checkpoint(cancel)
                con.execute("UPDATE library_projects SET imported_at=? WHERE id=?", (datetime.now(timezone.utc).isoformat(), project))
                con.execute("UPDATE library_projects SET name=? WHERE id=? AND name=''", (root.name, project))
                from .version_service import VersionService
                VersionService(self.db).capture(project, audio_ids=imported_ids, con=con)
            status, error = "completed", ""
        except Exception as exc:
            status, error = ("cancelled" if isinstance(exc, Cancelled) else "failed"), str(exc)
            logging.exception("Import %s: %s", root, status)
            raise
        finally:
            with self.db.connect() as con:
                con.execute("UPDATE import_jobs SET status=?,error=?,finished_at=CURRENT_TIMESTAMP WHERE id=?", (status, error, job_id))
        return {"kind": kind, "root": str(root)}

    def _full(self, con, project, root, progress, cancel):
        meta = root / "metadata"
        progress(0, 1, "读取现有媒体及解码清单")
        rows = csv_rows(meta / "media_index.csv")
        required = {"media_id", "sha256", "wav_path", "source_pck"}
        if not rows or not required.issubset(rows[0]):
            raise ValueError("media_index.csv 缺少必需字段")
        decoded = {(r["media_id"], r["sha256"]): r for r in csv_rows(meta / "decode_results.csv")}
        versions = {}
        assets = {}
        imported_ids = []
        for i, r in enumerate(rows):
            checkpoint(cancel)
            mid, payload = r["media_id"], r["sha256"]
            key = (mid, payload)
            con.execute("INSERT OR IGNORE INTO packages(project_id,name) VALUES(?,?)", (project, r["source_pck"]))
            if mid not in assets:
                con.execute("INSERT OR IGNORE INTO media_assets(project_id,media_id) VALUES(?,?)", (project, mid))
                assets[mid] = con.execute("SELECT id FROM media_assets WHERE project_id=? AND media_id=?", (project, mid)).fetchone()[0]
            if key not in versions:
                de = decoded.get(key, {})
                rate = int(de.get("sample_rate") or r.get("sample_rate") or 0)
                channels = int(de.get("output_channels") or r.get("channels") or 0)
                duration = float(r.get("duration_seconds") or 0)
                con.execute("INSERT INTO media_versions(asset_id,payload_sha256,codec,sample_rate,channels,duration,size) VALUES(?,?,?,?,?,?,?) ON CONFLICT(asset_id,payload_sha256) DO UPDATE SET codec=excluded.codec,sample_rate=excluded.sample_rate,channels=excluded.channels,duration=excluded.duration,size=excluded.size", (assets[mid], payload, r.get("codec", ""), rate, channels, duration, int(r.get("size") or 0)))
                vid = con.execute("SELECT id FROM media_versions WHERE asset_id=? AND payload_sha256=?", (assets[mid], payload)).fetchone()[0]
                versions[key] = vid
                wav = Path(de.get("wav_path") or r.get("wav_path") or root / "missing" / f"{mid}__{payload[:16]}.wav")
                # Support a relocated project without changing source reports.
                if not wav.exists() and (root / "wav" / wav.name).exists():
                    wav = root / "wav" / wav.name
                size = int(de.get("wav_size") or (wav.stat().st_size if wav.is_file() else 0))
                imported_ids.append(self._audio(con, project, str(wav), vid, de.get("wav_sha256", ""), size, duration, rate, channels, wav.is_file(), de.get("decode_status") or r.get("decode_status", "unknown")))
            con.execute("INSERT OR IGNORE INTO media_sources(version_id,source_pck,bank_id,language,wem_path) VALUES(?,?,?,?,?)", (versions[key], r["source_pck"], r.get("source_bank_id", ""), r.get("language", ""), r.get("unique_path", r.get("path", ""))))
            if i % 100 == 0:
                progress(i, len(rows), f"导入媒体来源 {i:,} / {len(rows):,}")
        for r in csv_rows(meta / "bank_index.csv"):
            checkpoint(cancel)
            con.execute("INSERT INTO banks(project_id,bank_id,sha256,data) VALUES(?,?,?,?) ON CONFLICT(project_id,bank_id,sha256) DO UPDATE SET data=excluded.data", (project, r["bank_id"], r["sha256"], json.dumps(r, ensure_ascii=False)))
            con.execute("INSERT OR IGNORE INTO packages(project_id,name) VALUES(?,?)", (project, r["source_pck"]))
        for r in csv_rows(meta / "event_mapping.csv"):
            checkpoint(cancel)
            con.execute("INSERT OR IGNORE INTO event_mapping(project_id,data) VALUES(?,?)", (project, json.dumps(r, ensure_ascii=False, sort_keys=True)))
        progress(1, 1, f"已导入 {len(versions):,} 个媒体版本及事件、Bank 索引")
        return imported_ids

    def _audio(self, con, project, path, version, sha, size, duration, rate, channels, available, status):
        con.execute("INSERT INTO audio_files(project_id,path,version_id,sha256,size,duration,sample_rate,channels,available,decode_status) VALUES(?,?,?,?,?,?,?,?,?,?) ON CONFLICT(project_id,path) DO UPDATE SET version_id=excluded.version_id,sha256=excluded.sha256,size=excluded.size,duration=excluded.duration,sample_rate=excluded.sample_rate,channels=excluded.channels,available=excluded.available,decode_status=excluded.decode_status", (project, path, version, sha, size, duration, rate, channels, int(available), status))
        return con.execute("SELECT id FROM audio_files WHERE project_id=? AND path=?", (project, path)).fetchone()[0]

    def _bgm(self, con, project, root, progress, cancel):
        evidence_dir = self.adapter.evidence_directory(root)
        mapping = csv_rows(evidence_dir / "bgm_scene_name_mapping.csv")
        by_name = {r["new_file"]: r for r in mapping}
        by_hash=defaultdict(list)
        for record in mapping:
            if record.get('sha256'):
                by_hash[record['sha256']].append(record)
        renames = csv_rows(evidence_dir / "readable_rename_mapping.csv")
        before = {r["new_file"]: r for r in csv_rows(evidence_dir / "bgm_scene_name_mapping_before_readable_20261202.csv")}
        # Existing current names take precedence over historical rename records.
        for r in renames:
            if r["old_name"] in before:
                by_name.setdefault(r["new_name"], before[r["old_name"]])
        selection_path = evidence_dir.parent / "bgm_only/selection.csv"
        selections = {r["sha256"]: r for r in csv_rows(selection_path)}
        config_hashes = json_file(evidence_dir / "source_config_sha256.json", {})
        files = sorted(root.glob("*.wav"))
        imported_ids = []
        for i, path in enumerate(files):
            checkpoint(cancel)
            record = by_name.get(path.name, {})
            observed_sha=''
            if not record:
                # Explicit import of an unrecognized filename: hash only this file.
                # Relink an externally renamed file only when one missing indexed
                # identity and one source evidence record agree; never merge copies.
                from .export_service import file_hash
                observed_sha=file_hash(path,cancel)
                evidence_matches=by_hash.get(observed_sha,[])
                if len(evidence_matches)==1:
                    record=evidence_matches[0]
                existing=con.execute('SELECT id,path FROM audio_files WHERE project_id=? AND sha256=?',(project,observed_sha)).fetchall()
                missing=[r for r in existing if not Path(r['path']).exists()]
                if len(missing)==1 and len(existing)==1:
                    con.execute('UPDATE audio_files SET path=? WHERE id=?',(str(path),missing[0]['id']))
            with wave.open(str(path), "rb") as w:
                rate, channels = w.getframerate(), w.getnchannels()
                duration = w.getnframes() / rate
            category = path.stem.split(" ___ ", 1)[0] if " ___ " in path.stem else record.get("category", "未确认")
            sha = record.get("sha256", "") or observed_sha
            selected = selections.get(sha, {})
            expected_size=int(selected.get('size') or path.stat().st_size)
            aid = self._audio(con, project, str(path), None, sha, expected_size, duration, rate, channels, True, "decoded")
            imported_ids.append(aid)
            status = record.get("status", "filename_only")
            con.execute("INSERT INTO bgm_tracks(audio_id,display_name,original_name,category,event_ids,naming_status,user_override,media_ids,original_readable_name,name_locked) VALUES(?,?,?,?,?,?,?,?,?,?) ON CONFLICT(audio_id) DO UPDATE SET original_name=CASE WHEN COALESCE(bgm_tracks.original_name,'')='' THEN excluded.original_name ELSE bgm_tracks.original_name END,event_ids=excluded.event_ids,media_ids=excluded.media_ids", (aid, path.stem, record.get("music_state", ""), category, record.get("event_ids", ""), status, record.get("user_name_override", ""), selected.get("media_ids", ""), path.stem, int(bool(record.get("user_name_override")))))
            track = con.execute("SELECT id FROM bgm_tracks WHERE audio_id=?", (aid,)).fetchone()[0]
            evidence = {"mapping": record, "selection": selected, "source_config_sha256": config_hashes, "note": "内部音乐状态匹配不等于官方原声带曲名；显示名称以磁盘现有文件名为准。"}
            con.execute("INSERT INTO name_evidence(track_id,source,data) VALUES(?,?,?) ON CONFLICT(track_id,source) DO UPDATE SET data=excluded.data", (track, str(evidence_dir), json.dumps(evidence, ensure_ascii=False)))
            progress(i + 1, len(files), f"导入 BGM {i + 1} / {len(files)} · {path.stem}")
        return imported_ids
