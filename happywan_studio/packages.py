import json
import re
from io import BytesIO
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from .storage import children, digest, scoped


def build(db, store, scene, production, project, mode):
    pid = project['id']
    errors, warnings, gates, files, manifest = [], [], [], [], []
    lines = children(db, 'dialogue', scene['id'])
    cast = {id_: scoped(db, 'asset', id_, pid) for id_ in scene['characters']}
    location = scoped(db, 'asset', scene['location_id'], pid) if scene['location_id'] else None
    counters = {'image': 0, 'audio': 0}
    seen = set()

    def media_entry(item, role, kind):
        media = scoped(db, 'media', item['media_id'], pid)
        if media['type'] != kind:
            errors.append(f'{role}: falscher Medientyp')
            return None
        path = store.file(media)
        try:
            valid = path.is_file() and digest(path) == media['sha256']
        except OSError:
            valid = False
        if not valid:
            errors.append(f"Datei fehlt oder wurde geändert: {media['name']}")
            return None
        if media['sha256'] in seen:
            errors.append(f"Medium mehrfach zugeordnet: {media['name']}")
            return None
        seen.add(media['sha256'])
        counters[kind] += 1
        label = f'@{kind.title()}{counters[kind]}'
        filename = f"media/{kind}-{counters[kind]:02d}{media['extension']}"
        manifest.append({**item, 'role': role, 'label': label, 'path': filename, 'sha256': media['sha256'],
                         'original_name': media['name'], 'size': media['size'], 'type': kind,
                         **({'duration': media['duration']} if kind == 'audio' else {})})
        files.append((filename, path, media['sha256']))
        return label, media

    mapping = []
    roles = [r['role'] for r in scene['references']]
    frames = {'start_frame', 'end_frame'}
    if any(roles.count(role) > 1 for role in frames) or ('end_frame' in roles and 'start_frame' not in roles):
        errors.append('Je ein Start-/Endframe; Endframe setzt Startframe voraus')
    if frames.intersection(roles) and (set(roles) - frames or scene['tracks']):
        errors.append('Frames plus andere Referenzen/Tracks sind im konservativen Web-MVP nicht freigegeben')
    if frames.intersection(roles) and scene['aspect'] != 'Adaptive':
        warnings.append('Adaptive ist für Start-/Endframes empfohlen')
    identities = set()
    used_assets = dict(cast)
    if location:
        used_assets[location['id']] = location
    for ref in scene['references']:
        role = ref['role']
        asset = scoped(db, 'asset', ref['asset_id'], pid) if ref['asset_id'] else None
        if asset:
            used_assets[asset['id']] = asset
            if not any(m['media_id'] == ref['media_id'] for m in asset['media']):
                errors.append(f"Bildzuordnung ist nicht mehr aktuell: {asset['name']}")
        if role == 'identity' and asset:
            identities.add(asset['id'])
        if project['strict']:
            if not asset:
                gates.append(f'Rechte-/Freigabenachweis für {role} fehlt')
            elif not any(m['media_id'] == ref['media_id'] and m['visual_approved'] for m in asset['media']):
                gates.append(f"Visuelle Freigabe fehlt: {asset['name']}")
        entry = media_entry(ref, role, 'image')
        if entry:
            target = f" ({asset['name']})" if asset else ''
            description = {'identity': 'character identity only', 'location': 'location identity only', 'prop': 'prop identity only',
                           'style': 'visual style only; do not copy identities', 'start_frame': 'start frame', 'end_frame': 'end frame'}[role]
            mapping.append(f'{entry[0]}: {description}{target}.')

    speakers = {line['speaker_id'] for line in lines}
    track_speakers = set()
    duration_sum = 0
    track_text = []
    for track in scene['tracks']:
        speaker = track['speaker_id']
        if speaker:
            track_speakers.add(speaker)
            if scene['mode'] != 'external':
                errors.append('Sprechtracks sind nur im Modus externer Dialog zulässig')
            if speaker not in speakers:
                errors.append('Dem Sprechtrack fehlt zugeordneter Dialogtext')
            if not track['review_evidence']:
                gates.append(f"Prüfnachweis für Track fehlt: {cast[speaker]['name']}")
        entry = media_entry(track, 'dialogue_audio' if speaker else 'sound_reference', 'audio')
        if entry:
            label, media = entry
            seconds = media['duration']
            duration_sum += seconds
            if not 2 <= seconds <= 45:
                errors.append(f'{label}: Audio muss 2–45 Sekunden lang sein')
            if scene['duration'] != 'auto' and track['start'] + seconds > scene['duration'] + 0.000001:
                errors.append(f'{label}: Startversatz plus Laufzeit überschreitet Szenendauer')
            if speaker:
                track_text.append(f"Use {label} as the original dialogue recording for {cast[speaker]['name']} at {track['start']:g}s. Preserve words, voice, pauses and timing. Lip-sync to this recording.")
            else:
                track_text.append(f'Use {label} as a sound reference at {track["start"]:g}s, not as dialogue.')
    if counters['image'] > 50 or counters['audio'] > 10 or duration_sum > 45:
        errors.append('Medienanzahl oder Gesamtaudiolaufzeit über dem Profil-Limit')
    if sum(item['size'] for item in manifest) > 120_000_000:
        errors.append('Das lokale ZIP-Profil erlaubt insgesamt höchstens 120 MB Medien pro Szene')
    if scene['duration'] == 'auto' and scene['tracks']:
        warnings.append('Auto: tatsächliche Szenenlänge und Audiopassung im Web-Studio prüfen')
    if scene['mode'] == 'silent' and lines:
        errors.append('Wortlose Szene enthält Dialoge')
    if scene['mode'] in ('text', 'external') and not lines:
        errors.append('Für den gewählten Dialogmodus fehlt Dialogtext')
    if scene['mode'] == 'external' and (not speakers or not speakers.issubset(track_speakers)):
        errors.append('Im externen Modus braucht jeder Sprecher einen zugeordneten Track')
    if not scene['action'].strip():
        errors.append('Handlung fehlt')
    if project['strict']:
        for id_, asset in used_assets.items():
            if not asset['rights_evidence']:
                gates.append(f"Rechtenachweis fehlt: {asset['name']}")
            if id_ in cast and asset['recurring']:
                if id_ not in identities or not asset['registration_evidence'] or not asset['visual_test_evidence']:
                    gates.append(f"Identitätsreferenz, Registrierungs- oder visueller Testnachweis fehlt: {asset['name']}")
                if id_ in speakers and (id_ not in track_speakers or not asset['voice_id'] or not asset['voice_evidence'] or not asset['audiovisual_test_evidence']):
                    gates.append(f"Track, Stimmfreigabe oder audiovisueller Testnachweis fehlt: {asset['name']}")
    if (project['strict'] or 'script' in project['approval_points']) and not production.get('script_approval'):
        gates.append('Kreativ-/Drehbuchfreigabe fehlt')
    if (project['strict'] or 'dialogue' in project['approval_points']) and any(not line.get('approved') for line in lines):
        gates.append('Dialogfreigabe fehlt')
    if (project['strict'] or 'package' in project['approval_points']) and not scene.get('package_approval'):
        gates.append('Paket-/Technikfreigabe fehlt')

    globals_ = list(dict.fromkeys(d['text'] for d in children(db, 'document', pid) if d['kind'] == 'global_prompt' and d['active'] and d['text'].strip()))

    # Projekt-spezifische Prompt-Bestandteile
    global_prompt_text = project.get('global_prompt', '').strip()
    style_bible_text = project.get('style_bible', '').strip()
    scene_overview = project.get('scene_overview', '').strip()
    scene_setup = project.get('scene_setup', '').strip()
    scene_action_template = project.get('scene_action', '').strip()

    # Automatische Einbindung prüfen
    if project.get('include_global_prompt', True) and global_prompt_text:
        globals_ = [global_prompt_text] + globals_
    elif not globals_ and project.get('include_global_prompt', True):
        gates.append('Aktiver Global Prompt fehlt')

    if project.get('include_style_bible', True) and style_bible_text:
        globals_ = globals_ + [style_bible_text]

    fields = [scene_overview, scene_setup, scene_action_template, scene['action']]
    fields.extend(scene[k] for k in ('camera', 'movement', 'direction', 'sound'))
    if location:
        fields.extend([location['name'], location['description']])
    fields.extend(a['name'] + ' ' + a['description'] for a in used_assets.values())
    fields.extend(line['text'] for line in lines)
    if any(re.search(r'@(?:Image|Audio|Video)\d+', s, re.I) for s in fields + globals_):
        errors.append('Referenzmarker nicht manuell eingeben; Studio weist sie anhand der Upload-Liste zu')
    if any(g in s for s in fields for g in globals_):
        errors.append('Global Prompt ist in einem Szenenfeld doppelt enthalten')
    if project['strict'] and not globals_:
        gates.append('Aktiver Global Prompt fehlt')
    sound = [scene['sound']] if scene['sound'] else []
    sound += track_text
    if scene['mode'] == 'silent':
        sound.append('No spoken dialogue or voice-over.')
    sound += [f"{cast[line['speaker_id']]['name']}: {line['text']}" for line in lines]

    # Prompt-Abschnitte strukturiert zusammenstellen
    overview_section = scene_overview or scene['action']
    setup_section = scene_setup or (
        f"Who: {'; '.join(a['name'] + (': ' + a['description'] if a['description'] else '') for a in cast.values()) or 'No cast specified.'}\n"
        f"Where: {((location['name'] + (': ' + location['description'] if location['description'] else '')) if location else 'No specific location assigned.')}"
    )
    action_section = scene_action_template + ('\n\n' + scene['action'] if scene_action_template and scene['action'] else scene['action'])

    sections = [*globals_,
                '\n'.join(mapping),
                'Overview: ' + overview_section,
                'Overall Setup: ' + setup_section,
                'Action/Dialogue: ' + action_section,
                'Camera: ' + ('; '.join(filter(None, (scene['camera'], scene['movement']))) or 'No camera constraint.'),
                'Sound:\n' + '\n'.join(sound),
                'Look: ' + (project['style'] or 'Follow the supplied style constraints.'),
                scene['direction']]
    prompt = '\n\n'.join(filter(None, sections)) + '\n'
    if len(prompt) > 25000:
        errors.append('Prompt länger als 25.000 Zeichen')
    warnings.extend(gates if mode == 'draft' else [])
    if mode == 'production':
        errors.extend(gates)
    parameters = {**{k: scene[k] for k in ('duration', 'resolution', 'aspect')}, 'fps': 24,
                  'profile': 'happywan-web-mvp', 'duration_setting': -1 if scene['duration'] == 'auto' else scene['duration']}
    return {'prompt': prompt if not errors else None, 'errors': errors, 'warnings': warnings,
            'manifest': {'status': 'DRAFT_NOT_APPROVED' if mode == 'draft' else 'PRODUCTION', 'parameters': parameters, 'media': manifest},
            'scene': {**scene, 'dialogue': lines, 'parameters': parameters}}, files


def archive(package, files):
    out = BytesIO()
    with ZipFile(out, 'w') as zip_:
        def write(name, data):
            zip_.writestr(ZipInfo(name), data, compress_type=ZIP_DEFLATED)
        write('prompt.txt', package['prompt'].encode())
        if package['manifest']['status'] == 'DRAFT_NOT_APPROVED':
            write('ENTWURF.txt', 'ENTWURF – NICHT PRODUKTIONS-/UPLOADFREIGEGEBEN\n'.encode())
        for name, value in [('scene.json', package['scene']), ('manifest.json', package['manifest'])]:
            write(name, json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True).encode())
        for name, path, expected in files:
            from hashlib import sha256
            data = path.read_bytes()
            if sha256(data).hexdigest() != expected:
                raise OSError('Medium während des Exports geändert')
            write(name, data)
    return out.getvalue()