"""Stream PCM in bounded chunks; cache envelope by current content hash."""
import json
import wave
import uuid
from pathlib import Path
import numpy as np
from hoyo_audio_studio.application.export_service import file_hash
from hoyo_audio_studio.application.import_service import checkpoint


def envelope(path, cache_dir, cancel=None, buckets=1800, cache_limit_bytes=None):
    path = Path(path)
    digest = file_hash(path, cancel)
    cache = Path(cache_dir) / f'{digest}-minmax-v1-{buckets}.json'
    if cache.exists():
        try:
            result = json.loads(cache.read_text(encoding='utf-8'))
            cache.touch()
            return result
        except (OSError, ValueError):
            pass
    with wave.open(str(path), 'rb') as audio:
        channels, width, frames = audio.getnchannels(), audio.getsampwidth(), audio.getnframes()
        if width not in (1, 2, 3, 4):
            raise ValueError(f'波形暂不支持 {width * 8} 位 PCM')
        low, high = np.zeros(buckets), np.zeros(buckets)
        offset = 0
        while raw := audio.readframes(65536):
            checkpoint(cancel)
            if width == 3:
                b = np.frombuffer(raw, dtype=np.uint8).reshape(-1, 3).astype(np.int32)
                values = (b[:, 0] | (b[:, 1] << 8) | (b[:, 2] << 16))
                values = ((values ^ 0x800000) - 0x800000) / 8388608
            elif width == 1:
                values = (np.frombuffer(raw, dtype=np.uint8).astype(float) - 128) / 128
            else:
                values = np.frombuffer(raw, dtype=f'<i{width}').astype(float) / (2 ** (width * 8 - 1))
            values = values.reshape(-1, channels)
            indices = np.minimum((np.arange(len(values), dtype=np.int64) + offset) * buckets // max(1, frames), buckets - 1)
            np.minimum.at(low, indices, values.min(axis=1))
            np.maximum.at(high, indices, values.max(axis=1))
            offset += len(values)
        result = {'sha256': digest, 'buckets': buckets, 'duration': frames / audio.getframerate(), 'min': low.tolist(), 'max': high.tolist()}
    checkpoint(cancel)
    cache.parent.mkdir(parents=True, exist_ok=True)
    temp = cache.with_suffix(f'.{uuid.uuid4().hex}.tmp')
    try:
        temp.write_text(json.dumps(result), encoding='utf-8')
        temp.replace(cache)
        if cache_limit_bytes is not None:
            from .cache_service import trim_cache
            trim_cache(cache_dir, cache_limit_bytes)
    finally:
        temp.unlink(missing_ok=True)
    return result
