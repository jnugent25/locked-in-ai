import logging
import os
import time

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

def trigger_punishment():
    """
    Triggers a punishment when the user is not focused.
    For now, this just plays a system beep on macOS and prints a warning.
    """
    logger.warning("🚨 DISTRACTION DETECTED! TRIGGERING PUNISHMENT! 🚨")
    
    # Play a standard macOS alert sound using the 'afplay' command
    # You can change the sound file path to another system sound if preferred.
  

if __name__ == "__main__":
    print("Testing punishment...")
    trigger_punishment()