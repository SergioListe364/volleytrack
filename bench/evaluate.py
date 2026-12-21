"""Mide la IA con partidos simulados (ver ``simulate.py``).

Uso::

    python -m bench.evaluate                 # todas las cámaras y detectores
    python -m bench.evaluate --partidos 4 --camara fondo_baja --detector voleibol

Cada partido se juega a 3 sets; se pasan las detecciones de cada rally por
el mismo código que usa la app (``analyse_rally`` y ``finish_match``) y se
compara con lo que pasó de verdad.
"""
from __future__ import annotations

import argparse
import json
from collections import Counter, defaultdict
from dataclasses import dataclass, field

import numpy as np

from volleytrack.ai.geometry import Court
from volleytrack.ai.match import interpret_match
from volleytrack.ai.rally import prepare

from .simulate import CAMERAS, DETECTORS, Match, Sim, SwitchedCamera, detections

MATCH_TOL = 0.3  # segundos para dar por bueno un toque


@dataclass
class Score:
    gt_touches: int = 0
    pred_touches: int = 0
    matched: int = 0
    skill_ok: int = 0
    team_ok: int = 0
    both_ok: int = 0
    rallies: int = 0
    winner_ok: int = 0
    serve_team_ok: int = 0
    rally_exact: int = 0
    player_total: int = 0
    player_ok: int = 0
    player_given: int = 0
    end_ok: int = 0  # cómo acabó el punto (ace, error de saque, ataque, bloqueo, error)
    confusion: Counter = field(default_factory=Counter)
    ends: Counter = field(default_factory=Counter)
    score_err: list = field(default_factory=list)

    def add(self, o: "Score") -> None:
        for k, v in vars(o).items():
            if isinstance(v, int):
                setattr(self, k, getattr(self, k) + v)
        self.confusion.update(o.confusion)
        self.ends.update(o.ends)
        self.score_err.extend(o.score_err)

    def summary(self) -> dict:
        p = self.matched / max(self.pred_touches, 1)
        r = self.matched / max(self.gt_touches, 1)
        return {
            "toques_precision": round(p, 3),
            "toques_recall": round(r, 3),
            "toques_f1": round(2 * p * r / max(p + r, 1e-9), 3),
            "fundamento": round(self.skill_ok / max(self.matched, 1), 3),
            "equipo": round(self.team_ok / max(self.matched, 1), 3),
            "fundamento_y_equipo": round(self.both_ok / max(self.matched, 1), 3),
            "ganador_del_punto": round(self.winner_ok / max(self.rallies, 1), 3),
            "como_acaba_el_punto": round(self.end_ok / max(self.rallies, 1), 3),
            "quien_saca": round(self.serve_team_ok / max(self.rallies, 1), 3),
            "rally_perfecto": round(self.rally_exact / max(self.rallies, 1), 3),
            "jugador_acertado": round(self.player_ok / max(self.player_total, 1), 3),
            "jugador_propuesto": round(self.player_given / max(self.player_total, 1), 3),
            "error_marcador_por_set": round(float(np.mean(self.score_err)) if self.score_err else 0.0, 2),
        }


def end_kind(acts_or_contacts, winner) -> str:
    """Resumen de cómo acaba un punto, comparable entre la verdad y la IA."""
    if not acts_or_contacts:
        return "?"
    last = acts_or_contacts[-1]
    get = (lambda a, k: a[k]) if isinstance(last, dict) else (lambda a, k: getattr(a, k))
    team, skill, grade = get(last, "team"), get(last, "skill"), get(last, "grade")
    if team != winner and skill in ("R", "D") and len(acts_or_contacts) > 1:
        prev = acts_or_contacts[-2]
        if get(prev, "team") == winner and get(prev, "skill") in ("S", "A"):
            return "ace" if get(prev, "skill") == "S" else "ataque"
    if team == winner:
        return {"S": "ace", "A": "ataque", "B": "bloqueo"}.get(skill, "otro")
    if skill == "A" and grade == "/":
        return "bloqueo"
    return f"error_{skill}"


def match_events(gt, pred):
    """Empareja toques por tiempo (el más cercano primero, uno a uno)."""
    pairs = []
    for i, g in enumerate(gt):
        for j, p in enumerate(pred):
            d = abs(g.t - p["t"])
            if d <= MATCH_TOL:
                pairs.append((d, i, j))
    pairs.sort()
    used_g, used_p, out = set(), set(), []
    for d, i, j in pairs:
        if i in used_g or j in used_p:
            continue
        used_g.add(i)
        used_p.add(j)
        out.append((i, j))
    return out


