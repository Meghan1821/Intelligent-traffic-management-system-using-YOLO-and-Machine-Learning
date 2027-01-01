"""Where the counts and pictures come from: real video or a simulated junction.

Both feeds offer the same four methods (start, stop, counts, picture), so the
window does not need to know which one it is showing.
"""
import threading
import time
from collections import deque
from statistics import median_low
from typing import Dict, List, Optional

import cv2
import numpy as np

from .controller import Counts
from .simulation import Junction, LightFn

WIDTH, HEIGHT = 352, 198


class VideoFeed:
    """Counts vehicles in live or recorded video."""

    STALE_AFTER = 5.0  # seconds without a detection before a road counts as failed

    def __init__(self, sources: Dict[str, object], detector_factory):
        self.sources = sources  # road -> VideoSource
        self._detector_factory = detector_factory
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._recent = {road: deque(maxlen=5) for road in sources}
        self._boxes: Dict[str, List] = {road: [] for road in sources}
        self._updated = {road: float("-inf") for road in sources}
        self.status = "Loading the AI model..."
        self._thread = threading.Thread(target=self._run, daemon=True)

    def start(self) -> None:
        for source in self.sources.values():
            source.start()
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._thread.join(timeout=5)
        for source in self.sources.values():
            source.stop()

    def _run(self) -> None:
        try:
            detector = self._detector_factory()
        except Exception as error:
            self.status = f"Could not load the AI model: {error}"
            return
        self.status = "Counting vehicles"
        while not self._stop.is_set():
            live = {road: source.latest() for road, source in self.sources.items()}
            live = {road: frame for road, frame in live.items() if frame is not None}
            if not live:
                self._stop.wait(0.1)
                continue
            try:
                found = detector.detect(list(live.values()))
                self.status = "Counting vehicles"
            except Exception as error:
                self.status = f"Detection failed: {error}"
                self._stop.wait(1.0)
                continue
            now = time.monotonic()
            with self._lock:
                for road, boxes in zip(live, found):
                    if now - self._updated[road] > self.STALE_AFTER:
                        self._recent[road].clear()
                    self._recent[road].append(len(boxes))
                    self._boxes[road] = boxes
                    self._updated[road] = now
            self._stop.wait(0.05)

    def _working(self, road: str) -> bool:
        return time.monotonic() - self._updated[road] <= self.STALE_AFTER

    def step(self, dt: float, light: LightFn) -> None:
        """Real traffic moves by itself."""

    def counts(self) -> Counts:
        """Median of the last five counts, which hides one-frame mistakes."""
        with self._lock:
            return {
                road: median_low(recent) if recent and self._working(road) else None
                for road, recent in self._recent.items()
            }

    def picture(self, road: str) -> Optional[np.ndarray]:
        frame = self.sources[road].latest()
        if frame is None:
            return None
        height, width = frame.shape[:2]
        scale = min(WIDTH / width, HEIGHT / height)
        small = cv2.resize(frame, (int(width * scale), int(height * scale)))
        with self._lock:
            boxes = list(self._boxes[road]) if self._working(road) else []
        for x1, y1, x2, y2, _, _ in boxes:
            a = (int(x1 * scale), int(y1 * scale))
            b = (int(x2 * scale), int(y2 * scale))
            cv2.rectangle(small, a, b, (0, 255, 0), 1)
        canvas = np.zeros((HEIGHT, WIDTH, 3), np.uint8)
        top, left = (HEIGHT - small.shape[0]) // 2, (WIDTH - small.shape[1]) // 2
        canvas[top : top + small.shape[0], left : left + small.shape[1]] = small
        return canvas


class SimulatedFeed:
    """Random traffic for a demo without cameras or an AI model."""

    status = "Simulated traffic (no camera or AI model in use)"
    COLOURS = [(80, 160, 240), (200, 120, 60), (90, 200, 120), (200, 200, 200)]

    def __init__(self, arrivals_per_minute: Dict[str, float], seed: int = 0):
        self.junction = Junction(arrivals_per_minute, seed)

    def start(self) -> None:
        pass

    def stop(self) -> None:
        pass

    def step(self, dt: float, light: LightFn) -> None:
        self.junction.step(dt, light)

    def counts(self) -> Counts:
        return dict(self.junction.counts())

    def picture(self, road: str) -> np.ndarray:
        """Draw the queue, two lanes wide, with the stop line on the right."""
        image = np.full((HEIGHT, WIDTH, 3), 60, np.uint8)
        cv2.line(image, (0, HEIGHT // 2), (WIDTH, HEIGHT // 2), (200, 200, 200), 1)
        cv2.line(image, (WIDTH - 20, 20), (WIDTH - 20, HEIGHT - 20), (255, 255, 255), 3)
        for i, arrived in enumerate(self.junction.queues[road]):
            x = WIDTH - 60 - (i // 2) * 38
            if x < 0:
                break
            y = 35 if i % 2 == 0 else 134
            colour = self.COLOURS[int(arrived * 10) % len(self.COLOURS)]
            cv2.rectangle(image, (x, y), (x + 30, y + 30), colour, -1)
        return image
