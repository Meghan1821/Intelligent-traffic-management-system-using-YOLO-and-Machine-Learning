"""Video input: webcam, phone camera URL or recorded video file."""
import os
import sys
import threading
import time
from typing import Optional, Union

import cv2
import numpy as np


class VideoSource:
    """Reads one camera or file on its own thread and keeps the newest frame.

    Video files play at normal speed and start again at the end. A source that
    fails is reopened every few seconds.
    """

    RETRY_SECONDS = 2.0

    def __init__(self, source: Union[int, str]):
        if isinstance(source, str) and source.isdigit():
            source = int(source)
        self.source = source
        self.is_file = isinstance(source, str) and "://" not in source
        if self.is_file and not os.path.isfile(source):
            raise FileNotFoundError(f"Video file not found: {source}")
        self.label = "Recorded video" if self.is_file else "Live camera"
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._frame: Optional[np.ndarray] = None
        self._frame_time = float("-inf")
        self._thread = threading.Thread(target=self._run, daemon=True)

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        """Ask the thread to end. It closes the camera itself, without delaying the window."""
        self._stop.set()

    def latest(self, max_age: float = 3.0) -> Optional[np.ndarray]:
        """Newest frame, or None when nothing new has arrived for max_age seconds."""
        with self._lock:
            if time.monotonic() - self._frame_time > max_age:
                return None
            return self._frame

    def _run(self) -> None:
        while not self._stop.is_set():
            capture = self._open()
            got_frames = self._read_until_failure(capture)
            capture.release()
            if not (self.is_file and got_frames):
                self._stop.wait(self.RETRY_SECONDS)

    def _open(self) -> cv2.VideoCapture:
        if sys.platform == "win32" and isinstance(self.source, int):
            # DirectShow opens webcams faster and also finds virtual ones such as DroidCam.
            capture = cv2.VideoCapture(self.source, cv2.CAP_DSHOW)
            if capture.isOpened():
                return capture
            capture.release()
        return cv2.VideoCapture(self.source)

    def _read_until_failure(self, capture: cv2.VideoCapture) -> bool:
        fps = capture.get(cv2.CAP_PROP_FPS) if self.is_file else 0
        delay = 1 / fps if 1 <= fps <= 120 else 1 / 30
        got_frames = False
        next_time = time.monotonic()
        while not self._stop.is_set():
            ok, frame = capture.read()
            if not ok:
                break
            got_frames = True
            with self._lock:
                self._frame = frame
                self._frame_time = time.monotonic()
            if self.is_file:
                next_time = max(next_time + delay, time.monotonic() - delay)
                self._stop.wait(max(0.0, next_time - time.monotonic()))
        return got_frames
