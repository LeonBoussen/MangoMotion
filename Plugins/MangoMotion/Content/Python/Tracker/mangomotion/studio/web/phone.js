// Copyright 2026 Leon Boussen. All Rights Reserved.
'use strict';
// The camera page. Records in full quality on the phone itself; every piece stays in the phone's database until the PC
// has confirmed it, so a lost connection never costs footage.
const $ = id => document.getElementById(id);
const code = location.pathname.split('/').pop();
const now = () => performance.now();
const page = Array.from(crypto.getRandomValues(new Uint32Array(3)), x => x.toString(36)).join('');
const PRE = 500;                 // start this long before zero: recorders need a moment
const FP = 48;                   // side of the thumbnails that tell the PC when a frame was taken

let me = null, stream = null, facing = 'environment', deviceId = null, mime = '', mimes = [], fps = 0;
let cur = null, saidError = null, online = false, replaced = false, battery = null, full = false, removed = false, outSet = null;

// ---------------------------------------------------------------- storage
let db = null;
const mem = new Map();           // used when the browser has no database (private mode)
let memKey = 1e9;
const left = {};                 // bytes per recording that the PC does not have yet
const idb = r => new Promise((ok, no) => { r.onsuccess = () => ok(r.result); r.onerror = () => no(r.error); });
const store = (name, mode) => db.transaction(name, mode).objectStore(name);

async function openDb() {
  try {
    const r = indexedDB.open('mangomotion', 1);
    r.onupgradeneeded = () => {
      r.result.createObjectStore('parts', { autoIncrement: true });
      r.result.createObjectStore('recs', { keyPath: 'rec' });
    };
    db = await idb(r);
    navigator.storage?.persist?.().catch(() => {});
  } catch { db = null; }
}
async function keep(item) {
  left[item.rec] = (left[item.rec] || 0) + item.blob.size;
  if (db) {
    try { await idb(store('parts', 'readwrite').add(item)); return; } catch { full = true; }
  }
  mem.set(memKey++, item);
}
async function drop(key, item) {
  left[item.rec] = Math.max(0, (left[item.rec] || 0) - item.blob.size);
  if (mem.delete(key) || !db) return;
  await idb(store('parts', 'readwrite').delete(key)).catch(() => {});
}
async function waiting(skip) {   // the oldest part that nobody is sending yet
  if (db) {
    const found = await new Promise(ok => {
      const r = store('parts', 'readonly').openCursor();
      r.onerror = () => ok(null);
      r.onsuccess = () => {
        const c = r.result;
        if (!c) ok(null);
        else if (skip.has(c.key) || dead.has(c.value.rec)) c.continue();
        else ok([c.key, c.value]);
      };
    });
    if (found) return found;
  }
  for (const [k, v] of mem) if (!skip.has(k) && !dead.has(v.rec)) return [k, v];
  return null;
}
const recs = new Map();
async function saveRec(r) {
  recs.set(r.rec, r);
  if (db) await idb(store('recs', 'readwrite').put({ ...r })).catch(() => {});
}
async function dropRec(rec) {
  recs.delete(rec); delete left[rec];
  if (db) await idb(store('recs', 'readwrite').delete(rec)).catch(() => {});
}

// ---------------------------------------------------------------- upload
const busy = new Set(), dead = new Set();
let pause = 0;
async function uploader() {
  for (;;) {
    const got = pause > now() ? null : await waiting(busy);
    if (!got || busy.has(got[0])) { await sleep(got ? 20 : 150); continue; }
    const [key, item] = got;
    busy.add(key);
    try {
      const res = await fetch(`/p/up?rec=${item.rec}&kind=${item.kind}&seq=${item.seq}`,
        { method: 'POST', headers: { 'X-Cam-Secret': item.secret }, body: item.blob, signal: AbortSignal.timeout(45000) });
      if (res.ok) {
        await drop(key, item);
        if (item.kind === 'd') await dropRec(item.rec);
      } else if (res.status === 410 || res.status === 401) {
        if (item.kind === 'v') { dead.add(item.rec); showOld(); }
        else { await drop(key, item); if (item.kind === 'd' && !dead.has(item.rec)) await dropRec(item.rec); }
      } else if (res.status === 413 || res.status === 400) {
        await drop(key, item);
      } else pause = now() + 1500;
    } catch { pause = now() + 1000; }
    busy.delete(key);
  }
}
const sleep = ms => new Promise(ok => setTimeout(ok, ms));
const putJson = (r, kind, seq, data) =>
  keep({ rec: r.rec, secret: r.secret, kind, seq, blob: new Blob([JSON.stringify(data)], { type: 'application/json' }) });

