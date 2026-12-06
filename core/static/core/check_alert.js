/* Pop-up and sound for a unit's "real" check report. For dispatchers only.
   A unit that reports "Real: needs an incident" is asking a person to decide. This makes sure the person notices.
   - A banner stays on screen until the report is decided or dismissed. It never hides itself.
   - A two-tone sound plays once for a live report and repeats once a minute (3 times at most) while it is undecided.
     A report replayed on page load shows the banner but stays silent.
   - Browsers block sound until the page has been clicked once, so the banner says so. A Sound on/off switch is remembered.
   - Every report is checked against the server first: a role that cannot decide checks gets nothing, and a decided one is not shown.
   The banner NEVER claims the unit is right. It only says what the unit reported. The dispatcher still decides. */
(function (root) {
    var MUTE_KEY = 'gsp.checkAlert.muted', REPEAT_MS = 60000, MAX_REPEATS = 3, RECHECK_MS = 15000;

    // ---- pure parts (tested with node tools/test_check_alert.js) ----
    function isRealReport(a) {
        return !!(a && a.type === 'alert' && a.category === 'incident' && a.metadata &&
            a.metadata.outcome === 'REAL' && Number.isInteger(a.metadata.check_id));
    }
    // rows = the answer of /api/check-requests/. Show only a report still waiting for a decision.
    function stillWaiting(rows, checkId) {
        var row = (rows || []).filter(function (r) { return r.id === checkId; })[0];
        return !!(row && row.outcome === 'REAL' && !row.decision && row.status === 'REPORTED');
    }
    function bannerText(row) {
        return row.unit_name + ' reports it is real: ' + row.place;
    }
    function shouldSound(replayed, muted, repeats) {
        return !replayed && !muted && repeats < MAX_REPEATS;
    }
    var pure = { isRealReport: isRealReport, stillWaiting: stillWaiting, bannerText: bannerText, shouldSound: shouldSound,
                 REPEAT_MS: REPEAT_MS, MAX_REPEATS: MAX_REPEATS };

    if (typeof document === 'undefined') { root.gspCheckAlertPure = pure; if (typeof module !== 'undefined') module.exports = pure; return; }

    // ---- browser parts ----
    var seen = {};            // check id -> { el, repeats, timer }
    var box = null, audio = null, unlocked = false, baseTitle = document.title;

    function muted() { try { return root.localStorage.getItem(MUTE_KEY) === '1'; } catch (e) { return false; } }
    function setMuted(v) { try { root.localStorage.setItem(MUTE_KEY, v ? '1' : '0'); } catch (e) {} }

    function unlock() {
        unlocked = true;
        try { if (!audio) { var C = root.AudioContext || root.webkitAudioContext; if (C) audio = new C(); } if (audio && audio.state === 'suspended') audio.resume(); } catch (e) {}
        paintNotes();
    }
    ['click', 'keydown', 'touchstart'].forEach(function (ev) { document.addEventListener(ev, unlock, { once: true, passive: true }); });

    function tone(freq, start, len) {
        var o = audio.createOscillator(), g = audio.createGain();
        o.type = 'sine'; o.frequency.value = freq; o.connect(g); g.connect(audio.destination);
        var t = audio.currentTime + start;
        g.gain.setValueAtTime(0.0001, t); g.gain.exponentialRampToValueAtTime(0.25, t + 0.02); g.gain.exponentialRampToValueAtTime(0.0001, t + len);
        o.start(t); o.stop(t + len + 0.05);
    }
    function beep() {
        if (!unlocked || !audio) return false;
        try { tone(880, 0, 0.25); tone(660, 0.3, 0.25); tone(880, 0.6, 0.25); return true; } catch (e) { return false; }
    }

    function ensureBox() {
        if (box) return box;
        box = document.createElement('div');
        box.setAttribute('role', 'alert'); box.setAttribute('aria-live', 'assertive');
        box.style.cssText = 'position:fixed;top:0;left:0;right:0;z-index:9999;display:flex;flex-direction:column;gap:2px;font:14px/1.4 system-ui,Segoe UI,Arial,sans-serif';
        document.body.appendChild(box);
        return box;
    }
    function paintNotes() {
        Array.prototype.forEach.call(document.querySelectorAll('[data-gsp-sound-note]'), function (n) {
            n.textContent = muted() ? 'Sound is off' : (unlocked ? 'Sound is on' : 'Click anywhere on the page to allow sound');
        });
    }
    function paintTitle() {
        var n = Object.keys(seen).length;
        document.title = n ? '(' + n + ') REAL check report: ' + baseTitle : baseTitle;
    }
    function remove(id) {
        var s = seen[id]; if (!s) return;
        if (s.timer) clearInterval(s.timer);
        if (s.el.parentNode) s.el.parentNode.removeChild(s.el);
        delete seen[id]; paintTitle();
    }

    function show(row, replayed) {
        if (seen[row.id]) return;
        var el = document.createElement('div');
        el.style.cssText = 'background:#b00020;color:#fff;padding:10px 14px;display:flex;align-items:center;gap:10px;flex-wrap:wrap;box-shadow:0 2px 6px rgba(0,0,0,.4)';
        var msg = document.createElement('strong'); msg.textContent = bannerText(row); msg.style.flex = '1 1 280px';
        var note = document.createElement('span'); note.setAttribute('data-gsp-sound-note', '1'); note.style.cssText = 'font-size:12px;opacity:.9';
        var say = document.createElement('div'); say.style.cssText = 'flex-basis:100%;font-size:12px;opacity:.95';
        say.textContent = 'You decide: open an incident or close it. ' + (row.report_note ? 'The unit wrote: ' + row.report_note : '');
        var go = document.createElement('a'); go.href = '/checks/#check-' + row.id; go.textContent = 'Review now';
        go.style.cssText = 'background:#fff;color:#b00020;padding:4px 10px;border-radius:3px;text-decoration:none;font-weight:700';
        var sw = document.createElement('button'); sw.type = 'button'; sw.textContent = muted() ? 'Sound on' : 'Sound off';
        sw.addEventListener('click', function () { setMuted(!muted()); Array.prototype.forEach.call(box.querySelectorAll('[data-gsp-sw]'), function (b) { b.textContent = muted() ? 'Sound on' : 'Sound off'; }); paintNotes(); });
        sw.setAttribute('data-gsp-sw', '1');
        var x = document.createElement('button'); x.type = 'button'; x.textContent = 'Dismiss'; x.addEventListener('click', function () { remove(row.id); });
        el.appendChild(msg); el.appendChild(note); el.appendChild(go); el.appendChild(sw); el.appendChild(x); el.appendChild(say);
        ensureBox().appendChild(el);
        var s = seen[row.id] = { el: el, repeats: 0, timer: null };
        paintNotes(); paintTitle();
        function ring() { if (shouldSound(replayed, muted(), s.repeats)) { if (beep()) s.repeats += 1; } }
        ring();
        if (!replayed) s.timer = setInterval(ring, REPEAT_MS);
    }

    function fetchRows() {
        return fetch('/api/check-requests/', { credentials: 'same-origin', headers: { 'Accept': 'application/json' } })
            .then(function (r) { return r.ok ? r.json() : null; }).then(function (d) { return d ? (d.results || d) : null; }).catch(function () { return null; });
    }
    // Called with every alert the page receives. Cheap for everything that is not a real check report.
    function handle(alert) {
        if (!isRealReport(alert)) return;
        var id = alert.metadata.check_id, replayed = !!alert.metadata.replayed;
        fetchRows().then(function (rows) {
            if (rows === null) return;                    // refused (role cannot decide checks) or no connection: stay quiet
            if (stillWaiting(rows, id)) show(rows.filter(function (r) { return r.id === id; })[0], replayed);
            startRecheck();
        });
    }
    // Take down banners once someone decides, from any screen.
    var rechecking = null;
    function startRecheck() {
        if (rechecking) return;
        rechecking = setInterval(function () {
            var ids = Object.keys(seen);
            if (!ids.length) { clearInterval(rechecking); rechecking = null; return; }
            fetchRows().then(function (rows) { if (rows !== null) ids.forEach(function (id) { if (!stillWaiting(rows, Number(id))) remove(id); }); });
        }, RECHECK_MS);
    }
    // Pages with no live feed of their own (the checks page) open one.
    function listen() {
        var attempts = 0;
        function open() {
            var ws; try { ws = new WebSocket((location.protocol === 'https:' ? 'wss://' : 'ws://') + location.host + '/ws/alerts/'); } catch (e) { return; }
            ws.onopen = function () { attempts = 0; };
            ws.onmessage = function (ev) { var d; try { d = JSON.parse(ev.data); } catch (e) { return; } handle(d); };
            ws.onclose = function (ev) { if (ev && (ev.code === 4401 || ev.code === 4403)) return; attempts += 1; setTimeout(open, Math.min(30000, 1000 * Math.pow(2, attempts))); };
        }
        open();
    }
    // The checks page already polls its own list, so it can also drop banners for decided checks at once.
    function sync(rows) { Object.keys(seen).forEach(function (id) { if (!stillWaiting(rows, Number(id))) remove(id); }); }

    root.gspCheckAlert = { handle: handle, listen: listen, sync: sync, pure: pure };
})(typeof window !== 'undefined' ? window : globalThis);
