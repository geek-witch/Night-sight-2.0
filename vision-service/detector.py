import os
import cv2
import datetime
from ultralytics import YOLO

class PersonDetector:
    def __init__(self, model_name="yolov8n.pt", confidence_threshold=0.3):
        """
        Initialize the YOLOv8 model for person (Class 0) detection.
        """
        self.model_name = model_name
        self.confidence_threshold = confidence_threshold
        
        # Ensure model directory exists
        models_dir = os.path.join(os.path.dirname(__file__), "models")
        os.makedirs(models_dir, exist_ok=True)
        
        model_path = os.path.join(models_dir, model_name)
        
        print(f"[Detector] Loading YOLOv8 model: {model_name}...")
        # Load from local models/ cache first, otherwise let ultralytics download it
        try:
            if os.path.exists(model_path):
                self.model = YOLO(model_path)
            else:
                # Download via ultralytics (requires internet, ~6MB for yolov8n)
                self.model = YOLO(model_name)
                # Save to models/ folder for future use
                try:
                    import shutil
                    downloaded = self.model.ckpt_path
                    if downloaded and os.path.exists(downloaded):
                        shutil.copy2(downloaded, model_path)
                        print(f"[Detector] Model cached to: {model_path}")
                except Exception:
                    pass  # caching is optional
        except Exception as e:
            print(f"[Detector] Failed to load {model_name}: {e}. Falling back to yolov8n.pt...")
            self.model = YOLO("yolov8n.pt")

    def detect_and_draw(self, frame, timestamp_str=None):
        """
        Detect persons (class 0) in the frame and draw bounding boxes, labels, and timestamps.
        """
        # Run inference (size 640x640 is standard)
        results = self.model(frame, imgsz=640, verbose=False)
        
        person_count = 0
        detections = []
        
        # Parse results
        for r in results:
            boxes = r.boxes
            for box in boxes:
                # Class ID (0 is 'person' in COCO dataset)
                cls_id = int(box.cls[0].item())
                if cls_id != 0:
                    continue  # Ignore anything that is not a person
                
                # Confidence score
                conf = float(box.conf[0].item())
                if conf < self.confidence_threshold:
                    continue  # Ignore low-confidence detections
                
                # Bounding box coordinates
                xyxy = box.xyxy[0].tolist()
                x1, y1, x2, y2 = [int(val) for val in xyxy]
                
                person_count += 1
                detections.append({
                    "box": [x1, y1, x2, y2],
                    "confidence": conf
                })
                
                # Draw high-contrast bounding box (neon green for visibility in night footage)
                color = (0, 255, 127)  # Bright Spring Green in BGR
                cv2.rectangle(frame, (x1, y1), (x2, y2), color, 2)
                
                # Draw label background
                label = f"Person: {conf:.1%}"
                (w, h), _ = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX, 0.5, 1)
                cv2.rectangle(frame, (x1, y1 - h - 10), (x1 + w + 10, y1), color, -1)
                
                # Draw label text (black on neon green background)
                cv2.putText(
                    frame, 
                    label, 
                    (x1 + 5, y1 - 5), 
                    cv2.FONT_HERSHEY_SIMPLEX, 
                    0.5, 
                    (0, 0, 0), 
                    1, 
                    cv2.LINE_AA
                )

        # Draw real-time Timestamp and Metadata Overlay
        if timestamp_str is None:
            timestamp_str = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            
        overlay_color = (0, 0, 0)
        text_color = (0, 255, 255)  # Yellow
        
        # Dynamic top status banner
        banner_text = f"AI SURVEILLANCE | SYSTEM ACTIVE | INTRUDERS: {person_count} | {timestamp_str}"
        (w, h), _ = cv2.getTextSize(banner_text, cv2.FONT_HERSHEY_SIMPLEX, 0.5, 1)
        
        # Semi-transparent background banner
        overlay = frame.copy()
        cv2.rectangle(overlay, (0, 0), (frame.shape[1], h + 15), overlay_color, -1)
        cv2.addWeighted(overlay, 0.6, frame, 0.4, 0, frame)
        
        # Banner Text
        cv2.putText(
            frame,
            banner_text,
            (15, h + 7),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.5,
            text_color,
            1,
            cv2.LINE_AA
        )
        
        return frame, person_count, detections
