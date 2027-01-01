from traffic_ai.controller import SignalController
from traffic_ai.detector import GENERAL_VEHICLES, INDIAN_VEHICLES
from traffic_ai.simulation import Junction
from traffic_ai.stats import SessionStats

ROADS = ["A", "B"]


def test_red_times_and_history():
    controller, stats = SignalController(ROADS), SessionStats(ROADS)
    counts = {"A": 10, "B": 10}
    for _ in range(1200):
        new_green = controller.tick(0.5, counts)
        stats.update(0.5, counts, controller, new_green)
    assert stats.greens > 5
    for road in ROADS:
        assert 0 < stats.average_red(road) <= stats.longest_red[road]
    assert stats.history[-1][0] - stats.history[0][0] <= stats.WINDOW


def test_no_average_before_the_first_red_has_ended():
    assert SessionStats(ROADS).overall_average_red() is None


def test_ambulance_leaves_after_the_vehicles_ahead_of_it():
    junction = Junction({"A": 0, "B": 0})
    for _ in range(3):
        junction.add_ambulance("A")
    assert junction.ambulance_waiting("A") and not junction.ambulance_waiting("B")
    for _ in range(40):
        junction.step(0.5, lambda road: "green")
    assert not junction.ambulance_waiting("A")
    assert junction.arrived == len(junction.waits) == 3


def test_bicycles_are_not_counted():
    assert "bicycle" not in GENERAL_VEHICLES | INDIAN_VEHICLES
