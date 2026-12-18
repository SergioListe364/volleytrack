"""De la trayectoria del balón a las acciones del rally.

1. **Toques**: un toque es un cambio brusco de dirección del balón (por
   ejemplo, pasa de bajar a subir en una recepción o de subir a bajar en un
   remate).
2. **Equipo**: el campo del jugador más cercano al balón en ese instante
   (sus pies proyectados con la calibración), o el del propio balón.
3. **Fundamento**: se deduce del orden de los toques. El primero es el
   saque; en cada posesión, el 1.º toque es recepción (tras saque) o defensa,
   el 2.º colocación y el 3.º ataque. Un toque junto a la red justo después
   de un ataque rival es un bloqueo.
4. **Valoración**: solo se propone para la última acción, mirando dónde
   bota el balón: dentro del campo contrario → punto (``#``); fuera o en el
   propio campo → error (``=``). El resto queda como ``!`` para revisar.

Todo lo que propone la IA llega como *sugerencia* que el entrenador acepta o
corrige con una tecla.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Sequence

import numpy as np

from .detection import BallPoint, Detection, FrameDetections
from .geometry import Court


@dataclass
class Touch:
    t: float
    x: float  # imagen (0-1)
    y: float
    side: str | None = None  # 'A' | 'B'
    court: tuple[float, float] | None = None  # posición del jugador en el campo
    strength: float = 0.0


def find_touches(
    track: Sequence[BallPoint],
    *,
    min_angle: float = 50.0,
    min_speed: float = 0.004,
    min_separation: float = 0.35,
    max_dt: float = 0.6,
) -> list[Touch]:
    """Detecta cambios bruscos de dirección en la trayectoria del balón."""
    pts = list(track)
    n = len(pts)
    if n < 5:
        return []
    t = np.array([p.t for p in pts])
    xy = np.array([[p.x, p.y] for p in pts])
    out: list[Touch] = []
    for i in range(2, n - 2):
        # no unir tramos separados por huecos largos
        if t[i] - t[i - 2] > max_dt or t[i + 2] - t[i] > max_dt:
            continue
        v_in = (xy[i] - xy[i - 2]) / max(t[i] - t[i - 2], 1e-6)
        v_out = (xy[i + 2] - xy[i]) / max(t[i + 2] - t[i], 1e-6)
        s_in, s_out = np.linalg.norm(v_in), np.linalg.norm(v_out)
        dt = max(t[i + 1] - t[i], 1e-6)
        if s_in * dt < min_speed or s_out * dt < min_speed:
            continue
        cos = float(np.dot(v_in, v_out) / (s_in * s_out))
        angle = float(np.degrees(np.arccos(np.clip(cos, -1, 1))))
        if angle < min_angle:
            continue
        strength = angle / 180.0
        if out and t[i] - out[-1].t < min_separation:
            if strength > out[-1].strength:
                out[-1] = Touch(float(t[i]), float(xy[i, 0]), float(xy[i, 1]), strength=strength)
            continue
        out.append(Touch(float(t[i]), float(xy[i, 0]), float(xy[i, 1]), strength=strength))
    return out


def nearest_player(ball_x: float, ball_y: float, people: Sequence[Detection]) -> Detection | None:
    """Jugador más cercano al balón (el balón suele estar sobre la caja)."""
    best, best_d = None, 1e9
    for p in people:
        top = p.y - p.h / 2
        dx = max(abs(ball_x - p.x) - p.w / 2, 0.0)
        dy = 0.0 if top - p.h * 0.6 <= ball_y <= p.y + p.h / 2 else min(abs(ball_y - top), abs(ball_y - p.y))
        d = np.hypot(dx, dy)
        if d < best_d:
            best, best_d = p, d
    if best is not None and best_d <= max(best.h, 0.08):
        return best
    return None


def assign_sides(
    touches: list[Touch], frames: Sequence[FrameDetections], court: Court
) -> list[Touch]:
    """Rellena ``side`` y ``court`` de cada toque."""
    by_t = sorted(frames, key=lambda f: f.t)
    times = np.array([f.t for f in by_t]) if by_t else np.array([])
    for tc in touches:
        player = None
        if len(times):
            j = int(np.argmin(np.abs(times - tc.t)))
            if abs(times[j] - tc.t) < 0.25:
                player = nearest_player(tc.x, tc.y, by_t[j].people)
        if player is not None and court.calibrated:
            fx, fy = player.feet
            c = court.to_court(fx, fy)
            if c:
                tc.court = (float(np.clip(c[0], -0.2, 1.2)), float(np.clip(c[1], -0.2, 1.2)))
                tc.side = "B" if c[1] < 0.5 else "A"
        if tc.side is None and court.calibrated:
            c = court.to_court(tc.x, tc.y)
            if c:
                tc.court = (float(np.clip(c[0], -0.2, 1.2)), float(np.clip(c[1], -0.2, 1.2)))
                tc.side = "B" if c[1] < 0.5 else "A"
    return touches


def missed_serve(touches: list[Touch], rally_start: float | None) -> Touch | None:
    """Si el primer toque visto no lo da alguien en la línea de fondo, la IA se perdió el saque.

    El sacador está detrás de su línea de fondo (``y`` cerca de 0 o de 1 en el
    campo). Si el primer toque es de un jugador en pleno campo, eso ya es la
    recepción: el saque lo hizo el otro equipo, justo antes.
    """
    if not touches:
        return None
    first = touches[0]
    if first.court is None or first.side is None:
        return None
    y = first.court[1]
    if y < 0.1 or y > 0.9:
        return None  # está en el fondo: puede ser el sacador
    server = "B" if first.side == "A" else "A"
    t = first.t - 1.2
    if rally_start is not None:
        t = max(t, rally_start)
    return Touch(t=round(t, 2), x=first.x, y=first.y, side=server, court=(0.5, 0.02 if server == "B" else 0.98), strength=0.3)


def infer_actions(
    touches: list[Touch],
    landing: tuple[float, float] | None = None,
    *,
    default_team: str = "A",
    rally_start: float | None = None,
) -> list[dict]:
    """Convierte la secuencia de toques en acciones con fundamento y equipo."""
    if not touches:
        return []
    serve = missed_serve(touches, rally_start)
    inferred_serve = serve is not None
    if serve is not None:
        touches = [serve, *touches]
    acts: list[dict] = []
    # Rellena lados desconocidos: se mantiene el anterior.
    side = touches[0].side or default_team
    sides = []
    for tc in touches:
        side = tc.side or side
        sides.append(side)

    possession_count = 0
    prev_side = None
    prev_skill = None
    last_attack_t = -1e9
    for i, (tc, sd) in enumerate(zip(touches, sides)):
        conf = 0.55 if tc.side else 0.3
        if i == 0:
            skill = "S"
            possession_count = 0
            conf = 0.4 if inferred_serve else 0.7 if tc.side else 0.35
        elif sd != prev_side:
            possession_count = 1
            near_net = tc.court is not None and abs(tc.court[1] - 0.5) < 0.12
            if prev_skill == "S":
                skill = "R"
            elif prev_skill == "A" and near_net and tc.t - last_attack_t < 0.6:
                skill = "B"
                possession_count = 0  # el bloqueo no cuenta como toque
            elif prev_skill in ("A", "B"):
                skill = "D"
            else:
                skill = "F" if prev_skill in ("E", "R", "D", "F") else "D"
        else:
            possession_count = min(possession_count + 1, 3)
            skill = {1: "D", 2: "E", 3: "A"}[possession_count]
        acts.append(
            {
                "t": round(tc.t, 2),
                "team": sd,
                "skill": skill,
                "grade": "!",
                "confidence": round(conf * (0.6 + 0.4 * tc.strength), 2),
                "x0": tc.court[0] if tc.court else None,
                "y0": tc.court[1] if tc.court else None,
                "x1": None,
                "y1": None,
            }
        )
        if skill == "A":
            last_attack_t = tc.t
        prev_side, prev_skill = sd, skill

    # El último toque de cada posesión antes de cruzar la red, si es el 2.º,
    # suele ser un ataque de segunda (o balón fácil).
    for i in range(1, len(acts) - 1):
        if acts[i]["skill"] == "E" and acts[i + 1]["team"] != acts[i]["team"]:
            acts[i]["skill"] = "A"
            acts[i]["confidence"] = round(acts[i]["confidence"] * 0.8, 2)

    # Destinos: cada acción termina donde empieza la siguiente.
    for a, b in zip(acts, acts[1:]):
        a["x1"], a["y1"] = b["x0"], b["y0"]

    # Valoración de la última acción según el bote del balón.
    last = acts[-1]
    if landing is not None:
        u, v = landing
        last["x1"], last["y1"] = round(float(u), 3), round(float(v), 3)
        inside = Court.inside(u, v, margin=0.01)
        opponent_side = (v < 0.5) if last["team"] == "A" else (v > 0.5)
        if inside and opponent_side and last["skill"] in ("S", "A", "B"):
            last["grade"] = "#"
            last["confidence"] = round(last["confidence"] * 0.8, 2)
        elif not inside or not opponent_side:
            last["grade"] = "="
            last["confidence"] = round(last["confidence"] * 0.7, 2)
    for a in acts:
        for k in ("x0", "y0", "x1", "y1"):
            if a[k] is not None:
                a[k] = round(float(a[k]), 3)
    return acts


def landing_point(track: Sequence[BallPoint], court: Court) -> tuple[float, float] | None:
    """Último punto fiable del balón proyectado al suelo (su bote)."""
    if not court.calibrated:
        return None
    real = [p for p in track if not p.interpolated]
    if len(real) < 3:
        return None
    tail = real[-6:]
    # el punto más bajo en la imagen del final de la trayectoria
    p = max(tail, key=lambda q: q.y)
    return court.to_court(p.x, p.y)


def set_for_time(set_starts: Sequence[float] | None) -> Callable[[float], int]:
    starts = sorted(set_starts or [])

    def f(t: float) -> int:
        n = 1
        for s in starts:
            if t >= s:
                n += 1
        return n

    return f
