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
        positions = _positions_with_subs(lu["positions"], list(substitutions or []), set_no, acts[0].get("t", 0.0) if acts else 0.0)
        first_of_set = set_no not in rotation
        if first_of_set:
            rotation[set_no] = 0
            serving[set_no] = lu.get("serving_first") or "A"
        # Quién saca en este rally: lo que ve la IA manda; si no lo ve, el ganador del anterior.
        cur = acts[0]["team"] if acts and acts[0]["skill"] == "S" else nxt_serving.get(set_no, serving[set_no])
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
        for a in acts:
            if a["team"] != "A" or a.get("player_id"):
                continue
            pid, conf = None, 0.0
            probs = profile.slot_probs(a["skill"], ss) if profile and a["skill"] != "S" else None
            if a["skill"] == "S":
                pid, conf = position_at(positions, rot, 1), 0.9
            elif probs:
                # lo aprendido del equipo, con lo que se ve en el vídeo como prueba
                seen = slot_of.get(a["link"]) if a.get("link") is not None else None
                near = slot_for(a.get("x0"), a.get("y0"))
                score = {}
                for slot, pr in probs.items():
                    if slot == "L" and libero is None:
                        continue
                    sc = math.log(pr)
                    if seen is not None and str(seen) == slot:
                        sc += math.log(4.0)
                    if near is not None and str(near) == slot:
                        sc += math.log(1.7)
                    score[slot] = sc
                total = sum(math.exp(v) for v in score.values())
                slot = max(score, key=score.get)
                pid = libero if slot == "L" else position_at(positions, rot, int(slot))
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
                if conf < 0.9:  # el jugador es una deducción: la confianza no puede subir
                    a["confidence"] = round(min(a.get("confidence") or conf, conf), 2)
                assigned += 1
        winner = rally_winner(acts)
        if winner:
            nxt_serving[set_no] = winner
        else:
            nxt_serving.pop(set_no, None)
    return assigned
