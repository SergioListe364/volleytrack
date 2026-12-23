"""Decodificación de la salida del detector de voleibol (sin descargar el modelo)."""
import numpy as np

from volleytrack.ai.volleynet import decode_clip


def fake_outputs(frames=3, queries=4):
    logits = np.full((1, frames, queries, 2), [3.0, -3.0])  # nadie
    logits[0, :, 0] = [-3.0, 3.0]  # el jugador 0 está en todos los fotogramas
    boxes = np.zeros((1, frames, queries, 4))
    boxes[0, :, 0] = [0.5, 0.6, 0.05, 0.2]
    action = np.log(np.full((1, frames, queries, 2), [0.01, 0.99]))
    action[0, 1, 0] = np.log([0.9, 0.1])  # toca el balón en el fotograma 1
    grid = np.zeros((1, frames, 3, 9, 16))
    grid[0, 2, 0, 4, 8] = 0.8  # balón en el último fotograma
    grid[0, 2, 1, 4, 8] = 0.5
    grid[0, 2, 2, 4, 8] = 0.5
    assoc = np.zeros((1, frames - 1, queries, queries))
    for k in range(frames - 1):
        assoc[0, k] = np.eye(queries)
    return {"logits": logits, "boxes": boxes, "action_logits": action, "ball_grid": grid, "temporal_association": assoc}


def test_decode_clip():
    out = decode_clip(fake_outputs(), [0.0, 0.1, 0.2], track_offset=1000)
    assert [len(f.people) for f in out] == [1, 1, 1]
    p = out[1].people[0]
    assert abs(p.x - 0.5) < 1e-6 and abs(p.h - 0.2) < 1e-6 and p.track == 1000
    assert p.touch > 0.85 and out[0].people[0].touch < 0.05
    assert not out[0].balls and len(out[2].balls) == 1
    b = out[2].balls[0]
    assert abs(b.x - 8.5 / 16) < 1e-6 and abs(b.y - 4.5 / 9) < 1e-6
