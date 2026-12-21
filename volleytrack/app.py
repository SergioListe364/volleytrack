"""Servidor local de VolleyTrack (solo escucha en tu propio ordenador)."""
from __future__ import annotations

import secrets
import shutil
import socket
import time
from pathlib import Path
from typing import Annotated, Any, Literal, Optional

from fastapi import FastAPI, File, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import __version__, report as report_mod
from .clips import ffmpeg_exe, make_clip, merge_windows, transcode
from .db import Database, data_dir, dumps, loads
from .jobs import JobRunner
from .publish import pages_url, publish
from .ai.substitutions import reattribute
from .stats import GRADES, SKILLS, analyse, positions_at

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


SetScore = tuple[Annotated[int, Field(ge=0, le=99)], Annotated[int, Field(ge=0, le=99)]]


class MatchIn(BaseModel):
    team_id: int
    opponent: str = "Rival"
    date: Optional[str] = None
    title: str = ""
    notes: str = ""
    venue: Optional[str] = None
    home: Optional[bool] = None
    result: Optional[list[SetScore]] = Field(None, max_length=5)


class MatchPatch(BaseModel):
    opponent: Optional[str] = None
    date: Optional[str] = None
    title: Optional[str] = None
    notes: Optional[str] = None
    venue: Optional[str] = None
    home: Optional[bool] = None
    result: Optional[list[SetScore]] = Field(None, max_length=5)  # [] borra el resultado


def match_values(body: BaseModel) -> dict[str, Any]:
    values = {k: v for k, v in body.model_dump().items() if v is not None}
    if "result" in values:
        values["result"] = dumps([list(s) for s in values["result"]]) if values["result"] else None
    if "home" in values:
        values["home"] = int(values["home"])
    return values


def result_sets(result: list[list[int]]) -> dict[str, int]:
    return {"A": sum(a > b for a, b in result), "B": sum(b > a for a, b in result)}


class EventIn(BaseModel):
    t: float = Field(0, ge=0)
    live: bool = False  # modo En directo: el servidor pone el tiempo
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


class BoundsIn(BaseModel):
    start: Optional[float] = Field(None, ge=0)  # None = sin marcar
    end: Optional[float] = Field(None, ge=0)


class ScoreboardIn(BaseModel):
    roi: Optional[list[float]] = Field(None, min_length=4, max_length=4)  # [x0, y0, x1, y1] en 0-1; None lo quita


class SubstitutionIn(BaseModel):
    t: float = Field(0, ge=0)
    live: bool = False  # modo En directo: el servidor pone el tiempo
    set_number: Optional[int] = Field(None, ge=1, le=5)
    player_out: int
    player_in: int
    prompt_id: Optional[int] = None  # aviso de la IA al que responde


class LineupIn(BaseModel):
    positions: list[Optional[int]] = Field(min_length=6, max_length=6)
    serving_first: Team = "A"
    libero: Optional[int] = None  # si hay varios líberos, el que juega este set


class VideoPathIn(BaseModel):
    path: str


class VideoUrlIn(BaseModel):
    url: str = Field(min_length=8, max_length=2000)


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
    ia: bool = True  # incluir las acciones de la IA sin revisar


class LivePointIn(BaseModel):
    winner: Team


LOCAL_HOSTS = {"127.0.0.1", "::1", "localhost", "testclient"}
ACCESS_COOKIE = "vt_acceso"


