'use strict';
const $ = id => document.getElementById(id);
const view = $('view'), status = $('status'), nav = $('nav');
let pid, rid, sid;
let productionFilters = {};
const root = '/api/v1';
function node(tag, text, into) {
  const el = document.createElement(tag);
  if (text !== undefined) el.textContent = text;
  if (into) into.append(el);
  return el;
}
function action(fn) {
  return async event => {
    event?.preventDefault();
    const control = event?.currentTarget;
    const feedback = control?.closest('dialog')?.querySelector('[role="status"]') || status;
    feedback.textContent = ''; feedback.className = '';
    if (control?.tagName === 'BUTTON') control.disabled = true;
    try { await fn(); } catch (e) { feedback.textContent = e.message; feedback.className = 'error'; }
    finally { if (control?.tagName === 'BUTTON') control.disabled = false; }
  };
}
function button(parent, text, fn) { const b = node('button', text, parent); b.type = 'button'; b.onclick = action(fn); return b; }
async function api(path, method = 'GET', body) {
  const upload = body instanceof FormData;
  const r = await fetch(root + path, { method, headers: body && !upload ? {'Content-Type': 'application/json'} : {}, body: body && (upload ? body : JSON.stringify(body)) });
  if (r.status === 401) throw new Error('Sitzung abgelaufen. Bitte Seite neu laden und erneut anmelden.');
  if (!r.ok) { const d = (await r.json()).detail; throw new Error(Array.isArray(d) ? d.map(x => x.msg || x).join(' · ') : d); }
  return r.status === 204 ? null : r.headers.get('content-type').includes('application/zip') ? r.blob() : r.json();
}
function field(parent, label, value = '', type = 'text') {
  const l = node('label', label, parent);
  const el = node(type === 'textarea' ? 'textarea' : 'input', undefined, l);
  if (type !== 'textarea') el.type = type;
  if (type === 'checkbox') { l.className = 'check'; el.checked = Boolean(value); }
  else if (type !== 'file') el.value = value ?? '';
  return el;
}
function select(parent, label, options, value, multi = false) {
  const el = node('select', undefined, node('label', label, parent)); el.multiple = multi;
  const values = Array.isArray(value) ? value : [value];
  for (const [id, label] of options) { const opt = node('option', label, el); opt.value = id; opt.selected = values.includes(id); }
  return el;
}
const opts = (list, empty) => [...(empty ? [['', empty]] : []), ...list.map(x => [x.id, x.name])];
const enums = list => list.map(x => [x,x]);
function form(parent, fn, label = 'Speichern') {
  const f = node('form', undefined, parent);
  return {f, end() { const b = node('button', label, f); b.type = 'submit'; f.onsubmit = action(async () => { if (b.disabled) return; b.disabled = true; try { await fn(); } finally { b.disabled = false; } }); }};
}
function details(parent, title) { const box = node('details', undefined, parent); node('summary', title, box); return box; }
function start(title) {
  view.replaceChildren(); nav.replaceChildren(); node('h1', title, view);
  button(nav, 'Projekte', projects);
  if (pid) { button(nav, 'Produktionen', productionOverview); button(nav, 'Bibliothek', library); }
  if (pid && rid && sid) button(nav, 'Szene', scene);
}
async function projects() {
  const data = await api('/projects'); start('Projekte');
  for (const project of data) {
    const row = node('section', undefined, view); node('h2', project.name, row);
    button(row, 'Produktionen öffnen', async () => {
      if (pid !== project.id) productionFilters = {};
      pid = project.id; await productionOverview();
    });
    button(row, 'Projekt löschen', async () => {
      if (!confirm(`„${project.name}“ samt Produktionen, Szenen und Projektbibliothek endgültig löschen? Globale Einträge und Originaldateien bleiben erhalten.`)) return;
      await api(`/projects/${project.id}`, 'DELETE');
      if (pid === project.id) { pid = rid = sid = null; productionFilters = {}; }
      await projects();
    }).className = 'danger';
    const box = details(row, 'Einstellungen'); projectForm(box, project);
  }
  projectForm(details(view, 'Neues Projekt'), {});
  if (!data.some(x => x.id === 'stone-aige')) {
    const box = node('section', undefined, view);
    button(box, 'Stone-Aige-Import ansehen', async () => {
      const p = await api('/import/stone-aige'); box.replaceChildren();
      node('h2', 'Stone-Aige-Import', box);
      node('p', `${p.documents.length} aktive Dokumente, ${Object.keys(p.characters).length} Figurenmappen und 1 Stilbild. Keine Produktionsfreigabe.`, box);
      node('ul', undefined, box);
      for (const [name,n] of Object.entries(p.characters)) node('li', `${name}: ${n} Bilder`, box.lastChild);
      button(box, 'Importieren', async () => { await api('/import/stone-aige', 'POST'); await projects(); });
    });
  }
}
function projectForm(parent, data) {
  const {f,end} = form(parent, async () => {
    await api(data.id ? `/projects/${data.id}` : '/projects', data.id ? 'PUT' : 'POST', {
      name: name.value,
      global_prompt: globalPrompt.value,
      style_bible: styleBible.value,
      production_guide: productionGuide.value,
      scene_overview: sceneOverview.value,
      scene_setup: sceneSetup.value,
      scene_action: sceneAction.value,
      include_global_prompt: includeGlobalPrompt.checked,
      include_style_bible: includeStyleBible.checked,
      instructions: instructions.value,
      style: style.value,
      language: language.value,
      strict: strict.checked,
      models: data.models || {},
      approval_points: points.filter(([,el]) => el.checked).map(([v]) => v)
    }); await projects();
  });

  // Projektname
  const name = field(f,'Projektname',data.name); name.required = true;

  // Globale Projektanweisungen (unveränderlich)
  const globalPromptSection = details(f, '📋 Globaler Prompt (unveränderlich)');
  globalPromptSection.open = true;
  const globalPrompt = field(globalPromptSection, 'Prompt-Text', data.global_prompt || '', 'textarea');
  const includeGlobalPrompt = field(globalPromptSection, 'Automatisch in alle Szenen-Prompts aufnehmen', data.include_global_prompt ?? true, 'checkbox');

  const styleBibleSection = details(f, '🎨 Stil-Bible (visuelle Regeln)');
  styleBibleSection.open = true;
  const styleBible = field(styleBibleSection, 'Stilregeln', data.style_bible || '', 'textarea');
  const includeStyleBible = field(styleBibleSection, 'Stilregeln in Szenen-Prompts einbeziehen', data.include_style_bible ?? true, 'checkbox');

  const productionGuideSection = details(f, '⚙️ Production Guide (Workflow)');
  productionGuideSection.open = true;
  const productionGuide = field(productionGuideSection, 'Produktionsrichtlinien', data.production_guide || '', 'textarea');

  // Szenen-spezifische Vorlagen (individuell)
  const sceneTemplateSection = details(f, '🎬 Szenen-Prompt-Vorlage (individuell)');
  sceneTemplateSection.open = false;
  const sceneOverview = field(sceneTemplateSection, 'Overview (Zusammenfassung der Szene)', data.scene_overview || '', 'textarea');
  const sceneSetup = field(sceneTemplateSection, 'Overall Setup (Wer/Wo/Wann/Ton)', data.scene_setup || '', 'textarea');
  const sceneAction = field(sceneTemplateSection, 'Action/Dialogue (Handlung + Dialoge + Pointe)', data.scene_action || '', 'textarea');

  // Legacy-Felder (für Abwärtskompatibilität, ausgeblendet)
  const legacySection = details(f, '⚠️ Veraltet (nur für Migration)');
  legacySection.open = false;
  const instructions = field(legacySection, 'Projektanweisungen (alt)', data.instructions || '', 'textarea');
  const style = field(legacySection, 'Stilvorgaben (alt)', data.style || '', 'textarea');

  const language = field(f,'Produktionssprache',data.language || 'English');
  const strict = field(f,'Strenge Produktionsnachweise',data.strict,'checkbox');
  const points = [['script','Drehbuch'],['dialogue','Dialog'],['package','Paket']].map(([v,label]) => [v,field(f,`Pflichtfreigabe: ${label}`,data.approval_points?.includes(v),'checkbox')]);
  end();
}
async function library(mediaOpen = false) {
  const [assets, media, docs] = await Promise.all(['assets','media','documents'].map(x => api(`/projects/${pid}/${x}`)));
  start('Bibliothek');
  const assetsBox = details(view, `Assets (${assets.length})`); assetsBox.open = true;
  assetForm(details(assetsBox, 'Neues Asset'), {}, media);
  for (const a of assets) assetForm(details(assetsBox, `${a.name}${a.active ? '' : ' · inaktiv'}${a.parent_id ? '' : ' · global'}${a.catalog_id ? ' · '+a.catalog_id : ''}`), a, media);
  const docsBox = details(view, `Dokumente (${docs.length})`);
  docForm(details(docsBox,'Neues Dokument'), {}); for (const d of docs) docForm(details(docsBox, d.name), d);
  const mf = details(view,`Medien (${media.length})`); mf.open = mediaOpen;
  uploadForm(mf, () => library(true), true);
  for (const m of media) {
    const row = showMedia(mf, m);
    if (!m.parent_id) node('span', 'Global', row);
    button(row, 'Medium löschen', async () => {
      const scope = m.parent_id ? '' : ' Der globale Eintrag verschwindet aus allen Projektbibliotheken.';
      if (!confirm(`„${m.name}“ aus der Bibliothek löschen?${scope} Die Datei bleibt erhalten.`)) return;
      await api(`/media/${m.id}`, 'DELETE');
      if (mf.isConnected) await library(true);
    }).className = 'danger';
  }
}
function showMedia(parent, m) {
  const row = node('div', undefined, parent); row.className = 'row';
  node('span', m.name + (m.type === 'audio' ? ` · ${m.duration.toFixed(2)} s` : ` · ${m.width}×${m.height}`), row);
  const el = node(m.type === 'image' ? 'img' : 'audio', undefined, row);
  el.src = root + '/media/' + m.id;
  if (m.type === 'image') { el.loading = 'lazy'; el.alt = m.name; } else { el.controls = true; el.preload = 'none'; }
  return row;
}
function uploadForm(parent, reload, global = false) {
  const {f,end} = form(parent, async () => {
    if (!input.files[0]) return;
    const formData = new FormData(); formData.append('file', input.files[0]);
    await api(scope?.checked ? '/media/global' : `/projects/${pid}/media`, 'POST', formData);
    await reload();
  }, 'Datei importieren');
  const input = field(f,'Bild oder WAV/MP3', '', 'file'); input.required = true;
  const scope = global && field(f,'Global verfügbar',false,'checkbox'); end();
}
function docForm(parent,d) {
  const {f,end} = form(parent, async () => {
    await api(d.id ? `/documents/${d.id}` : `/projects/${pid}/documents`, d.id ? 'PUT' : 'POST', {
      name: name.value, text: text.value, kind: kind.value, active: active.checked,
      tags: tags.value.split(',').map(t => t.trim()).filter(Boolean)
    }); await library();
  });
  const name = field(f,'Titel',d.name), text = field(f,'Text',d.text,'textarea'); name.required = true;
  const kind = select(f,'Typ',[['knowledge','Wissen'],['global_prompt','Global Prompt']],d.kind);
  const active = field(f,'Aktiv',d.active ?? true,'checkbox'), tags = field(f,'Aufgabentags (Komma)',d.tags?.join(', ')); end();
}
function assetForm(parent,a,media) {
  let refs = [...(a.media || [])];
  const {f,end} = form(parent, async () => {
    await api(a.id ? `/assets/${a.id}` : scope.checked ? '/assets/global' : `/projects/${pid}/assets`, a.id ? 'PUT' : 'POST', {
      name: name.value, kind: kind.value, description: description.value, active: active.checked, recurring: recurring.checked,
      catalog_id: a.catalog_id || '', media: refs, voice_settings: JSON.parse(voiceSettings.value),
      location_group: kind.value === 'location' ? locationGroup.value.trim() : '',
      ...Object.fromEntries(Object.entries(extra).map(([k,el]) => [k,el.value]))
    }); await library();
  });
  const name = field(f,'Name',a.name); name.required = true;
  const kind = select(f,'Typ',enums(['character','location','prop','style','direction']),a.kind); kind.disabled = Boolean(a.id);
  const description = field(f,'Beschreibung',a.description,'textarea');
  const locationGroup = locationGroupField(f,a.location_group);
  function showLocationGroup() { locationGroup.parentElement.style.display = kind.value === 'location' ? '' : 'none'; }
  kind.addEventListener('change',showLocationGroup); showLocationGroup();
  const active = field(f,'Aktiv',a.active ?? true,'checkbox'), recurring = field(f,'Wiederkehrende Figur',a.recurring,'checkbox');
  const scope = a.id ? null : field(f,'Global verfügbar',false,'checkbox');
  const evidence = details(f,'Stimme und Nachweise');
  const extra = Object.fromEntries(Object.entries({rights_evidence:'Nutzungsrechte',registration_evidence:'HappyWan-Registrierung',visual_test_evidence:'Visueller Test',audiovisual_test_evidence:'Audiovisueller Test',voice_id:'ElevenLabs Voice ID',voice_model:'Stimmmodell',voice_evidence:'Stimmfreigabe'}).map(([key,label]) => [key,field(evidence,label,a[key] || (key === 'voice_model' ? 'eleven_v4' : ''))]));
  const voiceSettings = field(evidence,'Stimmeinstellungen (JSON)',JSON.stringify(a.voice_settings || {}));
  const refBox = details(f, 'Referenzbilder');
  const list = node('div', undefined, refBox);
  function draw() {
    list.replaceChildren(); refs.forEach((r,i) => {
      const row = node('section',undefined,list); const m = media.find(x => x.id === r.media_id);
      if (m) showMedia(row,m);
      const role = field(row,'Rolle',r.role); role.oninput = () => r.role = role.value;
      const approved = field(row,'Visuell freigegeben',r.visual_approved,'checkbox'); approved.onchange = () => r.visual_approved = approved.checked;
      button(row,'Entfernen',() => { refs.splice(i,1); draw(); });
    });
  }
  const pick = select(refBox,'Bild',opts(media.filter(x => x.type === 'image' && (a.parent_id !== null || !a.id || !x.parent_id)),'Auswählen'));
  button(refBox,'Bild zuordnen',() => { if (pick.value && !refs.some(r => r.media_id === pick.value)) { refs.push({media_id:pick.value,role:'reference',visual_approved:false}); draw(); }});
  draw(); end();
}
function thumbnail(parent, id, alt) {
  if (!id) return;
  const image = node('img', undefined, parent);
  image.className = 'thumbnail'; image.loading = 'lazy'; image.alt = alt;
  image.src = `${root}/media/${encodeURIComponent(id)}`;
}
function imageOptions(media) { return opts(media.filter(m => m.type === 'image'), 'Kein Bild'); }
function localDate(value) {
  if (!value) return '';
  const date = new Date(value), pad = n => String(n).padStart(2, '0');
  return `${date.getFullYear()}-${pad(date.getMonth()+1)}-${pad(date.getDate())}`;
}
async function productionOverview() { rid = sid = null; await productions(); }
async function productions() {
  const [data, media] = await Promise.all([api(`/projects/${pid}/productions`), api(`/projects/${pid}/media`)]);
  const p = data.find(x => x.id === rid);
  start(p?.name || 'Produktionen');
  if (!p) {
    const filters = node('section',undefined,view); filters.className = 'filter-grid';
    filters.setAttribute('aria-label', 'Produktionen filtern');
    const choices = values => [['','Alle'], ...enums([...new Set(values.filter(Boolean))].sort((a,b) => a.localeCompare(b,'de')))];
    const controls = {
      from: field(filters,'Erstellt ab',productionFilters.from,'date'),
      to: field(filters,'Erstellt bis',productionFilters.to,'date'),
      character: select(filters,'Charakter',choices(data.flatMap(x => x.characters)),productionFilters.character),
      topic: select(filters,'Thema',choices(data.map(x => x.topic)),productionFilters.topic),
      category: select(filters,'Kategorie',choices(data.map(x => x.category)),productionFilters.category),
      order: select(filters,'Sortierung',[['new','Neueste zuerst'],['old','Älteste zuerst']],productionFilters.order),
    };
    button(filters,'Filter zurücksetzen',() => {
      for (const [key,control] of Object.entries(controls)) control.value = key === 'order' ? 'new' : '';
      draw();
    });
    const count = node('p',undefined,view); count.setAttribute('role','status');
    const list = node('div',undefined,view); list.className = 'production-grid';
    function draw() {
      productionFilters = Object.fromEntries(Object.entries(controls).map(([key,control]) => [key,control.value]));
      const {from,to,character,topic,category,order} = productionFilters;
      const results = data.filter(x => {
        const date = localDate(x.created_at);
        return (!from || (date && date >= from)) && (!to || (date && date <= to)) &&
          (!character || x.characters.includes(character)) && (!topic || x.topic === topic) && (!category || x.category === category);
      }).sort((a,b) => !a.created_at || !b.created_at ? Number(!a.created_at) - Number(!b.created_at) :
        (order === 'old' ? 1 : -1) * a.created_at.localeCompare(b.created_at));
      count.textContent = `${results.length} von ${data.length} Produktionen`;
      list.replaceChildren();
      if (!results.length) node('p',data.length ? 'Keine Produktion passt zu den Filtern.' : 'Noch keine Produktionen vorhanden.',list);
      for (const item of results) {
        const card = node('article',undefined,list); card.className = 'production-card';
        thumbnail(card,item.cover_media_id,`Titelbild: ${item.name}`);
        node('h2',item.name,card);
        node('p',item.created_at ? new Date(item.created_at).toLocaleDateString('de-DE') : 'Erstellungsdatum unbekannt',card).className = 'muted';
        if (item.topic) node('p',`Thema: ${item.topic}`,card);
        if (item.category) node('p',`Kategorie: ${item.category}`,card);
        if (item.characters.length) node('p',`Besetzung: ${item.characters.join(', ')}`,card);
        const open = button(card,'Szenen öffnen',async () => { rid = item.id; sid = null; await productions(); });
        open.setAttribute('aria-label',`Szenen öffnen: ${item.name}`);
      }
    }
    for (const control of Object.values(controls)) control.oninput = draw;
    draw(); productionForm(details(view,'Neue Produktion'), {}, media, data);
    return;
  }
  button(view,'Zurück zu allen Produktionen',productionOverview);
  thumbnail(view,p.cover_media_id,`Titelbild: ${p.name}`);
  productionForm(details(view,'Produktion bearbeiten'), p, media, data);
  if (p.sketch_ids?.length) {
    const links = node('section',undefined,view); node('h2','Verknüpfte Sketche',links);
    const order = node('ol',undefined,links);
    for (const id of p.sketch_ids) {
      const sketch = data.find(x => x.id === id);
      if (sketch) button(node('li',undefined,order),sketch.name,async () => { rid = id; sid = null; await productions(); });
    }
  }
  approval(view, `/productions/${rid}/approval`, 'Drehbuch', p.script_approval, productions);
  const rows = await api(`/productions/${rid}/scenes`);
  const box = node('section',undefined,view); node('h2','Szenen',box);
  rows.forEach((s,i) => {
    const row = node('article',undefined,box); row.className = 'row scene-row';
    thumbnail(row,sceneImage(s),`Szenenbild: ${s.name}`);
    button(row,`${i+1}. ${s.name}`,async () => { sid = s.id; await scene(); });
    sceneStatus(row,s);
    for (const [symbol,offset] of [['↑',-1],['↓',1]]) {
      const b = button(row,symbol,async () => {
        const ids = rows.map(x => x.id); [ids[i],ids[i+offset]] = [ids[i+offset],ids[i]];
        await api(`/productions/${rid}/scene-order`,'PUT',{ids}); await productions();
      }); b.disabled = !rows[i+offset]; b.setAttribute('aria-label',`${s.name} ${offset < 0 ? 'nach oben' : 'nach unten'}`);
    }
    const remove = button(row,'Löschen',() => deleteScene(s)); remove.className = 'danger';
    remove.setAttribute('aria-label',`${s.name} löschen`);
  });
  const {f,end} = form(box,async () => { const s = await api(`/productions/${rid}/scenes`,'POST',{name: name.value}); sid = s.id; await scene(); },'Szene anlegen');
  const name = field(f,'Titel der neuen Szene'); name.required = true; end();
}
function productionForm(parent,p,media,productionsList) {
  const sketches = (p.sketch_ids || []).map(id => ({id}));
  const {f,end} = form(parent, async () => {
    const result = await api(p.id ? `/productions/${p.id}` : `/projects/${pid}/productions`,p.id ? 'PUT' : 'POST',{
      name:name.value,briefing:briefing.value,script:script.value,topic:topic.value.trim(),category:category.value.trim(),
      cover_media_id:cover.value || null,sketch_ids:sketches.map(item => item.id),
    });
    rid = result.id; sid = null; await productions();
  });
  const name = field(f,'Titel',p.name); name.required = true;
  const topic = field(f,'Thema',p.topic), category = field(f,'Kategorie',p.category);
  const cover = select(f,'Titelbild',imageOptions(media),p.cover_media_id);
  const briefing = field(f,'Idee oder Briefing',p.briefing,'textarea'), script = field(f,'Drehbuch',p.script,'textarea');
  const candidates = productionsList.filter(x => x.id !== p.id);
  if (candidates.length) orderedRows(f,'Sketche für den Langfilm (in Abspielreihenfolge)',sketches,(row,item) => {
    const pick = select(row,'Sketch',opts(candidates,'Auswählen'),item.id); pick.required = true;
    pick.onchange = () => { item.id = pick.value; };
  },() => ({id:''}));
  end();
}
function sceneImage(s) { return s.image_media_id || s.references.find(ref => ref.role === 'start_frame')?.media_id; }
function sceneStatus(parent,s) {
  const [key,label] = s.created ? ['created','Erstellt'] : s.package_approval ? ['approved','Freigegeben'] : ['draft','In Arbeit'];
  node('span',label,parent).className = `scene-status ${key}`;
}
async function deleteScene(s) {
  if (!confirm(`Szene „${s.name}“ samt Dialogen und temporären Einträgen endgültig löschen?`)) return;
  await api(`/scenes/${s.id}`,'DELETE'); sid = null; await productions();
}
function locationGroupField(parent,value) {
  const input = field(parent,'Ort / Gruppe',value);
  input.placeholder = 'z. B. Haus Tom & Lisa'; input.maxLength = 200;
  return input;
}
const locationSearchText = text => text.toLocaleLowerCase('de').replaceAll('ß','ss')
  .normalize('NFD').replace(/\p{M}/gu,'').replace(/[^\p{L}\p{N}]+/gu,' ').trim();
