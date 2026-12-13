/* The game story: every interaction from the first turn to the last, what each one led to,
   and where each deck prevailed or failed. */
(function () {
const $ = id => document.getElementById(id);
const esc = t => String(t == null ? '' : t).replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
const ICON = { turn: '⏱', cast: '✨', ability: '⚡', resolve: '✔', countered: '⛔', land: '⛰', enter: '➕', leave: '✖', draw: '🂠', life: '♥', attack: '⚔', block: '🛡', out: '☠', end: '🏁', miss: '⚠', decision: '👆' };
const GROUPS = { all: ['Everything', null], spells: ['Spells & abilities', ['cast', 'ability', 'resolve', 'countered']], combat: ['Combat & life', ['attack', 'block', 'life', 'out']], board: ['Cards in & out', ['land', 'enter', 'leave', 'draw']], mine: ['My decisions', ['decision']] };
const COLORS = ['#7be0a6', '#ffb199', '#9fc0ff', '#e3b960'];

const css = `
#story{position:fixed;inset:0;background:#05040ffa;z-index:44;display:none;justify-content:center}
#story .win{width:min(980px,99vw);margin:1vh 0;display:flex;flex-direction:column;background:linear-gradient(180deg,#171244,#0c0a26);border:1px solid #e3b96077;border-radius:14px;overflow:hidden;font-size:12.5px}
#story .whead{flex-wrap:wrap}#stbar{display:flex;gap:6px;flex-wrap:wrap;padding:8px 12px;border-bottom:1px solid #e3b96033;align-items:center}
#stbar button,#stbar select{background:#ffffff0a;border:1px solid #ffffff18;color:var(--ink);border-radius:16px;padding:6px 12px;font:inherit;cursor:pointer}#stbar select{background:#0e121b}
#stbar button.on{border-color:var(--gold);background:#e3b96026;color:#ffe9ad;font-weight:700}
#stbody{overflow:auto;padding:10px 12px;flex:1;min-height:0;overscroll-behavior:contain}
.sturn{border:1px solid #ffffff14;border-radius:10px;margin:6px 0;background:#ffffff05}.sturn>summary{cursor:pointer;padding:8px 10px;font-weight:700;color:#ffe9ad}
.sturn>summary small{color:var(--dim);font-weight:400;margin-left:6px}
.se{display:grid;grid-template-columns:76px 20px minmax(0,1fr);gap:4px;padding:3px 10px;border-top:1px solid #ffffff0a;line-height:1.4}
.se .st{color:var(--dim);font-size:10.5px}.se.fx{padding-left:28px;background:#7d68e012}.se.life,.se.out{color:#ffb199}.se.miss{color:#e3b960}.se.decision{color:#bdf5d6}.se.countered,.se.leave{color:#ff9a8f}
.se details summary{cursor:pointer;color:#9fc0ff;font-size:11px}
.sdeck{border:1px solid #ffffff1c;border-radius:12px;padding:10px 12px;margin:8px 0}.sdeck.win1{border-color:#ffd75e;background:#ffd75e0d}
.sdeck h3{margin:0 0 4px;font-family:var(--serif);color:var(--gold2)}.sok{color:#7be0a6}.sbad{color:#ff9a8f}
.sstats{display:grid;grid-template-columns:repeat(auto-fill,minmax(105px,1fr));gap:4px;margin:8px 0}.sstats div{background:#ffffff0a;border-radius:7px;padding:4px 8px}.sstats b{display:block;font-size:15px}
@media (max-width:800px),(max-height:500px){#story .win{width:100vw;margin:0;border-radius:0;border:0}.se{grid-template-columns:54px 18px minmax(0,1fr)}}`;
document.head.appendChild(Object.assign(document.createElement('style'), { textContent: css }));
document.body.insertAdjacentHTML('beforeend', `<div id="story"><div class="win"><div class="whead"><h2>📜 Game story</h2><button class="go alt sm" id="stclose">Close</button></div><div id="stbar"></div><div id="stbody"></div></div></div>`);

let entries = [], report = [], view = 'map', filter = 'all', who = '', which = 'now', timer = 0, open = new Set(), follow = true, hasLast = false;

async function fetchStory() {
  const r = await (await fetch('/story?which=' + which + '&since=' + entries.length)).json();
  if (r.total < entries.length) { entries = []; open = new Set(); return fetchStory(); }     // a new game began
  const grew = r.entries.length > 0 || JSON.stringify(r.report) !== JSON.stringify(report);
  entries = entries.concat(r.entries); report = r.report; hasLast = r.hasLast;
  return grew;
}
function bar() {
  const tab = (v, t) => `<button class="${view === v ? 'on' : ''}" data-view="${v}">${t}</button>`;
  $('stbar').innerHTML = tab('map', '🗺 Every interaction') + tab('decks', '🏆 How each deck did')
    + (view === 'map' ? `<select id="stfilter">${Object.entries(GROUPS).map(([k, g]) => `<option value="${k}" ${k === filter ? 'selected' : ''}>${g[0]}</option>`).join('')}</select>
      <select id="stwho"><option value="">All players</option>${report.map(p => `<option ${p.name === who ? 'selected' : ''}>${esc(p.name)}</option>`).join('')}</select>` : '')
    + (hasLast ? `<select id="stwhich"><option value="now" ${which === 'now' ? 'selected' : ''}>This game</option><option value="last" ${which === 'last' ? 'selected' : ''}>Last game</option></select>` : '')
    + '<button data-copy>⧉ Copy as text</button>';
  if ($('stfilter')) { $('stfilter').onchange = e => { filter = e.target.value; draw(); }; $('stwho').onchange = e => { who = e.target.value; draw(); }; }
  if ($('stwhich')) $('stwhich').onchange = e => { which = e.target.value; entries = []; report = []; open = new Set(); refresh(true); };
}
function row(e) {
  const fx = e.of !== undefined && e.of !== null && e.kind !== 'resolve' && e.kind !== 'countered';
  return `<div class="se ${e.kind} ${fx ? 'fx' : ''}"><span class="st">${esc(e.step)}</span><span>${fx ? '↳' : ICON[e.kind] || '•'}</span><span><b>${esc(e.kind === 'turn' ? '' : e.who)}</b> <span ${e.card ? `data-card="${esc(e.card)}"` : ''}>${esc(e.text)}</span>${e.detail ? `<details><summary>what it says</summary>${esc(e.detail)}</details>` : ''}</span></div>`;
}
function map() {
  const keep = GROUPS[filter][1];
  const turns = [];
  entries.forEach(e => { if (e.kind === 'turn' || !turns.length) turns.push({ head: e, rows: [] }); if (e.kind !== 'turn' && (!keep || keep.includes(e.kind)) && (!who || e.who === who || (e.text || '').includes(who))) turns[turns.length - 1].rows.push(e); });
  const shown = turns.filter(t => t.rows.length);
  if (!shown.length) return '<p style="color:var(--dim)">Nothing to show yet. The story fills in as the game is played.</p>';
  const last = shown[shown.length - 1].head.n;
  return shown.map(t => `<details class="sturn" data-turn="${t.head.n}" ${open.has(t.head.n) || (follow && t.head.n === last) ? 'open' : ''}><summary>${esc(t.head.kind === 'turn' ? t.head.text : 'Before the first turn')}<small>${t.rows.length} events${t.head.life ? ' · ' + Object.entries(t.head.life).map(([n, l]) => esc(n) + ' ♥' + l).join(' · ') : ''}</small></summary>${t.rows.map(row).join('')}</details>`).join('');
}
function chart() {
  const turns = Math.max(1, ...report.flatMap(p => p.life.map(x => x[0]))), max = Math.max(40, ...report.flatMap(p => p.life.map(x => x[1])));
  const lines = report.map((p, i) => `<polyline fill="none" stroke="${COLORS[i % 4]}" stroke-width="2" points="${p.life.map(([t, l]) => `${(t - 1) / Math.max(1, turns - 1) * 600},${100 - Math.max(0, l) / max * 96}`).join(' ')}"/>`).join('');
  return `<h3 style="margin:4px 0">Life, turn by turn</h3><svg viewBox="0 0 600 104" preserveAspectRatio="none" style="width:100%;height:120px;background:#00000040;border-radius:8px">${lines}</svg><div>${report.map((p, i) => `<span style="color:${COLORS[i % 4]};margin-right:12px">● ${esc(p.name)}</span>`).join('')}</div>`;
}
function decks() {
  if (!report.length) return '<p style="color:var(--dim)">Play a few turns first.</p>';
  return chart() + report.map(p => `<div class="sdeck ${p.result === 'Winner' ? 'win1' : ''}"><h3>${p.result === 'Winner' ? '🏆 ' : ''}${esc(p.name)} — ${esc(p.commander || p.deck)}</h3><div style="color:var(--dim)">${esc(p.result)}${p.deck ? ' · deck “' + esc(p.deck) + '”' : ''}</div>
    <div class="sstats">${Object.entries(p.stats).map(([k, v]) => `<div>${k}<b>${v}</b></div>`).join('')}</div>
    <div><b>Where it prevailed</b>${p.prevailed.map(t => `<div class="sok">✔ ${esc(t)}</div>`).join('') || '<div style="color:var(--dim)">Nothing stood out yet.</div>'}</div>
    <div style="margin-top:6px"><b>Where it failed</b>${p.failed.map(t => `<div class="sbad">✘ ${esc(t)}</div>`).join('') || '<div style="color:var(--dim)">No weakness seen yet.</div>'}</div>
    ${p.cast.length ? `<div style="margin-top:6px;color:var(--dim)">Most cast: ${p.cast.map(c => `<span data-card="${esc(c)}">${esc(c)}</span>`).join(', ')}</div>` : ''}</div>`).join('')
    + '<p style="color:var(--dim)">These notes come from counting what happened on the table. One game is a small sample: play a few before changing a deck.</p>';
}
function draw() {
  const b = $('stbody'), at = b.scrollTop, bottom = b.scrollHeight - at - b.clientHeight < 40;
  b.innerHTML = view === 'map' ? map() : decks();
  b.scrollTop = follow && bottom && view === 'map' && which === 'now' ? b.scrollHeight : at;
}
async function refresh(force) {
  if ($('story').style.display === 'none' || !$('story').style.display) return;
  let grew = false;
  try { grew = await fetchStory(); } catch (e) { return; }
  if (grew || force) { if (!document.activeElement || document.activeElement.tagName !== 'SELECT') { bar(); draw(); } }
}
function show(v) {
  view = v || view; $('story').style.display = 'flex';
  bar(); draw(); refresh(true);
  clearInterval(timer); timer = setInterval(() => refresh(), 2500);
}
function asText() {
  return report.map(p => `${p.name} (${p.commander}) - ${p.result}\n` + p.prevailed.map(t => '  + ' + t).concat(p.failed.map(t => '  - ' + t)).join('\n')).join('\n\n')
    + '\n\n' + entries.map(e => e.kind === 'turn' ? `\n== ${e.text} ==` : `${e.step ? '[' + e.step + '] ' : ''}${e.who} ${e.text}`).join('\n');
}
$('story').addEventListener('click', async e => {
  const s = e.target.closest('.sturn>summary');
  if (s) { const d = s.parentElement, n = +d.dataset.turn; follow = false; if (d.open) open.delete(n); else open.add(n); return; }
  const t = e.target.closest('button'); if (!t) return;
  if (t.dataset.view) { view = t.dataset.view; bar(); draw(); $('stbody').scrollTop = 0; }
  if (t.dataset.copy !== undefined) { try { await navigator.clipboard.writeText(asText()); t.textContent = 'Copied'; } catch (x) { $('stbody').innerHTML = `<textarea style="width:100%;height:100%" readonly>${esc(asText())}</textarea>`; } }
});
$('stclose').onclick = () => { $('story').style.display = 'none'; clearInterval(timer); };

const btn = Object.assign(document.createElement('button'), { className: 'go alt sm', id: 'storybtn', textContent: '📜 Game story' });
btn.onclick = () => show();
$('concede').before(btn);
// when the game is over, offer the story right where the last question was
const end = window.endPanel;
window.endPanel = function (e) {
  end.apply(this, arguments);
  $('askbtn').insertAdjacentHTML('afterbegin', '<button class="go" id="seestory">📜 See how the game went</button>');
  $('seestory').onclick = () => show('decks');
};
window.Story = { show };
})();
