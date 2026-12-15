/* In the Android app: show what a newer release changes, download it with live progress, and install it.
 * Runs on the game page and on the loading screen, so starting the engine never delays the check. */
(() => {
if (!window.HordeNative) return;
const RELEASES = 'https://github.com/unaveragetech/Horde/releases';
let last = 0, release = null, installed = {}, newer = [], samples = [], tip = 0, timer = 0;

const esc = s => String(s).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const clean = v => String(v).replace(/[^\w.-]/g, '');
const mb = n => (n / 1048576).toFixed(n < 104857600 ? 1 : 0);
const $ = id => document.getElementById(id);
const nat = (name, fallback, ...args) => { try { return HordeNative[name] ? HordeNative[name](...args) : fallback; } catch (e) { return fallback; } };

/* release notes are a little markdown: headings, bullets and paragraphs, all escaped */
const bullets = r => String(r.notes || '').split(/\r?\n/).map(l => l.trim()).filter(l => /^[-*] /.test(l)).map(l => l.slice(2));
const notes = r => {
  let html = '', list = false;
  for (const line of String(r.notes || '').split(/\r?\n/).map(l => l.trim())) {
    if (!line || /^Horde is unofficial/i.test(line)) continue;
    const item = /^[-*] /.test(line);
    if (list && !item) { html += '</ul>'; list = false; }
    if (item) { if (!list) { html += '<ul>'; list = true; } html += `<li>${esc(line.slice(2).replace(/\*\*/g, ''))}</li>`; }
    else if (/^#/.test(line)) html += `<h5>${esc(line.replace(/^#+\s*(Horde\s+[\d.]+\s*:?\s*)?/i, '') || 'Changes')}</h5>`;
    else html += `<p>${esc(line.replace(/\*\*/g, ''))}</p>`;
  }
  return html + (list ? '</ul>' : '') || '<p>No notes were published for this version.</p>';
};

const RING = 2 * Math.PI * 52;
function build() {
  if ($('updpop')) return;
  const v = clean(release.version);
  document.body.insertAdjacentHTML('beforeend', `<div id="updpop"><div class="win">
    <div class="uhead"><div class="uspark">✦</div><div><h3>A new Horde is ready</h3>
      <div class="uver"><span>${esc(installed.versionName || '?')}</span><b>→</b><span class="new">${v}</span></div></div></div>
    <p class="umeta">${release.date ? esc(String(release.date).slice(0, 10)) + ' · ' : ''}${release.size ? mb(release.size) + ' MB · ' : ''}your decks and settings are kept</p>
    <div id="uprog" hidden>
      <div class="uring"><svg viewBox="0 0 120 120"><circle cx="60" cy="60" r="52"/><circle id="uarc" cx="60" cy="60" r="52" stroke-dasharray="${RING}" stroke-dashoffset="${RING}"/></svg><div id="upct">0%</div></div>
      <ol class="usteps"><li id="us1">Download</li><li id="us2">Check the file</li><li id="us3">Install</li></ol>
      <p id="udetail"></p><div id="utip"></div>
    </div>
    <p id="updsay" role="status"></p>
    <details id="ulog" open><summary>What’s new</summary>${newer.map(r => `<section><h4>Version ${clean(r.version)}</h4>${notes(r)}</section>`).join('')}</details>
    <div class="ubtns">
      <button class="ubtn main" id="updhere">Update now</button>
      <button class="ubtn" id="updlater">Later</button>
      <button class="ulink" id="updopen">Open the releases page instead</button>
    </div></div></div>`);
  $('updopen').onclick = () => { location.href = RELEASES; };   // the app hands https links to the phone's browser
  $('updlater').onclick = () => {
    const s = ApkshipUpdate.state.state;
    if (s === 'downloading' || s === 'ready') { nat('skip', 0, 'hidden:' + v); $('updpop').hidden = true; pill(); }
    else { nat('skip', 0, v); close(); }
  };
  $('updhere').onclick = () => {
    if (ApkshipUpdate.state.state === 'ready') return install();
    samples = [];
    if (ApkshipUpdate.download(release)) progress(ApkshipUpdate.state.state === 'ready' ? ApkshipUpdate.state : { state: 'downloading', pct: 0 });
    else $('updsay').textContent = 'This release can only be downloaded from the releases page.';
  };
}
function close() { clearInterval(timer); timer = 0; $('updpop')?.remove(); $('updpill')?.remove(); }

/* while the download runs you can tuck the window away and keep playing */
function pill() {
  if (!$('updpill')) {
    document.body.insertAdjacentHTML('beforeend', '<button id="updpill"></button>');
    $('updpill').onclick = () => { $('updpill').remove(); $('updpop').hidden = false; };
  }
  const s = ApkshipUpdate.state;
  $('updpill').textContent = s.state === 'ready' ? '⬆ Update ready: tap to install' : `⬆ Updating ${s.pct || 0}%`;
}

function install() {
  const r = ApkshipUpdate.install();
  $('updsay').textContent = r === 'permission' ? 'Android wants permission first: allow installs from Horde, come back, and tap Install again.'
    : r === 'ok' ? 'Android is asking you to confirm the update.' : 'The installer could not open. Try the releases page.';
}

function rotate() {
  const all = newer.flatMap(bullets);
  if (all.length && $('utip')) $('utip').innerHTML = `<small>Coming in this update</small>${esc(all[tip++ % all.length])}`;
}

function progress(p) {
  if (!$('updpop')) return;
  const busy = p.state === 'downloading', ready = p.state === 'ready', pct = ready ? 100 : p.pct || 0;
  ApkshipUpdate.state = p;
  if (busy || ready) {
    $('uprog').hidden = false;
    if (!timer) { rotate(); timer = setInterval(rotate, 4500); $('ulog').open = false; }
  }
  $('uarc').style.strokeDashoffset = RING * (1 - pct / 100);
  $('upct').textContent = ready ? '✓' : pct + '%';
  $('us1').className = ready ? 'done' : busy ? 'now' : '';
  $('us2').className = ready ? 'done' : busy && pct >= 99 ? 'now' : '';
  $('us3').className = ready ? 'now' : '';
  let detail = '';
  if (busy && release.size) {
    const t = Date.now() / 1000;
    samples.push([t, pct]);
    while (samples.length > 2 && t - samples[0][0] > 8) samples.shift();
    const [t0, p0] = samples[0], rate = (pct - p0) / (t - t0 || 1);
    detail = `${mb(release.size * pct / 100)} of ${mb(release.size)} MB`;
    if (rate > 0 && t - t0 > 1.5) {
      const left = Math.round((100 - pct) / rate);
      detail += ` · ${mb(release.size * rate / 100)} MB/s · ${left > 90 ? Math.round(left / 60) + ' min' : left + ' s'} left`;
    }
  } else if (ready) detail = 'Downloaded and verified. One tap to finish.';
  $('udetail').textContent = detail;
  $('updsay').textContent = p.state === 'error' ? p.msg || 'The download failed.' : '';
  const here = $('updhere');
  here.disabled = busy;
  here.textContent = ready ? 'Install' : busy ? 'Downloading…' : p.state === 'error' ? 'Try again' : 'Update now';
  $('updlater').textContent = busy || ready ? 'Hide and keep playing' : 'Later';
  if ($('updpill')) pill();
}

// the loading screen asks this before moving on to the table
window.updBusy = () => !!($('updpop') && !$('updpop').hidden);

// on launch, and again when the app comes back to the front (at most once an hour)
const check = async () => {
  if ($('updpop') || Date.now() - last < 3600e3) return;
  last = Date.now();
  const u = await ApkshipUpdate.check();
  if (!u) { window.updChecked = true; if (!navigator.onLine) last = 0; return; }
  const state = JSON.parse(nat('updateState', '{}'));
  const running = (state.state === 'downloading' || state.state === 'ready') && state.version === u.version;
  if (!running && nat('skipped', '') === clean(u.version)) { window.updChecked = true; return; }
  release = u;
  installed = JSON.parse(HordeNative.info());
  const list = await ApkshipUpdate.feed().catch(() => [u]);
  newer = list.filter(r => (r.versionCode || 0) > (installed.versionCode || 0));
  if (!newer.length) newer = [u];
  build();
  window.updChecked = true;
  ApkshipUpdate.onProgress = progress;
  if (running) { progress(state); if (nat('skipped', '') === 'hidden:' + clean(u.version)) $('updlater').click(); }
};

const style = document.createElement('style');
style.textContent = `#updpop{position:fixed;inset:0;z-index:70;display:flex;align-items:center;justify-content:center;background:#04030fd9;font-family:system-ui,sans-serif;color:#e6e9f0;text-align:left}
#updpop[hidden]{display:none}
#updpop .win{width:min(420px,94vw);max-height:94vh;display:flex;flex-direction:column;box-sizing:border-box;padding:18px;border-radius:18px;border:1px solid #e3b96099;background:linear-gradient(165deg,#241b62,#100c33 55%,#0a0820);box-shadow:0 18px 60px #000a;animation:uin .35s ease-out}
@keyframes uin{from{transform:translateY(24px);opacity:0}}
#updpop .uhead{display:flex;gap:12px;align-items:center}
#updpop .uspark{width:46px;height:46px;flex:none;border-radius:50%;display:grid;place-items:center;font-size:24px;color:#1a1208;background:radial-gradient(circle at 35% 30%,#fff3c4,#e3b960 65%,#a9781f);animation:ug 2.4s ease-in-out infinite}
@keyframes ug{50%{box-shadow:0 0 22px 4px #e3b96088}}
#updpop h3{margin:0;font-size:19px;color:#ffe9ad}
#updpop .uver{display:flex;gap:8px;align-items:center;margin-top:4px;font-size:14px;opacity:.9}#updpop .uver .new{background:#e3b960;color:#1a1208;border-radius:20px;padding:1px 10px;font-weight:700}
#updpop .umeta{margin:8px 0;font-size:12px;color:#a9b0d6}
#updpop #ulog{flex:1 1 auto;min-height:44px;overflow:auto;background:#0006;border-radius:10px;padding:8px 12px;font-size:14px;line-height:1.45}
#updpop #ulog:not([open]){flex:0 0 auto;min-height:0}
#updpop summary{font-weight:700;color:#ffe9ad;padding:2px 0}
#updpop h4{margin:10px 0 2px;font-size:14px;color:#9fe0b0}#updpop h5{margin:2px 0;font-size:13px}#updpop ul{margin:4px 0;padding-left:18px}#updpop li{margin:4px 0}#updpop section p{margin:6px 0;color:#c3c8e6}
#updpop #uprog{text-align:center}
#updpop .uring{position:relative;width:128px;height:128px;margin:2px auto}
#updpop .uring svg{width:100%;height:100%;transform:rotate(-90deg)}#updpop circle{fill:none;stroke:#ffffff18;stroke-width:9}
#updpop #uarc{stroke:#e3b960;stroke-linecap:round;transition:stroke-dashoffset .5s}
#updpop #upct{position:absolute;inset:0;display:grid;place-items:center;font-size:28px;font-weight:700;color:#ffe9ad}
#updpop .usteps{display:flex;justify-content:center;gap:6px;list-style:none;margin:6px 0;padding:0;font-size:12px}
#updpop .usteps li{padding:3px 10px;border-radius:20px;border:1px solid #ffffff2a;color:#8d93bd;margin:0}
#updpop .usteps li.now{border-color:#e3b960;color:#ffe9ad;animation:ub 1.2s ease-in-out infinite}#updpop .usteps li.done{background:#2e7d4f;border-color:#2e7d4f;color:#fff}
@keyframes ub{50%{opacity:.55}}
#updpop #udetail{margin:4px 0;font-size:13px;min-height:17px}
#updpop #utip{min-height:54px;font-size:13px;line-height:1.4;margin-bottom:6px}#updpop #utip small{display:block;color:#9fe0b0;text-transform:uppercase;letter-spacing:.08em;font-size:10px}
#updpop #updsay{margin:4px 0;font-size:13px;color:#ffb4a2}#updpop #updsay:empty{display:none}
#updpop .ubtns{display:flex;flex-direction:column;gap:6px;margin-top:10px}
#updpop .ubtn{padding:12px;border-radius:12px;border:1px solid #ffffff30;background:#ffffff10;color:#e6e9f0;font-size:15px}
#updpop .ubtn.main{background:linear-gradient(180deg,#ffd97a,#d69f35);border-color:#ffe9ad;color:#1a1208;font-weight:700}#updpop .ubtn:disabled{opacity:.55}
#updpop .ulink{background:none;border:0;color:#9db4ff;font-size:12px;text-decoration:underline;padding:4px}
#updpill{position:fixed;right:10px;bottom:10px;z-index:69;padding:9px 14px;border-radius:30px;border:1px solid #e3b960;background:#171244;color:#ffe9ad;font-size:13px;box-shadow:0 4px 18px #000a}
@media(max-height:620px){#updpop .uring{width:92px;height:92px}#updpop #utip{display:none}}`;
document.head.append(style);

const s = document.createElement('script');
s.src = location.protocol === 'file:' ? 'apkship_update.js' : '/apkship_update.js';
s.onload = () => {
  check();
  addEventListener('online', check);
  document.addEventListener('visibilitychange', () => { if (!document.hidden) check(); });
};
document.body.append(s);
})();
