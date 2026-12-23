import { homeView, teamsView, teamView, seasonView, settingsView, helpView } from "./views.js";
import { matchView } from "./match.js";
import { liveView } from "./live.js";
import { api, esc } from "./util.js";

// [patrón, vista, sección del menú]
const routes = [
  [/^#?\/?$/, homeView, "home"],
  [/^#\/equipos$/, teamsView, "teams"],
  [/^#\/equipo\/(\d+)$/, teamView, "teams"],
  [/^#\/temporada\/(\d+)$/, seasonView, "teams"],
  [/^#\/partido\/(\d+)(?:\/(\w+))?$/, matchView, "home"],
  [/^#\/directo\/(\d+)$/, liveView, "live"],
  [/^#\/ajustes$/, settingsView, "settings"],
  [/^#\/ayuda$/, helpView, "help"],
];

let cleanup = null;
let navCounter = 0;

async function router() {
  const hash = location.hash || "#/";
  const root = document.getElementById("app");
  if (cleanup) {
    try { cleanup(); } catch (e) { console.error(e); }
    cleanup = null;
  }
  for (const [re, view, section] of routes) {
    const m = hash.match(re);
    if (!m) continue;
    document.body.classList.toggle("live-mode", section === "live");
    document.querySelectorAll("[data-nav]").forEach((a) => a.classList.toggle("active", a.dataset.nav === section));
    // Cada pantalla pinta en su propio contenedor: si una carga lenta termina
    // después de cambiar de pantalla, escribe en un nodo que ya no se ve.
    const host = document.createElement("div");
    host.className = "view";
    root.replaceChildren(host);
    const nav = ++navCounter;
    try {
      const fn = (await view(host, ...m.slice(1))) || null;
      if (nav === navCounter) cleanup = fn;
      else if (fn) fn();
    } catch (e) {
      console.error(e);
      host.innerHTML = `<div class="page"><div class="card"><h2>Algo ha fallado</h2><p>${esc(e.message)}</p><a href="#/">Volver al panel</a></div></div>`;
    }
    window.scrollTo(0, 0);
    return;
  }
  root.innerHTML = `<div class="page"><p>Página no encontrada. <a href="#/">Volver al panel</a></p></div>`;
}

window.addEventListener("hashchange", router);
router();

api("/api/info").then((i) => (document.getElementById("version").textContent = "v" + i.version)).catch(() => {});

// Antes la app se instalaba como web con un service worker que guardaba copias de los
// archivos. En el programa de escritorio no hace falta y podría mostrar una versión vieja.
navigator.serviceWorker?.getRegistrations?.().then((regs) => regs.forEach((r) => r.unregister())).catch(() => {});
if (window.caches) caches.keys().then((keys) => keys.forEach((k) => caches.delete(k))).catch(() => {});
