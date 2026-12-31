import hashlib
import json
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from uuid import uuid4

from fastapi import HTTPException


ROOT = Path(__file__).resolve().parents[1]


def fail(message, status=422):
    raise HTTPException(status, message)


class Store:
    def __init__(self, path):
        self.path = Path(path).resolve()
        self.path.mkdir(mode=0o700, parents=True, exist_ok=True)
        (self.path / 'media').mkdir(exist_ok=True)
        with self.transaction() as db:
            version = db.execute('PRAGMA user_version').fetchone()[0]
            if version == 0:
                db.execute('''CREATE TABLE records (
                    id TEXT PRIMARY KEY, kind TEXT NOT NULL,
                    parent TEXT REFERENCES records(id) ON DELETE CASCADE,
                    position INTEGER NOT NULL, payload TEXT NOT NULL)''')
                db.execute('CREATE INDEX records_scope ON records(kind,parent,position)')
                db.execute('PRAGMA user_version=1')
            elif version != 1:
                raise RuntimeError(f'Unsupported database schema: {version}')

    @contextmanager
    def transaction(self, write=True):
        db = sqlite3.connect(self.path / 'studio.sqlite3', timeout=10)
        try:
            db.execute('PRAGMA foreign_keys=ON')
            db.execute('BEGIN IMMEDIATE' if write else 'BEGIN')
            yield db
            db.commit()
        except BaseException:
            db.rollback()
            raise
        finally:
            db.close()

    def file(self, media):
        return (ROOT / media['source']) if media.get('source') else self.path / 'media' / media['sha256']


def digest(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def unpack(row):
    id_, kind, parent, position, payload = row
    return {**json.loads(payload), 'id': id_, 'record_type': kind, 'parent_id': parent, 'position': position}


def get(db, kind, id_):
    row = db.execute('SELECT * FROM records WHERE kind=? AND id=?', (kind, id_)).fetchone()
    if row is None:
        fail('Datensatz nicht gefunden', 404)
    return unpack(row)


def children(db, kind, parent=None):
    return [unpack(r) for r in db.execute('SELECT * FROM records WHERE kind=? AND parent IS ? ORDER BY position,id', (kind, parent))]


def add(db, kind, data, parent=None, id_=None):
    id_ = id_ or uuid4().hex
    position = db.execute('SELECT COALESCE(MAX(position),-1)+1 FROM records WHERE kind=? AND parent IS ?', (kind, parent)).fetchone()[0]
    db.execute('INSERT INTO records VALUES (?,?,?,?,?)', (id_, kind, parent, position, json.dumps(data, ensure_ascii=False)))
    return get(db, kind, id_)


def save(db, old, data):
    db.execute('UPDATE records SET payload=? WHERE id=?', (json.dumps(data, ensure_ascii=False), old['id']))
    return get(db, old['record_type'], old['id'])


def payload(row):
    return {k: v for k, v in row.items() if k not in ('id', 'record_type', 'parent_id', 'position')}


def scoped(db, kind, id_, project):
    row = get(db, kind, id_)
    if row['parent_id'] not in (None, project):
        fail('Datensatz nicht in diesem Projekt verfügbar', 404)
    return row


def scene_asset(db, id_, project, scene):
    row = get(db, 'asset', id_)
    if row['parent_id'] not in (None, project) and row['parent_id'] != scene:
        fail('Asset ist in dieser Szene nicht verfügbar', 404)
    return row