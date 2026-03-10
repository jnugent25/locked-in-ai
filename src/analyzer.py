import cv2
import mediapipe as mp
from mediapipe.tasks import python
from mediapipe.tasks.python import vision
import numpy as np
import time

class FocusAnalyzer:
    def __init__(self, face_model_path='face_landmarker.task', object_model_path='efficientdet_lite4.tflite'):
        # Face Landmarker Initialization
        face_base_options = python.BaseOptions(model_asset_path=face_model_path)
        face_options = vision.FaceLandmarkerOptions(
            base_options=face_base_options,
            output_face_blendshapes=False,
            output_facial_transformation_matrixes=True,
            num_faces=1
        )
        self.face_detector = vision.FaceLandmarker.create_from_options(face_options)
        
        # Object Detector Initialization
        object_base_options = python.BaseOptions(model_asset_path=object_model_path)
        # We only need to check for a phone, and we want high confidence to avoid false positives
        object_options = vision.ObjectDetectorOptions(
            base_options=object_base_options,
            score_threshold=0.5,
            category_allowlist=['cell phone']
        )
        self.object_detector = vision.ObjectDetector.create_from_options(object_options)

    def _estimate_gaze(self, landmarks, img_w, img_h):
        """
        Estimates eye gaze direction from iris landmarks.
        Returns (horizontal_ratio, vertical_ratio) where:
          - horizontal: 0.0 = far left, 0.5 = center, 1.0 = far right
          - vertical:   0.0 = looking up, 0.5 = center, 1.0 = looking down
        """
        # Key landmark indices for eye gaze
        # Left eye corners: 33 (inner), 133 (outer), 159 (top), 145 (bottom)
        # Right eye corners: 362 (inner), 263 (outer), 386 (top), 374 (bottom)
        # Left iris center: 468
        # Right iris center: 473

        def get_point(idx):
            lm = landmarks[idx]
            return np.array([lm.x * img_w, lm.y * img_h])

        # Left eye gaze
        l_inner = get_point(33)
        l_outer = get_point(133)
        l_top = get_point(159)
        l_bottom = get_point(145)
        l_iris = get_point(468)

        # Right eye gaze
        r_inner = get_point(362)
        r_outer = get_point(263)
        r_top = get_point(386)
        r_bottom = get_point(374)
        r_iris = get_point(473)

        # Horizontal ratio: how far the iris is between inner and outer corners
        def h_ratio(iris, inner, outer):
            eye_width = np.linalg.norm(outer - inner)
            if eye_width < 1:
                return 0.5
            return np.dot(iris - inner, outer - inner) / (eye_width ** 2)

        # Vertical ratio: how far the iris is between top and bottom
        def v_ratio(iris, top, bottom):
            eye_height = np.linalg.norm(bottom - top)
            if eye_height < 1:
                return 0.5
            return np.dot(iris - top, bottom - top) / (eye_height ** 2)

        l_h = h_ratio(l_iris, l_inner, l_outer)
        r_h = h_ratio(r_iris, r_inner, r_outer)
        l_v = v_ratio(l_iris, l_top, l_bottom)
        r_v = v_ratio(r_iris, r_top, r_bottom)

        # Average both eyes
        avg_h = (l_h + r_h) / 2.0
        avg_v = (l_v + r_v) / 2.0

        return avg_h, avg_v

    def analyze(self, frame):
        """
        Analyzes a single frame and determines if the user is focused.
        Uses head pose AND eye gaze for distraction detection.
        Returns a dictionary with status, angles, gaze, and boolean focused flag.
        """
        if frame is None:
             return {"status": "no_frame", "focused": False}

        # Convert to RGB and then to Mediapipe Image format
        rgb_frame = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        mp_image = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb_frame)
        
        is_focused = True
        reasons = []
        
        # --- 1. Object Detection (Check for phone) ---
        object_result = self.object_detector.detect(mp_image)
        phone_detected = False
        
        for detection in object_result.detections:
            for category in detection.categories:
                if category.category_name == 'cell phone':
                    phone_detected = True
                    # Let's draw a bounding box around the phone for the video recording!
                    bbox = detection.bounding_box
                    start_point = (int(bbox.origin_x), int(bbox.origin_y))
                    end_point = (int(bbox.origin_x + bbox.width), int(bbox.origin_y + bbox.height))
                    cv2.rectangle(frame, start_point, end_point, (0, 0, 255), 3)
                    cv2.putText(frame, 'PHONE', (start_point[0], start_point[1] - 10), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 0, 255), 2)
                    break
        
        if phone_detected:
            is_focused = False
            reasons.append("Phone detected in frame")

        # --- 2. Face Detection (Check head pose) ---
        face_result = self.face_detector.detect(mp_image)
        
        # We must return defaults if no face is detected
        pitch, yaw, roll = 0.0, 0.0, 0.0
        
        # Check if a face is detected
        if not face_result.face_landmarks:
             is_focused = False
             reasons.append("No face detected")
             return {
                 "status": "analyzed", 
                 "focused": is_focused,
                 "reason": ", ".join(reasons)
             }

        # Draw all face landmarks on the frame
        landmarks = face_result.face_landmarks[0]
        img_h, img_w = frame.shape[:2]
        for i, lm in enumerate(landmarks):
            x = int(lm.x * img_w)
            y = int(lm.y * img_h)
            if i >= 468:  # Iris landmarks — highlight in cyan
                cv2.circle(frame, (x, y), 2, (255, 255, 0), -1)
            else:
                cv2.circle(frame, (x, y), 1, (0, 255, 0), -1)
             
        # Use facial transformation matrix for pose estimation!
        transform_matrix = face_result.facial_transformation_matrixes[0]
        
        # Extract rotation matrix (upper left 3x3)
        rotation_matrix = transform_matrix[:3, :3]
        
        # Decompose rotation matrix into euler angles (pitch, yaw, roll)
        angles, _, _, _, _, _ = cv2.RQDecomp3x3(rotation_matrix)
        
        # Convert to appropriate pitch, yaw, roll logic based on camera
        pitch = angles[0]
        yaw = angles[1]
        roll = angles[2]
        
        # Focus thresholds (These might need tuning based on the tasks API output)
        PITCH_THRESH_DOWN = -30.0 # Relaxed: normal typing posture is around -10 to -15
        PITCH_THRESH_UP   = 8.0  # More margin for looking up
        YAW_THRESH_LEFT   = 25.0  # More margin for looking left
        YAW_THRESH_RIGHT  = -25.0 # More margin for looking right
        
        if pitch < PITCH_THRESH_DOWN:
            is_focused = False
            reasons.append("Looking down")
        elif pitch > PITCH_THRESH_UP:
             is_focused = False
             reasons.append("Looking up")
             
        if yaw > YAW_THRESH_LEFT or yaw < YAW_THRESH_RIGHT:
            is_focused = False
            reasons.append("Looking away")

        # --- 3. Eye Gaze Detection ---
        gaze_h, gaze_v = 0.5, 0.5
        landmarks = face_result.face_landmarks[0]
        img_h, img_w = frame.shape[:2]

        # Only check gaze if we have enough landmarks (iris landmarks are 468+)
        if len(landmarks) > 473:
            gaze_h, gaze_v = self._estimate_gaze(landmarks, img_w, img_h)

            GAZE_H_MIN = 0.25  # Looking too far to one side
            GAZE_H_MAX = 0.75
            GAZE_V_MAX = 0.75  # Looking too far down with eyes

            if gaze_h < GAZE_H_MIN or gaze_h > GAZE_H_MAX:
                is_focused = False
                reasons.append("Eyes looking sideways")
            if gaze_v > GAZE_V_MAX:
                is_focused = False
                reasons.append("Eyes looking down")

        return {
            "status": "analyzed",
            "focused": is_focused,
            "pitch": pitch,
            "yaw": yaw,
            "roll": roll,
            "gaze_h": gaze_h,
            "gaze_v": gaze_v,
            "reason": ", ".join(reasons) if not is_focused else "Focused"
        }

if __name__ == "__main__":
    from capture import WebcamCapture
    
    cap = WebcamCapture()
    analyzer = FocusAnalyzer()
    
    cap.start()
    print("Testing Analyzer. Press 'q' to quit.")
    
    while True:
        frame = cap.get_frame()
        if frame is not None:
             result = analyzer.analyze(frame)
             
             # Overlay text for debugging
             color = (0, 255, 0) if result.get("focused") else (0, 0, 255)
             text = f"{'FOCUSED' if result.get('focused') else 'DISTRACTED'} ({result.get('reason', '')})"
             
             cv2.putText(frame, text, (20, 40), cv2.FONT_HERSHEY_SIMPLEX, 0.8, color, 2)
             
             if "pitch" in result:
                 angle_text = f"P: {result['pitch']:.1f} Y: {result['yaw']:.1f} R: {result['roll']:.1f}"
                 cv2.putText(frame, angle_text, (20, 80), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 1)
                 
             cv2.imshow('Analyzer Test', frame)
        
        if cv2.waitKey(1) & 0xFF == ord('q'):
             break
             
    cap.stop()
    cv2.destroyAllWindows()
