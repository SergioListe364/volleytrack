"""Lectura de vídeo con OpenCV, muestreando a la frecuencia que se pida."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Iterator

import numpy as np


@dataclass
class VideoInfo:
    fps: float
    frames: int
    duration: float
    width: int
    height: int


def probe(path: str | Path) -> VideoInfo:
    import cv2

    cap = cv2.VideoCapture(str(path))
    if not cap.isOpened():
        raise ValueError(f"No se puede abrir el vídeo: {path}")
    try:
        fps = cap.get(cv2.CAP_PROP_FPS) or 25.0
        if fps <= 0 or fps > 1000:
            fps = 25.0
        frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
        w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
        h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
        return VideoInfo(fps=fps, frames=frames, duration=frames / fps if frames else 0.0, width=w, height=h)
    finally:
        cap.release()


def iter_frames(
    path: str | Path,
    *,
    sample_fps: float,
    start: float = 0.0,
    end: float | None = None,
    width: int | None = None,
    gray: bool = False,
) -> Iterator[tuple[float, np.ndarray]]:
    """Devuelve ``(segundo, fotograma)`` a ``sample_fps`` entre ``start`` y ``end``.

    Lee secuencialmente (``grab`` es barato) y solo decodifica los fotogramas
    que se usan, que es mucho más rápido que saltar con ``set`` en cada paso.
    """
    import cv2

    cap = cv2.VideoCapture(str(path))
    if not cap.isOpened():
        raise ValueError(f"No se puede abrir el vídeo: {path}")
    try:
        fps = cap.get(cv2.CAP_PROP_FPS) or 25.0
        if fps <= 0 or fps > 1000:
            fps = 25.0
        step = max(1, int(round(fps / sample_fps)))
        idx = int(start * fps)
        if idx:
            cap.set(cv2.CAP_PROP_POS_FRAMES, idx)
        end_idx = int(end * fps) if end is not None else None
        while True:
            if end_idx is not None and idx > end_idx:
                break
            if (idx - int(start * fps)) % step == 0:
                ok, frame = cap.read()
                if not ok:
                    break
                if width and frame.shape[1] != width:
                    h = int(round(frame.shape[0] * width / frame.shape[1]))
                    frame = cv2.resize(frame, (width, h), interpolation=cv2.INTER_AREA)
                if gray:
                    frame = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
                yield idx / fps, frame
            else:
                if not cap.grab():
                    break
            idx += 1
    finally:
        cap.release()
