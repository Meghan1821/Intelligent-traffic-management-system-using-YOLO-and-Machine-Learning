"""Vehicle detection with YOLO."""
import os
import urllib.request
from typing import List, Tuple

import numpy as np

# Two models are supported. These are their vehicle types, in lower case.
GENERAL_VEHICLES = {"car", "motorcycle", "bus", "truck"}  # COCO, for example yolov8n.pt
INDIAN_VEHICLES = {  # UVH-26, from the Indian Institute of Science
    "hatchback", "sedan", "suv", "muv", "bus", "truck", "three-wheeler", "two-wheeler",
    "lcv", "mini-bus", "tempo-traveller", "van", "others",
}
INDIAN_MODEL = "uvh26-yolov11s.pt"
INDIAN_MODEL_URL = (
    "https://huggingface.co/iisc-aim/UVH-26/resolve/"
    "4a22412775adb6f97f22735647afee976b4638a0/"
    "weights/YOLOv11-S/UVH-26-MV-YOLOv11-S.pt"
)

Box = Tuple[int, int, int, int, str, float]  # x1, y1, x2, y2, name, confidence


def find_weights(name: str) -> str:
    """Download the Indian traffic model the first time it is used."""
    if name == INDIAN_MODEL and not os.path.exists(name):
        print("Downloading the Indian traffic model (57 MB)...")
        partial = name + ".part"
        urllib.request.urlretrieve(INDIAN_MODEL_URL, partial)
        os.replace(partial, name)
    return name


class VehicleDetector:
    def __init__(self, weights: str = INDIAN_MODEL, confidence: float = 0.25, size: int = 640):
        from ultralytics import YOLO  # slow to import and not needed in demo mode

        self.model = YOLO(find_weights(weights))
        self.confidence = confidence
        self.size = size
        vehicles = GENERAL_VEHICLES | INDIAN_VEHICLES
        self.names = {i: name for i, name in self.model.names.items() if name.lower() in vehicles}
        if not self.names:
            raise ValueError(f"{weights} does not know any vehicle type")

    def detect(self, frames: List[np.ndarray]) -> List[List[Box]]:
        """Return the vehicles found in each frame."""
        results = self.model.predict(
            frames,
            conf=self.confidence,
            imgsz=self.size,
            classes=list(self.names),
            agnostic_nms=True,  # one vehicle must not count as both a car and a truck
            verbose=False,
        )
        return [
            [
                (*(int(v) for v in box.xyxy[0]), self.names[int(box.cls)], float(box.conf))
                for box in result.boxes
            ]
            for result in results
        ]