async function leftovers() {     // the page was closed or reloaded during an earlier recording
  if (!db) return;
  for (const p of await idb(store('parts', 'readonly').getAll())) left[p.rec] = (left[p.rec] || 0) + p.blob.size;
  for (const r of await idb(store('recs', 'readonly').getAll())) {
    recs.set(r.rec, r);
    if (!r.ended) {
      await putJson(r, 'd', 0, { chunks: r.n, interrupted: true });
      await saveRec({ ...r, ended: true });
    }
  }
}
function showOld() { $('old').hidden = ![...dead].some(rec => left[rec] > 0) || !!cur; }
async function oldParts() {
  const all = db ? await idb(store('parts', 'readonly').getAll()) : [...mem.values()];
  return all.filter(p => dead.has(p.rec));
}
$('oldSave').onclick = async () => {
  const parts = (await oldParts()).filter(p => p.kind === 'v').sort((a, b) => a.seq - b.seq);
  for (const rec of new Set(parts.map(p => p.rec))) {
    const mine = parts.filter(p => p.rec === rec), a = document.createElement('a');
    a.href = URL.createObjectURL(new Blob(mine.map(p => p.blob), { type: mine[0].blob.type }));
    a.download = 'mangomotion-' + rec.slice(0, 6) + (mine[0].blob.type.includes('mp4') ? '.mp4' : '.webm');
    a.click();
  }
};
$('oldDrop').onclick = async () => {
  if (db) {
    const s = store('parts', 'readwrite'), r = s.openCursor();
    r.onsuccess = () => { const c = r.result; if (c) { if (dead.has(c.value.rec)) c.delete(); c.continue(); } };
  }
  for (const [k, v] of mem) if (dead.has(v.rec)) mem.delete(k);
  for (const rec of dead) await dropRec(rec);
  $('old').hidden = true;
};

// ---------------------------------------------------------------- connection
let ws = null, wsFails = 0, lastReply = 0, prev = null, samples = 0;
const usePoll = () => new URLSearchParams(location.search).get('transport') === 'poll' || wsFails >= 3;

async function join() {
  const saved = JSON.parse(localStorage.getItem('mangomotion') || 'null');
  if (saved && saved.code === code) { me = saved; return; }
  const role = document.querySelector('input[name=role]:checked').value;
  const res = await fetch('/p/join', { method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ code, role }) });
  if (res.status === 401) throw new Error('This code is no longer valid. Please scan the code on the PC again.');
  if (res.status === 429) throw new Error('Too many tries. Please wait a minute.');
  const m = await res.json();
  if (!m.ok) throw new Error(m.error);
  me = { code, ...m };
  localStorage.setItem('mangomotion', JSON.stringify(me));
}
function talk() {
  if (removed || replaced) return;
  if (usePoll()) { pollLoop(); return; }
  const s = ws = new WebSocket(`wss://${location.host}/p/ws`);
  let opened = false;
  s.onopen = () => { opened = true; lastReply = now(); s.send(JSON.stringify({ secret: me.secret, page })); };
  s.onmessage = e => { const t = now(); if (s === ws) receive(JSON.parse(e.data), t); };
  s.onclose = e => {
    if (s !== ws) return;
    ws = null; online = false; prev = null;
    if (e.code === 4001) { replaced = true; return; }
    if (!opened) wsFails++;
    setTimeout(talk, opened ? 400 : 1200);
  };
}
async function pollLoop() {      // same messages over plain requests, for browsers that refuse the WebSocket
  let hello = true;
  while (!removed && !replaced) {
    const c = now(), msgs = [{ t: 'sync', c, prev }, status()];
    prev = null;
    if (outSet) { msgs.push(outSet); outSet = null; }
    try {
      const res = await fetch('/p/poll', { method: 'POST', headers: { 'X-Cam-Secret': me.secret },
        body: JSON.stringify(hello ? { hello: page, msgs } : { msgs }), signal: AbortSignal.timeout(5000) });
      const t = now();
      if (res.status === 401) receive({ t: 'unknown' }, t);
      else if (res.ok) { hello = false; for (const m of (await res.json()).msgs) receive(m, t); }
      else online = false;
    } catch { online = false; hello = true; }
    await sleep(samples < 10 ? 100 : 400);
  }
}
function say(m) { if (ws && ws.readyState === 1 && online) ws.send(JSON.stringify(m)); }
function receive(m, t) {
  lastReply = t;
  if (m.t === 'sync') {
    prev = [m.c, m.s, t]; samples++;
    if (cur && cur.at + 1500 < t && m.rec !== cur.rec) stopRec();   // the stop message got lost
  } else if (m.t === 'you') {
    online = true;
    Object.assign(me, { id: m.id, label: m.label, role: m.role });
    localStorage.setItem('mangomotion', JSON.stringify(me));
    drawGuide();
  } else if (m.t === 'rec') startRec(m);
  else if (m.t === 'stop') { if (cur && cur.rec === m.rec) stopRec(); }
  else if (m.t === 'cancel') { if (cur && cur.rec === m.rec) cancelRec(); }
  else if (m.t === 'bye' || m.t === 'unknown') {
    localStorage.removeItem('mangomotion');
    removed = true; online = false;
    stream?.getTracks().forEach(t => { t.onended = null; t.stop(); });
    if (m.t === 'unknown') location.reload();
  }
}
async function clockLoop() {
  for (;;) {
    if (ws && ws.readyState === 1 && online) {
      ws.send(JSON.stringify({ t: 'sync', c: now(), prev })); prev = null;
      if (now() - lastReply > 4000) { const s = ws; ws = null; online = false; s.close(); setTimeout(talk, 300); }
    }
    await sleep(samples < 12 ? 100 : 700);
  }
}

