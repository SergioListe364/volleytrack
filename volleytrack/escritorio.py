"""Programa de escritorio: VolleyTrack en su propia ventana de Windows.

El servidor local arranca dentro del propio programa (solo escucha en este
ordenador) y la interfaz se muestra en una ventana nativa con WebView2, el
motor de Edge que ya trae Windows 10 y 11. No hace falta navegador ni internet:
la IA, los vídeos y los datos se quedan en el ordenador.
"""
from __future__ import annotations

import os
import socket
import sys
import threading
import time
import traceback
from pathlib import Path

from .sistema import carpeta_programa, empaquetado, sin_ahorro_de_energia

TITULO = "VolleyTrack"


def carpeta_datos() -> Path:
    """Dónde se guardan los datos del programa.

    Junto a VolleyTrack.exe, en ``datos``. Si el programa está dentro de la carpeta
    del proyecto (``volleytrack\\programa\\VolleyTrack.exe``) y allí ya hay datos de
    antes, se usan esos para no perder nada.
    """
    if os.environ.get("VOLLEYTRACK_DATA"):
        return Path(os.environ["VOLLEYTRACK_DATA"])
    prog = carpeta_programa()
    propia = prog / "datos"
    if not empaquetado():
        return propia
    anterior = prog.parent / "datos"
    if not (propia / "volleytrack.db").exists() and (anterior / "volleytrack.db").exists():
        return anterior
    return propia


def puerto_libre(preferido: int = 8765) -> int:
    for port in (preferido, 0):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            try:
                s.bind(("127.0.0.1", port))
                return s.getsockname()[1]
            except OSError:
                continue
    raise RuntimeError("No hay ningún puerto libre")


def _registro(datos: Path) -> None:
    """Sin consola, los errores se guardan en ``datos/registro.txt``."""
    if sys.stdout is not None and sys.stderr is not None:
        return
    f = open(datos / "registro.txt", "a", encoding="utf-8", buffering=1)  # noqa: SIM115
    f.write(f"\n--- {time.strftime('%Y-%m-%d %H:%M:%S')} ---\n")
    sys.stdout = sys.stderr = f


def _aviso(texto: str) -> None:
    """Muestra un error aunque no haya consola."""
    if sys.platform == "win32":
        import ctypes

        ctypes.windll.user32.MessageBoxW(None, texto, TITULO, 0x10)
    else:
        print(texto, file=sys.stderr)


def main(argv: list[str] | None = None) -> None:
    datos = carpeta_datos()
    datos.mkdir(parents=True, exist_ok=True)
    os.environ["VOLLEYTRACK_DATA"] = str(datos)
    # Que la IA (ultralytics) no intente instalar ni descargar nada por su cuenta.
    os.environ.setdefault("YOLO_OFFLINE", "1")
    _registro(datos)
    sin_ahorro_de_energia()
    if "--prueba-ia" in (sys.argv[1:] if argv is None else argv):
        raise SystemExit(prueba_ia())
    try:
        _arrancar(datos)
    except Exception:
        traceback.print_exc()
        _aviso("VolleyTrack no ha podido arrancar.\n\nMira el archivo registro.txt en:\n" + str(datos))
        raise SystemExit(1)


def prueba_ia() -> int:
    """Comprueba que la IA funciona de verdad dentro del programa (``VolleyTrack.exe --prueba-ia``).

    Pasa un fotograma por YOLO, incluida la supresión de duplicados (nms de torchvision),
    que es lo que falla si al .exe le falta alguna librería. Escribe el resultado en registro.txt.
    """
    try:
        import numpy as np

        from .ai.detection import YoloDetector

        frame = np.full((720, 1280, 3), 120, dtype=np.uint8)
        det = YoloDetector()
        det(0.0, frame)
        print("PRUEBA IA OK")
        return 0
    except Exception:
        traceback.print_exc()
        print("PRUEBA IA FALLA")
        return 1


def _arrancar(datos: Path) -> None:
    import uvicorn

    from .app import create_app
    from .demo import ensure_example

    port = puerto_libre()
    app = create_app(datos, port=port)
    ensure_example(app.state.db)
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning", log_config=None))
    hilo = threading.Thread(target=server.run, daemon=True)
    hilo.start()
    for _ in range(300):
        if server.started or not hilo.is_alive():
            break
        time.sleep(0.05)
    if not server.started:
        raise RuntimeError("El servidor interno no ha arrancado")
    url = f"http://127.0.0.1:{port}/"
    print(f"VolleyTrack en {url} · datos en {datos}")

    if os.environ.get("VOLLEYTRACK_SIN_VENTANA"):  # pruebas automáticas: solo el servidor
        hilo.join()
        return
    try:
        import webview
    except ImportError:
        webview = None
    if webview is None:
        # Sin pywebview (por ejemplo, ejecutando con Python sin instalarlo): ventana de Edge/Chrome.
        from .__main__ import open_window

        open_window(url, app_mode=True)
        try:
            hilo.join()
        except KeyboardInterrupt:
            pass
        return

    webview.settings["ALLOW_DOWNLOADS"] = True  # exportar CSV, informes y clips
    webview.create_window(TITULO, url, width=1440, height=900, min_size=(1000, 650), maximized=True,
                          text_select=True)
    # storage_path: guarda las preferencias de la interfaz junto a los datos.
    webview.start(private_mode=False, storage_path=str(datos / "ventana"))
    server.should_exit = True
    hilo.join(timeout=5)


if __name__ == "__main__":
    main()
