import hashlib
import json
import shutil
import wave
from io import BytesIO
from zipfile import ZipFile

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from happywan_studio.main import create_app


@pytest.fixture
def studio(tmp_path):
    client = TestClient(create_app(tmp_path, 'test-key'), base_url='http://127.0.0.1', headers={'Authorization':'Bearer test-key'})
    def call(method, path, body=None, code=200, **kw):
        r = client.request(method, '/api/v1'+path, json=body, **kw)
        assert r.status_code == code, r.text if r.status_code != code else ''
        return r.json() if r.headers.get('content-type') == 'application/json' else r.content
    return client, call


def test_delete_media_from_library(studio, tmp_path):
    _, call = studio
    pid = call('POST', '/projects', {'name': 'Projekt'}, 201)['id']
    other = call('POST', '/projects', {'name': 'Anderes Projekt'}, 201)['id']
    png = BytesIO()
    Image.new('RGB', (512, 512)).save(png, format='PNG')
    files = {'file': ('bild.png', png.getvalue(), 'image/png')}
    library = f'/projects/{pid}/media'
    local = call('POST', library, code=201, files=files)
    shared = call('POST', '/media/global', code=201, files=files)
    production = call('POST', f'/projects/{other}/productions',
                      {'name': 'Sketch', 'cover_media_id': shared['id']}, 201)
    local_url, shared_url = (f"/media/{m['id']}" for m in (local, shared))

    assert 'Sketch' in call('DELETE', shared_url, code=409)['detail']
    call('DELETE', local_url, code=204)
    assert [m['id'] for m in call('GET', library)] == [shared['id']]
    call('GET', local_url, code=404)
    assert call('GET', shared_url) == png.getvalue()

    call('PUT', f"/productions/{production['id']}", {'name': 'Sketch'})
    call('DELETE', shared_url, code=204)
    call('DELETE', shared_url, code=404)
    assert not call('GET', library)
    assert not call('GET', f'/projects/{other}/media')
    assert (tmp_path / 'media' / local['sha256']).read_bytes() == png.getvalue()


def create(call, speakers=False):
    pid = call('POST','/projects',{'name':'Bluemania'},201)['id']
    rid = call('POST',f'/projects/{pid}/productions',{'name':'Test'},201)['id']
    aid = call('POST',f'/projects/{pid}/assets',{'name':'Ava','kind':'character'},201)['id']
    body = {'name':'Szene','action':'Ava opens a door.', 'characters':[aid] if speakers else []}
    sid = call('POST',f'/productions/{rid}/scenes',body,201)['id']
    return pid, rid, aid, sid, body


def test_security_and_persistence(studio, tmp_path):
    client, call = studio
    anon = TestClient(client.app, base_url='http://127.0.0.1')
    assert anon.get('/api/v1/projects').status_code == 401
    assert client.get('/api/v1/projects', headers={'Host':'evil.test'}).status_code == 403
    assert client.get('/api/v1/projects', headers={'Origin':'http://evil.test'}).status_code == 403
    assert anon.post('/login', data={'key':'test-key'}).status_code == 403
    assert anon.post('/login', data={'key':'test-key'}, headers={'Origin':'http://127.0.0.1'}).status_code == 200
    assert anon.post('/api/v1/projects', json={'name':'x'}).status_code == 403
    pid, *_ = create(call)
    with TestClient(create_app(tmp_path,'test-key'),base_url='http://127.0.0.1') as new:
        assert new.get('/api/v1/projects',headers={'Authorization':'Bearer test-key'}).json()[0]['id'] == pid


def test_workflow_metadata_status_and_project_deletion(studio):
    _, call = studio
    pid, rid, aid, sid, body = create(call, speakers=True)
    project = f'/projects/{pid}'
    production = f'/productions/{rid}'
    scene = f'/scenes/{sid}'
    png = BytesIO()
    Image.new('RGB', (512, 512)).save(png, 'PNG')
    image = call('POST', project+'/media', code=201, files={'file': ('title.png', png.getvalue(), 'image/png')})['id']
    global_image = call('POST', '/media/global', code=201, files={'file': ('shared.png', png.getvalue(), 'image/png')})['id']
    other, other_rid, *_ = create(call)
    feature = {'name':'Langfilm','topic':'Alltag','category':'Comedy','cover_media_id':image,'sketch_ids':[rid]}
    feature_id = call('POST', project+'/productions', feature, 201)['id']
    entries = call('GET', project+'/productions')
    assert entries[0]['characters'] == ['Ava']
    assert all(entries[1][k] == v for k,v in feature.items())
    assert entries[1]['created_at'] == call('PUT', f'/productions/{feature_id}', feature)['created_at']
    call('PUT', production, {'name':'Sketch','sketch_ids':[feature_id]}, 422)
    call('PUT', production, {'name':'Sketch','sketch_ids':[other_rid]}, 404)
    call('PUT', production, {'name':'Sketch','sketch_ids':[rid,rid]}, 422)
    call('PUT', f'/productions/{other_rid}', {'name':'Sketch','cover_media_id':image}, 404)
    call('PUT', scene, {**body,'image_media_id':image})
    call('POST', project+'/documents', {'name':'Prompt','text':'Global style.','kind':'global_prompt'}, 201)
    call('PUT', scene+'/approval', {'approved':True,'evidence':'Geprüft'})
    call('GET', scene+'/export')
    assert not call('GET', scene).get('created')
    assert call('PUT', scene+'/created?created=true')['created']
    assert call('PUT', scene, body)['created']  # Preview-only edits do not reopen the scene.
    assert not call('PUT', scene, {**body,'action':'New action.'}).get('created')
    call('POST', scene+'/dialogue', {'speaker_id':aid,'text':'Hello'}, 201)
    call('DELETE', project, code=204)
    assert [p['id'] for p in call('GET','/projects')] == [other]
    call('GET', scene, code=404)
    call('GET', f'/media/{image}', code=404)
    call('GET', f'/media/{global_image}')  # Same stored bytes, independent global record.


