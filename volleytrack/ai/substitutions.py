"""Posibles cambios de jugadores en pista, para preguntar quién entra.

La IA no sabe quién es cada jugador, pero sí puede ver que **algo pasa en la
zona de cambios**: durante una parada entre dos rallies, dos personas juntas
junto a nuestra banda, entre la red y la línea de 3 m, mientras el resto del
equipo sigue dentro del campo. Eso es casi siempre un cambio.

Cada posible cambio se guarda como un *aviso* (tabla ``sub_prompts``) y la app
pregunta al entrenador **quién entra y por quién**. Con la respuesta se crea el
cambio (tabla ``substitutions``): el que entra ocupa la posición del que sale,
así que la rotación sigue igual y, desde ese momento, saques, colocaciones y
el resto de acciones de la IA se asignan al jugador correcto.

Sin YOLO (no hay detección de personas) se usan como avisos las pausas largas
dentro de un set que ya detecta el análisis: pueden ser un cambio o un tiempo
muerto, y el entrenador responde «no hubo cambio» si no lo fue.
"""
from __future__ import annotations

from typing import Any, Callable, Sequence

from .detection import FrameDetections
from .geometry import Court

ATTACK_LINE = 0.5 + 3 / 18  # línea de 3 m de nuestro campo (la red está en y = 0.5)
SAMPLE_FPS = 1.0
LOOK_SECONDS = 25.0  # el cambio se hace nada más pitar: basta mirar el principio de la parada
MIN_GAP = 7.0  # paradas más cortas no dan tiempo a un cambio


def in_sub_zone(u: float, v: float) -> bool:
    """Punto de nuestra zona de cambios: fuera de la banda, entre la red y la línea de 3 m."""
    near_band = -0.3 <= u <= -0.02 or 1.02 <= u <= 1.3
    return near_band and 0.47 <= v <= ATTACK_LINE + 0.05


