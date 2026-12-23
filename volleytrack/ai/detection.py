"""Detección de balón y jugadores en cada fotograma.

* Si está instalado ``ultralytics`` (``requirements-ia.txt``) se usa un modelo
  YOLO preentrenado: detecta personas y balones con buena precisión. Funciona
  en CPU; con tarjeta gráfica NVIDIA va mucho más rápido.
* Si no, se usa un detector clásico por movimiento: busca manchas pequeñas,
  redondas y rápidas (el balón). No detecta jugadores.

Todas las coordenadas se devuelven normalizadas a ``[0, 1]`` respecto al
ancho y alto del fotograma.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import Any

import numpy as np

PERSON = 0
SPORTS_BALL = 32


@dataclass
class Detection:
    x: float
    y: float
    w: float
    h: float
    conf: float
    touch: float = 0.0  # probabilidad de que esta persona esté tocando el balón (detector de voleibol)
    track: int | None = None  # identificador de seguimiento (mismo jugador en fotogramas seguidos)
    link: int | None = None  # el mismo jugador durante todo el rally (``tracking.link_tracks``)

    @property
    def feet(self) -> tuple[float, float]:
        """Punto de apoyo en el suelo (centro inferior de la caja)."""
        return self.x, self.y + self.h / 2


@dataclass
class FrameDetections:
    t: float
    balls: list[Detection] = field(default_factory=list)
    people: list[Detection] = field(default_factory=list)


def yolo_available() -> bool:
    try:
        import ultralytics  # noqa: F401

        return True
    except Exception:
        return False


def model_path(name: str) -> str:
    """Busca los pesos del modelo dentro del programa (VolleyTrack.exe los trae) antes que fuera.

    Si no están en ningún sitio, se devuelve el nombre tal cual y ``ultralytics``
    los descarga la primera vez.
    """
    from pathlib import Path

    from ..sistema import carpeta_programa, recursos

    if os.path.isabs(name) or os.path.isfile(name):
        return name
    for base in (recursos(), carpeta_programa()):
        cand = Path(base) / name
        if cand.is_file():
            return str(cand)
    return name


class YoloDetector:
    name = "yolo"

    def __init__(self, model: str | None = None, imgsz: int = 960, conf: float = 0.15):
        from ultralytics import YOLO

        self.model = YOLO(model_path(model or os.environ.get("VOLLEYTRACK_YOLO", "yolo11n.pt")))
        self.imgsz = imgsz
        self.conf = conf

    def __call__(self, t: float, frame: np.ndarray) -> FrameDetections:
        h, w = frame.shape[:2]
        res = self.model.predict(
            frame, imgsz=self.imgsz, conf=self.conf, classes=[PERSON, SPORTS_BALL], verbose=False
        )[0]
        out = FrameDetections(t=t)
        boxes = res.boxes
        if boxes is None:
            return out
        for (x1, y1, x2, y2), cls, cf in zip(
            boxes.xyxy.cpu().numpy(), boxes.cls.cpu().numpy(), boxes.conf.cpu().numpy()
        ):
            d = Detection(
                x=float((x1 + x2) / 2 / w),
                y=float((y1 + y2) / 2 / h),
                w=float((x2 - x1) / w),
                h=float((y2 - y1) / h),
                conf=float(cf),
            )
            if int(cls) == SPORTS_BALL:
                out.balls.append(d)
            elif int(cls) == PERSON and cf >= 0.3:
                out.people.append(d)
        return out


class MotionBallDetector:
    """Detector de balón sin modelos: sustracción de fondo + forma."""

    name = "movimiento"

    def __init__(self):
        import cv2

        self.cv2 = cv2
        self.reset()

    def reset(self) -> None:
        self.bg = self.cv2.createBackgroundSubtractorMOG2(history=120, varThreshold=32, detectShadows=False)

    def __call__(self, t: float, frame: np.ndarray) -> FrameDetections:
        cv2 = self.cv2
        h, w = frame.shape[:2]
        fg = self.bg.apply(frame)
        fg = cv2.morphologyEx(fg, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
        contours, _ = cv2.findContours(fg, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        area_px = w * h
        out = FrameDetections(t=t)
        for c in contours:
            a = cv2.contourArea(c)
            if a < area_px * 0.00002 or a > area_px * 0.002:
                continue
            per = cv2.arcLength(c, True) or 1
            circ = 4 * np.pi * a / (per * per)
            x, y, bw, bh = cv2.boundingRect(c)
            ratio = bw / bh if bh else 0
            if circ < 0.55 or not 0.6 < ratio < 1.6:
                continue
            out.balls.append(
                Detection(x=(x + bw / 2) / w, y=(y + bh / 2) / h, w=bw / w, h=bh / h, conf=float(min(circ, 1.0)) * 0.6)
            )
        return out


class HybridDetector:
    """YOLO para jugadores y balón, más el detector por movimiento como apoyo.

    Desde la grada el balón ocupa pocos píxeles y YOLO a veces no lo ve; los
    candidatos por movimiento (con menos confianza) rellenan esos huecos y el
    seguimiento se queda con los que encajan en la trayectoria.
    """

    name = "yolo+movimiento"

    def __init__(self, imgsz: int = 960, model: str | None = None):
        self.yolo = YoloDetector(model=model, imgsz=imgsz)
        self.motion = MotionBallDetector()

    def reset(self) -> None:
        self.motion.reset()

    def __call__(self, t: float, frame: np.ndarray) -> FrameDetections:
        out = self.yolo(t, frame)
        extra = self.motion(t, frame)
        for b in extra.balls:
            # descarta manchas que caen dentro de un jugador (brazos, cabezas)
            inside = any(abs(b.x - p.x) < p.w / 2 and abs(b.y - p.y) < p.h / 2 for p in out.people)
            if not inside:
                out.balls.append(Detection(b.x, b.y, b.w, b.h, b.conf * 0.5))
        return out


def make_detector(prefer_yolo: bool = True, imgsz: int = 960, model: str | None = None) -> Any:
    """El mejor detector disponible.

    1. El detector de voleibol (``volleynet``): balón, jugadores y quién toca.
       Solo necesita ``onnxruntime`` y descarga el modelo (9 MB) la primera vez.
    2. YOLO + movimiento, si está instalada la IA completa.
    3. Solo movimiento.

    ``prefer_yolo=False`` (o ``VOLLEYTRACK_DETECTOR=movimiento``) fuerza el detector por movimiento.
    """
    forced = os.environ.get("VOLLEYTRACK_DETECTOR", "")
    if prefer_yolo and forced in ("", "voleibol"):
        from .volleynet import VolleyNetDetector, onnx_available

        if onnx_available():
            try:
                return VolleyNetDetector()
            except Exception:  # sin conexión la primera vez: seguimos con lo que haya
                pass
    if prefer_yolo and forced != "movimiento" and yolo_available():
        try:
            return HybridDetector(imgsz=imgsz, model=model)
        except Exception:  # sin conexión para bajar un modelo más grande: el pequeño viene siempre
            if model:
                return HybridDetector(imgsz=imgsz)
            raise
    return MotionBallDetector()


# ---------------------------------------------------------------------------
# Seguimiento del balón


@dataclass
class BallPoint:
    t: float
    x: float
    y: float
    conf: float
    interpolated: bool = False
    h: float = 0.0  # alto del balón en la imagen (para saber dónde toca el suelo)
    w: float = 0.0  # ancho del balón en la imagen (dice a qué distancia está)


def track_ball(
    frames: list[FrameDetections],
    *,
    max_jump: float = 0.12,
    max_gap: int = 4,
    min_conf: float = 0.1,
) -> list[BallPoint]:
    """Elige en cada fotograma el candidato más coherente con la trayectoria.

    Usa un modelo de velocidad constante: predice dónde debería estar el balón
    y se queda con el candidato más cercano dentro de ``max_jump`` (fracción
    de la diagonal por fotograma muestreado). Los huecos cortos se rellenan
    interpolando linealmente.
    """
    track: list[BallPoint] = []
    last: BallPoint | None = None
    vel = (0.0, 0.0)
    missed = 0
    for fd in frames:
        cands = [b for b in fd.balls if b.conf >= min_conf]
        if not cands:
            missed += 1
            if missed > max_gap:
                last, vel = None, (0.0, 0.0)
            continue
        if last is None:
            best = max(cands, key=lambda b: b.conf)
        else:
            steps = missed + 1
            px, py = last.x + vel[0] * steps, last.y + vel[1] * steps
            scored = [(np.hypot(b.x - px, b.y - py), b) for b in cands]
            dist, best = min(scored, key=lambda s: s[0] - 0.02 * s[1].conf)
            if dist > max_jump * steps:
                if missed + 1 > max_gap:
                    best = max(cands, key=lambda b: b.conf)
                    last, vel = None, (0.0, 0.0)
                else:
                    missed += 1
                    continue
        point = BallPoint(fd.t, best.x, best.y, best.conf, h=best.h, w=best.w)
        if last is not None:
            steps = missed + 1
            vel = ((point.x - last.x) / steps, (point.y - last.y) / steps)
            if 0 < missed <= max_gap:
                for k in range(1, steps):
                    f = k / steps
                    track.append(
                        BallPoint(
                            last.t + (point.t - last.t) * f,
                            last.x + (point.x - last.x) * f,
                            last.y + (point.y - last.y) * f,
                            0.0,
                            True,
                        )
                    )
        track.append(point)
        last = point
        missed = 0
    return track
