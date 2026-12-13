/* The chores of a turn are the player's job. The tutor only takes one over when the player says so. */
(() => {
const $ = id => document.getElementById(id);
const CHORES = {
  draw: { name: 'Draw my cards', after: 3, pitch: 'I can draw your card for you at the start of each turn — but you may forget to do this in a real game, and that would be… bad.' },
  untap: { name: 'Untap my permanents', after: 3, pitch: 'I can untap your permanents at the start of your turn — but at a real table, forgetting leaves your lands tapped and you with no mana.' },
  mana: { name: 'Tap my lands for mana', after: 5, pitch: 'I can tap your lands to pay for things — but then I choose which ones. In a real game that choice is yours, and tapping the wrong land can strand the next card in your hand.' },
  pass: { name: 'Pass when I have nothing to play', after: 6, pitch: 'I can pass priority for you when you have nothing to play — but at a real table you have to say when you are done, and you will stop noticing the moments when you could have acted.' },
};
const read = (k, d) => { try { return JSON.parse(localStorage.getItem(k)) || d; } catch (e) { return d; } };
const write = (k, v) => { try { localStorage.setItem(k, JSON.stringify(v)); } catch (e) { } };
let on = new Set(read('horde_auto', []));
const done = read('horde_chores', {});          // how often the player has done each one, and whether we have offered
const set = (k, yes) => { yes ? on.add(k) : on.delete(k); write('horde_auto', [...on]); };

const style = document.createElement('style');
style.textContent = `#autopop{position:fixed;inset:0;background:#000b;z-index:52;display:none;align-items:center;justify-content:center}
#autopop .win{width:min(430px,94vw);max-height:90vh;overflow:auto;background:#171244;border:1px solid #e3b960;border-radius:14px;padding:18px 20px}
#autopop h3{margin:0 26px 10px 0;font-size:16px;color:#ffe9ad}#autopop p{margin:6px 0 14px;line-height:1.5}
#autopop button{display:block;width:100%;margin:6px 0;padding:10px}
#autopop label{display:flex;gap:10px;align-items:flex-start;margin:10px 0}#autopop label small{display:block;color:#b9b2e0;line-height:1.35}
#deckpile{flex:0 0 auto;width:74px;min-height:100px;border-radius:9px;border:2px solid #e3b96088;cursor:default;color:#ffe9ad;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:2px;font:700 11px/1.2 system-ui,sans-serif;text-align:center;
  background:repeating-linear-gradient(45deg,#2a1d5c 0 6px,#1b1246 6px 12px);box-shadow:3px 3px 0 #0f0a2c,6px 6px 0 #0a0720;margin-right:8px}
#deckpile b{font-size:19px}
#deckpile.ready{cursor:pointer;border-color:#ffe08a;animation:deckglow 1s infinite}
@keyframes deckglow{50%{box-shadow:0 0 16px 6px #ffd75e}}
.card.tapme{outline:2px solid #7be0a6;outline-offset:1px;cursor:pointer}
body:not(.auto-pass) #auto,body:not(.auto-pass) #auto+.whybtn,body:not(.auto-pass) #auto~.whybox{display:none}`;
document.head.append(style);
document.body.insertAdjacentHTML('beforeend', '<div id="autopop"><div class="win"></div></div>');
const pop = $('autopop'), box = pop.firstChild;
const shut = () => { pop.style.display = 'none'; };

function offer(kind) {
  const c = CHORES[kind];
  box.innerHTML = `<h3>🎓 Tutor</h3><p>“${c.pitch}”</p><button class="go" id="autono">I'll keep doing it myself</button><button class="go alt" id="autoyes">Do it for me</button><p><small>You can change this any time under ⚙ Automation.</small></p>`;
  pop.style.display = 'flex';
  $('autono').onclick = shut;
  $('autoyes').onclick = () => { set(kind, true); apply(); shut(); };
}

function settings() {
  box.innerHTML = `<h3>⚙ Automation</h3><p>Everything here is off until you turn it on. Doing it yourself is how it sticks.</p>` +
    Object.entries(CHORES).map(([k, c]) => `<label><input type="checkbox" data-k="${k}" ${on.has(k) ? 'checked' : ''}><span>${c.name}<small>“${c.pitch}”</small></span></label>`).join('') +
    '<button class="go" id="autodone">Done</button>';
  pop.style.display = 'flex';
  box.querySelectorAll('[data-k]').forEach(i => { i.onchange = () => { set(i.dataset.k, i.checked); apply(); }; });
  $('autodone').onclick = shut;
}

const gear = document.createElement('button');
gear.className = 'go alt sm'; gear.id = 'autobtn'; gear.textContent = '⚙ Automation';
gear.onclick = settings;
$('concede').before(gear);

const asking = () => (typeof pendingAsk !== 'undefined' && pendingAsk && $('askbox').style.display === 'block' ? pendingAsk : null);
const kindOf = a => (a.kind === 'priority' ? (a.options.length ? '' : 'pass') : CHORES[a.kind] ? a.kind : '');
const apply = () => document.body.classList.toggle('auto-pass', on.has('pass'));

// the deck you draw from: always there, and it lights up when it is time
function pile() {
  if (typeof cur === 'undefined' || !cur) return;
  const me = cur.players.find(p => p.id === cur.viewer), hand = $('hand');
  if (!me || !hand || !hand.childElementCount && !me.library) return;
  let el = $('deckpile');
  if (!el) {
    el = document.createElement('div'); el.id = 'deckpile';
    hand.prepend(el);
    el.onclick = () => { const a = asking(); if (a && a.kind === 'draw') send(a, [0]); };
  }
  const a = asking(), ready = !!(a && a.kind === 'draw');
  el.classList.toggle('ready', ready);
  el.innerHTML = `<span>${ready ? 'TAP TO DRAW' : 'Your deck'}</span><b>${me.library}</b><span>cards</span>`;
}
// while paying or untapping, the cards on the table are the buttons too
function mark() {
  const a = asking();
  document.querySelectorAll('.card.tapme').forEach(el => el.classList.remove('tapme'));
  if (a && a.kind === 'mana') a.options.forEach(o => document.querySelectorAll(`#boards [data-id="${o.id}"]`).forEach(el => el.classList.add('tapme')));
}
addEventListener('click', e => {
  const a = asking(), el = a && a.kind === 'mana' && e.target.closest && e.target.closest('#boards .card.tapme');
  if (!el) return;
  const mine = a.options.filter(o => o.id === el.dataset.id);
  if (mine.length === 1) { e.stopPropagation(); send(a, [mine[0].i]); }   // two kinds of mana: choose in the list
}, true);

const hook = (name, after) => { const real = window[name]; window[name] = function (...x) { const r = real.apply(this, x); after(...x); return r; }; };
hook('renderHand', pile);
hook('renderBoards', mark);
hook('showAsk', () => { pile(); mark(); });

window.Auto = {
  list: () => [...on].join(','),
  // called once an answer is on its way: count what the player did themselves, and offer to take it over
  answered(a) {
    setTimeout(() => { pile(); mark(); }, 0);
    const k = kindOf(a);
    if (!k || on.has(k)) return;
    const d = done[k] || (done[k] = { n: 0, asked: false });
    d.n++;
    if (!d.asked && d.n >= CHORES[k].after) { d.asked = true; offer(k); }
    write('horde_chores', done);
  },
};
apply();
})();
