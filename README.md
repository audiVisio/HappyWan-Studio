# HappyWan Studio

Lokaler Szeneneditor und Exportwerkzeug für das manuelle HappyWan-Web-Studio. P0–P2 benötigen zur Laufzeit keinen Cloud-Dienst und kein LLM.

## Start auf macOS

Voraussetzungen: `uv`, Python 3.12 oder neuer; für WAV/MP3 muss `ffprobe` im `PATH` liegen (Teil von FFmpeg). Die erstmalige Installation lädt Python-Abhängigkeiten; der anschließende Betrieb benötigt sie nur lokal.

```sh
cd /Users/audivisio/Apps/HappyWan-Studio
uv sync --locked --python 3.12
uv run --locked uvicorn happywan_studio.main:create_app --factory --host 127.0.0.1 --port 8765 --no-proxy-headers
```

Im Browser `http://127.0.0.1:8765/` öffnen und das Token aus `var/access-token` eingeben. Nicht mit `--host 0.0.0.0` starten oder per Tunnel veröffentlichen. Die Schnittstelle ist für ein vertrauenswürdiges lokales Benutzerkonto vorgesehen, nicht für mehrere Benutzer. `HAPPYWAN_DATA` kann auf ein alternatives Datenverzeichnis zeigen. Für ein Backup Studio beenden und dieses Verzeichnis sowie den referenzierten Projektbestand sichern.

## SQLite-Backup auf macOS

```sh
cd /Users/audivisio/Apps/HappyWan-Studio
.venv/bin/python -m happywan_studio.backup
```

Der Befehl erzeugt auch bei laufendem Studio eine datierte, mit `PRAGMA integrity_check` geprüfte Kopie in `~/Library/Application Support/HappyWan Studio/Backups`. Mit `--data-dir` bzw. `HAPPYWAN_DATA` lässt sich die Quelle ändern; mit `--destination` das Ziel. Alte Kopien werden nicht automatisch gelöscht.

Auf diesem Mac startet der LaunchAgent `~/Library/LaunchAgents/local.happywan-studio.sqlite-backup.plist` das Backup beim Laden (normalerweise bei der Anmeldung) und täglich um 10:00 Uhr Ortszeit, solange der Benutzer angemeldet ist. Er verwendet ausdrücklich das Standard-Datenverzeichnis `var`; bei einem Wechsel von `HAPPYWAN_DATA` auch den Agenten anpassen und neu laden. Die Protokolle stehen in `~/Library/Logs/HappyWan Studio/`.

Zur Wiederherstellungsprobe eine Sicherung als `studio.sqlite3` in ein separates Test-Datenverzeichnis kopieren und Studio mit `HAPPYWAN_DATA` auf dieses Verzeichnis starten. Für eine vollständige Wiederherstellung sind auch die Medien aus dem Datenverzeichnis und die referenzierten Projektdateien nötig. Die lokale SQLite-Sicherung ersetzt kein Backup auf einem separaten, verschlüsselten Laufwerk.

## Manueller Ablauf

1. Unter **Projekte** den Stone-Aige-Import ansehen und bestätigen, oder ein eigenes Projekt anlegen. Der Import ist wiederholbar; Bestandsdateien werden nicht geändert. Die sieben Figurenmappen und das getrennte Stilbild werden referenziert, nicht kopiert. Rechte, Registrierung, Stimmen und Konsistenztests bleiben ohne Nachweis offen.
2. Unter **Produktion** ein Briefing und optional ein Drehbuch erfassen und Szenen anlegen. Szenen können verschoben, dupliziert und gelöscht werden. Nach Bedarf Medien und Assets in der **Bibliothek** registrieren.
3. In der **Szene** Handlung, Besetzung, Technik und Referenzen speichern. Für externen Dialog erst Besetzung speichern, dann Dialogzeilen anlegen, zuletzt die vorhandenen WAV/MP3-Aufnahmen mit Sprecher und Startversatz zuordnen. Eine nachträgliche Text- oder Sprecheränderung entfernt die betroffene Track-Zuordnung, nicht die Datei. Ein freigegebener Wortlaut muss vor Änderungen entsperrt werden.
4. **Gespeicherte Szene prüfen** zeigt Prompt, Warnungen und tatsächliche Upload-Reihenfolge. **ZIP exportieren** enthält `prompt.txt`, `scene.json`, `manifest.json` und die verwendeten Originaldateien. Ein Entwurf hat zusätzlich eine Kennzeichnungsdatei und ist keine Genehmigung zum Hochladen oder Generieren. Für den Produktionsmodus müssen die vorgesehenen Nachweise und Freigaben vorliegen.

## REST ohne Browser

Die OpenAPI-Beschreibung ist authentifiziert unter `/api/v1/schema` verfügbar:

```sh
cd /Users/audivisio/Apps/HappyWan-Studio
curl -fsS -H "Authorization: Bearer $(cat var/access-token)" http://127.0.0.1:8765/api/v1/projects
```

`GET/POST /api/v1/import/stone-aige` dient der Vorschau bzw. dem Import. Unter `/api/v1/scenes/{id}/package` stehen Prompt und Validierung bereit; `/api/v1/scenes/{id}/export` liefert das ZIP. Der Query-Parameter `mode` ist `draft` (Standard) oder `production`. Uploads erfolgen als `multipart/form-data` mit Feld `file`.

## Tests und Grenzen

```sh
uv run --locked python -m pytest -q
uv run --locked python -m happywan_studio.probe_lm
```

Der LM-Studio-Probeaufruf nutzt ausschließlich `127.0.0.1:1234`, ein bereits geladenes Vision-Modell und ein synthetisches Testbild. Optional `LM_STUDIO_TOKEN` setzen. Lokaler Befund am 30.12.2026: Die Modellliste meldete `qwen3.5-122b-a10b` als geladen und Vision-fähig, aber Text und Bild lieferten mit aktiviertem JSON-Schema leeren Antwortinhalt. Die Kombination ist damit nicht als kompatibel abgenommen. LM Studio lauschte separat auf `*:1234`; die Einstellung **Serve on Local Network** vor einer produktiven Nutzung abschalten und die Bindung überprüfen. Studio verändert diese Fremdkonfiguration nicht.

Das Web-Profil unterstützt die im Code geprüften Bildformate (PNG, JPEG, WebP, GIF, BMP, TIFF) und WAV/MP3; keine Videoreferenzen oder HEIC/HEIF in P0–P2. Frames plus weitere Referenzen oder Audio werden bis zur Web-Verifikation konservativ blockiert. Die lokale ZIP-Grenze beträgt 120 MB Medien pro Szene. Technische Modelllimits sind keine Garantie für das angemeldete Web-Studio. Freitext, Rechte und Nachweisqualität bleiben menschliche Prüfaufgaben. Nicht enthalten: KI-Arbeitsschritte, MCP, ElevenLabs-Erzeugung, HappyWan-Aufrufe, LAN-Zugriff, Ein-Clip-Export und FCPXML.