"""Sanctum map overlay — a cross-platform (macOS + Windows) Aniitracker tool for the
Lost Sanctum egg hunt (Chaos / Nightmare).

Flow: pick where the blue door is vs the orange door (spawn) -> the overlay narrows to
the 2-4 candidate plans -> pick the plan -> it stays on top, semi-transparent, over the
game. Door colours can later be read from the screen to pre-select the direction
(sanctum_detect), so one-screen players never alt-tab to read the map.

Run:  python sanctum.py            open the overlay
      python sanctum.py --render DIR   save the views as PNGs (no window)

This tool is independent today but exposes TOOL below so a future unified menu (the
"addon" shell) can list and launch it. The DA is shared from theme.py (palette + star).
"""
import io
import os
import queue
import sys
import urllib.request

from PIL import Image, ImageDraw, ImageFont

import hotkeys
import sanctum_data as data
import sanctum_detect
import theme

# --- DA: colours from theme.py, plus the two door colours ---------------------
NIGHT, LINE, GOLD, CYAN, PINK, WHITE, DIM, VIOLET, GREEN = (
    theme.NIGHT, theme.LINE, theme.GOLD, theme.CYAN, theme.PINK,
    theme.WHITE, theme.DIM, theme.VIOLET, theme.GREEN)
CELL = (24, 32, 54)
ORANGE_DOOR = (255, 143, 48)
BLUE_DOOR = (74, 150, 255)

W = 360  # panel width

# blank plans live in maps/<plan>.png, local only (gitignored): shown in the overlay,
# never pushed nor bundled in the exe (they are the site author's hand-drawn work).
# Each client downloads them once from aniimotools on demand (see ensure_map), so
# nothing is redistributed; they are then cached on disk.
MAPS_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "maps")
MAP_SRC = "https://aniimotools.dev/assets/lost-sanctum/maps/{}-full.webp"  # id = 20000 + plan

HOTKEY = "<ctrl>+<alt>+h"   # global hide/show; fires while the game is focused
HOTKEY_LABEL = "Ctrl+Alt+H"
HOTKEY_DETECT = "<ctrl>+<alt>+d"   # grab the screen and read the doors
HOTKEY_DETECT_LABEL = "Ctrl+Alt+D"

# octant -> screen-ish unit vector (east, north) for arrows and the schematic ring
VEC = {"N": (0, 1), "NE": (1, 1), "E": (1, 0), "SE": (1, -1),
       "S": (0, -1), "SO": (-1, -1), "O": (-1, 0), "NO": (-1, 1)}
GRID = {"NO": (0, 0), "N": (1, 0), "NE": (2, 0),
        "O": (0, 1), "C": (1, 1), "E": (2, 1),
        "SO": (0, 2), "S": (1, 2), "SE": (2, 2)}


def font(size, bold=False):
    for path in (os.path.join(theme.FONTS, "segoeuib.ttf" if bold else "segoeui.ttf"),
                 "/System/Library/Fonts/SFNS.ttf",
                 "/System/Library/Fonts/Helvetica.ttc",
                 "/System/Library/Fonts/Supplemental/Arial.ttf"):
        try:
            return ImageFont.truetype(path, size)
        except OSError:
            continue
    return ImageFont.load_default(size)


def rgba(c, a=255):
    return c if len(c) == 4 else c + (a,)


def canvas(h):
    img = Image.new("RGBA", (W, h), rgba(NIGHT))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([1, 1, W - 2, h - 2], radius=18, outline=rgba(LINE), width=1)
    return img, d


def header(d, title, sub, close, minimize):
    d.text((W / 2, 20), title.upper(), font=font(11, True), fill=rgba(GOLD), anchor="mm")
    d.text((W / 2, 46), sub, font=font(19, True), fill=rgba(WHITE), anchor="mm")
    spots = []  # top-right: close (x), then minimize (-) to its left
    for i, (glyph, cb) in enumerate((("\u2715", close), ("\u2013", minimize))):
        x1 = W - 12 - i * 26
        bx = [x1 - 20, 10, x1, 30]
        d.rounded_rectangle(bx, radius=6, fill=rgba(CELL))
        d.text(((bx[0] + bx[2]) / 2, (bx[1] + bx[3]) / 2), glyph, font=font(13, True),
               fill=rgba(DIM), anchor="mm")
        spots.append((bx[0], bx[1], bx[2], bx[3], cb))
    return spots


