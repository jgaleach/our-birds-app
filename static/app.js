'use strict';
(() => {
const root = document.getElementById('root'), live = document.getElementById('live'), clip = document.getElementById('clip');
const state = { tab: 'birds', lib: null, filter: 'drawn', find: '', day: today(), listening: false };

function h(tag, props, ...kids) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(props || {})) {
    if (v == null || v === false) continue;
    if (k.startsWith('on')) e.addEventListener(k.slice(2), v);
    else if (k === 'html') e.innerHTML = v;            // only ever fixed icons from this file
    else if (k in e && k !== 'list' && typeof v !== 'string') e[k] = v;
    else if (k === 'class') e.className = v;
    else if (k === 'value') e.value = v;
    else e.setAttribute(k, v === true ? '' : v);
  }
  e.append(...kids.flat(9).filter(k => k != null && k !== false));
  return e;
}
function today(d = new Date()) { return new Date(d - d.getTimezoneOffset() * 6e4).toISOString().slice(0, 10); }
let toastTimer;
function toast(msg, bad) {
  const t = document.getElementById('toast');
  t.textContent = msg; t.className = 'on' + (bad ? ' err' : '');
  if (t.showPopover) { try { t.hidePopover(); } catch {} t.showPopover(); }          // sits above any open dialog
  clearTimeout(toastTimer); toastTimer = setTimeout(() => { t.className = ''; if (t.hidePopover) try { t.hidePopover(); } catch {} }, bad ? 6000 : 3500);
}
async function api(path, body, raw) {
  const o = { credentials: 'same-origin' };
  if (body !== undefined) { o.method = 'POST'; o.headers = { 'X-Our-Birds': '1' }; o.body = raw ? body : JSON.stringify(body); }
  let r;
  try { r = await fetch(path, o); } catch { throw new Error("Can't reach the mic Pi. Check that you're on the home Wi-Fi."); }
  const j = await r.json().catch(() => ({}));
  if (r.status === 401 && path !== '/api/login') { signIn(); throw new Error('Please sign in.'); }
  if (!r.ok) throw new Error(j.error || 'Something went wrong.');
  return j;
}
async function press(btn, busy, fn) {
  const was = [...btn.childNodes]; btn.disabled = true; btn.textContent = busy;
  try { return await fn(); } catch (e) { toast(e.message, true); } finally { btn.disabled = false; btn.replaceChildren(...was); }
}
const ago = (t, now) => {
  const s = Math.max(0, now - t);
  if (s < 90) return 'just now';
  if (s < 5400) return Math.round(s / 60) + ' minutes ago';
  if (s < 129600) return Math.round(s / 3600) + ' hours ago';
  return Math.round(s / 86400) + ' days ago';
};
const niceDate = s => new Date(s + 'T12:00').toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: 'numeric' });
const PLAY = '<svg viewBox="0 0 12 12" aria-hidden="true"><path d="M2 1l9 5-9 5z"/></svg>';
const TABS = [['birds', 'Birds'], ['draw', 'Drawings'], ['frame', 'Frame'], ['mic', 'Mic'], ['more', 'Health']];

// ---- shell ----
function signIn() {
  stopLive();
  document.querySelectorAll('dialog').forEach(d => d.remove());
  const pw = h('input', { type: 'password', autocomplete: 'current-password', 'aria-label': 'Password', placeholder: 'Password', required: true });
  const go = h('button', { class: 'btn wide' }, 'Sign in');
  root.replaceChildren(h('div', { class: 'signin' }, h('form', {
    onsubmit: e => { e.preventDefault(); press(go, 'Signing in…', async () => { await api('/api/login', { password: pw.value }); start(); }); }
  }, h('img', { src: '/icon-512.png', alt: '' }), h('h1', null, 'Our Birds'), pw, go,
    h('p', { class: 'dim small' }, 'You only need to do this once on each device.'))));
}
let main, nav, dock;
function start() {
  main = h('main'); dock = h('div', { id: 'dock' });
  nav = h('nav', { 'aria-label': 'Sections' },
    TABS.map(([id, label]) => h('a', { href: '#' + id, 'data-tab': id }, label)));
  root.replaceChildren(h('div', { class: 'app' }, nav, main));
  drawDock(); route();
}
let leave = null, visit = 0;
function route() {
  if (!main) return;
  const id = (TABS.find(t => '#' + t[0] === location.hash) || TABS[0])[0];
  if (id !== 'mic' && state.listening) stopLive();      // the Stop button is only on the Mic page
  state.tab = id; if (leave) leave(); leave = null;
  nav.querySelectorAll('a').forEach(a => a.dataset.tab === id ? a.setAttribute('aria-current', 'page') : a.removeAttribute('aria-current'));
  main.replaceChildren(h('p', { class: 'empty' }, 'Loading…')); scrollTo(0, 0);
  const n = ++visit, show = (...k) => { if (n === visit) main.replaceChildren(...k.flat().filter(Boolean)); };
  ({ birds, draw, frame, mic, more })[id](show, () => n === visit).catch(e => show(h('div', { class: 'empty' }, h('p', null, e.message),
    h('p', { style: 'margin-top:14px' }, h('button', { class: 'btn quiet', onclick: route }, 'Try again')))));
}
addEventListener('hashchange', route);
const top = (t, sub, side) => h('div', { class: 'top' }, h('div', null, h('p', { class: 'pre' }, 'our birds'), h('h1', null, t), sub && h('p', { class: 'dim' }, sub)), side);

