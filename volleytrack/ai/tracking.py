"""Seguir a cada jugador durante el rally y saber quién es por la rotación.

La IA no lee dorsales, pero el reglamento ayuda: **en el momento del saque**
cada equipo tiene que estar colocado según su rotación. Los tres más cerca de
la red son los delanteros (P4, P3, P2 de izquierda a derecha, mirando a la
red) y los otros tres los zagueros (P5, P6, P1); el que saca es P1. Si se
sabe la rotación (por la alineación inicial y el marcador), se sabe quién es
cada uno de los seis.

Después se les sigue fotograma a fotograma hasta que tocan el balón, aunque
se hayan movido a su puesto (el colocador a la derecha, los centrales al
centro…). Así el jugador de cada acción no depende de la zona del campo en la
que se tocó.
"""
from __future__ import annotations

import math
from typing import Sequence

import numpy as np

from .detection import Detection, FrameDetections
from .geometry import Court


def link_tracks(frames: Sequence[FrameDetections], *, max_gap: float = 0.6) -> None:
    """Pone a cada persona un número ``link`` que se mantiene durante todo el rally.

    Usa el número de seguimiento del detector cuando lo hay (dura pocos
    fotogramas) y, si no, la caja más cercana con un tamaño parecido.
    """
    active: dict[int, tuple[float, Detection]] = {}
    next_id = 0
    for fd in sorted(frames, key=lambda f: f.t):
        free = list(fd.people)
        taken: set[int] = set()
        # 1) mismo número del detector
        for p in list(free):
            if p.track is None:
                continue
            for lid, (t, q) in active.items():
                if lid not in taken and q.track == p.track and fd.t - t <= max_gap:
                    p.link = lid
                    taken.add(lid)
                    free.remove(p)
                    break
        # 2) por cercanía (de la pareja más clara a la menos clara)
        pairs = []
        for i, p in enumerate(free):
            for lid, (t, q) in active.items():
                if lid in taken or fd.t - t > max_gap:
                    continue
                d = math.hypot(p.x - q.x, p.y - q.y) / max(q.h, 1e-3)
                ratio = p.h / max(q.h, 1e-6)
                if d < 0.8 and 0.7 < ratio < 1.4:
                    pairs.append((d, i, lid))
        pairs.sort()
        used: set[int] = set()
        for d, i, lid in pairs:
            if i in used or lid in taken:
                continue
            free[i].link = lid
            used.add(i)
            taken.add(lid)
        for i, p in enumerate(free):
            if i not in used:
                p.link = next_id
                next_id += 1
        for p in fd.people:
            active[p.link] = (fd.t, p)


def formation(frames: Sequence[FrameDetections], court: Court, t_serve: float, *, side: str = "A",
              window: tuple[float, float] = (-1.0, -0.1)) -> dict[int, tuple[float, float]]:
    """Posición media (en el campo) de cada jugador de ``side`` justo antes del saque."""
    if not court.calibrated:
        return {}
    acc: dict[int, list[tuple[float, float]]] = {}
    for fd in frames:
        if not (t_serve + window[0] <= fd.t <= t_serve + window[1]):
            continue
        for p in fd.people:
            if getattr(p, "link", None) is None:
                continue
            uv = court.to_court(*p.feet)
            if not uv:
                continue
            u, v = uv
            ours = v > 0.5 if side == "A" else v < 0.5
            # en la pista o detrás del fondo (el que saca), no en las bandas ni en el banquillo
            if ours and -0.12 <= u <= 1.12 and (0.5 <= v <= 1.25 if side == "A" else -0.25 <= v <= 0.5):
                acc.setdefault(p.link, []).append((u, v))
    return {k: (float(np.mean([a for a, _ in v])), float(np.mean([b for _, b in v]))) for k, v in acc.items() if len(v) >= 2}


def slots_from_formation(pos: dict[int, tuple[float, float]], serving: bool, side: str = "A") -> dict[int, int]:
    """Posición de rotación (1-6) de cada jugador según dónde está antes del saque.

    Devuelve ``{link: slot}``. Solo se decide si se ven exactamente 6 jugadores
    (o 5 en la pista más el que saca), para no adivinar.
    """
    if side == "B":  # el rival mira hacia el otro lado: lo pasamos a nuestro punto de vista
        pos = {k: (1 - u, 1 - v) for k, (u, v) in pos.items()}
    items = list(pos.items())
    out: dict[int, int] = {}
    if serving:
        behind = [it for it in items if it[1][1] > 0.97]
        if len(behind) != 1:
            return {}
        out[behind[0][0]] = 1
        items = [it for it in items if it[0] != behind[0][0]]
        if len(items) != 5:
            return {}
        items.sort(key=lambda it: it[1][1])  # de la red hacia atrás
        front, back = items[:3], items[3:]
        front.sort(key=lambda it: it[1][0])
        back.sort(key=lambda it: it[1][0])
        for (k, _), s in zip(front, (4, 3, 2)):
            out[k] = s
        # quedan P5 y P6: el de la izquierda es P5
        for (k, _), s in zip(back, (5, 6)):
            out[k] = s
        return out
    if len(items) != 6:
        return {}
    items.sort(key=lambda it: it[1][1])
    front, back = items[:3], items[3:]
    front.sort(key=lambda it: it[1][0])
    back.sort(key=lambda it: it[1][0])
    for (k, _), s in zip(front, (4, 3, 2)):
        out[k] = s
    for (k, _), s in zip(back, (5, 6, 1)):
        out[k] = s
    return out
