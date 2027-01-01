"""Compare signal timing methods on simulated traffic.

python benchmark.py
"""
import argparse
import statistics

from traffic_ai.controller import SignalConfig, SignalController
from traffic_ai.simulation import Junction

ROADS = ["Road 1", "Road 2", "Road 3", "Road 4"]
YELLOW, ALL_RED = SignalConfig.yellow, SignalConfig.all_red

# Vehicles per minute on each road.
SCENARIOS = {
    "Quiet, even": [2, 2, 2, 2],
    "Busy, even": [5, 5, 5, 5],
    "One busy road": [12, 3, 3, 2],
    "Near capacity": [10, 6, 5, 3],
}


class CycleController:
    """Base for the simpler methods: a fixed green, then the same yellow and all red."""

    def __init__(self):
        self.active, self.left, self.clearing = ROADS[0], 0.0, True

    def light(self, road):
        return "green" if road == self.active and not self.clearing else "red"

    def tick(self, dt, counts):
        self.left -= dt
        if self.left > 0:
            return
        if self.clearing:
            self.active, self.left = self.next_green(counts)
        else:
            self.left = YELLOW + ALL_RED
        self.clearing = not self.clearing


class FixedTimer(CycleController):
    def __init__(self, greens):
        super().__init__()
        self.greens, self.turn = greens, -1

    def next_green(self, counts):
        self.turn = (self.turn + 1) % len(ROADS)
        return ROADS[self.turn], self.greens[self.turn]


class BusiestFirst(CycleController):
    """The earlier version of this project: most vehicles always wins."""

    def next_green(self, counts):
        road = max(counts, key=counts.get)
        return road, min(20 + 2 * counts[road], 45)


def tuned_greens(rates, total=100, minimum=10):
    """Fixed greens shared out using the true arrival rates."""
    spare = total - minimum * len(rates)
    return [minimum + spare * rate / sum(rates) for rate in rates]


METHODS = {
    "Fixed 30 s": lambda rates: FixedTimer([30] * 4),
    "Fixed, tuned": lambda rates: FixedTimer(tuned_greens(rates)),
    "Busiest first (old)": lambda rates: BusiestFirst(),
    "Adaptive (new)": lambda rates: SignalController(ROADS),
}


def run(make_controller, rates, seed, seconds=3600, dt=0.5):
    """Return the wait of every vehicle, including those still in a queue."""
    junction = Junction(dict(zip(ROADS, rates)), seed)
    controller = make_controller(rates)
    counts = junction.camera_counts()
    for step in range(int(seconds / dt)):
        junction.step(dt, controller.light)
        if step % 2 == 0:
            counts = junction.camera_counts()
        controller.tick(dt, counts)
    queued = [junction.now - t for queue in junction.queues.values() for t in queue]
    return junction.waits + queued


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seeds", type=int, default=20, help="random hours per result")
    seeds = parser.parse_args().seeds
    print(f"Average / longest wait in seconds, over {seeds} simulated hours each\n")
    print("| Traffic | " + " | ".join(METHODS) + " |")
    print("|---|" + "---|" * len(METHODS))
    for name, rates in SCENARIOS.items():
        cells = []
        for make in METHODS.values():
            waits = [w for seed in range(seeds) for w in run(make, rates, seed)]
            cells.append(f"{statistics.mean(waits):.0f} / {max(waits):.0f}")
        print(f"| {name} {rates} | " + " | ".join(cells) + " |")


if __name__ == "__main__":
    main()
