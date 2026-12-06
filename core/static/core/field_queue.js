/* Field update queue. A status tap made with no signal is kept on this phone and sent when the connection returns.
   Each item records WHEN the officer tapped, so response times stay true. The server checks that time again. */
(function(root) {
    var KEY = 'gsp.fieldQueue.v1', MAX_ITEMS = 20, MAX_AGE_MS = 6 * 3600 * 1000;

    function store() { try { return root.localStorage; } catch (e) { return null; } }
    function read() {
        var s = store(); if (!s) return [];
        try { var v = JSON.parse(s.getItem(KEY) || '[]'); return Array.isArray(v) ? v : []; } catch (e) { return []; }
    }
    function write(items) { var s = store(); if (s) { try { s.setItem(KEY, JSON.stringify(items)); } catch (e) {} } }

    function fresh(items, now) {                  // anything older than the server will accept is dropped, not sent
        return items.filter(function(i) { return i && i.id && i.status && now - Date.parse(i.at) <= MAX_AGE_MS; });
    }
    /* kind is 'response' (an assignment, the original use) or 'check' (a unit sent to look at an alert). Items saved before
       v67 have no kind and are responses. A check report also carries its outcome and note. */
    function kindOf(i) { return i.kind || 'response'; }
    function add(id, status, now, extra) {
        now = now || Date.now();
        extra = extra || {};
        var kind = extra.kind || 'response';
        var items = fresh(read(), now);
        if (items.some(function(i) { return i.id === id && i.status === status && kindOf(i) === kind; })) return { added: false, reason: 'already waiting', items: items };
        if (items.length >= MAX_ITEMS) return { added: false, reason: 'queue full', items: items };
        var item = { id: id, status: status, at: new Date(now).toISOString() };
        if (kind !== 'response') item.kind = kind;
        if (extra.outcome) item.outcome = String(extra.outcome);
        if (extra.note) item.note = String(extra.note).slice(0, 300);
        items.push(item);
        write(items); return { added: true, items: items };
    }
    function list(now) { var items = fresh(read(), now || Date.now()); write(items); return items; }

    /* send(item) must return a Promise of {ok, status}. Items go out in the order they were tapped. A refusal from the
       server (409 already done, 403, 404) means retrying will never help, so the item is dropped and reported.
       A network failure stops the run and keeps everything that has not been sent. */
    function flush(send, now) {
        var items = list(now), report = { sent: 0, dropped: [], waiting: 0 }, i = 0;
        function next() {
            if (i >= items.length) { write(items.slice(i)); report.waiting = 0; return Promise.resolve(report); }
            var item = items[i];
            return send(item).then(function(res) {
                i += 1;
                if (res.ok) report.sent += 1; else report.dropped.push({ item: item, status: res.status });
                write(items.slice(i)); return next();
            }, function() { write(items.slice(i)); report.waiting = items.length - i; return report; });
        }
        return next();
    }
    root.gspFieldQueue = { add: add, list: list, flush: flush, kindOf: kindOf, KEY: KEY };
})(typeof window !== 'undefined' ? window : globalThis);
