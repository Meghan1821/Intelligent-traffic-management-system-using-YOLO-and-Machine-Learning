"""Small live charts drawn on a Tkinter canvas."""
import tkinter as tk
from typing import Dict, List

SURFACE, INK, MUTED, GRID = "#161C2E", "#F2F5FF", "#9AA3C0", "#2A3350"
# One fixed colour per road. Checked for colour-blind separation on this background.
BAR = "#7383B5"
ROAD_COLOURS = ["#338ced", "#e76624", "#00a888", "#d28e05"]


class Chart(tk.Canvas):
    def __init__(self, parent, height: int, scale: float = 1.0):
        super().__init__(parent, height=int(height * scale), bg=SURFACE, highlightthickness=0)
        self.scale_factor = scale
        self.mouse_x = None
        self.bind("<Motion>", self._move)
        self.bind("<Leave>", self._leave)

    def px(self, value: float) -> int:
        return int(value * self.scale_factor)

    def text(self, x, y, text, colour=MUTED, anchor="w", bold=False):
        # A negative size is in pixels, so it follows the scale of the chart.
        font = ("Segoe UI", -self.px(12), "bold" if bold else "normal")
        return self.create_text(x, y, text=text, fill=colour, anchor=anchor, font=font)

    def _move(self, event):
        self.mouse_x = event.x
        self.draw()

    def _leave(self, _event):
        self.mouse_x = None
        self.draw()

    def draw(self):
        raise NotImplementedError


class LineChart(Chart):
    """Vehicles per road over the last few minutes."""

    def __init__(self, parent, roads: List[str], window: float, height=190, scale=1.0):
        super().__init__(parent, height, scale)
        self.roads, self.window = roads, window
        self.history, self.now = [], 0.0

    def show(self, history, now):
        self.history, self.now = list(history), now
        self.draw()

    def draw(self):
        self.delete("all")
        px = self.px
        left, right = px(28), self.winfo_width() - px(58)
        top, bottom = px(10), self.winfo_height() - px(22)
        if right <= left:
            return
        values = [c for _, counts in self.history for c in counts.values() if c is not None]
        highest = max(values + [4])
        step = next(s for s in (1, 2, 5, 10, 20, 50, 100, 1000) if highest / s <= 4)
        limit = step * -(-highest // step)

        def x_at(time):
            return right - (self.now - time) / self.window * (right - left)

        def y_at(count):
            return bottom - count / limit * (bottom - top)

        for value in range(0, limit + 1, step):
            self.create_line(left, y_at(value), right, y_at(value), fill=GRID)
            self.text(left - px(6), y_at(value), str(value), anchor="e")
        self.text(left, bottom + px(12), f"{self.window / 60:.0f} min ago")
        self.text(right, bottom + px(12), "now", anchor="e")
        if not self.history:
            return

        for road, colour in zip(self.roads, ROAD_COLOURS):
            part = []
            for time, counts in self.history + [(self.now, {road: None})]:
                if counts[road] is not None:
                    part += [x_at(time), y_at(counts[road])]
                    continue
                if len(part) >= 4:  # a failed camera leaves a gap in the line
                    self.create_line(*part, fill=colour, width=px(2), joinstyle=tk.ROUND)
                part = []
        self._label_ends(right, y_at, top, bottom)
        if self.mouse_x is not None and left <= self.mouse_x <= right:
            self._show_values(x_at, top, bottom)

    def _label_ends(self, right, y_at, top, bottom):
        latest = self.history[-1][1]
        rows = sorted((y_at(latest[road]), i) for i, road in enumerate(self.roads)
                      if latest[road] is not None)
        gap, y = self.px(15), top - self.px(15)
        for n, (wanted, i) in enumerate(rows):
            room_below = bottom - gap * (len(rows) - 1 - n)
            y = min(max(wanted, y + gap), room_below)
            r = self.px(4)
            x = right + self.px(8)
            self.create_oval(x - r, y - r, x + r, y + r, fill=ROAD_COLOURS[i], outline="")
            self.text(x + self.px(7), y, self.roads[i].replace("Road ", "R"), INK)

    def _show_values(self, x_at, top, bottom):
        time, counts = min(self.history, key=lambda item: abs(x_at(item[0]) - self.mouse_x))
        x, px = x_at(time), self.px
        self.create_line(x, top, x, bottom, fill=MUTED)
        width, height = px(112), px(18 * (len(self.roads) + 1) + 6)
        box = x + px(8) if x + px(8) + width < self.winfo_width() else x - px(8) - width
        self.create_rectangle(box, top, box + width, top + height, fill="#0B0F1F", outline=GRID)
        self.text(box + px(8), top + px(12), f"{self.now - time:.0f} s ago")
        for i, road in enumerate(self.roads):
            y, r = top + px(30 + 18 * i), px(4)
            self.create_oval(box + px(8), y - r, box + px(8) + 2 * r, y + r,
                             fill=ROAD_COLOURS[i], outline="")
            value = "no data" if counts[road] is None else counts[road]
            self.text(box + px(22), y, f"{road}: {value}", INK)


class WaitChart(Chart):
    """Average red per road as a bar, with a line at the longest red."""

    def __init__(self, parent, roads: List[str], scale=1.0):
        super().__init__(parent, 28 * len(roads) + 24, scale)
        self.roads = roads
        self.average: Dict[str, float] = dict.fromkeys(roads, 0.0)
        self.longest: Dict[str, float] = dict.fromkeys(roads, 0.0)

    def show(self, average, longest):
        self.average, self.longest = average, longest
        self.draw()

    def draw(self):
        self.delete("all")
        px = self.px
        left, right = px(56), self.winfo_width() - px(92)
        if right <= left:
            return
        limit = max(list(self.longest.values()) + [30])
        for i, road in enumerate(self.roads):
            y = px(14 + 28 * i)
            self.text(px(2), y, road, INK)
            end = left + self.average[road] / limit * (right - left)
            mark = left + self.longest[road] / limit * (right - left)
            self.create_line(left, y, right, y, fill=GRID)
            self.create_rectangle(left, y - px(6), end, y + px(6), fill=BAR, width=0)
            self.create_line(mark, y - px(9), mark, y + px(9), fill=INK, width=px(2))
            self.text(right + px(8), y, f"{self.average[road]:.0f} / {self.longest[road]:.0f} s",
                      INK)
        self.text(left, px(14 + 28 * len(self.roads)), "bar: average     line: longest")
