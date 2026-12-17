"""Detección de rallies a partir de la cantidad de movimiento.

Durante un rally los jugadores se mueven rápido y la imagen cambia mucho;
entre puntos (recoger el balón, celebrar, cambiar de saque) hay mucho menos
movimiento. Medimos la fracción de píxeles que cambian entre fotogramas,
la suavizamos y la cortamos con un umbral adaptativo. Funciona con cámara
fija en la grada o detrás del campo, y no necesita ningún modelo.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np


@dataclass
class Segment:
    start: float
    end: float
    confidence: float

    @property
    def duration(self) -> float:
        return self.end - self.start


def smooth(signal: np.ndarray, window: int) -> np.ndarray:
    if window <= 1 or len(signal) == 0:
        return signal.astype(float)
    kernel = np.ones(window) / window
    pad = window // 2
    padded = np.pad(signal.astype(float), (pad, window - 1 - pad), mode="edge")
    return np.convolve(padded, kernel, mode="valid")


def adaptive_threshold(signal: np.ndarray) -> float:
    """Umbral entre el nivel de «parado» y el de «jugando».

    Usa el método de Otsu sobre el histograma de la señal suavizada, con un
    mínimo basado en los percentiles para vídeos con poca variación.
    """
    if len(signal) == 0:
        return 0.0
    lo, hi = np.percentile(signal, 10), np.percentile(signal, 95)
    if hi - lo < 1e-9:
        return float(hi) + 1e-9
    hist, edges = np.histogram(signal, bins=64, range=(lo, hi))
    centers = (edges[:-1] + edges[1:]) / 2
    total = hist.sum()
    best, best_t = -1.0, (lo + hi) / 2
    w0 = 0.0
    sum0 = 0.0
    sum_all = float((hist * centers).sum())
    for i in range(len(hist)):
        w0 += hist[i]
        if w0 == 0 or w0 == total:
            continue
        sum0 += hist[i] * centers[i]
        m0 = sum0 / w0
        m1 = (sum_all - sum0) / (total - w0)
        between = w0 * (total - w0) * (m0 - m1) ** 2
        if between > best:
            best, best_t = between, centers[i]
    return float(max(best_t, lo + 0.25 * (hi - lo)))


def segment_rallies(
    times: np.ndarray,
    motion: np.ndarray,
    *,
    smooth_seconds: float = 1.5,
    min_rally: float = 3.0,
    max_gap: float = 1.5,
    pad_before: float = 1.0,
    pad_after: float = 1.0,
    threshold: float | None = None,
) -> list[Segment]:
    """Convierte la señal de movimiento en intervalos de juego."""
    times = np.asarray(times, dtype=float)
    motion = np.asarray(motion, dtype=float)
    if len(times) < 3:
        return []
    dt = float(np.median(np.diff(times)))
    window = max(1, int(round(smooth_seconds / dt)))
    s = smooth(motion, window)
    thr = adaptive_threshold(s) if threshold is None else threshold
    active = s > thr

    segments: list[list[float]] = []
    start = None
    for i, on in enumerate(active):
        if on and start is None:
            start = i
        elif not on and start is not None:
            segments.append([times[start], times[i - 1], start, i - 1])
            start = None
    if start is not None:
        segments.append([times[start], times[-1], start, len(times) - 1])

    merged: list[list[float]] = []
    for seg in segments:
        if merged and seg[0] - merged[-1][1] <= max_gap:
            merged[-1][1] = seg[1]
            merged[-1][3] = seg[3]
        else:
            merged.append(seg)

    peak = float(np.percentile(s, 98)) or 1.0
    out: list[Segment] = []
    t0, t1 = float(times[0]), float(times[-1])
    for a, b, ia, ib in merged:
        if b - a < min_rally:
            continue
        level = float(np.mean(s[int(ia) : int(ib) + 1]))
        conf = float(np.clip((level - thr) / max(peak - thr, 1e-9), 0.05, 1.0))
        out.append(Segment(max(t0, a - pad_before), min(t1, b + pad_after), round(conf, 2)))
    return out


def motion_signal(frames, mask: np.ndarray | None = None) -> tuple[np.ndarray, np.ndarray]:
    """Calcula la señal de movimiento de una secuencia ``(t, gris)``.

    ``frames`` es un iterable de tuplas ``(segundo, imagen_gris_uint8)``.
    ``mask`` (opcional) limita el cálculo a la zona del campo.
    """
    import cv2

    times, values = [], []
    prev = None
    for t, gray in frames:
        g = cv2.GaussianBlur(gray, (5, 5), 0)
        if prev is not None:
            diff = cv2.absdiff(g, prev)
            moving = diff > 18
            if mask is not None:
                moving &= mask
                denom = max(int(mask.sum()), 1)
            else:
                denom = moving.size
            times.append(t)
            values.append(float(moving.sum()) / denom)
        prev = g
    return np.asarray(times), np.asarray(values)
