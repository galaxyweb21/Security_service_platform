"""
A tiny video server so the dashboard can show a camera that is connected to this computer. Standard library plus
OpenCV (to compress frames). It listens on 127.0.0.1 only by default.

    hub = FrameHub()
    start_server(hub, 8081)        # in the background
    hub.update(frame)              # call for every frame you read (a numpy BGR image)

    http://127.0.0.1:8081/stream        live MJPEG (use view mode "mjpeg")
    http://127.0.0.1:8081/snapshot.jpg  latest still image (use view mode "snapshot")

Register the camera with:  --view-url http://127.0.0.1:8081/stream
"""

import os
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

BOUNDARY = 'gspframe'
# Pages allowed to read the pictures (needed for snapshot and recording). Only the dashboard, never any website.
# Add more with the environment variable GSP_ALLOW_ORIGIN="https://platform.example.gov.gh,http://127.0.0.1:9000"
DEFAULT_ORIGINS = ('http://127.0.0.1:8000', 'http://localhost:8000')


def allowed_origins():
    extra = [o.strip() for o in os.environ.get('GSP_ALLOW_ORIGIN', '').split(',') if o.strip()]
    return tuple(DEFAULT_ORIGINS) + tuple(extra)


class FrameHub:
    def __init__(self, max_width=640, quality=70, max_fps=10):
        self.max_width, self.quality, self.min_gap = max_width, quality, 1.0 / max_fps
        self._jpeg = None
        self._seq = 0
        self._last = 0.0
        self._cond = threading.Condition()

    def update(self, frame):
        now = time.time()
        if now - self._last < self.min_gap:
            return
        self._last = now
        import cv2
        h, w = frame.shape[:2]
        if w > self.max_width:
            frame = cv2.resize(frame, (self.max_width, int(h * self.max_width / w)))
        ok, buf = cv2.imencode('.jpg', frame, [cv2.IMWRITE_JPEG_QUALITY, self.quality])
        if ok:
            with self._cond:
                self._jpeg = buf.tobytes()
                self._seq += 1
                self._cond.notify_all()

    def latest(self):
        with self._cond:
            return self._jpeg

    def wait_next(self, seq, timeout=5.0):
        with self._cond:
            self._cond.wait_for(lambda: self._seq != seq, timeout)
            return self._seq, self._jpeg


def make_handler(hub, quiet=False):
    seen = {'snapshot': 0.0}

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def cors(self):
            origin = self.headers.get('Origin')
            if origin and origin in allowed_origins():
                self.send_header('Access-Control-Allow-Origin', origin)
                self.send_header('Vary', 'Origin')

        def do_GET(self):
            path = self.path.split('?')[0]
            if not quiet and path == '/stream':
                print('[video] stream opened by %s' % self.client_address[0], flush=True)
            elif not quiet and path == '/snapshot.jpg' and time.time() - seen['snapshot'] > 30:
                seen['snapshot'] = time.time()
                print('[video] snapshots requested by %s' % self.client_address[0], flush=True)
            if path == '/snapshot.jpg':
                jpg = hub.latest()
                if jpg is None:
                    self.send_error(503, 'no frame yet')
                    return
                self.send_response(200)
                self.send_header('Content-Type', 'image/jpeg')
                self.cors()
                self.send_header('Cache-Control', 'no-store')
                self.send_header('Content-Length', str(len(jpg)))
                self.end_headers()
                self.wfile.write(jpg)
            elif path == '/stream':
                self.send_response(200)
                self.send_header('Content-Type', 'multipart/x-mixed-replace; boundary=' + BOUNDARY)
                self.send_header('Cache-Control', 'no-store')
                self.cors()
                self.end_headers()
                seq = -1
                try:
                    while True:
                        seq, jpg = hub.wait_next(seq)
                        if jpg is None:
                            continue
                        self.wfile.write(('--%s\r\nContent-Type: image/jpeg\r\nContent-Length: %d\r\n\r\n'
                                          % (BOUNDARY, len(jpg))).encode() + jpg + b'\r\n')
                except (BrokenPipeError, ConnectionResetError, OSError):
                    return
            else:
                self.send_error(404)
    return Handler


def start_server(hub, port, host='127.0.0.1', quiet=False):
    srv = ThreadingHTTPServer((host, port), make_handler(hub, quiet))
    srv.daemon_threads = True
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv
