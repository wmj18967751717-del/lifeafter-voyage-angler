"""A small YOLOv8 head for the reward banner overlapping the fight rail."""
from pathlib import Path

import cv2
import numpy as np


class OccludedFight:
    def __init__(self, fish_template):
        self.net = None
        self.unavailable = False
        angles = np.deg2rad(np.arange(208, 335, 6))
        self.arc = np.column_stack((np.cos(angles), np.sin(angles)))
        # At the upper edge of an opaque banner the dorsal fin can be the only
        # visible part. Reuse the same HUD silhouette as the clear-rail tracker.
        self.fins = [fish_template[:height, :32].copy() for height in (7, 10, 15)]
        self.tip = fish_template[:5, :32].copy()

    @staticmethod
    def has_banner(hsv):
        # A reward spans much more of a horizontal row than the isolated ring.
        region = hsv[203:335:2, 325:656:2]
        warm = cv2.inRange(region, (4, 46, 51), (43, 255, 255))
        # Shorter names and darker catch illustrations leave less gold exposed.
        return np.count_nonzero(np.count_nonzero(warm, axis=1) >= 76) >= 4

    def load(self):
        if self.net is None and not self.unavailable:
            try:
                self.net = cv2.dnn.readNetFromONNX(str(Path(__file__).with_name("rail.onnx")))
            except cv2.error:
                self.unavailable = True
        return self.net

    def upper_rim(self, gray, x, y, diameter):
        # The reward often covers the middle but leaves the upper arc visible.
        radius = diameter / 2
        for offset in (-3, 0, 3):
            inner = np.rint(self.arc * (radius + offset - 2) + (x, y)).astype(int)
            outer = np.rint(self.arc * (radius + offset + 2) + (x, y)).astype(int)
            contrast = np.abs(gray[inner[:, 1], inner[:, 0]].astype(int)
                              - gray[outer[:, 1], outer[:, 0]])
            if np.count_nonzero(contrast >= 16) >= 8:
                return True
        return False

    def exposed_fish(self, image, row, candidates):
        peaks = []
        tip_x = None
        for fin in [self.tip, *self.fins]:
            height, width = fin.shape
            strip = image[row-25:row-12+height, 270:699, 0]
            scores = cv2.matchTemplate(strip, fin, cv2.TM_CCOEFF_NORMED)
            _, score, _, (x, y) = cv2.minMaxLoc(scores)
            patch = strip[y:y+height, x:x+width]
            contrast = patch[fin >= 180].mean() - patch[fin <= 105].mean()
            # A distinct sloping head can survive an almost opaque banner even
            # when YOLO has no plausible fish box. Reject competing text peaks.
            if height in (5, 7) and score >= (.88 if height == 5 else .70) and contrast >= 49:
                scores[:, max(0, x-14):x+15] = 0
                if score-float(scores.max()) >= .10:
                    if height == 5:
                        tip_x = x + 290
                    elif tip_x is not None and abs(tip_x-(x+290)) <= 3:
                        return float((tip_x+x+290)/2)
            if height == 5:
                continue
            if score >= .67 and contrast >= 50:
                peaks.append(x + 290)
        # The model and at least two different fin depths must agree. Letters,
        # coins and the pictured catch can all give isolated bright peaks.
        for fx in candidates:
            agreeing = [px for px in peaks if abs(px - fx) <= 15]
            if len(agreeing) >= 2 and max(agreeing)-min(agreeing) <= 6:
                return float((fx + np.median(agreeing)) / 2)
        return None

    def locate(self, image, gray):
        net = self.load()
        if net is None:
            return None
        # A fixed crop in the same coordinates used by the original tracker.
        crop = cv2.resize(image[176:368, 240:720], (288, 115))
        padded = cv2.copyMakeBorder(crop, 6, 7, 0, 0, cv2.BORDER_CONSTANT,
                                    value=(114, 114, 114))
        try:
            net.setInput(cv2.dnn.blobFromImage(padded, 1/255., swapRB=True))
            predictions = net.forward()[0].T
        except cv2.error:
            self.net = None
            self.unavailable = True
            return None
        rings = predictions[predictions[:, 4] >= .60]
        for ring in rings[np.argsort(-rings[:, 4])]:
            x, y, w, h = ring[:4] / .6
            x, y = x + 240, y + 166
            if not (290 <= x <= 675 and 190 <= y <= 350 and
                    48 <= w <= 85 and 48 <= h <= 85 and self.upper_rim(gray, x, y, (w+h)/2)):
                continue
            fish = predictions[predictions[:, 5] >= .04]
            candidates = []
            for target in fish[np.argsort(-fish[:, 5])]:
                fx, fy, fw, fh = target[:4] / .6
                fx, fy = fx + 240, fy + 166
                if 270 <= fx <= 699 and abs(fy-y) <= 10 and 19 <= fw <= 58 and 18 <= fh <= 55:
                    if target[5] >= .55:
                        return float(x), round(float(y)), float(fx)
                    candidates.append(fx)
            row = round(float(y))
            return float(x), row, self.exposed_fish(image, row, candidates)
        return None
