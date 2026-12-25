// Pantalla de partido: vídeo, etiquetado rápido, sugerencias de la IA,
// estadísticas y ajustes (vídeo, calibración del campo y alineaciones).
import { api, esc, toast, fmtTime, parseCode, playerName, pollJob, SKILLS, GRADES, modal, iaPref, iaToggleHTML, wireIaToggle } from "./util.js";
import { courtSVG, courtPointFromEvent, homography, applyH, COURT_CORNERS, COURT_LINES, NET_LINE } from "./court.js";
import { exportButtons, wireExport, resultPill } from "./views.js";
import { askSubstitution, positionsAt, setAt, subsListHTML, isLibero } from "./subs.js";

// En móvil no se enfoca el cuadro de código para que no salga el teclado.
const FINE = matchMedia("(pointer: fine)").matches;

const TABS = [
  ["etiquetar", "Etiquetar"],
  ["sugerencias", "Sugerencias IA"],
  ["stats", "Estadísticas"],
  ["ajustes", "Ajustes del partido"],
];
const CORNER_HELP = [
  "Esquina del FONDO DEL RIVAL, a la IZQUIERDA",
  "Esquina del FONDO DEL RIVAL, a la DERECHA",
  "Esquina de NUESTRO FONDO, a la DERECHA",
  "Esquina de NUESTRO FONDO, a la IZQUIERDA",
];