def run_match(match: Match, detector: str, seed: int = 0, switch: bool = True) -> Score:
    rng = np.random.default_rng(seed + 1000)
    det = DETECTORS[detector]
    court = Court(match.camera.corners())
    prepared = []
    for r in match.rallies:
        start = r.contacts[0].t - float(rng.uniform(1.0, 2.5))
        end = r.end + float(rng.uniform(-0.5, 0.5))
        # los equipos cambian de campo en cada set: en los pares la cámara ve al rival cerca
        cam = SwitchedCamera(match.camera) if switch and r.set_number % 2 == 0 else match.camera
        frames = detections(r, cam, det, rng, start=start, end=end)
        prepared.append((r.set_number, prepare(frames, court), start))
    rally_acts, winners, _ = interpret_match(prepared, court, match.lineups, match.players, [])
    sc = Score()
    pts = defaultdict(lambda: {"A": 0, "B": 0})
    for r, (_, acts), win in zip(match.rallies, rally_acts, winners):
        sc.rallies += 1
        sc.gt_touches += len(r.contacts)
        sc.pred_touches += len(acts)
        pairs = match_events(r.contacts, acts)
        sc.matched += len(pairs)
        exact = len(pairs) == len(r.contacts) == len(acts)
        for i, j in pairs:
            g, p = r.contacts[i], acts[j]
            s_ok, t_ok = g.skill == p["skill"], g.team == p["team"]
            sc.skill_ok += s_ok
            sc.team_ok += t_ok
            sc.both_ok += s_ok and t_ok
            sc.confusion[(g.skill, p["skill"])] += 1
            exact = exact and s_ok and t_ok
            if g.team == "A":
                sc.player_total += 1
                if p.get("player_id"):
                    sc.player_given += 1
                    sc.player_ok += p["player_id"] == g.player
        # toques de A que la IA no vio cuentan como jugador no acertado
        matched_g = {i for i, _ in pairs}
        sc.player_total += sum(1 for i, g in enumerate(r.contacts) if g.team == "A" and i not in matched_g)
        sc.rally_exact += exact
        sc.winner_ok += win == r.winner
        sc.serve_team_ok += bool(acts) and acts[0]["skill"] == "S" and acts[0]["team"] == r.serving
        ek, gk = end_kind(acts, win), end_kind(r.contacts, r.winner)
        sc.end_ok += ek == gk
        sc.ends[(gk, ek)] += 1
        if win:
            pts[r.set_number][win] += 1
    for s, (a, b) in match.scores.items():
        sc.score_err.append(abs(pts[s]["A"] - a) + abs(pts[s]["B"] - b))
    return sc


def evaluate(cameras, detectors, matches: int = 2, level: float = 0.5, seed: int = 0, verbose=False, switch=True) -> dict:
    results = {}
    for cam_name in cameras:
        for det_name in detectors:
            total = Score()
            for m in range(matches):
                sim = Sim(seed=seed + m, level=level)
                match = sim.play_match(CAMERAS[cam_name])
                total.add(run_match(match, det_name, seed=seed + m, switch=switch))
            results[(cam_name, det_name)] = total
            if verbose:
                print(cam_name, det_name, json.dumps(total.summary(), ensure_ascii=False))
    return results


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--partidos", type=int, default=2)
    ap.add_argument("--camara", action="append")
    ap.add_argument("--detector", action="append")
    ap.add_argument("--nivel", type=float, default=0.5)
    ap.add_argument("--semilla", type=int, default=0)
    ap.add_argument("--confusion", action="store_true")
    ap.add_argument("--sin-cambio-de-campo", action="store_true", help="los equipos no cambian de campo entre sets (como antes)")
    a = ap.parse_args(argv)
    res = evaluate(a.camara or list(CAMERAS), a.detector or list(DETECTORS), a.partidos, a.nivel, a.semilla, verbose=True, switch=not a.sin_cambio_de_campo)
    if a.confusion:
        for key, sc in res.items():
            print(key)
            for (g, p), n in sorted(sc.confusion.items(), key=lambda kv: -kv[1]):
                if g != p:
                    print(f"   verdad {g} → IA {p}: {n}")
            print("  final del punto (verdad → IA):")
            for (g, p), n in sorted(sc.ends.items(), key=lambda kv: -kv[1]):
                print(f"   {'✓' if g == p else '✗'} {g} → {p}: {n}")


if __name__ == "__main__":
    main()
