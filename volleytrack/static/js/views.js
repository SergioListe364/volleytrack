// Pantallas de inicio, equipo, temporada, ajustes y ayuda.
import { api, esc, toast, modal, playerName } from "./util.js";

const POSITIONS = ["", "Colocador/a", "Opuesto/a", "Receptor/a", "Central", "Líbero", "Universal"];

export async function homeView(root) {
  const [teams, matches] = await Promise.all([api("/api/teams"), api("/api/matches")]);
  const today = new Date().toISOString().slice(0, 10);
  root.innerHTML = `
  <div class="page">
    ${teams.length ? "" : `
    <section class="card hero">
      <h1>Bienvenido a VolleyTrack</h1>
      <p>Analiza los partidos de tu equipo a partir del vídeo: etiqueta las jugadas con el teclado, deja que la IA te proponga las acciones
      y obtén estadísticas por jugador, rotación y zona que puedes compartir.</p>
      <ol>
        <li>Crea tu equipo y añade la plantilla.</li>
        <li>Crea un partido y carga el vídeo (grabado desde la grada o detrás del campo).</li>
        <li>Etiqueta o analiza con IA, revisa y mira las estadísticas.</li>
      </ol>
      <p><button class="btn ghost" id="demo">Ver un partido de ejemplo</button></p>
    </section>`}
    <div class="grid2">
      <section class="card">
        <div class="row between"><h2>Equipos</h2></div>
        <ul class="list">
          ${teams.map((t) => `
            <li>
              <span class="swatch" style="background:${esc(t.color)}"></span>
              <a href="#/equipo/${t.id}"><strong>${esc(t.name)}</strong></a>
              <span class="muted">${t.n_players} jugadores · ${t.n_matches} partidos</span>
              <span class="grow"></span>
              <a class="btn small ghost" href="#/temporada/${t.id}">Temporada</a>
            </li>`).join("") || `<li class="muted">Aún no hay equipos.</li>`}
        </ul>
        <form id="new-team" class="row wrap">
          <input name="name" placeholder="Nombre del equipo" required maxlength="80">
          <input name="color" type="color" value="#257de0" title="Color del equipo">
          <button class="btn">Crear equipo</button>
        </form>
      </section>
      <section class="card">
        <h2>Nuevo partido</h2>
        ${teams.length ? `
        <form id="new-match" class="form">
          <label>Equipo <select name="team_id">${teams.map((t) => `<option value="${t.id}">${esc(t.name)}</option>`).join("")}</select></label>
          <label>Rival <input name="opponent" required placeholder="Nombre del rival"></label>
          <label>Fecha <input name="date" type="date" value="${today}"></label>
          <label>Competición / nota <input name="title" placeholder="Liga, jornada 5…"></label>
          <button class="btn">Crear partido</button>
        </form>` : `<p class="muted">Crea primero un equipo.</p>`}
      </section>
    </div>
    <section class="card">
      <h2>Partidos</h2>
      <table class="table">
        <thead><tr><th>Fecha</th><th>Partido</th><th>Vídeo</th><th>Acciones</th><th>Sugerencias IA</th><th></th></tr></thead>
        <tbody>
        ${matches.map((m) => `
          <tr>
            <td>${esc(m.date)}</td>
            <td><span class="swatch" style="background:${esc(m.team_color)}"></span> ${esc(m.team_name)} <span class="muted">vs</span> ${esc(m.opponent)}
              ${m.title ? `<div class="muted small">${esc(m.title)}</div>` : ""}</td>
            <td>${m.has_video ? "Sí" : `<span class="muted">No</span>`}</td>
            <td>${m.n_events}</td>
            <td>${m.n_suggested ? `<span class="pill warn">${m.n_suggested} por revisar</span>` : "–"}</td>
            <td class="right"><a class="btn small" href="#/partido/${m.id}">Abrir</a>
              <a class="btn small ghost" href="#/partido/${m.id}/stats">Estadísticas</a></td>
          </tr>`).join("") || `<tr><td colspan="6" class="muted">Todavía no hay partidos.</td></tr>`}
        </tbody>
      </table>
    </section>
  </div>`;

  root.querySelector("#demo")?.addEventListener("click", async () => {
    const { match_id } = await api("/api/demo", { method: "POST" });
    toast("Partido de ejemplo creado (datos simulados)");
    location.hash = `#/partido/${match_id}/stats`;
  });
  root.querySelector("#new-team").addEventListener("submit", async (e) => {
    e.preventDefault();
    const f = new FormData(e.target);
    const t = await api("/api/teams", { method: "POST", body: { name: f.get("name"), color: f.get("color") } });
    location.hash = `#/equipo/${t.id}`;
  });
  root.querySelector("#new-match")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    const f = Object.fromEntries(new FormData(e.target));
    f.team_id = parseInt(f.team_id, 10);
    const m = await api("/api/matches", { method: "POST", body: f });
    location.hash = `#/partido/${m.id}/ajustes`;
  });
}

