import pytest
from fastapi.testclient import TestClient

from volleytrack.app import create_app

from .synthetic import CORNERS, RALLIES, make_video


@pytest.fixture()
def client(tmp_path):
    app = create_app(tmp_path / "datos")
    with TestClient(app) as c:
        c.app_state = app.state
        yield c


def setup_match(client):
    team = client.post("/api/teams", json={"name": "Mi Club", "color": "#257de0"}).json()
    ids = {}
    for n in (1, 4, 7, 9, 11, 13):
        ids[n] = client.post(f"/api/teams/{team['id']}/players", json={"number": n, "name": f"J{n}"}).json()["id"]
    match = client.post("/api/matches", json={"team_id": team["id"], "opponent": "Rival <b>FC</b>"}).json()
    return team, ids, match


def test_full_manual_flow_and_export(client, tmp_path):
    team, ids, match = setup_match(client)
    mid = match["id"]
    assert client.post(f"/api/teams/{team['id']}/players", json={"number": 7}).status_code == 409
    assert client.post("/api/teams", json={"name": "X", "color": "red;x"}).status_code == 422
    client.put(f"/api/matches/{mid}/lineups/1", json={"positions": [ids[n] for n in (1, 4, 7, 9, 11, 13)], "serving_first": "A"})

    def add(t, team_, skill, grade, n=None, **kw):
        r = client.post(f"/api/matches/{mid}/events", json={"t": t, "team": team_, "skill": skill, "grade": grade,
                                                            "player_id": ids.get(n), **kw})
        assert r.status_code == 200, r.text
        return r.json()

    add(1, "A", "S", "!", 1)
    add(2, "B", "R", "+")
    last = add(3, "B", "A", "#")
    add(20, "B", "S", "!")
    add(21, "A", "R", "#", 4)
    add(22, "A", "E", "#", 1)
    add(23, "A", "A", "#", 9, x1=0.3, y1=0.2)
    add(40, "A", "S", "=", 4)
    client.put(f"/api/events/{last['id']}", json={"grade": "="})  # corrección: fue error del rival

    data = client.get(f"/api/matches/{mid}/stats").json()
    st = data["stats"]
    assert (st["sets"][0]["score_a"], st["sets"][0]["score_b"]) == (2, 1)
    j9 = next(p for p in st["players"] if p["number"] == 9)
    assert j9["attack"]["kills"] == 1
    assert st["heat"]["A"]["A"]["points"][0]["x"] == 0.3

    # set 2 empieza en t=30: la acción de t=40 pasa al set 2
    client.put(f"/api/matches/{mid}/set-starts", json={"starts": [30]})
    evs = client.get(f"/api/matches/{mid}/events").json()
    assert [e["set_number"] for e in evs][-1] == 2

    res = client.post(f"/api/matches/{mid}/export", json={}).json()
    html = client.get(res["url"]).text
    assert "VolleyReport.render" in html and "window.VT_DATA" in html
    assert "<b>FC</b>" not in html.split("window.VT_DATA")[0]  # el título va escapado

    season = client.get(f"/api/teams/{team['id']}/season").json()
    assert season["matches"][0]["sets_won"] == {"A": 0, "B": 0}
    assert client.post(f"/api/teams/{team['id']}/export", json={}).status_code == 200

    # el frontal se sirve
    assert "VolleyTrack" in client.get("/").text
    assert client.get("/js/match.js").status_code == 200


def test_demo_megatoxo(client):
    out = client.post("/api/demo").json()
    tid = out["team_id"]
    assert client.post("/api/demo").json()["team_id"] == tid  # no se duplica
    players = client.get(f"/api/teams/{tid}/players").json()
    assert len(players) == 17
    assert {p["position"] for p in players} == {"Colocador/a", "Receptor/a", "Opuesto/a", "Líbero", "Central"}
    matches = client.get("/api/matches", params={"team_id": tid}).json()
    assert len(matches) == 14
    played = [m for m in matches if m["result_sets"]]
    assert len(played) == 6
    assert sum(m["result_sets"]["A"] > m["result_sets"]["B"] for m in played) == 4
    # puntos a favor y en contra, como en la clasificación oficial
    assert sum(a for m in played for a, _ in m["result"]) == 461
    assert sum(b for m in played for _, b in m["result"]) == 407
    last = client.get(f"/api/matches/{out['match_id']}").json()
    assert last["opponent"] == "CS Motor Riveira B" and last["result_sets"] == {"A": 3, "B": 1}

    season = client.get(f"/api/teams/{tid}/season").json()
    assert len(season["matches"]) == 6 and len(season["upcoming"]) == 8
    assert season["matches"][0]["sets_won"] == {"A": 3, "B": 1}
    assert season["matches"][0]["attack_eff"] is None
    assert client.post(f"/api/teams/{tid}/export", json={"publish": False}).status_code == 200


