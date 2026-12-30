import json
import os
import subprocess
import tempfile
from pathlib import Path

from PIL import Image, UnidentifiedImageError

from .storage import add, children, digest, fail


IMAGE_EXT = {'PNG': '.png', 'JPEG': '.jpg', 'WEBP': '.webp', 'GIF': '.gif', 'BMP': '.bmp', 'TIFF': '.tiff'}


def inspect(path):
    size = path.stat().st_size
    try:
        with Image.open(path) as image:
            w, h = image.size
            if image.format not in IMAGE_EXT or not (240 <= min(w,h) <= max(w,h) <= 8000) or max(w,h) > 8*min(w,h) or size > 30_000_000:
                fail('Bildformat, Dateigröße oder Bildabmessungen außerhalb des MVP-Profils')
            image.verify()
            return dict(type='image', width=w, height=h, extension=IMAGE_EXT[image.format], size=size)
    except UnidentifiedImageError:
        pass
    except (OSError, ValueError, Image.DecompressionBombError):
        fail('Ungültige Bilddatei')
    if size > 15_000_000:
        fail('Audio darf höchstens 15 MB groß sein')
    try:
        result = subprocess.run(['ffprobe', '-v', 'error', '-protocol_whitelist', 'file', '-format_whitelist', 'wav,mp3', '-show_entries', 'format=format_name,duration:stream=codec_type', '-of', 'json', str(path)],
                                check=True, capture_output=True, timeout=8)
        info = json.loads(result.stdout)
        fmt = info['format']['format_name']
        seconds = float(info['format']['duration'])
        if fmt not in ('wav', 'mp3') or not (0 < seconds <= 3600) or not any(s['codec_type'] == 'audio' for s in info['streams']):
            raise ValueError
    except FileNotFoundError:
        fail('Für Audioanalyse ist ffprobe erforderlich', 503)
    except (subprocess.SubprocessError, KeyError, ValueError):
        fail('Keine unterstützte WAV-/MP3-Datei mit messbarer Laufzeit')
    return dict(type='audio', duration=seconds, extension='.'+fmt, size=size)


def register(db, store, project, path, name, source=None):
    sha = digest(path)
    for row in children(db, 'media', project):
        if row['sha256'] == sha and (not row.get('source') or source):
            return row
    data = inspect(path)
    if source is None:
        os.replace(path, store.path / 'media' / sha)
    return add(db, 'media', {**data, 'sha256': sha, 'name': Path(name).name, 'source': source}, project)


def upload(db, store, project, file):
    with tempfile.NamedTemporaryFile(dir=store.path, delete=False) as tmp:
        path = Path(tmp.name)
        try:
            remaining = 30_000_000
            while chunk := file.file.read(1024 * 1024):
                remaining -= len(chunk)
                if remaining < 0:
                    fail('Upload zu groß', 413)
                tmp.write(chunk)
            tmp.close()
            return register(db, store, project, path, file.filename or 'media')
        finally:
            path.unlink(missing_ok=True)