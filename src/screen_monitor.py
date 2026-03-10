import subprocess
import logging

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


class ScreenMonitor:
    """
    Monitors the active macOS window title, app name, and browser URL
    to determine if the user is being productive or distracted — zero AI cost.
    """

    # Domains / keywords that indicate distraction (matched against URL and title)
    DEFAULT_DISTRACTION_KEYWORDS = [
        "youtube", "reddit", "twitter", "x.com", "tiktok",
        "netflix", "hulu", "disney", "instagram", "facebook",
        "twitch", "kick.com", "9gag", "imgur",
        "espn", "bleacherreport",
    ]

    # Apps that are inherently distracting (matched against app name, case-insensitive)
    DEFAULT_DISTRACTION_APPS = [
        "messages", "imessage", "facetime",
    ]

    # Apps that are inherently productive (matched against app name, case-insensitive)
    DEFAULT_PRODUCTIVE_APPS = [
        "code", "visual studio code", "cursor", "electron", "xcode",
        "terminal", "iterm", "iterm2", "warp",
        "intellij", "pycharm", "webstorm", "goland", "clion",
        "sublime text", "atom", "nova",
        "figma", "sketch",
        "pages", "numbers", "keynote",
        "microsoft word", "microsoft excel", "microsoft powerpoint",
        "google docs", "google sheets", "google slides",
        "notion", "obsidian", "bear",
        "preview", "finder",
    ]

    # Browser apps we can query for the active tab URL
    BROWSER_APPS = ["google chrome", "arc", "safari", "brave browser",
                    "microsoft edge", "firefox", "opera", "vivaldi"]

    def __init__(self, distraction_keywords=None, distraction_apps=None, productive_apps=None):
        self.distraction_keywords = distraction_keywords or self.DEFAULT_DISTRACTION_KEYWORDS
        self.distraction_apps = distraction_apps or self.DEFAULT_DISTRACTION_APPS
        self.productive_apps = productive_apps or self.DEFAULT_PRODUCTIVE_APPS

    def _get_active_window_info(self):
        """
        Uses AppleScript to get the frontmost application name and window title.
        Returns (app_name, window_title) or (None, None) on failure.
        """
        script = '''
        tell application "System Events"
            set frontApp to name of first application process whose frontmost is true
            try
                set windowTitle to name of front window of (first application process whose frontmost is true)
            on error
                set windowTitle to ""
            end try
        end tell
        return frontApp & "|" & windowTitle
        '''
        try:
            result = subprocess.run(
                ["osascript", "-e", script],
                capture_output=True, text=True, timeout=3
            )
            if result.returncode == 0 and "|" in result.stdout.strip():
                parts = result.stdout.strip().split("|", 1)
                return parts[0].strip(), parts[1].strip()
        except (subprocess.TimeoutExpired, Exception) as e:
            logger.debug(f"Failed to get window info: {e}")

        return None, None

    def _get_browser_url(self, app_name):
        """
        Uses AppleScript to get the URL of the active tab in the frontmost browser.
        Works with Chrome, Arc, Safari, Brave, Edge, and other Chromium browsers.
        Returns the URL string, or None on failure.
        """
        app_lower = app_name.lower()

        # Safari uses a different AppleScript property
        if "safari" in app_lower:
            script = f'''
            tell application "{app_name}"
                if (count of windows) > 0 then
                    return URL of current tab of front window
                end if
            end tell
            '''
        else:
            # Chromium-based browsers (Chrome, Arc, Brave, Edge, etc.)
            script = f'''
            tell application "{app_name}"
                if (count of windows) > 0 then
                    return URL of active tab of front window
                end if
            end tell
            '''

        try:
            result = subprocess.run(
                ["osascript", "-e", script],
                capture_output=True, text=True, timeout=2
            )
            if result.returncode == 0 and result.stdout.strip():
                return result.stdout.strip()
        except (subprocess.TimeoutExpired, Exception) as e:
            logger.debug(f"Failed to get browser URL from {app_name}: {e}")

        return None

    def _is_browser(self, app_name):
        """Check if the app is a known browser we can query for URLs."""
        app_lower = app_name.lower()
        return any(b in app_lower for b in self.BROWSER_APPS)

    def check(self):
        """
        Checks the currently active window and classifies it.
        For browsers, also checks the active tab URL for distraction domains.
        Returns a dict with app_name, window_title, classification, and is_distracting.
        """
        app_name, window_title = self._get_active_window_info()

        if app_name is None:
            return {
                "app_name": "Unknown",
                "window_title": "",
                "classification": "neutral",
                "is_distracting": False,
            }

        app_lower = app_name.lower()
        title_lower = window_title.lower()

        # Build a combined text to search: title + browser URL (if applicable)
        searchable = title_lower
        url = None
        if self._is_browser(app_name):
            url = self._get_browser_url(app_name)
            if url:
                searchable = title_lower + " " + url.lower()

        # 1. Check title + URL for distraction keywords
        for keyword in self.distraction_keywords:
            if keyword in searchable:
                matched_source = url if (url and keyword in url.lower()) else window_title
                return {
                    "app_name": app_name,
                    "window_title": window_title,
                    "url": url,
                    "classification": "distracting",
                    "is_distracting": True,
                    "matched_keyword": keyword,
                    "matched_source": matched_source,
                }

        # 2. Check if the app itself is inherently distracting
        for app in self.distraction_apps:
            if app in app_lower:
                return {
                    "app_name": app_name,
                    "window_title": window_title,
                    "classification": "distracting",
                    "is_distracting": True,
                    "matched_keyword": app,
                }

        # 3. Check if the app is productive
        for app in self.productive_apps:
            if app in app_lower:
                return {
                    "app_name": app_name,
                    "window_title": window_title,
                    "classification": "productive",
                    "is_distracting": False,
                }

        # 4. Default: neutral (unknown app, not explicitly distracting)
        return {
            "app_name": app_name,
            "window_title": window_title,
            "classification": "neutral",
            "is_distracting": False,
        }


if __name__ == "__main__":
    import time

    monitor = ScreenMonitor()
    print("Screen Monitor Test — switch between apps. Press Ctrl+C to quit.\n")

    try:
        while True:
            result = monitor.check()
            icon = {"productive": "✅", "distracting": "❌", "neutral": "➖"}[result["classification"]]
            print(f"{icon} [{result['classification'].upper():>11}] {result['app_name']} — {result['window_title']}")
            time.sleep(2)
    except KeyboardInterrupt:
        print("\nDone.")
