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


def crop(frame: np.ndarray, roi: Roi, size: tuple[int, int] = (192, 48)) -> np.ndarray:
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
    min_fraction: float = 0.002,  # pasar de 5 a 6 cambia muy pocos píxeles
    stable_samples: int = 3,
    revert_seconds: float = 8.0,
    with_side: bool = False,
) -> list:
    """Momentos en que el recuadro pasa de un estado estable a otro distinto.

    Con ``with_side`` devuelve ``(segundo, lado)``: ``"L"`` o ``"R"`` según en qué
    mitad del recuadro está lo que cambió (en un marcador cada equipo tiene sus
    puntos a un lado), o ``None`` si cambian los dos (empieza un set).
    """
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
    if not with_side:
        return [round(h[0], 2) for h in history]
    return [(round(t, 2), changed_side(a, b)) for t, a, b in history]


def changed_side(a: np.ndarray, b: np.ndarray, level: int = 40) -> str | None:
    """En qué mitad (izquierda/derecha) está casi todo lo que cambia entre dos imágenes."""
    diff = np.abs(a.astype(np.int16) - b.astype(np.int16)) > level
    cols = diff.sum(axis=0).astype(float)
    total = cols.sum()
    if total <= 0:
        return None
    half = len(cols) // 2
    left = cols[:half].sum() / total
    return "L" if left > 0.6 else "R" if left < 0.4 else None


