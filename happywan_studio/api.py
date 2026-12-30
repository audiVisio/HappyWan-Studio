import json
from typing import Literal

from fastapi import APIRouter, UploadFile
from fastapi.responses import FileResponse, Response

from . import importer, media, packages
from .models import Approval, Asset, Dialogue, Document, Order, Production, Project, Scene
from .storage import add, children, digest, fail, get, payload, save, scoped


def router(store):
    api = APIRouter(prefix='/api/v1')

    def scene_context(db, sid):
        scene = get(db, 'scene', sid)
        production = get(db, 'production', scene['parent_id'])
        return scene, production, get(db, 'project', production['parent_id'])

    def invalidate_project(db, pid):
        projects = [get(db, 'project', pid)] if pid else children(db, 'project')
        for project in projects:
            for production in children(db, 'production', project['id']):
                for scene in children(db, 'scene', production['id']):
                    revoke_package(db, scene)

    def revoke_package(db, scene):
        if scene.get('package_approval'):
            save(db, scene, {**payload(scene), 'package_approval': ''})

    @api.get('/projects')
    def projects():
        with store.transaction(False) as db:
            return children(db, 'project')

    @api.post('/projects', status_code=201)
    def create_project(body: Project):
        with store.transaction() as db:
            return add(db, 'project', body.model_dump())

    @api.put('/projects/{pid}')
    def update_project(pid: str, body: Project):
        with store.transaction() as db:
            result = save(db, get(db, 'project', pid), body.model_dump())
            invalidate_project(db, pid)
            return result

    @api.get('/import/stone-aige')
    def import_preview():
        return importer.preview()

    @api.post('/import/stone-aige')
    def import_project():
        with store.transaction() as db:
            return importer.run(db, store)

    @api.get('/projects/{pid}/documents')
    def documents(pid: str):
        with store.transaction(False) as db:
            get(db, 'project', pid)
            return children(db, 'document', pid)

    @api.post('/projects/{pid}/documents', status_code=201)
    def create_document(pid: str, body: Document):
        with store.transaction() as db:
            get(db, 'project', pid)
            invalidate_project(db, pid)
            return add(db, 'document', body.model_dump(), pid)

    @api.put('/documents/{did}')
    def update_document(did: str, body: Document):
        with store.transaction() as db:
            doc = get(db, 'document', did)
            invalidate_project(db, doc['parent_id'])
            return save(db, doc, body.model_dump())

    @api.get('/projects/{pid}/assets')
    def assets(pid: str):
        with store.transaction(False) as db:
            get(db, 'project', pid)
            return children(db, 'asset', pid) + children(db, 'asset')

    def verify_asset(db, body, pid):
        if len({m.media_id for m in body.media}) != len(body.media):
            fail('Doppelte Medienzuordnung')
        for item in body.media:
            row = scoped(db, 'media', item.media_id, pid)
            if row['type'] != 'image':
                fail('Asset-Referenzen müssen Bilder sein')

    def create_asset(db, body, pid):
        verify_asset(db, body, pid)
        return add(db, 'asset', body.model_dump(), pid)

    @api.post('/assets/global', status_code=201)
    def global_asset(body: Asset):
        with store.transaction() as db:
            return create_asset(db, body, None)

    @api.post('/projects/{pid}/assets', status_code=201)
    def project_asset(pid: str, body: Asset):
        with store.transaction() as db:
            get(db, 'project', pid)
            return create_asset(db, body, pid)

    @api.put('/assets/{aid}')
    def update_asset(aid: str, body: Asset):
        with store.transaction() as db:
            asset = get(db, 'asset', aid)
            verify_asset(db, body, asset['parent_id'])
            if asset['kind'] != body.kind:
                fail('Asset-Typ kann nach dem Anlegen nicht geändert werden', 409)
            if not body.active:
                for (raw,) in db.execute("SELECT payload FROM records WHERE kind='scene'"):
                    scene = json.loads(raw)
                    if aid in scene['characters'] or aid == scene['location_id'] or any(r['asset_id'] == aid for r in scene['references']):
                        fail('Asset wird mindestens einer Szene zugeordnet', 409)
            result = save(db, asset, body.model_dump())
            invalidate_project(db, asset['parent_id'])
            return result

    @api.get('/projects/{pid}/media')
    def list_media(pid: str):
        with store.transaction(False) as db:
            get(db, 'project', pid)
            return children(db, 'media', pid) + children(db, 'media')

    @api.post('/media/global', status_code=201)
    def upload_global(file: UploadFile):
        with store.transaction() as db:
            return media.upload(db, store, None, file)

    @api.post('/projects/{pid}/media', status_code=201)
    def upload(pid: str, file: UploadFile):
        with store.transaction() as db:
            get(db, 'project', pid)
            return media.upload(db, store, pid, file)

    @api.get('/media/{mid}')
    def preview_media(mid: str):
        with store.transaction(False) as db:
            row = get(db, 'media', mid)
            path = store.file(row)
            if not path.is_file() or digest(path) != row['sha256']:
                fail('Medium fehlt oder wurde verändert', 404)
            types = {'.png':'image/png', '.jpg':'image/jpeg', '.webp':'image/webp', '.gif':'image/gif', '.bmp':'image/bmp', '.tiff':'image/tiff', '.mp3':'audio/mpeg', '.wav':'audio/wav'}
            return FileResponse(path, media_type=types[row['extension']], headers={'X-Content-Type-Options':'nosniff'})

    @api.get('/projects/{pid}/productions')
    def productions(pid: str):
        with store.transaction(False) as db:
            get(db, 'project', pid)
            return children(db, 'production', pid)

    @api.post('/projects/{pid}/productions', status_code=201)
    def create_production(pid: str, body: Production):
        with store.transaction() as db:
            get(db, 'project', pid)
            return add(db, 'production', body.model_dump(), pid)

    @api.put('/productions/{rid}')
    def update_production(rid: str, body: Production):
        with store.transaction() as db:
            old = get(db, 'production', rid)
            if old.get('script_approval') and (old['script'], old['briefing']) != (body.script, body.briefing):
                fail('Drehbuch vor inhaltlicher Änderung ausdrücklich entsperren', 409)
            for scene in children(db, 'scene', rid):
                revoke_package(db, scene)
            return save(db, old, {**body.model_dump(), 'script_approval': old.get('script_approval', '')})

    @api.put('/productions/{rid}/approval')
    def approve_script(rid: str, body: Approval):
        with store.transaction() as db:
            old = get(db, 'production', rid)
            if body.approved and (not body.evidence.strip() or not old['script'].strip()):
                fail('Drehbuch und Freigabenachweis erforderlich')
            for scene in children(db, 'scene', rid):
                revoke_package(db, scene)
            return save(db, old, {**payload(old), 'script_approval': body.evidence.strip() if body.approved else ''})

    @api.get('/productions/{rid}/scenes')
    def scenes(rid: str):
        with store.transaction(False) as db:
            get(db, 'production', rid)
            return children(db, 'scene', rid)

    def verify_scene(db, body, pid):
        def asset(aid, kind):
            a = scoped(db, 'asset', aid, pid)
            if not a['active'] or a['kind'] != kind:
                fail('Asset ist inaktiv oder hat den falschen Typ')
            return a
        if len(set(body.characters)) != len(body.characters):
            fail('Doppelte Besetzung')
        for aid in body.characters:
            asset(aid, 'character')
        if body.location_id:
            asset(body.location_id, 'location')
        for ref in body.references:
            if scoped(db, 'media', ref.media_id, pid)['type'] != 'image':
                fail('Referenz muss ein Bild sein')
            if ref.role in ('identity', 'location', 'prop') and not ref.asset_id:
                fail('Identitätsreferenz muss einem Asset zugeordnet sein')
            if ref.asset_id:
                kind = {'identity':'character', 'location':'location', 'prop':'prop', 'style':'style', 'start_frame':'style', 'end_frame':'style'}[ref.role]
                a = asset(ref.asset_id, kind)
                if ref.media_id not in {m['media_id'] for m in a['media']}:
                    fail('Bild gehört nicht zum gewählten Asset')
                if (ref.role == 'identity' and a['id'] not in body.characters) or (ref.role == 'location' and a['id'] != body.location_id):
                    fail('Bild gehört nicht zur Szenenbesetzung bzw. zum Schauplatz')
        for track in body.tracks:
            if scoped(db, 'media', track.media_id, pid)['type'] != 'audio' or (track.speaker_id and track.speaker_id not in body.characters):
                fail('Track muss Audio sein und einer besetzten Figur zugeordnet sein, sofern er einen Sprecher hat')

    @api.post('/productions/{rid}/scenes', status_code=201)
    def create_scene(rid: str, body: Scene):
        with store.transaction() as db:
            p = get(db, 'production', rid)
            verify_scene(db, body, p['parent_id'])
            return add(db, 'scene', body.model_dump(), rid)

    @api.put('/productions/{rid}/scene-order')
    def reorder(rid: str, body: Order):
        with store.transaction() as db:
            get(db, 'production', rid)
            rows = children(db, 'scene', rid)
            if len(body.ids) != len(rows) or set(body.ids) != {r['id'] for r in rows}:
                fail('Reihenfolge muss jede Szene der Produktion genau einmal enthalten')
            db.executemany('UPDATE records SET position=? WHERE id=?', enumerate(body.ids))
            return children(db, 'scene', rid)

    @api.get('/scenes/{sid}')
    def read_scene(sid: str):
        with store.transaction(False) as db:
            return {**get(db, 'scene', sid), 'dialogue': children(db, 'dialogue', sid)}

    @api.put('/scenes/{sid}')
    def update_scene(sid: str, body: Scene):
        with store.transaction() as db:
            scene, _, project = scene_context(db, sid)
            verify_scene(db, body, project['id'])
            if any(line['speaker_id'] not in body.characters for line in children(db, 'dialogue', sid)):
                fail('Zuerst vorhandene Dialogzeilen des Sprechers bearbeiten', 409)
            return save(db, scene, body.model_dump())

    @api.post('/scenes/{sid}/duplicate', status_code=201)
    def duplicate(sid: str):
        with store.transaction() as db:
            scene = get(db, 'scene', sid)
            data = payload(scene)
            data.pop('package_approval', None)
            data.update(name=scene['name'][:190] + ' (Kopie)', tracks=[{**track, 'review_evidence': ''} for track in scene['tracks']])
            copy = add(db, 'scene', data, scene['parent_id'])
            for line in children(db, 'dialogue', sid):
                add(db, 'dialogue', {**payload(line), 'approved': False}, copy['id'])
            return copy

    @api.delete('/scenes/{sid}', status_code=204, response_class=Response)
    def delete_scene(sid: str):
        with store.transaction() as db:
            get(db, 'scene', sid)
            if any(line.get('approved') for line in children(db, 'dialogue', sid)):
                fail('Freigegebene Dialoge vor dem Löschen ausdrücklich entsperren', 409)
            db.execute('DELETE FROM records WHERE id=?', (sid,))

    def dialogue_changed(db, scene, speakers):
        data = payload(scene)
        data['tracks'] = [t for t in data['tracks'] if t['speaker_id'] not in speakers]
        data.pop('package_approval', None)
        save(db, scene, data)

    @api.post('/scenes/{sid}/dialogue', status_code=201)
    def add_line(sid: str, body: Dialogue):
        with store.transaction() as db:
            scene = get(db, 'scene', sid)
            if body.speaker_id not in scene['characters']:
                fail('Sprecher muss in der Szene besetzt sein')
            dialogue_changed(db, scene, {body.speaker_id})
            return add(db, 'dialogue', {**body.model_dump(), 'approved': False}, sid)

    @api.put('/dialogue/{lid}')
    def update_line(lid: str, body: Dialogue):
        with store.transaction() as db:
            row = get(db, 'dialogue', lid)
            if row['approved']:
                fail('Dialog ist freigegeben und gesperrt', 409)
            scene = get(db, 'scene', row['parent_id'])
            if body.speaker_id not in scene['characters']:
                fail('Sprecher muss in der Szene besetzt sein')
            dialogue_changed(db, scene, {row['speaker_id'], body.speaker_id})
            return save(db, row, {**body.model_dump(), 'approved': False})

    @api.delete('/dialogue/{lid}', status_code=204, response_class=Response)
    def delete_line(lid: str):
        with store.transaction() as db:
            row = get(db, 'dialogue', lid)
            if row['approved']:
                fail('Dialog ist freigegeben und gesperrt', 409)
            dialogue_changed(db, get(db, 'scene', row['parent_id']), {row['speaker_id']})
            db.execute('DELETE FROM records WHERE id=?', (lid,))

    @api.put('/dialogue/{lid}/approval')
    def approve_dialogue(lid: str, body: Approval):
        with store.transaction() as db:
            row = get(db, 'dialogue', lid)
            revoke_package(db, get(db, 'scene', row['parent_id']))
            return save(db, row, {**payload(row), 'approved': body.approved})

    @api.put('/scenes/{sid}/approval')
    def approve_package(sid: str, body: Approval):
        with store.transaction() as db:
            scene, production, project = scene_context(db, sid)
            if body.approved:
                if not body.evidence.strip():
                    fail('Techniknachweis erforderlich')
                result, _ = packages.build(db, store, {**scene, 'package_approval': body.evidence}, production, project, 'production')
                if result['errors']:
                    fail(result['errors'])
            return save(db, scene, {**payload(scene), 'package_approval': body.evidence.strip() if body.approved else ''})

    @api.get('/scenes/{sid}/package')
    def preview_package(sid: str, mode: Literal['draft','production'] = 'draft'):
        with store.transaction(False) as db:
            return packages.build(db, store, *scene_context(db, sid), mode)[0]

    @api.get('/scenes/{sid}/export')
    def export_package(sid: str, mode: Literal['draft','production'] = 'draft'):
        with store.transaction(False) as db:
            result, files = packages.build(db, store, *scene_context(db, sid), mode)
            if result['errors']:
                fail(result['errors'])
            try:
                data = packages.archive(result, files)
            except OSError:
                fail('Mindestens ein Medium wurde während des Exports geändert', 409)
            return Response(data, media_type='application/zip', headers={'Content-Disposition': f'attachment; filename="{sid}-{mode}.zip"'})

    return api