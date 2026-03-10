import asyncio
import json
import logging
import random
import string
import os
import websockets

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

# Room storage: code -> {"players": [ws1, ws2], "state": {}}
rooms = {}


def generate_code(length=4):
    """Generate a random room code."""
    return ''.join(random.choices(string.ascii_uppercase, k=length))


async def handler(websocket):
    """Handle a single WebSocket connection."""
    room_code = None
    player_index = None

    try:
        async for raw_message in websocket:
            try:
                msg = json.loads(raw_message)
            except json.JSONDecodeError:
                await websocket.send(json.dumps({"type": "error", "message": "Invalid JSON"}))
                continue

            msg_type = msg.get("type")

            if msg_type == "create":
                # Create a new room
                code = generate_code()
                while code in rooms:
                    code = generate_code()
                rooms[code] = {"players": [websocket, None]}
                room_code = code
                player_index = 0
                await websocket.send(json.dumps({
                    "type": "room_created",
                    "code": code
                }))
                logger.info(f"Room {code} created. Waiting for opponent...")

            elif msg_type == "join":
                code = msg.get("code", "").upper()
                if code not in rooms:
                    await websocket.send(json.dumps({
                        "type": "error",
                        "message": f"Room '{code}' not found"
                    }))
                    continue

                room = rooms[code]
                if room["players"][1] is not None:
                    await websocket.send(json.dumps({
                        "type": "error",
                        "message": "Room is full"
                    }))
                    continue

                room["players"][1] = websocket
                room_code = code
                player_index = 1

                # Notify both players the session is starting
                for i, ws in enumerate(room["players"]):
                    if ws:
                        await ws.send(json.dumps({
                            "type": "session_start",
                            "player_index": i
                        }))
                logger.info(f"Room {code} is full. Session started!")

            elif msg_type == "score":
                # Relay score to the opponent
                if room_code and room_code in rooms:
                    room = rooms[room_code]
                    opponent_index = 1 - player_index
                    opponent_ws = room["players"][opponent_index]
                    if opponent_ws:
                        try:
                            await opponent_ws.send(json.dumps({
                                "type": "opponent_score",
                                "score": msg.get("score", 0),
                                "focused": msg.get("focused", True)
                            }))
                        except websockets.exceptions.ConnectionClosed:
                            pass

            elif msg_type == "frame":
                # Relay compressed frame to the opponent
                if room_code and room_code in rooms:
                    room = rooms[room_code]
                    opponent_index = 1 - player_index
                    opponent_ws = room["players"][opponent_index]
                    if opponent_ws:
                        try:
                            await opponent_ws.send(raw_message)
                        except websockets.exceptions.ConnectionClosed:
                            pass

            elif msg_type == "ping":
                await websocket.send(json.dumps({"type": "pong"}))

    except websockets.exceptions.ConnectionClosed:
        logger.info(f"Player disconnected from room {room_code}")
    finally:
        # Clean up: notify opponent and remove from room
        if room_code and room_code in rooms:
            room = rooms[room_code]
            opponent_index = 1 - player_index
            opponent_ws = room["players"][opponent_index]
            if opponent_ws:
                try:
                    await opponent_ws.send(json.dumps({
                        "type": "opponent_disconnected"
                    }))
                except (websockets.exceptions.ConnectionClosed, Exception):
                    pass
            # Remove room if both players gone
            room["players"][player_index] = None
            if all(p is None for p in room["players"]):
                del rooms[room_code]
                logger.info(f"Room {room_code} closed.")


async def main():
    # Railway and other clouds provide the port via environment variable
    port = int(os.environ.get("PORT", 8765))
    logger.info(f"🚀 Locked In AI Server starting on port {port}")
    async with websockets.serve(handler, "0.0.0.0", port, max_size=2**20):
        await asyncio.Future()  # Run forever


if __name__ == "__main__":
    asyncio.run(main())
