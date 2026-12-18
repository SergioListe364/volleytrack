"""Marcador de puntos visible en el vídeo.

Si en la imagen se ve un marcador (electrónico o de tablillas), el
entrenador marca el recuadro donde está. Aquí no se leen los números: basta
con ver **cuándo cambia** el recuadro, porque cada cambio es un punto que
acaba de terminar. Con eso la IA sabe:

* cuándo acaba cada rally (y si se le escapó alguno);
* cuándo empieza el partido (el primer punto) y cuándo acaba (el último).

Para no confundir un cambio con alguien que pasa por delante, un cambio solo
cuenta si la imagen nueva se mantiene estable un momento y no vuelve a ser
la de antes enseguida.
"""
from __future__ import annotations

from pathlib import Path
from typing import Callable, Sequence

import numpy as np

from .rallies import Segment

Roi = Sequence[float]  # [x0, y0, x1, y1] en 0-1


def crop(frame: np.ndarray, roi: Roi, size: tuple[int, int] = (96, 48)) -> np.ndarray:
    import cv2

    h, w = frame.shape[:2]
    x0, y0, x1, y1 = roi
    a, b = int(max(0, min(x0, x1)) * w), int(max(0, min(y0, y1)) * h)
    c, d = int(min(1, max(x0, x1)) * w), int(min(1, max(y0, y1)) * h)
    if c - a < 2 or d - b < 2:
        raise ValueError("El recuadro del marcador es demasiado pequeño")
    patch = frame[b:d, a:c]
    if patch.ndim == 3:
        patch = cv2.cvtColor(patch, cv2.COLOR_BGR2GRAY)
    patch = cv2.resize(patch, size, interpolation=cv2.INTER_AREA)
    return cv2.GaussianBlur(patch, (3, 3), 0)


def changed_fraction(a: np.ndarray, b: np.ndarray, level: int = 40) -> float:
    return float(np.mean(np.abs(a.astype(np.int16) - b.astype(np.int16)) > level))


def detect_changes(
    samples: Sequence[tuple[float, np.ndarray]],
    *,
    min_fraction: float = 0.02,
    stable_samples: int = 2,
    revert_seconds: float = 8.0,
) -> list[float]:
    """Momentos en que el recuadro pasa de un estado estable a otro distinto."""
    if not samples:
        return []
    stable = samples[0][1]
    history: list[tuple[float, np.ndarray, np.ndarray]] = []  # (t, antes, después)
    candidate: tuple[float, np.ndarray] | None = None
    count = 0
    for t, img in samples[1:]:
        if changed_fraction(img, stable) < min_fraction:
            candidate, count = None, 0
            continue
        if candidate is not None and changed_fraction(img, candidate[1]) < min_fraction:
            count += 1
        else:
            candidate, count = (t, img), 1
        if count >= stable_samples:
            # ¿vuelve al estado de antes del último cambio? Entonces era algo que tapaba el marcador.
            if history and t - history[-1][0] < revert_seconds and changed_fraction(img, history[-1][1]) < min_fraction:
                history.pop()
            else:
                history.append((candidate[0], stable, img))
            stable = img
            candidate, count = None, 0
    return [round(h[0], 2) for h in history]


def scoreboard_changes(
    video_path: str | Path,
    roi: Roi,
    *,
    start: float = 0.0,
    end: float | None = None,
    sample_fps: float = 2.0,
    progress: Callable[[float], None] = lambda f: None,
    duration: float | None = None,
) -> list[float]:
    from .video import iter_frames

    samples = []
    for t, frame in iter_frames(video_path, sample_fps=sample_fps, start=start, end=end, width=1280):
        samples.append((t, crop(frame, roi)))
        if duration:
            progress(min((t - start) / max(duration, 1e-6), 1.0))
    return detect_changes(samples)


def align_with_scoreboard(
    segments: list[Segment],
    changes: Sequence[float],
    *,
    look_back: float = 25.0,
    default_length: float = 10.0,
) -> tuple[list[Segment], float | None, float | None]:
    """Ajusta los rallies a los cambios del marcador.

    Devuelve los rallies corregidos y el inicio y el final del partido según
    el marcador (o ``None`` si no hay cambios).

    * Cada cambio cierra el rally que acaba justo antes; si no hay ninguno
      (la IA no lo vio), se crea uno.
    * Lo que pasa antes del primer punto (salvo ese primer rally) o después
      del último es calentamiento o final: se descarta.
    * Los rallies que no terminan en un cambio del marcador pierden confianza
      (pueden ser balones muertos o repeticiones).
    """
    if not changes:
        return segments, None, None
    changes = sorted(changes)
    out: list[Segment] = []
    used: set[int] = set()
    for c in changes:
        best = None
        for i, s in enumerate(segments):
            if i in used or s.end > c + 3 or s.end < c - look_back:
                continue
            if best is None or s.end > segments[best].end:
                best = i
        if best is not None:
            used.add(best)
            s = segments[best]
            out.append(Segment(s.start, min(s.end, c + 1.0), min(1.0, s.confidence + 0.2)))
        else:
            out.append(Segment(max(0.0, c - default_length), c, 0.35))
    match_start = min(s.start for s in out)
    match_end = max(changes) + 2.0
    for i, s in enumerate(segments):
        if i in used or s.start < match_start or s.start > match_end:
            continue
        out.append(Segment(s.start, s.end, round(s.confidence * 0.5, 2)))
    out.sort(key=lambda s: s.start)
    return out, match_start, match_end
