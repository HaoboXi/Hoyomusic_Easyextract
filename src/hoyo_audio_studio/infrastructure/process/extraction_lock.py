"""Per-user OS lock. Metadata never grants ownership and is never force-unlocked."""
import json
import os
from datetime import datetime, timezone
from pathlib import Path


class ExtractionBusy(RuntimeError):
    code = 'BUSY'

    def __init__(self, owner):
        self.owner = owner
        super().__init__('检测到另一个 Hoyo Audio Studio 实例正在执行音频提取。\n' +
                         '\n'.join(f'{key}: {owner.get(key, "未知")}' for key in
                                   ('job_id', 'pid', 'game_root', 'started_at', 'stage')))


class ExtractionLock:
    def __init__(self, directory=None):
        # Deliberately independent of installation path and HOYO_AUDIO_DATA.
        self.directory = Path(directory) if directory else Path(os.environ.get('LOCALAPPDATA', Path.home()))/'HoyoAudioStudio/locks'
        self.path = self.directory/'extraction.lock'
        self.metadata_path = self.directory/'extraction.json'
        self.handle = None
        self.metadata = {}

    def read_metadata(self):
        try:
            return json.loads(self.metadata_path.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            return {}

    def acquire(self, job_id='', game_root='', publish=True):
        if self.handle is not None:raise RuntimeError('Lock already acquired')
        self.directory.mkdir(parents=True, exist_ok=True)
        handle = self.path.open('a+b', buffering=0)
        if handle.seek(0, 2) == 0:handle.write(b'\0')
        handle.seek(0)
        try:
            if os.name == 'nt':
                import msvcrt
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            handle.close()
            raise ExtractionBusy(self.read_metadata()) from None
        self.handle = handle
        if publish:
            try:
                self.metadata = dict(pid=os.getpid(), job_id=job_id, game_root=game_root,
                                     started_at=datetime.now(timezone.utc).isoformat(),
                                     application_version='0.4.0', stage='PREFLIGHT', status='RUNNING')
                self.update()
            except BaseException:
                self.release(publish=False)
                raise
        return self

    def update(self, **values):
        if self.handle is None:raise RuntimeError('Lock not owned')
        from hoyo_audio_studio.extraction.storage import dump
        self.metadata.update(values)
        dump(self.metadata_path, self.metadata)

    def release(self, publish=True):
        if self.handle is None:return
        try:
            if publish:self.update(status='RELEASED', finished_at=datetime.now(timezone.utc).isoformat())
        finally:
            try:
                self.handle.seek(0)
                if os.name == 'nt':
                    import msvcrt
                    msvcrt.locking(self.handle.fileno(), msvcrt.LK_UNLCK, 1)
                else:
                    import fcntl
                    fcntl.flock(self.handle.fileno(), fcntl.LOCK_UN)
            finally:
                self.handle.close(); self.handle = None

    def status(self):
        probe = ExtractionLock(self.directory)
        try:
            probe.acquire(publish=False)
        except ExtractionBusy as error:
            return dict(active=True, **error.owner)
        else:
            probe.release(publish=False)
            return dict(self.read_metadata(), active=False)
