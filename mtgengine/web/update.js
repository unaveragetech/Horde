/* In the Android app: tell the player when a newer release is out, and open the releases page to get it. */
(() => {
if (!window.HordeNative) return;
const RELEASES = 'https://github.com/unaveragetech/Horde/releases';
let skipped = '', last = 0;                 // "Later" holds until the app is next started

const show = u => {
  const version = String(u.version).replace(/[^\w.-]/g, '');
  if (version === skipped || document.getElementById('updpop')) return;
  document.body.insertAdjacentHTML('beforeend', `<div id="updpop"><div class="win">
    <h3>⬆ A new version of Horde is out</h3>
    <p>Version <b>${version}</b> is ready. You have <b id="updhave"></b>. Updating keeps your decks and settings.</p>
    <button class="go" id="updopen">Open the releases page</button>
    <button class="go alt" id="updhere">Download in the app</button>
    <button class="go alt" id="updlater">Later</button>
    <p id="updsay" role="status"></p></div></div>`);
  const pop = document.getElementById('updpop'), say = document.getElementById('updsay'), here = document.getElementById('updhere');
  document.getElementById('updhave').textContent = JSON.parse(HordeNative.info()).versionName;
  // the app hands https links to the phone's browser
  document.getElementById('updopen').onclick = () => { location.href = RELEASES; };
  document.getElementById('updlater').onclick = () => { skipped = version; pop.remove(); };
  here.onclick = () => {
    if (ApkshipUpdate.state.state === 'ready') ApkshipUpdate.install();
    else if (ApkshipUpdate.download(u)) here.disabled = true;
    else say.textContent = 'This release can only be downloaded from the releases page.';
  };
  ApkshipUpdate.onProgress = p => {
    say.textContent = p.state === 'downloading' ? `Downloading… ${p.pct}%` : p.state === 'ready' ? 'Downloaded. Tap Install.' : `Update: ${p.msg || p.state}`;
    here.disabled = p.state === 'downloading';
    if (p.state === 'ready') here.textContent = 'Install';
  };
};

// on launch, and again when the app comes back to the front (at most once an hour)
const check = async () => {
  if (Date.now() - last < 3600e3) return;
  last = Date.now();
  const u = await ApkshipUpdate.check();
  if (u) show(u); else if (!navigator.onLine) last = 0;
};

const style = document.createElement('style');
style.textContent = `#updpop{position:fixed;inset:0;background:#000b;z-index:70;display:flex;align-items:center;justify-content:center}
#updpop .win{width:min(380px,92vw);max-height:90vh;overflow:auto;background:#171244;border:1px solid #e3b960;border-radius:14px;padding:18px 20px}
#updpop h3{margin:0 24px 8px 0;font-size:17px;color:#ffe9ad}#updpop p{margin:6px 0 12px;line-height:1.45}#updpop button{display:block;width:100%;margin:6px 0;padding:10px}`;
document.head.append(style);

const s = document.createElement('script');
s.src = '/apkship_update.js';
s.onload = () => {
  check();
  addEventListener('online', check);
  document.addEventListener('visibilitychange', () => { if (!document.hidden) check(); });
};
document.body.append(s);
})();
