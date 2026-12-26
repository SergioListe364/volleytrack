"""Análisis automático completo de un partido.

Pasos:

1. Señal de movimiento de todo el vídeo → rallies sugeridos.
2. Dentro de cada rally, detección de balón y jugadores → trayectoria.
3. Trayectoria → toques → acciones sugeridas (equipo, fundamento, zona y,
   en la última, punto o error).
4. Posiciones de los jugadores en el campo → mapas de presencia.

Los resultados se guardan como sugerencias (``status = 'suggested'``) para
que el entrenador las revise. Volver a lanzar el análisis sustituye las
sugerencias anteriores, nunca lo que ya se ha confirmado.
"""
from __future__ import annotations

import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

import numpy as np

from ..db import Database, dumps, loads
from .geometry import Court
from .rallies import detect_pauses, motion_signal, segment_rallies, sets_from_result, trim_warmup
from .scoreboard import RoiFinder, align_with_scoreboard, scoreboard_changes
from .match import interpret_match
from .rally import prepare as prepare_rally
from .touches import set_for_time

Progress = Callable[[float, str], None]

QUALITY = {
    # fps de muestreo para el balón y tamaño de imagen para YOLO
    # «precisa» usa un modelo YOLO mayor (11s), que ve mejor el balón pequeño y lejano.
    "rapida": {"fps": 8, "imgsz": 640, "model": None},
    "normal": {"fps": 12, "imgsz": 960, "model": None},
    "precisa": {"fps": 20, "imgsz": 1280, "model": "yolo11s.pt"},
}


@dataclass
class AnalysisResult:
    rallies: int
    events: int
    detector: str
    seconds: float
    players: int = 0


