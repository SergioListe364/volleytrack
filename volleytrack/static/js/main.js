import { homeView, teamView, seasonView, settingsView, helpView } from "./views.js";
import { matchView } from "./match.js";
import { esc } from "./util.js";

const routes = [
  [/^#?\/?$/, homeView],
  [/^#\/equipo\/(\d+)$/, teamView],
  [/^#\/temporada\/(\d+)$/, seasonView],
  [/^#\/partido\/(\d+)(?:\/(\w+))?$/, matchView],
  [/^#\/ajustes$/, settingsView],
  [/^#\/ayuda$/, helpView],
];

let cleanup = null;

async function router() {
  const hash = location.hash || "#/";
  const root = document.getElementById("app");
  if (cleanup) {
    try { cleanup(); } catch (e) { console.error(e); }
    cleanup = null;
  }
  for (const [re, view] of routes) {
    const m = hash.match(re);
    if (m) {
      try {
        cleanup = (await view(root, ...m.slice(1))) || null;
      } catch (e) {
        console.error(e);
        root.innerHTML = `<div class="page"><div class="card"><h2>Algo ha fallado</h2><p>${esc(e.message)}</p><a href="#/">Volver al inicio</a></div></div>`;
      }
      document.querySelectorAll(".topbar nav a").forEach((a) => a.classList.toggle("active", a.getAttribute("href") === hash));
      return;
    }
  }
  root.innerHTML = `<div class="page"><p>Página no encontrada. <a href="#/">Volver al inicio</a></p></div>`;
}

window.addEventListener("hashchange", router);
router();
