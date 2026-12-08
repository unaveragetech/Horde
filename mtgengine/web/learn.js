/* Horde table extras: resolution reports, Learn panel, guided tutorial, opponent setup.
   Loaded after the main script; uses its globals ($, cur, prev, nameOf, queue ...). */
(function () {
const css = `
#learn,#setup{position:fixed;inset:0;background:#000b;z-index:40;display:none;align-items:stretch;justify-content:center}
#learn .win,#setup .win{background:#121722;border:1px solid var(--line);border-radius:12px;margin:3vh 0;width:min(1060px,96vw);display:flex;flex-direction:column;min-height:0}
#setup .win{width:min(760px,96vw);margin:6vh 0;max-height:88vh}
.whead{display:flex;align-items:center;gap:8px;padding:10px 14px;border-bottom:1px solid var(--line)}.whead h2{margin:0;font-size:15px;flex:1}
.tabs{display:flex;flex-wrap:wrap;gap:4px;padding:8px 14px;border-bottom:1px solid var(--line)}
.tab{padding:4px 10px;border-radius:14px;background:#1c2331;color:var(--dim);cursor:pointer;font-size:12px;border:0}.tab.on{background:var(--acc);color:#001;font-weight:700}
.wbody{overflow:auto;padding:14px 18px;min-height:0;flex:1;font-size:13.5px;line-height:1.55}
.wbody h3{margin:18px 0 6px;font-size:15px;color:var(--acc)}.wbody h3:first-child{margin-top:0}.wbody h4{margin:12px 0 4px;font-size:13px;color:#d6dcea}
.wbody p{margin:6px 0}.wbody ul,.wbody ol{margin:6px 0 6px 20px;padding:0}.wbody li{margin:3px 0}
.wbody .ex{background:#182033;border-left:3px solid var(--acc);padding:8px 12px;border-radius:0 8px 8px 0;margin:8px 0;font-size:13px}
.wbody .tip{background:#1b2b22;border-left:3px solid var(--me);padding:8px 12px;border-radius:0 8px 8px 0;margin:8px 0}
.wbody .warn{background:#2f2616;border-left:3px solid var(--warn);padding:8px 12px;border-radius:0 8px 8px 0;margin:8px 0}
.wbody table{border-collapse:collapse;margin:8px 0;width:100%}.wbody td,.wbody th{border:1px solid var(--line);padding:4px 8px;text-align:left;vertical-align:top;font-size:12.5px}.wbody th{background:#1a2132}
.rl{color:#9cc3ff;cursor:pointer;text-decoration:underline dotted;white-space:nowrap}
.wbody input.q{width:100%;padding:8px 10px;background:#0e121b;border:1px solid var(--line);border-radius:8px;color:var(--ink);font:inherit}
.crr{border-bottom:1px solid #1d2432;padding:5px 0;font-size:12.5px}.crr b{color:#9cc3ff}
.live{background:#171f31;border:1px solid var(--line);border-radius:10px;padding:10px 12px;margin:8px 0}
#tutov{position:fixed;inset:0;z-index:60;display:none;pointer-events:auto}
#tutspot{position:fixed;border-radius:10px;box-shadow:0 0 0 9999px rgba(0,0,0,.72),0 0 0 3px var(--acc);transition:all .35s;pointer-events:none}
#tutbox{position:fixed;width:340px;background:#10151f;border:1px solid var(--acc);border-radius:12px;padding:12px 14px;box-shadow:0 10px 40px #000c;font-size:13px;line-height:1.5}
#tutbox h4{margin:0 0 6px;font-size:14px;color:var(--acc)}#tutbox .nav{display:flex;gap:6px;margin-top:10px;align-items:center}#tutbox .nav span{margin-left:auto;color:var(--dim);font-size:11px}
.seatrow{display:grid;grid-template-columns:70px 1fr 190px;gap:8px;align-items:center;margin:6px 0}.seatrow select,.wbody select{background:#0e121b;color:var(--ink);border:1px solid var(--line);border-radius:6px;padding:4px 6px;font:inherit;width:100%}
.resh{border-top:1px solid var(--line);margin-top:6px;padding-top:6px}.resh:first-child{border:0;margin:0;padding:0}
.resh .t{font-weight:700;color:var(--warn)}.resh ul{margin:3px 0 3px 16px;padding:0}.resh li{margin:1px 0;font-size:11.5px}.resh .why{color:#a9b6d4}.resh .why li{color:#a9b6d4}
.resh.old{opacity:.6}.resh.old ul{display:none}.resh.old .t{font-weight:500}
.chg{color:#7dffb0}.bad{color:#ff9a8f}
`;
const st = document.createElement('style'); st.textContent = css; document.head.appendChild(st);
const esc = t => String(t == null ? '' : t).replace(/[&<>]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;' }[c]));
const R = (n) => `<span class="rl" data-r="${n}">CR ${n}</span>`;

/* ---------------------------------------------------------------- stack resolution reports */
const Resolve = window.Resolve = {
  flash: new Set(), hist: [], timer: null,
  onRender(p, c, noHold) {
    if (!p) return 0;
    const ids = new Set(c.stack.map(o => o.id));
    const gone = p.stack.filter(o => !ids.has(o.id));
    if (!gone.length) return 0;
    const rep = this.explain(p, c, gone);
    this.hist.unshift(rep); this.hist = this.hist.slice(0, 7);
    this.flash = new Set(rep.touched);
    clearTimeout(this.timer); this.timer = setTimeout(() => { this.flash = new Set(); }, 4500);
    this.draw();
    const holdOn = document.getElementById('hold') && document.getElementById('hold').checked;
    if (noHold || !holdOn) return 0;
    if (document.getElementById('ff').checked && queue.length > 60) return 0;
    const sp = +document.getElementById('speed').value;
    return Math.max(1500, Math.min(6500, Math.round(3600 * Math.sqrt(4 / sp))));
  },
  explain(p, c, gone) {
    const what = [], why = [], touched = [];
    const top = gone[0];
    const who = id => nameOf(id);
    const pids = new Set(p.battlefield.map(x => x.id)), cids = new Set(c.battlefield.map(x => x.id));
    const gyNow = new Map(); c.players.forEach(pl => pl.graveyard.forEach(x => gyNow.set(x.id, pl.name)));
    const gyBefore = new Set(); p.players.forEach(pl => pl.graveyard.forEach(x => gyBefore.add(x.id)));
    const exNow = new Set(c.exile.map(x => x.id));
    const nameTop = top.name;
    // what it was
    gone.forEach(o => what.push(`<b>${esc(o.name)}</b> (${o.kind} of ${esc(who(o.ctrl))}) left the stack` + (o.text ? ` — <i>${esc(o.text.slice(0, 200))}</i>` : '') + (o.targets && o.targets.length ? ` — targeting ${esc(o.targets.join(', '))}` : '')));
    // board changes
    c.battlefield.filter(x => !pids.has(x.id)).forEach(x => { touched.push(x.id); what.push(`<span class="chg">+ ${esc(x.name)}${x.token ? ' (token)' : ''}</span> entered the battlefield under ${esc(who(x.ctrl))}'s control`); });
    p.battlefield.filter(x => !cids.has(x.id)).forEach(x => {
      const g = gyNow.get(x.id);
      const where = g ? `${esc(g)}'s graveyard (${x.token ? 'token' : 'died / destroyed / sacrificed'})` : exNow.has(x.id) ? 'exile' : x.token ? 'ceased to exist (token)' : 'hand, library or another zone';
      what.push(`<span class="bad">− ${esc(x.name)}</span> left the battlefield → ${where}`);
    });
    c.battlefield.forEach(x => {
      const o = p.battlefield.find(y => y.id === x.id); if (!o) return;
      if (o.pt !== x.pt && x.pt) { touched.push(x.id); const up = (parseInt(x.pt) || 0) >= (parseInt(o.pt) || 0); what.push(`${esc(x.name)}: ${esc(o.pt)} → <span class="${up ? 'chg' : 'bad'}">${esc(x.pt)}</span>`); }
      if ((o.counters || '') !== (x.counters || '')) { touched.push(x.id); what.push(`${esc(x.name)} counters: ${esc(o.counters || 'none')} → ${esc(x.counters || 'none')}`); }
      if (o.damage !== x.damage && x.damage > o.damage) { touched.push(x.id); what.push(`${esc(x.name)} was dealt ${x.damage - o.damage} damage (now ${x.damage})`); }
      if (o.tapped !== x.tapped) touched.push(x.id);
    });
    c.players.forEach(pl => { const o = p.players.find(y => y.id === pl.id); if (o && o.life !== pl.life) what.push(`${esc(pl.name)} life ${o.life} → <span class="${pl.life > o.life ? 'chg' : 'bad'}">${pl.life}</span>`); });
    c.players.forEach(pl => pl.graveyard.forEach(x => { if (!gyBefore.has(x.id) && !p.battlefield.some(y => y.id === x.id)) what.push(`${esc(x.name)} → ${esc(pl.name)}'s graveyard`); }));
    const sids = new Set(p.stack.map(o => o.id));
    c.stack.filter(o => !sids.has(o.id)).forEach(o => what.push(`New on the stack: <b>${esc(o.name)}</b> (${o.kind}) — triggered or cast in response`));
    (c.log || []).slice(-6).forEach(m => { if (m && m.length < 220) what.push(`<span style="color:#7f8aa3">engine: ${esc(m)}</span>`); });
    // why
    const below = p.stack.length - gone.length;
    why.push(`<b>Last in, first out.</b> ${esc(nameTop)} was ${p.stack[0] && p.stack[0].id === top.id ? 'the most recently added object, so it was on top' : 'on top'}; the stack resolves newest-first (${R('405.5')}).`);
    why.push(`<b>Everyone passed.</b> Each player in turn order had priority with it on the stack and passed in succession, so the top object resolved (${R('117.4')}, ${R('608.1')}).`);
    why.push(below > 0 ? `${below} object${below > 1 ? 's are' : ' is'} still on the stack. The active player gets priority again before the next one resolves (${R('117.3b')}).` : `The stack is now empty. The step or phase can end once all players pass in succession with an empty stack.`);
    if (top.kind === 'ability') why.push(`Abilities on the stack exist independently of their source — it resolves even if ${esc(nameTop)}'s source has left the battlefield (${R('113.7a')}); it uses last known information.`);
    else why.push(`A spell resolves by doing what its text says; then an instant or sorcery goes to its owner's graveyard, and a permanent spell enters the battlefield (${R('608.2')}, ${R('608.3')}).`);
    if (top.targets && top.targets.length) why.push(`On resolution the game rechecks targets: if every target is illegal the spell or ability doesn't resolve ("fizzles") (${R('608.2b')}); if only some are, it does what it still can.`);
    if (c.stack.length > p.stack.length - gone.length) why.push(`New triggered abilities wait until a player would next receive priority, then go on the stack in APNAP order — active player's first, so theirs resolve last (${R('603.3b')}, ${R('101.4')}).`);
    // layers diff
    const key = e => e.layer + '|' + e.src + '|' + e.text;
    const pk = new Set(p.layers.map(key)), ck = new Set(c.layers.map(key));
    const addL = c.layers.filter(e => !pk.has(key(e))), remL = p.layers.filter(e => !ck.has(key(e)));
    if (addL.length || remL.length) {
      addL.slice(0, 4).forEach(e => what.push(`Layer effect started: <b>${esc(e.src)}</b> (${esc(e.layer.replace(/_\d$/, ''))})`));
      remL.slice(0, 4).forEach(e => what.push(`Layer effect ended: <b>${esc(e.src)}</b>`));
      why.push(`Continuous effects changed, so every object's characteristics were recalculated through layers 1→7 (${R('613.1')}). That's why power/toughness, types or abilities may have moved without anything "happening" on the stack.`);
    }
    return { title: nameTop, who: who(top.ctrl), turn: c.turn, what, why, touched, more: gone.length - 1 };
  },
  draw() {
    const el = document.getElementById('resolved'); if (!el) return;
    el.innerHTML = this.hist.map((h, i) => `<div class="resh ${i ? 'old' : ''}"><div class="t">${i ? '' : '▶ '}Resolved: ${esc(h.title)} <span style="color:var(--dim);font-weight:400">· ${esc(h.who)} · turn ${h.turn}</span></div>` +
      (i ? '' : `<div style="font-size:11px;color:var(--dim);margin-top:3px">What happened</div><ul>${h.what.map(x => `<li>${x}</li>`).join('')}</ul><div style="font-size:11px;color:var(--dim)">Why this order</div><ul class="why">${h.why.map(x => `<li>${x}</li>`).join('')}</ul>`) + '</div>').join('');
  }
};

/* ---------------------------------------------------------------- Learn panel */
const STEP_NOW = {
  UNTAP: ['Untap step', 'The active player untaps all their permanents. Nobody gets priority, so no spells can be cast. Summoning sickness is checked here: a creature can attack/tap only if you have controlled it continuously since your turn began.', '502'],
  UPKEEP: ['Upkeep', 'Players get priority for the first time. "At the beginning of your upkeep" triggers go on the stack now. Good time for instant-speed interaction before the draw.', '503'],
  DRAW: ['Draw step', 'The active player draws a card (in multiplayer, the starting player draws too), then players get priority.', '504'],
  PRECOMBAT_MAIN: ['First main phase', 'The active player may play a land (once per turn), cast sorcery-speed spells, and activate abilities. The stack must be empty and it must be your own main phase to cast creatures, sorceries, artifacts, enchantments and planeswalkers (unless they have flash).', '505'],
  BEGIN_COMBAT: ['Beginning of combat', 'Last chance to act before attackers are chosen: tapping potential attackers or blockers, removal, flash creatures.', '507'],
  DECLARE_ATTACKERS: ['Declare attackers', 'The active player chooses which untapped, non-summoning-sick creatures attack and which player (or planeswalker) each attacks. Attackers tap unless they have vigilance. Attack triggers go on the stack.', '508'],
  DECLARE_BLOCKERS: ['Declare blockers', 'Each defending player chooses blockers. One blocker blocks one attacker; several blockers may gang up on one attacker. After blocks, players get priority — this is the window for combat tricks.', '509'],
  FIRST_COMBAT_DAMAGE: ['First-strike damage', 'Only creatures with first strike or double strike deal damage in this step, before everything else. Combat damage does not use the stack.', '510'],
  COMBAT_DAMAGE: ['Combat damage', 'All remaining creatures deal damage simultaneously. Then state-based actions check: lethal damage kills creatures, and damage to a player reduces life — and for a commander, counts toward the 21-damage rule.', '510'],
  END_COMBAT: ['End of combat', '"At end of combat" triggers happen. Attacking and blocking status ends after this step.', '511'],
  POSTCOMBAT_MAIN: ['Second main phase', 'Same options as the first main phase. Players often cast creatures here so opponents had less information during combat.', '505'],
  END_TURN: ['End step', '"At the beginning of the end step" triggers. This is the last time anyone can cast instants before the turn ends.', '513'],
  CLEANUP: ['Cleanup step', 'The active player discards down to 7 cards. Then, simultaneously, all damage wears off and every "until end of turn" effect ends. Normally nobody gets priority.', '514'],
};
const LEARN = {};

LEARN.basics = () => `
<h3>The goal</h3>
<p>Magic: The Gathering Commander is a <b>free-for-all with 3 opponents</b>. You start at <b>40 life</b>. You lose if any of these happens to you (they're checked automatically — see "state-based actions"):</p>
<ul><li>Your life total is 0 or less.</li><li>You were dealt <b>21 or more combat damage by a single commander</b> over the whole game (commander damage — each commander counts separately).</li><li>You have 10 or more poison counters.</li><li>You tried to draw from an empty library.</li></ul>
<p>Last player standing wins. You can attack <i>any</i> opponent, not just the one next to you.</p>
<h3>Your deck: 100 cards and a commander</h3>
<p>You have 99 different cards (apart from basic lands) plus a <b>commander</b>, a legendary creature that starts in the <b>command zone</b> (a special area visible to everyone). You may cast your commander from there at any time you could cast it normally. Each time you've already cast it from the command zone, it costs <b>{2} more</b> (commander tax). Every card in your deck must match the commander's <b>color identity</b> (all mana symbols in its cost and rules text).</p>
<h3>The zones where a card can be</h3>
<table><tr><th>Zone</th><th>What it is</th></tr>
<tr><td>Library</td><td>Your face-down deck. Hidden from everyone.</td></tr><tr><td>Hand</td><td>Cards only you can see. Hand size maximum is 7 at end of turn.</td></tr>
<tr><td>Battlefield</td><td>Where lands, creatures and other permanents live. This is the main board in the UI.</td></tr>
<tr><td>Graveyard</td><td>Used spells and dead creatures. Public. Some cards reuse them. Click "gy N" under a player to browse.</td></tr>
<tr><td>Stack</td><td>Where spells and abilities wait to resolve. See the <b>Stack</b> tab.</td></tr>
<tr><td>Exile</td><td>Removed from the game (unless something brings it back). Click "exile N" to browse.</td></tr>
<tr><td>Command zone</td><td>Your commander when it isn't in play.</td></tr></table>
<h3>Card types</h3>
<ul><li><b>Land</b> — produces mana; you may play <b>one per turn</b> from your hand in a main phase (playing a land doesn't use the stack).</li>
<li><b>Creature</b> — can attack and block; has power/toughness (P/T). Damage equal to toughness destroys it.</li>
<li><b>Artifact / Enchantment</b> — permanents with ongoing effects. <b>Equipment</b> and <b>Auras</b> attach to creatures.</li>
<li><b>Planeswalker</b> — a permanent with loyalty counters; you may activate <i>one</i> loyalty ability per planeswalker each turn at sorcery speed. Creatures can attack them.</li>
<li><b>Instant</b> — a spell you can cast any time you have priority, even on someone else's turn. <b>Sorcery</b> — only on your main phase with an empty stack.</li></ul>
<h3>Mana</h3>
<p>Tap lands to add mana (W white, U blue, B black, R red, G green, C colorless). A cost like {2}{G}{G} needs two of any mana plus two green. Mana empties at the end of every step and phase, so use it or lose it. <b>Mana abilities don't use the stack</b>, so tapping a land can't be responded to.</p>
<h3>Reading this screen</h3>
<ul><li><b>Top bar</b>: turn order. TURN marks the active player, PRIORITY marks who may act right now. The highlighted chip under it is the current step.</li>
<li><b>Boards</b>: each player's permanents. Creatures first, lands underneath, commander first. Faded + tilted = tapped; dashed border = summoning sick; red glow = attacking.</li>
<li><b>Green/red numbers</b> on creatures: the creature's current power/toughness versus its printed numbers. Hover for why.</li>
<li><b>Right column</b>: the stack, a report on the last resolution, the layer list, and the tutor.</li>
<li><b>Hover any card</b> for its image, full rules text, rulings and live state.</li></ul>
<div class="tip">New? Press <b>? Tutorial</b> in the top bar for a guided tour of the screen, and use <b>⏸ Pause</b> / <b>⏭ Step</b> to watch any moment as long as you like.</div>`;

LEARN.turn = () => `
<h3>How a turn flows</h3>
<p>Players take turns clockwise. On <i>your</i> turn you are the <b>active player</b>; everyone else is a non-active player. A turn has five phases, some split into steps:</p>
<table><tr><th>Phase</th><th>Step</th><th>What happens</th></tr>
<tr><td rowspan=3><b>Beginning</b></td><td>Untap</td><td>Untap your permanents. <b>No priority</b> — nothing can be cast. ${R('502')}</td></tr>
<tr><td>Upkeep</td><td>Upkeep triggers. Players get priority. ${R('503')}</td></tr>
<tr><td>Draw</td><td>Draw a card (in multiplayer the starting player draws too). Priority. ${R('504')}</td></tr>
<tr><td><b>Precombat main</b></td><td>—</td><td>Play one land; cast any spell; use abilities. Sorcery-speed things only here. ${R('505')}</td></tr>
<tr><td rowspan=6><b>Combat</b></td><td>Beginning of combat</td><td>Last window before attacks.</td></tr>
<tr><td>Declare attackers</td><td>Choose attackers and who each attacks. They tap (unless vigilance). ${R('508')}</td></tr>
<tr><td>Declare blockers</td><td>Defender chooses blocks. Tricks happen after blocks. ${R('509')}</td></tr>
<tr><td>First-strike damage</td><td>Only if a first/double striker is involved. ${R('510')}</td></tr>
<tr><td>Combat damage</td><td>Everything else deals damage at once. ${R('510')}</td></tr>
<tr><td>End of combat</td><td>Cleanup of combat-only effects. ${R('511')}</td></tr>
<tr><td><b>Postcombat main</b></td><td>—</td><td>Same as precombat. A land can only be played once across both mains.</td></tr>
<tr><td rowspan=2><b>Ending</b></td><td>End step</td><td>"At the beginning of the end step" triggers. Last chance for instants. ${R('513')}</td></tr>
<tr><td>Cleanup</td><td>Discard to 7. Damage and "until end of turn" effects end <i>at the same time</i>. ${R('514')}</td></tr></table>
<h3>Priority — who can act when</h3>
<p>Whenever a step has priority, the <b>active player gets it first</b>. A player with priority may cast a spell, activate an ability, take a special action — or <b>pass</b>. After any action the active player gets priority again. Priority then goes around the table in turn order (<b>APNAP</b>: Active Player, then Non-Active Players in turn order). When <b>every player passes in a row</b> with the stack empty, the step ends; with something on the stack, the top object resolves instead and then priority restarts with the active player. ${R('117')}</p>
<div class="ex"><b>Example.</b> You cast Lightning Bolt in your main phase. You keep priority and may pass. Each opponent gets priority in turn; if all pass, the Bolt resolves. If one casts a counterspell, it goes <i>on top</i> of the Bolt, everyone gets priority again, and the counterspell resolves first.</div>
<h3>What happens between your decisions</h3>
<p>Before any player would get priority the game: (1) applies <b>state-based actions</b> repeatedly (dead creatures, players at 0 life…) and (2) puts waiting <b>triggered abilities</b> onto the stack. Only then does someone receive priority. This is why a creature dies "immediately" when it takes lethal damage, but its "dies" trigger takes a trip through the stack.</p>
<h3>Combat in detail</h3>
<ol><li><b>Attack:</b> Only untapped creatures you've controlled since your turn began can attack (haste ignores that). Attackers tap, triggers happen.</li>
<li><b>Block:</b> Flying creatures can only be blocked by flying or reach creatures. Menace needs two or more blockers. Each blocker blocks exactly one attacker.</li>
<li><b>Damage:</b> Each creature deals damage equal to its power to what it's blocking or blocked by (attackers unblocked hit the player/planeswalker). All at once; it is <b>not</b> a spell and does not use the stack.</li>
<li><b>Aftermath:</b> Damage stays on creatures until cleanup. A creature with damage ≥ toughness is destroyed (unless indestructible). Damage a commander deals to a player is tracked separately.</li></ol>
<div class="warn"><b>Common mistakes:</b> blocking after damage is too late; tapping an attacker after blockers are declared doesn't remove it from combat; you can't cast creatures during combat without flash; first strikers kill blockers before they can hit back.</div>
<p id="learn-now"></p>`;

LEARN.stack = () => `
<h3>The stack in one picture</h3>
<p>The stack is a <b>pile of things waiting to happen</b>. Newest on top. Only the top thing resolves, and only after every player has had a chance to respond. That is the whole mechanism behind "responding to a spell".</p>
<div class="ex"><b>Walkthrough.</b> You cast <i>Lightning Bolt</i> on an opponent's 2/2 → Bolt sits on the stack. The opponent responds with <i>Giant Growth</i> (+3/+3) → Giant Growth is now on top.<br>
<b>Resolution:</b> everyone passes → Giant Growth resolves first (2/2 becomes 5/5 until end of turn) → everyone passes again → Bolt resolves and deals 3 damage → the 5/5 survives.<br>
<i>The reverse order of casting is the reverse order of resolution.</i> ${R('405.5')}</div>
<h3>What goes on the stack</h3>
<ul><li><b>Spells</b> — any card you cast (not lands).</li><li><b>Activated abilities</b> — "cost: effect", like equip or "{T}: draw a card", except mana abilities.</li><li><b>Triggered abilities</b> — "When / Whenever / At…", added the next time a player would get priority.</li></ul>
<h3>What does <i>not</i> use the stack (can't be responded to)</h3>
<ul><li>Playing a land</li><li><b>Mana abilities</b> (tapping a land or mana rock for mana)</li><li>Special actions such as turning a creature face up (morph)</li><li>Combat damage, state-based actions and the turn structure itself</li><li><b>Static abilities</b> ("Creatures you control get +1/+1") and <b>replacement effects</b> ("if X would happen, instead…") — they simply apply, see Layers.</li></ul>
<h3>How casting works (in order)</h3>
<ol><li>The spell moves to the stack.</li><li>You choose modes, <b>targets</b>, how damage is divided, and the value of X.</li><li>You determine the total cost (base + additional costs + cost increases − reductions) and pay it.</li><li>Once paid, it is <i>cast</i>: "when you cast" triggers happen, and then players get priority. ${R('601.2')}</li></ol>
<h3>Resolving</h3>
<ul><li>Targets are checked again. If <b>all</b> targets are illegal, the spell does nothing ("fizzles"). If only some are, it does the rest. ${R('608.2b')}</li>
<li>An <b>ability on the stack is independent of its source</b>. Killing a creature in response doesn't stop its already-triggered ability. ${R('113.7a')}</li>
<li>A resolved instant/sorcery goes to the graveyard; a resolved permanent spell enters the battlefield (and its enter triggers go back on the stack).</li>
<li>A <b>countered</b> spell leaves the stack and goes to the graveyard without doing anything.</li></ul>
<h3>Triggers and APNAP</h3>
<p>If several abilities trigger at once, each controller puts theirs on the stack, <b>active player first</b>, then each other player in turn order. Because the stack is last-in-first-out, the <b>active player's triggers end up resolving last</b>. Within one player's triggers, that player chooses the order. ${R('603.3b')} ${R('101.4')}</p>
<h3>Stack vs layers — the key difference</h3>
<table><tr><th></th><th>Stack</th><th>Layers</th></tr>
<tr><td>Answers</td><td><b>When and in what order</b> things happen</td><td><b>What the result looks like</b> (power, types, abilities, color, controller)</td></tr>
<tr><td>Contains</td><td>Spells and abilities waiting to resolve</td><td>Continuous effects already in force (from static abilities and resolved spells)</td></tr>
<tr><td>Order rule</td><td>Last in, first out; players can respond between each</td><td>Fixed layer order 1 → 7, then timestamp (and dependency)</td></tr>
<tr><td>Can be responded to?</td><td>Yes, always</td><td>No — it's just math the game recalculates constantly</td></tr></table>
<div class="tip"><b>How they connect:</b> when a spell like Giant Growth resolves, it creates a <i>continuous effect</i> ("+3/+3 until end of turn"). From then on that effect lives in <b>layer 7c</b>. The UI shows that in the <b>Layers</b> panel the moment it starts, and in the <b>Last resolution</b> box right after the stack object leaves.</div>
<div class="warn"><b>Split second</b> prevents players from casting spells or activating abilities while it's on the stack (mana abilities and some special actions are still allowed).</div>`;

LEARN.layers = () => `
<h3>Why layers exist</h3>
<p>Dozens of effects can change the same creature at once — a lord, an aura, a "becomes a land" spell, a copy. If the result depended on casting order, many cards would be unplayable or ambiguous. Rule ${R('613')} fixes it: <b>characteristics are computed from scratch every time by applying effects in a fixed series of layers</b>.</p>
<h3>The seven layers</h3>
<table><tr><th>#</th><th>Layer</th><th>Typical effects</th></tr>
<tr><td>1</td><td>Copy effects</td><td>Clone, Mirrorweave. Defines the "copiable values" everything else starts from.</td></tr>
<tr><td>2</td><td>Control-changing</td><td>Mind Control, Threaten.</td></tr>
<tr><td>3</td><td>Text-changing</td><td>Rare: Mind Bend.</td></tr>
<tr><td>4</td><td>Type-changing</td><td>"Becomes a creature", Opalescence, Blood Moon (lands become Mountains).</td></tr>
<tr><td>5</td><td>Color-changing</td><td>Painter's Servant.</td></tr>
<tr><td>6</td><td>Ability-adding / removing</td><td>Equipment granting flying, Humility removing abilities, "loses all abilities".</td></tr>
<tr><td>7</td><td>Power / toughness</td><td><b>7a</b> characteristic-defining abilities ("*/*" equal to something). <b>7b</b> effects that <i>set</i> P/T ("becomes 1/1"). <b>7c</b> effects that <i>modify</i> P/T: +N/+N, −N/−N, and <b>counters</b> (+1/+1 and −1/−1). <b>7d</b> switching P/T.</td></tr></table>
<p>After all object layers, <b>player effects</b> (like "you have hexproof") apply.</p>
<h3>Within a layer: timestamp, then dependency</h3>
<ul><li><b>Timestamp order</b> — older effects apply first. A permanent gets a timestamp when it enters; an effect from a spell/ability gets one when it resolves. ${R('613.7')}</li>
<li><b>Dependency</b> — if applying effect B would change what effect A does or whether it applies, A must apply after B regardless of timestamps. ${R('613.8')}</li></ul>
<div class="ex"><b>Example — why order of casting doesn't matter for P/T.</b> A 2/2 bear gets "+2/+2 until end of turn", and <i>later</i> "becomes 0/1" (set P/T). Layer 7b (set) always runs before 7c (modify), so the bear is 0/1 → then +2/+2 → <b>2/3</b>, no matter which came first.</div>
<div class="ex"><b>Example — dependency.</b> Opalescence makes your enchantments into creatures (layer 4); Humility removes all abilities (layer 6) and sets creatures to 1/1 (7b). Because "which things are creatures" depends on Opalescence, the engine applies it first even if Humility is older.</div>
<h3>How this UI shows layers</h3>
<ul><li>The <b>Layers panel</b> lists every active continuous effect in the order the engine applies it, numbered 1…N, grouped by layer. A ribbon of seven chips lights the layers that have something in them.</li>
<li>When effects start or end, the layers <b>sweep</b>: they light up one after another from layer 1 to 7 so you can see the order.</li>
<li>Creature tiles show <b>printed → current</b> P/T in green (bigger) or red (smaller). Hover a creature for printed vs. current values.</li>
<li>After a resolution, the report names any layer effect that started or ended.</li></ul>
<div class="tip">Rule of thumb: <b>"set" before "add"</b>. Anything that says <i>becomes X/Y</i> happens before anything that says <i>gets +A/+B</i> — and +1/+1 counters count as "+A/+B".</div>`;

LEARN.combat = () => `
<h3>Combat keywords that change the damage step</h3>
<table><tr><th>Keyword</th><th>Meaning</th></tr>
<tr><td>Flying / Reach</td><td>Flying creatures can only be blocked by flying or reach creatures.</td></tr>
<tr><td>First strike</td><td>Deals combat damage in an extra earlier step. If it kills the other creature there, that creature deals no damage.</td></tr>
<tr><td>Double strike</td><td>Deals damage in both steps (twice the damage, and counts as first strike).</td></tr>
<tr><td>Deathtouch</td><td>Any damage it deals is lethal. With trample, 1 damage per blocker is enough, the rest goes to the defender.</td></tr>
<tr><td>Trample</td><td>When blocked, assign lethal damage to the blocker(s) and the excess to the player/planeswalker.</td></tr>
<tr><td>Lifelink</td><td>Damage dealt also gains that much life — at the same time as the damage.</td></tr>
<tr><td>Menace</td><td>Can't be blocked except by two or more creatures.</td></tr>
<tr><td>Vigilance</td><td>Doesn't tap to attack, so it can still block next turn.</td></tr>
<tr><td>Indestructible</td><td>Lethal damage and "destroy" don't kill it. A toughness of 0 or less still does (that is not destruction).</td></tr>
<tr><td>Haste</td><td>Can attack/tap the turn it comes under your control.</td></tr>
<tr><td>Protection</td><td>DEBT: can't be <b>D</b>amaged, <b>E</b>nchanted/equipped, <b>B</b>locked, or <b>T</b>argeted by the quality.</td></tr>
<tr><td>Hexproof / Ward</td><td>Can't be targeted by opponents' spells/abilities / targeting it costs extra.</td></tr></table>
<h3>Commander damage</h3>
<p>Combat damage dealt <b>by a commander</b> is tracked per player, per commander. Reach <b>21</b> from one commander and that player loses, even at high life. The UI shows it as <span class="chp danger" style="padding:0 6px">⚔ Name 7/21</span> under the damaged player.</p>
<h3>Multiplayer combat</h3>
<ul><li>Each attacker picks a defending <i>player</i> (or one of their planeswalkers) separately — you can split attacks.</li><li>Each defending player only blocks creatures attacking them.</li><li>Damage is simultaneous, so two creatures can kill each other.</li></ul>`;

LEARN.commander = () => `
<h3>Commander-specific rules</h3>
<ul><li><b>Command zone:</b> your commander starts there. You can cast it from the command zone any time you could cast it from your hand. ${R('903.8')}</li>
<li><b>Commander tax:</b> +{2} for each previous time you cast it from the command zone this game. ${R('903.8')}</li>
<li><b>Zone change replacement:</b> if your commander would go to the graveyard, exile, hand or library, <i>you may</i> put it into the command zone instead (the choice is yours — an opponent exiling it still gives you the option). ${R('903.9')}</li>
<li><b>Color identity:</b> every card in the deck may only contain colors in your commander's identity. Basic land types you can produce are limited too. ${R('903.4')}</li>
<li><b>Singleton:</b> no duplicates except basic lands.</li>
<li><b>Starting life 40</b>; <b>21 commander damage</b> from one commander ends you. ${R('903.10')}</li>
<li><b>Multiplayer:</b> players leaving the game take their permanents and spells with them; effects they controlled end; "range of influence" is unlimited in this game.</li></ul>
<h3>Political play in a pod</h3>
<p>You don't have to attack the last player to act. Threat assessment is the real game: the player with the biggest board, the most commander damage, or an engine that will win next turn is the usual target. Use the <b>⚔ chips</b> and the <b>creatures / power</b> chip under each player to size up threats.</p>`;

LEARN.deep = () => `
<h3>State-based actions (SBAs)</h3>
<p>Rules the game checks constantly, <b>before any player receives priority</b>, applying all at once, repeating until none apply, <i>then</i> putting triggers on the stack. They don't use the stack and can't be responded to. ${R('704.5')}</p>
<ul><li>A player at 0 or less life, with 10 poison counters, or who drew from an empty library loses.</li><li>A creature with toughness 0 or less goes to the graveyard (not "destroyed" — indestructible doesn't save it).</li><li>A creature with damage ≥ toughness is destroyed. A creature dealt damage by a deathtouch source is destroyed.</li>
<li><b>Legend rule:</b> if you control two or more legendary permanents with the same name, you choose one and put the others into the graveyard.</li><li>+1/+1 and −1/−1 counters on the same permanent cancel in pairs.</li>
<li>An Aura attached illegally goes to the graveyard; a planeswalker with 0 loyalty goes to the graveyard; a token in a non-battlefield zone ceases to exist.</li></ul>
<h3>Triggered abilities</h3>
<ul><li>A trigger goes on the stack the next time a player would get priority; targets are chosen then. ${R('603.3')}</li><li><b>Intervening "if"</b> ("When X, if Y, …") is checked on trigger <i>and</i> on resolution. ${R('603.4')}</li><li><b>"May"</b> choices are made on resolution.</li><li><b>Leaves-the-battlefield</b> and <b>dies</b> triggers use <i>last known information</i> — the object as it last existed on the battlefield.</li><li><b>Delayed triggers</b> ("at the beginning of the next end step") are created when the spell/ability resolves.</li></ul>
<h3>Replacement and prevention effects</h3>
<p>Effects worded "instead", "skip", "enters tapped", or "if … would …" modify an event <b>as it happens</b>; they never use the stack. If several apply, the <b>affected player or the object's controller chooses the order</b>; self-replacement effects apply first. ${R('614')} ${R('616.1')}</p>
<div class="ex">If two replacement effects both apply to a creature entering, you choose which applies first (this changes outcomes when one adds counters and another puts it in exile instead).</div>
<h3>Targeting</h3>
<ul><li>Targets are chosen as the spell/ability is put on the stack; the object is rechecked when it resolves.</li><li>"Target" is a word on the card. "Each", "all" and "choose" do not target, so hexproof/shroud/protection don't stop them.</li></ul>
<h3>Zone changes make a new object</h3>
<p>A card that changes zones becomes a <b>new object</b> with no memory of what happened to it (counters, auras, damage vanish) ${R('400.7')}. That's why flickering a creature removes damage and counters, and why an Aura's "enchant creature" falls off when the creature blinks.</p>
<h3>Costs</h3>
<ul><li>Total cost = base (or alternative) cost + additional costs + increases (commander tax) − reductions (never below 1 colored/generic minimum rules apply to generic only). ${R('601.2f')}</li><li><b>Alternative costs</b> (flashback, evoke, free spells): only one can be used on a spell.</li><li>Casting ≠ playing: "play" includes lands; "cast" doesn't.</li></ul>
<h3>Copying</h3>
<p>Copy effects take the <b>copiable values</b> — the printed values plus other copy effects — and ignore counters, P/T modifiers from other effects, and so on (layer 1). A copy of a spell on the stack is a spell but not "cast".</p>
<h3>Other things people get wrong</h3>
<ul><li>Summoning sickness checks <i>control since start of turn</i> — gaining control of a creature gives it summoning sickness.</li><li>"Destroy" ≠ "dies" ≠ "sacrifice": sacrifice ignores indestructible; "dies" means battlefield → graveyard.</li><li>You can respond to your own spell, and to a trigger of your own permanent.</li><li>"Until end of turn" effects last through cleanup damage removal on the same moment — so damage and +X/+X expire together.</li><li>Tokens exist only on the battlefield; they cease to exist in other zones (but still trigger "dies").</li><li>The active player always gets priority first, but <b>you may hold priority</b> to cast a second spell before anyone responds.</li></ul>
<h3>When someone leaves the game</h3>
<p>Their permanents leave, spells they cast are exiled, and effects from objects they controlled end. A player eliminated in multiplayer doesn't end the game for others. ${R('800.4')}</p>`;

const KW = [
  ['Flash', 'Cast it any time you could cast an instant.'], ['Haste', 'Can attack and use {T} abilities immediately.'],
  ['Flying / Reach', 'Evasion and the keyword that answers it.'], ['Trample', 'Excess combat damage goes to the player.'],
  ['Vigilance', 'Attacking doesn\'t tap it.'], ['Deathtouch', 'Any damage it deals is lethal.'], ['Lifelink', 'Damage dealt gains you that much life.'],
  ['First strike / Double strike', 'Damage in the first step / both steps.'], ['Menace', 'Needs two or more blockers.'],
  ['Hexproof / Shroud / Ward', 'Targeting restrictions (ward taxes it).'], ['Indestructible', 'Survives destroy and lethal damage.'],
  ['Protection', 'Can\'t be DEBT-ed by the quality.'], ['Defender', 'Can\'t attack.'], ['Prowess', '+1/+1 until end of turn whenever you cast a noncreature spell.'],
  ['Equip', 'Pay the cost (sorcery speed) to attach an Equipment to your creature.'], ['Kicker', 'Optional additional cost for a better spell.'],
  ['Flashback', 'Cast from the graveyard for its flashback cost, then exile it.'], ['Cycling', 'Pay and discard to draw a card.'],
  ['Cascade', 'On cast, exile cards from the top until a cheaper nonland card; cast it free.'], ['Storm', 'Copy the spell for each spell cast earlier this turn.'],
  ['Convoke', 'Tap creatures to help pay.'], ['Undying / Persist', 'Returns with a counter when it dies without one.'],
  ['Landfall', 'Ability word: triggers whenever a land enters under your control.'], ['Partner', 'Two commanders allowed together.'],
  ['Infect / Poison', 'Damage as −1/−1 counters (creatures) or poison counters (players); 10 poison loses.'],
];
LEARN.keywords = () => `<h3>Keyword quick reference</h3><table>${KW.map(k => `<tr><td><b>${k[0]}</b></td><td>${k[1]}</td></tr>`).join('')}</table>
<div class="tip">Not listed? Hover the card for its rules text and rulings, or use <b>Rules search</b> to look up the keyword in the Comprehensive Rules (700-series).</div>`;

LEARN.rules = () => `<h3>Comprehensive Rules search</h3><p>The full rulebook (~3000 rules) is stored locally. Search by words (<i>"trample deathtouch"</i>, <i>"state-based"</i>) or by rule number (<i>613</i>, <i>702.19</i>).</p>
<input class="q" id="crq" placeholder="Search rules…" autocomplete="off"><div id="crout" style="margin-top:8px"></div>`;

LEARN.now = () => `<h3>Right now in this game</h3><div id="nowbody"></div>`;

LEARN.mana = () => `
<h3>What mana is</h3><p>Mana is what you pay for spells and abilities with. It mostly comes from <b>lands</b>. There are five colors — <i class="pip pW">W</i> white (Plains), <i class="pip pU">U</i> blue (Island), <i class="pip pB">B</i> black (Swamp), <i class="pip pR">R</i> red (Mountain), <i class="pip pG">G</i> green (Forest) — plus <i class="pip pC">C</i> colorless.</p>
<h3>How you get it, step by step</h3><ol><li>In your main phase play <b>one</b> land from your hand (free).</li><li><b>Tap</b> a land to add its mana to your <b>mana pool</b>. At the live table the engine taps for you when you cast something.</li><li>Pay the spell's cost from the pool.</li><li>Your lands stay tapped until your next <b>untap step</b>, then they are all ready again.</li></ol>
<h3>Accumulating mana</h3><p>Mana does <b>not</b> save up: unused pool mana vanishes at the end of each step. What accumulates is your <b>sources</b>. Turn 1: one land, 1 mana. Turn 2: two lands, 2 mana every turn. Turn 5: 5 mana, if you didn't miss a land drop. Artifacts like Sol Ring and creatures that "{T}: Add" mana are extra sources (a creature must not be summoning sick).</p>
<h3>Reading a cost</h3><div class="ex"><i class="pip pN">3</i><i class="pip pW">W</i><i class="pip pW">W</i> means five mana in total: two must be white, the other three can be any color. <b>Mana value</b> is that total (5). <i class="pip pX">X</i> means you choose the amount. A hybrid symbol like W/U can be paid with either.</div>
<h3>Why can't I cast this?</h3><ul><li><b>Timing</b>: not your turn, not a main phase, or something is on the stack (only instants and flash work then).</li><li><b>Amount</b>: not enough untapped sources.</li><li><b>Color</b>: enough mana, wrong color.</li><li><b>No legal target</b>, or another card's effect forbids it.</li></ul><p>Each card in your hand shows which of these applies; hover for the checklist.</p>
<h3>Color identity</h3><p>Your commander's color identity is every mana symbol in its cost <i>and</i> rules text. Every card in your deck must fit inside it. Colorless cards fit any deck. A card that costs only {2} but says "Add {W}{B}" counts as white and black. ${R('903.4')}</p>`;
LEARN.formats = () => `
<h3>Commander vs. other ways to play</h3>
<table><tr><th></th><th>Commander</th><th>Standard / Modern (60-card)</th><th>Draft / Sealed (limited)</th></tr>
<tr><td>Players</td><td>Usually 4, free-for-all</td><td>2</td><td>2 per match</td></tr>
<tr><td>Starting life</td><td><b>40</b></td><td>20</td><td>20</td></tr>
<tr><td>Deck</td><td><b>Exactly 100</b>, commander included</td><td>At least 60 + up to 15 sideboard</td><td>At least 40</td></tr>
<tr><td>Copies</td><td><b>1 of each</b> (except basic lands)</td><td>Up to 4</td><td>Any number you open</td></tr>
<tr><td>Color limit</td><td><b>Commander's color identity</b></td><td>None</td><td>None</td></tr>
<tr><td>Extra loss rule</td><td><b>21 combat damage from one commander</b></td><td>—</td><td>—</td></tr>
<tr><td>First mulligan</td><td><b>Free</b> (multiplayer)</td><td>Not free</td><td>Not free</td></tr>
<tr><td>First player draws?</td><td><b>Yes</b></td><td>No (two-player)</td><td>No</td></tr></table>
<h3>Commander damage, precisely</h3><ul><li>Only <b>combat</b> damage counts; a commander's ability that deals damage does not.</li><li>It is tracked <b>per commander</b>: 11 from one and 10 from another does not eliminate you.</li><li>It follows the card: dying and being recast does not reset the count.</li><li>21 or more means you lose, whatever your life total. Life gain does not undo it. ${R('903.10a')}</li><li>A stolen commander is still a commander; damage it deals counts under its name.</li></ul>
<h3>When your commander leaves the battlefield</h3><ul><li><b>Graveyard or exile:</b> it goes there first (so "dies" triggers happen), then you may move it to the command zone. ${R('903.9a')}</li><li><b>Hand or library:</b> you may send it to the command zone instead. ${R('903.9b')}</li><li>Tax counts only casts from the command zone, not casts from your hand.</li></ul>
<h3>Variations on the commander</h3><ul><li><b>Partner</b> (and "Partner with", "Friends forever", "Choose a Background", "Doctor's companion"): two commanders; the deck is still 100 and each has its own tax and damage count. ${R('702.124a')}</li><li>Color identity ignores reminder text and includes both faces of a double-faced card. ${R('903.4c')}</li></ul>
<h3>Table mechanics you will meet</h3><ul><li><b>Monarch:</b> draw an extra card at your end step; whoever deals combat damage to the monarch takes the title. ${R('726.2')}</li><li><b>Initiative:</b> venture into the Undercity dungeon when you take it and at your upkeep.</li><li><b>Leaving the game:</b> a defeated player's cards all leave, and effects that gave them control end. ${R('800.4a')}</li></ul>
<h3>Banned list and brackets</h3><p>Some cards are banned (for example Black Lotus, the original Moxen, Mana Crypt, Dockside Extortionist). The <b>Decks</b> tab checks each list against the local card data. Wizards also has an optional five-level <b>Bracket</b> system to match decks before a game: 1 Exhibition and 2 Core use no "Game Changers" cards, 3 Upgraded up to three, 4 Optimized and 5 cEDH any number. This app does not carry the Game Changers list, so it does not rate brackets. Ban and bracket updates change: check magic.wizards.com for the latest (a Commander update was announced for December 14, 2026).</p>
<div class="tip">Before a real game, say what your deck does and how strong it is. Agreeing that up front ("rule zero") is part of the format.</div>`;
LEARN.tapping = () => `
<h3>Tapping and untapping</h3><p><b>Tapping</b> means turning a card sideways to show it has been used. <b>Untapping</b> turns it upright so it can be used again. On this table a tapped card is tilted, dimmed and labelled TAPPED.</p>
<h3>What taps things</h3><ul><li><b>Making mana:</b> a land (or mana artifact) taps and puts mana in your pool.</li><li><b>Attacking:</b> an attacking creature taps, unless it has <b>vigilance</b>.</li><li><b>Costs with the tap symbol</b> {T}: "{T}: do something" can only be paid while untapped.</li><li><b>Effects:</b> some spells tap permanents, and some permanents enter the battlefield tapped.</li></ul>
<h3>What being tapped stops</h3><ul><li>A tapped creature <b>cannot attack or block</b>.</li><li>A tapped permanent cannot pay a {T} cost again.</li><li>Its other abilities still work: tapped is not switched off.</li></ul>
<h3>When you untap</h3><p>At the start of <b>your</b> turn, in your untap step, all your permanents untap. Not at the end of the turn, and not on opponents' turns (unless a card says so). ${R('502.3')}</p>
<h3>Summoning sickness</h3><p>A creature that just came under your control cannot attack or use {T} abilities until your next turn, unless it has <b>haste</b>. It can still block. ${R('302.6')}</p>
<div class="tip">Strategy: what you tap now is unavailable on opponents' turns. Keep lands untapped for instants and creatures untapped to block.</div>
<p>In this game the engine taps your lands for you when you pay for something. Practice tapping them yourself in the Hands-on lesson.</p>`;
const TABS = [['now', 'Right now'], ['basics', 'The basics'], ['tapping', 'Tap & untap'], ['mana', 'Mana & colors'], ['turn', 'Turn by turn'], ['stack', 'Stack'], ['layers', 'Layers'], ['combat', 'Combat'], ['commander', 'Commander'], ['formats', 'Commander vs other formats'], ['deep', 'Deeper rules'], ['keywords', 'Keywords'], ['rules', 'Rules search']];
let curTab = 'basics';
const Learn = window.Learn = {
  open(tab) {
    curTab = tab || curTab; document.getElementById('learn').style.display = 'flex'; this.render();
  },
  close() { document.getElementById('learn').style.display = 'none'; },
  render() {
    document.getElementById('ltabs').innerHTML = TABS.map(t => `<button class="tab ${t[0] === curTab ? 'on' : ''}" data-t="${t[0]}">${t[1]}</button>`).join('');
    const b = document.getElementById('lbody'); b.innerHTML = LEARN[curTab](); b.scrollTop = 0;
    if (curTab === 'rules') { const q = document.getElementById('crq'); let tm; q.oninput = () => { clearTimeout(tm); tm = setTimeout(() => this.search(q.value), 200); }; if (this._pending) { q.value = this._pending; this.search(this._pending); this._pending = null; } else q.focus(); }
    this.live();
  },
  async search(q) {
    const out = document.getElementById('crout'); if (!out) return;
    if (!q.trim()) { out.innerHTML = ''; return; }
    const r = await (await fetch('/rules?q=' + encodeURIComponent(q))).json();
    out.innerHTML = r.rules.length ? r.rules.map(x => `<div class="crr"><b>${x.rule}</b> ${esc(x.text)}</div>`).join('') : '<span style="color:var(--dim)">No matching rules.</span>';
  },
  openRule(n) { this._pending = n; curTab = 'rules'; this.open('rules'); },
  live() {
    if (document.getElementById('learn').style.display !== 'flex') return;
    const s = typeof cur !== 'undefined' ? cur : null;
    const nb = document.getElementById('nowbody'), ln = document.getElementById('learn-now');
    if (!s) { if (nb) nb.textContent = 'No game running yet.'; return; }
    const info = STEP_NOW[s.step] || [s.step, '', ''];
    const act = s.players.find(p => p.id === s.active), pri = s.players.find(p => p.id === s.priority);
    const html = `<div class="live"><b>Turn ${s.turn} — ${esc(act ? act.name : '?')}'s ${esc(info[0])}</b><p>${esc(info[1])} ${info[2] ? R(info[2]) : ''}</p>
      <p><b>${esc(pri ? pri.name : '?')}</b> has priority.</p></div>
      <div class="live"><b>Stack:</b> ${s.stack.length ? '<ol>' + s.stack.map((o, i) => `<li>${i === 0 ? '<b>resolves next</b> — ' : ''}${esc(o.name)} <span style="color:var(--dim)">(${o.kind}, ${esc(nameOf(o.ctrl))})</span></li>`).join('') + '</ol>Players may respond before the top resolves. Resolution goes top → bottom.' : 'empty. If everyone passes now, the step ends.'}</div>
      <div class="live"><b>Layers active:</b> ${s.layers.length ? s.layers.length + ' continuous effect(s) are modifying the board right now — see the numbered Layers panel.' : 'none — all objects show their printed values.'}</div>
      <div class="live"><b>Who to watch:</b> ${s.players.filter(p => !p.lost).map(p => { const cr = s.battlefield.filter(x => x.ctrl === p.id && /Creature/.test(x.types)); const pw = cr.reduce((a, x) => a + (parseInt((x.pt || '0').split('/')[0]) || 0), 0); const cd = Object.entries((p.extra || {}).cmdrDmg || {}).map(([k, v]) => `${k.split(',')[0]} ${v}/21`).join(', '); return `<div>${esc(p.name)}: ♥${p.life}, ${cr.length} creatures (${pw} power), hand ${p.handN}${cd ? ', took commander damage: ' + esc(cd) : ''}</div>`; }).join('')}</div>`;
    if (nb) nb.innerHTML = html;
    if (ln) ln.innerHTML = `<div class="live"><b>Right now:</b> ${esc(info[0])} — ${esc(info[1])}</div>`;
  }
};

/* ---------------------------------------------------------------- guided tutorial */
const TUT = [
  ['#order', 'Turn order', 'The seats, in play order, clockwise. <b>TURN</b> marks whose turn it is, <b>PRIORITY</b> marks who may act this instant. The ⚔ line shows commander damage taken (21 from a single commander eliminates a player).'],
  ['#phase', 'Phases and steps', 'Every turn walks left to right through these steps. The lit chip is where the game is. Players only get to cast things at steps with priority. Untap and (usually) Cleanup have none.'],
  ['#boards', 'The battlefield', 'Each player\'s permanents. Hover any card for its full image, rules text, rulings and live state. Click “gy” or “exile” in a header to browse those zones. Tilted = tapped, dashed = summoning sick, red glow = attacking.'],
  ['#hand', 'Your hand', 'Cards only the viewing seat can see. When you play, you choose them here and answer the prompts in the decision panel (on the right, or below on a phone).'],
  ['#manabar', 'Your mana and what you can do', 'Bright pips are mana you can spend right now; faded ones are used until your next untap. It also shows your land drop, your commander’s cost and tax, and your color identity. The <b>Right now</b> line says exactly what you can do. Every card in your hand carries a green ✔ or a red ✘ with the reason; hover it for the full checklist.'],
  ['#stackbox', 'The stack', 'Spells and abilities waiting to resolve — <b>newest on top, top resolves first</b>. Each entry shows who controls it, what it does and its targets. The top one is expanded with its card image.'],
  ['#resbox', 'Resolution report', 'After each object leaves the stack the game <b>pauses a few seconds</b> and this box says <b>what happened</b> (permanents that entered or left, life, P/T changes) and <b>why</b> it resolved in that order, citing the rule. Cards that changed flash gold.'],
  ['#layerbox', 'Layers', 'The continuous effects shaping the board, numbered in the order the engine applies them: layer 1 (copy) → 7 (power/toughness), ties broken by timestamp. When effects start or end they sweep through the layers in order.'],
  ['#tutor', 'Tutor', 'If you are stuck, press <b>ask</b>. It explains the current step, what the stack means and some ideas — it never plays for you.'],
  ['#ctl', 'Playback controls', '<b>Speed</b> sets seconds per step (and the game genuinely waits — it won\'t run ahead). <b>Pause</b>/<b>Step</b> let you freeze and advance one event. <b>Pause at resolutions</b> controls the extra hold. <b>Opponents / New game</b> chooses decks and AI skill for each seat.'],
  ['#learnbtn', 'Learn panel', 'Everything about the game: basics, turn by turn, the stack, layers, combat, commander rules, deeper mechanics, keywords and a searchable Comprehensive Rules. The <b>Right now</b> tab explains the exact moment you are looking at.'],
];
let tutI = 0;
const Tut = window.Tut = {
  start() { tutI = 0; document.getElementById('tutov').style.display = 'block'; this.show(); },
  stop() { if (window.hordeTour) hordeTour(''); document.getElementById('tutov').style.display = 'none'; try { localStorage.setItem('horde_tut', '1'); } catch (e) { } },
  show() {
    const s = TUT[tutI], at = window.hordeTour && hordeTour(s[0]);   // phones open the tab or menu that holds it
    const el = document.querySelector(at || s[0]);
    const sp = document.getElementById('tutspot'), bx = document.getElementById('tutbox');
    if (!el) { if (tutI < TUT.length - 1) { tutI++; this.show(); } else this.stop(); return; }
    el.scrollIntoView({ block: 'nearest' });
    const r = el.getBoundingClientRect();
    sp.style.left = (r.left - 4) + 'px'; sp.style.top = (r.top - 4) + 'px'; sp.style.width = (r.width + 8) + 'px'; sp.style.height = (r.height + 8) + 'px';
    bx.innerHTML = `<h4>${s[1]}</h4><div>${s[2]}</div><div class="nav"><button class="go alt sm" id="tprev" ${tutI ? '' : 'disabled'}>Back</button><button class="go sm" id="tnext">${tutI === TUT.length - 1 ? 'Done' : 'Next'}</button><button class="go alt sm" id="tskip">Skip</button><span>${tutI + 1} / ${TUT.length}</span></div>`;
    const bh = bx.offsetHeight || 170;
    let x = r.right + 14, y = r.top; if (x + 350 > innerWidth) x = Math.max(8, r.left - 354); if (x < 8) x = 8;
    if (r.width > innerWidth * .6) { x = Math.max(8, innerWidth / 2 - 170); y = r.bottom + 12; }
    if (y + bh > innerHeight) y = Math.max(8, innerHeight - bh - 8);
    bx.style.left = x + 'px'; bx.style.top = y + 'px';
    document.getElementById('tnext').onclick = () => { if (tutI < TUT.length - 1) { tutI++; this.show(); } else this.stop(); };
    document.getElementById('tprev').onclick = () => { if (tutI) { tutI--; this.show(); } };
    document.getElementById('tskip').onclick = () => this.stop();
  }
};

/* ---------------------------------------------------------------- opponent / new game setup */
const SKILLS = [[1, 'Quick — about 3 s thinking'], [2, 'Casual — about 6 s'], [3, 'Normal — about 9 s'], [5, 'Careful — about 15 s, deeper search'], [7, 'Thoughtful — about 21 s, deeper search'], [10, 'Deep — about 30 s, deepest search']];
const Setup = window.Setup = {
  decks: [], cfg: null,
  async open() {
    const r = await (await fetch('/config')).json(); this.decks = r.decks; this.cfg = r.cfg;
    document.getElementById('setup').style.display = 'flex'; this.render();
  },
  close() { document.getElementById('setup').style.display = 'none'; },
  render() {
    const c = this.cfg;
    const deckSel = (i, v) => `<select data-d="${i}"><option value="random" ${v === 'random' ? 'selected' : ''}>🎲 random</option>${this.decks.map(d => `<option value="${d.id}" ${v === d.id ? 'selected' : ''}>${d.id.replace(/_/g, ' ')} — ${esc(d.commander)}</option>`).join('')}</select>`;
    const skSel = (i, v) => `<select data-s="${i}">${SKILLS.map(s => `<option value="${s[0]}" ${+v === s[0] ? 'selected' : ''}>${s[1]}</option>`).join('')}</select>`;
    document.getElementById('sbody').innerHTML = `
      <p style="color:var(--dim);margin-top:0">Pick the deck and thinking depth for every seat. Higher skill makes the AI search deeper but think longer. Changes apply to the next game.</p>
      <label><input type="checkbox" id="shuman" ${c.human ? 'checked' : ''}> I want to play seat 1 myself (otherwise four AIs play and you watch)</label>
      ${c.human ? '' : `<label style="display:block"><input type="checkbox" id="sloop" ${c.loop ? 'checked' : ''}> Keep going: start the next game automatically and keep score</label>`}
      ${c.seats.map((s, i) => `<div class="seatrow"><b>${i === 0 && c.human ? 'You' : 'Seat ' + (i + 1)}</b>${deckSel(i, s.deck)}${i === 0 && c.human ? '<span style="color:var(--dim)">you decide</span>' : skSel(i, s.skill)}</div>`).join('')}
      <div class="seatrow"><b>Life</b><select id="slife">${[20, 30, 40, 50].map(l => `<option ${+c.life === l ? 'selected' : ''}>${l}</option>`).join('')}</select><span style="color:var(--dim)">starting life (40 is standard)</span></div>
      <div style="margin-top:12px"><button class="go" id="sgo">Start game</button><button class="go alt" id="sshuf">Randomize all decks</button><button class="go alt" id="sclose">Cancel</button></div>`;
    const body = document.getElementById('sbody');
    body.querySelectorAll('select[data-d]').forEach(e => e.onchange = () => { c.seats[+e.dataset.d].deck = e.value; });
    body.querySelectorAll('select[data-s]').forEach(e => e.onchange = () => { c.seats[+e.dataset.s].skill = +e.value; });
    document.getElementById('shuman').onchange = e => { c.human = e.target.checked; this.render(); };
    const lp = document.getElementById('sloop'); if (lp) lp.onchange = e => { c.loop = e.target.checked; };
    document.getElementById('slife').onchange = e => { c.life = +e.target.value; };
    document.getElementById('sshuf').onclick = () => { c.seats.forEach(s => s.deck = 'random'); this.render(); };
    document.getElementById('sclose').onclick = () => this.close();
    document.getElementById('sgo').onclick = async () => { await fetch('/restart', { method: 'POST', body: JSON.stringify({ cfg: c }) }); location.reload(); };
  }
};

/* ---------------------------------------------------------------- wiring */
document.body.insertAdjacentHTML('beforeend', `
<div id="learn"><div class="win"><div class="whead"><h2>📖 Learn Magic: The Gathering — Commander</h2><button class="go alt sm" id="lclose">Close</button></div><div class="tabs" id="ltabs"></div><div class="wbody" id="lbody"></div></div></div>
<div id="setup"><div class="win"><div class="whead"><h2>Opponents &amp; new game</h2><button class="go alt sm" id="sx">Close</button></div><div class="wbody" id="sbody"></div></div></div>
<div id="tutov"><div id="tutspot"></div><div id="tutbox"></div></div>`);
document.getElementById('lclose').onclick = () => Learn.close();
document.getElementById('sx').onclick = () => Setup.close();
document.getElementById('learn').onclick = e => { if (e.target.id === 'learn') Learn.close(); };
document.getElementById('setup').onclick = e => { if (e.target.id === 'setup') Setup.close(); };
document.getElementById('learnbtn').onclick = () => Learn.open();
document.getElementById('tutbtn').onclick = () => Tut.start();
document.getElementById('setupbtn').onclick = () => Setup.open();
document.getElementById('ltabs').onclick = e => { const t = e.target.closest('.tab'); if (t) { curTab = t.dataset.t; Learn.render(); } };
document.addEventListener('click', e => { const r = e.target.closest && e.target.closest('.rl'); if (r) Learn.openRule(r.dataset.r); });
document.addEventListener('keydown', e => { if (e.key === 'Escape') { Learn.close(); Setup.close(); Tut.stop(); } });
// first visit: offer the tour once the first state has arrived
try { if (!localStorage.getItem('horde_tut')) { let n = 0; const w = setInterval(() => { if (typeof cur !== 'undefined' && cur || ++n > 80) { clearInterval(w); if (cur) setTimeout(() => window.Lesson ? Lesson.offer() : Tut.start(), 600); } }, 250); } } catch (e) { }
})();