export async function teamView(root, id) {
  const teams = await api("/api/teams");
  const team = teams.find((t) => t.id === Number(id));
  if (!team) throw new Error("Equipo no encontrado");

  async function draw() {
    const players = await api(`/api/teams/${id}/players`);
    root.innerHTML = `
    <div class="page">
      <p><a href="#/">← Inicio</a></p>
      <section class="card">
        <form id="team-form" class="row wrap">
          <input name="name" value="${esc(team.name)}" required maxlength="80" class="title-input">
          <input name="color" type="color" value="${esc(team.color)}">
          <button class="btn ghost">Guardar</button>
          <span class="grow"></span>
          <a class="btn" href="#/temporada/${id}">Estadísticas de temporada</a>
          <button type="button" class="btn danger ghost" id="del-team">Borrar equipo</button>
        </form>
      </section>
      <section class="card">
        <h2>Plantilla</h2>
        <p class="muted">El dorsal es lo que escribirás al etiquetar (por ejemplo <kbd>7A#</kbd> = ataque punto de la número 7).</p>
        <table class="table">
          <thead><tr><th>Dorsal</th><th>Nombre</th><th>Posición</th><th></th></tr></thead>
          <tbody>
          ${players.map((p) => `
            <tr data-id="${p.id}">
              <td><input type="number" min="0" max="99" name="number" value="${p.number}" class="num"></td>
              <td><input name="name" value="${esc(p.name)}"></td>
              <td><select name="position">${POSITIONS.map((x) => `<option ${x === p.position ? "selected" : ""}>${esc(x)}</option>`).join("")}</select></td>
              <td class="right"><button class="btn small ghost save">Guardar</button> <button class="btn small danger ghost del">Quitar</button></td>
            </tr>`).join("")}
          </tbody>
          <tfoot>
            <tr id="new-player">
              <td><input type="number" min="0" max="99" name="number" placeholder="Nº" class="num" required></td>
              <td><input name="name" placeholder="Nombre"></td>
              <td><select name="position">${POSITIONS.map((x) => `<option>${esc(x)}</option>`).join("")}</select></td>
              <td class="right"><button class="btn small" id="add-player">Añadir</button></td>
            </tr>
          </tfoot>
        </table>
      </section>
    </div>`;

    const rowData = (tr) => ({
      number: parseInt(tr.querySelector("[name=number]").value, 10),
      name: tr.querySelector("[name=name]").value,
      position: tr.querySelector("[name=position]").value,
    });
    root.querySelector("#team-form").addEventListener("submit", async (e) => {
      e.preventDefault();
      const f = Object.fromEntries(new FormData(e.target));
      Object.assign(team, await api(`/api/teams/${id}`, { method: "PUT", body: f }));
      toast("Equipo guardado");
    });
    root.querySelector("#del-team").addEventListener("click", async () => {
      if (!confirm("¿Borrar el equipo con todos sus partidos y estadísticas? No se puede deshacer.")) return;
      await api(`/api/teams/${id}`, { method: "DELETE" });
      location.hash = "#/";
    });
    const addPlayer = async () => {
      const tr = root.querySelector("#new-player");
      const d = rowData(tr);
      if (isNaN(d.number)) return toast("Pon el dorsal", "error");
      try {
        await api(`/api/teams/${id}/players`, { method: "POST", body: d });
        await draw();
        root.querySelector("#new-player [name=number]").focus();
      } catch (err) { toast(err.message, "error"); }
    };
    root.querySelector("#add-player").addEventListener("click", addPlayer);
    root.querySelector("#new-player").addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); addPlayer(); } });
    root.querySelectorAll("tbody tr[data-id]").forEach((tr) => {
      tr.querySelector(".save").addEventListener("click", async () => {
        try { await api(`/api/players/${tr.dataset.id}`, { method: "PUT", body: rowData(tr) }); toast("Guardado"); } catch (err) { toast(err.message, "error"); }
      });
      tr.querySelector(".del").addEventListener("click", async () => {
        if (!confirm("¿Quitar de la plantilla? Sus acciones quedarán como «sin asignar».")) return;
        await api(`/api/players/${tr.dataset.id}`, { method: "DELETE" });
        draw();
      });
    });
  }
  await draw();
}

export async function seasonView(root, id) {
  const data = await api(`/api/teams/${id}/season`);
  root.innerHTML = `
  <div class="page">
    <div class="row between wrap">
      <a href="#/equipo/${id}">← ${esc(data.team.name)}</a>
      <div class="row">${exportButtons()}</div>
    </div>
    <div id="report"></div>
  </div>`;
  window.VolleyReport.render(root.querySelector("#report"), data, {});
  wireExport(root, `/api/teams/${id}/export`);
}

