/* Toolset app switcher. Any app on this server can include:
     <script src="/toolset/switcher.js" defer data-app="elsewhere"></script>
   It reads /toolset/apps.json and adds links to the other apps next to the brand.
   If the file isn't there (app deployed on its own) it does nothing. */
(function () {
  var me = document.currentScript && document.currentScript.dataset.app;
  fetch('/toolset/apps.json', { cache: 'no-cache' }).then(function (r) { return r.ok ? r.json() : null; }).then(function (cfg) {
    if (!cfg) return;
    var host = document.querySelector('.nav-left');
    if (!host) return;
    var box = document.createElement('div');
    box.className = 'toolset-switcher';
    box.setAttribute('aria-label', 'Other team tools');
    var home = document.createElement('a');  // back to the Hangar launcher
    home.href = '/'; home.className = 'home'; home.title = (cfg.title || 'Hangar') + ': all tools';
    home.innerHTML = '<img src="/toolset/hangar.svg" alt="">' + (cfg.title || 'Hangar');
    box.appendChild(home);
    (cfg.apps || []).filter(function (a) { return a.id !== me; }).forEach(function (a) {
      var l = document.createElement('a');
      l.href = a.url; l.textContent = a.name; l.title = a.description || '';
      box.appendChild(l);
    });
    if (box.children.length < 2) return;
    var css = document.createElement('style');
    css.textContent = '.toolset-switcher{display:flex;gap:4px;margin-left:12px;padding-left:12px;border-left:1px solid var(--line)}' +
      '.toolset-switcher a{font-size:12.5px;font-weight:600;color:var(--text-muted);text-decoration:none;padding:4px 9px;border-radius:999px}' +
      '.toolset-switcher a:hover{background:var(--surface-2);color:var(--text)}' +
      '.toolset-switcher a.home{display:inline-flex;align-items:center;gap:6px}.toolset-switcher a.home img{width:16px;height:16px;border-radius:4px}@media(max-width:900px){.toolset-switcher{display:none}}';
    document.head.appendChild(css);
    host.appendChild(box);
  }).catch(function () {});
})();
