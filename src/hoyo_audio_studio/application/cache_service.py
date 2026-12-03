from pathlib import Path


def cache_stats(directory):
    files = [p for p in Path(directory).glob('*.json') if p.is_file()]
    return {'files': len(files), 'bytes': sum(p.stat().st_size for p in files)}


def trim_cache(directory, limit_bytes):
    files = sorted((p for p in Path(directory).glob('*.json') if p.is_file()), key=lambda p:p.stat().st_mtime)
    total = sum(p.stat().st_size for p in files)
    for path in files:
        if total <= limit_bytes:
            break
        size = path.stat().st_size
        path.unlink(missing_ok=True)
        total -= size
    return total
