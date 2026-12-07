/* Always-visible play information: your mana, what you can do right now, and for every card in hand
   whether it can be played and exactly why or why not. Uses the main script's globals. */
(function () {
const $ = id => document.getElementById(id);
const esc = t => String(t == null ? '' : t).replace(/[&<>]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;' }[c]));
const BASIC = { Plains: 'W', Island: 'U', Swamp: 'B', Mountain: 'R', Forest: 'G' };
const CNAME = { W: 'white', U: 'blue', B: 'black', R: 'red', G: 'green', C: 'colorless' };

const css = `
#left{grid-template-rows:1fr auto auto !important}
#manabar{padding:6px 12px;border-top:1px solid #e3b96066;background:linear-gradient(180deg,#1b1646,#0f0c2c);font-size:12px;display:flex;flex-direction:column;gap:4px}
#manabar .row{display:flex;gap:14px;align-items:center;flex-wrap:wrap}
#manabar .big{font-family:var(--serif);font-size:14px;color:var(--gold2);letter-spacing:.06em}
#manabar .pip{width:19px;height:19px;line-height:19px;font-size:11px;vertical-align:-5px}
#manabar .pip.spent{opacity:.25;filter:grayscale(1)}
#manabar .now{color:#dcd6ff}.mlink{color:#9cc3ff;cursor:pointer;text-decoration:underline dotted}
#hand .card .pb{position:relative;margin-top:3px;font-size:9.5px;line-height:1.15;padding:2px 4px;border-radius:5px;font-weight:700;text-shadow:none}
#hand .card .pb.y{background:#1f7a46;color:#eafff2}#hand .card .pb.n{background:#5d2430;color:#ffd9d3}#hand .card .pb.w{background:#3a3560;color:#d6d0ff}
#insp:has(.why) img{width:58%;margin:0 auto 6px}
#hand .card .zonetag{position:relative;font-size:9px;color:var(--gold);text-transform:uppercase;letter-spacing:.1em}
.why{margin-top:6px;border-top:1px solid #e3b96044;padding-top:5px;font-size:11.5px;white-space:normal}
.why .r{display:grid;grid-template-columns:16px 1fr;gap:4px;margin:2px 0}.why .ok{color:#7be0a6}.why .bad{color:#ff9a8f}
`;
const st = document.createElement('style'); st.textContent = css; document.head.appendChild(st);

const me = s => s.players.find(p => p.id === s.viewer);
const isLand = c => /Land/.test(c.types || '') && !/Creature/.test(c.types || '');
const instant = c => /Instant/.test(c.types || '') || /\bFlash\b/i.test(c.text || '');
const pip = (c, extra) => `<i class="pip p${c.length > 1 ? 'M' : c || 'C'} ${extra || ''}" title="${c.split('').map(x => CNAME[x]).join(' or ')}">${c.length > 1 ? '★' : c || 'C'}</i>`;
const oracle = {};
function want(name) { if (oracle[name] !== undefined) return; oracle[name] = null; info(name).then(i => { if (i && i.found) { oracle[name] = i; Play.update(); } }); }

/* every permanent of yours that can make mana: lands, plus rocks and creatures with a tap-for-mana ability */
function sources(s) {
  const out = [];
  s.battlefield.filter(x => x.ctrl === s.viewer).forEach(x => {
    want(x.name);
    const text = (oracle[x.name] && oracle[x.name].text) || '';
    let colors = (x.sub || '').split(/,\s*/).map(t => BASIC[t]).filter(Boolean).join('');
    if (!colors && /\{T\}[^:\n]*:\s*Add/.test(text)) colors = /any color|any one color/i.test(text) ? 'WUBRG' : [...new Set([...text.matchAll(/Add[^.\n]*/g)].join(' ').match(/\{[WUBRGC]\}/g) || [])].map(t => t[1]).join('') || 'C';
    if (!colors && isLand(x) && !oracle[x.name]) colors = 'C';
    if (colors) out.push({ x, colors, usable: !x.tapped && !(x.sick && /Creature/.test(x.types)) });
  });
  return out;
}
const floating = s => { const m = (me(s).extra || {}).mana || {}; const a = []; Object.entries(m).forEach(([k, v]) => { for (let i = 0; i < v; i++) a.push(k); }); return a; };

function costParts(cost) {
  let generic = 0; const col = [];
  (String(cost || '').match(/\{[^}]+\}/g) || []).forEach(t => { const v = t.slice(1, -1); if (/^\d+$/.test(v)) generic += +v; else if (v !== 'X') col.push(v.split('/').filter(c => 'WUBRGC'.includes(c))); });
  return { generic, col };
}

// a decision only applies once the table has finished replaying up to the moment it was asked
const liveAsk = () => typeof pendingAsk !== 'undefined' && pendingAsk && !queue.length ? pendingAsk : null;

/* full checklist for one card in your hand or command zone */
function check(s, card, zone) {
  const p = me(s); want(card.name);
  const rows = []; const add = (ok, label, short) => rows.push({ ok, label, short });
  const own = s.active === s.viewer, main = /MAIN/.test(s.step || ''), empty = !s.stack.length;
  const ask = liveAsk() && liveAsk().kind === 'priority' ? liveAsk() : null;
  const engineYes = !!ask && ask.options.some(o => o.label.split(' — ')[0] === card.name);
  if (isLand(card)) {
    add(own && main && empty, own ? (main ? (empty ? 'Timing: your main phase with an empty stack.' : 'Timing: lands can\'t be played while something is on the stack.') : 'Timing: lands can only be played in your main phase.') : 'Timing: it is not your turn.', own ? 'main phase only' : 'not your turn');
    const left = p.extra && p.extra.lands < p.extra.landMax;
    add(!!left, left ? 'Land drop: you have not played a land this turn.' : 'Land drop: you already played your land this turn (one per turn).', 'land already played');
  } else {
    if (instant(card)) add(true, 'Timing: instant speed — any time you have priority.');
    else add(own && main && empty, own && main && empty ? 'Timing: your main phase, empty stack.' : `Timing: ${card.types || 'this'} can only be cast in YOUR main phase while the stack is empty. ${!own ? 'It is ' + nameOf(s.active) + '\'s turn.' : !main ? 'This is not a main phase.' : 'Wait for the stack to clear.'}`, !own ? 'wait for your turn' : !main ? 'main phase only' : 'stack must be empty');
    const tax = zone === 'command' ? taxOf(p, card.name) : 0;
    const { generic, col } = costParts(card.cost);
    const need = generic + col.length + tax;
    const usable = sources(s).filter(z => z.usable).map(z => z.colors).concat(floating(s));
    add(usable.length >= need, `Mana amount: it costs ${need}${tax ? ` (including ${tax} commander tax)` : ''}; you can make ${usable.length} right now.`, `need ${need - usable.length} more mana`);
    const used = usable.map(() => false); const missing = [];
    col.slice().sort((a, b) => a.length - b.length).forEach(opts => { let best = -1, len = 99; usable.forEach((u, i) => { if (!used[i] && opts.some(c => u.includes(c)) && u.length < len) { best = i; len = u.length; } }); if (best < 0) missing.push(opts.join('/')); else used[best] = true; });
    if (col.length) add(!missing.length, missing.length ? `Colors: it needs ${missing.map(m => m.split('/').map(c => CNAME[c]).join(' or ')).join(', ')} mana that your untapped sources can't provide.` : `Colors: you can produce every colored symbol it needs.`, 'missing ' + missing.map(m => m.split('/').map(c => CNAME[c]).join('/')).join(', '));
  }
  let can = rows.every(r => r.ok);
  if (ask) {
    if (engineYes) { can = true; add(true, 'Rules engine: you may play it now.'); }
    else if (can) { can = false; add(false, 'Rules engine: not legal right now — usually it needs a target that doesn\'t exist, or another card\'s effect forbids it.', 'no legal target / blocked'); }
    else can = false;
  } else if (can) { can = false; add(false, 'You don\'t hold priority at this moment. You can play it when the game next asks you.', 'wait for priority'); }
  const first = rows.find(r => !r.ok);
  return { can, rows, short: can ? (isLand(card) ? '✔ PLAY LAND' : '✔ CAN CAST') : '✘ ' + (first ? first.short || 'not now' : 'not now'), wait: !can && first && first.short === 'wait for priority' };
}

// each partner commander has its own tax
function taxOf(p, name) { const x = p.extra || {}; return x.taxes && name in x.taxes ? x.taxes[name] : x.tax || 0; }

function bar(s) {
  const p = me(s); if (!p) return '';
  const src = sources(s), fl = floating(s);
  const usable = src.filter(z => z.usable).length + fl.length;
  const ident = (p.extra || {}).ident || '';
  const cmd = (p.command || [])[0];
  const tax = cmd ? taxOf(p, cmd.name) : 0;
  const own = s.active === s.viewer;
  const handChecks = p.hand.map(c => ({ c, r: check(s, c, 'hand') }));
  const ready = handChecks.filter(z => z.r.can);
  const ask = liveAsk();
  let now;
  if (p.lost) now = 'You are out of the game.';
  else if (ask && ask.kind === 'priority') now = ready.length ? `Your move: ${[...new Set(ready.map(z => (isLand(z.c) ? 'play ' : 'cast ') + z.c.name))].slice(0, 4).join(', ')} — or press <b>Pass priority</b> to continue.` : 'Nothing in hand is playable right now (hover a card to see why). Press <b>Pass priority</b> to continue.';
  else if (ask) now = `Answer the question ${matchMedia('(max-width: 800px)').matches ? 'below' : 'on the right'}: <b>${esc(ask.prompt)}</b>`;
  else now = own ? 'Your turn — the game is working through the steps; it will ask when you have a choice.' : `${esc(nameOf(s.active))} is playing. Watch the stack; you'll be asked if you can respond.`;
  const spent = src.filter(z => !z.usable).map(z => pip(z.colors, 'spent')).join('');
  return `<div class="row"><span class="big">${p.name === 'You' ? 'Your' : esc(p.name) + '\'s'} mana: ${usable}</span>
    <span>${src.filter(z => z.usable).map(z => pip(z.colors)).join('')}${fl.map(c => pip(c)).join('')}${spent || ''}${!src.length && !fl.length ? '<span style="color:var(--dim)">no lands yet — play one to start making mana</span>' : ''}</span>
    <span title="Bright = untapped and ready. Faded = already used until your next untap step.">${src.length} source${src.length === 1 ? '' : 's'}${fl.length ? ` · ${fl.length} floating in pool` : ''}</span>
    <span>Land drop: ${own ? (p.extra && p.extra.lands < p.extra.landMax ? '<b style="color:#7be0a6">available</b>' : '<b style="color:#ff9a8f">used</b>') : '<span style="color:var(--dim)">on your turn</span>'}</span>
    ${cmd ? `<span>Commander in command zone: ${p.command.map(c => { const t = taxOf(p, c.name); return `<b>${esc(c.name.split(',')[0])}</b> ${pips(c.cost)}${t ? ` + <b>${t}</b> tax` : ''}`; }).join(' &nbsp; ')}</span>` : (p.extra && (p.extra.cmdrs || []).length ? '<span>Commander: in play or elsewhere</span>' : '')}
    ${ident ? `<span>Color identity: ${ident.split('').map(c => pip(c)).join('')}</span>` : ''}
    <span class="mlink" data-learn="mana">How does mana work?</span></div>
    <div class="row now"><b>Right now:</b> <span>${now}</span></div>`;
}

const Play = window.Play = {
  check, sources,
  update() {
    const s = typeof cur !== 'undefined' ? cur : null; if (!s) return;
    let el = $('manabar');
    if (!el) { el = document.createElement('div'); el.id = 'manabar'; $('left').insertBefore(el, $('hand')); }
    el.innerHTML = bar(s);
    const p = me(s); if (!p) return;
    document.querySelectorAll('#hand .card').forEach(card => {
      const id = card.dataset.id; const inHand = p.hand.find(c => c.id === id); const c = inHand || (p.command || []).find(x => x.id === id);
      if (!c) return;
      const r = check(s, c, inHand ? 'hand' : 'command');
      let b = card.querySelector('.pb'); if (!b) { b = document.createElement('div'); card.appendChild(b); }
      b.className = 'pb ' + (r.can ? 'y' : r.wait ? 'w' : 'n'); b.textContent = r.short;
    });
  },
  note(o) {
    const s = cur; const p = s && me(s); if (!p) return '';
    const inHand = p.hand.find(c => c.id === o.id); const c = inHand || (p.command || []).find(x => x.id === o.id); if (!c) return '';
    const r = check(s, c, inHand ? 'hand' : 'command');
    return `<div class="why"><b>${r.can ? 'You can play this now' : 'Why you can\'t play this yet'}</b>${r.rows.map(x => `<div class="r ${x.ok ? 'ok' : 'bad'}"><span>${x.ok ? '✔' : '✘'}</span><span>${esc(x.label)}</span></div>`).join('')}</div>`;
  }
};
document.addEventListener('click', e => { const l = e.target.closest && e.target.closest('[data-learn]'); if (l && window.Learn) Learn.open(l.dataset.learn); });
})();
