"""A small queue simulation of one junction.

It is used for the demo mode of the app and for benchmark.py. Vehicles arrive
at random (a Poisson process) and leave one by one while their light is green.
"""
import math
import random
from collections import deque
from typing import Callable, Dict, List

LightFn = Callable[[str], str]


class Junction:
    HEADWAY = 2.0  # seconds between two vehicles leaving on green
    STARTUP_LOST = 2.0  # seconds before the first vehicle moves

    def __init__(self, arrivals_per_minute: Dict[str, float], seed: int = 0):
        self.rates = dict(arrivals_per_minute)
        self.rng = random.Random(seed)
        self.now = 0.0
        self.queues: Dict[str, deque] = {road: deque() for road in self.rates}
        self.waits: List[float] = []  # one entry per vehicle that has left
        self.arrived = 0
        self._next_departure: Dict[str, float] = {}

    def _poisson(self, mean: float) -> int:
        limit, product, n = math.exp(-mean), self.rng.random(), 0
        while product > limit:
            product *= self.rng.random()
            n += 1
        return n

    def step(self, dt: float, light: LightFn) -> None:
        self.now += dt
        for road, queue in self.queues.items():
            for _ in range(self._poisson(self.rates[road] * dt / 60)):
                queue.append(self.now)
                self.arrived += 1

            if light(road) != "green":
                self._next_departure.pop(road, None)
                continue
            due = self._next_departure.setdefault(
                road, self.now + self.STARTUP_LOST + self.HEADWAY
            )
            if self.now >= due and queue:
                self.waits.append(self.now - queue.popleft())
                self._next_departure[road] = self.now + self.HEADWAY

    def counts(self) -> Dict[str, int]:
        return {road: len(queue) for road, queue in self.queues.items()}

    def camera_counts(self, visible: int = 20, miss_rate: float = 0.15) -> Dict[str, int]:
        """Counts as an imperfect camera would report them."""
        return {
            road: sum(self.rng.random() > miss_rate for _ in range(min(len(q), visible)))
            for road, q in self.queues.items()
        }
