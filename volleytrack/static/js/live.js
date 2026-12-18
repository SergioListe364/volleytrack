// Modo En directo: apuntar el partido desde el móvil, sin vídeo.
// Se toca dorsal → fundamento → valoración. Las acciones que acaban el punto
// (#/= en saque, ataque o bloqueo, o cualquier error) suman el punto solas.
import { api, esc, toast, fmtTime, SKILLS, GRADES } from "./util.js";
import { askSubstitution, positionsAt, isLibero } from "./subs.js";

const SKILL_ORDER = ["S", "R", "E", "A", "B", "D", "F"];
const GRADE_ORDER = ["#", "+", "!", "-", "/", "="];

function terminalWinner(team, skill, grade) {
  if (grade === "#" && ["S", "A", "B"].includes(skill)) return team;
  if (grade === "=") return team === "A" ? "B" : "A";
  if (grade === "/" && skill === "A") return team === "A" ? "B" : "A";
  return null;
}

export async function liveView(root, id) {
  const S = { id: Number(id), team: "A", player: null, skill: null, match: null, stats: null, clockOffset: 0, busy: false };
  let timer = null;

  async function load() {
    const [match, stats] = await Promise.all([api(`/api/matches/${S.id}`), api(`/api/matches/${S.id}/stats?ia=false`)]);
    S.match = match;
    S.stats = stats;
  }
  await load();

  const players = () => (S.match.players || []).filter((p) => p.active !== 0);
  const names = () => ({ A: S.match.team.name, B: S.match.opponent });

  function state() {
    const st = S.stats.stats;
    const set = 1 + (S.match.set_starts || []).length;
    const cur = st.sets.find((x) => x.set === set) || { score_a: 0, score_b: 0 };
    const prevSets = st.sets.filter((x) => x.set < set);
    const rallies = st.rallies.filter((r) => r.set === set && r.winner);
    const last = rallies[rallies.length - 1];
    const lineup = (S.match.lineups || []).find((l) => l.set_number === set);
    const serving = last ? last.winner : lineup ? lineup.serving_first : null;
    return {
      set, a: cur.score_a, b: cur.score_b,
      setsA: prevSets.filter((x) => x.winner === "A").length, setsB: prevSets.filter((x) => x.winner === "B").length,
      serving, rotation: last ? (last.winner === "A" && last.serving === "B" ? (last.rotation % 6) + 1 : last.rotation) : 1,
    };
  }

  function elapsed() {
    if (!S.match.live_start) return null;
    return Date.now() / 1000 + S.clockOffset - S.match.live_start;
  }

  function render() {
    const s = state();
    const n = names();
    const started = !!S.match.live_start;
    const recent = recentLog();
    root.innerHTML = `
    <div class="live">
      <div class="live-top">
        <a href="#/partido/${S.id}" class="btn small ghost" aria-label="Volver">←</a>
        <h1>${esc(n.A)} <span class="muted">vs</span> ${esc(n.B)}</h1>
        <a href="#/partido/${S.id}/stats" class="btn small ghost">Estadísticas</a>
      </div>
      <div class="live-board">
        <div class="teams">
          <div><div class="name">${esc(n.A)}${s.serving === "A" ? '<span class="serve" title="Saca"></span>' : ""}</div><div class="pts">${s.a}</div></div>
          <div class="sets">${s.setsA} · ${s.setsB}<div class="muted small" style="color:#9fb4d6">SETS</div></div>
          <div><div class="name">${s.serving === "B" ? '<span class="serve" title="Saca"></span> ' : ""}${esc(n.B)}</div><div class="pts">${s.b}</div></div>
        </div>
        <div class="meta"><span>Set ${s.set}</span><span>Rotación R${s.rotation}</span><span id="clock">${started ? fmtTime(elapsed()) : "sin empezar"}</span></div>
      </div>
      ${started ? `
      <div class="live-points">
        <button class="a" data-point="A">+1 ${esc(n.A)}</button>
        <button class="b" data-point="B">+1 ${esc(n.B)}</button>
      </div>
      <div class="live-section">
        <div class="tabs" style="margin-bottom:10px">
          <button data-team="A" aria-selected="${S.team === "A"}">${esc(n.A)}</button>
          <button data-team="B" aria-selected="${S.team === "B"}">${esc(n.B)}</button>
        </div>
        ${S.team === "A" ? `
        <span class="eyebrow">1 · Jugador/a</span>
        <div class="live-grid" style="margin-bottom:12px">
          ${players().map((p) => `<button data-player="${p.id}" aria-pressed="${S.player === p.id}">${p.number}<small>${esc(p.name || "")}</small></button>`).join("")
            || `<a href="#/equipo/${S.match.team_id}">Añade la plantilla</a>`}
        </div>` : ""}
        <span class="eyebrow">${S.team === "A" ? "2" : "1"} · Fundamento</span>
        <div class="live-grid skills" style="margin-bottom:12px">
          ${SKILL_ORDER.map((k) => `<button data-skill="${k}" aria-pressed="${S.skill === k}">${SKILLS[k]}</button>`).join("")}
        </div>
        <span class="eyebrow">${S.team === "A" ? "3" : "2"} · Valoración (guarda la acción)</span>
        <div class="live-grid grades">
          ${GRADE_ORDER.map((g) => `<button data-grade="${esc(g)}" class="${g === "#" || g === "+" ? "pos" : g === "=" || g === "/" ? "neg" : ""}" title="${esc(GRADES[g])}" ${S.skill ? "" : "disabled"}>${esc(g)}<small>${esc(GRADES[g].split(" ")[0])}</small></button>`).join("")}
        </div>
      </div>
      <div class="live-section live-log">
        <span class="eyebrow">Últimas jugadas</span>
        ${recent || `<p class="muted small">Aún nada. Toca un punto o apunta una acción.</p>`}
      </div>` : `
      <div class="live-section" style="margin-top:12px;text-align:center">
        <p>Pulsa <strong>Empezar</strong> cuando arranque el partido. Configura antes la alineación en
        <a href="#/partido/${S.id}/ajustes">Ajustes del partido</a> si quieres estadísticas por rotación.</p>
        <button class="btn block" id="start" style="padding:14px">Empezar partido</button>
      </div>`}
    </div>
    ${started ? `<div class="live-actions">
      <button class="btn ghost" id="undo">↶ Deshacer</button>
      <button class="btn ghost" id="sub">Cambio</button>
      <button class="btn ghost" id="next-set">Siguiente set</button>
    </div>` : ""}`;
    wire();
  }

  function recentLog() {
    const st = S.stats;
    const pmap = Object.fromEntries((S.match.players || []).map((p) => [p.id, p]));
    const evs = (st.events || []).map((e) => ({ t: e.t, html: `<span class="mono muted">${fmtTime(e.t)}</span><span>${e.team === "A" ? (pmap[e.player_id] ? "#" + pmap[e.player_id].number + " " + esc(pmap[e.player_id].name) : esc(names().A)) : esc(names().B)}</span><span class="grow">${SKILLS[e.skill]}</span><b class="mono">${esc(e.grade)}</b>` }));
    const pts = (st.stats.rallies || []).filter((r) => r.winner).map((r) => ({ t: r.end_t + 0.001, html: `<span class="mono muted">${fmtTime(r.end_t)}</span><strong class="grow">Punto ${esc(r.winner === "A" ? names().A : names().B)}</strong><span class="mono">${r.score_a}-${r.score_b}</span>` }));
    return [...evs, ...pts].sort((a, b) => b.t - a.t).slice(0, 8).map((x) => `<div>${x.html}</div>`).join("");
  }

  async function guarded(fn) {
    if (S.busy) return;
    S.busy = true;
    try { await fn(); } catch (e) { toast(e.message, "error"); } finally { S.busy = false; }
  }

  async function refresh() { await load(); render(); }

  function wire() {
    root.querySelector("#start")?.addEventListener("click", () => guarded(async () => {
      const res = await api(`/api/matches/${S.id}/live/start`, { method: "POST" });
      S.clockOffset = res.server_now - Date.now() / 1000;
      await refresh();
    }));
    root.querySelectorAll("[data-point]").forEach((b) => b.addEventListener("click", () => guarded(async () => {
      await api(`/api/matches/${S.id}/live/point`, { method: "POST", body: { winner: b.dataset.point } });
      if (navigator.vibrate) navigator.vibrate(30);
      await refresh();
    })));
    root.querySelectorAll("[data-team]").forEach((b) => b.addEventListener("click", () => { S.team = b.dataset.team; S.player = null; render(); }));
    root.querySelectorAll("[data-player]").forEach((b) => b.addEventListener("click", async () => {
      S.player = Number(b.dataset.player);
      // Si no estaba en pista, ha entrado: preguntamos por quién.
      const t = elapsed() || 0, s = state();
      const onCourt = positionsAt(S.match, s.set, t);
      const pl = players().find((p) => p.id === S.player);
      if (onCourt && !onCourt.includes(S.player) && !isLibero(pl)) {
        const res = await askSubstitution({ match: S.match, t, setNo: s.set, score: s, presetIn: S.player });
        if (res) S.match = res;
      }
      render();
    }));
    root.querySelector("#sub")?.addEventListener("click", async () => {
      const s = state();
      const res = await askSubstitution({ match: S.match, t: elapsed() || 0, setNo: s.set, score: s });
      if (res) { S.match = res; render(); }
    });
    root.querySelectorAll("[data-skill]").forEach((b) => b.addEventListener("click", () => { S.skill = b.dataset.skill; render(); }));
    root.querySelectorAll("[data-grade]").forEach((b) => b.addEventListener("click", () => guarded(async () => {
      const grade = b.dataset.grade;
      await api(`/api/matches/${S.id}/events`, {
        method: "POST",
        body: { live: true, team: S.team, player_id: S.team === "A" ? S.player : null, skill: S.skill, grade },
      });
      const winner = terminalWinner(S.team, S.skill, grade);
      if (winner) {
        await api(`/api/matches/${S.id}/live/point`, { method: "POST", body: { winner } });
        toast(`Punto para ${winner === "A" ? names().A : names().B}`, "info", 1500);
      }
      if (navigator.vibrate) navigator.vibrate(20);
      S.player = null;
      S.skill = null;
      await refresh();
    })));
    root.querySelector("#undo")?.addEventListener("click", () => guarded(async () => {
      const r = await api(`/api/matches/${S.id}/live/undo`, { method: "POST" });
      toast(r.undone === "point" ? "Punto deshecho" : r.undone === "event" ? "Acción deshecha" : "Nada que deshacer", "info", 1500);
      await refresh();
    }));
    root.querySelector("#next-set")?.addEventListener("click", () => guarded(async () => {
      if (!confirm("¿Empezar el siguiente set?")) return;
      await api(`/api/matches/${S.id}/live/next-set`, { method: "POST" });
      await refresh();
    }));
  }

  render();
  timer = setInterval(() => {
    const c = root.querySelector("#clock");
    if (c && S.match.live_start) c.textContent = fmtTime(elapsed());
  }, 1000);
  return () => clearInterval(timer);
}
