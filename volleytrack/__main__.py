"""Arranque desde Python.

``python -m volleytrack`` abre VolleyTrack en su ventana de programa (como VolleyTrack.exe).
Con ``--navegador`` arranca solo el servidor y lo abre en el navegador (útil para desarrollar).
"""
from __future__ import annotations

import argparse
import os
import threading
import webbrowser
from pathlib import Path


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="volleytrack", description="Estadísticas de voleibol en local")
    parser.add_argument("comando", nargs="?", default="iniciar", choices=["iniciar", "demo"],
                        help="iniciar (por defecto) o demo para crear el equipo de ejemplo (CV Megatoxos)")
    parser.add_argument("--puerto", type=int, default=int(os.environ.get("VOLLEYTRACK_PORT", 8765)))
    parser.add_argument("--datos", type=Path, default=None, help="carpeta donde guardar los datos")
    parser.add_argument("--navegador", action="store_true",
                        help="solo el servidor, abierto en el navegador en vez de en la ventana del programa")
    parser.add_argument("--sin-navegador", action="store_true", help="con --navegador: no abrir el navegador")
    args = parser.parse_args(argv)

    if args.datos:
        os.environ["VOLLEYTRACK_DATA"] = str(args.datos.resolve())

    from .db import Database, data_dir

    if args.comando == "demo":
        from .demo import create_demo

        base = data_dir()
        db = Database(base / "volleytrack.db")
        created = create_demo(db)
        print(f"Equipo de ejemplo CV Megatoxos listo (id {created['team_id']}) en {base}")
        db.close()
        return

    if not args.navegador:
        from .escritorio import main as escritorio

        escritorio()
        return

    import uvicorn

    from .app import create_app

    from .demo import ensure_example

    app = create_app(port=args.puerto)
    ensure_example(app.state.db)
    url = f"http://127.0.0.1:{args.puerto}/"
    print(f"\n  VolleyTrack está en marcha: {url}\n  Datos en: {app.state.data}")
    print("  Para cerrar, pulsa Ctrl+C o cierra esta ventana.\n")
    if not args.sin_navegador:
        threading.Timer(1.2, lambda: open_window(url)).start()
    uvicorn.run(app, host="127.0.0.1", port=args.puerto, log_level="warning")


def open_window(url: str, app_mode: bool = False) -> None:
    """Abre la app en el navegador por defecto.

    Con ``app_mode`` intenta una ventana propia (Edge o Chrome en modo aplicación),
    sin pestañas ni barra de direcciones; si no encuentra ninguno, usa el navegador.
    """
    import shutil
    import subprocess
    import sys

    if app_mode:
        candidates = ["msedge", "chrome", "google-chrome", "chromium", "chromium-browser"]
        if sys.platform == "win32":
            pf = [os.environ.get(k, "") for k in ("PROGRAMFILES(X86)", "PROGRAMFILES", "LOCALAPPDATA")]
            for base in pf:
                if base:
                    candidates += [
                        os.path.join(base, "Microsoft", "Edge", "Application", "msedge.exe"),
                        os.path.join(base, "Google", "Chrome", "Application", "chrome.exe"),
                    ]
        elif sys.platform == "darwin":
            candidates += ["/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
                           "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge"]
        for c in candidates:
            exe = c if os.path.isfile(c) else shutil.which(c)
            if exe:
                try:
                    subprocess.Popen([exe, f"--app={url}", "--window-size=1440,900"],
                                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                    return
                except OSError:
                    continue
    webbrowser.open(url)


if __name__ == "__main__":
    main()
