"""Publicación opcional y gratuita de informes en GitHub Pages.

Usa el ``git`` instalado en tu ordenador y tus credenciales de GitHub: la app
no guarda contraseñas ni tokens. Los informes se suben a la rama
``gh-pages`` del repositorio que configures (por ejemplo uno público llamado
``volleytrack-informes``) y quedan en
``https://<usuario>.github.io/<repositorio>/``.
"""
from __future__ import annotations

import html
import re
import shutil
import subprocess
from pathlib import Path

from .sistema import sin_ventana

BRANCH = "gh-pages"


def pages_url(repo_url: str) -> str | None:
    m = re.search(r"github\.com[:/]([^/]+)/([^/.]+)(?:\.git)?/?$", repo_url.strip())
    if not m:
        return None
    user, repo = m.group(1), m.group(2)
    if repo.lower() == f"{user.lower()}.github.io":
        return f"https://{user.lower()}.github.io/"
    return f"https://{user.lower()}.github.io/{repo}/"


def _git(args: list[str], cwd: Path) -> subprocess.CompletedProcess:
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, **sin_ventana(), text=True)


def build_index(folder: Path) -> None:
    items = sorted(folder.glob("informes/*.html"), key=lambda p: p.stat().st_mtime, reverse=True)
    links = "\n".join(
        f'<li><a href="informes/{html.escape(p.name)}">{html.escape(p.stem.replace("-", " "))}</a></li>' for p in items
    )
    (folder / "index.html").write_text(
        f"""<!DOCTYPE html><html lang="es"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>Informes VolleyTrack</title>
<style>body{{font-family:system-ui,sans-serif;max-width:720px;margin:2rem auto;padding:0 1rem;color:#191919}}
a{{color:#1b64be}}li{{margin:.5rem 0}}</style></head>
<body><h1>Informes VolleyTrack</h1><ul>{links}</ul></body></html>""",
        encoding="utf-8",
    )
    (folder / ".nojekyll").write_text("", encoding="utf-8")


def publish(report: Path, repo_url: str, workdir: Path) -> str:
    if not shutil.which("git"):
        raise RuntimeError("Necesitas tener git instalado para publicar en GitHub Pages")
    if not repo_url:
        raise RuntimeError("Configura primero el repositorio de GitHub Pages en Ajustes")
    workdir.parent.mkdir(parents=True, exist_ok=True)
    if not (workdir / ".git").exists():
        if workdir.exists():
            shutil.rmtree(workdir)
        subprocess.run(["git", "clone", repo_url, str(workdir)], check=True, capture_output=True, **sin_ventana(), text=True)
    _git(["fetch", "origin"], workdir)
    remote = subprocess.run(
        ["git", "ls-remote", "--heads", "origin", BRANCH], cwd=workdir, capture_output=True, **sin_ventana(), text=True
    ).stdout.strip()
    if remote:
        _git(["checkout", "-B", BRANCH, f"origin/{BRANCH}"], workdir)
    else:
        _git(["checkout", "--orphan", BRANCH], workdir)
        subprocess.run(["git", "rm", "-rf", "--quiet", "."], cwd=workdir, capture_output=True, **sin_ventana())
    (workdir / "informes").mkdir(exist_ok=True)
    shutil.copy2(report, workdir / "informes" / report.name)
    build_index(workdir)
    _git(["add", "-A"], workdir)
    status = _git(["status", "--porcelain"], workdir).stdout.strip()
    if status:
        identity: list[str] = []
        has_email = subprocess.run(["git", "config", "user.email"], cwd=workdir, capture_output=True, **sin_ventana(), text=True).stdout.strip()
        if not has_email:  # git sin configurar: firmamos como la app
            identity = ["-c", "user.name=VolleyTrack", "-c", "user.email=volleytrack@users.noreply.github.com"]
        _git([*identity, "commit", "-m", f"Informe {report.stem}"], workdir)
        _git(["push", "origin", BRANCH], workdir)
    base = pages_url(repo_url) or ""
    return f"{base}informes/{report.name}"
