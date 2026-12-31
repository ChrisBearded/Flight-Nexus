'use strict';
(() => {
  const button = document.getElementById('install-beacon');
  let pending = null;
  window.addEventListener('beforeinstallprompt', event => {
    event.preventDefault();
    pending = event;
    button.hidden = false;
  });
  button.addEventListener('click', async () => {
    if (!pending) return;
    const prompt = pending;
    pending = null;
    button.hidden = true;
    try { await prompt.prompt(); } catch { /* Browser menu still works. */ }
  });
  window.addEventListener('appinstalled', () => {pending = null; button.hidden = true;});
  if ('serviceWorker' in navigator) navigator.serviceWorker.register('/beacon-sw.js').catch(() => {});
})();