// ---- live sound ----
function drawDock(msg) {
  if (!dock) return;
  dock.className = state.listening ? 'on' : '';
  dock.replaceChildren(h('div', { class: 't' }, state.listening ? 'Garden, live' : 'Listen to the garden',
    h('div', { class: 'small' }, msg || (state.listening ? 'A few seconds behind' : 'From the microphone outside'))),
    h('button', { class: 'btn', onclick: () => state.listening ? stopLive() : playLive() }, state.listening ? 'Stop' : 'Play'));
}
function playLive() {
  clip.pause(); state.listening = true; live.src = '/stream?t=' + Date.now(); drawDock('Connecting…');
  live.play().catch(e => { if (e.name !== 'AbortError') liveFailed(); });
}
function stopLive() { state.listening = false; live.pause(); live.removeAttribute('src'); live.load(); drawDock(); }
function liveFailed() { if (!state.listening) return; stopLive(); toast('The live sound isn’t playing. Try “Restart live sound” at the bottom of this page.', true); }
live.addEventListener('playing', () => drawDock());
live.addEventListener('waiting', () => state.listening && drawDock('Catching up…'));
live.addEventListener('error', liveFailed); live.addEventListener('ended', liveFailed);
let clipBtn;
function playClip(id, btn) {
  const same = clipBtn === btn && !clip.paused;
  if (clipBtn) clipBtn.classList.remove('on');
  clip.pause(); if (same) return;
  if (state.listening) stopLive();
  clipBtn = btn; btn.classList.add('on'); clip.src = '/clip/' + id;
  clip.play().catch(() => { btn.classList.remove('on'); toast('That recording couldn’t be played.', true); });
}
clip.addEventListener('ended', () => clipBtn && clipBtn.classList.remove('on'));

// ---- birds heard ----
async function birds(show, here) {
  const load = async () => {
    const d = await api('/api/birds?date=' + state.day);
    const shift = n => { const x = new Date(state.day + 'T12:00'); x.setDate(x.getDate() + n); state.day = today(x); load().catch(e => toast(e.message, true)); };
    const isToday = state.day === today();
    show(top(isToday ? 'Today' : niceDate(state.day), d.birds.length ? `${d.birds.length} kinds of bird, heard ${d.total} times` : null,
      h('div', { class: 'btns' }, h('button', { class: 'btn quiet', 'aria-label': 'Day before', onclick: () => shift(-1) }, '‹ Earlier'),
        !isToday && h('button', { class: 'btn quiet', 'aria-label': 'Day after', onclick: () => shift(1) }, 'Later ›'))),
      d.birds.length ? h('div', null, d.birds.map(b => h('div', { class: 'bird' },
        h('div', { class: 'pic' }, b.art && h('img', { src: `/art/${b.slug}.png?v=${b.art}`, alt: '', loading: 'lazy' })),
        h('div', null, h('h3', null, b.name), h('div', { class: 'clips' }, b.clips.length ? b.clips.slice(0, 4).map(c => {
          const btn = h('button', { class: 'clip', 'aria-label': `Play ${b.name} at ${c.time}`, title: `${c.confidence}% sure`, onclick: () => playClip(c.id, btn) },
            h('span', { html: PLAY, style: 'display:contents' }), c.time); return btn;
        }) : h('span', { class: 'dim small' }, 'Last heard ' + b.last.slice(0, 5)))),
        h('div', { class: 'count' }, b.count, h('div', { class: 'small dim', style: 'font-weight:400' }, b.count === 1 ? 'time' : 'times')))))
        : h('div', { class: 'empty' }, isToday ? 'No birds heard yet today.' : 'No birds were heard that day.'));
  };
  await load();
  const t = setInterval(() => here() && state.day === today() && clip.paused && !document.hidden && load().catch(() => {}), 60000);
  leave = () => { clearInterval(t); clip.pause(); };
}