def court_mask(court: Court, shape: tuple[int, int], margin: float = 0.12) -> np.ndarray | None:
    """Máscara de la zona del campo (ampliada) en la imagen reducida."""
    if not court.calibrated:
        return None
    import cv2

    h, w = shape
    corners = []
    for u, v in [(-margin, -margin), (1 + margin, -margin), (1 + margin, 1 + margin), (-margin, 1 + margin)]:
        p = court.to_image(u, v)
        corners.append([p[0] * w, p[1] * h])
    poly = np.array(corners, dtype=np.int32)
    mask = np.zeros((h, w), dtype=np.uint8)
    cv2.fillPoly(mask, [poly], 1)
    # Ampliamos hacia arriba para incluir a los jugadores (de pie) y el balón.
    kernel = np.ones((max(3, h // 6), 3), np.uint8)
    mask = cv2.dilate(mask, kernel, anchor=(1, kernel.shape[0] - 1))
    return mask.astype(bool)


def analyse_rally(frames, court: Court, *, rally_start: float | None = None):
    """Detecciones de un rally suelto → (trayectoria del balón, acciones propuestas)."""
    from .rally import analyse

    return analyse(frames, court, rally_start=rally_start)


# Con la cámara detrás del fondo, la IA se inventa dos de cada tres bloqueos de nuestro equipo
# (los brazos del bloqueo y de la defensa se confunden): sale más rápido apuntarlos a mano.
PROPOSE_OWN_BLOCKS = False
BEFORE_SERVE = 0.5  # s antes del golpe de saque
AFTER_LAST = 2.0  # s tras el último toque: lo que tarda el balón en caer
MAX_CUT = 2.0  # s que se puede recortar como mucho al principio
CUT_BEFORE_CHANGE = 3.0  # s antes del cambio del marcador en que ya no hay toques


def analyse_match(
    db: Database,
    match_id: int,
    video_path: str | Path,
    *,
    quality: str = "normal",
    use_yolo: bool = True,
    progress: Progress = lambda p, m: None,
) -> AnalysisResult:
    from .detection import FrameDetections, make_detector, track_ball
    from .video import iter_frames, probe

    t_start = time.time()
    cfg = QUALITY.get(quality, QUALITY["normal"])
    match = db.one("SELECT * FROM matches WHERE id = ?", (match_id,))
    if not match:
        raise ValueError("Partido no encontrado")
    court = Court(loads(match.get("court_calibration")))
    set_of = set_for_time(loads(match.get("set_starts"), []))
    info = probe(video_path)
    # Tramo del partido marcado por el entrenador (lo de fuera no se analiza).
    t0 = float(match.get("match_start") or 0.0)
    t1 = match.get("match_end")
    t1 = float(t1) if t1 else None
    span = max(((t1 or info.duration or 0.0) - t0), 1.0)
    roi = loads(match.get("scoreboard_roi"))

    # 1) Rallies por movimiento --------------------------------------------
    progress(0.01, "Buscando los rallies (movimiento)…")
    motion_w = 320
    mask = None
    first = next(iter_frames(video_path, sample_fps=1, width=motion_w, gray=True), None)
    if first is not None:
        mask = court_mask(court, first[1].shape[:2])

    finder = None if roi else RoiFinder()  # sin recuadro marcado, se busca el marcador

    def motion_frames():
        last_report = 0.0
        next_second = t0
        for t, g in iter_frames(video_path, sample_fps=5, start=t0, end=t1, width=motion_w, gray=True):
            if finder is not None and t >= next_second:
                finder.add(g)
                next_second = t + 1.0
            if t - last_report > 10:
                last_report = t
                progress(0.01 + 0.22 * min((t - t0) / span, 1.0), f"Buscando los rallies… {int(t)} s")
            yield t, g

    times, motion = motion_signal(motion_frames(), mask=mask)
    segments = segment_rallies(times, motion)
    bounds: dict[str, object] = {"start": None, "end": None, "source": None, "changes": []}
    if not match.get("match_start"):
        segments, warm_end = trim_warmup(segments)
        if warm_end is not None:
            bounds.update(start=round(warm_end, 2), source="calentamiento")

    # 1b) Marcador visible en el vídeo: cada cambio es un punto terminado ------
    if finder is not None:
        roi = finder.roi()
        bounds["roi"] = roi
    if roi:
        progress(0.23, "Mirando el marcador…")
        changes = scoreboard_changes(
            video_path, roi, start=t0, end=t1, duration=span,
            progress=lambda f: progress(0.23 + 0.07 * f, "Mirando el marcador…"),
        )
        segments, sb_start, sb_end = align_with_scoreboard(segments, changes)
        bounds["changes"] = [t for t, _ in changes]
        bounds["sides"] = [side for _, side in changes]
        if sb_start is not None:
            bounds.update(start=round(sb_start, 2), end=round(sb_end, 2), source="marcador")

    pauses = detect_pauses(segments)
    # Si el entrenador no ha marcado dónde empieza cada set, lo deducimos de los descansos largos.
    auto_sets = not loads(match.get("set_starts"), [])
    result = loads(match.get("result")) or []
    if auto_sets:
        # con el resultado se sabe cuántos puntos tiene cada set: se reparten los rallies
        starts = sets_from_result(segments, [sum(r) for r in result if r]) if len(result) > 1 else None
        if not starts:
            starts = [round(p.end - 1.0, 2) for p in pauses if p.kind == "set"][:4]
        if starts:
            db.update("matches", match_id, {"set_starts": dumps(starts)})
            set_of = set_for_time(starts)
    progress(0.3, f"{len(segments)} rallies encontrados. Detectando balón y jugadores…")

    # 2-3) Balón, jugadores y toques en cada rally ---------------------------
    detector = make_detector(prefer_yolo=use_yolo, imgsz=cfg["imgsz"], model=cfg["model"])
    sequence = getattr(detector, "sequence", False)
    # El detector de voleibol mira fotogramas seguidos: va a la velocidad del vídeo (o la mitad en «rápida»).
    fps = (15 if quality == "rapida" else 30) if sequence else cfg["fps"]
    width = detector.frame_size()[0] if sequence else 1280
    rally_rows = []
    event_rows = []
    prepared = []
    presence: dict[str, list[list[float]]] = {"A": [], "B": []}
    ball_tracks = []
    rally_people: list[list[list[float]]] = []
    total = sum(s.duration for s in segments) or 1.0
    done = 0.0
    for k, seg in enumerate(segments):
        if hasattr(detector, "reset"):
            detector.reset()  # el modelo de fondo empieza de cero en cada rally

        def video_frames(seg=seg, k=k):
            for t, frame in iter_frames(video_path, sample_fps=fps, start=seg.start, end=seg.end, width=width):
                progress(0.3 + 0.65 * min((done + t - seg.start) / total, 1.0), f"Rally {k + 1} de {len(segments)}…")
                yield t, frame

        if sequence:
            frames = list(detector.detect_sequence(video_frames()))
        else:
            frames = [detector(t, frame) for t, frame in video_frames()]
        done += seg.duration

        prep = prepare_rally(frames, court)
        track = prep.track
        set_no = set_of(seg.start)
        prepared.append((set_no, prep, seg.start))
        rally_rows.append(
            {
                "match_id": match_id,
                "set_number": set_no,
                "start_t": round(seg.start, 2),
                "end_t": round(seg.end, 2),
                "source": "ai",
                "status": "suggested",
                "confidence": seg.confidence,
            }
        )
        ball_tracks.append([[round(p.t, 2), round(p.x, 4), round(p.y, 4)] for p in track if not p.interpolated])

        seen: list[list[float]] = []
        if court.calibrated:
            for fd in frames[:: max(1, int(fps) // 2)]:
                for person in fd.people:
                    c = court.to_court(*person.feet)
                    if c and Court.inside(c[0], c[1], margin=0.15):
                        seen.append([round(c[0], 3), round(c[1], 3)])
        rally_people.append(seen)

    # 3b) Sin marcador en el vídeo: cada punto empieza con un saque ------------
    if segments and not any(seg.point for seg in segments):
        from .rally import group_by_serve, merge_prepared
        from .rallies import Segment

        groups = group_by_serve([(s.start, s.end, p[1]) for s, p in zip(segments, prepared)])
        segments = [Segment(segments[g[0]].start, segments[g[-1]].end, max(segments[i].confidence for i in g)) for g in groups]
        prepared = [(prepared[g[0]][0], merge_prepared([prepared[i][1] for i in g]), prepared[g[0]][2]) for g in groups]
        ball_tracks = [[p for i in g for p in ball_tracks[i]] for g in groups]
        rally_people = [[p for i in g for p in rally_people[i]] for g in groups]
        rally_rows = [{**rally_rows[g[0]], "end_t": rally_rows[g[-1]]["end_t"]} for g in groups]
        if auto_sets and len(result) > 1:
            starts = sets_from_result(segments, [sum(r) for r in result if r])
            if starts:
                db.update("matches", match_id, {"set_starts": dumps(starts)})
                set_of = set_for_time(starts)
                prepared = [(set_of(t), p, t) for _, p, t in prepared]
                for row in rally_rows:
                    row["set_number"] = set_of(row["start_t"])

    # 4) Lectura de todo el partido: ganadores, segunda lectura y jugadores ----
    lineups = {
        lu["set_number"]: {**lu, "positions": loads(lu["positions"], [])}
        for lu in db.all("SELECT * FROM lineups WHERE match_id = ?", (match_id,))
    }
    players = db.all("SELECT * FROM players WHERE team_id = ?", (match["team_id"],))
    subs = db.all("SELECT * FROM substitutions WHERE match_id = ?", (match_id,))
    # Líbero de cada set sin indicar: el que sale en las acciones ya revisadas de ese set.
    from .profile import is_libero

    liberos = {p["id"] for p in players if is_libero(p)}
    if len(liberos) > 1:
        for s, lu in lineups.items():
            if not lu.get("libero"):
                seen = db.all("SELECT player_id, COUNT(*) n FROM events WHERE match_id = ? AND set_number = ? AND status = 'confirmed'"
                              " AND player_id IS NOT NULL GROUP BY player_id ORDER BY n DESC", (match_id, s))
                lu["libero"] = next((r["player_id"] for r in seen if r["player_id"] in liberos), None)
    from .profile import learn

    profile = learn(db, match["team_id"], exclude_match=match_id)  # lo aprendido de los partidos ya revisados
    sides: list[str] = []
    rally_acts, winners, n_players = interpret_match(prepared, court, lineups, players, subs,
                                                     result=result, sides=sides,
                                                     points=[seg.point for seg in segments], profile=profile)
    # Mapas de presencia: los equipos cambian de campo, y se guardan vistos desde nuestro campo.
    for seen, near in zip(rally_people, sides):
        for u, v in seen:
            ours = (v >= 0.5) == (near == "A")
            presence["A" if ours else "B"].append([u, v] if near == "A" else [round(1 - u, 3), round(1 - v, 3)])
    for (set_no, acts), row, win, seg in zip(rally_acts, rally_rows, winners, segments):
        if seg.change is not None:  # justo antes de que cambie el marcador el punto ya acabó: lo de nuestro equipo ahí es inventado
            acts = [a for a in acts if a["skill"] == "S" or a["team"] != "A" or a["t"] <= seg.change - CUT_BEFORE_CHANGE]
        row["winner"] = win
        row["serving_team"] = acts[0]["team"] if acts else None
        if acts:  # el rally va del saque al bote: no del movimiento de antes y después
            if acts[0]["skill"] == "S":  # si no vio el saque, mejor no recortar el principio
                cut = min(acts[0]["t"] - BEFORE_SERVE, row["start_t"] + MAX_CUT)  # por si el saque visto es otro toque
                row["start_t"] = round(max(row["start_t"], cut), 2)
            row["end_t"] = round(max(row["start_t"] + 1.0, min(row["end_t"], acts[-1]["t"] + AFTER_LAST)), 2)
        for a in acts:
            if a["team"] == "A" and a["skill"] == "B" and not PROPOSE_OWN_BLOCKS:
                continue  # 2 de cada 3 bloqueos nuestros que ve son inventados: los apunta el entrenador
            event_rows.append({"match_id": match_id, "set_number": set_of(a["t"]), **a, "source": "ai", "status": "suggested"})

    # 5) Guardar ----------------------------------------------------------
    progress(0.96, "Guardando sugerencias…")
    with db.tx() as c:
        c.execute("DELETE FROM events WHERE match_id = ? AND source = 'ai' AND status = 'suggested'", (match_id,))
        c.execute("DELETE FROM rallies WHERE match_id = ? AND source = 'ai' AND status = 'suggested'", (match_id,))
        for r in rally_rows:
            c.execute(
                "INSERT INTO rallies (match_id, set_number, start_t, end_t, serving_team, winner, source, status, confidence)"
                " VALUES (:match_id, :set_number, :start_t, :end_t, :serving_team, :winner, :source, :status, :confidence)",
                r,
            )
        for e in event_rows:
            c.execute(
                "INSERT INTO events (match_id, set_number, t, team, player_id, skill, grade, x0, y0, x1, y1, source, status,"
                " confidence, player_confidence)"
                " VALUES (:match_id, :set_number, :t, :team, :player_id, :skill, :grade, :x0, :y0, :x1, :y1, :source, :status,"
                " :confidence, :player_confidence)",
                {"player_id": None, "player_confidence": None, **e},
            )
        motion_data = {
            "t": [round(float(x), 2) for x in times[::2]],
            "v": [round(float(x), 4) for x in motion[::2]],
        }
        pause_data = [
            {"start": round(p.start, 2), "end": round(p.end, 2), "kind": p.kind, "set": set_of(p.end)} for p in pauses
        ]
        for kind, data in (("motion", motion_data), ("players", presence), ("ball", ball_tracks), ("pauses", pause_data), ("bounds", bounds)):
            c.execute(
                "INSERT INTO tracks (match_id, kind, data) VALUES (?, ?, ?)"
                " ON CONFLICT(match_id, kind) DO UPDATE SET data = excluded.data",
                (match_id, kind, dumps(data)),
            )
    extra = f", {n_players} con jugador" if n_players else " (pon la alineación para que asigne jugadores)"
    progress(1.0, f"Listo: {len(rally_rows)} rallies y {len(event_rows)} acciones{extra}")
    return AnalysisResult(len(rally_rows), len(event_rows), getattr(detector, "name", "?"), time.time() - t_start, n_players)
