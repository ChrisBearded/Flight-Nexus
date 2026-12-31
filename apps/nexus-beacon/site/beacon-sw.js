'use strict';
// Allow the browser to install Beacon without storing private catalog data.
self.addEventListener('install', event => event.waitUntil(self.skipWaiting()));
self.addEventListener('activate', event => event.waitUntil(self.clients.claim()));
self.addEventListener('fetch', event => {
  if (event.request.mode !== 'navigate' || new URL(event.request.url).origin !== self.location.origin) return;
  event.respondWith(fetch(event.request).catch(() => new Response(
    '<!doctype html><html lang="en"><meta name="viewport" content="width=device-width, initial-scale=1"><title>Beacon is offline</title><h1>Beacon is offline</h1><p>Reconnect and reload to open the Beacon catalog.</p></html>',
    {status: 503, headers: {'Content-Type':'text/html; charset=utf-8','Cache-Control':'no-store'}}
  )));
});