class RoiFinder:
    """Busca sola el recuadro del marcador (si el entrenador no lo ha marcado).

    Se le pasa un fotograma en gris por segundo. Un píxel del marcador casi
    nunca cambia y, cuando cambia, salta de un valor quieto a otro quieto (un
    número que pasa a otro). Lo que se mueve por la pista cambia de forma
    desordenada. Se cuentan por píxel los «escalones» y todos los cambios.
    """

    def __init__(self, level: int = 25, hold: int = 4) -> None:
        self.level, self.hold = level, hold
        self.buf: list[np.ndarray] = []
        self.steps: np.ndarray | None = None
        self.changes: np.ndarray | None = None

    def add(self, gray: np.ndarray) -> None:
        g = gray.astype(np.int16)
        if self.steps is None or self.steps.shape != g.shape:
            self.buf, self.steps, self.changes = [], np.zeros(g.shape, np.int32), np.zeros(g.shape, np.int32)
        if self.buf:
            self.changes += np.abs(g - self.buf[-1]) > self.level
        self.buf.append(g)
        h = self.hold
        if len(self.buf) < 2 * h:
            return
        a, b = np.stack(self.buf[:h]), np.stack(self.buf[h:])
        jump = np.abs(b[0] - a[-1]) > self.level
        if jump.any():
            quiet = (a.max(0) - a.min(0) < 10) & (b.max(0) - b.min(0) < 10)
            self.steps += jump & quiet
        self.buf.pop(0)

    def roi(self, min_steps: int = 30, purity: float = 0.5) -> list[float] | None:
        import cv2

        if self.steps is None or self.steps.max() < min_steps:
            return None
        c = self.steps
        ok = (c >= min_steps) & (c >= 0.5 * c.max()) & (c >= purity * np.maximum(self.changes, 1))
        if not ok.any():
            return None
        H, W = c.shape
        # Los números de los dos equipos están separados: se juntan los píxeles cercanos.
        near = cv2.dilate(ok.astype(np.uint8), np.ones((max(3, H // 30), max(3, W // 10)), np.uint8))
        _, lab = cv2.connectedComponents(near)
        best = np.unravel_index(np.argmax(np.where(ok, c, 0)), c.shape)
        ys, xs = np.nonzero(ok & (lab == lab[best]))
        x0, x1, y0, y1 = xs.min() / W, (xs.max() + 1) / W, ys.min() / H, (ys.max() + 1) / H
        if x1 - x0 > 0.4 or y1 - y0 > 0.2:
            return None
        return [round(float(max(0.0, x0 - 0.03)), 4), round(float(max(0.0, y0 - 0.025)), 4),
                round(float(min(1.0, x1 + 0.03)), 4), round(float(min(1.0, y1 + 0.025)), 4)]


def scoreboard_changes(
    video_path: str | Path,
    roi: Roi,
    *,
    start: float = 0.0,
    end: float | None = None,
    sample_fps: float = 2.0,
    progress: Callable[[float], None] = lambda f: None,
    duration: float | None = None,
) -> list[tuple[float, str | None]]:
    """Cambios del marcador: ``[(segundo, lado que cambia)]`` (ver ``detect_changes``)."""
    from .video import iter_frames

    samples = []
    for t, frame in iter_frames(video_path, sample_fps=sample_fps, start=start, end=end, width=1280):
        samples.append((t, crop(frame, roi)))
        if duration:
            progress(min((t - start) / max(duration, 1e-6), 1.0))
    return detect_changes(samples, with_side=True)


MIN_POINT = 4.0  # s: saque + juego + lo que tarda el marcador; un rally no cabe en menos


def align_with_scoreboard(
    segments: list[Segment],
    changes: Sequence[float] | Sequence[tuple[float, str | None]],
    *,
    look_back: float = 25.0,
    default_length: float = 10.0,
    lag: float = 0.0,
) -> tuple[list[Segment], float | None, float | None]:
    """Ajusta los rallies a los cambios del marcador.

    Devuelve los rallies corregidos y el inicio y el final del partido según
    el marcador (o ``None`` si no hay cambios).

    * Cada cambio cierra el rally que acaba justo antes; si no hay ninguno
      (la IA no lo vio), se crea uno.
    * Lo que pasa antes del primer punto (salvo ese primer rally) o después
      del último es calentamiento o final: se descarta.
    * Entre dos cambios del marcador solo hay un rally: lo demás que la IA vio
      ahí (recoger el balón, celebrar, un tiempo muerto) se descarta, y si el
      rally se le partió en dos trozos seguidos, se unen.
    * Cada rally guarda en ``point`` en qué lado del marcador cambió el punto
      (``"L"``/``"R"``): dice qué equipo lo ganó.
    """
    if not changes:
        return segments, None, None
    pairs = sorted((c, None) if isinstance(c, (int, float)) else (float(c[0]), c[1]) for c in changes)
    changes = [c for c, _ in pairs]
    sided = any(side is not None for _, side in pairs)
    out: list[Segment] = []
    used: set[int] = set()
    prev_c = -1e9
    for c, side in pairs:
        if sided and side is None and c - prev_c > 90:
            continue  # tras el descanso el marcador se redibuja antes del primer punto: no es un punto
        # el rally de este punto empezó después del punto anterior
        lo = max(prev_c, c - look_back)
        best = None
        for i, s in enumerate(segments):
            if i in used or s.end <= lo or s.start >= c - MIN_POINT:
                continue  # lo que empieza justo antes del cambio es recoger el balón o celebrar
            if best is None or min(s.end, c + 3) > min(segments[best].end, c + 3):
                best = i
        if best is not None:
            s = segments[best]
            if s.end <= c + 3:
                used.add(best)  # si sigue después, lo que queda puede ser el rally siguiente
            start = max(s.start, lo)
            # trozos del mismo rally justo antes (la IA lo partió en una pausa corta)
            for i in range(best - 1, -1, -1):
                p = segments[i]
                if i in used or p.end <= lo or start - p.end > 3.0:
                    break
                used.add(i)
                start = max(p.start, lo)
            out.append(Segment(start, max(start + 1.0, min(s.end, c - lag)), min(1.0, s.confidence + 0.2), side, c))
        elif sided and side is None:
            continue  # cambian los dos lados y no hubo juego: el marcador se redibuja (inicio de set, tiempo muerto)
        else:
            out.append(Segment(max(0.0, c - default_length, prev_c), c - max(lag, 0.0), 0.35, side, c))
        prev_c = c
    match_start = min(s.start for s in out)
    match_end = max(changes) + 2.0
    out.sort(key=lambda s: s.start)
    return out, match_start, match_end