def detect_in_gap(frames: Sequence[FrameDetections], court: Court, *, min_hits: int = 2) -> tuple[float, float] | None:
    """Busca un cambio en los fotogramas de una parada entre rallies.

    Devuelve ``(segundo, confianza)`` o ``None``. Pide al menos ``min_hits``
    fotogramas con dos personas juntas en la zona de cambios y con al menos
    tres jugadores dentro de nuestro campo (en un tiempo muerto o entre sets
    el campo se vacía y no es un cambio).
    """
    if not court.calibrated:
        return None
    hits: list[float] = []
    for fd in frames:
        zone: list[tuple[float, float]] = []
        inside = 0
        for p in fd.people:
            c = court.to_court(*p.feet)
            if not c:
                continue
            u, v = c
            if in_sub_zone(u, v):
                zone.append((u, v))
            elif Court.inside(u, v) and v > 0.5:
                inside += 1
        if inside < 3 or len(zone) < 2:
            continue
        close = any(
            (a[0] < 0) == (b[0] < 0) and abs(a[0] - b[0]) < 0.2 and abs(a[1] - b[1]) < 0.12
            for i, a in enumerate(zone)
            for b in zone[i + 1:]
        )
        if close:
            hits.append(fd.t)
    if len(hits) < min_hits:
        return None
    return round(hits[len(hits) // 2], 2), round(min(0.4 + 0.1 * len(hits), 0.85), 2)


def gaps_between(rallies: Sequence[dict[str, Any]], *, min_gap: float = MIN_GAP) -> list[tuple[int, float, float]]:
    """Paradas dentro de un mismo set entre rallies consecutivos: ``(set, inicio, fin)``."""
    out = []
    for a, b in zip(rallies, rallies[1:]):
        if a["set_number"] == b["set_number"] and b["start_t"] - a["end_t"] >= min_gap:
            out.append((a["set_number"], a["end_t"], b["start_t"]))
    return out


def find_candidates(
    db: Any,
    match_id: int,
    video_path: Any,
    *,
    detector: Callable[[float, Any], FrameDetections] | None = None,
    use_yolo: bool = True,
    progress: Callable[[float, str], None] = lambda p, m: None,
) -> list[dict[str, Any]]:
    """Posibles cambios del partido: ``[{set_number, t, confidence}]``."""
    from ..db import loads

    match = db.one("SELECT * FROM matches WHERE id = ?", (match_id,))
    court = Court(loads(match.get("court_calibration")))
    rallies = db.all(
        "SELECT * FROM rallies WHERE match_id = ? ORDER BY start_t", (match_id,)
    )
    if detector is None and use_yolo and court.calibrated:
        from .detection import YoloDetector, yolo_available

        if yolo_available():
            detector = YoloDetector(imgsz=640)
    if detector is None or not court.calibrated:
        # Sin personas detectadas: preguntamos en las pausas largas dentro de un set.
        row = db.one("SELECT data FROM tracks WHERE match_id = ? AND kind = 'pauses'", (match_id,))
        pauses = loads(row["data"], []) if row else []
        return [
            {"set_number": p.get("set") or 1, "t": round(p["start"] + 2.0, 2), "confidence": 0.3}
            for p in pauses if p.get("kind") == "pausa"
        ]

    from .video import iter_frames

    gaps = gaps_between(rallies)
    found = []
    for k, (set_no, start, end) in enumerate(gaps):
        progress(k / max(len(gaps), 1), f"Buscando cambios de jugadores… parada {k + 1} de {len(gaps)}")
        stop = min(end, start + LOOK_SECONDS)
        frames = [detector(t, f) for t, f in iter_frames(video_path, sample_fps=SAMPLE_FPS, start=start, end=stop, width=960)]
        hit = detect_in_gap(frames, court)
        if hit:
            found.append({"set_number": set_no, "t": hit[0], "confidence": hit[1]})
    return found


def save_candidates(db: Any, match_id: int, found: Sequence[dict[str, Any]]) -> int:
    """Guarda los avisos nuevos. Los ya respondidos se respetan y no se vuelve a preguntar por ellos."""
    with db.tx() as c:
        c.execute("DELETE FROM sub_prompts WHERE match_id = ? AND status = 'pending'", (match_id,))
        answered = [r[0] for r in c.execute("SELECT t FROM sub_prompts WHERE match_id = ?", (match_id,)).fetchall()]
        answered += [r[0] for r in c.execute("SELECT t FROM substitutions WHERE match_id = ?", (match_id,)).fetchall()]
        n = 0
        for f in found:
            if any(abs(f["t"] - t) < 20 for t in answered):
                continue
            c.execute(
                "INSERT INTO sub_prompts (match_id, set_number, t, confidence) VALUES (?, ?, ?, ?)",
                (match_id, f["set_number"], f["t"], f["confidence"]),
            )
            n += 1
    return n


# ---------------------------------------------------------------------------
# Volver a asignar jugadores después de un cambio


def reattribute(db: Any, match_id: int, set_no: int, since: float) -> int:
    """Recalcula el jugador de las acciones de la IA sin revisar de un set desde ``since``.

    Se llama al guardar o borrar un cambio. Lo ya revisado no se toca.
    """
    from ..db import loads
    from .players import attribute_players

    match = db.one("SELECT * FROM matches WHERE id = ?", (match_id,))
    lu = db.one("SELECT * FROM lineups WHERE match_id = ? AND set_number = ?", (match_id, set_no))
    if not match or not lu:
        return 0
    lineups = {set_no: {**lu, "positions": loads(lu["positions"], [])}}
    players = db.all("SELECT * FROM players WHERE team_id = ?", (match["team_id"],))
    subs = db.all("SELECT * FROM substitutions WHERE match_id = ? AND set_number = ? ORDER BY t, id", (match_id, set_no))
    rallies = db.all(
        "SELECT * FROM rallies WHERE match_id = ? AND set_number = ? ORDER BY start_t", (match_id, set_no)
    )
    events = db.all(
        "SELECT * FROM events WHERE match_id = ? AND set_number = ? ORDER BY t, id", (match_id, set_no)
    )
    if not rallies or not events:
        return 0
    groups: list[tuple[int, list[dict]]] = []
    k = 0
    for r in rallies:
        acts = []
        while k < len(events) and events[k]["t"] <= r["end_t"] + 0.5:
            if events[k]["t"] >= r["start_t"] - 0.5:
                acts.append(events[k])
            k += 1
        groups.append((set_no, acts))
    def redoable(e: dict) -> bool:
        return e["source"] == "ai" and e["status"] == "suggested" and e["team"] == "A" and e["t"] >= since

    redo = [e for _, acts in groups for e in acts if redoable(e)]
    if not redo:
        return 0
    for e in redo:
        e["player_id"] = None
        e["player_confidence"] = None
    # El resto se pasa como copia con un jugador ficticio para que no se rellene.
    groups = [(s, [e if redoable(e) else {**e, "player_id": e["player_id"] or -1} for e in acts]) for s, acts in groups]
    attribute_players(groups, lineups, players, substitutions=subs)
    with db.tx() as c:
        for e in redo:
            c.execute(
                "UPDATE events SET player_id = ?, confidence = ?, player_confidence = ? WHERE id = ?",
                (e.get("player_id"), e.get("confidence"), e.get("player_confidence"), e["id"]),
            )
    return sum(1 for e in redo if e.get("player_id"))
