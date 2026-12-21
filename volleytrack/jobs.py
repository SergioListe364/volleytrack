"""Tareas largas (análisis con IA, clips, conversión) en segundo plano."""
from __future__ import annotations

import queue
import threading
import time
import traceback
from typing import Any, Callable

from .db import Database
from .sistema import mantener_despierto

Task = Callable[[Callable[[float, str], None]], str]


class JobRunner:
    """Un único hilo trabajador: las tareas pesadas se hacen de una en una."""

    def __init__(self, db: Database):
        self.db = db
        # Las tareas que estaban a medias cuando se cerró la app ya no las ejecuta nadie:
        # se marcan como interrumpidas para que se puedan volver a lanzar.
        self.db.run(
            "UPDATE jobs SET status='error', message=?, finished_at=datetime('now') "
            "WHERE status IN ('pending', 'running')",
            ("Se interrumpió al cerrar VolleyTrack. Vuelve a lanzarlo.",),
        )
        self.q: queue.Queue[tuple[int, Task]] = queue.Queue()
        self.thread = threading.Thread(target=self._loop, name="volleytrack-jobs", daemon=True)
        self.thread.start()

    def submit(self, match_id: int, kind: str, task: Task) -> int:
        job_id = self.db.insert("jobs", {"match_id": match_id, "kind": kind, "message": "En cola…"})
        self.q.put((job_id, task))
        return job_id

    def get(self, job_id: int) -> dict[str, Any] | None:
        return self.db.one("SELECT * FROM jobs WHERE id = ?", (job_id,))

    def wait(self, job_id: int, timeout: float = 600) -> dict[str, Any] | None:
        end = time.time() + timeout
        while time.time() < end:
            job = self.get(job_id)
            if job and job["status"] in ("done", "error"):
                return job
            time.sleep(0.05)
        return self.get(job_id)

    def _loop(self) -> None:
        while True:
            job_id, task = self.q.get()
            last = [0.0]

            def progress(p: float, msg: str) -> None:
                now = time.time()
                if now - last[0] < 0.5 and p < 1.0:
                    return
                last[0] = now
                self.db.update("jobs", job_id, {"progress": round(float(p), 3), "message": msg})

            self.db.update("jobs", job_id, {"status": "running", "message": "Empezando…"})
            mantener_despierto(True)
            try:
                message = task(progress)
                self.db.run(
                    "UPDATE jobs SET status='done', progress=1, message=?, finished_at=datetime('now') WHERE id=?",
                    (message or "Hecho", job_id),
                )
            except Exception as exc:  # noqa: BLE001 - se muestra al usuario
                traceback.print_exc()
                self.db.run(
                    "UPDATE jobs SET status='error', message=?, finished_at=datetime('now') WHERE id=?",
                    (f"Error: {exc}", job_id),
                )
            finally:
                mantener_despierto(False)
                self.q.task_done()
