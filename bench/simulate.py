"""Simulador de partidos de voleibol con la «verdad» conocida.

Sirve para medir la IA sin vídeos etiquetados a mano: se juega un partido
entero (sets, rotaciones, saque, recepción, colocación, ataque, bloqueo,
defensa, errores…) con el balón volando con física real en 3D, se proyecta con
una cámara como las de un pabellón y se generan las **detecciones** que daría el
detector (balón, jugadores y, con el detector de voleibol, la probabilidad de
toque de cada jugador) con sus fallos típicos: balones que no se ven, falsos
positivos, jugadores tapados, cajas que tiemblan, toques que la red no ve.

Así se puede comprobar cada pieza de la IA (toques, equipo, fundamento,
ganador del punto, jugador, marcador) contra la respuesta correcta y repetir
con miles de rallies y cámaras distintas.

Coordenadas del mundo, en metros: ``x`` a lo ancho (0-9), ``y`` a lo largo
(0-18, la red en ``y = 9``) y ``z`` hacia arriba. El rival (B) está en
``y < 9`` y nuestro equipo (A) en ``y > 9``, igual que el campo normalizado
de la app (``u = x / 9``, ``v = y / 18``).
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any

import numpy as np

from volleytrack.ai.detection import Detection, FrameDetections

G = 9.81
NET_Y = 9.0
NET_TOP = 2.43
BALL_R = 0.105
OTHER = {"A": "B", "B": "A"}

# ---------------------------------------------------------------------------
# Cámara


@dataclass
class Camera:
    pos: tuple[float, float, float]
    look: tuple[float, float, float]
    hfov: float = 75.0
    aspect: float = 16 / 9

    def __post_init__(self):
        p, l = np.array(self.pos, float), np.array(self.look, float)
        f = l - p
        self.f = f / np.linalg.norm(f)
        r = np.cross([0, 0, 1.0], self.f)  # imagen «espejada»: así x = 9 queda a la derecha de A, como en la app
        self.r = r / np.linalg.norm(r)
        self.u = np.cross(self.f, self.r)
        self.p = p
        self.focal = 0.5 / math.tan(math.radians(self.hfov) / 2)  # en anchos de imagen

    def project(self, x: float, y: float, z: float) -> tuple[float, float] | None:
        d = np.array([x, y, z]) - self.p
        zc = float(d @ self.f)
        if zc < 0.3:
            return None
        xc, yc = float(d @ self.r), float(d @ self.u)
        return 0.5 + self.focal * xc / zc, 0.5 - self.focal * self.aspect * yc / zc

    def corners(self) -> list[list[float]]:
        """Las 4 esquinas en el orden en que las marca el entrenador en la app."""
        pts = [(0, 0), (9, 0), (9, 18), (0, 18)]
        return [list(self.project(x, y, 0.0)) for x, y in pts]


CAMERAS = {
    # detrás de nuestro fondo, baja (trípode en la grada baja o en el suelo)
    "fondo_baja": Camera((4.5, 25.0, 2.3), (4.5, 6.0, 0.8), 72),
    # detrás de nuestro fondo, alta (grada)
    "fondo_alta": Camera((4.5, 27.0, 7.0), (4.5, 8.0, 0.0), 68),
    # en la grada lateral, a la altura de la red
    "lateral": Camera((-11.0, 9.0, 5.0), (4.5, 9.0, 0.3), 85),
    # en una esquina, detrás de nuestro fondo
    "esquina": Camera((-4.0, 25.0, 5.0), (4.5, 9.0, 0.3), 75),
}

# ---------------------------------------------------------------------------
# Equipos y rotaciones

# Posiciones de base de nuestro equipo (A) por posición de rotación P1..P6.
BASE_A = {1: (7.4, 16.0), 2: (7.6, 10.6), 3: (4.5, 10.6), 4: (1.4, 10.6), 5: (1.6, 16.0), 6: (4.5, 15.2)}
FRONT_X = {4: 1.2, 3: 4.5, 2: 7.8}  # dónde remata cada zona delantera


class SwitchedCamera:
    """La misma cámara con los equipos cambiados de campo (sets pares): se ve el mundo girado."""

    def __init__(self, cam: Camera):
        self.cam, self.aspect = cam, cam.aspect

    def project(self, x: float, y: float, z: float) -> tuple[float, float] | None:
        return self.cam.project(9.0 - x, 18.0 - y, z)


def mirror(x: float, y: float) -> tuple[float, float]:
    return 9.0 - x, 18.0 - y


def to_team(team: str, x: float, y: float) -> tuple[float, float]:
    """Coordenadas de A → las del equipo ``team`` (B juega en espejo)."""
    return (x, y) if team == "A" else mirror(x, y)


@dataclass
class Contact:
    t: float
    team: str
    skill: str
    player: int  # id del jugador (A: 1-6 en la base; B: 101-106)
    pos: tuple[float, float, float]  # balón en el contacto
    grade: str = "!"


@dataclass
class Rally:
    start: float
    end: float
    set_number: int
    serving: str
    contacts: list[Contact]
    winner: str
    landing: tuple[float, float] | None  # bote final (u, v) o None si fue a la red
    ball: list[tuple[float, float, float, float]]  # (t, x, y, z) muestreado a 60 Hz
    feet: dict[int, list[tuple[float, float, float, float]]]  # keyframes (t, x, y, z_pies)
    rotation_a: list[int]  # quién está en P1..P6 de A durante el rally
    rotation_b: list[int]


@dataclass
class Match:
    rallies: list[Rally]
    lineups: dict[int, dict[str, Any]]
    players: list[dict[str, Any]]
    camera: Camera
    scores: dict[int, tuple[int, int]] = field(default_factory=dict)


ROLES = {1: "Colocador/a", 2: "Receptor/a", 3: "Central", 4: "Opuesto/a", 5: "Receptor/a", 6: "Central"}


class Sim:
    """Genera un partido. ``level`` (0-1) sube la calidad del juego: menos errores, rallies más largos."""

    def __init__(self, seed: int = 0, level: float = 0.5):
        self.rng = np.random.default_rng(seed)
        self.level = level

    # -- utilidades --------------------------------------------------------
    def u(self, a: float, b: float) -> float:
        return float(self.rng.uniform(a, b))

    def chance(self, p: float) -> bool:
        return bool(self.rng.random() < p)

    @staticmethod
    def ballistic(p0, p1, T):
        p0, p1 = np.asarray(p0, float), np.asarray(p1, float)
        v0 = (p1 - p0 - 0.5 * np.array([0, 0, -G]) * T * T) / T
        return v0

    def fly(self, p0, p1, T, crosses: bool):
        """Vuelo parabólico; si cruza la red, se alarga hasta que la pasa."""
        for _ in range(30):
            v0 = self.ballistic(p0, p1, T)
            if not crosses or abs(v0[1]) < 1e-6:
                return v0, T
            s = (NET_Y - p0[1]) / v0[1]
            if 0 <= s <= T:
                z = p0[2] + v0[2] * s - 0.5 * G * s * s
                if z >= NET_TOP + BALL_R + 0.08:
                    return v0, T
            else:
                return v0, T
            T *= 1.08
        return v0, T

    # -- un rally -----------------------------------------------------------
    def play_rally(self, t0: float, serving: str, rot: dict[str, list[int]], set_no: int) -> Rally:
        lv = self.level
        contacts: list[Contact] = []
        segs: list[tuple[float, np.ndarray, np.ndarray, float]] = []  # (t_ini, p0, v0, T)
        pos_of: dict[int, tuple[float, float]] = {}
        for team in "AB":
            for slot, pid in enumerate(rot[team], start=1):
                pos_of[pid] = to_team(team, *BASE_A[slot])
        feet: dict[int, list[tuple[float, float, float, float]]] = {pid: [(t0, *pos_of[pid], 0.0)] for pid in pos_of}

        def move(pid, t, x, y, jump=0.0):
            feet[pid].append((t, x, y, 0.0))
            if jump:
                feet[pid].insert(-1, (t - 0.25, x, y, 0.0))
                feet[pid][-1] = (t, x, y, jump)
                feet[pid].append((t + 0.3, x, y, 0.0))

        def setter_of(team):
            return next((p for p in rot[team] if p % 100 == 1), rot[team][0])

        def front_row(team):
            return {2: rot[team][1], 3: rot[team][2], 4: rot[team][3]}

        def back_row(team):
            return {1: rot[team][0], 6: rot[team][5], 5: rot[team][4]}

        def nearest(team, x, y, exclude=()):
            cands = [p for p in rot[team] if p not in exclude]
            return min(cands, key=lambda p: math.hypot(pos_of[p][0] - x, pos_of[p][1] - y))

        def own_half_point(team, depth_min=1.0, depth_max=8.0, xmin=0.6, xmax=8.4):
            x = self.u(xmin, xmax)
            d = self.u(depth_min, depth_max)
            return (x, NET_Y + d) if team == "A" else (x, NET_Y - d)

        def out_point(team):
            """Un bote fuera del campo de ``team``."""
            if self.chance(0.5):  # largo
                y = 18 + self.u(0.3, 2.5) if team == "A" else -self.u(0.3, 2.5)
                return (self.u(0.5, 8.5), y)
            side = self.u(-2.0, -0.3) if self.chance(0.5) else self.u(9.3, 11.0)
            y = NET_Y + self.u(1, 8) if team == "A" else NET_Y - self.u(1, 8)
            return (side, y)

        # Saque
        server = rot[serving][0]
        sx, sy = to_team(serving, self.u(1.0, 8.0), 18.0 + self.u(0.4, 2.0))
        pos_of[server] = (sx, sy)
        feet[server] = [(t0, sx, sy, 0.0)]
        jump = self.chance(0.3 + 0.4 * lv)
        t = t0 + self.u(1.6, 3.0)
        p = np.array([sx, sy - (0.3 if serving == "A" else -0.3), 2.9 if jump else 2.2])
        if jump:
            move(server, t, sx, sy, jump=0.4)
        contacts.append(Contact(t, serving, "S", server, tuple(p)))
        team = OTHER[serving]  # equipo que tiene que jugar el balón
        r = self.rng.random()
        ace, serr = 0.06 + 0.04 * lv, 0.16 - 0.08 * lv
        end_kind = None
        if r < serr:
            end_kind = "serve_net" if self.chance(0.4) else "serve_out"
        elif r < serr + ace:
            end_kind = "serve_ace"
        landing = None
        winner = None
        prev_skill = "S"
        touches_side = 0
        rally_len = 0

        def finish_on_floor(p0, team_side_target, inside: bool, T):
            """El balón bota en el campo de ``team_side_target`` (dentro o fuera)."""
            nonlocal landing
            tgt = own_half_point(team_side_target) if inside else out_point(team_side_target)
            p1 = np.array([tgt[0], tgt[1], BALL_R])
            v0, T = self.fly(p0, p1, T, crosses=(p0[1] - NET_Y) * (p1[1] - NET_Y) < 0)
            return p1, v0, T

        def into_net(p0, T=0.5):
            side = 1 if p0[1] > NET_Y else -1
            p1 = np.array([p0[0] + self.u(-1, 1), NET_Y + 0.12 * side, self.u(1.2, 2.3)])
            v0 = self.ballistic(p0, p1, T)
            return p1, v0, T

        # vuelo del saque
        if end_kind == "serve_net":
            p1, v0, T = into_net(p, self.u(0.5, 0.8))
            segs.append((t, p, v0, T))
            drop = np.array([p1[0], p1[1] + (0.3 if serving == "A" else -0.3), BALL_R])
            segs.append((t + T, p1, self.ballistic(p1, drop, 0.45), 0.45))
            landing = (drop[0], drop[1])
            contacts[-1].grade = "="
            winner = team
            t_land = t + T + 0.45
        elif end_kind == "serve_out":
            p1, v0, T = finish_on_floor(p, team, False, self.u(1.1, 1.6))
            segs.append((t, p, v0, T))
            landing = (p1[0], p1[1])
            contacts[-1].grade = "="
            winner = team
            t_land = t + T
        elif end_kind == "serve_ace":
            p1, v0, T = finish_on_floor(p, team, True, self.u(1.0, 1.5))
            segs.append((t, p, v0, T))
            landing = (p1[0], p1[1])
            contacts[-1].grade = "#"
            winner = serving
            t_land = t + T
        else:
            # el balón llega a un receptor
            tx, ty = own_half_point(team, 3.0, 8.0, 1.0, 8.0)
            rec = nearest(team, tx, ty, exclude=(setter_of(team),) if self.chance(0.8) else ())
            p1 = np.array([tx, ty, self.u(0.6, 1.0)])
            v0, T = self.fly(p, p1, self.u(1.1, 1.5), crosses=True)
            segs.append((t, p, v0, T))
            t += T
            p = p1
            pos_of[rec] = (tx, ty)
            move(rec, t, tx, ty)
            contacts.append(Contact(t, team, "R", rec, tuple(p)))
            prev_skill = "R"
            touches_side = 1
            last_player = rec

            # bucle de posesiones
            while winner is None:
                rally_len += 1
                if rally_len > 40:
                    break
                # p, t: último contacto de ``team`` con ``touches_side`` toques
                first = contacts[-1]
                if first.skill in ("R", "D", "F"):
                    qual = self.rng.random()
                    err = (0.10 if first.skill == "R" else 0.28 if first.skill == "D" else 0.04) * (1.4 - 0.8 * lv)
                    if qual < err:
                        # el primer toque se va: bote fuera o en el suelo
                        first.grade = "="
                        if self.chance(0.6):
                            p1, v0, T = finish_on_floor(p, team, False, self.u(0.8, 1.4))
                        else:
                            fl = own_half_point(team, 0.5, 8.0)
                            p1 = np.array([fl[0], fl[1], BALL_R])
                            v0, T = self.fly(p, p1, self.u(0.6, 1.0), crosses=False)
                        segs.append((t, p, v0, T))
                        landing = (p1[0], p1[1])
                        winner = OTHER[team]
                        t_land = t + T
                        # el que atacó o sacó antes hace punto
                        prev = contacts[-2] if len(contacts) > 1 else None
                        if prev and prev.team != team and prev.skill in ("S", "A"):
                            prev.grade = "#"
                        break
                    if first.skill != "F" and qual < err + 0.06 * (1.3 - lv):
                        # pasa directo al otro campo: balón fácil para el rival
                        other = OTHER[team]
                        tx, ty = own_half_point(other, 2.0, 7.0)
                        catcher = nearest(other, tx, ty, exclude=(setter_of(other),))
                        p1 = np.array([tx, ty, self.u(0.8, 1.2)])
                        v0, T = self.fly(p, p1, self.u(1.3, 1.8), crosses=True)
                        segs.append((t, p, v0, T))
                        t += T
                        p = p1
                        pos_of[catcher] = (tx, ty)
                        move(catcher, t, tx, ty)
                        team = other
                        contacts.append(Contact(t, team, "F", catcher, tuple(p)))
                        continue
                    # colocación
                    setter = setter_of(team)
                    if setter == first.player:
                        setter = nearest(team, *to_team(team, 6.0, 10.2), exclude=(first.player,))
                    sx, sy = to_team(team, self.u(5.0, 6.8), 9.9 + self.u(0.0, 0.8))
                    p1 = np.array([sx, sy, self.u(2.2, 2.6)])
                    v0, T = self.fly(p, p1, self.u(1.0, 1.5), crosses=False)
                    segs.append((t, p, v0, T))
                    t += T
                    p = p1
                    pos_of[setter] = (sx, sy)
                    move(setter, t, sx, sy)
                    if self.chance(0.04 + 0.03 * lv) and setter in front_row(team).values():
                        # segunda del colocador: ataque directo
                        contacts.append(Contact(t, team, "A", setter, tuple(p)))
                        hitter = setter
                    else:
                        contacts.append(Contact(t, team, "E", setter, tuple(p)))
                        fr = front_row(team)
                        zone = int(self.rng.choice([4, 4, 3, 2])) if self.chance(0.88) else 0
                        # tras el cambio cada uno ataca desde su puesto: receptor por 4,
                        # central por 3 y opuesto por 2 (no desde su posición de rotación)
                        want = {4: "Receptor", 3: "Central", 2: "Opuesto"}.get(zone)
                        by_role = [pid for pid in fr.values() if pid != setter and want and ROLES[pid % 100].startswith(want)]
                        if zone and (by_role or fr[zone] != setter):
                            hitter = by_role[0] if by_role else fr[zone]
                            hx = FRONT_X[zone] + self.u(-0.5, 0.5)
                            hy = 10.3 + self.u(0.0, 0.8)
                        else:
                            back = [pid for pid in back_row(team).values() if pid != setter]
                            opp = [pid for pid in back if ROLES[pid % 100].startswith("Opuesto")]
                            hitter = opp[0] if opp else next((pid for pid in back if ROLES[pid % 100].startswith("Receptor")), back[0])
                            hx = (7.0 if opp else 4.5) + self.u(-1.0, 1.0)
                            hy = 12.3 + self.u(0, 0.8)  # ataque desde zaguera (1 el opuesto, 6 el receptor)
                        hx, hy = to_team(team, hx, hy)
                        p1 = np.array([hx, hy, self.u(2.8, 3.2)])
                        v0, T = self.fly(p, p1, self.u(0.9, 1.4), crosses=False)
                        segs.append((t, p, v0, T))
                        t += T
                        p = p1
                        pos_of[hitter] = (hx, hy)
                        move(hitter, t, hx, hy, jump=0.6)
                        contacts.append(Contact(t, team, "A", hitter, tuple(p)))
                    attack = contacts[-1]
                    # resultado del ataque
                    other = OTHER[team]
                    r = self.rng.random()
                    kill, aerr, stuff, soft = 0.30 + 0.12 * lv, 0.15 - 0.05 * lv, 0.06, 0.07
                    if r < aerr:
                        attack.grade = "="
                        winner = other
                        if self.chance(0.3):
                            p1, v0, T = into_net(p, self.u(0.15, 0.3))
                            segs.append((t, p, v0, T))
                            drop = np.array([p1[0], p1[1] + (0.3 if team == "A" else -0.3), BALL_R])
                            segs.append((t + T, p1, self.ballistic(p1, drop, 0.4), 0.4))
                            landing = (drop[0], drop[1])
                            t_land = t + T + 0.4
                        else:
                            p1, v0, T = finish_on_floor(p, other, False, self.u(0.45, 0.8))
                            segs.append((t, p, v0, T))
                            landing = (p1[0], p1[1])
                            t_land = t + T
                        break
                    if r < aerr + stuff + soft:
                        # bloqueo
                        blockers = front_row(other)
                        bx = 9 - p[0] if False else p[0]
                        blocker = min(blockers.values(), key=lambda pid: abs(pos_of[pid][0] - bx))
                        by = NET_Y + (-0.35 if team == "A" else 0.35)
                        pb = np.array([bx + self.u(-0.3, 0.3), NET_Y + (0.1 if team == "A" else -0.1), self.u(2.6, 2.9)])
                        v0, T = self.ballistic(p, pb, 0.18), 0.18
                        segs.append((t, p, v0, T))
                        t += T
                        p = pb
                        pos_of[blocker] = (bx, by)
                        move(blocker, t, bx, by, jump=0.5)
                        contacts.append(Contact(t, other, "B", blocker, tuple(p)))
                        if r < aerr + stuff:
                            contacts[-1].grade = "#"
                            attack.grade = "/"
                            fl = own_half_point(team, 0.5, 4.0)
                            p1 = np.array([fl[0], fl[1], BALL_R])
                            v0, T = self.ballistic(p, p1, 0.45), 0.45
                            segs.append((t, p, v0, T))
                            landing = (p1[0], p1[1])
                            winner = other
                            t_land = t + T
                            break
                        # bloqueo que toca y el balón sigue en el campo del que bloquea
                        team = other
                        tx, ty = own_half_point(team, 3.0, 7.5)
                        dig = nearest(team, tx, ty, exclude=(blocker,))
                        p1 = np.array([tx, ty, self.u(0.4, 0.9)])
                        v0, T = self.ballistic(p, p1, self.u(0.5, 0.8)), None
                        T = float(np.linalg.norm(p1[:2] - p[:2]) / 8 + 0.3)
                        v0 = self.ballistic(p, p1, T)
                        segs.append((t, p, v0, T))
                        t += T
                        p = p1
                        pos_of[dig] = (tx, ty)
                        move(dig, t, tx, ty)
                        contacts.append(Contact(t, team, "D", dig, tuple(p)))
                        continue
                    if r < aerr + stuff + soft + kill:
                        attack.grade = "#"
                        p1, v0, T = finish_on_floor(p, other, True, self.u(0.45, 0.75))
                        segs.append((t, p, v0, T))
                        landing = (p1[0], p1[1])
                        winner = team
                        t_land = t + T
                        break
                    # defensa del rival
                    team = other
                    tx, ty = own_half_point(team, 3.0, 8.0)
                    dig = nearest(team, tx, ty, exclude=tuple(front_row(team).values()) if self.chance(0.7) else ())
                    p1 = np.array([tx, ty, self.u(0.3, 0.9)])
                    v0, T = self.fly(p, p1, self.u(0.45, 0.8), crosses=True)
                    segs.append((t, p, v0, T))
                    t += T
                    p = p1
                    pos_of[dig] = (tx, ty)
                    move(dig, t, tx, ty)
                    contacts.append(Contact(t, team, "D", dig, tuple(p)))
                    continue
                break  # no debería llegar aquí

        if winner is None:  # rally cortado por longitud: el que tiene el balón lo pierde
            winner = OTHER[contacts[-1].team]
            t_land = contacts[-1].t + 1.0
            landing = None

        # muestreo del balón a 60 Hz, con botes al final
        ball: list[tuple[float, float, float, float]] = []
        for (ts, p0, v0, T) in segs:
            for s in np.arange(0, T, 1 / 60):
                q = p0 + v0 * s + 0.5 * np.array([0, 0, -G]) * s * s
                ball.append((ts + s, float(q[0]), float(q[1]), float(max(q[2], BALL_R))))
        # botes
        if ball:
            ts, p0, v0, T = segs[-1]
            vend = v0 + np.array([0, 0, -G]) * T
            q = np.array(ball[-1][1:])
            v = np.array([vend[0] * 0.55, vend[1] * 0.55, -vend[2] * 0.5])
            tb = ts + T
            for _ in range(2):
                Tb = max(2 * v[2] / G, 0.05)
                for s in np.arange(0, Tb, 1 / 60):
                    qq = q + v * s + 0.5 * np.array([0, 0, -G]) * s * s
                    ball.append((tb + s, float(qq[0]), float(qq[1]), float(max(qq[2], BALL_R))))
                q = q + v * Tb + 0.5 * np.array([0, 0, -G]) * Tb * Tb
                q[2] = BALL_R
                tb += Tb
                v = np.array([v[0] * 0.6, v[1] * 0.6, v[2] * 0.45])
        end = t_land + self.u(1.2, 2.2)
        for pid in feet:
            feet[pid].sort(key=lambda k: k[0])
        lu = None if landing is None else (landing[0] / 9.0, landing[1] / 18.0)
        return Rally(t0, end, set_no, serving, contacts, winner, lu, ball, feet, list(rot["A"]), list(rot["B"]))

    # -- un partido ----------------------------------------------------------
    def play_match(self, camera: Camera, sets: int = 3, set_points: int = 25) -> Match:
        lineup_a = [1, 2, 3, 4, 5, 6]
        perm = list(self.rng.permutation(6))
        lineup_a = [lineup_a[i] for i in perm]
        lineup_b = [101, 102, 103, 104, 105, 106]
        t = 5.0
        rallies: list[Rally] = []
        lineups: dict[int, dict[str, Any]] = {}
        scores = {}
        for s in range(1, sets + 1):
            rot = {"A": list(lineup_a), "B": list(lineup_b)}
            serving = "A" if s % 2 == 1 else "B"
            lineups[s] = {"positions": list(lineup_a), "serving_first": serving}
            pts = {"A": 0, "B": 0}
            while max(pts.values()) < set_points or abs(pts["A"] - pts["B"]) < 2:
                r = self.play_rally(t, serving, rot, s)
                rallies.append(r)
                pts[r.winner] += 1
                if r.winner != serving:
                    w = r.winner
                    rot[w] = rot[w][1:] + rot[w][:1]
                    serving = w
                t = r.end + self.u(8.0, 20.0)
                if max(pts.values()) > 60:
                    break
            scores[s] = (pts["A"], pts["B"])
            t += 180.0
        players = [{"id": pid, "number": pid, "position": ROLES[pid]} for pid in range(1, 7)]
        return Match(rallies, lineups, players, camera, scores)


# ---------------------------------------------------------------------------
# Detecciones simuladas


@dataclass
class DetectorModel:
    """Cómo de bien ve el detector. Los valores por defecto imitan al detector de voleibol."""

    fps: float = 30.0
    ball_recall: float = 0.82
    ball_jitter: float = 0.0015
    ball_fp: float = 0.04  # falsos balones por fotograma
    static_fp: float = 0.08  # un objeto fijo que parece un balón (p. ej. un balón parado fuera)
    person_recall: float = 0.93
    box_jitter: float = 0.03
    touch: bool = True  # el detector da probabilidad de toque por jugador
    touch_recall: float = 0.85
    touch_fp_per_s: float = 0.15
    # errores vistos en vídeo real con el detector de voleibol:
    touch_double: float = 0.15  # un segundo pico en el mismo jugador 0,3-0,6 s antes o después
    touch_neighbor: float = 0.10  # el toque se marca en el jugador de al lado
    extra_people: int = 3  # árbitro, banquillo…


DETECTORS = {
    "voleibol": DetectorModel(),
    "yolo": DetectorModel(fps=12.0, ball_recall=0.5, ball_jitter=0.002, ball_fp=0.3, static_fp=0.2,
                          person_recall=0.9, touch=False),
    "movimiento": DetectorModel(fps=12.0, ball_recall=0.45, ball_jitter=0.003, ball_fp=0.8, static_fp=0.0,
                                person_recall=0.0, touch=False, extra_people=0),
}


def _interp_feet(keys, t):
    if t <= keys[0][0]:
        return keys[0][1:]
    for a, b in zip(keys, keys[1:]):
        if a[0] <= t <= b[0]:
            f = (t - a[0]) / max(b[0] - a[0], 1e-6)
            return tuple(a[i] + (b[i] - a[i]) * f for i in (1, 2, 3))
    return keys[-1][1:]


def _ball_at(ball, t):
    if not ball or t < ball[0][0] or t > ball[-1][0] + 0.02:
        return None
    i = min(range(len(ball)), key=lambda k: abs(ball[k][0] - t)) if len(ball) < 64 else None
    if i is None:
        ts = np.array([b[0] for b in ball])
        i = int(np.argmin(np.abs(ts - t)))
    return ball[i][1:]


def person_box(cam: Camera, x, y, zf, height=1.85) -> Detection | None:
    f = cam.project(x, y, zf)
    h = cam.project(x, y, zf + height)
    if f is None or h is None:
        return None
    bh = abs(f[1] - h[1])
    bw = bh * 0.38 / cam.aspect * 1.0
    return Detection(x=(f[0] + h[0]) / 2, y=(f[1] + h[1]) / 2, w=bw, h=bh, conf=0.9)


def detections(rally: Rally, cam: Camera, det: DetectorModel, rng: np.random.Generator,
               start: float | None = None, end: float | None = None) -> list[FrameDetections]:
    start = rally.start if start is None else start
    end = rally.end if end is None else end
    ts_ball = np.array([b[0] for b in rally.ball]) if rally.ball else np.array([])
    static = (float(rng.uniform(0.1, 0.9)), float(rng.uniform(0.55, 0.9)))
    extras = [(-1.2, 9.0), (-2.0, 13.0), (10.5, 4.0), (-2.5, 15.0)][: det.extra_people]
    # toques: qué fotogramas tienen pico de toque para cada contacto
    touch_hits = {i: rng.random() < det.touch_recall for i in range(len(rally.contacts))}
    spurious = []
    toucher = {i: c.player for i, c in enumerate(rally.contacts)}
    if det.touch:
        n = rng.poisson(det.touch_fp_per_s * (end - start))
        for _ in range(n):
            spurious.append((float(rng.uniform(start, end)), int(rng.choice(rally.rotation_a + rally.rotation_b))))
        everyone = rally.rotation_a + rally.rotation_b
        for i, c in enumerate(rally.contacts):
            if rng.random() < det.touch_double:
                spurious.append((c.t + float(rng.choice([-1, 1]) * rng.uniform(0.3, 0.6)), c.player))
            if rng.random() < det.touch_neighbor:
                # el jugador más cercano al que toca (en el campo)
                x0, y0, _ = _interp_feet(rally.feet[c.player], c.t)
                others = [p for p in everyone if p != c.player]
                near = min(others, key=lambda p: math.hypot(*(np.subtract(_interp_feet(rally.feet[p], c.t)[:2], (x0, y0)))))
                toucher[i] = near
    out = []
    for fi, t in enumerate(np.arange(start, end, 1 / det.fps)):
        t = float(t)
        clip = fi // 9  # como el detector real: el número de seguimiento solo dura un clip de 9 fotogramas
        fd = FrameDetections(t=round(t, 4))
        # personas
        boxes = {}
        for pid, keys in rally.feet.items():
            x, y, z = _interp_feet(keys, t)
            b = person_box(cam, x, y, z)
            if b is None:
                continue
            boxes[pid] = b
            if rng.random() > det.person_recall:
                continue
            j = det.box_jitter * b.h
            d = Detection(b.x + rng.normal(0, j * 0.3), b.y + rng.normal(0, j), b.w * (1 + rng.normal(0, 0.05)),
                          b.h * (1 + rng.normal(0, det.box_jitter)), float(rng.uniform(0.5, 0.95)),
                          track=(pid + 1000 * clip) if det.touch else None)
            if det.touch:
                tp = float(rng.uniform(0, 0.08))
                for i, c in enumerate(rally.contacts):
                    if toucher[i] == pid and abs(c.t - t) <= 2.5 / 30:
                        tp = float(rng.uniform(0.75, 1.0)) if touch_hits[i] else float(rng.uniform(0.1, 0.45))
                for ts, sp in spurious:
                    if sp == pid and abs(ts - t) <= 2 / 30:
                        tp = max(tp, float(rng.uniform(0.5, 0.9)))
                d.touch = tp
            fd.people.append(d)
        for k, (x, y) in enumerate(extras):
            b = person_box(cam, x + 0.2 * math.sin(t + k), y, 0.0)
            if b is not None and rng.random() < det.person_recall:
                b.track = (900 + k + 1000 * clip) if det.touch else None
                fd.people.append(b)
        # balón
        cands = []
        if len(ts_ball):
            i = int(np.searchsorted(ts_ball, t))
            if 0 <= i < len(ts_ball) and abs(ts_ball[i] - t) < 0.02:
                _, x, y, z = rally.ball[i]
                q = cam.project(x, y, z)
                top = cam.project(x, y, z + 2 * BALL_R)
                if q is not None and top is not None and 0 <= q[0] <= 1 and 0 <= q[1] <= 1:
                    bh = max(abs(q[1] - top[1]), 0.004)
                    occl = any(abs(q[0] - b.x) < b.w / 2 and abs(q[1] - b.y) < b.h / 2 for b in boxes.values())
                    if rng.random() < det.ball_recall * (0.7 if occl else 1.0):
                        cands.append(Detection(q[0] + rng.normal(0, det.ball_jitter), q[1] + rng.normal(0, det.ball_jitter),
                                               bh / cam.aspect, bh * (1 + rng.normal(0, 0.1)), float(rng.uniform(0.4, 0.95))))
        if rng.random() < det.static_fp:
            cands.append(Detection(static[0], static[1], 0.01, 0.018, float(rng.uniform(0.3, 0.6))))
        if rng.random() < det.ball_fp:
            cands.append(Detection(float(rng.uniform(0, 1)), float(rng.uniform(0.05, 0.95)), 0.01, 0.018, float(rng.uniform(0.3, 0.7))))
        if det.touch:  # el detector de voleibol da como mucho un balón por fotograma
            if cands:
                fd.balls.append(max(cands, key=lambda c: c.conf))
        else:
            fd.balls.extend(cands)
        out.append(fd)
    return out
