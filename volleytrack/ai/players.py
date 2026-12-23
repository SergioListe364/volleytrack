"""Qué jugador hizo cada acción, sin leer dorsales.

La IA no reconoce caras ni números, pero si el entrenador ha puesto la
alineación inicial de cada set, se puede deducir bastante:

* Se sigue el partido rally a rally: quién saca, quién gana cada punto y,
  con ello, la rotación de nuestro equipo (rotamos al recuperar el saque).
* **Saque**: lo hace quien está en P1.
* **Colocación**: el colocador/a que está en pista.
* **Recepción, defensa, ataque y bloqueo**: el jugador cuya posición de
  rotación corresponde a la zona del campo donde se tocó el balón (delantera
  o zaguera; izquierda, centro o derecha). Es una aproximación: tras el saque
  los jugadores cambian de sitio, así que la confianza es menor.

Solo se asigna jugador a nuestro equipo (A). Todo sigue siendo una
sugerencia que el entrenador puede corregir.
"""
from __future__ import annotations

from typing import Any, Sequence

from ..stats import positions_at as _positions_with_subs

SETTER_WORDS = ("coloc",)


def position_at(positions: Sequence[Any], rotation: int, slot: int) -> Any:
    """Jugador en la posición ``slot`` (1-6) con la rotación ``rotation`` (0-5)."""
    if len(positions) < 6:
        return None
    return positions[(rotation + slot - 1) % 6]


def slot_for(x: float | None, y: float | None) -> int | None:
    """Posición de rotación (1-6) que corresponde a un punto de nuestro campo."""
    if x is None or y is None or y < 0.5:
        return None
    depth = min(max((y - 0.5) / 0.5, 0.0), 0.9999)
    col = int(min(max(x, 0.0), 0.9999) * 3)  # 0 izquierda, 1 centro, 2 derecha (mirando a la red)
    front = depth < 1 / 3
    return [4, 3, 2][col] if front else [5, 6, 1][col]


def role_of(p: dict | None) -> str:
    """Puesto del jugador según la app: S colocador, O opuesto, R receptor, M central, L líbero."""
    pos = (p or {}).get("position", "").lower()
    for words, r in ((("coloc",), "S"), (("líbero", "libero"), "L"), (("opuest",), "O"),
                     (("central", "medio"), "M"), (("recep", "punta", "ala"), "R")):
        if any(w in pos for w in words):
            return r
    return "?"


ZONE_XY = {4: (0, 0), 3: (1, 0), 2: (2, 0), 5: (0, 1), 6: (1, 1), 1: (2, 1)}


def play_zone(role: str, front: bool, skill: str) -> float | int:
    """Zona (1-6) en la que juega cada puesto una vez hecho el cambio tras el saque.

    Delanteros: receptor en 4, central en 3, opuesto (o colocador) en 2.
    Zagueros: colocador u opuesto en 1, receptor en 6, líbero en 5.
    En recepción el receptor zaguero y el líbero se reparten el fondo.
    """
    if front:
        return {"R": 4, "M": 3, "O": 2, "S": 2}.get(role, 3)
    if skill in ("R", "F"):
        return {"L": 5, "R": 6, "S": 1, "O": 1, "M": 5}.get(role, 6)
    return {"S": 1, "O": 1, "R": 6, "L": 5, "M": 5}.get(role, 6)


# Qué puestos hacen cada fundamento (delante / detrás). Valores relativos.
ROLE_PRIOR = {
    "R": {("L", 0): 4.0, ("R", 0): 3.0, ("R", 1): 2.0, ("O", 0): 0.4, ("O", 1): 0.3, ("M", 1): 0.2, ("M", 0): 0.3, ("S", 0): 0.1, ("S", 1): 0.1},
    "F": {("L", 0): 3.0, ("R", 0): 2.5, ("R", 1): 1.5, ("O", 0): 1.0, ("O", 1): 0.7, ("M", 1): 0.7, ("M", 0): 0.5, ("S", 0): 0.5, ("S", 1): 0.5},
    "D": {("L", 0): 3.0, ("R", 0): 2.5, ("S", 0): 1.5, ("O", 0): 2.0, ("R", 1): 1.0, ("M", 1): 0.8, ("O", 1): 0.8, ("S", 1): 0.8, ("M", 0): 0.5},
    "E": {("S", 0): 8.0, ("S", 1): 8.0, ("L", 0): 0.6, ("O", 0): 0.3, ("O", 1): 0.3, ("R", 0): 0.3, ("R", 1): 0.3, ("M", 1): 0.2, ("M", 0): 0.2},
    "A": {("R", 1): 3.0, ("M", 1): 2.5, ("O", 1): 3.0, ("O", 0): 1.0, ("R", 0): 0.6, ("S", 1): 0.4, ("S", 0): 0.1, ("M", 0): 0.1, ("L", 0): 0.05},
    "B": {("M", 1): 3.0, ("R", 1): 2.0, ("O", 1): 2.0, ("S", 1): 1.5},
}


