"""Informes compartibles: un único archivo HTML que se abre en cualquier móvil.

El informe usa exactamente el mismo código de dibujo (``static/report.js``)
que la pantalla de estadísticas de la app, con los datos incrustados. No
necesita conexión ni servidor: se puede mandar por WhatsApp o correo,
imprimir a PDF desde el navegador o publicar en GitHub Pages.
"""
from __future__ import annotations

import json
import re
import unicodedata
from datetime import datetime
from pathlib import Path
from typing import Any

from . import __version__
from .db import Database, loads
from .stats import analyse, summarise_skills

STATIC = Path(__file__).parent / "static"


def slugify(text: str) -> str:
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    text = re.sub(r"[^a-zA-Z0-9]+", "-", text).strip("-").lower()
    return text or "informe"


def match_data(db: Database, match_id: int, *, include_ai: bool = True) -> dict[str, Any]:
    match = db.one("SELECT * FROM matches WHERE id = ?", (match_id,))
    if not match:
        raise KeyError(match_id)
    team = db.one("SELECT * FROM teams WHERE id = ?", (match["team_id"],))
    players = db.all("SELECT * FROM players WHERE team_id = ? ORDER BY number", (match["team_id"],))
    events = db.all("SELECT * FROM events WHERE match_id = ? ORDER BY t", (match_id,))
    rallies = db.all("SELECT * FROM rallies WHERE match_id = ? ORDER BY start_t", (match_id,))
    lineups = db.all("SELECT * FROM lineups WHERE match_id = ?", (match_id,))
    subs = db.all("SELECT * FROM substitutions WHERE match_id = ? ORDER BY t", (match_id,))
    stats = analyse(events=events, rallies=rallies, players=players, lineups=lineups, include_suggested=include_ai,
                    substitutions=subs)
    presence = db.one("SELECT data FROM tracks WHERE match_id = ? AND kind = 'players'", (match_id,))
    return {
        "kind": "match",
        "version": __version__,
        "generated_at": datetime.now().isoformat(timespec="minutes"),
        "match": {
            "id": match["id"],
            "date": match["date"],
            "opponent": match["opponent"],
            "title": match["title"],
            "has_video": bool(match["video_file"]),
            "result": loads(match["result"], []),
            "venue": match["venue"],
        },
        "team": {"id": team["id"], "name": team["name"], "color": team["color"]},
        "players": players,
        "stats": stats,
        "events": [
            {k: e[k] for k in ("id", "t", "set_number", "team", "player_id", "skill", "grade", "x0", "y0", "x1", "y1")}
            for e in events
            if e["status"] == "confirmed" or (include_ai and e["status"] == "suggested")
        ],
        "presence": loads(presence["data"]) if presence else None,
    }


