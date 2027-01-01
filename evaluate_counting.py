"""Measure counting accuracy on labelled pictures from Indian traffic cameras.

python evaluate_counting.py

The pictures are a random sample of the UVH-26 validation set from the Indian
Institute of Science (CC BY 4.0, https://huggingface.co/datasets/iisc-aim/UVH-26).
Each is about 3.5 MB and is kept in the evaluation_data folder.

The confidence threshold of each model is chosen on one group of pictures, and
the results are measured on a second group that was not used for that choice.
"""
import argparse
import json
import os
import random
import time
import urllib.request
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor

import cv2

from traffic_ai.detector import INDIAN_MODEL, VehicleDetector

SOURCE = (
    "https://huggingface.co/datasets/iisc-aim/UVH-26/resolve/"
    "59f82c57821e8a54dc40bc1f42e83909dbad0b70/UVH-26-Val/"
)
FOLDER = "evaluation_data"
THRESHOLDS = [t / 100 for t in range(5, 65, 5)]
NOT_COUNTED = {"Bicycle"}


def download(url, path):
    if not os.path.exists(path):
        urllib.request.urlretrieve(url, path + ".part")
        os.replace(path + ".part", path)
    return path


def load_sample(tuning, testing, seed):
    """Return [(picture path, [(box, type), ...])] for both groups."""
    os.makedirs(FOLDER, exist_ok=True)
    labels_path = download(SOURCE + "UVH-26-MV-Val.json", os.path.join(FOLDER, "labels.json"))
    with open(labels_path, encoding="utf-8") as file:
        data = json.load(file)
    names = {c["id"]: c["name"] for c in data["categories"]}
    labels = defaultdict(list)
    for item in data["annotations"]:
        x, y, w, h = item["bbox"]
        if names[item["category_id"]] not in NOT_COUNTED:
            labels[item["image_id"]].append(((x, y, x + w, y + h), names[item["category_id"]]))

    with urllib.request.urlopen(
        "https://huggingface.co/api/datasets/iisc-aim/UVH-26/revision/"
        + SOURCE.split("/")[7]
    ) as reply:
        files = [f["rfilename"] for f in json.load(reply)["siblings"]]
    places = {f.split("/")[-1]: f.split("UVH-26-Val/")[1] for f in files if "-Val/data/" in f}

    pictures = sorted(data["images"], key=lambda image: image["id"])
    chosen = random.Random(seed).sample(pictures, tuning + testing)
    with ThreadPoolExecutor(8) as pool:
        paths = list(pool.map(
            lambda p: download(SOURCE + places[p["file_name"]],
                               os.path.join(FOLDER, p["file_name"])), chosen))
    sample = [(path, labels[p["id"]]) for path, p in zip(paths, chosen)]
    return sample[:tuning], sample[tuning:]


def overlap(a, b):
    """Shared area divided by total area (IoU)."""
    width = min(a[2], b[2]) - max(a[0], b[0])
    height = min(a[3], b[3]) - max(a[1], b[1])
    if width <= 0 or height <= 0:
        return 0.0
    shared = width * height
    return shared / ((a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - shared)


def match(found, labelled, minimum=0.5):
    """Pair each found vehicle with at most one label. Returns the label numbers."""
    free = set(range(len(labelled)))
    matched = []
    for box in sorted(found, key=lambda b: -b[5]):
        best = max(free, key=lambda i: overlap(box, labelled[i][0]), default=None)
        if best is not None and overlap(box, labelled[best][0]) >= minimum:
            free.remove(best)
            matched.append(best)
    return matched


def score(detections, sample, threshold):
    errors, correct, found_total, label_total = [], 0, 0, 0
    by_type = defaultdict(lambda: [0, 0])
    for boxes, (_, labelled) in zip(detections, sample):
        found = [b for b in boxes if b[5] >= threshold]
        matched = match(found, labelled)
        errors.append(len(found) - len(labelled))
        correct += len(matched)
        found_total += len(found)
        label_total += len(labelled)
        for i, (_, name) in enumerate(labelled):
            by_type[name][0] += i in matched
            by_type[name][1] += 1
    return {
        "mean_error": sum(map(abs, errors)) / len(errors),
        "within_2": sum(abs(e) <= 2 for e in errors) / len(errors),
        "found": found_total,
        "labelled": label_total,
        "precision": correct / max(found_total, 1),
        "recall": correct / max(label_total, 1),
        "by_type": {name: tuple(v) for name, v in by_type.items()},
    }


def evaluate(weights, size, tuning, testing):
    detector = VehicleDetector(weights, confidence=min(THRESHOLDS), size=size)
    detector.detect([cv2.imread(testing[0][0])])  # the first call is slow
    spent = 0.0

    def run(sample):
        nonlocal spent
        detections = []
        for path, _ in sample:
            picture = cv2.imread(path)
            start = time.perf_counter()
            detections += detector.detect([picture])
            spent += time.perf_counter() - start
        return detections

    tuning_found, testing_found = run(tuning), run(testing)
    best = min(THRESHOLDS, key=lambda t: score(tuning_found, tuning, t)["mean_error"])
    result = score(testing_found, testing, best)
    result.update(threshold=best, ms=1000 * spent / (len(tuning) + len(testing)))
    return result


def main():
    parser = argparse.ArgumentParser(description="Measure vehicle counting accuracy")
    parser.add_argument("--weights", nargs="+", default=["yolov8n.pt", INDIAN_MODEL])
    parser.add_argument("--sizes", nargs="+", type=int, default=[640])
    parser.add_argument("--tuning", type=int, default=100, help="pictures for the threshold")
    parser.add_argument("--testing", type=int, default=300, help="pictures for the results")
    parser.add_argument("--seed", type=int, default=0)
    args = parser.parse_args()
    tuning, testing = load_sample(args.tuning, args.testing, args.seed)
    labelled = sum(len(labels) for _, labels in testing)
    print(f"{len(testing)} test pictures with {labelled} labelled vehicles, "
          f"{labelled / len(testing):.1f} per picture\n")
    print("| Model | Size | Threshold | Average count error | Within 2 | "
          "Found / labelled | Precision | Recall | Time per picture |")
    print("|---|---|---|---|---|---|---|---|---|")
    results = {}
    for weights in args.weights:
        for size in args.sizes:
            r = results[f"{weights} at {size}"] = evaluate(weights, size, tuning, testing)
            print(f"| {weights} | {size} | {r['threshold']:.2f} | {r['mean_error']:.1f} | "
                  f"{r['within_2']:.0%} | {r['found']} / {r['labelled']} | {r['precision']:.0%} | "
                  f"{r['recall']:.0%} | {r['ms']:.0f} ms |", flush=True)
    print("\nShare of labelled vehicles found, by type")
    for name, r in results.items():
        types = sorted(r["by_type"].items(), key=lambda item: -item[1][1])
        print(f"- {name}: " + ", ".join(f"{t} {a / b:.0%} of {b}" for t, (a, b) in types))


if __name__ == "__main__":
    main()