// ---------------------------------------------------------------- camera
function codecs() {              // hardware H.264 first: phones cannot encode VP9 at this size in time
  return ['video/webm;codecs=h264', 'video/mp4;codecs=avc1.640028', 'video/mp4;codecs=avc1.42E028', 'video/mp4',
    'video/webm;codecs=vp8', 'video/webm;codecs=vp9', 'video/webm'].filter(t => MediaRecorder.isTypeSupported(t));
}
async function openCamera() {
  stream?.getTracks().forEach(t => t.stop());
  const size = { width: { ideal: 1920 }, height: { ideal: 1080 }, frameRate: { ideal: 30 } };
  const pick = deviceId ? { deviceId: { exact: deviceId } } : { facingMode: { ideal: facing } };
  let error;
  for (const video of [{ ...size, ...pick }, { ...pick, width: { ideal: 1280 }, height: { ideal: 720 } }, pick, true]) {
    try { stream = await navigator.mediaDevices.getUserMedia({ video, audio: false }); error = null; break; }
    catch (e) { error = e; if (e.name === 'NotAllowedError') break; }
  }
  if (error) throw new Error({
    NotAllowedError: 'The camera is blocked. Tap the lock or settings symbol beside the address, allow the camera, and try again.',
    NotFoundError: 'No camera was found on this device.',
    NotReadableError: 'Another app is using the camera. Close it and try again.' }[error.name] || 'The camera does not start: ' + error.message);
  const track = stream.getVideoTracks()[0], got = track.getSettings();
  facing = got.facingMode || facing;
  track.contentHint = 'motion';
  track.onended = () => { saidError = 'The camera stopped'; if (cur) note('the camera stopped during the recording'); };
  track.onmute = () => { if (cur?.recorder) note('the camera paused for a moment'); };
  saidError = null;
  $('view').srcObject = stream;
  $('view').classList.toggle('mirror', facing === 'user');
  await $('view').play().catch(() => {});
}
$('flip').onclick = async () => {
  if (cur) return;
  $('flip').disabled = true;
  try {
    const all = (await navigator.mediaDevices.enumerateDevices()).filter(d => d.kind === 'videoinput');
    const s = stream.getVideoTracks()[0]?.getSettings() || {};
    if (s.facingMode) { facing = facing === 'user' ? 'environment' : 'user'; deviceId = null; }
    else if (all.length > 1) deviceId = all[(all.findIndex(d => d.deviceId === s.deviceId) + 1) % all.length].deviceId;
    await openCamera();
  } catch (e) { saidError = e.message; }
  $('flip').disabled = false;
};
async function stayAwake() {
  try { await navigator.wakeLock.request('screen'); } catch { /* the hint below tells the user */ }
}
document.addEventListener('visibilitychange', () => {
  if (document.hidden) { if (cur) note('the camera page was not on the screen for a moment'); }
  else if (stream) { stayAwake(); if (stream.getVideoTracks()[0].readyState === 'ended' && !cur) openCamera().catch(e => { saidError = e.message; }); }
});

