"""Partido de ejemplo con datos simulados, para ver la app funcionando sin vídeo."""
from __future__ import annotations

import random

from .db import Database, dumps

ROSTER = [
    (1, "Lucía", "Colocadora"),
    (4, "Marta", "Receptora"),
    (7, "Sara", "Central"),
    (9, "Paula", "Opuesta"),
    (11, "Irene", "Receptora"),
    (13, "Nerea", "Central"),
    (5, "Alba", "Líbero"),
    (16, "Carla", "Receptora"),
]


def _pick(rng: random.Random, weights: dict[str, float]) -> str:
    keys = list(weights)
    return rng.choices(keys, weights=[weights[k] for k in keys])[0]


def create_demo(db: Database, seed: int = 10) -> int:
    rng = random.Random(seed)
    team_id = db.insert("teams", {"name": "Club Ejemplo (demo)", "color": "#257de0"})
    ids = {}
    for number, name, pos in ROSTER:
        ids[number] = db.insert("players", {"team_id": team_id, "number": number, "name": name, "position": pos})
    match_id = db.insert(
        "matches",
        {
            "team_id": team_id,
            "opponent": "CV Rival (demo)",
            "title": "Partido de ejemplo · datos simulados",
            "notes": "Datos generados al azar para enseñar cómo funciona la app.",
        },
    )
    lineup = [ids[1], ids[4], ids[7], ids[9], ids[11], ids[13]]
    attackers = [ids[4], ids[7], ids[9], ids[11], ids[13], ids[16]]
    receivers = [ids[4], ids[11], ids[5], ids[16]]
    t = 5.0
    events = []
    won = {"A": 0, "B": 0}
    for set_no in range(1, 6):
        if max(won.values()) == 3:
            break
        target = 15 if set_no == 5 else 25
        db.run(
            "INSERT INTO lineups (match_id, set_number, positions, serving_first) VALUES (?, ?, ?, ?)",
            (match_id, set_no, dumps(lineup), "A" if set_no % 2 else "B"),
        )
        a = b = 0
        serving = "A" if set_no % 2 else "B"
        rot = 0
        while not (max(a, b) >= target and abs(a - b) >= 2):
            evs, winner = _rally(rng, serving, lineup[rot], receivers, attackers, ids[1])
            for e in evs:
                t += rng.uniform(0.8, 1.6)
                events.append({"match_id": match_id, "set_number": set_no, "t": round(t, 2), **e})
            t += rng.uniform(12, 25)
            if winner == "A":
                a += 1
                if serving == "B":
                    rot = (rot + 1) % 6
            else:
                b += 1
            serving = winner
        won["A" if a > b else "B"] += 1
        t += 120
    with db.tx() as c:
        for e in events:
            cols = ", ".join(e)
            c.execute(f"INSERT INTO events ({cols}) VALUES ({', '.join('?' * len(e))})", tuple(e.values()))
    return match_id


def _xy(rng: random.Random, team_side: str) -> tuple[float, float]:
    x = rng.uniform(0.05, 0.95)
    y = rng.uniform(0.55, 0.97) if team_side == "A" else rng.uniform(0.03, 0.45)
    return round(x, 3), round(y, 3)


def _rally(rng, serving, server, receivers, attackers, setter):
    evs = []

    def ev(team, skill, grade, player=None, dest_side=None):
        e = {"team": team, "skill": skill, "grade": grade, "player_id": player if team == "A" else None,
             "source": "manual", "status": "confirmed"}
        if dest_side:
            e["x1"], e["y1"] = _xy(rng, dest_side)
        evs.append(e)

    rec_team = "B" if serving == "A" else "A"
    g = _pick(rng, {"#": 0.07, "+": 0.15, "!": 0.45, "-": 0.2, "=": 0.13})
    ev(serving, "S", g, server if serving == "A" else None, dest_side=rec_team)
    if g == "#":
        return evs, serving
    if g == "=":
        return evs, rec_team
    attacking = rec_team
    first = True
    for _ in range(6):
        if first:
            rg = _pick(rng, {"#": 0.25, "+": 0.3, "!": 0.2, "-": 0.15, "/": 0.05, "=": 0.05})
            ev(attacking, "R", rg, rng.choice(receivers) if attacking == "A" else None)
            if rg == "=":
                evs[0]["grade"] = "#"  # ace del saque y error en recepción
                return evs, serving
            first = False
        else:
            dg = _pick(rng, {"+": 0.3, "!": 0.3, "-": 0.25, "=": 0.15})
            ev(attacking, "D", dg, rng.choice(attackers + receivers) if attacking == "A" else None)
            if dg == "=":
                return evs, "B" if attacking == "A" else "A"
        ev(attacking, "E", _pick(rng, {"#": 0.4, "+": 0.4, "!": 0.15, "=": 0.05}), setter if attacking == "A" else None)
        if evs[-1]["grade"] == "=":
            return evs, "B" if attacking == "A" else "A"
        defending = "B" if attacking == "A" else "A"
        ag = _pick(rng, {"#": 0.4, "+": 0.15, "!": 0.2, "-": 0.05, "/": 0.08, "=": 0.12})
        ev(attacking, "A", ag, rng.choice(attackers) if attacking == "A" else None, dest_side=defending)
        if ag == "#":
            return evs, attacking
        if ag == "=":
            return evs, defending
        if ag == "/":
            ev(defending, "B", "#", rng.choice(attackers) if defending == "A" else None)
            return evs, defending
        attacking = defending
    return evs, rng.choice(["A", "B"])
