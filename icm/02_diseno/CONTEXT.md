# 02_diseno: decidir cómo se hace

Un trabajo: cerrar la solución y el plan antes de programar.

## Inputs
- Working: `../01_analisis/output/NN-nombre.md`
- Reference: `../../CLAUDE.md`: dónde está cada cosa

## Skills
- `frontend-design`: si hay una pantalla nueva o un cambio visual
- `llm-council`: solo en una decisión importante y difícil de deshacer

## Process
1. Elige la solución más pequeña que cumpla los criterios y anota qué se descarta y por qué.
2. Escribe el plan: partes en orden, archivos que toca cada una y cómo se comprueba. Si toca la IA, mide antes con `bench.evaluate` y apunta la cifra de partida.
3. Enséñaselo al usuario en breve.

## Outputs
- `NN-nombre.md` -> `output/`; la primera línea es el estado: `pendiente` o `aprobado: AAAA-MM-DD`

## Check
El usuario ha dado el visto bueno al plan.
