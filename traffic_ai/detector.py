"""Vehicle detection with YOLOv8."""
from typing import List, Tuple

import numpy as np

# Class numbers in the COCO dataset, which the model was trained on.
VEHICLE_CLASSES = {2: "car", 3: "motorcycle", 5: "bus", 7: "truck"}

Box = Tuple[int, int, int, int, str, float]  # x1, y1, x2, y2, name, confidence


class VehicleDetector:
    def __init__(self, weights: str = "yolov8n.pt", confidence: float = 0.25):
        from ultralytics import YOLO  # slow to import and not needed in demo mode

        self.model = YOLO(weights)  # downloads the weights the first time
        self.confidence = confidence

    def detect(self, frames: List[np.ndarray]) -> List[List[Box]]:
        """Return the vehicles found in each frame."""
        results = self.model.predict(
            frames, conf=self.confidence, classes=list(VEHICLE_CLASSES), verbose=False
        )
        return [
            [
                (*(int(v) for v in box.xyxy[0]), VEHICLE_CLASSES[int(box.cls)], float(box.conf))
                for box in result.boxes
            ]
            for result in results
        ]
