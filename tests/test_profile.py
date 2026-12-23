from volleytrack.ai.players import attribute_players
from volleytrack.ai.profile import Profile, grade_context


def test_profile_learns_who_receives_and_grades():
    players = [{"id": i, "position": "Colocador/a" if i == 1 else "Central" if i in (3, 6) else "Receptor/a"} for i in range(1, 7)]
    players.append({"id": 9, "position": "Líbero"})
    by_id = {p["id"]: p for p in players}
    prof = Profile()
    on_court = [1, 2, 3, 4, 5, 6]  # colocador en P1
    for _ in range(12):  # en esta rotación siempre recibe el líbero, y bien
        acts = [{"team": "B", "skill": "S", "grade": "!"}, {"team": "A", "skill": "R", "grade": "#", "player_id": 9},
                {"team": "A", "skill": "E", "grade": "+", "player_id": 1}]
        prof.add_rally(acts, True, on_court, by_id)
    assert prof.slot_probs("R", 1)["L"] > 0.8
    acts = [{"team": "B", "skill": "S", "grade": "!", "t": 1.0}, {"team": "A", "skill": "R", "grade": "!", "t": 2.0, "x0": 0.2, "y0": 0.9},
            {"team": "A", "skill": "E", "grade": "!", "t": 3.0}]
    lineups = {1: {"positions": on_court, "serving_first": "B"}}
    attribute_players([(1, acts)], lineups, players, [], None, prof)
    assert acts[1]["player_id"] == 9
    assert prof.best_grade(grade_context(acts, 1, True)) == "#"
