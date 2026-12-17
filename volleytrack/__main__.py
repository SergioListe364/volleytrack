"""Arranque: ``python -m volleytrack`` abre la app en el navegador."""
from __future__ import annotations

import argparse
import os
import threading
import webbrowser
from pathlib import Path


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="volleytrack", description="Estadísticas de voleibol en local")
    parser.add_argument("comando", nargs="?", default="iniciar", choices=["iniciar", "demo"],
                        help="iniciar (por defecto) o demo para crear un partido de ejemplo")
    parser.add_argument("--puerto", type=int, default=int(os.environ.get("VOLLEYTRACK_PORT", 8765)))
    parser.add_argument("--datos", type=Path, default=None, help="carpeta donde guardar los datos")
    parser.add_argument("--sin-navegador", action="store_true", help="no abrir el navegador")
    args = parser.parse_args(argv)

    if args.datos:
        os.environ["VOLLEYTRACK_DATA"] = str(args.datos.resolve())

    from .db import Database, data_dir

    if args.comando == "demo":
        from .demo import create_demo

        base = data_dir()
        db = Database(base / "volleytrack.db")
        match_id = create_demo(db)
        print(f"Partido de ejemplo creado (id {match_id}) en {base}")
        db.close()
        return

    import uvicorn

    from .app import create_app

    app = create_app()
    url = f"http://127.0.0.1:{args.puerto}/"
    print(f"\n  VolleyTrack está en marcha: {url}\n  Datos en: {app.state.data}\n  Para cerrar, pulsa Ctrl+C.\n")
    if not args.sin_navegador:
        threading.Timer(1.2, lambda: webbrowser.open(url)).start()
    uvicorn.run(app, host="127.0.0.1", port=args.puerto, log_level="warning")


if __name__ == "__main__":
    main()
