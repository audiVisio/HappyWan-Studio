import re

from .media import register
from .models import Asset, AssetMedia, Document, Project
from .storage import ROOT, add, digest, get


BASE = ROOT / 'projects' / 'stone-aige'
CAST = ['Tom', 'Lisa', 'Max', 'Mia', 'Grandma', 'Chief', 'Doc', 'Ben', 'Zoe']


def inventory():
    docs = sorted((BASE / 'documents').glob('*.txt'))
    folders = sorted((BASE / 'assets' / 'characters').glob('*-Referenzen-*'))
    return docs, folders


def preview():
    docs, folders = inventory()
    return {'documents': [p.name for p in docs], 'characters': {p.name.split('-')[1]: len(list(p.rglob('*.png'))) for p in folders},
            'group_image': 'chore-cast.png', 'inactive': ['Max', 'Mia'], 'production_approved': False}


def run(db, store):
    if db.execute('SELECT 1 FROM records WHERE id=?', ('stone-aige',)).fetchone():
        return get(db, 'project', 'stone-aige')
    project = add(db, 'project', Project(name='Stone Aige', strict=True, approval_points=['script','dialogue','package']).model_dump(), id_='stone-aige')
    docs, folders = inventory()
    catalog = next(p for p in docs if 'Character-Catalog' in p.name).read_text()
    for p in docs:
        kind = 'global_prompt' if 'Global-Prompt' in p.name else 'knowledge'
        add(db, 'document', Document(name=p.stem, text=p.read_text(), kind=kind).model_dump(), project['id'])
    for index, name in enumerate(CAST, 101):
        id_ = f'SA-C{index}'
        section = catalog.split(f'ID: {id_}', 1)[-1].split('\nID: SA-C', 1)[0].strip()
        description = next((line for line in section.splitlines() if line.startswith('Visuelle Anker')), '')
        folder = next((p for p in folders if p.name.split('-')[1] == name), None)
        media = []
        if folder:
            manifest = (folder / 'Freigabe-und-Manifest.txt').read_text()
            add(db, 'document', Document(name=f'{name} – Freigabe und Manifest', text=manifest, active=False, tags=['provenance', id_]).model_dump(), project['id'])
            for path in sorted(folder.rglob('*.png')):
                sha = digest(path)
                evidenced = any(sha in line.lower() and path.name in line for line in manifest.splitlines())
                role = 'character_sheet' if path.stem == f'StoneAige-Character-{name}' else path.stem.removeprefix(f'StoneAige-{name}-').lower().replace('-', '_')
                row = register(db, store, project['id'], path, path.name, str(path.relative_to(ROOT)))
                media.append(AssetMedia(media_id=row['id'], role=role, visual_approved=evidenced))
        add(db, 'asset', Asset(name=name, kind='character', catalog_id=id_, description=description, active=bool(folder), recurring=True, media=media).model_dump(), project['id'], id_)
    group = BASE / 'assets' / 'characters' / 'chore-cast.png'
    row = register(db, store, project['id'], group, group.name, str(group.relative_to(ROOT)))
    add(db, 'asset', Asset(name='Core Cast – nur Stilreferenz', kind='style', media=[AssetMedia(media_id=row['id'], role='style')]).model_dump(), project['id'])
    return project