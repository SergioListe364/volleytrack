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
    # rally 2: seguimos en rotación 0 (recibimos). P5 = 5, colocador = 1; el ataque por 4 lo hace
    # el receptor delantero (2), que tras el cambio juega en 4 aunque su posición de rotación sea P2
    assert r2[1]["player_id"] == 5 and r2[2]["player_id"] == 1 and r2[3]["player_id"] == 2
    assert r3[0]["player_id"] == 2
    assert all("player_id" not in a for a in r1[1:])  # al rival no se le asigna


def test_no_lineup_no_players():
    r = [act("A", "S")]
    assert attribute_players([(1, r)], {}, PLAYERS) == 0


def test_rally_winner():
    assert rally_winner([act("A", "A", "#")]) == "A"
    assert rally_winner([act("A", "A", "=")]) == "B"
    assert rally_winner([]) is None


def test_substitution_takes_the_slot():
    from volleytrack.stats import positions_at

    subs = [{"set_number": 1, "t": 10.0, "player_out": 2, "player_in": 7}]
    assert positions_at([1, 2, 3, 4, 5, 6], subs, 1, 5.0) == [1, 2, 3, 4, 5, 6]
    assert positions_at([1, 2, 3, 4, 5, 6], subs, 1, 12.0) == [1, 7, 3, 4, 5, 6]
    assert positions_at([1, 2, 3, 4, 5, 6], subs, 2, 12.0) == [1, 2, 3, 4, 5, 6]


def test_reconcile_winners_uses_next_serve():
    from volleytrack.ai.players import reconcile_winners

    r1 = [act("A", "S"), act("B", "R"), act("B", "E"), act("B", "A")]  # sin bote claro
    r2 = [act("B", "S")]  # saca B: B ganó el rally 1
    r3 = [act("A", "S"), act("B", "R")]
    r4 = [act("A", "S")]  # saca A: el último toque (recepción de B) fue error y el saque, ace
    assert reconcile_winners([(1, r1), (1, r2), (1, r3), (1, r4)]) == 3
    assert r1[-1]["grade"] == "#" and rally_winner(r1) == "B"
    assert r2[0]["grade"] == "="  # saque fallado: luego saca A
    assert r3[-1]["grade"] == "=" and r3[0]["grade"] == "#" and rally_winner(r3) == "A"


def test_libero_of_the_set():
    players = PLAYERS + [{"id": 8, "position": "Líbero"}, {"id": 9, "position": "Líbero"}]
    lineups = {1: {**LINEUP[1], "serving_first": "B"}, 2: {**LINEUP[1], "serving_first": "B", "libero": 9}}
    got = []
    for s in (1, 2):
        r = [act("B", "S"), act("A", "R", x=0.3, y=0.9)]
        attribute_players([(s, r)], lineups, players)
        got.append(r[1].get("player_id"))
    assert got == [8, 9]  # la recepción es del líbero; en el set 2 juega el otro


def test_player_confidence_is_kept_apart():
    r = [act("B", "S"), act("A", "R", x=0.1, y=0.95), act("A", "E", x=0.6, y=0.55)]
    attribute_players([(1, r)], LINEUP, PLAYERS)
    for a in r[1:]:
        assert 0 < a["player_confidence"] <= 1
        assert a["confidence"] <= 0.6  # la del toque no sube
    assert "player_confidence" not in r[0]
