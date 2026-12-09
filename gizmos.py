"""Holo-gizmos gathered during a run of the holo-combat simulator, shown in a panel: in the game
they are three clicks away, in a menu.

A run hands gizmos out three ways, all read on the screen:
- « CHOISIR UN HOLO-GIZMO », three cards. The one picked is drawn larger (its « Possédé » 17 px
  lower): the one so when the screen closes is the one confirmed. « Réinitialiser » deals three new
  cards while the screen stays (its buttons do), so nothing is taken then; its cards can stay large
  until the cursor passes over them, and a cyan arrow above the one under the cursor tells them apart. Between two screens (two picks in a row
  after an Alpha), cards and buttons leave for ~0.35 s while the title fades: the first one closed.
- « HOLO-GIZMO OBTENU », one card, given (a truce event...).
- the shop: a gizmo bought shows a line « Vigueur corporelle X1 » at the top of the screen.
Each card also tells how many gizmos of its type the player has (« Possédé : 3 »): fewer than the
panel holds means the panel holds an older run.

Gizmos and types come from the game's files (random_buff_data, rogue_buff_extend): 7 types of 11
gizmos. The 11th of each, gold, is taken up to 3 times, its card then named « … α », « … – Suprême »;
the others once. Only the screen is read, never the game's process.
"""
import ctypes, os, re, threading, time, traceback
import cv2
import numpy as np

import cards
import floraison

TYPES = ["Énergie", "Surtension", "Défense", "Vitalité", "Protection", "Vaillance", "Richesse"]
GIZMOS = [  # per type, as in random_buff_data: 6 blue, 4 purple, 1 gold
    ["Frappe pulvérisante", "Convergence des sens", "Frappe concentrée", "Charge stable", "Force superposée",
     "Extension d'énergie", "Expansion", "Alimentation sans perte", "Frappes consécutives",
     "Bénédiction de protection", "Brassard énergisant"],
    ["Frappe de rupture", "Hyper sens", "Impact concentré", "Puissance cumulative", "Démarrage énergique",
     "Alimentation stable", "Coût nul", "Boost de vitalité", "Téméraire", "Érosion élémentaire",
     "Moteur de déferlement"],
    ["Protection", "Bouclier à charge", "Métal raffiné", "Vengeance", "Résolution défensive", "Résilience",
     "Bombe puissante", "Entraînement intensif", "Défense sans faille", "Bastion de fer",
     "Barrière réfléchissante"],
    ["Soin protecteur", "Repos et récupération", "Vigueur corporelle", "Renforcement matriciel",
     "Traitement d'urgence", "Réserve de soin", "Bouclier surchargé", "Calme guerrier",
     "Amplificateur de rebond", "Situation critique", "Réparation matricielle"],
    ["Corps de fer", "Charge de proximité", "Chaleur brûlante", "La meilleure attaque, c'est la défense",
     "Chaleur croissante", "Entraînement défensif", "Propagation des flammes", "Champ d'annulation",
     "Volonté implacable", "Indestructible", "Armure au halo ardent"],
    ["Potentiel du désespoir", "Bastion ultime", "Déferlement de désespoir", "Charge d'adversité",
     "Sang bouillonnant", "Douleur à retardement", "Pas de repli", "Parade d'adversité",
     "Déferlement d'adversité", "Dernière résistance", "Masque de ferveur"],
    ["Fragment de bon I", "Fragment de bon II", "Rabais d'adhésion", "Argent durement gagné",
     "Intérêts composés", "Aimant à pièces", "Chasseur de primes", "Valeur croissante", "Capital de CRIT",
     "Argent donné", "Dé intuitif"],
]
TYPE_OF = {g: t for t, names in enumerate(GIZMOS) for g in names}
GOLD = {names[-1] for names in GIZMOS}
GOLD_MAX = 3
# a gold gizmo's card at its 2nd and 3rd level (rogue_buff_extend)
LEVELS = {f"{g} {s}": g for g in GOLD for s in ("α", "– Suprême")}
LEVELS.update({"Barrière réfléchissante – Mod": "Barrière réfléchissante", "Dé intuitif - Final": "Dé intuitif"})
NAMES = list(TYPE_OF) + list(LEVELS)

