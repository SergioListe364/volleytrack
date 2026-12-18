// Cambios de jugadores: quién está en pista en cada momento y la ventana que
// pregunta quién entra y por quién (tras un aviso de la IA o a mano).
import { api, esc, toast, fmtTime, playerName, modal } from "./util.js";

/** Alineación del set (P1..P6) con los cambios hechos hasta el segundo t. */
export function positionsAt(match, setNo, t) {
  const lu = (match.lineups || []).find((l) => l.set_number === setNo);
  if (!lu || lu.positions.filter(Boolean).length < 6) return null;
  let cur = [...lu.positions];
  const subs = (match.substitutions || []).filter((s) => s.set_number === setNo && s.t <= t).sort((a, b) => a.t - b.t);
  for (const s of subs) cur = cur.map((pid) => (pid === s.player_out ? s.player_in : pid));
  return cur;
}

export const isLibero = (p) => /l[ií]bero/i.test(p?.position || "");

export const setAt = (match, t) => 1 + (match.set_starts || []).filter((s) => t >= s).length;

/**
 * Pregunta quién entra y por quién.
 * opts: { match, t, setNo, prompt, score: {a,b}, presetIn, onDone(match|null) }
 * Devuelve una promesa con el partido actualizado, o null si se cierra sin guardar.
 */
export function askSubstitution({ match, t, setNo, prompt = null, score = null, presetIn = null }) {
  setNo = setNo || setAt(match, t);
  const players = (match.players || []).filter((p) => p.active !== 0 && p.active !== false);
  const onCourt = positionsAt(match, setNo, t);
  const outs = onCourt ? onCourt.map((id) => players.find((p) => p.id === id)).filter(Boolean) : players;
  const ins = players.filter((p) => !(onCourt || []).includes(p.id) && (!isLibero(p) || p.id === presetIn));
  const chips = (list, name, pre) => list.map((p) => `<label class="chip sub-chip"><input type="radio" name="${name}" value="${p.id}" ${p.id === pre ? "checked" : ""}>
      <b>${p.number}</b> ${esc(p.name || "")}</label>`).join("") || `<p class="small muted">No hay jugadores.</p>`;
  const when = `Set ${setNo} · ${fmtTime(t)}${score ? ` · ${score.a}-${score.b}` : ""}`;

  return new Promise((resolve) => {
    let result = null;
    const close = modal(`
      <h2>${prompt ? "¿Ha habido un cambio?" : "Cambio de jugadores"}</h2>
      <p class="muted small">${esc(when)}${prompt ? " · la IA ha visto movimiento en la zona de cambios" : ""}</p>
      ${prompt && match.has_video ? `<video class="sub-video" src="/api/matches/${match.id}/video" muted playsinline controls preload="metadata"></video>` : ""}
      ${onCourt ? "" : `<p class="callout small">Falta la alineación inicial del set ${setNo}: guarda el cambio igualmente, pero ponla en Ajustes del partido para que cuente en las rotaciones.</p>`}
      <form class="form" id="sub-form">
        <h3>Entra</h3>
        <div class="chips">${chips(ins, "player_in", presetIn)}</div>
        <h3>Sale</h3>
        <div class="chips">${chips(outs, "player_out", null)}</div>
        <div class="row wrap">
          <button class="btn">Guardar cambio</button>
          ${prompt ? `<button type="button" class="btn ghost" id="sub-none">No hubo cambio</button>` : ""}
          <button type="button" class="btn ghost" id="sub-later">${prompt ? "Luego" : "Cancelar"}</button>
        </div>
      </form>`, (box, closeFn) => {
      const v = box.querySelector(".sub-video");
      if (v) v.addEventListener("loadedmetadata", () => { v.currentTime = Math.max(0, t - 6); }, { once: true });
      const form = box.querySelector("#sub-form");
      form.addEventListener("submit", async (e) => {
        e.preventDefault();
        const fd = new FormData(form);
        if (!fd.get("player_in") || !fd.get("player_out")) return toast("Elige quién entra y quién sale", "error");
        try {
          result = await api(`/api/matches/${match.id}/substitutions`, {
            method: "POST",
            body: { t: Math.round(t * 100) / 100, set_number: setNo, player_in: Number(fd.get("player_in")),
                    player_out: Number(fd.get("player_out")), prompt_id: prompt ? prompt.id : null },
          });
          const pin = players.find((p) => p.id === Number(fd.get("player_in")));
          const pout = players.find((p) => p.id === Number(fd.get("player_out")));
          toast(`Cambio: entra ${playerName(pin)} por ${playerName(pout)}`);
          closeFn();
        } catch (err) { toast(err.message, "error"); }
      });
      box.querySelector("#sub-none")?.addEventListener("click", async () => {
        result = await api(`/api/sub-prompts/${prompt.id}/dismiss`, { method: "POST" });
        closeFn();
      });
      box.querySelector("#sub-later").addEventListener("click", closeFn);
    });
    // modal() no avisa al cerrar: miramos cuándo desaparece.
    const obs = new MutationObserver(() => {
      if (!document.querySelector("#sub-form")) { obs.disconnect(); resolve(result); }
    });
    obs.observe(document.body, { childList: true });
    void close;
  });
}

/** Lista de cambios de un set para los ajustes del partido. */
export function subsListHTML(match, setNo) {
  const name = (id) => playerName((match.players || []).find((p) => p.id === id));
  const subs = (match.substitutions || []).filter((s) => s.set_number === setNo);
  if (!subs.length) return `<p class="small muted">Sin cambios en este set.</p>`;
  return `<ul class="list">${subs.map((s) => `<li><span class="mono">${fmtTime(s.t)}</span>
    <span>Entra <strong>${esc(name(s.player_in))}</strong> por ${esc(name(s.player_out))}</span><span class="grow"></span>
    <button class="icon" data-del-sub="${s.id}" title="Quitar el cambio">✕</button></li>`).join("")}</ul>`;
}
