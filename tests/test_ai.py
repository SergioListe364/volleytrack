import numpy as np
import pytest

from volleytrack.ai.detection import BallPoint, Detection, FrameDetections, track_ball
from volleytrack.ai.geometry import Court
from volleytrack.ai.rallies import segment_rallies
from volleytrack.ai.touches import Touch, find_touches, infer_actions, set_for_time

# Campo visto en perspectiva desde detrás de nuestro fondo
CORNERS = [[0.35, 0.30], [0.65, 0.30], [0.90, 0.90], [0.10, 0.90]]


def test_homography_roundtrip_and_sides():
    c = Court(CORNERS)
    for (x, y), (u, v) in zip(CORNERS, [(0, 0), (1, 0), (1, 1), (0, 1)]):
        cu, cv = c.to_court(x, y)
        assert cu == pytest.approx(u, abs=1e-6) and cv == pytest.approx(v, abs=1e-6)
    net = c.to_image(0.5, 0.5)
    assert 0.3 < net[1] < 0.9
    assert c.side_of(0.5, 0.35) == "B"
    assert c.side_of(0.5, 0.85) == "A"


def test_segment_rallies_finds_active_periods():
    t = np.arange(0, 120, 0.2)
    rng = np.random.default_rng(0)
    signal = 0.01 + 0.003 * rng.random(len(t))
    for a, b in [(10, 22), (40, 47), (70, 95)]:
        signal[(t >= a) & (t <= b)] += 0.05
    segs = segment_rallies(t, signal)
    assert len(segs) == 3
    for seg, (a, b) in zip(segs, [(10, 22), (40, 47), (70, 95)]):
        assert abs(seg.start - (a - 1)) < 1.5 and abs(seg.end - (b + 1)) < 1.5


def test_short_bursts_are_ignored():
    t = np.arange(0, 60, 0.2)
    signal = np.full(len(t), 0.01)
    signal[(t >= 10) & (t <= 11)] = 0.08  # 1 s: no es un rally
    signal[(t >= 30) & (t <= 40)] = 0.08
    assert len(segment_rallies(t, signal)) == 1


def parabola(t0, t1, x0, x1, y_top, y_end, fps=12):
    """Trayectoria en imagen: sube hasta y_top y baja a y_end (y crece hacia abajo)."""
    ts = np.arange(t0, t1, 1 / fps)
    s = (ts - t0) / (t1 - t0)
    xs = x0 + (x1 - x0) * s
    ys = y_end + (y_top - y_end) * (1 - (2 * s - 1) ** 2)
    return [BallPoint(float(a), float(b), float(c), 0.9) for a, b, c in zip(ts, xs, ys)]


def test_find_touches_on_direction_changes():
    track = parabola(0, 1.5, 0.5, 0.5, 0.2, 0.8) + parabola(1.5, 2.5, 0.5, 0.6, 0.4, 0.8) + parabola(2.5, 3.6, 0.6, 0.4, 0.25, 0.85)
    touches = find_touches(track)
    times = [round(tc.t, 1) for tc in touches]
    assert any(abs(x - 1.5) < 0.2 for x in times)
    assert any(abs(x - 2.5) < 0.2 for x in times)


def test_track_ball_rejects_outliers_and_interpolates():
    frames = []
    for i in range(20):
        t = i / 10
        balls = [Detection(0.1 + 0.02 * i, 0.5, 0.01, 0.01, 0.8)]
        if i == 5:
            balls.append(Detection(0.9, 0.1, 0.01, 0.01, 0.95))  # falso positivo lejos
        if i in (8, 9):
            balls = []  # hueco
        frames.append(FrameDetections(t=t, balls=balls))
    track = track_ball(frames)
    assert all(p.x < 0.6 for p in track)
    assert len(track) == 20
    assert sum(p.interpolated for p in track) == 2


def T(t, side, y=None):
    return Touch(t=t, x=0.5, y=0.5, side=side, court=(0.5, y if y is not None else (0.8 if side == "A" else 0.2)), strength=1)


def test_infer_actions_classic_rally():
    touches = [T(0, "A", 0.98), T(1.2, "B"), T(2, "B", 0.4), T(2.8, "B", 0.45), T(3.6, "A")]
    acts = infer_actions(touches, landing=(0.5, 0.75))
    assert [a["skill"] for a in acts] == ["S", "R", "E", "A", "D"]
    assert [a["team"] for a in acts] == ["A", "B", "B", "B", "A"]
    # la defensa acaba en nuestro propio campo: error
    assert acts[-1]["grade"] == "="


def test_infer_actions_kill_and_block():
    touches = [T(0, "B", 0.02), T(1, "A"), T(1.8, "A", 0.55), T(2.5, "A", 0.6), T(2.8, "B", 0.45)]
    acts = infer_actions(touches, landing=(0.5, 0.9))
    assert [a["skill"] for a in acts] == ["S", "R", "E", "A", "B"]
    touches = [T(0, "A", 0.98), T(1, "B"), T(2, "B"), T(3, "B", 0.4)]
    acts = infer_actions(touches, landing=(0.3, 0.8))
    assert acts[-1]["skill"] == "A" and acts[-1]["grade"] == "#"
    assert acts[-1]["x1"] == 0.3


def test_set_for_time():
    f = set_for_time([100, 200])
    assert [f(5), f(100), f(150), f(250)] == [1, 2, 2, 3]


def test_infer_actions_adds_missed_serve():
    # la IA no vio el saque: el primer toque es una recepción de B en pleno campo
    touches = [T(5.0, "B", 0.3), T(6.0, "B", 0.4), T(7.0, "B", 0.45)]
    acts = infer_actions(touches, rally_start=3.0)
    assert [a["skill"] for a in acts] == ["S", "R", "E", "A"]
    assert acts[0]["team"] == "A" and acts[0]["t"] == 3.8
    assert acts[0]["confidence"] < 0.5