TITLE = os.path.join(cards.HERE, "images", "gizmo_titre.png")        # « HOLO-GIZMO », in both titles
CONFIRM = os.path.join(cards.HERE, "images", "gizmo_confirmer.png")  # « Confirmer » under the cards
X1 = os.path.join(cards.HERE, "images", "gizmo_x1.png")              # end of a shop line
POSSEDE = os.path.join(cards.HERE, "images", "gizmo_possede.png")    # « Possédé » on a card's foot
# 1440p, (x, y, width, height), measured on the run of 08/12
TITLE_AREA = (500, 40, 1600, 120)
BUTTONS = (700, 1230, 1150, 140)
CARDS = (540, 230, 1480, 870)    # the three cards: arrow, names, « Possédé »
TOASTS = (640, 190, 1280, 200)   # the shop's « … X1 » lines
OBTAINED_X = 1130                # « HOLO-GIZMO » starts left of it in « HOLO-GIZMO OBTENU »
COLUMNS = (236, 738, 1240)       # card centres in CARDS (x 776 / 1278 / 1780); the given card: the middle
HALF = 235
ARROW_ROWS, NAME_ROWS, FOOT_ROWS = (0, 70), (100, 230), (760, 870)
LARGER = 12                      # « Possédé » of the card picked: 17 px lower; under the cursor only: 7


def gizmo_name(text):
    """The gizmo named in what the text recognition read (a long name takes two lines), or None."""
    name = floraison.closest(" ".join(line.strip() for line in text.split("|")), NAMES, 0.75)
    return LEVELS.get(name, name)


def owned(text):
    """« Surtension | Possédé : 3 » as read: 3, or None. A 0 is often read « O »."""
    m = re.search(r"poss\w*[\s.:*]*([\do]+)", floraison.plain(text))
    return int(m.group(1).replace("o", "0")) if m else None


def signature(crop):
    """Thumbnail of the white text of a crop: the cards' shimmer behind it does not change it."""
    hsv = cv2.cvtColor(crop, cv2.COLOR_BGR2HSV)
    white = ((hsv[..., 2] > 200) & (hsv[..., 1] < 60)).astype(np.float32)
    return cv2.resize(white, (48, 12), interpolation=cv2.INTER_AREA)


