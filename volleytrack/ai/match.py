"""Lo que se decide mirando todo el partido y no un rally suelto.

* **Ganador de cada punto**: se juntan dos pruebas. Cómo acabó el rally (dónde
  botó el balón tras el último toque) y quién saca en el rally siguiente, porque
  en voleibol saca siempre quien ganó el punto anterior. Cuando el saque
  siguiente se ve bien (el sacador está detrás de su línea de fondo) es la
  prueba más fiable.
* **Segunda lectura**: con el ganador de cada punto se sabe quién saca en cada
  rally, y se vuelve a leer el rally con esa pista. Así se corrigen rallies en
  los que la IA dudaba de qué equipo tocaba.
* **Campo de cada equipo**: los equipos cambian de campo en cada set (y en el
  quinto, al llegar uno a 8). La lectura de cada rally habla de «el de cerca»
  (abajo en la imagen) y «el de lejos»; aquí se decide qué equipo es cuál con
  el resultado de cada set (si el entrenador lo ha puesto) y con quién saca
  primero según la alineación. Sin ninguna pista se supone que empezamos cerca.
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


def near_teams(rally_acts: Sequence[tuple[int, list[dict]]], winners: Sequence[str | None]) -> list[bool]:
    """Para cada rally, si el campo de cerca es el del equipo que tiene el de cerca al empezar el set.

    Solo cambia en el quinto set (o el último de un partido a 5), cuando un equipo llega a 8.
    """
    same: list[bool] = []
    pts: dict[int, list[int]] = {}
    for (s, _), w in zip(rally_acts, winners):
        p = pts.setdefault(s, [0, 0])
        same.append(not (s == 5 and max(p) >= 8))
        if w:
            p[0 if w == "A" else 1] += 1
    return same


def orient(
    rally_acts: Sequence[tuple[int, list[dict]]],
    winners: Sequence[str | None],
    result: Sequence[Sequence[int]] | None = None,
    lineups: dict[int, dict[str, Any]] | None = None,
    points: Sequence[str | None] | None = None,
) -> tuple[dict[int, str], dict[str, str]]:
    """Qué equipo (``A`` nosotros) está en el campo de cerca al empezar cada set.

    ``rally_acts`` y ``winners`` usan ``A`` = campo de cerca. Los equipos cambian de
    campo en cada set, así que basta con decidir el primero. Pruebas: el resultado
    de cada set, quién saca primero según la alineación y, si hay marcador en el
    vídeo, de qué lado del marcador sube cada punto (``points``: ``"L"``/``"R"``).
    Devuelve también qué equipo es cada lado del marcador (``{"L": "A", "R": "B"}``).
    """
    sets = sorted({s for s, _ in rally_acts})
    if not sets:
        return {}, {}
    lineups = lineups or {}
    points = list(points or [None] * len(rally_acts))
    has_points = any(points)
    first_serve: dict[int, tuple[str, float]] = {}
    for s, acts in rally_acts:
        if s not in first_serve:
            if acts and acts[0]["skill"] == "S":
                seen = acts[0].get("serve_seen", True) and acts[0].get("serve_fit", 0.0) > 0
                first_serve[s] = (acts[0]["team"], 3.0 if seen else 1.0)
            else:
                first_serve[s] = ("", 0.0)

    def cost(start: str, lmap: dict[str, str]) -> float:
        c = 0.0
        tally: dict[int, list[int]] = {}
        prev_team: tuple[int, str] | None = None
        for k, ((s, acts), w, pt) in enumerate(zip(rally_acts, winners, points)):
            near = start if s % 2 == 1 else OTHER[start]
            ai = None if w is None else (w if near == "A" else OTHER[w])
            team = lmap.get(pt) if pt else None
            if team and ai:
                c += 0.5 * (team != ai)  # el marcador contra lo que leyó la IA
            # quien saca es quien ganó el punto anterior: contra el saque que vio la IA
            if prev_team and prev_team[0] == s and acts and acts[0]["skill"] == "S":
                served = acts[0]["team"] if near == "A" else OTHER[acts[0]["team"]]
                c += 1.0 * (served != prev_team[1])
            final = team or ai
            prev_team = (s, team) if team else None
            if final:
                t = tally.setdefault(s, [0, 0])
                t[0 if final == "A" else 1] += 1
        for s in sets:
            near = start if s % 2 == 1 else OTHER[start]
            if result and s - 1 < len(result) and result[s - 1]:
                us, them = tally.get(s, [0, 0])
                c += 2.0 * (abs(us - result[s - 1][0]) + abs(them - result[s - 1][1]))
            team, weight = first_serve.get(s, ("", 0.0))
            want = (lineups.get(s) or {}).get("serving_first")
            if team and want:
                real = team if near == "A" else OTHER[team]
                c += 0.0 if real == want else weight
        return c

    maps = [{"L": "A", "R": "B"}, {"L": "B", "R": "A"}] if has_points else [{}]
    best = min(((cost(st, m), st, m) for st in ("A", "B") for m in maps), key=lambda x: x[0])
    _, start, lmap = best
    return {s: start if s % 2 == 1 else OTHER[start] for s in sets}, lmap


def to_teams(acts: list[dict], near: str) -> None:
    """Pasa una lectura en «cerca/lejos» a equipos: si cerca está el rival, se da la vuelta a todo."""
    if near == "A":
        return
    for a in acts:
        a["team"] = OTHER[a["team"]]
        if a.get("winner_hint"):
            a["winner_hint"] = OTHER[a["winner_hint"]]
        # coordenadas siempre desde nuestro campo (abajo), como en los mapas de la app
        for k in ("x0", "y0", "x1", "y1"):
            if a.get(k) is not None:
                a[k] = round(1.0 - a[k], 3)


def interpret_match(
    prepared: Sequence[tuple[int, Prepared, float]],
    court: Court,
    lineups: dict[int, dict[str, Any]] | None = None,
    players: Sequence[dict[str, Any]] = (),
    substitutions: Sequence[dict[str, Any]] | None = None,
    result: Sequence[Sequence[int]] | None = None,
    sides: list[str] | None = None,
    points: Sequence[str | None] | None = None,
    profile: Any = None,
) -> tuple[list[tuple[int, list[dict]]], list[str | None], int]:
    """Lee todos los rallies de un partido.

    ``prepared`` es la lista ordenada de ``(set, rally preparado, inicio)``
    de cada rally (``rally.prepare``). Devuelve las acciones de cada rally,
    el ganador de cada uno y cuántas acciones tienen jugador, todo con ``A`` =
    nuestro equipo. ``result`` es el resultado de cada set ``[[nuestros, suyos], …]``
    si se conoce. En ``sides`` (si se pasa una lista) se deja qué equipo estaba
    en el campo de cerca en cada rally. ``points`` es, para cada rally, el lado del
    marcador del vídeo que subió al acabar (``"L"``/``"R"``/``None``): manda sobre
    lo que lea la IA del propio rally.
    """

    def with_scoreboard(rally_acts, winners):
        start_near, lmap = orient(rally_acts, winners, result, lineups, points)
        if not lmap:
            return start_near, list(winners)
        out = list(winners)
        same = near_teams(rally_acts, winners)
        for k, ((s, _), pt, keep) in enumerate(zip(rally_acts, points or [], same)):
            team = lmap.get(pt) if pt else None
            if team:
                near = start_near.get(s, "A") if keep else OTHER[start_near.get(s, "A")]
                out[k] = team if near == "A" else OTHER[team]
        return start_near, out

    lineups = lineups or {}
    # 1.ª lectura, sin saber quién saca (``A`` = campo de cerca hasta el final)
    rally_acts = [(s, interpret(prep, court, rally_start=t0)) for s, prep, t0 in prepared]
    start_near, winners = with_scoreboard(rally_acts, decide_winners(rally_acts))
    # 2.ª lectura: quién saca sale del punto anterior
    second = []
    for k, (s, prep, t0) in enumerate(prepared):
        prior = 0.0
        if k > 0 and prepared[k - 1][0] == s and winners[k - 1]:
            sure = 9.0 if points and k - 1 < len(points) and points[k - 1] else 2.5  # lo dijo el marcador
            prior = sure if winners[k - 1] == "A" else -sure
        elif lineups.get(s, {}).get("serving_first") and (k == 0 or prepared[k - 1][0] != s):
            first = lineups[s]["serving_first"]
            if start_near.get(s, "A") == "B":
                first = OTHER[first]
            prior = 2.5 if first == "A" else -2.5
        second.append((s, interpret(prep, court, rally_start=t0, serving_prior=prior)))
    rally_acts = second
    start_near, winners = with_scoreboard(rally_acts, decide_winners(rally_acts))
    same = near_teams(rally_acts, winners)
    near = [start_near.get(s, "A") if keep else OTHER[start_near.get(s, "A")] for (s, _), keep in zip(rally_acts, same)]
    forms = []
    for (s, acts), w, n, (_, prep, _) in zip(rally_acts, winners, near, prepared):
        make_consistent(acts, w)
        to_teams(acts, n)
        # nuestros jugadores antes del saque, vistos desde nuestro campo
        forms.append(prep.formation if n == "A" else {k: (1 - u, 1 - v) for k, (u, v) in prep.formation_far.items()})
    winners = [None if w is None else w if n == "A" else OTHER[w] for w, n in zip(winners, near)]
    if sides is not None:
        sides[:] = near
    n_players = attribute_players(rally_acts, lineups, players, list(substitutions or []), forms, profile, winners)
    if profile:
        # valoraciones como las pone este entrenador en la misma situación
        from .profile import grade_context

        for (_, acts), w in zip(rally_acts, winners):
            for k, a in enumerate(acts):
                if a["team"] == "A" and a["grade"] == "!":
                    g = profile.best_grade(grade_context(acts, k, None if w is None else w == "A"))
                    if g:
                        a["grade"] = g
    for _, acts in rally_acts:
        for a in acts:
            a.pop("winner_hint", None)
            a.pop("serve_seen", None)
            a.pop("serve_fit", None)
            a.pop("landing_margin", None)
            a.pop("link", None)
    return rally_acts, winners, n_players
