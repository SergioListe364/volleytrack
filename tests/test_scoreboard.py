import numpy as np
import pytest

from volleytrack.ai.rallies import Segment, trim_warmup
from volleytrack.ai.scoreboard import align_with_scoreboard, detect_changes

from .synthetic import MATCH_RALLIES, SCOREBOARD_ROI, WARMUP, make_match_video


def img(v):
    a = np.zeros((48, 96), np.uint8)
    a[10:30, 10 + v * 5:20 + v * 5] = 255
    return a


def test_detect_changes_ignores_people_passing():
    seq = [(0, img(0)), (0.5, img(0)), (1, img(1)), (1.5, img(1)), (2, img(1)),
           (5, img(9)), (5.5, img(9)), (5.7, img(9)), (6, img(1)), (6.5, img(1)), (7, img(1)),  # alguien tapa y se va
           (10, img(2)), (10.5, img(2)), (11, img(2))]
    assert detect_changes(seq) == [1, 10]


def test_trim_warmup():
    segs = [Segment(0, 70, 0.5), Segment(80, 90, 0.8), Segment(100, 108, 0.8), Segment(120, 130, 0.8),
            Segment(140, 150, 0.8), Segment(160, 220, 0.5)]
    kept, start = trim_warmup(segs)
    assert start == 70 and kept[0].start == 80 and len(kept) == 5


def test_align_with_scoreboard_adds_missed_and_drops_outside():
    segs = [Segment(10, 20, 0.6), Segment(40, 45, 0.6), Segment(200, 210, 0.6)]
    out, start, end = align_with_scoreboard(segs, [22, 100])
    # nada termina justo antes del cambio de los 100 s: se crea el rally que la IA no vio;
    # el de los 40 s no acaba en un punto (entre dos cambios solo hay un rally): fuera
    assert [(s.start, s.end) for s in out] == [(10, 20), (90, 100)]
    assert start == 10 and end == 102  # el de los 200 s queda fuera del partido


def test_align_joins_split_rally_and_keeps_side():
    segs = [Segment(10, 14, 0.6), Segment(15.5, 20, 0.6), Segment(30, 40, 0.6)]
    out, _, _ = align_with_scoreboard(segs, [(22, "L"), (43, "R")])
    assert [(s.start, s.end, s.point) for s in out] == [(10, 20, "L"), (30, 40, "R")]


def test_detect_changes_side():
    a = np.zeros((48, 96), np.uint8)
    b = a.copy(); b[10:30, 10:20] = 255  # cambia la izquierda
    c = b.copy(); c[10:30, 70:80] = 255  # y luego la derecha
    seq = [(0, a), (0.5, a), (1, b), (1.5, b), (2, b), (5, c), (5.5, c), (6, c)]
    assert detect_changes(seq, with_side=True) == [(1, "L"), (5, "R")]


def test_pipeline_skips_warmup_and_uses_scoreboard(tmp_path):
    from fastapi.testclient import TestClient

    from volleytrack.app import create_app

    from .synthetic import CORNERS

    video = make_match_video(tmp_path / "partido.mp4")
    app = create_app(tmp_path / "datos")
    with TestClient(app) as c:
        team = c.post("/api/teams", json={"name": "Club", "color": "#257de0"}).json()
        mid = c.post("/api/matches", json={"team_id": team["id"], "opponent": "Rival"}).json()["id"]
        c.post(f"/api/matches/{mid}/video-path", json={"path": str(video)})
        c.put(f"/api/matches/{mid}/calibration", json={"corners": CORNERS})

        def run():
            job = c.post(f"/api/matches/{mid}/analyze", json={"quality": "rapida", "use_yolo": False}).json()["job_id"]
            assert app.state.jobs.wait(job, timeout=300)["status"] == "done"
            return c.get(f"/api/matches/{mid}/rallies").json(), c.get(f"/api/matches/{mid}/tracks/bounds").json()

        # sin marcador: el calentamiento se descarta solo
        rallies, bounds = run()
        assert bounds["source"] == "calentamiento" and bounds["start"] >= WARMUP[1] - 5
        assert all(r["start_t"] > WARMUP[1] - 5 for r in rallies)
        assert len(rallies) == len(MATCH_RALLIES)

        # con el marcador: un cambio por punto (la persona que pasa por delante no cuenta)
        assert c.put(f"/api/matches/{mid}/scoreboard", json={"roi": SCOREBOARD_ROI}).json()["scoreboard_roi"]
        rallies, bounds = run()
        assert bounds["source"] == "marcador"
        assert bounds["changes"] == pytest.approx([b + 2 for _, b in MATCH_RALLIES], abs=1.0)
        assert len(rallies) == len(MATCH_RALLIES)
        for r, (a, b) in zip(rallies, MATCH_RALLIES):
            assert abs(r["start_t"] - a) < 3 and abs(r["end_t"] - b) < 3.5

        # inicio y final marcados a mano
        assert c.put(f"/api/matches/{mid}/bounds", json={"start": 100, "end": 50}).status_code == 400
        m = c.put(f"/api/matches/{mid}/bounds", json={"start": 100, "end": 165}).json()
        assert m["match_start"] == 100
        rallies, _ = run()
        assert all(r["start_t"] >= 99 for r in rallies) and len(rallies) == 3


def test_roi_finder_finds_scoreboard_not_players():
    from volleytrack.ai.scoreboard import RoiFinder

    rng = np.random.default_rng(0)
    f = RoiFinder()
    for t in range(600):
        g = np.full((90, 160), 80, np.uint8)
        x = int(80 + 50 * np.sin(t / 3))  # alguien que se mueve por la pista
        g[50:70, x:x + 8] = 200
        g[5:12, 20:26] = 40 + 50 * ((t // 12) % 4)  # puntos de un equipo
        g[5:12, 40:46] = 40 + 50 * ((t // 17) % 4)  # puntos del otro
        g += rng.integers(0, 3, g.shape, dtype=np.uint8)
        f.add(g)
    x0, y0, x1, y1 = f.roi()
    assert x0 < 20 / 160 and x1 > 46 / 160 and y0 < 5 / 90 and y1 > 12 / 90 and y1 < 0.3 and x1 < 0.45
    assert RoiFinder().roi() is None


def test_group_by_serve_joins_pieces_without_serve():
    from volleytrack.ai import rally

    class P:  # preparado de mentira: solo importa si empieza con saque
        def __init__(self, serve):
            self.serve = serve

    orig = rally.has_serve
    rally.has_serve = lambda p: p.serve
    try:
        items = [(0, 8, P(True)), (9, 12, P(False)), (30, 38, P(True)), (60, 70, P(False))]
        assert rally.group_by_serve(items) == [[0, 1], [2], [3]]
    finally:
        rally.has_serve = orig


def test_celebrar_justo_antes_del_cambio_no_es_el_rally():
    segs = [Segment(10.0, 20.0, 0.8), Segment(27.5, 29.5, 0.6)]
    out, _, _ = align_with_scoreboard(segs, [30.0])
    assert len(out) == 1 and out[0].start == 10.0 and out[0].end == 20.0
