#!/usr/bin/env python3
"""
A first REAL detector for the camera feature: it finds people in the video with the HOG people detector that comes
built into OpenCV (no model download), follows them anonymously, and reports three things to the platform:

    CROWD       many people in view at once, for a few seconds
    INTRUSION   a person inside a zone you drew as restricted
    LOITERING   a person staying in view (or in a chosen zone) for a long time

An operator still confirms every alert. HOG is an older method: expect misses (people in the dark, far away, partly
hidden, seen from above) and false alarms; test it on your own footage before trusting it, and read the accuracy on the
"Camera health" page. It does NOT detect fire, weapons, fights or collisions, and it does not identify anyone.

    python tools/camera_detector.py --url http://127.0.0.1:8000 --camera CAM-LAP-1:gsp_cam_xxx --config tools/zones.example.json
    (add --video clip.mp4 for a file, --device 1 for another webcam, --show for a preview window with the zones drawn)

Zones are polygons in the picture's own coordinates (0..1 across and down); see tools/zones.example.json.
"""

import argparse
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from camera_edge_example import heartbeat, make_body, post_body   # noqa: E402
from detector_rules import CentroidTracker, Cooldown, RuleEngine   # noqa: E402
from outbox import Outbox   # noqa: E402


def nms(boxes, weights, overlap=0.5):
    """Drop boxes that mostly overlap a stronger one. boxes: [(x, y, w, h)]."""
    order = sorted(range(len(boxes)), key=lambda i: -weights[i])
    keep = []
    for i in order:
        x, y, w, h = boxes[i]
        ok = True
        for j in keep:
            X, Y, W, H = boxes[j]
            ix, iy = max(0, min(x + w, X + W) - max(x, X)), max(0, min(y + h, Y + H) - max(y, Y))
            if ix * iy / float(min(w * h, W * H) or 1) > overlap:
                ok = False
                break
        if ok:
            keep.append(i)
    return [boxes[i] for i in keep]


class PeopleFinder:
    def __init__(self, width=640, min_weight=0.5):
        import cv2
        self.cv2 = cv2
        self.hog = cv2.HOGDescriptor()
        self.hog.setSVMDetector(cv2.HOGDescriptor_getDefaultPeopleDetector())
        self.width, self.min_weight = width, min_weight

    def find(self, frame):
        """Centres (x, y in 0..1) of people found in the frame."""
        cv2 = self.cv2
        h, w = frame.shape[:2]
        scale = self.width / float(w)
        small = cv2.resize(frame, (self.width, int(h * scale))) if scale < 1 else frame
        rects, weights = self.hog.detectMultiScale(small, winStride=(8, 8), padding=(8, 8), scale=1.05)
        weights = [float(x) for x in (weights.flatten() if len(weights) else [])]
        pairs = [(tuple(int(v) for v in r), wt) for r, wt in zip(rects, weights) if wt >= self.min_weight]
        boxes = nms([p[0] for p in pairs], [p[1] for p in pairs])
        sh, sw = small.shape[:2]
        return [((x + bw / 2.0) / sw, (y + bh / 2.0) / sh) for x, y, bw, bh in boxes]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--url', required=True)
    ap.add_argument('--camera', required=True, metavar='CODE:KEY')
    ap.add_argument('--config', help='JSON file with zones and thresholds')
    ap.add_argument('--device', type=int, default=0)
    ap.add_argument('--video')
    ap.add_argument('--show', action='store_true')
    ap.add_argument('--fps', type=float, default=3.0, help='frames analysed per second (HOG is slow; 2-4 is plenty)')
    ap.add_argument('--cooldown', type=float, default=30.0)
    ap.add_argument('--serve', type=int, metavar='PORT', help='also publish the video at http://127.0.0.1:PORT/stream so the dashboard can show it')
    ap.add_argument('--outbox', default='camera_outbox.jsonl')
    a = ap.parse_args()
    code, _, key = a.camera.partition(':')
    if not code or not key:
        ap.error('--camera must look like CODE:KEY')
    cfg = json.load(open(a.config)) if a.config else {}
    engine, tracker, cooldown, box = RuleEngine(cfg), CentroidTracker(), Cooldown(a.cooldown), Outbox(a.outbox)
    post = lambda body: post_body(a.url, key, body)   # noqa: E731

    import cv2
    hub = None
    if a.serve:
        from mjpeg_server import FrameHub, start_server
        hub = FrameHub()
        start_server(hub, a.serve)
        print('Live video at http://127.0.0.1:%d/stream' % a.serve)
    cap = cv2.VideoCapture(a.video if a.video else a.device)
    if not cap.isOpened():
        print('Could not open the video source.', file=sys.stderr)
        return 2
    finder = PeopleFinder()
    last_beat = last_frame = last_report = 0.0
    frames = 0
    print('Watching as %s. Zones: %d restricted. Ctrl+C to stop.' % (code, len(engine.cfg['restricted_zones'])))
    try:
        while True:
            ok, frame = cap.read()
            if not ok:
                if a.video:
                    break
                time.sleep(0.5)
                continue
            if hub:
                hub.update(frame)
            now = time.time()
            if now - last_beat > 60:
                last_beat = now
                heartbeat(a.url, key, code)
            if len(box):
                box.flush(post)
            if now - last_frame < 1.0 / a.fps:
                continue
            last_frame = now
            people = finder.find(frame)
            frames += 1
            if now - last_report > 10:
                last_report = now
                print('%s analysed %d frames, %d person(s) in view now' % (time.strftime('%H:%M:%S'), frames, len(people)))
            visible = tracker.update(people, now)
            for kind, conf, track in engine.evaluate(visible, now):
                if cooldown.allow(kind, track, now):
                    box.add(make_body(code, kind, conf, track))
                    print('%s %s (%d in view) -> queued' % (time.strftime('%H:%M:%S'), kind, len(visible)))
                    box.flush(post)
            if a.show:
                h, w = frame.shape[:2]
                for poly in engine.cfg['restricted_zones']:
                    pts = [[int(x * w), int(y * h)] for x, y in poly]
                    cv2.polylines(frame, [__import__('numpy').array(pts)], True, (0, 0, 255), 2)
                for t in visible.values():
                    cv2.circle(frame, (int(t['x'] * w), int(t['y'] * h)), 6, (0, 255, 0), -1)
                cv2.imshow('GSP detector', frame)
                if cv2.waitKey(1) & 0xFF == ord('q'):
                    break
    except KeyboardInterrupt:
        pass
    deadline = time.time() + 15
    while len(box) and time.time() < deadline:
        box.flush(post)
        time.sleep(0.5)
    return 0


if __name__ == '__main__':
    sys.exit(main())
