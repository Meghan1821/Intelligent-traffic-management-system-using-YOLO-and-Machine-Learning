# Intelligent Traffic Management System using YOLO

A four-road traffic signal that counts waiting vehicles with YOLOv8 and sets the
green time from what it sees. It started as a college team project.

![The control panel running on simulated traffic](docs/demo.png)

## What it does

- Counts cars, motorcycles, buses and trucks on 2 to 4 roads, from webcams, phone cameras or recorded videos.
- Gives the next green to the road with the most demand, and gives priority to any road that has waited 120 seconds.
- Changes every signal through yellow and then all red.
- Keeps working when a camera fails: it shows a warning and gives that road a normal share of green time.
- Lets an operator hold any road on green.
- Runs on simulated traffic when no camera is available.

## Run it

You need Python 3.9 or newer.

```
pip install -r requirements.txt
python traffic_simulation_GUI.py
```

This opens the demo with simulated traffic. Press **Start**. Add `--speed 4` to run it faster.

With your own videos or cameras, give one source per road:

```
python traffic_simulation_GUI.py --sources north.mp4 east.mp4 south.mp4 west.mp4
python traffic_simulation_GUI.py --sources 0 1 http://192.168.1.3:4747/video
```

The YOLO weights (about 6 MB) are downloaded the first time. To use a file you
already have, add `--weights path/to/yolov8n.pt`. Add `--log signals.csv` to record each signal change.

## How it works

```
cameras or videos  ->  YOLOv8  ->  count per road  ->  controller  ->  window, CSV, Firebase
   (own threads)     (own thread)   (median of 5)     (main thread)
```

| File | Job |
|---|---|
| `traffic_ai/controller.py` | Decides who is green and for how long. No camera or window code. |
| `traffic_ai/detector.py` | Finds vehicles with YOLOv8 |
| `traffic_ai/sources.py` | Reads each video on its own thread and reconnects after a failure |
| `traffic_ai/feeds.py` | Supplies counts and pictures, from real video or from the simulation |
| `traffic_ai/simulation.py` | Random arrivals and queues, for the demo and the benchmark |
| `traffic_ai/logs.py` | Optional CSV and Firebase records |
| `traffic_simulation_GUI.py` | The window |
| `benchmark.py` | Compares signal methods |

**Green time** = 4 s + 2 s per vehicle, between 10 and 60 seconds. It ends early when
the road is empty and is extended, up to the limit, while vehicles are still in line.

**Choosing the next road:** the score is the vehicle count plus 0.1 per second waited.
A road that has waited 120 seconds goes first whatever its score. With four roads, this limits
any red to 312 seconds in automatic mode, and the tests check that limit.

## Results

`python benchmark.py` simulates 20 random hours for each result. Each cell shows the
**average / longest** wait per vehicle, in seconds.

| Traffic (vehicles per minute per road) | Fixed 30 s | Fixed, tuned | Busiest first | This controller |
|---|---|---|---|---|
| Quiet, even (2, 2, 2, 2) | 48 / 118 | 42 / 98 | 38 / 362 | **20 / 86** |
| Busy, even (5, 5, 5, 5) | 70 / 300 | 69 / 332 | 66 / 260 | **42 / 170** |
| One busy road (12, 3, 3, 2) | 607 / 2157 | 148 / 671 | 60 / 572 | **36 / 232** |
| Near capacity (10, 6, 5, 3) | 393 / 1778 | 220 / 820 | 91 / 556 | **66 / 312** |

"Fixed, tuned" shares a fixed cycle using the true arrival rates. "Busiest first" is the
rule from an earlier version of this project, with the same yellow and all red added.

These are simulation results, not road measurements. The simulation assumes one vehicle leaves every
2 seconds and that the camera misses 15% of vehicles and sees at most 20.

## Limits

- Counting accuracy has not been measured on labelled traffic video.
- The model was trained on the COCO dataset, which has no auto-rickshaw class, so these can be missed or mislabelled.
- It counts every vehicle in the picture, so a camera should show only the lanes that are waiting.
- It does not detect red-light jumping or speeding, give priority to ambulances, or handle pedestrian crossings.
- It is a demonstration and is not connected to real signals.

`generate_dataset.py`, `train_model.py` and `traffic_light_model.pkl` are from the first version: a
decision tree trained on ten made-up rows. The system does not use them.

## Firebase (optional)

Install `firebase-admin`, then set these two environment variables to send the live state to a Realtime Database:

- `FIREBASE_CREDENTIALS`: path of the service account key, kept outside this folder
- `FIREBASE_DATABASE_URL`: address of the database

Never commit the key file.

## Tests

```
pip install -r requirements-dev.txt
python -m pytest
```
