"""Cortes de vídeo: un MP4 con las jugadas seleccionadas (para compartir).

Usa ffmpeg. Si no está instalado en el sistema se usa el que trae el paquete
``imageio-ffmpeg`` (incluido en ``requirements.txt``), así funciona también
en Windows sin instalar nada más.
"""
from __future__ import annotations

import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Callable, Sequence

from .sistema import sin_ventana


def ffmpeg_exe() -> str | None:
    exe = shutil.which("ffmpeg")
    if exe:
        return exe
    try:
        import imageio_ffmpeg

        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return None


def merge_windows(times: Sequence[float], before: float, after: float, duration: float | None) -> list[tuple[float, float]]:
    """Ventanas ``[t - before, t + after]`` fusionadas si se solapan."""
    wins = sorted((max(0.0, t - before), t + after if duration is None else min(duration, t + after)) for t in times)
    out: list[list[float]] = []
    for a, b in wins:
        if out and a <= out[-1][1] + 0.5:
            out[-1][1] = max(out[-1][1], b)
        else:
            out.append([a, b])
    return [(a, b) for a, b in out]


def make_clip(
    video: str | Path,
    windows: Sequence[tuple[float, float]],
    output: str | Path,
    progress: Callable[[float, str], None] = lambda p, m: None,
) -> Path:
    exe = ffmpeg_exe()
    if not exe:
        raise RuntimeError("No se encontró ffmpeg. Instala las dependencias con iniciar.bat")
    output = Path(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        parts = []
        for i, (a, b) in enumerate(windows):
            part = Path(tmp) / f"p{i:04d}.mp4"
            cmd = [
                exe, "-y", "-loglevel", "error", "-ss", f"{a:.2f}", "-i", str(video), "-t", f"{b - a:.2f}",
                "-c:v", "libx264", "-preset", "veryfast", "-crf", "23", "-pix_fmt", "yuv420p",
                "-c:a", "aac", "-b:a", "128k", "-ac", "2", "-ar", "44100",
                "-vf", "scale='min(1280,iw)':-2", str(part),
            ]
            subprocess.run(cmd, check=True, **sin_ventana())
            parts.append(part)
            progress((i + 1) / (len(windows) + 1), f"Cortando jugada {i + 1} de {len(windows)}…")
        listing = Path(tmp) / "lista.txt"
        listing.write_text("".join(f"file '{p.as_posix()}'\n" for p in parts), encoding="utf-8")
        subprocess.run(
            [exe, "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(listing), "-c", "copy", str(output)],
            check=True, **sin_ventana(),
        )
    return output


def transcode(video: str | Path, output: str | Path) -> Path:
    """Convierte cualquier vídeo a MP4 H.264, que se reproduce en todos los navegadores."""
    exe = ffmpeg_exe()
    if not exe:
        raise RuntimeError("No se encontró ffmpeg")
    subprocess.run(
        [exe, "-y", "-loglevel", "error", "-i", str(video), "-c:v", "libx264", "-preset", "veryfast", "-crf", "22",
         "-pix_fmt", "yuv420p", "-c:a", "aac", "-movflags", "+faststart", str(output)],
        check=True, **sin_ventana(),
    )
    return Path(output)
