"""Remember the window's size, position and maximised state between sessions.

Ported from NetFinder's window_state.py; the values live in the same settings
dict as the rest (settings.json).
"""
import ctypes
import re

DEFAULT_SIZE = "980x680"
MIN_W, MIN_H = 760, 480
# Tk writes positions as "+x+y"; on a monitor left of/above the main one x or y
# is negative: "+-1500+40". (A leading "-" alone would mean "from the right edge".)
_GEOMETRY = re.compile(r"^(\d+)x(\d+)\+(-?\d+)\+(-?\d+)$")


def _virtual_screen():
    """(left, top, width, height) of all monitors together, or None."""
    try:
        m = ctypes.windll.user32.GetSystemMetrics
        return m(76), m(77), m(78), m(79)  # SM_X/YVIRTUALSCREEN, SM_CX/CYVIRTUALSCREEN
    except (AttributeError, OSError):
        return None


def valid_geometry(text, screen, min_w=MIN_W, min_h=MIN_H):
    """The saved geometry if it is sane and its title bar is on a screen, else None."""
    m = _GEOMETRY.match(text or "")
    if not m:
        return None
    w, h, x, y = int(m[1]), int(m[2]), int(m[3]), int(m[4])
    if w < min_w or h < min_h:
        return None
    if screen:
        left, top, sw, sh = screen
        # Need at least 100 px of the title bar visible to be able to grab it.
        if x + w < left + 100 or x > left + sw - 100 or y < top - 10 or y > top + sh - 60:
            return None
    return f"{w}x{h}+{x}+{y}"


class WindowState:
    def __init__(self, root, saved):
        self.root = root
        self.saved = saved  # the settings dict; the caller writes it to disk
        self.normal = None  # last geometry while not maximised

    def restore(self):
        geo = valid_geometry(self.saved.get("window_geometry") or self.saved.get("geometry"),
                             _virtual_screen())
        self.root.geometry(geo or DEFAULT_SIZE)
        self.normal = geo
        if self.saved.get("window_zoomed"):
            self.root.after(50, lambda: self.root.state("zoomed"))
        self.root.bind("<Configure>", self._on_configure, add="+")

    def _on_configure(self, event):
        if event.widget is self.root and self.root.state() == "normal":
            self.normal = self.root.wm_geometry()

    def save(self):
        """Put the window's state into the settings dict."""
        try:
            zoomed = self.root.state() == "zoomed"
            if self.root.state() == "normal":
                self.normal = self.root.wm_geometry()
            if self.normal:
                self.saved["window_geometry"] = self.normal
            self.saved["window_zoomed"] = zoomed
            self.saved.pop("geometry", None)  # the old key (1.0 - 1.1)
        except Exception:  # noqa: BLE001 - never block closing the window
            pass