// ---------------------------------------------------------------- frames
const thumb = document.createElement('canvas'), fp = document.createElement('canvas');
const tctx = thumb.getContext('2d'), fctx = fp.getContext('2d', { willReadFrequently: true });
fp.width = fp.height = FP;
fctx.imageSmoothingQuality = 'high';
let marks = [], sending = false, lastThumb = 0;

function onFrame(t, meta) {
  $('view').requestVideoFrameCallback(onFrame);
  marks.push([t, meta.presentedFrames]);
  while (marks.length > 2 && t - marks[0][0] > 3000) marks.shift();
  const a = marks[0];
  if (t > a[0] + 500) fps = (meta.presentedFrames - a[1]) * 1000 / (t - a[0]);
  if (cur?.recorder && cur.began) shoot(t, meta);
}
function shoot(t, meta) {        // three frames in a row, often at first and then less
  const age = t - cur.began, every = age < 25000 ? 500 : 3000;
  if (age > 90000) return;
  if (cur.burst <= 0) { if (t < cur.nextShot) return; cur.burst = 3; cur.nextShot = t + every; }
  cur.burst--;
  fctx.drawImage($('view'), 0, 0, FP, FP);
  const p = fctx.getImageData(0, 0, FP, FP).data;
  let s = '';
  for (let i = 0; i < p.length; i += 4) s += String.fromCharCode(Math.round(.299 * p[i] + .587 * p[i + 1] + .114 * p[i + 2]));
  cur.exact = meta.captureTime !== undefined;
  cur.shots.push({ c: meta.captureTime ?? meta.presentationTime ?? t, d: btoa(s) });
}
async function preview() {
  const v = $('view');
  if (sending || !me || !online || !v.videoWidth || document.hidden || now() - lastThumb < (cur ? 900 : 450)) return;
  sending = true; lastThumb = now();
  try {
    const k = 480 / Math.max(v.videoWidth, v.videoHeight);
    const w = Math.round(v.videoWidth * k), h = Math.round(v.videoHeight * k);
    if (thumb.width !== w || thumb.height !== h) { thumb.width = w; thumb.height = h; }
    tctx.drawImage(v, 0, 0, w, h);
    const blob = await new Promise(ok => thumb.toBlob(ok, 'image/jpeg', .65));
    await fetch('/p/thumb', { method: 'POST', headers: { 'X-Cam-Secret': me.secret }, body: blob, signal: AbortSignal.timeout(4000) });
  } catch { /* only a preview */ }
  sending = false;
}

