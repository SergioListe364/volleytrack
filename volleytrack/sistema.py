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


def sin_ahorro_de_energia() -> None:
    """Pide a Windows que no frene este proceso aunque la ventana esté en segundo plano.

    Windows 11 aplica «EcoQoS» a los programas que no están a la vista y el análisis de
    vídeo puede quedarse casi parado. No hace nada en otros sistemas o si falla.
    """
    if sys.platform != "win32":
        return
    try:
        import ctypes
        from ctypes import wintypes

        class PowerThrottlingState(ctypes.Structure):
            _fields_ = [("Version", wintypes.ULONG), ("ControlMask", wintypes.ULONG), ("StateMask", wintypes.ULONG)]

        process_power_throttling = 4  # ProcessPowerThrottling
        execution_speed = 0x1  # PROCESS_POWER_THROTTLING_EXECUTION_SPEED
        state = PowerThrottlingState(1, execution_speed, 0)  # controlado y desactivado
        kernel32 = ctypes.windll.kernel32
        kernel32.SetProcessInformation(kernel32.GetCurrentProcess(), process_power_throttling,
                                       ctypes.byref(state), ctypes.sizeof(state))
    except Exception:
        pass


def mantener_despierto(activo: bool) -> None:
    """Evita que el PC se suspenda mientras hay una tarea larga (análisis, clips…)."""
    if sys.platform != "win32":
        return
    try:
        import ctypes

        es_continuous, es_system_required = 0x80000000, 0x00000001
        flags = es_continuous | (es_system_required if activo else 0)
        ctypes.windll.kernel32.SetThreadExecutionState(flags)
    except Exception:
        pass
