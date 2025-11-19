import cv2
import tkinter as tk
from tkinter import messagebox
from PIL import Image, ImageTk
import threading
import time
import torch
import firebase_admin
from firebase_admin import credentials, db

# --- Firebase Initialization ---
# Replace with the path to your service account key file
try:
    cred = credentials.Certificate("C:/Users/91780/OneDrive/Desktop/AI_TRAFFIC_MANAGEMENT (CLOUD)/AI_TRAFFIC_MANAGEMENT/trafficmanagementsystem-13501-firebase-adminsdk-fbsvc-ea0365b9d3.json")
    # Replace with your database URL, found in the Firebase console
    firebase_admin.initialize_app(cred, {
        'databaseURL': 'https://trafficmanagementsystem-13501-default-rtdb.firebaseio.com/'
    })
    firebase_initialized = True
    print("Firebase initialized successfully!")
except Exception as e:
    firebase_initialized = False
    print(f"Error initializing Firebase: {e}")

DEFAULT_GREEN = 30
MAX_EXTENSION = 50
DEFAULT_RED = 30

class TrafficAIApp:
    def __init__(self, root):
        self.root = root
        self.root.title("AI Traffic Control Panel")
        self.root.configure(bg="#1c1c2c")

        # --- Firebase Database Reference ---
        if firebase_initialized:
            self.db_ref = db.reference('traffic_data')
        
        self.model = torch.hub.load('ultralytics/yolov5', 'yolov5s', trust_repo=True)
        self.capture = None
        self.running = False
        self.manual_override = False
        self.current_timer = None
        self.timer_remaining = 0
        self.latest_vehicle_count = 0

        self.title_label = tk.Label(root, text="AI Traffic Management System", font=("Arial", 24, "bold"), bg="#1c1c2c", fg="white")
        self.title_label.pack(pady=20)

        self.status_label = tk.Label(root, text="❌ Camera Not Accessible", font=("Arial", 16), fg="red", bg="#1c1c2c")
        self.status_label.pack()

        self.vehicle_count_label = tk.Label(root, text="Vehicle Count: 0", font=("Arial", 14, "bold"), fg="white", bg="#1c1c2c")
        self.vehicle_count_label.pack(pady=5)

        self.signal_status_label = tk.Label(root, text="Signal: --", font=("Arial", 16), fg="lightyellow", bg="#1c1c2c")
        self.signal_status_label.pack(pady=5)

        self.timer_label = tk.Label(root, text="Timer: --", font=("Arial", 16), fg="lightgreen", bg="#1c1c2c")
        self.timer_label.pack(pady=5)

        self.video_label = tk.Label(root, bg="#1c1c2c")
        self.video_label.pack(pady=10)

        self.button_frame = tk.Frame(root, bg="#1c1c2c")
        self.button_frame.pack(pady=20)

        self.start_btn = tk.Button(self.button_frame, text="▶ Start AI Control", command=self.start_ai, bg="#4CAF50", fg="white", font=("Arial", 12, "bold"), padx=20, pady=10)
        self.start_btn.grid(row=0, column=0, padx=10)

        self.manual_green_btn = tk.Button(self.button_frame, text="🟢 Manual GREEN", command=self.set_manual_green, bg="#2196F3", fg="white", font=("Arial", 12, "bold"), padx=20, pady=10)
        self.manual_green_btn.grid(row=0, column=1, padx=10)

        self.manual_red_btn = tk.Button(self.button_frame, text="🔴 Manual RED", command=self.set_manual_red, bg="#f44336", fg="white", font=("Arial", 12, "bold"), padx=20, pady=10)
        self.manual_red_btn.grid(row=0, column=2, padx=10)

        self.stop_btn = tk.Button(self.button_frame, text="🛑 Stop All", command=self.stop_ai, bg="gray", fg="white", font=("Arial", 12, "bold"), padx=20, pady=10)
        self.stop_btn.grid(row=0, column=3, padx=10)

    def start_ai(self):
        if not self.running:
            self.capture = cv2.VideoCapture(0)
            if not self.capture.isOpened():
                self.status_label.config(text="❌ Camera Not Accessible", fg="red")
                messagebox.showerror("Error", "Cannot access camera")
                return
            self.running = True
            self.manual_override = False
            self.status_label.config(text="🤖 AI Controlling Traffic", fg="lightgreen")
            threading.Thread(target=self.process_video, daemon=True).start()
            self.root.after(1000, self.green_phase)

    def stop_ai(self):
        self.running = False
        if self.capture:
            self.capture.release()
        self.status_label.config(text="❌ Camera Not Accessible", fg="red")
        self.video_label.config(image="")
        self.vehicle_count_label.config(text="Vehicle Count: 0")
        self.signal_status_label.config(text="Signal: --")
        self.timer_label.config(text="Timer: --")
        if self.current_timer:
            self.root.after_cancel(self.current_timer)
        
        # --- Update Firebase on Stop ---
        if firebase_initialized:
            self.db_ref.update({'status': 'stopped'})

    def set_manual_green(self):
        self.manual_override = True
        self.signal_status_label.config(text="🟢 GREEN (Manual)", fg="lightblue")
        # --- Update Firebase on Manual Override ---
        if firebase_initialized:
            self.db_ref.update({'status': 'manual_green'})

    def set_manual_red(self):
        self.manual_override = True
        self.signal_status_label.config(text="🔴 RED (Manual)", fg="orange")
        # --- Update Firebase on Manual Override ---
        if firebase_initialized:
            self.db_ref.update({'status': 'manual_red'})

    def process_video(self):
        while self.running:
            ret, frame = self.capture.read()
            if not ret:
                continue

            frame = cv2.resize(frame, (640, 480))
            frame_rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)

            if not self.manual_override:
                frame_rgb, count = self.detect_vehicles_yolo(frame_rgb)
                self.vehicle_count_label.config(text=f"Vehicle Count: {count}")
                self.latest_vehicle_count = count

            img = Image.fromarray(frame_rgb)
            imgtk = ImageTk.PhotoImage(image=img)
            self.video_label.imgtk = imgtk
            self.video_label.configure(image=imgtk)
            time.sleep(0.03)

    def green_phase(self):
        if not self.running or self.manual_override:
            return
        self.signal_status_label.config(text="🟢 GREEN Light", fg="lightgreen")
        self.timer_remaining = DEFAULT_GREEN
        self.update_timer(self.check_extend_green)
        
        # --- Update Firebase for Green Phase ---
        if firebase_initialized:
            self.db_ref.update({'signal_status': 'green'})

    def check_extend_green(self):
        if not self.running or self.manual_override:
            return
        vehicle_count = self.latest_vehicle_count
        if vehicle_count > 7:
            extension = min(vehicle_count * 2, MAX_EXTENSION)
            self.timer_remaining = extension
            self.update_timer(self.red_phase)
        else:
            self.red_phase()

    def red_phase(self):
        if not self.running or self.manual_override:
            return
        self.signal_status_label.config(text="🔴 RED Light", fg="red")
        self.timer_remaining = DEFAULT_RED
        self.update_timer(self.green_phase)
        
        # --- Update Firebase for Red Phase ---
        if firebase_initialized:
            self.db_ref.update({'signal_status': 'red'})

    def update_timer(self, callback):
        if self.timer_remaining > 0 and self.running and not self.manual_override:
            self.timer_label.config(text=f"Timer: {self.timer_remaining} sec")
            self.timer_remaining -= 1
            self.current_timer = self.root.after(1000, self.update_timer, callback)
        else:
            self.timer_label.config(text="Timer: --")
            if callback and self.running and not self.manual_override:
                callback()

    def detect_vehicles_yolo(self, frame):
        results = self.model(frame)
        detections = results.pandas().xyxy[0]
        vehicles = detections[
            (detections['name'].isin(['car', 'motorbike', 'bus', 'truck'])) &
            (detections['confidence'] > 0.3)
        ]

        # --- Send Vehicle Count to Firebase ---
        count = len(vehicles)
        if firebase_initialized:
            self.db_ref.update({
                'vehicle_count': count,
                'timestamp': time.time()
            })

        for _, row in vehicles.iterrows():
            x1, y1, x2, y2 = map(int, [row['xmin'], row['ymin'], row['xmax'], row['ymax']])
            label = row['name']
            confidence = row['confidence']
            cv2.rectangle(frame, (x1, y1), (x2, y2), (0, 255, 0), 2)
            cv2.putText(frame, f"{label} {confidence:.2f}", (x1, y1 - 10),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 255, 0), 2)

        return frame, count

if __name__ == '__main__':
    root = tk.Tk()
    app = TrafficAIApp(root)
    root.mainloop()