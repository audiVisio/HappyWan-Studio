"""Read-only Studio integration probe; requests inference, not model loading."""
import base64
import io
import json
import os
import urllib.request

from PIL import Image


def request(path, data=None):
    token = os.environ.get('LM_STUDIO_TOKEN')
    headers = {'Content-Type': 'application/json'}
    if token:
        headers['Authorization'] = f'Bearer {token}'
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open(urllib.request.Request('http://127.0.0.1:1234' + path, json.dumps(data).encode() if data else None, headers), timeout=90) as result:
        return json.load(result)


def main():
    models = request('/api/v1/models')['models']
    model = next(m for m in models if m.get('loaded_instances') and (m.get('capabilities') or {}).get('vision'))
    model_id = model['loaded_instances'][0]['id']
    print(f'Loaded vision model: {model_id}', flush=True)
    schema = {'type':'object', 'properties':{'answer':{'type':'string'}}, 'required':['answer'], 'additionalProperties':False}
    base = {'model':model_id, 'max_tokens':1024, 'temperature':0, 'chat_template_kwargs':{'enable_thinking':False},
            'response_format':{'type':'json_schema','json_schema':{'name':'probe','strict':True,'schema':schema}}}
    image = io.BytesIO()
    Image.new('RGB', (256,256), (255,0,0)).save(image, 'PNG')
    url = 'data:image/png;base64,' + base64.b64encode(image.getvalue()).decode()
    for label, content, expected in [('text', 'Return the word green as the answer. Do not reason.', 'green'),
                                      ('vision', [{'type':'text','text':'What is the main color of this image? Answer with one English word. Do not reason.'},
                                                  {'type':'image_url','image_url':{'url':url}}], 'red')]:
        try:
            result = request('/v1/chat/completions', {**base, 'messages':[{'role':'user','content':content}]})
            choice = result['choices'][0]
            if not (choice['message'].get('content') or '').strip():
                raise ValueError(f"Empty content (finish_reason={choice.get('finish_reason')})")
            answer = json.loads(choice['message']['content'])
            assert set(answer) == {'answer'} and answer['answer'].strip().lower() == expected
            print(f'{label}: OK', flush=True)
        except Exception as e:
            print(f'{label}: {type(e).__name__}: {e}', flush=True)


if __name__ == '__main__':
    main()