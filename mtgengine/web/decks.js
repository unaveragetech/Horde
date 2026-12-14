/* Decks tab (every list at the table and in the library, with notes), card research,
   and the Commander tracker (commander damage grid, tax, poison, monarch, initiative). */
(function () {
const $ = id => document.getElementById(id);
const esc = t => String(t == null ? '' : t).replace(/[&<>]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;' }[c]));
const img = (n, v) => '/img?v=' + v + '&name=' + encodeURIComponent(n);
const css = `
#decks{position:fixed;inset:0;background:#05040fee;z-index:42;display:none;align-items:stretch;justify-content:center}
#decks .win{width:min(1200px,98vw);margin:2vh 0;display:grid;grid-template-columns:230px minmax(0,1fr) 290px;grid-template-rows:auto minmax(0,1fr);background:linear-gradient(180deg,#171244,#0c0a26);border:1px solid #e3b96077;border-radius:14px;overflow:hidden}
#decks .whead{grid-column:1/-1}#dlist,#dmain,#dcard{overflow:auto;padding:10px 12px;min-height:0}#dlist{border-right:1px solid #e3b96033}#dcard{border-left:1px solid #e3b96033;font-size:12px}
.dk{display:block;width:100%;text-align:left;background:transparent;border:1px solid transparent;color:var(--ink);border-radius:8px;padding:5px 8px;cursor:pointer;font:inherit;font-size:12px}
.dk small{display:block;color:var(--dim)}.dk.on{border-color:var(--gold);background:#e3b96018}.dh{font-family:var(--serif);font-size:10px;letter-spacing:.16em;color:#e3b960bb;margin:10px 0 4px;text-transform:uppercase}
#dmain h3{font-family:var(--serif);color:var(--gold2);margin:2px 0 6px}#dmain h4{margin:12px 0 5px;font-size:12px;color:#e3b960}
.note{background:#ffffff08;border-left:3px solid var(--gold);padding:5px 10px;margin:4px 0;border-radius:0 8px 8px 0;font-size:12.5px}
.curve{display:flex;gap:5px;align-items:flex-end;height:70px}.curve div{width:30px;background:linear-gradient(180deg,#9b86ff,#4b3a99);border-radius:4px 4px 0 0;position:relative;min-height:2px}
.curve div b{position:absolute;top:-15px;width:100%;text-align:center;font-size:10px}.axis{display:flex;gap:5px;font-size:10px;color:var(--dim)}.axis span{width:30px;text-align:center}
.cgrid{display:grid;grid-template-columns:repeat(auto-fill,minmax(108px,1fr));gap:7px}
.cg{cursor:pointer;position:relative;border-radius:8px;overflow:hidden;aspect-ratio:63/88;background:#221d4a;font-size:10px;padding:4px;transition:transform .15s}.cg:hover{transform:scale(1.05)}
.cg img{position:absolute;inset:0;width:100%;height:100%;object-fit:cover}.cg .q{position:absolute;right:3px;top:3px;z-index:2;background:#000c;border-radius:8px;padding:0 6px;font-weight:700}
.dtool{display:flex;gap:6px;flex-wrap:wrap;margin:8px 0}.dtool input,.dtool select{background:#0e121b;border:1px solid #e3b96044;color:var(--ink);border-radius:7px;padding:5px 8px;font:inherit}.dtool input{flex:1;min-width:160px}
#dcard img{width:100%;border-radius:12px;margin-bottom:6px}
#tracker table{border-collapse:collapse;width:100%;font-size:11px}#tracker td,#tracker th{border:1px solid #ffffff14;padding:2px 4px;text-align:center}#tracker th{color:#e3b960;font-weight:600}
#tracker .hot{background:#7a2330;font-weight:700}#tracker .warm{background:#6b4a16}
`;
const st = document.createElement('style'); st.textContent = css; document.head.appendChild(st);
document.body.insertAdjacentHTML('beforeend', `<div id="decks"><div class="win"><div class="whead"><h2>🃏 Decks &amp; card research</h2><button class="go alt sm" id="dclose">Close</button></div><div id="dlist"></div><div id="dmain"></div><div id="dcard"><span style="color:var(--dim)">Click any card to study it here.</span></div></div></div>`);
const box = document.createElement('div'); box.className = 'box'; box.id = 'tracker';
const aside = document.querySelector('aside'); aside.insertBefore(box, $('stackbox'));

let decks = [], current = null, data = null, filter = '', group = 'kind';
const cache = {};

function seats() {
  if (typeof cur === 'undefined' || !cur) return [];
  return cur.order.map(id => cur.players.find(p => p.id === id)).filter(Boolean).map(p => {
    const c = ((p.extra || {}).cmdrs || [])[0]; const d = decks.find(x => x.commander.split(' + ').includes(c));
    return d ? { player: p.name, deck: d } : null;
  }).filter(Boolean);
}
function drawList() {
  const btn = (d, who) => `<button class="dk ${current === d.id ? 'on' : ''}" data-d="${d.id}">${who ? '<b>' + esc(who) + '</b> · ' : ''}${esc(d.id.replace(/_/g, ' '))}<small>${esc(d.commander)}</small></button>`;
  $('dlist').innerHTML = `<button class="dk ${current === '*' ? 'on' : ''}" data-d="*">🔎 <b>Search every card</b><small>name, type or rules text</small></button><div class="dh">At this table</div>${seats().map(s => btn(s.deck, s.player)).join('') || '<small style="color:var(--dim)">no game yet</small>'}<div class="dh">All decks (${decks.length})</div>${decks.map(d => btn(d)).join('')}`;
}
const tile = (c, qty) => `<div class="cg" data-card="${esc(c.name).replace(/"/g, '&quot;')}">${esc(c.name)}<img loading="lazy" src="${img(c.name, 'small')}" alt="" onerror="this.remove()">${qty > 1 ? `<span class="q">×${qty}</span>` : ''}</div>`;

async function show(id) {
  current = id; drawList();
  if (id === '*') return drawSearch();
  data = cache[id] || (cache[id] = await (await fetch('/deck?id=' + id)).json());
  if (current !== id) return;
  const d = data, max = Math.max(1, ...d.curve);
  $('dmain').innerHTML = `<h3>${esc(d.commander)} ${d.identity.split('').map(c => pips('{' + c + '}')).join('')}</h3>
    <div style="color:var(--dim);font-size:12px">${d.total} cards · ${d.source ? `community list: <a style="color:#9fc0ff" target="_blank" rel="noopener" href="${esc(d.source.url)}">${esc(d.source.name)}</a> on Archidekt` : d.handBuilt ? 'curated list' : d.id.startsWith('my_') ? 'built by you' : 'auto-generated list: real cards in the right colors, loosely themed, not tournament tuned'}</div>
    <h4>How this deck is used</h4><div class="note"><b>Game plan.</b> ${esc(d.plan)}</div><div class="note"><b>Piloting it.</b> ${esc(d.pilot)}</div><div class="note"><b>Playing against it.</b> ${esc(d.beat)}</div>
    <div style="color:var(--dim);font-size:11px">Strategy notes are advice written for this app, about the commander. The numbers below are counted from the actual list.</div>
    <h4>What the list actually contains</h4>${d.observations.map(o => `<div style="font-size:12px">• ${esc(o)}</div>`).join('')}
    <div style="font-size:12px;margin-top:4px">${Object.entries(d.types).map(([k, v]) => `<span class="chp">${k} ${v}</span>`).join(' ')}</div>
    <h4>Mana curve (nonland cards by mana value)</h4><div class="curve">${d.curve.map(v => `<div style="height:${v / max * 55}px"><b>${v || ''}</b></div>`).join('')}</div><div class="axis">${['0', '1', '2', '3', '4', '5', '6', '7+'].map(x => `<span>${x}</span>`).join('')}</div>
    <h4>Deck legality</h4>${d.problems.length ? d.problems.slice(0, 12).map(p => `<div style="color:#ff9a8f;font-size:12px">✘ ${esc(p)}</div>`).join('') : '<div style="color:#7be0a6;font-size:12px">✔ 100 cards, singleton, inside color identity, nothing on the banned list (as of the local card data).</div>'}
    <h4>All cards</h4><div class="dtool"><input id="dfilter" placeholder="Filter by name, type or text…" value="${esc(filter)}"><select id="dgroup"><option value="kind">Group by type</option><option value="role">Group by job</option><option value="cmc">Group by mana value</option></select></div><div id="dcards"></div>`;
  $('dgroup').value = group;
  $('dfilter').oninput = e => { filter = e.target.value; drawCards(); };
  $('dgroup').onchange = e => { group = e.target.value; drawCards(); };
  $('dmain').scrollTop = 0; drawCards(); study(d.cards[0].name);
}
function drawCards() {
  const f = filter.toLowerCase();
  const list = data.cards.filter(c => !f || (c.name + ' ' + c.type + ' ' + c.text).toLowerCase().includes(f));
  let groups = {};
  if (group === 'role') Object.entries(data.roles).forEach(([r, names]) => { groups[r] = list.filter(c => names.includes(c.name)); });
  else list.slice().sort((a, b) => a.cmc - b.cmc || a.name.localeCompare(b.name)).forEach(c => { const k = c.commander ? 'Commander' : group === 'kind' ? c.kind : c.kind === 'Land' ? 'Lands' : 'Mana value ' + c.cmc; (groups[k] = groups[k] || []).push(c); });
  const keys = Object.keys(groups).sort((a, b) => (a === 'Commander' ? -1 : b === 'Commander' ? 1 : 0));
  $('dcards').innerHTML = keys.filter(k => groups[k].length).map(k => `<h4>${esc(k)} (${groups[k].reduce((a, c) => a + c.qty, 0)})</h4><div class="cgrid">${groups[k].map(c => tile(c, c.qty)).join('')}</div>`).join('') || '<span style="color:var(--dim)">Nothing matches.</span>';
}
function drawSearch() {
  data = null;
  $('dmain').innerHTML = `<h3>Search every card</h3><div class="dtool"><input id="sq" placeholder="e.g. flying lifelink angel, or destroy all creatures" autofocus></div><div id="sres" class="cgrid"></div>`;
  let t; $('sq').oninput = e => { clearTimeout(t); t = setTimeout(async () => { const r = await (await fetch('/search?q=' + encodeURIComponent(e.target.value))).json(); const el = $('sres'); if (el) el.innerHTML = r.cards.map(c => tile(c, 1)).join('') || 'No matches.'; }, 250); };
  $('sq').focus();
}
async function study(name) {
  const el = $('dcard');
  el.innerHTML = `<img src="${img(name, 'normal')}" alt="" onerror="this.remove()"><b>${esc(name)}</b><div id="dci">Loading…</div>`;
  const i = await info(name); const out = $('dci'); if (!out) return;
  if (!i.found) { out.textContent = 'No data for this card.'; return; }
  const inDecks = data && data.cards.find(c => c.name === i.name);
  const jobs = data ? Object.entries(data.roles).filter(([, n]) => n.includes(i.name)).map(([r]) => r) : [];
  out.innerHTML = `<div>${pips(i.cost || '')} <span style="color:var(--dim)">${esc(i.type)}</span></div><div style="margin:6px 0">${pips(esc(i.text || '')).replace(/\n/g, '<br>')}</div>${i.pt ? `<div><b>${i.pt}</b></div>` : ''}${jobs.length ? `<div class="note">Job in this deck: ${jobs.join(', ')}</div>` : inDecks && inDecks.commander ? '<div class="note">The commander of this deck.</div>' : ''}${(i.rulings || []).length ? '<div style="margin-top:6px;color:#e3b960">Official rulings</div>' + i.rulings.map(r => `<div style="color:#a9a3d6;margin:3px 0">• ${esc(r)}</div>`).join('') : ''}`;
}

function drawTracker(s) {
  const ps = s.order.map(id => s.players.find(p => p.id === id)).filter(Boolean);
  const cmds = []; ps.forEach(p => ((p.extra || {}).cmdrs || []).forEach(c => cmds.push({ c, owner: p })));
  const cell = v => `<td class="${v >= 15 ? 'hot' : v >= 8 ? 'warm' : ''}">${v || '·'}</td>`;
  const mon = ps.find(p => p.id === s.monarch), ini = ps.find(p => p.id === s.initiative);
  box.innerHTML = `<h2>Commander tracker <span class="hint">21 from one commander = loss</span></h2>
    <table><tr><th>damage from ↓ to →</th>${ps.map(p => `<th>${esc(p.name)}</th>`).join('')}</tr>
    ${cmds.map(x => `<tr><th title="${esc(x.c)}">${esc(x.c.split(',')[0])}</th>${ps.map(p => p === x.owner ? '<td style="opacity:.3">—</td>' : cell(((p.extra || {}).cmdrDmg || {})[x.c] || 0)).join('')}</tr>`).join('')}
    <tr><th>Life</th>${ps.map(p => `<td>${p.lost ? 'out' : lifeOf(s, p)}</td>`).join('')}</tr>
    <tr><th title="Extra generic mana the next cast from the command zone costs">Tax</th>${ps.map(p => { const x = p.extra || {}, t = Object.entries(x.taxes || {}); return `<td title="${esc(t.map(([n, v]) => n + ': ' + v).join(', '))}">${t.length > 1 ? t.map(([n, v]) => esc(n.split(/[ ,]/)[0]) + ' ' + v).join('<br>') : x.tax || 0}</td>`; }).join('')}</tr>
    <tr><th title="10 poison counters = loss">Poison</th>${ps.map(p => `<td>${(/poison (\d+)/i.exec((p.extra || {}).counters || '') || [0, '·'])[1]}</td>`).join('')}</tr></table>
    ${mon ? `<div style="font-size:11.5px;margin-top:4px">👑 <b>${esc(mon.name)}</b> is the monarch: draws an extra card at their end step. Deal combat damage to them to take the crown.</div>` : ''}
    ${ini ? `<div style="font-size:11.5px;margin-top:4px">🗝 <b>${esc(ini.name)}</b> has the initiative: they venture into the Undercity each upkeep. Combat damage takes it.</div>` : ''}
    <div class="mlink" data-learn="formats" style="font-size:11px;margin-top:3px">How is Commander different from other formats?</div>`;
}

window.Decks = {
  async open(id) {
    // read again every time: decks can be saved or changed while the app is open
    decks = (await (await fetch('/config')).json()).decks;
    Object.keys(cache).forEach(k => delete cache[k]);
    $('decks').style.display = 'flex';
    const mine = seats()[0];
    show(id || current || (mine ? mine.deck.id : decks[0].id));
  },
  close() { $('decks').style.display = 'none'; },
  update() { if (typeof cur !== 'undefined' && cur) drawTracker(cur); }
};
$('dclose').onclick = () => Decks.close();
$('decksbtn').onclick = () => Decks.open();
$('dlist').onclick = e => { const b = e.target.closest('[data-d]'); if (b) { filter = ''; show(b.dataset.d); } };
$('dmain').onclick = e => { const c = e.target.closest('[data-card]'); if (c) study(c.dataset.card); };
$('decks').onclick = e => { if (e.target.id === 'decks') Decks.close(); };
document.addEventListener('keydown', e => { if (e.key === 'Escape') Decks.close(); });
})();
