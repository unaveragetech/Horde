/* The loading screen.  On a phone it first shows while the app unpacks and starts its server (splash.html),
 * then stays over the table until the rules engine has dealt the game. */
(() => {
const TIPS = [
  'Your commander can be cast from the command zone. Each extra cast costs two more.',
  'Twenty-one combat damage from one commander knocks a player out.',
  'Tap “?” beside any choice and the tutor explains it.',
  'The last spell onto the stack resolves first.',
  'The Deck Dungeon plays your deck over and over to find its weak cards.',
  'Creatures that just arrived cannot attack, but they can still block.',
  'A hand with two to four lands is usually worth keeping.',
];
const onPhoneStart = !!window.HordeSplash;
document.body.insertAdjacentHTML('beforeend', `<div id="boot"><div class="bfan">${['W', 'U', 'B', 'R', 'G'].map((c, i) => `<i class="m${c}" style="--i:${i}"></i>`).join('')}</div>
<h1>HORDE</h1><p class="bsub">Commander at your table</p>
<div class="bbar"><b></b></div><p id="bstage" role="status"></p><p id="btip"></p>
<button id="bskip" hidden>Show the table</button></div>`);
const style = document.createElement('style');
style.textContent = `#boot{position:fixed;inset:0;z-index:65;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:6px;padding:24px;box-sizing:border-box;text-align:center;font-family:system-ui,sans-serif;color:#e6e9f0;background:radial-gradient(circle at 50% 35%,#2a2070,#10131a 70%);transition:opacity .5s}
#boot.out{opacity:0;pointer-events:none}
#boot .bfan{position:relative;width:220px;height:120px}
#boot .bfan i{position:absolute;left:80px;top:10px;width:60px;height:88px;border-radius:7px;border:2px solid #e3b960;box-sizing:border-box;transform-origin:50% 130%;animation:bfan 3.2s ease-in-out infinite;animation-delay:calc(var(--i) * .08s);box-shadow:0 4px 14px #0008}
#boot .mW{background:#e8e0c4}#boot .mU{background:#2467b0}#boot .mB{background:#3a2f45}#boot .mR{background:#b0402c}#boot .mG{background:#2b7a46}
@keyframes bfan{0%,100%{transform:rotate(calc((var(--i) - 2) * 5deg))}50%{transform:rotate(calc((var(--i) - 2) * 24deg))}}
#boot h1{margin:8px 0 0;font:700 40px Georgia,serif;letter-spacing:.22em;color:#ffe9ad;text-shadow:0 0 24px #e3b96077}
#boot .bsub{margin:0 0 18px;color:#a9b0d6;font-size:13px}
#boot .bbar{width:min(300px,80vw);height:8px;border-radius:8px;background:#ffffff1c;overflow:hidden}
#boot .bbar b{display:block;height:100%;width:4%;background:linear-gradient(90deg,#d69f35,#ffe9ad);transition:width .6s}
#boot #bstage{margin:8px 0;font-size:15px;min-height:20px;white-space:pre-line}
#boot #btip{max-width:320px;min-height:40px;margin:14px 0 0;font-size:13px;line-height:1.45;color:#a9b0d6}
#boot button{margin-top:8px;padding:9px 18px;border-radius:10px;border:1px solid #e3b96088;background:none;color:#ffe9ad}
@media(prefers-reduced-motion:reduce){#boot .bfan i{animation:none;transform:rotate(calc((var(--i) - 2) * 16deg))}}`;
document.head.append(style);

const el = document.getElementById('boot'), bar = el.querySelector('b'), say = el.querySelector('#bstage');
let at = onPhoneStart ? 4 : 58, ceiling = onPhoneStart ? 30 : 75, tip = Math.floor(Math.random() * TIPS.length), finished = false;
const nextTip = () => { el.querySelector('#btip').textContent = TIPS[tip++ % TIPS.length]; };
nextTip();
const tips = setInterval(nextTip, 5000);
// the bar creeps toward the end of the current stage, so it never looks stuck
const creep = setInterval(() => { at += (ceiling - at) * 0.04; bar.style.width = at + '%'; }, 250);
const stop = () => { clearInterval(tips); clearInterval(creep); };

window.Boot = {
  stage(from, to, text) { at = Math.max(at, from); ceiling = to; say.textContent = text; },
  fail(text) { stop(); say.textContent = text; bar.parentElement.hidden = true; },
  done() {
    if (finished) return;
    finished = true; stop(); bar.style.width = '100%'; el.classList.add('out');
    setTimeout(() => el.remove(), 600);
  },
};
if (onPhoneStart) return;

// on the game page: gone as soon as the engine has sent the table or a question
window.Boot.stage(58, 92, 'Waking the rules engine and shuffling up…');
const watch = setInterval(() => {
  /* global cur, pendingAsk */
  if ((typeof cur !== 'undefined' && cur) || (typeof pendingAsk !== 'undefined' && pendingAsk) || (typeof endSeen !== 'undefined' && endSeen)) { clearInterval(watch); window.Boot.done(); }
}, 200);
const skip = el.querySelector('#bskip');
setTimeout(() => { skip.hidden = false; }, 20000);
skip.onclick = () => { clearInterval(watch); window.Boot.done(); };
})();
