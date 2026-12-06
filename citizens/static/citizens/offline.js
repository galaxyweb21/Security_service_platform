/* Keeps a citizen's report on their own phone when there is no signal, and sends it when the signal returns.
 *
 *   gspQueue.add(body, owner)     -> true, or false when 5 reports are already waiting
 *   gspQueue.count(owner)
 *   gspQueue.clear(owner)
 *   gspQueue.flush(owner, csrf)   -> Promise<{ sent: [reference...], dropped: [message...], pending: n }>
 *
 * Reports are stored only in this browser (localStorage), tagged with the account that wrote them so another person
 * signing in on the same phone never sends them. Each carries the time it was written, so responders can see it was late.
 * The report's own client_token makes a retry safe: the server returns the same report instead of making a second one.
 */
(function () {
  'use strict';
  var KEY = 'gspQueue', MAX = 5, MAX_AGE_MS = 48 * 3600 * 1000;

  function read() { try { var v = JSON.parse(localStorage.getItem(KEY) || '[]'); return Array.isArray(v) ? v : []; } catch (e) { return []; } }
  function write(items) { try { localStorage.setItem(KEY, JSON.stringify(items)); return true; } catch (e) { return false; } }
  function mine(owner) { return read().filter(function (i) { return i.owner === owner; }); }

  function add(body, owner) {
    var items = read();
    if (items.filter(function (i) { return i.owner === owner; }).length >= MAX) return false;
    var copy = JSON.parse(JSON.stringify(body));
    if (!copy.client_token) copy.client_token = String(Date.now()) + Math.random().toString(16).slice(2);
    copy.written_at = copy.written_at || new Date().toISOString();
    items.push({ owner: owner, body: copy });
    return write(items);
  }
  function count(owner) { return mine(owner).length; }
  function clear(owner) { write(read().filter(function (i) { return i.owner !== owner; })); }

  var flushing = null;
  function flush(owner, csrf) {
    if (flushing) return flushing;
    var out = { sent: [], dropped: [], pending: 0 };
    var queue = mine(owner);
    function remove(item) { write(read().filter(function (i) { return i.body.client_token !== item.body.client_token || i.owner !== owner; })); }
    function next(i) {
      if (i >= queue.length) { out.pending = count(owner); return Promise.resolve(out); }
      var item = queue[i];
      if (Date.now() - Date.parse(item.body.written_at) > MAX_AGE_MS) { remove(item); out.dropped.push('A report written more than 2 days ago was not sent. If it still matters, please report again or call 112.'); return next(i + 1); }
      return fetch('/report/api/reports/', { method: 'POST', credentials: 'same-origin',
        headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrf }, body: JSON.stringify(item.body) })
        .then(function (r) { return r.json().catch(function () { return {}; }).then(function (j) { return { status: r.status, body: j }; }); })
        .then(function (res) {
          if (res.status === 200 || res.status === 201) { remove(item); out.sent.push(res.body.reference); return next(i + 1); }
          if (res.status === 400 || res.status === 413) {           // will never be accepted as written
            remove(item);
            var errs = (res.body && res.body.errors) || {};
            out.dropped.push('A saved report was not accepted: ' + (Object.keys(errs).map(function (k) { return errs[k]; }).join(' ') || 'please send it again.'));
            return next(i + 1);
          }
          out.pending = count(owner);       // 401 (sign in again), 403, 429, 5xx: keep it and try later
          return out;
        })
        .catch(function () { out.pending = count(owner); return out; });
    }
    flushing = next(0).then(function (r) { flushing = null; return r; }, function (e) { flushing = null; throw e; });
    return flushing;
  }

  window.gspQueue = { add: add, count: count, clear: clear, flush: flush };
})();
