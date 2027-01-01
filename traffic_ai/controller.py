"""Signal timing logic.

This module knows nothing about cameras, AI models or windows. It is given a
vehicle count per road and the time that has passed, and it decides which road
is green. That keeps it deterministic, so it can be tested and simulated.
"""
from dataclasses import dataclass
from enum import Enum
from typing import Dict, List, Optional

# A count is None when the camera or the detector has stopped working.
Counts = Dict[str, Optional[int]]


class Phase(Enum):
    GREEN = "green"
    YELLOW = "yellow"
    ALL_RED = "all_red"


@dataclass(frozen=True)
class SignalConfig:
    base_green: float = 4.0  # time for the queue to start moving
    seconds_per_vehicle: float = 2.0
    min_green: float = 10.0
    max_green: float = 60.0
    yellow: float = 3.0
    all_red: float = 1.0
    max_wait: float = 120.0  # after this, a road goes to the front of the line
    wait_weight: float = 0.1  # 10 s of waiting counts as much as 1 vehicle
    fallback_count: int = 5  # assumed demand when a camera is not working
    emergency_min_green: float = 5.0  # shortest green that an emergency may cut to
    emergency_max: float = 60.0  # priority ends after this much green


class SignalController:
    """Runs green -> yellow -> all red -> next road."""

    def __init__(self, roads: List[str], config: SignalConfig = SignalConfig()):
        if len(roads) < 2:
            raise ValueError("At least two roads are needed")
        self.roads = list(roads)
        self.config = config
        self.phase = Phase.ALL_RED
        self.active = self.roads[0]
        self.elapsed = 0.0
        self.green_time = 0.0
        self.waiting = {road: 0.0 for road in self.roads}
        self.manual_road: Optional[str] = None
        self.emergencies: List[str] = []  # roads with priority, first come first served
        self._emergency_green = 0.0

    @property
    def worst_case_wait(self) -> float:
        """Longest possible red in automatic mode without emergencies.

        When a road becomes overdue, at most one green is still running and at
        most n - 2 other roads are ahead of it in the overdue line.
        """
        c = self.config
        return c.max_wait + (len(self.roads) - 1) * (c.max_green + c.yellow + c.all_red)

    @property
    def remaining(self) -> float:
        """Seconds left in the current phase, as planned now."""
        return max(0.0, self._phase_length() - self.elapsed)

    def light(self, road: str) -> str:
        """Colour shown to one road: 'green', 'yellow' or 'red'."""
        if road != self.active or self.phase is Phase.ALL_RED:
            return "red"
        return self.phase.value

    def set_manual(self, road: Optional[str]) -> None:
        """Hold one road on green, or pass None to return to automatic mode."""
        if road is not None and road not in self.roads:
            raise ValueError(f"Unknown road: {road}")
        self.manual_road = road

    def request_emergency(self, road: str) -> None:
        """Give a road priority over everything else until it is cleared."""
        if road not in self.roads:
            raise ValueError(f"Unknown road: {road}")
        if road not in self.emergencies:
            self.emergencies.append(road)

    def clear_emergency(self, road: str) -> None:
        if road in self.emergencies:
            if road == self.emergencies[0]:
                self._emergency_green = 0.0
            self.emergencies.remove(road)

    def tick(self, dt: float, counts: Counts) -> bool:
        """Advance by dt seconds. Returns True when a new green has started."""
        self.elapsed += dt
        for road in self.roads:
            if self.light(road) == "red":
                self.waiting[road] += dt

        if self.phase is Phase.GREEN:
            if self.emergencies and self.emergencies[0] == self.active:
                self._emergency_green += dt
                if self._emergency_green >= self.config.emergency_max:
                    self.clear_emergency(self.active)
            if self._green_is_over(counts):
                self._enter(Phase.YELLOW)
        elif self.phase is Phase.YELLOW:
            if self.elapsed >= self.config.yellow:
                self._enter(Phase.ALL_RED)
        elif self.elapsed >= self.config.all_red:
            self._start_green(self._ordered_road() or self._choose(counts), counts)
            return True
        return False

    def _ordered_road(self) -> Optional[str]:
        """The road that an emergency or the operator asks for."""
        return self.emergencies[0] if self.emergencies else self.manual_road

    def _demand(self, road: str, counts: Counts) -> int:
        count = counts.get(road)
        return self.config.fallback_count if count is None else count

    def _overdue(self, road: str) -> bool:
        return self.waiting[road] >= self.config.max_wait

    def _choose(self, counts: Counts) -> str:
        overdue = [road for road in self.roads if self._overdue(road)]
        if overdue:
            return max(overdue, key=lambda road: self.waiting[road])

        def score(road: str) -> float:
            demand = self._demand(road, counts)
            if demand == 0:
                return 0.0
            return demand + self.config.wait_weight * self.waiting[road]

        return max(self.roads, key=score)

    def _start_green(self, road: str, counts: Counts) -> None:
        c = self.config
        wanted = c.base_green + c.seconds_per_vehicle * self._demand(road, counts)
        self.green_time = min(c.max_green, max(c.min_green, wanted))
        self.active = road
        self.waiting[road] = 0.0
        self._enter(Phase.GREEN)

    def _green_is_over(self, counts: Counts) -> bool:
        if self.emergencies:
            return (
                self.emergencies[0] != self.active
                and self.elapsed >= self.config.emergency_min_green
            )
        if self.manual_road is not None:
            # Even a manual change respects the minimum green and the yellow.
            return self.manual_road != self.active and self.elapsed >= self.config.min_green
        if self.elapsed < self.config.min_green:
            return False
        others = [road for road in self.roads if road != self.active]
        needed_elsewhere = any(
            self._demand(road, counts) > 0 or self._overdue(road) for road in others
        )
        if not needed_elsewhere:
            return False
        in_line = counts.get(self.active)
        if in_line == 0:
            return True
        if self.elapsed >= self.green_time and in_line is not None:
            # Vehicles that arrived during the green are still in line. Letting them
            # through costs less than another yellow and another start later on.
            longer = self.elapsed + self.config.seconds_per_vehicle * in_line
            self.green_time = min(self.config.max_green, longer)
        return self.elapsed >= self.green_time

    def _enter(self, phase: Phase) -> None:
        self.phase = phase
        self.elapsed = 0.0

    def _phase_length(self) -> float:
        if self.phase is Phase.GREEN:
            return self.green_time
        if self.phase is Phase.YELLOW:
            return self.config.yellow
        return self.config.all_red
