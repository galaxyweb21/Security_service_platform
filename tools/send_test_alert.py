#!/usr/bin/env python3
"""
Send ONE test camera alert to the platform, as a camera would. Standard library only (works on Windows).

    python tools/send_test_alert.py --url https://YOUR-APP.onrender.com --camera CAM-DEMO-1 --key THE_CAMERA_KEY
    python tools/send_test_alert.py --url ... --camera CAM-DEMO-1 --key ... --kind FIRE_SMOKE --confidence 0.9

Get the key: sign in as admin_demo, open /cameras/setup/, press the key button for the camera (shown once).
Kinds: VIOLENCE_SUSPECTED, FIRE_SMOKE, COLLISION and the others listed in incidents/camera_rules.py.
Prints the platform's answer. Demo cameras only; this sends no picture.
"""

import argparse
import json
import sys
import urllib.error
import urllib.request
from datetime import datetime, timezone


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--url', required=True)
    ap.add_argument('--camera', required=True)
    ap.add_argument('--key', required=True)
    ap.add_argument('--kind', default='VIOLENCE_SUSPECTED')
    ap.add_argument('--confidence', type=float, default=0.8)
    a = ap.parse_args()
    body = {'camera': a.camera, 'kind': a.kind, 'confidence': a.confidence, 'detected_at': datetime.now(timezone.utc).isoformat()}
    req = urllib.request.Request(a.url.rstrip('/') + '/api/cameras/ingest/', data=json.dumps(body).encode(),
                                 headers={'Content-Type': 'application/json', 'X-Camera-Key': a.key}, method='POST')
    try:
        with urllib.request.urlopen(req, timeout=60) as r:       # a sleeping free host can take about a minute to wake
            print(r.status, r.read().decode())
    except urllib.error.HTTPError as e:
        print(e.code, e.read().decode())
        sys.exit(1)
    except OSError as e:
        print('Could not reach the platform:', e)
        sys.exit(2)


if __name__ == '__main__':
    main()