def test_scene_assets_are_local_and_remapped_on_duplicate(studio):
    _, call = studio
    pid, rid, _, sid, body = create(call)
    path = f'/scenes/{sid}'
    character = call('POST', path+'/assets', {'name':'Szenengast','kind':'character'}, 201)['id']
    location = call('POST', path+'/assets', {'name':'Küche','kind':'location'}, 201)['id']
    shared = call('POST', '/assets/global', {'name':'Park','kind':'location'}, 201)['id']
    assert {character, location, shared} <= {a['id'] for a in call('GET', path+'/assets')}
    assert character not in {a['id'] for a in call('GET',f'/projects/{pid}/assets')}
    selected = {**body,'characters':[character],'location_id':location,'mode':'text'}
    call('PUT', path, selected)
    call('POST', path+'/dialogue', {'speaker_id':character,'text':'Hello'}, 201)
    assert 'Szenengast' in call('GET', path+'/package')['prompt']
    call('POST', f'/productions/{rid}/scenes', selected, 404)
    duplicate = call('POST', path+'/duplicate', code=201)
    assert duplicate['characters'][0] != character and duplicate['location_id'] != location
    copy_path = f"/scenes/{duplicate['id']}"
    assert call('GET', copy_path)['dialogue'][0]['speaker_id'] == duplicate['characters'][0]
    call('DELETE', path, code=204)
    assert 'Küche' in call('GET', copy_path+'/package')['prompt']
    call('PUT', f'/assets/{character}', {'name':'Gone','kind':'character'}, 404)


def test_scene_location_from_grouped_library(studio):
    _, call = studio
    pid, _, _, sid, body = create(call)
    project = f'/projects/{pid}'
    path = f'/scenes/{sid}'
    png = BytesIO()
    Image.new('RGB', (512, 512)).save(png, 'PNG')
    mid = call('POST', project+'/media', code=201, files={'file': ('living.png', png.getvalue(), 'image/png')})['id']
    room = {'name':'Wohnzimmer','kind':'location','location_group':'Haus Tom & Lisa',
            'media':[{'media_id':mid,'role':'Vorschaubild'}]}
    aid = call('POST', project+'/assets', room, 201)['id']
    bar = call('POST', '/assets/global', {'name':'Kneipe','kind':'location'}, 201)
    assert bar['location_group'] == ''
    updated = call('PUT', f'/assets/{aid}', {**room,'name':'Wohnzimmer unten'})
    entries = {a['id']:a for a in call('GET', path+'/assets')}
    assert entries[aid] == updated and entries[aid]['location_group'] == room['location_group']
    assert entries[aid]['media'][0]['media_id'] == mid and bar['id'] in entries
    assert call('PUT', path, {**body,'location_id':aid})['location_id'] == aid


def test_import_and_project_scope(studio):
    _, call = studio
    for _ in range(2):
        call('POST','/import/stone-aige')
    assets = call('GET','/projects/stone-aige/assets')
    assert sum(len(a['media']) for a in assets if a['kind']=='character') == 49
    assert len(call('GET','/projects/stone-aige/media')) == 50
    assert {a['name'] for a in assets if not a['active']} == {'Max','Mia'}
    assert len([d for d in call('GET','/projects/stone-aige/documents') if d['active']]) == 8
    assert all(not a['rights_evidence'] for a in assets)
    _, _, _, sid, body = create(call)
    call('PUT',f'/scenes/{sid}',{**body,'characters':['SA-C101']},404)