export function exportButtons() {
  return `<button class="btn" data-export="file">Exportar informe (HTML)</button>
          <button class="btn ghost" data-export="publish" title="Sube el informe a tu GitHub Pages (gratis)">Publicar enlace</button>`;
}

export function wireExport(root, url) {
  root.querySelectorAll("[data-export]").forEach((btn) =>
    btn.addEventListener("click", async () => {
      const publish = btn.dataset.export === "publish";
      btn.disabled = true;
      const old = btn.textContent;
      btn.textContent = publish ? "Publicando…" : "Exportando…";
      try {
        const res = await api(url, { method: "POST", body: { publish } });
        modal(`
          <h2>${publish ? "Informe publicado" : "Informe listo"}</h2>
          <p>Es un único archivo HTML que se abre en cualquier móvil u ordenador, sin conexión. Puedes mandarlo por WhatsApp o correo,
          o guardarlo en PDF desde el navegador (Imprimir → Guardar como PDF).</p>
          <p class="muted small">Guardado en: <code>${esc(res.file)}</code></p>
          ${res.published_url ? `<p>Enlace público: <a href="${esc(res.published_url)}" target="_blank" rel="noopener">${esc(res.published_url)}</a>
            <br><span class="muted small">GitHub Pages puede tardar un minuto en mostrarlo.</span></p>` : ""}
          <div class="row"><a class="btn" href="${esc(res.url)}" target="_blank" rel="noopener">Abrir informe</a>
          <a class="btn ghost" href="${esc(res.url)}" download>Descargar</a>
          ${res.published_url ? `<button class="btn ghost" id="copy">Copiar enlace</button>` : ""}
          <button class="btn ghost" data-close>Cerrar</button></div>`,
          (m, close) => {
            m.querySelector("[data-close]").addEventListener("click", close);
            m.querySelector("#copy")?.addEventListener("click", () => {
              navigator.clipboard.writeText(res.published_url);
              toast("Enlace copiado");
            });
          });
      } catch (err) {
        toast(err.message, "error", 8000);
        if (publish && /Configura/.test(err.message)) location.hash = "#/ajustes";
      } finally {
        btn.disabled = false;
        btn.textContent = old;
      }
    })
  );
}

export async function settingsView(root) {
  const [info, settings] = await Promise.all([api("/api/info"), api("/api/settings")]);
  const ok = (v) => (v ? `<span class="pill ok">✓ Disponible</span>` : `<span class="pill warn">No instalado</span>`);
  root.innerHTML = `
  <div class="page narrow">
    <section class="card">
      <h2>Estado de la app</h2>
      <table class="table">
        <tr><td>Versión</td><td>${esc(info.version)}</td></tr>
        <tr><td>Carpeta de datos</td><td><code>${esc(info.data_dir)}</code></td></tr>
        <tr><td>Lectura de vídeo (OpenCV)</td><td>${ok(info.opencv)}</td></tr>
        <tr><td>IA de detección (YOLO)</td><td>${ok(info.yolo)} ${info.yolo ? "" : `<div class="muted small">Sin YOLO la IA solo detecta rallies y sigue el balón por movimiento.
          Instálala con <code>instalar-ia.bat</code> (Windows) o <code>pip install -r requirements-ia.txt</code>.</div>`}</td></tr>
        <tr><td>Cortes de vídeo (ffmpeg)</td><td>${ok(info.ffmpeg)}</td></tr>
      </table>
      <p class="muted small">Para hacer copia de seguridad, copia la carpeta de datos entera.</p>
    </section>
    <section class="card">
      <h2>Compartir con un enlace (GitHub Pages, gratis)</h2>
      <p>Los informes ya se pueden compartir como archivo. Si además quieres un enlace web:</p>
      <ol>
        <li>Crea en GitHub un repositorio <strong>público</strong> vacío, por ejemplo <code>volleytrack-informes</code>.</li>
        <li>En ese repositorio: <em>Settings → Pages → Branch: gh-pages</em> (aparecerá tras la primera publicación).</li>
        <li>Pega aquí su dirección. La app usará el <code>git</code> de tu ordenador con tu cuenta.</li>
      </ol>
      <form id="pages" class="row wrap">
        <input name="pages_repo" value="${esc(settings.pages_repo)}" placeholder="https://github.com/usuario/volleytrack-informes.git" class="grow">
        <button class="btn">Guardar</button>
      </form>
      ${settings.pages_url ? `<p class="muted small">Tus informes estarán en <a href="${esc(settings.pages_url)}" target="_blank" rel="noopener">${esc(settings.pages_url)}</a></p>` : ""}
      ${settings.git ? "" : `<p class="pill warn">No se encuentra git en este ordenador: instálalo desde git-scm.com para publicar.</p>`}
      <p class="muted small">Ojo: lo que publiques en GitHub Pages lo puede ver cualquiera que tenga el enlace.</p>
    </section>
  </div>`;
  root.querySelector("#pages").addEventListener("submit", async (e) => {
    e.preventDefault();
    await api("/api/settings", { method: "PUT", body: Object.fromEntries(new FormData(e.target)) });
    toast("Ajustes guardados");
    settingsView(root);
  });
}