def lan_ip() -> str:
    """IP de este ordenador en la red local (no envía nada por la red)."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("10.255.255.255", 1))
            return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"


LOCKED_PAGE = """<!DOCTYPE html><html lang="es"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>VolleyTrack</title>
<style>body{font-family:system-ui,sans-serif;background:#f5f8fd;color:#0d2344;display:grid;place-items:center;min-height:100vh;margin:0}
div{background:#fff;border:1px solid #d7e1f0;border-radius:16px;padding:28px;max-width:360px;text-align:center}
b{color:#1f6fd1}</style></head><body><div><h2>VolleyTrack</h2>
<p>Para entrar desde el móvil, abre <b>Ajustes → Conectar el móvil</b> en el ordenador y escanea el código QR.</p></div></body></html>"""


# ---- Aplicación -------------------------------------------------------------


def create_app(data: Path | None = None, *, lan: bool = False, port: int = 8765) -> FastAPI:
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
    app.state.lan = lan
    app.state.port = port

    def access_token() -> str:
        row = db.one("SELECT value FROM settings WHERE key = 'lan_token'")
        if row:
            return row["value"]
        token = secrets.token_urlsafe(16)
        db.run("INSERT INTO settings (key, value) VALUES ('lan_token', ?)", (token,))
        return token

    @app.middleware("http")
    async def lan_guard(request: Request, call_next):
        """Desde otros dispositivos de la red solo se entra con el código del QR."""
        host = request.client.host if request.client else ""
        if host in LOCAL_HOSTS:
            return await call_next(request)
        token = access_token()
        given = request.query_params.get("acceso")
        if given and secrets.compare_digest(given, token):
            resp = RedirectResponse(request.url.path or "/", status_code=303)
            resp.set_cookie(ACCESS_COOKIE, token, max_age=3600 * 24 * 365, httponly=True, samesite="lax")
            return resp
        if secrets.compare_digest(request.cookies.get(ACCESS_COOKIE, ""), token):
            return await call_next(request)
        if request.url.path.startswith("/api/"):
            return JSONResponse({"detail": "Acceso no autorizado"}, status_code=401)
        return HTMLResponse(LOCKED_PAGE, status_code=401)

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
        m["scoreboard_roi"] = loads(m.get("scoreboard_roi"))
        m["set_starts"] = loads(m.get("set_starts"), [])
        m["has_video"] = bool(m.get("video_file"))
        m["result"] = loads(m.get("result"), [])
        m["result_sets"] = result_sets(m["result"]) if m["result"] else None
        m["home"] = None if m.get("home") is None else bool(m["home"])
        return m

    # -- información general --
    @app.get("/api/info")
    def info() -> dict[str, Any]:
        from .ai.detection import yolo_available
        from .ai.volleynet import onnx_available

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
            "voleibol": onnx_available(),
            "ffmpeg": ffmpeg_exe() is not None,
        }

    @app.get("/api/network")
    def network() -> dict[str, Any]:
        url = f"http://{lan_ip()}:{app.state.port}/?acceso={access_token()}"
        qr = None
        if app.state.lan:
            try:
                import io

                import qrcode
                import qrcode.image.svg

                buf = io.BytesIO()
                qrcode.make(url, image_factory=qrcode.image.svg.SvgPathImage, box_size=12, border=2).save(buf)
                qr = buf.getvalue().decode()
            except Exception:
                qr = None
        return {"lan": app.state.lan, "url": url if app.state.lan else None, "qr_svg": qr}

    @app.post("/api/network/regenerate")
    def regenerate_token(request: Request) -> dict[str, Any]:
        if (request.client.host if request.client else "") not in LOCAL_HOSTS:
            raise HTTPException(403, "Solo desde el ordenador")
        db.run("DELETE FROM settings WHERE key = 'lan_token'")
        return network()

    @app.post("/api/demo")
    def demo() -> dict[str, Any]:
        from .demo import create_demo

        return create_demo(db)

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
    def season(team_id: int, ia: bool = True) -> dict[str, Any]:
        try:
            return report_mod.season_data(db, team_id, include_ai=ia)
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
        mid = db.insert("matches", match_values(body))
        return match_out(match_or_404(mid))

    @app.get("/api/matches/{match_id}")
    def get_match(match_id: int) -> dict[str, Any]:
        m = match_out(match_or_404(match_id))
        m["team"] = db.one("SELECT * FROM teams WHERE id = ?", (m["team_id"],))
        m["players"] = db.all("SELECT * FROM players WHERE team_id = ? ORDER BY number", (m["team_id"],))
        lus = db.all("SELECT * FROM lineups WHERE match_id = ? ORDER BY set_number", (match_id,))
        m["lineups"] = [{**lu, "positions": loads(lu["positions"])} for lu in lus]
        m["substitutions"] = db.all("SELECT * FROM substitutions WHERE match_id = ? ORDER BY t, id", (match_id,))
        m["sub_prompts"] = db.all(
            "SELECT * FROM sub_prompts WHERE match_id = ? AND status = 'pending' ORDER BY t", (match_id,)
        )
        return m

    @app.put("/api/matches/{match_id}")
    def patch_match(match_id: int, body: MatchPatch) -> dict[str, Any]:
        match_or_404(match_id)
        db.update("matches", match_id, match_values(body))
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

    @app.post("/api/matches/{match_id}/video-url")
    def download_video_url(match_id: int, body: VideoUrlIn) -> dict[str, Any]:
        """Descarga el vídeo de un enlace (YouTube u otra web) en segundo plano."""
        from .download import download_video, valid_url

        match_or_404(match_id)
        url = body.url.strip()
        if not valid_url(url):
            raise HTTPException(400, "Pega un enlace que empiece por https://")
        stem = f"partido-{match_id}-{int(time.time())}"

        def task(progress):
            path = download_video(url, base / "videos", stem, progress)
            attach_video_meta(match_id, path, f"videos/{path.name}")
            return "Vídeo descargado"

        return {"job_id": jobs.submit(match_id, "download", task)}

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
            "INSERT INTO lineups (match_id, set_number, positions, serving_first, libero) VALUES (?, ?, ?, ?, ?)"
            " ON CONFLICT(match_id, set_number) DO UPDATE SET positions = excluded.positions,"
            " serving_first = excluded.serving_first, libero = excluded.libero",
            (match_id, set_number, dumps(body.positions), body.serving_first, body.libero),
        )
        return get_match(match_id)

    # -- tramo del partido y marcador visible --
    @app.put("/api/matches/{match_id}/bounds")
    def set_bounds(match_id: int, body: BoundsIn) -> dict[str, Any]:
        """Inicio y final del partido en el vídeo: la IA no analiza lo de fuera (calentamiento, etc.)."""
        match_or_404(match_id)
        if body.start is not None and body.end is not None and body.end <= body.start:
            raise HTTPException(400, "El final tiene que ser después del inicio")
        db.run("UPDATE matches SET match_start = ?, match_end = ? WHERE id = ?", (body.start, body.end, match_id))
        return get_match(match_id)

    @app.put("/api/matches/{match_id}/scoreboard")
    def set_scoreboard(match_id: int, body: ScoreboardIn) -> dict[str, Any]:
        match_or_404(match_id)
        roi = None
        if body.roi is not None:
            x0, y0, x1, y1 = (min(max(v, 0.0), 1.0) for v in body.roi)
            x0, x1, y0, y1 = min(x0, x1), max(x0, x1), min(y0, y1), max(y0, y1)
            if x1 - x0 < 0.01 or y1 - y0 < 0.01:
                raise HTTPException(400, "El recuadro es demasiado pequeño")
            roi = dumps([round(v, 4) for v in (x0, y0, x1, y1)])
        db.run("UPDATE matches SET scoreboard_roi = ? WHERE id = ?", (roi, match_id))
        return get_match(match_id)

    # -- cambios de jugadores --
    @app.post("/api/matches/{match_id}/substitutions")
    def add_substitution(match_id: int, body: SubstitutionIn) -> dict[str, Any]:
        m = match_or_404(match_id)
        if body.player_in == body.player_out:
            raise HTTPException(400, "Elige dos jugadores distintos")
        mine = {r["id"] for r in db.all("SELECT id FROM players WHERE team_id = ?", (m["team_id"],))}
        if body.player_in not in mine or body.player_out not in mine:
            raise HTTPException(400, "Los dos jugadores tienen que ser de la plantilla")
        t = live_now(m) if body.live else body.t
        set_number = body.set_number or set_for(m, t)
        lu = db.one("SELECT positions FROM lineups WHERE match_id = ? AND set_number = ?", (match_id, set_number))
        if lu:
            subs = db.all("SELECT * FROM substitutions WHERE match_id = ?", (match_id,))
            on_court = positions_at(loads(lu["positions"], []), subs, set_number, t)
            if body.player_out not in on_court:
                raise HTTPException(400, "El jugador que sale no está en pista en ese momento")
            if body.player_in in on_court:
                raise HTTPException(400, "El jugador que entra ya está en pista")
        with db.tx() as c:
            c.execute(
                "INSERT INTO substitutions (match_id, set_number, t, player_out, player_in) VALUES (?, ?, ?, ?, ?)",
                (match_id, set_number, round(t, 2), body.player_out, body.player_in),
            )
            if body.prompt_id:
                c.execute("UPDATE sub_prompts SET status = 'answered' WHERE id = ? AND match_id = ?",
                          (body.prompt_id, match_id))
        reattribute(db, match_id, set_number, t)
        return get_match(match_id)

    @app.delete("/api/substitutions/{sub_id}")
    def delete_substitution(sub_id: int) -> dict[str, Any]:
        row = db.one("SELECT * FROM substitutions WHERE id = ?", (sub_id,))
        if not row:
            raise HTTPException(404, "Cambio no encontrado")
        db.run("DELETE FROM substitutions WHERE id = ?", (sub_id,))
        reattribute(db, row["match_id"], row["set_number"], row["t"])
        return get_match(row["match_id"])

    @app.post("/api/sub-prompts/{prompt_id}/dismiss")
    def dismiss_sub_prompt(prompt_id: int) -> dict[str, Any]:
        """«No hubo cambio»: no se vuelve a preguntar por ese momento."""
        row = db.one("SELECT match_id FROM sub_prompts WHERE id = ?", (prompt_id,))
        if not row:
            raise HTTPException(404, "Aviso no encontrado")
        db.run("UPDATE sub_prompts SET status = 'dismissed' WHERE id = ?", (prompt_id,))
        return get_match(row["match_id"])

    # -- acciones --
    @app.get("/api/matches/{match_id}/events")
    def list_events(match_id: int, status: Optional[str] = None) -> list[dict[str, Any]]:
        if status:
            return db.all("SELECT * FROM events WHERE match_id = ? AND status = ? ORDER BY t, id", (match_id, status))
        return db.all("SELECT * FROM events WHERE match_id = ? ORDER BY t, id", (match_id,))

    @app.post("/api/matches/{match_id}/events")
    def create_event(match_id: int, body: EventIn) -> dict[str, Any]:
        m = match_or_404(match_id)
        values = body.model_dump(exclude={"live"})
        if body.live:
            values["t"] = live_now(m)
        if values["set_number"] is None:
            values["set_number"] = set_for(m, values["t"])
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

    # -- modo En directo (sin vídeo, desde el móvil) --
    def live_now(m: dict[str, Any]) -> float:
        if not m.get("live_start"):
            raise HTTPException(400, "Pulsa «Empezar» en el modo En directo")
        return round(max(0.0, time.time() - m["live_start"]), 2)

    @app.post("/api/matches/{match_id}/live/start")
    def live_start(match_id: int) -> dict[str, Any]:
        m = match_or_404(match_id)
        if not m.get("live_start"):
            # si ya hay datos, se continúa a partir del último segundo registrado
            last = db.one(
                "SELECT MAX(x) AS t FROM (SELECT MAX(t) AS x FROM events WHERE match_id = ?"
                " UNION ALL SELECT MAX(end_t) FROM rallies WHERE match_id = ?)",
                (match_id, match_id),
            )
            offset = (last["t"] or 0) + 1 if last else 0
            db.update("matches", match_id, {"live_start": time.time() - offset})
        return {**get_match(match_id), "server_now": time.time()}

    @app.post("/api/matches/{match_id}/live/point")
    def live_point(match_id: int, body: LivePointIn) -> dict[str, Any]:
        m = match_or_404(match_id)
        now = live_now(m)
        prev = db.one("SELECT MAX(end_t) AS t FROM rallies WHERE match_id = ?", (match_id,))
        start = (prev["t"] + 0.01) if prev and prev["t"] is not None else 0.0
        end = round(max(now, start + 0.01), 2)  # los puntos nunca se solapan
        rid = db.insert(
            "rallies",
            {"match_id": match_id, "set_number": set_for(m, now), "start_t": start, "end_t": end, "winner": body.winner},
        )
        return db.one("SELECT * FROM rallies WHERE id = ?", (rid,))

    @app.post("/api/matches/{match_id}/live/undo")
    def live_undo(match_id: int) -> dict[str, Any]:
        match_or_404(match_id)
        ev = db.one("SELECT id, t FROM events WHERE match_id = ? AND status = 'confirmed' ORDER BY t DESC, id DESC LIMIT 1", (match_id,))
        ra = db.one("SELECT id, end_t FROM rallies WHERE match_id = ? AND status = 'confirmed' ORDER BY end_t DESC, id DESC LIMIT 1", (match_id,))
        if ra and (not ev or ra["end_t"] >= ev["t"]):
            db.run("DELETE FROM rallies WHERE id = ?", (ra["id"],))
            return {"undone": "point"}
        if ev:
            db.run("DELETE FROM events WHERE id = ?", (ev["id"],))
            return {"undone": "event"}
        return {"undone": None}

    @app.post("/api/matches/{match_id}/live/next-set")
    def live_next_set(match_id: int) -> dict[str, Any]:
        m = match_or_404(match_id)
        now = live_now(m)
        return set_starts(match_id, SetStartsIn(starts=[*loads(m.get("set_starts"), []), now]))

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
    def match_stats(match_id: int, ia: bool = True) -> dict[str, Any]:
        """Estadísticas del partido. Con ``ia`` (por defecto) cuentan también las acciones de la IA sin revisar."""
        match_or_404(match_id)
        return report_mod.match_data(db, match_id, include_ai=ia)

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
        path = report_mod.export(db, base / "informes", match_id=match_id, include_ai=body.ia)
        return export_response(path, body.publish)

    @app.post("/api/teams/{team_id}/export")
    def export_season(team_id: int, body: ExportIn = ExportIn()) -> dict[str, Any]:
        try:
            path = report_mod.export(db, base / "informes", team_id=team_id, include_ai=body.ia)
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

            from .ai.substitutions import find_candidates, save_candidates

            t0 = time.time()
            res = analyse_match(db, match_id, path, quality=body.quality, use_yolo=body.use_yolo,
                                progress=lambda p, msg: progress(p * 0.92, msg))
            found = find_candidates(db, match_id, path, use_yolo=body.use_yolo,
                                    progress=lambda p, msg: progress(0.92 + 0.08 * p, msg))
            n_subs = save_candidates(db, match_id, found)
            secs = time.time() - t0
            subs_msg = f" Ha visto {n_subs} posible{'s' if n_subs != 1 else ''} cambio{'s' if n_subs != 1 else ''}: dinos quién entra." if n_subs else ""
            return (
                f"Listo en {int(secs // 60)} min {int(secs % 60)} s: {res.rallies} rallies y {res.events} acciones"
                f"{f', {res.players} con jugador' if res.players else ''} (detector: {res.detector}). "
                f"Ya cuentan en Estadísticas; revisarlas aquí es opcional y afina los números.{subs_msg}"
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
