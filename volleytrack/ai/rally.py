"""Qué ha pasado en un rally: toques, equipo, fundamento y cómo acaba.

Es el «cerebro» de la IA. Recibe lo que ve el detector en cada fotograma (el
balón, los jugadores y, con el detector de voleibol, la probabilidad de que
cada jugador esté tocando el balón) y devuelve la lista de acciones del rally.

1. **Balón limpio**: se quitan los «balones» que no se mueven (un balón
   parado junto a la pista, una luz) y se sigue el balón de verdad.
2. **Toques candidatos**: los picos de la probabilidad de toque de cada
   jugador y, si el detector no la da, los cambios bruscos de la trayectoria
   cerca de un jugador.
3. **Lectura con las reglas del voleibol**: un decodificador (programación
   dinámica, como un corrector ortográfico) elige qué toques son reales y de
   qué equipo es cada uno, de forma que todo cuadre con el reglamento: el
   rally empieza con un saque desde detrás del fondo, el saque lo recibe el
   otro equipo, cada equipo da como mucho tres toques, el bloqueo no cuenta
   como toque, el balón tarda un tiempo mínimo en cruzar la red… Cada toque
   aporta pruebas (en qué campo están los pies de quien toca, si la red está
   segura del toque) y el decodificador busca la explicación más probable.
4. **Fundamento**: sale del orden de los toques: saque, recepción (o defensa,
   o balón fácil), colocación y ataque; el toque del rival junto a la red
   justo después de un ataque es un bloqueo.
5. **Final del punto**: dónde bota el balón tras el último toque (dentro o
   fuera, en qué campo) dice quién gana y si el último toque fue punto (``#``)
   o error (``=``).

El ganador definitivo se decide después, mirando también quién saca en el
rally siguiente (``finish_match`` en ``pipeline.py``).
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Sequence

import numpy as np

from .detection import BallPoint, Detection, FrameDetections, track_ball
from .geometry import Court

OTHER = {"A": "B", "B": "A"}


# ---------------------------------------------------------------------------
# 1) Balón


def remove_static_balls(frames: Sequence[FrameDetections], *, radius: float = 0.008, min_frac: float = 0.15) -> list[FrameDetections]:
    """Quita detecciones de balón que se repiten en el mismo sitio buena parte del rally.

    Un balón de verdad no se queda quieto en el aire; uno parado en el suelo
    fuera de la pista, una luz o un adorno redondo sí, y confunden al
    seguimiento.
    """
    pts = [(b.x, b.y) for fd in frames for b in fd.balls]
    if len(frames) < 20 or not pts:
        return list(frames)
    arr = np.array(pts)
    static: list[tuple[float, float]] = []
    # celdas de rejilla con muchas detecciones
    cells: dict[tuple[int, int], list[int]] = {}
    for i, (x, y) in enumerate(arr):
        cells.setdefault((int(x / radius), int(y / radius)), []).append(i)
    for (cx, cy), idx in cells.items():
        near = [j for (ax, ay), js in cells.items() if abs(ax - cx) <= 1 and abs(ay - cy) <= 1 for j in js]
        if len(near) >= min_frac * len(frames):
            c = arr[near].mean(axis=0)
            if not any(math.hypot(c[0] - s[0], c[1] - s[1]) < radius for s in static):
                static.append((float(c[0]), float(c[1])))
    if not static:
        return list(frames)
    out = []
    for fd in frames:
        balls = [b for b in fd.balls if all(math.hypot(b.x - s[0], b.y - s[1]) > radius * 1.5 for s in static)]
        out.append(FrameDetections(t=fd.t, balls=balls, people=fd.people))
    return out


def clean_track(frames: Sequence[FrameDetections]) -> list[BallPoint]:
    frames = remove_static_balls(frames)
    if not frames:
        return []
    dt = float(np.median(np.diff([f.t for f in frames]))) if len(frames) > 2 else 1 / 12
    # el salto máximo se mide por fotograma: a más fps, menos salto
    max_jump = float(np.clip(1.4 * dt, 0.03, 0.15))
    return track_ball(list(frames), max_jump=max_jump, max_gap=max(2, int(round(0.35 / dt))))


# ---------------------------------------------------------------------------
# 2) Toques candidatos


@dataclass
class Candidate:
    t: float
    score: float  # probabilidad de que sea un toque real
    player: Detection | None = None
    court: tuple[float, float] | None = None  # pies de quien toca, en el campo
    ball: tuple[float, float] | None = None  # balón en la imagen
    height: float | None = None  # altura del balón respecto a quien toca: <0 por encima de la cabeza, 1 = pies
    source: str = "toque"
    p_a: float = 0.5  # probabilidad de que sea de nuestro equipo (A)
    speed: float | None = None  # velocidad del balón al salir, en alturas de jugador por segundo


def _ball_near(track: Sequence[BallPoint], t: float, tol: float = 0.12) -> BallPoint | None:
    best = None
    for p in track:
        d = abs(p.t - t)
        if d <= tol and (best is None or d < abs(best.t - t)):
            best = p
    return best


def _reach(ball: tuple[float, float], p: Detection) -> float:
    """Distancia del balón al alcance de un jugador (0 = lo tiene en la mano), en alturas de caja."""
    top = p.y - p.h / 2
    dx = max(abs(ball[0] - p.x) - p.w * 0.9, 0.0)
    if ball[1] < top - 0.7 * p.h:
        dy = top - 0.7 * p.h - ball[1]
    elif ball[1] > p.y + p.h / 2:
        dy = ball[1] - (p.y + p.h / 2)
    else:
        dy = 0.0
    return math.hypot(dx, dy) / max(p.h, 1e-3)


def _side_prob(v: float | None, sharp: float = 0.03) -> float:
    if v is None:
        return 0.5
    z = float(np.clip((v - 0.5) / sharp, -30, 30))
    return float(np.clip(1 / (1 + math.exp(-z)), 0.03, 0.97))


def follow(p: Detection, frames: Sequence[FrameDetections], t: float, window: float = 0.5) -> list[tuple[float, Detection]]:
    """Las cajas del mismo jugador alrededor de ``t`` (por su número de seguimiento o por cercanía)."""
    ordered = sorted(frames, key=lambda f: f.t)
    times = [f.t for f in ordered]
    if not times:
        return [(t, p)]
    k0 = int(np.argmin([abs(x - t) for x in times]))
    out = [(t, p)]
    for step in (1, -1):
        cur = p
        k = k0 + step
        while 0 <= k < len(ordered) and abs(ordered[k].t - t) <= window:
            fd = ordered[k]
            nxt = None
            if cur.track is not None:
                nxt = next((q for q in fd.people if q.track == cur.track), None)
            if nxt is None and fd.people and not any(q.track == cur.track for q in fd.people):
                ranked = sorted(fd.people, key=lambda q: math.hypot(q.x - cur.x, q.y - cur.y))
                q = ranked[0]
                d = math.hypot(q.x - cur.x, q.y - cur.y)
                d2 = math.hypot(ranked[1].x - cur.x, ranked[1].y - cur.y) if len(ranked) > 1 else 1e9
                # otro número de seguimiento (empieza un clip nuevo): solo si no hay duda
                if d < 0.25 * cur.h and 0.85 < q.h / max(cur.h, 1e-6) < 1.18 and d2 > 2 * d:
                    nxt = q
            if nxt is not None:
                out.append((fd.t, nxt))
                cur = nxt
            k += step
    return out


def grounded_feet(p: Detection, frames: Sequence[FrameDetections], t: float, window: float = 0.5) -> tuple[float, float]:
    """Pies de un jugador apoyados en el suelo cerca del instante ``t``.

    Al saltar (remate, bloqueo, saque en salto) los pies suben en la imagen y
    la calibración los llevaría hacia la red o al otro campo. Se sigue al
    jugador medio segundo antes y después y se toma el punto más bajo de sus
    pies (el suelo).
    """
    best = p.feet
    for _, q in follow(p, frames, t, window):
        if q.feet[1] > best[1]:
            best = q.feet
    return best


def _with_court(c: Candidate, court: Court, frames: Sequence[FrameDetections] = (), track: Sequence[BallPoint] = ()) -> Candidate:
    if c.player is not None and court.calibrated:
        uv = court.to_court(*grounded_feet(c.player, frames, c.t))
        if uv:
            c.court = (float(uv[0]), float(uv[1]))
            c.p_a = _side_prob(c.court[1])
    if c.player is not None and c.ball is not None:
        top = c.player.y - c.player.h / 2
        c.height = (c.ball[1] - top) / max(c.player.h, 1e-3)
    if c.player is not None and track:
        a = _ball_near(track, c.t + 0.05, 0.08)
        b = _ball_near(track, c.t + 0.25, 0.08)
        if a is not None and b is not None and b.t > a.t:
            c.speed = math.hypot(b.x - a.x, b.y - a.y) / (b.t - a.t) / max(c.player.h, 1e-3)
    return c


def touch_candidates(frames: Sequence[FrameDetections], track: Sequence[BallPoint], court: Court,
                     *, threshold: float = 0.4, window: float = 0.3) -> list[Candidate]:
    """Toques según la red de voleibol: picos de la probabilidad de toque."""
    real = [q for q in track if not q.interpolated]

    def fit(p: Detection, ball) -> float:
        # la red a veces marca a quien está al lado: preferimos a quien tiene el balón al alcance
        if ball is None:
            return p.touch
        d = _reach(ball, p)
        return p.touch * (1.0 if d < 0.5 else 0.5 if d < 1.5 else 0.2)

    peaks: list[tuple[float, float, Detection]] = []
    for fd in frames:
        if not fd.people or max(p.touch for p in fd.people) < threshold:
            continue
        bp = _ball_near(real, fd.t, 0.05)
        ball = (bp.x, bp.y) if bp else None
        best = max((p for p in fd.people if p.touch >= 0.3), key=lambda p: fit(p, ball))
        score = max(best.touch, threshold)
        peaks.append((fd.t, score, best))
    # supresión de no máximos: un toque dura varios fotogramas. Dos toques casi a
    # la vez solo valen si son de jugadores en sitios distintos (ataque y bloqueo).
    def where(t, p):
        if court.calibrated:
            uv = court.to_court(*grounded_feet(p, frames, t, 0.3))
            if uv:
                return uv[0] * 9.0, uv[1] * 18.0
        return None

    peaks.sort(key=lambda x: -x[1])
    chosen: list[tuple[float, float, Detection, tuple | None]] = []
    for t, s, p in peaks:
        if any(abs(t - c[0]) < 0.1 and c[2] is p for c in chosen):
            continue
        close = [c for c in chosen if abs(t - c[0]) < window]
        if not close:
            chosen.append((t, s, p, where(t, p)))
            continue
        w = where(t, p)
        if w is not None and all(c[3] is not None and math.hypot(w[0] - c[3][0], w[1] - c[3][1]) > 1.2 for c in close):
            chosen.append((t, s, p, w))
    out = []
    for t, s, p, _ in sorted(chosen, key=lambda x: x[0]):
        bp = _ball_near(real, t, 0.1)
        ball = (bp.x, bp.y) if bp else None
        if ball is not None:
            # ¿está el balón al alcance de quien «toca»? Si está lejos, la red se equivoca.
            d = _reach(ball, p)
            if d < 0.5:
                s = 1 - (1 - s) * 0.5
            elif d > 1.5:
                s *= 0.35
        out.append(_with_court(Candidate(t=t, score=s, player=p, ball=ball, source="toque"), court, frames, track))
    return _merge_close(out, window)


def _far(a: Detection, b: Detection) -> bool:
    """Dos cajas de jugadores distintos y separados (dos toques casi a la vez, p. ej. ataque y bloqueo)."""
    return math.hypot(a.x - b.x, a.y - b.y) > max(a.h, b.h) * 0.8


def _merge_close(cands: list[Candidate], window: float) -> list[Candidate]:
    out: list[Candidate] = []
    for c in cands:
        if out and c.t - out[-1].t < window * 0.5 and (c.player is None or out[-1].player is None or not _far(c.player, out[-1].player)):
            if c.score > out[-1].score:
                out[-1] = c
            continue
        out.append(c)
    return out


def trajectory_candidates(frames: Sequence[FrameDetections], track: Sequence[BallPoint], court: Court,
                          min_speed: float = 0.0) -> list[Candidate]:
    """Toques por cambios bruscos de la trayectoria (cuando el detector no da toques)."""
    from .touches import find_touches

    by_t = sorted(frames, key=lambda f: f.t)
    times = np.array([f.t for f in by_t]) if by_t else np.array([])
    out = []
    real = [q for q in track if not q.interpolated]
    for tc in find_touches(track, min_angle=35.0):
        if _is_apex(real, tc.t, min_speed=min_speed):
            continue  # el balón llega arriba del todo y empieza a caer: es la gravedad, no un toque
        player = None
        if len(times):
            j = int(np.argmin(np.abs(times - tc.t)))
            if abs(times[j] - tc.t) < 0.25 and by_t[j].people:
                near = min(by_t[j].people, key=lambda p: _reach((tc.x, tc.y), p))
                if _reach((tc.x, tc.y), near) < 0.6:
                    player = near
        # sin red de toques, un cambio brusco de dirección es casi siempre un toque
        score = 0.55 + 0.4 * tc.strength
        if player is None and any(f.people for f in by_t[:5]):
            score -= 0.15  # nadie cerca del balón: puede ser un rebote o un falso balón
        c = Candidate(t=tc.t, score=float(np.clip(score, 0.05, 0.9)), player=player, ball=(tc.x, tc.y), source="trayectoria")
        c = _with_court(c, court, frames, track)
        if player is None and court.calibrated:
            # sin jugador, solo sabemos que el balón está encima de algún punto: pista débil
            uv = court.to_court(tc.x, tc.y)
            if uv:
                c.court = (float(np.clip(uv[0], -0.2, 1.2)), float(np.clip(uv[1], -0.2, 1.2)))
                c.p_a = 0.5 + 0.3 * (_side_prob(uv[1], 0.1) - 0.5)
        out.append(c)
    return out


def _is_apex(track: Sequence[BallPoint], t: float, span: float = 0.25, min_speed: float = 0.0) -> bool:
    """El punto más alto de una parábola: sube y baja sin cambiar de lado (en la imagen y crece hacia abajo)."""
    before = [p for p in track if t - span <= p.t < t - 0.02]
    after = [p for p in track if t + 0.02 < p.t <= t + span]
    def speed(seg):
        return math.hypot(seg[-1].x - seg[0].x, seg[-1].y - seg[0].y) / max(seg[-1].t - seg[0].t, 1e-3) if len(seg) >= 2 else 0.0
    if min_speed and max(speed(before), speed(after)) < min_speed:
        return True  # el balón casi no se mueve en la imagen: no hay golpe que lo explique
    if len(before) < 2 or len(after) < 2:
        return False
    vx0 = (before[-1].x - before[0].x) / max(before[-1].t - before[0].t, 1e-3)
    vy0 = (before[-1].y - before[0].y) / max(before[-1].t - before[0].t, 1e-3)
    vx1 = (after[-1].x - after[0].x) / max(after[-1].t - after[0].t, 1e-3)
    vy1 = (after[-1].y - after[0].y) / max(after[-1].t - after[0].t, 1e-3)
    same_way = vx0 * vx1 > 0 and 0.4 < abs(vx1) / max(abs(vx0), 1e-6) < 2.5
    still = abs(vx0) < 0.02 and abs(vx1) < 0.02
    return vy0 <= 0.02 and vy1 >= -0.02 and (same_way or still)


def candidates(frames: Sequence[FrameDetections], track: Sequence[BallPoint], court: Court) -> list[Candidate]:
    has_touch = any(p.touch > 0 for fd in frames for p in fd.people)
    if has_touch:
        cands = touch_candidates(frames, track, court)
        # completamos con cambios de trayectoria muy claros que la red no marcó
        for c in trajectory_candidates(frames, track, court, min_speed=0.3):
            if c.player is not None and c.score > 0.55 and all(abs(c.t - o.t) > 0.4 for o in cands):
                c.score *= 0.6
                cands.append(c)
        return sorted(cands, key=lambda c: c.t)
    return trajectory_candidates(frames, track, court)


# ---------------------------------------------------------------------------
# 3) Lectura con las reglas


@dataclass
class _State:
    score: float
    team: str
    count: int  # 0 = saque, 1-3 toques de la posesión, 4 = bloqueo
    t: float
    path: list[tuple[int, str, int]] = field(default_factory=list)  # (candidato, equipo, cuenta)
    virtual_serve: str | None = None


def _log(p: float) -> float:
    return math.log(min(max(p, 1e-4), 1 - 1e-4))


MISS = math.log(0.12)  # un toque que no vimos
KEEP, CROSS = math.log(0.85), math.log(0.15)  # tras el 1.º o 2.º toque, casi siempre sigue jugando el mismo equipo


def skill_fit(c: Candidate, cnt: int) -> float:
    """Cuánto encaja el toque con su papel: 1 recepción/defensa, 2 colocación, 3 ataque, 4 bloqueo."""
    ll = 0.0
    if c.height is not None and cnt in (1, 2, 3, 4):
        over = c.height < 0.15
        ll += _log((0.85 if over else 0.15) if cnt != 1 else (0.2 if over else 0.8))
    if c.speed is not None and cnt in (1, 2, 3):
        fast = c.speed > 6.0
        ll += 0.7 * _log({1: 0.35, 2: 0.2, 3: 0.75}[cnt] if fast else {1: 0.65, 2: 0.8, 3: 0.25}[cnt])
    return ll


def decode(cands: Sequence[Candidate], *, serving_prior: float = 0.0, beam: int = 64) -> tuple[list[tuple[int, str, int]], str | None]:
    """Elige toques reales y equipo de cada uno.

    Devuelve ``[(índice del candidato, equipo, cuenta)]`` y, si el saque no se
    vio, el equipo que sacó (saque «virtual»). ``serving_prior`` es la
    log-probabilidad a favor de que saque A (por el rally anterior).
    """
    n = len(cands)
    if n == 0:
        return [], None
    states: list[_State] = []
    # arranques: el saque es un candidato, o no se vio
    for team in "AB":
        prior = serving_prior if team == "A" else -serving_prior
        prior = 0.5 * prior
        # saque no visto: el primer toque real será la recepción del otro equipo
        states.append(_State(prior - 2.0, team, 0, -1e9, [], virtual_serve=team))
    best_final: _State | None = None
    alive = [_State(0.0, "", -1, -1e9, [])]  # aún sin saque
    for i, c in enumerate(cands):
        p_real = float(np.clip(c.score, 0.03, 0.97))
        new: list[_State] = []
        for st in alive + states:
            # 1) descartar el candidato
            new.append(_State(st.score + _log(1 - p_real), st.team, st.count, st.t, st.path, st.virtual_serve))
            # 2) aceptarlo con cada equipo posible
            for team in "AB":
                emit = _log(p_real) + _log(c.p_a if team == "A" else 1 - c.p_a)
                if st.count == -1:
                    # primer toque: el saque
                    prior = serving_prior if team == "A" else -serving_prior
                    sc = st.score + emit + 0.5 * prior + _serve_fit(c, team)
                    new.append(_State(sc, team, 0, c.t, st.path + [(i, team, 0)]))
                    continue
                gap = c.t - st.t
                if st.count == 0 and st.virtual_serve is None and team == st.team:
                    continue  # el saque lo juega siempre el otro equipo
                if st.count == 0 and st.virtual_serve is not None and team == st.team and not st.path:
                    continue
                if team == st.team and st.count in (1, 2, 3):
                    pen = (-2.5 if gap < 0.35 else 0.0) + KEEP
                    last = cands[st.path[-1][0]] if st.path else None
                    if last is not None and _same_player(last, c):
                        pen -= 3.0  # nadie toca dos veces seguidas (salvo tras bloquear)
                    for cnt, extra in ((st.count + 1, 0.0), (st.count + 2, MISS)):
                        if cnt <= 3:
                            new.append(_State(st.score + emit + pen + extra + skill_fit(c, cnt), team, cnt, c.t,
                                              st.path + [(i, team, cnt)], st.virtual_serve))
                    continue
                if team == st.team and st.count == 4:
                    # tras su propio bloqueo, el equipo que bloquea sigue con el primer toque
                    new.append(_State(st.score + emit + skill_fit(c, 1), team, 1, c.t, st.path + [(i, team, 1)], st.virtual_serve))
                    continue
                if team == st.team:
                    continue
                # cambio de campo
                near_net = c.court is not None and abs(c.court[1] - 0.5) < 0.15
                if st.count in (2, 3) and gap < 0.45 and near_net and (c.height is None or c.height < 0.35):
                    # bloqueo justo después de un ataque
                    new.append(_State(st.score + emit - 1.0 + skill_fit(c, 4), team, 4, c.t, st.path + [(i, team, 4)], st.virtual_serve))
                    pen = -1.5
                else:
                    pen = 0.0
                if st.count == 0:
                    min_gap = 0.7  # el saque tarda en llegar
                elif st.count == 4:
                    min_gap = 0.15
                else:
                    min_gap = 0.3
                if gap < min_gap:
                    pen -= 3.0
                if st.count in (1, 2):
                    pen += CROSS  # pasar el balón al rival en el 1.º o 2.º toque es poco habitual
                for cnt, extra in ((1, 0.0), (2, MISS), (3, 2 * MISS)):
                    if st.count == 0 and cnt > 1:
                        continue  # la recepción la vemos casi siempre
                    new.append(_State(st.score + emit + pen + extra + skill_fit(c, cnt), team, cnt, c.t,
                                      st.path + [(i, team, cnt)], st.virtual_serve))
        # poda: nos quedamos con los mejores estados distintos
        new.sort(key=lambda s: -s.score)
        seen = set()
        kept: list[_State] = []
        for s in new:
            key = (s.team, s.count, s.path[-1][0] if s.path else -1, s.virtual_serve, bool(s.path))
            if key in seen:
                continue
            seen.add(key)
            kept.append(s)
            if len(kept) >= beam:
                break
        alive = [s for s in kept if s.count == -1]
        states = [s for s in kept if s.count != -1]
    finals = [s for s in states if s.path]
    if not finals:
        return [], None
    best_final = max(finals, key=lambda s: s.score)
    return best_final.path, best_final.virtual_serve


def _same_player(a: Candidate, b: Candidate) -> bool:
    if a.player is None or b.player is None:
        return False
    la, lb = getattr(a.player, "link", None), getattr(b.player, "link", None)
    if la is not None and lb is not None:
        return la == lb
    return a.court is not None and b.court is not None and math.hypot((a.court[0] - b.court[0]) * 9, (a.court[1] - b.court[1]) * 18) < 0.5


def _serve_fit(c: Candidate, team: str) -> float:
    """Encaja como saque de ``team``: quien toca está detrás de su línea de fondo."""
    if c.court is None:
        return -0.5
    v = c.court[1]
    # el sacador tiene los pies detrás de la línea de fondo al golpear
    if team == "A":
        return 1.5 if v > 0.98 else -0.5 if v > 0.93 else -3.0
    return 1.5 if v < 0.02 else -0.5 if v < 0.07 else -3.0


# ---------------------------------------------------------------------------
# 4-5) Fundamentos y final


def landing_after(track: Sequence[BallPoint], t: float, court: Court) -> tuple[float, float] | None:
    """Dónde bota el balón después del instante ``t`` (el primer bote)."""
    if not court.calibrated:
        return None
    pts = [p for p in track if p.t > t + 0.05 and not p.interpolated]
    if len(pts) < 3:
        return None
    ys = np.array([p.y for p in pts])
    # primer mínimo de altura en pantalla (máximo de y) en el que el balón deja de bajar
    for k in range(1, len(pts) - 1):
        if ys[k] >= ys[k - 1] and ys[k] > ys[k + 1] + 0.002 and ys[k] - ys[max(0, k - 3)] > 0.003:
            return court.to_court(pts[k].x, pts[k].y)
    p = max(pts[-6:], key=lambda q: q.y)
    return court.to_court(p.x, p.y)


def label(cands: Sequence[Candidate], path, virtual_serve, *, rally_start: float | None = None) -> list[dict]:
    acts: list[dict] = []
    if virtual_serve is not None and path:
        first = cands[path[0][0]]
        t = first.t - 1.2
        if rally_start is not None:
            t = max(t, rally_start)
        y = 0.02 if virtual_serve == "B" else 0.98
        acts.append({"t": round(t, 2), "team": virtual_serve, "skill": "S", "grade": "!", "confidence": 0.35,
                     "x0": 0.5, "y0": y, "count": 0})
    for i, team, cnt in path:
        c = cands[i]
        conf = c.score * max(c.p_a, 1 - c.p_a) if c.player is not None else c.score * 0.6
        acts.append({"t": round(c.t, 2), "team": team, "skill": "?", "grade": "!", "confidence": round(conf, 2),
                     "x0": c.court[0] if c.court else None, "y0": c.court[1] if c.court else None, "count": cnt,
                     "link": getattr(c.player, "link", None)})
    # fundamentos por el orden
    prev = None
    for k, a in enumerate(acts):
        nxt = acts[k + 1] if k + 1 < len(acts) else None
        cnt = a["count"]
        if cnt == 0:
            a["skill"] = "S"
        elif cnt == 4:
            a["skill"] = "B"
        elif cnt == 1:
            if prev is None or prev["skill"] == "S":
                a["skill"] = "R"
            elif prev["skill"] in ("A", "B") or prev["team"] == a["team"]:
                a["skill"] = "D"
            else:
                a["skill"] = "F"  # el rival pasó el balón sin atacar
        elif cnt == 2:
            a["skill"] = "A" if nxt is not None and nxt["team"] != a["team"] else "E"
        else:
            a["skill"] = "A"
        prev = a
    for a, b in zip(acts, acts[1:]):
        a["x1"], a["y1"] = b["x0"], b["y0"]
    if acts:
        acts[-1]["x1"] = acts[-1]["y1"] = None
    return acts


def grade_end(acts: list[dict], landing: tuple[float, float] | None) -> None:
    """Valoración del último toque según el bote: punto (#) o error (=)."""
    if not acts:
        return
    last = acts[-1]
    if landing is None:
        return
    u, v = landing
    last["x1"], last["y1"] = round(float(u), 3), round(float(v), 3)
    # metros hasta la línea o la red más cercana: si bota casi encima, la duda es grande
    margin = min(abs(v - 0.5) * 18, abs(u) * 9, abs(1 - u) * 9, abs(v) * 18, abs(1 - v) * 18)
    last["landing_margin"] = round(float(margin), 2)
    inside = Court.inside(u, v, margin=0.015)
    land_side = "B" if v < 0.5 else "A"
    if inside and land_side != last["team"]:
        if last["skill"] in ("S", "A", "B"):
            last["grade"] = "#"
        else:
            last["winner_hint"] = last["team"]
    else:
        last["grade"] = "="
        # si el último toque fue una recepción o defensa fallida, el ataque o saque anterior fue punto
        prev = acts[-2] if len(acts) > 1 else None
        if prev and prev["team"] != last["team"] and prev["skill"] in ("S", "A") and last["skill"] in ("R", "D", "F"):
            prev["grade"] = "#"
        if last["skill"] == "B" and prev and prev["skill"] == "A":
            # bloqueo que se va fuera: el atacante gana el punto (en estadísticas, error del bloqueo)
            pass
    # un bloqueo que bota en el campo del atacante es un ataque bloqueado
    if last["skill"] == "B" and last["grade"] == "#" and len(acts) > 1 and acts[-2]["skill"] == "A":
        acts[-2]["grade"] = "/"


def on_floor(b: BallPoint, court: Court) -> bool | None:
    """¿Está el balón en el suelo? Se compara su tamaño con el que tendría en el suelo.

    Si el balón está en el aire, el punto del suelo que hay «detrás» en la
    imagen está más lejos de la cámara, y allí un balón se vería más pequeño
    de lo que se ve. ``None`` si no se puede saber (sin calibrar o sin tamaño).
    """
    if not court.calibrated or b.w <= 0:
        return None
    uv = court.to_court(b.x, b.y + b.h / 2)
    if not uv:
        return None
    # tamaño en la imagen de 21 cm en el suelo en ese punto, a lo ancho y a lo largo; una
    # esfera se ve del tamaño de la dirección que no se acorta con la perspectiva (la mayor)
    du, dv = 0.21 / 9.0 / 2, 0.21 / 18.0 / 2
    sizes = []
    for a, c in ((court.to_image(uv[0] - du, uv[1]), court.to_image(uv[0] + du, uv[1])),
                 (court.to_image(uv[0], uv[1] - dv), court.to_image(uv[0], uv[1] + dv))):
        if a and c:
            sizes.append(math.hypot(c[0] - a[0], c[1] - a[1]))
    expected = max(sizes, default=0.0)
    if expected <= 0:
        return None
    return 0.55 < b.w / expected < 1.6


def find_bounces(track: Sequence[BallPoint], frames: Sequence[FrameDetections], cands: Sequence[Candidate],
                 after: float, court: Court | None = None) -> list[tuple[BallPoint, bool]]:
    """Botes del balón en el suelo después de ``after``: ``[(punto, seguro)]``.

    Un bote es un punto en el que el balón deja de bajar y vuelve a subir de
    golpe **sin que nadie lo toque**. Es ``seguro`` cuando el cambio es fuerte y
    no hay ningún posible toque cerca: entonces lo que pasa después (recoger el
    balón, pasárselo al que va a sacar) ya no es parte del rally.
    """
    pts = [p for p in track if p.t > after and not p.interpolated]
    out: list[tuple[BallPoint, bool]] = []
    if len(pts) < 5:
        return out
    by_t = {round(f.t, 3): f for f in frames}
    times = sorted(by_t)
    touch_model = any(c.source == "toque" for c in cands)
    for k in range(2, len(pts) - 2):
        a, b, c = pts[k - 2], pts[k], pts[k + 2]
        if c.t - a.t > 0.5:
            continue
        v_in = (b.y - a.y) / max(b.t - a.t, 1e-3)
        v_out = (c.y - b.y) / max(c.t - b.t, 1e-3)
        if not (v_in > 0.04 and v_out < -0.15 * v_in and v_out < -0.01 and b.y >= max(a.y, c.y)):
            continue
        if any(abs(cd.t - b.t) < 0.25 and cd.score > 0.5 and cd.source == "toque" for cd in cands):
            continue
        j = int(np.argmin([abs(t - b.t) for t in times])) if times else -1
        if not touch_model and j >= 0 and abs(times[j] - b.t) < 0.1:
            if any(_reach((b.x, b.y), p) < 0.15 and p.y - p.h / 2 < b.y < p.y + p.h * 0.45 for p in by_t[times[j]].people):
                continue  # el balón está en las manos/brazos de alguien: no es un bote
        if out and b.t - out[-1][0].t < 0.3:
            continue
        floor = on_floor(b, court) if court is not None else None
        if floor is False:
            continue  # el balón está en el aire: es un toque que no vimos, no un bote
        sure = (touch_model and floor is True and v_in > 0.12 and v_out < -0.03
                and not any(abs(cd.t - b.t) < 0.35 and cd.score > 0.3 for cd in cands))
        out.append((b, sure))
    return out


@dataclass
class Prepared:
    track: list[BallPoint]
    cands: list[Candidate]
    bounces: list[tuple[BallPoint, bool]]
    formation: dict[int, tuple[float, float]] = field(default_factory=dict)  # jugadores del campo de cerca antes del saque
    formation_far: dict[int, tuple[float, float]] = field(default_factory=dict)  # los del campo de lejos


def prepare(frames: Sequence[FrameDetections], court: Court) -> Prepared:
    """Lo que no depende del resto del partido: trayectoria, toques candidatos y bote final."""
    from .tracking import formation, link_tracks

    link_tracks(frames)
    track = clean_track(frames)
    cands = candidates(frames, track, court)
    form: dict[int, tuple[float, float]] = {}
    far: dict[int, tuple[float, float]] = {}
    if cands:
        serve = next((c for c in cands[:3] if max(_serve_fit(c, "A"), _serve_fit(c, "B")) > 0), cands[0])
        form = formation(frames, court, serve.t)
        far = formation(frames, court, serve.t, side="B")
    bounces: list[tuple[BallPoint, bool]] = []
    if cands:
        bounces = find_bounces(track, frames, cands, cands[0].t + 0.5, court)
        sure = next((b for b, ok in bounces if ok), None)
        if sure is not None:
            cands = [c for c in cands if c.t < sure.t]
            bounces = [(b, ok) for b, ok in bounces if b.t <= sure.t]
    return Prepared(track, cands, bounces, form, far)


def interpret(prep: Prepared, court: Court, *, rally_start: float | None = None, serving_prior: float = 0.0) -> list[dict]:
    """Toques candidatos → acciones, con una pista de quién saca (log-probabilidad a favor de A)."""
    path, virtual = decode(prep.cands, serving_prior=serving_prior)
    acts = label(prep.cands, path, virtual, rally_start=rally_start)
    if acts:
        bounce = next((b for b, _ in prep.bounces if b.t > acts[-1]["t"] + 0.15), None)
        if bounce is not None and court.calibrated:
            # el balón toca el suelo por abajo: su centro está un radio más arriba
            landing = court.to_court(bounce.x, bounce.y + bounce.h / 2)
        else:
            landing = landing_after(prep.track, acts[-1]["t"], court)
        grade_end(acts, landing)
        acts[0]["serve_seen"] = virtual is None
        if virtual is None and path:
            acts[0]["serve_fit"] = _serve_fit(prep.cands[path[0][0]], path[0][1])
    for a in acts:
        a.pop("count", None)
        for k in ("x0", "y0", "x1", "y1"):
            if a.get(k) is not None:
                a[k] = round(float(np.clip(a[k], -0.3, 1.3)), 3)
    return acts


def analyse(frames: Sequence[FrameDetections], court: Court, *, rally_start: float | None = None,
            serving_prior: float = 0.0) -> tuple[list[BallPoint], list[dict]]:
    """Detecciones de un rally → (trayectoria del balón, acciones)."""
    prep = prepare(frames, court)
    return prep.track, interpret(prep, court, rally_start=rally_start, serving_prior=serving_prior)


def has_serve(prep: Prepared, min_score: float = 0.5) -> bool:
    """¿Empieza con un saque claro (alguien detrás de la línea de fondo golpea el balón)?"""
    return any(c.score >= min_score and max(_serve_fit(c, "A"), _serve_fit(c, "B")) > 0 for c in prep.cands[:3])


DROP_NO_SERVE = False  # sin saque y lejos del anterior: se deja como rally aparte


def group_by_serve(items: Sequence[tuple[float, float, Prepared]], max_gap: float = 3.0) -> list[list[int]]:
    """Sin marcador: cada punto empieza con un saque.

    ``items`` son los tramos con movimiento ``(inicio, fin, preparado)`` en orden.
    Un tramo con saque empieza un rally; uno sin saque es la continuación del
    anterior si está a menos de ``max_gap`` segundos (la IA partió el rally en una
    pausa) y, si no, es otra cosa (recoger balones, calentar) y se descarta.
    Devuelve los grupos de índices que forman cada rally.
    """
    groups: list[list[int]] = []
    last_end = -1e9
    for i, (start, end, prep) in enumerate(items):
        if has_serve(prep) or not groups:
            groups.append([i])
        elif start - last_end <= max_gap:
            groups[-1].append(i)
        elif DROP_NO_SERVE:
            continue
        else:
            groups.append([i])
        last_end = end
    return groups


def merge_prepared(parts: Sequence[Prepared]) -> Prepared:
    """Une varios trozos de un mismo rally."""
    if len(parts) == 1:
        return parts[0]
    return Prepared([p for x in parts for p in x.track], [c for x in parts for c in x.cands],
                    [b for x in parts for b in x.bounces], parts[0].formation, parts[0].formation_far)
