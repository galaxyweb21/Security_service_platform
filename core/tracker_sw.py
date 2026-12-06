"""Service worker for /unit/track/ so the field page opens with no signal (the offline tap queue then takes over)."""

from django.http import HttpResponse
from django.views.decorators.cache import never_cache

SW = r"""
/* Service worker for /unit/track/. Keeps ONLY the tracker page and its two scripts. Never the API, and never a redirect to
   the sign-in page. The saved page is a convenience for a bad-signal moment: it is used only when the network fails. */
var CACHE = 'gsp-field-v1';
var PAGE = '/unit/track/';
var STATIC = ['/static/core/session_guard.js', '/static/core/field_queue.js'];
var OFFLINE = '<!doctype html><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1"><title>No signal</title>' +
  '<body style="font:16px system-ui;max-width:32rem;margin:2rem auto;padding:0 1rem"><h1>No signal</h1>' +
  '<p>This page is not saved on this phone yet. Open it once with signal, signed in, and it will open without.</p>';

self.addEventListener('install', function (e) {
  e.waitUntil(caches.open(CACHE).then(function (c) { return Promise.all(STATIC.map(function (u) { return c.add(u).catch(function () {}); })); }));
  self.skipWaiting();
});
self.addEventListener('activate', function (e) {
  e.waitUntil(caches.keys().then(function (ks) { return Promise.all(ks.filter(function (k) { return k !== CACHE; }).map(function (k) { return caches.delete(k); })); })
    .then(function () { return self.clients.claim(); }));
});
/* The page tells us when the session ended: forget the saved page so the next person on this phone does not see it. */
self.addEventListener('message', function (e) {
  if (e.data === 'forget-page') e.waitUntil(caches.open(CACHE).then(function (c) { return c.delete(PAGE); }));
});

self.addEventListener('fetch', function (e) {
  var req = e.request;
  if (req.method !== 'GET') return;
  var url = new URL(req.url);
  if (url.origin !== location.origin) return;

  if (req.mode === 'navigate' && url.pathname === PAGE) {
    e.respondWith(fetch(req).then(function (res) {
      if (res.ok && !res.redirected) { var copy = res.clone(); e.waitUntil(caches.open(CACHE).then(function (c) { return c.put(PAGE, copy); })); }
      else if (res.type === 'opaqueredirect' || res.redirected || res.status === 401 || res.status === 403) { e.waitUntil(caches.open(CACHE).then(function (c) { return c.delete(PAGE); })); }
      return res;
    }).catch(function () {
      return caches.match(PAGE).then(function (hit) {
        return hit || new Response(OFFLINE, { status: 200, headers: { 'Content-Type': 'text/html; charset=utf-8' } });
      });
    }));
    return;
  }
  if (STATIC.indexOf(url.pathname) >= 0) {
    e.respondWith(fetch(req).then(function (res) { var c2 = res.clone(); caches.open(CACHE).then(function (c) { c.put(url.pathname, c2); }); return res; })
      .catch(function () { return caches.match(url.pathname); }));
  }
});
"""


@never_cache
def tracker_service_worker(request):
    resp = HttpResponse(SW, content_type='application/javascript')
    resp['Service-Worker-Allowed'] = '/unit/'
    return resp
