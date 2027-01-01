# Intelligent Traffic Management System using YOLO

A four-road traffic signal that counts waiting vehicles with YOLO and sets the
green time from what it sees. It started as a college team project.

![The control panel running on simulated traffic](docs/demo.png)

## What it does

- Counts cars, two-wheelers, auto-rickshaws, buses and goods vehicles on 2 to 4 roads, from webcams, phone cameras or recorded videos.
- Gives the next green to the road with the most demand, and gives priority to any road that has waited 120 seconds.
- Changes every signal through yellow and then all red.
- Keeps working when a camera fails: it shows a warning and gives that road a normal share of green time.
- Lets an operator hold any road on green or give an ambulance priority.
- Shows live charts of vehicles and red time on each road.
- Runs on simulated traffic when no camera is available.

## Run it

**On Windows**, double-click `Start Traffic Control.bat`. The first run installs what the project needs, which can
take several minutes. To do it by hand, or on another system:

You need Python 3.9 or newer.

```
pip install -r requirements.txt
python traffic_simulation_GUI.py
```

Press **Start** to run the demo with simulated traffic. Add `--speed 4` to run it faster.

To use real pictures, press **Cameras** and choose a webcam, a phone, a video file or simulated traffic for each road.
One camera is enough: every picture is labelled as live, recorded or simulated. For a phone, install the DroidCam app on it, connect it to the same
Wi-Fi as the computer and type the IP address that DroidCam shows. **Test** checks the connection. Cameras switch on only when you press Start.

You can also name one source per road on the command line:

```
python traffic_simulation_GUI.py --sources north.mp4 east.mp4 south.mp4 west.mp4
python traffic_simulation_GUI.py --sources 0 1 http://192.168.1.3:4747/video
```

The Indian traffic model (57 MB) is downloaded the first time. To use the smaller general
model instead, add `--weights yolov8n.pt`. Add `--log signals.csv` to record each signal change.

## How it works

```
cameras or videos  ->   YOLO   ->  count per road  ->  controller  ->  window, CSV, Firebase
   (own threads)     (own thread)   (median of 5)     (main thread)
```

| File | Job |
|---|---|
| `traffic_ai/controller.py` | Decides who is green and for how long. No camera or window code. |
| `traffic_ai/detector.py` | Finds vehicles with YOLO |
| `traffic_ai/sources.py` | Reads each video on its own thread and reconnects after a failure |
| `traffic_ai/feeds.py` | Supplies counts and pictures, from real video or from the simulation |
| `traffic_ai/simulation.py` | Random arrivals and queues, for the demo and the benchmark |
| `traffic_ai/logs.py` | Optional CSV and Firebase records |
| `traffic_ai/stats.py`, `traffic_ai/charts.py` | Numbers and charts for the dashboard |
| `traffic_ai/settings.py`, `traffic_ai/camera_dialog.py` | Choosing a camera for each road |
| `traffic_simulation_GUI.py` | The window |
| `benchmark.py` | Compares signal methods |
| `evaluate_counting.py` | Measures counting accuracy on labelled pictures |

**Green time** = 4 s + 2 s per vehicle, between 10 and 60 seconds. It ends early when
the road is empty and is extended, up to the limit, while vehicles are still in line.

**Choosing the next road:** the score is the vehicle count plus 0.1 per second waited.
A road that has waited 120 seconds goes first whatever its score. With four roads, this limits
any red to 312 seconds in automatic mode, and the tests check that limit.

**Ambulance priority:** an operator presses Ambulance on a road. The current green ends after at least
5 seconds, and that road turns green after yellow and all red. In the demo an ambulance joins the line and
priority ends when it has passed. With real video, priority ends after 60 seconds of green or when the operator
presses Back to automatic. The camera does not recognise ambulances.

## Counting accuracy

`python evaluate_counting.py` tests the models on 300 random pictures from Bengaluru traffic cameras, with
3,339 labelled vehicles (11.1 per picture).

| Model | Average count error per picture | Counts within 2 | Precision | Recall | Time per picture |
|---|---|---|---|---|---|
| YOLOv8n, trained on COCO | 3.9 | 49% | 60% | 45% | 31 ms |
| **YOLOv11s, trained on Indian traffic (used here)** | **1.5** | **80%** | **86%** | **84%** | 54 ms |

The general model finds 24% of two-wheelers and 47% of three-wheelers. The Indian model finds 83% and 88%.

- Precision is the share of detections that are right. Recall is the share of labelled vehicles that are found.
  A detection is right when it overlaps a labelled vehicle by at least 50% (IoU), whatever its type.
- The confidence threshold of each model was chosen on 100 other pictures.
- The labels draw two-wheelers together with the rider, which makes the overlap test harder for the general model.
- The pictures are daytime only. They come from the validation set of the data the Indian model was trained on, probably
  including the same cameras, so expect lower accuracy on a new camera.
- Times are for a 4-core cloud server without a graphics card.

The pictures and the Indian model are from [UVH-26](https://huggingface.co/datasets/iisc-aim/UVH-26) by the
Indian Institute of Science (pictures CC BY 4.0, [model](https://huggingface.co/iisc-aim/UVH-26) Apache 2.0,
[paper](https://arxiv.org/abs/2511.02563)). This project did not train the model.

## Waiting time in simulation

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

- Counting accuracy was measured on single daytime pictures, not at night, in rain or on continuous video.
- It counts every vehicle in the picture, so a camera should show only the lanes that are waiting.
- It does not detect red-light jumping or speeding, recognise ambulances, or handle pedestrian crossings.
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
