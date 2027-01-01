import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import cv2
import numpy as np
import pytest

from traffic_ai.settings import phone_address
from traffic_ai.sources import check_connection


class FakePhone(BaseHTTPRequestHandler):
    """Sends a stream of JPEG pictures at /video, as DroidCam does."""

    def do_GET(self):
        self.send_response(200)
        if self.path != "/video":
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            self.wfile.write(b"<html>busy</html>")
            return
        self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=pic")
        self.end_headers()
        picture = cv2.imencode(".jpg", np.full((240, 320, 3), 90, np.uint8))[1].tobytes()
        try:
            for _ in range(200):
                self.wfile.write(b"--pic\r\nContent-Type: image/jpeg\r\nContent-Length: "
                                 + str(len(picture)).encode() + b"\r\n\r\n" + picture + b"\r\n")
        except OSError:
            pass  # the reader has seen enough

    def log_message(self, *args):
        pass


@pytest.fixture
def phone():
    server = ThreadingHTTPServer(("127.0.0.1", 0), FakePhone)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"127.0.0.1:{server.server_port}"
    server.shutdown()
    server.server_close()


def test_phone_that_works(phone):
    assert "Connected" in check_connection(phone_address(phone))


def test_phone_that_sends_no_picture(phone):
    with pytest.raises(ConnectionError, match="no picture"):
        check_connection(phone_address(phone + "/busy"))


def test_phone_that_does_not_answer():
    with pytest.raises(ConnectionError, match="same Wi-Fi"):
        check_connection(phone_address("127.0.0.1:9"))


def test_missing_camera():
    with pytest.raises(ConnectionError, match="not found"):
        check_connection(99)
