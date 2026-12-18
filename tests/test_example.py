from volleytrack.db import Database
from volleytrack.demo import LEGACY_DEMO_TEAM, TEAM_NAME, ensure_example


def test_ensure_example_replaces_legacy_demo_once(tmp_path):
    db = Database(tmp_path / "v.db")
    old = db.insert("teams", {"name": LEGACY_DEMO_TEAM, "color": "#257de0"})
    db.insert("matches", {"team_id": old, "opponent": "CV Rival (demo)"})
    db.insert("teams", {"name": "Mi equipo", "color": "#257de0"})
    ensure_example(db)
    names = {t["name"] for t in db.all("SELECT name FROM teams")}
    assert names == {TEAM_NAME, "Mi equipo"}
    assert db.one("SELECT COUNT(*) AS n FROM matches WHERE team_id = ?", (old,))["n"] == 0
    # si el usuario borra el ejemplo, no vuelve a aparecer
    db.run("DELETE FROM teams WHERE name = ?", (TEAM_NAME,))
    ensure_example(db)
    assert {t["name"] for t in db.all("SELECT name FROM teams")} == {"Mi equipo"}


def test_ensure_example_renames_old_name(tmp_path):
    db = Database(tmp_path / "v.db")
    ensure_example(db)
    db.run("UPDATE teams SET name = 'CV Megatoxo'")
    ensure_example(db)
    assert [t["name"] for t in db.all("SELECT name FROM teams")] == [TEAM_NAME] == ["CV Megatoxos"]
