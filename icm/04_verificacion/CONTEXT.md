# 04_verificacion: probarlo de verdad y cerrarlo

Un trabajo: usar lo construido y anotar qué funciona y qué no.

## Inputs
- Working: `../01_analisis/output/NN-nombre.md`: los criterios de aceptación
- Working: el diff del trabajo

## Skills
- `code-review`: siempre, sobre el diff
- `run`: para abrir la aplicación
- `diagnosing-bugs`: si algo falla y la causa no está clara

## Process
1. Prueba cada criterio de aceptación en la aplicación real: `.venv\Scripts\python -m volleytrack --navegador`. Si toca la IA, repite la medición y compara con la de `02_diseno`.
2. Lo que falle vuelve a `03_construccion`.
3. Actualiza los documentos que el cambio deje desfasados: `README.md`.

## Outputs
- `NN-nombre.md` -> `output/`; la primera línea es `pass` o `fail: <motivo>`; debajo, cada criterio con su prueba y lo que no se ha podido comprobar

## Check
`pass` solo si cada criterio se ha visto funcionar o consta por qué no se pudo probar.