class Tracker:
    """Feed it the screen, at 1440p, through `look(area)`; `step` returns what it saw taken:
    ("gizmo", name, how, key) with how « choix », « obtenu » or « boutique » (key: the three cards
    of a choice, the same if that screen closes again), and ("owned", {type: n}) read on cards."""

    def __init__(self, ocr):
        self.ocr = ocr
        title = cv2.imread(TITLE, cv2.IMREAD_GRAYSCALE)
        # « HOLO-GIZMO OBTENU » is drawn 2 % larger
        self.titles = [title, cv2.resize(title, None, fx=1.02, fy=1.02, interpolation=cv2.INTER_CUBIC)]
        self.confirm = cv2.imread(CONFIRM, cv2.IMREAD_GRAYSCALE)
        self.x1 = cv2.imread(X1, cv2.IMREAD_GRAYSCALE)
        self.possede = cv2.imread(POSSEDE, cv2.IMREAD_GRAYSCALE)
        self.seen = {}       # crop slot: (signature, value read)
        self.pick = None     # (three names, column picked), last seen on the choice screen
        self.counted = None  # cards whose « Possédé » was given
        self.feet = None     # (cards, « Possédé » read): given when read the same twice
        self.toasted = set() # gizmos on the shop's lines at the last look
        self.recent = {}     # (name, how): time given, against a card or a line read twice

    def kind(self, band):
        """« choix », « obtenu » or None, from the title band."""
        g = cv2.cvtColor(band, cv2.COLOR_BGR2GRAY)
        best, x = max((cv2.minMaxLoc(cv2.matchTemplate(g, t, cv2.TM_CCOEFF_NORMED))[1::2] for t in self.titles),
                      key=lambda r: r[0])
        if best < 0.7:
            return None
        return "obtenu" if TITLE_AREA[0] + x[0] < OBTAINED_X else "choix"

    def found(self, img, tpl):
        return cv2.matchTemplate(cv2.cvtColor(img, cv2.COLOR_BGR2GRAY), tpl, cv2.TM_CCOEFF_NORMED).max() >= 0.7

    @staticmethod
    def arrow(cards_img):
        """Column (0..2) of the cyan arrow above the cards, or None."""
        hsv = cv2.cvtColor(cards_img[ARROW_ROWS[0]:ARROW_ROWS[1]], cv2.COLOR_BGR2HSV)
        cyan = (np.abs(hsv[..., 0].astype(int) - 89) < 8) & (hsv[..., 1] > 110) & (hsv[..., 2] > 200)
        xs = np.nonzero(cyan.sum(axis=0) >= 2)[0]
        if cyan.sum() < 80 or xs.max() - xs.min() > 60:  # the arrow: ~350 px, 30 wide
            return None
        x = np.median(xs)
        return min(range(3), key=lambda i: abs(COLUMNS[i] - x))

    def larger(self, cards_img):
        """Columns of the cards drawn larger, from where their « Possédé » is; [] when unsure."""
        g = cv2.cvtColor(cards_img[FOOT_ROWS[0] - 30:], cv2.COLOR_BGR2GRAY)
        ys = []
        for cx in COLUMNS:
            _, score, _, (_, y) = cv2.minMaxLoc(cv2.matchTemplate(g[:, cx - HALF:cx + HALF], self.possede,
                                                                  cv2.TM_CCOEFF_NORMED))
            if score < 0.5:  # cards moving
                return []
            ys.append(y)
        return [c for c, y in enumerate(ys) if y - min(ys) >= LARGER]

    def picked(self, cards_img):
        """Column of the card picked, or None: the larger one; of several, the one under the arrow, or
        the one picked before."""
        large = self.larger(cards_img)
        if len(large) == 1:
            return large[0]
        arrow = self.arrow(cards_img)
        if arrow in large:
            return arrow
        return self.pick[1] if self.pick and self.pick[1] in large else None

    def read(self, slot, crop, interpret):
        """Read a crop again only when its text changed on screen, or was not understood."""
        sig = signature(crop)
        old, value = self.seen.get(slot, (None, None))
        if old is not None and np.abs(sig - old).mean() < 0.03:
            return value
        value = interpret(self.ocr.read(crop))
        if value is None:
            self.seen.pop(slot, None)
        else:
            self.seen[slot] = (sig, value)
        return value

    def card(self, img, column):
        cx = COLUMNS[column]
        return self.read(("name", column), img[NAME_ROWS[0]:NAME_ROWS[1], cx - HALF:cx + HALF], gizmo_name)

    def give(self, out, t, name, how, key=None):
        # a choice gives once per screen; a given card or a shop line stays on screen a while
        if how != "choix" and t - self.recent.get((name, how), -1e9) < 10:
            return
        self.recent[(name, how)] = t
        out.append(("gizmo", name, how, key))

    def count(self, out, img, names):
        """Gizmos of each type, as the cards of a choice tell, once per set of cards (before the
        one taken: it is given when the screen closes). Read afresh, and the same twice: cards dealt
        by « Réinitialiser » show their name before their number, and only a digit changes."""
        if names == self.counted:
            return
        n = [owned(self.ocr.read(img[FOOT_ROWS[0]:FOOT_ROWS[1], cx - HALF:cx + HALF])) for cx in COLUMNS]
        if None in n:
            return
        if self.feet == (names, n):
            self.counted = names
            out.append(("owned", {TYPE_OF[name]: k for name, k in zip(names, n)}))
        self.feet = (names, n)

    def step(self, look, t):
        out = []
        kind = self.kind(look(TITLE_AREA))
        if kind == "choix" and self.found(look(BUTTONS), self.confirm):
            img = look(CARDS)
            names = tuple(self.card(img, c) for c in range(3))
            if self.pick and any(n and n != p for n, p in zip(names, self.pick[0])):
                self.pick = None  # « Réinitialiser » dealt other cards
            if None not in names:
                column = self.picked(img)
                if column is not None:
                    self.pick = (names, column)
                self.count(out, img, names)
        else:
            if self.pick:  # the choice closed: the card picked is taken
                names, column = self.pick
                self.give(out, t, names[column], "choix", "|".join(names))
                self.pick = None
            if kind == "obtenu":
                img = look(CARDS)
                name = self.card(img, 1)
                if name:
                    self.give(out, t, name, "obtenu")
        if kind is None:
            self.seen = {}
            self.counted = self.feet = None
        # each line read alone, at the height of its « X1 »: the shop's white icons around keep the
        # whole band from being read. Afresh (one line weighs too little for signature()), and taken
        # when read on two looks running, as a line sliding in is misread.
        toasts, lines = look(TOASTS), set()
        score = cv2.matchTemplate(cv2.cvtColor(toasts, cv2.COLOR_BGR2GRAY), self.x1, cv2.TM_CCOEFF_NORMED)
        ys = np.nonzero(score.max(axis=1) >= 0.65)[0]
        for k, y in enumerate(ys):
            if k and y - ys[k - 1] <= 15:  # the same line
                continue
            text = self.ocr.read(toasts[max(0, y - 8):y + self.x1.shape[0] + 8])
            name = gizmo_name(re.sub(r"\s+X[1Il].*$", "", text))  # « X1 » is sometimes read « XI a »
            if name:
                lines.add(name)
        for name in lines & self.toasted:
            self.give(out, t, name, "boutique")
        self.toasted = lines
        self.recent = {k: v for k, v in self.recent.items() if t - v < 10}
        return out

    @property
    def busy(self):
        """A choice is on screen: look often, its close can last 0.35 s."""
        return self.pick is not None or self.counted is not None


