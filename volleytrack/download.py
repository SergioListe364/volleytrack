"""Descarga de vídeos desde un enlace (YouTube y otras webs) con yt-dlp.

Se ejecuta yt-dlp como proceso aparte: así, si YouTube cambia algo y la
descarga falla, se puede actualizar yt-dlp y reintentar sin reiniciar la app.
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import urllib.request
from pathlib import Path
from typing import Callable
from urllib.parse import urlparse

from .clips import ffmpeg_exe
from .sistema import empaquetado, recursos, sin_ventana

# Preferimos H.264 en MP4 (lo reproduce cualquier navegador) y como mucho 1080p.
FORMAT = (
    "bv*[vcodec^=avc1][height<=1080]+ba[ext=m4a]/"
    "b[ext=mp4][vcodec^=avc1][height<=1080]/"
    "bv*[height<=1080]+ba/b[height<=1080]/b"
)
PROGRESS_RE = re.compile(r"^VT\s+([\d.]+)%")
FILE_PREFIX = "VTFILE "
# En VolleyTrack.exe se usa el yt-dlp.exe oficial: se puede actualizar solo (``-U``)
# cuando YouTube cambia algo, sin tener que rehacer el programa.
YTDLP_EXE_URL = "https://github.com/yt-dlp/yt-dlp/releases/latest/download/yt-dlp.exe"


class DownloadError(RuntimeError):
    pass


def valid_url(url: str) -> bool:
    u = urlparse(url.strip())
    return u.scheme in ("http", "https") and bool(u.netloc)


def _ytdlp_exe() -> Path:
    from .db import data_dir

    return data_dir() / "programas" / "yt-dlp.exe"


def _ytdlp_cmd(progress: Callable[[float, str], None]) -> list[str]:
    """Cómo se ejecuta yt-dlp: como módulo de Python o, en el .exe, con yt-dlp.exe."""
    if not empaquetado():
        return [sys.executable, "-m", "yt_dlp"]
    exe = _ytdlp_exe()
    if not exe.is_file():
        exe.parent.mkdir(parents=True, exist_ok=True)
        bundled = recursos() / "bin" / "yt-dlp.exe"
        if bundled.is_file():
            shutil.copy2(bundled, exe)
        else:
            progress(0.01, "Preparando el descargador de vídeos (solo la primera vez)…")
            tmp = exe.with_suffix(".tmp")
            try:
                urllib.request.urlretrieve(YTDLP_EXE_URL, tmp)
            except OSError as exc:
                raise DownloadError(f"No se pudo preparar el descargador (¿hay internet?): {exc}") from exc
            tmp.replace(exe)
    return [str(exe)]


def _deno() -> str | None:
    """YouTube necesita un motor de JavaScript para algunos formatos; el paquete ``deno`` lo trae."""
    bundled = recursos() / "bin" / ("deno.exe" if sys.platform == "win32" else "deno")
    if empaquetado() and bundled.is_file():
        return str(bundled)
    try:
        from deno import find_deno_bin

        return str(find_deno_bin())
    except Exception:
        return None


def _run(url: str, template: str, progress: Callable[[float, str], None]) -> tuple[Path | None, str]:
    cmd = [
        *_ytdlp_cmd(progress),
        "--encoding", "utf-8", "--no-playlist", "--newline", "--progress", "--no-colors",
        "-f", FORMAT, "--merge-output-format", "mp4",
        "-o", template,
        "--progress-template", "download:VT %(progress._percent_str)s",
        "--print", f"after_move:{FILE_PREFIX}%(filepath)s",
    ]
    ff = ffmpeg_exe()
    if ff:
        cmd += ["--ffmpeg-location", ff]
    deno = _deno()
    if deno:
        cmd += ["--js-runtimes", f"deno:{deno}"]
    cmd.append(url)
    env = {**os.environ, "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"}
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                            encoding="utf-8", errors="replace", env=env, **sin_ventana())
    out_file: Path | None = None
    tail: list[str] = []
    part = 0
    last = 0.0
    assert proc.stdout is not None
    for line in proc.stdout:
        line = line.strip()
        if not line:
            continue
        m = PROGRESS_RE.match(line)
        if m:
            pct = float(m.group(1))
            if pct < last - 50:  # empieza el segundo archivo (audio)
                part += 1
            last = pct
            share = 0.9 if part == 0 else 0.08
            done = 0.0 if part == 0 else 0.9
            progress(0.02 + done + share * pct / 100, f"Descargando{' el audio' if part else ''}… {pct:.0f} %")
        elif line.startswith(FILE_PREFIX):
            out_file = Path(line[len(FILE_PREFIX):])
        else:
            tail = (tail + [line])[-6:]
    proc.wait()
    if proc.returncode == 0 and out_file and out_file.is_file():
        return out_file, ""
    errors = [t for t in tail if "ERROR" in t] or tail
    return None, errors[-1] if errors else "error desconocido"


def update_ytdlp() -> bool:
    if empaquetado():
        exe = _ytdlp_exe()
        if not exe.is_file():
            return False
        r = subprocess.run([str(exe), "-U"], capture_output=True, text=True, **sin_ventana())
    else:
        r = subprocess.run([sys.executable, "-m", "pip", "install", "-q", "-U", "yt-dlp"],
                           capture_output=True, text=True, **sin_ventana())
    return r.returncode == 0


def download_video(url: str, dest_dir: Path, stem: str, progress: Callable[[float, str], None]) -> Path:
    """Descarga ``url`` en ``dest_dir/stem.<ext>`` y devuelve la ruta del archivo."""
    if not valid_url(url):
        raise DownloadError("El enlace no es válido")
    if not empaquetado():
        try:
            import yt_dlp  # noqa: F401
        except ImportError as exc:
            raise DownloadError("Falta el descargador. Cierra la app y vuelve a abrirla con iniciar.bat") from exc
    dest_dir.mkdir(parents=True, exist_ok=True)
    template = str(dest_dir / f"{stem}.%(ext)s")
    progress(0.01, "Preparando la descarga…")
    path, err = _run(url, template, progress)
    if path:
        return path
    # YouTube cambia a menudo: actualizamos yt-dlp y reintentamos una vez.
    progress(0.02, "Actualizando el descargador y reintentando…")
    if update_ytdlp():
        path, err = _run(url, template, progress)
        if path:
            return path
    err = re.sub(r"^ERROR:\s*", "", err)
    raise DownloadError(f"No se pudo descargar el vídeo: {err}")
