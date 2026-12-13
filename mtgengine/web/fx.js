/* Table animations. Compares the previous and new game state and shows what changed: casts and the stack,
   resolutions and their targets, attacks, blocks, damage, life, deaths, taps and untaps.
   Everything lives in a click-through overlay; render() calls Fx.before() then Fx.after(prev, s). */
(function () {
const $ = id => document.getElementById(id);
const esc = t => String(t == null ? '' : t).replace(/[&<>]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;' }[c]));
const art = (n, v) => '/img?v=' + v + '&name=' + encodeURIComponent(n);
const css = `
#fx,#fxsvg{position:fixed;inset:0;pointer-events:none;z-index:30}#fxsvg{width:100vw;height:100vh;z-index:29}
#fx>*{position:fixed;pointer-events:none}
.fxnum{font:800 34px var(--serif);text-shadow:0 0 8px #000,0 0 2px #000;white-space:nowrap}
.fxword{font:800 13px var(--serif);letter-spacing:.08em;background:#000d;border:1px solid currentColor;border-radius:7px;padding:2px 8px;white-space:nowrap}
.fxghost{border-radius:9px;background:#2a2462 center/cover;border:2px solid #e3b960;color:#fff;font-size:11px;font-weight:700;padding:4px;box-sizing:border-box;text-shadow:0 0 4px #000;overflow:hidden}
.fxring{border-radius:12px;border:3px solid;box-sizing:border-box}
#fxstack{left:50%;top:150px;transform:translateX(-50%);display:flex;flex-direction:column;align-items:center;gap:4px}
#fxstack .pile{position:relative;height:196px;width:140px}
#fxstack img{position:absolute;width:130px;border-radius:7px;box-shadow:0 6px 22px #000c;transition:all .35s}
#fxstack .cap{font-size:11px;background:#000d;border:1px solid #e3b96088;border-radius:8px;padding:4px 9px;max-width:260px;text-align:center}
#fxsay{left:8px;bottom:8px;display:flex;flex-direction:column;gap:4px;max-width:330px}
#fxsay div{background:#0b0920f2;border-left:4px solid var(--c,#e3b960);border-radius:0 8px 8px 0;padding:5px 9px;font-size:12px;line-height:1.35;box-shadow:0 4px 14px #0009}
.fxtap{position:absolute;left:2px;bottom:2px;font-size:9px;font-weight:800;background:#000d;color:#9fc0ff;border-radius:5px;padding:0 4px;z-index:3}
`;
const st = document.createElement('style'); st.textContent = css; document.head.appendChild(st);
document.body.insertAdjacentHTML('beforeend', `<svg id="fxsvg"><defs>${[['a', '#ff5a4a'], ['b', '#6fb4ff'], ['t', '#ffd36a']].map(([k, c]) => `<marker id="fxh${k}" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="5" markerHeight="5" orient="auto"><path d="M0 0L10 5L0 10z" fill="${c}"/></marker>`).join('')}</defs><g id="fxlines"></g></svg><div id="fx"><div id="fxsay"></div></div>`);

const header = document.querySelector('header');
const lab = document.createElement('label'); lab.title = 'Show combat arrows, spells, damage and taps on the table';
lab.innerHTML = '<input type="checkbox" id="fxon" checked> animations'; const artLab = $('art').closest('label'); if (artLab) artLab.after(lab); else header.appendChild(lab);
const on = () => $('fxon').checked;
$('fxon').onchange = () => { if (!on()) clear(); else if (typeof cur !== 'undefined' && cur) { lines(cur); stackPile(cur); } };

let before = new Map(), last = null;
const tappedOn = new Map(); // permanent id -> turn on which it became tapped
const cardEl = id => document.querySelector(`#boards [data-id="${id}"]`);
const rectOf = id => { const e = cardEl(id); return e ? e.getBoundingClientRect() : null; };
function boardOf(s, pid) {
  const order = s.order.slice(), mi = order.indexOf(s.viewer); if (mi > 0) order.splice(0, 0, ...order.splice(mi, order.length));
  return document.querySelectorAll('#boards .board')[order.filter(id => s.players.some(p => p.id === id)).indexOf(pid)];
}
const headRect = (s, pid) => { const b = boardOf(s, pid); return b ? (b.querySelector('h3') || b).getBoundingClientRect() : null; };
const mid = r => [r.left + r.width / 2, r.top + r.height / 2];
const pname = (s, id) => { const p = s.players.find(x => x.id === id); return p ? p.name : '?'; };

function el(cls, html, x, y) { const d = document.createElement('div'); d.className = cls; d.innerHTML = html || ''; d.style.left = x + 'px'; d.style.top = y + 'px'; $('fx').appendChild(d); return d; }
function run(d, frames, ms, delay) { const a = d.animate(frames, { duration: ms, delay: delay || 0, easing: 'ease-out', fill: 'both' }); a.onfinish = () => d.remove(); }
function floatText(r, text, color, cls, delay) {
  if (!r) return; const [x, y] = mid(r);
  const d = el(cls || 'fxnum', esc(text), x, y); d.style.color = color;
  run(d, [{ transform: 'translate(-50%,-20%) scale(.5)', opacity: 0 }, { transform: 'translate(-50%,-80%) scale(1.2)', opacity: 1, offset: .2 }, { transform: 'translate(-50%,-110%) scale(1)', opacity: 1, offset: .75 }, { transform: 'translate(-50%,-170%)', opacity: 0 }], 1700, delay);
}
function ring(r, color, delay) {
  if (!r) return; const d = el('fxring', '', r.left, r.top); Object.assign(d.style, { width: r.width + 'px', height: r.height + 'px', borderColor: color, boxShadow: `0 0 22px ${color}` });
  run(d, [{ transform: 'scale(1)', opacity: 1 }, { transform: 'scale(1.45)', opacity: 0 }], 900, delay);
}
function shake(e) { if (e) e.animate([0, -7, 7, -5, 5, 0].map(x => ({ translate: x + 'px 0' })), { duration: 380 }); }
function ghost(r, c, frames, ms) {
  const d = el('fxghost', esc(c.name), r.left, r.top); d.style.width = r.width + 'px'; d.style.height = r.height + 'px';
  if (!c.token) d.style.backgroundImage = `url('${art(c.name, 'art_crop')}')`;
  run(d, frames, ms);
}
/* captions: the plain-language "why", so the picture and the rule are learned together */
const said = new Map();
function say(text, color) {
  if (said.has(text) && Date.now() - said.get(text) < 5000) return; said.set(text, Date.now());
  const box = $('fxsay'), d = document.createElement('div'); d.innerHTML = text; d.style.setProperty('--c', color || '#e3b960'); box.appendChild(d);
  while (box.children.length > 4) box.firstChild.remove();
  setTimeout(() => d.remove(), 7000);
}

/* persistent arrows for the current combat and the top spell's targets */
function lines(s) {
  const g = $('fxlines'); g.innerHTML = ''; if (!on() || !s || overlayOpen()) return;
  const line = (a, b, color, k, dash) => {
    if (!a || !b) return; const [x1, y1] = mid(a), [x2, y2] = mid(b), cx = (x1 + x2) / 2, cy = Math.min(y1, y2) - 40;
    g.insertAdjacentHTML('beforeend', `<path d="M${x1} ${y1} Q${cx} ${cy} ${x2} ${y2}" fill="none" stroke="${color}" stroke-width="4" opacity=".85" ${dash ? 'stroke-dasharray="9 7"' : ''} marker-end="url(#fxh${k})"/>`);
  };
  (s.combat || []).forEach(grp => grp.attackers.forEach(a => {
    const from = rectOf(a), blocked = grp.blockers.length > 0;
    if (!blocked) line(from, rectOf(grp.defender) || headRect(s, grp.defender), '#ff5a4a', 'a');
    else grp.blockers.forEach(b => line(rectOf(b), from, '#6fb4ff', 'b'));
  }));
  const top = s.stack[0], pile = document.querySelector('#fxstack .pile');
  if (top && pile) (top.targets || []).forEach(t => targetRects(s, t).forEach(r => line(pile.getBoundingClientRect(), r, '#ffd36a', 't', true)));
}
function targetRects(s, name) {
  const p = s.players.find(x => x.name === name); if (p) return [headRect(s, p.id)].filter(Boolean);
  return s.battlefield.filter(x => x.name === name).slice(0, 2).map(x => rectOf(x.id)).filter(Boolean);
}
const overlayOpen = () => ['story', 'build', 'decks', 'lesson', 'hey', 'offer', 'learn', 'setup', 'zone'].some(id => { const e = $(id); return e && getComputedStyle(e).display !== 'none'; });

/* the stack drawn as an actual pile of cards: newest on top, resolves first */
function stackPile(s) {
  let box = $('fxstack');
  if (!on() || !s.stack.length || overlayOpen()) { if (box) box.remove(); return; }
  if (!box) box = el('', '', 0, 150), box.id = 'fxstack', box.style.left = '';
  const m = document.querySelector('#boards').getBoundingClientRect(); box.style.left = m.left + m.width / 2 + 'px'; box.style.top = m.top + 10 + 'px';
  const items = s.stack.slice(0, 4).reverse(), top = s.stack[0], n = items.length;
  box.innerHTML = `<div class="pile">${items.map((o, i) => `<img src="${art(o.name, 'normal')}" alt="${esc(o.name)}" style="left:${(i - n + 1) * 14 + 5}px;top:${(i - n + 1) * 5 + 12}px;transform:rotate(${(i - n + 1) * 4}deg);filter:brightness(${i === n - 1 ? 1 : .55})">`).join('')}</div><div class="cap"><b>${esc(top.name)}</b> (${esc(pname(s, top.ctrl))}) resolves next${s.stack.length > 1 ? ` · ${s.stack.length - 1} waiting under it` : ''}</div>`;
}
function clear() { $('fxlines').innerHTML = ''; const b = $('fxstack'); if (b) b.remove(); $('fxsay').innerHTML = ''; }

function changes(p, s) {
  let hold = 0;
  const old = new Map(p.battlefield.map(x => [x.id, x])), now = new Map(s.battlefield.map(x => [x.id, x]));
  const attacking = new Set((s.combat || []).flatMap(g => g.attackers)), wasAttacking = new Set((p.combat || []).flatMap(g => g.attackers));
  const wasBlocking = new Set((p.combat || []).flatMap(g => g.blockers));

  // spells and abilities: cast, then resolve
  const oldStack = new Set(p.stack.map(x => x.id)), newStack = new Set(s.stack.map(x => x.id));
  s.stack.filter(o => !oldStack.has(o.id)).forEach(o => {
    const from = headRect(s, o.ctrl); if (!from) return;
    const board = $('boards').getBoundingClientRect(), d = el('fxghost', esc(o.name), from.left, from.top);
    Object.assign(d.style, { width: '110px', height: '154px', backgroundImage: `url('${art(o.name, 'normal')}')` });
    run(d, [{ transform: 'scale(.3)', opacity: 0 }, { opacity: 1, offset: .2 }, { transform: `translate(${board.left + board.width / 2 - 55 - from.left}px,${board.top + 20 - from.top}px) scale(1.1)`, opacity: 1 }], 650);
    say(`<b>${esc(pname(s, o.ctrl))}</b> ${o.kind === 'ability' ? 'uses an ability of' : 'casts'} <b>${esc(o.name)}</b>. It waits on the stack, so players can respond.`, '#9b86ff');
    hold = Math.max(hold, 500);
  });
  p.stack.filter(o => !newStack.has(o.id)).forEach(o => {
    const b = $('boards').getBoundingClientRect(), x = b.left + b.width / 2 - 70, y = b.top + 20;
    const d = el('fxghost', '', x, y); Object.assign(d.style, { width: '140px', height: '196px', backgroundImage: `url('${art(o.name, 'normal')}')` });
    run(d, [{ transform: 'scale(1)', opacity: 1 }, { transform: 'scale(1.3)', opacity: 1, filter: 'brightness(1.8)', offset: .35 }, { transform: 'scale(1.6)', opacity: 0 }], 1100);
    (o.targets || []).forEach(t => targetRects(s, t).forEach(r => ring(r, '#ffd36a', 350)));
    say(`<b>${esc(o.name)}</b> leaves the stack.${s.stack.length ? ' Next: <b>' + esc(s.stack[0].name) + '</b>.' : ''}`, '#ffd36a');
    hold = Math.max(hold, 800);
  });

  // attacks and blocks
  attacking.forEach(id => {
    if (wasAttacking.has(id)) return; const x = now.get(id), r = rectOf(id); if (!x) return;
    floatText(r, '⚔ ATTACKS', '#ff7a68', 'fxword'); ring(r, '#ff5a4a');
    say(`<b>${esc(x.name)}</b> attacks. ${x.tapped ? 'Attacking taps it.' : 'It has vigilance, so it stays untapped and can still block.'}`, '#ff5a4a'); hold = Math.max(hold, 500);
  });
  (s.combat || []).forEach(g => g.blockers.forEach(id => {
    if (wasBlocking.has(id)) return; floatText(rectOf(id), '🛡 BLOCKS', '#8fc6ff', 'fxword'); ring(rectOf(id), '#6fb4ff');
    const x = now.get(id), a = now.get(g.attackers[0]);
    if (x && a) say(`<b>${esc(x.name)}</b> blocks <b>${esc(a.name)}</b>. They damage each other; the player behind takes none (unless trample).`, '#6fb4ff'); hold = Math.max(hold, 500);
  }));

  // combat strikes: the attacker lunges at what it hits
  if (/COMBAT_DAMAGE/.test(s.step) && p.step !== s.step) {
    (p.combat || []).forEach(g => g.attackers.forEach(id => {
      const c = old.get(id), from = rectOf(id) || before.get(id);
      const to = g.blockers.length ? (rectOf(g.blockers[0]) || before.get(g.blockers[0])) : headRect(s, g.defender);
      if (!c || !from || !to) return;
      ghost(from, c, [{ transform: 'none', opacity: 1 }, { transform: `translate(${to.left - from.left}px,${to.top - from.top}px) scale(1.15)`, opacity: 1, offset: .5 }, { transform: 'none', opacity: 0 }], 800);
      floatText(to, '💥', '#fff', 'fxnum', 380); hold = Math.max(hold, 900);
    }));
  }

  // permanents: arrive, die, get hurt, tap, untap, grow
  let untapStep = 0, byEffect = 0, lands = [];
  old.forEach((x, id) => {
    if (now.has(id)) return; const r = before.get(id); if (!r) return;
    const inZone = z => s.players.some(q => (q[z] || []).some(c => c.id === id));
    const exiled = s.exile.some(c => c.id === id);
    const [word, color, end] = exiled ? ['EXILED', '#c49bff', 'scale(0) rotate(180deg)'] : inZone('hand') ? ['RETURNED TO HAND', '#8fc6ff', 'translateY(-120px) scale(.6)'] : inZone('command') ? ['TO COMMAND ZONE', '#ffd36a', 'translateY(-120px) scale(.6)'] : ['☠ LEAVES', '#ff7a68', 'translateY(50px) rotate(25deg) scale(.5)'];
    ghost(r, x, [{ transform: 'none', opacity: 1, filter: 'none' }, { filter: 'brightness(2)', offset: .25 }, { transform: end, opacity: 0, filter: 'grayscale(1)' }], 1100);
    floatText(r, word, color, 'fxword');
    say(`<b>${esc(x.name)}</b> left the battlefield: ${exiled ? 'exiled' : inZone('hand') ? 'back to hand' : inZone('command') ? 'moved to the command zone' : x.token ? 'a token that leaves is gone for good' : 'to the graveyard'}.`, color);
    hold = Math.max(hold, 700);
  });
  now.forEach((x, id) => {
    const o = old.get(id), r = rectOf(id), e = cardEl(id), land = /Land/.test(x.types) && !/Creature/.test(x.types);
    if (!r) return;
    if (!o) {
      ring(r, '#7be0a6'); if (x.tapped) { floatText(r, 'ENTERS TAPPED', '#9fc0ff', 'fxword'); say(`<b>${esc(x.name)}</b> enters tapped: it cannot be used until it untaps.`, '#9fc0ff'); }
      return;
    }
    if ((x.damage || 0) > (o.damage || 0)) { floatText(r, '-' + (x.damage - (o.damage || 0)), '#ff5a4a', 'fxnum', 300); shake(e); say(`<b>${esc(x.name)}</b> takes damage. It dies if damage reaches its toughness; survivors heal at end of turn.`, '#ff5a4a'); }
    if (o.pt && x.pt && o.pt !== x.pt) { floatText(r, o.pt + ' → ' + x.pt, '#7be0a6', 'fxword'); ring(r, '#7be0a6'); }
    if (x.tapped && !o.tapped) {
      tappedOn.set(id, s.turn);
      e.animate([{ transform: 'rotate(0deg)' }, { transform: getComputedStyle(e).transform }], { duration: 450, easing: 'ease-out' });
      floatText(r, '⤵ TAP', '#9fc0ff', 'fxword');
      if (attacking.has(id)) { /* explained with the attack */ }
      else if (land) lands.push(x);
      else say(`<b>${esc(x.name)}</b> is tapped: used for an ability, or an effect tapped it. While tapped it cannot block or tap again.`, '#9fc0ff');
    } else if (!x.tapped && o.tapped) {
      const now2 = getComputedStyle(e).transform;
      e.animate([{ transform: 'rotate(12deg)' }, { transform: now2 === 'none' ? 'rotate(0deg)' : now2 }], { duration: 550, easing: 'ease-out' });
      floatText(r, '⤴ UNTAP', '#7be0a6', 'fxword');
      // tapped on an earlier turn and its controller's turn now: that is the untap step, even if we saw a later state
      if (x.ctrl === s.active && (p.turn !== s.turn || (tappedOn.get(id) || 0) < s.turn)) untapStep++; else byEffect++;
    }
  });
  if (lands.length) say(`<b>${esc(pname(s, lands[0].ctrl))}</b> taps ${lands.length === 1 ? esc(lands[0].name) : lands.length + ' lands'} for mana (or an ability). A tapped land cannot be used again until it untaps.`, '#9fc0ff');
  if (untapStep) say(`<b>Untap step:</b> ${esc(pname(s, s.active))} untaps their permanents, so lands can give mana again.`, '#7be0a6');
  else if (byEffect) say('An effect untaps a permanent, so it can be used again.', '#7be0a6');

  // players: life and cards
  s.players.forEach(q => {
    const o = p.players.find(z => z.id === q.id); if (!o) return;
    const d = q.life - o.life, r = headRect(s, q.id), b = boardOf(s, q.id);
    if (d) {
      floatText(r, (d > 0 ? '+' : '') + d, d > 0 ? '#7be0a6' : '#ff5a4a', 'fxnum', 400);
      if (b) b.animate([{ boxShadow: `inset 0 0 60px 8px ${d > 0 ? '#38c172' : '#e0352b'}` }, { boxShadow: 'inset 0 0 0 0 transparent' }], { duration: 1200, delay: 300 });
      if (d < 0) shake(b);
      say(`<b>${esc(q.name)}</b> ${d > 0 ? 'gains' : 'loses'} ${Math.abs(d)} life: ${o.life} → ${q.life}.`, d > 0 ? '#7be0a6' : '#ff5a4a'); hold = Math.max(hold, 700);
    }
    if (q.handN > o.handN && q.library < o.library) floatText(r, `🂠 draws ${o.library - q.library}`, '#cbbfff', 'fxword');
  });
  return hold;
}

function badges(s) {
  s.battlefield.forEach(x => { const e = x.tapped && cardEl(x.id); if (e) e.insertAdjacentHTML('beforeend', '<span class="fxtap" title="Tapped: already used. Untaps in its controller\'s next untap step.">TAPPED</span>'); });
}

window.Fx = {
  before() { before = new Map(); document.querySelectorAll('#boards [data-id]').forEach(e => before.set(e.dataset.id, e.getBoundingClientRect())); },
  after(p, s, skipping) {
    last = s; badges(s);
    if (!on()) return 0;
    stackPile(s); lines(s);
    // captions sit at the foot of the battlefield, clear of the hand
    const m = $('boards').getBoundingClientRect(); Object.assign($('fxsay').style, { left: m.left + 8 + 'px', bottom: Math.max(8, innerHeight - m.bottom + 8) + 'px' });
    // the first real state "gains" 40 life and draws a hand; that is setup, not an event
    if (!p || skipping || document.hidden || overlayOpen() || p.players.every(q => !q.life)) return 0;
    return changes(p, s);
  }
};
const redraw = () => { if (last) lines(last); };
document.addEventListener('scroll', redraw, true); window.addEventListener('resize', redraw);
// dialogs open and close without a new game state, so keep the overlay in step with them
setInterval(() => { if (!last) return; if (overlayOpen()) { $('fxlines').innerHTML = ''; const b = $('fxstack'); if (b) b.remove(); } else if (on()) { if (last.stack.length && !$('fxstack')) stackPile(last); redraw(); } }, 600);
})();
