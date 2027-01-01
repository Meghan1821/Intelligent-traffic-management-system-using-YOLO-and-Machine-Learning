import csv
import time

import cv2
import numpy as np
import pytest

from traffic_ai.feeds import SimulatedFeed, VideoFeed
from traffic_ai.logs import CsvLog, FirebaseLog
from traffic_ai.simulation import Junction
from traffic_ai.sources import VideoSource


def wait_for(condition, seconds=8):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if condition():
            return True
        time.sleep(0.02)
    return False


@pytest.fixture
def video(tmp_path):
    path = str(tmp_path / "road.avi")
    writer = cv2.VideoWriter(path, cv2.VideoWriter_fourcc(*"MJPG"), 30, (160, 120))
    for i in range(10):
        writer.write(np.full((120, 160, 3), i * 20, np.uint8))
    writer.release()
    return path


class FakeSource:
    label = "Live camera"

    def __init__(self, frame):
        self.frame = frame

    def start(self):
        pass

    def stop(self):
        pass

    def latest(self):
        return self.frame


class FakeDetector:
    """Finds three cars in every picture."""

    def detect(self, frames):
        return [[(0, 0, 5, 5, "car", 0.9)] * 3 for _ in frames]


def test_video_file_repeats(video):
    source = VideoSource(video)
    source.start()
    time.sleep(1.0)  # the file is only a third of a second long
    assert source.latest(max_age=0.3) is not None
    source.stop()


def test_missing_video_file_is_reported():
    with pytest.raises(FileNotFoundError):
        VideoSource("no_such_video.mp4")


def test_working_and_failed_camera_are_told_apart(monkeypatch):
    monkeypatch.setattr(VideoFeed, "STALE_AFTER", 0.3)
    good = FakeSource(np.zeros((90, 160, 3), np.uint8))
    bad = FakeSource(None)
    feed = VideoFeed({"A": good, "B": bad}, FakeDetector)
    feed.start()
    assert wait_for(lambda: feed.counts() == {"A": 3, "B": None})
    assert feed.picture("A") is not None and feed.picture("B") is None
    good.frame = None  # the camera stops: its last count must not live on
    assert wait_for(lambda: feed.counts()["A"] is None)
    feed.stop()


def test_model_that_cannot_load_is_reported():
    def broken():
        raise RuntimeError("no weights")

    feed = VideoFeed({"A": FakeSource(None)}, broken)
    feed.start()
    assert wait_for(lambda: "no weights" in feed.status)
    feed.stop()


def test_simulation_is_repeatable_and_loses_no_vehicle():
    def run():
        junction = Junction({"A": 20, "B": 10}, seed=3)
        for _ in range(2000):
            junction.step(0.5, lambda road: "green" if road == "A" else "red")
        return junction

    first, second = run(), run()
    assert first.waits == second.waits
    assert first.arrived == len(first.waits) + sum(first.counts().values())
    assert len(first.waits) > 0 and first.counts()["B"] > 100


def test_simulated_picture():
    feed = SimulatedFeed({"A": 60})
    feed.step(30, lambda road: "red")
    assert feed.picture("A").ndim == 3


def test_csv_log(tmp_path):
    path = tmp_path / "log.csv"
    log = CsvLog(str(path))
    log.write("A", 20, {"A": 8, "B": None})
    log.write("B", 14, {"A": 1, "B": 5})
    rows = list(csv.reader(path.open()))
    assert rows[0] == ["time", "green_road", "planned_green_s", "A", "B"]
    assert rows[1][1:] == ["A", "20", "8", "camera error"]
    assert len(rows) == 3


def test_firebase_is_off_without_settings(monkeypatch):
    monkeypatch.delenv("FIREBASE_CREDENTIALS", raising=False)
    monkeypatch.delenv("FIREBASE_DATABASE_URL", raising=False)
    assert FirebaseLog.from_environment() is None


def test_firebase_failure_does_not_stop_later_updates():
    received = []

    class Reference:
        def update(self, state):
            received.append(state)
            if len(received) == 1:
                raise ConnectionError("offline")

    log = FirebaseLog(Reference())
    log.send({"n": 1})
    assert wait_for(lambda: len(received) == 1)
    log.send({"n": 2})
    assert wait_for(lambda: received[-1] == {"n": 2})
