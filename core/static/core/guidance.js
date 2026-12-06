/*
 * Voice guidance logic for the directions panel. No DOM and no speech here: it only decides WHAT to
 * say and WHEN, from the route and the responder's position, so it can be tested with plain Node
 * (node tools/test_guidance.js). The dashboard speaks the returned text with the browser's
 * speechSynthesis (free, on-device, no network).
 */
(function (root) {
    'use strict';

    var EARTH_M = 6371008.8;
    function rad(d) { return d * Math.PI / 180; }

    function haversineM(a, b) {
        var dp = rad(b.lat - a.lat), dl = rad(b.lon - a.lon);
        var h = Math.sin(dp / 2) * Math.sin(dp / 2) +
            Math.cos(rad(a.lat)) * Math.cos(rad(b.lat)) * Math.sin(dl / 2) * Math.sin(dl / 2);
        return 2 * EARTH_M * Math.asin(Math.sqrt(h));
    }

    // Distance from point p to the segment a-b, in metres (local flat-earth approximation: fine at road scale).
    function distToSegmentM(p, a, b) {
        var k = Math.cos(rad(p.lat));
        function xy(q) { return [rad(q.lon) * k * EARTH_M, rad(q.lat) * EARTH_M]; }
        var P = xy(p), A = xy(a), B = xy(b);
        var dx = B[0] - A[0], dy = B[1] - A[1];
        var len2 = dx * dx + dy * dy;
        var t = len2 === 0 ? 0 : Math.max(0, Math.min(1, ((P[0] - A[0]) * dx + (P[1] - A[1]) * dy) / len2));
        var cx = A[0] + t * dx, cy = A[1] + t * dy;
        return Math.sqrt((P[0] - cx) * (P[0] - cx) + (P[1] - cy) * (P[1] - cy));
    }

    // geometry is [[lat, lon], ...]
    function offRouteM(p, geometry) {
        if (!geometry || geometry.length < 2) return 0;
        var best = Infinity;
        for (var i = 1; i < geometry.length; i++) {
            var d = distToSegmentM(p, { lat: geometry[i - 1][0], lon: geometry[i - 1][1] }, { lat: geometry[i][0], lon: geometry[i][1] });
            if (d < best) best = d;
        }
        return best;
    }

    function spokenDistance(m) {
        if (m >= 950) {
            var km = Math.round(m / 100) / 10;
            return (km === 1 ? '1 kilometre' : String(km).replace('.', ' point ') + ' kilometres');
        }
        var r = m >= 150 ? Math.round(m / 50) * 50 : Math.max(10, Math.round(m / 10) * 10);
        return r + ' metres';
    }

    function spokenDuration(s) {
        var min = Math.max(1, Math.round(s / 60));
        if (min < 60) return min + (min === 1 ? ' minute' : ' minutes');
        var h = Math.floor(min / 60), m = min % 60;
        return h + (h === 1 ? ' hour' : ' hours') + (m ? ' ' + m + ' minutes' : '');
    }

    function lcfirst(t) { return t.charAt(0).toLowerCase() + t.slice(1); }
    function side(text) { var m = text.match(/\((left|right) side\)/); return m ? ', on the ' + m[1] : ''; }

    // "Arrive at the destination (left side)" must be said as a future event when announced early.
    function inPhrase(text, distM) {
        var d = spokenDistance(distM);
        if (/^Arrive/i.test(text)) return 'In ' + d + ', you will arrive at the destination' + side(text);
        return 'In ' + d + ', ' + lcfirst(text);
    }

    function nowPhrase(text) {
        if (/^Arrive/i.test(text)) return 'You have arrived at the destination' + side(text);
        return text.replace(/\s*\((left|right) side\)/, '');
    }

    function routeSummary(route) {
        var first = route.steps && route.steps[0] ? '. ' + route.steps[0].text : '';
        var tail = route.source === 'road-routing' ? '' : '. This is a straight-line estimate only';
        return 'Route found. ' + spokenDistance(route.distance_m) + ', about ' + spokenDuration(route.duration_s) + first + tail;
    }

    var FAR_M = 600, NEAR_M = 150, NOW_M = 40, OFF_ROUTE_M = 60, OFF_ROUTE_UPDATES = 3, MAX_ACCURACY_M = 100;

    /*
     * Follows a route. Call update({lat, lon, accuracy}) on each position fix; it returns
     * { say: [strings], offRoute: bool, arrived: bool }.
     */
    function Guide(route) {
        this.route = route;
        this.idx = 1;                  // next manoeuvre to approach (step 0 is "depart")
        this.said = {};                // "idx:far|near|now" already spoken
        this.offCount = 0;
        this.done = false;
    }

    Guide.prototype.update = function (pos) {
        var out = { say: [], offRoute: false, arrived: false };
        if (this.done || !pos) return out;
        if (pos.accuracy && pos.accuracy > MAX_ACCURACY_M) return out;       // too vague to guide on
        var steps = this.route.steps || [];
        if (steps.length < 2) return out;

        if (offRouteM(pos, this.route.geometry) > OFF_ROUTE_M) {
            this.offCount += 1;
            if (this.offCount >= OFF_ROUTE_UPDATES) { out.offRoute = true; this.offCount = 0; }
            return out;
        }
        this.offCount = 0;

        while (this.idx < steps.length) {
            var step = steps[this.idx];
            if (step.lat === null || step.lat === undefined) { this.idx += 1; continue; }
            var d = haversineM(pos, { lat: step.lat, lon: step.lon });
            var key = this.idx + ':';
            var last = this.idx === steps.length - 1;

            if (d <= NOW_M) {
                if (!this.said[key + 'now']) { this.said[key + 'now'] = true; out.say.push(nowPhrase(step.text)); }
                if (last) { this.done = true; out.arrived = true; }
                this.idx += 1;
                continue;                               // the next manoeuvre may also be close
            }
            if (d <= NEAR_M) {
                if (!this.said[key + 'near']) { this.said[key + 'near'] = true; this.said[key + 'far'] = true; out.say.push(inPhrase(step.text, d)); }
            } else if (d <= FAR_M) {
                if (!this.said[key + 'far']) { this.said[key + 'far'] = true; out.say.push(inPhrase(step.text, d)); }
            }
            break;
        }
        return out;
    };

    var api = {
        haversineM: haversineM, distToSegmentM: distToSegmentM, offRouteM: offRouteM,
        spokenDistance: spokenDistance, spokenDuration: spokenDuration, routeSummary: routeSummary,
        inPhrase: inPhrase, nowPhrase: nowPhrase, Guide: Guide,
        FAR_M: FAR_M, NEAR_M: NEAR_M, NOW_M: NOW_M, OFF_ROUTE_M: OFF_ROUTE_M
    };
    if (typeof module !== 'undefined' && module.exports) module.exports = api;
    else root.GspGuidance = api;
})(typeof window !== 'undefined' ? window : this);
