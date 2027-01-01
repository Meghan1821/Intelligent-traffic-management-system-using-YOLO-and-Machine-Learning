"""The window for choosing a camera, phone or video for each road."""
import glob
import os
import threading
from tkinter import filedialog

import customtkinter as ctk

from . import settings
from .charts import INK, MUTED, SURFACE
from .sources import check_connection

HINTS = {
    settings.SIMULATED: "",
    settings.CAMERA: "Camera 0 is usually the built-in webcam. Press Test to check it, or Save.",
    settings.PHONE: "Type the IP address that DroidCam shows, like 192.168.1.3. Then press Test.",
    settings.VIDEO: "Press Browse to choose a video file.",
}
WARNING, GOOD = "#FACC15", "#22C55E"


class CameraDialog(ctk.CTkToplevel):
    """Calls on_save(choices) when the user saves valid choices."""

    def __init__(self, parent, choices, on_save, samples_folder="sample_videos"):
        super().__init__(parent, fg_color="#0B0F1F")
        self.title("Cameras")
        self.resizable(False, False)
        self.on_save = on_save
        ctk.CTkLabel(self, text="Choose what each road shows", text_color=INK,
                     font=ctk.CTkFont(size=18, weight="bold")).pack(anchor="w", padx=20,
                                                                    pady=(16, 0))
        ctk.CTkLabel(
            self, text_color=MUTED, justify="left",
            text="With one camera, leave the other roads on simulated traffic.\n"
                 "For a phone, open DroidCam on it, and use the same Wi-Fi as this computer.",
        ).pack(anchor="w", padx=20, pady=(2, 8))

        table = ctk.CTkFrame(self, fg_color=SURFACE, corner_radius=12)
        table.pack(fill="x", padx=20)
        self.rows = {}
        for i, (road, choice) in enumerate(choices.items()):
            ctk.CTkLabel(table, text=road, text_color=INK).grid(row=i, column=0, padx=12, pady=8)
            menu = ctk.CTkOptionMenu(table, values=settings.KINDS, width=170,
                                     command=lambda kind, r=road: self._kind_changed(r, kind))
            menu.set(choice["kind"])
            menu.grid(row=i, column=1, padx=6)
            entry = ctk.CTkEntry(table, width=250)
            entry.grid(row=i, column=2, padx=6)
            button = ctk.CTkButton(table, width=70)
            button.grid(row=i, column=3, padx=(6, 12))
            self.rows[road] = (menu, entry, button)
            self._set_row(road, choice["kind"], choice["value"])

        self.message = ctk.CTkLabel(self, text="", text_color=MUTED, wraplength=600)
        self.message.pack(anchor="w", padx=20, pady=(8, 0))
        buttons = ctk.CTkFrame(self, fg_color="transparent")
        buttons.pack(fill="x", padx=20, pady=(4, 16))
        self.save_button = ctk.CTkButton(buttons, text="Save", width=110, command=self._save)
        self.save_button.pack(side="right")
        self._quiet_button(buttons, "All simulated", self._all_simulated)
        self.samples = sorted(glob.glob(os.path.join(samples_folder, "*.mp4")))[:len(choices)]
        if len(self.samples) == len(choices):
            self._quiet_button(buttons, "Sample videos", self._use_samples)

        self.transient(parent)
        self.after(150, self._take_focus)  # a new window is not ready for this at once

    @staticmethod
    def _quiet_button(parent, text, command):
        ctk.CTkButton(parent, text=text, width=120, fg_color="#26304D", hover_color="#334066",
                      command=command).pack(side="left", padx=(0, 8))

    def _take_focus(self):
        if self.winfo_exists():
            self.lift()
            self.grab_set()
            self.focus()

    def _kind_changed(self, road, kind):
        self._set_row(road, kind, "0" if kind == settings.CAMERA else "")
        self.message.configure(text=HINTS[kind], text_color=MUTED)

    def _set_row(self, road, kind, value):
        menu, entry, button = self.rows[road]
        menu.set(kind)
        entry.configure(state="normal")
        entry.delete(0, "end")
        if value:
            entry.insert(0, value)
        if kind == settings.SIMULATED:
            entry.configure(state="disabled")
        if kind == settings.SIMULATED:
            button.grid_remove()
            return
        button.grid()
        if kind == settings.VIDEO:
            button.configure(text="Browse", command=lambda: self._browse(road))
        else:
            button.configure(text="Test", command=lambda: self._test(road))

    def _browse(self, road):
        path = filedialog.askopenfilename(
            parent=self, title=f"Video for {road}",
            filetypes=[("Videos", "*.mp4 *.avi *.mov *.mkv"), ("All files", "*.*")])
        if path:
            self._set_row(road, settings.VIDEO, path)

    def _test(self, road):
        """Check a camera or phone in the background, so the window stays usable."""
        try:
            source = settings.to_source(self.choices()[road])
        except ValueError as error:
            self.message.configure(text=f"{road}: {error}", text_color=WARNING)
            return
        self.message.configure(text=f"{road}: checking...", text_color=MUTED)
        self._allow_buttons(False)
        answer = []

        def check():
            try:
                answer.append((check_connection(source), GOOD))
            except Exception as error:
                answer.append((str(error), WARNING))

        threading.Thread(target=check, daemon=True).start()
        self.after(100, self._show_answer, road, answer)

    def _show_answer(self, road, answer):
        if not answer:
            self.after(100, self._show_answer, road, answer)
            return
        text, colour = answer[0]
        self.message.configure(text=f"{road}: {text}", text_color=colour)
        self._allow_buttons(True)

    def _allow_buttons(self, allowed):
        """One test at a time, and no start while a test still holds the camera."""
        for button in [self.save_button] + [row[2] for row in self.rows.values()]:
            button.configure(state="normal" if allowed else "disabled")

    def _all_simulated(self):
        for road in self.rows:
            self._set_row(road, settings.SIMULATED, "")

    def _use_samples(self):
        for road, path in zip(self.rows, self.samples):
            self._set_row(road, settings.VIDEO, path)

    def choices(self):
        return {road: {"kind": menu.get(),
                       "value": "" if menu.get() == settings.SIMULATED else entry.get().strip()}
                for road, (menu, entry, _) in self.rows.items()}

    def _save(self):
        choices = self.choices()
        try:
            settings.to_sources(choices)
        except ValueError as error:
            self.message.configure(text=str(error), text_color=WARNING)
            return
        self.destroy()
        self.on_save(choices)
