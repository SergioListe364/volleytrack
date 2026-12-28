# 03_construccion: escribir el código

Un trabajo: hacer lo que dice el plan aprobado.

## Inputs
- Working: `../02_diseno/output/NN-nombre.md`, aprobado

Do NOT load: archivos fuera de los que nombra el plan, salvo para seguir una dependencia.

## Skills
- `ponytail`: siempre
- `tdd`: en lógica, cálculos, datos guardados y permisos

## Process
1. Construye las partes en el orden del plan, con un commit por parte que funcione, y márcala `[hecha]` en el plan.
2. Tras cada parte, la prueba rápida de `CLAUDE.md`.
3. Si el plan resulta equivocado, corrígelo en su archivo; si cambia el alcance, vuelve a pedir el visto bueno.

## Outputs
- código -> `../../volleytrack/` y sus pruebas en `../../tests/`

## Check
`.venv\Scripts\python -m pytest -q` termina sin errores y todas las partes del plan constan como `[hecha]`.
