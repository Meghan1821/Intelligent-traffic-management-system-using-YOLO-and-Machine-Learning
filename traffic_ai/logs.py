"""Optional records of what the system did: a CSV file and Firebase."""
import csv
import os
import queue
import threading
from datetime import datetime
from typing import Optional

from .controller import Counts


class CsvLog:
    """Adds one row each time a road turns green."""

    def __init__(self, path: str):
        self.path = path

    def write(self, road: str, green_time: float, counts: Counts) -> None:
        is_new = not os.path.exists(self.path)
        with open(self.path, "a", newline="", encoding="utf-8") as file:
            writer = csv.writer(file)
            if is_new:
                writer.writerow(["time", "green_road", "planned_green_s", *counts])
            values = ["camera error" if c is None else c for c in counts.values()]
            stamp = datetime.now().isoformat(timespec="seconds")
            writer.writerow([stamp, road, round(green_time), *values])


class FirebaseLog:
    """Sends the live state to a Firebase Realtime Database.

    The key file stays outside the project. Its path and the database address
    come from two environment variables:
      FIREBASE_CREDENTIALS   path of the service account JSON file
      FIREBASE_DATABASE_URL  https://<project>-default-rtdb.firebaseio.com/
    """

    def __init__(self, reference):
        self._reference = reference
        self._queue: "queue.Queue[dict]" = queue.Queue(maxsize=1)
        threading.Thread(target=self._run, daemon=True).start()

    @classmethod
    def from_environment(cls) -> Optional["FirebaseLog"]:
        path = os.environ.get("FIREBASE_CREDENTIALS")
        url = os.environ.get("FIREBASE_DATABASE_URL")
        if not path or not url:
            return None
        import firebase_admin
        from firebase_admin import credentials, db

        firebase_admin.initialize_app(credentials.Certificate(path), {"databaseURL": url})
        return cls(db.reference("traffic_data"))

    def send(self, state: dict) -> None:
        """Never blocks. If the network is slow, this update is skipped."""
        try:
            self._queue.put_nowait(state)
        except queue.Full:
            pass

    def _run(self) -> None:
        while True:
            state = self._queue.get()
            try:
                self._reference.update(state)
            except Exception as error:
                print(f"Firebase update failed: {error}")
