import cv2
import logging

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

class WebcamCapture:
    def __init__(self, camera_index=0):
        self.camera_index = camera_index
        self.cap = None

    def start(self):
        """Initializes the webcam."""
        if self.cap is None:
            self.cap = cv2.VideoCapture(self.camera_index)
            if not self.cap.isOpened():
                logger.error(f"Failed to open webcam at index {self.camera_index}")
                raise RuntimeError(f"Could not open webcam {self.camera_index}")
            logger.info("Webcam initialized successfully.")
            self._configure_camera()

    def _configure_camera(self):
        """Disables Center Stage and zooms out to widest FOV via AVFoundation."""
        try:
            from AVFoundation import AVCaptureDevice

            # Disable Center Stage (auto-pan/zoom)
            AVCaptureDevice.setCenterStageControlMode_(1)
            AVCaptureDevice.setCenterStageEnabled_(False)
            logger.info("Center Stage disabled.")

            # Get the default video device and zoom all the way out
            device = AVCaptureDevice.defaultDeviceWithMediaType_("vide")
            if device:
                device.lockForConfiguration_(None)
                min_zoom = device.minAvailableVideoZoomFactor()
                device.setVideoZoomFactor_(min_zoom)
                device.unlockForConfiguration()
                logger.info(f"Camera zoom set to minimum ({min_zoom}x) via AVFoundation.")
            else:
                logger.warning("Could not get AVFoundation video device for zoom config.")
        except ImportError:
            logger.debug("AVFoundation not available — camera config skipped.")
            # Fallback: try OpenCV zoom property
            self.cap.set(cv2.CAP_PROP_ZOOM, 0)
            logger.info("Fallback: set cv2 CAP_PROP_ZOOM to 0.")
        except Exception as e:
            logger.warning(f"Could not configure camera via AVFoundation: {e}")
            self.cap.set(cv2.CAP_PROP_ZOOM, 0)

    def get_frame(self):
        """Reads a frame from the webcam. Returns None if failed."""
        if self.cap is None or not self.cap.isOpened():
            logger.warning("Webcam not started. Call start() first.")
            return None
        
        ret, frame = self.cap.read()
        if not ret:
            logger.warning("Failed to grab frame from webcam.")
            return None
            
        return frame

    def stop(self):
        """Releases the webcam."""
        if self.cap is not None:
            self.cap.release()
            self.cap = None
            logger.info("Webcam released.")

if __name__ == "__main__":
    # Simple test for the capture module
    capture = WebcamCapture()
    try:
        capture.start()
        print("Webcam started. Press 'q' to quit.")
        while True:
            frame = capture.get_frame()
            if frame is not None:
                cv2.imshow('Webcam Test', frame)
                
            if cv2.waitKey(1) & 0xFF == ord('q'):
                break
    finally:
        capture.stop()
        cv2.destroyAllWindows()