// ---------------------------------------------------------------- recording
function note(text) { if (cur && !cur.notes.includes(text)) cur.notes.push(text); }
function startRec(m) {
  if (cur || !stream) return;
  const at = m.at ?? now() + m.in;
  cur = { rec: m.rec, secret: me.secret, name: m.name, at, n: 0, m: 0, notes: [], shots: [], burst: 0, nextShot: 0,
    codec: 0, chain: Promise.resolve(), w: 0 };
  $('panel').hidden = true; $('old').hidden = true;
  cur.timer = setTimeout(begin, Math.max(0, at - PRE - now()));
}
function begin() {
  const c = cur, v = $('view');
  c.w = v.videoWidth; c.h = v.videoHeight;
  const rate = Math.min(25e6, Math.max(5e6, c.w * c.h * 30 * .225));   // 14 Mbit/s for 1080p
  try {
    const r = c.recorder = new MediaRecorder(stream, { mimeType: mimes[c.codec], videoBitsPerSecond: rate,
      videoKeyFrameIntervalDuration: 2000 });
    r.ondataavailable = e => {
      if (c.recorder !== r || !e.data.size) return;
      const seq = c.n++;
      c.chain = c.chain.then(async () => {
        await keep({ rec: c.rec, secret: c.secret, kind: 'v', seq, blob: e.data });
        await saveRec({ rec: c.rec, secret: c.secret, n: seq + 1, ended: false });
        await flush(c);
      });
    };
    r.onerror = () => { if (c.recorder === r) again(c, 'the phone reported a recording error'); };
    r.onstop = () => { if (c.recorder === r) finish(c); };
    c.began = now();
    r.start(1000);
  } catch { again(c, 'the phone could not start recording'); }
}
function again(c, why) {         // nothing recorded yet and another format left: try that
  if (c.n === 0 && c.codec + 1 < mimes.length) {
    const old = c.recorder;
    c.recorder = null; c.codec++; c.shots = [];
    try { old?.stop(); } catch { /* it never ran */ }
    begin();
  } else { note(why); if (c.recorder?.state === 'recording') c.recorder.stop(); else finish(c); }
}
async function flush(c) {
  if (!c.shots.length && c.m) return;
  const shots = c.shots.splice(0);
  for (let i = 0; i === 0 || i < shots.length; i += 12)
    await putJson(c, 'm', c.m++, { began: c.began, kind: c.exact ? 'capture' : 'shown', shots: shots.slice(i, i + 12) });
}
function stopRec() {
  const c = cur;
  if (!c || c.stopping) return;
  c.stopping = true;
  clearTimeout(c.timer);
  if (c.recorder && c.recorder.state !== 'inactive') c.recorder.stop(); else finish(c);
}
function cancelRec() {           // stopped during the countdown: forget the few frames there may be
  const c = cur, r = c.recorder;
  cur = null; c.stopping = c.finished = true; c.recorder = null;
  clearTimeout(c.timer);
  if (r && r.state !== 'inactive') r.stop();
}
async function finish(c) {
  if (c.finished) return;
  c.finished = true;
  await c.chain;
  await flush(c);
  await putJson(c, 'd', 0, { chunks: c.n, metas: c.m, notes: c.notes });
  await saveRec({ rec: c.rec, secret: c.secret, n: c.n, ended: true });
  if (cur === c) cur = null;
}

