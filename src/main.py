import time
import logging
import argparse
import cv2
import numpy as np
from capture import WebcamCapture
from analyzer import FocusAnalyzer
from punisher import trigger_punishment
from screen_monitor import ScreenMonitor
from session import SessionClient

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

# --- Configuration ---
CHECK_INTERVAL_SECONDS = 0.2
MAX_DISTRACTION_SECONDS = 5.0
RECORD_VIDEO = True
VIDEO_FILENAME = "focus_session.mp4"
SHOW_PREVIEW = True
SCREEN_MONITOR_ENABLED = True
# --- Score Tuning ---
SCORE_DECREASE_RATE = 5
SCORE_INCREASE_RATE = 5
STARTING_SCORE = 20
# --- Multiplayer ---
FRAME_SEND_INTERVAL = 0.5
FRAME_THUMBNAIL_SIZE = (320, 240)
FRAME_JPEG_QUALITY = 50
# ---------------------


def run_session(mode="solo", code=None, server_url="ws://localhost:8765"):
    """
    Run a focus monitoring session.
    mode: "solo", "create", or "join"
    code: room code (only needed for "join")
    server_url: WebSocket server URL for multiplayer
    """
    logger.info("Initializing Locked in AI...")

    # --- Session Setup ---
    session = None
    if mode in ("create", "join"):
        session = SessionClient(server_url=server_url)
        if mode == "create":
            room_code = session.create_room()
            print(f"\n  🔑 Room Code: {room_code}")
            print(f"  Waiting for opponent to join...\n")
            while not session.session_started:
                time.sleep(0.2)
            print("  ✅ Opponent joined! Starting session.\n")
        elif mode == "join":
            print(f"\n  Joining room {code.upper()}...")
            session.join_room(code)
            print("  ✅ Connected! Starting session.\n")

    cap = WebcamCapture()
    analyzer = FocusAnalyzer()
    screen_monitor = ScreenMonitor() if SCREEN_MONITOR_ENABLED else None

    try:
        cap.start()
        logger.info("Capture started. Warming up camera...")
        time.sleep(2)

        logger.info("--- Monitoring Started ---")

        video_writer = None
        last_check_time = 0
        last_frame_send_time = 0
        punishment_grace_until = 0
        focus_score = STARTING_SCORE
        peak_score = STARTING_SCORE

        last_analysis = {"focused": True, "reason": "Initializing..."}

        while True:
            frame = cap.get_frame()
            if frame is None:
                logger.warning("No frame grabbed, skipping check.")
                time.sleep(0.1)
                continue

            current_time = time.time()

            # Periodically run the AI analysis
            if current_time > punishment_grace_until and (current_time - last_check_time >= CHECK_INTERVAL_SECONDS):
                last_check_time = current_time
                analysis_result = analyzer.analyze(frame)
                last_analysis = analysis_result

                # Screen monitor check
                screen_distracting = False
                if screen_monitor:
                    screen_result = screen_monitor.check()
                    last_analysis["screen"] = screen_result
                    if screen_result["is_distracting"]:
                        screen_distracting = True

                webcam_focused = analysis_result["focused"]

                if webcam_focused and not screen_distracting:
                    focus_score += SCORE_INCREASE_RATE
                    peak_score = max(peak_score, focus_score)
                    logger.info(f"Focused. Score: {focus_score}")
                else:
                    focus_score = max(0, focus_score - SCORE_DECREASE_RATE)
                    reasons = []
                    if not webcam_focused:
                        reasons.append(analysis_result.get("reason", "Unknown"))
                    if screen_distracting:
                        matched = screen_result.get("matched_keyword", screen_result["app_name"])
                        reasons.append(f"Screen: {matched}")
                        last_analysis["reason"] = ", ".join(reasons)
                    reason = ", ".join(reasons)
                    logger.warning(f"Distracted: {reason}. Score: {focus_score}")

                    if focus_score <= 0:
                        logger.error(f"Focus score hit 0!")
                        # trigger_punishment()  # Punishment disabled for now
                        focus_score = STARTING_SCORE

                # Send score to session
                if session and session.session_started:
                    session.send_score(focus_score, webcam_focused and not screen_distracting)

            # Send frame to opponent periodically
            if session and session.session_started:
                if current_time - last_frame_send_time >= FRAME_SEND_INTERVAL:
                    last_frame_send_time = current_time
                    thumb = cv2.resize(frame, FRAME_THUMBNAIL_SIZE)
                    _, jpeg = cv2.imencode('.jpg', thumb, [cv2.IMWRITE_JPEG_QUALITY, FRAME_JPEG_QUALITY])
                    session.send_frame(jpeg.tobytes())

            if RECORD_VIDEO or SHOW_PREVIEW:
                # 1. Overlay Distraction Status
                color = (0, 255, 0) if last_analysis.get("focused") else (0, 0, 255)
                text = f"{'FOCUSED' if last_analysis.get('focused') else 'DISTRACTED'}"
                cv2.putText(frame, text, (20, 35), cv2.FONT_HERSHEY_SIMPLEX, 0.7, color, 2)

                # 2. Overlay Analysis Reason (smaller text)
                reason_text = last_analysis.get("reason", "")
                cv2.putText(frame, reason_text, (20, 60), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (200, 200, 200), 1)

                # 3. Focus Score Bar (scales to peak score)
                bar_max_width = 200
                cv2.rectangle(frame, (20, 80), (20 + bar_max_width, 95), (50, 50, 50), -1)
                display_peak = max(peak_score, 1)
                score_width = int((focus_score / display_peak) * bar_max_width)
                score_width = max(0, min(score_width, bar_max_width))
                bar_color = (0, 255, 0) if focus_score > peak_score * 0.5 else (0, 165, 255) if focus_score > peak_score * 0.2 else (0, 0, 255)
                cv2.rectangle(frame, (20, 80), (20 + score_width, 95), bar_color, -1)
                cv2.putText(frame, f"YOU: {focus_score}", (20, 115), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 1)

                # 4. Screen monitor status
                screen_info = last_analysis.get("screen")
                if screen_info:
                    s_class = screen_info["classification"].upper()
                    s_app = screen_info["app_name"]
                    s_color = (0, 255, 0) if s_class == "PRODUCTIVE" else (0, 0, 255) if s_class == "DISTRACTING" else (180, 180, 180)
                    screen_text = f"SCREEN: {s_app} ({s_class})"
                    cv2.putText(frame, screen_text, (20, 140), cv2.FONT_HERSHEY_SIMPLEX, 0.5, s_color, 1)

                # 5. Pose angles + gaze
                if "pitch" in last_analysis:
                    angle_text = f"P: {last_analysis['pitch']:.0f} Y: {last_analysis['yaw']:.0f}"
                    cv2.putText(frame, angle_text, (frame.shape[1] - 130, 35), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 255, 255), 1)
                if "gaze_h" in last_analysis:
                    gaze_text = f"Gaze H:{last_analysis['gaze_h']:.2f} V:{last_analysis['gaze_v']:.2f}"
                    cv2.putText(frame, gaze_text, (frame.shape[1] - 200, 55), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 255, 255), 1)

                # 6. Opponent overlay (multiplayer)
                if session and session.session_started:
                    opp_score, opp_focused, opp_disconnected = session.get_opponent_state()

                    if opp_disconnected:
                        cv2.putText(frame, "OPPONENT DISCONNECTED", (20, 170),
                                    cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 0, 255), 2)
                    else:
                        opp_color = (255, 200, 0) if opp_focused else (0, 0, 255)
                        cv2.putText(frame, f"OPP: {opp_score}", (20, 170),
                                    cv2.FONT_HERSHEY_SIMPLEX, 0.6, opp_color, 1)
                        opp_bar_peak = max(opp_score, peak_score, 1)
                        opp_width = int((opp_score / opp_bar_peak) * bar_max_width)
                        opp_width = max(0, min(opp_width, bar_max_width))
                        cv2.rectangle(frame, (20, 175), (20 + bar_max_width, 190), (50, 50, 50), -1)
                        cv2.rectangle(frame, (20, 175), (20 + opp_width, 190), opp_color, -1)

                        if focus_score > opp_score:
                            cv2.putText(frame, "WINNING!", (20 + bar_max_width + 10, 115),
                                        cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 255, 0), 1)
                        elif opp_score > focus_score:
                            cv2.putText(frame, "LOSING!", (20 + bar_max_width + 10, 115),
                                        cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 0, 255), 1)
                        else:
                            cv2.putText(frame, "TIED", (20 + bar_max_width + 10, 115),
                                        cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 255, 0), 1)

                    # Opponent webcam thumbnail (bottom-right corner)
                    opp_frame_data = session.get_opponent_frame()
                    if opp_frame_data is not None:
                        opp_arr = np.frombuffer(opp_frame_data, dtype=np.uint8)
                        opp_img = cv2.imdecode(opp_arr, cv2.IMREAD_COLOR)
                        if opp_img is not None:
                            pip_h, pip_w = 240, 320
                            opp_pip = cv2.resize(opp_img, (pip_w, pip_h))
                            fh, fw = frame.shape[:2]
                            y_start = fh - pip_h - 10
                            x_start = fw - pip_w - 10
                            border_color = (0, 255, 0) if opp_focused else (0, 0, 255)
                            cv2.rectangle(frame, (x_start - 2, y_start - 2),
                                          (x_start + pip_w + 2, y_start + pip_h + 2),
                                          border_color, 2)
                            frame[y_start:y_start + pip_h, x_start:x_start + pip_w] = opp_pip

            if RECORD_VIDEO:
                if video_writer is None:
                    h, w = frame.shape[:2]
                    video_writer = cv2.VideoWriter(VIDEO_FILENAME, cv2.VideoWriter_fourcc(*'mp4v'), 15.0, (w, h))
                video_writer.write(frame)

            if SHOW_PREVIEW:
                cv2.imshow('Locked In AI', frame)
                if cv2.waitKey(1) & 0xFF == ord('q'):
                    logger.info("User pressed 'q' to quit.")
                    break
            else:
                time.sleep(0.01)

    except KeyboardInterrupt:
        logger.info("\nMonitoring stopped by user.")
    except Exception as e:
        logger.error(f"An error occurred: {e}")
    finally:
        if session:
            session.disconnect()
        if 'video_writer' in locals() and video_writer is not None:
            video_writer.release()
            logger.info(f"Session video saved to {VIDEO_FILENAME}")
        cap.stop()
        cv2.destroyAllWindows()
        logger.info("Locked in AI shut down.")


def parse_args():
    parser = argparse.ArgumentParser(description="Locked In AI — Focus Monitor")
    parser.add_argument('--session', nargs='*', default=None,
                        help='Multiplayer session: "create" or "join CODE"')
    parser.add_argument('--server', type=str, default='ws://localhost:8765',
                        help='WebSocket server URL')
    return parser.parse_args()


def main():
    args = parse_args()

    if args.session is not None:
        if len(args.session) == 0 or args.session[0] == 'create':
            run_session(mode="create", server_url=args.server)
        elif args.session[0] == 'join' and len(args.session) > 1:
            run_session(mode="join", code=args.session[1], server_url=args.server)
        else:
            print("Usage: --session create  OR  --session join CODE")
    else:
        run_session(mode="solo")


if __name__ == "__main__":
    main()
