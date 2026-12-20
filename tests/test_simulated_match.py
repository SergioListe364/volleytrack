"""La IA completa sobre un partido simulado, contra la verdad (``bench/``).

Es una prueba de regresión: si un cambio empeora la lectura de los rallies,
el ganador de los puntos o el jugador de cada acción, falla.
"""
from bench.evaluate import run_match
from bench.simulate import CAMERAS, Sim


def test_simulated_set_side_camera():
    match = Sim(seed=7, level=0.5).play_match(CAMERAS["lateral"], sets=1, set_points=25)
    s = run_match(match, "voleibol", seed=7).summary()
    assert s["ganador_del_punto"] >= 0.95, s
    assert s["equipo"] >= 0.95, s
    assert s["fundamento"] >= 0.85, s
    assert s["toques_f1"] >= 0.85, s
    assert s["jugador_acertado"] >= 0.55, s


def test_simulated_set_behind_baseline():
    match = Sim(seed=3, level=0.5).play_match(CAMERAS["fondo_baja"], sets=1, set_points=25)
    s = run_match(match, "voleibol", seed=3).summary()
    assert s["ganador_del_punto"] >= 0.9, s
    assert s["equipo"] >= 0.93, s
    assert s["fundamento"] >= 0.8, s
