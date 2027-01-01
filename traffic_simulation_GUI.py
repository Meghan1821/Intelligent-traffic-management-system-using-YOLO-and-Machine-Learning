"""AI traffic control panel.

Open the panel:         python traffic_simulation_GUI.py
Recorded videos:        python traffic_simulation_GUI.py --sources a.mp4 b.mp4 c.mp4 d.mp4
Webcams or phones:      python traffic_simulation_GUI.py --sources 0 1 http://192.168.1.3:4747/video
"""
import argparse
import ctypes
import sys
import time

import customtkinter as ctk
import cv2
import numpy as np
from PIL import Image

from traffic_ai import settings
from traffic_ai.camera_dialog import CameraDialog
from traffic_ai.charts import INK, MUTED, ROAD_COLOURS, SURFACE, LineChart, WaitChart
from traffic_ai.controller import Phase, SignalController
from traffic_ai.detector import INDIAN_MODEL, VehicleDetector
from traffic_ai.feeds import HEIGHT, WIDTH, MixedFeed, SimulatedFeed, VideoFeed
from traffic_ai.logs import CsvLog, FirebaseLog
from traffic_ai.sources import VideoSource
from traffic_ai.stats import SessionStats

BACKGROUND, BUTTON, BUTTON_HOVER = "#0B0F1F", "#26304D", "#334066"
LIGHTS = {"red": "#EF4444", "yellow": "#FACC15", "green": "#22C55E"}
LIGHT_OFF = "#2A3350"
REFRESH_MS, CHART_SECONDS = 50, 0.5
WINDOW_WIDTH, WINDOW_HEIGHT = 1190, 690
CAMERA_SETTINGS = "cameras.json"
DEMO_ARRIVALS = [10, 6, 4, 2]  # vehicles per minute on each road


def change(widget, **options):
    """Configure a widget only when something differs, because redrawing is slow."""
    if getattr(widget, "last_options", None) != options:
        widget.last_options = options
        widget.configure(**options)


class RoadCard(ctk.CTkFrame):
    """Picture, traffic light and buttons of one road."""

    def __init__(self, parent, road, colour, on_hold, on_ambulance):
        super().__init__(parent, fg_color=SURFACE, corner_radius=12,
                         border_width=3, border_color=SURFACE)
        top = ctk.CTkFrame(self, fg_color="transparent")
        top.pack(fill="x", padx=12, pady=(8, 4))
        ctk.CTkLabel(top, text="\u25CF", text_color=colour, width=16).pack(side="left")
        ctk.CTkLabel(top, text=road, text_color=INK,
                     font=ctk.CTkFont(size=15, weight="bold")).pack(side="left", padx=4)
        self.ambulance = self._button(top, "Ambulance", on_ambulance)
        self.hold = self._button(top, "Hold green", on_hold)

        self.video = ctk.CTkLabel(self, text="", width=WIDTH, height=HEIGHT)
        self.video.pack(padx=12)

        bottom = ctk.CTkFrame(self, fg_color="transparent")
        bottom.pack(fill="x", padx=12, pady=(4, 8))
        self.lamps = {}
        for name in LIGHTS:
            self.lamps[name] = ctk.CTkFrame(bottom, width=14, height=14, corner_radius=7,
                                            fg_color=LIGHT_OFF)
            self.lamps[name].pack(side="left", padx=2)
        self.light = ctk.CTkLabel(bottom, width=64, anchor="w",
                                  font=ctk.CTkFont(size=13, weight="bold"))
        self.light.pack(side="left", padx=(6, 8))
        self.count = ctk.CTkLabel(bottom, text="", text_color=INK)
        self.count.pack(side="left")
        self.timer = ctk.CTkLabel(bottom, text="", text_color=MUTED)
        self.timer.pack(side="right")
        self.clear()

    @staticmethod
    def _button(parent, text, command):
        button = ctk.CTkButton(parent, text=text, command=command, width=84, height=26,
                               fg_color=BUTTON, hover_color=BUTTON_HOVER, state="disabled")
        button.pack(side="right", padx=(6, 0))
        return button

    def clear(self):
        self.show_picture(None)
        self.show_light("red")
        change(self.count, text="Vehicles: -", text_color=INK)
        change(self.timer, text="")
        for button in (self.hold, self.ambulance):
            change(button, state="disabled", fg_color=BUTTON)

    def show_light(self, light):
        for name, lamp in self.lamps.items():
            change(lamp, fg_color=LIGHTS[name] if name == light else LIGHT_OFF)
        change(self.light, text=light.upper(), text_color=LIGHTS[light])
        change(self, border_color=SURFACE if light == "red" else LIGHTS[light])

    def show_picture(self, picture):
        if picture is None:
            picture = np.zeros((HEIGHT, WIDTH, 3), np.uint8)
            cv2.putText(picture, "No video", (118, 106), cv2.FONT_HERSHEY_SIMPLEX, 0.8,
                        (130, 130, 130), 2, cv2.LINE_AA)
        image = Image.fromarray(cv2.cvtColor(picture, cv2.COLOR_BGR2RGB))
        self.video.configure(image=ctk.CTkImage(image, size=(WIDTH, HEIGHT)))