function assetPicker(parent, {kind, label, assets, media, ids, path, changed}) {
  const multiple = kind === 'character';
  const group = node('fieldset',undefined,parent); node('legend',label,group);
  const selection = node('div',undefined,group); selection.className = 'asset-strip';
  const dialog = node('dialog',undefined,view);
  dialog.setAttribute('aria-label',`${label} auswählen`);
  node('h2',`${label} auswählen`,dialog);
  const feedback = node('p',undefined,dialog); feedback.setAttribute('role','status');
  const scopeOf = a => !a.parent_id ? 'global' : a.parent_id === pid ? 'project' : 'scene';
  const scopeLabels = {global:'Global',project:'Projekt',scene:'Nur diese Szene'};
  const available = () => assets.filter(a => a.active && a.kind === kind);
  let search, source, locationFilter, count;
  if (!multiple) {
    const filters = node('div',undefined,dialog); filters.className = 'location-filters';
    search = field(filters,'Schauplätze suchen','','search');
    search.placeholder = 'z. B. Tom Lisa Wohnzimmer';
    source = select(filters,'Quelle',[
      ['library','Bibliothek (Projekt und global)'],['all','Alle Schauplätze'],
      ...Object.entries(scopeLabels),
    ],'library');
    locationFilter = select(filters,'Ort / Gruppe',[['','Alle Gruppen']],'');
    count = node('p',undefined,dialog); count.className = 'muted'; count.setAttribute('aria-live','polite');
    search.addEventListener('input',drawChoices);
    source.addEventListener('change',drawChoices);
    locationFilter.addEventListener('change',drawChoices);
  }
  const choices = node('div',undefined,dialog); choices.className = 'asset-grid';
  if (!multiple) choices.classList.add('location-grid');
  const add = details(dialog,multiple ? 'Neuen Charakter anlegen' : 'Neuen Schauplatz anlegen');
  const {f,end} = form(add,async () => {
    let imageId = null;
    if (image.files[0]) {
      const upload = new FormData(); upload.append('file',image.files[0]);
      const item = await api(global.checked ? '/media/global' : `/projects/${pid}/media`,'POST',upload);
      if (!media.some(m => m.id === item.id)) media.push(item);
      imageId = item.id;
    }
    const asset = await api(global.checked ? '/assets/global' : `${path}/assets`,'POST',{
      kind,name:name.value.trim(),description:description.value,
      location_group: locationGroup?.value.trim() || '',
      media:imageId ? [{media_id:imageId,role:'Vorschaubild'}] : [],
    });
    assets.push(asset); f.reset(); add.open = false;
    if (source) { source.value = scopeOf(asset); search.value = locationFilter.value = ''; }
    try { set(multiple ? [...ids,asset.id] : [asset.id]); } finally { draw(); }
  },'Anlegen und auswählen');
  const name = field(f,'Name'); name.required = true; name.maxLength = 200;
  const description = field(f,'Beschreibung');
  const locationGroup = multiple ? null : locationGroupField(f);
  const image = field(f,'Bild (optional)','','file'); image.accept = 'image/*';
  const global = field(f,'Global in der Bibliothek verfügbar (sonst nur in dieser Szene)',false,'checkbox');
  end();
  button(dialog,'Auswahl abschließen',() => dialog.close());
  button(group,`${label} auswählen`,() => { feedback.textContent = ''; draw(); dialog.showModal(); search?.focus(); });
  function set(next) {
    changed(next);
    ids.splice(0,ids.length,...next); draw();
  }
  function draw() {
    selection.replaceChildren();
    if (!ids.length) node('p','Keine Auswahl',selection).className = 'muted';
    for (const id of ids) {
      const asset = assets.find(a => a.id === id);
      const chip = node('div',undefined,selection); chip.className = 'asset-chip';
      thumbnail(chip,asset?.media[0]?.media_id,''); node('span',asset?.name || id,chip);
      const remove = button(chip,'×',() => set(ids.filter(a => a !== id)));
      remove.setAttribute('aria-label',`${asset?.name || id} entfernen`);
    }
    drawChoices();
  }
  function drawChoices() {
    let rows = available();
    if (source) {
      rows = rows.filter(a => source.value === 'all' || (source.value === 'library' ? scopeOf(a) !== 'scene' : scopeOf(a) === source.value));
      const selectedGroup = locationFilter.value;
      const groups = [...new Set(rows.map(a => a.location_group).filter(Boolean))].sort((a,b) => a.localeCompare(b,'de'));
      locationFilter.replaceChildren(new Option('Alle Gruppen',''),...groups.map(g => new Option(g,g)));
      locationFilter.value = groups.includes(selectedGroup) ? selectedGroup : '';
      const terms = locationSearchText(search.value).split(' ').filter(Boolean);
      rows = rows.filter(a => {
        const text = locationSearchText([a.name,a.location_group,a.description,a.catalog_id].join(' '));
        return (!locationFilter.value || a.location_group === locationFilter.value) && terms.every(term => text.includes(term));
      }).sort((a,b) => (a.location_group || '').localeCompare(b.location_group || '','de') || a.name.localeCompare(b.name,'de'));
      count.textContent = rows.length ? `${rows.length} ${rows.length === 1 ? 'Schauplatz' : 'Schauplätze'}` : 'Keine passenden Schauplätze. Filter ändern oder einen Schauplatz anlegen.';
    }
    const focused = choices.contains(document.activeElement) ? document.activeElement.dataset.assetId : null;
    choices.replaceChildren();
    for (const asset of rows) {
      const selected = ids.includes(asset.id);
      const tile = button(choices,undefined,() => set(selected ? ids.filter(a => a !== asset.id) : multiple ? [...ids,asset.id] : [asset.id]));
      tile.setAttribute('aria-pressed',String(selected)); tile.className = 'asset-option';
      tile.dataset.assetId = asset.id;
      if (asset.media.length) thumbnail(tile,asset.media[0].media_id,'');
      else node('span','Ohne Bild',tile).className = 'asset-placeholder';
      node('strong',asset.name,tile);
      if (!multiple && asset.location_group) node('span',asset.location_group,tile);
      node('small',scopeLabels[scopeOf(asset)],tile);
      if (focused === asset.id) tile.focus();
    }
  }
  draw();
}
function approval(parent,path,label,evidence,reload) {
  const box = details(parent,`${label}: ${evidence ? 'freigegeben' : 'nicht freigegeben'}`);
  const input = field(box,'Nachweis',evidence);
  button(box,`${label} freigeben`,async () => { await api(path,'PUT',{approved:true,evidence:input.value}); await reload(); });
  if (evidence) button(box,'Freigabe zurücknehmen',async () => { await api(path,'PUT',{approved:false}); await reload(); });
}
async function scene() {
  const path = `/scenes/${sid}`;
  const [s, assets, media] = await Promise.all([api(path),api(`${path}/assets`),api(`/projects/${pid}/media`)]);
  const cast = assets.filter(a => a.active && a.kind === 'character');
  start(s.name); node('p', `Szenen-ID: ${s.id}`, view).className = 'muted';
  button(view,'Zurück zur Szenenübersicht',async () => { sid = null; await productions(); });
  thumbnail(view,sceneImage(s),`Szenenbild: ${s.name}`);
  sceneStatus(view,s);
  button(view,s.created ? 'Markierung „Erstellt“ zurücknehmen' : 'Als erstellt markieren',async () => {
    await api(`${path}/created?created=${!s.created}`,'PUT'); await scene();
  });
  button(view,'Duplizieren',async () => { sid = (await api(path+'/duplicate','POST')).id; await scene(); });
  button(view,'Löschen',() => deleteScene(s)).className = 'danger';
  const box = node('section',undefined,view); const editors = {};
  const characters = [...s.characters], locations = s.location_id ? [s.location_id] : [];
  const references = [...s.references], tracks = [...s.tracks];
  const {f,end} = form(box,async () => {
    const values = Object.fromEntries(Object.entries(editors).map(([k,el]) => [k,el.value]));
    await api(path,'PUT',{...values,duration:values.duration === 'auto' ? 'auto' : Number(values.duration),characters,
      location_id:locations[0] || null,image_media_id:values.image_media_id || null,references,tracks}); await scene();
  });
  for (const [key,label] of Object.entries({name:'Titel',action:'Handlung',camera:'Kameraeinstellung',movement:'Kamerabewegung',direction:'Regieanweisungen',sound:'Sound-Hinweise'})) editors[key] = field(f,label,s[key],['action','direction','sound'].includes(key) ? 'textarea' : 'text');
  editors.name.required = true;
  editors.image_media_id = select(f,'Szenenbild',imageOptions(media),s.image_media_id);
  function refreshImageChoices() {
    const current = editors.image_media_id.value;
    for (const m of media.filter(m => m.type === 'image')) {
      if (![...editors.image_media_id.options].some(o => o.value === m.id)) {
        const opt = node('option',m.name,editors.image_media_id); opt.value = m.id;
      }
    }
    editors.image_media_id.value = current;
    redrawReferences();
  }
  assetPicker(f,{kind:'character',label:'Besetzung',assets,media,ids:characters,path,changed: next => {
    if (s.dialogue.some(line => !next.includes(line.speaker_id))) throw new Error('Zuerst die Dialogzeilen dieser Figur bearbeiten.');
    if (tracks.some(t => t.speaker_id && !next.includes(t.speaker_id))) throw new Error('Zuerst die Audiotracks dieser Figur entfernen oder neu zuordnen.');
    if (references.some(r => r.role === 'identity' && r.asset_id && !next.includes(r.asset_id))) throw new Error('Zuerst die Identitätsreferenzen dieser Figur entfernen.');
    queueMicrotask(() => { redrawTracks(); refreshImageChoices(); });
  }});
  assetPicker(f,{kind:'location',label:'Schauplatz',assets,media,ids:locations,path,changed: next => {
    if (references.some(r => r.role === 'location' && r.asset_id && r.asset_id !== next[0])) throw new Error('Zuerst die Bildreferenzen des bisherigen Schauplatzes entfernen.');
    queueMicrotask(refreshImageChoices);
  }});
  editors.duration = select(f,'Dauer (Sekunden)',enums(['auto',...Array.from({length:44},(_,i) => String(i+2))]),String(s.duration));
  editors.resolution = select(f,'Auflösung',enums(['480p','720p','1080p']),s.resolution);
  editors.aspect = select(f,'Seitenverhältnis',enums(['16:9','4:3','1:1','3:4','9:16','21:9','Adaptive']),s.aspect);
  editors.mode = select(f,'Tonmodus',[['silent','Wortlos'],['text','Dialogtext'],['external','Externer Dialogtrack']],s.mode);
  const redrawReferences = orderedRows(f,'Bildreferenzen', references, (row,r) => {
    const role = select(row,'Rolle',enums(['identity','location','prop','style','start_frame','end_frame']),r.role);
    const asset = select(row,'Asset',opts(assets.filter(a => a.active && a.kind !== 'direction'),'Ohne Asset'),r.asset_id || '');
    const image = select(row,'Bild',opts(media.filter(m => m.type === 'image'),'Auswählen'),r.media_id);
    role.onchange = () => r.role = role.value;
    asset.onchange = () => r.asset_id = asset.value || null;
    image.onchange = () => r.media_id = image.value;
  }, () => ({role:'style',asset_id:null,media_id:''}));
  const redrawTracks = orderedRows(f,'Audiotracks', tracks, (row,t) => {
    const audio = select(row,'Datei',opts(media.filter(m => m.type === 'audio'),'Auswählen'),t.media_id);
    const speaker = select(row,'Sprecher',opts(assets.filter(a => characters.includes(a.id)),'Kein Sprecher (Sound)'),t.speaker_id || '');
    const start = field(row,'Startversatz (Sekunden)',t.start,'number'); start.min = '0'; start.step = 'any';
    const review = field(row,'Track-Prüfnachweis',t.review_evidence);
    audio.onchange = () => { t.media_id = audio.value; t.review_evidence = review.value = ''; };
    speaker.onchange = () => { t.speaker_id = speaker.value || null; t.review_evidence = review.value = ''; };
    start.oninput = () => t.start = Number(start.value);
    review.oninput = () => t.review_evidence = review.value;
    const m = media.find(x => x.id === t.media_id); if (m) showMedia(row,m);
  }, () => ({media_id:'',speaker_id:null,start:0,review_evidence:''}));
  end();
  uploadForm(details(view,'Neue Medien importieren (vor Szenenbearbeitung)'),scene);
  const dlg = node('section',undefined,view); node('h2','Dialog',dlg);
  for (const line of [...s.dialogue,{}]) {
    const row = details(dlg,line.id ? `${cast.find(x => x.id === line.speaker_id)?.name}: ${line.text.slice(0,55)}${line.approved ? ' · freigegeben' : ''}` : 'Neue Zeile');
    const form_ = form(row,async () => { await api(line.id ? `/dialogue/${line.id}` : path+'/dialogue',line.id ? 'PUT' : 'POST',{speaker_id:who.value,text:text.value}); await scene(); },line.id ? 'Zeile speichern' : 'Zeile hinzufügen');
    const who = select(form_.f,'Sprecher',opts(cast.filter(a => s.characters.includes(a.id))),line.speaker_id);
    const text = field(form_.f,'Exakter Wortlaut',line.text,'textarea'); text.required = true;
    who.disabled = text.readOnly = Boolean(line.approved);
    if (!line.approved) form_.end();
    if (line.id) {
      button(row,line.approved ? 'Ausdrücklich entsperren' : 'Wortlaut freigeben',async () => { await api(`/dialogue/${line.id}/approval`,'PUT',{approved:!line.approved}); await scene(); });
      if (!line.approved) button(row,'Zeile löschen',async () => { await api(`/dialogue/${line.id}`,'DELETE'); await scene(); });
    }
  }
  approval(view,path+'/approval','Paket',s.package_approval,scene);
  const output = node('section',undefined,view); node('h2','HappyWan-Paket',output);
  const mode = select(output,'Exportmodus',[['draft','Entwurf – nicht produktionsfreigegeben'],['production','Produktion']]);
  const result = node('div',undefined,output);
  button(output,'Gespeicherte Szene prüfen',async () => {
    const package_ = await api(`${path}/package?mode=${mode.value}`); result.replaceChildren();
    for (const [items,cls] of [[package_.errors,'error'],[package_.warnings,'warning']]) for (const t of items) node('p',t,result).className = cls;
    node('p',JSON.stringify(package_.manifest.parameters),result);
    const list = node('ol',undefined,result);
    for (const m of package_.manifest.media) node('li',`${m.label} · ${m.original_name} · ${m.role}`,list);
    if (package_.prompt) {
      button(result,'Prompt kopieren',async () => { await navigator.clipboard.writeText(package_.prompt); status.textContent = 'Prompt kopiert.'; });
      node('pre',package_.prompt,result);
    }
  });
  button(output,'ZIP exportieren',async () => {
    const zip = await api(`${path}/export?mode=${mode.value}`);
    const url = URL.createObjectURL(zip); const link = node('a'); link.href = url; link.download = `${s.id}-${mode.value}.zip`; link.click(); setTimeout(() => URL.revokeObjectURL(url), 1000);
  });
}
function orderedRows(parent,title,items,render,make) {
  const box = details(parent,title), list = node('div',undefined,box);
  function draw() {
    list.replaceChildren(); items.forEach((item,i) => {
      const row = node('fieldset',undefined,list); node('legend',`${i+1}`,row); render(row,item);
      for (const [symbol,offset] of [['↑',-1],['↓',1]]) { const b = button(row,symbol,() => { [items[i],items[i+offset]] = [items[i+offset],items[i]]; draw(); }); b.disabled = !items[i+offset]; b.setAttribute('aria-label',`Eintrag ${i+1} ${offset < 0 ? 'nach oben' : 'nach unten'}`); }
      button(row,'Entfernen',() => { items.splice(i,1); draw(); });
    });
  }
  button(box,'Hinzufügen',() => { items.push(make()); draw(); }); draw(); return draw;
}
action(projects)();