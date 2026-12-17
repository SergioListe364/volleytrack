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


def test_demo(client):
    mid = client.post("/api/demo").json()["match_id"]
    st = client.get(f"/api/matches/{mid}/stats").json()["stats"]
    assert st["sets_won"] == {"A": 3, "B": 1}
    assert len(st["players"]) >= 6


def test_ai_pipeline_on_synthetic_video(client, tmp_path):
    team, ids, match = setup_match(client)
    mid = match["id"]
    video = make_video(tmp_path / "sintetico.mp4")
    r = client.post(f"/api/matches/{mid}/video-path", json={"path": str(video)})
    assert r.status_code == 200, r.text
    assert r.json()["video_duration"] == pytest.approx(56, abs=0.5)
    assert client.get(f"/api/matches/{mid}/video").status_code == 200
    client.put(f"/api/matches/{mid}/calibration", json={"corners": CORNERS})

    job_id = client.post(f"/api/matches/{mid}/analyze", json={"quality": "rapida", "use_yolo": False}).json()["job_id"]
    job = client.app_state.jobs.wait(job_id, timeout=300)
    assert job["status"] == "done", job["message"]

    rallies = client.get(f"/api/matches/{mid}/rallies").json()
    assert len(rallies) == len(RALLIES)
    for r, (a, b) in zip(rallies, RALLIES):
        assert r["status"] == "suggested"
        assert abs(r["start_t"] - a) < 2.5 and abs(r["end_t"] - b) < 2.5

    # las sugerencias no cuentan hasta aceptarlas
    st = client.get(f"/api/matches/{mid}/stats").json()["stats"]
    assert st["totals"]["events"] == 0
    sugg = client.get(f"/api/matches/{mid}/events?status=suggested").json()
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