// ---------------------------------------------------------------- screen
function usable() {
  const t = stream?.getVideoTracks()[0];
  return !!t && t.readyState === 'live' && !t.muted && !document.hidden && $('view').videoWidth > 0 && mimes.length > 0;
}
function status() {
  const v = $('view');
  return { t: 'status', ready: usable(), w: v.videoWidth, h: v.videoHeight, fps: Math.round(fps * 10) / 10,
    battery: battery ? battery.level : null, charging: battery ? battery.charging : false, hidden: document.hidden, full,
    rec: cur?.recorder?.state === 'recording' ? cur.rec : null, left, error: saidError };
}
const clockText = s => Math.floor(s / 60) + ':' + String(Math.floor(s % 60)).padStart(2, '0');
function draw() {
  const wait = cur ? cur.at - now() : 0, pending = Object.entries(left).some(([r, b]) => b > 0 && !dead.has(r));
  const counting = cur && wait > 0, recording = cur && !counting;
  let cls = 'ready', text = 'READY', hint = me?.role === 'face' ? 'Keep the face inside the oval' : 'Keep head and feet inside the frame';
  if (removed) [cls, text, hint] = ['bad gone', 'REMOVED', 'The PC removed this phone. Scan the code to join again.'];
  else if (replaced) [cls, text, hint] = ['bad gone', 'CLOSED', 'This camera is open in another tab. Close this one.'];
  else if (recording) [cls, text, hint] = ['rec', 'REC ' + clockText(-wait / 1000), online ? '' : 'No connection. Still recording, nothing is lost.'];
  else if (counting) [cls, text, hint] = ['count', 'GET READY', ''];
  else if (saidError) [cls, text, hint] = ['bad', 'NO PICTURE', saidError];
  else if (!online) [cls, text, hint] = ['wait', 'CONNECTING', 'Looking for the PC. Is this phone on the same Wi-Fi?'];
  else if (pending) [cls, text, hint] = ['wait', 'SENDING', 'Keep this page open until the video has reached the PC.'];
  else if (!usable()) [cls, text, hint] = ['wait', 'STARTING', ''];
  else if (me.role === 'body' && $('view').videoHeight > $('view').videoWidth) hint = 'Turn the phone sideways to see more of the room';
  if ($('live').className !== cls) $('live').className = cls;
  for (const [id, s] of [['state', text], ['hint', hint], ['who', me?.label || '']]) if ($(id).textContent !== s) $(id).textContent = s;
  $('count').hidden = !counting;
  if (counting) $('count').textContent = Math.ceil(wait / 1000);
  $('flip').disabled = !!cur;
}
function drawGuide() {
  const v = $('view'), g = $('guide'), W = v.clientWidth, H = v.clientHeight;
  if (!v.videoWidth || !W) return;
  const k = Math.min(W / v.videoWidth, H / v.videoHeight), w = v.videoWidth * k, h = v.videoHeight * k;
  Object.assign(g.style, { left: (W - w) / 2 + 'px', top: (H - h) / 2 + 'px', width: w + 'px', height: h + 'px' });
  g.setAttribute('viewBox', `0 0 ${w} ${h}`);
  const add = (tag, a) => { const e = document.createElementNS('http://www.w3.org/2000/svg', tag);
    for (const n in a) e.setAttribute(n, a[n]); g.append(e); };
  g.replaceChildren();
  if (me?.role === 'face') { add('ellipse', { cx: w / 2, cy: h / 2, rx: Math.min(w, h) * .27, ry: Math.min(w, h) * .37, class: 'dash' }); return; }
  const top = h * .1, u = h * .8, x = w / 2, bw = Math.min(u * .62, w * .84);   // u = height of the person
  add('rect', { x: x - bw / 2, y: top, width: bw, height: u, rx: 14, class: 'dash' });
  add('circle', { cx: x, cy: top + u * .085, r: u * .06 });
  add('path', { d: `M${x} ${top + u * .15}V${top + u * .52}M${x - u * .2} ${top + u * .42}L${x} ${top + u * .2}L${x + u * .2} ${top + u * .42}`
    + `M${x - u * .1} ${top + u * .97}L${x} ${top + u * .52}L${x + u * .1} ${top + u * .97}` });
}
$('view').addEventListener('resize', () => {
  drawGuide();
  if (cur?.recorder && cur.w && $('view').videoWidth !== cur.w) note('the phone was turned during the recording');
});
addEventListener('resize', drawGuide);
$('edit').onclick = () => {
  $('label').value = me.label;
  document.querySelector(`input[name=role2][value=${me.role}]`).checked = true;
  $('panel').hidden = false;
};
$('panel').onsubmit = e => {
  e.preventDefault();
  me.label = $('label').value.trim() || me.label;
  me.role = document.querySelector('input[name=role2]:checked').value;
  if (ws) say({ t: 'set', label: me.label, role: me.role });
  else outSet = { t: 'set', label: me.label, role: me.role };
  $('panel').hidden = true;
  drawGuide();
};

$('go').onclick = async () => {
  $('go').disabled = true; $('introError').hidden = true;
  try {
    if (!navigator.mediaDevices || !window.MediaRecorder || !HTMLVideoElement.prototype.requestVideoFrameCallback)
      throw new Error('This browser cannot record video. Please use an up to date Chrome on Android, or Safari on iPhone.');
    if (matchMedia('(pointer: coarse)').matches) document.documentElement.requestFullscreen?.().catch(() => {});
    mimes = codecs();
    if (!mimes.length) throw new Error('This browser cannot record video in a format the PC understands.');
    await openCamera();
    await join();
    $('intro').hidden = true; $('live').hidden = false;
    stayAwake();
    navigator.getBattery?.().then(b => { battery = b; }).catch(() => {});
    $('view').requestVideoFrameCallback(onFrame);
    drawGuide(); talk(); clockLoop();
    setInterval(draw, 100); setInterval(preview, 150);
    setInterval(() => say(status()), 700);
    setInterval(async () => {
      const e = await navigator.storage?.estimate?.().catch(() => null);
      if (e?.quota) full = e.quota - e.usage < 400e6;
    }, 5000);
  } catch (e) {
    stream?.getTracks().forEach(t => t.stop());
    $('introError').textContent = e.message; $('introError').hidden = false;
  }
  $('go').disabled = false;
};
addEventListener('beforeunload', e => { if (cur) e.preventDefault(); });
(async () => { await openDb(); await leftovers(); uploader(); uploader(); })();
