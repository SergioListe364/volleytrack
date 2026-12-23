from volleytrack.ai.geometry import Court


def test_mirrored_marking_keeps_left_and_right():
    # nuestro fondo abajo: esquinas como se ven (rival izq., rival der., nuestro der., nuestro izq.)
    normal = Court([[0.3, 0.2], [0.7, 0.2], [0.9, 0.9], [0.1, 0.9]])
    # nuestro fondo arriba, marcado igual mirando la pantalla: sale en espejo y se corrige
    flipped = Court([[0.1, 0.9], [0.9, 0.9], [0.7, 0.2], [0.3, 0.2]])
    u, v = normal.to_court(0.2, 0.8)  # cerca de la cámara, a la izquierda
    assert u < 0.3 and v > 0.8
    u, v = flipped.to_court(0.2, 0.8)  # fondo rival; a la izquierda de la pantalla = nuestra derecha
    assert v < 0.2 and u > 0.7