def build_bubble(on_restore):
    """Collapsed state: a small Aniimo mark; click (not drag) restores the last view."""
    s = 60
    img = Image.new("RGBA", (s, s), rgba(NIGHT))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([1, 1, s - 2, s - 2], radius=16, outline=rgba(GOLD), width=1)
    d.polygon(theme.star(s / 2, s / 2 - 3, 13), fill=rgba(GOLD))
    d.text((s / 2, s - 13), "voir", font=font(10, True), fill=rgba(DIM), anchor="mm")
    return img, [(0, 0, s, s, on_restore)]


def back_spot(d, cb):
    d.text((20, 20), "\u2039", font=font(24, True), fill=rgba(CYAN), anchor="mm")
    d.text((34, 20), "retour", font=font(12), fill=rgba(DIM), anchor="lm")
    return (8, 8, 92, 32, cb)


def arrow(d, cx, cy, octant, length, fill):
    ex, ny = VEC[octant]
    dx, dy = ex, -ny
    n = (dx * dx + dy * dy) ** 0.5
    dx, dy = dx / n, dy / n
    tip = (cx + dx * length, cy + dy * length)
    bx, by = cx - dx * length * 0.35, cy - dy * length * 0.35
    px, py = -dy, dx
    w = length * 0.52
    d.polygon([tip, (bx + px * w, by + py * w), (bx - px * w, by - py * w)], fill=fill)


def medallion(d, cx, cy, r, count):
    d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=rgba(CELL), outline=rgba(LINE))
    d.polygon(theme.star(cx, cy, r * 0.62), fill=rgba(GOLD))
    d.text((cx + r + 6, cy), f"cle doree x{count}", font=font(12), fill=rgba(DIM), anchor="lm")


_missing = set()  # plans whose download failed this session; skip to avoid re-stalling


def ensure_map(plan):
    """Local path to the blank plan; download it once from aniimotools if missing, so
    every client fetches from the source and nothing is redistributed. None on failure."""
    dest = os.path.join(MAPS_DIR, f"{plan}.png")
    if os.path.exists(dest):
        return dest
    if plan in _missing:
        return None
    try:
        req = urllib.request.Request(MAP_SRC.format(20000 + plan),
                                     headers={"User-Agent": "Aniitracker-map-overlay"})
        raw = urllib.request.urlopen(req, timeout=8).read()
        os.makedirs(MAPS_DIR, exist_ok=True)
        Image.open(io.BytesIO(raw)).convert("RGBA").save(dest)
        return dest
    except Exception:
        _missing.add(plan)
        return None


def load_map(plan, width):
    """The blank map image for a plan, scaled to `width`, or None if unavailable."""
    p = ensure_map(plan)
    if not p:
        return None
    im = Image.open(p).convert("RGBA")
    return im.resize((width, max(1, round(im.height * width / im.width))))


def load_thumb(plan, box):
    """A small map preview that fits within `box` (w, h), or None."""
    p = ensure_map(plan)
    if not p:
        return None
    im = Image.open(p).convert("RGBA")
    im.thumbnail(box)
    return im


# --- views: each returns (image, hotspots) -----------------------------------
def build_picker(on_dir, on_close=None, on_min=None, on_detect=None, status=None):
    h = 440
    img, d = canvas(h)
    spots = header(d, "Chasse aux oeufs \u00b7 Sanctuaire perdu",
                   "Ou est la porte bleue ?", on_close or (lambda: None), on_min or (lambda: None))
    d.text((W / 2, 74), "par rapport \u00e0 la porte orange (apparition)",
           font=font(12), fill=rgba(DIM), anchor="mm")
    cell, gap = 86, 8
    gx = (W - (3 * cell + 2 * gap)) // 2
    gy = 96
    for key, (col, row) in GRID.items():
        x0 = gx + col * (cell + gap)
        y0 = gy + row * (cell + gap)
        cx, cy = x0 + cell / 2, y0 + cell / 2
        d.rounded_rectangle([x0, y0, x0 + cell, y0 + cell], radius=12,
                            fill=rgba(CELL), outline=rgba(LINE))
        if key == "C":
            d.ellipse([cx - 16, cy - 20, cx + 16, cy + 12], outline=rgba(ORANGE_DOOR), width=3)
            d.text((cx, cy + 26), "porte orange", font=font(11, True),
                   fill=rgba(ORANGE_DOOR), anchor="mm")
            continue
        n = len(data.candidates(key))
        arrow(d, cx, cy - 10, key, 20, rgba(CYAN))
        d.text((cx, cy + 22), f"{n} plan{'s' if n > 1 else ''}", font=font(13, True),
               fill=rgba(WHITE), anchor="mm")
        spots.append((x0, y0, x0 + cell, y0 + cell, (lambda k=key: on_dir(k))))
    by0, by1 = h - 56, h - 28
    d.rounded_rectangle([24, by0, W - 24, by1], radius=10, fill=rgba(CELL), outline=rgba(GREEN))
    d.text((W / 2, (by0 + by1) / 2), f"\u27f3 D\u00e9tecter les portes  ({HOTKEY_DETECT_LABEL})",
           font=font(13, True), fill=rgba(GREEN), anchor="mm")
    if on_detect:
        spots.append((24, by0, W - 24, by1, on_detect))
    foot = status or f"{HOTKEY_LABEL} masquer \u00b7 ou clique une direction"
    d.text((W / 2, h - 15), foot, font=font(11), fill=rgba(PINK if status else DIM), anchor="mm")
    return img, spots


