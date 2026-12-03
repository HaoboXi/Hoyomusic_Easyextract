"""Explicit read-only indexing of the user's existing extracted resources."""
import argparse
import json
import time
from pathlib import Path
from hoyo_audio_studio.config import AppPaths
from hoyo_audio_studio.infrastructure.database.database import Database
from hoyo_audio_studio.application.import_service import ImportService
from hoyo_audio_studio.application.library_service import LibraryService

parser = argparse.ArgumentParser()
parser.add_argument('paths', nargs='+', type=Path)
args = parser.parse_args()
paths = AppPaths.default()
paths.ensure()
database = Database(paths.database)
service = ImportService(database)
results = []
for source in args.paths:
    start = time.perf_counter()
    result = service.run(source)
    result['seconds'] = round(time.perf_counter() - start, 3)
    results.append(result)
print(json.dumps({'imports': results, 'stats': LibraryService(database).stats()}, ensure_ascii=False, indent=2))
