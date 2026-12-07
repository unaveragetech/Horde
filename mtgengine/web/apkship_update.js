"use strict";
// apkship in-app update client for Horde (generated; safe to edit).
//
// The update feed is the website's releases.json, rewritten by `apkship release` on every release:
//   https://unaveragetech.github.io/Horde/releases.json
// This script has no UI. Call it from your own code:
//
//   const u = await ApkshipUpdate.check();          // null, or the newest release object if it is newer than this install
//   if (u) { ApkshipUpdate.onProgress = (s) => ...; ApkshipUpdate.download(u); }
//   // when a progress report says state === "ready":  ApkshipUpdate.install();
//
// Expects the native bridge (window.HordeNative) to expose info(), downloadUpdate(url, sha256, size, version),
// installUpdate(), meteredNetwork(); see INTEGRATION steps printed by `apkship updater install`.
(function () {
  var FEED = "https://unaveragetech.github.io/Horde/releases.json";
  var bridge = function () { return window["HordeNative"]; };

  function num(v) {
    var p = String(v || "0").split(".").map(function (x) { return parseInt(x, 10) || 0; });
    return (p[0] || 0) * 1e6 + (p[1] || 0) * 1e3 + (p[2] || 0);
  }

  var U = {
    state: { state: "idle", pct: 0 },
    onProgress: null,
    feed: function () {
      var ctl = new AbortController();
      var t = setTimeout(function () { ctl.abort(); }, 12000);
      return fetch(FEED + "?t=" + Date.now(), { cache: "no-store", signal: ctl.signal })
        .then(function (r) { if (!r.ok) throw new Error(String(r.status)); return r.json(); })
        .then(function (d) {
          clearTimeout(t);
          return (d.releases || []).slice().sort(function (a, b) { return (b.versionCode || 0) - (a.versionCode || 0) || num(b.version) - num(a.version); });
        });
    },
    // the newest release if it is newer than the installed app, else null (also null when offline)
    check: function () {
      var b = bridge();
      if (!b || !navigator.onLine) return Promise.resolve(null);
      var info = JSON.parse(b.info());
      return U.feed().then(function (list) {
        var l = list[0];
        if (!l) return null;
        var newer = info.versionCode && l.versionCode ? l.versionCode > info.versionCode : num(l.version) > num(info.versionName);
        return newer ? l : null;
      }).catch(function () { return null; });
    },
    download: function (release) {
      var b = bridge();
      if (!b || !release || !release.download || !release.sha256) return false;
      var ok = b.downloadUpdate(release.download, release.sha256, release.size || 0, release.version);
      if (ok) U.state = { state: "downloading", pct: 0, version: release.version };
      return ok;
    },
    install: function () { var b = bridge(); return b ? b.installUpdate() : "missing"; },
    metered: function () { var b = bridge(); return b ? b.meteredNetwork() : true; },
  };

  // Updater.kt reports progress by calling window.updProgress(state)
  window.updProgress = function (s) {
    U.state = s;
    if (typeof U.onProgress === "function") U.onProgress(s);
  };
  window.ApkshipUpdate = U;
})();
