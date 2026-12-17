"""Servidor local de VolleyTrack (solo escucha en tu propio ordenador)."""
from __future__ import annotations

import shutil
import time
from pathlib import Path
from typing import Any, Literal, Optional

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import __version__, report as report_mod
from .clips import ffmpeg_exe, make_clip, merge_windows, transcode
from .db import Database, data_dir, dumps, loads
from .jobs import JobRunner
from .publish import pages_url, publish
from .stats import GRADES, SKILLS, analyse

STATIC = Path(__file__).parent / "static"
VIDEO_EXT = {".mp4", ".mov", ".m4v", ".webm", ".mkv", ".avi"}

Team = Literal["A", "B"]


# ---- Modelos de entrada -----------------------------------------------------


class TeamIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    color: str = Field("#257de0", pattern=r"^#[0-9a-fA-F]{6}$")


class PlayerIn(BaseModel):
    number: int = Field(ge=0, le=99)
    name: str = ""
    position: str = ""
    active: bool = True


class MatchIn(BaseModel):
    team_id: int
    opponent: str = "Rival"
    date: Optional[str] = None
    title: str = ""
    notes: str = ""


class MatchPatch(BaseModel):
    opponent: Optional[str] = None
    date: Optional[str] = None
    title: Optional[str] = None
    notes: Optional[str] = None


class EventIn(BaseModel):
    t: float = Field(ge=0)
    team: Team = "A"
    player_id: Optional[int] = None
    skill: Literal["S", "R", "E", "A", "B", "D", "F"]
    grade: Literal["#", "+", "!", "-", "/", "="] = "!"
    set_number: Optional[int] = None
    x0: Optional[float] = None
    y0: Optional[float] = None
    x1: Optional[float] = None
    y1: Optional[float] = None
    note: str = ""


class EventPatch(BaseModel):
    t: Optional[float] = None
    team: Optional[Team] = None
    player_id: Optional[int] = None
    clear_player: bool = False
    skill: Optional[Literal["S", "R", "E", "A", "B", "D", "F"]] = None
    grade: Optional[Literal["#", "+", "!", "-", "/", "="]] = None
    set_number: Optional[int] = None
    x0: Optional[float] = None
    y0: Optional[float] = None
    x1: Optional[float] = None
    y1: Optional[float] = None
    status: Optional[Literal["confirmed", "suggested"]] = None
    note: Optional[str] = None


class BulkIn(BaseModel):
    ids: list[int] = []
    action: Literal["confirm", "delete"]
    all_suggested: bool = False


class RallyIn(BaseModel):
    start_t: float
    end_t: float
    set_number: Optional[int] = None
    serving_team: Optional[Team] = None
    winner: Optional[Team] = None


class RallyPatch(BaseModel):
    start_t: Optional[float] = None
    end_t: Optional[float] = None
    set_number: Optional[int] = None
    serving_team: Optional[Team] = None
    winner: Optional[Team] = None
    clear_winner: bool = False
    status: Optional[Literal["confirmed", "suggested"]] = None


class CalibrationIn(BaseModel):
    corners: Optional[list[list[float]]] = None  # 4 x [x, y] normalizados


class SetStartsIn(BaseModel):
    starts: list[float] = []


class LineupIn(BaseModel):
    positions: list[Optional[int]] = Field(min_length=6, max_length=6)
    serving_first: Team = "A"


class VideoPathIn(BaseModel):
    path: str


class AnalyzeIn(BaseModel):
    quality: Literal["rapida", "normal", "precisa"] = "normal"
    use_yolo: bool = True


class ClipIn(BaseModel):
    event_ids: list[int] = []
    before: float = 3.0
    after: float = 2.0
    name: str = "jugadas"


class SettingsIn(BaseModel):
    pages_repo: str = ""


class ExportIn(BaseModel):
    publish: bool = False


# ---- Aplicación -------------------------------------------------------------


