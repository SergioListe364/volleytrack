from volleytrack.stats import analyse, build_rallies, reception_zone, summarise_skills, terminal_winner


def ev(t, team, skill, grade, player=None, set_number=1, **kw):
    return {"id": int(t * 10), "t": t, "team": team, "skill": skill, "grade": grade, "player_id": player,
            "set_number": set_number, "status": "confirmed", **kw}


PLAYERS = [{"id": i, "number": n, "name": f"J{n}", "position": ""} for i, n in enumerate([1, 4, 7, 9, 11, 13], start=1)]
LINEUP = [{"set_number": 1, "positions": [1, 2, 3, 4, 5, 6], "serving_first": "A"}]


def test_terminal_rules():
    assert terminal_winner(ev(1, "A", "A", "#")) == "A"
    assert terminal_winner(ev(1, "A", "S", "=")) == "B"
    assert terminal_winner(ev(1, "B", "A", "/")) == "A"
    assert terminal_winner(ev(1, "A", "R", "+")) is None
    assert terminal_winner(ev(1, "A", "E", "#")) is None  # colocación perfecta no es punto


def test_implicit_rallies_split_on_serve_and_keep_block_after_blocked_attack():
    events = [
        ev(1, "A", "S", "!"), ev(2, "B", "R", "+"), ev(3, "B", "A", "/"), ev(3.5, "A", "B", "#"),
        ev(20, "A", "S", "="),
    ]
    rallies = build_rallies([], events)
    assert len(rallies) == 2
    assert len(rallies[0].events) == 4


def test_score_rotation_and_phases():
    events = [
        ev(1, "A", "S", "!", 1), ev(2, "B", "R", "+"), ev(3, "B", "A", "#"),         # B gana (break perdido)
        ev(20, "B", "S", "!"), ev(21, "A", "R", "#", 2), ev(22, "A", "A", "#", 4),     # A side-out -> rota
        ev(40, "A", "S", "#", 2),                                                     # ace de P2 en rotación 2
        ev(60, "A", "S", "=", 2),                                                     # error de saque
    ]
    st = analyse(events=events, players=PLAYERS, lineups=LINEUP)
    rs = st["rallies"]
    assert [(r["score_a"], r["score_b"]) for r in rs] == [(0, 1), (1, 1), (2, 1), (2, 2)]
    assert [r["phase"] for r in rs] == ["break", "sideout", "break", "break"]
    assert [r["rotation"] for r in rs] == [1, 1, 2, 2]
    assert rs[2]["server"] == "#4 J4"
    assert rs[2]["point_kind"] == "ace"
    assert st["phases"]["sideout"] == {"rallies": 1, "won": 1, "pct": 100.0}
    assert st["phases"]["break"]["won"] == 1 and st["phases"]["break"]["rallies"] == 3
    rot2 = st["rotations"][1]
    assert rot2["break_rallies"] == 2 and rot2["break_won"] == 1


def test_manual_winner_override_with_explicit_rally():
    events = [ev(1, "A", "S", "!"), ev(2, "B", "R", "!"), ev(3, "B", "A", "!")]
    rallies = [{"id": 1, "set_number": 1, "start_t": 0.5, "end_t": 6, "winner": "A", "status": "confirmed"}]
    st = analyse(events=events, rallies=rallies)
    assert st["rallies"][0]["winner"] == "A"
    assert st["sets"][0]["score_a"] == 1


def test_suggested_events_do_not_count():
    events = [ev(1, "A", "S", "#")]
    events.append({**ev(5, "A", "A", "#"), "status": "suggested"})
    st = analyse(events=events)
    assert st["totals"]["events"] == 1
    assert st["totals"]["pending_suggestions"] == 1
    assert st["teams"]["A"]["attack"]["total"] == 0


def test_summary_formulas():
    s = summarise_skills({"A": {"#": 5, "=": 1, "/": 1, "!": 3}, "R": {"#": 2, "+": 1, "=": 1}, "S": {"#": 1, "=": 2, "!": 7}})
    assert s["attack"]["efficiency"] == 30.0
    assert s["attack"]["kill_pct"] == 50.0
    assert s["reception"]["positive_pct"] == 75.0
    assert s["reception"]["average"] == 2.0
    assert s["serve"]["efficiency"] == -10.0
    assert s["points"] == 6 and s["errors"] == 5


def test_zones():
    # nuestro campo, junto a la red a la izquierda = zona 4; fondo derecha = 1
    assert reception_zone(0.1, 0.55, "A") == 4
    assert reception_zone(0.9, 0.98, "A") == 1
    # campo rival visto desde su lado: su fondo derecha es nuestra arriba-izquierda
    assert reception_zone(0.1, 0.02, "B") == 1
    assert reception_zone(0.5, 0.3, "B") == 8


def test_sets_finish():
    events = []
    t = 0
    for _ in range(25):
        t += 10
        events.append(ev(t, "A", "S", "#"))
    st = analyse(events=events)
    assert st["sets"][0]["finished"] and st["sets_won"]["A"] == 1
