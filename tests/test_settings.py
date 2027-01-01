import pytest

from traffic_ai import settings
from traffic_ai.feeds import MixedFeed, SimulatedFeed, VideoFeed

ROADS = ["Road 1", "Road 2"]


def choice(kind, value=""):
    return {"kind": kind, "value": value}


@pytest.mark.parametrize("typed, address", [
    ("192.168.1.3", "http://192.168.1.3:4747/video"),
    (" 192.168.1.3:5000 ", "http://192.168.1.3:5000/video"),
    ("192.168.1.3:4747/video", "http://192.168.1.3:4747/video"),
    ("http://192.168.1.3:4747", "http://192.168.1.3:4747/video"),
    ("http://192.168.1.3:4747/", "http://192.168.1.3:4747/video"),
    ("192.168.1.3 : 4747", "http://192.168.1.3:4747/video"),
    ("http://192.168.1.3:8080/other", "http://192.168.1.3:8080/other"),
])
def test_phone_address(typed, address):
    assert settings.phone_address(typed) == address


def test_sources_for_each_kind(tmp_path):
    video = tmp_path / "a.mp4"
    video.write_bytes(b"")
    sources = settings.to_sources({
        "1": choice(settings.SIMULATED), "2": choice(settings.CAMERA, "0"),
        "3": choice(settings.PHONE, "10.0.0.2"), "4": choice(settings.VIDEO, str(video)),
    })
    assert sources == {"1": None, "2": 0, "3": "http://10.0.0.2:4747/video", "4": str(video)}


@pytest.mark.parametrize("bad", [
    choice(settings.CAMERA, "front"), choice(settings.PHONE), choice(settings.PHONE, "my phone"),
    choice(settings.VIDEO), choice(settings.VIDEO, "missing.mp4"),
])
def test_mistakes_name_the_road(bad):
    with pytest.raises(ValueError, match="Road 2"):
        settings.to_sources({"Road 1": choice(settings.SIMULATED), "Road 2": bad})


def test_one_camera_cannot_serve_two_roads():
    with pytest.raises(ValueError, match="already used"):
        settings.to_sources(dict.fromkeys(ROADS, choice(settings.CAMERA, "0")))


def test_save_and_load(tmp_path):
    path = str(tmp_path / "cameras.json")
    choices = {"Road 1": choice(settings.CAMERA, "1"), "Road 2": choice(settings.SIMULATED)}
    settings.save(path, choices)
    assert settings.load(path, ROADS) == choices


@pytest.mark.parametrize("content", ["", "[1]", '{"Road 1": {"kind": "other"}}', '{"Road 1": 3}'])
def test_damaged_settings_become_simulated(tmp_path, content):
    path = tmp_path / "cameras.json"
    path.write_text(content)
    assert settings.load(str(path), ROADS) == dict.fromkeys(ROADS, choice(settings.SIMULATED))


def test_mixed_feed_keeps_roads_apart():
    class Source:
        label = "Live camera"

        def latest(self):
            return None

    feed = MixedFeed(VideoFeed({"Road 2": Source()}, None), SimulatedFeed({"Road 1": 60}))
    feed.step(10, lambda road: "red")
    assert list(feed.counts()) == ROADS
    assert feed.counts()["Road 1"] > 0 and feed.counts()["Road 2"] is None
    assert feed.picture("Road 1") is not None and feed.picture("Road 2") is None
    feed.add_ambulance("Road 1")
    assert not feed.ambulance_has_left("Road 1")
    assert "Simulated: Road 1" in feed.status
