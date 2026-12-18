from volleytrack.ai.players import attribute_players, position_at, rally_winner, slot_for

PLAYERS = [
    {"id": 1, "position": "Colocador/a"}, {"id": 2, "position": "Receptor/a"}, {"id": 3, "position": "Central"},
    {"id": 4, "position": "Opuesto/a"}, {"id": 5, "position": "Receptor/a"}, {"id": 6, "position": "Central"},
]
LINEUP = {1: {"positions": [1, 2, 3, 4, 5, 6], "serving_first": "A"}}


def act(team, skill, grade="!", x=None, y=None):
    return {"team": team, "skill": skill, "grade": grade, "x0": x, "y0": y, "confidence": 0.6}


def test_slots_and_rotation():
    assert slot_for(0.1, 0.55) == 4 and slot_for(0.5, 0.55) == 3 and slot_for(0.9, 0.55) == 2
    assert slot_for(0.1, 0.95) == 5 and slot_for(0.5, 0.95) == 6 and slot_for(0.9, 0.95) == 1
    assert slot_for(0.5, 0.3) is None  # campo rival
    assert position_at([1, 2, 3, 4, 5, 6], 0, 1) == 1
    assert position_at([1, 2, 3, 4, 5, 6], 1, 1) == 2  # tras rotar saca quien estaba en P2


def test_attribute_players_follows_rotation():
    r1 = [act("A", "S"), act("B", "R"), act("B", "E"), act("B", "A", "#")]  # perdemos el saque
    r2 = [act("B", "S"), act("A", "R", x=0.1, y=0.95), act("A", "E", x=0.6, y=0.55), act("A", "A", "#", x=0.1, y=0.56)]
    r3 = [act("A", "S", "#")]  # side-out ganado: rotamos, saca el de P2
    n = attribute_players([(1, r1), (1, r2), (1, r3)], LINEUP, PLAYERS)
    assert n == 5
    assert r1[0]["player_id"] == 1
    # rally 2: seguimos en rotación 0 (recibimos). P5 = 5, colocador = 1, P4 = 4
    assert r2[1]["player_id"] == 5 and r2[2]["player_id"] == 1 and r2[3]["player_id"] == 4
    assert r3[0]["player_id"] == 2
    assert all("player_id" not in a for a in r1[1:])  # al rival no se le asigna


def test_no_lineup_no_players():
    r = [act("A", "S")]
    assert attribute_players([(1, r)], {}, PLAYERS) == 0


def test_rally_winner():
    assert rally_winner([act("A", "A", "#")]) == "A"
    assert rally_winner([act("A", "A", "=")]) == "B"
    assert rally_winner([]) is None
