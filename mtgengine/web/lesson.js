/* Hands-on lesson: a tiny scripted practice table. The player learns by doing — playing lands, tapping
   for mana, casting, attacking, blocking, responding — and every refused action says why. */
(function () {
const $ = id => document.getElementById(id);
const CN = { W: 'white', U: 'blue', B: 'black', R: 'red', G: 'green' };
const C = {
  plains: { n: 'Plains', t: 'land', m: 'W' }, swamp: { n: 'Swamp', t: 'land', m: 'B' },
  lions: { n: 'Savannah Lions', t: 'creature', cost: ['W'], p: 2, q: 1 },
  angel: { n: 'Serra Angel', t: 'creature', cost: [3, 'W', 'W'], p: 4, q: 4, x: 'Flying, vigilance' },
  carto: { n: 'Kor Cartographer', t: 'creature', cost: [3, 'W'], p: 2, q: 2, x: 'Enters: search your library for a Plains, put it in tapped, shuffle' },
  alarm: { n: 'Raise the Alarm', t: 'instant', cost: [1, 'W'], x: 'Create two 1/1 Soldier tokens' },
  blade: { n: 'Doom Blade', t: 'instant', cost: [1, 'B'], x: 'Destroy target nonblack creature' },
  wrath: { n: 'Wrath of God', t: 'sorcery', cost: [2, 'W', 'W'], x: 'Destroy all creatures' },
  willing: { n: 'Gods Willing', t: 'instant', cost: ['W'], x: 'Your creature gains protection from a color' },
  brimaz: { n: 'Brimaz, King of Oreskos', t: 'creature', cost: [1, 'W', 'W'], p: 3, q: 4, x: 'Vigilance. Makes Cat Soldiers when it fights.', cmd: true },
};
const css = `
#lesson{position:fixed;inset:0;background:#05040fee;z-index:50;display:none;align-items:center;justify-content:center}
#lesson .win{width:min(1080px,97vw);height:min(680px,95vh);display:grid;grid-template-columns:minmax(280px,360px) 1fr;background:linear-gradient(180deg,#171244,#0c0a26);border:1px solid #e3b96088;border-radius:16px;overflow:hidden}
#lsteps{padding:16px 18px;overflow:auto;border-right:1px solid #e3b96033;font-size:13.5px;line-height:1.55}
#lsteps h3{font-family:var(--serif);color:var(--gold2);margin:4px 0 8px;font-size:18px}
#lsteps .goal{background:#1b2b22;border-left:4px solid #7be0a6;padding:8px 10px;border-radius:0 8px 8px 0;margin:10px 0}
#lfb{min-height:20px;margin:8px 0;padding:0}#lfb div{padding:8px 10px;border-radius:8px;margin-top:6px}
#lfb .no{background:#4d1d27;border:1px solid #ff8d7d66}#lfb .yes{background:#16422a;border:1px solid #7be0a666}
#ltable{padding:14px;overflow:auto;display:flex;flex-direction:column;gap:10px}
.lrow{border:1px solid #e3b96033;border-radius:12px;padding:8px;min-height:74px;background:#ffffff06}.lrow h4{margin:0 0 6px;font-size:10.5px;letter-spacing:.14em;color:#e3b960bb;text-transform:uppercase;font-family:var(--serif)}
.lrow .set{display:flex;flex-wrap:wrap;gap:8px}
.lc2{width:118px;min-height:86px;border-radius:9px;border:2px solid #6a5fb0;background:linear-gradient(170deg,#2a2462,#17123e);padding:6px;font-size:11px;cursor:pointer;transition:all .25s;position:relative}
.lc2:hover{transform:translateY(-4px)}.lc2 b{display:block;line-height:1.15}.lc2 .x{color:#b8b2e0;font-size:10px;margin-top:3px}.lc2 .pt2{position:absolute;right:6px;bottom:3px;font-weight:700}
.lc2.land{background:linear-gradient(170deg,#24364a,#141e2a)}.lc2.tapped{transform:rotate(12deg);opacity:.55}.lc2.sick{border-style:dashed}.lc2.sel{border-color:var(--gold);box-shadow:0 0 14px #e3b96099}.lc2.hi{animation:lpulse 1.2s infinite}
@keyframes lpulse{50%{box-shadow:0 0 18px 4px #7be0a688;border-color:#7be0a6}}
#ltable .deckpile{background:repeating-linear-gradient(45deg,#3a2c6e 0 8px,#2a1f55 8px 16px);border-color:#e3b960;box-shadow:3px 3px 0 #1b1540,6px 6px 0 #14102f}
#lmana{font-family:var(--serif);color:var(--gold2);font-size:15px}
.lbtns{display:flex;gap:8px;flex-wrap:wrap;margin-top:10px}
`;
const st = document.createElement('style'); st.textContent = css; document.head.appendChild(st);

let S, step = 0, done = false;
const card = k => ({ ...C[k], k, id: Math.random().toString(36).slice(2), tapped: false, sick: false });
const fresh = o => Object.assign({ lib: null, gy: [], dmg: null, life: 40, mine: true, main: true, landUsed: false, hand: [], field: [], opp: [], pool: [], command: [], stack: [], tax: 0, hi: [], flags: {}, buttons: [] }, o);
const sym = c => typeof c === 'number' ? `<i class="pip pN">${c}</i>` : `<i class="pip p${c}">${c}</i>`;
const costHtml = c => (c.cost || []).map(sym).join('') + (c.cmd && S.tax ? ` <b>+${S.tax}</b>` : '');
const total = c => (c.cost || []).reduce((a, x) => a + (typeof x === 'number' ? x : 1), 0) + (c.cmd ? S.tax : 0);

/* the same questions the real game asks before letting you play something */
function whyNot(c) {
  if (c.t === 'land') {
    if (!S.mine) return 'You can only play lands on your own turn.';
    if (S.landUsed) return 'You already played a land this turn. The rule is <b>one land per turn</b> — keep this one for next turn.';
    return null;
  }
  if (c.t !== 'instant' && (!S.mine || !S.main || S.stack.length)) return `<b>Timing.</b> A ${c.t} can only be cast during <i>your</i> main phase while nothing is waiting on the stack. Only instants (and cards with flash) work at other times.`;
  const pool = S.pool.slice();
  for (const x of (c.cost || []).filter(v => typeof v !== 'number')) {
    const i = pool.indexOf(x);
    if (i < 0) {
      const canMake = S.field.some(f => f.t === 'land' && !f.tapped && f.m === x);
      return canMake ? `Your pool has no ${CN[x]} mana yet. <b>Tap your lands first</b> (click them) — tapping puts mana into your pool.` : `<b>Wrong colors.</b> This needs ${sym(x)} (${CN[x]}) mana, and none of your untapped lands makes ${CN[x]}.`;
    }
    pool.splice(i, 1);
  }
  const generic = total(c) - (c.cost || []).filter(v => typeof v !== 'number').length;
  if (pool.length < generic) {
    const more = S.field.filter(f => f.t === 'land' && !f.tapped).length;
    return more ? `<b>Not enough mana in your pool yet</b>: it costs ${total(c)}, you have ${S.pool.length}. Tap more lands.` : `<b>Not enough mana.</b> It costs ${total(c)} in total and your lands can only give ${S.pool.length} this turn. Play more lands on later turns.`;
  }
  return null;
}
function pay(c) {
  (c.cost || []).filter(v => typeof v !== 'number').forEach(x => S.pool.splice(S.pool.indexOf(x), 1));
  S.pool.splice(0, total(c) - (c.cost || []).filter(v => typeof v !== 'number').length);
}
function say(ok, text) { $('lfb').innerHTML = `<div class="${ok ? 'yes' : 'no'}">${ok ? '✔ ' : '✘ '}${text}</div>`; }
function win(text) { done = true; say(true, text); draw(); }

/* generic actions, then the current step reacts */
function act(ev, c) {
  const l = STEPS[step];
  if (l.on && l.on(ev, c) === true) { draw(); return; }
  if (ev === 'hand' || ev === 'command') {
    const why = whyNot(c);
    if (why) { say(false, why); if (l.refused) l.refused(c, why); draw(); return; }
    const from = ev === 'hand' ? S.hand : S.command;
    from.splice(from.indexOf(c), 1);
    if (c.t === 'land') { S.landUsed = true; S.field.push(c); say(true, `You played ${c.n}. Lands stay on the battlefield, so your mana grows turn after turn.`); }
    else { pay(c); if (c.t === 'creature') { c.sick = true; S.field.push(c); } say(true, `You paid ${total(c)} mana and cast ${c.n}.`); }
    if (l.played) l.played(c);
  } else if (ev === 'field' && c.t === 'land') {
    if (c.tapped) { say(false, 'That land is already tapped. It untaps at the start of your next turn.'); return; }
    c.tapped = true; S.pool.push(c.m); say(true, `Tapped ${c.n}: ${sym(c.m)} is now in your mana pool. Pool mana disappears at the end of the step, so spend it now.`);
    if (l.tapped) l.tapped(c);
  } else if (ev === 'lib') say(false, 'Nothing is letting you draw right now. You only touch your library when the rules or a card say so.');
  else if (ev === 'field') say(false, 'Clicking that doesn\'t do anything in this exercise.');
  draw();
}

const STEPS = [
  { title: 'The goal', text: 'You play against three opponents. Everyone starts at <b>40 life</b>. Be the last one standing. This short lesson lets you <i>do</i> each thing once. Nothing here affects your real game.', goal: 'Press <b>Next</b> to begin.', setup: () => fresh({}), auto: true },
  { title: 'Your commander', text: 'Every Commander deck has one legendary creature as its leader: your <b>commander</b>. It does not start in your deck or hand. It waits face-up in the <b>command zone</b>, and you can cast it from there whenever you could cast a creature and can pay for it. Your other 99 cards are shuffled into your library.', goal: '<b>Click your commander</b> in the command zone to meet it.', setup: () => fresh({ command: [card('brimaz')], hi: ['brimaz'] }), on: (ev) => { if (ev === 'command') { win('This is Brimaz. Its cost is {1}{W}{W}: three mana, at least two of them white. You can\'t afford it yet — you have no lands. We\'ll get there.'); return true; } } },
  { title: 'Color identity', text: 'Magic has five colors: white, blue, black, red, green. Your commander\'s <b>color identity</b> is every mana symbol anywhere on it — cost <i>and</i> rules text. Brimaz is white only. <b>Your whole deck may only use cards whose identity fits inside your commander\'s.</b> Colorless cards fit every deck.', goal: 'Select <b>every card that is legal</b> in a Brimaz deck, then press <b>Check</b>.', setup: () => fresh({ quiz: [{ n: 'Swords to Plowshares', c: '{W}', ok: 1, why: 'white — fits' }, { n: 'Counterspell', c: '{U}{U}', ok: 0, why: 'blue is not in Brimaz\'s identity' }, { n: 'Sol Ring', c: '{1}', ok: 1, why: 'colorless — fits any deck' }, { n: 'Orzhov Signet', c: '{2} — adds {W}{B}', ok: 0, why: 'it costs only {2}, but its text has a black symbol, so its identity is white AND black' }], buttons: [['Check', () => { const bad = S.quiz.filter(q => !!q.sel !== !!q.ok); if (bad.length) say(false, 'Not quite: ' + bad.map(q => `<b>${q.n}</b> — ${q.why}`).join('; ') + '. Adjust and check again.'); else win('Correct. Identity looks at every symbol on the card, not just its cost.'); draw(); }]] }) },
  { title: 'Lands make mana', text: '<b>Mana</b> is the resource you pay for spells with. It comes mostly from <b>lands</b>. You may play <b>one land per turn</b>, during your main phase. Playing a land is free.', goal: '<b>Click the Plains</b> in your hand.', setup: () => fresh({ hand: [card('plains'), card('lions'), card('angel')], command: [card('brimaz')], hi: ['plains'] }), played: c => { if (c.t === 'land') win('Your first land. It stays in play for the rest of the game.'); } },
  { title: 'Tapping for mana', text: 'A land gives mana when you <b>tap</b> it (turn it sideways). The mana goes into your <b>mana pool</b>, a temporary wallet. A tapped land can\'t be used again until you untap at the start of your next turn.', goal: '<b>Click your Plains</b> on the battlefield.', setup: () => fresh({ landUsed: true, field: [card('plains')], hand: [card('lions'), card('angel')], hi: ['plains'] }), tapped: () => win('One white mana in your pool. Watch the mana counter above your hand.') },
  { title: 'Spending mana', text: 'A card\'s cost is in its top corner. A colored symbol like <i class="pip pW">W</i> must be paid with that color. A number like <i class="pip pN">3</i> is <b>generic</b>: any color will do. Try the expensive card first and read why it is refused.', goal: '<b>Tap your Plains</b>, then <b>cast Savannah Lions</b>.', setup: () => fresh({ landUsed: true, field: [card('plains')], hand: [card('lions'), card('angel')], hi: ['plains', 'lions'] }), played: c => { if (c.k === 'lions') win('Cast! Creatures stay on the battlefield. The dashed border means "summoning sick" — more on that soon.'); } },
  { title: 'One land per turn — mana accumulates', text: 'Next turn your lands <b>untap</b> and you may play another. After turn 1 you have 1 mana, after turn 2 you have 2, and so on: that is how you build up to big spells. Mana itself does <i>not</i> carry over — your <b>lands</b> do.', goal: '<b>Play a Plains</b>, then <b>try to play the Swamp too</b>.', setup: () => fresh({ field: [card('plains'), card('lions')], hand: [card('plains'), card('swamp'), card('angel')], hi: ['plains'] }), refused: c => { if (c.t === 'land' && S.landUsed) win('Exactly: one per turn. Two lands in play now means 2 mana every turn from here on.'); } },
  { title: 'Two mana, one spell', text: 'With two lands you can afford a two-mana card. Tap both, then cast.', goal: '<b>Tap both lands</b>, then <b>cast Raise the Alarm</b> ({1}{W}).', setup: () => fresh({ landUsed: true, field: [card('plains'), card('plains')], hand: [card('alarm'), card('angel')], hi: ['plains', 'alarm'] }), played: c => { if (c.k === 'alarm') { S.field.push({ n: 'Soldier', t: 'creature', p: 1, q: 1, id: 't1', sick: true }, { n: 'Soldier', t: 'creature', p: 1, q: 1, id: 't2', sick: true }); win('{W} was paid with white, and {1} with your other mana. Two soldier tokens appear.'); } } },
  { title: 'Colors matter', text: 'Having enough mana is not sufficient: you need the <b>right colors</b>. Your lands here are both Plains (white).', goal: 'Try to <b>cast Doom Blade</b> ({1}{B}) after tapping your lands.', setup: () => fresh({ landUsed: true, field: [card('plains'), card('plains')], hand: [card('blade')], hi: ['blade'] }), refused: c => { if (c.k === 'blade') win('No black source, no black spell. (A Brimaz deck couldn\'t even contain Doom Blade — color identity.)'); } },
  { title: 'Summoning sickness & attacking', text: 'A creature can\'t attack until it has been under your control since your turn <b>began</b>. Lions has been here a while. Serra Angel was just cast.', goal: '<b>Click the Angel</b> to try attacking, then <b>click the Lions</b>.', setup: () => { const a = card('angel'); a.sick = true; return fresh({ main: false, field: [card('lions'), a], opp: [], hi: ['angel', 'lions'] }); }, on: (ev, c) => { if (ev === 'field' && c.k === 'angel') { say(false, '<b>Summoning sick.</b> The Angel arrived this turn. It can <i>block</i>, but it can\'t attack until your next turn (unless it had haste).'); return true; } if (ev === 'field' && c.k === 'lions') { c.tapped = true; win('Lions attacks! Attacking creatures tap. The opponent had no blockers, so 2 damage: 40 → 38.'); return true; } } },
  { title: 'Blocking', text: 'When you are attacked you choose which of your untapped creatures block. Creatures deal damage equal to their <b>power</b> (first number); one that takes damage equal to its <b>toughness</b> (second) dies.', goal: 'A 3/3 Ogre attacks you. <b>Click the best blocker.</b>', setup: () => fresh({ mine: false, main: false, field: [card('lions'), card('angel')], opp: [{ n: 'Hill Ogre', t: 'creature', p: 3, q: 3, id: 'ogre' }] }), on: (ev, c) => { if (ev !== 'field') return; if (c.k === 'angel') win('The Angel (4/4) kills the Ogre and survives the 3 damage. A free win.'); else say(false, 'The Lions (2/1) would die and the Ogre (toughness 3) would survive. You lose a creature for nothing — try another.'); return true; } },
  { title: 'Timing: instants vs sorceries', text: 'It is your opponent\'s turn. <b>Sorceries</b>, creatures, artifacts and enchantments wait for your main phase. <b>Instants</b> can be cast any time you have priority — including now.', goal: 'Try the <b>Wrath of God</b>. Then tap a land and <b>cast Gods Willing</b>.', setup: () => fresh({ mine: false, field: [card('lions'), card('plains'), card('plains')], hand: [card('wrath'), card('willing')], hi: ['wrath'] }), refused: c => { if (c.k === 'wrath') S.hi = ['willing', 'plains']; }, played: c => { if (c.k === 'willing') win('Instants are how you surprise people. Keeping mana untapped on others\' turns keeps this threat alive.'); } },
  { title: 'The stack', text: 'Spells don\'t happen instantly. They wait on the <b>stack</b>, and <b>the newest resolves first</b>. An opponent is trying to burn your Lions with Lightning Bolt. Answer on top of it.', goal: 'Tap your Plains, <b>cast Gods Willing</b>, then press <b>Resolve top</b> until the stack is empty.', setup: () => fresh({ mine: false, field: [card('lions'), card('plains')], hand: [card('willing')], stack: [{ n: 'Lightning Bolt → Savannah Lions', who: 'Opponent' }], hi: ['willing', 'plains'], buttons: [['Resolve top', () => { if (!S.flags.cast) { say(false, 'If you let the Bolt resolve now, your Lions dies. Cast Gods Willing first.'); return; } const t = S.stack.shift(); if (!t) return; if (S.stack.length) say(true, `<b>${t.n}</b> resolved first: the Lions now has protection from red. The Bolt is still waiting underneath.`); else win('The Bolt checks its target, finds it illegal (protected from red) and <b>fizzles</b>. Last in, first out.'); draw(); }]] }), played: c => { if (c.k === 'willing') { S.flags.cast = true; S.stack.unshift({ n: 'Gods Willing', who: 'You' }); say(true, 'Gods Willing is on TOP of the Bolt. Nothing has happened yet — press Resolve top.'); } } },
  { title: 'Casting your commander & commander tax', text: 'Now you have three Plains: enough for Brimaz. If your commander dies or is exiled, you may put it back in the command zone and cast it again — but it costs <b>{2} more each time</b>. That is the <b>commander tax</b>.', goal: '<b>Tap 3 lands</b>, <b>cast Brimaz</b> from the command zone.', setup: () => fresh({ landUsed: true, field: [card('plains'), card('plains'), card('plains')], command: [card('brimaz')], hi: ['plains', 'brimaz'] }), played: c => { if (c.cmd) { say(true, 'Brimaz is on the battlefield. Now an opponent destroys it…'); S.buttons = [['Brimaz dies → return to command zone', () => { const i = S.field.findIndex(f => f.cmd); const b = S.field.splice(i, 1)[0]; S.command.push(b); S.tax += 2; S.buttons = []; win('Back in the command zone. Next time it costs {1}{W}{W} <b>+ 2</b> = 5 mana.'); }]]; } } },
  { title: 'Shuffle and draw your opening hand', text: 'Your 99-card <b>library</b> is face down. Before the game you <b>shuffle</b> it so nobody knows the order, then draw <b>seven</b> cards. Nobody deals them to you: you do it.', goal: '<b>Shuffle</b>, then <b>click the deck seven times</b>.', setup: () => fresh({ lib: 99, command: [card('brimaz')], buttons: [['🔀 Shuffle', () => { if (S.hand.length) { say(false, 'Not now: shuffling after you have started drawing would not put the drawn cards back. Shuffle first.'); return; } S.flags.shuffled = true; say(true, 'Shuffled. Now draw: click the deck.'); draw(); }]] }), on: ev => { if (ev !== 'lib') return; if (!S.flags.shuffled) { say(false, '<b>Shuffle first.</b> An unshuffled deck means someone knows what is coming.'); return true; } if (S.hand.length >= 7) { say(false, 'You already have seven. The opening hand is seven cards.'); return true; } S.hand.push(card(['plains', 'lions', 'plains', 'angel', 'alarm', 'willing', 'wrath'][S.hand.length])); S.lib--; if (S.hand.length === 7) win('Seven cards, 92 left. Your commander is not among them: it waits in the command zone.'); else say(true, `${S.hand.length} of 7.`); return true; } },
  { title: 'Mulligans: the first one is free', text: 'A bad hand (no lands, or only lands) can be thrown back: shuffle it into the library and draw seven again. In a multiplayer game like this the <b>first mulligan is free</b>. Each one after that, you draw seven and put one card per paid mulligan on the <b>bottom</b>.', goal: 'This hand has <b>no lands</b>. Take the mulligan.', setup: () => fresh({ lib: 92, hand: ['angel', 'wrath', 'alarm', 'willing', 'lions', 'angel', 'blade'].map(card), buttons: [['Keep', () => say(false, 'With no lands you cannot cast anything. Mulligan this one.')], ['Mulligan (free)', () => { S.hand = ['plains', 'plains', 'lions', 'alarm', 'plains', 'angel', 'willing'].map(card); S.buttons = []; win('Shuffled back and drew seven new cards. Three lands and cheap plays: keep. Because it was your first mulligan, nothing goes to the bottom.'); }]] }) },
  { title: 'Draw for your turn', text: 'Every turn runs: <b>untap</b>, upkeep, <b>draw one card</b>, then your main phase. In multiplayer even the first player draws on turn one. Forgetting your draw is a real mistake at a real table.', goal: 'Your turn has started. <b>Untap</b>, then <b>draw</b> from the deck.', setup: () => { const a = card('plains'); a.tapped = true; return fresh({ lib: 92, field: [a], hand: [card('lions')], buttons: [['Untap all', () => { S.field.forEach(f => f.tapped = false); S.flags.untapped = true; say(true, 'Untapped. Now the draw step: click the deck.'); draw(); }]] }); }, on: ev => { if (ev === 'lib') { if (!S.flags.untapped) { say(false, 'Hey, wait: the <b>untap step comes first</b>. Untap your permanents.'); return true; } S.hand.push(card('alarm')); S.lib--; win('One card, once. Draw triggers and effects aside, you get exactly one here.'); return true; } if (ev === 'hand') { say(false, 'Hey, wait: you have not drawn yet. Untap, draw, <i>then</i> play.'); return true; } } },
  { title: 'Searching your library means shuffling after', text: 'Some cards let you <b>search</b> your library, for example for a land. Afterwards you <b>must shuffle</b>, because you have seen the order.', goal: 'Tap four lands, cast <b>Kor Cartographer</b>, take a Plains from the deck, then <b>shuffle</b>.', setup: () => fresh({ landUsed: true, lib: 85, field: [card('plains'), card('plains'), card('plains'), card('plains')], hand: [card('carto')], hi: ['plains', 'carto'] }), played: c => { if (c.k === 'carto') { S.flags.searching = true; say(true, 'Search your library: click the deck to pick a basic land.'); } }, on: ev => { if (ev !== 'lib') return; if (!S.flags.searching) { say(false, 'You may only look through your library when a card tells you to.'); return true; } if (S.flags.found) { say(false, 'You already took your land. Shuffle now.'); return true; } const l = card('plains'); l.tapped = true; S.field.push(l); S.lib--; S.flags.found = true; S.buttons = [['🔀 Shuffle', () => { S.buttons = []; win('Shuffled. The land came in tapped and did not use your land drop: it was put onto the battlefield, not played.'); }], ['Continue without shuffling', () => say(false, 'Hey, wait: you saw your whole deck. Skipping the shuffle is against the rules.')]]; say(true, 'You found a Plains and put it onto the battlefield tapped. One more thing…'); return true; } },
  { title: 'Cleanup: seven cards maximum', text: 'At the end of <i>your</i> turn, if you hold more than seven cards you <b>discard down to seven</b>. During the turn you may hold as many as you like.', goal: 'You have nine cards. <b>Click two to discard</b>.', setup: () => fresh({ main: false, hand: ['plains', 'plains', 'lions', 'angel', 'alarm', 'willing', 'wrath', 'angel', 'plains'].map(card) }), on: (ev, c) => { if (ev !== 'hand') return; S.hand.splice(S.hand.indexOf(c), 1); S.gy.push(c); if (S.hand.length === 7) win('Seven. Discarded cards go to your graveyard, where everyone can see them.'); else say(true, `${S.hand.length} cards. One more.`); return true; } },
  { title: 'Commander damage: the 21 rule', text: 'This is special to Commander. If one commander deals you a total of <b>21 combat damage</b> over the whole game, you lose, even with plenty of life. It is counted separately for each commander and does not reset when the commander dies and returns.', goal: 'Your opponent has 40 life. <b>Attack with Brimaz</b> until they are eliminated (each click is the attack of a later turn).', setup: () => fresh({ main: false, dmg: 12, life: 31, field: [card('brimaz')], hi: ['brimaz'] }), on: (ev, c) => { if (ev !== 'field' || !c.cmd) return; if (S.dmg >= 21) return true; S.dmg += 3; S.life -= 3; if (S.dmg >= 21) win(`21 commander damage. The opponent loses at <b>${S.life} life</b>.`); else say(true, `Brimaz hits for 3. Commander damage ${S.dmg}/21, their life ${S.life}.`); return true; } },
  { title: 'Bounced or exiled: your choice', text: 'If your commander would go to your <b>hand or library</b>, you may send it to the command zone instead. If it goes to the <b>graveyard or exile</b>, it arrives there and you may then move it. From your hand you pay the normal cost with <b>no tax</b>; from the command zone you pay the tax.', goal: 'An opponent returns Brimaz to your hand. You have already paid tax twice (+4). <b>Choose the better place.</b>', setup: () => fresh({ tax: 4, field: [], buttons: [['Command zone (cast for 3 + 4 tax, then more)', () => say(false, 'That would cost 7. Letting it go to your hand means casting it for 3.')], ['Let it go to your hand (cast for 3)', () => { S.buttons = []; win('Right: from hand there is no tax. If you feared discard or could not recast soon, the command zone would be safer.'); }]] }) },
  { title: 'Winning', text: 'You win by being the last player alive. Ways to eliminate someone: reduce them to <b>0 life</b>; deal <b>21 combat damage with one commander</b>; give them <b>10 poison counters</b>; or they have to draw from an empty library. In the real table: bright mana pips show what you can spend, each hand card says whether you can play it, and hovering explains why. Your coach is on the right.', goal: 'You\'re ready. Press <b>Finish</b>, then start a game as a player.', setup: () => fresh({}), auto: true },
];

function cardEl(c, zone) {
  const hi = S.hi.includes(c.k) && !done && !(zone === 'field' && c.tapped) ? ' hi' : '';
  return `<div class="lc2 ${c.t === 'land' ? 'land' : ''}${c.tapped ? ' tapped' : ''}${c.sick && zone === 'field' ? ' sick' : ''}${hi}" data-z="${zone}" data-i="${c.id}"><b>${c.n}</b>${c.cost ? `<div>${costHtml(c)}</div>` : ''}<div class="x">${c.t === 'land' ? 'Land · tap for ' + sym(c.m) : c.t + (c.x ? ' · ' + c.x : '')}</div>${c.p !== undefined ? `<div class="pt2">${c.p}/${c.q}</div>` : ''}</div>`;
}
function draw() {
  const l = STEPS[step];
  $('lsteps').innerHTML = `<div style="color:var(--dim);font-size:11px">Hands-on lesson · step ${step + 1} of ${STEPS.length}</div><h3>${l.title}</h3><div>${l.text}</div><div class="goal"><b>Your turn:</b> ${l.goal}</div><div id="lfb">${$('lfb') ? $('lfb').innerHTML : ''}</div>
    <div class="lbtns">${(S.buttons || []).map((b, i) => `<button class="go" data-b="${i}">${b[0]}</button>`).join('')}</div>
    <div class="lbtns"><button class="go alt" id="lback" ${step ? '' : 'disabled'}>Back</button><button class="go alt" id="lretry">Restart step</button><button class="go ${done || l.auto ? '' : 'alt'}" id="lnext">${step === STEPS.length - 1 ? 'Finish' : done || l.auto ? 'Next' : 'Skip'}</button><button class="go alt" id="lquit">Close</button></div>`;
  const row = (title, items, zone, extra) => `<div class="lrow"><h4>${title}</h4><div class="set">${items.map(c => cardEl(c, zone)).join('') || '<span style="color:var(--dim)">empty</span>'}</div>${extra || ''}</div>`;
  let h = '';
  if (S.quiz) h = `<div class="lrow"><h4>Which cards may go in a Brimaz deck?</h4><div class="set">${S.quiz.map((q, i) => `<div class="lc2 ${q.sel ? 'sel' : ''}" data-q="${i}"><b>${q.n}</b><div class="x">${pips(q.c)}</div></div>`).join('')}</div></div>`;
  else {
    if (S.dmg !== null) h += `<div class="lrow"><h4>Opponent</h4>Life <b>${S.life}</b> · commander damage from Brimaz <b>${S.dmg}/21</b></div>`;
    if (S.lib !== null) h += `<div class="lrow"><h4>Your library — click to draw or search</h4><div class="set"><div class="lc2 deckpile" data-lib="1"><b>Library</b><div class="x">${S.lib} cards, face down</div></div>${S.gy.length ? `<div class="x">Graveyard: ${S.gy.map(c => c.n).join(', ')}</div>` : ''}</div></div>`;
    h += `<div id="lmana">Mana in pool: ${S.pool.length ? S.pool.map(sym).join('') : '0'} &nbsp;·&nbsp; untapped lands: ${S.field.filter(f => f.t === 'land' && !f.tapped).length} &nbsp;·&nbsp; ${S.mine ? 'Your turn' : "Opponent's turn"} &nbsp;·&nbsp; land drop: ${S.mine ? (S.landUsed ? 'used' : 'available') : '—'}</div>`;
    if (S.stack.length) h += `<div class="lrow"><h4>The stack (top resolves first)</h4>${S.stack.map((x, i) => `<div class="so ${i === 0 ? 'top' : ''}"><b>${x.n}</b> <span class="tag">${x.who}</span></div>`).join('')}</div>`;
    if (S.opp.length) h += row('Opponent attacks with', S.opp, 'opp');
    h += row('Your battlefield', S.field, 'field') + row('Your hand', S.hand, 'hand') + (S.command.length ? row('Command zone', S.command, 'command') : '');
  }
  $('ltable').innerHTML = h;
  $('lsteps').querySelectorAll('[data-b]').forEach(b => b.onclick = () => S.buttons[+b.dataset.b][1]());
  $('lback').onclick = () => go(step - 1); $('lretry').onclick = () => go(step);
  $('lnext').onclick = () => { if (step === STEPS.length - 1) Lesson.close(); else go(step + 1); };
  $('lquit').onclick = () => Lesson.close();
}
function go(i) { step = Math.max(0, Math.min(STEPS.length - 1, i)); done = false; S = STEPS[step].setup(); if ($('lfb')) $('lfb').innerHTML = ''; draw(); }

document.body.insertAdjacentHTML('beforeend', `<div id="lesson"><div class="win"><div id="lsteps"></div><div id="ltable"></div></div></div>
<div id="offer" style="position:fixed;inset:0;background:#000a;z-index:45;display:none;align-items:center;justify-content:center"><div style="background:#171244;border:1px solid #e3b960;border-radius:14px;padding:20px 24px;max-width:430px"><h3 style="margin:0 0 8px;font-family:var(--serif);color:var(--gold2)">New to Magic?</h3><p style="margin:0 0 12px">Learn by doing: commanders, color identity, mana, casting, combat and the stack — about five minutes.</p><button class="go" id="ostart">Start hands-on lesson</button> <button class="go alt" id="otour">Just tour the screen</button> <button class="go alt" id="oskip">Skip</button></div></div>`);
$('ltable').addEventListener('click', e => {
  const q = e.target.closest('[data-q]'); if (q) { S.quiz[+q.dataset.q].sel = !S.quiz[+q.dataset.q].sel; draw(); return; }
  if (e.target.closest('[data-lib]')) { if (!done) { act('lib', null); } return; }
  const el = e.target.closest('[data-z]'); if (!el || done) return;
  const z = el.dataset.z; const list = z === 'hand' ? S.hand : z === 'field' ? S.field : z === 'command' ? S.command : S.opp;
  const c = list.find(x => x.id === el.dataset.i); if (c) act(z, c);
});
const seen = () => { try { localStorage.setItem('horde_tut', '1'); } catch (e) { } };
const Lesson = window.Lesson = {
  open() { $('offer').style.display = 'none'; $('lesson').style.display = 'flex'; seen(); go(0); },
  close() { $('lesson').style.display = 'none'; },
  offer() { $('offer').style.display = 'flex'; },
};
$('ostart').onclick = () => Lesson.open();
$('otour').onclick = () => { $('offer').style.display = 'none'; Tut.start(); };
$('oskip').onclick = () => { $('offer').style.display = 'none'; seen(); };
const lb = $('lessonbtn'); if (lb) lb.onclick = () => Lesson.open();
})();
