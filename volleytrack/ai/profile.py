"""Lo que la IA aprende de los partidos ya revisados por el entrenador.

Cada equipo juega a su manera: quién recibe en cada rotación (el líbero, los
receptores…), quién ataca, y cada entrenador valora a su manera. Con las acciones
**confirmadas** de los partidos del propio equipo se cuenta:

* ``player``: para cada fundamento y posición del colocador (la rotación), en qué
  puesto (1-6) estaba quien tocó, o ``L`` si fue el líbero.
* ``grade``: para cada fundamento y situación (si fue el último toque, si ganamos
  el punto y cuál fue nuestro siguiente toque), qué valoración se le dio.

No guarda nombres ni dorsales: solo puestos y fundamentos, así sirve aunque cambie
la alineación. Sin partidos revisados el perfil está vacío y la IA usa sus reglas.
"""
from __future__ import annotations

import json
from collections import Counter, defaultdict
from typing import Any, Iterable, Sequence

SETTER_WORDS = ("coloc",)
LIBERO_WORDS = ("líbero", "libero")


def is_setter(p: dict | None) -> bool:
    return bool(p) and any(w in (p.get("position") or "").lower() for w in SETTER_WORDS)


def is_libero(p: dict | None) -> bool:
    return bool(p) and any(w in (p.get("position") or "").lower() for w in LIBERO_WORDS)


def grade_context(acts: Sequence[dict], k: int, won: bool | None, team: str = "A") -> str:
    """Situación de la acción ``k`` para elegir su valoración: fundamento, si es nuestro
    último toque del rally, si ganamos el punto y cuál es nuestro siguiente toque."""
    later = [x for x in acts[k + 1:] if x["team"] == team]
    nxt = later[0]["skill"] if later else "-"
    return f"{acts[k]['skill']}|{int(not later)}|{'?' if won is None else int(won)}|{nxt}"


def setter_slot(on_court: Sequence[Any], players: dict[Any, dict]) -> int:
    for k, pid in enumerate(on_court, 1):
        if is_setter(players.get(pid)):
            return k
    return 0


class Profile:
    def __init__(self, data: dict | None = None):
        data = data or {}
        self.player: dict[str, Counter] = {k: Counter(v) for k, v in data.get("player", {}).items()}
        self.grade: dict[str, Counter] = {k: Counter(v) for k, v in data.get("grade", {}).items()}

    def to_json(self) -> str:
        return json.dumps({"player": self.player, "grade": self.grade})

    def __bool__(self) -> bool:
        return bool(self.player or self.grade)

    def add_rally(self, acts: Sequence[dict], won: bool | None, on_court: Sequence[Any], players: dict[Any, dict]) -> None:
        """``acts``: acciones del rally en orden (las nuestras con ``player_id``)."""
        ss = setter_slot(on_court, players)
        for k, a in enumerate(acts):
            if a["team"] != "A":
                continue
            if a.get("grade"):
                self.grade.setdefault(grade_context(acts, k, won), Counter())[a["grade"]] += 1
            pid = a.get("player_id")
            if pid is None or a["skill"] == "S":
                continue
            slot = on_court.index(pid) + 1 if pid in on_court else ("L" if is_libero(players.get(pid)) else None)
            if slot is not None:
                self.player.setdefault(f"{a['skill']}|{ss}", Counter())[str(slot)] += 1

    def slot_probs(self, skill: str, ss: int, min_count: int = 8) -> dict[str, float] | None:
        c = self.player.get(f"{skill}|{ss}")
        if not c or sum(c.values()) < min_count:
            # misma acción en cualquier rotación: menos preciso, pero algo dice
            c = Counter()
            for k, v in self.player.items():
                if k.split("|")[0] == skill:
                    c.update(v)
            if sum(c.values()) < min_count * 3:
                return None
        n = sum(c.values())
        keys = [str(i) for i in range(1, 7)] + ["L"]
        return {s: (c.get(s, 0) + 0.5) / (n + 3.5) for s in keys}

    def best_grade(self, ctx: str, min_count: int = 5) -> str | None:
        c = self.grade.get(ctx)
        if not c or sum(c.values()) < min_count:
            return None
        return c.most_common(1)[0][0]


def rally_rotations(rallies: Iterable[tuple[int, list[dict], str | None]], lineups: dict[int, dict]) -> list[int]:
    """Índice de rotación (0-5) de cada rally ``(set, acciones, ganador)``, contando los side-outs."""
    rot: dict[int, int] = {}
    serving: dict[int, str | None] = {}
    out = []
    for s, acts, winner in rallies:
        if s not in rot:
            rot[s] = 0
            serving[s] = (lineups.get(s) or {}).get("serving_first")
        srv = acts[0]["team"] if acts and acts[0]["skill"] == "S" else serving[s]
        out.append(rot[s])
        if winner:
            if winner == "A" and srv == "B":
                rot[s] = (rot[s] + 1) % 6
            serving[s] = winner
    return out


def learn(db, team_id: int, exclude_match: int | None = None) -> Profile:
    """Perfil del equipo con sus partidos revisados (acciones confirmadas con jugador)."""
    from ..stats import build_rallies, positions_at, terminal_winner
    from ..db import loads

    prof = Profile()
    players = {p["id"]: p for p in db.all("SELECT * FROM players WHERE team_id = ?", (team_id,))}
    for m in db.all("SELECT id FROM matches WHERE team_id = ?", (team_id,)):
        mid = m["id"]
        if mid == exclude_match:
            continue
        events = db.all("SELECT * FROM events WHERE match_id = ? AND status = 'confirmed' ORDER BY set_number, t", (mid,))
        if not any(e["player_id"] for e in events):
            continue
        lineups = {lu["set_number"]: {**lu, "positions": loads(lu["positions"], [])}
                   for lu in db.all("SELECT * FROM lineups WHERE match_id = ?", (mid,))}
        subs = db.all("SELECT * FROM substitutions WHERE match_id = ?", (mid,))
        rallies = db.all("SELECT * FROM rallies WHERE match_id = ? AND status = 'confirmed'", (mid,))
        built = build_rallies(rallies, events)
        rows = []
        for r in built:
            evs = sorted(r.events, key=lambda e: e["t"])
            win = r.winner or next((terminal_winner(e) for e in evs if terminal_winner(e)), None)
            rows.append((r.set_number, evs, win, r.start_t))
        rots = rally_rotations([(s, e, w) for s, e, w, _ in rows], lineups)
        for (s, evs, win, t0), k in zip(rows, rots):
            lu = lineups.get(s)
            if not lu or len(lu["positions"]) < 6:
                continue
            pos = positions_at(lu["positions"], subs, s, t0)
            on_court = [pos[(k + i) % 6] for i in range(6)]
            prof.add_rally(evs, None if win is None else win == "A", on_court, players)
    return prof
