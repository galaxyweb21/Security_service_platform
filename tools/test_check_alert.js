// Run with:  node tools/test_check_alert.js
const assert = require('assert');
const a = require('../core/static/core/check_alert.js');

const live = { type: 'alert', category: 'incident', severity: 'warn', title: 'POL-D-1 reports: Real: needs an incident', metadata: { check_id: 7, outcome: 'REAL' } };
assert.strictEqual(a.isRealReport(live), true);
// only a REAL report from a check, nothing else, may raise the pop-up
assert.strictEqual(a.isRealReport(Object.assign({}, live, { metadata: { check_id: 7, outcome: 'FALSE_ALARM' } })), false);
assert.strictEqual(a.isRealReport(Object.assign({}, live, { metadata: { check_id: 7, outcome: 'UNCLEAR' } })), false);
assert.strictEqual(a.isRealReport(Object.assign({}, live, { metadata: { outcome: 'REAL' } })), false);              // no check id
assert.strictEqual(a.isRealReport(Object.assign({}, live, { metadata: { check_id: '7', outcome: 'REAL' } })), false);
assert.strictEqual(a.isRealReport(Object.assign({}, live, { category: 'security' })), false);
assert.strictEqual(a.isRealReport(Object.assign({}, live, { type: 'heartbeat' })), false);
assert.strictEqual(a.isRealReport(null), false);
assert.strictEqual(a.isRealReport({ type: 'alert' }), false);

// shown only while still waiting for a decision, judged from the server's list
const row = { id: 7, outcome: 'REAL', decision: '', status: 'REPORTED', unit_name: 'POL-D-1', place: 'Makola Junction', report_note: 'Two men fighting' };
assert.strictEqual(a.stillWaiting([row], 7), true);
assert.strictEqual(a.stillWaiting([Object.assign({}, row, { decision: 'CONFIRM' })], 7), false);
assert.strictEqual(a.stillWaiting([Object.assign({}, row, { decision: 'DISMISS' })], 7), false);
assert.strictEqual(a.stillWaiting([Object.assign({}, row, { status: 'CANCELLED' })], 7), false);
assert.strictEqual(a.stillWaiting([Object.assign({}, row, { outcome: 'FALSE_ALARM' })], 7), false);
assert.strictEqual(a.stillWaiting([row], 8), false);
assert.strictEqual(a.stillWaiting([], 7), false);
assert.strictEqual(a.stillWaiting(null, 7), false);

// wording says what the unit reported, not that it is true
assert.strictEqual(a.bannerText(row), 'POL-D-1 reports it is real: Makola Junction');

// sound: never for a replay, never when muted, at most MAX_REPEATS times
assert.strictEqual(a.shouldSound(false, false, 0), true);
assert.strictEqual(a.shouldSound(true, false, 0), false);
assert.strictEqual(a.shouldSound(false, true, 0), false);
assert.strictEqual(a.shouldSound(false, false, a.MAX_REPEATS), false);
assert.strictEqual(a.shouldSound(false, false, a.MAX_REPEATS - 1), true);
console.log('check alert: all checks passed');
