# VolleyTrack

Estadísticas de voleibol a partir de vídeo, en local y gratis. Python (FastAPI) e interfaz web sin framework. El uso y la instalación están en `README.md`.

## Comprobar cambios (Windows, desde la raíz)
- Preparar: `.venv\Scripts\python -m pip install -r requirements-dev.txt`
- Mientras trabajas: `.venv\Scripts\python -m pytest -q tests/test_<lo que toques>.py`
- Antes de cada commit, todas (1 min): `.venv\Scripts\python -m pytest -q`
- Si cambias la interfaz, ábrela y mírala: `.venv\Scripts\python -m volleytrack --navegador`
- Si cambias la precisión de la IA, mide antes y después: `.venv\Scripts\python -m bench.evaluate --partidos 2 --camara lateral --confusion`

## Dónde está cada cosa
- `icm/`: fases de toda implementación mediana o grande, con sus skills. Empieza por `icm/CONTEXT.md`.
- `volleytrack/ai/`: análisis del vídeo. `volleytrack/static/`: interfaz. `bench/`: medición de la IA con partidos simulados.
- `datos/` guarda los partidos y no va a git.
- Cada push a `main` pasa las pruebas y crea el `.exe` (`.github/workflows/exe.yml`); una etiqueta `vX.Y.Z` publica una versión.
