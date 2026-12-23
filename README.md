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
  o PDF desde el navegador). Opcionalmente, publícalo gratis en GitHub Pages con un enlace.
- **Temporada**: acumulado de todos los partidos y tendencias.
- **Web en PC y móvil**: se usa en el navegador del ordenador y también desde el móvil por la wifi
  (con un código QR).
- **En directo**: apunta el partido desde el móvil en la banda, sin vídeo, con botones grandes.

Todo se guarda en la carpeta `datos/` (una base de datos SQLite y tus vídeos). No se sube nada a internet salvo
que tú publiques un informe.

## Instalación y uso (Windows)

1. Instala **Python 3.10 o superior** desde <https://www.python.org/downloads/> y marca
   **«Add python.exe to PATH»** durante la instalación.
2. Descarga este repositorio (botón verde *Code → Download ZIP*) y descomprímelo.
3. Haz doble clic en **`iniciar.bat`**. La primera vez tarda unos minutos en preparar todo.
   Se abrirá el navegador en <http://127.0.0.1:8765>.
   La IA de voleibol viene incluida (pesa 9 MB y se descarga sola la primera vez que analizas un vídeo).
4. (Opcional) `instalar-ia.bat` instala además YOLO (1-2 GB), que solo se usa como respaldo.

En macOS o Linux: `./iniciar.sh`.

Puedes llevar la carpeta en un disco externo y usarla en varios ordenadores: cada PC prepara su propio
entorno de Python (`.venv-NOMBRE_DEL_PC`) la primera vez que abres `iniciar.bat` en él. Si quieres la IA
completa en ese PC, ejecuta también `instalar-ia.bat` (con la app cerrada).

La app se abre en una pestaña de tu navegador. Si prefieres una ventana aparte, sin pestañas,
arráncala con `iniciar.bat --ventana`.

### Usarla desde el móvil

1. En el ordenador, abre la app con **`iniciar-con-movil.bat`** (si Windows pregunta por el firewall, permite
   las redes privadas).
2. Ve a *Ajustes → Conectar el móvil* y escanea el código QR con el móvil, conectado a la **misma wifi**.
3. En el móvil: *Añadir a pantalla de inicio* (Android: menú ⋮ · iPhone: botón Compartir) para tenerla como app.

El código QR lleva una clave: sin ella nadie más de la red puede entrar. Todo sigue guardándose en el ordenador.

### Modo En directo

Para apuntar un partido sin vídeo desde la banda: crea el partido con **En directo**, pulsa *Empezar* y, en cada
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
   como los de tu propio equipo. Si el navegador no puede reproducirlo (por ejemplo vídeos HEVC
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
5. **Sugerencias IA**: pulsa *Analizar vídeo* y espera (unos 20-40 min por partido de 1 h, sin tarjeta gráfica). La IA:
   - encuentra los rallies y, si no los has marcado, **dónde empieza cada set** (por los descansos largos);
   - sigue el balón, detecta los toques y deduce el fundamento de cada uno (saque, recepción, colocación,
     ataque, bloqueo, defensa); si no vio el saque, lo añade;
   - decide **quién gana cada punto** por el bote del balón y por quién saca en el rally siguiente;
   - con la alineación (y los cambios) dice **qué jugador** hace cada acción: mira dónde está cada uno antes del
     saque, le asigna su puesto (P1 a P6) y lo sigue durante el rally; la rotación sale de quién saca en cada punto;
   - guarda las pausas largas dentro de un set (posibles cambios o tiempos muertos).

   **Las estadísticas salen solas** con todo eso. Revisar es opcional y afina los números: `↑`/`↓` para moverte,
   `Intro` para aceptar, `Supr` para descartar. En Estadísticas, el interruptor *Contar lo que propone la IA sin
   revisar* permite ver solo lo revisado. La calidad *Rápida* analiza la mitad de imágenes (tarda la mitad y acierta algo menos).
6. **Cambios de jugadores**: al analizar, la IA busca en cada parada entre rallies a dos personas juntas en la
   zona de cambios (junto a nuestra banda, entre la red y la línea de 3 m) con el resto del equipo en el campo.
   Si lo ve, la app te pregunta **quién entra y por quién** (con el vídeo de ese momento) y actualiza la
   alineación desde ahí: el que entra ocupa el sitio del que sale, así que la rotación sigue y los saques y demás
   acciones pasan al jugador correcto. Si no fue un cambio, pulsa *No hubo cambio*. Si la IA no ve jugadores,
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
2. **Balón, jugadores y toques**: un modelo entrenado solo con vídeos de voleibol
   ([RAVEL-VB](https://github.com/asigatchov/fast-volleyball-tracking-inference) de Alexander Sigatchov, licencia MIT)
   mira 9 imágenes seguidas y dice dónde está el balón, dónde está cada jugador (con un número que se mantiene) y
   **quién está tocando el balón**. Funciona con `onnxruntime`, sin tarjeta gráfica. En un vídeo real de pabellón
   encuentra el balón en el 80 % de las imágenes en que se ve, frente al 14 % de YOLO (`yolo11n`), que queda como respaldo.
3. **Lectura del rally con las reglas**: de todos los toques posibles elige la secuencia que mejor cumple el
   reglamento (saque desde detrás de la línea, como mucho 3 toques por lado, el bloqueo no cuenta, nadie toca dos
   veces seguidas) y la altura y velocidad de cada toque (una colocación es suave y alta; un ataque, fuerte y arriba).
   Si falta un toque, lo supone. Así salen el equipo y el fundamento de cada toque.
4. **Quién gana el punto**: el bote del balón (comprobando con su tamaño que de verdad toca el suelo y con cuidado
   cerca de las líneas) y, sobre todo, **quién saca en el rally siguiente**. Después se corrige el marcador entero
   para que sea coherente.
5. **Jugadores**: la posición de cada uno antes del saque da su puesto en la rotación; se le sigue durante el rally.

### Cuánto acierta

Se mide con un simulador (`bench/`) que juega partidos enteros con física del balón, rotaciones y los errores
típicos del detector (toques que no ve, toques dobles, toques atribuidos al compañero de al lado), y compara lo
que entiende la IA con lo que pasó de verdad. Dos partidos por cámara:

| Cámara | Ganador del punto | Equipo del toque | Fundamento | Toques encontrados (F1) | Jugador |
|---|---|---|---|---|---|
| Detrás del fondo, baja | 98 % | 98 % | 94 % | 90 % | 78 % |
| Detrás del fondo, alta | 98 % | 98 % | 93 % | 89 % | 65 % |
| Lateral | 100 % | 99 % | 95 % | 91 % | 76 % |
| Esquina | 99 % | 98 % | 93 % | 89 % | 78 % |

Antes de este cambio el ganador del punto acertaba el 53-76 % y el jugador el 6-24 %. Un simulador no es un vídeo
real: las cifras reales serán algo peores, sobre todo con cámara mala o gente delante. Por eso todo lo de la IA llega
como sugerencia y se corrige con una tecla.

Para medirlo tú: `.venv/bin/python -m bench.evaluate --partidos 2 --camara lateral --confusion`.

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
.venv/bin/python -m volleytrack     # arranca en http://127.0.0.1:8765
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
