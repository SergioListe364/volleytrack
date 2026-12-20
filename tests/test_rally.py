"""La lectura del rally con las reglas del voleibol (``volleytrack.ai.rally``)."""
import numpy as np

from volleytrack.ai.detection import BallPoint, Detection
from volleytrack.ai.geometry import Court
from volleytrack.ai.match import decide_winners, make_consistent
from volleytrack.ai.rally import Candidate, Prepared, decode, grade_end, interpret, label, on_floor
from volleytrack.ai.tracking import slots_from_formation

CORNERS = [[0.35, 0.30], [0.65, 0.30], [0.90, 0.90], [0.10, 0.90]]


def C(t, v, score=0.95, u=0.5, height=None, speed=None, link=None):
    """Toque candidato de alguien con los pies en (u, v) del campo."""
    p = Detection(0.5, 0.5, 0.05, 0.2, 0.9, touch=score, link=link)
    side = 1 / (1 + np.exp(-(v - 0.5) / 0.03))
    return Candidate(t=t, score=score, player=p, court=(u, v), height=height, speed=speed,
                     p_a=float(np.clip(side, 0.03, 0.97)))


def skills(cands, **kw):
    path, virtual = decode(cands, **kw)
    acts = label(cands, path, virtual)
    return [a["team"] + a["skill"] for a in acts]


def test_classic_rally():
    cands = [C(0.0, 1.03), C(1.3, 0.2), C(2.4, 0.45), C(3.5, 0.4), C(4.1, 0.85)]
    assert skills(cands) == ["AS", "BR", "BE", "BA", "AD"]


def test_block_after_attack():
    cands = [C(0.0, -0.03), C(1.2, 0.8), C(2.3, 0.56), C(3.4, 0.6, height=-0.2), C(3.6, 0.45, height=-0.1)]
    assert skills(cands) == ["BS", "AR", "AE", "AA", "BB"]


def test_false_touch_is_dropped():
    # un pico débil 0,1 s después de la recepción, del mismo equipo: no es un toque
    cands = [C(0.0, 1.03), C(1.3, 0.2), C(1.4, 0.25, score=0.45), C(2.4, 0.45), C(3.5, 0.4)]
    assert skills(cands) == ["AS", "BR", "BE", "BA"]


def test_missed_serve_is_added():
    # el primer toque que vemos es una recepción en pleno campo de B: el saque fue de A
    cands = [C(5.0, 0.25), C(6.1, 0.45), C(7.2, 0.4)]
    path, virtual = decode(cands)
    assert virtual == "A"
    acts = label(cands, path, virtual, rally_start=3.0)
    assert [a["team"] + a["skill"] for a in acts] == ["AS", "BR", "BE", "BA"]
    assert acts[0]["t"] == 3.8 and acts[0]["confidence"] < 0.5


def test_serving_prior_breaks_ties():
    # sin pistas de campo, quien saca lo dice el rally anterior
    flat = [Candidate(t=0.0, score=0.9), Candidate(t=1.3, score=0.9)]
    assert skills(flat, serving_prior=2.5)[0] == "AS"
    assert skills(flat, serving_prior=-2.5)[0] == "BS"


def test_same_player_cannot_touch_twice():
    cands = [C(0.0, 1.03), C(1.3, 0.2, link=7), C(1.8, 0.22, score=0.8, link=7), C(2.5, 0.45), C(3.6, 0.4)]
    assert skills(cands) == ["AS", "BR", "BE", "BA"]


def test_grade_from_landing():
    acts = [{"t": 0, "team": "A", "skill": "S", "grade": "!"}, {"t": 1, "team": "B", "skill": "R", "grade": "!"},
            {"t": 2, "team": "B", "skill": "E", "grade": "!"}, {"t": 3, "team": "B", "skill": "A", "grade": "!"}]
    grade_end(acts, (0.4, 0.8))  # bota dentro de nuestro campo: punto de su ataque
    assert acts[-1]["grade"] == "#"
    acts[-1]["grade"] = "!"
    grade_end(acts, (0.4, 1.2))  # fuera de fondo: error
    assert acts[-1]["grade"] == "="


def test_winner_comes_from_next_serve():
    r1 = [{"t": 0, "team": "A", "skill": "S", "grade": "!"}, {"t": 1, "team": "B", "skill": "R", "grade": "!"},
          {"t": 3, "team": "B", "skill": "A", "grade": "#", "landing_margin": 0.1}]  # bote dudoso, junto a la línea
    r2 = [{"t": 10, "team": "A", "skill": "S", "grade": "!", "serve_seen": True, "serve_fit": 1.5}]
    winners = decide_winners([(1, r1), (1, r2)])
    assert winners[0] == "A"  # el saque siguiente es de A: A ganó el punto
    make_consistent(r1, winners[0])
    assert r1[-1]["grade"] == "="


def test_slots_from_formation():
    # recibimos: tres delante (P4, P3, P2 de izquierda a derecha) y tres detrás (P5, P6, P1)
    pos = {10: (0.15, 0.6), 11: (0.5, 0.62), 12: (0.85, 0.6), 13: (0.2, 0.9), 14: (0.5, 0.85), 15: (0.8, 0.9)}
    assert slots_from_formation(pos, serving=False) == {10: 4, 11: 3, 12: 2, 13: 5, 14: 6, 15: 1}
    # sacamos: el que está detrás del fondo es P1
    pos = {10: (0.15, 0.6), 11: (0.5, 0.62), 12: (0.85, 0.6), 13: (0.2, 0.9), 14: (0.5, 0.85), 15: (0.7, 1.05)}
    assert slots_from_formation(pos, serving=True) == {10: 4, 11: 3, 12: 2, 13: 5, 14: 6, 15: 1}
    assert slots_from_formation({1: (0.5, 0.6)}, serving=False) == {}  # con menos de seis no se adivina


def test_on_floor_by_ball_size():
    court = Court(CORNERS)
    x, y = court.to_image(0.5, 0.75)
    a, b = court.to_image(0.5 - 0.0117, 0.75), court.to_image(0.5 + 0.0117, 0.75)
    size = abs(b[0] - a[0])
    assert on_floor(BallPoint(0, x, y - size / 2, 0.9, h=size, w=size), court) is True
    # mismo punto en la imagen, pero el balón se ve el doble de grande: está en el aire, más cerca
    assert on_floor(BallPoint(0, x, y - size, 0.9, h=2 * size, w=2 * size), court) is False


def test_interpret_without_calibration():
    cands = [Candidate(t=0.0, score=0.9), Candidate(t=1.3, score=0.9), Candidate(t=2.4, score=0.9)]
    acts = interpret(Prepared([], cands, []), Court(None))
    assert [a["skill"] for a in acts] == ["S", "R", "E"]
