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
    point: str | None = None  # lado del marcador que cambió al acabar ("L"/"R"), si se sabe
    change: float | None = None  # cuándo cambió el marcador por este punto, si se vio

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


@dataclass
class Pause:
    start: float  # final del rally anterior
    end: float  # inicio del rally siguiente
    kind: str  # 'set' (descanso entre sets) o 'pausa' (tiempo muerto, cambio…)

    @property
    def duration(self) -> float:
        return self.end - self.start


def detect_pauses(
    segments: list[Segment],
    *,
    set_gap: float = 100.0,
    pause_gap: float = 28.0,
    min_rallies_per_set: int = 15,
) -> list[Pause]:
    """Huecos largos entre rallies.

    Entre puntos normales pasan 10-20 s. Un tiempo muerto o un cambio paran
    el juego unos 30-60 s, y entre sets hay unos 3 minutos. Un hueco cuenta
    como fin de set solo si desde el anterior se han jugado bastantes rallies
    (un set a 25 tiene como mínimo 25 puntos).
    """
    out: list[Pause] = []
    since_set = 0
    for prev, nxt in zip(segments, segments[1:]):
        since_set += 1
        gap = nxt.start - prev.end
        if gap >= set_gap and since_set >= min_rallies_per_set:
            out.append(Pause(prev.end, nxt.start, "set"))
            since_set = 0
        elif gap >= pause_gap:
            out.append(Pause(prev.end, nxt.start, "pausa"))
    return out


def sets_from_result(segments: list[Segment], totals: list[int], *, min_gap: float = 45.0) -> list[float] | None:
    """Dónde empieza cada set (desde el 2.º) sabiendo cuántos puntos tuvo cada uno.

    Se eligen los huecos entre rallies que mejor reparten los rallies en sets del
    tamaño del resultado, prefiriendo los huecos largos (el descanso entre sets).
    """
    from itertools import combinations

    n = len(totals)
    if n < 2 or len(segments) < n:
        return None
    gaps = [(segments[i + 1].start - segments[i].end, i) for i in range(len(segments) - 1)]
    cand = sorted([g for g in gaps if g[0] >= min_gap], reverse=True)[:16]
    cand = sorted(i for _, i in cand)
    if len(cand) < n - 1:
        return None
    gap_of = dict((i, g) for g, i in gaps)
    longest = max(gap_of[i] for i in cand)
    best = None
    for cut in combinations(cand, n - 1):
        bounds = [0, *[i + 1 for i in cut], len(segments)]
        sizes = [b - a for a, b in zip(bounds, bounds[1:])]
        err = sum(abs(x - t) / max(t, 1) for x, t in zip(sizes, totals))
        score = err - 0.5 * sum(gap_of[i] / longest for i in cut) / (n - 1)
        if best is None or score < best[0]:
            best = (score, cut)
    return [round(segments[i + 1].start - 1.0, 2) for i in best[1]]


def trim_warmup(
    segments: list[Segment],
    *,
    max_rally: float = 40.0,
    settle: int = 4,
) -> tuple[list[Segment], float | None]:
    """Quita el calentamiento del principio.

    En el calentamiento hay movimiento casi continuo (varios balones a la
    vez), así que la IA ve «rallies» larguísimos. Un rally real casi nunca
    pasa de 40 s. Se busca el último tramo demasiado largo antes de que
    empiecen ``settle`` rallies seguidos de duración normal: el partido empieza
    después. Devuelve los rallies que quedan y dónde empieza el partido.
    """
    last_long = None
    normal_run = 0
    for i, s in enumerate(segments):
        if s.duration > max_rally:
            last_long = i
            normal_run = 0
        else:
            normal_run += 1
            if normal_run >= settle:
                break
    if last_long is None:
        return segments, None
    kept = [s for s in segments[last_long + 1:] if s.duration <= max_rally * 2]
    return kept, segments[last_long].end