def build_candidates(octant, on_plan, on_back, on_close=None, on_min=None):
    plans = data.candidates(octant)
    h = 92 + len(plans) * 64 + 16
    img, d = canvas(h)
    spots = [*header(d, "Sanctuaire perdu",
                     f"Porte bleue au {data.DIRECTION_FR[octant]}".replace("au est", "\u00e0 l'est")
                     .replace("au ouest", "\u00e0 l'ouest"),
                     on_close or (lambda: None), on_min or (lambda: None)),
             back_spot(d, on_back)]
    d.text((W / 2, 74), f"{len(plans)} plan{'s' if len(plans) > 1 else ''} possible"
           f"{'s' if len(plans) > 1 else ''}", font=font(12), fill=rgba(DIM), anchor="mm")
    y = 92
    for p in plans:
        x0, x1 = 24, W - 24
        d.rounded_rectangle([x0, y, x1, y + 56], radius=12, fill=rgba(CELL), outline=rgba(LINE))
        thumb = load_thumb(p, (56, 44))
        tx = x0 + 18
        if thumb:
            img.alpha_composite(thumb, (x0 + 10, y + (56 - thumb.height) // 2))
            tx = x0 + 78
        d.text((tx, y + 28), f"Plan {p}", font=font(18, True), fill=rgba(WHITE), anchor="lm")
        medallion(d, x1 - 86, y + 28, 14, data.KEY_ROOMS.get(p, "?"))
        spots.append((x0, y, x1, y + 56, (lambda pp=p: on_plan(pp))))
        y += 64
    return img, spots


def build_map(plan, on_back, on_close=None, on_min=None):
    octant = data.direction_of(plan)
    keys = data.KEY_ROOMS.get(plan, "?")
    sub = (f"porte bleue au {data.DIRECTION_FR[octant]} \u00b7 {keys} salles \u00e0 cl\u00e9 dor\u00e9e"
           .replace("au est", "\u00e0 l'est").replace("au ouest", "\u00e0 l'ouest"))
    mimg = load_map(plan, W - 32)
    if mimg is None:  # no blank plan stored yet -> our own schematic
        return build_map_schematic(plan, octant, sub, on_back, on_close, on_min)
    top = 92
    h = top + mimg.height + 30
    img, d = canvas(h)
    spots = [*header(d, "Sanctuaire perdu", f"Plan {plan}", on_close or (lambda: None),
                     on_min or (lambda: None)), back_spot(d, on_back)]
    d.text((W / 2, 74), sub, font=font(12), fill=rgba(DIM), anchor="mm")
    img.alpha_composite(mimg, (16, top))
    return img, spots


def build_map_schematic(plan, octant, sub, on_back, on_close, on_min):
    h = 320
    img, d = canvas(h)
    spots = [*header(d, "Sanctuaire perdu", f"Plan {plan}", on_close or (lambda: None),
                     on_min or (lambda: None)),
             back_spot(d, on_back)]
    d.text((W / 2, 74), sub, font=font(12), fill=rgba(DIM), anchor="mm")
    # fallback: factual door positions, our own drawing (no site artwork)
    bx = [24, 96, W - 24, h - 40]
    d.rounded_rectangle(bx, radius=14, fill=rgba(CELL), outline=rgba(LINE))
    ccx, ccy = (bx[0] + bx[2]) / 2, (bx[1] + bx[3]) / 2
    ex, ny = VEC[octant]
    n = (ex * ex + ny * ny) ** 0.5
    rad = 78
    bxp, byp = ccx + ex / n * rad, ccy - ny / n * rad
    d.ellipse([ccx - 13, ccy - 13, ccx + 13, ccy + 13], fill=rgba(ORANGE_DOOR))
    d.text((ccx, ccy + 26), "orange", font=font(10, True), fill=rgba(ORANGE_DOOR), anchor="mm")
    d.line([ccx, ccy, bxp, byp], fill=rgba(LINE), width=2)
    d.ellipse([bxp - 13, byp - 13, bxp + 13, byp + 13], fill=rgba(BLUE_DOOR))
    d.text((bxp, byp - 22), "bleue", font=font(10, True), fill=rgba(BLUE_DOOR), anchor="mm")
    d.text((W / 2, h - 24), "carte indisponible \u2014 v\u00e9rifie ta connexion",
           font=font(11), fill=rgba(DIM), anchor="mm")
    return img, spots


# --- the addon hook for a future unified menu --------------------------------
TOOL = {
    "id": "sanctum",
    "name": "Sanctuaire perdu",
    "platforms": ("darwin", "win32"),
    "launch": lambda: App().run(),
}


class App:
    def __init__(self, x=80, y=80):
        import tkinter as tk
        import panelx
        self.root = tk.Tk()
        self.root.withdraw()
        self.root.bind("<Escape>", lambda e: self.root.destroy())
        self._restore = self.show_picker  # the view to re-show after the bubble
        self.panel = panelx.Panel(self.root, alpha=0.95)
        self.show_picker()
        self.panel.move(x, y)
        self._hidden = False
        self._q = queue.Queue()  # pynput fires on its own thread; hand work to the GUI thread
        self._hk = hotkeys.start(
            {HOTKEY: self.toggle, HOTKEY_DETECT: self.detect}, self._q.put)
        self._poll()

    def show_picker(self, status=None):
        self._restore = self.show_picker
        self.panel.set_alpha(0.95)
        self.panel.show(*build_picker(
            self.show_candidates, self.quit, self.minimize, self.detect, status))

    def detect(self):
        """Grab the screen, read the doors, jump straight to the candidate plans."""
        self._hidden = False
        try:
            res = sanctum_detect.detect_doors(sanctum_detect.capture())
        except Exception:
            self.show_picker("Capture impossible \u2014 autorise l'Enregistrement de l'ecran")
            return
        if res:
            self.show_candidates(res[2])
        else:
            self.show_picker("Portes non detectees \u2014 ouvre la map puis reessaie")

    def show_candidates(self, octant):
        self._restore = lambda: self.show_candidates(octant)
        self.panel.set_alpha(0.95)
        self.panel.show(*build_candidates(
            octant, self.show_map, self.show_picker, self.quit, self.minimize))

    def show_map(self, plan):
        self._restore = lambda: self.show_map(plan)
        self.panel.set_alpha(0.8)  # more see-through: read the map over the game
        self.panel.show(*build_map(
            plan, lambda: self.show_candidates(data.direction_of(plan)), self.quit, self.minimize))

    def minimize(self):
        self.panel.show(*build_bubble(self._restore))

    def _poll(self):
        """Run callbacks queued by the hotkey thread on the GUI thread (Tk is not
        thread-safe, so the pynput thread only ever touches the queue)."""
        try:
            while True:
                self._q.get_nowait()()
        except queue.Empty:
            pass
        self.root.after(60, self._poll)

    def toggle(self):
        """Global-hotkey hide/show: full hide <-> the last view shown."""
        if self._hidden:
            self._restore()
        else:
            self.panel.hide()
        self._hidden = not self._hidden

    def quit(self):
        if getattr(self, "_hk", None):
            self._hk.stop()
        self.root.destroy()

    def run(self):
        self.root.mainloop()


if __name__ == "__main__":
    if "--render" in sys.argv:
        out = sys.argv[sys.argv.index("--render") + 1]
        os.makedirs(out, exist_ok=True)
        noop = lambda *a: None
        build_picker(noop, noop, noop, noop)[0].save(os.path.join(out, "picker.png"))
        build_candidates("E", noop, noop, noop, noop)[0].save(os.path.join(out, "candidates_E.png"))
        build_map(32, noop, noop, noop)[0].save(os.path.join(out, "map_32.png"))
        build_bubble(noop)[0].save(os.path.join(out, "bubble.png"))
        print("rendered to", out)
    else:
        App().run()
