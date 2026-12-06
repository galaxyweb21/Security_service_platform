#!/usr/bin/env python3
"""
Laptop-camera demo for the Ghana Security Platform. Uses your webcam to try the
whole camera-alert flow on one machine, with NO real detection model:

  * MOTION: when something moves in front of the camera a detection of kind OTHER
    is sent (this is real video analysis, just a very simple one).
  * KEYS: press a key to send a pretend detection, as if an AI model had seen it:
        f = fire/smoke     c = vehicle collision   p = person down
        g = crowd          i = restricted-area entry
        v = suspected violence   w = suspected weapon
        t = turn the "tracked subject" on/off (adds track id demo-1 to what you send)
        1, 2, ... = switch between the cameras you registered (each has its own location)
        q = quit
  Everything arrives in the dashboard's "Camera alerts to review" panel, where an
  operator confirms or dismisses it. Nothing is stored except the small JSON detection.

Run (after registering cameras; see README "Street cameras"):

    pip install opencv-python        # if you only have opencv-python-headless, keys work in the
                                     # terminal and there is no preview window (that is fine)
    python tools/camera_laptop_demo.py --url http://127.0.0.1:8000 ^
        --camera CAM-LAP-1:gsp_cam_xxxx --camera CAM-LAP-2:gsp_cam_yyyy

Use --no-window if the preview window gives trouble, --no-motion to turn motion detection off, --device 1 to use another webcam,
--video clip.mp4 to use a video file instead of the webcam.
"""

import argparse
import sys
import time

sys.path.insert(0, __import__('os').path.dirname(__import__('os').path.abspath(__file__)))
from camera_edge_example import make_body, post_body, heartbeat   # noqa: E402
from outbox import Outbox   # noqa: E402

KEYS = {
    'f': 'FIRE_SMOKE', 'c': 'COLLISION', 'p': 'PERSON_DOWN', 'g': 'CROWD',
    'i': 'INTRUSION', 'v': 'VIOLENCE_SUSPECTED', 'w': 'WEAPON_SUSPECTED',
}


def motion_fraction(prev_gray, gray, threshold=25):
    """Share (0-1) of pixels that changed noticeably between two blurred grey frames."""
    import numpy as np
    diff = np.abs(gray.astype('int16') - prev_gray.astype('int16'))
    return float((diff > threshold).mean())


def motion_confidence(fraction, minimum=0.02):
    """No detection under `minimum` of the picture moving; bigger movement = higher confidence (max 0.95)."""
    if fraction < minimum:
        return 0.0
    return round(min(0.95, 0.5 + fraction * 2.0), 3)


def read_key(gui, cv2):
    """One key press, or '' if none. Window keys if a preview window exists, else the terminal."""
    if gui:
        k = cv2.waitKey(1) & 0xFF
        return chr(k).lower() if 0 < k < 128 else ''
    try:
        import msvcrt
        return msvcrt.getwch().lower() if msvcrt.kbhit() else ''
    except ImportError:          # macOS / Linux terminal
        import select
        if select.select([sys.stdin], [], [], 0)[0]:
            return (sys.stdin.read(1) or '').lower()
        return ''


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--url', required=True)
    ap.add_argument('--camera', action='append', required=True, metavar='CODE:KEY',
                    help='registered camera; repeat for more than one')
    ap.add_argument('--device', type=int, default=0)
    ap.add_argument('--video', help='use a video file instead of a webcam')
    ap.add_argument('--no-motion', action='store_true')
    ap.add_argument('--outbox', default='camera_outbox.jsonl', help='file that keeps detections while the server is unreachable')
    ap.add_argument('--serve', type=int, metavar='PORT', help='also publish the video at http://127.0.0.1:PORT/stream so the dashboard can show it')
    ap.add_argument('--no-window', action='store_true', help='no preview window; use keys in the terminal')
    ap.add_argument('--min-gap', type=float, default=20.0, help='seconds between motion alerts')
    a = ap.parse_args()

    box = Outbox(a.outbox)
    keys = {}
    cams = []
    for c in a.camera:
        code, _, key = c.partition(':')
        if not code or not key:
            ap.error('--camera must look like CODE:KEY')
        cams.append((code, key))
        keys[code] = key

    import cv2
    hub = None
    if a.serve:
        from mjpeg_server import FrameHub, start_server
        hub = FrameHub()
        start_server(hub, a.serve)
        print('Live video at http://127.0.0.1:%d/stream  (register the camera with --view-url that address)' % a.serve)
    cap = cv2.VideoCapture(a.video if a.video else a.device)
    if not cap.isOpened():
        print('Could not open the camera. Close other apps using it, or try --device 1.', file=sys.stderr)
        return 2

    gui = not a.no_window
    try:
        if gui:
            cv2.namedWindow('GSP camera demo')
    except cv2.error:
        gui = False
    if not gui:
        print('No preview window. Use the keys in this terminal; q to quit.')

    active, track_on, prev, last_motion, last_beat = 0, False, None, 0.0, 0.0

    def queue(code, kind, conf):
        box.add(make_body(code, kind, conf, 'demo-1' if track_on else ''))

    def post(body):
        res = post_body(a.url, keys[body['camera']], body)
        print('%s %s -> %s %s' % (body['camera'], body['kind'], res[0], res[1].get('outcome') or res[1].get('detail')))
        return res

    status = 'ready'
    print('Camera %s active. Keys: f c p g i v w  t=track  1-%d=switch camera  q=quit' % (cams[0][0], len(cams)))
    while True:
        ok, frame = cap.read()
        if not ok:
            if a.video:
                break
            time.sleep(0.2)
            continue
        code, key = cams[active]
        if hub:
            hub.update(frame)
        if time.time() - last_beat > 30:        # tell the platform every camera is alive
            last_beat = time.time()
            for c, k in cams:
                heartbeat(a.url, k, c)

        if not a.no_motion:
            gray = cv2.GaussianBlur(cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY), (21, 21), 0)
            if prev is not None:
                conf = motion_confidence(motion_fraction(prev, gray))
                if conf and time.time() - last_motion >= a.min_gap:
                    last_motion = time.time()
                    queue(code, 'OTHER', conf)
                    status = 'motion queued'
            prev = gray

        if len(box):
            box.flush(post)
        k = read_key(gui, cv2)
        if k == 'q':
            break
        if k in KEYS:
            queue(code, KEYS[k], 0.85)
            status = '%s queued' % KEYS[k]
        elif k == 't':
            track_on = not track_on
            status = 'tracked subject %s' % ('ON (track id demo-1)' if track_on else 'off')
            print(status)
        elif k.isdigit() and 1 <= int(k) <= len(cams):
            active = int(k) - 1
            status = 'camera %s' % cams[active][0]
            print(status)

        if gui:
            view = frame.copy()
            cv2.putText(view, '%s%s | %s%s' % (cams[active][0], ' [TRACK]' if track_on else '', status, ' | waiting to send: %d' % len(box) if len(box) else ''),
                        (10, 24), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 255, 0), 2)
            cv2.imshow('GSP camera demo', view)
        else:
            time.sleep(0.03)

    deadline = time.time() + 20             # on quit / end of a video file, give waiting detections a last chance
    while len(box) and time.time() < deadline:
        box.flush(post)
        time.sleep(0.5)
    if len(box):
        print('%d detection(s) still waiting; they are kept in %s and sent next time (if under 13 minutes old).' % (len(box), a.outbox))
    cap.release()
    if gui:
        cv2.destroyAllWindows()
    return 0


if __name__ == '__main__':
    sys.exit(main())
