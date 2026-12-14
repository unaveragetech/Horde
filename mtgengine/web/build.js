/* Deck builder. Pick a commander (or don't yet), add cards the tutor scores for your list, see what works
   with what, compare cards and whole decks, and undo anything. The tutor explains; the player decides. */
(function () {
const $ = id => document.getElementById(id);
const esc = t => String(t == null ? '' : t).replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
const img = (n, v) => '/img?v=' + (v || 'small') + '&name=' + encodeURIComponent(n.split(' + ')[0]);
const get = async path => (await fetch(path)).json();
const post = async (path, body) => (await fetch(path, { method: 'POST', body: JSON.stringify(body) })).json();
const load = (k, d) => { try { return JSON.parse(localStorage.getItem(k)) || d; } catch (e) { return d; } };
const save = (k, v) => { try { localStorage.setItem(k, JSON.stringify(v)); } catch (e) { } };
const debounce = (f, ms) => { let t; return (...a) => { clearTimeout(t); t = setTimeout(() => f(...a), ms || 250); }; };
const names = o => Object.keys(o);
const parts = spec => (spec || '').split(' + ').filter(Boolean);
const kindOf = type => ['Land', 'Creature', 'Planeswalker', 'Instant', 'Sorcery', 'Artifact', 'Enchantment'].find(k => (type || '').split('//')[0].includes(k)) || 'Other';
const TITLES = { all: 'Best for you', lands: 'Lands', ramp: 'Ramp', draw: 'Card draw', removal: 'Removal', wipes: 'Board wipes', synergy: 'Synergy', other: 'Finishers' };
const TARGETS = { lands: 37, ramp: 10, draw: 10, removal: 8, wipes: 3, synergy: 25, other: 6 };

const css = `
#build{position:fixed;inset:0;background:#05040ffa;z-index:43;display:none;justify-content:center}
#build .win{position:relative;width:min(1280px,99vw);margin:1vh 0;display:grid;grid-template-columns:minmax(0,1fr) 320px;grid-template-rows:auto auto minmax(0,1fr);background:linear-gradient(180deg,#171244,#0c0a26);border:1px solid #e3b96077;border-radius:14px;overflow:hidden;font-size:12.5px}
#build .whead{grid-column:1/-1;flex-wrap:wrap}
#btabs{grid-column:1/-1;display:flex;gap:4px;padding:6px 10px;overflow-x:auto;border-bottom:1px solid #e3b96033}
#btabs button,.bchip{flex:none;background:#ffffff0a;border:1px solid #ffffff18;color:var(--ink);border-radius:16px;padding:6px 12px;cursor:pointer;font:inherit}
#btabs button.on,.bchip.on{border-color:var(--gold);background:#e3b96026;color:#ffe9ad;font-weight:700}
#btabs .only-small{display:none}
#bmain,#bside{overflow:auto;padding:10px 12px;min-height:0;overscroll-behavior:contain}#bside{border-left:1px solid #e3b96033}
#build h3{font-family:var(--serif);color:var(--gold2);margin:10px 0 6px;font-size:14px}#build h3:first-child{margin-top:0}
#build input,#build select,#build textarea{background:#0e121b;border:1px solid #e3b96044;color:var(--ink);border-radius:7px;padding:7px 9px;font:inherit;box-sizing:border-box;max-width:100%}
.bwide{width:100%}
.bsay{background:#1b2b22;border-left:4px solid #7be0a6;border-radius:0 8px 8px 0;padding:8px 12px;margin:6px 0;line-height:1.5}
.bwarn{color:#ff9a8f}.bok{color:#7be0a6}.bdim{color:var(--dim)}
.brow{display:flex;flex-wrap:wrap;gap:6px;align-items:center;margin:6px 0}
.bgrid{display:grid;grid-template-columns:repeat(auto-fill,minmax(250px,1fr));gap:8px;margin-top:8px}
.bc{display:flex;gap:8px;background:#ffffff08;border:1px solid #ffffff14;border-radius:10px;padding:7px;min-width:0}
.bc.in{border-color:#7be0a688;background:#7be0a610}
.bc img{width:74px;height:103px;border-radius:5px;object-fit:cover;background:#221d4a;cursor:pointer;flex:none}
.bc .bt{min-width:0;flex:1;display:flex;flex-direction:column;gap:3px}.bc .bn{font-weight:700;line-height:1.2;cursor:pointer}
.bc .why{color:#cfc9f5;font-size:11.5px;line-height:1.35;flex:1}
.stars{color:#ffd75e;letter-spacing:1px;font-size:12px}
.mini{font:inherit;font-size:11.5px;padding:5px 9px;border-radius:7px;border:1px solid #ffffff22;background:#ffffff0d;color:var(--ink);cursor:pointer}
.mini.add{border-color:#7be0a6;color:#bdf5d6}.mini.on{background:#e3b96033;border-color:var(--gold)}
.cn{cursor:pointer;border-bottom:1px dotted #9fc0ff88;color:#cfe0ff}
.meter{height:7px;background:#ffffff14;border-radius:4px;overflow:hidden}.meter i{display:block;height:100%;background:#7d68e0}.meter i.full{background:#7be0a6}
.bcurve{display:flex;gap:4px;align-items:flex-end;height:54px;margin:6px 0 2px}.bcurve>div{flex:1;display:flex;align-items:flex-end;gap:2px;height:100%}
.bcurve i{flex:1;background:#7d68e0;border-radius:3px 3px 0 0;min-height:2px}.bcurve i.b{background:#e3b960}
.mini{white-space:nowrap}#build .dl [data-cmp]{width:auto}#build .go:disabled{opacity:.45}
.dl{display:flex;align-items:center;gap:6px;padding:2px 0}.dl .cn{flex:1;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;border:0}
.dl button{width:26px;height:24px;padding:0}
#bdetail{position:absolute;inset:0;z-index:3;background:#0c0a26fa;overflow:auto;padding:14px;display:none;overscroll-behavior:contain}
#bdetail .top{display:flex;gap:14px;flex-wrap:wrap}#bdetail .top>img{width:min(240px,62vw);border-radius:12px;align-self:flex-start;background:#221d4a}
#bdetail .top>div{flex:1;min-width:240px}
#bbar{position:absolute;left:50%;transform:translateX(-50%);bottom:12px;z-index:2;display:none;white-space:nowrap}
.cmpg{display:grid;grid-auto-flow:column;grid-auto-columns:minmax(155px,250px);gap:8px;overflow-x:auto;align-items:start}
.cmpg>div{background:#ffffff08;border:1px solid #ffffff14;border-radius:10px;padding:8px;line-height:1.4}.cmpg>div.best{border-color:#ffd75e}
.cmpg img{width:100%;border-radius:8px;cursor:pointer;background:#221d4a}
#build table{border-collapse:collapse;width:100%}#build td,#build th{border-bottom:1px solid #ffffff14;padding:4px 6px;text-align:left}
@media (max-width:900px),(max-height:500px){
  #build .win{width:100vw;margin:0;height:100%;border-radius:0;border:0;grid-template-columns:minmax(0,1fr)}
  #bside{display:none}#btabs .only-small{display:block}.bgrid{grid-template-columns:minmax(0,1fr)}
  #build .whead h2{flex-basis:100%;font-size:14px}
}`;
document.head.appendChild(Object.assign(document.createElement('style'), { textContent: css }));
document.body.insertAdjacentHTML('beforeend', `<div id="build"><div class="win">
  <div class="whead"><h2>🛠 Deck builder</h2><button class="mini" id="bundo">↶ Undo</button><button class="mini" id="bopen">📂 Open deck</button><button class="mini" id="bnew">＋ New deck</button><button class="go alt sm" id="bclose">Close</button></div>
  <div id="btabs"></div><div id="bmain"></div><div id="bside"></div>
  <button class="go" id="bbar"></button><div id="bdetail"></div></div></div>`);

// ---- the list being built ----------------------------------------------------------------
const KEY = 'horde_build';
const blank = () => ({ commander: '', cards: {}, title: '', theme: '' });
let D = Object.assign(blank(), load(KEY, {}));
D.commander = D.commander || '';
let drafts = load('horde_drafts', []);
const history = [];
let P = null, R = null, A = null, view = 'cmd', cat = 'all', filt = { q: '', kind: '', maxcmc: '', sort: 'fit' }, more = 36;
let picked = [], trail = [], seq = 0, rev = 0, chosen = [], skipped = [], tseq = 0;
const freq = () => ({ freq: (R && R.freq) || [], n: (R && R.n) || 0 });
const ask = extra => Object.assign({ commander: D.commander, cards: D.cards }, freq(), extra);
const has = n => !!D.cards[n] || parts(D.commander).includes(n);
const size = d => Object.values(d.cards).reduce((a, b) => a + b, 0) + parts(d.commander).length;

async function change(edit) {
  history.push(JSON.stringify(D)); if (history.length > 60) history.shift();
  edit(); save(KEY, D);
  await refresh();
}
const addCard = n => change(() => { D.cards[n] = (D.cards[n] || 0) + 1; });
const dropCard = n => change(() => { if (--D.cards[n] <= 0) delete D.cards[n]; });
// put the current list away so that opening or starting another never loses it
function stash() {
  if (!size(D)) return;
  const name = D.title || parts(D.commander)[0] || 'Untitled list';
  drafts = [{ name, commander: D.commander, cards: D.cards, title: D.title, when: Date.now() }, ...drafts.filter(d => d.name !== name)].slice(0, 12);
  save('horde_drafts', drafts);
}

async function refresh() {
  const mine = ++rev;
  if (D.commander && (!P || P.commander.name !== D.commander)) {
    const p = await get('/build/profile?commander=' + encodeURIComponent(D.commander));
    if (mine !== rev) return;
    if (p.error) { D.commander = ''; P = null; } else { P = p; R = null; loadRefs(); }
  }
  if (!D.commander) { P = null; R = null; }
  const a = await post('/build/analyze', ask());
  if (mine !== rev) return;                   // a newer edit is already on its way
  A = a; draw();
}
async function loadRefs() {
  const who = D.commander, r = await get('/build/refs?commander=' + encodeURIComponent(who)).catch(() => null);
  if (r && D.commander === who) { R = r; if (view === 'ideas') ideas(); }
}

// ---- pieces ------------------------------------------------------------------------------
const stars = n => `<span class="stars" title="How well it fits your list">${'★'.repeat(n)}${'☆'.repeat(5 - n)}</span>`;
const chip = n => `<span class="cn" data-card="${esc(n)}" data-see="${esc(n)}">${esc(n)}</span>`;
const addBtn = n => has(n) ? `<button class="mini on" data-drop="${esc(n)}">✓ In deck — remove</button>` : `<button class="mini add" data-add="${esc(n)}">＋ Add</button>`;
const cmpBtn = n => `<button class="mini ${picked.includes(n) ? 'on' : ''}" data-cmp="${esc(n)}">⇄ ${picked.includes(n) ? 'Picked' : 'Compare'}</button>`;
const tile = c => `<div class="bc ${has(c.name) ? 'in' : ''}" data-tile="${esc(c.name)}"><img loading="lazy" src="${img(c.name)}" alt="" data-see="${esc(c.name)}"><div class="bt">
  <span class="bn" data-see="${esc(c.name)}">${esc(c.name)}</span><div>${pips(c.cost)} <small class="bdim">${esc(c.type)}</small></div>
  ${c.stars ? stars(c.stars) : ''}<div class="why">${esc((c.why && c.why[0]) || (c.against && c.against[0]) || (c.text || '').slice(0, 110))}</div>
  <div class="brow" style="margin:0">${addBtn(c.name)}${cmpBtn(c.name)}<button class="mini" data-see="${esc(c.name)}">🔗 Works with</button></div></div></div>`;
const curveBars = (a, b) => { const max = Math.max(1, ...a, ...(b || [])); return `<div class="bcurve">${a.map((v, i) => `<div title="mana value ${i === 7 ? '7+' : i}: ${v}${b ? ' against ' + b[i] : ''}"><i style="height:${v / max * 100}%"></i>${b ? `<i class="b" style="height:${b[i] / max * 100}%"></i>` : ''}</div>`).join('')}</div><div class="bdim" style="font-size:10.5px">mana curve 0 → 7+</div>`; };
const jobBars = () => Object.entries(TARGETS).map(([k, t]) => { const n = (A && A.counts[k]) || 0; return `<div data-job="${k}" style="cursor:pointer;margin:5px 0"><div class="dl"><span style="flex:1">${TITLES[k]}</span><span class="${n >= t ? 'bok' : 'bdim'}">${n}/${t}</span></div><div class="meter"><i class="${n >= t ? 'full' : ''}" style="width:${Math.min(100, n / t * 100)}%"></i></div></div>`; }).join('');

// ---- the deck panel: beside the page on a big screen, a tab on a small one --------------
function deckHtml() {
  if (!A) return '<span class="bdim">Your deck will appear here.</span>';
  const groups = {};
  A.cards.forEach(c => (groups[kindOf(c.type)] = groups[kindOf(c.type)] || []).push(c));
  const stacks = c => /Basic/.test(c.type) || c.qty > 1;
  return `<input class="bwide" data-title placeholder="Name this deck" value="${esc(D.title)}">
    <div class="dl" style="margin-top:6px"><b style="flex:1;font-size:15px">${A.total}/100 cards</b></div><div class="meter"><i class="${A.total === 100 ? 'full' : ''}" style="width:${Math.min(100, A.total)}%"></i></div>
    <h3>Commander</h3>${parts(D.commander).map(n => `<div class="dl">👑 ${chip(n)}<button class="mini" data-uncmd="${esc(n)}" title="Remove as commander" aria-label="Remove ${esc(n)} as commander">✕</button></div>`).join('') || '<button class="mini add" data-tab="cmd">＋ Choose a commander</button>'}
    ${curveBars(A.curve)}${A.problems.slice(0, 6).map(p => `<div class="bwarn">✘ ${esc(p)}</div>`).join('')}
    ${['Creature', 'Planeswalker', 'Instant', 'Sorcery', 'Artifact', 'Enchantment', 'Land', 'Other'].filter(k => groups[k]).map(k => `<h3>${k} (${groups[k].reduce((a, c) => a + c.qty, 0)})</h3>${groups[k].map(c => `<div class="dl"><span class="bdim" style="width:20px">${c.qty}</span>${chip(c.name)}${stacks(c) ? `<button class="mini" data-add="${esc(c.name)}">＋</button>` : ''}<button class="mini" data-drop="${esc(c.name)}" title="Remove one">−</button></div>`).join('')}`).join('') || '<p class="bdim">No cards yet. Open “Add cards”.</p>'}
    <h3>Do things with this list</h3><div class="brow"><button class="go sm" data-do="save">💾 Save to play</button><button class="mini" data-do="finish">✨ Finish it for me</button><button class="mini" data-do="basics">⛰ Fill basic lands</button><button class="mini" data-do="hand">✋ Test a hand</button></div>
    <div class="brow"><button class="mini" data-do="paste">📋 Paste a list</button><button class="mini" data-do="copy">⧉ Copy as text</button><button class="mini" data-do="clear">🗑 Clear all cards</button></div>
    <div class="brow"><button class="mini" data-do="price">💲 Check prices</button><button class="mini" data-do="archidekt">⬆ Send to Archidekt</button></div><div data-msg></div>`;
}

// ---- tabs --------------------------------------------------------------------------------
const TABS = [['cmd', '👑 Commander'], ['theme', '🎯 Theme build'], ['add', '➕ Add cards'], ['deck', '🃏 My deck'], ['stats', '📊 Analysis'], ['compare', '⇄ Compare'], ['dungeon', '⚔ Dungeon'], ['ideas', '💡 Community']];
function draw() {
  $('btabs').innerHTML = TABS.map(([k, t]) => `<button class="${view === k ? 'on' : ''} ${k === 'deck' ? 'only-small' : ''}" data-tab="${k}">${t}${k === 'deck' && A ? ` (${A.total})` : ''}</button>`).join('');
  $('bside').innerHTML = deckHtml();
  $('bundo').disabled = !history.length;
  $('bbar').style.display = picked.length && view !== 'compare' ? 'block' : 'none';
  $('bbar').textContent = `⇄ Compare ${picked.length} card${picked.length > 1 ? 's' : ''}`;
  if (view === 'deck') $('bmain').innerHTML = deckHtml();
  else if (view === 'stats') stats();
  else if (view === 'add') marks();
  else if (view === 'cmd') commander();
  else if (view === 'compare') compare();
  else if (view === 'ideas') ideas();
  else if (view === 'theme') themeView();
  else if (view === 'dungeon') dungeonView();
}
// after an edit, only the buttons on the cards change: the list stays where the player left it
function marks() {
  if (!$('bsug')) return addView();
  document.querySelectorAll('#bmain [data-tile]').forEach(t => {
    const n = t.dataset.tile, b = t.querySelector('[data-add],[data-drop]');
    t.classList.toggle('in', has(n)); if (b) b.outerHTML = addBtn(n);
    const c = t.querySelector('[data-cmp]'); if (c) c.outerHTML = cmpBtn(n);
  });
  jobChips();
}
function show(v) { view = v; if (v === 'add') $('bmain').innerHTML = ''; draw(); $('bmain').scrollTop = 0; }

function commander() {
  const m = $('bmain');
  if (P) {
    const c = P.commander, off = (A && A.problems.filter(p => p.includes('color identity'))) || [];
    m.innerHTML = `<div class="brow">${c.parts.map(x => `<div style="text-align:center"><img data-see="${esc(x.name)}" src="${img(x.name, 'normal')}" style="width:150px;border-radius:10px;cursor:pointer;display:block;margin-bottom:4px" alt="${esc(x.name)}"><button class="mini" data-uncmd="${esc(x.name)}">✕ Remove commander</button></div>`).join('')}</div>
      ${off.length ? `<div class="bsay bwarn">${off.length} card${off.length > 1 ? 's are' : ' is'} outside this commander's colors. <button class="mini" data-do="offcolor">Remove ${off.length > 1 ? 'them' : 'it'}</button></div>` : ''}
      <div class="bsay">${P.themes.length ? 'From the card text I see these themes. I score every suggestion against them:' + P.themes.map(t => `<div><b>${esc(t.name)}</b> — ${esc(t.why)}</div>`).join('') : 'I cannot detect a theme from the text, so I will judge cards by the job they do and by what works with your other cards.'}</div>
      <button class="go" data-tab="add">Add cards →</button>
      ${P.canPartner ? '<h3>Add a partner</h3><input class="bwide" id="bpq" placeholder="Search partners, or leave empty to see them"><div id="bpl" class="bgrid"></div>' : ''}
      <h3>Choose a different commander</h3><p class="bdim">Your cards stay; I will point out any that no longer fit.</p><input class="bwide" id="bcq" placeholder="Name, creature type or idea (token, Dragon, draw a card)"><div id="bcl" class="bgrid"></div>`;
  } else {
    m.innerHTML = `<h3>Choose your commander</h3><div class="bsay">Your commander is always available, and every card must fit its <b>color identity</b>. Not sure yet? Add cards first and choose later.</div><input class="bwide" id="bcq" placeholder="Name, creature type or idea (token, Dragon, draw a card)"><div id="bcl" class="bgrid"></div>`;
  }
  const row = (c, attr, label) => `<div class="bc" data-card="${esc(c.name)}"><img loading="lazy" src="${img(c.name)}" alt="" data-see="${esc(c.name)}"><div class="bt"><span class="bn">${esc(c.name)}</span><div>${pips(c.cost)}</div><div class="why">${esc((c.text || '').slice(0, 150))}</div><div><button class="mini add" ${attr}="${esc(c.name)}">${label}</button></div></div></div>`;
  const find = async q => { if (!q.trim()) return; const r = await get('/build/commanders?q=' + encodeURIComponent(q)); const el = $('bcl'); if (el) el.innerHTML = r.cards.map(c => row(c, 'data-cmd', 'Build with this')).join('') || 'No commander matches.'; };
  $('bcq').oninput = debounce(e => find(e.target.value));
  if ($('bpq')) {
    const list = async q => { const r = await get('/build/partners?commander=' + encodeURIComponent(parts(D.commander)[0]) + '&q=' + encodeURIComponent(q)); const el = $('bpl'); if (el) el.innerHTML = r.cards.slice(0, 8).map(c => row(c, 'data-pair', 'Add as partner')).join('') || 'No match.'; };
    $('bpq').oninput = debounce(e => list(e.target.value)); list('');
  }
}

const LESSON = {
  all: 'The strongest additions right now: cards that fit your commander, work with what you already have, and fill a job you are short on.',
  lands: 'About 37 lands in 99 cards usually gives you one every turn early on.', ramp: 'Cheap ramp (mana value 2 or less) gets your commander out early.',
  draw: 'You will run out of cards in a long game. Repeatable draw beats one-off draw.', removal: 'Answers for the one thing that will beat you. Instants are best.',
  wipes: 'Your reset button. Prefer ones your own deck survives.', synergy: 'Cards that are better together: enablers produce something, payoffs reward it.', other: 'How you actually win, and protection for your key pieces.',
};
function jobChips() {
  const el = $('bjobs'); if (!el) return;
  el.innerHTML = names(TITLES).map(k => `<button class="bchip ${cat === k ? 'on' : ''}" data-job="${k}">${TITLES[k]}${k !== 'all' && A ? ` ${A.counts[k]}/${TARGETS[k]}` : ''}</button>`).join('');
}
function addView() {
  const opt = (v, t, now) => `<option value="${v}" ${String(now) === String(v) ? 'selected' : ''}>${t}</option>`;
  $('bmain').innerHTML = `<div id="bjobs" class="brow"></div><div class="bdim">${LESSON[cat]}</div>
    <div class="brow"><input id="bq" style="flex:1;min-width:160px" placeholder="Search name or rules text, e.g. “elf draw”" value="${esc(filt.q)}">
    <select id="bkind">${['', 'Creature', 'Instant', 'Sorcery', 'Artifact', 'Enchantment', 'Planeswalker', 'Land'].map(k => opt(k, k || 'Any type', filt.kind)).join('')}</select>
    <select id="bmv">${['', 1, 2, 3, 4, 5].map(k => opt(k, k === '' ? 'Any cost' : 'Cost ≤ ' + k, filt.maxcmc)).join('')}</select>
    <select id="bsort">${[['fit', 'Best fit'], ['popular', 'Most played'], ['cheap', 'Cheapest'], ['name', 'A–Z']].map(([v, t]) => opt(v, t, filt.sort)).join('')}</select></div>
    <div id="bsug" class="bgrid"></div><div id="bmore" style="margin:10px 0 40px"></div>`;
  jobChips();
  const again = () => { more = 36; suggest(); };
  $('bq').oninput = debounce(e => { filt.q = e.target.value; again(); }, 350);
  $('bkind').onchange = e => { filt.kind = e.target.value; again(); };
  $('bmv').onchange = e => { filt.maxcmc = e.target.value; again(); };
  $('bsort').onchange = e => { filt.sort = e.target.value; again(); };
  suggest();
}
async function suggest() {
  const mine = ++seq, el = $('bsug'); if (!el) return;
  if (!el.childElementCount) el.innerHTML = 'Finding cards… (the first search reads every card, so give it a few seconds)';
  const r = await post('/build/suggest', ask({ category: cat, q: filt.q, kind: filt.kind, maxcmc: filt.maxcmc === '' ? null : +filt.maxcmc, sort: filt.sort, limit: more }));
  if (mine !== seq || !$('bsug')) return;
  $('bsug').innerHTML = (r.cards || []).map(tile).join('') || 'Nothing found. Try fewer words or filters.';
  $('bmore').innerHTML = r.total > more ? `<button class="mini" data-do="more">Show more (${r.total - more} left)</button>` : '';
}

function stats() {
  const m = $('bmain'); if (!A) return;
  const weak = A.cards.filter(c => c.score !== undefined && !/Land/.test(c.type)).sort((a, b) => a.score - b.score).slice(0, 8);
  const colors = names(A.pips || {});
  m.innerHTML = `<h3>What your deck can do</h3><p class="bdim">Tap a job to see cards for it.</p>${jobBars()}
    ${A.notes.length ? '<div class="bsay">' + A.notes.map(n => `<div>• ${esc(n)}</div>`).join('') + '</div>' : '<div class="bsay">The numbers look healthy. Playtest it: the table will show you what is missing.</div>'}
    <h3>Odds with these cards</h3>${(A.odds || []).map(([t, p]) => `<div class="dl"><span style="flex:1">${esc(t)}</span><b class="${p >= 70 ? 'bok' : p < 45 ? 'bwarn' : ''}">${p}%</b></div>`).join('') || '<span class="bdim">Shown once the list has 40 cards.</span>'}
    ${colors.length && D.commander ? '<h3>Colors</h3><table><tr><th>Color</th><th>Symbols in costs</th><th>Lands that make it</th></tr>' + colors.map(k => `<tr><td>${pips('{' + k + '}')}</td><td>${A.pips[k]}</td><td>${A.sources[k]}</td></tr>`).join('') + '</table>' : ''}
    ${curveBars(A.curve)}
    <h3>Combinations already in your deck</h3>${A.combos.map(x => `<div class="bsay"><b>${esc(x.theme)}</b>${x.main ? ' (your commander’s theme)' : ''} — ${esc(x.why)}<br><b>Enablers (${x.enablers.length}):</b> ${x.enablers.slice(0, 14).map(chip).join(', ') || 'none yet'}<br><b>Payoffs (${x.payoffs.length}):</b> ${x.payoffs.slice(0, 14).map(chip).join(', ') || 'none yet'}</div>`).join('') || '<span class="bdim">Add cards to see how they work together.</span>'}
    ${weak.length > 4 ? '<h3>If you need to cut</h3><p class="bdim">The weakest links I can find. Read them before you agree.</p>' + weak.map(c => `<div class="dl">${chip(c.name)}${cmpBtn(c.name)}<button class="mini" data-drop="${esc(c.name)}">Remove</button></div>`).join('') : ''}`;
}

async function compare() {
  const m = $('bmain');
  const list = await get('/build/decks');
  if (view !== 'compare') return;
  const choices = [...drafts.map((d, i) => ['draft:' + i, 'My list: ' + d.name]), ...list.decks.map(d => [d.id, (d.mine ? 'Saved: ' : '') + (d.commander || d.id) + ' — ' + d.id])];
  m.innerHTML = `<h3>Compare cards</h3><div id="bcc">${picked.length ? 'Reading…' : '<p class="bdim">Press “⇄ Compare” on up to four cards, anywhere in the builder.</p>'}</div>
    <h3>Compare decks</h3><p class="bdim">This list against up to three others.</p><div class="brow"><select id="bother" style="flex:1;min-width:180px"><option value="">＋ Add a deck to compare…</option>${choices.filter(([v]) => !chosen.includes(v)).map(([v, t]) => `<option value="${esc(v)}">${esc(t)}</option>`).join('')}</select></div>
    <div class="brow">${chosen.map(v => `<button class="mini on" data-unpick="${esc(v)}">${esc((choices.find(c => c[0] === v) || [v, v])[1])} ✕</button>`).join('')}</div><div id="bdc"></div>`;
  $('bother').onchange = e => { if (e.target.value) { chosen = [...chosen, e.target.value].slice(-3); compare(); } };
  if (picked.length) {
    const r = await post('/build/compare', ask({ names: picked }));
    const el = $('bcc'); if (!el) return;
    const best = Math.max(...r.cards.map(c => c.score));
    el.innerHTML = `${r.notes.length ? '<div class="bsay">' + r.notes.map(esc).join(' ') + '</div>' : ''}<div class="cmpg">${r.cards.map(c => `<div class="${c.score === best && r.cards.length > 1 ? 'best' : ''}"><img src="${img(c.name, 'normal')}" data-see="${esc(c.name)}" alt="${esc(c.name)}"><b>${esc(c.name)}</b><div>${pips(c.cost)}</div>${stars(c.stars)}
      <div class="bdim">${esc(c.type)}</div><div><b>Jobs:</b> ${c.roles.map(k => TITLES[k] || k).join(', ') || '—'}</div><div><b>Themes:</b> ${c.themes.map(esc).join(', ') || '—'}</div><div><b>Community decks:</b> ${c.uses || '—'}</div>
      ${c.why.map(w => `<div class="bok">✔ ${esc(w)}</div>`).join('')}${c.against.map(w => `<div class="bwarn">✘ ${esc(w)}</div>`).join('')}<div class="brow">${addBtn(c.name)}<button class="mini" data-cmp="${esc(c.name)}">✕ Drop from comparison</button></div></div>`).join('')}</div>`;
  }
  decks();
}
async function decks() {
  const el = $('bdc'); if (!el || !chosen.length) return;
  el.innerHTML = 'Comparing…';
  const want = chosen.join('|');
  const list = [{ name: 'This list', commander: D.commander, cards: D.cards }, ...chosen.map(v => v.startsWith('draft:') ? drafts[+v.slice(6)] : { id: v }).filter(Boolean)];
  const r = await post('/build/compare-many', { decks: list });
  if (!$('bdc') || chosen.join('|') !== want) return;
  const ds = r.decks;
  const line = (t, f, best) => { const vals = ds.map(f); const top = best ? Math[best](...vals.filter(v => typeof v === 'number')) : null; return `<tr><td>${t}</td>${vals.map(v => `<td ${best && v === top && ds.length > 1 ? 'class="bok"' : ''}>${v}</td>`).join('')}</tr>`; };
  el.innerHTML = `<div style="overflow-x:auto"><table><tr><th></th>${ds.map(d => `<th>${esc(d.name)}</th>`).join('')}</tr>
    ${line('Commander', d => esc(d.commander || '—'))}${line('Cards', d => d.total)}${names(TARGETS).map(k => line(TITLES[k], d => d.counts[k], 'max')).join('')}
    ${line('Average cost', d => d.avg, 'min')}${['Creature', 'Instant', 'Sorcery', 'Artifact', 'Enchantment'].map(k => line(k, d => d.types[k] || 0)).join('')}
    ${line('Themes', d => d.themes.map(esc).join(', ') || '—')}${(ds.find(d => d.odds.length) || { odds: [] }).odds.map(([t], i) => line(esc(t), d => d.odds[i] ? d.odds[i][1] + '%' : '—')).join('')}
    <tr><td>Price</td>${ds.map((d, i) => `<td data-price="${i}">—</td>`).join('')}</tr></table></div>
    <div class="brow"><button class="mini" data-do="pricecompare">💲 Check prices</button></div>
    ${ds.map(d => `<div style="margin-top:6px">${esc(d.name)}<div style="max-width:420px">${curveBars(d.curve)}</div></div>`).join('')}
    <h3>In every deck (${r.shared.length})</h3><div>${r.shared.slice(0, 60).map(chip).join(', ') || '—'}</div>
    ${ds.map(d => { const mine = names(d.names).filter(n => ds.every(o => o === d || !o.names[n])); return `<h3>Only in ${esc(d.name)} (${mine.length})</h3><div>${mine.slice(0, 40).map(n => chip(n) + (has(n) ? '' : ` <button class="mini add" data-add="${esc(n)}">＋</button>`)).join(', ') || '—'}</div>`; }).join('')}`;
  compared = ds;
}

// ---- prices come from Scryfall, only when asked for ---------------------------------------
let compared = [];
const money = v => '$' + v.toFixed(2);
async function prices(list) {
  const today = new Date().toISOString().slice(0, 10), cache = load('horde_prices', {});
  const need = [...new Set(list)].filter(n => !cache[n] || cache[n][1] !== today);
  for (let i = 0; i < need.length; i += 75) {
    const batch = need.slice(i, i + 75);
    const r = await (await fetch('https://api.scryfall.com/cards/collection', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ identifiers: batch.map(n => ({ name: n.split(' // ')[0] })) }) })).json();
    (r.data || []).forEach(c => { const p = parseFloat(c.prices && (c.prices.usd || c.prices.usd_foil)); const n = batch.find(x => x.split(' // ')[0] === c.name.split(' // ')[0]); if (n && !isNaN(p)) cache[n] = [p, today]; });
    if (i + 75 < need.length) await new Promise(done => setTimeout(done, 150));
  }
  save('horde_prices', cache);
  return n => (cache[n] ? cache[n][0] : null);
}
const total = (deck, price) => Object.entries(deck).reduce((s, [n, q]) => s + (price(n) || 0) * q, 0);

function ideas() {
  const m = $('bmain');
  if (!D.commander) { m.innerHTML = '<div class="bsay">Choose a commander first, then I can show how other players build it.</div>'; return; }
  if (!R) { m.innerHTML = 'Looking up public Archidekt decks for this commander (10–20 seconds the first time)…'; return; }
  if (!R.n) { m.innerHTML = `<div class="bsay">No complete community list found. ${esc(R.error)}</div>`; return; }
  m.innerHTML = `<h3>Community decks (${R.n})</h3><div class="bsay">Real lists other players published. Popular does not always mean best, but a card in most of them is worth understanding.</div>
    ${R.decks.map(d => `<div>• ${/^https:\/\/archidekt\.com\//.test(d.url) ? `<a href="${esc(d.url)}" target="_blank" rel="noopener" style="color:#9fc0ff">${esc(d.name)}</a>` : esc(d.name)}</div>`).join('')}
    <h3>Most shared cards</h3>${R.freq.slice(0, 40).map(([n, k]) => `<div class="dl"><span class="bdim" style="width:40px">${k}/${R.n}</span>${chip(n)}${cmpBtn(n)}${has(n) ? `<button class="mini on" data-drop="${esc(n)}">✓</button>` : `<button class="mini add" data-add="${esc(n)}">＋</button>`}</div>`).join('')}`;
}

// ---- build to a theme, one card at a time -------------------------------------------------
async function themeView() {
  const m = $('bmain'), mine = ++tseq;
  if (!$('btheme')) {
    m.innerHTML = `<h3>Build around a theme</h3><div class="bsay">Say what you want the deck to be about. I offer three cards at a time and you pick: the deck grows card by card, and you learn what each slot is for.</div>
      <div class="brow"><input id="btheme" style="flex:1" placeholder="elves, dragons, lifegain, tokens, graveyard, pirates…" value="${esc(D.theme || '')}"><button class="go sm" id="bgo">Use this theme</button></div><div id="bstep"></div>`;
    $('bgo').onclick = () => { D.theme = $('btheme').value.trim(); save(KEY, D); skipped = []; themeView(); };
    $('btheme').onkeydown = e => { if (e.key === 'Enter') $('bgo').click(); };
  }
  const el = $('bstep');
  if (!D.theme) { el.innerHTML = ''; return; }
  if (!D.commander) {
    el.innerHTML = 'Looking for commanders…';
    const r = await post('/build/theme', { theme: D.theme });
    if (mine !== tseq || !$('bstep')) return;
    $('bstep').innerHTML = `<h3>Step 1: who leads it?</h3><div class="bgrid">${r.cards.map(c => `<div class="bc"><img loading="lazy" src="${img(c.name)}" alt="" data-see="${esc(c.name)}"><div class="bt"><span class="bn">${esc(c.name)}</span><div>${pips(c.cost)}</div><div class="why">${esc(c.text.slice(0, 170))}</div><div><button class="mini add" data-cmd="${esc(c.name)}">Lead with this</button></div></div></div>`).join('') || 'No commander matches those words. Try a creature type or a mechanic.'}</div>`;
    return;
  }
  if (!el.childElementCount) el.innerHTML = 'Thinking about the next card…';
  const r = await post('/build/next', ask({ theme: D.theme, skip: skipped }));
  if (mine !== tseq || !$('bstep')) return;
  const bar = `<div class="meter"><i style="width:${Math.min(100, r.total || 0)}%"></i></div><div class="bdim">${r.total || 0} of 100 cards</div>`;
  if (r.error) $('bstep').textContent = r.error;
  else if (r.done) $('bstep').innerHTML = `${bar}<div class="bsay"><b>Your ${esc(D.theme)} deck is complete.</b> Check the analysis, then save it and play.<div class="brow"><button class="go sm" data-do="save">💾 Save to play</button><button class="mini" data-tab="stats">📊 Analysis</button></div><div data-msg></div></div>`;
  else if (r.basics) $('bstep').innerHTML = `${bar}<div class="bsay">${esc(r.why)}<div class="brow"><button class="go sm" data-do="basics">⛰ Add the basic lands</button></div></div>`;
  else $('bstep').innerHTML = `${bar}<h3>Next: ${TITLES[r.slot]}${r.target ? ` (${r.have} of ${r.target})` : ''}</h3><div class="bsay">${esc(r.why)}</div><div class="bgrid">${r.options.map(tile).join('') || 'Nothing left to offer here.'}</div>
    <div class="brow"><button class="mini" data-do="others">↻ Show me three others</button></div>`;
}

// ---- the dungeon: the deck fights, and changes, until it stops improving -------------------
let dlast = null, dtimer = 0;
async function dungeonView() {
  clearTimeout(dtimer);
  const s = await (await fetch('/dungeon/status')).json();
  if (view !== 'dungeon') return;
  const m = $('bmain'), cfg = load('horde_dungeon', window.HordeNative ? { rounds: 1, games: 4 } : { rounds: 10, games: 12 });
  const pick = (id, list, v) => `<select id="${id}">${list.map(([n, t]) => `<option value="${n}" ${n === v ? 'selected' : ''}>${t}</option>`).join('')}</select>`;
  if (!$('dbox')) {
    m.innerHTML = `<div id="dbox"><h3>Deck Dungeon</h3><div class="bsay">Your deck plays real games against other decks, over and over. Each round a few weak cards are swapped out, and a change is kept only if the new list places better at the same tables, then does so again at new ones. Rivals that beat you come back more often.</div>
      <div class="brow">Rounds of changes ${pick('drounds', [[0, 'none, just test'], [1, 1], [3, 3], [10, 10], [25, 25], [50, 50], [-1, 'until I stop']], cfg.rounds)} Games per list ${pick('dgames', [[4, 4], [8, 8], [12, 12], [24, 24], [40, 40]], cfg.games)}</div>
      <div class="brow"><button class="go" data-do="dstart" id="dgo">⚔ Send this deck in</button><button class="mini" data-do="dstop" id="dhalt">■ Stop</button></div>
      <p class="bdim">Games are fast simulations: the AI looks less far ahead, and a game ends once you are out. It also reads other decks with your commander. More games give a truer result: twelve per list is a fair start. On a phone this ends the game on your table and is much slower: a game can take several minutes, so start with one round of four.</p><div id="derr"></div><div id="dlive"></div></div>`;
  }
  $('dgo').disabled = !!s.running; $('dhalt').style.display = s.running ? '' : 'none';
  if (s.none) return;
  dlast = s;
  const pct = v => v === null ? '—' : Math.round(v * 100);
  const changed = JSON.stringify(s.best) !== JSON.stringify(s.original);
  const weak = Object.entries(s.cards).filter(([, r]) => r.drawn >= 2 && !r.used).slice(0, 12);
  $('dlive').innerHTML = `<h3>${esc(s.phase)}</h3><div class="meter"><i style="width:${Math.min(100, 100 * s.done / Math.max(1, s.total))}%"></i></div>
    <div class="bdim">${s.done}${s.total ? ` of ${s.total}` : ''} games${s.rate ? ` · about ${s.rate} an hour` : ''}${s.others ? ` · ${s.others} other decks read` : ''} · ${esc(s.commander)}${s.failed ? ` · ${s.failed} game(s) failed: ${esc(s.error)}` : ''}</div>
    ${s.community_error ? `<div class="bwarn">${esc(s.community_error)} Testing without other players’ decks.</div>` : ''}
    ${s.score === null ? '' : `<div class="bsay">Placing score <b>${pct(s.score)}</b> out of 100 (started at ${pct(s.start_score)}). A win counts 100, falling first counts 0; an average seat is about 40.</div>`}
    ${s.findings.length ? `<h3>What goes wrong</h3>${s.findings.map(f => `<div class="bwarn">${esc(f.text)}</div>`).join('')}` : ''}
    ${s.history.length ? `<h3>Rounds</h3><div style="overflow-x:auto"><table><tr><th>Round</th><th>Wins</th><th>Score</th><th>Changes</th></tr>${s.history.map(h => `<tr><td>${h.round || 'Start'}</td><td>${h.wins}/${h.games}${h.against_wins === null || h.against_wins === undefined ? '' : ` vs ${h.against_wins}/${h.games}`}</td><td>${pct(h.score)}${h.against === null ? '' : ` vs ${pct(h.against)}`}</td>
      <td>${h.round ? `${h.kept ? '<b class="bok">Kept</b>' : 'Rejected'}: out ${h.out.map(chip).join(', ')} · in ${h.in.map(chip).join(', ')}` : 'your list'}</td></tr>`).join('')}</table></div>` : ''}
    ${(s.missing || []).length ? `<h3>Others play these and you do not</h3><div>${s.missing.map(([n, k]) => `${chip(n)} <small class="bdim">(${k} of ${s.others})</small>`).join(', ')}</div>` : ''}
    ${weak.length ? `<h3>Drawn but never used</h3><div>${weak.map(([n, r]) => `${chip(n)} <small class="bdim">(${r.drawn} games)</small>`).join(', ')}</div>` : ''}
    ${s.rivals.length ? `<h3>Rivals</h3>${s.rivals.slice(0, 6).map(r => `<div class="dl"><span>${esc(r.name)}</span><span>won ${r.beat} of ${r.games}</span></div>`).join('')}` : ''}
    ${changed ? '<div class="brow"><button class="go" data-do="dadopt">✨ Load the evolved deck</button></div><p class="bdim">Your saved decks are not changed; Undo brings your list back.</p>' : ''}
    ${s.log.length ? `<details><summary>Game log</summary>${s.log.slice().reverse().map(l => `<div class="bdim">${esc(l)}</div>`).join('')}</details>` : ''}`;
  if (s.running) dtimer = setTimeout(dungeonView, 4000);
}

// ---- one card: what it does here, and what works with it ----------------------------------
async function see(name, back) {
  if (!back && trail[trail.length - 1] !== name) trail.push(name);
  const el = $('bdetail');
  el.style.display = 'block';
  if (el.dataset.name !== name) { el.scrollTop = 0; el.innerHTML = '<button class="mini" data-do="back">← Back</button> Reading the card…'; }
  el.dataset.name = name;
  const r = await post('/build/related', ask({ name }));
  if (el.dataset.name !== name || el.style.display === 'none') return;
  if (r.error) { el.innerHTML = `<button class="mini" data-do="back">← Back</button> ${esc(r.error)}`; return; }
  const c = r.card;
  el.innerHTML = `<div class="brow"><button class="mini" data-do="back">← Back</button>${addBtn(c.name)}${cmpBtn(c.name)}</div>
    <div class="top"><img src="${img(c.name, 'normal')}" alt="${esc(c.name)}"><div><h3>${esc(c.name)} ${pips(c.cost)}</h3><div class="bdim">${esc(c.type)}</div><p style="white-space:pre-wrap">${esc(c.text)}</p>${stars(c.stars)}
      ${c.why.map(w => `<div class="bok">✔ ${esc(w)}</div>`).join('')}${c.against.map(w => `<div class="bwarn">✘ ${esc(w)}</div>`).join('')}
      ${c.partners.map(p => `<p><b>Already works with your ${esc(p.theme)}:</b> ${p.cards.map(chip).join(', ')}</p>`).join('')}</div></div>
    <h3>Cards that work with it</h3>${r.groups.map(g => `<h3>${esc(g.title)}</h3><div class="bdim">${esc(g.why)}</div><button class="mini add" data-all="${esc(g.cards.slice(0, 4).map(x => x.name).join('|'))}">＋ Add the top ${Math.min(4, g.cards.length)}</button><div class="bgrid">${g.cards.map(tile).join('')}</div>`).join('') || '<span class="bdim">I cannot find a combination from its text.</span>'}`;
}
function closeDetail() { trail = []; const el = $('bdetail'); el.style.display = 'none'; el.dataset.name = ''; }

// ---- list actions --------------------------------------------------------------------------
function say(html) { document.querySelectorAll('#build [data-msg]').forEach(e => { e.innerHTML = html; }); }
const actions = {
  back() { trail.pop(); const n = trail[trail.length - 1]; if (n) see(n, true); else closeDetail(); },
  more() { more += 36; suggest(); },
  others() { document.querySelectorAll('#bstep [data-tile]').forEach(t => skipped.push(t.dataset.tile)); themeView(); },
  async clear() { await change(() => { D.cards = {}; }); say('<div class="bsay">All cards removed. <b>Undo</b> brings them back.</div>'); },
  async offcolor() {
    const bad = A.problems.filter(p => p.includes('color identity')).map(p => p.split(' is outside ')[0]);
    await change(() => bad.forEach(n => delete D.cards[n]));
  },
  async basics() { const r = await post('/build/basics', ask()); if (names(r.add).length) await change(() => Object.entries(r.add).forEach(([n, q]) => { D.cards[n] = (D.cards[n] || 0) + q; })); else say('<div class="bsay">You already have enough lands.</div>'); },
  async finish() {
    if (!D.commander) return say('<div class="bwarn">Choose a commander first.</div>');
    say('<div class="bsay">Choosing cards…</div>');
    const r = await post('/build/complete', ask());
    const added = names(r.add);
    if (!added.length) return say('<div class="bsay">The list is already full.</div>');
    await change(() => added.forEach(n => { D.cards[n] = (D.cards[n] || 0) + r.add[n]; }));
    say(`<div class="bsay">I added ${Object.values(r.add).reduce((a, b) => a + b, 0)} cards. You learn more by choosing them yourself: tap any to see why it is there, or press <b>Undo</b>.</div>`);
  },
  // saving asks for the name first, and answers where it can be seen
  async save() {
    closeDetail(); const el = $('bdetail'); el.style.display = 'block'; el.scrollTop = 0; trail = ['save'];
    el.innerHTML = `<div class="brow"><button class="mini" data-do="back">← Back</button></div><h3>Save to your deck list</h3>
      <p class="bdim">Give it a name. It appears under <b>🃏 Decks</b> and can be picked for any seat.</p>
      <input class="bwide" id="bsavename" data-title maxlength="60" placeholder="Deck name" value="${esc(D.title || parts(D.commander)[0] || '')}">
      <div id="bsavenote" class="bdim"></div><div class="brow"><button class="go" data-do="dosave">💾 Save deck</button></div><div id="bsaved"></div>`;
    const input = $('bsavename'), slug = t => 'my_' + t.normalize('NFKD').replace(/[^\x00-\x7f]/g, '').toLowerCase().replace(/[^a-z0-9]+/g, '_').replace(/^_+|_+$/g, '').slice(0, 60);
    const mine = ((await get('/build/decks')).decks || []).map(d => d.id);
    const note = () => { if ($('bsavenote')) $('bsavenote').textContent = mine.includes(slug(input.value)) ? 'You already have a deck with this name: saving replaces it.' : ''; };
    input.addEventListener('input', note); note();
    input.onkeydown = ev => { if (ev.key === 'Enter') actions.dosave(); };
  },
  async dosave() {
    D.title = $('bsavename').value.trim(); save(KEY, D);
    if (!D.title) return void ($('bsaved').innerHTML = '<div class="bwarn">Type a name first.</div>');
    if (!D.commander) return void ($('bsaved').innerHTML = '<div class="bwarn">✘ Choose a commander before saving.</div>');
    $('bsaved').textContent = 'Saving…';
    let r; try { r = await post('/build/save', { title: D.title, commander: D.commander, cards: D.cards }); } catch (e) { r = { ok: false, errors: ['Saving failed: ' + e.message] }; }
    if (!$('bsaved')) return;
    $('bsaved').innerHTML = r.ok ? `<div class="bsay"><b>✔ Saved “${esc(D.title)}”.</b> It is in your deck list as <b>${esc(r.id.replace(/_/g, ' '))}</b>.<div class="brow"><button class="go sm" data-do="seedeck" data-id="${esc(r.id)}">🃏 See it in Decks</button></div></div>`
      : `<div class="bwarn"><b>Not saved yet:</b></div>${r.errors.map(x => `<div class="bwarn">✘ ${esc(x)}</div>`).join('')}<div class="brow"><button class="mini" data-do="finishsave">✨ Finish it for me</button></div>`;
    $('bsaved').scrollIntoView({ block: 'nearest' });
  },
  async finishsave() { closeDetail(); await actions.finish(); actions.save(); },
  seedeck() { const id = document.querySelector('[data-do=seedeck]').dataset.id; closeDetail(); $('build').style.display = 'none'; Decks.open(id); },
  hand() {
    const pool = []; Object.entries(D.cards).forEach(([n, q]) => { for (let i = 0; i < q; i++) pool.push(n); });
    if (pool.length < 7) return say('<div class="bwarn">Add at least seven cards first.</div>');
    for (let i = pool.length - 1; i > 0; i--) { const j = Math.floor(Math.random() * (i + 1)); [pool[i], pool[j]] = [pool[j], pool[i]]; }
    closeDetail(); const el = $('bdetail'); el.style.display = 'block'; trail = ['hand'];
    el.innerHTML = `<div class="brow"><button class="mini" data-do="back">← Back</button><button class="go sm" data-do="hand">Draw another seven</button></div><h3>Your opening hand</h3><div class="brow">${pool.slice(0, 7).map(n => `<img src="${img(n, 'normal')}" alt="${esc(n)}" title="${esc(n)}" style="width:min(150px,30vw);border-radius:8px">`).join('')}</div>
      <p class="bdim">Your next three draws: ${pool.slice(7, 10).map(esc).join(', ') || '—'}. A keepable hand usually has two to four lands and something to do early.</p>`;
  },
  paste() {
    closeDetail(); const el = $('bdetail'); el.style.display = 'block'; trail = ['paste'];
    el.innerHTML = `<div class="brow"><button class="mini" data-do="back">← Back</button></div><h3>Paste a list</h3><p class="bdim">One card per line, like “1 Sol Ring”. Put the commander under a “Commander” heading. This replaces the current list (Undo restores it).</p><textarea class="bwide" id="btext" rows="12"></textarea><div class="brow"><button class="go sm" data-do="import">Use this list</button></div>`;
  },
  async import() {
    const r = await post('/build/import', { text: $('btext').value });
    if (!names(r.cards).length && !r.commander) return;
    closeDetail(); stash();
    await change(() => { D = { commander: r.commander, cards: r.cards, title: '' }; });
    if (r.unknown.length) say(`<div class="bwarn">I did not recognise: ${r.unknown.map(esc).join(', ')}</div>`);
  },
  async dstart() {
    const rounds = +$('drounds').value, games = +$('dgames').value;
    save('horde_dungeon', { rounds, games }); $('derr').textContent = 'Checking the deck…';
    const r = await post('/dungeon/start', ask({ rounds, games }));
    if (r.error) return void ($('derr').innerHTML = `<div class="bwarn">${esc(r.error)}</div>`);
    $('derr').textContent = '';
    dungeonView();
  },
  async dstop() { await post('/dungeon/stop', {}); setTimeout(dungeonView, 500); },
  dadopt() { if (dlast) swap({ ...D, commander: dlast.commander, cards: { ...dlast.best }, title: (D.title || 'deck') + ' (dungeon)' }); },
  async price() {
    const all = [...parts(D.commander), ...names(D.cards)];
    if (!all.length) return say('<div class="bwarn">Add some cards first.</div>');
    say('<div class="bsay">Asking Scryfall…</div>');
    let price; try { price = await prices(all); } catch (e) { return say('<div class="bwarn">Scryfall could not be reached. Prices need the internet.</div>'); }
    const deck = { ...D.cards }; parts(D.commander).forEach(n => { deck[n] = 1; });
    const dear = names(deck).filter(n => price(n) !== null).sort((a, b) => price(b) - price(a)).slice(0, 10), unknown = names(deck).filter(n => price(n) === null);
    say(`<div class="bsay"><b>About ${money(total(deck, price))}</b> for the whole list.<br>Most expensive:${dear.map(n => `<div class="dl">${chip(n)}<span>${money(price(n))}</span></div>`).join('')}${unknown.length ? `<div class="bdim">No price for ${unknown.length} card(s).</div>` : ''}<small class="bdim">Scryfall’s daily US prices, a guide only.</small></div>`);
  },
  async pricecompare() {
    let price; try { price = await prices(compared.flatMap(d => names(d.names))); } catch (e) { return; }
    compared.forEach((d, i) => { const el = document.querySelector(`[data-price="${i}"]`); if (el) el.textContent = money(total(d.names, price)); });
  },
  async archidekt() {
    if (!names(D.cards).length) return say('<div class="bwarn">Add some cards first.</div>');
    const text = [...parts(D.commander).map(n => `1x ${n} [Commander{top}]`), ...Object.entries(D.cards).map(([n, q]) => `${q}x ${n}`)].join('\n');
    let copied = true; try { await navigator.clipboard.writeText(text); } catch (e) { copied = false; }
    say(`<div class="bsay">${copied ? '<b>Your list is copied.</b>' : '<b>Copy the list below.</b>'} On Archidekt press <b>Import cards</b> and paste it: you get their stats and prices, and can save it to your own account.<div class="brow"><button class="go sm" data-do="openarchidekt">Open Archidekt</button></div>${copied ? '' : `<textarea class="bwide" rows="8" readonly>${esc(text)}</textarea>`}</div>`);
  },
  openarchidekt() { const url = 'https://archidekt.com/sandbox'; if (window.HordeNative) location.href = url; else window.open(url, '_blank', 'noopener'); },
  async copy() {
    const text = (D.commander ? 'Commander\n' + parts(D.commander).map(n => '1 ' + n).join('\n') + '\n\n' : '') + 'Deck\n' + Object.entries(D.cards).map(([n, q]) => q + ' ' + n).join('\n');
    try { await navigator.clipboard.writeText(text); say('<div class="bsay">Copied.</div>'); }
    catch (e) { say(`<textarea class="bwide" rows="8" readonly>${esc(text)}</textarea>`); }
  },
};
async function openList() {
  const list = await get('/build/decks');
  closeDetail(); const el = $('bdetail'); el.style.display = 'block'; trail = ['open'];
  const row = (label, sub, attr, extra) => `<div class="dl" style="padding:5px 0"><span style="flex:1"><b>${esc(label)}</b> <span class="bdim">${esc(sub)}</span></span><button class="mini add" ${attr}>Open</button>${extra || ''}</div>`;
  el.innerHTML = `<div class="brow"><button class="mini" data-do="back">← Back</button></div><h3>My unfinished lists</h3>${drafts.map((d, i) => row(d.name, size(d) + ' cards', `data-draft="${i}"`, `<button class="mini" data-forget="${i}" style="width:auto">Forget</button>`)).join('') || '<span class="bdim">Lists you set aside show up here.</span>'}
    <h3>Decks on the table</h3><p class="bdim">Opening one makes a copy to work on; saving makes your own deck and never overwrites a built-in one.</p>${list.decks.map(d => row(d.commander || d.id, d.id, `data-load="${esc(d.id)}"`)).join('')}`;
}
function swap(next) { closeDetail(); history.push(JSON.stringify(D)); D = next; save(KEY, D); picked = []; view = next.commander ? 'deck' : 'cmd'; if (view === 'deck' && innerWidth > 900 && innerHeight > 500) view = 'add'; $('bmain').innerHTML = ''; return refresh(); }

// ---- one listener for every button ----------------------------------------------------------
$('build').addEventListener('click', async e => {
  const t = e.target.closest('button,[data-see],[data-job]'); if (!t) return;
  const d = t.dataset;
  if (d.add) return addCard(d.add).then(() => trail.length && $('bdetail').dataset.name && see($('bdetail').dataset.name, true));
  if (d.drop) return (D.cards[d.drop] ? dropCard(d.drop) : Promise.resolve()).then(() => trail.length && $('bdetail').dataset.name && see($('bdetail').dataset.name, true));
  if (d.all) return change(() => d.all.split('|').forEach(n => { if (!has(n)) D.cards[n] = 1; })).then(() => see($('bdetail').dataset.name, true));
  if (d.cmp) {
    picked = picked.includes(d.cmp) ? picked.filter(n => n !== d.cmp) : [...picked, d.cmp].slice(-4);
    document.querySelectorAll('#build [data-cmp]').forEach(b => { if (picked.length || b.dataset.cmp) { const on = picked.includes(b.dataset.cmp); b.classList.toggle('on', on); if (/Picked|Compare$/.test(b.textContent)) b.textContent = on ? '⇄ Picked' : '⇄ Compare'; } });
    return draw();
  }
  if (d.unpick) { chosen = chosen.filter(v => v !== d.unpick); return show('compare'); }
  if (d.see) return see(d.see);
  if (d.job) { cat = d.job; more = 36; return show('add'); }
  if (d.tab) return show(d.tab);
  if (d.cmd || d.pair) { closeDetail(); await change(() => { D.commander = d.pair ? D.commander + ' + ' + d.pair : d.cmd; delete D.cards[d.cmd || d.pair]; }); $('bmain').scrollTop = 0; return; }
  if (d.uncmd) { await change(() => { D.commander = parts(D.commander).filter(n => n !== d.uncmd).join(' + '); }); return; }
  if (d.do) return actions[d.do]();
  if (d.draft) { const x = drafts[+d.draft]; stash(); return swap({ commander: x.commander, cards: { ...x.cards }, title: x.title }); }
  if (d.forget) { drafts.splice(+d.forget, 1); save('horde_drafts', drafts); return openList(); }
  if (d.load) { const r = await get('/build/load?id=' + encodeURIComponent(d.load)); if (r.error) return; stash(); return swap({ commander: r.commander, cards: r.cards, title: '' }); }
});
$('build').addEventListener('input', e => { if (e.target.matches('[data-title]')) { D.title = e.target.value; save(KEY, D); } });
$('bbar').onclick = () => { closeDetail(); show('compare'); };
$('bundo').onclick = async () => { if (!history.length) return; D = JSON.parse(history.pop()); save(KEY, D); closeDetail(); $('bmain').innerHTML = ''; await refresh(); };
$('bnew').onclick = () => { stash(); swap(blank()); };
$('bopen').onclick = openList;
$('bclose').onclick = () => { if ($('bdetail').style.display === 'block') return actions.back(); $('build').style.display = 'none'; };
$('buildbtn').onclick = async () => {
  $('build').style.display = 'flex';
  view = D.commander ? (view === 'cmd' ? 'add' : view) : 'cmd';
  $('bmain').innerHTML = ''; draw();
  get('/build/decks').catch(() => { });      // lets the server start reading cards before the first search
  await refresh();
};
})();