def test_official_result_edit(client):
    team, ids, match = setup_match(client)
    mid = match["id"]
    r = client.put(f"/api/matches/{mid}", json={"result": [[25, 20], [18, 25], [25, 22], [25, 19]], "home": False, "venue": "Pabellón"})
    assert r.status_code == 200, r.text
    assert r.json()["result_sets"] == {"A": 3, "B": 1} and r.json()["home"] is False
    assert client.put(f"/api/matches/{mid}", json={"result": [[25, 20]] * 6}).status_code == 422
    r = client.put(f"/api/matches/{mid}", json={"result": []})
    assert r.json()["result"] == [] and r.json()["result_sets"] is None


def test_ai_pipeline_on_synthetic_video(client, tmp_path):
    team, ids, match = setup_match(client)
    mid = match["id"]
    video = make_video(tmp_path / "sintetico.mp4")
    r = client.post(f"/api/matches/{mid}/video-path", json={"path": str(video)})
    assert r.status_code == 200, r.text
    assert r.json()["video_duration"] == pytest.approx(56, abs=0.5)
    assert client.get(f"/api/matches/{mid}/video").status_code == 200
    client.put(f"/api/matches/{mid}/calibration", json={"corners": CORNERS})
    client.put(f"/api/matches/{mid}/lineups/1", json={"positions": [ids[n] for n in (1, 4, 7, 9, 11, 13)], "serving_first": "A"})

    job_id = client.post(f"/api/matches/{mid}/analyze", json={"quality": "rapida", "use_yolo": False}).json()["job_id"]
    job = client.app_state.jobs.wait(job_id, timeout=300)
    assert job["status"] == "done", job["message"]

    rallies = client.get(f"/api/matches/{mid}/rallies").json()
    assert len(rallies) == len(RALLIES)
    for r, (a, b) in zip(rallies, RALLIES):
        assert r["status"] == "suggested"
        assert abs(r["start_t"] - a) < 2.5 and abs(r["end_t"] - b) < 2.5

    sugg = client.get(f"/api/matches/{mid}/events?status=suggested").json()
    assert not [e for e in sugg if e["team"] == "A" and e["skill"] == "B"]  # nuestros bloqueos los apunta el entrenador
    assert sugg, "la IA debería proponer acciones en el vídeo sintético"
    # con la alineación puesta, la IA asigna jugador a las acciones de nuestro equipo
    ours = [e for e in sugg if e["team"] == "A"]
    assert ours and any(e["player_id"] in ids.values() for e in ours)

    # estadísticas: por defecto salen ya con lo que propone la IA; «solo revisadas» las excluye
    st = client.get(f"/api/matches/{mid}/stats").json()["stats"]
    assert st["totals"]["events"] == len(sugg) and st["totals"]["ai_included"] == len(sugg)
    assert sum(s["score_a"] + s["score_b"] for s in st["sets"]) == len(RALLIES)
    st = client.get(f"/api/matches/{mid}/stats", params={"ia": False}).json()["stats"]
    assert st["totals"]["events"] == 0
    if sugg:
        client.post(f"/api/matches/{mid}/events/bulk", json={"action": "confirm", "all_suggested": True})
        st = client.get(f"/api/matches/{mid}/stats").json()["stats"]
        assert st["totals"]["events"] == len(sugg)

    # clips de vídeo con ffmpeg
    ev = client.post(f"/api/matches/{mid}/events", json={"t": 8, "team": "A", "skill": "A", "grade": "#"}).json()
    job_id = client.post(f"/api/matches/{mid}/clips", json={"event_ids": [ev["id"]], "name": "ataques"}).json()["job_id"]
    job = client.app_state.jobs.wait(job_id, timeout=120)
    assert job["status"] == "done", job["message"]
    assert client.get(job["message"]).status_code == 200


def test_live_mode(client):
    team, ids, match = setup_match(client)
    mid = match["id"]
    assert client.post(f"/api/matches/{mid}/events", json={"live": True, "team": "A", "skill": "S", "grade": "!"}).status_code == 400
    client.post(f"/api/matches/{mid}/live/start")
    client.post(f"/api/matches/{mid}/events", json={"live": True, "team": "A", "player_id": ids[9], "skill": "A", "grade": "#"})
    client.post(f"/api/matches/{mid}/live/point", json={"winner": "A"})
    client.post(f"/api/matches/{mid}/live/point", json={"winner": "B"})
    st = client.get(f"/api/matches/{mid}/stats").json()["stats"]
    assert (st["sets"][0]["score_a"], st["sets"][0]["score_b"]) == (1, 1)
    assert st["players"][0]["attack"]["kills"] == 1
    assert client.post(f"/api/matches/{mid}/live/undo").json()["undone"] == "point"
    client.post(f"/api/matches/{mid}/live/next-set")
    client.post(f"/api/matches/{mid}/live/point", json={"winner": "B"})
    st = client.get(f"/api/matches/{mid}/stats").json()["stats"]
    assert [(s["set"], s["score_a"], s["score_b"]) for s in st["sets"]] == [(1, 1, 0), (2, 0, 1)]


