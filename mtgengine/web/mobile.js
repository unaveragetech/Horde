/* Touch and phone-size support. Does nothing on a desktop window. */
(() => {
const phone = matchMedia('(max-width: 800px), (max-height: 500px)');
const touch = matchMedia('(pointer: coarse)');
const $ = id => document.getElementById(id);

// The decision panel is a bottom sheet with three heights.
const aside = document.querySelector('aside');
const grip = document.createElement('button');
grip.id = 'grip';
const SIZES = [['half', '▲ more'], ['full', '▼ show table'], ['low', '▲ open panel']];
let size = 0;
const apply = () => { document.body.dataset.sheet = SIZES[size][0]; grip.textContent = SIZES[size][1]; };
grip.onclick = () => { size = (size + 1) % SIZES.length; apply(); };
aside.prepend(grip);
apply();

// Touch has no hover: press and hold a card to read it; tap anywhere to put it away.
if (touch.matches) {
  addEventListener('mouseover', e => e.stopPropagation(), true);
  let timer = 0, held = false, x = 0, y = 0;
  const cancel = () => { clearTimeout(timer); timer = 0; };
  addEventListener('touchstart', e => {
    held = false;
    const t = e.target.closest && e.target.closest('[data-id],[data-card]');
    if (!t) { hideInsp(); return; }
    x = e.touches[0].clientX; y = e.touches[0].clientY;
    timer = setTimeout(() => { held = true; t.dataset.id ? showInsp(t.dataset.id) : showName(t.dataset.card); }, 420);
  }, { passive: true });
  addEventListener('touchmove', e => { if (Math.hypot(e.touches[0].clientX - x, e.touches[0].clientY - y) > 12) cancel(); }, { passive: true });
  addEventListener('touchend', e => { cancel(); if (held && e.cancelable) e.preventDefault(); });   // a hold is not a tap
  addEventListener('contextmenu', e => { if (e.target.closest('[data-id],[data-card]')) e.preventDefault(); });
}

// In the Android app: offer a newer release when there is one. Android always asks before installing.
if (window.HordeNative) {
  const s = document.createElement('script');
  s.src = '/apkship_update.js';
  s.onload = async () => {
    const u = await ApkshipUpdate.check();
    if (!u) return;
    const bar = document.createElement('div');
    bar.id = 'updbar';
    bar.innerHTML = `<span>Horde ${u.version.replace(/[^\w.-]/g, '')} is available</span><button class="go sm">Update</button><button class="go alt sm">Later</button>`;
    document.body.append(bar);
    const [text, go, later] = bar.children;
    later.onclick = () => bar.remove();
    go.onclick = () => { if (ApkshipUpdate.state.state === 'ready') ApkshipUpdate.install(); else if (ApkshipUpdate.download(u)) go.disabled = true; };
    ApkshipUpdate.onProgress = p => {
      text.textContent = p.state === 'downloading' ? `Downloading… ${p.pct}%` : p.state === 'ready' ? 'Ready to install' : `Update: ${p.msg || p.state}`;
      go.disabled = p.state === 'downloading';
      if (p.state === 'ready') go.textContent = 'Install';
    };
  };
  document.body.append(s);
}

// Android's Back button: close the window on top. Returns false when there was nothing to close.
window.hordeBack = () => {
  const shown = el => el && getComputedStyle(el).display !== 'none';
  if (shown($('insp'))) { hideInsp(); return true; }
  for (const id of ['soundpanel', 'hey', 'tutov', 'offer', 'zone', 'learn', 'setup', 'lesson', 'build', 'decks']) {
    const el = $(id);
    if (!shown(el)) continue;
    const close = [...el.querySelectorAll('button')].find(b => /^\W*(close|exit|skip|cancel)\b|^\s*[×✕]\s*$/i.test(b.textContent));
    if (close) close.click(); else if (id !== 'hey') el.style.display = 'none';
    return true;
  }
  if (phone.matches && size === 1) { size = 0; apply(); return true; }
  return false;
};
})();
