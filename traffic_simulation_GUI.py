"""AI traffic control panel.

Demo without cameras:   python traffic_simulation_GUI.py
Recorded videos:        python traffic_simulation_GUI.py --sources a.mp4 b.mp4 c.mp4 d.mp4
Webcams or phones:      python traffic_simulation_GUI.py --sources 0 1 http://192.168.1.3:4747/video
"""
import argparse
import time
import tkinter as tk

import cv2
from PIL import Image, ImageTk

from traffic_ai.controller import Phase, SignalController
from traffic_ai.feeds import SimulatedFeed, VideoFeed
from traffic_ai.logs import CsvLog, FirebaseLog

BACKGROUND, CARD, TEXT, MUTED = "#0b0f1f", "#151A30", "#F2F5FF", "#9AA3C0"
LIGHTS = {"green": "#22C55E", "yellow": "#FACC15", "red": "#EF4444"}
REFRESH_MS = 50
DEMO_ARRIVALS = [14, 7, 4, 2]  # vehicles per minute on each road


class TrafficApp:
    """Everything here runs on the main thread, as Tkinter requires.

    Cameras and the AI model work on their own threads inside the feed, and
    this class only asks the feed for its newest results.
    """

    def __init__(self, root, roads, make_feed, csv_log=None, cloud=None, speed=1.0):
        self.root, self.roads, self.make_feed = root, roads, make_feed
        self.csv_log, self.cloud, self.speed = csv_log, cloud, speed
        self.feed = None
        self.controller = None
        self.last_tick = 0.0
        self.next_cloud_update = 0.0
        self.views = {}

        root.title("AI Traffic Control")
        root.configure(bg=BACKGROUND)
        root.protocol("WM_DELETE_WINDOW", self.close)
        self._build()

    def _label(self, parent, text="", size=11, color=TEXT, weight="normal", **options):
        return tk.Label(parent, text=text, fg=color, bg=parent["bg"],
                        font=("Segoe UI", size, weight), **options)

    def _build(self):
        self._label(self.root, "AI Traffic Control", 20, weight="bold").pack(pady=(10, 0))
        self.status = self._label(self.root, "Press Start", color=MUTED)
        self.status.pack(pady=(0, 6))

        controls = tk.Frame(self.root, bg=BACKGROUND)
        controls.pack(side=tk.BOTTOM, pady=10)
        for text, command in [("Start", self.start), ("Stop", self.stop),
                              ("Automatic", lambda: self.hold(None))]:
            tk.Button(controls, text=text, command=command, width=12).pack(side=tk.LEFT, padx=6)

        grid = tk.Frame(self.root, bg=BACKGROUND)
        grid.pack(padx=10)
        for i, road in enumerate(self.roads):
            card = tk.Frame(grid, bg=CARD, highlightthickness=3, highlightbackground=CARD)
            card.grid(row=i // 2, column=i % 2, padx=8, pady=6)
            top = tk.Frame(card, bg=CARD)
            top.pack(fill=tk.X, padx=8, pady=4)
            self._label(top, road, 13, weight="bold").pack(side=tk.LEFT)
            tk.Button(top, text="Hold green",
                      command=lambda r=road: self.hold(r)).pack(side=tk.RIGHT)
            video = tk.Label(card, bg="black")
            video.pack()
            bottom = tk.Frame(card, bg=CARD)
            bottom.pack(fill=tk.X, padx=8, pady=4)
            light = self._label(bottom, "RED", 13, LIGHTS["red"], "bold", width=8, anchor="w")
            light.pack(side=tk.LEFT)
            count = self._label(bottom, "Vehicles: -", width=18, anchor="w")
            count.pack(side=tk.LEFT)
            timer = self._label(bottom, "", color=MUTED)
            timer.pack(side=tk.RIGHT)
            self.views[road] = dict(card=card, video=video, light=light, count=count, timer=timer)

    def start(self):
        if self.feed is not None:
            return
        self.feed = self.make_feed()
        self.feed.start()
        self.controller = SignalController(self.roads)
        self.last_tick = time.monotonic()
        self._update()

    def stop(self):
        if self.feed is None:
            return
        feed, self.feed = self.feed, None  # ends the update loop
        feed.stop()
        self.status.config(text="Stopped")
        for view in self.views.values():
            view["light"].config(text="RED", fg=LIGHTS["red"])
            view["card"].config(highlightbackground=CARD)
            view["timer"].config(text="")
        if self.cloud:
            self.cloud.send({"status": "stopped"})

    def close(self):
        self.stop()
        self.root.destroy()

    def hold(self, road):
        if self.feed is not None:
            self.controller.set_manual(road)

    def _update(self):
        if self.feed is None:
            return
        now = time.monotonic()
        dt = min(now - self.last_tick, 0.5) * self.speed
        self.last_tick = now

        self.feed.step(dt, self.controller.light)
        counts = self.feed.counts()
        if self.controller.tick(dt, counts) and self.csv_log:
            self.csv_log.write(self.controller.active, self.controller.green_time, counts)
        self._draw(counts)
        if self.cloud and now >= self.next_cloud_update:
            self.next_cloud_update = now + 1.0
            self.cloud.send({
                "status": "manual" if self.controller.manual_road else "automatic",
                "timestamp": time.time(),
                "roads": {road: {"vehicles": counts[road], "signal": self.controller.light(road)}
                          for road in self.roads},
            })
        self.root.after(REFRESH_MS, self._update)

    def _draw(self, counts):
        controller = self.controller
        mode = f"{controller.manual_road} held green" if controller.manual_road else "Automatic"
        self.status.config(text=f"{mode}  |  {self.feed.status}")
        for road, view in self.views.items():
            light = controller.light(road)
            view["light"].config(text=light.upper(), fg=LIGHTS[light])
            view["card"].config(highlightbackground=CARD if light == "red" else LIGHTS[light])
            if counts[road] is None:
                view["count"].config(text="NO CAMERA DATA", fg=LIGHTS["yellow"])
            else:
                view["count"].config(text=f"Vehicles: {counts[road]}", fg=TEXT)
            if light == "red":
                timer = f"Waiting {controller.waiting[road]:.0f}s"
            elif controller.phase is Phase.GREEN and (
                controller.manual_road == road or controller.remaining == 0
            ):
                timer = "Staying green"
            else:
                timer = f"{controller.remaining:.0f}s left"
            view["timer"].config(text=timer)

            picture = self.feed.picture(road)
            if picture is None:
                picture = self._no_signal()
            image = ImageTk.PhotoImage(Image.fromarray(cv2.cvtColor(picture, cv2.COLOR_BGR2RGB)))
            view["video"].config(image=image)
            view["video"].image = image  # keep a reference, or Tk drops the picture

    @staticmethod
    def _no_signal():
        import numpy as np

        from traffic_ai.feeds import HEIGHT, WIDTH

        picture = np.zeros((HEIGHT, WIDTH, 3), np.uint8)
        cv2.putText(picture, "No video", (108, 108), cv2.FONT_HERSHEY_SIMPLEX, 1,
                    (160, 160, 160), 2, cv2.LINE_AA)
        return picture


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description="AI traffic control panel")
    parser.add_argument("--sources", nargs="+", metavar="SOURCE",
                        help="2 to 4 video files, camera numbers or camera URLs, one per road; "
                             "leave out for simulated traffic")
    parser.add_argument("--weights", default="yolov8n.pt", help="YOLO weights file")
    parser.add_argument("--confidence", type=float, default=0.25)
    parser.add_argument("--speed", type=float, default=1.0,
                        help="run simulated traffic faster, for example 4")
    parser.add_argument("--log", metavar="FILE", help="write signal changes to a CSV file")
    args = parser.parse_args(argv)
    if args.sources and not 2 <= len(args.sources) <= 4:
        parser.error("--sources needs 2 to 4 entries")
    if args.sources and args.speed != 1.0:
        parser.error("--speed only works with simulated traffic")
    return args


def main():
    args = parse_args()
    roads = [f"Road {i + 1}" for i in range(len(args.sources or DEMO_ARRIVALS))]

    def make_feed():
        if not args.sources:
            return SimulatedFeed(dict(zip(roads, DEMO_ARRIVALS)), seed=int(time.time()))
        from traffic_ai.detector import VehicleDetector
        from traffic_ai.sources import VideoSource

        sources = {road: VideoSource(source) for road, source in zip(roads, args.sources)}
        return VideoFeed(sources, lambda: VehicleDetector(args.weights, args.confidence))

    if args.sources:
        try:
            make_feed()  # report a wrong file name before the window opens
        except FileNotFoundError as error:
            raise SystemExit(str(error))

    root = tk.Tk()
    TrafficApp(root, roads, make_feed, CsvLog(args.log) if args.log else None,
               FirebaseLog.from_environment(), args.speed)
    root.mainloop()


if __name__ == "__main__":
    main()