def season_data(db: Database, team_id: int, *, include_ai: bool = True) -> dict[str, Any]:
    """Acumulado de todos los partidos de un equipo."""
    team = db.one("SELECT * FROM teams WHERE id = ?", (team_id,))
    if not team:
        raise KeyError(team_id)
    players = db.all("SELECT * FROM players WHERE team_id = ? ORDER BY number", (team_id,))
    matches = db.all("SELECT * FROM matches WHERE team_id = ? ORDER BY date", (team_id,))
    per_player: dict[Any, dict[str, dict[str, int]]] = {}
    per_team: dict[str, dict[str, dict[str, int]]] = {"A": {}, "B": {}}
    rows = []
    upcoming = []
    phases = {"sideout": [0, 0], "break": [0, 0]}
    rotations = {r: [0, 0, 0, 0] for r in range(1, 7)}  # so_won, so_total, bp_won, bp_total
    for m in matches:
        result = loads(m.get("result"), [])
        statuses = "('confirmed', 'suggested')" if include_ai else "('confirmed')"
        tagged = bool(db.one(f"SELECT 1 AS x FROM events WHERE match_id = ? AND status IN {statuses} LIMIT 1", (m["id"],)))
        base = {"id": m["id"], "date": m["date"], "opponent": m["opponent"], "title": m["title"],
                "venue": m.get("venue"), "home": None if m.get("home") is None else bool(m["home"])}
        if not result and not tagged:
            upcoming.append(base)
            continue
        d = match_data(db, m["id"], include_ai=include_ai)
        st = d["stats"]
        official = {"A": sum(a > b for a, b in result), "B": sum(b > a for a, b in result)} if result else None
        rows.append(
            {
                **base,
                "result": result,
                "tagged": tagged,
                "sets": st["sets"],
                "sets_won": official or st["sets_won"],
                "attack_eff": st["teams"]["A"]["attack"]["efficiency"] if tagged else None,
                "reception_pos": st["teams"]["A"]["reception"]["positive_pct"] if tagged else None,
                "sideout_pct": st["phases"]["sideout"]["pct"] if tagged else None,
                "break_pct": st["phases"]["break"]["pct"] if tagged else None,
                "points": st["teams"]["A"]["points"] if tagged else None,
                "errors": st["teams"]["A"]["errors"] if tagged else None,
            }
        )
        for p in st["players"]:
            _merge(per_player.setdefault(p["player_id"], {}), p["counts"])
        for t in ("A", "B"):
            _merge(per_team[t], st["teams"][t]["counts"])
        for ph in ("sideout", "break"):
            phases[ph][0] += st["phases"][ph]["won"]
            phases[ph][1] += st["phases"][ph]["rallies"]
        for r in st["rotations"]:
            acc = rotations[r["rotation"]]
            acc[0] += r["sideout_won"]
            acc[1] += r["sideout_rallies"]
            acc[2] += r["break_won"]
            acc[3] += r["break_rallies"]

    by_id = {p["id"]: p for p in players}
    player_rows = []
    for pid, counts in per_player.items():
        p = by_id.get(pid)
        player_rows.append(
            {
                "player_id": pid,
                "number": p["number"] if p else None,
                "name": p["name"] if p else "Sin asignar",
                "position": p["position"] if p else "",
                **summarise_skills(counts),
            }
        )
    player_rows.sort(key=lambda r: (r["number"] is None, r["number"] or 0))

    def pct(a: int, b: int) -> float | None:
        return round(100 * a / b, 1) if b else None

    return {
        "kind": "season",
        "version": __version__,
        "generated_at": datetime.now().isoformat(timespec="minutes"),
        "team": {"id": team["id"], "name": team["name"], "color": team["color"]},
        "players": players,
        "matches": rows,
        "upcoming": upcoming,
        "stats": {
            "players": player_rows,
            "teams": {t: summarise_skills(per_team[t]) for t in ("A", "B")},
            "phases": {ph: {"won": v[0], "rallies": v[1], "pct": pct(v[0], v[1])} for ph, v in phases.items()},
            "rotations": [
                {
                    "rotation": r,
                    "sideout_won": v[0],
                    "sideout_rallies": v[1],
                    "sideout_pct": pct(v[0], v[1]),
                    "break_won": v[2],
                    "break_rallies": v[3],
                    "break_pct": pct(v[2], v[3]),
                }
                for r, v in rotations.items()
            ],
        },
    }


def _merge(dst: dict[str, dict[str, int]], src: dict[str, dict[str, int]]) -> None:
    for skill, grades in src.items():
        d = dst.setdefault(skill, {})
        for g, n in grades.items():
            d[g] = d.get(g, 0) + n


def render_html(data: dict[str, Any], title: str) -> str:
    css = (STATIC / "report.css").read_text(encoding="utf-8")
    js = (STATIC / "report.js").read_text(encoding="utf-8")
    payload = json.dumps(data, ensure_ascii=False).replace("</", "<\\/")
    safe_title = (
        title.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    )
    return f"""<!DOCTYPE html>
<html lang="es">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{safe_title}</title>
<style>{css}</style>
</head>
<body class="vt-standalone">
<main id="report" class="viz-root"></main>
<script>window.VT_DATA = {payload};</script>
<script>{js}</script>
<script>VolleyReport.render(document.getElementById("report"), window.VT_DATA, {{ standalone: true }});</script>
</body>
</html>
"""


def report_title(data: dict[str, Any]) -> str:
    if data["kind"] == "season":
        return f"{data['team']['name']} · Temporada"
    m = data["match"]
    return f"{data['team']['name']} vs {m['opponent']} · {m['date']}"


def export(
    db: Database, out_dir: Path, *, match_id: int | None = None, team_id: int | None = None, include_ai: bool = True
) -> Path:
    if match_id is not None:
        data = match_data(db, match_id, include_ai=include_ai)
    elif team_id is not None:
        data = season_data(db, team_id, include_ai=include_ai)
    else:
        raise ValueError("Indica un partido o un equipo")
    title = report_title(data)
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"{slugify(title)}.html"
    path.write_text(render_html(data, title), encoding="utf-8")
    return path