def test_scene_order_and_silent_golden(studio):
    _, call = studio
    pid, rid, _, sid, _ = create(call)
    copy = call('POST',f'/scenes/{sid}/duplicate',code=201)['id']
    order = f'/productions/{rid}/scene-order'
    call('PUT',order,{'ids':[copy,copy]},422)
    assert [s['id'] for s in call('PUT',order,{'ids':[copy,sid]})] == [copy,sid]
    call('DELETE',f'/scenes/{copy}',code=204)
    for name in ('G1','G2'):
        call('POST',f'/projects/{pid}/documents',{'name':name,'text':'Global style.','kind':'global_prompt'},201)
    result = call('GET',f'/scenes/{sid}/package')
    assert result['prompt'] == ('Global style.\n\nOverview: Ava opens a door.\n\n'
                                'Overall Setup: Who: No cast specified.\nWhere: No specific location assigned.\n\n'
                                'Action/Dialogue: Ava opens a door.\n\n'
                                'Camera: No camera constraint.\n\n'
                                'Sound:\nNo spoken dialogue or voice-over.\n\n'
                                'Look: Follow the supplied style constraints.\n')
    one = call('GET',f'/scenes/{sid}/export')
    assert one == call('GET',f'/scenes/{sid}/export')
    with ZipFile(BytesIO(one)) as z:
        assert set(z.namelist()) == {'prompt.txt','scene.json','manifest.json','ENTWURF.txt'}


def test_audio_roundtrip_and_dialogue_lock(studio):
    if not shutil.which('ffprobe'):
        pytest.skip('ffprobe required')
    _, call = studio
    pid, _, aid, sid, body = create(call, True)
    data = BytesIO()
    with wave.open(data,'wb') as w:
        w.setparams((1,2,8000,0,'NONE','not compressed'))
        w.writeframes(b'\x00' * 48000)
    audio = data.getvalue()
    mid = call('POST',f'/projects/{pid}/media',code=201,files={'file':('../original.wav',audio)})['id']
    line = {'text':'  Hi, Zoë.\nWait—what?  ','speaker_id':aid}
    lid = call('POST',f'/scenes/{sid}/dialogue',line,201)['id']
    call('PUT',f'/dialogue/{lid}/approval',{'approved':True})
    call('PUT',f'/dialogue/{lid}',{**line,'text':'Changed'},409)
    scene = {**body,'mode':'external','tracks':[{'media_id':mid,'speaker_id':aid}]}
    call('PUT',f'/scenes/{sid}',scene)
    with ZipFile(BytesIO(call('GET',f'/scenes/{sid}/export'))) as z:
        manifest = json.loads(z.read('manifest.json'))
        item = manifest['media'][0]
        assert item['path'] == 'media/audio-01.wav' and item['label'] == '@Audio1'
        assert item['sha256'] == hashlib.sha256(audio).hexdigest()
        assert z.read(item['path']) == audio
        assert ('Ava: '+line['text']).encode() in z.read('prompt.txt')
        assert json.loads(z.read('scene.json'))['dialogue'][0]['text'] == line['text']
    call('PUT',f'/scenes/{sid}',{**scene, 'duration':2})
    assert 'überschreitet' in str(call('GET',f'/scenes/{sid}/export',code=422))
    call('PUT',f'/dialogue/{lid}/approval',{'approved':False})
    call('PUT',f'/dialogue/{lid}',{**line,'text':'Changed'})
    assert call('GET',f'/scenes/{sid}')['tracks'] == []


def test_frame_conflicts_and_missing_file(studio, tmp_path):
    _, call = studio
    pid, _, _, sid, body = create(call)
    images = []
    for color in ('red','blue'):
        out = BytesIO(); Image.new('RGB',(256,256),color).save(out,'PNG')
        images.append(call('POST',f'/projects/{pid}/media',code=201,files={'file':('a.png',out.getvalue())}))
    refs = [{'media_id':m['id'],'role':r} for m,r in zip(images,['start_frame','style'])]
    call('PUT',f'/scenes/{sid}',{**body,'references':refs})
    assert 'Frames plus' in str(call('GET',f'/scenes/{sid}/export',code=422))
    (tmp_path/'media'/images[0]['sha256']).unlink()
    assert 'Datei fehlt' in str(call('GET',f'/scenes/{sid}/export',code=422))


def test_stone_aige_draft_is_not_production(studio):
    _, call = studio
    call('POST','/import/stone-aige')
    rid = call('POST','/projects/stone-aige/productions',{'name':'Sketch'},201)['id']
    tom = next(a for a in call('GET','/projects/stone-aige/assets') if a['id']=='SA-C101')
    ref = next(x for x in tom['media'] if x['role']=='character_sheet')
    sid = call('POST',f'/productions/{rid}/scenes',{'name':'Tom','action':'Tom sits down.','characters':[tom['id']],
               'references':[{'role':'identity','asset_id':tom['id'],'media_id':ref['media_id']}]},201)['id']
    result = call('GET',f'/scenes/{sid}/package')
    assert result['prompt'] and result['warnings'] and result['manifest']['media'][0]['label'] == '@Image1'
    assert call('GET',f'/scenes/{sid}/package?mode=production')['prompt'] is None