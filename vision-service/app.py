import os
import time
import datetime
import json
import subprocess
import shutil
import sys

import cv2
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from enhancer import LowLightEnhancer
from detector import PersonDetector

app = FastAPI(title="Night Sight 2.0 Vision Service")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

class ProcessRequest(BaseModel):
    filename: str
    settings: dict = {}

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
UPLOADS_DIR = os.path.join(BASE_DIR, "server", "uploads")
OUTPUTS_DIR = os.path.join(BASE_DIR, "server", "outputs")

@app.get("/health")
def health_check():
    return {"status": "online", "timestamp": str(datetime.datetime.now())}


def sse_event(data: dict) -> str:
    """Format a dict as an SSE data line."""
    return f"data: {json.dumps(data)}\n\n"


@app.post("/process")
def process_video(request: ProcessRequest):
    """
    Streams Server-Sent Events (SSE) back to the Node proxy while processing.
    Each event is a JSON object with a 'type' field:
      - progress  : {type, frame, total, percent, persons, elapsed}
      - log       : {type, level, text}
      - done      : {type, success, filename, path, stats}
      - error     : {type, detail}
    """
    filename = request.filename
    settings = request.settings

    def generate():
        input_path = os.path.join(UPLOADS_DIR, filename)
        if not os.path.exists(input_path):
            yield sse_event({"type": "error", "detail": f"File not found: {filename}"})
            return

        output_filename = f"enhanced-{filename}"
        # Always output as .mp4
        output_filename = os.path.splitext(output_filename)[0] + ".mp4"
        output_path = os.path.join(OUTPUTS_DIR, output_filename)
        tmp_avi = os.path.splitext(output_path)[0] + "_tmp.avi"

        # Settings
        clip_limit      = float(settings.get("clipLimit", 2.0))
        tile_grid_size  = int(settings.get("tileGridSize", 8))
        gamma           = float(settings.get("gamma", 1.5))
        denoise_strength= int(settings.get("denoiseStrength", 0))  # disabled by default for speed
        brightness      = int(settings.get("brightness", 10))
        contrast        = float(settings.get("contrast", 1.1))
        conf_thresh     = float(settings.get("confidenceThreshold", 0.3))
        model_name      = settings.get("modelName", "yolov8n.pt")
        frame_skip      = max(1, int(settings.get("frameSkip", 2)))

        yield sse_event({"type": "log", "level": "info", "text": f"Initializing enhancement pipeline..."})

        enhancer = LowLightEnhancer(
            clip_limit=clip_limit,
            tile_grid_size=(tile_grid_size, tile_grid_size),
            gamma=gamma,
            denoise_strength=denoise_strength,
            brightness=brightness,
            contrast=contrast
        )

        yield sse_event({"type": "log", "level": "info", "text": f"Loading YOLOv8 model: {model_name}..."})
        detector = PersonDetector(model_name=model_name, confidence_threshold=conf_thresh)
        yield sse_event({"type": "log", "level": "success", "text": f"YOLOv8 model ready."})

        cap = cv2.VideoCapture(input_path)
        if not cap.isOpened():
            yield sse_event({"type": "error", "detail": "Failed to open video file."})
            return

        fps = cap.get(cv2.CAP_PROP_FPS)
        if fps <= 0 or fps > 120:
            fps = 24.0
        total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        process_w, process_h = 640, 640

        yield sse_event({"type": "log", "level": "info",
                         "text": f"Video opened: {total_frames} frames @ {fps:.1f}fps. Frame skip: {frame_skip}x"})

        # Use MJPG AVI as intermediate (always works without codec issues)
        fourcc = cv2.VideoWriter_fourcc(*'MJPG')
        out = cv2.VideoWriter(tmp_avi, fourcc, fps, (process_w, process_h))
        if not out.isOpened():
            cap.release()
            yield sse_event({"type": "error", "detail": "Failed to open video writer."})
            return

        frame_count = 0
        total_persons = 0
        max_conf = 0.0
        detections_timeline = []
        last_detections = []
        last_person_count = 0
        start_time = time.time()

        yield sse_event({"type": "log", "level": "info", "text": "Processing frames..."})

        while cap.isOpened():
            ret, frame = cap.read()
            if not ret:
                break

            frame_count += 1
            is_skip = (frame_count % frame_skip != 0)
            frame_resized = cv2.resize(frame, (process_w, process_h))
            enhanced = enhancer.enhance(frame_resized)

            ts = (datetime.datetime.now() - datetime.timedelta(
                seconds=(total_frames - frame_count) / fps
            )).strftime("%Y-%m-%d %H:%M:%S")

            if not is_skip:
                final, persons, dets = detector.detect_and_draw(enhanced, ts)
                if persons > 0:
                    total_persons += persons
                    for d in dets:
                        if d["confidence"] > max_conf:
                            max_conf = d["confidence"]
                    detections_timeline.append({
                        "frame": frame_count,
                        "timestamp": ts,
                        "person_count": persons,
                        "max_confidence": round(max_conf, 2)
                    })
                last_detections = dets
                last_person_count = persons
            else:
                final = enhanced.copy()
                for d in last_detections:
                    x1, y1, x2, y2 = d["box"]
                    conf = d["confidence"]
                    color = (0, 255, 127)
                    cv2.rectangle(final, (x1, y1), (x2, y2), color, 2)
                    label = f"Person: {conf:.1%}"
                    (tw, th), _ = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX, 0.5, 1)
                    cv2.rectangle(final, (x1, y1 - th - 10), (x1 + tw + 10, y1), color, -1)
                    cv2.putText(final, label, (x1 + 5, y1 - 5), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 0, 0), 1, cv2.LINE_AA)

                banner = f"NIGHT SIGHT 2.0 | INTRUDERS: {last_person_count} | {ts}"
                (tw, th), _ = cv2.getTextSize(banner, cv2.FONT_HERSHEY_SIMPLEX, 0.5, 1)
                overlay = final.copy()
                cv2.rectangle(overlay, (0, 0), (final.shape[1], th + 15), (0, 0, 0), -1)
                cv2.addWeighted(overlay, 0.6, final, 0.4, 0, final)
                cv2.putText(final, banner, (15, th + 7), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 255, 255), 1, cv2.LINE_AA)

            out.write(final)

            # Send progress every 10 frames
            if frame_count % 10 == 0 or frame_count == total_frames:
                elapsed = round(time.time() - start_time, 1)
                pct = min(90, round((frame_count / max(total_frames, 1)) * 90))
                yield sse_event({
                    "type": "progress",
                    "frame": frame_count,
                    "total": total_frames,
                    "percent": pct,
                    "persons": last_person_count,
                    "elapsed": elapsed
                })

        cap.release()
        out.release()

        yield sse_event({"type": "log", "level": "info", "text": "Encoding to H.264 MP4 for browser playback..."})
        yield sse_event({"type": "progress", "frame": total_frames, "total": total_frames,
                         "percent": 92, "persons": 0, "elapsed": round(time.time() - start_time, 1)})

        # Re-encode to H.264 with bundled ffmpeg
        encode_ok = False
        try:
            import imageio_ffmpeg
            ffmpeg_exe = imageio_ffmpeg.get_ffmpeg_exe()
            result = subprocess.run([
                ffmpeg_exe, '-y',
                '-i', tmp_avi,
                '-c:v', 'libx264',
                '-preset', 'ultrafast',   # fastest possible encode
                '-crf', '26',
                '-pix_fmt', 'yuv420p',
                '-movflags', '+faststart',
                '-an',
                output_path
            ], capture_output=True, text=True, timeout=300)
            encode_ok = result.returncode == 0
            if not encode_ok:
                yield sse_event({"type": "log", "level": "warn",
                                 "text": f"FFmpeg warning: {result.stderr[-200:]}"})
        except Exception as e:
            yield sse_event({"type": "log", "level": "warn", "text": f"FFmpeg failed: {e}"})

        if not encode_ok:
            # Fallback: serve the MJPG AVI directly renamed as mp4
            shutil.copy2(tmp_avi, output_path)
            yield sse_event({"type": "log", "level": "warn",
                             "text": "Serving raw AVI (may not play in all browsers but is downloadable)."})

        if os.path.exists(tmp_avi):
            os.remove(tmp_avi)

        duration = round(time.time() - start_time, 2)
        yield sse_event({"type": "progress", "frame": total_frames, "total": total_frames,
                         "percent": 100, "persons": 0, "elapsed": duration})
        yield sse_event({"type": "log", "level": "success",
                         "text": f"Done in {duration}s. Output: {output_filename}"})
        yield sse_event({
            "type": "done",
            "success": True,
            "mode": "python-native",
            "filename": output_filename,
            "path": f"/outputs/{output_filename}",
            "stats": {
                "total_frames": frame_count,
                "duration_sec": duration,
                "max_confidence": round(max_conf, 2),
                "total_persons_detected": total_persons,
                "detections_timeline": detections_timeline
            }
        })

    return StreamingResponse(generate(), media_type="text/event-stream")


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
