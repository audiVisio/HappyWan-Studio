import argparse
import os
import sqlite3
import tempfile
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from time import monotonic


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DESTINATION = Path.home() / 'Library/Application Support/HappyWan Studio/Backups'


def backup(data_dir, destination):
    source = (Path(data_dir).expanduser() / 'studio.sqlite3').resolve()
    if not source.is_file():
        raise FileNotFoundError(f'Datenbank nicht gefunden: {source}')
    destination = Path(destination).expanduser().resolve()
    destination.mkdir(mode=0o700, parents=True, exist_ok=True)
    timestamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S.%fZ')
    target = destination / f'studio-{timestamp}.sqlite3'
    deadline = monotonic() + 60

    def progress(_status, _remaining, _total):
        if monotonic() > deadline:
            raise TimeoutError('SQLite-Backup dauerte länger als 60 Sekunden')

    with tempfile.TemporaryDirectory(prefix='.backup-', dir=destination) as staging:
        temporary = Path(staging) / 'studio.sqlite3'
        temporary.touch(mode=0o600, exist_ok=False)
        with closing(sqlite3.connect(source.as_uri() + '?mode=ro', uri=True, timeout=5)) as db:
            with closing(sqlite3.connect(temporary)) as snapshot:
                db.backup(snapshot, pages=128, progress=progress)
                snapshot.execute('PRAGMA journal_mode=DELETE').fetchone()
                if snapshot.execute('PRAGMA integrity_check').fetchall() != [('ok',)]:
                    raise RuntimeError('Integritätsprüfung des SQLite-Backups fehlgeschlagen')
                snapshot.execute('SELECT id FROM records LIMIT 1').fetchone()
        with temporary.open('rb') as file:
            os.fsync(file.fileno())
        os.link(temporary, target)
    return target


def main():
    parser = argparse.ArgumentParser(description='Geprüfte SQLite-Sicherung für HappyWan Studio')
    parser.add_argument('--data-dir', default=os.environ.get('HAPPYWAN_DATA', ROOT / 'var'))
    parser.add_argument('--destination', default=DEFAULT_DESTINATION)
    args = parser.parse_args()
    try:
        print(backup(args.data_dir, args.destination))
    except (OSError, sqlite3.Error, RuntimeError) as error:
        parser.exit(1, f'Backup fehlgeschlagen: {error}\n')


if __name__ == '__main__':
    main()