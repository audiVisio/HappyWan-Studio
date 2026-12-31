from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

Name = Annotated[str, Field(min_length=1, max_length=200, pattern=r'\S')]


class Input(BaseModel):
    model_config = ConfigDict(extra='forbid')


class Project(Input):
    name: Name
    # Globale Projektanweisungen (unveränderlicher Kern)
    global_prompt: str = ''           # StoneAige-Global-Prompt-v2.2.txt
    style_bible: str = ''             # StoneAige-Style-Bible.txt
    production_guide: str = ''        # StoneAige-Production-Guide.txt

    # Szenen-Prompt-Vorlagen (individuell pro Projekt als Standard)
    scene_overview: str = ''          # Overview: Zusammenfassung der Szene
    scene_setup: str = ''             # Overall Setup: Wer/Wo/Wann/Ton
    scene_action: str = ''            # Action/Dialogue: Handlung + Dialoge + Pointe

    # Automatische Einbindung globaler Dokumente
    include_global_prompt: bool = True      # Global Prompt automatisch in alle Szenen?
    include_style_bible: bool = True        # Style Bible Regeln einbeziehen?

    # Legacy-Felder für Abwärtskompatibilität
    instructions: str = ''
    style: str = ''
    language: str = 'English'
    strict: bool = False
    models: dict[str, str] = Field(default_factory=dict)
    approval_points: list[Literal['script', 'dialogue', 'package']] = Field(default_factory=list)


class Document(Input):
    name: Name
    text: str
    kind: Literal['knowledge', 'global_prompt'] = 'knowledge'
    active: bool = True
    tags: list[str] = Field(default_factory=list)


class AssetMedia(Input):
    media_id: str
    role: Name
    visual_approved: bool = False


class Asset(Input):
    name: Name
    kind: Literal['character', 'location', 'prop', 'style', 'direction']
    description: str = ''
    catalog_id: str = ''
    location_group: str = Field(default='', max_length=200)
    recurring: bool = False
    active: bool = True
    rights_evidence: str = ''
    registration_evidence: str = ''
    visual_test_evidence: str = ''
    audiovisual_test_evidence: str = ''
    voice_id: str = ''
    voice_model: str = 'eleven_v4'
    voice_settings: dict[str, float] = Field(default_factory=dict)
    voice_evidence: str = ''
    media: list[AssetMedia] = Field(default_factory=list)


class Production(Input):
    name: Name
    briefing: str = ''
    script: str = ''
    topic: str = ''
    category: str = ''
    cover_media_id: str | None = None
    sketch_ids: list[str] = Field(default_factory=list)


class Reference(Input):
    media_id: str
    role: Literal['identity', 'location', 'prop', 'style', 'start_frame', 'end_frame']
    asset_id: str | None = None


class Track(Input):
    media_id: str
    speaker_id: str | None = None
    start: float = Field(default=0, ge=0, le=45, allow_inf_nan=False)
    review_evidence: str = ''


class Scene(Input):
    name: Name
    image_media_id: str | None = None
    action: str = ''
    camera: str = ''
    movement: str = ''
    direction: str = ''
    sound: str = ''
    characters: list[str] = Field(default_factory=list)
    location_id: str | None = None
    duration: Literal['auto'] | Annotated[int, Field(ge=2, le=45, strict=True)] = 8
    resolution: Literal['480p', '720p', '1080p'] = '720p'
    aspect: Literal['16:9', '4:3', '1:1', '3:4', '9:16', '21:9', 'Adaptive'] = '16:9'
    mode: Literal['silent', 'text', 'external'] = 'silent'
    references: list[Reference] = Field(default_factory=list, max_length=60)
    tracks: list[Track] = Field(default_factory=list, max_length=20)


class Dialogue(Input):
    speaker_id: str
    text: Annotated[str, Field(min_length=1, max_length=25000, pattern=r'\S')]


class Order(Input):
    ids: list[str]


class Approval(Input):
    approved: bool
    evidence: str = ''