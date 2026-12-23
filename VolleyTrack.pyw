"""Punto de entrada de VolleyTrack.exe (y para abrir la ventana con Python: ``pythonw VolleyTrack.pyw``)."""
from volleytrack.escritorio import main

if __name__ == "__main__":
    import multiprocessing
    import sys

    multiprocessing.freeze_support()  # la IA (torch) puede abrir procesos hijos
    # En el .exe, sys.executable es el propio programa: si alguna librería intenta usarlo
    # como Python (``-m pip``, ``-c ...``), se sale en vez de abrir otra ventana.
    if len(sys.argv) > 1 and sys.argv[1] in ("-m", "-c"):
        sys.exit(1)
    main()
