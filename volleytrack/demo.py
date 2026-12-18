"""Equipo de ejemplo: CV Megatoxos, sénior masculino (2ª División gallega, temporada 2026/27).

El club figura en la federación como «Club Voleibol Megatoxo»; el equipo usa su nombre, CV Megatoxos.
Calendario y resultados oficiales sacados de la web de la Federación Galega de Voleibol
(voleibolgalicia.com, competición 2ª División · Sénior Masculina, liga regular).
Los partidos no traen acciones etiquetadas: el vídeo se añade después y se analiza en la app.
"""
from __future__ import annotations

from typing import Any

from .db import Database, dumps

TEAM_NAME = "CV Megatoxos"
TEAM_COLOR = "#1f6fd1"
COMPETITION = "2ª División Sénior Masculina"
HOME_VENUE = "Ximnasio Municipal de Valga"

# Plantilla: (dorsal, nombre, posición). Solo la primera posición de cada jugador.
# Los dorsales son provisionales (1-17, por puesto) hasta tener los reales; se cambian en la ficha del equipo.
_POSITIONS = [
    ("Colocador/a", ["Sergio", "Antón"]),
    ("Receptor/a", ["Darío", "Fabio", "Durán", "Manuel"]),
    ("Opuesto/a", ["Martín", "Hector", "Yago", "Brandán"]),
    ("Líbero", ["Daniel", "Saúl", "Gustavo"]),
    ("Central", ["Lois", "Nel", "Samuel", "Anxo"]),
]
ROSTER: list[tuple[int, str, str]] = [
    (number, name, position)
    for number, (position, name) in enumerate(
        ((position, name) for position, names in _POSITIONS for name in names), start=1
    )
]

# (jornada, fecha, rival, en casa, pabellón, sets [[Megatoxos, rival], ...] o None si no se ha jugado)
SCHEDULE: list[tuple[int, str, str, bool, str, list[list[int]] | None]] = [
    (1, "2026-10-17", "CV Pontevedra SM2", False, "Pavillón Multiusos da Xunqueira",
     [[29, 27], [28, 26], [7, 25], [25, 18]]),
    (3, "2026-11-01", "Dompa Volei O Barco", False, "Pabellón Viejo Municipal O Barco",
     [[25, 14], [25, 12], [25, 23]]),
    (4, "2026-11-07", "Narón Volea", True, HOME_VENUE,
     [[18, 25], [20, 25], [23, 25]]),
    (5, "2026-11-14", "CV Noia B", False, "Pavillón Alonso Rodríguez",
     [[25, 8], [25, 14], [25, 8]]),
    (7, "2026-11-28", "Aceites Abril Ourense JM", False, "Polideportivo O Pompeo",
     [[23, 25], [18, 25], [19, 25]]),
    (8, "2026-12-12", "CS Motor Riveira B", True, HOME_VENUE,
     [[29, 27], [25, 15], [22, 25], [25, 15]]),
    (9, "2026-12-20", "CV Oleiros B", False, "Pabellón CEIP Ramón María del Valle Inclán", None),
    (10, "2027-01-09", "CV Pontevedra SM2", True, HOME_VENUE, None),
    (12, "2027-01-23", "Dompa Volei O Barco", True, HOME_VENUE, None),
    (13, "2027-01-30", "Narón Volea", False, "Pabellón CEIP A Solaina", None),
    (14, "2027-02-13", "CV Noia B", True, HOME_VENUE, None),
    (16, "2027-02-27", "Aceites Abril Ourense JM", True, HOME_VENUE, None),
    (17, "2027-03-06", "CS Motor Riveira B", False, "Polideportivo Alcalde Torres Colomer", None),
    (18, "2027-03-20", "CV Oleiros B", True, HOME_VENUE, None),
]


LEGACY_DEMO_TEAM = "Club Ejemplo (demo)"
OLD_TEAM_NAME = "CV Megatoxo"  # nombre con el que se cargó en la v0.3.0
EXAMPLE_KEY = "example_megatoxo"


def ensure_example(db: Database) -> None:
    """Al arrancar: quita el antiguo equipo simulado y carga CV Megatoxos una sola vez.

    Se marca en ajustes, así que si el usuario borra el ejemplo no vuelve a aparecer.
    """
    db.run("UPDATE teams SET name = ? WHERE name = ?", (TEAM_NAME, OLD_TEAM_NAME))
    if db.one("SELECT 1 AS x FROM settings WHERE key = ?", (EXAMPLE_KEY,)):
        return
    db.run("DELETE FROM teams WHERE name = ?", (LEGACY_DEMO_TEAM,))
    create_demo(db)
    db.run("INSERT INTO settings (key, value) VALUES (?, '1')", (EXAMPLE_KEY,))


def create_demo(db: Database) -> dict[str, Any]:
    """Crea el equipo de ejemplo con su calendario. Si ya existe, no lo duplica."""
    existing = db.one("SELECT id FROM teams WHERE name = ?", (TEAM_NAME,))
    if existing:
        team_id = existing["id"]
    else:
        team_id = db.insert("teams", {"name": TEAM_NAME, "color": TEAM_COLOR})
        for number, name, position in ROSTER:
            db.insert("players", {"team_id": team_id, "number": number, "name": name, "position": position})
        for jornada, date, opponent, home, venue, result in SCHEDULE:
            db.insert("matches", {
                "team_id": team_id,
                "opponent": opponent,
                "date": date,
                "title": f"Jornada {jornada} · {COMPETITION}",
                "venue": venue,
                "home": int(home),
                "result": dumps(result) if result else None,
            })
    last = db.one(
        "SELECT id FROM matches WHERE team_id = ? AND result IS NOT NULL ORDER BY date DESC LIMIT 1", (team_id,)
    )
    return {"team_id": team_id, "match_id": last["id"] if last else None}
