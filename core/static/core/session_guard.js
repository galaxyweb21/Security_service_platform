/* Session guard. A page left open after sign-out or session expiry keeps asking /api/ and gets refused (403).
   When an /api/ call is refused, ask /session/alive/ once. If the session really ended, say so, and stop further /api/ calls
   from this page. If the session is fine (the role just may not use that call) nothing changes. */
(function() {
    if (window.__gspSessionGuard) return;
    window.__gspSessionGuard = true;
    var orig = window.fetch, ended = false, checking = null;

    function banner() {
        if (document.getElementById('gspSessionEnded')) return;
        var d = document.createElement('div');
        d.id = 'gspSessionEnded'; d.setAttribute('role', 'alert');
        d.style.cssText = 'position:fixed;left:0;right:0;top:0;z-index:99999;background:#8a1c1c;color:#fff;padding:10px 14px;font:14px system-ui,sans-serif;text-align:center';
        d.appendChild(document.createTextNode('Your session has ended, so this page has stopped updating. '));
        var a = document.createElement('a'); a.href = '/api-auth/login/?next=' + encodeURIComponent(location.pathname);
        a.textContent = 'Sign in again'; a.style.cssText = 'color:#fff;font-weight:700;text-decoration:underline';
        d.appendChild(a); (document.body || document.documentElement).appendChild(d);
    }

    function forgetSavedPage() {              // the field page may be saved on this phone: do not leave it for the next person
        try { if (navigator.serviceWorker && navigator.serviceWorker.controller) navigator.serviceWorker.controller.postMessage('forget-page'); } catch (e) {}
    }

    function isApi(input) {
        var u = typeof input === 'string' ? input : (input && input.url) || '';
        try { var p = new URL(u, location.href); return p.origin === location.origin && p.pathname.indexOf('/api/') === 0; } catch (e) { return false; }
    }

    function check() {
        if (!checking) {
            checking = orig('/session/alive/', { credentials: 'same-origin', cache: 'no-store' })
                .then(function(r) { return r.json(); })
                .then(function(j) { if (j && j.signed_in === false) { ended = true; banner(); forgetSavedPage(); } })
                .catch(function() {})                       // offline or server down: not the same as signed out
                .then(function() { checking = null; });
        }
        return checking;
    }

    window.fetch = function(input, init) {
        if (ended && isApi(input)) return Promise.resolve(new Response('{}', { status: 401, headers: { 'Content-Type': 'application/json' } }));
        return orig.apply(this, arguments).then(function(res) {
            if ((res.status === 401 || res.status === 403) && isApi(input) && !ended) check();
            return res;
        });
    };
})();
