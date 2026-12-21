"""Detalles del sistema: programa empaquetado (VolleyTrack.exe) o ejecutado con Python."""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path


def empaquetado() -> bool:
    """True si se ejecuta como VolleyTrack.exe (PyInstaller) y no con Python."""
    return bool(getattr(sys, "frozen", False))


def carpeta_programa() -> Path:
    """Carpeta donde está VolleyTrack.exe (o la raíz del proyecto si se ejecuta con Python)."""
    if empaquetado():
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def recursos() -> Path:
    """Carpeta con los archivos que van dentro del programa (``_internal`` en el .exe)."""
    return Path(getattr(sys, "_MEIPASS", carpeta_programa()))


def sin_ventana() -> dict:
    """Argumentos para ``subprocess`` que evitan que se abra una consola negra en Windows."""
    if sys.platform == "win32":
        return {"creationflags": subprocess.CREATE_NO_WINDOW}
    return {}
