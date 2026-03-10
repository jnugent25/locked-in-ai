import tkinter as tk
from tkinter import font as tkfont
import threading
import subprocess
import sys
import os

# Ensure src/ is on the path when running from project root
SRC_DIR = os.path.dirname(os.path.abspath(__file__))
if SRC_DIR not in sys.path:
    sys.path.insert(0, SRC_DIR)


class LockedInApp:
    """Tkinter GUI launcher for Locked In AI."""

    BG = "#1a1a2e"
    BG_LIGHT = "#16213e"
    ACCENT = "#0f3460"
    HIGHLIGHT = "#e94560"
    TEXT = "#eaeaea"
    TEXT_DIM = "#8a8a9a"
    SUCCESS = "#00d474"
    FONT_FAMILY = "Helvetica"

    def __init__(self):
        self.root = tk.Tk()
        self.root.title("Locked In AI")
        self.root.configure(bg=self.BG)
        self.root.resizable(False, False)

        # Window size and centering
        win_w, win_h = 420, 520
        screen_w = self.root.winfo_screenwidth()
        screen_h = self.root.winfo_screenheight()
        x = (screen_w - win_w) // 2
        y = (screen_h - win_h) // 2
        self.root.geometry(f"{win_w}x{win_h}+{x}+{y}")

        # Force dark appearance on macOS
        try:
            self.root.tk.call('tk::unsupported::MacWindowStyle', 'style', self.root._w, 'moveableModal', 'dark')
        except Exception:
            pass
        self.root.option_add('*Background', self.BG)
        self.root.option_add('*Foreground', self.TEXT)

        self._build_ui()

    def _build_ui(self):
        # --- Title ---
        title_font = tkfont.Font(family=self.FONT_FAMILY, size=28, weight="bold")
        tk.Label(
            self.root, text="🔒 Locked In AI", font=title_font,
            bg=self.BG, fg=self.TEXT
        ).pack(pady=(30, 5))

        subtitle_font = tkfont.Font(family=self.FONT_FAMILY, size=12)
        tk.Label(
            self.root, text="Stay focused. Stay locked in.", font=subtitle_font,
            bg=self.BG, fg=self.TEXT_DIM
        ).pack(pady=(0, 30))

        # --- Solo Mode Button ---
        self._make_button("▶  Solo Mode", self.ACCENT, self._start_solo).pack(pady=8)

        # --- Divider ---
        tk.Frame(self.root, bg=self.TEXT_DIM, height=1).pack(fill="x", padx=50, pady=15)

        # --- Multiplayer Section ---
        mp_font = tkfont.Font(family=self.FONT_FAMILY, size=14, weight="bold")
        tk.Label(
            self.root, text="Multiplayer", font=mp_font,
            bg=self.BG, fg=self.TEXT
        ).pack(pady=(0, 10))

        self._make_button("🏠  Create Session", self.HIGHLIGHT, self._start_create).pack(pady=6)

        # Join row
        join_frame = tk.Frame(self.root, bg=self.BG)
        join_frame.pack(pady=6)

        self.code_entry = tk.Entry(
            join_frame, width=8, font=tkfont.Font(family=self.FONT_FAMILY, size=16),
            bg=self.BG_LIGHT, fg=self.TEXT, insertbackground=self.TEXT,
            relief="flat", justify="center", bd=0,
            highlightthickness=2, highlightbackground=self.ACCENT,
            highlightcolor=self.HIGHLIGHT
        )
        self.code_entry.insert(0, "CODE")
        self.code_entry.bind("<FocusIn>", lambda e: self.code_entry.delete(0, "end") if self.code_entry.get() == "CODE" else None)
        self.code_entry.pack(side="left", padx=(0, 10), ipady=6)

        self._make_button("🔗  Join", self.ACCENT, self._start_join, width=12).pack(side="left")

        # --- Server URL ---
        tk.Frame(self.root, bg=self.TEXT_DIM, height=1).pack(fill="x", padx=50, pady=15)

        server_frame = tk.Frame(self.root, bg=self.BG)
        server_frame.pack(pady=5)

        tk.Label(
            server_frame, text="Server:", font=tkfont.Font(family=self.FONT_FAMILY, size=11),
            bg=self.BG, fg=self.TEXT_DIM
        ).pack(side="left", padx=(0, 8))

        self.server_entry = tk.Entry(
            server_frame, width=25, font=tkfont.Font(family=self.FONT_FAMILY, size=11),
            bg=self.BG_LIGHT, fg=self.TEXT, insertbackground=self.TEXT,
            relief="flat", bd=0,
            highlightthickness=1, highlightbackground=self.ACCENT,
            highlightcolor=self.HIGHLIGHT
        )
        self.server_entry.insert(0, "ws://localhost:8765")
        self.server_entry.pack(side="left", ipady=4)

        # --- Status label ---
        self.status_var = tk.StringVar(value="")
        self.status_label = tk.Label(
            self.root, textvariable=self.status_var,
            font=tkfont.Font(family=self.FONT_FAMILY, size=11),
            bg=self.BG, fg=self.SUCCESS
        )
        self.status_label.pack(pady=(15, 0))

    def _make_button(self, text, bg_color, command, width=22):
        """Create a styled button."""
        btn_font = tkfont.Font(family=self.FONT_FAMILY, size=14, weight="bold")
        btn = tk.Button(
            self.root, text=text, font=btn_font,
            bg=bg_color, fg=self.TEXT, activebackground=self.HIGHLIGHT,
            activeforeground=self.TEXT, relief="flat", cursor="hand2",
            width=width, command=command, bd=0
        )
        btn.configure(pady=8)
        # Hover effects
        btn.bind("<Enter>", lambda e, b=btn: b.configure(bg=self.HIGHLIGHT))
        btn.bind("<Leave>", lambda e, b=btn, c=bg_color: b.configure(bg=c))
        return btn

    def _set_status(self, text, color=None):
        self.status_var.set(text)
        if color:
            self.status_label.configure(fg=color)

    def _start_solo(self):
        self._set_status("Starting solo session...", self.SUCCESS)
        self._launch_session("solo")

    def _start_create(self):
        self._set_status("Creating room...", self.SUCCESS)
        self._launch_session("create")

    def _start_join(self):
        code = self.code_entry.get().strip().upper()
        if not code or code == "CODE" or len(code) < 2:
            self._set_status("Enter a valid room code!", self.HIGHLIGHT)
            return
        self._set_status(f"Joining room {code}...", self.SUCCESS)
        self._launch_session("join", code)

    def _launch_session(self, mode, code=None):
        """Store session config and close the GUI so the session runs on the main thread."""
        self._session_mode = mode
        self._session_code = code
        self._session_server = self.server_entry.get().strip()
        self.root.quit()
        self.root.destroy()

    def run(self):
        """Run the GUI, then return the session config."""
        self._session_mode = None
        self._session_code = None
        self._session_server = "ws://localhost:8765"
        self.root.mainloop()
        return self._session_mode, self._session_code, self._session_server


def main():
    app = LockedInApp()
    mode, code, server_url = app.run()

    if mode:
        from main import run_session
        run_session(mode=mode, code=code, server_url=server_url)


if __name__ == "__main__":
    main()
