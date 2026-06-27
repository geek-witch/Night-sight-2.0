Night Sight 2.0
---
An AI-powered full-stack surveillance dashboard that enhances dark/night-time CCTV footage and detects human intruders in real time using YOLOv8.
The UI uses a cyberpunk tech aesthetic — deep navy/black background, cyan neon accents (`#00f5ff`), and three custom fonts:
Orbitron — headings and titles (futuristic display font)
Rajdhani — body/UI text (clean tech sans-serif)
Share Tech Mono — terminal logs, labels, data readouts (monospace)
How It Works — AI Explained
Night Sight 2.0 is AI-powered in two specific ways:
1. YOLOv8 Neural Network (Real AI Detection)
YOLOv8 is a Convolutional Neural Network (CNN) trained on the COCO dataset (80 object classes, 330k images). When you upload a video, the Python service runs YOLOv8 inference on each frame. The model:
Divides each 640×640 frame into a grid
Predicts bounding boxes, objectness scores, and class probabilities simultaneously
Filters results to Class 0 only (Person) above your confidence threshold
Draws neon bounding boxes with confidence percentages on detected humans
The model is pre-trained — downloaded automatically (~6MB) from Ultralytics servers on first run. No training required on your device.
2. OpenCV Computer Vision Pipeline (Enhancement AI)
Before YOLOv8 sees each frame, it passes through a 4-stage enhancement pipeline:
Bilateral Denoising — removes dark sensor noise while preserving edges
CLAHE (Contrast Limited Adaptive Histogram Equalization) — boosts local contrast on the LAB color space L-channel, making dim objects visible without over-exposing bright areas
Gamma Correction — a Lookup Table (LUT) maps dark pixel values non-linearly to brighter output values, lifting shadows
Alpha/Beta Scaling — final brightness (β) and contrast (α) adjustment
This pipeline makes footage that YOLOv8 would miss in pure darkness detectable, directly improving detection accuracy.
---
Architecture
```
Browser (React UI)
      ↕  upload / results
Node.js Server (Express + Multer)
      ↕  forwards to Python if running
Python Microservice (FastAPI + OpenCV + YOLOv8)
```
---
Project Structure
```
night-sight-2/
├── src/
│   ├── App.tsx          # React dashboard + browser fallback CV engine
│   ├── main.tsx         # React entry point
│   └── index.css        # Tailwind + custom fonts + theme variables
│
├── vision-service/
│   ├── app.py           # FastAPI server, frame pipeline controller
│   ├── detector.py      # YOLOv8 person detection + bounding box overlay
│   ├── enhancer.py      # OpenCV low-light enhancement pipeline
│   ├── models/          # YOLOv8 weights cached here after first download
│   ├── venv/            # Python virtual environment
│   └── start.bat        # Windows one-click launcher
│
├── server/
│   ├── uploads/         # Temporary uploaded videos
│   └── outputs/         # Processed enhanced output videos
│
├── assets/
│   └── logo.png         # App logo (browser tab favicon)
│
├── server.ts            # Node.js Express server
├── vite.config.ts       # Vite config (publicDir: assets)
├── package.json         # Node dependencies
└── README.md            # This file
```
---
Setup & Running
Prerequisites
Node.js v18+
Python 3.9–3.14
Internet connection (YOLOv8 model ~6MB downloads on first run)
Step 1 — Node dependencies
```bash
npm install
```
Step 2 — Python virtual environment
```bash
cd vision-service
python -m venv venv
```
Activate:
```bash
# Windows
.\venv\Scripts\activate

# macOS/Linux
source venv/bin/activate
```
Install packages:
```bash
pip install fastapi uvicorn[standard] opencv-python-headless numpy
pip install torch torchvision --index-url https://download.pytorch.org/whl/cpu
pip install ultralytics
```
Step 3 — Start both services
Terminal 1:
```bash
npm run dev
```
Opens at `http://localhost:3000`
Terminal 2:
```bash
# Windows shortcut:
vision-service\start.bat

# Manual:
vision-service\venv\Scripts\python.exe vision-service\app.py
```
Runs at `http://localhost:8000`
---
Processing Speed Tips
Set Frame Decimator to 2 or 3 — YOLOv8 skips intermediate frames (big speedup, minimal quality loss)
Use yolov8n.pt (Nano) — fastest model, good enough for most CCTV footage
A 5-second 24fps video processes in ~15–40 seconds on CPU
---
Fallback Mode
If the Python service is not running, the system switches to a browser-based fallback using:
Canvas pixel LUT for gamma/contrast/brightness
Motion-difference detection for rough human tracking (no real neural network)
---
API Reference
Method	Endpoint	Description
POST	`/api/upload`	Upload video file
POST	`/api/process`	Trigger processing (Python or browser fallback)
POST	`/api/process-completed`	Save browser-processed video
GET	`/api/download/:filename`	Download output video
GET	`/outputs/:filename`	Stream output video
GET	`/health` (Python)	Python service health check
POST	`/process` (Python)	Python processing endpoint
