/* Coach: sits beside the human player, explains each card and decision, lets some mistakes happen
   and then says "hey wait" — judging the human with the same checklist applied to every seat.
   Loaded after the main script and learn.js (uses cur, prev, pendingAsk, nameOf, info, infoCache, pips, queue). */
(function () {
const $ = id => document.getElementById(id);
const esc = t => String(t == null ? '' : t).replace(/[&<>]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;' }[c]));
const LS = (k, v) => { try { if (v === undefined) return localStorage.getItem(k); localStorage.setItem(k, v); } catch (e) { } return null; };
const KWH = { flying: 'only flying/reach creatures can block it', reach: 'can block flyers', vigilance: "doesn't tap to attack", haste: 'can attack the turn it arrives', trample: 'excess combat damage hits the player', deathtouch: 'any damage it deals is lethal', lifelink: 'damage dealt gains life', 'first strike': 'deals damage before normal creatures', 'double strike': 'deals damage twice', menace: 'needs two blockers', hexproof: "opponents can't target it", indestructible: 'survives damage and destroy effects', flash: 'can be cast at instant speed', defender: "can't attack", ward: 'targeting it costs extra', prowess: '+1/+1 when you cast a noncreature spell' };
const BASIC = { Plains: 'W', Island: 'U', Swamp: 'B', Mountain: 'R', Forest: 'G' };

const css = `
#coachbox{background:linear-gradient(180deg,#1a1648,#100c30);border-bottom:1px solid #e3b96055}
#coachbox h2{display:flex;align-items:center;gap:6px}
#cbody{font-size:12.5px;line-height:1.5}#cbody .head{font-weight:700;color:var(--gold2);margin-bottom:4px}
#cbody ul{margin:4px 0 4px 16px;padding:0}#cbody li{margin:3px 0}
#cbody .ok{color:#7be0a6}#cbody .no{color:#ff9a8f}#cbody .mid{color:#ffcf70}
.cbtns{display:flex;gap:6px;align-items:center;margin-top:8px;flex-wrap:wrap}.cbtns select{background:#0e0b26;color:var(--ink);border:1px solid #e3b96044;border-radius:6px;font-size:11px;padding:2px 4px}
#cbody details{margin-top:6px}#cbody summary{cursor:pointer;color:var(--dim);font-size:11px}
.hc{border-top:1px solid #ffffff10;padding:3px 0;font-size:11.5px}.hc small{color:#a9a3d6;display:block}
.cnote{margin-top:6px;border-top:1px solid #e3b96044;padding-top:5px;font-size:11.5px;color:#ffe9b0;white-space:normal}
.card.coach-ok{box-shadow:0 0 0 2px #7be0a6,0 0 16px #7be0a699}.card.coach-land{box-shadow:0 0 0 2px #e3b960,0 0 18px #e3b960aa}.card.coach-no{opacity:.5;filter:saturate(.45)}
#hey{position:fixed;inset:0;background:#000b;z-index:55;display:none;align-items:center;justify-content:center}
#hey .win{width:min(640px,94vw);max-height:86vh;overflow:auto;background:linear-gradient(180deg,#2a1d12,#150f0a);border:1px solid #e3b960;border-radius:14px;padding:16px 20px;box-shadow:0 0 50px #e3b96055}
#hey h3{margin:0 0 8px;font-family:var(--serif);font-size:19px;color:var(--gold2);letter-spacing:.06em}
#hey .iss{margin:10px 0;padding:8px 12px;border-left:4px solid #ffcf70;background:#00000044;border-radius:0 8px 8px 0}
#hey .iss.s3{border-color:#ff7a68}#hey .iss.s1{border-color:#8fb8ff}
#hey .iss b{color:var(--gold2)}#hey .row{display:grid;grid-template-columns:104px 1fr;gap:6px}#hey .lbl{color:#c9b98a;font-size:11px;text-transform:uppercase;letter-spacing:.08em}
#hey .row{margin:3px 0;font-size:13px}.good{color:#7be0a6}
#hey .btns{margin-top:12px;display:flex;gap:8px;flex-wrap:wrap}
.whybtn{background:transparent;border:0;color:#9fc0ff;cursor:pointer;font-size:11px;padding:2px 4px;text-decoration:underline}
.whybox{background:#0006;border-left:3px solid #9fc0ff;border-radius:0 8px 8px 0;padding:6px 9px;margin:2px 0 8px;font-size:12px;line-height:1.45;width:100%;box-sizing:border-box;text-align:left}
.whybox ul{margin:2px 0 4px 16px;padding:0}.whybox .ok{color:#7be0a6}.whybox .no{color:#ff9a8f}.whybox .mid{color:#ffcf70}
#unavail{margin-top:8px;font-size:12px;color:var(--dim)}#unavail .uh{font-size:11px;text-transform:uppercase;letter-spacing:.08em}#unavail summary{cursor:pointer;padding:2px 0}
`;
const st = document.createElement('style'); st.textContent = css; document.head.appendChild(st);

/* ---------------------------------------------------------------- board facts */
const myP = s => s.players.find(p => p.id === s.viewer);
const isLand = c => /Land/.test(c.types || '') && !/Creature/.test(c.types || '');
const isCreature = c => /Creature/.test(c.types || '');
const instantSpeed = c => /Instant/.test(c.types || '') || /\bFlash\b/i.test(c.text || '');
const ptOf = c => { const m = /(-?\d+)\/(-?\d+)/.exec(c.pt || ''); return m ? [+m[1], +m[2]] : [0, 0]; };
const hasKw = (c, k) => new RegExp('\\b' + k + '\\b', 'i').test((c.kw || '') + ' ' + (c.text || '').slice(0, 160));
const foes = s => s.players.filter(p => p.id !== s.viewer && !p.lost);
const creaturesOf = (s, id, untappedOnly) => s.battlefield.filter(x => x.ctrl === id && isCreature(x) && (!untappedOnly || !x.tapped));

function landColors(l) {
  const subs = (l.sub || '').split(/,\s*/).map(x => BASIC[x]).filter(Boolean).join('');
  if (subs) return subs;
  const i = Coach.oc[l.name];
  if (!i) { Coach.want(l.name); return 'WUBRGC'; }
  const t = i.text || '';
  if (/any color/i.test(t)) return 'WUBRG';
  const m = [...t.matchAll(/Add ((?:\{[WUBRGC]\}(?:,? (?:or )?)?)+)/g)].map(x => x[1]).join('');
  return [...new Set([...m.matchAll(/\{([WUBRGC])\}/g)].map(x => x[1]))].join('') || (/\{T\}/.test(t) && /Add/.test(t) ? 'C' : '');
}
function pool(s) {
  const lands = s.battlefield.filter(x => x.ctrl === s.viewer && isLand(x) && !x.tapped);
  return { n: lands.length, src: lands.map(landColors).filter(Boolean) };
}
function canPay(cost, srcs, mv) {
  const toks = [...String(cost || '').matchAll(/\{([^}]+)\}/g)].map(m => m[1]);
  let generic = 0; const col = [];
  toks.forEach(t => { if (/^\d+$/.test(t)) generic += +t; else if (t === 'X') { } else if (t.includes('/')) col.push(t.split('/').filter(x => 'WUBRGC'.includes(x))); else col.push([t]); });
  const avail = srcs.map(x => x.split('')), used = avail.map(() => false);
  col.sort((a, b) => a.length - b.length);
  for (const opts of col) {
    let best = -1, bl = 99;
    avail.forEach((a, i) => { if (!used[i] && a.some(c => opts.includes(c)) && a.length < bl) { best = i; bl = a.length; } });
    if (best < 0) return { ok: false, why: !srcs.length ? 'you have no untapped lands yet' : `needs ${opts.map(o => '{' + o + '}').join('/')} mana and none of your untapped lands makes it` };
    used[best] = true;
  }
  if (!srcs.length && toks.length) return { ok: false, why: 'you have no untapped lands yet' };
  const left = used.filter(u => !u).length;
  if (left < generic) return { ok: false, why: `costs ${mv == null ? toks.length : mv} but you only have ${srcs.length} untapped land${srcs.length === 1 ? '' : 's'}` };
  return { ok: true };
}
const castInfo = (s, c) => isLand(c) ? { ok: false, land: true } : canPay(c.cost || '', pool(s).src, c.mv);

function kwLine(c) {
  const out = [];
  Object.keys(KWH).forEach(k => { if (hasKw(c, k)) out.push(`${k[0].toUpperCase() + k.slice(1)} (${KWH[k]})`); });
  return out.slice(0, 4).join('; ');
}
function roleLine(c) {
  const i = Coach.oc[c.name]; const text = ((i && i.text) || c.text || '').replace(/\([^)]*\)/g, '').split('\n').filter(Boolean)[0] || '';
  if (isLand(c)) return 'Land — gives you mana. One land per turn.';
  if (isCreature(c)) return `${c.pt || ''} creature. ${kwLine(c)}${kwLine(c) ? '. ' : ''}${text.slice(0, 120)}`;
  if (/Instant/.test(c.types)) return 'Instant — any time you have priority. ' + text.slice(0, 130);
  if (/Sorcery/.test(c.types)) return 'Sorcery — your main phase, empty stack. ' + text.slice(0, 130);
  if (/Planeswalker/.test(c.types)) return 'Planeswalker — one loyalty ability per turn. ' + text.slice(0, 110);
  return (c.types || '') + '. ' + text.slice(0, 130);
}
function bestCombo(cards, avail) {
  let best = [], bv = -1; const n = Math.min(cards.length, 9);
  for (let m = 1; m < (1 << n); m++) {
    let v = 0, sel = [];
    for (let i = 0; i < n; i++) if (m & (1 << i)) { v += cards[i].mv || 0; sel.push(cards[i]); }
    if (v <= avail && (v > bv || (v === bv && sel.length > best.length))) { bv = v; best = sel; }
  }
  return best;
}

/* attack evaluation shared by the human judge and the table-wide audit */
function attackRisk(s, x, defId) {
  let blockers = creaturesOf(s, defId, true);
  if (hasKw(x, 'flying')) blockers = blockers.filter(b => hasKw(b, 'flying') || hasKw(b, 'reach'));
  if (!blockers.length) return { kind: 'free' };
  const [xp, xt] = ptOf(x); let trade = null;
  for (const b of blockers) {
    const [bp, bt] = ptOf(b);
    const bKills = bp >= xt || hasKw(b, 'deathtouch'), xKills = xp >= bt || hasKw(x, 'deathtouch');
    if (bKills && !xKills) return { kind: 'loss', by: b };
    if (bKills && xKills) trade = trade || b;
  }
  return trade ? { kind: 'trade', by: trade } : { kind: 'safe' };
}
const nm = c => `${c.name} ${c.pt || ''}`.trim();

/* ---------------------------------------------------------------- advice (what the coach says) */
function adviseCore(a, s) {
  const me = myP(s); const hand = me.hand; const L = [], rec = new Set(), glow = { ok: new Set(), land: new Set(), no: new Set() }; let head = '';
  const own = s.active === s.viewer, main = /MAIN/.test(s.step), stackEmpty = !s.stack.length;
  const byName = n => hand.find(c => c.name === n) || (me.command || []).find(c => c.name === n);
  if (a.kind === 'priority') {
    const opts = a.options.map(o => { const n = o.label.split(' — ')[0]; return { o, n, play: /— Play /.test(o.label), card: byName(n) }; });
    const pl = pool(s);
    if (own && main && stackEmpty) {
      head = `Your ${s.step === 'PRECOMBAT_MAIN' ? 'first' : 'second'} main phase — you have ${pl.n} untapped land${pl.n === 1 ? '' : 's'}.`;
      const dropAvail = me.extra && me.extra.lands < me.extra.landMax;
      const landOpts = opts.filter(x => x.play);
      let bonus = 0;
      if (dropAvail && landOpts.length) {
        // pick the land whose colour the hand needs most
        const need = {}; hand.filter(c => !isLand(c)).forEach(c => (String(c.cost).match(/\{([WUBRG])\}/g) || []).forEach(t => { need[t[1]] = (need[t[1]] || 0) + 1; }));
        const have = {}; pl.src.forEach(x => x.split('').forEach(c => { have[c] = (have[c] || 0) + 1; }));
        let pick = landOpts[0], score = -1;
        landOpts.forEach(x => { const c = BASIC[x.n]; const sc = c ? (need[c] || 0) * 3 - (have[c] || 0) : 0; if (sc > score) { score = sc; pick = x; } });
        rec.add(pick.o.i); landOpts.forEach(x => x.card && glow.land.add(x.card.id));
        L.push(`<b>1 · Play a land.</b> You haven't used your land drop. More lands = more mana next turn. ★ Suggested: <b>${esc(pick.n)}</b>${BASIC[pick.n] && (need[BASIC[pick.n]] || 0) ? ` (your hand wants ${BASIC[pick.n]} mana)` : ''}. Playing a land doesn't use the stack.`);
        bonus = 1;
      } else if (!dropAvail) {
        L.push(`<b>Land drop used.</b> One land per turn — nothing more to do there.`);
      }
      const spells = opts.filter(x => !x.play && /— Cast /.test(x.o.label));
      const ok = [], bad = [];
      spells.forEach(x => {
        const c = x.card; if (!c) return;
        const ci = canPay(c.cost || '', pl.src.concat(bonus ? ['WUBRGC'] : []), c.mv);
        (ci.ok ? ok : bad).push({ x, c, ci });
      });
      // instants are better held for an opponent's turn or a response, so don't tell a learner to dump them now
      const held = ok.filter(z => instantSpeed(z.c));
      const combo = bestCombo(ok.filter(z => !instantSpeed(z.c)).map(z => z.c), pl.n + bonus);
      if (held.length) { held.forEach(z => glow.ok.add(z.c.id)); L.push(`<span class="mid">Hold: ${held.map(z => esc(z.c.name)).join(', ')}</span> — instant${held.length > 1 ? 's' : ''}. You can cast ${held.length > 1 ? 'them' : 'it'} later, when an opponent does something worth answering.`); }
      if (combo.length) {
        combo.forEach(c => { const z = ok.find(q => q.c === c); rec.add(z.x.o.i); glow.ok.add(c.id); });
        L.push(`<b>${bonus ? '2' : '1'} · Spend your mana.</b> With ${pl.n + bonus} mana the best use is: <b>${combo.map(c => esc(c.name)).join(' + ')}</b> (${combo.reduce((q, c) => q + (c.mv || 0), 0)} of ${pl.n + bonus}). ${combo.some(isCreature) && s.step === 'PRECOMBAT_MAIN' ? 'Creatures cast now can\'t attack this turn (summoning sickness) — cast them <i>after</i> combat unless they help you attack.' : ''}`);
        combo.forEach(c => L.push(`<span class="ok">▸ ${esc(c.name)}</span> — ${esc(roleLine(c))}`));
      }
      bad.slice(0, 3).forEach(z => L.push(`<span class="no">✘ ${esc(z.c.name)}</span> can't be cast yet: ${esc(z.ci.why)}.`));
      if (!combo.length && !bad.length && !landOpts.length) L.push(`Nothing to cast right now. Pass priority to move on to combat (or the end of turn).`);
      L.push(`When you're done here press <b>Pass priority</b>. With an empty stack that ends the main phase.${s.step === 'PRECOMBAT_MAIN' && creaturesOf(s, s.viewer, true).length ? ' Next: combat — you\'ll choose attackers.' : ''}`);
    } else if (!stackEmpty) {
      const t = s.stack[0];
      head = `${esc(t.name)} is on the stack — ${esc(nameOf(t.ctrl))}'s ${t.kind}.`;
      L.push(`It does: <i>${esc((t.text || '').slice(0, 220))}</i>${t.targets && t.targets.length ? ' Targets: <b>' + esc(t.targets.join(', ')) + '</b>.' : ''}`);
      L.push(`Nothing has happened yet. If you pass and everyone else passes, it <b>resolves</b>. You may respond with an instant or ability — your response would resolve <i>first</i>.`);
      opts.forEach(x => { if (x.card && instantSpeed(x.card)) { rec.add(x.o.i); glow.ok.add(x.card.id); } });
      if (!a.options.length) L.push(`You have no legal responses, so just pass.`);
    } else {
      head = `${esc(nameOf(s.active))}'s turn — you have priority in the ${esc(s.step.toLowerCase().replace(/_/g, ' '))}.`;
      L.push(a.options.length ? `You could act with an instant or ability (listed below). If you have nothing to do, just pass.` : `Nothing you can do right now — pass.`);
      opts.forEach(x => { if (x.card && instantSpeed(x.card)) glow.ok.add(x.card.id); });
    }
    hand.forEach(c => { if (!glow.ok.has(c.id) && !glow.land.has(c.id) && !isLand(c)) glow.no.add(c.id); });
  } else if (a.kind === 'mulligan') {
    const lands = hand.filter(isLand).length;
    head = `Opening hand: ${hand.length} cards, ${lands} land${lands === 1 ? '' : 's'}.`;
    L.push('In a multiplayer game your <b>first mulligan is free</b>; later ones cost a card each.');
    L.push(lands < 2 ? `<span class="no">Too few lands.</span> With ${lands} you'll probably miss land drops and do nothing for turns. Mulligan.` : lands > 5 ? `<span class="no">Too many lands.</span> You'd flood with few spells. Mulligan.` : `<span class="ok">Playable.</span> 2–5 lands with some spells is a keep. Check you have at least one cheap (1–3 mana) play.`);
    rec.add(lands >= 2 && lands <= 5 ? 0 : 1);
  } else if (a.kind === 'attackers') {
    head = 'Declare attackers — which creatures go to war?';
    const mine = a.options.map(o => ({ o, c: s.battlefield.find(x => x.id === o.id) })).filter(z => z.c);
    const fs = foes(s);
    mine.forEach(z => {
      const per = fs.map(f => ({ f, r: attackRisk(s, z.c, f.id) }));
      const safeVs = per.filter(q => q.r.kind === 'free' || q.r.kind === 'safe');
      const free = per.filter(q => q.r.kind === 'free');
      if (free.length) { rec.add(z.o.i); L.push(`<span class="ok">★ ${esc(nm(z.c))}</span> — ${esc(free.map(q => q.f.name).join(', '))} ${free.length > 1 ? 'have' : 'has'} no untapped creature that can block it: free damage.`); }
      else if (safeVs.length) { rec.add(z.o.i); L.push(`<span class="ok">✔ ${esc(nm(z.c))}</span> — safe against ${esc(safeVs.map(q => q.f.name).join(', '))}.`); }
      else { const b = per[0] && per[0].r.by; L.push(`<span class="no">⚠ ${esc(nm(z.c))}</span> — would be blocked and ${per[0] && per[0].r.kind === 'trade' ? 'trade' : 'die'}${b ? ' (e.g. by ' + esc(nm(b)) + ')' : ''}. Keep it home.`); }
    });
    L.push(`Attackers tap (unless vigilance), so they can't block on the next opponent turn. In a 4-player game keep some defenders back when opponents have big boards.`);
  } else if (a.kind === 'defender') {
    head = 'Which opponent do you attack?';
    let best = null, bs = 1e9;
    a.options.forEach(o => { const f = s.players.find(p => p.name === o.label); if (!f) return; const bl = creaturesOf(s, f.id, true), pw = bl.reduce((q, x) => q + ptOf(x)[0], 0); const sc = f.life + bl.length * 4; if (sc < bs) { bs = sc; best = o; } L.push(`${esc(f.name)}: ♥${f.life}, ${bl.length} untapped blocker${bl.length === 1 ? '' : 's'} (${pw} power)`); });
    if (best) { rec.add(best.i); L.push(`★ <b>${esc(best.label)}</b> is the most exposed (lowest life + fewest blockers). Also weigh who is the biggest <i>threat</i> to you.`); }
    Coach.atk = Coach.lastAtk;
  } else if (a.kind === 'blockers') {
    const m = /Block (.+) \((\d+)\/(\d+)\)\?/.exec(a.prompt || ''); const att = m && s.battlefield.find(x => x.ctrl !== s.viewer && x.name === m[1] && x.attacking);
    head = m ? `${m[1]} (${m[2]}/${m[3]}) is attacking — block it?` : 'Declare blockers';
    const incoming = incomingAtMe(s);
    L.push(`Incoming damage this combat: <b>${incoming}</b> · your life: <b>${me.life}</b>${incoming >= me.life ? ' <span class="no">— LETHAL unless you block!</span>' : ''}`);
    a.options.forEach(o => {
      const b = s.battlefield.find(x => x.id === o.id); if (!b || !att) return;
      const [bp, bt] = ptOf(b), [ap, at] = ptOf(att);
      const kills = bp >= at || hasKw(b, 'deathtouch'), dies = ap >= bt || hasKw(att, 'deathtouch');
      if (kills && !dies) { rec.add(o.i); L.push(`<span class="ok">★ ${esc(nm(b))}</span> kills it and survives — a free block.`); }
      else if (kills && dies) L.push(`<span class="mid">⚖ ${esc(nm(b))}</span> trades with it (both die).`);
      else if (dies) L.push(`<span class="no">✘ ${esc(nm(b))}</span> would die without killing it — a chump block, only worth it to survive.`);
      else L.push(`${esc(nm(b))} survives but doesn't kill it — it absorbs the damage.`);
    });
    L.push(`Not blocking is fine when the damage is small: life is a resource.`);
  } else if (a.kind === 'forceblock') {
    head = 'You decide how an opponent blocks';
    L.push('A card gave you control of blocking. The creatures listed belong to the <b>defending player</b>, not you.');
    L.push('Pick blocks that hurt them: chump or losing blocks if you want their creatures dead, or none if you want the damage to land.');
  } else if (a.kind === 'target' && /starting player/i.test(a.prompt || '')) {
    head = 'Who goes first?';
    L.push('The starting player acts first and develops their mana a turn earlier — an advantage. Pick <b>yourself</b> (★).');
    a.options.forEach(o => { if (o.label === 'You') rec.add(o.i); });
  } else if ((a.kind === 'target' || a.kind === 'cards') && /bottom of your library|discard/i.test(a.prompt || '')) {
    const bottom = /bottom/i.test(a.prompt);
    head = bottom ? 'Mulligan: put a card on the bottom' : 'Choose what to discard';
    const lands = hand.filter(isLand).length;
    const worst = a.options.map(o => ({ o, c: hand.find(c => c.name === o.label) })).filter(z => z.c)
      .sort((x, y) => (isLand(x.c) ? (lands > 4 ? 99 : -99) : x.c.mv || 0) - (isLand(y.c) ? (lands > 4 ? 99 : -99) : y.c.mv || 0)).pop();
    L.push(bottom ? 'After a mulligan you draw 7, then put one card per mulligan on the bottom of your deck.' : 'You are giving up a card, so give up the one that helps least.');
    L.push(`Keep your lands (you have ${lands}) and cheap plays. Let go of expensive cards you can't cast for a long time.`);
    if (worst) { rec.add(worst.o.i); L.push(`★ Suggested: <b>${esc(worst.c.name)}</b> (costs ${worst.c.mv || 0}).`); }
  } else if (a.kind === 'target') {
    head = 'Choose a target';
    L.push(`Read the prompt: <i>${esc(a.prompt)}</i>`);
    const top = s.stack[0];
    if (top) L.push(`The spell/ability: <i>${esc((top.text || top.name).slice(0, 200))}</i>`);
    const hostile = isHostile(a, s);
    const cand = a.options.map(o => ({ o, c: s.battlefield.find(x => x.id === o.id), p: s.players.find(p => p.name === o.label) }));
    if (hostile) {
      let best = null, bv = -1; cand.forEach(z => { if (z.c && z.c.ctrl !== s.viewer) { const v = ptOf(z.c)[0] + ptOf(z.c)[1] * .3 + (z.c.kw ? 1 : 0); if (v > bv) { bv = v; best = z; } } });
      if (best) { rec.add(best.o.i); L.push(`This looks like a <b>removal/harm</b> effect — aim it at an opponent's best threat: ★ <b>${esc(nm(best.c))}</b> (${esc(nameOf(best.c.ctrl))}).`); }
      else L.push(`This looks harmful — target an opponent, not yourself.`);
    } else L.push(`This looks <i>beneficial</i> — choose something of yours that benefits most (usually your best attacker or a creature you'll use this turn).`);
  } else if (a.kind === 'order') {
    head = 'Order your triggers'; L.push(`Triggers go on the stack in the order you choose; <b>the last one put on resolves first</b>. Put the one you want resolved <i>earliest</i> last. ${'See Stack → Triggers and APNAP'}.`);
  } else if (a.kind === 'replacement') {
    head = 'Order replacement effects'; L.push(`Several effects change the same event. You pick the order (rule 616.1) — choose so the first one applied doesn't prevent the better one.`);
  } else {
    head = a.prompt || 'Decision'; L.push(`This is a ${esc(a.kind)} decision. Read the prompt carefully; if unsure press <b>Tutor?</b> for rules context.`);
  }
  return { head, lines: L, rec, glow };
}
function incomingAtMe(s) {
  let t = 0; (s.combat || []).forEach(g => { if (g.defender === s.viewer) g.attackers.forEach(id => { const x = s.battlefield.find(y => y.id === id); if (x) t += ptOf(x)[0]; }); }); return t;
}
function isHostile(a, s) {
  const t = ((s.stack[0] && (s.stack[0].text || s.stack[0].name)) || '') + ' ' + (a.prompt || '');
  return /destroy|exile|deals? \d* ?damage|sacrifice|-\d+\/-\d+|counter target|return target .* to (its|their) owner'?s? hand|tap target|fight|gets? -\d/i.test(t);
}

/* ---------------------------------------------------------------- judge (the "hey wait" checklist) */
function review(a, choice, auto) {
  const s = cur, me = myP(s), I = []; const pick = (choice || [])[0];
  const add = (sev, title, did, why, better) => I.push({ sev, title, did, why, better, turn: s.turn });
  if (a.kind === 'mulligan') {
    const lands = me.hand.filter(isLand).length;
    if (pick === 0 && (lands < 2 || lands > 5)) add(2, 'Risky keep', `You kept a hand with ${lands} land${lands === 1 ? '' : 's'}.`, lands < 2 ? 'With almost no lands you will probably miss land drops and fall behind while others develop.' : 'With almost all lands you will have nothing to cast.', 'Mulligan: a fresh seven (or six) is usually better than a hand that cannot function.');
  } else if (a.kind === 'priority') {
    const own = s.active === s.viewer, main = /MAIN/.test(s.step), empty = !s.stack.length;
    if ((pick === undefined || pick < 0 || auto) && own && main && empty) {
      const hasLand = me.hand.some(isLand) && me.extra && me.extra.lands < me.extra.landMax;
      const pl = pool(s);
      const castable = me.hand.filter(c => !isLand(c) && !instantSpeed(c) && castInfo(s, c).ok);
      const second = s.step === 'POSTCOMBAT_MAIN';
      if (hasLand) add(second || auto ? 3 : 2, 'Missed land drop', `You passed priority in your ${second ? 'second' : 'first'} main phase while holding a land and not having played one.`, 'Each turn you may play one land. A skipped drop is permanent lost mana for the rest of the game — you will cast fewer or smaller spells.', 'Play a land from your hand first, every turn you have one.');
      if (castable.length && (second || auto)) add(second ? 3 : 2, 'Unused mana', `You are about to move on with ${pl.n} untapped land${pl.n === 1 ? '' : 's'} while holding ${castable.slice(0, 3).map(c => c.name).join(', ')}, which you can cast.`, 'Mana does not carry over between turns. Unspent mana is tempo you never get back.', `Cast ${castable[0].name}${castable[0].cost ? ' (' + castable[0].cost + ')' : ''} now${second ? ' — this is your last main phase' : ' or in your second main phase'}.`);
      if (auto && !hasLand && !castable.length) { /* fine: nothing to do */ }
    }
  } else if (a.kind === 'attackers') {
    const sel = (choice || []).map(i => a.options.find(o => o.i === i)).filter(Boolean).map(o => s.battlefield.find(x => x.id === o.id)).filter(Boolean);
    Coach.lastAtk = sel.map(x => x.id);
    const fs = foes(s);
    sel.forEach(x => {
      const per = fs.map(f => attackRisk(s, x, f.id));
      if (per.length && per.every(r => r.kind === 'loss')) add(3, 'Attacking into a bigger blocker', `You attacked with ${nm(x)}.`, `Every opponent has an untapped creature that kills it without dying (${nm(per[0].by)}), so you lose the creature for no value.`, `Keep ${x.name} home, or wait until their blockers are tapped, dead, or you have a trick/removal.`);
      else if (per.length && per.every(r => r.kind === 'loss' || r.kind === 'trade')) add(1, 'Risky attack', `${nm(x)} attacks into blockers.`, `It can be blocked and traded or killed (${nm(per[0].by)}).`, 'Attack only if the trade favors you, or aim at an opponent with weaker blockers.');
    });
    a.options.forEach(o => {
      const x = s.battlefield.find(y => y.id === o.id); if (!x || (choice || []).includes(o.i)) return;
      const free = fs.filter(f => attackRisk(s, x, f.id).kind === 'free' && f.life > 0);
      if (free.length) add(1, 'Free damage missed', `${nm(x)} stayed home.`, `${free[0].name} has no untapped creature able to block it, so it could have dealt damage for free.`, 'Attack when there is no risk: damage wins games, especially commander damage (21).');
    });
    const left = a.options.length - sel.length, me2 = me;
    if (sel.length && left === 0) { const worst = Math.max(0, ...foes(s).map(f => creaturesOf(s, f.id).reduce((q, x) => q + ptOf(x)[0], 0))); if (worst >= me2.life * .6 && !sel.some(x => hasKw(x, 'vigilance'))) add(1, 'No defenders left', 'You attacked with everything.', `An opponent has ${worst} power on board and you are at ${me2.life} life; your attackers will be tapped on their turn.`, 'Hold back a blocker or two when an opponent could swing back for a big chunk.'); }
  } else if (a.kind === 'defender') {
    const chosen = s.players.find(p => p.name === (a.options.find(o => o.i === pick) || {}).label);
    if (chosen && Coach.lastAtk) Coach.lastAtk.forEach(id => { const x = s.battlefield.find(y => y.id === id); if (!x) return; const r = attackRisk(s, x, chosen.id); if (r.kind === 'loss') { const alt = foes(s).filter(f => f.id !== chosen.id && attackRisk(s, x, f.id).kind !== 'loss'); add(alt.length ? 2 : 1, 'Attacking the wrong player', `${nm(x)} attacks ${chosen.name}.`, `${chosen.name} has ${nm(r.by)} untapped which kills it for free.`, alt.length ? `Attack ${alt[0].name} instead — they cannot block it profitably.` : 'There is no safe target; consider not attacking.'); } });
  } else if (a.kind === 'blockers') {
    const m = /Block (.+) \((\d+)\/(\d+)\)\?/.exec(a.prompt || ''); const att = m && s.battlefield.find(x => x.ctrl !== s.viewer && x.name === m[1] && x.attacking);
    const blocked = (choice || []).map(i => a.options.find(o => o.i === i)).filter(Boolean).map(o => s.battlefield.find(x => x.id === o.id)).filter(Boolean);
    const incoming = incomingAtMe(s);
    if (att) {
      const [ap, at] = ptOf(att);
      if (!blocked.length && incoming >= me.life && a.options.length) add(3, 'Not blocking lethal damage', `You declined to block ${att.name}.`, `${incoming} damage is incoming and you have ${me.life} life: this attack kills you.`, 'Block with whatever you can — even a chump block keeps you alive.');
      else if (!blocked.length) {
        const free = a.options.map(o => s.battlefield.find(x => x.id === o.id)).filter(Boolean).find(b => (ptOf(b)[0] >= at || hasKw(b, 'deathtouch')) && !(ap >= ptOf(b)[1] || hasKw(att, 'deathtouch')));
        if (free) add(1, 'Free kill missed', `You let ${att.name} through.`, `${free.name} could have blocked and killed it without dying.`, `Block ${att.name} with ${free.name}.`);
      } else {
        blocked.forEach(b => { const [bp, bt] = ptOf(b); const dies = ap >= bt || hasKw(att, 'deathtouch'), kills = bp >= at || hasKw(b, 'deathtouch'); if (dies && !kills && incoming < me.life - 8) add(2, 'Unneeded chump block', `You blocked ${att.name} with ${nm(b)}.`, `${b.name} dies and does not kill the attacker, and you were nowhere near lethal (${incoming} incoming at ${me.life} life).`, 'Take the damage; keep your creature. Chump block only when you would otherwise lose.'); });
      }
    }
  } else if (a.kind === 'target') {
    const hostile = isHostile(a, s);
    const ch = (choice || []).map(i => a.options.find(o => o.i === i)).filter(Boolean);
    ch.forEach(o => {
      const c = s.battlefield.find(x => x.id === o.id); const pl = s.players.find(p => p.name === o.label);
      const mineT = (c && c.ctrl === s.viewer) || (pl && pl.id === s.viewer);
      if (hostile && mineT) add(3, 'Targeting yourself', `You chose ${o.label}.`, 'This spell/ability is harmful, and the target is you or something you control.', 'Target an opponent or an opponent\'s permanent.');
    });
  }
  return I;
}

/* ---------------------------------------------------------------- end-of-turn audit & table check */
/* Commander-only dangers the coach repeats whenever they matter */
function commanderWarnings(s) {
  const me = myP(s); if (!me) return [];
  const x = me.extra || {}, W = [];
  Object.entries(x.cmdrDmg || {}).forEach(([c, n]) => { if (n >= 10) W.push(`<span class="no">Commander damage:</span> ${esc(c)} has dealt you <b>${n} of 21</b>. Block it or remove it; life gain does not help.`); });
  const poison = /poison (\d+)/i.exec(x.counters || ''); if (poison && +poison[1] >= 5) W.push(`<span class="no">Poison:</span> ${poison[1]} of 10.`);
  if (s.monarch === me.id) W.push('You are the <b>monarch</b>: keep blockers back, or an attacker takes the crown and the extra card.');
  else if (s.players.some(p => p.id === s.monarch)) W.push(`${esc(nameOf(s.monarch))} is the <b>monarch</b>. Combat damage to them takes the extra card draw for you.`);
  return W;
}
function advise(a, s) {
  const r = adviseCore(a, s);
  if (r && r.lines) r.lines.push(...commanderWarnings(s));
  return r;
}
function audit(p) {
  const me = myP(p); if (!me || me.lost) return [];
  const I = [];
  const hasLand = me.hand.some(isLand) && me.extra && me.extra.lands < me.extra.landMax;
  if (hasLand) I.push({ sev: 2, title: 'Missed land drop', did: 'You ended the turn with a land in hand that you never played.', why: 'Mana growth is the engine of the game; skipped drops can\'t be made up.', better: 'Always play a land if you have one, unless you are deliberately hiding information.', turn: p.turn });
  const pl = pool(p);
  const castable = me.hand.filter(c => !isLand(c) && !instantSpeed(c) && canPay(c.cost || '', pl.src, c.mv).ok);
  if (castable.length) I.push({ sev: 2, title: 'Mana left unused', did: `You ended the turn with ${pl.n} untapped land${pl.n === 1 ? '' : 's'} and ${castable.slice(0, 3).map(c => c.name).join(', ')} still in hand — castable.`, why: 'Unspent mana vanishes. Every turn you don\'t use your mana, opponents pull ahead.', better: `Cast ${castable[0].name} — ${roleLine(castable[0]).slice(0, 100)}`, turn: p.turn });
  return I;
}

/* ---------------------------------------------------------------- every choice, each with its trade-offs */
/* Lives in coach.js so it works even when the coach is resting: "Why?" is always on demand. */
const sum = list => list.reduce((q, x) => q + ptOf(x)[0], 0);
const isCommander = (s, name) => s.players.some(p => ((p.extra || {}).cmdrs || []).includes(name));
const B = (what, good, bad, when) => ({ what, good: good.filter(Boolean), bad: bad.filter(Boolean), when });

function fight(att, blk) {
  const [ap, at] = ptOf(att), [bp, bt] = ptOf(blk);
  const fs = c => hasKw(c, 'first strike') || hasKw(c, 'double strike');
  let dies = (ap >= bt || (ap > 0 && hasKw(att, 'deathtouch'))) && !hasKw(blk, 'indestructible');
  let kills = (bp >= at || (bp > 0 && hasKw(blk, 'deathtouch'))) && !hasKw(att, 'indestructible');
  if (kills && fs(blk) && !fs(att)) dies = false;
  if (dies && fs(att) && !fs(blk)) kills = false;
  const through = hasKw(att, 'trample') ? Math.max(0, ap - (hasKw(att, 'deathtouch') ? 1 : bt)) : 0;
  return { dies, kills, through };
}
function blockWhy(s, att, blk) {
  const me = myP(s), r = fight(att, blk), inc = incomingAtMe(s), saved = ptOf(att)[0] - r.through, cmd = isCommander(s, att.name);
  return B(`${nm(blk)} blocks ${nm(att)}. ${r.kills ? 'The attacker dies.' : 'The attacker survives.'} ${r.dies ? 'Your blocker dies.' : 'Your blocker survives.'}`,
    [saved > 0 && `Prevents ${saved} damage to you (incoming ${inc} → ${Math.max(0, inc - saved)}; you are at ${me.life}).`, r.kills && `Removes ${att.name} for good.`, cmd && `${att.name} is a commander: blocking stops commander damage counting toward 21.`, !r.dies && 'You keep your creature.', hasKw(blk, 'lifelink') && 'Lifelink: you gain life.'],
    [r.dies && `You lose ${blk.name}, including whatever it does for you later.`, r.through > 0 && `Trample: ${r.through} damage still reaches you.`, !r.dies && 'The attacker\'s controller may use a combat trick to kill your blocker.', !r.kills && r.dies && 'This is a chump block: you trade a creature only for life.'],
    r.kills && !r.dies ? 'Almost always worth it.' : r.kills ? `A trade. Take it if ${att.name} is worth more than ${blk.name}.` : r.dies ? (inc >= me.life ? 'You need it: otherwise you die.' : 'Usually keep your creature unless your life is getting low.') : 'A safe wall: costs you nothing unless they have a trick.');
}
function noBlockWhy(s, att) {
  const me = myP(s), inc = incomingAtMe(s), p = att ? ptOf(att)[0] : 0, cmd = att && isCommander(s, att.name);
  const prior = att ? ((me.extra || {}).cmdrDmg || {})[att.name] || 0 : 0;
  return B(att ? `${att.name} is not blocked and deals ${p} damage to you.` : 'No creature blocks.',
    ['You keep every creature alive and avoid combat tricks against them.'],
    [p > 0 && `Your life drops by ${p} (you are at ${me.life}; ${inc} is incoming in total).`, cmd && `Commander damage from ${att.name} would reach ${prior + p} of 21.`, att && hasKw(att, 'lifelink') && 'They gain that much life.', 'If it has a "deals combat damage to a player" ability, that triggers.'],
    inc >= me.life ? 'Do NOT choose this: the incoming damage is lethal.' : 'Fine when the damage is small and your creature is worth more than the life.');
}
function attackWhy(s, x) {
  const fs = foes(s), [p] = ptOf(x), good = [], bad = [];
  fs.forEach(f => { const r = attackRisk(s, x, f.id); const t = r.kind === 'free' ? good : r.kind === 'safe' ? good : bad; t.push(r.kind === 'free' ? `${f.name}: no untapped blocker, ${p} damage gets through.` : r.kind === 'safe' ? `${f.name}: nothing they have kills it.` : r.kind === 'trade' ? `${f.name}: ${r.by.name} can trade with it.` : `${f.name}: ${r.by.name} can kill it and survive.`); });
  if (isCommander(s, x.name)) good.push('It is a commander: its combat damage counts toward 21.');
  const back = Math.max(0, ...fs.map(f => sum(creaturesOf(s, f.id))));
  if (hasKw(x, 'vigilance')) good.push('Vigilance: it stays untapped and can still block.'); else bad.push(`It taps, so it cannot block on opponents' turns. The biggest opposing board has ${back} power.`);
  bad.push('Opponents can respond with instants once it attacks.');
  return B(`${nm(x)} attacks (you choose which opponent next).`, good, bad, good.some(g => /gets through|kills it/.test(g)) ? 'Worth it against the safe opponent.' : 'Only if the trade favours you.');
}
function noAttackWhy(s) {
  const free = creaturesOf(s, s.viewer, true).filter(x => !x.sick && foes(s).some(f => attackRisk(s, x, f.id).kind === 'free'));
  return B('Skip combat.', ['All your creatures stay untapped as blockers.', 'Nothing can be lost to blocks or combat tricks.'], ['No damage dealt, and attack triggers do not happen.', free.length && `Free damage left on the table: ${free.map(c => c.name).join(', ')}.`], 'Good when every attack would lose a creature, or you need blockers.');
}
function passWhy(s, auto) {
  const me = myP(s), own = s.active === s.viewer, main = /MAIN/.test(s.step), top = s.stack[0];
  const land = own && me.hand.some(isLand) && me.extra && me.extra.lands < me.extra.landMax;
  return B(auto ? 'Keep passing for you until something happens.' : top ? `Do not respond to ${top.name}. If everyone passes, it resolves.` : 'Do nothing now. If everyone passes, the game moves to the next step.',
    ['Your mana and instants stay available while they remain untapped.', own && !main && 'You get priority again in your main phase.'],
    [top && `${top.name} will happen unless someone else stops it.`, land && main && !top && 'You have not played a land. If this is your last main phase, that land drop is lost.', land && auto && 'You hold a land you have not played: auto-passing can skip past it.', auto && 'You may miss a moment where you wanted to respond.'],
    auto ? 'Use when you are sure you have nothing to do.' : 'Right when you have nothing worth doing, or want to wait and respond later.');
}
function cardWhy(s, c, name, label) {
  const me = myP(s); Coach.want(name);
  const info = Coach.oc[name] || {}, text = info.text || (c && c.text) || '', types = (c && c.types) || info.type || '';
  const x = c || { name, types, text };
  if (/— Play /.test(label) || isLand(x)) return B(`Play ${name} as your land for the turn.`, ['One more mana source from now on, at no mana cost.', 'Lands do not use the stack, so it cannot be countered.'], ['Uses your one land drop for this turn.', /enters (the battlefield )?tapped/i.test(text) && 'It may enter tapped, so no mana from it right now.', 'Choose the colour your hand needs most.'], 'Almost always play a land each turn.');
  const cast = /— Cast /.test(label), mv = (c && c.mv) || 0, open = pool(s).n;
  const mine = creaturesOf(s, s.viewer).length, theirs = foes(s).reduce((q, f) => q + creaturesOf(s, f.id).length, 0);
  const wipe = /(destroy|exile) all|each creature/i.test(text);
  const good = [], bad = [];
  if (cast && /Creature/.test(types)) { good.push('Adds a body that can block right away and attack from your next turn.'); bad.push('Sorcery-speed removal and board wipes can answer it.'); }
  if (/draws? (a|two|three|\w+) cards?/i.test(text)) good.push('Gets you more cards.');
  if (/search your library for [^.]*(land|Plains|Forest|Island|Swamp|Mountain)/i.test(text)) good.push('Gets you more mana for later turns.');
  if (/(destroy|exile) target|damage to (any target|target)/i.test(text)) { good.push('Can answer a threat.'); bad.push('Spent once used: save it for a threat that matters.'); }
  if (wipe) bad.push(`Affects many creatures: you have ${mine}, opponents have ${theirs}.`);
  if (instantSpeed(x)) bad.push('Instant speed: holding it until an opponent acts is often stronger than using it now.');
  if (cast && mv) bad.push(`Spends about ${mv} of your ${open} untapped lands' mana, leaving about ${Math.max(0, open - mv)} for responses.`);
  if (/sacrifice/i.test(label)) bad.push('The cost includes a sacrifice: you give that permanent up.');
  const x2 = me.extra || {}, tax = x2.taxes && name in x2.taxes ? x2.taxes[name] : x2.tax;
  if (isCommander(s, name) && tax) bad.push(`Commander tax: costs ${tax} extra.`);
  return B(`${cast ? 'Cast' : 'Use'} ${name}. ${text.replace(/\([^)]*\)/g, '') || ''}`, good.length ? good : ['Does what its text says, now.'], bad.length ? bad : ['You give up this option for later.'], 'I only judge common patterns; read the card text for anything unusual.');
}
/* returns {rows: why per engine option index, extra: [ {label, why} ], decline, auto, no: [ {name, reason} ]} */
function choices(a, s) {
  const me = myP(s), out = { rows: {}, no: [] }, find = o => s.battlefield.find(x => x.id === o.id);
  const listed = new Set(a.options.map(o => o.id));
  if (a.kind === 'priority') {
    const cards = me.hand.concat(me.command || []);
    a.options.forEach(o => { const n = o.label.split(' — ')[0]; out.rows[o.i] = cardWhy(s, cards.find(c => c.name === n) || s.battlefield.find(x => x.name === n && x.ctrl === s.viewer), n, o.label); });
    out.decline = passWhy(s); out.auto = passWhy(s, true);
    const names = new Set(a.options.map(o => o.label.split(' — ')[0]));
    cards.filter(c => !names.has(c.name)).forEach(c => {
      const sorceryTime = s.active === s.viewer && /MAIN/.test(s.step) && !s.stack.length, ci = castInfo(s, c);
      const reason = isLand(c) ? (!sorceryTime ? 'Lands can only be played in your own main phase with an empty stack.' : 'You have already used your land drop this turn.')
        : !instantSpeed(c) && !sorceryTime ? 'Timing: this can only be cast in your own main phase with an empty stack.'
          : !ci.ok ? `Mana: ${ci.why}.` : 'No legal target right now, or a rule or effect forbids it.';
      out.no.push({ name: c.name, reason, text: (Coach.oc[c.name] || c).text || '' });
    });
  } else if (a.kind === 'blockers') {
    const m = /Block (.+) \((\d+)\/(\d+)\)\?/.exec(a.prompt || ''); const att = m && s.battlefield.find(x => x.ctrl !== s.viewer && x.name === m[1] && x.attacking);
    a.options.forEach(o => { const b = find(o); if (b && att) out.rows[o.i] = blockWhy(s, att, b); });
    out.decline = noBlockWhy(s, att);
    creaturesOf(s, s.viewer).filter(c => !listed.has(c.id)).forEach(c => out.no.push({ name: nm(c), reason: c.tapped ? 'It is tapped, and tapped creatures cannot block.' : att && hasKw(att, 'flying') && !hasKw(c, 'flying') && !hasKw(c, 'reach') ? `${att.name} has flying; this has neither flying nor reach.` : 'Already blocking another attacker, or an ability or effect stops it.' }));
  } else if (a.kind === 'attackers') {
    a.options.forEach(o => { const x = find(o); if (x) out.rows[o.i] = attackWhy(s, x); });
    out.decline = noAttackWhy(s);
    creaturesOf(s, s.viewer).filter(c => !listed.has(c.id)).forEach(c => out.no.push({ name: nm(c), reason: c.tapped ? 'It is tapped.' : c.sick && !hasKw(c, 'haste') ? 'Summoning sickness: it has not been yours since your turn began.' : hasKw(c, 'defender') ? 'Defender: it cannot attack.' : 'An ability or effect stops it.' }));
  } else {
    const adv = adviseCore(a, s);
    a.options.forEach(o => {
      if (a.kind === 'mulligan') { const n = me.hand.filter(isLand).length; out.rows[o.i] = o.i === 0 ? B(`Keep these ${me.hand.length} cards (${n} lands).`, ['No cards lost; the game starts now.'], [(n < 2 || n > 5) && 'This land count often leaves you doing nothing.'], '2 to 5 lands with a cheap play is a keep.') : B('Shuffle this hand back and draw again.', ['A fresh chance at lands and early plays.', 'The first mulligan is free in multiplayer.'], ['After the free one, each mulligan puts a card on the bottom.', 'The new hand may be worse.'], 'Take it when the hand cannot function.'); return; }
      if (a.kind === 'defender') { const f = s.players.find(p => p.name === o.label); if (f) { const bl = creaturesOf(s, f.id, true); out.rows[o.i] = B(`Attack ${f.name} (${f.life} life, ${bl.length} untapped creatures).`, [!bl.length && 'No blockers.', f.life <= 15 && 'Low life: pressure can eliminate them.'], [bl.length && `Possible blockers: ${bl.map(nm).join(', ')}.`, 'They may hold instants and may retaliate.'], 'Weigh who is easiest to hurt against who threatens you most.'); return; } }
      const p = find(o) || s.players.find(pl => pl.name === o.label), c = me.hand.find(h => h.name === o.label) || find(o);
      const mineT = p && (p.ctrl === s.viewer || p.id === s.viewer), hostile = a.kind === 'target' && isHostile(a, s);
      out.rows[o.i] = B(`Choose "${o.label}". ${c ? ((Coach.oc[c.name] || c).text || '') : ''}`, [adv.rec.has(o.i) && 'The coach\'s suggestion here.', hostile && !mineT && 'A harmful effect aimed away from you.'], [hostile && mineT && 'This looks harmful and it points at you or your own permanent.'], `The question is: ${a.prompt}. I cannot weigh every effect, so check the card text.`);
    });
    if (a.min === 0) out.decline = B('Choose nothing.', ['You give nothing up.'], ['You also get nothing from this choice.'], 'Right when every option hurts more than it helps.');
  }
  return out;
}
function whyHtml(w) {
  return `<div><b>What happens:</b> ${esc(w.what)}</div>${w.good.length ? `<div class="ok"><b>For</b></div><ul>${w.good.map(x => `<li>${esc(x)}</li>`).join('')}</ul>` : ''}${w.bad.length ? `<div class="no"><b>Against / cost</b></div><ul>${w.bad.map(x => `<li>${esc(x)}</li>`).join('')}</ul>` : ''}<div class="mid"><b>Trade-off:</b> ${esc(w.when)}</div>`;
}
function decorateChoices(a) {
  const box = $('askbox'); if (!box || !cur || !myP(cur)) return;
  box.querySelectorAll('.whybtn,.whybox,#unavail').forEach(e => e.remove());
  const first = choices(a, cur);
  const attach = (btn, key) => {
    if (!btn) return;
    const q = document.createElement('button'), d = document.createElement('div');
    q.className = 'whybtn'; q.textContent = '? Why / why not'; d.className = 'whybox'; d.hidden = true;
    // rebuilt on each open so card text that has since loaded is included
    q.onclick = () => { if (d.hidden) { const c = choices(a, cur); const w = typeof key === 'number' ? c.rows[key] : c[key]; d.innerHTML = w ? whyHtml(w) : 'No breakdown for this choice; read the card text.'; } d.hidden = !d.hidden; };
    btn.after(q, d);
  };
  box.querySelectorAll('#opts .opt').forEach(b => attach(b, +b.dataset.i));
  attach($('pass') || $('none') || ($('ok') && a.max === 1 ? $('ok') : null), 'decline');
  attach($('auto'), 'auto');
  if (first.no.length) $('askbtn').insertAdjacentHTML('afterend', `<div id="unavail"><div class="uh">Not available right now (${first.no.length})</div>${first.no.map(n => `<details><summary>✘ ${esc(n.name)}</summary><div class="whybox"><div class="no">${esc(n.reason)}</div>${n.text ? `<div>${esc(n.text)}</div>` : ''}</div></details>`).join('')}</div>`);
  const names = cur ? myP(cur).hand.map(c => c.name) : []; names.forEach(n => Coach.want(n));
}

/* ---------------------------------------------------------------- UI */
const Coach = window.Coach = {
  human: false, on: LS('horde_coach') !== 'off', armed: false, armTurn: -1, muted: false, mode: LS('horde_coach_mode') || 'sometimes',
  debt: [], oc: {}, _want: new Set(), lastAdvice: null, lastAtk: null, tally: {}, round: {},
  want(name) { if (this.oc[name] || this._want.has(name)) return; this._want.add(name); info(name).then(i => { if (i && i.found) { this.oc[name] = i; this.refresh(); } }); },
  note(o) {
    if (!this.human || this.muted || !cur) return '';
    const me = myP(cur); const c = (me.hand || []).find(x => x.id === o.id); if (!c) return '';
    this.want(c.name);
    const ci = castInfo(cur, c);
    return `<div class="cnote">🦉 ${isLand(c) ? (me.extra.lands < me.extra.landMax ? 'You can play this as your land drop.' : 'Land drop already used this turn.') : ci.ok ? 'You can cast this now (mana-wise). ' + (instantSpeed(c) ? 'It is instant-speed: you can hold it for opponents\' turns.' : 'Sorcery-speed: only in your main phase.') : 'Not castable yet: ' + esc(ci.why) + '.'}</div>`;
  },
  setup() {
    const b = $('coachbox'); if (!b || b._ready) return; b._ready = true;
    b.innerHTML = `<h2>🦉 Your coach <span class="hint" id="cstat"></span></h2><div id="cbody"></div>
      <div class="cbtns"><button class="go alt sm" id="cgot" title="The coach goes quiet from your next turn until you press Help">✋ I got this</button><button class="go sm" id="chelp" title="Bring the coach back">💡 Help</button>
      <select id="cmode" title="When may the coach interrupt you?"><option value="always">Interrupt on any mistake</option><option value="sometimes">Let some mistakes happen</option><option value="blunders">Interrupt only blunders</option><option value="never">Never interrupt — debrief only</option></select></div>`;
    $('cmode').value = this.mode;
    $('cmode').onchange = e => { this.mode = e.target.value; LS('horde_coach_mode', this.mode); };
    $('cgot').onclick = () => { this.armed = true; this.armTurn = cur ? cur.turn : 0; this.refresh(); };
    $('chelp').onclick = () => { this.armed = false; this.muted = false; this.on = true; LS('horde_coach', 'on'); this.refresh(); if (typeof pendingAsk !== 'undefined' && pendingAsk) this.decorate(pendingAsk); };
    const h = document.createElement('div'); h.id = 'hey'; document.body.appendChild(h);
  },
  decorate(a) {
    if (!this.human) { this.human = true; $('coachbox').style.display = 'block'; this.setup(); }
    this.ask = a; this.refresh(); decorateChoices(a);
    const adv = this.lastAdvice;
    if (adv && !this.muted && this.on) {
      document.querySelectorAll('#opts .opt').forEach(b => { if (adv.rec.has(+b.dataset.i)) b.classList.add('rec'); });
    }
  },
  refresh() {
    if (!this.human) return; this.setup();
    const stat = $('cstat'), body = $('cbody'); if (!stat) return;
    const s = cur; if (!s) return;
    const a = (typeof pendingAsk !== 'undefined' && pendingAsk && !queue.length && pendingAsk) || null;
    this.lastAdvice = null;
    if (this.muted || !this.on) { stat.textContent = '— resting'; body.innerHTML = '<span style="color:var(--dim)">The coach is resting. Press <b>Help</b> any time and it will explain what you are looking at.</span>'; this.glow(null); return; }
    stat.textContent = this.armed ? '— will rest from your next turn' : '';
    const me = myP(s);
    if (a && me) {
      const adv = this.lastAdvice = advise(a, s);
      body.innerHTML = `<div class="head">${adv.head}</div><ul>${adv.lines.map(x => `<li>${x}</li>`).join('')}</ul>${this.handReport(s)}`;
      this.glow(adv);
      // ensure every hand card's oracle is being loaded so later hints get richer
      me.hand.forEach(c => this.want(c.name));
    } else if (me) {
      const info = { }; body.innerHTML = `<div class="head">${esc(nameOf(s.active))}'s turn · ${esc((s.step || '').toLowerCase().replace(/_/g, ' '))}</div><ul><li>${s.stack.length ? 'Something is on the stack: <b>' + esc(s.stack[0].name) + '</b>. I\'ll explain when you can respond.' : 'Waiting for the next decision. I\'ll speak up when it\'s yours.'}</li></ul>${this.handReport(s)}`;
      this.glow(null);
    }
  },
  glow(adv) {
    document.querySelectorAll('#hand .card').forEach(el => { el.classList.remove('coach-ok', 'coach-land', 'coach-no'); if (!adv) return; const id = el.dataset.id; if (adv.glow.land.has(id)) el.classList.add('coach-land'); else if (adv.glow.ok.has(id)) el.classList.add('coach-ok'); else if (adv.glow.no.has(id)) el.classList.add('coach-no'); });
  },
  handReport(s) {
    const me = myP(s); if (!me.hand.length) return '';
    const rows = me.hand.map(c => { this.want(c.name); const ci = castInfo(s, c); const status = isLand(c) ? (me.extra.lands < me.extra.landMax ? '<span class="ok">land drop available</span>' : '<span class="mid">land drop used</span>') : ci.ok ? '<span class="ok">castable</span>' : `<span class="no">${esc(ci.why)}</span>`; return `<div class="hc"><b>${esc(c.name)}</b> ${pips(c.cost || '')} · ${status}<small>${esc(roleLine(c))}</small></div>`; }).join('');
    return `<details open><summary>Your hand, card by card (${me.hand.length})</summary>${rows}</details>`;
  },
  onRender(p, s) {
    if (!this.human) return;
    // "I got this": rest from the next round
    if (this.armed && s.active === s.viewer && s.turn > this.armTurn) { this.muted = true; this.armed = false; }
    // table-wide attack check at blockers step — same function for every seat, including you
    if (s.step === 'DECLARE_BLOCKERS' && (!p || p.step !== 'DECLARE_BLOCKERS' || p.turn !== s.turn)) {
      const key = s.turn; (s.combat || []).forEach(g => g.attackers.forEach(id => { const x = s.battlefield.find(y => y.id === id); if (!x) return; const r = attackRisk(s, x, g.defender); const who = nameOf(x.ctrl); const t = this.round[who] = this.round[who] || { atk: 0, bad: 0 }; t.atk++; if (r.kind === 'loss') t.bad++; })); void key;
    }
    // turn boundary: audit the turn that just ended, then debrief
    if (p && p.turn !== s.turn) {
      if (this.on && !this.muted && p.active === p.viewer) {
        // the end-of-turn state is authoritative for land/mana items; drop mid-turn guesses that were later fixed
        const stale = new Set(['Missed land drop', 'Unused mana', 'Mana left unused']);
        this.debt = this.debt.filter(i => !stale.has(i.title) || i.turn !== p.turn);
        this.debt.push(...audit(p));
      }
      if (this.debt.length && this.on && !this.muted) this.debrief(s);
      this.debt = [];
    }
    this.refresh();
  },
  dialogHtml(issues, title, intro) {
    const icon = i => i.sev >= 3 ? '🛑' : i.sev === 2 ? '⚠️' : '💡';
    return `<div class="win"><h3>✋ ${title}</h3><div style="color:#d8caa0;font-size:13px">${intro}</div>${issues.map(i => `<div class="iss s${i.sev}"><div><b>${icon(i)} ${esc(i.title)}</b></div><div class="row"><span class="lbl">What you did</span>${esc(i.did)}</div><div class="row"><span class="lbl">Why it matters</span>${esc(i.why)}</div><div class="row good"><span class="lbl">Better</span>${esc(i.better)}</div></div>`).join('')}`;
  },
  gate(a, choice, auto) {
    if (!this.human || !this.on || this.muted) return Promise.resolve(true);
    const issues = review(a, choice, auto);
    if (!issues.length) return Promise.resolve(true);
    const top = Math.max(...issues.map(i => i.sev));
    const roll = ((a.id * 2654435761) >>> 0) % 100;
    const interrupt = this.mode === 'never' ? false : top >= 3 ? true : top === 2 && (this.mode === 'always' || (this.mode === 'sometimes' && roll < 55));
    if (!interrupt) { this.debt.push(...issues.map(i => ({ ...i, letThrough: true }))); return Promise.resolve(true); }
    return new Promise(res => {
      const h = $('hey');
      h.innerHTML = this.dialogHtml(issues, 'Hey, wait!', 'Before you lock that in — I noticed something:') + `<div class="btns"><button class="go" id="hychange">Let me change it</button><button class="go alt" id="hyanyway">Do it anyway</button></div></div>`;
      h.style.display = 'flex';
      $('hychange').onclick = () => { h.style.display = 'none'; res(false); };
      $('hyanyway').onclick = () => { h.style.display = 'none'; this.debt.push(...issues.map(i => ({ ...i, overridden: true }))); res(true); };
    });
  },
  debrief(s) {
    const h = $('hey'); const issues = this.debt.slice().sort((x, y) => y.sev - x.sev);
    const tallyRows = Object.entries(this.round).map(([k, v]) => `<div class="row">${esc(k)}: ${v.atk} attack${v.atk === 1 ? '' : 's'}, ${v.bad} risky</div>`).join('');
    this.round = {};
    h.innerHTML = this.dialogHtml(issues, 'Hey, wait — before the next turn', 'Here is what I let slide (or you chose to overrule), and how it should have gone. Take a moment, then continue.') +
      (tallyRows ? `<div class="iss s1"><b>📋 Table check</b> — the same attack checklist, applied to everyone this round<br>${tallyRows}</div>` : '') +
      `<div class="btns"><button class="go" id="hygot">Got it — continue</button><button class="go alt" id="hylearn">Show me the rule</button></div></div>`;
    h.style.display = 'flex';
    paused = true; $('pause').textContent = '▶ Play';
    $('hygot').onclick = () => { h.style.display = 'none'; paused = false; $('pause').textContent = '⏸ Pause'; };
    $('hylearn').onclick = () => { h.style.display = 'none'; Learn.open('turn'); paused = false; $('pause').textContent = '⏸ Pause'; };
  }
};
Coach._choices = choices; Coach._review = review; Coach._advise = advise; Coach._audit = audit;
// the coach box is hidden until a human decision appears (spectating needs no coach)
})();
