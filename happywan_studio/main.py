import hmac
import os
import secrets
from pathlib import Path

from fastapi import FastAPI, Form, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse

from .api import router
from .storage import ROOT, Store

WEB = Path(__file__).with_name('web')


def create_app(data_dir=None, token=None):
    store = Store(data_dir or os.environ.get('HAPPYWAN_DATA', ROOT / 'var'))
    token_file = store.path / 'access-token'
    if token is None:
        try:
            with os.fdopen(os.open(token_file, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), 'w') as f:
                f.write(secrets.token_urlsafe(32))
        except FileExistsError:
            pass
        token = token_file.read_text().strip()
    if not token:
        raise RuntimeError('Empty access token')
    session = secrets.token_urlsafe(32)
    app = FastAPI(title='HappyWan Studio', docs_url=None, redoc_url=None, openapi_url=None)

    def matches(value, expected):
        return hmac.compare_digest(value.encode(), expected.encode())

    @app.middleware('http')
    async def local_only(request: Request, call_next):
        host = request.headers.get('host', '')
        origin = request.headers.get('origin')
        if host.split(':')[0] not in ('127.0.0.1', 'localhost') or request.headers.get('sec-fetch-site') == 'cross-site':
            return JSONResponse({'detail': 'Nur Loopback-Zugriff erlaubt'}, 403)
        if origin and origin != f'http://{host}':
            return JSONResponse({'detail': 'Fremder Origin'}, 403)
        browser = matches(request.cookies.get('happywan_session', ''), session)
        bearer = matches(request.headers.get('authorization', ''), 'Bearer ' + token)
        write = request.method not in ('GET', 'HEAD', 'OPTIONS')
        if write and ((browser and not bearer) or request.url.path == '/login') and origin != f'http://{host}':
            return JSONResponse({'detail': 'Gleichursprünglicher Origin für Schreibzugriffe erforderlich'}, 403)
        if request.url.path.startswith('/api/') and not (browser or bearer):
            return JSONResponse({'detail': 'Lokale Autorisierung erforderlich'}, 401)
        response = await call_next(request)
        response.headers['Cache-Control'] = 'no-store'
        response.headers['X-Content-Type-Options'] = 'nosniff'
        response.headers['Content-Security-Policy'] = "default-src 'self'; style-src 'self'; frame-ancestors 'none'; form-action 'self'; object-src 'none'; base-uri 'none'"
        return response

    @app.get('/')
    def home(request: Request):
        if matches(request.cookies.get('happywan_session', ''), session):
            return FileResponse(WEB / 'index.html')
        return HTMLResponse('''<!doctype html><html lang="de"><meta charset="utf-8"><title>HappyWan Studio</title>
        <link rel="stylesheet" href="/studio.css"><main><h1>HappyWan Studio</h1><p>Lokales Zugriffstoken aus <code>var/access-token</code> eingeben.</p>
        <form action="/login" method="post"><label>Token <input type="password" name="key" required></label><button>Anmelden</button></form></main>''')

    @app.post('/login')
    def login(key: str = Form()):
        if not matches(key, token):
            return HTMLResponse('Ungültiges Token. <a href="/">Zurück</a>', 401)
        response = RedirectResponse('/', 303)
        response.set_cookie('happywan_session', session, httponly=True, samesite='strict')
        return response

    @app.get('/studio.js')
    def js():
        return FileResponse(WEB / 'studio.js', media_type='text/javascript')

    @app.get('/studio.css')
    def css():
        return FileResponse(WEB / 'studio.css', media_type='text/css')

    @app.get('/api/v1/schema')
    def schema():
        return app.openapi()

    app.include_router(router(store))
    return app