"""Detects photos whose subject is people (portraits, events, close-up groups). The wallpapers must show views and places.

Uses OpenCV's YuNet face detector (tools/yunet.onnx, MIT licence, from opencv_zoo)."""
import os

import cv2
import numpy as np

MODEL = os.path.join(os.path.dirname(os.path.abspath(__file__)), "yunet.onnx")


def has_people(im, min_face=0.04, score=0.7):
    """True when a face is at least `min_face` of the picture height: a person is the subject, not a speck in a landscape."""
    img = cv2.cvtColor(np.array(im.convert("RGB")), cv2.COLOR_RGB2BGR)
    h, w = img.shape[:2]
    if w > 960:
        img = cv2.resize(img, (960, round(h * 960 / w)))
        h, w = img.shape[:2]
    det = cv2.FaceDetectorYN.create(MODEL, "", (w, h), score, 0.3, 50)
    _, faces = det.detect(img)
    return faces is not None and any(f[3] >= h * min_face for f in faces)
