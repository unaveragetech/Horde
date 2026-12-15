/* Sound for the table: effects for every game action, adaptive music and ambience.
 *
 * Every cue is synthesised with WebAudio, so it works with no audio files at all.  Any cue or music mood is
 * replaced by a recording when one is present: put files in web/sounds/ and name them in web/sounds/manifest.json,
 *   {"cues": {"death": ["death1.mp3", "death2.mp3"]}, "music": {"calm": "calm.mp3"}}
 */
(() => {
const KEY = 'horde_sound';
const cfg = { on: true, master: 0.8, sfx: 0.9, music: 0.35, ambience: 0.35, ui: 0.5 };
try { Object.assign(cfg, JSON.parse(localStorage.getItem(KEY) || '{}')); } catch (e) { }
const save = () => { try { localStorage.setItem(KEY, JSON.stringify(cfg)); } catch (e) { } };

let ac = null, bus = {}, verb = null, noiseBuf = null;
const samples = { cues: {}, music: {} };

/* ------------------------------------------------------------------ engine */
function boot() {
  if (ac) { if (ac.state === 'suspended' && !document.hidden) ac.resume(); return; }
  const Ctx = window.AudioContext || window.webkitAudioContext;
  if (!Ctx) return;
  ac = new Ctx();
  const comp = ac.createDynamicsCompressor(); comp.connect(ac.destination);
  bus.master = ac.createGain(); bus.master.connect(comp);
  for (const k of ['sfx', 'music', 'ambience', 'ui']) { bus[k] = ac.createGain(); bus[k].connect(bus.master); }
  // a small hall: decaying noise as the impulse
  const len = ac.sampleRate * 1.8, ir = ac.createBuffer(2, len, ac.sampleRate);
  for (let c = 0; c < 2; c++) { const d = ir.getChannelData(c); for (let i = 0; i < len; i++) d[i] = (Math.random() * 2 - 1) * Math.pow(1 - i / len, 3); }
  verb = ac.createConvolver(); verb.buffer = ir;
  const wet = ac.createGain(); wet.gain.value = 0.35; verb.connect(wet); wet.connect(bus.master);
  noiseBuf = ac.createBuffer(1, ac.sampleRate * 2, ac.sampleRate);
  const n = noiseBuf.getChannelData(0); for (let i = 0; i < n.length; i++) n[i] = Math.random() * 2 - 1;
  volumes(); loadSamples(); Music.start(); Ambience.start();
}
function volumes() {
  if (!ac) return;
  const t = ac.currentTime;
  bus.master.gain.setTargetAtTime(cfg.on ? cfg.master : 0, t, 0.05);
  for (const k of ['sfx', 'music', 'ambience', 'ui']) bus[k].gain.setTargetAtTime(cfg[k], t, 0.05);
}
/* how loud (peak) and how long a recording may be, per cue; the files come at all sorts of levels */
const LEVEL = { click: 0.22, token: 0.3, counter: 0.3, draw: 0.4, discard: 0.35, artifact: 0.35, bounce: 0.35, poison: 0.35, myturn: 0.45, bighit: 0.8, commander: 0.7, victory: 0.7, eliminated: 0.7 };
const LENGTH = { click: 0.25, draw: 0.6, discard: 0.7, token: 0.5, damage: 0.8, hit: 1, block: 1.2, attack: 1.2, land: 1.5, commander: 3.5, victory: 6, defeat: 4, monarch: 3 };
const CAST = new Set(['creature', 'instant', 'sorcery', 'enchantment', 'planeswalker', 'commander', 'land']);

/* skip the silence at the start and find the gain that brings the file to its level */
function prepare(cue, buffer) {
  let peak = 0, first = -1;
  const d = buffer.getChannelData(0);
  for (let i = 0; i < d.length; i++) { const v = Math.abs(d[i]); if (v > peak) peak = v; if (first < 0 && v > 0.02) first = i; }
  return { buffer, from: Math.max(0, first) / buffer.sampleRate, gain: Math.min(4, (LEVEL[cue] || 0.55) / (peak || 1)) };
}
async function loadSamples() {
  let m;
  try { const r = await fetch('/sounds/manifest.json'); if (!r.ok) return; m = await r.json(); }
  catch (e) { return; /* no recordings: the synthesiser covers everything */ }
  const get = f => fetch('/sounds/' + encodeURIComponent(f)).then(r => { if (!r.ok) throw new Error(f); return r; });
  // a file that fails to load leaves its cue to the synthesiser
  for (const [cue, files] of Object.entries(m.cues || {})) [].concat(files).forEach(async f => {
    try { const s = prepare(cue, await ac.decodeAudioData(await (await get(f)).arrayBuffer())); (samples.cues[cue] ||= []).push(s); }
    catch (e) { console.warn('sound', f, e); }
  });
  // music is streamed, not decoded: minutes of raw audio would be hundreds of MB on a phone
  // several songs to a mood; each is fetched only when its turn comes
  for (const [mood, files] of Object.entries(m.music || {})) samples.music[mood] = [].concat(files);
}

function out(o, node) {
  let last = node;
  if (o.pan) { const p = ac.createStereoPanner(); p.pan.value = o.pan; last.connect(p); last = p; }
  last.connect(bus[o.bus || 'sfx']);
  if (o.verb) { const s = ac.createGain(); s.gain.value = o.verb; last.connect(s); s.connect(verb); }
}
function envelope(o, t) {
  const g = ac.createGain(), a = o.a ?? 0.005, d = o.d ?? 0.3, v = o.v ?? 0.3;
  g.gain.setValueAtTime(0.0001, t);
  g.gain.linearRampToValueAtTime(v, t + a);
  g.gain.exponentialRampToValueAtTime(0.0001, t + a + d);
  return [g, a + d + 0.05];
}
/* one oscillator note; `to` bends the pitch, `fm` adds a bell-like modulator */
function tone(f, o = {}) {
  const t = ac.currentTime + (o.at || 0), [g, len] = envelope(o, t), s = ac.createOscillator();
  s.type = o.type || 'sine'; s.frequency.setValueAtTime(f, t);
  if (o.to) s.frequency.exponentialRampToValueAtTime(o.to, t + len);
  if (o.fm) { const m = ac.createOscillator(), mg = ac.createGain(); m.frequency.value = f * o.fm; mg.gain.value = f * (o.depth || 1); m.connect(mg); mg.connect(s.frequency); m.start(t); m.stop(t + len); }
  s.connect(g); out(o, g); s.start(t); s.stop(t + len);
}
/* filtered noise: whooshes, thuds, paper, fire */
function noise(o = {}) {
  const t = ac.currentTime + (o.at || 0), [g, len] = envelope(o, t), s = ac.createBufferSource(), f = ac.createBiquadFilter();
  s.buffer = noiseBuf; s.loop = true;
  f.type = o.filter || 'bandpass'; f.Q.value = o.q ?? 1; f.frequency.setValueAtTime(o.f || 1000, t);
  if (o.to) f.frequency.exponentialRampToValueAtTime(o.to, t + len);
  s.connect(f); f.connect(g); out(o, g); s.start(t, Math.random()); s.stop(t + len);
}
const midi = n => 440 * Math.pow(2, (n - 69) / 12);
const chord = (notes, o = {}) => notes.forEach((n, i) => tone(midi(n), { ...o, at: (o.at || 0) + i * (o.gap || 0) }));

/* ------------------------------------------------------------------ cues */
const R = (a, b) => a + Math.random() * (b - a);
/* each color has its own voice, used when its spells are cast and its lands arrive */
const VOICE = {
  W: o => { chord([72, 76, 79, 84], { ...o, type: 'triangle', d: 0.9, v: 0.09, gap: 0.04, verb: 0.8 }); },
  U: o => { for (let i = 0; i < 5; i++) tone(R(700, 1500), { ...o, at: i * 0.05, to: R(250, 600), d: 0.16, v: 0.1, verb: 0.7 }); noise({ ...o, filter: 'lowpass', f: 500, to: 2500, a: 0.15, d: 0.5, v: 0.12 }); },
  B: o => { chord([40, 46, 51], { ...o, type: 'sawtooth', a: 0.12, d: 0.8, v: 0.07, verb: 0.9 }); noise({ ...o, f: 250, to: 90, q: 4, a: 0.2, d: 0.7, v: 0.2 }); },
  R: o => { noise({ ...o, filter: 'lowpass', f: 3500, to: 200, d: 0.55, v: 0.4 }); for (let i = 0; i < 8; i++) noise({ ...o, at: R(0, 0.4), f: R(1500, 5000), q: 8, d: 0.03, v: 0.25 }); },
  G: o => { chord([55, 62, 67], { ...o, type: 'triangle', d: 0.6, v: 0.13, gap: 0.07, verb: 0.5 }); noise({ ...o, f: 400, to: 1200, q: 2, a: 0.1, d: 0.4, v: 0.15 }); },
  C: o => { tone(620, { ...o, fm: 2.4, depth: 2, d: 0.5, v: 0.12, verb: 0.6 }); },
};
const colorsOf = c => (c && c.col) ? c.col.split('').filter(k => VOICE[k]) : ['C'];
const voice = (card, o) => colorsOf(card).slice(0, 2).forEach((k, i) => VOICE[k]({ ...o, at: (o.at || 0) + i * 0.12 }));
const thud = (o, f = 120, v = 0.5) => { tone(f, { ...o, to: 40, d: 0.22, v }); noise({ ...o, filter: 'lowpass', f: 900, to: 100, d: 0.12, v: v * 0.6 }); };
const swish = (o, from = 600, to = 3000, v = 0.25) => noise({ ...o, f: from, to, q: 1.5, a: 0.06, d: 0.2, v });
const paper = (o, v = 0.2) => noise({ ...o, filter: 'highpass', f: R(1800, 3200), d: R(0.05, 0.09), v });
const clang = (o, v = 0.2) => { tone(R(880, 1100), { ...o, type: 'square', fm: 1.41, depth: 3, d: 0.18, v: v * 0.5, verb: 0.4 }); noise({ ...o, f: 5000, q: 3, d: 0.08, v }); };
const coin = o => { tone(1318, { ...o, d: 0.12, v: 0.15 }); tone(1760, { ...o, at: (o.at || 0) + 0.07, d: 0.25, v: 0.15, verb: 0.3 }); };

const CUES = {
  // mana and permanents
  land: (o, c) => { thud(o, 95, 0.4); voice(c, { ...o, at: (o.at || 0) + 0.08 }); },
  tap: o => { tone(R(380, 430), { ...o, type: 'square', to: 210, d: 0.06, v: 0.07 }); paper(o, 0.08); },
  mana: o => { tone(R(900, 1000), { ...o, to: 1800, d: 0.18, v: 0.08, verb: 0.5 }); },
  untap: o => { [0, 1, 2].forEach(i => tone(520 + i * 160, { ...o, at: (o.at || 0) + i * 0.05, d: 0.09, v: 0.06 })); },
  // casting
  creature: (o, c) => { swish(o, 300, 1800); voice(c, { ...o, at: (o.at || 0) + 0.12 }); },
  instant: (o, c) => { swish(o, 1200, 7000, 0.35); voice(c, { ...o, at: (o.at || 0) + 0.05 }); },
  sorcery: (o, c) => { noise({ ...o, filter: 'lowpass', f: 150, to: 2500, a: 0.4, d: 0.3, v: 0.3 }); voice(c, { ...o, at: (o.at || 0) + 0.4 }); },
  artifact: o => { clang(o, 0.14); chord([69, 76], { ...o, at: 0.1, type: 'square', d: 0.15, v: 0.06, gap: 0.08 }); },
  enchantment: (o, c) => { for (let i = 0; i < 7; i++) tone(midi(72 + [0, 2, 4, 7, 9][i % 5] + (i > 4 ? 12 : 0)), { ...o, at: i * 0.06, d: 0.5, v: 0.06, verb: 1 }); voice(c, { ...o, at: 0.3 }); },
  planeswalker: (o, c) => { chord([48, 55, 60, 67, 72], { ...o, type: 'sawtooth', a: 0.25, d: 1.2, v: 0.05, verb: 0.9 }); voice(c, { ...o, at: 0.5 }); },
  commander: (o, c) => { thud(o, 80, 0.6); [[55, 59, 62], [60, 64, 67], [67, 71, 74]].forEach((ch, i) => chord(ch, { ...o, at: i * 0.17, type: 'sawtooth', a: 0.03, d: i === 2 ? 1.1 : 0.2, v: 0.07, verb: 0.7 })); voice(c, { ...o, at: 0.6 }); },
  ability: o => { tone(990, { ...o, fm: 3, depth: 1.5, d: 0.35, v: 0.1, verb: 0.6 }); tone(1480, { ...o, at: 0.07, d: 0.25, v: 0.07, verb: 0.6 }); },
  // the stack
  resolve: o => { chord([72, 79, 84], { ...o, d: 0.45, v: 0.1, gap: 0.035, verb: 0.7 }); },
  countered: o => { tone(500, { ...o, type: 'sawtooth', to: 70, d: 0.45, v: 0.18 }); noise({ ...o, at: 0.05, f: 2000, to: 150, q: 5, d: 0.4, v: 0.25 }); },
  // arrivals and departures
  enter: o => { thud(o, 150, 0.22); tone(660, { ...o, at: 0.03, to: 880, d: 0.15, v: 0.06 }); },
  token: o => { [0, 1, 2].forEach(i => tone(R(600, 900), { ...o, at: i * 0.045, type: 'triangle', to: 1300, d: 0.08, v: 0.09 })); },
  death: o => { thud(o, 110, 0.45); tone(R(260, 320), { ...o, type: 'sawtooth', to: 55, d: 0.6, v: 0.1, verb: 0.6 }); noise({ ...o, at: 0.08, filter: 'lowpass', f: 700, to: 80, d: 0.5, v: 0.2 }); },
  exile: o => { noise({ ...o, f: 6000, to: 200, q: 6, a: 0.02, d: 0.8, v: 0.25, verb: 1 }); tone(1200, { ...o, to: 100, d: 0.8, v: 0.09, verb: 1 }); },
  bounce: o => { tone(220, { ...o, to: 880, d: 0.22, v: 0.16 }); swish({ ...o, at: 0.05 }, 800, 4000, 0.15); },
  counter: o => { tone(740, { ...o, type: 'triangle', to: 1100, d: 0.12, v: 0.12 }); },
  buff: o => { chord([64, 68, 71, 76], { ...o, type: 'triangle', d: 0.2, v: 0.08, gap: 0.05 }); },
  nerf: o => { chord([71, 66, 63, 59], { ...o, type: 'triangle', d: 0.2, v: 0.08, gap: 0.05 }); },
  // combat
  attack: o => { swish(o, 400, 2400, 0.3); clang({ ...o, at: 0.14 }, 0.12); thud({ ...o, at: 0.02 }, 70, 0.35); },
  block: o => { clang(o, 0.3); thud({ ...o, at: 0.02 }, 130, 0.3); },
  hit: o => { swish(o, 2500, 500, 0.2); thud({ ...o, at: 0.12 }, 130, 0.5); },
  damage: o => { noise({ ...o, f: R(700, 1000), q: 2, d: 0.1, v: 0.35 }); tone(180, { ...o, to: 70, d: 0.14, v: 0.25 }); },
  // players
  hurt: o => { thud(o, 90, 0.55); tone(200, { ...o, type: 'sawtooth', to: 130, d: 0.25, v: 0.1 }); },
  bighit: o => { thud(o, 70, 0.8); noise({ ...o, filter: 'lowpass', f: 2000, to: 60, d: 0.7, v: 0.45, verb: 0.5 }); },
  hurtme: o => { thud(o, 75, 0.7); chord([46, 47], { ...o, type: 'sawtooth', d: 0.45, v: 0.12 }); },
  heal: o => { chord([67, 71, 74, 79], { ...o, d: 0.6, v: 0.09, gap: 0.08, verb: 0.8 }); },
  poison: o => { for (let i = 0; i < 6; i++) tone(R(120, 260), { ...o, at: i * 0.07, to: R(300, 500), d: 0.08, v: 0.16 }); },
  lowlife: o => { [0, 0.22].forEach(at => thud({ ...o, at }, 60, 0.6)); },
  cmddamage: o => { chord([45, 51, 57], { ...o, type: 'sawtooth', a: 0.02, d: 0.6, v: 0.1, verb: 0.6 }); },
  eliminated: o => { [57, 53, 50, 45].forEach((n, i) => tone(midi(n), { ...o, at: i * 0.22, type: 'sawtooth', d: 0.5, v: 0.11, verb: 0.8 })); thud({ ...o, at: 0.9 }, 50, 0.7); },
  monarch: o => { [67, 72, 76, 79].forEach((n, i) => tone(midi(n), { ...o, at: i * 0.1, type: 'square', d: 0.25, v: 0.06, verb: 0.6 })); },
  // cards
  draw: o => { swish(o, 1500, 4000, 0.18); paper({ ...o, at: 0.1 }, 0.25); },
  drawothers: o => { paper(o, 0.1); },
  shuffle: o => { for (let i = 0; i < 16; i++) paper({ ...o, at: i * 0.028 + R(0, 0.012) }, 0.22); thud({ ...o, at: 0.52 }, 160, 0.2); },
  discard: o => { swish(o, 2500, 600, 0.18); paper({ ...o, at: 0.14 }, 0.15); },
  mill: o => { [0, 0.07, 0.14].forEach(at => { swish({ ...o, at }, 2000, 500, 0.12); }); },
  search: o => { for (let i = 0; i < 7; i++) paper({ ...o, at: i * 0.06 }, 0.16); coin({ ...o, at: 0.45 }); },
  // turn structure and prompts
  myturn: o => { chord([60, 67, 72, 76], { ...o, type: 'triangle', d: 0.9, v: 0.13, gap: 0.09, verb: 0.8 }); },
  turn: o => { tone(330, { ...o, type: 'triangle', d: 0.3, v: 0.07, verb: 0.5 }); },
  phase: o => { tone(1500, { ...o, d: 0.03, v: 0.025 }); },
  combatphase: o => { thud(o, 70, 0.4); thud({ ...o, at: 0.16 }, 70, 0.3); },
  priority: o => { tone(880, { ...o, d: 0.18, v: 0.13, verb: 0.4 }); tone(1174, { ...o, at: 0.1, d: 0.3, v: 0.13, verb: 0.4 }); },
  respond: o => { [988, 988, 1318].forEach((f, i) => tone(f, { ...o, at: i * 0.1, type: 'triangle', d: 0.12, v: 0.14 })); },
  warning: o => { [0, 0.18].forEach(at => chord([58, 64], { ...o, at, type: 'square', d: 0.14, v: 0.1 })); },
  victory: o => { [[60, 64, 67], [65, 69, 72], [67, 71, 74], [72, 76, 79, 84]].forEach((c, i) => chord(c, { ...o, at: i * 0.28, type: 'sawtooth', a: 0.02, d: i === 3 ? 2 : 0.35, v: 0.07, verb: 0.8 })); },
  defeat: o => { [[57, 60, 64], [53, 57, 60], [52, 56, 59], [45, 48, 52]].forEach((c, i) => chord(c, { ...o, at: i * 0.45, type: 'triangle', a: 0.05, d: i === 3 ? 2.2 : 0.5, v: 0.11, verb: 0.9 })); },
  // interface
  click: o => { tone(620, { ...o, type: 'triangle', d: 0.04, v: 0.12 }); },
  open: o => { swish(o, 500, 2200, 0.12); },
  close: o => { swish(o, 2200, 500, 0.1); },
  select: o => { tone(784, { ...o, to: 1046, d: 0.08, v: 0.13 }); },
  right: o => { coin(o); },
  wrong: o => { tone(160, { ...o, type: 'square', d: 0.18, v: 0.12 }); },
};
const UI_CUES = new Set(['click', 'open', 'close', 'select', 'right', 'wrong', 'priority', 'respond', 'warning']);

const recent = new Map();
const played = [];       // for tests and the sound board
function play(name, opts = {}, card) {
  played.push(name); if (played.length > 300) played.shift();
  if (!ac || !cfg.on || ac.state !== 'running' || !CUES[name]) return;
  const now = ac.currentTime + (opts.at || 0);
  if (Math.abs(now - (recent.get(name) ?? -9)) < 0.09) return;          // ten tokens dying are one sound
  recent.set(name, now);
  const o = { bus: UI_CUES.has(name) ? 'ui' : 'sfx', ...opts };
  const rec = samples.cues[name];
  if (rec && rec.length) {
    const r = rec[Math.floor(Math.random() * rec.length)], s = ac.createBufferSource(), g = ac.createGain();
    const len = Math.min(r.buffer.duration - r.from, LENGTH[name] || 2.5);
    s.buffer = r.buffer; s.playbackRate.value = R(0.96, 1.04);
    g.gain.setValueAtTime(r.gain, now); g.gain.setValueAtTime(r.gain, now + len * 0.7); g.gain.linearRampToValueAtTime(0, now + len);
    s.connect(g); out(o, g); s.start(now, r.from); s.stop(now + len);
    if (CAST.has(name) && card) voice(card, { ...o, bus: 'sfx', at: (o.at || 0) + 0.1 });   // the color is still heard
    return;
  }
  CUES[name](o, card);
}

/* ------------------------------------------------------------------ music */
const SCALES = { calm: [0, 2, 4, 7, 9], study: [0, 2, 4, 7, 11], tension: [0, 2, 3, 7, 8], peril: [0, 1, 3, 6, 7], triumph: [0, 4, 5, 7, 11] };
const MOODS = {
  calm: { bpm: 66, prog: [0, -3, 5, 7], mel: 0.35, drum: 0, wave: 'triangle' },
  study: { bpm: 74, prog: [0, 5, -3, 5], mel: 0.25, drum: 0, wave: 'sine' },
  tension: { bpm: 96, prog: [0, 0, -4, -2], mel: 0.5, drum: 1, wave: 'sawtooth' },
  peril: { bpm: 118, prog: [0, 1, 0, -2], mel: 0.55, drum: 2, wave: 'sawtooth' },
  triumph: { bpm: 90, prog: [0, 5, 7, 0], mel: 0.7, drum: 1, wave: 'triangle' },
};
const ROOT = { W: 60, U: 57, B: 53, R: 55, G: 50, C: 52 };
const Music = {
  mood: 'calm', root: 55, beat: 0, next: 0, loop: null,
  start() { this.next = ac.currentTime + 0.2; setInterval(() => this.tick(), 120); },
  set(mood) {
    if (mood === this.mood) return;
    this.mood = mood;
    this.drop();
  },
  drop() {
    const l = this.loop; this.loop = null;
    if (l) { l.g.gain.setTargetAtTime(0, ac.currentTime, 0.6); setTimeout(() => { l.el.pause(); l.g.disconnect(); }, 2500); }
  },
  /* each mood plays through its songs in a shuffled order, never the same one twice running */
  queues: {}, last: {},
  pick(mood) {
    const all = samples.music[mood];
    let q = this.queues[mood];
    if (!q || !q.length) {
      q = [...all].sort(() => Math.random() - 0.5);
      if (q.length > 1 && q[0] === this.last[mood]) q.push(q.shift());
      this.queues[mood] = q;
    }
    return (this.last[mood] = q.shift());
  },
  skip() { if (this.loop) this.drop(); },
  tick() {
    if (!ac || ac.state !== 'running' || !cfg.on || !cfg.music) { if (ac) this.next = ac.currentTime + 0.2; return; }
    const rec = samples.music[this.mood];
    if (rec && rec.length) {
      if (!this.loop) {
        const el = new Audio('/sounds/' + encodeURIComponent(this.pick(this.mood))), g = ac.createGain();
        g.gain.setValueAtTime(0, ac.currentTime); g.gain.setTargetAtTime(0.7, ac.currentTime, 0.8);
        ac.createMediaElementSource(el).connect(g); g.connect(bus.music); this.loop = { el, g };
        const mine = this.loop, next = () => { if (this.loop === mine) this.drop(); };
        el.onended = next;
        el.onerror = next;
      }
      if (this.loop.el.paused) this.loop.el.play().catch(() => { });
      return;
    }
    const m = MOODS[this.mood], beat = 60 / m.bpm, scale = SCALES[this.mood];
    while (this.next < ac.currentTime + 0.4) {
      const at = this.next - ac.currentTime, step = this.beat % 8, chordRoot = this.root + m.prog[Math.floor(this.beat / 8) % m.prog.length];
      const note = i => chordRoot + scale[i % scale.length] + 12 * Math.floor(i / scale.length);
      const o = { bus: 'music', verb: 0.6 };
      if (step === 0) [0, 2, 3].forEach(i => { tone(midi(note(i)), { ...o, at, type: m.wave, a: beat * 2, d: beat * 6.5, v: m.wave === 'sawtooth' ? 0.035 : 0.09 }); tone(midi(note(i)) * 1.004, { ...o, at, a: beat * 2, d: beat * 6, v: 0.04 }); });
      if (step % 4 === 0 || (m.drum === 2 && step % 2 === 0)) tone(midi(chordRoot - 24), { ...o, at, type: 'triangle', d: beat * 1.6, v: 0.22, verb: 0 });
      if (Math.random() < m.mel) tone(midi(note(Math.floor(R(0, 9))) + 12), { ...o, at: at + (Math.random() < 0.25 ? beat / 2 : 0), d: beat * R(0.8, 2.2), v: 0.07, fm: this.mood === 'study' ? 2 : 0, depth: 0.4, verb: 0.9 });
      if (m.drum) {
        if (step % 4 === 0) thud({ bus: 'music', at }, 75, 0.35);
        if (step % 4 === 2) noise({ bus: 'music', at, f: 1800, q: 1, d: 0.09, v: 0.14 });
        if (m.drum === 2) noise({ bus: 'music', at: at + beat / 2, filter: 'highpass', f: 7000, d: 0.03, v: 0.1 });
      }
      this.next += beat; this.beat++;
    }
  },
};

/* the table's setting follows your commander's color: wind, waves, night, embers or a forest */
const Ambience = {
  color: 'C', nodes: null,
  start() { this.build(); setInterval(() => this.detail(), 900); },
  set(color) { if (color !== this.color) { this.color = color; if (ac) this.build(); } },
  build() {
    if (this.nodes) { const old = this.nodes; old.g.gain.setTargetAtTime(0, ac.currentTime, 0.5); old.s.stop(ac.currentTime + 2); old.l.stop(ac.currentTime + 2); }
    const [type, f, q, v, rate] = { W: ['bandpass', 900, 0.6, 0.10, 0.07], U: ['lowpass', 600, 0.7, 0.30, 0.12], B: ['lowpass', 220, 6, 0.30, 0.05], R: ['lowpass', 380, 1, 0.28, 0.4], G: ['bandpass', 1500, 0.5, 0.08, 0.09], C: ['bandpass', 500, 0.8, 0.10, 0.05] }[this.color];
    const s = ac.createBufferSource(), flt = ac.createBiquadFilter(), g = ac.createGain(), l = ac.createOscillator(), lg = ac.createGain();
    s.buffer = noiseBuf; s.loop = true; flt.type = type; flt.frequency.value = f; flt.Q.value = q;
    g.gain.setValueAtTime(0, ac.currentTime); g.gain.setTargetAtTime(v, ac.currentTime, 1.5);
    l.frequency.value = rate; lg.gain.value = v * 0.6; l.connect(lg); lg.connect(g.gain);
    s.connect(flt); flt.connect(g); g.connect(bus.ambience); s.start(); l.start();
    this.nodes = { s, g, l };
  },
  detail() {
    if (!ac || ac.state !== 'running' || !cfg.on || !cfg.ambience || Math.random() > 0.22) return;
    const o = { bus: 'ambience', pan: R(-0.8, 0.8), verb: 0.8 };
    ({
      W: () => tone(midi([84, 88, 91][Math.floor(R(0, 3))]), { ...o, fm: 2.76, depth: 0.5, d: 2, v: 0.05 }),
      U: () => tone(R(500, 900), { ...o, to: R(1000, 1600), d: 0.09, v: 0.1 }),
      B: () => tone(R(300, 420), { ...o, to: 260, a: 0.4, d: 1.4, v: 0.06 }),
      R: () => { for (let i = 0; i < 4; i++) noise({ ...o, at: R(0, 0.5), f: R(1000, 4000), q: 6, d: 0.025, v: 0.3 }); },
      G: () => { const f = R(2200, 3600); [0, 0.11, 0.22].forEach(at => tone(f, { ...o, at, to: f * 1.25, d: 0.07, v: 0.06 })); },
      C: () => tone(R(180, 240), { ...o, a: 0.8, d: 1.5, v: 0.04 }),
    })[this.color]();
  },
};

/* ------------------------------------------------------------------ the game */
const panOf = (s, pid) => {
  const i = s.order.indexOf(pid), me = s.order.indexOf(s.viewer);
  return [0, -0.55, 0, 0.55][(i - me + s.order.length) % s.order.length] || 0;
};
const isType = (c, t) => c && new RegExp(t, 'i').test(c.types || '');
let dangerWarned = false, over = false;

function moodFor(s) {
  if (over) return;
  const overlay = ['lesson', 'learn', 'build', 'decks'].some(id => { const e = document.getElementById(id); return e && getComputedStyle(e).display !== 'none'; });
  const me = s && s.players.find(p => p.id === s.viewer);
  Music.set(overlay ? 'study' : me && !me.lost && me.life > 0 && me.life <= 10 ? 'peril' : s && /COMBAT|ATTACK|BLOCK/.test(s.step) && (s.combat || []).length ? 'tension' : 'calm');
}

function after(p, s) {
  if (!s) return;
  const me = s.players.find(q => q.id === s.viewer);
  const ident = ((me && me.extra && me.extra.ident) || '')[0];
  Ambience.set(ROOT[ident] ? ident : 'C'); Music.root = ROOT[ident] || 52;
  moodFor(s);
  if (!p) return;
  const commanders = new Set(s.players.flatMap(q => (q.extra && q.extra.cmdrs) || []).map(c => c.name || c));
  if (s.turn !== p.turn || s.active !== p.active) play(s.active === s.viewer ? 'myturn' : 'turn');
  else if (s.step !== p.step) play(s.step === 'BEGIN_COMBAT' ? 'combatphase' : 'phase');

  // the stack: casting by card type, then resolving or being countered
  const oldStack = new Set(p.stack.map(x => x.id)), newStack = new Set(s.stack.map(x => x.id));
  s.stack.filter(o => !oldStack.has(o.id)).forEach(o => {
    const opt = { pan: panOf(s, o.ctrl) };
    const cue = o.kind === 'ability' ? 'ability' : commanders.has(o.name) ? 'commander' : isType(o, 'planeswalker') ? 'planeswalker' : isType(o, 'creature') ? 'creature'
      : isType(o, 'instant') ? 'instant' : isType(o, 'sorcery') ? 'sorcery' : isType(o, 'enchantment') ? 'enchantment' : isType(o, 'artifact') ? 'artifact' : 'creature';
    play(cue, opt, o);
    if (o.ctrl !== s.viewer && (o.targets || []).includes(me && me.name)) play('warning', { at: 0.5 });
  });
  p.stack.filter(o => !newStack.has(o.id)).forEach(o => {
    const spell = o.kind !== 'ability';
    const countered = spell && (s.log || []).some(l => /counter/i.test(l) && l.includes(o.name) && !/\+1\/\+1|counters? on/i.test(l));
    play(countered ? 'countered' : 'resolve', { pan: panOf(s, o.ctrl), at: 0.15 });
  });

  // combat
  const atk = new Set((s.combat || []).flatMap(g => g.attackers)), was = new Set((p.combat || []).flatMap(g => g.attackers));
  const blk = new Set((s.combat || []).flatMap(g => g.blockers)), wasBlk = new Set((p.combat || []).flatMap(g => g.blockers));
  if ([...atk].some(id => !was.has(id))) play('attack', { pan: panOf(s, s.active) });
  if ([...blk].some(id => !wasBlk.has(id))) play('block', { at: 0.1 });
  if (/COMBAT_DAMAGE/.test(s.step) && p.step !== s.step && (p.combat || []).length) play('hit');

  // permanents
  const old = new Map(p.battlefield.map(x => [x.id, x])), now = new Map(s.battlefield.map(x => [x.id, x]));
  let delay = 0;
  const next = () => (delay += 0.07);
  old.forEach((x, id) => {
    if (now.has(id)) return;
    const inZone = z => s.players.some(q => (q[z] || []).some(c => c.id === id));
    play(s.exile.some(c => c.id === id) ? 'exile' : inZone('hand') || inZone('command') ? 'bounce' : 'death', { pan: panOf(s, x.ctrl), at: next() });
  });
  now.forEach((x, id) => {
    const o = old.get(id), opt = { pan: panOf(s, x.ctrl) };
    if (!o) { play(isType(x, 'land') && !isType(x, 'creature') ? 'land' : x.token ? 'token' : 'enter', { ...opt, at: next() }, x); return; }
    if ((x.damage || 0) > (o.damage || 0)) play('damage', { ...opt, at: 0.2 });
    if (x.counters !== o.counters && x.counters) play('counter', { ...opt, at: next() });
    if (o.pt && x.pt && o.pt !== x.pt) { const sum = v => v.split('/').reduce((a, n) => a + (+n || 0), 0); play(sum(x.pt) >= sum(o.pt) ? 'buff' : 'nerf', { ...opt, at: 0.15 }); }
    if (x.tapped && !o.tapped && !atk.has(id)) { play('tap', { ...opt, at: next() }); if (isType(x, 'land')) play('mana', { ...opt, at: 0.12 }); }
    else if (!x.tapped && o.tapped) play('untap', opt);
  });

  // players and their cards
  s.players.forEach(q => {
    const o = p.players.find(z => z.id === q.id); if (!o) return;
    const opt = { pan: panOf(s, q.id) }, mine = q.id === s.viewer, d = q.life - o.life, dealt = p.players.some(z => z.life > 0);
    if (dealt && d < 0) play(d <= -7 ? 'bighit' : mine ? 'hurtme' : 'hurt', { ...opt, at: 0.25 });
    if (dealt && d > 0) play('heal', { ...opt, at: 0.2 });
    if (q.lost && !o.lost) play('eliminated', { ...opt, at: 0.4 });
    const drawn = o.library - q.library, gained = q.handN - o.handN;
    if (drawn > 0 && gained > 0) { for (let i = 0; i < Math.min(drawn, 7); i++) play(mine ? 'draw' : 'drawothers', { ...opt, at: i * 0.13 }); }
    else if (drawn > 0 && (q.graveyard || []).length > (o.graveyard || []).length) play('mill', opt);
    else if (gained < 0 && (q.graveyard || []).length > (o.graveyard || []).length && !s.stack.some(c => c.ctrl === q.id)) play('discard', opt);
    const poison = x => +(/poison\D*(\d+)/i.exec((x.extra && x.extra.counters) || '') || [0, 0])[1];
    if (poison(q) > poison(o)) play('poison', { ...opt, at: 0.3 });
    const cmd = x => Object.values((x.extra && x.extra.cmdrDmg) || {}).reduce((a, b) => a + b, 0);
    if (cmd(q) > cmd(o)) play('cmddamage', { ...opt, at: 0.45 });
    if (mine && !q.lost && q.life > 0 && q.life <= 10 && !dangerWarned) { dangerWarned = true; play('lowlife', { at: 0.9 }); }
    if (mine && q.life > 10) dangerWarned = false;
  });
  (s.log || []).forEach(l => { if (/shuffle/i.test(l)) play(/search/i.test(l) ? 'search' : 'shuffle'); });
  if (s.monarch && s.monarch !== 'null' && s.monarch !== p.monarch) play('monarch');
}

/* hooks into the page: render, prompts, the end of the game, windows and buttons */
const wrap = (name, fn) => { const real = window[name]; if (typeof real === 'function') window[name] = function (...a) { const r = real.apply(this, a); try { fn(r, ...a); } catch (e) { console.warn('sound', e); } return r; }; };
{
  const real = window.render;
  if (typeof real === 'function') window.render = function (s, ...rest) {
    const before = typeof cur !== 'undefined' ? cur : null;
    const r = real.call(this, s, ...rest);
    try { after(before, s); } catch (e) { console.warn('sound', e); }
    return r;
  };
}
wrap('showAsk', (r, a) => play(a.kind === 'priority' && typeof cur !== 'undefined' && cur && cur.stack.length ? 'respond' : 'priority'));
wrap('endPanel', (r, e) => {
  const me = typeof cur !== 'undefined' && cur && cur.players.find(p => p.id === cur.viewer);
  const won = me && String(e.winner).includes(me.name);
  over = true; play(won ? 'victory' : 'defeat');
  if (ac) Music.set(won ? 'triumph' : 'study');
});

const OVERLAYS = ['story', 'learn', 'setup', 'decks', 'build', 'lesson', 'zone', 'offer', 'hey'];
const shown = {};
setInterval(() => {
  OVERLAYS.forEach(id => {
    const e = document.getElementById(id), v = !!e && getComputedStyle(e).display !== 'none';
    if (id in shown && shown[id] !== v) play(v ? (id === 'hey' ? 'warning' : 'open') : 'close');
    shown[id] = v;
  });
  const fb = document.getElementById('lfb'), text = fb ? fb.textContent : '';
  if (text && text !== shown.lfb) play(text.startsWith('✔') ? 'right' : 'wrong');
  shown.lfb = text;
  if (ac) moodFor(typeof cur !== 'undefined' ? cur : null);
}, 250);

addEventListener('pointerdown', boot, true);
addEventListener('keydown', boot, true);
addEventListener('click', e => {
  if (e.target.closest('[data-lib]')) { play('draw'); return; }
  const b = e.target.closest('button,.tab,[data-q]'); if (!b) return;
  play(/shuffle|mulligan/i.test(b.textContent) ? 'shuffle' : b.classList.contains('opt') ? 'select' : 'click');
}, true);
document.addEventListener('visibilitychange', () => { if (!ac) return; if (document.hidden) { ac.suspend(); if (Music.loop) Music.loop.el.pause(); } else ac.resume(); });

/* ------------------------------------------------------------------ settings */
const btn = document.createElement('button');
btn.className = 'go alt sm'; btn.id = 'soundbtn';
const label = () => { btn.textContent = cfg.on ? '🔊 Sound' : '🔇 Sound off'; };
label();
document.getElementById('ctl').append(btn);
const panel = document.createElement('div');
panel.id = 'soundpanel';
panel.innerHTML = `<div class="win"><div class="whead"><h2>Sound</h2><button class="go alt sm" id="spclose">Close</button></div>
<label><input type="checkbox" id="spon"> Sound on</label>
${[['master', 'Overall'], ['sfx', 'Game effects'], ['music', 'Music'], ['ambience', 'Table ambience'], ['ui', 'Buttons and prompts']].map(([k, t]) => `<label class="sl"><span>${t}</span><input type="range" min="0" max="100" data-k="${k}"></label>`).join('')}
<button class="go alt sm" id="snext">⏭ Next song</button>
<p>Music follows the game: calm, tense in combat, urgent when you are at 10 life or less. Try any sound:</p>
<div id="spboard">${Object.keys(CUES).map(k => `<button class="go alt sm" data-cue="${k}">${k}</button>`).join('')}</div></div>`;
document.body.append(panel);
const style = document.createElement('style');
style.textContent = `#soundpanel{position:fixed;inset:0;background:#000b;z-index:58;display:none;align-items:center;justify-content:center}
#soundpanel .win{width:min(520px,96vw);max-height:90vh;overflow:auto;background:linear-gradient(180deg,#171244,#0c0a26);border:1px solid #e3b96088;border-radius:12px;padding:12px 16px}
#soundpanel .whead{display:flex;justify-content:space-between;align-items:center}#soundpanel label{display:block;margin:8px 0}
#soundpanel .sl{display:grid;grid-template-columns:150px 1fr;gap:8px;align-items:center}#spboard{display:flex;flex-wrap:wrap;gap:4px}`;
document.head.append(style);
btn.onclick = () => {
  panel.style.display = 'flex';
  panel.querySelector('#spon').checked = cfg.on;
  panel.querySelectorAll('[data-k]').forEach(i => { i.value = Math.round(cfg[i.dataset.k] * 100); });
};
panel.querySelector('#spclose').onclick = () => { panel.style.display = 'none'; };
panel.onclick = e => {
  if (e.target === panel) panel.style.display = 'none';
  if (e.target.id === 'snext') Music.skip();
  const c = e.target.closest('[data-cue]'); if (c) { recent.clear(); play(c.dataset.cue, { at: 0.05 }, { col: 'WUBRG'[Math.floor(Math.random() * 5)] }); }
};
panel.querySelector('#spon').onchange = e => { cfg.on = e.target.checked; label(); volumes(); save(); };
panel.querySelectorAll('[data-k]').forEach(i => { i.oninput = () => { cfg[i.dataset.k] = i.value / 100; volumes(); save(); }; });

window.Sound = { nextSong: () => Music.skip(), play, cfg, cues: Object.keys(CUES), played, after, get context() { return ac; }, get output() { return bus.master; }, get mood() { return Music.mood; }, CUES, samples, get music() { return Music.loop; } };
})();
