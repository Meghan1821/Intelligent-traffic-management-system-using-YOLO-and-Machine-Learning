import pytest

gui = pytest.importorskip("traffic_simulation_GUI", exc_type=ImportError)


@pytest.mark.parametrize("width, height, dpi, smallest", [
    (1920, 1080, 1.0, 1.0),
    (1920, 1080, 1.25, 1.0),
    (1920, 1080, 1.5, 0.9),
    (1366, 768, 1.0, 0.95),
])
def test_window_fits_common_screens_without_shrinking_too_much(width, height, dpi, smallest):
    scale = gui.scale_to_fit(width, height, dpi)
    assert smallest <= scale <= 1.0
    assert gui.WINDOW_WIDTH * dpi * scale <= width + 1
    assert gui.WINDOW_HEIGHT * dpi * scale <= height
