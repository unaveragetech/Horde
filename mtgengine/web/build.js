/* Guided deck builder: the tutor walks through composition one job at a time, explains why each card helps
   or hurts and what it interacts with, shows community decks for the same commander, and saves a playable list. */
(function () {
const $ = id => document.getElementById(id);
const esc = t => String(t == null ? '' : t).replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
const img = (n, v) => '/img?v=' + v + '&name=' + encodeURIComponent(n);
const post = async (path, body) => (await fetch(path, { method: 'POST', body: JSON.stringify(body) })).json();
const css = `
#build{position:fixed;inset:0;background:#05040ffa;z-index:43;display:none;justify-content:center}
#build .win{width:min(1280px,99vw);margin:1vh 0;display:grid;grid-template-columns:200px minmax(0,1fr) 300px;grid-template-rows:auto minmax(0,1fr);background:linear-gradient(180deg,#171244,#0c0a26);border:1px solid #e3b96077;border-radius:14px;overflow:hidden}
#build .whead{grid-column:1/-1}#bsteps,#bmain,#bdeck{overflow:auto;padding:10px 12px;min-height:0;font-size:12.5px}#bsteps{border-right:1px solid #e3b96033}#bdeck{border-left:1px solid #e3b96033}
.bs{display:flex;justify-content:space-between;width:100%;text-align:left;background:transparent;border:1px solid transparent;color:var(--ink);border-radius:8px;padding:6px 8px;cursor:pointer;font:inherit}.bs.on{border-color:var(--gold);background:#e3b96018}.bs .n{color:var(--dim)}.bs .full{color:#7be0a6}
.tutor-say{background:#1b2b22;border-left:4px solid #7be0a6;border-radius:0 8px 8px 0;padding:8px 12px;margin:6px 0;line-height:1.5}
.bgrid{display:grid;grid-template-columns:repeat(auto-fill,minmax(230px,1fr));gap:8px;margin-top:8px}
.bc{display:flex;gap:8px;background:#ffffff08;border:1px solid #ffffff14;border-radius:9px;padding:6px}.bc img{width:66px;height:92px;border-radius:5px;object-fit:cover;background:#221d4a}.bc b{display:block;line-height:1.2}.bc small{color:var(--dim)}
.bc details{grid-column:1/-1;margin-top:3px}.bc summary{cursor:pointer;color:#9fc0ff;font-size:11.5px}.bc .ok{color:#7be0a6}.bc .no{color:#ff9a8f}
#build input{background:#0e121b;border:1px solid #e3b96044;color:var(--ink);border-radius:7px;padding:6px 9px;font:inherit;width:100%;box-sizing:border-box}
#bdeck .row{display:flex;justify-content:space-between;gap:6px;padding:1px 0}#bdeck .x{cursor:pointer;color:#ff9a8f;border:0;background:none}
#bdeck .curve{display:flex;gap:4px;align-items:flex-end;height:46px;margin:6px 0 2px}#bdeck .curve div{flex:1;background:#7d68e0;border-radius:3px 3px 0 0;min-height:2px}
.cn{cursor:help;border-bottom:1px dotted #9fc0ff66}
#bmain h3{font-family:var(--serif);color:var(--gold2);margin:2px 0 6px}#bmain a{color:#9fc0ff}
`;
const st = document.createElement('style'); st.textContent = css; document.head.appendChild(st);
document.body.insertAdjacentHTML('beforeend', `<div id="build"><div class="win"><div class="whead"><h2>🛠 Deck builder — your tutor walks you through it</h2><button class="go alt sm" id="bclose">Close</button></div><div id="bsteps"></div><div id="bmain"></div><div id="bdeck"></div></div></div>`);

const KEY = 'horde_build';
let D = { commander: null, cards: {}, title: '' }, P = null, R = null, A = null, step = 'start', seq = 0;
try { D = Object.assign(D, JSON.parse(localStorage.getItem(KEY) || '{}')); } catch (e) { }
const keep = () => { try { localStorage.setItem(KEY, JSON.stringify(D)); } catch (e) { } };
const freq = () => ({ freq: (R && R.freq) || [], n: (R && R.n) || 0 });

async function setCommander(name, keepCards) {
  const p = await (await fetch('/build/profile?commander=' + encodeURIComponent(name))).json();
  if (p.error) return;
  if (D.commander !== p.commander.name) { D = { commander: p.commander.name, cards: keepCards ? D.cards : {}, title: keepCards ? D.title : '' }; R = null; }
  P = p; keep(); await refresh(); show('plan');
}
let rev = 0;
async function refresh() {
  const mine = ++rev;
  const a = D.commander ? await post('/build/analyze', { commander: D.commander, cards: D.cards, ...freq() }) : null;
  if (mine !== rev) return; // a newer edit is already on its way
  A = a; drawSteps(); drawDeck();
  const h = $('bhave'); if (h && A && A.counts[step] !== undefined) h.textContent = A.counts[step];
}
function add(name, q) { D.cards[name] = (D.cards[name] || 0) + (q || 1); keep(); }

function drawSteps() {
  const b = (key, title, right) => `<button class="bs ${step === key ? 'on' : ''}" data-s="${key}" ${!D.commander && key !== 'start' ? 'disabled' : ''}><span>${title}</span>${right || ''}</button>`;
  $('bsteps').innerHTML = b('start', '1 · Commander') + b('plan', '2 · Understand the plan') + b('refs', '3 · Community decks')
    + (P ? P.categories.map((c, i) => b(c.key, `${i + 4} · ${c.title}`, `<span class="n ${A && A.counts[c.key] >= c.target ? 'full' : ''}">${A ? A.counts[c.key] : 0}/${c.target}</span>`)).join('') : '')
    + b('review', 'Review & save');
}
function drawDeck() {
  if (!A) { $('bdeck').innerHTML = '<span style="color:var(--dim)">Your deck will appear here.</span>'; return; }
  const max = Math.max(1, ...A.curve);
  $('bdeck').innerHTML = `<b>${D.commander.split(' + ').map(chip).join(' + ')}</b><div>${A.total}/100 cards</div><div class="curve">${A.curve.map((v, i) => `<div style="height:${v / max * 100}%" title="mana value ${i === 7 ? '7+' : i}: ${v}"></div>`).join('')}</div><div style="color:var(--dim);font-size:10.5px">mana curve 0 → 7+</div>
    ${A.problems.map(p => `<div style="color:#ff9a8f">✘ ${esc(p)}</div>`).join('')}
    <div style="margin-top:6px">${A.cards.map(c => `<div class="row"><span data-card="${esc(c.name)}">${c.qty > 1 ? c.qty + '× ' : ''}${esc(c.name)}</span><button class="x" data-rm="${esc(c.name)}" title="Remove one">✕</button></div>`).join('') || '<span style="color:var(--dim)">No cards yet.</span>'}</div>`;
}
const chip = n => `<span data-card="${esc(n)}" class="cn">${esc(n)}</span>`;
const cardBox = c => `<div class="bc" data-card="${esc(c.name)}"><img loading="lazy" src="${img(c.name, 'small')}" alt="" title="${esc(c.text)}"><div style="min-width:0;flex:1"><b>${esc(c.name)}</b>${pips(c.cost)} <small>${esc(c.type)}</small>
  <div><button class="go sm" data-add="${esc(c.name)}">Add</button></div>
  <details><summary>Why / why not</summary><div style="color:#cfc9f5">${esc(c.text)}</div>
  ${c.why.map(w => `<div class="ok">✔ ${esc(w)}</div>`).join('')}${c.against.map(w => `<div class="no">✘ ${esc(w)}</div>`).join('')}
  ${c.partners.map(p => `<div><b>Interacts with your ${esc(p.theme)}:</b> ${p.cards.map(chip).join(', ')}. <small>${esc(p.why)}</small></div>`).join('')}</details></div></div>`;

async function loadSuggest(cat, q) {
  const mine = ++seq, el = $('bsug'); if (!el) return;
  el.innerHTML = 'Finding cards…';
  const r = await post('/build/suggest', { commander: D.commander, category: cat, cards: D.cards, q: q || '', ...freq() });
  if (mine !== seq || !$('bsug')) return;
  $('bsug').innerHTML = r.cards.map(cardBox).join('') || 'Nothing found.';
}
async function loadRefs() {
  if (R) return;
  const who = D.commander, r = await (await fetch('/build/refs?commander=' + encodeURIComponent(who))).json();
  if (D.commander === who) { R = r; await refresh(); }
}

async function show(s) {
  step = s; seq++; drawSteps(); const m = $('bmain'); m.scrollTop = 0;
  if (s === 'start') {
    m.innerHTML = `<h3>Choose your commander</h3><div class="tutor-say">Everything starts here. Your commander is always available, so build the deck to use it, and every card must fit its <b>color identity</b>. Search by name, creature type or what you want to do (try “token”, “Dragon”, “draw a card”).${D.commander ? `<br>You are building <b>${esc(D.commander)}</b>. Choosing another starts a new list.` : ''}</div><input id="bq" placeholder="Search commanders…"><div id="bsug" class="bgrid"></div>`;
    let t; $('bq').oninput = e => { clearTimeout(t); t = setTimeout(async () => { const r = await (await fetch('/build/commanders?q=' + encodeURIComponent(e.target.value))).json(); if (step === 'start') $('bsug').innerHTML = r.cards.map(c => `<div class="bc" data-card="${esc(c.name)}"><img loading="lazy" src="${img(c.name, 'small')}" alt=""><div style="flex:1"><b>${esc(c.name)}</b>${pips(c.cost)}<br><small>${esc(c.text.slice(0, 150))}</small><br><button class="go sm" data-cmd="${esc(c.name)}">Build with this</button></div></div>`).join(''); }, 250); };
    $('bq').focus(); return;
  }
  if (!P) return;
  const c = P.commander;
  if (s === 'plan') {
    m.innerHTML = `<h3>Understand the plan: ${c.parts.map(x => chip(x.name)).join(' + ')}</h3><div class="tutor-say">Read the card first: <i>${esc(c.text)}</i></div>
      ${P.themes.length ? '<div class="tutor-say">From that text I detect these themes:' + P.themes.map(t => `<div><b>${esc(t.name)}</b> — ${esc(t.why)}</div>`).join('') + '</div>' : '<div class="tutor-say">I cannot detect a theme from the text. Decide what you want it to do, and look at community decks for ideas.</div>'}
      <div class="tutor-say"><b>How a 99-card deck is usually composed</b> (rules of thumb, not rules):<br>${P.categories.map(x => `${x.target} ${x.title.toLowerCase()}`).join(' · ')}.<br>One card can do two jobs, so the numbers need not add to exactly 99.<br><br><b>Synergy</b> means cards that are better together: <b>enablers</b> produce something (tokens, deaths, spells) and <b>payoffs</b> reward it.</div>
      ${P.canPartner ? '<div class="tutor-say"><b>This commander can have a partner.</b> Two commanders share the 100 cards (98 others), the color identity is both combined, and each has its own tax and commander damage.<input id="bpq" placeholder="Search partners (leave empty to see them)…" style="margin-top:6px"><div id="bpl" class="bgrid"></div></div>' : ''}
      <button class="go" data-s="refs">Next: see how others build it</button>`;
    if (P.canPartner) {
      const list = async q => { const r = await (await fetch('/build/partners?commander=' + encodeURIComponent(D.commander) + '&q=' + encodeURIComponent(q))).json(); const el = $('bpl'); if (el) el.innerHTML = r.cards.slice(0, 12).map(x => `<div class="bc" data-card="${esc(x.name)}"><div style="flex:1"><b>${esc(x.name)}</b>${pips(x.cost)}<br><button class="go sm" data-pair="${esc(x.name)}">Add as partner</button></div></div>`).join('') || 'No match.'; };
      let t; $('bpq').oninput = e => { clearTimeout(t); t = setTimeout(() => list(e.target.value), 250); }; list('');
    }
    return;
  }
  if (s === 'refs') {
    m.innerHTML = '<h3>Community decks</h3>Looking up public Archidekt decks for this commander (this can take 10–20 seconds the first time)…';
    await loadRefs(); if (step !== 'refs') return;
    if (!R || !R.n) { m.innerHTML = `<h3>Community decks</h3><div class="tutor-say">No complete community list found. ${esc(R && R.error)} You can still build from the card database.</div><button class="go" data-s="lands">Next: lands</button> <button class="go alt" id="bretry">Try again</button>`; $('bretry').onclick = () => { R = null; show('refs'); }; return; }
    m.innerHTML = `<h3>Community decks (${R.n})</h3><div class="tutor-say">Real lists other players published. Popular does not always mean best, and some use expensive cards, but a card in most of them is worth understanding.${Object.keys(R.averages).length ? '<br>On average these run: ' + Object.entries(R.averages).map(([k, v]) => `<b>${v}</b> ${k}`).join(', ') + ' (counted by my text matching).' : ''}</div>
      ${R.decks.map(d => `<div>• ${/^https:\/\/archidekt\.com\//.test(d.url) ? `<a href="${esc(d.url)}" target="_blank" rel="noopener">${esc(d.name)}</a>` : esc(d.name)}${d.views ? ` <small>(${d.views} views)</small>` : ''}</div>`).join('')}
      <h3 style="margin-top:10px">Most shared cards</h3>${R.freq.slice(0, 30).map(([n, k]) => `<div class="row" style="display:flex;gap:8px"><span style="width:46px;color:var(--dim)">${k}/${R.n}</span><span style="flex:1">${chip(n)}</span><button class="go alt sm" data-add="${esc(n)}" ${D.cards[n] ? 'disabled' : ''}>${D.cards[n] ? 'added' : 'Add'}</button></div>`).join('')}
      <button class="go" data-s="lands" style="margin-top:8px">Next: lands</button>`; return;
  }
  if (s === 'review') {
    m.innerHTML = `<h3>Review &amp; save</h3>${A.notes.length ? '<div class="tutor-say">' + A.notes.map(n => `<div>• ${esc(n)}</div>`).join('') + '</div>' : '<div class="tutor-say">The numbers look healthy. Now playtest: the table will show you what is missing.</div>'}
      <h3>Interactions in your deck</h3>${A.combos.map(x => `<div class="tutor-say"><b>${esc(x.theme)}</b>${x.main ? ' (your commander\'s theme)' : ''} — ${esc(x.why)}<br><b>Enablers (${x.enablers.length}):</b> ${x.enablers.map(chip).join(', ') || 'none yet'}<br><b>Payoffs (${x.payoffs.length}):</b> ${x.payoffs.map(chip).join(', ') || 'none yet'}</div>`).join('') || '<span style="color:var(--dim)">Add cards to see how they interact.</span>'}
      <h3>Save</h3><input id="bname" placeholder="Name your deck" value="${esc(D.title)}"><button class="go" id="bsave" style="margin-top:6px">Save deck</button><div id="bmsg"></div>`;
    $('bname').oninput = e => { D.title = e.target.value; keep(); };
    $('bsave').onclick = async () => { const r = await post('/build/save', { title: D.title, commander: D.commander, cards: D.cards }); $('bmsg').innerHTML = r.ok ? `<div class="tutor-say">Saved as <b>${esc(r.id)}</b>. Pick it for your seat under <b>Opponents / New game</b>.</div>` : '<div style="color:#ff9a8f">' + r.errors.map(e => `<div>✘ ${esc(e)}</div>`).join('') + '</div>'; };
    return;
  }
  const cat = P.categories.find(x => x.key === s), have = (A && A.counts[s]) || 0, next = P.categories[P.categories.indexOf(cat) + 1];
  m.innerHTML = `<h3>${esc(cat.title)} — <span id="bhave">${have}</span> of about ${cat.target}</h3><div class="tutor-say">${esc(cat.lesson)}${s === 'lands' ? '<br>Add your special lands first, then let me fill the rest with basics in your colors.<br><button class="go sm" id="bbasics" style="margin-top:6px">Fill with basic lands</button>' : ''}</div>
    <input id="bq" placeholder="Search for a specific card, or leave empty for my suggestions"><div id="bsug" class="bgrid"></div>
    <button class="go" data-s="${next ? next.key : 'review'}" style="margin-top:10px">Next: ${next ? esc(next.title) : 'review'}</button>`;
  let t; $('bq').oninput = e => { clearTimeout(t); t = setTimeout(() => loadSuggest(s, e.target.value), 300); };
  if (s === 'lands') $('bbasics').onclick = async () => { const r = await post('/build/basics', { commander: D.commander, cards: D.cards }); Object.entries(r.add).forEach(([n, q]) => add(n, q)); await refresh(); };
  loadSuggest(s);
}

$('build').addEventListener('click', async e => {
  const t = e.target.closest('[data-s],[data-add],[data-rm],[data-cmd],[data-pair]'); if (!t) return;
  if (t.dataset.pair) return setCommander(D.commander + ' + ' + t.dataset.pair, true);
  if (t.dataset.cmd) return setCommander(t.dataset.cmd);
  if (t.dataset.s) return show(t.dataset.s);
  if (t.dataset.add) { if (D.cards[t.dataset.add]) return; add(t.dataset.add); t.textContent = 'added'; t.disabled = true; }
  if (t.dataset.rm) { const n = t.dataset.rm; if (--D.cards[n] <= 0) delete D.cards[n]; keep(); }
  await refresh();
});
$('bclose').onclick = () => { $('build').style.display = 'none'; };
$('buildbtn').onclick = async () => {
  $('build').style.display = 'flex';
  if (D.commander && !P) return setCommander(D.commander);
  drawSteps(); drawDeck(); show(step);
};
})();