// ---- drawings ----
const artOf = b => `/art/${b.slug}.png?v=${b.art}`;
async function draw(show) {
  state.lib = (await api('/api/library')).birds;
  const list = h('div'), find = h('input', { type: 'search', placeholder: 'Find any bird', 'aria-label': 'Find any bird', value: state.find });
  const drawn = state.lib.filter(b => b.current).length;
  const seg = h('div', { class: 'seg' });
  const paint = () => {
    seg.replaceChildren(...[['drawn', 'Our drawings'], ['todo', 'Still to draw'], ['all', 'All birds']].map(([k, l]) =>
      h('button', { 'aria-pressed': String(!state.find && state.filter === k), onclick: () => { state.filter = k; state.find = find.value = ''; paint(); } }, l)));
    const q = state.find.trim().toLowerCase();
    let b = q ? state.lib.filter(x => (x.name + ' ' + x.sci).toLowerCase().includes(q))
      : state.filter === 'drawn' ? state.lib.filter(x => x.current)
        : state.filter === 'todo' ? state.lib.filter(x => !x.current && x.heard) : state.lib;
    const more = b.length - 60; b = b.slice(0, 60);
    list.replaceChildren(b.length ? h('div', { class: 'grid' }, b.map(x => h('button', { class: 'card', onclick: () => openBird(x) },
      h('div', { class: 'pic' }, h('img', { src: artOf(x), alt: '', loading: 'lazy' }), x.current && (q || state.filter === 'all') && h('span', { class: 'tag' }, 'Our drawing')),
      h('div', null, h('b', null, x.name), h('div', { class: 'dim small' }, x.heard ? `Heard ${x.heard} ${x.heard === 1 ? 'time' : 'times'}` : 'Not heard yet')))))
      : h('p', { class: 'empty' }, q ? 'No bird by that name in the library.' : state.filter === 'drawn' ? 'No drawings yet. Pick a bird from “Still to draw”.' : 'Every bird you’ve heard has a drawing.'),
      more > 0 ? h('p', { class: 'empty' }, `${more} more. Search by name to find one.`) : '');
  };
  find.addEventListener('input', () => { state.find = find.value; paint(); });
  show(top('Drawings', drawn === 1 ? '1 bird drawn so far' : `${drawn} birds drawn so far`), h('div', { class: 'stack' }, seg, find, list));
  paint();
}
function sheet(title) {
  const body = h('div', { class: 'stack' });
  const d = h('dialog', { 'aria-label': title, onclose: () => d.remove() }, h('div', { class: 'in' },
    h('div', { class: 'head' }, h('h2', null, title), h('button', { class: 'x', 'aria-label': 'Close', onclick: () => d.close() }, '×')), body));
  document.body.append(d); d.showModal();
  return { d, body, close: () => d.close() };
}
async function openBird(b) {
  const s = sheet(b.name);
  const paint = info => {
    const pick = h('input', { type: 'file', accept: 'image/jpeg,image/png,image/webp', style: 'display:none', onchange: () => pick.files[0] && (s.close(), addDrawing(b, pick.files[0])) });
    const cur = info.current;
    const card = (key, src, label, on) => h('div', { class: 'v' + (on ? ' now' : '') }, h('div', { class: 'pic' }, h('img', { src, alt: label })), h('div', { class: 'small' }, label),
      on ? h('div', { class: 'small', style: 'font-weight:600;color:var(--ink-2);padding:8px 0' }, 'In use') :
        h('button', { class: 'btn quiet', onclick: e => press(e.currentTarget, 'Changing…', async () => { await api('/api/switch', { slug: b.slug, to: key }); await changed(b, s, key === 'original' ? 'Back to the library picture.' : 'Picture changed.'); }) }, 'Use this'));
    s.body.replaceChildren(...[
      h('div', { class: 'pic big' }, h('img', { src: artOf(b), alt: `Current picture of ${b.name}` })),
      cur && h('button', { class: 'btn wide', onclick: () => { s.close(); adjust(b, info); } }, 'Make it clearer on the frame'),
      h('button', { class: 'btn wide' + (cur ? ' quiet' : ''), onclick: () => pick.click() }, info.items.length ? 'Add another drawing' : 'Add a drawing'), pick,
      info.items.length ? h('div', null, h('h3', { style: 'margin-bottom:10px' }, 'Pictures of this bird'), h('div', { class: 'versions' },
        info.items.map(i => card(i.id, `/drawing/${b.slug}/${i.id}.png${i.look ? '?look=' + LOOKS.map(l => i.look[l[0]]).join('-') : ''}`, niceDate(i.date), i.id === cur)),
        info.original ? card('original', `/original/${b.slug}.png`, 'Library picture', !cur) : h('p', { class: 'small dim' }, 'The library picture for this bird wasn’t found on the station.'))) : null,
      info.items.some(i => i.photo) ? h('details', null, h('summary', { class: 'small', style: 'padding:10px 0;cursor:pointer' }, 'See the original photos'),
        h('div', { class: 'versions' }, info.items.filter(i => i.photo).map(i => h('div', { class: 'v' }, h('img', { src: `/drawing/${b.slug}/${i.id}.jpg`, alt: 'Photo of the drawing', style: 'width:100%;border-radius:12px', loading: 'lazy' }), h('div', { class: 'small' }, niceDate(i.date)))))) : null].filter(Boolean));
  };
  s.body.append(h('p', { class: 'empty' }, 'Loading…'));
  try { paint(await api('/api/library/' + b.slug)); } catch (e) { s.close(); toast(e.message, true); }
}
async function changed(b, s, msg, info) {
  route();
  s.body.replaceChildren(...[h('p', null, msg + ' The collage page uses it straight away.'),
    h('p', { class: 'dim' }, 'The frame keeps its present picture until it next redraws.'),
    info && h('button', { class: 'btn quiet', onclick: () => { s.close(); adjust(b, info); } }, 'Make it clearer on the frame'),
    h('div', { class: 'btns' }, h('button', { class: 'btn', onclick: e => press(e.currentTarget, 'Asking the frame…', async () => { await api('/api/frame/refresh', {}); s.close(); toast('The frame is redrawing. It takes a few minutes.'); }) }, 'Redraw the frame now'),
      h('button', { class: 'btn quiet', onclick: s.close }, 'Done'))].filter(Boolean));
}
// The order matters: it's also the order in the picture's address.
const LOOKS = [['contrast', 'Contrast', 60], ['lines', 'Thicker lines', 30], ['colour', 'Stronger colour', 30]];
function adjust(b, info) {
  const s = sheet(b.name), id = info.current, was = info.items.find(i => i.id === id).look || {};
  const look = Object.fromEntries(LOOKS.map(([k]) => [k, was[k] || 0]));
  let pics = null, view = 'frame', n = 0, timer;
  const img = h('img', { alt: 'Preview of the drawing' }), pic = h('div', { class: 'pic big look busy' }, img), err = h('p', { class: 'bad small', role: 'alert', hidden: true });
  const seg = h('div', { class: 'seg' }), rows = h('div', { class: 'stack' });
  const save = h('button', { class: 'btn', style: 'flex:1', disabled: true }, 'Save');
  const paint = () => {
    seg.replaceChildren(...[['frame', 'On the frame'], ['screen', 'On a screen']].map(([k, l]) => h('button', { 'aria-pressed': String(view === k), onclick: () => { view = k; paint(); } }, l)));
    pic.classList.toggle('ink', view === 'frame');
    if (pics) img.src = pics[view];
  };
  const run = async () => {
    const me = ++n; pic.classList.add('busy'); err.hidden = true;
    try { const r = await api('/api/look/preview', { slug: b.slug, id, ...look }); if (me !== n) return; pics = r; paint(); }
    catch (e) { if (me === n) { err.textContent = e.message; err.hidden = false; } }
    if (me === n) pic.classList.remove('busy');
  };
  const moved = () => { save.disabled = LOOKS.every(([k]) => look[k] === (was[k] || 0)); clearTimeout(timer); timer = setTimeout(run, 200); };
  const inputs = LOOKS.map(([k, name]) => {
    const v = h('span', { class: 'val' }), i = h('input', { type: 'range', min: '0', max: '100', step: '5', 'aria-label': name, oninput: () => { look[k] = +i.value; set(); moved(); } });
    const set = () => { i.value = look[k]; v.textContent = look[k] || 'Off'; };
    set(); rows.append(h('div', null, h('div', { class: 'row', style: 'min-height:30px' }, h('h3', null, name), v), i));
    return set;
  });
  const all = f => { LOOKS.forEach(l => look[l[0]] = f(l)); inputs.forEach(set => set()); moved(); };
  save.addEventListener('click', () => press(save, 'Saving…', async () => { await api('/api/look', { slug: b.slug, id, ...look }); await changed(b, s, 'Saved.'); }));
  s.body.append(pic, seg, err,
    h('div', { class: 'btns' }, h('button', { class: 'btn quiet', onclick: () => all(l => l[2]) }, 'Suggested'), h('button', { class: 'btn quiet', onclick: () => all(() => 0) }, 'As drawn')), rows, save,
    h('p', { class: 'small dim' }, 'The frame has only six colours, so the preview is a close guess. The drawing itself is kept, and you can change this at any time.'));
  paint(); run();
}
async function shrink(file) {
  // Safari can open iPhone photos of every kind; this also makes the upload small.
  const url = URL.createObjectURL(file);
  try {
    const im = new Image(); im.src = url; await im.decode();
    const k = Math.min(1, 2400 / Math.max(im.naturalWidth, im.naturalHeight));
    const c = h('canvas'); c.width = Math.round(im.naturalWidth * k); c.height = Math.round(im.naturalHeight * k);
    c.getContext('2d').drawImage(im, 0, 0, c.width, c.height);
    const blob = await new Promise(r => c.toBlob(r, 'image/jpeg', .92));
    if (!blob) throw 0;
    return { canvas: c, blob };
  } catch { throw new Error('That photo couldn’t be opened here. Try a JPEG, or send it from your phone.'); } finally { URL.revokeObjectURL(url); }
}
async function addDrawing(b, file) {
  const s = sheet(`${b.name}: new drawing`);
  s.body.append(h('p', { class: 'empty' }, 'Opening the photo…'));
  let shot, up;
  try { shot = await shrink(file); up = await api('/api/photo', shot.blob, true); } catch (e) { s.close(); return toast(e.message, true); }
  let rot = 0, box = [.12, .1, .88, .9], strength = 50;
  const cropStep = () => {
    const src = shot.canvas, side = rot % 180 !== 0, w = side ? src.height : src.width, hh = side ? src.width : src.height;
    const c = h('canvas'); const k = Math.min(1, 1200 / Math.max(w, hh)); c.width = w * k; c.height = hh * k;
    const g = c.getContext('2d'); g.translate(c.width / 2, c.height / 2); g.rotate(rot * Math.PI / 180); g.scale(k, k); g.drawImage(src, -src.width / 2, -src.height / 2);
    const bx = h('div', { class: 'box' }, ['nw', 'ne', 'sw', 'se'].map(n => h('i', { class: n, 'data-h': n })));
    const wrap = h('div', { class: 'crop' }, c, bx);
    const place = () => Object.assign(bx.style, { left: box[0] * 100 + '%', top: box[1] * 100 + '%', width: (box[2] - box[0]) * 100 + '%', height: (box[3] - box[1]) * 100 + '%' });
    const fit = () => { const W = Math.min(s.body.clientWidth, innerHeight * .54 * w / hh); wrap.style.width = W + 'px'; wrap.style.height = W * hh / w + 'px'; };
    let drag = null;
    wrap.addEventListener('pointerdown', e => { const t = e.target.closest('[data-h],.box'); if (!t) return; e.preventDefault(); wrap.setPointerCapture(e.pointerId); drag = { how: t.dataset.h || 'move', x: e.clientX, y: e.clientY, from: [...box] }; });
    wrap.addEventListener('pointermove', e => {
      if (!drag) return;
      const r = wrap.getBoundingClientRect(), dx = (e.clientX - drag.x) / r.width, dy = (e.clientY - drag.y) / r.height, f = drag.from, m = .08;
      const cl = (v, a, z) => Math.min(Math.max(v, a), z);
      if (drag.how === 'move') { const mx = cl(dx, -f[0], 1 - f[2]), my = cl(dy, -f[1], 1 - f[3]); box = [f[0] + mx, f[1] + my, f[2] + mx, f[3] + my]; }
      else {
        if (drag.how.includes('w')) box[0] = cl(f[0] + dx, 0, box[2] - m); if (drag.how.includes('e')) box[2] = cl(f[2] + dx, box[0] + m, 1);
        if (drag.how.includes('n')) box[1] = cl(f[1] + dy, 0, box[3] - m); if (drag.how.includes('s')) box[3] = cl(f[3] + dy, box[1] + m, 1);
      }
      place();
    });
    for (const ev of ['pointerup', 'pointercancel']) wrap.addEventListener(ev, () => drag = null);
    s.body.replaceChildren(h('p', { class: 'dim' }, 'Put the box around just this bird, feet and all.'), wrap,
      h('div', { class: 'btns' }, h('button', { class: 'btn quiet', onclick: () => { rot = (rot + 90) % 360; box = [.12, .1, .88, .9]; cropStep(); } }, 'Turn the photo'),
        h('button', { class: 'btn', style: 'flex:1', onclick: previewStep }, 'Next')));
    fit(); place();
  };
  const previewStep = () => {
    const img = h('img', { alt: 'The drawing with its paper removed' }), pic = h('div', { class: 'pic big busy' }, img);
    const err = h('p', { class: 'bad small', role: 'alert' }), use = h('button', { class: 'btn', style: 'flex:1', disabled: true }, 'Use this drawing');
    const when = h('input', { type: 'date', value: today(), max: today() });
    let n = 0, timer;
    const run = async () => {
      const me = ++n; pic.classList.add('busy'); use.disabled = true; err.textContent = '';
      try { const r = await api('/api/preview', { photo: up.photo, crop: box, rotate: rot, strength }); if (me !== n) return; img.src = r.image; await img.decode().catch(() => {}); use.disabled = false; }
      catch (e) { if (me === n) { img.removeAttribute('src'); err.textContent = e.message; } }
      if (me === n) pic.classList.remove('busy');
    };
    const slide = h('input', { type: 'range', min: '0', max: '100', step: '5', value: String(strength), 'aria-label': 'How much faint crayon to keep', oninput: () => { strength = +slide.value; use.disabled = true; clearTimeout(timer); timer = setTimeout(run, 250); } });
    use.addEventListener('click', () => press(use, 'Putting it in place…', async () => { const info = await api('/api/use', { photo: up.photo, slug: b.slug, date: when.value }); await changed(b, s, `The ${b.name.toLowerCase()} drawing is in.`, info); }));
    s.body.replaceChildren(pic, err, h('div', null, h('div', { class: 'row', style: 'min-height:30px' }, h('span', null, 'Cleaner'), h('span', null, 'Keep faint crayon')), slide),
      h('label', { class: 'row' }, h('span', null, 'Drawn on'), when),
      h('div', { class: 'btns' }, h('button', { class: 'btn quiet', onclick: cropStep }, 'Back'), use));
    run();
  };
  cropStep();
}

