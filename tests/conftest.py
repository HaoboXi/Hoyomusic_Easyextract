import os
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

import pytest
from hoyo_audio_studio.infrastructure.database.database import Database


@pytest.fixture
def database(tmp_path):
    return Database(tmp_path / 'library.sqlite3')
