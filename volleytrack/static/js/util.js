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

// ---- Instalar como app (PC y móvil) -------------------------------------------
let installPrompt = null;
window.addEventListener("beforeinstallprompt", (e) => {
  e.preventDefault();
  installPrompt = e;
  document.querySelectorAll("[data-install]").forEach((b) => (b.hidden = false));
});
export function canInstall() { return !!installPrompt; }
export async function install() {
  if (!installPrompt) return false;
  installPrompt.prompt();
  await installPrompt.userChoice;
  installPrompt = null;
  document.querySelectorAll("[data-install]").forEach((b) => (b.hidden = true));
  return true;
}

export function initials(name) {
  return String(name || "?").split(/\s+/).filter(Boolean).slice(0, 2).map((w) => w[0].toUpperCase()).join("");
}

export const ICONS = {
  ball: '<svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="9"/><path d="M12 12c0-4 2-7 5.5-8M12 12c-3.5 2-7 2-9.3.6M12 12c3.5 2 5.5 5 5.6 8.2"/></svg>',
  video: '<svg viewBox="0 0 24 24"><rect x="3" y="6" width="13" height="12" rx="2"/><path d="M16 10l5-3v10l-5-3z"/></svg>',
};

// ---- ¿Las estadísticas incluyen lo que propone la IA sin revisar? ----------------
export const iaPref = () => localStorage.getItem("vt_ia") !== "0";
export function setIaPref(on) { localStorage.setItem("vt_ia", on ? "1" : "0"); }
export function iaToggleHTML() {
  return `<label class="switch" title="Desactívalo para ver solo lo que has revisado"><input type="checkbox" data-ia ${iaPref() ? "checked" : ""}>
    <span>Contar lo que propone la IA sin revisar</span></label>`;
}
export function wireIaToggle(root, onChange) {
  root.querySelector("[data-ia]")?.addEventListener("change", (e) => { setIaPref(e.target.checked); onChange(); });
}