// ---- settings pages share a save bar ----
function form(saved, save) {
  const now = { ...saved }, bar = h('div', { class: 'savebar', hidden: true, style: 'display:none' });
  const dirty = () => Object.fromEntries(Object.entries(now).filter(([k, v]) => v !== saved[k]));
  const check = () => { bar.style.display = Object.keys(dirty()).length ? '' : 'none'; bar.hidden = false; };
  const btn = h('button', { class: 'btn', onclick: () => press(btn, 'Saving…', () => save(dirty())) }, 'Save');
  bar.append(h('span', null, 'Changes not saved yet'), h('div', { class: 'btns' }, h('button', { class: 'btn plain', onclick: route }, 'Undo'), btn));
  return { now, bar, clean: () => !Object.keys(dirty()).length, set: (k, v) => { now[k] = v; check(); } };
}
const seg = (opts, val, on, label) => { const e = h('div', { class: 'seg', role: 'group', 'aria-label': label }); const p = v => e.replaceChildren(...opts.map(([k, l]) => h('button', { 'aria-pressed': String(k === v), onclick: () => { p(k); on(k); } }, l))); p(val); return e; };

// ---- frame ----
async function frame(show, here) {
  let f = await api('/api/frame?fresh=1'), F;
  const paint = () => {
    F = form({ hours: f.hours, interval: f.interval, quiet_start: f.quiet_start, quiet_end: f.quiet_end }, async d => {
      if ('quiet_start' in d || 'quiet_end' in d) { d.quiet_start = F.now.quiet_start; d.quiet_end = F.now.quiet_end; }
      f = await api('/api/frame', d); paint(); toast('Saved to the frame.');
    });
    const hrs = [[1, '1 hour'], [3, '3'], [6, '6'], [12, '12'], [24, '24'], [168, 'Week']], ints = [5, 10, 15, 30, 60, 120, 180, 360];
    const hour = (k, label) => h('select', { 'aria-label': label, onchange: e => F.set(k, +e.target.value) }, [...Array(24).keys()].map(n => h('option', { value: String(n), selected: n === F.now[k] }, String(n).padStart(2, '0') + ':00')));
    const quietOn = f.quiet_start !== f.quiet_end, times = h('div', { class: 'row', style: quietOn ? '' : 'display:none' });
    const fill = () => times.replaceChildren(h('span', null, 'Between'), h('div', { class: 'btns' }, hour('quiet_start', 'Quiet from'), hour('quiet_end', 'Quiet until'))); fill();
    const go = h('button', { class: 'btn', disabled: f.refreshing, onclick: () => press(go, 'Asking the frame…', async () => { f = await api('/api/frame/refresh', {}); f.refreshing = true; asked = f.last_refresh; paint(); watch(); }) }, f.refreshing ? 'Redrawing…' : 'Redraw now');
    show(top('Frame'), h('section', null, h('div', { class: 'row' }, h('div', null, h('h2', null, f.refreshing ? 'Redrawing the picture' : f.last_refresh ? 'Redrawn ' + ago(f.last_refresh, f.now) : 'Not redrawn yet'),
      h('p', { class: 'dim small' }, f.refreshing ? 'This takes a few minutes. The screen flashes near the end.' : f.timer_on ? (f.next_check ? `Next check at ${new Date(f.next_check * 1000).toLocaleTimeString('en-GB', { hour: '2-digit', minute: '2-digit' })}. It only redraws if the birds have changed.` : 'It redraws when the birds change.') : 'Its schedule is switched off. Save a new check time to start it.')), go)),
      h('section', { class: 'stack' }, h('div', null, h('h2', null, 'Show birds heard in the last'), h('p', { class: 'dim small' }, 'A short time feels livelier, but the frame can be empty at night.')), seg(hrs, f.hours, v => F.set('hours', v), 'Hours shown')),
      h('section', { class: 'row' }, h('div', null, h('h2', null, 'Check for new birds'), h('p', { class: 'dim small' }, 'Frequent redraws wear the screen a little faster.')),
        h('select', { 'aria-label': 'How often', onchange: e => F.set('interval', +e.target.value) }, [...new Set([f.interval, ...ints])].filter(Boolean).sort((a, b) => a - b).map(n => h('option', { value: String(n), selected: n === f.interval }, n < 60 ? `Every ${n} minutes` : n === 60 ? 'Every hour' : `Every ${n / 60} hours`)))),
      h('section', { class: 'stack' }, h('label', { class: 'row' }, h('div', null, h('h2', null, 'Quiet hours'), h('p', { class: 'dim small' }, 'No flashing while you sleep.')),
        h('input', { type: 'checkbox', class: 'switch', checked: quietOn, onchange: e => { const on = e.target.checked; F.set('quiet_start', on ? 22 : 0); F.set('quiet_end', on ? 6 : 0); times.style.display = on ? '' : 'none'; fill(); } })), times), F.bar);
  };
  let t, asked = null;
  const watch = () => { clearInterval(t); t = setInterval(async () => {
    if (!here()) return clearInterval(t);
    try { f = await api('/api/frame?fresh=1'); } catch { return; }
    if (f.refreshing) return;
    clearInterval(t); if (F.clean()) paint();          // never wipe a half-made change
    if (asked !== null) f.last_refresh > asked ? toast('The frame has a new picture.') : toast('The frame didn’t redraw. It said: ' + (f.last_message || 'nothing'), true);
    asked = null;
  }, 8000); };
  paint(); if (f.refreshing) watch();
  leave = () => clearInterval(t);
}

