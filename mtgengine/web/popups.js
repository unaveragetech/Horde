/* Every pop-up window gets an ✕ to close it and can be pinched to zoom. */
(() => {
const $ = id => document.getElementById(id);
const touch = matchMedia('(pointer: coarse)');
const press = sel => () => { const b = document.querySelector(sel); if (b) b.click(); };

// Topmost first. box = what pinching enlarges; close = what ✕ (and Android's Back) does.
const POPUPS = [
  { id: 'updpop', box: '.win', close: press('#updlater') },
  { id: 'insp', box: null, close: () => hideInsp(), when: () => touch.matches },
  { id: 'tutov', box: '#tutbox', close: press('#tskip') },
  { id: 'soundpanel', box: '.win', close: press('#spclose') },
  // closing the coach's warning always takes the safe choice: go back and change the move
  { id: 'hey', box: '.win', close: press('#hychange, #hygot') },
  { id: 'lesson', box: '.win', close: () => Lesson.close() },
  { id: 'autopop', box: '.win', close: press('#autono, #autodone') },
  { id: 'offer', box: ':scope > div', close: press('#oskip') },
  { id: 'build', box: '.win', close: press('#bclose') },
  { id: 'decks', box: '.win', close: press('#dclose') },
  { id: 'story', box: '.win', close: press('#stclose') },
  { id: 'learn', box: '.win', close: press('#lclose') },
  { id: 'setup', box: '.win', close: press('#sx') },
  { id: 'zone', box: '#zin', close: () => $('zone').click() },
];
const shown = el => !!el && getComputedStyle(el).display !== 'none';
const top = () => POPUPS.find(p => (!p.when || p.when()) && shown($(p.id)));
const boxOf = p => { const el = $(p.id); return p.box ? el.querySelector(p.box) : el; };

const style = document.createElement('style');
style.textContent = `#popx{position:fixed;z-index:75;display:none;width:34px;height:34px;padding:0;border-radius:50%;border:1px solid #e3b960;background:#171244f2;color:#ffe9ad;font:700 17px/32px system-ui,sans-serif;text-align:center;box-shadow:0 3px 12px #000c;cursor:pointer}
#lclose,#sx,#dclose,#spclose,#bclose,#stclose{display:none!important}
#learn .whead,#setup .whead,#decks .whead,#build .whead,#soundpanel .whead,#story .whead{padding-right:36px}
@media (pointer:coarse){#insp{pointer-events:auto!important}#insp,#zone,#learn,#setup,#tutov,#lesson,#offer,#decks,#build,#hey,#soundpanel,#updpop,#autopop,#story{touch-action:pan-x pan-y}}`;
document.head.append(style);

const x = document.createElement('button');
x.id = 'popx'; x.type = 'button'; x.textContent = '✕'; x.setAttribute('aria-label', 'Close');
document.body.append(x);
x.onclick = e => { e.stopPropagation(); close(); };

// ---- zoom state lives on the zoomed element and is dropped when its window closes
const zoomed = new Set();
const state = el => el._zoom || (el._zoom = { s: 1, x: 0, y: 0 });
const paint = el => {
  const z = state(el);
  el.style.transformOrigin = '0 0';
  el.style.translate = `${z.x}px ${z.y}px`;
  el.style.scale = z.s;
  zoomed.add(el);
};
const reset = el => { el.style.transformOrigin = el.style.translate = el.style.scale = ''; delete el._zoom; zoomed.delete(el); };
// Keep the enlarged window covering the screen: no dragging it off into the dark.
const clamp = el => {
  const z = state(el), r = el.getBoundingClientRect();
  const fix = (a, size, room) => (size <= room ? Math.min(Math.max(a, 0), room - size) : Math.min(Math.max(a, room - size), 0)) - a;
  z.x += fix(r.left, r.width, innerWidth); z.y += fix(r.top, r.height, innerHeight);
  paint(el);
};
// Move the box so that its top-left corner lands on (left, top) at scale s.
const place = (el, s, left, topY) => {
  const z = state(el);
  z.s = s; paint(el);
  const r = el.getBoundingClientRect();
  z.x += left - r.left; z.y += topY - r.top;
  paint(el);
  if (s === 1) { reset(el); return; }
  clamp(el);
};

function position() {
  const p = top(), el = p && boxOf(p);
  zoomed.forEach(z => { if (!z.isConnected || !shown(z) || !z.getClientRects().length) reset(z); });
  if (!el) { x.style.display = 'none'; return; }
  const r = el.getBoundingClientRect();
  x.style.display = 'block';
  x.style.left = Math.max(2, Math.min(r.right - 24, innerWidth - 36)) + 'px';
  x.style.top = Math.max(2, Math.min(r.top - 10, innerHeight - 36)) + 'px';
}
function close() { const p = top(); if (!p) return false; p.close(); position(); return true; }
setInterval(position, 150);

// ---- two fingers zoom; one finger moves a zoomed window, and scrolls its lists once at the edge
const mid = t => ({ x: (t[0].clientX + t[1].clientX) / 2, y: (t[0].clientY + t[1].clientY) / 2, d: Math.hypot(t[0].clientX - t[1].clientX, t[0].clientY - t[1].clientY) });
let pinch = null, drag = null;
const scrollRest = (from, root, dx, dy) => {
  for (let n = from; n && n !== root.parentElement; n = n.parentElement) {
    const cs = getComputedStyle(n);
    if (dy && /auto|scroll/.test(cs.overflowY) && n.scrollHeight > n.clientHeight) { const was = n.scrollTop; n.scrollTop -= dy / (root._zoom ? root._zoom.s : 1); if (n.scrollTop !== was) dy = 0; }
    if (dx && /auto|scroll/.test(cs.overflowX) && n.scrollWidth > n.clientWidth) { const was = n.scrollLeft; n.scrollLeft -= dx / (root._zoom ? root._zoom.s : 1); if (n.scrollLeft !== was) dx = 0; }
  }
};
const start = e => {
  const p = top(), el = p && boxOf(p);
  pinch = drag = null;
  if (!el) return;
  if (e.touches.length === 2) {
    const m = mid(e.touches), r = el.getBoundingClientRect();
    pinch = { el, m, left: r.left, top: r.top, s: state(el).s };
  } else if (e.touches.length === 1 && el._zoom && el._zoom.s > 1 && el.contains(e.target) && !e.target.closest('input,select')) {
    const t = e.touches[0];
    drag = { el, from: e.target, x: t.clientX, y: t.clientY, moved: false };
  }
};
addEventListener('touchstart', start, { passive: true, capture: true });
addEventListener('touchmove', e => {
  if (pinch && e.touches.length === 2) {
    if (e.cancelable) e.preventDefault();
    const m = mid(e.touches), s = Math.min(4, Math.max(1, pinch.s * m.d / pinch.m.d)), k = s / pinch.s;
    place(pinch.el, s, m.x - (pinch.m.x - pinch.left) * k, m.y - (pinch.m.y - pinch.top) * k);
    position();
  } else if (drag && e.touches.length === 1) {
    const t = e.touches[0], dx = t.clientX - drag.x, dy = t.clientY - drag.y;
    if (!drag.moved && Math.hypot(dx, dy) < 8) return;
    drag.moved = true; drag.x = t.clientX; drag.y = t.clientY;
    if (e.cancelable) e.preventDefault();
    const z = state(drag.el), bx = z.x, by = z.y;
    z.x += dx; z.y += dy; clamp(drag.el);
    scrollRest(drag.from, drag.el, dx - (z.x - bx), dy - (z.y - by));
    position();
  }
}, { passive: false, capture: true });
const end = e => { if (!e.touches.length) pinch = drag = null; else if (e.touches.length === 1) pinch = null; };
addEventListener('touchend', end, { passive: true, capture: true });
addEventListener('touchcancel', end, { passive: true, capture: true });
addEventListener('resize', () => zoomed.forEach(reset));

window.HordePopups = { close, list: POPUPS };
})();
