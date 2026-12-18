// Pantallas de inicio, equipo, temporada, ajustes y ayuda.
import { api, esc, toast, modal, playerName, install, canInstall, initials, ICONS } from "./util.js";

const POSITIONS = ["", "Colocador/a", "Opuesto/a", "Receptor/a", "Central", "Líbero", "Universal"];

const MONTHS = ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"];

export function resultPill(m) {
  if (!m.result_sets) return "";
  const win = m.result_sets.A > m.result_sets.B;
  const partials = m.result.map(([a, b]) => `${a}-${b}`).join(" · ");
  return `<span class="pill ${win ? "win" : "loss"}" title="Resultado oficial · ${esc(partials)}">${win ? "Victoria" : "Derrota"} ${m.result_sets.A}–${m.result_sets.B}</span>`;
}

function matchRow(m) {
  const [y, mo, d] = (m.date || "").split("-");
  return `
    <div class="match-row">
      <div class="date"><b>${esc(d || "–")}</b>${esc(MONTHS[Number(mo) - 1] || "")} ${esc((y || "").slice(2))}</div>
      <div style="min-width:0">
        <div class="teams"><span class="swatch" style="background:${esc(m.team_color)}"></span> ${esc(m.team_name)} <span class="muted">vs</span> ${esc(m.opponent)}</div>
        <div class="meta">
          ${resultPill(m)}
          ${m.title ? `<span class="pill">${esc(m.title)}</span>` : ""}
          ${m.home == null ? "" : `<span class="pill">${m.home ? "Casa" : "Fuera"}</span>`}
          <span class="pill ${m.has_video ? "blue" : ""}">${m.has_video ? "Vídeo" : "Sin vídeo"}</span>
          ${m.n_events ? `<span class="pill">${m.n_events} acciones</span>` : ""}
          ${m.n_suggested ? `<span class="pill warn">${m.n_suggested} por revisar</span>` : ""}
        </div>
      </div>
      <div class="actions">
        <a class="btn small" href="#/partido/${m.id}">Analizar</a>
        <a class="btn small ghost" href="#/partido/${m.id}/stats">Estadísticas</a>
        <a class="btn small yellow" href="#/directo/${m.id}" title="Apuntar en directo desde el móvil">En directo</a>
      </div>
    </div>`;
}