// ---- microphone ----
async function mic(show, here) {
  let m = await api('/api/mic');
  const bar = h('i'), word = h('span', { class: 'val' }, '…');
  const level = async () => {
    if (document.hidden) return;
    try {
      const l = (await api('/api/level')).level; if (!here()) return;
      if (!l || l.age > 40) { word.textContent = 'No sound arriving'; bar.style.width = '0'; return; }
      const pct = Math.min(100, Math.max(2, (l.peak + 70) / 70 * 100)); bar.style.width = pct + '%';
      bar.style.background = l.peak > -1 ? 'var(--danger)' : l.peak < -55 ? 'var(--warn)' : '';
      word.textContent = l.peak > -1 ? 'Too loud' : l.peak < -55 ? 'Very quiet' : 'Good';
    } catch { word.textContent = 'Unknown'; }
  };
  const slider = (F, k, lab, help, min, max, step, fmt) => {
    if (m[k] == null) return null;
    const v = h('span', { class: 'val' }, fmt(m[k]));
    return h('div', null, h('div', { class: 'row', style: 'min-height:34px' }, h('h3', null, lab), v), h('input', { type: 'range', min: String(min), max: String(max), step: String(step), value: String(m[k]), 'aria-label': lab, oninput: e => { v.textContent = fmt(+e.target.value); F.set(k, +e.target.value); } }), h('p', { class: 'dim small' }, help));
  };
  const paint = () => {
    const F = form({ confidence: m.confidence, overlap: m.overlap, sensitivity: m.sensitivity, range: m.range, gain: m.gain, auto_gain: m.auto_gain }, async d => { m = await api('/api/mic', d); paint(); toast('Saved to the microphone.'); });
    show(top('Mic'), dock,
      h('section', null, h('div', { class: 'row' }, h('h2', null, 'Sound level'), word), h('div', { class: 'meter' }, bar), h('p', { class: 'dim small', style: 'margin-top:8px' }, 'Clap near the microphone and this should jump within a few seconds.')),
      h('section', { class: 'stack' }, m.gain_error ? h('p', { class: 'bad' }, m.gain_error) : [
        h('label', { class: 'row' }, h('div', null, h('h2', null, 'Automatic volume'), h('p', { class: 'dim small' }, 'The sound adapter turns itself up and down.')), h('input', { type: 'checkbox', class: 'switch', checked: !!m.auto_gain, onchange: e => F.set('auto_gain', e.target.checked) })),
        slider(F, 'gain', 'Microphone volume', 'Higher hears quieter birds, but more hiss.', 0, m.gain_max, 1, v => `${v} of ${m.gain_max}`)]),
      h('section', { class: 'stack' }, h('h2', null, 'Naming birds'),
        slider(F, 'confidence', 'How sure it must be', 'Lower finds more birds and makes more mistakes. 60 to 70% suits a garden.', .1, .95, .05, v => Math.round(v * 100) + '%'),
        slider(F, 'range', 'Local birds only', 'Higher blocks birds that are unusual for here at this time of year. 0.05 is a good start.', .005, .3, .005, v => v.toFixed(3).replace(/0$/, '')),
        slider(F, 'overlap', 'Listen twice', 'How many seconds each check overlaps the last. More catches more calls and works the Pi harder.', 0, 2.5, .5, v => v.toFixed(1) + ' s'),
        slider(F, 'sensitivity', 'Sensitivity', 'Best left alone.', .5, 1.5, .05, v => v.toFixed(2)),
        h('p', { class: 'dim small' }, 'Saving these restarts bird naming, which takes about a minute.')),
      F.bar,
      h('section', { class: 'stack' }, h('h2', null, 'If something’s stuck'), h('div', { class: 'btns' },
        ...[['Restart live sound', '/api/sound/restart', 'Live sound restarted. Give it ten seconds.'], ['Restart listening', '/api/listening/restart', 'Listening restarted.']].map(([l, p, ok]) => h('button', { class: 'btn quiet', onclick: e => press(e.currentTarget, 'Restarting…', async () => { await api(p, {}); toast(ok); }) }, l)))));
  };
  paint(); level(); const t = setInterval(level, 3000); leave = () => clearInterval(t);
}

