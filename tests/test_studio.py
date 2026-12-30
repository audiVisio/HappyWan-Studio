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