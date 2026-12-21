# VolleyTrack 🏐

Estadísticas de voleibol a partir del vídeo de tus partidos, **en tu propio ordenador y gratis**.
Pensado para entrenadores de equipos pequeños que no pueden pagar Hudl, Balltime o DataVolley.

- **Etiquetado rápido con el teclado**, al estilo DataVolley: `7A#` = la número 7 ataca y hace punto.
- **IA que ve el vídeo**: encuentra los rallies, sigue el balón y a los jugadores y te **propone** cada acción
  (saque, recepción, colocación, ataque, bloqueo, defensa y si acabó en punto o error). Tú aceptas o corriges.
- **Estadísticas completas**: por jugador, por equipo, side-out y break por rotación, evolución del marcador,
  origen de los puntos y mapas de calor de saques y ataques por zonas.
- **Vídeo de cada estadística**: pulsa un número (por ejemplo, los ataques fallados de la 9) y la app te enseña esas jugadas;
  con un botón creas un MP4 con todas ellas.
- **Compartir sin servidores**: el informe es un único archivo HTML que se abre en cualquier móvil (WhatsApp, correo,
  o PDF). Opcionalmente, publícalo gratis en GitHub Pages con un enlace.
- **Temporada**: acumulado de todos los partidos y tendencias.
- **Programa de Windows** (`VolleyTrack.exe`): se abre en su propia ventana, sin navegador, y funciona sin internet.
  La IA viene dentro y se ejecuta en tu ordenador.
- **En directo**: apunta el partido sin vídeo, con botones grandes.

Todo se guarda en la carpeta `datos/` (una base de datos SQLite y tus vídeos). No se sube nada a internet salvo
que tú publiques un informe.

## Instalación y uso (Windows)

### Programa (recomendado)

