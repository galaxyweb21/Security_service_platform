// Run with:  node tools/test_guidance.js
const assert = require('assert');
const g = require('../core/static/core/guidance.js');

// A straight road heading north along longitude -0.2, with a turn at lat 5.62 and an arrival at 5.62,-0.19
const M_PER_DEG = 111195;
const route = {
    source: 'road-routing', distance_m: 3400, duration_s: 600,
    geometry: [[5.60, -0.2], [5.62, -0.2], [5.62, -0.19]],
    steps: [
        { text: 'Head north on Ring Road', lat: 5.60, lon: -0.2, distance_m: 2200 },
        { text: 'Turn right onto Liberation Road', lat: 5.62, lon: -0.2, distance_m: 1100 },
        { text: 'Arrive at the destination (left side)', lat: 5.62, lon: -0.19, distance_m: 0 },
    ],
};
const at = (lat, lon, accuracy) => ({ lat, lon, accuracy });
const metresNorthOfTurn = (m) => 5.62 - m / M_PER_DEG;

// wording
assert.strictEqual(g.spokenDistance(300), '300 metres');
assert.strictEqual(g.spokenDistance(137), '140 metres');
assert.strictEqual(g.spokenDistance(1000), '1 kilometre');
assert.strictEqual(g.spokenDistance(16300), '16 point 3 kilometres');
assert.strictEqual(g.spokenDuration(26 * 60), '26 minutes');
assert.strictEqual(g.spokenDuration(3900), '1 hour 5 minutes');
assert.strictEqual(g.inPhrase('Turn right onto Liberation Road', 300), 'In 300 metres, turn right onto Liberation Road');
assert.strictEqual(g.inPhrase('Arrive at the destination (left side)', 150), 'In 150 metres, you will arrive at the destination, on the left');
assert.strictEqual(g.nowPhrase('Arrive at the destination (left side)'), 'You have arrived at the destination, on the left');
assert(g.routeSummary({ source: 'straight-line', distance_m: 2000, duration_s: 300, steps: [{ text: 'Head north: 1 km' }] }).includes('straight-line estimate'));

// geometry
assert(Math.abs(g.haversineM({ lat: 5.6, lon: -0.2 }, { lat: 5.61, lon: -0.2 }) - 1111.95) < 2);
assert(g.offRouteM(at(5.61, -0.2), route.geometry) < 1);
assert(Math.abs(g.offRouteM(at(5.61, -0.2 + 100 / (M_PER_DEG * Math.cos(5.61 * Math.PI / 180))), route.geometry) - 100) < 3);

// following the route: each announcement once, in order
let guide = new g.Guide(route);
let r = guide.update(at(5.60, -0.2));                         // 2.2 km before the turn: silent
assert.deepStrictEqual(r.say, []);
r = guide.update(at(metresNorthOfTurn(500), -0.2));
assert.deepStrictEqual(r.say, ['In 500 metres, turn right onto Liberation Road']);
r = guide.update(at(metresNorthOfTurn(450), -0.2));           // no repeat
assert.deepStrictEqual(r.say, []);
r = guide.update(at(metresNorthOfTurn(120), -0.2));
assert.deepStrictEqual(r.say, ['In 120 metres, turn right onto Liberation Road']);
r = guide.update(at(metresNorthOfTurn(20), -0.2));
assert.deepStrictEqual(r.say, ['Turn right onto Liberation Road']);
r = guide.update(at(5.62, -0.1995));                          // on the new road, ~55 m from arrival
assert.strictEqual(r.arrived, false);
r = guide.update(at(5.62, -0.1899));
assert.deepStrictEqual(r.say, ['You have arrived at the destination, on the left']);
assert.strictEqual(r.arrived, true);
assert.deepStrictEqual(guide.update(at(5.62, -0.19)).say, []);   // finished: silent

// off route needs 3 poor fixes in a row, and a good fix resets the count
guide = new g.Guide(route);
const lost = at(5.61, -0.1985);                               // roughly 160 m off the road
assert.strictEqual(guide.update(lost).offRoute, false);
assert.strictEqual(guide.update(lost).offRoute, false);
assert.strictEqual(guide.update(at(5.61, -0.2)).offRoute, false);   // back on the road: reset
assert.strictEqual(guide.update(lost).offRoute, false);
assert.strictEqual(guide.update(lost).offRoute, false);
assert.strictEqual(guide.update(lost).offRoute, true);

// vague fixes are ignored
guide = new g.Guide(route);
assert.deepStrictEqual(guide.update(at(metresNorthOfTurn(20), -0.2, 800)).say, []);

// a short step right after a turn is still announced
const tight = { source: 'road-routing', distance_m: 500, duration_s: 60, geometry: [[5.6, -0.2], [5.6, -0.1995], [5.601, -0.1995]],
    steps: [{ text: 'Head east', lat: 5.6, lon: -0.2, distance_m: 55 },
            { text: 'Turn left onto A St', lat: 5.6, lon: -0.1995, distance_m: 110 },
            { text: 'Arrive at the destination', lat: 5.601, lon: -0.1995, distance_m: 0 }] };
guide = new g.Guide(tight);
r = guide.update(at(5.6, -0.19951));
assert(r.say[0] === 'Turn left onto A St', JSON.stringify(r.say));

console.log('guidance: all checks passed');
