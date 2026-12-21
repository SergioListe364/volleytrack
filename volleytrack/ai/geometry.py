"""Calibración del campo: de píxeles del vídeo a coordenadas del campo.

El usuario marca en el vídeo las cuatro esquinas del campo, en este orden:

1. fondo del rival, izquierda
2. fondo del rival, derecha
3. nuestro fondo, derecha
4. nuestro fondo, izquierda

Con ellas se calcula una homografía que lleva cualquier punto del suelo de la
imagen al rectángulo normalizado del campo ``[0,1] x [0,1]`` (la red queda en
``y = 0.5``). Es exacta para puntos del suelo (los pies de los jugadores o el
bote del balón) y aproximada para el balón en el aire.
"""
from __future__ import annotations

from typing import Sequence

import numpy as np

COURT_CORNERS = np.array([[0.0, 0.0], [1.0, 0.0], [1.0, 1.0], [0.0, 1.0]])


def homography(src: Sequence[Sequence[float]], dst: Sequence[Sequence[float]] = COURT_CORNERS) -> np.ndarray:
    """Homografía 3x3 que lleva ``src`` a ``dst`` (4 puntos, DLT)."""
    src = np.asarray(src, dtype=float)
    dst = np.asarray(dst, dtype=float)
    if src.shape != (4, 2) or dst.shape != (4, 2):
        raise ValueError("Se necesitan exactamente 4 esquinas")
    rows = []
    for (x, y), (u, v) in zip(src, dst):
        rows.append([-x, -y, -1, 0, 0, 0, u * x, u * y, u])
        rows.append([0, 0, 0, -x, -y, -1, v * x, v * y, v])
    _, _, vt = np.linalg.svd(np.asarray(rows))
    h = vt[-1].reshape(3, 3)
    if abs(h[2, 2]) < 1e-12:
        raise ValueError("Esquinas degeneradas")
    return h / h[2, 2]


def project(h: np.ndarray, pts: np.ndarray | Sequence[Sequence[float]]) -> np.ndarray:
    """Aplica la homografía a una lista de puntos ``(N, 2)``."""
    pts = np.asarray(pts, dtype=float).reshape(-1, 2)
    ones = np.ones((pts.shape[0], 1))
    res = np.hstack([pts, ones]) @ h.T
    return res[:, :2] / res[:, 2:3]


def _court_corners(img: np.ndarray) -> np.ndarray:
    """Esquinas del campo a las que van las marcadas, sin dar la vuelta al campo.

    «Izquierda» y «derecha» se marcan como se ven en la pantalla. Si nuestro fondo
    queda arriba en el vídeo (estamos en el campo de lejos), marcar así daría un
    campo en espejo: la izquierda de nuestros jugadores saldría a la derecha. Se
    nota porque las esquinas se recorren al revés en la imagen; entonces se cambia
    izquierda por derecha para que la zona 4 siga siendo la izquierda de verdad.
    """
    x, y = img[:, 0], img[:, 1]
    area = float(np.sum(x * np.roll(y, -1) - np.roll(x, -1) * y))
    return COURT_CORNERS if area >= 0 else COURT_CORNERS[[1, 0, 3, 2]]


class Court:
    """Proyección imagen → campo a partir de las 4 esquinas normalizadas."""

    def __init__(self, corners: Sequence[Sequence[float]] | None):
        self.corners = np.asarray(corners, dtype=float) if corners else None
        self.h = homography(self.corners, _court_corners(self.corners)) if corners else None
        self.h_inv = np.linalg.inv(self.h) if self.h is not None else None

    @property
    def calibrated(self) -> bool:
        return self.h is not None

    def to_court(self, x: float, y: float) -> tuple[float, float] | None:
        if self.h is None:
            return None
        u, v = project(self.h, [[x, y]])[0]
        return float(u), float(v)

    def to_image(self, u: float, v: float) -> tuple[float, float] | None:
        if self.h_inv is None:
            return None
        x, y = project(self.h_inv, [[u, v]])[0]
        return float(x), float(y)

    def net_image_y(self, x: float = 0.5) -> float | None:
        """Altura (0-1) de la línea de la red en el suelo para una columna."""
        p = self.to_image(x, 0.5)
        return p[1] if p else None

    def side_of(self, x: float, y: float) -> str | None:
        """Equipo en cuyo campo está un punto del suelo de la imagen."""
        c = self.to_court(x, y)
        if c is None:
            return None
        return "B" if c[1] < 0.5 else "A"

    @staticmethod
    def inside(u: float, v: float, margin: float = 0.0) -> bool:
        return -margin <= u <= 1 + margin and -margin <= v <= 1 + margin
