// Run with:  node tools/test_field_queue.js
const assert = require('assert');
const mem = {}; globalThis.localStorage = { getItem: k => (k in mem ? mem[k] : null), setItem: (k, v) => { mem[k] = String(v); }, removeItem: k => { delete mem[k]; } };
require('../core/static/core/field_queue.js');
const q = globalThis.gspFieldQueue;
const reset = () => { delete mem[q.KEY]; };
const T0 = Date.parse('2026-12-06T12:00:00Z');

// an old-style response item (no kind) still works
reset();
assert.strictEqual(q.add(5, 'EN_ROUTE', T0).added, true);
assert.strictEqual(q.kindOf(q.list(T0)[0]), 'response');
// the same id and status is a different thing for a check and an assignment
assert.strictEqual(q.add(5, 'EN_ROUTE', T0, { kind: 'check' }).added, true);
assert.strictEqual(q.add(5, 'EN_ROUTE', T0, { kind: 'check' }).added, false);
assert.strictEqual(q.list(T0).length, 2);

// a report keeps its outcome and words
reset();
q.add(9, 'REPORTED', T0, { kind: 'check', outcome: 'FALSE_ALARM', note: 'Only a bonfire behind the shop.' });
const it = q.list(T0)[0];
assert.deepStrictEqual([it.kind, it.outcome, it.note], ['check', 'FALSE_ALARM', 'Only a bonfire behind the shop.']);

// items go out in the order they were tapped, with the tap time; a refusal is dropped, a network failure keeps the rest
reset();
q.add(9, 'EN_ROUTE', T0, { kind: 'check' });
q.add(9, 'AT_PLACE', T0 + 60000, { kind: 'check' });
q.add(9, 'REPORTED', T0 + 120000, { kind: 'check', outcome: 'REAL', note: 'Two men fighting, one hurt.' });
const sent = [];
q.flush(i => { sent.push(i.status + '@' + i.at); return Promise.resolve({ ok: true }); }, T0 + 200000).then(rep => {
  assert.deepStrictEqual(sent.map(s => s.split('@')[0]), ['EN_ROUTE', 'AT_PLACE', 'REPORTED']);
  assert.strictEqual(sent[0].split('@')[1], '2026-12-06T12:00:00.000Z');
  assert.strictEqual(rep.sent, 3); assert.strictEqual(q.list(T0 + 200000).length, 0);

  reset();
  q.add(1, 'EN_ROUTE', T0, { kind: 'check' }); q.add(1, 'AT_PLACE', T0 + 1000, { kind: 'check' });
  return q.flush(i => Promise.resolve({ ok: false, status: 409 }), T0 + 5000).then(r2 => {
    assert.strictEqual(r2.dropped.length, 2); assert.strictEqual(q.list(T0 + 5000).length, 0);
    reset(); q.add(1, 'EN_ROUTE', T0, { kind: 'check' }); q.add(1, 'AT_PLACE', T0 + 1000, { kind: 'check' });
    let n = 0;
    return q.flush(i => (n++ === 0 ? Promise.resolve({ ok: true }) : Promise.reject(new Error('offline'))), T0 + 5000).then(r3 => {
      assert.strictEqual(r3.sent, 1); assert.strictEqual(r3.waiting, 1);
      assert.strictEqual(q.list(T0 + 5000)[0].status, 'AT_PLACE');
      // older than six hours is dropped, not sent
      assert.strictEqual(q.list(T0 + 7 * 3600 * 1000).length, 0);
      console.log('field queue: all checks passed');
    });
  });
}).catch(e => { console.error(e); process.exit(1); });