class TrafficApp:
    """Everything here runs on the main thread, as Tkinter requires.

    Cameras and the AI model work on their own threads inside the feed, and
    this class only asks the feed for its newest results.
    """

    def __init__(self, root, roads, make_feed, csv_log=None, cloud=None, speed=1.0, scale=1.0,
                 cameras=None):
        self.root, self.roads, self.make_feed = root, roads, make_feed
        self.csv_log, self.cloud, self.speed = csv_log, cloud, speed
        self.cameras = cameras  # choices of the Cameras window, None when set by --sources
        self.feed = None
        self.controller = None
        self.stats = None
        self.last_tick = 0.0
        self.next_cloud_update = self.next_chart_update = 0.0

        root.title("AI Traffic Control")
        root.configure(fg_color=BACKGROUND)
        root.protocol("WM_DELETE_WINDOW", self.close)
        self._build(scale)

    def _build(self, scale):
        header = ctk.CTkFrame(self.root, fg_color="transparent")
        header.pack(fill="x", padx=16, pady=(12, 4))
        titles = ctk.CTkFrame(header, fg_color="transparent")
        titles.pack(side="left")
        ctk.CTkLabel(titles, text="AI Traffic Control", text_color=INK, anchor="w", height=26,
                     font=ctk.CTkFont(size=22, weight="bold")).pack(fill="x")
        self.status = ctk.CTkLabel(titles, text="Press Start", text_color=MUTED, anchor="w",
                                   height=20)
        self.status.pack(fill="x")
        self.start_button = ctk.CTkButton(header, text="Start", width=110, height=34,
                                          command=self.toggle)
        self.start_button.pack(side="right")
        self.camera_button = ctk.CTkButton(header, text="Cameras", width=100, height=34,
                                           fg_color=BUTTON, hover_color=BUTTON_HOVER,
                                           command=self.choose_cameras)
        if self.cameras is not None:
            self.camera_button.pack(side="right", padx=10)
        self.automatic = ctk.CTkButton(header, text="Back to automatic", width=140, height=34,
                                       fg_color=BUTTON, hover_color=BUTTON_HOVER,
                                       state="disabled", command=lambda: self.hold(None))
        self.automatic.pack(side="right", padx=(0 if self.cameras is not None else 10))

        self._show_ready()

        body = ctk.CTkFrame(self.root, fg_color="transparent")
        body.pack(fill="both", expand=True, padx=10, pady=(0, 10))
        grid = ctk.CTkFrame(body, fg_color="transparent")
        grid.pack(side="left", anchor="n")
        self.cards = {}
        for i, road in enumerate(self.roads):
            card = RoadCard(grid, road, ROAD_COLOURS[i], lambda r=road: self.hold(r),
                            lambda r=road: self.ambulance(r))
            card.grid(row=i // 2, column=i % 2, padx=6, pady=6)
            self.cards[road] = card
        self._build_dashboard(body, scale)

    def _build_dashboard(self, body, scale):
        side = ctk.CTkFrame(body, fg_color="transparent")
        side.pack(side="left", fill="both", expand=True, padx=(6, 6), pady=6)
        tiles = ctk.CTkFrame(side, fg_color="transparent")
        tiles.pack(fill="x")
        self.tiles = {}
        for i, name in enumerate(["Vehicles now", "Average red", "Longest red", "Green turns"]):
            tile = ctk.CTkFrame(tiles, fg_color=SURFACE, corner_radius=12)
            tile.grid(row=i // 2, column=i % 2, sticky="ew", padx=(0, 6) if i % 2 == 0 else 0,
                      pady=(0, 6))
            tiles.grid_columnconfigure(i % 2, weight=1)
            ctk.CTkLabel(tile, text=name, text_color=MUTED, height=18).pack(
                anchor="w", padx=12, pady=(8, 0))
            self.tiles[name] = ctk.CTkLabel(tile, text="-", text_color=INK, height=28,
                                            font=ctk.CTkFont(size=22, weight="bold"))
            self.tiles[name].pack(anchor="w", padx=12, pady=(0, 8))

        self.line_chart = LineChart(self._panel(side, "Vehicles on each road"), self.roads,
                                    SessionStats.WINDOW, scale=scale)
        self.line_chart.pack(fill="both", expand=True, padx=10, pady=(0, 8))
        self.wait_chart = WaitChart(self._panel(side, "Red time on each road"), self.roads,
                                    scale=scale)
        self.wait_chart.pack(fill="both", expand=True, padx=10, pady=(0, 8))

    @staticmethod
    def _panel(parent, title):
        panel = ctk.CTkFrame(parent, fg_color=SURFACE, corner_radius=12)
        panel.pack(fill="both", expand=True, pady=(0, 6))
        ctk.CTkLabel(panel, text=title, text_color=INK, height=22,
                     font=ctk.CTkFont(size=13, weight="bold")).pack(anchor="w", padx=12,
                                                                    pady=(8, 2))
        return panel

    def choose_cameras(self):
        CameraDialog(self.root, self.cameras, self._cameras_chosen)

    def _cameras_chosen(self, choices):
        """Nothing is switched on here. Cameras open when the user presses Start."""
        self.cameras = choices
        settings.save(CAMERA_SETTINGS, choices)
        self._show_ready()

    def _show_ready(self):
        if not self.cameras:
            return change(self.status, text="Press Start")
        used = [f"{road}: {c['kind'].lower()}" for road, c in self.cameras.items()
                if c["kind"] != settings.SIMULATED]
        text = ", ".join(used) if used else "simulated traffic on all roads"
        change(self.status, text=f"Press Start  |  {text}")

    def toggle(self):
        if self.feed is None:
            self.start()
        else:
            self.stop()

    def start(self):
        if self.feed is not None:
            return
        try:
            self.feed = self.make_feed(self.cameras)
        except (ValueError, FileNotFoundError) as error:  # for example a moved video file
            change(self.status, text=f"Cannot start. {error}")
            return
        self.feed.start()
        self.camera_button.configure(state="disabled")
        self.controller = SignalController(self.roads)
        self.stats = SessionStats(self.roads)
        self.last_tick = time.monotonic()
        self.start_button.configure(text="Stop")
        self._update()

    def stop(self):
        if self.feed is None:
            return
        feed, self.feed = self.feed, None  # ends the update loop
        feed.stop()
        self.start_button.configure(text="Start")
        self.camera_button.configure(state="normal")
        change(self.automatic, state="disabled")
        change(self.status, text="Stopped. The charts show the last session.")
        for card in self.cards.values():
            card.clear()
        if self.cloud:
            self.cloud.send({"status": "stopped"})

    def close(self):
        self.stop()
        self.root.destroy()

    def hold(self, road):
        if self.feed is None:
            return
        self.controller.set_manual(road)
        if road is None:
            for waiting in list(self.controller.emergencies):
                self.controller.clear_emergency(waiting)

    def ambulance(self, road):
        if self.feed is not None and road not in self.controller.emergencies:
            self.feed.add_ambulance(road)
            self.controller.request_emergency(road)

    def _update(self):
        if self.feed is None:
            return
        now = time.monotonic()
        dt = min(now - self.last_tick, 0.5)
        if isinstance(self.feed, SimulatedFeed):  # real traffic cannot be sped up
            dt *= self.speed
        self.last_tick = now

        self.feed.step(dt, self.controller.light)
        for road in list(self.controller.emergencies):
            if self.feed.ambulance_has_left(road):
                self.controller.clear_emergency(road)
        counts = self.feed.counts()
        new_green = self.controller.tick(dt, counts)
        self.stats.update(dt, counts, self.controller, new_green)
        if new_green and self.csv_log:
            self.csv_log.write(self.controller.active, self.controller.green_time, counts)

        self._draw_roads(counts)
        if now >= self.next_chart_update:
            self.next_chart_update = now + CHART_SECONDS
            self._draw_dashboard(counts)
        if self.cloud and now >= self.next_cloud_update:
            self.next_cloud_update = now + 1.0
            self._send_to_cloud(counts)
        self.root.after(REFRESH_MS, self._update)

    def _mode(self):
        controller = self.controller
        if controller.emergencies:
            return "emergency", f"Ambulance priority: {controller.emergencies[0]}"
        if controller.manual_road:
            return "manual", f"{controller.manual_road} held green"
        return "automatic", "Automatic"

    def _draw_roads(self, counts):
        controller = self.controller
        mode, text = self._mode()
        change(self.status, text=f"{text}  |  {self.feed.status}")
        change(self.automatic, state="disabled" if mode == "automatic" else "normal")
        for road, card in self.cards.items():
            card.show_light(controller.light(road))
            card.show_picture(self.feed.picture(road))
            change(card.timer, text=self._timer_text(road))
            held = road == controller.manual_road
            change(card.hold, state="normal", fg_color=LIGHTS["green"] if held else BUTTON)
            urgent = road in controller.emergencies
            change(card.ambulance, state="normal", fg_color=LIGHTS["red"] if urgent else BUTTON)
            if counts[road] is None:
                change(card.count, text="No camera data", text_color=LIGHTS["yellow"])
            else:
                change(card.count, text=f"Vehicles: {counts[road]}", text_color=INK)

    def _timer_text(self, road):
        controller = self.controller
        if controller.light(road) == "red":
            return f"Waiting {controller.waiting[road]:.0f} s"
        if controller.phase is Phase.GREEN:
            if controller.emergencies:
                return "Ambulance" if controller.emergencies[0] == road else "Ending"
            if controller.manual_road == road or controller.remaining == 0:
                return "Staying green"
        return f"{controller.remaining:.0f} s left"

    def _draw_dashboard(self, counts):
        known = [count for count in counts.values() if count is not None]
        self.tiles["Vehicles now"].configure(text=str(sum(known)) if known else "-")
        average = self.stats.overall_average_red()
        self.tiles["Average red"].configure(text="-" if average is None else f"{average:.0f} s")
        longest = max(self.stats.longest_red.values())
        self.tiles["Longest red"].configure(text=f"{longest:.0f} s")
        self.tiles["Green turns"].configure(text=str(self.stats.greens))
        self.line_chart.show(self.stats.history, self.stats.time)
        self.wait_chart.show({road: self.stats.average_red(road) for road in self.roads},
                             dict(self.stats.longest_red))

    def _send_to_cloud(self, counts):
        self.cloud.send({
            "status": self._mode()[0],
            "timestamp": time.time(),
            "roads": {road: {"vehicles": counts[road], "signal": self.controller.light(road)}
                      for road in self.roads},
        })


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description="AI traffic control panel")
    parser.add_argument("--sources", nargs="+", metavar="SOURCE",
                        help="2 to 4 video files, camera numbers or camera URLs, one per road; "
                             "leave out to choose them in the window")
    parser.add_argument("--weights", default=INDIAN_MODEL,
                        help="YOLO weights file, for example yolov8n.pt (default: %(default)s)")
    parser.add_argument("--confidence", type=float, default=0.20)
    parser.add_argument("--speed", type=float, default=1.0,
                        help="run simulated traffic faster, for example 4")
    parser.add_argument("--log", metavar="FILE", help="write signal changes to a CSV file")
    args = parser.parse_args(argv)
    if args.sources and not 2 <= len(args.sources) <= 4:
        parser.error("--sources needs 2 to 4 entries")
    if args.sources and args.speed != 1.0:
        parser.error("--speed only works with simulated traffic")
    return args