NO_ZONE: tuple = ("R",)  # en recepción el sitio dice poco: líbero y receptores se reparten el fondo


def role_scores(candidates: Sequence[tuple[Any, str, bool]], skill: str, zone: int | None,
                setter_touched: bool = False) -> dict[Any, float]:
    """Log-probabilidad de cada jugador ``(id, puesto, delantero)`` para un toque."""
    import math

    prior = ROLE_PRIOR.get(skill, {})
    out = {}
    for pid, role, front in candidates:
        w = prior.get((role, int(front)), 0.05)
        if skill == "E" and setter_touched:
            # el colocador hizo el primer toque: coloca otro (líbero u opuesto, normalmente)
            w = {"S": 0.05, "L": 3.0, "O": 2.0}.get(role, 0.8)
        sc = math.log(w)
        if zone is not None and skill not in ("E",) + NO_ZONE:
            pz = play_zone(role, front, skill)
            zx, zy = ZONE_XY[zone]
            px, py = ZONE_XY[int(pz)]
            d2 = (zx - px) ** 2 + (zy - py) ** 2
            sc += math.log(math.exp(-d2 / (2 * 0.8 ** 2)) + 0.08)
        out[pid] = sc
    return out


def rally_winner(acts: Sequence[dict]) -> str | None:
    """Ganador del rally según la última acción propuesta."""
    if not acts:
        return None
    last = acts[-1]
    other = "B" if last["team"] == "A" else "A"
    if last.get("winner_hint"):
        return last["winner_hint"]
    if last["grade"] == "#":
        return last["team"]
    if last["grade"] == "=":
        return other
    # Sin valoración: lo más habitual es que quien toca último gane el punto (remate).
    return last["team"]


def reconcile_winners(rallies: Sequence[tuple[int, list[dict]]]) -> int:
    """Usa el saque siguiente para saber quién ganó cada punto.

    En voleibol saca el equipo que ganó el punto anterior, así que el saque
    del rally siguiente (si la IA lo ve) dice quién ganó este. Con eso se
    completan las valoraciones que la IA no pudo decidir por el bote:

    * si tocó último el ganador → su saque/ataque/bloqueo fue punto (``#``);
    * si tocó último el perdedor → ese toque fue un error (``=``) y, si justo
      antes atacó o sacó el ganador, esa acción fue el punto (``#``).

    Devuelve cuántos rallies se han completado así.
    """
    fixed = 0
    for (set_a, acts), (set_b, nxt) in zip(rallies, rallies[1:]):
        if set_a != set_b or not acts or not nxt or nxt[0]["skill"] != "S":
            continue
        winner = nxt[0]["team"]
        last = acts[-1]
        if last["grade"] != "!":
            continue  # ya decidido por el bote: no lo tocamos
        if last["team"] == winner:
            if last["skill"] in ("S", "A", "B"):
                last["grade"] = "#"
            else:
                last["grade"] = "+"  # balón ganado sin remate claro: el rally igualmente es suyo
                last["winner_hint"] = winner
        else:
            last["grade"] = "="
            prev = acts[-2] if len(acts) > 1 else None
            if prev and prev["team"] == winner and prev["skill"] in ("S", "A", "B") and prev["grade"] == "!":
                prev["grade"] = "#"
        fixed += 1
    return fixed


