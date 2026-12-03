import os
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class AppPaths:
    root: Path

    @classmethod
    def default(cls):
        return cls(Path(os.environ.get("HOYO_AUDIO_DATA", Path(os.environ.get("LOCALAPPDATA", Path.home())) / "HoyoAudioStudio")))

    @property
    def database(self):
        return self.root / "library.sqlite3"

    @property
    def cache(self):
        return self.root / "waveforms"

    @property
    def logs(self):
        return self.root / "logs"

    def ensure(self):
        for p in (self.root, self.cache, self.logs):
            p.mkdir(parents=True, exist_ok=True)
