"""Synthetic image checks; these do not establish real-marble accuracy."""
import unittest
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
try:
    import cv2
    import numpy as np
except ImportError:
    cv2 = None
from marble_detect.detector import detect_rgb


@unittest.skipIf(cv2 is None, 'OpenCV required for image tests')
class ContourTests(unittest.TestCase):
    def scene(self):
        return np.full((180, 320, 3), 100, dtype=np.uint8)

    def test_empty_and_rectangles_rejected(self):
        img = self.scene()
        self.assertEqual(detect_rgb(img), [])
        cv2.rectangle(img, (40, 40), (80, 80), (230, 230, 230), -1)
        self.assertEqual(detect_rgb(img), [])

    def test_three_colors_including_dark_and_blurred_green(self):
        img = self.scene()
        cv2.circle(img, (65, 90), 30, (15, 65, 45), -1)
        cv2.circle(img, (150, 60), 13, (110, 15, 35), -1)
        cv2.circle(img, (240, 90), 20, (160, 150, 15), -1)
        img = cv2.GaussianBlur(img, (7, 7), 2)
        found = detect_rgb(img)
        self.assertEqual({c.color for c in found}, {'green', 'red', 'yellow'})
        self.assertEqual(len(found), 3)

    def test_red_hue_wrap_and_reflection_hole(self):
        for hue in (2, 175):
            hsv = np.zeros((180, 320, 3), dtype=np.uint8)
            hsv[:, :, 2] = 100
            cv2.circle(hsv, (100, 90), 20, (hue, 200, 150), -1)
            cv2.circle(hsv, (97, 85), 5, (0, 0, 240), -1)
            found = detect_rgb(cv2.cvtColor(hsv, cv2.COLOR_HSV2RGB))
            self.assertEqual(len(found), 1)
            self.assertEqual(found[0].color, 'red')

    def test_tiny_noise_colored_rectangle_and_long_cable_rejected(self):
        img = self.scene()
        cv2.circle(img, (20, 20), 2, (255, 0, 0), -1)
        cv2.rectangle(img, (40, 40), (80, 80), (255, 0, 0), -1)
        cv2.rectangle(img, (120, 40), (126, 140), (0, 180, 0), -1)
        self.assertEqual(detect_rgb(img), [])