def attribute_players(
    rallies: Sequence[tuple[int, list[dict]]],
    lineups: dict[int, dict[str, Any]],
    players: Sequence[dict[str, Any]],
    substitutions: Sequence[dict[str, Any]] | None = None,
    formations: Sequence[dict[int, tuple[float, float]]] | None = None,
    profile: Any = None,
    winners: Sequence[str | None] | None = None,
) -> int:
    """Rellena ``player_id`` en las acciones de nuestro equipo. Devuelve cuántas asignó.

    ``rallies`` es la lista ordenada de (set, acciones del rally).
    ``lineups`` va por número de set: {"positions": [P1..P6], "serving_first": "A"|"B"}.
    ``profile`` (``profile.Profile``) es lo aprendido de los partidos revisados del
    equipo: en qué puesto suele estar quien recibe, defiende, ataca… en cada rotación.
    """
    import math

    from .profile import is_libero, setter_slot

    libero = next((p["id"] for p in players if is_libero(p)), None)
    by_id = {p["id"]: p for p in players}
    setters = {p["id"] for p in players if any(w in (p.get("position") or "").lower() for w in SETTER_WORDS)}
    assigned = 0
    rotation: dict[int, int] = {}
    serving: dict[int, str] = {}
    nxt_serving: dict[int, str] = {}
    from .tracking import slots_from_formation

    for k_rally, (set_no, acts) in enumerate(rallies):
        lu = lineups.get(set_no)
        if not lu or len(lu.get("positions") or []) < 6:
            continue
        lib = lu.get("libero") or libero  # el líbero de este set, si se indicó
        positions = _positions_with_subs(lu["positions"], list(substitutions or []), set_no, acts[0].get("t", 0.0) if acts else 0.0)
        first_of_set = set_no not in rotation
        if first_of_set:
            rotation[set_no] = 0
            serving[set_no] = lu.get("serving_first") or "A"
        # Quién saca en este rally: lo que ve la IA manda; si no lo ve, el ganador del anterior.
        cur = acts[0]["team"] if acts and acts[0]["skill"] == "S" else nxt_serving.get(set_no, serving[set_no])
        if winners is not None and not first_of_set and winners[k_rally - 1]:
            cur = winners[k_rally - 1]  # ganador ya decidido (p. ej. por el marcador): saca quien ganó
        # Rotamos al recuperar el saque. Se mira el saque de cada rally (que se ve muy bien)
        # y no solo el ganador del anterior, así un ganador mal deducido no descoloca la rotación.
        if not first_of_set and cur == "A" and serving[set_no] == "B":
            rotation[set_no] = (rotation[set_no] + 1) % 6
        serving[set_no] = cur
        rot = rotation[set_no]
        on_court = [position_at(positions, rot, k) for k in range(1, 7)]
        setter = next((pid for pid in on_court if pid in setters), None)
        # quién es quién por cómo estaban colocados antes del saque, y luego seguidos
        form = formations[k_rally] if formations and k_rally < len(formations) else None
        slot_of = slots_from_formation(form, serving[set_no] == "A") if form else {}
        ss = setter_slot(on_court, by_id)
        roles = {pid: role_of(by_id.get(pid)) for pid in on_court}
        known_roles = sum(r != "?" for r in roles.values()) >= 4
        # en pista: los seis de la rotación; el líbero entra por el central zaguero
        cands = []
        for k, pid in enumerate(on_court, 1):
            front = k in (2, 3, 4)
            if lib is not None and not front and roles[pid] == "M" and not (k == 1 and serving[set_no] == "A"):
                cands.append((lib, "L", False))
            else:
                cands.append((pid, roles[pid], front))
        slot_pid = {k: c[0] for k, c in enumerate(cands, 1)}
        prev_pid = None
        for i_act, a in enumerate(acts):
            if a["team"] != "A":
                prev_pid = None
                continue
            if a.get("player_id"):
                prev_pid = a["player_id"]
                continue
            pid, conf = None, 0.0
            probs = profile.slot_probs(a["skill"], ss) if profile and a["skill"] != "S" else None
            if a["skill"] == "S":
                pid, conf = position_at(positions, rot, 1), 0.9
            elif known_roles:
                # puestos de juego tras el cambio + lo que se ve en el vídeo + lo aprendido del equipo
                seen = slot_of.get(a["link"]) if a.get("link") is not None else None
                zone = slot_for(a.get("x0"), a.get("y0"))
                setter_touched = prev_pid is not None and roles.get(prev_pid) == "S"
                score = role_scores(cands, a["skill"], zone, setter_touched)
                for k, cid in slot_pid.items():
                    if seen is not None and seen == k:
                        score[cid] += math.log(25.0)  # seguido desde el saque: la mejor prueba
                    if probs:
                        key = "L" if cid == lib else str(k)
                        score[cid] += math.log(probs.get(key, 0.02) * 7)
                total = sum(math.exp(v) for v in score.values())
                pid = max(score, key=score.get)
                conf = round(math.exp(score[pid]) / total, 2)
            elif probs:
                # lo aprendido del equipo, con lo que se ve en el vídeo como prueba
                seen = slot_of.get(a["link"]) if a.get("link") is not None else None
                near = slot_for(a.get("x0"), a.get("y0"))
                score = {}
                for slot, pr in probs.items():
                    if slot == "L" and lib is None:
                        continue
                    sc = math.log(pr)
                    if seen is not None and str(seen) == slot:
                        sc += math.log(4.0)
                    if near is not None and str(near) == slot:
                        sc += math.log(1.7)
                    score[slot] = sc
                total = sum(math.exp(v) for v in score.values())
                slot = max(score, key=score.get)
                pid = lib if slot == "L" else position_at(positions, rot, int(slot))
                conf = round(math.exp(score[slot]) / total, 2)
            elif a.get("link") is not None and a["link"] in slot_of:
                pid, conf = position_at(positions, rot, slot_of[a["link"]]), 0.8
            elif a["skill"] == "E" and setter is not None:
                pid, conf = setter, 0.75
            else:
                slot = slot_for(a.get("x0"), a.get("y0"))
                if slot is not None:
                    pid, conf = position_at(positions, rot, slot), 0.45
            if pid in by_id:
                a["player_id"] = pid
                a["player_confidence"] = round(conf, 2)
                if conf < 0.9:  # el jugador es una deducción: la confianza no puede subir
                    a["confidence"] = round(min(a.get("confidence") or conf, conf), 2)
                assigned += 1
            prev_pid = a.get("player_id")
        winner = rally_winner(acts)
        if winner:
            nxt_serving[set_no] = winner
        else:
            nxt_serving.pop(set_no, None)
    return assigned