export async function matchView(root, id, initialTab) {
  const S = {
    id: Number(id),
    tab: TABS.some(([k]) => k === initialTab) ? initialTab : "etiquetar",
    match: null,
    events: [],
    rallies: [],
    stats: null,
    info: null,
    selectedId: null,
    lastCreatedId: null,
    codeTime: null,
    playlist: null, // {items:[event], i, label}
    calib: null, // puntos en curso durante la calibración
    reviewIdx: 0,
    stopAt: null,
    disposed: false,
  };

  root.innerHTML = `<div class="match-page"><p class="muted">Cargando partido…</p></div>`;
  [S.match, S.info] = await Promise.all([api(`/api/matches/${S.id}`), api("/api/info")]);
  await reloadData();

  const players = () => S.match.players || [];
  const playerById = (pid) => players().find((p) => p.id === pid);
  const playerByNumber = (n) => players().find((p) => p.number === n);

  root.innerHTML = `
  <div class="match-page">
    <div class="match-head">
      <a href="#/" class="back">← Panel</a>
      <h1>${esc(S.match.team.name)} <span class="vs">vs</span> ${esc(S.match.opponent)}</h1>
      <span class="pill date-label">${esc(S.match.date)}</span>
      <span id="result-pill">${resultPill(S.match)}</span>
      <span class="grow"></span>
      <nav class="tabs" role="tablist">
        ${TABS.map(([k, label]) => `<button role="tab" data-tab="${k}">${label}<span class="badge" data-badge="${k}"></span></button>`).join("")}
        <a class="live" href="#/directo/${S.id}" title="Apuntar el partido en directo, sin vídeo">● En directo</a>
      </nav>
    </div>
    <div class="match-body">
      <div class="video-col" id="video-col">
        <div class="video-wrap" id="video-wrap">
          <video id="video" preload="auto" playsinline></video>
          <canvas id="overlay"></canvas>
          <div id="no-video" class="no-video" hidden></div>
        </div>
        <div class="controls">
          <button class="btn small" id="play" title="Espacio">▶</button>
          <button class="btn small ghost" data-seek="-10" title="Mayús+←">−10s</button>
          <button class="btn small ghost" data-seek="-2" title="←">−2s</button>
          <button class="btn small ghost" data-seek="2" title="→">+2s</button>
          <button class="btn small ghost" data-seek="10" title="Mayús+→">+10s</button>
          <span id="time" class="mono">0:00 / 0:00</span>
          <span class="grow"></span>
          <label class="small muted">Velocidad
            <select id="rate">${[0.25, 0.5, 0.75, 1, 1.25, 1.5, 2].map((r) => `<option value="${r}" ${r === 1 ? "selected" : ""}>${r}×</option>`).join("")}</select>
          </label>
        </div>
        <canvas id="timeline" class="timeline" height="46" title="Haz clic para ir a ese momento"></canvas>
        <div id="playlist" class="playlist" hidden></div>
      </div>
      <aside class="side-col" id="side"></aside>
    </div>
    <div id="stats-full" hidden></div>
  </div>`;

  const $ = (sel) => root.querySelector(sel);
  const video = $("#video");
  const overlay = $("#overlay");
  const timeline = $("#timeline");

  // ---------------------------------------------------------------- datos
  async function reloadData() {
    const [events, rallies, stats] = await Promise.all([
      api(`/api/matches/${S.id}/events`),
      api(`/api/matches/${S.id}/rallies`),
      api(`/api/matches/${S.id}/stats?ia=${iaPref()}`),
    ]);
    S.events = events;
    S.rallies = rallies;
    S.stats = stats;
  }
  async function refresh({ side = true } = {}) {
    await reloadData();
    updateBadges();
    drawTimeline();
    if (side) renderSide();
  }
  function updateBadges() {
    const ours = localStorage.getItem("vt_review_team") !== "todos";
    const n = S.events.filter((e) => e.status === "suggested" && (!ours || e.team === "A")).length;
    const b = root.querySelector('[data-badge="sugerencias"]');
    if (b) b.textContent = n ? String(n) : "";
  }

  // ---------------------------------------------------------------- vídeo
  function setupVideo() {
    const nv = $("#no-video");
    if (!S.match.has_video) {
      video.hidden = true;
      nv.hidden = false;
      nv.innerHTML = videoUploadHTML();
      wireVideoUpload(nv);
      return;
    }
    video.hidden = false;
    nv.hidden = true;
    video.src = `/api/matches/${S.id}/video?v=${encodeURIComponent(S.match.video_file || "")}`;
    video.onerror = () => {
      nv.hidden = false;
      nv.innerHTML = `<div><p><strong>El navegador no puede reproducir este vídeo.</strong></p>
        <p>Suele pasar con vídeos HEVC de iPhone o algunos .avi/.mkv. La app puede convertirlo a un MP4 compatible.</p>
        <button class="btn" id="transcode">Convertir vídeo</button><p id="tc-status" class="muted small"></p></div>`;
      nv.querySelector("#transcode").addEventListener("click", async (e) => {
        e.target.disabled = true;
        const { job_id } = await api(`/api/matches/${S.id}/transcode`, { method: "POST" });
        const job = await pollJob(job_id, (j) => (nv.querySelector("#tc-status").textContent = `${Math.round(j.progress * 100)} % · ${j.message}`));
        if (job.status === "done") location.reload();
        else toast(job.message, "error", 8000);
      });
    };
  }

  function videoUploadHTML() {
    return `<div class="upload">
      <h2>Carga el vídeo del partido</h2>
      <p class="muted">Desde la grada o detrás del campo, con la cámara lo más quieta posible.</p>
      <form id="url-form" class="row url-form"><input name="url" type="url" required placeholder="Pega el enlace de YouTube" class="grow" aria-label="Enlace del vídeo"><button class="btn">Descargar</button></form>
      <p class="muted small" id="url-status" hidden></p>
      <div class="or"><span>o</span></div>
      <label class="btn ghost">Elegir archivo de vídeo<input type="file" accept="video/*" id="file" hidden></label>
      <div class="progress" hidden><i></i></div>
      <p class="muted small">El vídeo se copia a la carpeta de datos de la app. Si es muy grande, puedes usarlo donde está:</p>
      <form id="path-form" class="row"><input name="path" placeholder="C:\\Videos\\partido.mp4" class="grow"><button class="btn ghost">Usar este archivo</button></form>
    </div>`;
  }
  function wireVideoUpload(box) {
    box.querySelector("#url-form").addEventListener("submit", async (e) => {
      e.preventDefault();
      const form = e.target;
      const btn = form.querySelector("button");
      const status = box.querySelector("#url-status");
      const bar = box.querySelector(".progress");
      btn.disabled = true;
      try {
        const { job_id } = await api(`/api/matches/${S.id}/video-url`, { method: "POST", body: { url: form.url.value } });
        bar.hidden = false;
        status.hidden = false;
        const job = await pollJob(job_id, (j) => {
          bar.firstElementChild.style.width = `${Math.round(100 * (j.progress || 0))}%`;
          status.textContent = j.message || "";
        });
        if (job.status === "error") throw new Error(job.message.replace(/^Error: /, ""));
        toast("Vídeo descargado");
        S.match = await api(`/api/matches/${S.id}`);
        setupVideo();
        renderSide();
      } catch (err) {
        toast(err.message, "error", 8000);
        bar.hidden = true;
        status.hidden = true;
        btn.disabled = false;
      }
    });
    box.querySelector("#file").addEventListener("change", (e) => {
      const file = e.target.files[0];
      if (!file) return;
      const form = new FormData();
      form.append("file", file);
      const xhr = new XMLHttpRequest();
      const bar = box.querySelector(".progress");
      bar.hidden = false;
      xhr.upload.onprogress = (ev) => { if (ev.lengthComputable) bar.firstElementChild.style.width = `${(100 * ev.loaded) / ev.total}%`; };
      xhr.onload = async () => {
        if (xhr.status >= 300) return toast(JSON.parse(xhr.responseText).detail || "Error al subir", "error");
        toast("Vídeo cargado");
        S.match = await api(`/api/matches/${S.id}`);
        setupVideo();
        renderSide();
      };
      xhr.onerror = () => toast("Error al subir el vídeo", "error");
      xhr.open("POST", `/api/matches/${S.id}/video`);
      xhr.send(form);
    });
    box.querySelector("#path-form").addEventListener("submit", async (e) => {
      e.preventDefault();
      try {
        S.match = await api(`/api/matches/${S.id}/video-path`, { method: "POST", body: { path: new FormData(e.target).get("path") } });
        S.match = await api(`/api/matches/${S.id}`);
        setupVideo();
        renderSide();
      } catch (err) { toast(err.message, "error", 6000); }
    });
  }

  const now = () => video.currentTime || 0;
  function seek(t, play = false) {
    if (!S.match.has_video) return;
    video.currentTime = Math.max(0, t);
    if (play) video.play();
  }
  function togglePlay() {
    if (!S.match.has_video) return;
    video.paused ? video.play() : video.pause();
  }
  $("#play").addEventListener("click", togglePlay);
  root.querySelectorAll("[data-seek]").forEach((b) => b.addEventListener("click", () => seek(now() + Number(b.dataset.seek))));
  $("#rate").addEventListener("change", (e) => (video.playbackRate = Number(e.target.value)));
  video.addEventListener("play", () => ($("#play").textContent = "❚❚"));
  video.addEventListener("pause", () => ($("#play").textContent = "▶"));
  video.addEventListener("loadedmetadata", () => { sizeOverlay(); onTime(); });
  video.addEventListener("timeupdate", onTime);
  window.addEventListener("resize", onResize);
  function onResize() { sizeOverlay(); drawTimeline(); }

  let lastScoreT = -1;
  function onTime() {
    const t = now();
    $("#time").textContent = `${fmtTime(t)} / ${fmtTime(video.duration)}`;
    drawTimeline();
    if (S.stopAt != null && t >= S.stopAt) {
      S.stopAt = null;
      if (S.playlist) nextInPlaylist(); else video.pause();
    }
    if (Math.abs(t - lastScoreT) > 0.5 && S.tab === "etiquetar") {
      lastScoreT = t;
      updateScoreLine();
      highlightNearby();
    }
  }

  // ---------------------------------------------------------------- overlay (calibración)
  function videoRect() {
    const vw = video.videoWidth || 16, vh = video.videoHeight || 9;
    const ew = video.clientWidth, eh = video.clientHeight;
    const scale = Math.min(ew / vw, eh / vh);
    const w = vw * scale, h = vh * scale;
    return { x: (ew - w) / 2, y: (eh - h) / 2, w, h };
  }
  function sizeOverlay() {
    overlay.width = video.clientWidth;
    overlay.height = video.clientHeight;
    drawOverlay();
  }
  function drawOverlay() {
    const ctx = overlay.getContext("2d");
    ctx.clearRect(0, 0, overlay.width, overlay.height);
    const show = S.tab === "ajustes" || S.calib || S.roiPick;
    if (!show) return;
    const r = videoRect();
    const P = ([x, y]) => [r.x + x * r.w, r.y + y * r.h];
    drawScoreboardBox(ctx, P);
    if (S.roiPick) return;
    const pts = S.calib || S.match.court_calibration;
    if (!pts) return;
    ctx.lineWidth = 2;
    if (pts.length === 4) {
      const h = homography(COURT_CORNERS, pts);
      if (h) {
        ctx.strokeStyle = "rgba(255, 220, 0, .95)";
        for (const [a, b] of COURT_LINES) {
          ctx.beginPath(); ctx.moveTo(...P(applyH(h, ...a))); ctx.lineTo(...P(applyH(h, ...b))); ctx.stroke();
        }
        ctx.strokeStyle = "rgba(255, 255, 255, .95)";
        ctx.lineWidth = 4;
        ctx.beginPath(); ctx.moveTo(...P(applyH(h, ...NET_LINE[0]))); ctx.lineTo(...P(applyH(h, ...NET_LINE[1]))); ctx.stroke();
        ctx.font = "bold 14px system-ui";
        ctx.fillStyle = "rgba(255,255,255,.95)";
        ctx.fillText("RIVAL", ...P(applyH(h, 0.45, 0.22)));
        ctx.fillText("NOSOTROS", ...P(applyH(h, 0.4, 0.78)));
      }
    }
    pts.forEach((p, i) => {
      const [x, y] = P(p);
      ctx.fillStyle = "#ffdc00";
      ctx.beginPath(); ctx.arc(x, y, 6, 0, Math.PI * 2); ctx.fill();
      ctx.fillStyle = "#000";
      ctx.font = "bold 11px system-ui";
      ctx.fillText(String(i + 1), x - 3, y + 4);
    });
  }
  // Recuadro del marcador de puntos (si se ve en el vídeo)
  function drawScoreboardBox(ctx, P) {
    const pick = S.roiPick;
    const roi = pick ? (pick.length === 2 ? [...pick[0], ...pick[1]] : null) : S.match.scoreboard_roi;
    if (pick) pick.forEach((p) => { const [x, y] = P(p); ctx.fillStyle = "#ffdc00"; ctx.beginPath(); ctx.arc(x, y, 6, 0, Math.PI * 2); ctx.fill(); });
    if (!roi) return;
    const [x0, y0] = P([roi[0], roi[1]]), [x1, y1] = P([roi[2], roi[3]]);
    ctx.strokeStyle = "rgba(255, 220, 0, .95)";
    ctx.lineWidth = 2;
    ctx.setLineDash([6, 4]);
    ctx.strokeRect(Math.min(x0, x1), Math.min(y0, y1), Math.abs(x1 - x0), Math.abs(y1 - y0));
    ctx.setLineDash([]);
    ctx.font = "bold 12px system-ui";
    ctx.fillStyle = "rgba(255, 220, 0, .95)";
    ctx.fillText("MARCADOR", Math.min(x0, x1), Math.max(y0, y1) + 14);
  }
  overlay.addEventListener("click", async (e) => {
    if (S.roiPick) {
      const r = videoRect();
      const b = overlay.getBoundingClientRect();
      const x = (e.clientX - b.left - r.x) / r.w, y = (e.clientY - b.top - r.y) / r.h;
      if (x < 0 || x > 1 || y < 0 || y > 1) return;
      S.roiPick.push([Math.round(x * 10000) / 10000, Math.round(y * 10000) / 10000]);
      drawOverlay();
      if (S.roiPick.length === 2) {
        try {
          S.match = await api(`/api/matches/${S.id}/scoreboard`, { method: "PUT", body: { roi: [...S.roiPick[0], ...S.roiPick[1]] } });
          toast("Marcador guardado: la IA lo usará al analizar");
        } catch (err) { toast(err.message, "error"); }
        S.roiPick = null;
        renderSide(); drawOverlay();
      } else renderSide();
      return;
    }
    if (!S.calib) return;
    const r = videoRect();
    const b = overlay.getBoundingClientRect();
    const x = (e.clientX - b.left - r.x) / r.w, y = (e.clientY - b.top - r.y) / r.h;
    if (x < -0.2 || x > 1.2 || y < -0.2 || y > 1.2) return;
    if (S.calib.length < 4) S.calib.push([Math.round(x * 10000) / 10000, Math.round(y * 10000) / 10000]);
    drawOverlay();
    renderSide();
  });

  // ---------------------------------------------------------------- línea de tiempo
  function drawTimeline() {
    const dur = video.duration || S.match.video_duration || Math.max(60, ...S.events.map((e) => e.t + 10));
    const ctx = timeline.getContext("2d");
    const W = (timeline.width = timeline.clientWidth * devicePixelRatio);
    const H = (timeline.height = 46 * devicePixelRatio);
    ctx.scale(devicePixelRatio, devicePixelRatio);
    const w = W / devicePixelRatio, h = 46;
    const css = getComputedStyle(root);
    const X = (t) => (t / dur) * w;
    ctx.clearRect(0, 0, w, h);
    ctx.fillStyle = css.getPropertyValue("--mid");
    ctx.fillRect(0, 14, w, 18);
    for (const r of S.rallies) {
      ctx.fillStyle = r.status === "suggested" ? "rgba(255,226,122,.85)" : "rgba(31,111,209,.18)";
      ctx.fillRect(X(r.start_t), 14, Math.max(1, X(r.end_t) - X(r.start_t)), 18);
    }
    for (const e of S.events) {
      ctx.fillStyle = css.getPropertyValue(e.team === "A" ? "--team-a" : "--team-b");
      ctx.globalAlpha = e.status === "suggested" ? 0.45 : 1;
      ctx.fillRect(X(e.t) - 1, e.team === "A" ? 24 : 14, 2, 8);
    }
    ctx.globalAlpha = 1;
    ctx.fillStyle = css.getPropertyValue("--text-secondary");
    ctx.font = "10px system-ui";
    (S.match.set_starts || []).forEach((t, i) => {
      ctx.fillRect(X(t) - 1, 0, 2, h);
      ctx.fillText(`Set ${i + 2}`, X(t) + 3, 10);
    });
    ctx.fillText("Set 1", 3, 10);
    ctx.fillStyle = css.getPropertyValue("--text-primary");
    ctx.fillRect(X(now()) - 1, 0, 2, h);
    ctx.fillText(`Rival arriba · nosotros abajo`, w - 150, 44);
  }
  timeline.addEventListener("click", (e) => {
    const r = timeline.getBoundingClientRect();
    const dur = video.duration || S.match.video_duration || 0;
    if (dur) seek(((e.clientX - r.left) / r.width) * dur);
  });

  // ---------------------------------------------------------------- pestañas
  function setTab(tab) {
    S.tab = tab;
    history.replaceState(null, "", `#/partido/${S.id}/${tab}`);
    root.querySelectorAll("[data-tab]").forEach((b) => b.setAttribute("aria-selected", String(b.dataset.tab === tab)));
    const statsTab = tab === "stats";
    $(".match-body").hidden = statsTab;
    $("#stats-full").hidden = !statsTab;
    if (statsTab) { video.pause(); renderStats(); } else renderSide();
    if (tab !== "ajustes") { S.calib = null; S.roiPick = null; }
    overlay.classList.toggle("active", !!(S.calib || S.roiPick));
    drawOverlay();
  }
  root.querySelectorAll("[data-tab]").forEach((b) => b.addEventListener("click", () => setTab(b.dataset.tab)));

  function renderSide() {
    const side = $("#side");
    if (S.tab === "etiquetar") renderTagger(side);
    else if (S.tab === "sugerencias") renderSuggestions(side);
    else if (S.tab === "ajustes") renderSettings(side);
    overlay.classList.toggle("active", !!(S.calib || S.roiPick));
  }

  // ---------------------------------------------------------------- etiquetado
  function scoreAt(t) {
    const rs = (S.stats?.stats.rallies || []).filter((r) => r.winner && r.end_t <= t + 0.01);
    const setNo = 1 + (S.match.set_starts || []).filter((s) => t >= s).length;
    const inSet = rs.filter((r) => r.set === setNo);
    const last = inSet[inSet.length - 1];
    return { set: setNo, a: last ? last.score_a : 0, b: last ? last.score_b : 0, rotation: last ? last.rotation : null };
  }
  function updateScoreLine() {
    const el = root.querySelector("#scoreline");
    if (!el) return;
    const s = scoreAt(now());
    const setsWon = (S.stats?.stats.sets || []).filter((x) => x.set < s.set);
    const a = setsWon.filter((x) => x.winner === "A").length, b = setsWon.filter((x) => x.winner === "B").length;
    el.innerHTML = `<span class="muted">Set ${s.set} · sets ${a}-${b}</span>
      <span class="score"><i class="swatch" style="background:var(--team-a)"></i> ${s.a} – ${s.b} <i class="swatch" style="background:var(--team-b)"></i></span>`;
  }

  // ---------------------------------------------------------------- cambios
  async function substitution(t, presetIn = null) {
    if (!video.paused) video.pause();
    const res = await askSubstitution({ match: S.match, t, score: scoreAt(t), presetIn });
    if (res) { S.match = res; await refresh(); }
    return res;
  }
  async function askPrompts() {
    const pending = [...(S.match.sub_prompts || [])];
    if (!pending.length) return;
    sessionStorage.setItem(`vt_subs_${S.id}`, "1");
    if (!video.paused) video.pause();
    for (const p of pending) {
      if (S.disposed) return;
      const res = await askSubstitution({ match: S.match, t: p.t, setNo: p.set_number, prompt: p, score: scoreAt(p.t) });
      if (!res) break; // «Luego»
      S.match = res;
    }
    await refresh();
  }

  function renderTagger(side) {
    const sel = S.events.find((e) => e.id === (S.selectedId ?? S.lastCreatedId));
    side.innerHTML = `
      <div class="card tight">
        <div id="scoreline" class="scoreline"></div>
        <label class="code-label" for="code">Código de la acción <a href="#/ayuda" target="_blank" class="small">¿cómo?</a></label>
        <input id="code" class="code-input" autocomplete="off" spellcheck="false" placeholder="7A#   4R+   S=   a10A#">
        <div id="code-preview" class="code-preview muted small">Escribe y pulsa Intro. Espacio = play/pausa.</div>
        <div class="chips" aria-label="Dorsales">
          ${players().map((p) => `<button class="chip num" data-num="${p.number}" title="${esc(p.name)}">${p.number}</button>`).join("") || `<a href="#/equipo/${S.match.team_id}" class="small">Añade la plantilla</a>`}
          <button class="chip rival" data-rival title="Acción del rival">Rival</button>
        </div>
        <div class="chips">${Object.entries(SKILLS).map(([k, v]) => `<button class="chip" data-skill="${k}" title="${v}"><b>${k}</b> ${v}</button>`).join("")}</div>
        <div class="chips">${Object.entries(GRADES).map(([k, v]) => `<button class="chip grade" data-grade="${esc(k)}" title="${v}">${esc(k)}</button>`).join("")}</div>
        <div class="row wrap small-gap">
          <button class="btn small ghost" id="point-a" title="Tecla P con el cuadro vacío">Punto nosotros</button>
          <button class="btn small ghost" id="point-b" title="Tecla O con el cuadro vacío">Punto rival</button>
          <button class="btn small ghost" id="new-set">Empieza un set aquí</button>
          <button class="btn small ghost" id="sub-here" title="Cambio de jugadores en este momento">Cambio</button>
        </div>
      </div>
      <div class="card tight court-card">
        <div class="court-help small">
          <strong>${sel ? `${fmtTime(sel.t)} · ${sel.team === "A" ? playerName(playerById(sel.player_id)) : "Rival"} · ${SKILLS[sel.skill]} ${esc(sel.grade)}` : "Sin acción seleccionada"}</strong>
          <div class="muted">Clic: dónde cae el balón · Mayús+clic: desde dónde sale</div>
        </div>
        <div id="court">${courtSVG({ marks: sel ? [sel] : [], width: 150 })}</div>
      </div>
      <div class="card tight">
        <div class="row between"><h3>Acciones</h3><span class="muted small">${S.events.filter((e) => e.status === "confirmed").length} confirmadas</span></div>
        <div id="ev-list" class="ev-list"></div>
      </div>`;

    const code = side.querySelector("#code");
    const preview = side.querySelector("#code-preview");
    code.addEventListener("input", () => {
      if (code.value && S.codeTime == null) S.codeTime = now();
      if (!code.value) S.codeTime = null;
      const p = parseCode(code.value);
      if (!p) preview.textContent = "Escribe y pulsa Intro. Espacio = play/pausa.";
      else if (p.error) preview.textContent = p.error;
      else {
        const pl = p.team === "A" && p.number != null ? playerByNumber(p.number) : null;
        const who = p.team === "B" ? `Rival${p.number != null ? " #" + p.number : ""}` : p.number != null ? (pl ? playerName(pl) : `#${p.number} (no está en la plantilla)`) : "Nuestro equipo";
        preview.textContent = `${fmtTime(S.codeTime ?? now())} · ${who} · ${SKILLS[p.skill]} · ${GRADES[p.grade]}`;
      }
    });
    code.addEventListener("keydown", async (e) => {
      if (e.key === "Enter") { e.preventDefault(); await commitCode(code.value); return; }
      if (e.key === " ") { e.preventDefault(); togglePlay(); return; }
      if (e.key === "Escape") { code.value = ""; S.codeTime = null; code.dispatchEvent(new Event("input")); return; }
      if (!code.value && (e.key === "p" || e.key === "P" || e.key === "o" || e.key === "O")) {
        e.preventDefault();
        markPoint(e.key.toLowerCase() === "p" ? "A" : "B");
      }
    });
    side.querySelectorAll("[data-num]").forEach((b) => b.addEventListener("click", () => insertCode(b.dataset.num, true)));
    side.querySelector("[data-rival]").addEventListener("click", () => {
      code.value = code.value.startsWith("a") ? code.value.slice(1) : "a" + code.value;
      code.dispatchEvent(new Event("input"));
      if (FINE) code.focus();
    });
    side.querySelectorAll("[data-skill]").forEach((b) => b.addEventListener("click", () => insertCode(b.dataset.skill)));
    side.querySelectorAll("[data-grade]").forEach((b) => b.addEventListener("click", async () => {
      insertCode(b.dataset.grade);
      if (!parseCode(code.value)?.error) await commitCode(code.value);
    }));
    side.querySelector("#point-a").addEventListener("click", () => markPoint("A"));
    side.querySelector("#point-b").addEventListener("click", () => markPoint("B"));
    side.querySelector("#sub-here").addEventListener("click", () => substitution(now()));
    side.querySelector("#new-set").addEventListener("click", async () => {
      const t = now();
      S.match = await api(`/api/matches/${S.id}/set-starts`, { method: "PUT", body: { starts: [...(S.match.set_starts || []), t] } });
      toast(`Set ${S.match.set_starts.filter((s) => s <= t).length + 1} empieza en ${fmtTime(t)}`);
      await refresh();
    });
    const svg = side.querySelector("#court svg");
    svg.addEventListener("click", async (e) => {
      const target = S.events.find((ev) => ev.id === (S.selectedId ?? S.lastCreatedId));
      if (!target) return toast("Primero guarda o selecciona una acción", "error");
      const pt = courtPointFromEvent(svg, e);
      const body = e.shiftKey ? { x0: pt.x, y0: pt.y } : { x1: pt.x, y1: pt.y };
      await api(`/api/events/${target.id}`, { method: "PUT", body });
      await refresh();
      root.querySelector("#code")?.focus();
    });

    function insertCode(piece, isNumber = false) {
      if (!code.value) S.codeTime = now();
      const m = code.value.match(/^(a(?=$|[\dSREABDFsreabdf]))?(\d*)([SREABDFsreabdf])?([#+!\-/=])?$/);
      const parts = m ? { prefix: m[1] || "", num: m[2], skill: m[3] || "", grade: m[4] || "" } : { prefix: "", num: "", skill: "", grade: "" };
      if (isNumber) parts.num = piece;
      else if (piece in SKILLS) parts.skill = piece;
      else parts.grade = piece;
      code.value = parts.prefix + parts.num + parts.skill + parts.grade;
      code.dispatchEvent(new Event("input"));
      if (FINE) code.focus();
    }

    renderEventList();
    updateScoreLine();
    if (FINE) code.focus();
  }

  async function commitCode(raw) {
    const p = parseCode(raw);
    if (!p) return;
    if (p.error) return toast(p.error, "error");
    const t = Math.max(0, (S.codeTime ?? now()) - 0.3);
    let player_id = null;
    if (p.team === "A" && p.number != null) {
      const pl = playerByNumber(p.number);
      if (!pl) return toast(`El dorsal ${p.number} no está en la plantilla`, "error");
      player_id = pl.id;
      const onCourt = positionsAt(S.match, setAt(S.match, t), t);
      if (onCourt && !onCourt.includes(pl.id) && !isLibero(pl)) {
        // No estaba en pista: seguramente ha entrado. Preguntamos por quién.
        await substitution(t, pl.id);
      }
    }
    const ev = await api(`/api/matches/${S.id}/events`, {
      method: "POST",
      body: { t: Math.round(t * 100) / 100, team: p.team, player_id, skill: p.skill, grade: p.grade, note: p.team === "B" && p.number != null ? `#${p.number}` : "" },
    });
    S.lastCreatedId = ev.id;
    S.selectedId = null;
    S.codeTime = null;
    await refresh();
  }

  async function markPoint(team) {
    const t = now();
    const prevServe = [...S.events].reverse().find((e) => e.skill === "S" && e.t <= t && e.status === "confirmed");
    const start = prevServe && t - prevServe.t < 60 ? prevServe.t - 0.5 : Math.max(0, t - 8);
    await api(`/api/matches/${S.id}/rallies`, { method: "POST", body: { start_t: Math.round(start * 100) / 100, end_t: Math.round(t * 100) / 100, winner: team } });
    toast(`Punto para ${team === "A" ? S.match.team.name : S.match.opponent}`);
    await refresh();
  }

  function eventRow(e) {
    const who = e.team === "A" ? playerName(playerById(e.player_id)) : `Rival ${esc(e.note || "")}`;
    return `<div class="ev ${e.team === "B" ? "rival" : ""} ${e.id === (S.selectedId ?? S.lastCreatedId) ? "selected" : ""} ${e.status === "suggested" ? "suggested" : ""}" data-id="${e.id}" data-t="${e.t}">
      <span class="mono">${fmtTime(e.t)}</span><span class="who">${esc(who)}</span><span>${SKILLS[e.skill]}</span><span class="grade-tag">${esc(e.grade)}</span>
      <button class="icon" data-del title="Borrar">✕</button></div>`;
  }
  function renderEventList() {
    const list = root.querySelector("#ev-list");
    if (!list) return;
    const evs = S.events.filter((e) => e.status === "confirmed");
    list.innerHTML = evs.length ? evs.map(eventRow).join("") : `<p class="muted small">Aún no hay acciones. Reproduce el vídeo y escribe códigos.</p>`;
    list.querySelectorAll(".ev").forEach((row) => {
      row.addEventListener("click", (e) => {
        if (e.target.closest("[data-del]")) return;
        S.selectedId = Number(row.dataset.id);
        seek(Number(row.dataset.t) - 1);
        renderSide();
      });
      row.addEventListener("dblclick", () => editEvent(Number(row.dataset.id)));
      row.querySelector("[data-del]").addEventListener("click", async () => {
        await api(`/api/events/${row.dataset.id}`, { method: "DELETE" });
        if (S.lastCreatedId === Number(row.dataset.id)) S.lastCreatedId = null;
        if (S.selectedId === Number(row.dataset.id)) S.selectedId = null;
        await refresh();
      });
    });
    highlightNearby(true);
  }
  function highlightNearby(scroll = false) {
    const list = root.querySelector("#ev-list");
    if (!list) return;
    const t = now();
    let best = null;
    list.querySelectorAll(".ev").forEach((row) => {
      row.classList.remove("near");
      if (Number(row.dataset.t) <= t + 0.5) best = row;
    });
    if (best) {
      best.classList.add("near");
      if (scroll || !video.paused) best.scrollIntoView({ block: "nearest" });
    }
  }

  function editEvent(eid) {
    const e = S.events.find((x) => x.id === eid);
    if (!e) return;
    modal(`<h2>Editar acción</h2>
      <form class="form" id="edit">
        <label>Segundo del vídeo <input name="t" type="number" step="0.1" value="${e.t}"></label>
        <label>Equipo <select name="team"><option value="A" ${e.team === "A" ? "selected" : ""}>${esc(S.match.team.name)}</option><option value="B" ${e.team === "B" ? "selected" : ""}>${esc(S.match.opponent)}</option></select></label>
        <label>Jugador/a <select name="player_id"><option value="">—</option>${players().map((p) => `<option value="${p.id}" ${p.id === e.player_id ? "selected" : ""}>${esc(playerName(p))}</option>`).join("")}</select></label>
        <label>Fundamento <select name="skill">${Object.entries(SKILLS).map(([k, v]) => `<option value="${k}" ${k === e.skill ? "selected" : ""}>${v}</option>`).join("")}</select></label>
        <label>Valoración <select name="grade">${Object.entries(GRADES).map(([k, v]) => `<option value="${esc(k)}" ${k === e.grade ? "selected" : ""}>${esc(k)} ${v}</option>`).join("")}</select></label>
        <div class="row"><button class="btn">Guardar</button><button type="button" class="btn ghost" data-close>Cancelar</button></div>
      </form>`, (m, close) => {
      m.querySelector("[data-close]").addEventListener("click", close);
      m.querySelector("#edit").addEventListener("submit", async (ev) => {
        ev.preventDefault();
        const f = Object.fromEntries(new FormData(ev.target));
        const body = { t: Number(f.t), team: f.team, skill: f.skill, grade: f.grade };
        if (f.player_id) body.player_id = Number(f.player_id); else body.clear_player = true;
        await api(`/api/events/${eid}`, { method: "PUT", body });
        close();
        await refresh();
      });
    });
  }

  // ---------------------------------------------------------------- sugerencias IA
  let jobPolling = false;
  // Una sugerencia es dudosa si la IA no está segura del toque o de quién lo hizo.
  const PLAYER_DOUBT = 0.6, TOUCH_DOUBT = 0.5;
  const doubtfulPlayer = (e) => e.team === "A" && (!e.player_id || (e.player_confidence != null && e.player_confidence < PLAYER_DOUBT));
  const doubtful = (e) => (e.confidence ?? 1) < TOUCH_DOUBT || doubtfulPlayer(e);
  const doubtScore = (e) => Math.min(e.confidence ?? 1, e.team === "A" ? (e.player_id ? (e.player_confidence ?? 1) : 0) : 1);
  const reviewOrder = () => localStorage.getItem("vt_review_order") || "dudosos";

  const onlyOurs = () => localStorage.getItem("vt_review_team") !== "todos";

  async function renderSuggestions(side) {
    const allSugg = S.events.filter((e) => e.status === "suggested");
    // Por defecto solo se revisan los toques de nuestro equipo; los del rival se aceptan con el rally.
    const sugg = onlyOurs() ? allSugg.filter((e) => e.team === "A") : allSugg;
    const nDoubt = sugg.filter(doubtful).length;
    // Con «Solo mi equipo», los toques del rival que no se ven se aceptan junto a las seguras.
    const sure = sugg.filter((e) => !doubtful(e)).concat(onlyOurs() ? allSugg.filter((e) => e.team === "B") : []);
    const sRallies = S.rallies.filter((r) => r.status === "suggested");
    const calibrated = !!S.match.court_calibration;
    side.innerHTML = `
      <div class="card tight">
        <h3>Análisis automático</h3>
        ${!S.match.has_video ? `<p class="muted">Carga primero el vídeo.</p>` : `
        ${calibrated ? "" : `<p class="callout small">Sin calibrar el campo la IA no sabe de qué equipo es cada toque. <a href="#" id="go-calib">Calibrar ahora</a></p>`}
        ${(S.match.lineups || []).some((l) => l.positions.filter(Boolean).length === 6) ? "" : `<p class="callout small">Pon la <a href="#" id="go-lineup">alineación inicial</a> de cada set y la IA dirá qué jugador hace cada acción (saque, colocación y, por zona, el resto).</p>`}
        <p class="small">Las estadísticas salen solas con lo que detecta la IA. Revisar las sugerencias es opcional y sirve para afinar los números.</p>
        <p class="small muted">Detector: ${S.info.voleibol ? "de voleibol (balón, jugadores y quién toca el balón; la primera vez descarga 9 MB)" : S.info.yolo ? "YOLO (balón y jugadores)" : "por movimiento (sin jugadores)"}.
        Un partido de 1 h tarda unos 20-40 min en un portátil normal (la mitad en «Rápida»); puedes seguir usando la app mientras.</p>
        <form id="analyze" class="row wrap">
          <select name="quality"><option value="rapida">Rápida</option><option value="normal" selected>Normal</option><option value="precisa">Precisa</option></select>
          <button class="btn">${allSugg.length ? "Volver a analizar" : "Analizar vídeo"}</button>
        </form>
        <div id="job" class="small">${S.lastJobMsg ? `<p class="callout small">${esc(S.lastJobMsg)}</p>` : ""}</div>`}
      </div>
      ${(S.match.sub_prompts || []).length ? `<div class="card tight callout">
        <strong>La IA ha visto ${S.match.sub_prompts.length === 1 ? "un posible cambio" : `${S.match.sub_prompts.length} posibles cambios`} de jugadores.</strong>
        <p class="small">Dinos quién entra y por quién, y la rotación se actualiza desde ese momento.</p>
        <button class="btn small" id="ask-subs">Decir quién entra</button></div>` : ""}
      <div class="card tight">
        <div class="row between wrap">
          <h3>Por revisar (${sugg.length})</h3>
          ${sugg.length ? `<div class="row"><button class="btn small" id="accept-all">Aceptar todas</button><button class="btn small danger ghost" id="reject-all">Descartar todas</button></div>` : ""}
        </div>
        ${sugg.length ? `<div class="row wrap review-tools">
          <label class="small">Orden <select id="review-order">
            <option value="dudosos" ${reviewOrder() === "dudosos" ? "selected" : ""}>Primero las dudosas</option>
            <option value="rallies" ${reviewOrder() === "rallies" ? "selected" : ""}>Por rallies</option></select></label>
          <label class="small">Ver <select id="review-team">
            <option value="nuestros" ${onlyOurs() ? "selected" : ""}>Solo mi equipo</option>
            <option value="todos" ${onlyOurs() ? "" : "selected"}>También el rival</option></select></label>
          <span class="small muted">${nDoubt} dudosas · ${sugg.length - nDoubt} seguras</span><span class="grow"></span>
          ${sure.length ? `<button class="btn small" id="accept-sure" title="Acepta las que la IA tiene claras (toque y jugador) y deja las dudosas para que las mires">Aceptar las seguras (${sugg.length - nDoubt})</button>` : ""}
        </div>` : ""}
        <p class="small muted">${sugg.length ? "↑/↓ moverse · Intro aceptar · Supr descartar · clic en la hora para verlo. Para poner los jugadores rápido, escribe en cada rally los dorsales en orden (por ejemplo «6 13 12»; «-» salta un toque) y pulsa Intro, o Mayús+Intro para aceptar el rally a la vez." : "No hay sugerencias pendientes."}</p>
        <div id="sugg-list" class="sugg-list"></div>
      </div>`;

    side.querySelector("#ask-subs")?.addEventListener("click", askPrompts);
    side.querySelector("#go-calib")?.addEventListener("click", (e) => { e.preventDefault(); setTab("ajustes"); startCalibration(); });
    side.querySelector("#go-lineup")?.addEventListener("click", (e) => { e.preventDefault(); setTab("ajustes"); });
    side.querySelector("#analyze")?.addEventListener("submit", async (e) => {
      e.preventDefault();
      const quality = new FormData(e.target).get("quality");
      const { job_id } = await api(`/api/matches/${S.id}/analyze`, { method: "POST", body: { quality } });
      followJob(job_id);
    });
    side.querySelector("#accept-all")?.addEventListener("click", async () => {
      if (!confirm(`¿Aceptar las ${allSugg.length} acciones sugeridas sin revisarlas?`)) return;
      await api(`/api/matches/${S.id}/events/bulk`, { method: "POST", body: { action: "confirm", all_suggested: true } });
      for (const r of sRallies) await api(`/api/rallies/${r.id}`, { method: "PUT", body: { status: "confirmed" } });
      await refresh();
    });
    side.querySelector("#review-order")?.addEventListener("change", (e) => {
      localStorage.setItem("vt_review_order", e.target.value);
      S.reviewIdx = 0;
      renderSide();
    });
    side.querySelector("#review-team")?.addEventListener("change", (e) => {
      localStorage.setItem("vt_review_team", e.target.value);
      S.reviewIdx = 0;
      renderSide();
    });
    side.querySelector("#accept-sure")?.addEventListener("click", async () => {
      await api(`/api/matches/${S.id}/events/bulk`, { method: "POST", body: { action: "confirm", ids: sure.map((e) => e.id) } });
      toast(`Aceptadas las seguras. Quedan ${nDoubt} dudosas por mirar.`, "info", 6000);
      await refresh();
    });
    side.querySelector("#reject-all")?.addEventListener("click", async () => {
      if (!confirm("¿Descartar todas las sugerencias?")) return;
      await api(`/api/matches/${S.id}/events/bulk`, { method: "POST", body: { action: "delete", all_suggested: true } });
      for (const r of sRallies) await api(`/api/rallies/${r.id}`, { method: "DELETE" });
      await refresh();
    });

    const list = side.querySelector("#sugg-list");
    const used = new Set();
    let html = "";
    if (reviewOrder() === "dudosos" && sugg.length) {
      const doubts = sugg.filter(doubtful).sort((a, b) => doubtScore(a) - doubtScore(b) || a.t - b.t);
      if (doubts.length) html += `<div class="rally"><div class="rally-head"><strong>Dudosas (${doubts.length})</strong>
        <span class="muted small">la IA no está segura del toque o de quién lo hizo</span></div>${doubts.map(suggRow).join("")}</div>`;
      doubts.forEach((e) => used.add(e.id));
    }
    for (const r of sRallies) {
      const ours = oursIn(sugg, r);
      const evs = sugg.filter((e) => !used.has(e.id) && e.t >= r.start_t - 0.5 && e.t <= r.end_t + 0.5);
      evs.forEach((e) => used.add(e.id));
      html += `<div class="rally" data-rally="${r.id}">
        <div class="rally-head"><button class="icon" data-play="${r.start_t}" data-end="${r.end_t}" title="Ver el rally">▶</button>
          <strong>Rally ${fmtTime(r.start_t)}–${fmtTime(r.end_t)}</strong>
          <span class="muted small">confianza ${Math.round((r.confidence || 0) * 100)} %</span><span class="grow"></span>
          <button class="btn small" data-accept-rally="${r.id}">Aceptar rally</button>
          <button class="btn small ghost" data-del-rally="${r.id}">Descartar</button></div>
        ${ours.length ? `<form class="dorsales" data-dorsales="${r.id}">
          <input name="d" autocomplete="off" inputmode="numeric" aria-label="Dorsales del rally"
            placeholder="Dorsales en orden (${ours.length} ${ours.length === 1 ? "toque" : "toques"} tuyos): ${ours.map((e) => SKILLS[e.skill] || e.skill).join(", ")}"
            title="Escribe los dorsales de tu equipo en el orden de los toques, separados por espacios. «-» deja un toque como está. Intro los pone; Mayús+Intro los pone y acepta el rally.">
        </form>` : ""}
        ${evs.map(suggRow).join("") || (S.events.some((e) => e.status !== "suggested" && e.t >= r.start_t - 0.5 && e.t <= r.end_t + 0.5)
          ? `<p class="muted small">Sus toques ya están revisados.</p>` : `<p class="muted small">${onlyOurs() ? "Sin toques de tu equipo por revisar" : "Sin toques detectados"}: añádelos tú en Etiquetar si falta alguno.</p>`)}
      </div>`;
    }
    const loose = sugg.filter((e) => !used.has(e.id));
    if (loose.length) html += `<div class="rally"><div class="rally-head"><strong>Otras</strong></div>${loose.map(suggRow).join("")}</div>`;
    list.innerHTML = html;

    list.querySelectorAll("form[data-dorsales]").forEach((f) => f.addEventListener("submit", (e) => e.preventDefault()));
    list.querySelectorAll("form[data-dorsales] input").forEach((inp) => inp.addEventListener("keydown", async (e) => {
      if (e.key !== "Enter") return;
      e.preventDefault();
      e.stopPropagation();
      const rid = Number(inp.form.dataset.dorsales);
      const r = sRallies.find((x) => x.id === rid);
      if (r && await fillNumbers(r, inp.value, e.shiftKey)) {
        S.focusDorsalesAfter = rid;
        await refresh();
      }
    }));
    if (S.focusDorsalesAfter != null) {
      // seguir con el rally siguiente sin tocar el ratón
      const forms = [...list.querySelectorAll("form[data-dorsales]")];
      const next = forms.find((f) => {
        const r = sRallies.find((x) => x.id === Number(f.dataset.dorsales));
        const prev = S.rallies.find((x) => x.id === S.focusDorsalesAfter);
        return r && prev && r.start_t > prev.start_t;
      });
      S.focusDorsalesAfter = null;
      next?.querySelector("input").focus();
    }
    list.querySelectorAll("[data-play]").forEach((b) => b.addEventListener("click", () => { S.stopAt = Number(b.dataset.end); seek(Number(b.dataset.play), true); }));
    list.querySelectorAll("[data-accept-rally]").forEach((b) => b.addEventListener("click", async () => {
      await api(`/api/rallies/${b.dataset.acceptRally}`, { method: "PUT", body: { status: "confirmed" } });
      await refresh();
    }));
    list.querySelectorAll("[data-del-rally]").forEach((b) => b.addEventListener("click", async () => {
      await api(`/api/rallies/${b.dataset.delRally}?with_events=true`, { method: "DELETE" });
      await refresh();
    }));
    list.querySelectorAll(".sugg").forEach((row) => {
      const eid = Number(row.dataset.id);
      row.querySelector("[data-seek-ev]").addEventListener("click", () => { S.reviewIdx = idxOf(eid); seek(Number(row.dataset.t) - 1.5, true); S.stopAt = Number(row.dataset.t) + 1.5; markReview(); });
      row.querySelectorAll("select").forEach((s) => s.addEventListener("change", async () => {
        const body = {};
        if (s.name === "player_id") { if (s.value) body.player_id = Number(s.value); else body.clear_player = true; }
        else body[s.name] = s.value;
        await api(`/api/events/${eid}`, { method: "PUT", body });
        const ev = S.events.find((x) => x.id === eid);
        if (ev) Object.assign(ev, body);
        if (ev && s.name === "player_id") {
          ev.player_confidence = null;
          if (s.value) { s.classList.remove("dudoso-jug"); s.removeAttribute("title"); }
        }
        if (s.name === "team") renderSide();
      }));
      row.querySelector("[data-ok]").addEventListener("click", () => decide(eid, true));
      row.querySelector("[data-no]").addEventListener("click", () => decide(eid, false));
    });
    markReview();
    if (!jobPolling) {
      const jobs = await api(`/api/matches/${S.id}/jobs`);
      const running = jobs.find((j) => j.kind === "analyze" && (j.status === "running" || j.status === "pending"));
      if (running) followJob(running.id);
    }
  }
  // Toques de nuestro equipo de un rally, en orden de tiempo.
  function oursIn(evs, r) {
    return evs.filter((e) => e.team === "A" && e.t >= r.start_t - 0.5 && e.t <= r.end_t + 0.5).sort((a, b) => a.t - b.t);
  }
  // «6 13 12»: pone esos dorsales en los toques de nuestro equipo del rally, por orden.
  async function fillNumbers(r, text, accept) {
    const ours = oursIn(S.events.filter((e) => e.status === "suggested"), r);
    const tokens = String(text || "").trim().split(/[\s,;]+/).filter(Boolean);
    if (!tokens.length && !accept) return false;
    if (tokens.length > ours.length) {
      toast(`Has escrito ${tokens.length} dorsales y en este rally hay ${ours.length} toques de tu equipo.`, "error", 6000);
      return false;
    }
    const byNumber = new Map(players().map((p) => [String(p.number), p]));
    const changes = [];
    for (const [i, tok] of tokens.entries()) {
      if (/^[-.?_]$/.test(tok)) continue;
      const p = byNumber.get(String(parseInt(tok, 10)));
      if (!/^\d{1,2}$/.test(tok) || !p) {
        toast(`No hay ningún jugador con el dorsal ${tok} en la plantilla.`, "error", 6000);
        return false;
      }
      changes.push([ours[i].id, p.id]);
    }
    for (const [eid, pid] of changes) await api(`/api/events/${eid}`, { method: "PUT", body: { player_id: pid } });
    if (accept) {
      const ids = S.events.filter((e) => e.status === "suggested" && e.t >= r.start_t - 0.5 && e.t <= r.end_t + 0.5).map((e) => e.id);
      if (ids.length) await api(`/api/matches/${S.id}/events/bulk`, { method: "POST", body: { action: "confirm", ids } });
      await api(`/api/rallies/${r.id}`, { method: "PUT", body: { status: "confirmed" } });
    }
    return true;
  }
  function suggRow(e) {
    const dp = doubtfulPlayer(e);
    return `<div class="sugg ${e.team === "B" ? "rival" : ""} ${doubtful(e) ? "dudoso" : ""}" data-id="${e.id}" data-t="${e.t}">
      <button class="icon mono" data-seek-ev title="Ver">${fmtTime(e.t)}</button>
      <select name="team" aria-label="Equipo"><option value="A" ${e.team === "A" ? "selected" : ""}>Nos.</option><option value="B" ${e.team === "B" ? "selected" : ""}>Rival</option></select>
      ${e.team === "A" ? `<select name="player_id" aria-label="Jugador" ${dp ? `class="dudoso-jug" title="La IA no está segura de quién fue"` : ""}><option value="">Nº?</option>${players().map((p) => `<option value="${p.id}" ${p.id === e.player_id ? "selected" : ""}>${p.number}</option>`).join("")}</select>` : `<span></span>`}
      <select name="skill" aria-label="Fundamento">${Object.entries(SKILLS).map(([k, v]) => `<option value="${k}" ${k === e.skill ? "selected" : ""}>${v}</option>`).join("")}</select>
      <select name="grade" aria-label="Valoración">${Object.keys(GRADES).map((k) => `<option value="${esc(k)}" ${k === e.grade ? "selected" : ""}>${esc(k)}</option>`).join("")}</select>
      <span class="conf" title="Confianza de la IA">${Math.round((e.confidence || 0) * 100)}%</span>
      <button class="icon ok" data-ok title="Aceptar (Intro)">✓</button><button class="icon no" data-no title="Descartar (Supr)">✕</button>
    </div>`;
  }
  const suggIds = () => [...root.querySelectorAll(".sugg")].map((r) => Number(r.dataset.id));
  const idxOf = (eid) => Math.max(0, suggIds().indexOf(eid));
  function markReview() {
    const rows = [...root.querySelectorAll(".sugg")];
    rows.forEach((r, i) => r.classList.toggle("selected", i === S.reviewIdx));
    rows[S.reviewIdx]?.scrollIntoView({ block: "nearest" });
  }
  async function decide(eid, accept) {
    if (accept) await api(`/api/matches/${S.id}/events/bulk`, { method: "POST", body: { action: "confirm", ids: [eid] } });
    else await api(`/api/events/${eid}`, { method: "DELETE" });
    await refresh();
  }
  async function followJob(jobId) {
    jobPolling = true;
    const box = () => root.querySelector("#job");
    const job = await pollJob(jobId, (j) => {
      const b = box();
      if (b) b.innerHTML = `<div class="progress"><i style="width:${Math.round(j.progress * 100)}%"></i></div><span class="muted">${Math.round(j.progress * 100)} % · ${esc(j.message)}</span>`;
    });
    jobPolling = false;
    if (S.disposed) return;
    S.lastJobMsg = job.message;
    if (job.status === "done") toast(job.message, "info", 8000); else toast(job.message, "error", 10000);
    S.match = await api(`/api/matches/${S.id}`);
    await refresh();
    if (job.status === "done") askPrompts();
  }

  // ---------------------------------------------------------------- ajustes
  function renderSettings(side) {
    const m = S.match;
    const lineups = Object.fromEntries((m.lineups || []).map((l) => [l.set_number, l]));
    const nSets = Math.max(5, ...(m.lineups || []).map((l) => l.set_number));
    side.innerHTML = `
      <div class="card tight">
        <h3>Calibrar el campo</h3>
        ${S.calib ? `<p class="callout">Haz clic en el vídeo: <strong>${S.calib.length < 4 ? `${S.calib.length + 1}. ${CORNER_HELP[S.calib.length]}` : "¡Listo! Revisa que las líneas amarillas coinciden con el campo."}</strong></p>
          <div class="row"><button class="btn" id="calib-save" ${S.calib.length < 4 ? "disabled" : ""}>Guardar</button>
          <button class="btn ghost" id="calib-redo">Repetir</button><button class="btn ghost" id="calib-cancel">Cancelar</button></div>`
        : `<p class="small muted">Pausa en un momento en que se vean las cuatro esquinas y márcalas. Sirve para saber en qué campo está cada jugador y para los mapas de calor de la IA.</p>
          <p>${m.court_calibration ? `<span class="pill ok">✓ Calibrado</span>` : `<span class="pill warn">Sin calibrar</span>`}</p>
          <div class="row"><button class="btn" id="calib-start" ${m.has_video ? "" : "disabled"}>${m.court_calibration ? "Volver a calibrar" : "Calibrar"}</button>
          ${m.court_calibration ? `<button class="btn ghost" id="calib-clear">Quitar</button>` : ""}</div>`}
      </div>
      <div class="card tight">
        <h3>Inicio y final del partido</h3>
        <p class="small muted">Para que la IA no cuente el calentamiento ni lo de después. Pausa el vídeo justo antes del primer saque y pulsa «Empieza aquí».</p>
        <div class="row wrap bounds-row">
          <span>Inicio: ${m.match_start != null ? `<button class="icon mono" data-goto="${m.match_start}">${fmtTime(m.match_start)}</button>` : `<span class="muted">sin marcar</span>`}</span>
          <button class="btn small ghost" data-bound="start" ${m.has_video ? "" : "disabled"}>Empieza aquí</button>
          <span>Final: ${m.match_end != null ? `<button class="icon mono" data-goto="${m.match_end}">${fmtTime(m.match_end)}</button>` : `<span class="muted">sin marcar</span>`}</span>
          <button class="btn small ghost" data-bound="end" ${m.has_video ? "" : "disabled"}>Acaba aquí</button>
          ${m.match_start != null || m.match_end != null ? `<button class="icon" data-bound="clear" title="Quitar">✕</button>` : ""}
        </div>
        <div id="ai-bounds"></div>
      </div>
      <div class="card tight">
        <h3>Marcador en el vídeo</h3>
        ${S.roiPick ? `<p class="callout">Haz clic en el vídeo: <strong>${S.roiPick.length === 0 ? "1. esquina de ARRIBA A LA IZQUIERDA del marcador" : "2. esquina de ABAJO A LA DERECHA"}</strong></p>
          <button class="btn small ghost" id="roi-cancel">Cancelar</button>`
        : `<p class="small muted">Si en la imagen se ve un marcador de puntos, enmárcalo. La IA mira cuándo cambia para saber cuándo acaba cada punto y cuándo empieza y acaba el partido.</p>
          <p>${m.scoreboard_roi ? `<span class="pill ok">✓ Marcado</span>` : `<span class="pill">Sin marcar</span>`}</p>
          <div class="row"><button class="btn small" id="roi-start" ${m.has_video ? "" : "disabled"}>${m.scoreboard_roi ? "Volver a marcar" : "Marcar el marcador"}</button>
          ${m.scoreboard_roi ? `<button class="btn small ghost" id="roi-clear">Quitar</button>` : ""}</div>`}
      </div>
      <div class="card tight">
        <h3>Alineación inicial por set</h3>
        <p class="small muted">Con ella se calculan las rotaciones (P1 es quien saca).</p>
        <div class="row"><label>Set <select id="lu-set">${Array.from({ length: nSets }, (_, i) => `<option>${i + 1}</option>`).join("")}</select></label></div>
        <div id="lu-form"></div>
        <h3>Cambios del set</h3>
        <div id="subs-list"></div>
        <button class="btn small ghost" id="sub-add" title="Cambio en el momento actual del vídeo">＋ Añadir cambio aquí</button>
      </div>
      <div class="card tight">
        <h3>Inicio de cada set</h3>
        ${(m.set_starts || []).length ? `<ul class="list">${m.set_starts.map((t, i) => `<li>Set ${i + 2}: <button class="icon mono" data-goto="${t}">${fmtTime(t)}</button><span class="grow"></span><button class="icon" data-del-start="${i}" title="Quitar">✕</button></li>`).join("")}</ul>`
        : `<p class="small muted">Todo cuenta como set 1. Usa «Empieza un set aquí» en Etiquetar.</p>`}
      </div>
      <form class="card tight form" id="info">
        <h3>Datos del partido</h3>
        <label>Rival <input name="opponent" value="${esc(m.opponent)}"></label>
        <label>Fecha <input type="date" name="date" value="${esc(m.date)}"></label>
        <label>Competición / nota <input name="title" value="${esc(m.title)}"></label>
        <div class="row">
          <label class="grow">Pabellón <input name="venue" value="${esc(m.venue || "")}"></label>
          <label>Juega <select name="home"><option value="">—</option><option value="1" ${m.home === true ? "selected" : ""}>En casa</option><option value="0" ${m.home === false ? "selected" : ""}>Fuera</option></select></label>
        </div>
        <label>Resultado oficial <input name="result" value="${esc((m.result || []).map(([a, b]) => `${a}-${b}`).join(", "))}" placeholder="25-20, 18-25, 25-22, 25-19" inputmode="numeric"></label>
        <p class="small muted">Por sets, primero vuestros puntos. Sirve aunque el partido no esté etiquetado.</p>
        <label>Notas <textarea name="notes" rows="2">${esc(m.notes)}</textarea></label>
        <button class="btn ghost">Guardar</button>
      </form>
      <div class="card tight">
        <h3>Vídeo</h3>
        <p class="small muted">${m.has_video ? `${esc(m.video_file)}${m.video_duration ? " · " + fmtTime(m.video_duration) : ""}` : "Sin vídeo"}</p>
        <div id="video-change">${m.has_video ? `<button class="btn small ghost" id="change-video">Cambiar vídeo</button>` : ""}</div>
        <hr><button class="btn small danger ghost" id="del-match">Borrar partido</button>
      </div>`;

    const lu = (setNo) => {
      const l = lineups[setNo] || { positions: [null, null, null, null, null, null], serving_first: "A" };
      side.querySelector("#lu-form").innerHTML = `
        <p class="small muted center">red ↓</p>
        <div class="lineup">
          ${[4, 3, 2, 5, 6, 1].map((pos) => `<label>P${pos}<select data-pos="${pos - 1}"><option value="">—</option>${players().map((p) => `<option value="${p.id}" ${p.id === l.positions[pos - 1] ? "selected" : ""}>${esc(playerName(p))}</option>`).join("")}</select></label>`).join("")}
        </div>
        ${players().filter((p) => /l[íi]bero/i.test(p.position || "")).length > 1 ? `<div class="row"><label>Líbero <select id="lu-libero"><option value="">— el de la plantilla</option>${players().filter((p) => /l[íi]bero/i.test(p.position || "")).map((p) => `<option value="${p.id}" ${p.id === l.libero ? "selected" : ""}>${esc(playerName(p))}</option>`).join("")}</select></label></div>` : ""}
        <div class="row"><label>Saca primero <select id="lu-serve"><option value="A" ${l.serving_first === "A" ? "selected" : ""}>Nosotros</option><option value="B" ${l.serving_first === "B" ? "selected" : ""}>Rival</option></select></label>
        <button class="btn small" id="lu-save">Guardar</button>
        <button class="btn small ghost" id="lu-copy" title="Usar la misma en todos los sets sin alineación">Copiar a todos</button></div>`;
      const read = () => ({
        positions: [...side.querySelectorAll("[data-pos]")].sort((a, b) => a.dataset.pos - b.dataset.pos).map((s) => (s.value ? Number(s.value) : null)),
        serving_first: side.querySelector("#lu-serve").value,
        libero: side.querySelector("#lu-libero")?.value ? Number(side.querySelector("#lu-libero").value) : null,
      });
      side.querySelector("#lu-save").addEventListener("click", async () => {
        S.match = await api(`/api/matches/${S.id}/lineups/${setNo}`, { method: "PUT", body: read() });
        toast(`Alineación del set ${setNo} guardada`);
        await refresh({ side: false });
      });
      side.querySelector("#lu-copy").addEventListener("click", async () => {
        const body = read();
        for (let s = 1; s <= 5; s++) if (s === setNo || !lineups[s]) S.match = await api(`/api/matches/${S.id}/lineups/${s}`, { method: "PUT", body: { ...body, serving_first: s === setNo ? body.serving_first : (s % 2 === setNo % 2 ? body.serving_first : body.serving_first === "A" ? "B" : "A") } });
        toast("Alineación copiada a los sets vacíos");
        await refresh();
      });
    };
    const subsList = (setNo) => {
      const box = side.querySelector("#subs-list");
      box.innerHTML = subsListHTML(S.match, setNo);
      box.querySelectorAll("[data-del-sub]").forEach((b) => b.addEventListener("click", async () => {
        S.match = await api(`/api/substitutions/${b.dataset.delSub}`, { method: "DELETE" });
        await refresh();
      }));
    };
    lu(1);
    subsList(1);
    side.querySelector("#lu-set").addEventListener("change", (e) => { lu(Number(e.target.value)); subsList(Number(e.target.value)); });
    side.querySelector("#sub-add").addEventListener("click", () => substitution(now()));

    side.querySelectorAll("[data-bound]").forEach((b) => b.addEventListener("click", async () => {
      const cur = { start: S.match.match_start ?? null, end: S.match.match_end ?? null };
      if (b.dataset.bound === "clear") Object.assign(cur, { start: null, end: null });
      else cur[b.dataset.bound] = Math.round(now() * 100) / 100;
      try {
        S.match = await api(`/api/matches/${S.id}/bounds`, { method: "PUT", body: cur });
        toast(b.dataset.bound === "clear" ? "Inicio y final quitados" : "Guardado: la IA solo analizará el partido");
      } catch (err) { toast(err.message, "error"); }
      renderSide();
    }));
    api(`/api/matches/${S.id}/tracks/bounds`).then((bd) => {
      const box = side.querySelector("#ai-bounds");
      if (!box || !bd || bd.start == null || S.match.match_start != null) return;
      const why = bd.source === "marcador" ? "por el marcador" : "porque antes parece calentamiento";
      box.innerHTML = `<p class="small">La IA cree que el partido empieza en <button class="icon mono" data-goto="${bd.start}">${fmtTime(bd.start)}</button>
        ${bd.end != null ? `y acaba en <button class="icon mono" data-goto="${bd.end}">${fmtTime(bd.end)}</button>` : ""} (${why}).
        <button class="btn small ghost" id="use-ai-bounds">Usar</button></p>`;
      box.querySelectorAll("[data-goto]").forEach((x) => x.addEventListener("click", () => seek(Number(x.dataset.goto))));
      box.querySelector("#use-ai-bounds").addEventListener("click", async () => {
        S.match = await api(`/api/matches/${S.id}/bounds`, { method: "PUT", body: { start: bd.start, end: bd.end ?? S.match.match_end ?? null } });
        toast("Usando el inicio y final que propone la IA");
        renderSide();
      });
    }).catch(() => {});
    side.querySelector("#roi-start")?.addEventListener("click", () => { video.pause(); S.calib = null; S.roiPick = []; renderSide(); drawOverlay(); });
    side.querySelector("#roi-cancel")?.addEventListener("click", () => { S.roiPick = null; renderSide(); drawOverlay(); });
    side.querySelector("#roi-clear")?.addEventListener("click", async () => {
      S.match = await api(`/api/matches/${S.id}/scoreboard`, { method: "PUT", body: { roi: null } });
      renderSide(); drawOverlay();
    });
    side.querySelector("#calib-start")?.addEventListener("click", startCalibration);
    side.querySelector("#calib-clear")?.addEventListener("click", async () => {
      S.match = await api(`/api/matches/${S.id}/calibration`, { method: "PUT", body: { corners: null } });
      renderSide(); drawOverlay();
    });
    side.querySelector("#calib-redo")?.addEventListener("click", () => { S.calib = []; renderSide(); drawOverlay(); });
    side.querySelector("#calib-cancel")?.addEventListener("click", () => { S.calib = null; renderSide(); drawOverlay(); });
    side.querySelector("#calib-save")?.addEventListener("click", async () => {
      try {
        S.match = await api(`/api/matches/${S.id}/calibration`, { method: "PUT", body: { corners: S.calib } });
        S.calib = null;
        toast("Campo calibrado");
      } catch (err) { toast(err.message, "error"); }
      renderSide(); drawOverlay();
    });
    side.querySelectorAll("[data-goto]").forEach((b) => b.addEventListener("click", () => seek(Number(b.dataset.goto))));
    side.querySelectorAll("[data-del-start]").forEach((b) => b.addEventListener("click", async () => {
      const starts = [...S.match.set_starts];
      starts.splice(Number(b.dataset.delStart), 1);
      S.match = await api(`/api/matches/${S.id}/set-starts`, { method: "PUT", body: { starts } });
      await refresh();
    }));
    side.querySelector("#info").addEventListener("submit", async (e) => {
      e.preventDefault();
      const body = Object.fromEntries(new FormData(e.target));
      const sets = body.result.split(/[,;]/).map((x) => x.trim()).filter(Boolean);
      const parsed = sets.map((x) => x.match(/^(\d{1,2})\s*[-–:]\s*(\d{1,2})$/));
      if (parsed.some((x) => !x) || parsed.length > 5) return toast("Resultado: escribe los sets así: 25-20, 18-25", "error");
      body.result = parsed.map((x) => [Number(x[1]), Number(x[2])]);
      body.home = body.home === "" ? null : body.home === "1";
      S.match = await api(`/api/matches/${S.id}`, { method: "PUT", body });
      toast("Guardado");
      root.querySelector("#result-pill").innerHTML = resultPill(S.match);
    });
    side.querySelector("#change-video")?.addEventListener("click", () => {
      const box = side.querySelector("#video-change");
      box.innerHTML = videoUploadHTML();
      wireVideoUpload(box);
    });
    side.querySelector("#del-match").addEventListener("click", async () => {
      if (!confirm("¿Borrar este partido y todas sus acciones? No se puede deshacer.")) return;
      await api(`/api/matches/${S.id}`, { method: "DELETE" });
      location.hash = "#/";
    });
  }
  function startCalibration() {
    video.pause();
    S.calib = [];
    renderSide();
    drawOverlay();
  }

  // ---------------------------------------------------------------- estadísticas
  async function renderStats() {
    const box = $("#stats-full");
    box.innerHTML = `<div class="row between wrap stats-actions">${iaToggleHTML()}<div class="row">${exportButtons()}</div></div><div id="report"></div>`;
    window.VolleyReport.render(box.querySelector("#report"), S.stats, { clickable: S.match.has_video, onSelect: startPlaylist });
    wireExport(box, `/api/matches/${S.id}/export`);
    wireIaToggle(box, async () => {
      S.stats = await api(`/api/matches/${S.id}/stats?ia=${iaPref()}`);
      renderStats();
    });
  }

  // ---------------------------------------------------------------- lista de reproducción
  function startPlaylist(filter) {
    const items = S.events.filter((e) =>
      (e.status === "confirmed" || (iaPref() && e.status === "suggested")) && e.team === filter.team && e.skill === filter.skill &&
      (filter.player_id === undefined || e.player_id === filter.player_id) &&
      (!filter.grades || filter.grades.includes(e.grade)));
    if (!items.length) return toast("No hay jugadas con ese filtro", "error");
    S.playlist = { items, i: 0, label: filter.label };
    setTab("etiquetar");
    playCurrent();
  }
  function playCurrent() {
    const pl = S.playlist;
    const box = $("#playlist");
    if (!pl) { box.hidden = true; return; }
    const ev = pl.items[pl.i];
    box.hidden = false;
    box.innerHTML = `<strong>${esc(pl.label)}</strong> <span class="muted">· jugada ${pl.i + 1} de ${pl.items.length} (${fmtTime(ev.t)})</span>
      <span class="grow"></span>
      <button class="btn small ghost" id="pl-prev">◀ Anterior</button>
      <button class="btn small ghost" id="pl-next">Siguiente ▶</button>
      <button class="btn small" id="pl-clip" title="Crea un MP4 con todas estas jugadas para compartir">Descargar vídeo</button>
      <button class="btn small ghost" id="pl-close">Cerrar</button>`;
    box.querySelector("#pl-prev").addEventListener("click", () => { pl.i = Math.max(0, pl.i - 1); playCurrent(); });
    box.querySelector("#pl-next").addEventListener("click", () => nextInPlaylist());
    box.querySelector("#pl-close").addEventListener("click", () => { S.playlist = null; S.stopAt = null; video.pause(); playCurrent(); });
    box.querySelector("#pl-clip").addEventListener("click", async (e) => {
      const btn = e.target;
      btn.disabled = true;
      try {
        const { job_id } = await api(`/api/matches/${S.id}/clips`, { method: "POST", body: { event_ids: pl.items.map((x) => x.id), name: pl.label } });
        const job = await pollJob(job_id, (j) => (btn.textContent = `${Math.round(j.progress * 100)} %`));
        if (job.status === "done") {
          const a = document.createElement("a");
          a.href = job.message; a.download = ""; a.click();
          toast("Vídeo de jugadas creado");
        } else toast(job.message, "error", 8000);
      } finally { btn.disabled = false; btn.textContent = "Descargar vídeo"; }
    });
    S.selectedId = ev.id;
    S.stopAt = ev.t + 2.5;
    seek(ev.t - 3, true);
  }
  function nextInPlaylist() {
    const pl = S.playlist;
    if (!pl) return;
    if (pl.i < pl.items.length - 1) { pl.i++; playCurrent(); }
    else { video.pause(); toast("Fin de la lista de jugadas"); }
  }

  // ---------------------------------------------------------------- teclado global
  function onKey(e) {
    if (S.tab === "stats" || document.querySelector(".modal-back")) return; // con una ventana abierta, las teclas son suyas
    const tag = (e.target.tagName || "").toLowerCase();
    const typing = ["input", "textarea", "select"].includes(tag);
    if (e.target.id === "code") {
      if (e.key === "ArrowLeft" && !e.target.value) { e.preventDefault(); seek(now() - (e.shiftKey ? 10 : 2)); }
      else if (e.key === "ArrowRight" && !e.target.value) { e.preventDefault(); seek(now() + (e.shiftKey ? 10 : 2)); }
      else if (e.key === "ArrowUp" || e.key === "ArrowDown") { e.preventDefault(); changeRate(e.key === "ArrowUp" ? 1 : -1); }
      else if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "z" && !e.target.value) { e.preventDefault(); undoLast(); }
      return;
    }
    if (typing) return;
    if (S.tab === "sugerencias") {
      const ids = suggIds();
      if (e.key === "ArrowDown") { e.preventDefault(); S.reviewIdx = Math.min(ids.length - 1, S.reviewIdx + 1); markReview(); peekReview(); return; }
      if (e.key === "ArrowUp") { e.preventDefault(); S.reviewIdx = Math.max(0, S.reviewIdx - 1); markReview(); peekReview(); return; }
      if (e.key === "Enter" && ids[S.reviewIdx]) { e.preventDefault(); decide(ids[S.reviewIdx], true); return; }
      if ((e.key === "Delete" || e.key === "Backspace") && ids[S.reviewIdx]) { e.preventDefault(); decide(ids[S.reviewIdx], false); return; }
    }
    if (e.key === " ") { e.preventDefault(); togglePlay(); }
    else if (e.key === "ArrowLeft") { e.preventDefault(); seek(now() - (e.shiftKey ? 10 : 2)); }
    else if (e.key === "ArrowRight") { e.preventDefault(); seek(now() + (e.shiftKey ? 10 : 2)); }
    else if (S.tab === "etiquetar" && /^[0-9a-zA-Z*#+!=\/-]$/.test(e.key) && !e.ctrlKey && !e.metaKey) {
      const code = root.querySelector("#code");
      if (code) code.focus(); // la tecla llega al cuadro de código
    }
  }
  function peekReview() {
    const row = root.querySelectorAll(".sugg")[S.reviewIdx];
    if (row) { const t = Number(row.dataset.t); S.stopAt = t + 1.5; seek(t - 1.5, true); }
  }
  function changeRate(dir) {
    const sel = $("#rate");
    sel.selectedIndex = Math.min(sel.options.length - 1, Math.max(0, sel.selectedIndex + dir));
    video.playbackRate = Number(sel.value);
    toast(`Velocidad ${sel.value}×`, "info", 1000);
  }
  async function undoLast() {
    if (!S.lastCreatedId) return toast("Nada que deshacer");
    await api(`/api/events/${S.lastCreatedId}`, { method: "DELETE" });
    S.lastCreatedId = null;
    toast("Última acción borrada");
    await refresh();
  }
  document.addEventListener("keydown", onKey);

  // ---------------------------------------------------------------- inicio
  setupVideo();
  updateBadges();
  setTab(S.tab);
  requestAnimationFrame(onResize);
  // Si la IA dejó cambios por responder, se pregunta una vez al abrir el partido.
  if ((S.match.sub_prompts || []).length && !sessionStorage.getItem(`vt_subs_${S.id}`)) setTimeout(askPrompts, 600);

  return () => {
    S.disposed = true;
    document.removeEventListener("keydown", onKey);
    window.removeEventListener("resize", onResize);
    video.pause();
    video.removeAttribute("src");
    video.load();
  };
}