def test_video_from_link(client, tmp_path, monkeypatch):
    """Descarga desde un enlace con yt-dlp (aquí un servidor local en vez de YouTube)."""
    import functools
    import http.server
    import threading

    import volleytrack.download as dl

    monkeypatch.setattr(dl, "update_ytdlp", lambda: False)  # sin red en las pruebas
    served = tmp_path / "web"
    served.mkdir()
    make_video(served / "partido.mp4")
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(served))
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        team, ids, match = setup_match(client)
        mid = match["id"]
        assert client.post(f"/api/matches/{mid}/video-url", json={"url": "no es un enlace"}).status_code == 400

        url = f"http://127.0.0.1:{srv.server_port}/partido.mp4"
        job_id = client.post(f"/api/matches/{mid}/video-url", json={"url": url}).json()["job_id"]
        job = client.app_state.jobs.wait(job_id, timeout=120)
        assert job["status"] == "done", job["message"]
        m = client.get(f"/api/matches/{mid}").json()
        assert m["has_video"] and m["video_file"].startswith("videos/partido-")
        assert m["video_duration"] == pytest.approx(56, abs=0.5)
        assert client.get(f"/api/matches/{mid}/video").status_code == 200

        bad = client.post(f"/api/matches/{mid}/video-url", json={"url": url + "-no-existe"}).json()["job_id"]
        job = client.app_state.jobs.wait(bad, timeout=120)
        assert job["status"] == "error" and "No se pudo descargar" in job["message"]
    finally:
        srv.shutdown()


def test_substitutions_change_the_server(client):
    team, ids, match = setup_match(client)
    mid = match["id"]
    sub = client.post(f"/api/teams/{team['id']}/players", json={"number": 20, "name": "Suplente"}).json()["id"]
    client.put(f"/api/matches/{mid}/lineups/1", json={"positions": [ids[n] for n in (1, 4, 7, 9, 11, 13)], "serving_first": "A"})
    assert client.post(f"/api/matches/{mid}/substitutions", json={"t": 5, "player_out": ids[1], "player_in": ids[1]}).status_code == 400
    m = client.post(f"/api/matches/{mid}/substitutions", json={"t": 5, "player_out": ids[1], "player_in": sub}).json()
    assert m["substitutions"][0]["player_in"] == sub and m["substitutions"][0]["set_number"] == 1
    client.post(f"/api/matches/{mid}/events", json={"t": 2, "team": "A", "skill": "S", "grade": "#"})
    client.post(f"/api/matches/{mid}/events", json={"t": 20, "team": "A", "skill": "S", "grade": "#"})
    rallies = client.get(f"/api/matches/{mid}/stats").json()["stats"]["rallies"]
    assert rallies[0]["server"] == "#1 J1" and rallies[1]["server"] == "#20 Suplente"
    sid = m["substitutions"][0]["id"]
    assert client.delete(f"/api/substitutions/{sid}").json()["substitutions"] == []


def test_interrupted_jobs_are_marked_on_start(tmp_path):
    data = tmp_path / "d"
    app = create_app(data)
    with TestClient(app) as c:
        team = c.post("/api/teams", json={"name": "T"}).json()
        mid = c.post("/api/matches", json={"team_id": team["id"], "opponent": "R"}).json()["id"]
    db = app.state.db
    stale = db.insert("jobs", {"match_id": mid, "kind": "analyze", "status": "running", "message": "Rally 3 de 90"})
    db.close()
    app2 = create_app(data)
    job = app2.state.db.one("SELECT * FROM jobs WHERE id = ?", (stale,))
    assert job["status"] == "error" and "interrump" in job["message"]
    app2.state.db.close()


def test_choosing_the_player_clears_the_ai_doubt(client):
    team, ids, match = setup_match(client)
    mid = match["id"]
    db = client.app_state.db
    eid = db.insert("events", {"match_id": mid, "t": 3.0, "team": "A", "skill": "R", "grade": "+",
                               "player_id": ids[4], "source": "ai", "status": "suggested",
                               "confidence": 0.7, "player_confidence": 0.3})
    ev = next(e for e in client.get(f"/api/matches/{mid}/events").json() if e["id"] == eid)
    assert ev["player_confidence"] == 0.3
    ev = client.put(f"/api/events/{eid}", json={"player_id": ids[7]}).json()
    assert ev["player_id"] == ids[7] and ev["player_confidence"] is None
