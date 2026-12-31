import sqlite3
from contextlib import closing

import pytest

from happywan_studio.backup import backup


def test_backup_restores_committed_wal_data(tmp_path):
    with closing(sqlite3.connect(tmp_path / 'studio.sqlite3')) as live:
        live.execute('PRAGMA journal_mode=WAL')
        live.execute('CREATE TABLE records (id TEXT)')
        live.execute("INSERT INTO records VALUES ('saved')")
        live.commit()
        live.execute("INSERT INTO records VALUES ('unsaved')")
        snapshot = backup(tmp_path, tmp_path / 'backups')
        with closing(sqlite3.connect(snapshot)) as restored:
            assert restored.execute('SELECT id FROM records').fetchall() == [('saved',)]
    assert snapshot.stat().st_mode & 0o777 == 0o600


def test_missing_database_does_not_create_backup(tmp_path):
    destination = tmp_path / 'backups'
    with pytest.raises(FileNotFoundError):
        backup(tmp_path, destination)
    assert not destination.exists()