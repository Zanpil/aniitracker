"""Aniitracker Gizmos: the holo-gizmos taken during a run of Aniimo's holo-combat simulator, listed
by type in a small always-on-top panel, without opening the Gizmo menu. A second program for now,
to join Aniitracker later: the screen is read by gizmos.Watcher, the panel drawn by theme.

Drag the panel to move it; right click: clear the list, quit. The run and the panel's place are kept
in data\\gizmos.json. Run with: pythonw gizmos_app.py  (or the exe: python tools/build.py gizmos)
"""
import ctypes, os, queue
import tkinter as tk
from ctypes import wintypes

from PIL import ImageTk

import game_audio
import gizmos
import theme
from overlay import DATA, NIGHT, WARN, kernel32, load_json, log_error, message, save_json, user32

VERSION = "0.1.0"
NAME = "Aniitracker Gizmos"
RUN = os.path.join(DATA, "gizmos.json")  # {"run": the gizmos taken (gizmos.Run), "pos": [x, y]}


class App:
    def __init__(self, root, inbox, watcher):
        self.root, self.inbox, self.watcher = root, inbox, watcher
        saved = load_json(RUN, {})
        self.run = gizmos.Run(saved.get("run", []))
        self.scale = root.winfo_fpixels("1i") / 96
        # on the left, away from what is read; kept here: the window tells 0, 0 until it is drawn
        self.pos = saved.get("pos") or [8, root.winfo_screenheight() // 4]
        root.overrideredirect(True)
        root.attributes("-topmost", True)
        root.attributes("-alpha", 0.9)
        root.configure(bg=theme.KEY_HEX)
        root.attributes("-transparentcolor", theme.KEY_HEX)  # only the rounded panel shows
        root.geometry("+{}+{}".format(*self.pos))
        self.label = tk.Label(root, bd=0, highlightthickness=0, bg=theme.KEY_HEX)
        self.label.pack()
        self.status = tk.Label(root, bg=NIGHT, fg=WARN, font=("Segoe UI", 8), anchor="w", justify="left",
                               wraplength=round(theme.GIZMO_W * self.scale))
        self.menu = tk.Menu(root, tearoff=0)
        self.menu.add_command(label="Effacer la liste (nouvelle run)", command=self.clear)
        self.menu.add_command(label="Quitter", command=root.destroy)
        self.menu_open, self.affinity, self.grab, self.photo = False, None, (0, 0), None
        root.bind("<ButtonPress-1>", self.drag_start)
        root.bind("<B1-Motion>", self.drag_move)
        root.bind("<ButtonRelease-1>", lambda e: self.save())
        root.bind("<Button-3>", self.popup)
        self.redraw()
        self.poll()
        self.on_top()

    def drag_start(self, e):
        self.grab = (e.x_root - self.pos[0], e.y_root - self.pos[1])

    def drag_move(self, e):
        self.pos = [e.x_root - self.grab[0], e.y_root - self.grab[1]]
        self.root.geometry("+{}+{}".format(*self.pos))

    def popup(self, e):
        self.menu_open = True
        try:
            self.menu.tk_popup(e.x_root, e.y_root)  # returns once the menu is closed
        finally:
            self.menu.grab_release()
            self.menu_open = False

    def save(self):
        save_json(RUN, {"run": self.run.items, "pos": self.pos})

    def redraw(self):
        image = theme.gizmo_panel(self.run.summary(), len(self.run.items), self.scale)
        self.photo = ImageTk.PhotoImage(image)  # kept: tk forgets pictures nobody holds
        self.label.config(image=self.photo)

    def changed(self):
        self.save()
        self.redraw()

    def clear(self):
        self.run.items = []
        self.changed()

    def show_error(self, text):
        if text:
            self.status.config(text=text)
            self.status.pack(fill="x", padx=8, pady=(2, 0))
        else:
            self.status.pack_forget()

    def handle(self, msg):
        if msg[0] == "gizmo":  # (name, how, key, ts)
            _, name, how, key, ts = msg
            if self.run.add(name, how, ts, key):
                self.changed()
        elif msg[0] == "owned":  # gizmos of each type, as the cards of a choice tell
            if self.run.check(msg[1]):  # fewer than the list: a new run
                self.changed()
        elif msg[0] == "err":
            log_error(f"{NAME} {VERSION}", details=msg[2] if len(msg) > 2 else msg[1])
            self.show_error(msg[1])
        elif msg[0] == "ok":  # the screen is read again
            self.show_error(None)

    def poll(self):
        try:
            while True:
                self.handle(self.inbox.get_nowait())
        except queue.Empty:
            pass
        except Exception as e:  # noted, and the reading goes on
            log_error(f"{NAME} {VERSION}")
            self.show_error(f"Erreur : {e} (détails dans data\\erreurs.txt)")
        finally:
            self.root.after(200, self.poll)

    def on_top(self):
        """Back above the game every 2 s: borderless games can push themselves above other topmost
        windows. Over a part of the screen the watcher reads, the panel would hide it from its screen
        copies: it leaves screen captures then (Windows 10 2004+)."""
        # shortcut: a copy of Overlay.on_top in overlay.py, gone when this tool joins Aniitracker
        try:
            if not self.menu_open:  # putting the panel back on top would close the right-click menu
                hwnd = user32.GetAncestor(self.root.winfo_id(), 2)  # GA_ROOT
                user32.SetWindowPos(hwnd, -1, 0, 0, 0, 0, 0x13)  # HWND_TOPMOST, NOSIZE|NOMOVE|NOACTIVATE
                r = wintypes.RECT()
                user32.GetWindowRect(hwnd, ctypes.byref(r))
                over = any(r.left < z[2] and z[0] < r.right and r.top < z[3] and z[1] < r.bottom
                           for z in self.watcher.zones)
                want = 0x11 if over else 0  # WDA_EXCLUDEFROMCAPTURE / WDA_NONE
                if want != self.affinity:  # given again and again, it can make the window flicker
                    user32.SetWindowDisplayAffinity(hwnd, want)
                    self.affinity = want
        finally:
            self.root.after(2000, self.on_top)


def main():
    ctypes.windll.shcore.SetProcessDpiAwareness(1)
    mutex = kernel32.CreateMutexW(None, False, "AniitrackerGizmos")  # one at a time
    if kernel32.GetLastError() == 183:  # ERROR_ALREADY_EXISTS
        message(f"{NAME} tourne déjà : clic droit sur son panneau pour le quitter.", NAME)
        return
    os.makedirs(DATA, exist_ok=True)
    inbox = queue.Queue()
    watcher = gizmos.Watcher(inbox, game_audio.game_pid)
    watcher.start()
    root = tk.Tk()
    root.title(NAME)
    App(root, inbox, watcher)
    root.mainloop()
    kernel32.CloseHandle(mutex)


if __name__ == "__main__":
    main()
