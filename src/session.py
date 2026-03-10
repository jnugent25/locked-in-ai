import asyncio
import base64
import json
import logging
import threading
import websockets

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


class SessionClient:
    """
    Manages a WebSocket connection to the Locked In AI server.
    Runs the async event loop in a background thread so it doesn't block OpenCV.
    """

    def __init__(self, server_url="ws://localhost:8765"):
        self.server_url = server_url
        self.ws = None
        self.loop = None
        self._thread = None
        self._connected = False
        self._session_started = False
        self._room_code = None
        self._player_index = None
        self._opponent_score = 0
        self._opponent_focused = True
        self._opponent_disconnected = False
        self._opponent_frame = None  # Latest JPEG bytes from opponent

    def create_room(self):
        """Create a room and return the room code. Blocks until room is created."""
        self._start_thread()
        self._run_async(self._create_room())
        return self._room_code

    def join_room(self, code):
        """Join a room by code. Blocks until connected."""
        self._start_thread()
        self._run_async(self._join_room(code))

    def send_score(self, score, focused):
        """Send local score to opponent (non-blocking)."""
        if self._connected and self.ws:
            asyncio.run_coroutine_threadsafe(
                self._send({"type": "score", "score": score, "focused": focused}),
                self.loop
            )

    def send_frame(self, jpeg_bytes):
        """Send a compressed JPEG frame to opponent (non-blocking)."""
        if self._connected and self.ws:
            b64 = base64.b64encode(jpeg_bytes).decode('ascii')
            asyncio.run_coroutine_threadsafe(
                self._send({"type": "frame", "data": b64}),
                self.loop
            )

    def get_opponent_state(self):
        """Returns (score, focused, disconnected) — always non-blocking."""
        return self._opponent_score, self._opponent_focused, self._opponent_disconnected

    def get_opponent_frame(self):
        """Returns the latest opponent JPEG bytes, or None. Non-blocking."""
        return self._opponent_frame

    @property
    def session_started(self):
        return self._session_started

    @property
    def room_code(self):
        return self._room_code

    def disconnect(self):
        """Clean up the connection."""
        if self.ws and self.loop:
            asyncio.run_coroutine_threadsafe(self.ws.close(), self.loop)

    # --- Internal ---

    def _start_thread(self):
        """Start the asyncio event loop in a background thread."""
        if self._thread is not None:
            return
        self.loop = asyncio.new_event_loop()
        self._thread = threading.Thread(target=self.loop.run_forever, daemon=True)
        self._thread.start()

    def _run_async(self, coro):
        """Run an async coroutine from the sync world, blocking until done."""
        future = asyncio.run_coroutine_threadsafe(coro, self.loop)
        return future.result(timeout=15)

    async def _connect(self):
        if not self._connected:
            self.ws = await websockets.connect(self.server_url)
            self._connected = True
            # Start the listener
            asyncio.ensure_future(self._listen(), loop=self.loop)

    async def _send(self, data):
        if self.ws:
            await self.ws.send(json.dumps(data))

    async def _create_room(self):
        await self._connect()
        await self._send({"type": "create"})
        # Wait for room_created response (handled by listener)
        for _ in range(50):  # 5 second timeout
            await asyncio.sleep(0.1)
            if self._room_code:
                return
        raise TimeoutError("Timed out waiting for room creation")

    async def _join_room(self, code):
        await self._connect()
        await self._send({"type": "join", "code": code.upper()})
        # Wait for session_start
        for _ in range(50):
            await asyncio.sleep(0.1)
            if self._session_started:
                return
        raise TimeoutError("Timed out waiting to join room")

    async def _listen(self):
        """Listen for messages from the server forever."""
        try:
            async for raw in self.ws:
                try:
                    msg = json.loads(raw)
                except json.JSONDecodeError:
                    continue

                msg_type = msg.get("type")

                if msg_type == "room_created":
                    self._room_code = msg["code"]
                    logger.info(f"Room created: {self._room_code}")

                elif msg_type == "session_start":
                    self._session_started = True
                    self._player_index = msg.get("player_index")
                    logger.info("Session started! Opponent connected.")

                elif msg_type == "opponent_score":
                    self._opponent_score = msg.get("score", 0)
                    self._opponent_focused = msg.get("focused", True)

                elif msg_type == "frame":
                    # Opponent's webcam frame
                    b64 = msg.get("data")
                    if b64:
                        self._opponent_frame = base64.b64decode(b64)

                elif msg_type == "opponent_disconnected":
                    self._opponent_disconnected = True
                    logger.warning("Opponent disconnected!")

                elif msg_type == "error":
                    logger.error(f"Server error: {msg.get('message')}")

        except websockets.exceptions.ConnectionClosed:
            logger.warning("Connection to server lost.")
            self._connected = False
