// Copyright 2026 Leon Boussen. All Rights Reserved.
'use strict';
const $ = id => document.getElementById(id);
const given = new URLSearchParams(location.search).get('token');
if (given) { sessionStorage.setItem('token', given); history.replaceState(null, '', '/'); }
const token = sessionStorage.getItem('token') || '';
const tiles = new Map();
let state = null, wrong = 0, sending = false;

async function api(path, body) {
  const res = await fetch('/api/' + path, body === undefined ? { headers: { 'X-MangoMotion-Token': token } } :
    { method: 'POST', headers: { 'X-MangoMotion-Token': token, 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
  if (res.status === 401) throw new Error('This page has expired. Open it again from Unreal or the command line.');
  return res;
}
async function act(path, body) {
  try {
    const m = await (await api(path, body)).json();
    showError(m.ok ? '' : m.error);
    return m.ok;
  } catch (e) { showError(e.message); return false; }
}
function showError(text) { $('error').textContent = text; $('error').hidden = !text; }
const set = (e, text) => { if (e.textContent !== text) e.textContent = text; };
const make = (tag, cls, ...kids) => { const e = document.createElement(tag); if (cls) e.className = cls; e.append(...kids); return e; };
function list(ul, items) {
  ul.hidden = !items.length;
  if (ul.dataset.now !== items.join('\n')) { ul.dataset.now = items.join('\n'); ul.replaceChildren(...items.map(t => make('li', '', t))); }
}
const clock = s => Math.floor(s / 60) + ':' + String(Math.floor(s % 60)).padStart(2, '0');

function tile(id) {
  const img = make('img'), badge = make('span'), name = make('input'), role = make('select'), facts = make('p', 'facts');
  const remove = make('button', 'quiet', 'Remove');
  img.alt = ''; img.hidden = true;
  name.maxLength = 40; name.setAttribute('aria-label', 'Name of this camera');
  role.setAttribute('aria-label', 'What this camera films');
  role.append(new Option('Whole body', 'body'), new Option('Face only', 'face'));
  name.onchange = () => act('camera', { id, label: name.value });
  name.onkeydown = e => { if (e.key === 'Enter') name.blur(); };
  role.onchange = () => act('camera', { id, role: role.value });
  remove.onclick = () => act('camera/remove', { id }).then(refresh);
  const box = make('article', 'cam', make('div', 'pic', img, badge), make('div', 'row', name, role, remove), facts);
  $('tiles').append(box);
  return { box, img, badge, name, role, facts, remove, url: null, busy: false };
}
function drawCamera(c, busy, live) {
  if (!tiles.has(c.id)) tiles.set(c.id, tile(c.id));
  const t = tiles.get(c.id);
  t.box.className = 'cam' + (c.recording ? ' on' : c.ready ? ' ready' : '') + (c.connected ? '' : ' off');
  set(t.badge, c.recording ? 'Recording' : c.ready ? (c.upload < 1 && !live ? `Sending ${Math.round(c.upload * 100)}%` : 'Ready') :
    c.connected ? 'Starting' : 'Not connected');
  if (document.activeElement !== t.name) t.name.value = c.label;
  if (document.activeElement !== t.role) t.role.value = c.role;
  t.remove.disabled = busy;
  const f = [];
  if (c.width) f.push(`${c.width} x ${c.height}`);
  if (c.fps) f.push(`${Math.round(c.fps)} fps`);
  if (c.battery !== null) f.push(`battery ${Math.round(c.battery * 100)}%`);
  if (c.type === 'usb') f.push('USB');
  t.facts.classList.toggle('err', !!c.error);
  set(t.facts, c.error || f.join(' \u00b7 '));
}
async function pictures() {
  await Promise.all([...tiles].map(async ([id, t]) => {
    if (t.busy) return;
    t.busy = true;
    try {
      const res = await api('thumb/' + id);
      if (res.ok) {
        const url = URL.createObjectURL(await res.blob()), old = t.url;
        t.img.onload = () => { if (old) URL.revokeObjectURL(old); };
        t.img.src = t.url = url; t.img.hidden = false;
      }
    } catch { /* the state poll reports it */ }
    t.busy = false;
  }));
}
function draw(s) {
  const { phase } = s, busy = phase !== 'idle';
  for (const c of s.cameras) drawCamera(c, busy, phase === 'countdown' || phase === 'recording');
  for (const [id, t] of tiles) if (!s.cameras.some(c => c.id === id)) { t.box.remove(); tiles.delete(id); }
  $('empty').hidden = s.cameras.length > 0;
  const ready = s.cameras.filter(c => c.ready).length, n = s.cameras.length;
  set($('summary'), phase === 'recording' ? `Recording ${s.session}` : phase === 'countdown' ? 'Get ready' :
    phase === 'finishing' ? 'Receiving the videos' : n ? `${ready} of ${n} camera${n > 1 ? 's' : ''} ready` : 'Add your first camera');
  const live = phase === 'recording' || phase === 'countdown';
  $('rec').classList.toggle('stop', live);
  $('rec').disabled = sending || phase === 'finishing' || (!live && !ready);
  set($('rec').lastChild, phase === 'recording' ? `Stop  ${clock(s.elapsed)}` : phase === 'countdown' ? 'Cancel' : 'Record');
  $('name').disabled = $('height').disabled = busy;
  $('big').hidden = phase !== 'countdown';
  if (phase === 'countdown') set($('big').firstChild, String(Math.max(1, Math.ceil(s.countdown))));
  list($('warnings'), s.warnings);
  list($('notices'), s.notices);
  $('upload').hidden = phase !== 'finishing';
  set($('upload').firstChild, s.upload < 1 ? `Receiving the videos: ${Math.round(s.upload * 100)}%. Keep the phone pages open.` : 'Checking the videos');
  $('upload').lastChild.value = s.upload;
  const l = s.last_session;
  $('last').hidden = busy || !l;
  if (l) {
    $('last').classList.toggle('part', !l.complete);
    set($('last').children[0], l.complete ? `${l.name} is saved` : `${l.name} is saved, but not complete`);
    set($('last').children[1], l.path);
    list($('last').children[2], l.warnings);
  }
  const addr = s.join_url.replace(/^https:\/\//, '').split('/')[0];
  if ($('addr').textContent !== addr) {
    set($('addr'), addr);
    api('qr.png').then(r => r.blob()).then(b => { $('qr').src = URL.createObjectURL(b); });
  }
}
async function refresh() {
  try {
    const res = await api('state');
    state = await res.json(); wrong = 0; draw(state);
  } catch (e) { if (e.message.startsWith('This page')) showError(e.message); else wrong++; }
  $('lost').hidden = wrong < 3;
}
async function usb() {
  $('again').disabled = true;
  try {
    const { devices } = await (await api('usb')).json();
    $('usb').replaceChildren(...devices.map(d => {
      const box = make('input'); box.type = 'checkbox'; box.checked = d.enabled;
      box.onchange = async () => { box.disabled = true; if (!await act('usb', { index: d.index, enabled: box.checked })) box.checked = !box.checked;
        box.disabled = false; refresh(); };
      return make('li', '', make('label', '', box, d.name));
    }));
    if (!devices.length) $('usb').append(make('li', '', 'No USB camera found.'));
  } catch { /* shown by refresh */ }
  $('again').disabled = false;
}
$('again').onclick = usb;
$('rec').onclick = async () => {
  if (!state || sending) return;
  sending = true;
  if (state.phase === 'recording' || state.phase === 'countdown') await act('record/stop', {});
  else {
    const h = $('height').value.trim();
    localStorage.setItem('height', h);
    await act('record/start', { name: $('name').value, height_cm: h ? Number(h) : null });
  }
  sending = false;
  refresh();
};
$('height').value = localStorage.getItem('height') || '';
(async () => { for (;;) { await refresh(); await new Promise(ok => setTimeout(ok, state?.phase === 'countdown' ? 100 : 400)); } })();
setInterval(pictures, 500);
usb();
