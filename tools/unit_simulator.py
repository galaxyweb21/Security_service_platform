#!/usr/bin/env python3
"""
Pretend to be a responder's phone: sign in and send a unit's position while it
"drives" in a straight line from where it is to a destination. Lets you watch the
live map without a phone or GPS. Standard library only.

    python tools/unit_simulator.py --url http://127.0.0.1:8000 --user officer1 --password "..." ^
        --unit-id 1 --from 6.6885,-1.6244 --to 6.7100,-1.5900 --kmh 60

--unit-id is the unit's database id (the number in /admin/incidents/responseunit/<id>/, or in
/api/units/). The user must be allowed to update that unit (its own agency, or System_Admin).
With two-factor on, turn it off for the demo (TWOFACTOR_REQUIRED=0).
"""

import argparse
import http.cookiejar
import json
import math
import sys
import time
import urllib.error
import urllib.parse
import urllib.request


def steps(start, end, kmh, every_s):
    """Positions from start to end at kmh, one every `every_s` seconds (includes both ends)."""
    lat1, lon1 = start
    lat2, lon2 = end
    km = 111.19 * math.hypot(lat2 - lat1, (lon2 - lon1) * math.cos(math.radians((lat1 + lat2) / 2)))
    n = max(1, int(math.ceil(km / (kmh * every_s / 3600.0))))
    return [(lat1 + (lat2 - lat1) * i / n, lon1 + (lon2 - lon1) * i / n) for i in range(n + 1)]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--url', required=True)
    ap.add_argument('--user', required=True)
    ap.add_argument('--password', required=True)
    ap.add_argument('--unit-id', required=True, type=int)
    ap.add_argument('--from', dest='start', required=True, help='lat,lon')
    ap.add_argument('--to', dest='end', required=True, help='lat,lon')
    ap.add_argument('--kmh', type=float, default=50.0)
    ap.add_argument('--every', type=float, default=6.0, help='seconds between positions (server minimum is 4)')
    a = ap.parse_args()
    base = a.url.rstrip('/')
    start = tuple(float(x) for x in a.start.split(','))
    end = tuple(float(x) for x in a.end.split(','))

    jar = http.cookiejar.CookieJar()
    op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))

    def token():
        return next((c.value for c in jar if c.name == 'csrftoken'), '')

    op.open(base + '/login/')
    body = urllib.parse.urlencode({'username': a.user, 'password': a.password, 'csrfmiddlewaretoken': token()}).encode()
    req = urllib.request.Request(base + '/login/', data=body, headers={'Referer': base + '/login/'})
    try:
        op.open(req)
    except urllib.error.HTTPError as e:
        print('Login failed:', e.code)
        return 1
    if not any(c.name == 'sessionid' for c in jar):
        print('Login failed: wrong username or password.')
        return 1
    print('Signed in as', a.user)

    def post(path, payload):
        r = urllib.request.Request(base + path, data=json.dumps(payload).encode(), method='POST', headers={
            'Content-Type': 'application/json', 'X-CSRFToken': token(), 'Referer': base + '/'})
        try:
            with op.open(r, timeout=10) as resp:
                return resp.status, json.loads(resp.read() or b'{}')
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read() or b'{}')

    try:
        for lat, lon in steps(start, end, a.kmh, a.every):
            status, body = post('/api/units/%d/position/' % a.unit_id,
                                {'lat': lat, 'lon': lon, 'accuracy': 8, 'speed': a.kmh / 3.6})
            print('%.5f, %.5f -> %s %s' % (lat, lon, status, body))
            if status >= 400:
                return 1
            time.sleep(a.every)
        print('Arrived.')
    except KeyboardInterrupt:
        pass
    finally:
        print('Stopping:', post('/api/units/%d/position-stop/' % a.unit_id, {})[0])
    return 0


if __name__ == '__main__':
    sys.exit(main())
