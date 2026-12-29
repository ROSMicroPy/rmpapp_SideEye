"""HSV color candidates for red, yellow and green marbles."""
import math

WIDTH = 320
HEIGHT = 180
CAMERA_FPS = 60
EXPOSURE_US = None  # Auto exposure initially; use short manual exposure in bright light.
GAIN = None
MIN_RADIUS = 3
MAX_RADIUS = 65
BOX_PADDING = 3
# OpenCV HSV: hue 0..179. Red wraps around zero.
COLOR_RANGES = {
    "red": (((0, 65, 20), (12, 255, 255)), ((165, 65, 20), (179, 255, 255))),
    "yellow": (((18, 65, 25), (35, 255, 255)),),
    "green": (((36, 65, 20), (95, 255, 255)),),
}
MIN_COLOR_AREA = 100
MIN_EXTENT = 0.55
MIN_CIRCULARITY = 0.45
MIN_ASPECT = 0.55
MAX_CONTOURS = 64
MAX_CANDIDATES = 16


class Candidate:
    def __init__(self, x, y, radius, score, color=None):
        self.color = color
        self._x, self._y, self._r, self._score = x, y, radius, score

    def x(self): return self._x
    def y(self): return self._y
    def r(self): return self._r
    def magnitude(self): return self._score  # Shape score 0..1000, not probability.


def detect_marbles(frame):
    from maix import image
    # Borrow RGB pixels while frame remains alive; processing never modifies them.
    return detect_rgb(image.image2cv(frame, ensure_bgr=False, copy=False))


def detect_rgb(rgb):
    import cv2
    # Native image operations only; no Canny, radius sweep or per-pixel Python.
    hsv = cv2.cvtColor(rgb, cv2.COLOR_RGB2HSV)
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3))
    candidates = []
    for color, ranges in COLOR_RANGES.items():
        mask = cv2.inRange(hsv, *ranges[0])
        for bounds in ranges[1:]:
            mask = cv2.bitwise_or(mask, cv2.inRange(hsv, *bounds))
        mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, kernel)
        contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        for contour in sorted(contours, key=cv2.contourArea, reverse=True)[:MAX_CONTOURS]:
            area = cv2.contourArea(contour)
            if area < MIN_COLOR_AREA:
                continue
            bx, by, w, h = cv2.boundingRect(contour)
            if min(w, h) / max(w, h) < MIN_ASPECT or area / (w * h) < MIN_EXTENT:
                continue
            perimeter = cv2.arcLength(contour, True)
            circularity = 4 * math.pi * area / (perimeter * perimeter) if perimeter else 0
            if circularity < MIN_CIRCULARITY:
                continue
            # Reject solid rectangles without demanding a perfect circle outline.
            if len(cv2.approxPolyDP(contour, 0.025 * perimeter, True)) < 5:
                continue
            (x, y), radius = cv2.minEnclosingCircle(contour)
            if not MIN_RADIUS <= radius <= MAX_RADIUS:
                continue
            candidates.append(Candidate(round(x), round(y), max(1, round(radius)),
                                        round(1000 * min(1, circularity)), color))
    selected = []
    for candidate in sorted(candidates, key=lambda c: c.magnitude(), reverse=True):
        if any((candidate.x()-other.x())**2 + (candidate.y()-other.y())**2
               < (0.6 * max(candidate.r(), other.r()))**2 for other in selected):
            continue
        selected.append(candidate)
        if len(selected) >= MAX_CANDIDATES:
            break
    return selected


def bounding_box(circle, width, height):
    """Return a padded rectangle clipped to the captured image."""
    radius = circle.r() + BOX_PADDING
    left = max(0, circle.x() - radius)
    top = max(0, circle.y() - radius)
    right = min(width - 1, circle.x() + radius)
    bottom = min(height - 1, circle.y() + radius)
    return left, top, right - left + 1, bottom - top + 1

