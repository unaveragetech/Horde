/* Touch and phone-size support. Does nothing on a desktop window. */
(() => {
const phone = matchMedia('(max-width: 800px), (max-height: 500px)');
const touch = matchMedia('(pointer: coarse)');
const $ = id => document.getElementById(id);

// The bottom panel has tabs; tapping the open tab (or the arrow) changes its height.
const aside = document.querySelector('aside');
$('log').parentElement.id = 'logbox';
const tabs = document.createElement('div');
tabs.id = 'mtabs';
tabs.innerHTML = ['play:Play', 'stack:Stack', 'coach:Coach', 'info:Info'].map(t => t.split(':')).map(([k, n]) => `<button data-t="${k}">${n}</button>`).join('') + '<button data-size aria-label="Resize panel">▲</button>';
const wait = document.createElement('div');
wait.id = 'mwait'; wait.textContent = 'Waiting for the table… your choices appear here.';
aside.prepend(tabs); aside.append(wait);
const sheet = s => { document.body.dataset.sheet = s; tabs.lastElementChild.textContent = s === 'full' ? '▼' : '▲'; };
const tab = t => {
  document.body.dataset.tab = t;
  tabs.querySelectorAll('[data-t]').forEach(b => b.classList.toggle('on', b.dataset.t === t));
  aside.scrollTop = 0;
};
tabs.onclick = e => {
  const b = e.target.closest('button'); if (!b) return;
  const size = document.body.dataset.sheet;
  if (!b.dataset.t) sheet(size === 'half' ? 'full' : size === 'full' ? 'low' : 'half');
  else if (b.dataset.t === document.body.dataset.tab) sheet(size === 'full' ? 'half' : 'full');
  else { tab(b.dataset.t); if (size === 'low') sheet('half'); }
};
addEventListener('click', e => { if (e.target.closest('#tut2')) { tab('coach'); sheet('half'); } }, true);
tab('play'); sheet('half');

// The header keeps only the turn and phase; everything else lives in a menu.
const menu = document.createElement('button');
menu.id = 'mmenu'; menu.className = 'go alt sm'; menu.textContent = '☰ Menu';
const phase = document.createElement('span');
phase.id = 'mphase';
$('status').before(phase);
document.querySelector('header').append(menu);
const setMenu = on => { document.body.classList.toggle('menu', on); menu.textContent = on ? '✕ Close' : '☰ Menu'; };
menu.onclick = () => setMenu(!document.body.classList.contains('menu'));
$('ctl').addEventListener('click', e => { if (e.target.closest('button') && !e.target.closest('#pause,#step,#skip')) setMenu(false); });

// All four boards are on screen. Cards shrink until each board fits; tapping a board enlarges it.
let focus = null;
const seatIds = () => {                                   // boards are drawn starting from the viewer
  const s = cur, ids = s.order.filter(id => s.players.some(p => p.id === id)), mine = ids.indexOf(s.viewer);
  return mine > 0 ? [...ids.slice(mine), ...ids.slice(0, mine)] : ids;
};
const fit = () => {
  if (!phone.matches) return;
  const box = $('boards');
  box.querySelectorAll('.board').forEach(el => {
    let w = el.classList.contains('big') ? 80 : 62;
    el.style.setProperty('--cw', w + 'px');
    const over = () => el.lastElementChild.getBoundingClientRect().bottom > el.getBoundingClientRect().bottom - 2;
    while (w > 26 && over()) el.style.setProperty('--cw', (w -= 3) + 'px');
  });
  const r = box.getBoundingClientRect();
  document.body.style.setProperty('--fxtop', Math.round(r.top + r.height / 2 - 62) + 'px');
};
const layout = () => {
  if (!phone.matches || typeof cur === 'undefined' || !cur) return;
  const box = $('boards'), ids = seatIds();
  box.classList.toggle('focus', ids.includes(focus));
  box.querySelectorAll('.board').forEach((el, i) => {
    el.classList.toggle('big', ids[i] === focus);
    const stats = el.querySelector('h3>span:last-child');
    stats.childNodes.forEach(n => { if (n.nodeType === 3) n.textContent = n.textContent.replace(/lib \d+ · /, '').replace('hand ', '✋').replace(/ · /g, ' '); });
    const name = el.querySelector('.nm2'); name.textContent = name.textContent.replace(' ◀ priority', ' ◀').replace(' (you)', '');
    if (ids[i] === cur.active) name.textContent = '▶ ' + name.textContent;
    const p = cur.players.find(x => x.id === ids[i]);
    el.classList.toggle('out', !!(p && (p.lost || (p.life <= 0 && cur.players.some(x => x.life > 0)))));
  });
  fit();
};
const showStatus = () => {
  if (typeof cur === 'undefined' || !cur) return;
  const step = (typeof STEPS !== 'undefined' && STEPS.find(x => x[0] === cur.step)) || [];
  phase.textContent = step[1] || '';
  tabs.querySelector('[data-t=stack]').classList.toggle('dot', cur.stack.length > 0);
};
$('boards').addEventListener('click', e => {
  if (!phone.matches || e.target.closest('.zl')) return;
  const el = e.target.closest('.board'); if (!el) return;
  const id = seatIds()[[...$('boards').querySelectorAll('.board')].indexOf(el)];
  focus = focus === id ? null : id;
  renderBoards(cur);
});
// the panel changes height with each decision: refit the cards when the table does
if (window.ResizeObserver) new ResizeObserver(() => requestAnimationFrame(fit)).observe($('boards'));
if (phone.matches && $('fxsay')) $('left').insertBefore($('fxsay'), $('hand'));

const hook = (name, after) => { const real = window[name]; window[name] = function (...a) { const r = real.apply(this, a); after(...a); return r; }; };
hook('renderBoards', layout);        // before the animations measure where the cards are
hook('render', showStatus);
// a new decision brings you back to the Play tab
hook('showAsk', () => { tab('play'); if (document.body.dataset.sheet === 'low') sheet('half'); setMenu(false); });
hook('endPanel', () => { tab('play'); sheet('half'); });

// The screen tour points at things that live behind a tab or the menu on a phone: open the right one first.
window.hordeTour = want => {
  if (!phone.matches) return;
  const where = { '#stackbox': 'stack', '#resbox': 'stack', '#layerbox': 'stack', '#tutor': 'coach' }[want];
  setMenu(want === '#ctl' || want === '#learnbtn');
  tab(where || 'play'); sheet(where ? 'full' : 'half');
  return want === '#phase' ? '#mphase' : want === '#order' ? '#boards' : null;
};

// Touch has no hover: press and hold a card to read it; tap anywhere to put it away.
if (touch.matches) {
  addEventListener('mouseover', e => e.stopPropagation(), true);
  let timer = 0, held = false, x = 0, y = 0;
  const cancel = () => { clearTimeout(timer); timer = 0; };
  let tapAway = false;                      // a tap outside the open card puts it away; a pinch or a pan does not
  addEventListener('touchstart', e => {
    held = false;
    x = e.touches[0].clientX; y = e.touches[0].clientY;
    if (e.touches.length > 1) { tapAway = false; cancel(); return; }
    const own = e.target.closest && e.target.closest('#insp,#popx');
    const t = !own && e.target.closest && e.target.closest('[data-id],[data-card]');
    tapAway = !own && !t;
    if (t) timer = setTimeout(() => { held = true; t.dataset.id ? showInsp(t.dataset.id) : showName(t.dataset.card); }, 420);
  }, { passive: true });
  addEventListener('touchmove', e => { if (Math.hypot(e.touches[0].clientX - x, e.touches[0].clientY - y) > 12) { cancel(); tapAway = false; } }, { passive: true });
  addEventListener('touchend', e => { cancel(); if (tapAway && !e.touches.length) hideInsp(); if (held && e.cancelable) e.preventDefault(); });   // a hold is not a tap
  addEventListener('contextmenu', e => { if (e.target.closest('[data-id],[data-card]')) e.preventDefault(); });
}

// Android's Back button: close the window on top. Returns false when there was nothing to close.
window.hordeBack = () => {
  if (window.HordePopups && HordePopups.close()) return true;
  if (document.body.classList.contains('menu')) { setMenu(false); return true; }
  if (phone.matches && focus) { focus = null; renderBoards(cur); return true; }
  if (phone.matches && document.body.dataset.sheet === 'full') { sheet('half'); return true; }
  return false;
};
})();
