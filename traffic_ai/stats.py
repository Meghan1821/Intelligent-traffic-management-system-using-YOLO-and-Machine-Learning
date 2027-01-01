"""Numbers for the dashboard, collected while the system runs."""
from collections import deque
from typing import Dict, List, Optional

from .controller import Counts, SignalController


class SessionStats:
    WINDOW = 180.0  # seconds of history on the chart

    def __init__(self, roads: List[str]):
        self.roads = roads
        self.time = 0.0
        self.history = deque()  # (time, counts), one per second
        self.greens = 0
        self.longest_red = {road: 0.0 for road in roads}
        self._finished_reds: Dict[str, List[float]] = {road: [] for road in roads}
        self._last_waiting = {road: 0.0 for road in roads}
        self._next_sample = 0.0

    def update(self, dt: float, counts: Counts, controller: SignalController,
               new_green: bool) -> None:
        """Call once after every controller tick."""
        self.time += dt
        if new_green:
            self.greens += 1
            finished = self._last_waiting[controller.active] + dt
            if self.greens > 1:  # the first green did not follow a real red
                road = controller.active
                self._finished_reds[road].append(finished)
                self.longest_red[road] = max(self.longest_red[road], finished)
        for road in self.roads:
            waiting = controller.waiting[road]
            self.longest_red[road] = max(self.longest_red[road], waiting)
            self._last_waiting[road] = waiting
        if self.time >= self._next_sample:
            self._next_sample = self.time + 1.0
            self.history.append((self.time, dict(counts)))
            while self.history[0][0] < self.time - self.WINDOW:
                self.history.popleft()

    def average_red(self, road: str) -> float:
        """Average of the reds that have ended, or the current one if none has."""
        reds = self._finished_reds[road]
        return sum(reds) / len(reds) if reds else self._last_waiting[road]

    def overall_average_red(self) -> Optional[float]:
        reds = [red for road in self.roads for red in self._finished_reds[road]]
        return sum(reds) / len(reds) if reds else None