export async function homeView(root) {
  const [teams, matches] = await Promise.all([api("/api/teams"), api("/api/matches")]);
  const today = new Date().toISOString().slice(0, 10);
  const totalEvents = matches.reduce((a, m) => a + m.n_events, 0);
  const pending = matches.reduce((a, m) => a + m.n_suggested, 0);
  root.innerHTML = `
  <div class="page">
    <div class="page-head">
      <div><span class="eyebrow">Panel</span><h1>Hola, entrenador</h1><p>Tus equipos, partidos y lo que queda por revisar.</p></div>
      <div class="row wrap">
        <button class="btn ghost" data-install hidden>Instalar como app</button>
        ${teams.length ? `<a class="btn" href="#nuevo" id="go-new">+ Nuevo partido</a>` : ""}
      </div>
    </div>
    <div class="kpis">
      <div class="kpi"><div class="label">Equipos</div><div class="value">${teams.length}</div></div>
      <div class="kpi"><div class="label">Partidos</div><div class="value">${matches.length}</div></div>
      <div class="kpi"><div class="label">Acciones etiquetadas</div><div class="value">${totalEvents.toLocaleString("es-ES")}</div></div>
      <div class="kpi ${pending ? "warn" : ""}"><div class="label">Sugerencias IA por revisar</div><div class="value">${pending}</div></div>
    </div>
    ${teams.length ? "" : `
    <section class="card accent">
      <span class="eyebrow">Primeros pasos</span>
      <h2 style="margin-top:6px">Empieza en tres pasos</h2>
      <ol>
        <li>Crea tu equipo y añade la plantilla con los dorsales.</li>
        <li>Crea un partido y carga el vídeo, o apúntalo en directo desde el móvil.</li>
        <li>Etiqueta o deja que la IA proponga las acciones, revisa y mira las estadísticas.</li>
      </ol>
      <button class="btn yellow" id="demo">Ver el ejemplo: CV Megatoxo</button>
      <p class="muted small">Carga el equipo sénior masculino del CV Megatoxo con su calendario y resultados de 2ª División gallega.</p>
    </section>`}
    <div class="grid2">
      <div>
        <section class="card">
          <div class="card-head"><span class="eyebrow">Partidos</span><span class="muted small">${matches.length} en total</span></div>
          <div class="matches">
            ${matches.map(matchRow).join("") || `<div class="empty">${ICONS.ball}<div>Todavía no hay partidos.</div></div>`}
          </div>
        </section>
      </div>
      <div>
        <section class="card" id="nuevo">
          <div class="card-head"><span class="eyebrow">Nuevo partido</span></div>
          ${teams.length ? `
          <form id="new-match" class="form">
            <label>Equipo <select name="team_id">${teams.map((t) => `<option value="${t.id}">${esc(t.name)}</option>`).join("")}</select></label>
            <label>Rival <input name="opponent" required placeholder="Nombre del rival"></label>
            <div class="row"><label class="grow">Fecha <input name="date" type="date" value="${today}"></label></div>
            <label>Competición / nota <input name="title" placeholder="Liga, jornada 5…"></label>
            <div class="row wrap">
              <button class="btn grow" name="go" value="video">Con vídeo</button>
              <button class="btn yellow grow" name="go" value="live">En directo</button>
            </div>
          </form>` : `<p class="muted">Crea primero un equipo.</p>`}
        </section>
        <section class="card">
          <div class="card-head"><span class="eyebrow">Equipos</span><a href="#/equipos" class="small">Gestionar</a></div>
          ${teams.map((t) => `
            <div class="team-card">
              <span class="team-badge" style="background:${esc(t.color)}">${esc(initials(t.name))}</span>
              <div class="grow" style="min-width:0"><a href="#/equipo/${t.id}"><strong>${esc(t.name)}</strong></a>
                <div class="muted small">${t.n_players} jugadores · ${t.n_matches} partidos</div></div>
              <a class="btn small ghost" href="#/temporada/${t.id}">Temporada</a>
            </div>`).join("") || `<p class="muted small">Aún no hay equipos.</p>`}
          <form id="new-team" class="row" style="margin-top:12px">
            <input name="name" placeholder="Nuevo equipo" required maxlength="80" class="grow">
            <input name="color" type="color" value="#1f6fd1" title="Color del equipo">
            <button class="btn">Crear</button>
          </form>
        </section>
      </div>
    </div>
  </div>`;

  wireInstall(root);
  root.querySelector("#go-new")?.addEventListener("click", (e) => {
    e.preventDefault();
    root.querySelector("#nuevo").scrollIntoView({ behavior: "smooth" });
    root.querySelector("#new-match [name=opponent]")?.focus();
  });
  root.querySelector("#demo")?.addEventListener("click", async () => {
    const { team_id } = await api("/api/demo", { method: "POST" });
    toast("Ejemplo cargado: CV Megatoxo");
    location.hash = `#/equipo/${team_id}`;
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
    const live = e.submitter?.value === "live";
    f.team_id = parseInt(f.team_id, 10);
    const m = await api("/api/matches", { method: "POST", body: f });
    location.hash = live ? `#/directo/${m.id}` : `#/partido/${m.id}/ajustes`;
  });
}

function wireInstall(root) {
  root.querySelectorAll("[data-install]").forEach((b) => {
    b.hidden = !canInstall();
    b.addEventListener("click", async () => { if (await install()) toast("VolleyTrack instalada"); });
  });
}

export async function teamsView(root) {
  const teams = await api("/api/teams");
  root.innerHTML = `
  <div class="page narrow">
    <div class="page-head"><div><span class="eyebrow">Equipos</span><h1>Tus equipos</h1></div></div>
    <section class="card">
      ${teams.map((t) => `
        <div class="team-card">
          <span class="team-badge" style="background:${esc(t.color)}">${esc(initials(t.name))}</span>
          <div class="grow" style="min-width:0"><a href="#/equipo/${t.id}"><strong>${esc(t.name)}</strong></a>
            <div class="muted small">${t.n_players} jugadores · ${t.n_matches} partidos</div></div>
          <a class="btn small ghost" href="#/equipo/${t.id}">Plantilla</a>
          <a class="btn small" href="#/temporada/${t.id}">Temporada</a>
        </div>`).join("") || `<div class="empty">${ICONS.ball}<div>Aún no hay equipos.</div></div>`}
      <form id="new-team" class="row" style="margin-top:14px">
        <input name="name" placeholder="Nombre del equipo" required maxlength="80" class="grow">
        <input name="color" type="color" value="#1f6fd1" title="Color del equipo">
        <button class="btn">Crear equipo</button>
      </form>
    </section>
  </div>`;
  root.querySelector("#new-team").addEventListener("submit", async (e) => {
    e.preventDefault();
    const f = new FormData(e.target);
    const t = await api("/api/teams", { method: "POST", body: { name: f.get("name"), color: f.get("color") } });
    location.hash = `#/equipo/${t.id}`;
  });
}