// ---- health ----
async function more(show, here) {
  const m = await api('/api/health');
  const line = (ok, l, v) => h('div', { class: 'row' }, h('span', null, h('span', { class: 'dot' + (ok === true ? '' : ok === false ? ' off' : ' warn') }), l), h('span', { class: 'val' }, v));
  const heat = t => t == null ? null : line(t < 70 ? true : t < 80 ? null : false, 'Temperature', t + ' °C');
  const up = s => s < 7200 ? Math.round(s / 60) + ' minutes' : s < 172800 ? Math.round(s / 3600) + ' hours' : Math.round(s / 86400) + ' days';
  const fr = h('section', { class: 'stack' }, h('h2', null, 'Frame Pi'), h('p', { class: 'dim' }, 'Asking the frame…'));
  const power = (pi, name) => h('div', { class: 'btns' }, h('button', { class: 'btn quiet', onclick: () => confirmPower(pi, 'reboot', name) }, 'Restart'), h('button', { class: 'btn danger', onclick: () => confirmPower(pi, 'poweroff', name) }, 'Shut down'));
  const lb = m.last_bird;
  show(top('Health'), h('section', null, h('h2', null, 'Mic Pi'),
    line(m.recording, 'Listening', m.recording ? 'On' : 'Stopped'), line(m.analysing, 'Naming birds', m.analysing ? 'On' : 'Stopped'),
    line(m.level ? (m.level.peak < -55 ? null : true) : null, 'Sound arriving', m.level ? (m.level.peak < -55 ? 'Very quiet' : 'Yes') : 'Not just now'),
    lb && line(true, 'Last bird', `${lb.name}, ${lb.date === today() ? lb.time.slice(0, 5) : niceDate(lb.date)}`), heat(m.temp),
    m.power_low != null && line(!m.power_low && !m.too_hot ? (m.power_low_before ? null : true) : false, 'Power', m.power_low ? 'Too low' : m.too_hot ? 'Slowed by heat' : m.power_low_before ? 'Dipped since start' : 'Good'),
    line(m.disk_free_pct > 15 ? true : m.disk_free_pct > 7 ? null : false, 'Space left', m.disk_free_pct + '%'), line(true, 'Running for', up(m.uptime)), h('div', { style: 'margin-top:12px' }, power('mic', 'mic Pi'))), fr,
    h('section', { class: 'stack' }, h('h2', null, 'This app'), h('div', { class: 'btns' }, h('button', { class: 'btn quiet', onclick: e => press(e.currentTarget, 'Signing out…', async () => { await api('/api/logout', {}); signIn(); }) }, 'Sign out here'),
      h('button', { class: 'btn quiet', onclick: e => press(e.currentTarget, 'Signing out…', async () => { await api('/api/logout', { everyone: true }); signIn(); }) }, 'Sign out every device'))));
  try {
    const f = await api('/api/frame'); if (!here()) return;
    fr.replaceChildren(h('h2', null, 'Frame Pi'), h('div', null, line(true, 'Connected', 'Yes'), line(f.timer_on, 'Schedule', f.timer_on ? `Every ${f.interval} minutes` : 'Off'), line(true, 'Last redrawn', f.last_refresh ? ago(f.last_refresh, f.now) : 'Never'), heat(f.temp), line(true, 'Running for', up(f.uptime))), power('frame', 'frame Pi'));
  } catch (e) { fr.replaceChildren(h('h2', null, 'Frame Pi'), line(false, 'Connected', 'No'), h('p', { class: 'dim small' }, e.message)); }
}
function confirmPower(pi, action, name) {
  const off = action === 'poweroff', s = sheet(off ? `Shut down the ${name}?` : `Restart the ${name}?`);
  s.body.append(h('p', null, pi === 'mic' ? (off ? 'Listening stops, and this app stops too. To start again you’ll need to unplug the Pi and plug it back in.' : 'Listening and this app stop for about two minutes.')
    : (off ? 'The frame keeps its present picture. To start it again you’ll need to unplug it and plug it back in.' : 'The frame will be away for a minute or two.')),
    h('div', { class: 'btns' }, h('button', { class: off ? 'btn danger' : 'btn', onclick: e => press(e.currentTarget, 'Sending…', async () => { await api('/api/power', { pi, action }); s.close(); toast(off ? `The ${name} is shutting down. Wait 30 seconds before unplugging it.` : `The ${name} is restarting.`); }) }, off ? 'Shut down' : 'Restart'),
      h('button', { class: 'btn quiet', onclick: s.close }, 'Cancel')));
}

api('/api/me').then(r => r.signed_in ? start() : signIn()).catch(e => root.replaceChildren(h('div', { class: 'signin' }, h('div', null, h('h2', null, 'Can’t reach the mic Pi'), h('p', { class: 'dim', style: 'margin:8px 0 18px' }, 'Check that you’re on the home Wi-Fi and the Pi is plugged in.'), h('button', { class: 'btn', onclick: () => location.reload() }, 'Try again')))));
})();
