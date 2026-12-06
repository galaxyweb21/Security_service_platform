"""Makes the citizen pages installable on a phone and usable with poor signal: manifest, service worker."""

import json

from django.http import HttpResponse
from django.views.decorators.cache import never_cache

SW = r"""
/* Service worker for /report/. Caches only what the report form needs; never the API, other people's pages, or map tiles. */
var CACHE = 'gsp-citizen-v1';
var STATIC = ['/static/citizens/offline.js', '/static/citizens/icon-192.png'];
var LEAFLET = ['https://unpkg.com/leaflet@1.9.4/dist/leaflet.css', 'https://unpkg.com/leaflet@1.9.4/dist/leaflet.js'];
var OFFLINE = '<!doctype html><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1"><title>No signal</title>' +
  '<body style="font:16px system-ui;max-width:32rem;margin:2rem auto;padding:0 1rem"><h1>No signal</h1>' +
  '<p>This page is not saved on your phone yet. Open it once while you have signal and it will work without.</p>' +
  '<p><strong>In an emergency call 112, 191, 192 or 193.</strong></p>';

self.addEventListener('install', function (e) {
  e.waitUntil(caches.open(CACHE).then(function (c) {
    return Promise.all(STATIC.map(function (u) { return c.add(u).catch(function () {}); }).concat(LEAFLET.map(function (u) {
      return fetch(new Request(u, { mode: 'no-cors' })).then(function (r) { return c.put(u, r); }).catch(function () {});
    })));
  }));
  self.skipWaiting();
});
self.addEventListener('activate', function (e) {
  e.waitUntil(caches.keys().then(function (ks) { return Promise.all(ks.filter(function (k) { return k !== CACHE; }).map(function (k) { return caches.delete(k); })); })
    .then(function () { return self.clients.claim(); }));
});

self.addEventListener('fetch', function (e) {
  var req = e.request;
  if (req.method !== 'GET') return;
  var url = new URL(req.url);

  if (req.mode === 'navigate' && url.origin === location.origin && url.pathname.indexOf('/report/') === 0) {
    e.respondWith(fetch(req).then(function (res) {
      // Keep only the report form, and only a real page (not a redirect to the sign-in page).
      if (url.pathname === '/report/new/' && res.ok && !res.redirected) { var copy = res.clone(); caches.open(CACHE).then(function (c) { c.put('/report/new/', copy); }); }
      return res;
    }).catch(function () {
      return caches.match('/report/new/').then(function (hit) {
        return hit || new Response(OFFLINE, { status: 200, headers: { 'Content-Type': 'text/html; charset=utf-8' } });
      });
    }));
    return;
  }
  var cacheable = (url.origin === location.origin && url.pathname.indexOf('/static/citizens/') === 0) || LEAFLET.indexOf(req.url) >= 0;
  if (cacheable) {
    e.respondWith(caches.match(req.url).then(function (hit) {
      return hit || fetch(req).then(function (res) { var c2 = res.clone(); caches.open(CACHE).then(function (c) { c.put(req.url, c2); }); return res; });
    }));
  }
});
"""


@never_cache
def service_worker(request):
    resp = HttpResponse(SW, content_type='application/javascript')
    resp['Service-Worker-Allowed'] = '/report/'
    return resp


def manifest(request):
    data = {
        'name': 'Ghana Security Platform: citizen reports', 'short_name': 'Report', 'start_url': '/report/new/',
        'scope': '/report/', 'display': 'standalone', 'background_color': '#17202a', 'theme_color': '#006b3f',
        'description': 'Report an incident with your exact location.',
        'icons': [{'src': '/static/citizens/icon-192.png', 'sizes': '192x192', 'type': 'image/png'},
                  {'src': '/static/citizens/icon-512.png', 'sizes': '512x512', 'type': 'image/png'}],
    }
    return HttpResponse(json.dumps(data), content_type='application/manifest+json')
