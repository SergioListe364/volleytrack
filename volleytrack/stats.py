"""Cálculo de estadísticas de voleibol.

Las acciones siguen la notación de DataVolley, el estándar profesional:

Fundamentos (``skill``)
    S saque · R recepción · E colocación · A ataque · B bloqueo · D defensa · F balón fácil

Valoración (``grade``)
    ``#`` perfecto/punto · ``+`` positivo · ``!`` regular · ``-`` negativo ·
    ``/`` pobre (en ataque: bloqueado) · ``=`` error

Equipos: ``A`` es siempre nuestro equipo y ``B`` el rival.

Coordenadas del campo: normalizadas a ``[0, 1]``. ``x`` recorre el ancho
(9 m) e ``y`` el largo (18 m). La red está en ``y = 0.5``; el campo del
rival (B) es ``y < 0.5`` y el nuestro (A) ``y > 0.5``.
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from typing import Any, Iterable

SKILLS: dict[str, str] = {
    "S": "Saque",
    "R": "Recepción",
    "E": "Colocación",
    "A": "Ataque",
    "B": "Bloqueo",
    "D": "Defensa",
    "F": "Balón fácil",
}

GRADES: dict[str, str] = {
    "#": "Perfecto / punto",
    "+": "Positivo",
    "!": "Regular",
    "-": "Negativo",
    "/": "Pobre / bloqueado",
    "=": "Error",
}

# Escala 0-3 habitual para la recepción.
RECEPTION_VALUE = {"#": 3.0, "+": 2.0, "!": 2.0, "-": 1.0, "/": 0.5, "=": 0.0}

OTHER = {"A": "B", "B": "A"}

# Puntos necesarios para ganar cada set.
SET_TARGET = {1: 25, 2: 25, 3: 25, 4: 25, 5: 15}


def other(team: str) -> str:
    return OTHER.get(team, "B")


def terminal_winner(ev: dict[str, Any]) -> str | None:
    """Devuelve el equipo que gana el rally si esta acción lo termina."""
    skill, grade, team = ev["skill"], ev["grade"], ev["team"]
    if grade == "#" and skill in ("S", "A", "B"):
        return team
    if grade == "=":
        return other(team)
    if grade == "/" and skill == "A":  # ataque bloqueado
        return other(team)
    return None


def point_kind(ev: dict[str, Any] | None, winner: str | None) -> str:
    """Clasifica cómo se ganó un punto, desde el punto de vista del ganador."""
    if ev is None or winner is None:
        return "otro"
    if ev["team"] == winner:
        return {"S": "ace", "A": "ataque", "B": "bloqueo"}.get(ev["skill"], "otro")
    if ev["skill"] == "A" and ev["grade"] == "/":
        return "bloqueo"
    return "error_rival"


def reception_zone(x: float | None, y: float | None, team: str) -> int | None:
    """Zona DataVolley (1-9) de un punto del campo, vista desde ``team``.

    Zonas en cada campo, mirando hacia la red::

        4 3 2   <- junto a la red
        7 8 9
        5 6 1   <- fondo
    """
    if x is None or y is None:
        return None
    if team == "A":  # nuestro campo: y en (0.5, 1], la red arriba
        depth = (y - 0.5) / 0.5
        lateral = x  # izquierda -> derecha mirando a la red
    else:  # campo rival, visto desde su lado (girado 180º)
        depth = (0.5 - y) / 0.5
        lateral = 1 - x
    depth = min(max(depth, 0.0), 0.9999)
    lateral = min(max(lateral, 0.0), 0.9999)
    row = int(depth * 3)  # 0 red, 1 medio, 2 fondo
    col = int(lateral * 3)  # 0 izquierda, 1 centro, 2 derecha
    grid = [[4, 3, 2], [7, 8, 9], [5, 6, 1]]
    return grid[row][col]


@dataclass
class Rally:
    set_number: int
    start_t: float
    end_t: float
    events: list[dict[str, Any]] = field(default_factory=list)
    id: int | None = None
    serving_team: str | None = None
    winner: str | None = None
    source: str = "manual"


def _sorted(events: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    return sorted(events, key=lambda e: (e.get("set_number", 1), e["t"], e.get("id") or 0))


def build_rallies(
    rallies: list[dict[str, Any]], events: list[dict[str, Any]], *, include_suggested: bool = False
) -> list[Rally]:
    """Agrupa las acciones en rallies.

    Si hay rallies confirmados (marcados a mano o por la IA y revisados), las
    acciones se asignan por tiempo. Las acciones que quedan fuera de cualquier
    rally forman rallies implícitos: cada saque abre uno nuevo. Así el
    etiquetado manual funciona sin tener que marcar rallies.
    """
    explicit = [
        Rally(
            set_number=r["set_number"],
            start_t=r["start_t"],
            end_t=r["end_t"],
            id=r.get("id"),
            serving_team=r.get("serving_team"),
            winner=r.get("winner"),
            source=r.get("source", "manual"),
        )
        for r in sorted(rallies, key=lambda r: (r["set_number"], r["start_t"]))
        if r.get("status", "confirmed") == "confirmed" or include_suggested
    ]
    leftovers: list[dict[str, Any]] = []
    tol = 1.0
    for ev in _sorted(events):
        target = None
        for r in explicit:
            if r.set_number == ev.get("set_number", 1) and r.start_t - tol <= ev["t"] <= r.end_t + tol:
                target = r
                break
        if target:
            target.events.append(ev)
        else:
            leftovers.append(ev)

    implicit: list[Rally] = []
    current: Rally | None = None
    for ev in leftovers:
        set_no = ev.get("set_number", 1)
        new_rally = (
            current is None
            or current.set_number != set_no
            or ev["skill"] == "S"
            # sin saque marcado: tras una acción que acaba el punto, lo que
            # venga más de 3 s después ya es otro rally (un bloqueo justo
            # después de un ataque bloqueado sigue en el mismo).
            or (any(terminal_winner(e) for e in current.events) and ev["t"] - current.end_t > 3.0)
        )
        if new_rally:
            current = Rally(set_number=set_no, start_t=ev["t"], end_t=ev["t"])
            implicit.append(current)
        current.events.append(ev)
        current.end_t = ev["t"]

    out = explicit + implicit
    out.sort(key=lambda r: (r.set_number, r.start_t))
    return out


def positions_at(positions: list[Any], subs: list[dict[str, Any]] | None, set_number: int, t: float) -> list[Any]:
    """Alineación (P1..P6 en la rotación inicial) con los cambios hechos hasta ``t`` en ese set.

    Quien entra ocupa el hueco de quien sale, así que las rotaciones siguen valiendo.
    """
    out = list(positions)
    for sb in sorted(subs or [], key=lambda x: x["t"]):
        if sb["set_number"] != set_number or sb["t"] > t:
            continue
        out = [sb["player_in"] if pid == sb["player_out"] else pid for pid in out]
    return out


def _lineup_for(lineups: dict[int, dict[str, Any]], set_number: int) -> dict[str, Any] | None:
    return lineups.get(set_number)


def analyse(
    *,
    events: list[dict[str, Any]],
    rallies: list[dict[str, Any]] | None = None,
    players: list[dict[str, Any]] | None = None,
    lineups: list[dict[str, Any]] | None = None,
    include_suggested: bool = False,
    substitutions: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Calcula todas las estadísticas de un partido.

    Por defecto solo cuentan acciones y rallies confirmados. Con
    ``include_suggested`` también cuentan las sugerencias de la IA sin revisar,
    para tener las estadísticas del partido sin etiquetar nada a mano.
    """
    players = players or []
    confirmed = [
        e for e in events
        if e.get("status", "confirmed") == "confirmed" or (include_suggested and e.get("status") == "suggested")
    ]
    lineup_map: dict[int, dict[str, Any]] = {}
    for lu in lineups or []:
        positions = lu["positions"]
        if isinstance(positions, str):
            import json

            positions = json.loads(positions)
        lineup_map[lu["set_number"]] = {**lu, "positions": positions}

    built = build_rallies(rallies or [], confirmed, include_suggested=include_suggested)
    player_by_id = {p["id"]: p for p in players}

    # ---- Marcador, saque y rotaciones -----------------------------------
    rally_rows: list[dict[str, Any]] = []
    sets: dict[int, dict[str, Any]] = {}
    prev_winner: dict[int, str | None] = {}
    rotation_idx: dict[int, int] = {}
    score: dict[int, dict[str, int]] = {}

    for r in built:
        s = r.set_number
        if s not in score:
            score[s] = {"A": 0, "B": 0}
            rotation_idx[s] = 0
            lu = _lineup_for(lineup_map, s)
            prev_winner[s] = lu["serving_first"] if lu else None
        evs = _sorted(r.events)
        serve = next((e for e in evs if e["skill"] == "S"), None)
        serving = (
            (serve["team"] if serve else None)
            or r.serving_team
            or prev_winner[s]
            or "A"
        )
        decisive = None
        winner = None
        for e in evs:
            w = terminal_winner(e)
            if w:
                decisive, winner = e, w
                break
        if r.winner:  # corrección manual
            winner = r.winner
            if decisive and terminal_winner(decisive) != winner:
                decisive = None
        rotation_before = rotation_idx[s]
        if winner:
            score[s][winner] += 1
            # Rotamos cuando recuperamos el saque (side-out).
            if winner == "A" and serving == "B":
                rotation_idx[s] = (rotation_idx[s] + 1) % 6
            prev_winner[s] = winner
        # El rally cuenta para la rotación en la que se jugó (antes de rotar).
        rotation_now = rotation_before
        lu = _lineup_for(lineup_map, s)
        server_name = None
        if lu and serving == "A":
            current = positions_at(lu["positions"], substitutions, s, r.start_t)
            pid = current[rotation_now] if len(current) > rotation_now else None
            if pid in player_by_id:
                p = player_by_id[pid]
                server_name = f"#{p['number']} {p['name']}".strip()
        row = {
            "id": r.id,
            "set": s,
            "index": len([x for x in rally_rows if x["set"] == s]) + 1,
            "start_t": r.start_t,
            "end_t": r.end_t,
            "serving": serving,
            "winner": winner,
            "phase": "break" if serving == "A" else "sideout",
            "rotation": rotation_now + 1,
            "server": server_name,
            "point_kind": point_kind(decisive, winner),
            "decisive_event": decisive["id"] if decisive and "id" in decisive else None,
            "score_a": score[s]["A"],
            "score_b": score[s]["B"],
            "n_events": len(evs),
        }
        rally_rows.append(row)

    for s, sc in score.items():
        sets[s] = {
            "set": s,
            "score_a": sc["A"],
            "score_b": sc["B"],
            "winner": "A" if sc["A"] > sc["B"] else "B" if sc["B"] > sc["A"] else None,
            "finished": _set_finished(s, sc["A"], sc["B"]),
        }

    # ---- Estadísticas por jugador y por equipo ---------------------------
    by_player: dict[Any, dict[str, dict[str, int]]] = defaultdict(lambda: defaultdict(lambda: defaultdict(int)))
    by_team: dict[str, dict[str, dict[str, int]]] = {"A": defaultdict(lambda: defaultdict(int)), "B": defaultdict(lambda: defaultdict(int))}
    for e in confirmed:
        key = e.get("player_id") if e["team"] == "A" else None
        if e["team"] == "A":
            by_player[key][e["skill"]][e["grade"]] += 1
        by_team[e["team"]][e["skill"]][e["grade"]] += 1

    player_rows = []
    for pid, skills in by_player.items():
        p = player_by_id.get(pid)
        row = {
            "player_id": pid,
            "number": p["number"] if p else None,
            "name": (p["name"] if p else "Sin asignar"),
            "position": p["position"] if p else "",
            **summarise_skills(skills),
        }
        player_rows.append(row)
    player_rows.sort(key=lambda r: (r["number"] is None, r["number"] or 0))

    teams = {t: summarise_skills(by_team[t]) for t in ("A", "B")}

    # ---- Fases de juego, rotaciones, tipos de punto ----------------------
    decided = [r for r in rally_rows if r["winner"]]
    phases = {}
    for phase in ("sideout", "break"):
        rs = [r for r in decided if r["phase"] == phase]
        won = sum(1 for r in rs if r["winner"] == "A")
        phases[phase] = {"rallies": len(rs), "won": won, "pct": _pct(won, len(rs))}

    rotations = []
    for rot in range(1, 7):
        rs = [r for r in decided if r["rotation"] == rot]
        so = [r for r in rs if r["phase"] == "sideout"]
        bp = [r for r in rs if r["phase"] == "break"]
        so_won = sum(1 for r in so if r["winner"] == "A")
        bp_won = sum(1 for r in bp if r["winner"] == "A")
        won = sum(1 for r in rs if r["winner"] == "A")
        rotations.append(
            {
                "rotation": rot,
                "rallies": len(rs),
                "won": won,
                "lost": len(rs) - won,
                "diff": won - (len(rs) - won),
                "sideout_rallies": len(so),
                "sideout_won": so_won,
                "sideout_pct": _pct(so_won, len(so)),
                "break_rallies": len(bp),
                "break_won": bp_won,
                "break_pct": _pct(bp_won, len(bp)),
            }
        )

    point_kinds: dict[str, dict[str, int]] = {"A": defaultdict(int), "B": defaultdict(int)}
    for r in decided:
        point_kinds[r["winner"]][r["point_kind"]] += 1

    # ---- Mapas de calor (destinos de saque y ataque) ---------------------
    heat = {"A": {}, "B": {}}
    for team in ("A", "B"):
        for skill in ("S", "A", "R"):
            pts = [
                {"x": e["x1"], "y": e["y1"], "grade": e["grade"], "id": e.get("id"), "player_id": e.get("player_id")}
                for e in confirmed
                if e["team"] == team and e["skill"] == skill and e.get("x1") is not None and e.get("y1") is not None
            ]
            zones: dict[int, int] = defaultdict(int)
            target_team = team if skill == "R" else other(team)
            for ptn in pts:
                z = reception_zone(ptn["x"], ptn["y"], target_team)
                if z:
                    zones[z] += 1
            heat[team][skill] = {"points": pts, "zones": dict(zones)}

    pending = sum(1 for e in events if e.get("status") == "suggested")
    ai_used = pending if include_suggested else 0

    return {
        "sets": [sets[s] for s in sorted(sets)],
        "sets_won": {
            "A": sum(1 for s in sets.values() if s["finished"] and s["winner"] == "A"),
            "B": sum(1 for s in sets.values() if s["finished"] and s["winner"] == "B"),
        },
        "rallies": rally_rows,
        "players": player_rows,
        "teams": teams,
        "phases": phases,
        "rotations": rotations,
        "point_kinds": {k: dict(v) for k, v in point_kinds.items()},
        "heat": heat,
        "totals": {
            "events": len(confirmed),
            "pending_suggestions": pending,
            "ai_included": ai_used,
            "rallies": len(rally_rows),
            "rallies_decided": len(decided),
        },
    }


