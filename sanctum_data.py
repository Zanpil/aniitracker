"""Facts for the Lost Sanctum egg hunt (Chaos / Nightmare), from aniimotools.dev.

Chaos and Nightmare draw the same 22 hand-drawn plans. A plan is identified by where
the BLUE door sits relative to the ORANGE door (your spawn room) on the in-game map.
These are game facts (plan number, blue-door direction, gold-key rooms), not the site's
artwork. The hand-drawn map images are NOT bundled here (third-party author's work).

shortcut: Chaos/Nightmare set only (22 plans); the Beginner/Hard sets differ and are
not listed yet. Add them once the map source is settled.
"""

# compass octant -> plan numbers (Chaos/Nightmare set, 22 plans)
BY_DIRECTION = {
    "N": [39, 77, 79, 80],
    "NE": [35, 38],
    "E": [32, 33, 75, 76],
    "SE": [37],
    "S": [34, 71, 72, 78],
    "SO": [61],
    "O": [36, 40, 73],
    "NO": [31, 62, 74],
}

DIRECTION_FR = {
    "N": "nord", "NE": "nord-est", "E": "est", "SE": "sud-est",
    "S": "sud", "SO": "sud-ouest", "O": "ouest", "NO": "nord-ouest",
}

# gold-key ("salle a cle doree") rooms per plan
KEY_ROOMS = {
    31: 3, 32: 2, 33: 2, 34: 2, 35: 2, 36: 2, 37: 2, 38: 2, 39: 3, 40: 3,
    61: 2, 62: 2, 71: 3, 72: 3, 73: 3, 74: 3, 75: 3, 76: 3, 77: 3, 78: 3,
    79: 3, 80: 3,
}

# clockwise from north, for laying out a compass
ORDER = ["N", "NE", "E", "SE", "S", "SO", "O", "NO"]


def candidates(octant):
    return BY_DIRECTION.get(octant, [])


def direction_of(plan):
    for d, plans in BY_DIRECTION.items():
        if plan in plans:
            return d
    return None
