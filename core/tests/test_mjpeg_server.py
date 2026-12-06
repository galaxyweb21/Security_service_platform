import os
import sys
import urllib.request

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', '..', 'tools'))
np = pytest.importorskip('numpy')
pytest.importorskip('cv2')
import mjpeg_server as ms  # noqa: E402


def test_snapshot_and_stream_serve_real_jpegs():
    hub = ms.FrameHub(max_fps=1000)
    srv = ms.start_server(hub, 0, quiet=True)
    port = srv.server_address[1]
    try:
        with pytest.raises(Exception):                                   # no frame yet: 503
            urllib.request.urlopen('http://127.0.0.1:%d/snapshot.jpg' % port, timeout=3)
        hub.update(np.full((120, 160, 3), 200, np.uint8))
        r = urllib.request.urlopen('http://127.0.0.1:%d/snapshot.jpg' % port, timeout=3)
        data = r.read()
        assert r.headers['Content-Type'] == 'image/jpeg' and data[:2] == b'\xff\xd8'

        s = urllib.request.urlopen('http://127.0.0.1:%d/stream' % port, timeout=5)
        assert 'multipart/x-mixed-replace' in s.headers['Content-Type']
        hub.update(np.zeros((120, 160, 3), np.uint8))
        chunk = s.read(400)
        assert b'--' + ms.BOUNDARY.encode() in chunk and b'image/jpeg' in chunk
        s.close()
        with pytest.raises(Exception):
            urllib.request.urlopen('http://127.0.0.1:%d/other' % port, timeout=3)
    finally:
        srv.shutdown()


def test_wide_frames_are_shrunk():
    hub = ms.FrameHub(max_width=100, max_fps=1000)
    hub.update(np.zeros((400, 800, 3), np.uint8))
    import cv2
    img = cv2.imdecode(np.frombuffer(hub.latest(), np.uint8), cv2.IMREAD_COLOR)
    assert img.shape[1] == 100
