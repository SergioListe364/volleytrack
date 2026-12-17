"""Vídeo sintético para probar el análisis sin necesitar un partido real."""
from __future__ import annotations

from pathlib import Path

import numpy as np

RALLIES = [(4.0, 14.0), (22.0, 30.0), (38.0, 50.0)]
CORNERS = [[0.35, 0.30], [0.65, 0.30], [0.90, 0.90], [0.10, 0.90]]


def make_video(path: Path, duration: float = 56.0, fps: int = 15, size=(640, 360)) -> Path:
    import cv2

    w, h = size
    out = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), fps, (w, h))
    base = np.full((h, w, 3), (60, 120, 60), np.uint8)
    poly = (np.array(CORNERS) * [w, h]).astype(np.int32)
    cv2.fillPoly(base, [poly], (90, 150, 200))
    cv2.polylines(base, [poly], True, (255, 255, 255), 2)
    rng = np.random.default_rng(1)
    for i in range(int(duration * fps)):
        t = i / fps
        frame = base.copy()
        active = next(((a, b) for a, b in RALLIES if a <= t <= b), None)
        for k in range(12):
            # jugadores: se mueven mucho durante el rally y casi nada fuera
            amp = 40 if active else 1
            cx = int(w * (0.25 + 0.05 * k) + amp * np.sin(t * 3 + k))
            cy = int(h * (0.4 if k < 6 else 0.75) + amp * 0.5 * np.cos(t * 2.5 + k))
            cv2.rectangle(frame, (cx - 6, cy - 22), (cx + 6, cy + 22), (30, 30, 160) if k < 6 else (160, 60, 30), -1)
        if active:
            a, b = active
            phase = ((t - a) % 2.0) / 2.0
            bx = int(w * (0.3 + 0.4 * phase))
            by = int(h * (0.75 - 0.6 * (1 - (2 * phase - 1) ** 2)))
            cv2.circle(frame, (bx, by), 5, (240, 240, 240), -1)
        frame = cv2.add(frame, rng.integers(0, 3, frame.shape, dtype=np.uint8))
        out.write(frame)
    out.release()
    return path
