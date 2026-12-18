from volleytrack.ai.detection import Detection, FrameDetections
from volleytrack.ai.geometry import Court
from volleytrack.ai.substitutions import detect_in_gap, gaps_between, save_candidates

from .test_api import client, setup_match  # noqa: F401

# Cámara cenital: la imagen es el propio campo con un margen alrededor.
CORNERS = [[0.25, 0.1], [0.75, 0.1], [0.75, 0.9], [0.25, 0.9]]


def person(u, v):
    """Persona con los pies en el punto (u, v) del campo."""
    x, y = 0.25 + 0.5 * u, 0.1 + 0.8 * v
    return Detection(x=x, y=y - 0.03, w=0.02, h=0.06, conf=0.9)


def frame(t, *people):
    return FrameDetections(t=t, people=list(people))


ON_COURT = [person(0.2, 0.6), person(0.5, 0.6), person(0.8, 0.6), person(0.5, 0.9)]


def test_two_people_in_the_sub_zone_is_a_substitution():
    court = Court(CORNERS)
    frames = [frame(t, *ON_COURT, person(-0.08, 0.58), person(-0.06, 0.62)) for t in (10, 11, 12)]
    hit = detect_in_gap(frames, court)
    assert hit and 10 <= hit[0] <= 12 and hit[1] > 0.4


def test_timeout_or_empty_band_is_not():
    court = Court(CORNERS)
    alone = [frame(t, *ON_COURT, person(-0.08, 0.58)) for t in (10, 11, 12)]
    assert detect_in_gap(alone, court) is None
    # tiempo muerto: todos fuera del campo, junto a la banda
    timeout = [frame(t, person(-0.08, 0.58), person(-0.06, 0.62), person(-0.1, 0.6)) for t in (10, 11, 12)]
    assert detect_in_gap(timeout, court) is None
    # en el campo rival no cuenta
    rival = [frame(t, *ON_COURT, person(-0.08, 0.38), person(-0.06, 0.4)) for t in (10, 11, 12)]
    assert detect_in_gap(rival, court) is None
    assert detect_in_gap(alone, Court(None)) is None


def test_gaps_only_inside_a_set():
    rallies = [
        {"set_number": 1, "start_t": 0, "end_t": 10},
        {"set_number": 1, "start_t": 13, "end_t": 20},  # parada corta
        {"set_number": 1, "start_t": 40, "end_t": 50},
        {"set_number": 2, "start_t": 200, "end_t": 210},  # entre sets no
    ]
    assert gaps_between(rallies) == [(1, 20, 40)]


def test_ask_who_comes_in_and_update_rotation(client):
    team, ids, match = setup_match(client)
    mid = match["id"]
    sub = client.post(f"/api/teams/{team['id']}/players", json={"number": 20, "name": "Suplente"}).json()["id"]
    order = [ids[n] for n in (1, 4, 7, 9, 11, 13)]
    client.put(f"/api/matches/{mid}/lineups/1", json={"positions": order, "serving_first": "A"})
    db = client.app_state.db
    # Rallies y acciones de la IA sin revisar: sacamos siempre y ganamos (no rotamos).
    for k, t in enumerate((0, 30, 60)):
        db.insert("rallies", {"match_id": mid, "set_number": 1, "start_t": t, "end_t": t + 8, "source": "ai",
                              "status": "suggested", "winner": "A"})
        db.insert("events", {"match_id": mid, "set_number": 1, "t": t + 1, "team": "A", "skill": "S", "grade": "#",
                             "player_id": ids[1], "source": "ai", "status": "suggested", "confidence": 0.9})
    # Una acción revisada a mano no se toca.
    manual = db.insert("events", {"match_id": mid, "set_number": 1, "t": 62, "team": "A", "skill": "A", "grade": "!",
                                  "source": "manual", "status": "confirmed"})

    assert save_candidates(db, mid, [{"set_number": 1, "t": 20.0, "confidence": 0.6}]) == 1
    m = client.get(f"/api/matches/{mid}").json()
    assert [p["t"] for p in m["sub_prompts"]] == [20.0]
    pid = m["sub_prompts"][0]["id"]

    # Quien sale tiene que estar en pista y quien entra, no.
    bad = client.post(f"/api/matches/{mid}/substitutions", json={"t": 20, "player_out": sub, "player_in": ids[1]})
    assert bad.status_code == 400
    m = client.post(f"/api/matches/{mid}/substitutions",
                    json={"t": 20, "player_out": ids[1], "player_in": sub, "prompt_id": pid}).json()
    assert m["sub_prompts"] == [] and m["substitutions"][0]["player_in"] == sub

    evs = client.get(f"/api/matches/{mid}/events").json()
    serves = {e["t"]: e["player_id"] for e in evs if e["skill"] == "S"}
    assert serves == {1: ids[1], 31: sub, 61: sub}  # desde el cambio saca el suplente
    assert next(e for e in evs if e["id"] == manual)["player_id"] is None
    rallies = client.get(f"/api/matches/{mid}/stats").json()["stats"]["rallies"]
    assert [r["server"] for r in rallies] == ["#1 J1", "#20 Suplente", "#20 Suplente"]

    # Un análisis nuevo no vuelve a preguntar por el mismo momento.
    assert save_candidates(db, mid, [{"set_number": 1, "t": 21.0, "confidence": 0.6}]) == 0

    # Borrar el cambio devuelve el saque al titular.
    client.delete(f"/api/substitutions/{m['substitutions'][0]['id']}")
    evs = client.get(f"/api/matches/{mid}/events").json()
    assert {e["t"]: e["player_id"] for e in evs if e["skill"] == "S"} == {1: ids[1], 31: ids[1], 61: ids[1]}


def test_dismiss_prompt(client):
    team, ids, match = setup_match(client)
    mid = match["id"]
    db = client.app_state.db
    save_candidates(db, mid, [{"set_number": 1, "t": 50.0, "confidence": 0.3}])
    pid = client.get(f"/api/matches/{mid}").json()["sub_prompts"][0]["id"]
    assert client.post(f"/api/sub-prompts/{pid}/dismiss").json()["sub_prompts"] == []
    assert save_candidates(db, mid, [{"set_number": 1, "t": 52.0, "confidence": 0.3}]) == 0
