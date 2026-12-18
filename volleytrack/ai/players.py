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
    if last["grade"] == "#":
        return last["team"]
    if last["grade"] == "=":
        return other
    # Sin valoración: lo más habitual es que quien toca último gane el punto (remate).
    return last["team"]


def attribute_players(
    rallies: Sequence[tuple[int, list[dict]]],
    lineups: dict[int, dict[str, Any]],
    players: Sequence[dict[str, Any]],
) -> int:
    """Rellena ``player_id`` en las acciones de nuestro equipo. Devuelve cuántas asignó.

    ``rallies`` es la lista ordenada de (set, acciones del rally).
    ``lineups`` va por número de set: {"positions": [P1..P6], "serving_first": "A"|"B"}.
    """
    by_id = {p["id"]: p for p in players}
    setters = {p["id"] for p in players if any(w in (p.get("position") or "").lower() for w in SETTER_WORDS)}
    assigned = 0
    rotation: dict[int, int] = {}
    serving: dict[int, str] = {}
    for set_no, acts in rallies:
        lu = lineups.get(set_no)
        if not lu or len(lu.get("positions") or []) < 6:
            continue
        positions = lu["positions"]
        if set_no not in rotation:
            rotation[set_no] = 0
            serving[set_no] = lu.get("serving_first") or "A"
        rot = rotation[set_no]
        # Quien saca según la IA manda; si no hay saque detectado, seguimos el marcador.
        if acts and acts[0]["skill"] == "S":
            serving[set_no] = acts[0]["team"]
        on_court = [position_at(positions, rot, k) for k in range(1, 7)]
        setter = next((pid for pid in on_court if pid in setters), None)
        for a in acts:
            if a["team"] != "A" or a.get("player_id"):
                continue
            pid, conf = None, 0.0
            if a["skill"] == "S":
                pid, conf = position_at(positions, rot, 1), 0.9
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
            if winner == "A" and serving[set_no] == "B":
                rotation[set_no] = (rot + 1) % 6
            serving[set_no] = winner
    return assigned
