"""Overlay panel that runs on macOS and Windows.

A borderless, always-on-top window showing a Pillow image, draggable, with a few
hotspots (clickable zones). Unlike overlay.py's Panel (Windows-only: -transparentcolor
for rounded corners, ctypes), this uses whole-window -alpha, so it also runs on macOS.
The rounded look is drawn into the image on an opaque night background, so there is no
per-pixel window transparency to depend on.

shortcut: no click-through yet (stdlib Tk has none on either OS); the panel is
semi-transparent and dragged out of the way. Upgrade per-OS when overlay.py is ported
(Windows WS_EX_TRANSPARENT, macOS NSWindow.ignoresMouseEvents).
"""
import os
import sys

os.environ.setdefault("TK_SILENCE_DEPRECATION", "1")
import tkinter as tk

from PIL import ImageTk

NIGHT_HEX = "#0b1020"  # must match theme.NIGHT; shows behind the image's own corners
CLICK_SLOP = 4  # px of movement under which a press counts as a click, not a drag


def _activate_app():
    """macOS: a python launched from the terminal is not a foreground app, so a
    borderless window never comes to front. Make it a regular app and raise it.
    pyobjc ships with pynput; best-effort, no-op elsewhere or if unavailable."""
    if sys.platform != "darwin":
        return
    try:
        from AppKit import NSApplication, NSApplicationActivationPolicyRegular
        app = NSApplication.sharedApplication()
        app.setActivationPolicy_(NSApplicationActivationPolicyRegular)
        app.activateIgnoringOtherApps_(True)
    except Exception:
        pass

# macOS note: a separate process cannot reliably draw over another app's *native*
# fullscreen (its own Space) — tried screen-saver level + canJoinAllSpaces, no effect.
# So the overlay only covers the game in windowed mode; -topmost (below) is enough there.


class Panel:
    def __init__(self, root, *, alpha=0.95, topmost=True, bg=NIGHT_HEX):
        self.top = tk.Toplevel(root)
        self._topmost = topmost
        self._realized = False  # overrideredirect is applied on first show (macOS needs it post-map)
        self.top.attributes("-topmost", topmost)
        self.top.attributes("-alpha", alpha)
        self.top.configure(bg=bg)
        self.label = tk.Label(self.top, bd=0, highlightthickness=0, bg=bg)
        self.label.pack()
        self._photo = None
        self._hotspots = []
        self._origin = None
        self._press = None
        # macOS keeps -topmost only when (re)set once the window is actually mapped
        self.top.bind("<Map>", self._on_map)
        for w in (self.top, self.label):
            w.bind("<ButtonPress-1>", self._on_press)
            w.bind("<B1-Motion>", self._on_motion)
            w.bind("<ButtonRelease-1>", self._on_release)

    def _on_map(self, _e):
        if self._topmost:
            self.top.attributes("-topmost", True)
            self.top.lift()

    def show(self, image, hotspots=()):
        """image: a PIL image. hotspots: iterable of (x0, y0, x1, y1, callback)."""
        self._photo = ImageTk.PhotoImage(image)
        self.label.configure(image=self._photo)
        self._hotspots = list(hotspots)
        self.top.geometry(f"{image.width}x{image.height}")
        self.top.deiconify()
        self.top.update_idletasks()
        if not self._realized:  # apply once realized: macOS Aqua ignores overrideredirect pre-map
            self.top.overrideredirect(True)
            self._realized = True
        if self._topmost:  # re-assert each show; old macOS Tk drops it otherwise
            self.top.attributes("-topmost", True)
        self.top.lift()
        _activate_app()
        self.top.update_idletasks()  # force the borderless window to actually render

    def move(self, x, y):
        self.top.geometry(f"+{int(x)}+{int(y)}")

    def set_alpha(self, a):
        self.top.attributes("-alpha", a)

    def hide(self):
        self.top.withdraw()

    def destroy(self):
        self.top.destroy()

    def _on_press(self, e):
        self._origin = (e.x_root - self.top.winfo_x(), e.y_root - self.top.winfo_y())
        self._press = (e.x, e.y)

    def _on_motion(self, e):
        if self._origin:
            self.move(e.x_root - self._origin[0], e.y_root - self._origin[1])

    def _on_release(self, e):
        self._origin = None
        if self._press is None:
            return
        px, py = self._press
        self._press = None
        if abs(e.x - px) > CLICK_SLOP or abs(e.y - py) > CLICK_SLOP:
            return  # it was a drag
        for x0, y0, x1, y1, cb in self._hotspots:
            if x0 <= e.x <= x1 and y0 <= e.y <= y1:
                cb()
                return
