"""The window for choosing a camera, phone or video for each road."""
import glob
import os
from tkinter import filedialog

import customtkinter as ctk

from . import settings
from .charts import INK, MUTED, SURFACE

HINTS = {
    settings.SIMULATED: "",
    settings.CAMERA: "Camera 0 is usually the built-in webcam, 1 the next one.",
    settings.PHONE: "Type the IP address that DroidCam shows on the phone, for example 192.168.1.3.",
    settings.VIDEO: "Press Browse to choose a video file.",
}
WARNING = "#FACC15"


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
            browse = ctk.CTkButton(table, text="Browse", width=70,
                                   command=lambda r=road: self._browse(r))
            browse.grid(row=i, column=3, padx=(6, 12))
            self.rows[road] = (menu, entry, browse)
            self._set_row(road, choice["kind"], choice["value"])

        self.message = ctk.CTkLabel(self, text="", text_color=MUTED, wraplength=600)
        self.message.pack(anchor="w", padx=20, pady=(8, 0))
        buttons = ctk.CTkFrame(self, fg_color="transparent")
        buttons.pack(fill="x", padx=20, pady=(4, 16))
        ctk.CTkButton(buttons, text="Save", width=110, command=self._save).pack(side="right")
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
        menu, entry, browse = self.rows[road]
        menu.set(kind)
        entry.configure(state="normal")
        entry.delete(0, "end")
        if value:
            entry.insert(0, value)
        if kind == settings.SIMULATED:
            entry.configure(state="disabled")
        browse.configure(state="normal" if kind == settings.VIDEO else "disabled")

    def _browse(self, road):
        path = filedialog.askopenfilename(
            parent=self, title=f"Video for {road}",
            filetypes=[("Videos", "*.mp4 *.avi *.mov *.mkv"), ("All files", "*.*")])
        if path:
            self._set_row(road, settings.VIDEO, path)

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