export async function helpView(root) {
  root.innerHTML = `
  <div class="page narrow">
    <section class="card">
      <h2>Cómo etiquetar rápido</h2>
      <p>Escribe un código y pulsa <kbd>Intro</kbd>. El momento del vídeo se guarda al empezar a escribir, así que no hace falta pausar.</p>
      <table class="table">
        <tr><td><kbd>7A#</kbd></td><td>La número 7 ataca y hace punto</td></tr>
        <tr><td><kbd>4R+</kbd></td><td>La número 4 recibe positivo</td></tr>
        <tr><td><kbd>S=</kbd></td><td>Error de saque nuestro (sin indicar jugador)</td></tr>
        <tr><td><kbd>a10A#</kbd></td><td>El rival (a delante) número 10 ataca y hace punto</td></tr>
        <tr><td><kbd>aS=</kbd></td><td>Error de saque del rival</td></tr>
      </table>
      <h3>Fundamentos</h3>
      <p><kbd>S</kbd> saque · <kbd>R</kbd> recepción · <kbd>E</kbd> colocación · <kbd>A</kbd> ataque · <kbd>B</kbd> bloqueo · <kbd>D</kbd> defensa · <kbd>F</kbd> balón fácil</p>
      <h3>Valoración</h3>
      <p><kbd>#</kbd> perfecto o punto · <kbd>+</kbd> positivo · <kbd>!</kbd> regular · <kbd>-</kbd> negativo · <kbd>/</kbd> pobre (en ataque: bloqueado) · <kbd>=</kbd> error</p>
      <h3>Teclas del vídeo</h3>
      <p><kbd>Espacio</kbd> reproducir/pausar · <kbd>←</kbd>/<kbd>→</kbd> 2 s (con <kbd>Mayús</kbd> 10 s) · <kbd>↑</kbd>/<kbd>↓</kbd> velocidad ·
      <kbd>Ctrl</kbd>+<kbd>Z</kbd> borrar la última acción · <kbd>P</kbd>/<kbd>O</kbd> (con el cuadro vacío) punto para nosotros/rival cuando el rally acaba sin acción etiquetada.</p>
      <p>Tras guardar una acción, haz clic en el campo pequeño para marcar dónde cayó el balón (con <kbd>Mayús</kbd>: desde dónde salió). Así se crean los mapas de calor.</p>
    </section>
    <section class="card">
      <h2>Cómo funciona la IA</h2>
      <ol>
        <li><strong>Calibra el campo</strong> (pestaña Ajustes del partido): marca las 4 esquinas en el vídeo. Sin calibrar, la IA no sabe de qué equipo es cada toque.</li>
        <li><strong>Marca el inicio de cada set</strong> desde la pestaña de etiquetado.</li>
        <li><strong>Analiza</strong>: la IA busca los rallies por movimiento, sigue el balón y a los jugadores, detecta los toques y propone saque, recepción,
        colocación, ataque, bloqueo y defensa, y si el último balón fue punto o error.</li>
        <li><strong>Revisa</strong> en la pestaña Sugerencias: acepta, corrige el dorsal o la valoración, o descarta. Solo cuenta lo aceptado.</li>
      </ol>
      <p class="muted">Desde la grada la IA acierta bien los rallies y razonablemente el balón; el dorsal de quien toca hay que ponerlo a mano.
      Cuanto más alta y fija esté la cámara, mejor.</p>
    </section>
    <section class="card">
      <h2>Indicadores</h2>
      <ul>
        <li><strong>Side-out</strong>: % de puntos ganados cuando saca el rival.</li>
        <li><strong>Break</strong>: % de puntos ganados con nuestro saque.</li>
        <li><strong>Eficacia de ataque</strong>: (puntos − errores − bloqueados) ÷ ataques.</li>
        <li><strong>Eficacia de saque</strong>: (aces − errores) ÷ saques.</li>
        <li><strong>Recepción</strong>: % perfecta (#), % positiva (# y +) y media 0-3 (#=3, + y !=2, - =1, / =0,5, error=0).</li>
      </ul>
    </section>
  </div>`;
}

export { playerName };
