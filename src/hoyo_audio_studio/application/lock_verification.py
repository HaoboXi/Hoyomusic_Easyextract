"""Explicit standalone acceptance entry point, with no force-unlock operation."""
import json
import os
import time
from pathlib import Path
from hoyo_audio_studio.infrastructure.process.extraction_lock import ExtractionLock, ExtractionBusy
from hoyo_audio_studio.extraction.storage import dump


def run_lock_verification(spec_path):
    spec=json.loads(Path(spec_path).read_text(encoding='utf-8-sig'))
    lock=ExtractionLock()
    try:
        lock.acquire(spec['job_id'],spec.get('game_root','lock acceptance'))
    except ExtractionBusy as error:
        dump(spec['result'],{'status':'BUSY','owner':error.owner,'pid':os.getpid()})
        return 23
    try:
        dump(spec['result'],{'status':'ACQUIRED','owner':lock.metadata})
        deadline=time.monotonic()+spec.get('timeout',120)
        while not Path(spec['release']).exists():
            if time.monotonic()>deadline:return 2
            time.sleep(.05)
        return 0
    finally:lock.release()