class Run:
    """The gizmos of the run: [{"name", "how", "ts", "key"}] in the order taken."""

    def __init__(self, items=()):
        self.items = list(items)

    def count(self, name):
        return sum(i["name"] == name for i in self.items)

    def add(self, name, how, ts, key=None):
        """Take a gizmo; False if it can't be taken again (a gold one 3 times, the others once)."""
        if key and self.items and self.items[-1].get("key") == key:
            self.items.pop()  # the same choice closed again, after a look at the Gizmo menu
        if self.count(name) >= (GOLD_MAX if name in GOLD else 1):
            return False
        self.items.append({"name": name, "how": how, "ts": round(ts, 1), "key": key})
        return True

    def types(self):
        n = [0] * len(TYPES)
        for i in self.items:
            n[TYPE_OF[i["name"]]] += 1
        return n

    def check(self, owned):
        """Cards tell how many gizmos of their type the player has: fewer than this run holds, it
        is an older run. Empties it then, and says so."""
        mine = self.types()
        if any(k < mine[t] for t, k in owned.items()):
            self.items = []
            return True
        return False

    def summary(self):
        """[(type, how many, [(gizmo, times, rarity 0 blue / 1 purple / 2 gold)])], types with
        most gizmos first, gizmos in the order taken."""
        out = []
        for t, n in sorted(enumerate(self.types()), key=lambda tn: (-tn[1], tn[0])):
            if n:
                names = dict.fromkeys(i["name"] for i in self.items if TYPE_OF[i["name"]] == t)
                out.append((TYPES[t], n, [(g, self.count(g), 2 if g in GOLD else GIZMOS[t].index(g) // 6)
                                          for g in names]))
        return out


class Watcher(threading.Thread):
    """Looks for the gizmo screens and the shop's lines 4 times a second while the game is in front,
    10 while a choice is on screen. Posts ("gizmo", name, how, key, ts) and ("owned", {type: n}).
    `zones`: the screen rectangles read (see cards.Watcher)."""

    def __init__(self, out, game_pid):
        super().__init__(daemon=True)
        self.out, self.game_pid = out, game_pid
        u = ctypes.windll.user32
        self.client = (0, 0, u.GetSystemMetrics(0), u.GetSystemMetrics(1))
        self.seen_screen = 0.0

    @property
    def zones(self):
        areas = [TITLE_AREA, TOASTS] + ([BUTTONS, CARDS] if time.time() - self.seen_screen < 3 else [])
        rects = [cards.Watcher.rect(self.client, a) for a in areas]
        return [(x, y, x + w, y + h) for x, y, w, h in rects]

    def run(self):
        if any(cv2.imread(p) is None for p in (TITLE, CONFIRM, X1, POSSEDE)):
            self.out.put(("err", "gizmos : images/gizmo_*.png manquant"))
            return
        tracker, screens, client, pid, pid_checked = None, {}, None, None, 0.0
        failed = False
        while True:
            try:
                time.sleep(0.1 if tracker and tracker.busy else 0.25)
                if time.time() - pid_checked > 5:
                    pid, pid_checked = self.game_pid(), time.time()
                where = cards.game_client(pid) if pid else None
                if where is None:
                    client = None
                    continue
                if where != client:
                    client = self.client = where
                    for sc in screens.values():
                        sc.close()
                    screens = {a: cards.Screen(*cards.Watcher.rect(client, a))
                               for a in (TITLE_AREA, BUTTONS, CARDS, TOASTS)}
                tracker = tracker or Tracker(floraison.Ocr())
                for e in tracker.step(lambda a: cards.Watcher.look(screens[a], a), time.time()):
                    self.seen_screen = time.time()
                    self.out.put(e + (time.time(),) if e[0] == "gizmo" else e)
                if tracker.busy:
                    self.seen_screen = time.time()
                if failed:
                    self.out.put(("ok", "gizmos"))
                    failed = False
            except Exception as e:
                self.out.put(("err", f"gizmos : {e}", traceback.format_exc()))
                failed = True
                if tracker:
                    tracker.ocr.close()
                tracker = None
                time.sleep(5)
