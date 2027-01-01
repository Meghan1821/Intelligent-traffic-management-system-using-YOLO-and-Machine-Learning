import random

import pytest

from traffic_ai.controller import Phase, SignalConfig, SignalController

ROADS = ["A", "B", "C", "D"]
CONFIG = SignalConfig()


def counts(a=0, b=0, c=0, d=0):
    return dict(zip(ROADS, (a, b, c, d)))


def run_until_green(controller, seen, dt=0.5):
    for _ in range(2000):
        if controller.tick(dt, seen):
            return controller.active
    raise AssertionError("No new green")


def test_first_green_goes_to_the_busiest_road():
    controller = SignalController(ROADS)
    assert run_until_green(controller, counts(2, 9, 4, 1)) == "B"
    assert controller.green_time == CONFIG.base_green + 9 * CONFIG.seconds_per_vehicle


def test_every_change_goes_through_yellow_and_all_red():
    controller = SignalController(ROADS)
    seen = counts(8, 6, 4, 2)
    phases = []
    for _ in range(4000):
        controller.tick(0.5, seen)
        if not phases or phases[-1] != controller.phase:
            phases.append(controller.phase)
    order = [Phase.GREEN, Phase.YELLOW, Phase.ALL_RED]
    start = phases.index(Phase.GREEN)
    assert len(phases) > 10
    assert all(p == order[i % 3] for i, p in enumerate(phases[start:]))


def test_at_most_one_road_is_not_red():
    controller = SignalController(ROADS)
    rng = random.Random(1)
    for _ in range(5000):
        controller.tick(0.5, {road: rng.randint(0, 15) for road in ROADS})
        assert sum(controller.light(road) != "red" for road in ROADS) <= 1


@pytest.mark.parametrize("seed", range(5))
def test_no_road_waits_longer_than_the_worst_case(seed):
    controller = SignalController(ROADS)
    rng = random.Random(seed)
    longest = 0.0
    for _ in range(20000):
        # A is always very busy. The others change all the time.
        seen = counts(50, rng.randint(0, 30), rng.randint(0, 30), rng.randint(0, 1))
        controller.tick(0.5, seen)
        longest = max(longest, *controller.waiting.values())
    assert longest <= controller.worst_case_wait + 1


def test_a_single_waiting_vehicle_is_served():
    controller = SignalController(ROADS)
    seen = counts(50, 50, 50, 1)
    greens = [run_until_green(controller, seen) for _ in range(12)]
    assert "D" in greens


def test_green_ends_early_when_the_road_is_empty():
    controller = SignalController(ROADS)
    run_until_green(controller, counts(20, 3))
    time = 0.0
    while controller.phase is Phase.GREEN:
        controller.tick(0.5, counts(0, 3))
        time += 0.5
    assert time == CONFIG.min_green


def test_green_is_never_longer_than_the_maximum_while_others_wait():
    controller = SignalController(ROADS)
    run_until_green(controller, counts(99, 1))
    time = 0.0
    while controller.phase is Phase.GREEN:
        controller.tick(0.5, counts(99, 1))
        time += 0.5
    assert time == CONFIG.max_green


def test_road_with_a_failed_camera_still_gets_green():
    controller = SignalController(ROADS)
    seen = {"A": 12, "B": None, "C": 10, "D": 0}
    greens = [run_until_green(controller, seen) for _ in range(10)]
    assert "B" in greens


def test_runs_on_when_all_cameras_fail():
    controller = SignalController(ROADS)
    seen = dict.fromkeys(ROADS)
    assert {run_until_green(controller, seen) for _ in range(8)} == set(ROADS)


def test_manual_hold_and_return_to_automatic():
    controller = SignalController(ROADS)
    seen = counts(9, 5, 1, 1)
    run_until_green(controller, seen)
    controller.set_manual("D")
    assert run_until_green(controller, seen) == "D"
    for _ in range(1000):
        controller.tick(0.5, seen)
    assert controller.light("D") == "green"
    controller.set_manual(None)
    assert run_until_green(controller, seen) != "D"


def test_manual_rejects_an_unknown_road():
    with pytest.raises(ValueError):
        SignalController(ROADS).set_manual("E")


def test_emergency_interrupts_a_green_through_yellow():
    controller = SignalController(ROADS)
    seen = counts(20, 5, 5, 0)
    run_until_green(controller, seen)
    controller.request_emergency("D")
    time, phases = 0.0, []
    while controller.light("D") != "green":
        controller.tick(0.5, seen)
        phases.append(controller.phase)
        time += 0.5
    assert Phase.YELLOW in phases and Phase.ALL_RED in phases
    assert time <= CONFIG.emergency_min_green + CONFIG.yellow + CONFIG.all_red + 0.5


def test_emergency_keeps_its_green_until_cleared():
    controller = SignalController(ROADS)
    seen = counts(20, 5, 5, 0)
    controller.request_emergency("D")
    run_until_green(controller, seen)
    for _ in range(60):
        controller.tick(0.5, seen)
    assert controller.light("D") == "green"
    controller.clear_emergency("D")
    assert run_until_green(controller, seen) == "A"


def test_forgotten_emergency_ends_by_itself():
    controller = SignalController(ROADS)
    seen = counts(20, 5, 5, 0)
    controller.request_emergency("D")
    run_until_green(controller, seen)
    assert run_until_green(controller, seen) == "A"
    assert controller.emergencies == []


def test_two_emergencies_are_served_in_order_and_before_a_manual_hold():
    controller = SignalController(ROADS)
    seen = counts(20, 5, 5, 5)
    controller.set_manual("A")
    run_until_green(controller, seen)
    controller.request_emergency("C")
    controller.request_emergency("B")
    assert run_until_green(controller, seen) == "C"
    controller.clear_emergency("C")
    assert run_until_green(controller, seen) == "B"
    controller.clear_emergency("B")
    assert run_until_green(controller, seen) == "A"