def screen_size(root):
    """Real size of the main screen in pixels.

    On Windows, Tkinter reads the size before the program is set up for display scaling,
    so at 125% it reports 1536x864 for a 1920x1080 screen. Windows itself gives the real size.
    """
    if sys.platform == "win32":
        metrics = ctypes.windll.user32.GetSystemMetrics
        return metrics(0), metrics(1)
    return root.winfo_screenwidth(), root.winfo_screenheight()


def scale_to_fit(width, height, dpi):
    """Scale that makes the window fit, leaving room for the title bar and the taskbar."""
    return min(1.0, width / (WINDOW_WIDTH * dpi), (height - 80 * dpi) / (WINDOW_HEIGHT * dpi))


def fit_to_screen(root):
    """Shrink everything when the window is larger than the screen. Returns the scale."""
    dpi = ctk.ScalingTracker.get_window_dpi_scaling(root)
    fit = scale_to_fit(*screen_size(root), dpi)
    ctk.set_widget_scaling(fit)
    ctk.set_window_scaling(fit)
    root.geometry(f"{WINDOW_WIDTH}x{WINDOW_HEIGHT}+0+0")
    return fit * dpi


def build_feed(sources, weights, confidence):
    """Make the feed for {road: video source, or None for simulated traffic}."""
    video = {road: source for road, source in sources.items() if source is not None}
    arrivals = {road: rate for (road, source), rate in zip(sources.items(), DEMO_ARRIVALS)
                if source is None}
    simulated = SimulatedFeed(arrivals, seed=int(time.time())) if arrivals else None
    if not video:
        return simulated
    readers = {road: VideoSource(source) for road, source in video.items()}
    live = VideoFeed(readers, lambda: VehicleDetector(weights, confidence))
    return MixedFeed(live, simulated) if simulated else live


def main():
    args = parse_args()
    roads = [f"Road {i + 1}" for i in range(len(args.sources or DEMO_ARRIVALS))]
    cameras = None
    if args.sources:
        sources = dict(zip(roads, args.sources))
        try:
            build_feed(sources, args.weights, args.confidence)  # report a wrong file name now
        except FileNotFoundError as error:
            raise SystemExit(str(error))
    else:
        cameras = settings.load(CAMERA_SETTINGS, roads)

    def make_feed(choices):
        chosen = sources if choices is None else settings.to_sources(choices)
        return build_feed(chosen, args.weights, args.confidence)

    ctk.set_appearance_mode("dark")
    root = ctk.CTk()
    scale = fit_to_screen(root)
    TrafficApp(root, roads, make_feed, CsvLog(args.log) if args.log else None,
               FirebaseLog.from_environment(), args.speed, scale, cameras)
    root.mainloop()


if __name__ == "__main__":
    main()