1. Descarga `VolleyTrack-windows.zip` de la última versión en
   [Releases](https://github.com/SergioListe364/volleytrack/releases) y descomprímelo donde quieras
   (también vale un disco externo).
2. Abre **`VolleyTrack.exe`**. No hace falta instalar Python ni nada más: la ventana del programa usa
   WebView2, que ya viene con Windows 10 y 11.

Tus datos se guardan en la carpeta `datos`, junto a `VolleyTrack.exe`. Para hacer copia de seguridad o
llevarlos a otro PC, copia esa carpeta. Si algo falla al abrir, mira `datos\registro.txt`.

### Crear el programa tú mismo

Con Python 3.10 o superior instalado, haz doble clic en **`crear-exe.bat`**. Prepara todo (la primera vez descarga
1-2 GB), crea el programa en la carpeta `programa` y pone un acceso directo **VolleyTrack** en el escritorio.
Vuelve a ejecutarlo después de actualizar el código; los datos no se tocan. Si `programa` está dentro de la
carpeta del proyecto, usa los datos que ya tenías en `datos`.

### Desde el código (para desarrollar)

`iniciar.bat` prepara un entorno de Python por ordenador (`.venv-NOMBRE_DEL_PC`) y abre la misma ventana.
`instalar-ia.bat` añade la IA completa a ese entorno. Con `iniciar.bat --navegador` se abre en el navegador.
En macOS o Linux: `./iniciar.sh`.

### Modo En directo

Para apuntar un partido sin vídeo (por ejemplo, con el portátil en la banda): crea el partido con **En directo**, pulsa *Empezar* y, en cada
jugada, toca dorsal → fundamento → valoración. Las acciones que acaban el punto (ace, punto de ataque o bloqueo,
errores) suman el punto solas; si el rally acaba de otra forma, pulsa *+1* en el equipo que lo gana.

La primera vez que arranca, la app carga como ejemplo el equipo sénior masculino del CV Megatoxos (2ª División gallega 2026/27) con su plantilla,
el calendario y los resultados oficiales de la federación. Después puedes cargar el vídeo de
cualquier partido para etiquetarlo y analizarlo. Cada partido admite también un **resultado oficial**
por sets (en Ajustes del partido), que cuenta en la temporada aunque el partido no esté etiquetado.
Si lo borras, no vuelve a aparecer; para recuperarlo, borra todos los equipos y pulsa
**«Ver el ejemplo: CV Megatoxos»** en el Panel.

## Flujo de trabajo

1. **Equipo**: crea tu equipo y la plantilla con los dorsales.
2. **Partido**: crea el partido y carga el vídeo: pega el **enlace de YouTube** y la app lo descarga
   (hasta 1080p), o elige un archivo del ordenador. Descarga solo vídeos que tengas derecho a usar,
   como los de tu propio equipo. Si no se puede reproducir (por ejemplo vídeos HEVC
   de iPhone), la app te ofrece convertirlo.
3. **Ajustes del partido**:
   - *Calibrar el campo*: marca las 4 esquinas en el vídeo. La IA lo necesita para saber de qué equipo es cada toque.
   - *Inicio y final del partido*: pausa justo antes del primer saque y pulsa «Empieza aquí» (y «Acaba aquí» al
     final). La IA no analiza lo de fuera. Si no lo marcas, intenta quitar sola el calentamiento.
   - *Marcador en el vídeo*: si se ve un marcador de puntos, enmárcalo con dos clics. La IA mira cuándo cambia para
     saber cuándo acaba cada punto (y si se le escapó alguno) y cuándo empieza y acaba el partido.
   - *Alineación inicial* de cada set (P1 a P6 y quién saca), para calcular las rotaciones. Con ella, la IA
     también dice qué jugador hace cada acción.
4. **Etiquetar**: reproduce y escribe códigos (ver abajo). Marca el inicio de cada set con «Empieza un set aquí».
   Haz clic en el campo pequeño para indicar dónde cae el balón (para los mapas de calor).
5. **Sugerencias IA**: pulsa *Analizar vídeo* y espera (de 20 a 90 min por partido sin tarjeta gráfica). La IA:
   - encuentra los rallies y, si no los has marcado, **dónde empieza cada set** (por los descansos largos);
   - sigue el balón, detecta los toques y deduce el fundamento de cada uno (saque, recepción, colocación,
     ataque, bloqueo, defensa); si no vio el saque, lo añade;
   - decide **quién gana cada punto** por el bote del balón y por quién saca en el rally siguiente;
   - con la alineación (y los cambios) dice **qué jugador** hace cada acción: saca quien está en P1, coloca el
     colocador en pista y el resto se asigna por la zona del campo;
   - guarda las pausas largas dentro de un set (posibles cambios o tiempos muertos).

   **Las estadísticas salen solas** con todo eso. Revisar es opcional y afina los números: `↑`/`↓` para moverte,
   `Intro` para aceptar, `Supr` para descartar. En Estadísticas, el interruptor *Contar lo que propone la IA sin
   revisar* permite ver solo lo revisado. La calidad *Precisa* usa un modelo mayor que ve mejor el balón (más lenta).
6. **Cambios de jugadores**: al analizar, la IA busca en cada parada entre rallies a dos personas juntas en la
   zona de cambios (junto a nuestra banda, entre la red y la línea de 3 m) con el resto del equipo en el campo.
   Si lo ve, la app te pregunta **quién entra y por quién** (con el vídeo de ese momento) y actualiza la
   alineación desde ahí: el que entra ocupa el sitio del que sale, así que la rotación sigue y los saques y demás
   acciones pasan al jugador correcto. Si no fue un cambio, pulsa *No hubo cambio*. Sin la IA completa (YOLO)
   pregunta en las pausas largas de cada set. También puedes apuntar un cambio con el botón **Cambio** en
   Etiquetar y En directo, y si apuntas un dorsal que no está en pista te pregunta por quién ha entrado.
   Los cambios de cada set se ven y se borran en *Ajustes del partido*.
7. **Estadísticas**: consulta, pulsa números para ver las jugadas y exporta el informe.

### Códigos de etiquetado

`[a][dorsal]FUNDAMENTO[valoración]` — la `a` delante indica el **rival**.

| Fundamento | | Valoración | |
|---|---|---|---|
| `S` saque | | `#` perfecto / punto | |
| `R` recepción | | `+` positivo | |
| `E` colocación | | `!` regular (por defecto) | |
| `A` ataque | | `-` negativo | |
| `B` bloqueo | | `/` pobre (ataque: bloqueado) | |
| `D` defensa | | `=` error | |
| `F` balón fácil | | | |

Ejemplos: `7A#`, `4R+`, `S=` (error de saque sin indicar quién), `a10A#` (punto de ataque del rival 10).

Teclas: `Espacio` reproducir/pausar · `←`/`→` 2 s (con `Mayús` 10 s) · `↑`/`↓` velocidad ·
`Ctrl+Z` borra la última acción · `P`/`O` con el cuadro vacío: punto nuestro/rival cuando el rally acaba sin acción etiquetada.

### Indicadores

- **Side-out**: % de puntos ganados cuando saca el rival. **Break**: % ganados con nuestro saque.
- **Eficacia de ataque**: (puntos − errores − bloqueados) ÷ ataques. **Eficacia de saque**: (aces − errores) ÷ saques.
- **Recepción**: % perfecta (`#`), % positiva (`#` y `+`) y media en escala 0-3.
- El marcador, quién saca y la rotación se deducen de las acciones: un `#` en saque/ataque/bloqueo es punto
  del que lo hace y un `=` es punto del contrario.

## Cómo funciona la IA

1. **Rallies**: mide cuánto se mueve la imagen (dentro del campo, si está calibrado). Durante el juego hay
   mucho más movimiento que entre puntos; un umbral adaptativo separa ambos.
2. **Balón y jugadores**: con YOLO (modelo `yolo11n`, se descarga solo la primera vez) o, sin él, buscando
   manchas pequeñas, redondas y rápidas. Un seguimiento con velocidad constante descarta falsos positivos.
3. **Toques**: cambios bruscos de dirección del balón. El equipo sale del campo en el que pisa el jugador más cercano.
4. **Acciones**: el orden de los toques (saque → recepción → colocación → ataque → defensa/bloqueo…) y, para la
   última, si el balón bota dentro del campo contrario (punto) o fuera/en el propio (error).

Precisión esperable con cámara desde la grada: los rallies se detectan bien; los toques y el equipo, razonablemente
(mejor cuanto más alta y quieta esté la cámara); **el dorsal de quien toca hay que ponerlo a mano**. Por eso todo lo de la IA
llega como sugerencia.

## Compartir con un enlace (GitHub Pages)

1. Crea un repositorio **público** vacío en GitHub, por ejemplo `volleytrack-informes`.
2. Pega su dirección en *Ajustes* de la app.
3. En las estadísticas pulsa *Publicar enlace*. La app usa el `git` de tu ordenador con tu cuenta.
4. La primera vez, en GitHub: *Settings → Pages → Branch: `gh-pages`*.

Lo publicado lo puede ver cualquiera con el enlace.

## Para desarrolladores

```bash
python -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
.venv/bin/python -m pytest          # pruebas (incluye un vídeo sintético para la IA)
.venv/bin/python -m volleytrack     # abre la ventana del programa (--navegador: en el navegador)
```

Estructura:

- `volleytrack/app.py` — API local (FastAPI) y servidor de la interfaz.
- `volleytrack/stats.py` — marcador, rotaciones e indicadores.
- `volleytrack/ai/` — vídeo, rallies, detección, seguimiento, toques y el análisis completo.
- `volleytrack/report.py` — datos del informe y exportación HTML; `publish.py` — GitHub Pages.
- `volleytrack/static/` — interfaz web sin dependencias ni compilación; `report.js` dibuja el informe
  tanto en la app como en el HTML exportado.

Licencias de terceros: `ultralytics` (YOLO) es AGPL-3.0; si algún día quieres vender la app, revisa esa licencia o
sustituye el detector.
