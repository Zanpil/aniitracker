"""Find the orange and blue doors on the in-game map and turn their relative position
into a compass octant (N, NE, E, ...). Same approach as cards.py: grab the screen,
convert to HSV, threshold a colour, keep the biggest blob.

Runs on macOS and Windows (PIL.ImageGrab + OpenCV). The HSV ranges below are
PLACEHOLDERS: calibrate them on a real in-game map screenshot with
    python sanctum_detect.py path/to/screenshot.png
and adjust ORANGE / BLUE until it prints the two centroids and the right octant.

shortcut: full-screen grab, no map-region crop and no multi-monitor handling yet;
add a region once the colours are calibrated. macOS needs Screen Recording permission
for ImageGrab to return real pixels (System Settings > Privacy & Security).
"""
import math
import sys

import cv2
import numpy as np

# OpenCV HSV: H 0-179, S/V 0-255. Placeholder ranges — calibrate on a real map.
ORANGE = ((8, 120, 150), (24, 255, 255))
BLUE = ((95, 110, 110), (128, 255, 255))

MIN_AREA = 25  # ignore colour specks smaller than this (px)

# anchor angles, degrees, math convention (east = 0, north = 90, counter-clockwise)
ANCHORS = {"E": 0, "NE": 45, "N": 90, "NO": 135, "O": 180, "SO": 225, "S": 270, "SE": 315}


def _centroid(hsv, lo, hi):
    mask = cv2.inRange(hsv, np.array(lo, np.uint8), np.array(hi, np.uint8))
    cnts, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if not cnts:
        return None
    c = max(cnts, key=cv2.contourArea)
    if cv2.contourArea(c) < MIN_AREA:
        return None
    m = cv2.moments(c)
    return (m["m10"] / m["m00"], m["m01"] / m["m00"])


def octant(orange_xy, blue_xy):
    """Compass direction of the blue door relative to the orange door."""
    east = blue_xy[0] - orange_xy[0]
    north = orange_xy[1] - blue_xy[1]  # screen y grows downward
    if east == 0 and north == 0:
        return None
    ang = math.degrees(math.atan2(north, east)) % 360
    return min(ANCHORS, key=lambda k: min((ang - ANCHORS[k]) % 360, (ANCHORS[k] - ang) % 360))


def detect_doors(bgr):
    """bgr: an OpenCV image. Returns (orange_xy, blue_xy, octant) or None."""
    hsv = cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV)
    o = _centroid(hsv, *ORANGE)
    b = _centroid(hsv, *BLUE)
    if o is None or b is None:
        return None
    return o, b, octant(o, b)


def capture():
    """Grab the whole screen as an OpenCV BGR image (macOS + Windows)."""
    from PIL import ImageGrab

    rgb = np.asarray(ImageGrab.grab())
    return cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)


def _selftest():
    dirs = {"E": (1, 0), "NE": (1, 1), "N": (0, 1), "NO": (-1, 1),
            "O": (-1, 0), "SO": (-1, -1), "S": (0, -1), "SE": (1, -1)}
    for d, (ex, ny) in dirs.items():
        img = np.zeros((400, 400, 3), np.uint8)
        ox, oy = 200, 200
        bx, by = ox + ex * 110, oy - ny * 110
        cv2.circle(img, (ox, oy), 18, (0, 140, 255), -1)   # orange door (BGR)
        cv2.circle(img, (bx, by), 18, (255, 120, 0), -1)   # blue door (BGR)
        res = detect_doors(img)
        assert res and res[2] == d, f"{d}: got {res}"
    print("detect self-test OK (8 octants)")


if __name__ == "__main__":
    if len(sys.argv) > 1:
        bgr = cv2.imread(sys.argv[1])
        if bgr is None:
            sys.exit(f"cannot read {sys.argv[1]}")
        print(detect_doors(bgr))
    else:
        _selftest()
