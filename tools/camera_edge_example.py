#!/usr/bin/env python3
"""
Example edge detector for the Ghana Security Platform.

This runs NEXT TO a camera (a small computer on the same network as the RTSP
stream), analyses video locally, and sends only small JSON detections to the
platform. No video is sent to the platform.

    # 1. Register the camera on the server and keep the key it prints:
    #      python manage.py register_camera CAM-ACC-0012 --name "Circle Junction" --region GA --lat 5.5700 --lon -0.2170
    # 2. Check the connection (sends one clearly marked test detection):
    #      python tools/camera_edge_example.py --url https://platform.example --camera CAM-ACC-0012 --key gsp_cam_... --test
    # 3. Put your own detector in detect() and run without --test.

detect() below is a PLACEHOLDER. Real detection of fire/smoke, collisions, crowds or
weapons needs a trained model (for example an object-detection network run with
OpenCV, ONNX Runtime or TensorRT) tested on footage from YOUR cameras. Expect false
alarms, especially for weapons, fights and loitering: that is why the platform makes a
person confirm every detection before it becomes an incident.

Only the Python standard library is needed for the part that talks to the platform.
"""

import argparse
import json
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone

sys.path.insert(0, __import__('os').path.dirname(__import__('os').path.abspath(__file__)))
from outbox import Outbox  # noqa: E402


def make_body(camera, kind, confidence, track_id='', snapshot_ref=''):
    body = {'camera': camera, 'kind': kind, 'confidence': confidence,
            'detected_at': datetime.now(timezone.utc).isoformat()}
    if track_id:
        body['track_id'] = track_id
    if snapshot_ref:
        body['snapshot_ref'] = snapshot_ref
    return body


def post_body(url, key, body):
    """POST one detection. Returns (status, json); status 0 means the network is down."""
    req = urllib.request.Request(url.rstrip('/') + '/api/cameras/ingest/', data=json.dumps(body).encode(),
                                 headers={'Content-Type': 'application/json', 'X-Camera-Key': key}, method='POST')
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status, json.loads(r.read() or b'{}')
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read() or b'{}')
        except ValueError:
            return e.code, {}
    except (OSError, ValueError):
        return 0, {'detail': 'network unreachable'}


def send(url, key, camera, kind, confidence, track_id='', snapshot_ref=''):
    return post_body(url, key, make_body(camera, kind, confidence, track_id, snapshot_ref))


def heartbeat(url, key, camera):
    """Tell the platform this camera is alive (call about once a minute). Returns the HTTP status."""
    req = urllib.request.Request(url.rstrip('/') + '/api/cameras/heartbeat/', data=json.dumps({'camera': camera}).encode(),
                                 headers={'Content-Type': 'application/json', 'X-Camera-Key': key}, method='POST')
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status
    except urllib.error.HTTPError as e:
        return e.code
    except OSError:
        return 0


def detect(frame):
    """
    PLACEHOLDER. Return a list of (kind, confidence, track_id) for this frame, e.g.
        [('FIRE_SMOKE', 0.83, ''), ('COLLISION', 0.77, 'veh-12')]
    kind is one of: FIRE_SMOKE COLLISION PERSON_DOWN CROWD INTRUSION LOITERING
                    VIOLENCE_SUSPECTED WEAPON_SUSPECTED OTHER
    track_id is an anonymous id from your tracker (optional). Do not put names,
    plate numbers or face identifiers in it.
    """
    return []


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--url', required=True)
    ap.add_argument('--camera', required=True)
    ap.add_argument('--key', required=True)
    ap.add_argument('--test', action='store_true', help='send one test detection and exit')
    ap.add_argument('--stream', help='RTSP/file path (needs opencv-python)')
    ap.add_argument('--min-gap', type=float, default=20.0, help='seconds between sends of the same kind')
    a = ap.parse_args()

    if a.test:
        status, body = send(a.url, a.key, a.camera, 'OTHER', 0.9)
        print(status, body)
        return 0 if status in (200, 202) else 1

    if not a.stream:
        print('Give --stream (RTSP url or video file), or use --test.', file=sys.stderr)
        return 2
    import cv2   # noqa: imported here so --test works without OpenCV
    cap = cv2.VideoCapture(a.stream)
    last, last_beat = {}, 0.0
    box = Outbox('camera_outbox.jsonl')      # keeps detections for up to 13 minutes if the network drops
    post = lambda body: post_body(a.url, a.key, body)   # noqa: E731
    while True:
        box.flush(post)
        if time.time() - last_beat > 60:
            last_beat = time.time()
            heartbeat(a.url, a.key, a.camera)
        ok, frame = cap.read()
        if not ok:
            time.sleep(2)
            cap = cv2.VideoCapture(a.stream)
            continue
        for kind, conf, track in detect(frame):
            if time.time() - last.get(kind, 0) < a.min_gap:
                continue
            last[kind] = time.time()
            box.add(make_body(a.camera, kind, conf, track))
            box.flush(post)
            print(kind, conf, 'sent' if not len(box) else 'waiting (%d queued)' % len(box))


if __name__ == '__main__':
    sys.exit(main())
