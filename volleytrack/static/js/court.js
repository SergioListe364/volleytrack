// Campo completo en SVG para marcar zonas, y homografía para la calibración.

// Campo vertical: rival (B) arriba, nosotros (A) abajo. Coordenadas 0-1.
export function courtSVG({ marks = [], width = 180 } = {}) {
  const W = width, H = width * 2, pad = 10;
  const cw = W - 2 * pad, ch = H - 2 * pad;
  const X = (x) => pad + x * cw, Y = (y) => pad + y * ch;
  let out = `<svg viewBox="0 0 ${W} ${H}" class="court-svg" role="img" aria-label="Campo: haz clic para marcar dónde cae el balón">
    <rect x="${pad}" y="${pad}" width="${cw}" height="${ch / 2}" fill="color-mix(in srgb, var(--team-b) 10%, var(--court))" stroke="var(--court-line)" stroke-width="2"/>
    <rect x="${pad}" y="${pad + ch / 2}" width="${cw}" height="${ch / 2}" fill="color-mix(in srgb, var(--team-a) 10%, var(--court))" stroke="var(--court-line)" stroke-width="2"/>
    <line x1="${pad}" x2="${pad + cw}" y1="${Y(1 / 3)}" y2="${Y(1 / 3)}" stroke="var(--court-line)" stroke-dasharray="4 3"/>
    <line x1="${pad}" x2="${pad + cw}" y1="${Y(2 / 3)}" y2="${Y(2 / 3)}" stroke="var(--court-line)" stroke-dasharray="4 3"/>
    <line x1="${pad - 6}" x2="${pad + cw + 6}" y1="${Y(0.5)}" y2="${Y(0.5)}" stroke="var(--text-primary)" stroke-width="4"/>
    <text x="${W / 2}" y="${Y(0.25)}" text-anchor="middle" class="court-label">RIVAL</text>
    <text x="${W / 2}" y="${Y(0.75)}" text-anchor="middle" class="court-label">NOSOTROS</text>`;
  for (const m of marks) {
    if (m.x0 != null && m.x1 != null) {
      out += `<line x1="${X(m.x0)}" y1="${Y(m.y0)}" x2="${X(m.x1)}" y2="${Y(m.y1)}" stroke="var(--text-primary)" stroke-width="1.5" stroke-dasharray="3 2" opacity=".6"/>`;
    }
    if (m.x0 != null) out += `<circle cx="${X(m.x0)}" cy="${Y(m.y0)}" r="4" fill="var(--surface-1)" stroke="var(--text-primary)" stroke-width="1.5"/>`;
    if (m.x1 != null) out += `<circle cx="${X(m.x1)}" cy="${Y(m.y1)}" r="5" fill="var(${m.team === "B" ? "--team-b" : "--team-a"})" stroke="var(--surface-1)" stroke-width="2"/>`;
  }
  return out + "</svg>";
}

export function courtPointFromEvent(svg, e) {
  const r = svg.getBoundingClientRect();
  const vb = svg.viewBox.baseVal;
  const pad = 10;
  const sx = ((e.clientX - r.left) / r.width) * vb.width;
  const sy = ((e.clientY - r.top) / r.height) * vb.height;
  const x = (sx - pad) / (vb.width - 2 * pad);
  const y = (sy - pad) / (vb.height - 2 * pad);
  return { x: Math.round(Math.min(Math.max(x, -0.1), 1.1) * 1000) / 1000, y: Math.round(Math.min(Math.max(y, -0.1), 1.1) * 1000) / 1000 };
}

// ---- Homografía (para dibujar el campo calibrado sobre el vídeo) -------------
function solve(A, b) {
  const n = b.length;
  const M = A.map((row, i) => [...row, b[i]]);
  for (let c = 0; c < n; c++) {
    let p = c;
    for (let r = c + 1; r < n; r++) if (Math.abs(M[r][c]) > Math.abs(M[p][c])) p = r;
    [M[c], M[p]] = [M[p], M[c]];
    if (Math.abs(M[c][c]) < 1e-12) return null;
    for (let r = 0; r < n; r++) {
      if (r === c) continue;
      const f = M[r][c] / M[c][c];
      for (let k = c; k <= n; k++) M[r][k] -= f * M[c][k];
    }
  }
  return M.map((row, i) => row[n] / row[i]);
}

// Homografía que lleva los puntos src a dst (4 pares).
export function homography(src, dst) {
  const A = [], b = [];
  for (let i = 0; i < 4; i++) {
    const [x, y] = src[i], [u, v] = dst[i];
    A.push([x, y, 1, 0, 0, 0, -u * x, -u * y]); b.push(u);
    A.push([0, 0, 0, x, y, 1, -v * x, -v * y]); b.push(v);
  }
  const h = solve(A, b);
  return h ? [...h, 1] : null;
}

export function applyH(h, x, y) {
  const w = h[6] * x + h[7] * y + h[8];
  return [(h[0] * x + h[1] * y + h[2]) / w, (h[3] * x + h[4] * y + h[5]) / w];
}

export const COURT_CORNERS = [[0, 0], [1, 0], [1, 1], [0, 1]];

// Líneas del campo (en coordenadas de campo) para dibujar sobre el vídeo.
export const COURT_LINES = [
  [[0, 0], [1, 0]], [[1, 0], [1, 1]], [[1, 1], [0, 1]], [[0, 1], [0, 0]],
  [[0, 1 / 3], [1, 1 / 3]], [[0, 2 / 3], [1, 2 / 3]],
];
export const NET_LINE = [[-0.05, 0.5], [1.05, 0.5]];