def create_app(data: Path | None = None) -> FastAPI:
    base = Path(data) if data else data_dir()
    base.mkdir(parents=True, exist_ok=True)
    for sub in ("videos", "clips", "informes"):
        (base / sub).mkdir(exist_ok=True)
    db = Database(base / "volleytrack.db")
    jobs = JobRunner(db)

    app = FastAPI(title="VolleyTrack", version=__version__)
    app.state.db = db
    app.state.jobs = jobs
    app.state.data = base

    # -- utilidades --
    def match_or_404(match_id: int) -> dict[str, Any]:
        m = db.one("SELECT * FROM matches WHERE id = ?", (match_id,))
        if not m:
            raise HTTPException(404, "Partido no encontrado")
        return m

    def video_path(m: dict[str, Any]) -> Path:
        if not m.get("video_file"):
            raise HTTPException(400, "Este partido aún no tiene vídeo")
        p = Path(m["video_file"])
        if not p.is_absolute():
            p = base / p
        if not p.exists():
            raise HTTPException(404, f"No se encuentra el vídeo: {p}")
        return p

    def set_for(m: dict[str, Any], t: float) -> int:
        starts = sorted(loads(m.get("set_starts"), []))
        return 1 + sum(1 for s in starts if t >= s)

    def attach_video_meta(match_id: int, path: Path, stored: str) -> dict[str, Any]:
        meta: dict[str, Any] = {"video_file": stored}
        try:
            from .ai.video import probe

            info = probe(path)
            meta.update(
                video_fps=info.fps, video_duration=info.duration, video_width=info.width, video_height=info.height
            )
        except Exception:  # opencv no instalado o formato raro: el vídeo sirve igual
            pass
        db.update("matches", match_id, meta)
        return match_or_404(match_id)

    def match_out(m: dict[str, Any]) -> dict[str, Any]:
        m = dict(m)
        m["court_calibration"] = loads(m.get("court_calibration"))
        m["set_starts"] = loads(m.get("set_starts"), [])
        m["has_video"] = bool(m.get("video_file"))
        return m

    # -- información general --
    @app.get("/api/info")
    def info() -> dict[str, Any]:
        from .ai.detection import yolo_available

        try:
            import cv2  # noqa: F401

            has_cv = True
        except Exception:
            has_cv = False
        return {
            "version": __version__,
            "data_dir": str(base),
            "skills": SKILLS,
            "grades": GRADES,
            "opencv": has_cv,
            "yolo": yolo_available(),
            "ffmpeg": ffmpeg_exe() is not None,
        }

    @app.post("/api/demo")
    def demo() -> dict[str, Any]:
        from .demo import create_demo

        return {"match_id": create_demo(db)}

    # -- equipos y jugadores --
    @app.get("/api/teams")
    def list_teams() -> list[dict[str, Any]]:
        return db.all(
            "SELECT t.*, (SELECT COUNT(*) FROM players p WHERE p.team_id = t.id) AS n_players,"
            " (SELECT COUNT(*) FROM matches m WHERE m.team_id = t.id) AS n_matches FROM teams t ORDER BY t.name"
        )

    @app.post("/api/teams")
    def create_team(body: TeamIn) -> dict[str, Any]:
        tid = db.insert("teams", body.model_dump())
        return db.one("SELECT * FROM teams WHERE id = ?", (tid,))

    @app.put("/api/teams/{team_id}")
    def update_team(team_id: int, body: TeamIn) -> dict[str, Any]:
        db.update("teams", team_id, body.model_dump())
        return db.one("SELECT * FROM teams WHERE id = ?", (team_id,))

    @app.delete("/api/teams/{team_id}")
    def delete_team(team_id: int) -> dict[str, bool]:
        db.run("DELETE FROM teams WHERE id = ?", (team_id,))
        return {"ok": True}

    @app.get("/api/teams/{team_id}/players")
    def list_players(team_id: int) -> list[dict[str, Any]]:
        return db.all("SELECT * FROM players WHERE team_id = ? ORDER BY number", (team_id,))

    @app.post("/api/teams/{team_id}/players")
    def create_player(team_id: int, body: PlayerIn) -> dict[str, Any]:
        if not db.one("SELECT id FROM teams WHERE id = ?", (team_id,)):
            raise HTTPException(404, "Equipo no encontrado")
        if db.one("SELECT id FROM players WHERE team_id = ? AND number = ?", (team_id, body.number)):
            raise HTTPException(409, f"Ya hay una jugadora o jugador con el dorsal {body.number}")
        pid = db.insert("players", {"team_id": team_id, **body.model_dump(), "active": int(body.active)})
        return db.one("SELECT * FROM players WHERE id = ?", (pid,))

    @app.put("/api/players/{player_id}")
    def update_player(player_id: int, body: PlayerIn) -> dict[str, Any]:
        db.update("players", player_id, {**body.model_dump(), "active": int(body.active)})
        return db.one("SELECT * FROM players WHERE id = ?", (player_id,))

    @app.delete("/api/players/{player_id}")
    def delete_player(player_id: int) -> dict[str, bool]:
        db.run("DELETE FROM players WHERE id = ?", (player_id,))
        return {"ok": True}

    @app.get("/api/teams/{team_id}/season")
    def season(team_id: int) -> dict[str, Any]:
        try:
            return report_mod.season_data(db, team_id)
        except KeyError:
            raise HTTPException(404, "Equipo no encontrado")

    # -- partidos --
    @app.get("/api/matches")
    def list_matches(team_id: Optional[int] = None) -> list[dict[str, Any]]:
        sql = (
            "SELECT m.*, t.name AS team_name, t.color AS team_color,"
            " (SELECT COUNT(*) FROM events e WHERE e.match_id = m.id AND e.status = 'confirmed') AS n_events,"
            " (SELECT COUNT(*) FROM events e WHERE e.match_id = m.id AND e.status = 'suggested') AS n_suggested"
            " FROM matches m JOIN teams t ON t.id = m.team_id"
        )
        rows = db.all(sql + (" WHERE m.team_id = ?" if team_id else "") + " ORDER BY m.date DESC, m.id DESC",
                      (team_id,) if team_id else ())
        return [match_out(r) for r in rows]

    @app.post("/api/matches")
    def create_match(body: MatchIn) -> dict[str, Any]:
        if not db.one("SELECT id FROM teams WHERE id = ?", (body.team_id,)):
            raise HTTPException(404, "Equipo no encontrado")
        values = {k: v for k, v in body.model_dump().items() if v is not None}
        mid = db.insert("matches", values)
        return match_out(match_or_404(mid))

    @app.get("/api/matches/{match_id}")
    def get_match(match_id: int) -> dict[str, Any]:
        m = match_out(match_or_404(match_id))
        m["team"] = db.one("SELECT * FROM teams WHERE id = ?", (m["team_id"],))
        m["players"] = db.all("SELECT * FROM players WHERE team_id = ? ORDER BY number", (m["team_id"],))
        lus = db.all("SELECT * FROM lineups WHERE match_id = ? ORDER BY set_number", (match_id,))
        m["lineups"] = [{**lu, "positions": loads(lu["positions"])} for lu in lus]
        return m

    @app.put("/api/matches/{match_id}")
    def patch_match(match_id: int, body: MatchPatch) -> dict[str, Any]:
        match_or_404(match_id)
        db.update("matches", match_id, {k: v for k, v in body.model_dump().items() if v is not None})
        return get_match(match_id)

    @app.delete("/api/matches/{match_id}")
    def delete_match(match_id: int) -> dict[str, bool]:
        m = match_or_404(match_id)
        db.run("DELETE FROM matches WHERE id = ?", (match_id,))
        vf = m.get("video_file")
        if vf and not Path(vf).is_absolute():  # solo borramos copias hechas por la app
            (base / vf).unlink(missing_ok=True)
        return {"ok": True}

    # -- vídeo --
    @app.post("/api/matches/{match_id}/video")
    async def upload_video(match_id: int, file: UploadFile = File(...)) -> dict[str, Any]:
        match_or_404(match_id)
        ext = Path(file.filename or "").suffix.lower()
        if ext not in VIDEO_EXT:
            raise HTTPException(400, f"Formato no soportado ({ext}). Usa MP4, MOV, MKV, WEBM o AVI")
        rel = f"videos/partido-{match_id}-{int(time.time())}{ext}"
        dest = base / rel
        with dest.open("wb") as fh:
            while chunk := await file.read(1024 * 1024 * 8):
                fh.write(chunk)
        return match_out(attach_video_meta(match_id, dest, rel))

    @app.post("/api/matches/{match_id}/video-path")
    def link_video(match_id: int, body: VideoPathIn) -> dict[str, Any]:
        match_or_404(match_id)
        p = Path(body.path.strip().strip('"')).expanduser()
        if not p.is_file():
            raise HTTPException(400, f"No existe el archivo: {p}")
        if p.suffix.lower() not in VIDEO_EXT:
            raise HTTPException(400, "Ese archivo no parece un vídeo")
        return match_out(attach_video_meta(match_id, p, str(p.resolve())))

    @app.get("/api/matches/{match_id}/video")
    def stream_video(match_id: int) -> FileResponse:
        return FileResponse(video_path(match_or_404(match_id)))

    @app.post("/api/matches/{match_id}/transcode")
    def transcode_video(match_id: int) -> dict[str, Any]:
        m = match_or_404(match_id)
        src = video_path(m)
        rel = f"videos/partido-{match_id}-{int(time.time())}-h264.mp4"

        def task(progress):
            progress(0.05, "Convirtiendo a MP4 compatible… (puede tardar)")
            transcode(src, base / rel)
            attach_video_meta(match_id, base / rel, rel)
            return "Vídeo convertido"

        return {"job_id": jobs.submit(match_id, "transcode", task)}

    @app.put("/api/matches/{match_id}/calibration")
    def set_calibration(match_id: int, body: CalibrationIn) -> dict[str, Any]:
        match_or_404(match_id)
        if body.corners is not None:
            if len(body.corners) != 4 or any(len(c) != 2 for c in body.corners):
                raise HTTPException(400, "Marca exactamente las 4 esquinas")
            from .ai.geometry import Court

            try:
                Court(body.corners)
            except Exception:
                raise HTTPException(400, "Esas esquinas no forman un campo válido")
        db.update("matches", match_id, {"court_calibration": dumps(body.corners) if body.corners else None})
        return get_match(match_id)

    @app.put("/api/matches/{match_id}/set-starts")
    def set_starts(match_id: int, body: SetStartsIn) -> dict[str, Any]:
        match_or_404(match_id)
        starts = sorted(round(s, 2) for s in body.starts if s >= 0)[:4]
        db.update("matches", match_id, {"set_starts": dumps(starts)})
        # Reasigna el set de todas las acciones y rallies según los tiempos.
        m = match_or_404(match_id)
        with db.tx() as c:
            for table, col in (("events", "t"), ("rallies", "start_t")):
                for row in c.execute(f"SELECT id, {col} FROM {table} WHERE match_id = ?", (match_id,)).fetchall():
                    c.execute(f"UPDATE {table} SET set_number = ? WHERE id = ?", (set_for(m, row[1]), row[0]))
        return get_match(match_id)

    @app.put("/api/matches/{match_id}/lineups/{set_number}")
    def put_lineup(match_id: int, set_number: int, body: LineupIn) -> dict[str, Any]:
        match_or_404(match_id)
        db.run(
            "INSERT INTO lineups (match_id, set_number, positions, serving_first) VALUES (?, ?, ?, ?)"
            " ON CONFLICT(match_id, set_number) DO UPDATE SET positions = excluded.positions,"
            " serving_first = excluded.serving_first",
            (match_id, set_number, dumps(body.positions), body.serving_first),
        )
        return get_match(match_id)

    # -- acciones --
    @app.get("/api/matches/{match_id}/events")
    def list_events(match_id: int, status: Optional[str] = None) -> list[dict[str, Any]]:
        if status:
            return db.all("SELECT * FROM events WHERE match_id = ? AND status = ? ORDER BY t, id", (match_id, status))
        return db.all("SELECT * FROM events WHERE match_id = ? ORDER BY t, id", (match_id,))

    @app.post("/api/matches/{match_id}/events")
    def create_event(match_id: int, body: EventIn) -> dict[str, Any]:
        m = match_or_404(match_id)
        values = body.model_dump()
        if values["set_number"] is None:
            values["set_number"] = set_for(m, body.t)
        if values["team"] == "B":
            values["player_id"] = None
        eid = db.insert("events", {"match_id": match_id, **values, "source": "manual", "status": "confirmed"})
        return db.one("SELECT * FROM events WHERE id = ?", (eid,))

    @app.put("/api/events/{event_id}")
    def update_event(event_id: int, body: EventPatch) -> dict[str, Any]:
        ev = db.one("SELECT * FROM events WHERE id = ?", (event_id,))
        if not ev:
            raise HTTPException(404, "Acción no encontrada")
        values = {k: v for k, v in body.model_dump(exclude={"clear_player"}).items() if v is not None}
        if body.clear_player or values.get("team") == "B":
            values["player_id"] = None
        if "t" in values and "set_number" not in values:
            values["set_number"] = set_for(match_or_404(ev["match_id"]), values["t"])
        db.update("events", event_id, values)
        return db.one("SELECT * FROM events WHERE id = ?", (event_id,))

    @app.delete("/api/events/{event_id}")
    def delete_event(event_id: int) -> dict[str, bool]:
        db.run("DELETE FROM events WHERE id = ?", (event_id,))
        return {"ok": True}

    @app.post("/api/matches/{match_id}/events/bulk")
    def bulk_events(match_id: int, body: BulkIn) -> dict[str, int]:
        match_or_404(match_id)
        if body.all_suggested:
            where, params = "match_id = ? AND status = 'suggested'", [match_id]
        else:
            if not body.ids:
                return {"changed": 0}
            marks = ",".join("?" * len(body.ids))
            where, params = f"match_id = ? AND id IN ({marks})", [match_id, *body.ids]
        with db.tx() as c:
            if body.action == "confirm":
                cur = c.execute(f"UPDATE events SET status = 'confirmed' WHERE {where}", params)
            else:
                cur = c.execute(f"DELETE FROM events WHERE {where}", params)
            return {"changed": cur.rowcount}

    # -- rallies --
    @app.get("/api/matches/{match_id}/rallies")
    def list_rallies(match_id: int) -> list[dict[str, Any]]:
        return db.all("SELECT * FROM rallies WHERE match_id = ? ORDER BY start_t", (match_id,))

    @app.post("/api/matches/{match_id}/rallies")
    def create_rally(match_id: int, body: RallyIn) -> dict[str, Any]:
        m = match_or_404(match_id)
        if body.end_t <= body.start_t:
            raise HTTPException(400, "El rally debe terminar después de empezar")
        values = body.model_dump()
        if values["set_number"] is None:
            values["set_number"] = set_for(m, body.start_t)
        rid = db.insert("rallies", {"match_id": match_id, **values})
        return db.one("SELECT * FROM rallies WHERE id = ?", (rid,))

    @app.put("/api/rallies/{rally_id}")
    def update_rally(rally_id: int, body: RallyPatch) -> dict[str, Any]:
        r = db.one("SELECT * FROM rallies WHERE id = ?", (rally_id,))
        if not r:
            raise HTTPException(404, "Rally no encontrado")
        values = {k: v for k, v in body.model_dump(exclude={"clear_winner"}).items() if v is not None}
        if body.clear_winner:
            values["winner"] = None
        db.update("rallies", rally_id, values)
        if values.get("status") == "confirmed":
            # al confirmar un rally se confirman también sus acciones sugeridas
            db.run(
                "UPDATE events SET status = 'confirmed' WHERE match_id = ? AND status = 'suggested' AND t BETWEEN ? AND ?",
                (r["match_id"], r["start_t"] - 0.5, r["end_t"] + 0.5),
            )
        return db.one("SELECT * FROM rallies WHERE id = ?", (rally_id,))

    @app.delete("/api/rallies/{rally_id}")
    def delete_rally(rally_id: int, with_events: bool = False) -> dict[str, bool]:
        r = db.one("SELECT * FROM rallies WHERE id = ?", (rally_id,))
        if r and with_events:
            db.run(
                "DELETE FROM events WHERE match_id = ? AND status = 'suggested' AND t BETWEEN ? AND ?",
                (r["match_id"], r["start_t"] - 0.5, r["end_t"] + 0.5),
            )
        db.run("DELETE FROM rallies WHERE id = ?", (rally_id,))
        return {"ok": True}

    # -- estadísticas e informes --
    @app.get("/api/matches/{match_id}/stats")
    def match_stats(match_id: int) -> dict[str, Any]:
        match_or_404(match_id)
        return report_mod.match_data(db, match_id)

    @app.get("/api/matches/{match_id}/tracks/{kind}")
    def get_track(match_id: int, kind: str) -> Any:
        row = db.one("SELECT data FROM tracks WHERE match_id = ? AND kind = ?", (match_id, kind))
        return loads(row["data"]) if row else None

    def settings() -> dict[str, str]:
        return {r["key"]: r["value"] for r in db.all("SELECT * FROM settings")}

    def export_response(path: Path, want_publish: bool) -> dict[str, Any]:
        out: dict[str, Any] = {"file": str(path), "url": f"/informes/{path.name}", "published_url": None}
        if want_publish:
            repo = settings().get("pages_repo", "")
            try:
                out["published_url"] = publish(path, repo, base / "publicar")
            except Exception as exc:  # noqa: BLE001
                stderr = getattr(exc, "stderr", "") or ""
                raise HTTPException(400, f"No se pudo publicar: {exc} {stderr}".strip())
        return out

    @app.post("/api/matches/{match_id}/export")
    def export_match(match_id: int, body: ExportIn = ExportIn()) -> dict[str, Any]:
        match_or_404(match_id)
        path = report_mod.export(db, base / "informes", match_id=match_id)
        return export_response(path, body.publish)

    @app.post("/api/teams/{team_id}/export")
    def export_season(team_id: int, body: ExportIn = ExportIn()) -> dict[str, Any]:
        try:
            path = report_mod.export(db, base / "informes", team_id=team_id)
        except KeyError:
            raise HTTPException(404, "Equipo no encontrado")
        return export_response(path, body.publish)

    @app.get("/api/settings")
    def get_settings() -> dict[str, Any]:
        s = settings()
        return {"pages_repo": s.get("pages_repo", ""), "pages_url": pages_url(s.get("pages_repo", "")),
                "git": shutil.which("git") is not None}

    @app.put("/api/settings")
    def put_settings(body: SettingsIn) -> dict[str, Any]:
        db.run(
            "INSERT INTO settings (key, value) VALUES ('pages_repo', ?)"
            " ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (body.pages_repo.strip(),),
        )
        return get_settings()

    # -- IA y clips (tareas en segundo plano) --
    @app.post("/api/matches/{match_id}/analyze")
    def analyze(match_id: int, body: AnalyzeIn = AnalyzeIn()) -> dict[str, Any]:
        m = match_or_404(match_id)
        path = video_path(m)

        def task(progress):
            from .ai.pipeline import analyse_match

            res = analyse_match(db, match_id, path, quality=body.quality, use_yolo=body.use_yolo, progress=progress)
            mins = int(res.seconds // 60)
            return (
                f"Listo en {mins} min {int(res.seconds % 60)} s: {res.rallies} rallies y {res.events} acciones "
                f"sugeridas (detector: {res.detector}). Revísalas en la pestaña Sugerencias."
            )

        return {"job_id": jobs.submit(match_id, "analyze", task)}

    @app.post("/api/matches/{match_id}/clips")
    def clips(match_id: int, body: ClipIn) -> dict[str, Any]:
        m = match_or_404(match_id)
        path = video_path(m)
        if not body.event_ids:
            raise HTTPException(400, "No hay jugadas seleccionadas")
        marks = ",".join("?" * len(body.event_ids))
        evs = db.all(f"SELECT t FROM events WHERE match_id = ? AND id IN ({marks})", (match_id, *body.event_ids))
        windows = merge_windows([e["t"] for e in evs], body.before, body.after, m.get("video_duration"))
        name = f"{report_mod.slugify(body.name)}-{int(time.time())}.mp4"

        def task(progress):
            make_clip(path, windows, base / "clips" / name, progress)
            return f"/clips/{name}"

        return {"job_id": jobs.submit(match_id, "clip", task)}

    @app.get("/api/jobs/{job_id}")
    def job(job_id: int) -> dict[str, Any]:
        j = jobs.get(job_id)
        if not j:
            raise HTTPException(404, "Tarea no encontrada")
        return j

    @app.get("/api/matches/{match_id}/jobs")
    def match_jobs(match_id: int) -> list[dict[str, Any]]:
        return db.all("SELECT * FROM jobs WHERE match_id = ? ORDER BY id DESC LIMIT 10", (match_id,))

    @app.exception_handler(ValueError)
    def value_error(_, exc: ValueError) -> JSONResponse:
        return JSONResponse({"detail": str(exc)}, status_code=400)

    app.mount("/informes", StaticFiles(directory=base / "informes"), name="informes")
    app.mount("/clips", StaticFiles(directory=base / "clips"), name="clips")
    app.mount("/", StaticFiles(directory=STATIC, html=True), name="static")
    return app
