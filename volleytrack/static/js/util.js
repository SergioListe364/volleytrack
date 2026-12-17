// Utilidades comunes de la interfaz.

export const SKILLS = { S: "Saque", R: "Recepción", E: "Colocación", A: "Ataque", B: "Bloqueo", D: "Defensa", F: "Balón fácil" };
export const GRADES = { "#": "Perfecto / punto", "+": "Positivo", "!": "Regular", "-": "Negativo", "/": "Pobre / bloqueado", "=": "Error" };

export function esc(s) {
  return String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
}

export async function api(path, { method = "GET", body, form } = {}) {
  const opts = { method, headers: {} };
  if (form) opts.body = form;
  else if (body !== undefined) {
    opts.headers["Content-Type"] = "application/json";
    opts.body = JSON.stringify(body);
  }
  const res = await fetch(path, opts);
  const text = await res.text();
  const data = text ? JSON.parse(text) : null;
  if (!res.ok) {
    let msg = data?.detail ?? res.statusText;
    if (Array.isArray(msg)) msg = msg.map((d) => d.msg).join(", ");
    throw new Error(msg);
  }
  return data;
}

export function toast(msg, kind = "info", ms = 3500) {
  const box = document.getElementById("toasts");
  const el = document.createElement("div");
  el.className = `toast ${kind}`;
  el.textContent = msg;
  box.appendChild(el);
  setTimeout(() => el.remove(), ms);
}

export function fmtTime(s) {
  if (s == null || isNaN(s)) return "–";
  s = Math.max(0, s);
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  const sec = Math.floor(s % 60);
  const pad = (n) => String(n).padStart(2, "0");
  return h ? `${h}:${pad(m)}:${pad(sec)}` : `${m}:${pad(sec)}`;
}

export function playerName(p) {
  if (!p) return "—";
  return `#${p.number}${p.name ? " " + p.name : ""}`;
}

/**
 * Interpreta un código rápido estilo DataVolley.
 *   7A#   → nuestra jugadora 7, ataque, punto
 *   S=    → nuestro saque, error (sin jugador)
 *   a10S# → rival dorsal 10, saque, ace   ("a" delante = rival)
 *   aA/   → ataque rival bloqueado
 * Si falta la valoración se usa "!" (regular).
 */
export function parseCode(raw) {
  let s = String(raw || "").trim().replace(/\s+/g, "");
  if (!s) return null;
  let team = "A";
  if (s[0] === "*") s = s.slice(1);
  else if (/^[aA]/.test(s) && /[SREABDFsreabdf]/.test(s.slice(1))) {
    team = "B";
    s = s.slice(1);
  }
  const m = s.match(/^(\d{1,2})?([SREABDFsreabdf])([#+!\-/=])?$/);
  if (!m) return { error: "Código no válido. Ejemplos: 7A#, 4R+, S=, a10A#" };
  return { team, number: m[1] != null ? parseInt(m[1], 10) : null, skill: m[2].toUpperCase(), grade: m[3] || "!" };
}

export function modal(html, onMount) {
  const back = document.createElement("div");
  back.className = "modal-back";
  back.innerHTML = `<div class="modal" role="dialog" aria-modal="true">${html}</div>`;
  document.body.appendChild(back);
  const close = () => back.remove();
  back.addEventListener("click", (e) => { if (e.target === back) close(); });
  back.addEventListener("keydown", (e) => { if (e.key === "Escape") close(); });
  onMount?.(back.querySelector(".modal"), close);
  back.querySelector("input,select,button")?.focus();
  return close;
}

export async function pollJob(jobId, onUpdate) {
  for (;;) {
    const job = await api(`/api/jobs/${jobId}`);
    onUpdate?.(job);
    if (job.status === "done" || job.status === "error") return job;
    await new Promise((r) => setTimeout(r, 1000));
  }
}
