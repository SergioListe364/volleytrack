from volleytrack.db import Database


def test_copia_diaria(tmp_path):
    db = Database(tmp_path / "v.db")
    db.insert("teams", {"name": "Megatoxos"})
    copias = tmp_path / "copias"
    copias.mkdir()
    for d in range(1, 13):
        (copias / f"volleytrack-2020-01-{d:02}.db").write_bytes(b"")
    (copias / "mia.db").write_bytes(b"")

    hecha = db.daily_backup(copias)

    copia = Database(hecha)
    assert copia.one("SELECT name FROM teams")["name"] == "Megatoxos"
    copia.close()
    assert len(list(copias.glob("volleytrack-*.db"))) == 10
    assert (copias / "mia.db").exists()  # solo borra las suyas
    assert db.daily_backup(copias) is None  # una al día
    db.close()