def _set_finished(set_number: int, a: int, b: int) -> bool:
    target = SET_TARGET.get(set_number, 25)
    return max(a, b) >= target and abs(a - b) >= 2


def _pct(num: int | float, den: int | float) -> float | None:
    return round(100.0 * num / den, 1) if den else None


def summarise_skills(skills: dict[str, dict[str, int]]) -> dict[str, Any]:
    """Convierte recuentos ``{skill: {grade: n}}`` en indicadores."""

    def g(skill: str, grade: str) -> int:
        return int(skills.get(skill, {}).get(grade, 0))

    def total(skill: str) -> int:
        return int(sum(skills.get(skill, {}).values()))

    out: dict[str, Any] = {"counts": {s: dict(v) for s, v in skills.items()}}

    n = total("S")
    out["serve"] = {
        "total": n,
        "aces": g("S", "#"),
        "errors": g("S", "="),
        "positive_pct": _pct(g("S", "#") + g("S", "+"), n),
        "efficiency": _pct(g("S", "#") - g("S", "="), n),
    }

    n = total("R")
    rec_points = sum(RECEPTION_VALUE[gr] * c for gr, c in skills.get("R", {}).items() if gr in RECEPTION_VALUE)
    out["reception"] = {
        "total": n,
        "perfect": g("R", "#"),
        "errors": g("R", "="),
        "perfect_pct": _pct(g("R", "#"), n),
        "positive_pct": _pct(g("R", "#") + g("R", "+"), n),
        "average": round(rec_points / n, 2) if n else None,
    }

    n = total("A")
    kills, errs, blocked = g("A", "#"), g("A", "="), g("A", "/")
    out["attack"] = {
        "total": n,
        "kills": kills,
        "errors": errs,
        "blocked": blocked,
        "kill_pct": _pct(kills, n),
        "efficiency": _pct(kills - errs - blocked, n),
    }

    n = total("B")
    out["block"] = {"total": n, "points": g("B", "#"), "errors": g("B", "="), "positive": g("B", "#") + g("B", "+")}

    n = total("D")
    out["dig"] = {
        "total": n,
        "errors": g("D", "="),
        "positive_pct": _pct(g("D", "#") + g("D", "+"), n),
        "success_pct": _pct(n - g("D", "="), n),
    }

    n = total("E")
    out["set"] = {"total": n, "perfect": g("E", "#"), "errors": g("E", "=")}

    n = total("F")
    out["freeball"] = {"total": n, "errors": g("F", "=")}

    points = g("S", "#") + g("A", "#") + g("B", "#")
    errors = sum(c for s, gr in skills.items() for grade, c in gr.items() if grade == "=") + blocked
    out["points"] = points
    out["errors"] = errors
    out["balance"] = points - errors
    return out