export async function teamView(root, id) {
  const teams = await api("/api/teams");
  const team = teams.find((t) => t.id === Number(id));
  if (!team) throw new Error("Equipo no encontrado");

  async function draw() {
    const [players, matches] = await Promise.all([api(`/api/teams/${id}/players`), api(`/api/matches?team_id=${id}`)]);
    const played = matches.filter((m) => m.result_sets).sort((a, b) => a.date.localeCompare(b.date));
    const upcoming = matches.filter((m) => !m.result_sets).sort((a, b) => a.date.localeCompare(b.date));
    const wins = played.filter((m) => m.result_sets.A > m.result_sets.B).length;
    const sets = played.reduce((acc, m) => [acc[0] + m.result_sets.A, acc[1] + m.result_sets.B], [0, 0]);
    const pts = played.reduce((acc, m) => m.result.reduce((a2, [x, y]) => [a2[0] + x, a2[1] + y], acc), [0, 0]);
    const fixture = (m) => {
      const [y, mo, d] = m.date.split("-");
      return `
        <a class="fixture" href="#/partido/${m.id}">
          <span class="date"><b>${esc(d)}</b>${esc(MONTHS[Number(mo) - 1] || "")} ${esc(y.slice(2))}</span>
          <span class="grow" style="min-width:0">
            <span class="teams"><span class="muted">vs</span> ${esc(m.opponent)}${m.home == null ? "" : ` <span class="pill">${m.home ? "Casa" : "Fuera"}</span>`}</span>
            <span class="meta">${esc(m.title)}${m.venue ? ` · ${esc(m.venue)}` : ""}</span>
          </span>
          ${m.result_sets ? `<span class="score">${resultPill(m)}<span class="partials">${m.result.map(([a, b]) => `${a}-${b}`).join(" ")}</span></span>`
            : `<span class="pill">Por jugar</span>`}
        </a>`;
    };
    root.innerHTML = `
    <div class="page narrow">
      <div class="page-head"><div><a href="#/equipos" class="small">← Equipos</a><h1>${esc(team.name)}</h1><p>${players.length} jugadores en la plantilla</p></div>
        <a class="btn" href="#/temporada/${id}">Estadísticas de temporada</a></div>
      <section class="card">
        <div class="card-head"><span class="eyebrow">Datos del equipo</span></div>
        <form id="team-form" class="row wrap">
          <input name="name" value="${esc(team.name)}" required maxlength="80" class="title-input">
          <input name="color" type="color" value="${esc(team.color)}">
          <button class="btn ghost">Guardar</button>
          <button type="button" class="btn danger ghost" id="del-team">Borrar equipo</button>
        </form>
      </section>
      ${matches.length ? `
      <section class="card">
        <div class="card-head"><span class="eyebrow">Calendario y resultados</span><span class="muted small">${played.length} jugados · ${upcoming.length} por jugar</span></div>
        ${played.length ? `<div class="kpis three">
          <div class="kpi"><div class="label">Partidos</div><div class="value">${wins}–${played.length - wins}</div></div>
          <div class="kpi"><div class="label">Sets</div><div class="value">${sets[0]}–${sets[1]}</div></div>
          <div class="kpi"><div class="label">Puntos</div><div class="value">${pts[0]}–${pts[1]}</div></div>
        </div>` : ""}
        <div class="fixtures">${[...played, ...upcoming].map(fixture).join("")}</div>
      </section>` : ""}
      <section class="card">
        <div class="card-head"><span class="eyebrow">Plantilla</span></div>
        ${players.length ? "" : `<p class="callout small">Todavía no hay jugadores. Añádelos abajo con su dorsal.</p>`}
        <p class="muted small">El dorsal es lo que escribirás al etiquetar (por ejemplo <kbd>7A#</kbd> = ataque punto de la número 7).</p>
        <div class="roster">
          ${players.map((p) => `
            <div class="player-row" data-id="${p.id}">
              <input type="number" min="0" max="99" name="number" value="${p.number}" class="num" aria-label="Dorsal">
              <input name="name" value="${esc(p.name)}" aria-label="Nombre">
              <select name="position" aria-label="Posición">${POSITIONS.map((x) => `<option ${x === p.position ? "selected" : ""}>${esc(x)}</option>`).join("")}</select>
              <div class="row"><button class="btn small ghost save">Guardar</button><button class="btn small danger ghost del">Quitar</button></div>
            </div>`).join("")}
          <div class="player-row new" id="new-player">
            <input type="number" min="0" max="99" name="number" placeholder="Nº" class="num" aria-label="Dorsal">
            <input name="name" placeholder="Nombre" aria-label="Nombre">
            <select name="position" aria-label="Posición">${POSITIONS.map((x) => `<option>${esc(x)}</option>`).join("")}</select>
            <div class="row"><button class="btn small" id="add-player">+ Añadir</button></div>
          </div>
        </div>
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
    root.querySelectorAll(".player-row[data-id]").forEach((tr) => {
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
    <div class="page-head">
      <div><a href="#/equipo/${id}" class="small">← ${esc(data.team.name)}</a><h1>Temporada</h1></div>
      <div class="row wrap">${exportButtons()}</div>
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
  const [info, settings, net] = await Promise.all([api("/api/info"), api("/api/settings"), api("/api/network")]);
  const ok = (v) => (v ? `<span class="pill ok">✓ Disponible</span>` : `<span class="pill warn">No instalado</span>`);
  const local = ["127.0.0.1", "localhost"].includes(location.hostname);
  root.innerHTML = `
  <div class="page narrow">
    <div class="page-head"><div><span class="eyebrow">Ajustes</span><h1>Ajustes y dispositivos</h1></div></div>
    <section class="card" id="movil">
      <div class="card-head"><span class="eyebrow">Conectar el móvil</span>${net.lan ? `<span class="pill ok">Wifi activada</span>` : `<span class="pill">Solo este ordenador</span>`}</div>
      ${!local ? `<p>Ya estás conectado desde otro dispositivo. Para tenerla como app: en Android, menú ⋮ → <em>Añadir a pantalla de inicio</em>;
        en iPhone, botón Compartir → <em>Añadir a pantalla de inicio</em>.</p>`
      : net.lan ? `
        <div class="row wrap" style="align-items:flex-start;gap:20px">
          <div class="qr">${net.qr_svg || ""}</div>
          <div class="grow" style="min-width:220px">
            <ol style="margin-top:0;padding-left:18px">
              <li>Conecta el móvil a la <strong>misma wifi</strong> que este ordenador.</li>
              <li>Escanea el código con la cámara del móvil.</li>
              <li>Para tenerla como app: <em>Añadir a pantalla de inicio</em> (Android: menú ⋮ · iPhone: botón Compartir).</li>
            </ol>
            <p class="muted small">El código lleva una clave: sin ella nadie más de la red puede entrar.</p>
            <button class="btn small ghost" id="regen">Cambiar la clave (desconecta los móviles)</button>
          </div>
        </div>` : `
        <p>Para usar VolleyTrack en el móvil (por ejemplo, el modo <strong>En directo</strong> desde la banda), abre la app con
        <code>iniciar-con-movil.bat</code> en vez de <code>iniciar.bat</code>. Aparecerá aquí un código QR para escanear.</p>
        <p class="muted small">Si Windows pregunta por el firewall, permite el acceso en redes privadas.</p>`}
    </section>
    ${local ? `<section class="card">
      <div class="card-head"><span class="eyebrow">Instalar en este ordenador</span></div>
      <p>VolleyTrack se puede instalar como un programa más, con su icono en el escritorio y en el menú Inicio.</p>
      <button class="btn" data-install hidden>Instalar VolleyTrack</button>
      <p class="muted small">Si no ves el botón: en Edge o Chrome, menú ⋯ → <em>Aplicaciones → Instalar este sitio como aplicación</em>.</p>
    </section>` : ""}
    <section class="card">
      <div class="card-head"><span class="eyebrow">Estado de la app</span></div>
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
      <div class="card-head"><span class="eyebrow">Compartir con un enlace · GitHub Pages (gratis)</span></div>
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
  wireInstall(root);
  root.querySelector("#regen")?.addEventListener("click", async () => {
    if (!confirm("Los móviles conectados tendrán que volver a escanear el código. ¿Seguir?")) return;
    await api("/api/network/regenerate", { method: "POST" });
    settingsView(root);
  });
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
    <div class="page-head"><div><span class="eyebrow">Ayuda</span><h1>Guía rápida</h1></div></div>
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
      <h2>En directo desde el móvil</h2>
      <p>Sin vídeo: abre el partido en el móvil y pulsa <strong>En directo</strong>. Toca dorsal → fundamento → valoración para
      cada acción y <strong>Punto nosotros / Punto rival</strong> al acabar cada rally. El marcador, las rotaciones y todas las
      estadísticas se calculan igual que con vídeo. Para conectar el móvil, mira <a href="#/ajustes">Ajustes</a>.</p>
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
