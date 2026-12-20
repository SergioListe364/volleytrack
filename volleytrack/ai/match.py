"""Lo que se decide mirando todo el partido y no un rally suelto.

* **Ganador de cada punto**: se juntan dos pruebas. Cómo acabó el rally (dónde
  botó el balón tras el último toque) y quién saca en el rally siguiente, porque
  en voleibol saca siempre quien ganó el punto anterior. Cuando el saque
  siguiente se ve bien (el sacador está detrás de su línea de fondo) es la
  prueba más fiable.
* **Segunda lectura**: con el ganador de cada punto se sabe quién saca en cada
  rally, y se vuelve a leer el rally con esa pista. Así se corrigen rallies en
  los que la IA dudaba de qué equipo tocaba.
* Con el marcador y la alineación se deduce el **jugador** de cada acción
  (``players.attribute_players``).
"""
from __future__ import annotations

from typing import Any, Sequence

from .geometry import Court
from .players import attribute_players
from .rally import Prepared, interpret

OTHER = {"A": "B", "B": "A"}


def outcome_evidence(acts: Sequence[dict]) -> float:
    """Log-probabilidad a favor de que gane A, según cómo acaba el rally."""
    if not acts:
        return 0.0
    last = acts[-1]
    sign = 1.0 if last["team"] == "A" else -1.0
    # cuanto más cerca de una línea o de la red bota, menos nos fiamos
    trust = min(max(last.get("landing_margin", 1.0) / 0.8, 0.25), 1.0)
    if last.get("winner_hint"):
        return 1.2 * trust * (1.0 if last["winner_hint"] == "A" else -1.0)
    if last["grade"] == "#":
        return 2.0 * trust * sign
    if last["grade"] == "=":
        return -2.0 * trust * sign
    # sin bote claro: quien toca último suele ganar si fue un ataque, y perder si no
    return (0.6 if last["skill"] in ("A", "S", "B") else -0.4) * sign


def serve_evidence(acts: Sequence[dict]) -> float:
    """Log-probabilidad a favor de que saque A en este rally."""
    if not acts or acts[0]["skill"] != "S":
        return 0.0
    sign = 1.0 if acts[0]["team"] == "A" else -1.0
    if not acts[0].get("serve_seen", True):
        strength = 1.2  # saque no visto: lo deducimos de quién recibe
    else:
        # sacador detrás de la línea de fondo: prueba muy fiable; si no, poco fiable
        strength = 3.0 if acts[0].get("serve_fit", 0.0) > 0 else 0.8
    return strength * sign


def decide_winners(rally_acts: Sequence[tuple[int, list[dict]]]) -> list[str | None]:
    winners: list[str | None] = []
    for k, (set_no, acts) in enumerate(rally_acts):
        if not acts:
            winners.append(None)
            continue
        e = outcome_evidence(acts)
        if k + 1 < len(rally_acts) and rally_acts[k + 1][0] == set_no:
            e += serve_evidence(rally_acts[k + 1][1])
        winners.append("A" if e > 0 else "B" if e < 0 else acts[-1]["team"])
    return winners


def make_consistent(acts: list[dict], winner: str | None) -> None:
    """Ajusta la valoración del último toque para que cuadre con el ganador."""
    if not acts or winner is None:
        return
    last = acts[-1]
    implied = None
    if last.get("winner_hint"):
        implied = last["winner_hint"]
    elif last["grade"] == "#":
        implied = last["team"]
    elif last["grade"] == "=":
        implied = OTHER[last["team"]]
    if implied == winner:
        return
    last.pop("winner_hint", None)
    prev = acts[-2] if len(acts) > 1 else None
    if last["team"] == winner:
        if last["skill"] in ("S", "A", "B"):
            last["grade"] = "#"
        else:
            last["grade"] = "!"
            last["winner_hint"] = winner
        if prev is not None and prev["grade"] == "/" and prev["skill"] == "A":
            prev["grade"] = "!"
    else:
        last["grade"] = "="
        if prev and prev["team"] == winner and prev["skill"] in ("S", "A") and prev["grade"] == "!":
            prev["grade"] = "#"


def interpret_match(
    prepared: Sequence[tuple[int, Prepared, float]],
    court: Court,
    lineups: dict[int, dict[str, Any]] | None = None,
    players: Sequence[dict[str, Any]] = (),
    substitutions: Sequence[dict[str, Any]] | None = None,
) -> tuple[list[tuple[int, list[dict]]], list[str | None], int]:
    """Lee todos los rallies de un partido.

    ``prepared`` es la lista ordenada de ``(set, rally preparado, inicio)``
    de cada rally (``rally.prepare``). Devuelve las acciones de cada rally,
    el ganador de cada uno y cuántas acciones tienen jugador.
    """
    lineups = lineups or {}
    # 1.ª lectura, sin saber quién saca
    rally_acts = [(s, interpret(prep, court, rally_start=t0)) for s, prep, t0 in prepared]
    winners = decide_winners(rally_acts)
    # 2.ª lectura: quién saca sale del punto anterior
    second = []
    for k, (s, prep, t0) in enumerate(prepared):
        prior = 0.0
        if k > 0 and prepared[k - 1][0] == s and winners[k - 1]:
            prior = 2.5 if winners[k - 1] == "A" else -2.5
        elif lineups.get(s, {}).get("serving_first") and (k == 0 or prepared[k - 1][0] != s):
            prior = 2.5 if lineups[s]["serving_first"] == "A" else -2.5
        second.append((s, interpret(prep, court, rally_start=t0, serving_prior=prior)))
    rally_acts = second
    winners = decide_winners(rally_acts)
    for (_, acts), w in zip(rally_acts, winners):
        make_consistent(acts, w)
    n_players = attribute_players(rally_acts, lineups, players, list(substitutions or []),
                                  [prep.formation for _, prep, _ in prepared])
    for _, acts in rally_acts:
        for a in acts:
            a.pop("winner_hint", None)
            a.pop("serve_seen", None)
            a.pop("serve_fit", None)
            a.pop("landing_margin", None)
            a.pop("link", None)
    return rally_acts, winners, n_players
