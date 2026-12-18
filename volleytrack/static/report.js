/*
 * VolleyReport: dibuja el informe de estadísticas.
 * Lo usan la app (pantalla Estadísticas) y el HTML exportado, así que no
 * depende de nada externo. Todo texto que viene de los datos se escapa.
 */
(function (global) {
  "use strict";

  var SKILL = { S: "Saque", R: "Recepción", E: "Colocación", A: "Ataque", B: "Bloqueo", D: "Defensa", F: "Balón fácil" };
  var GRADE = { "#": "perfecto / punto", "+": "positivo", "!": "regular", "-": "negativo", "/": "pobre / bloqueado", "=": "error" };
  var KIND = { ataque: "Ataque", bloqueo: "Bloqueo", ace: "Ace", error_rival: "Error del rival", otro: "Otro" };
  var SEQ = ["--seq-100", "--seq-200", "--seq-300", "--seq-400", "--seq-500", "--seq-600", "--seq-700"];

  function esc(s) {
    return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
    });
  }
  function pct(v) { return v == null ? "–" : (Math.round(v * 10) / 10).toLocaleString("es-ES") + " %"; }
  function num(v) { return v == null ? "–" : String(v); }
  function signed(v) {
    if (v == null) return "–";
    var cls = v > 0 ? "vt-pos" : v < 0 ? "vt-neg" : "";
    return '<span class="' + cls + '">' + (v > 0 ? "+" : v < 0 ? "−" : "") + Math.abs(v) + "</span>";
  }
  function signedPct(v) {
    if (v == null) return "–";
    var cls = v > 0 ? "vt-pos" : v < 0 ? "vt-neg" : "";
    return '<span class="' + cls + '">' + (v > 0 ? "+" : v < 0 ? "−" : "") + pct(Math.abs(v)) + "</span>";
  }
  function bar(v) {
    if (v == null) return "";
    var w = Math.max(0, Math.min(100, v));
    return '<span class="vt-bar" aria-hidden="true"><i style="width:' + w + '%"></i></span>';
  }
  function tip(lines) { return ' data-tip="' + esc(lines.join("\n")) + '" tabindex="0"'; }
  function playerLabel(p) {
    if (!p) return "Sin asignar";
    return (p.number != null ? "#" + p.number + " " : "") + (p.name || "");
  }

  // ---- Tooltip único --------------------------------------------------------
  var tipEl = null;
  function setupTooltip(root) {
    if (!tipEl) {
      tipEl = document.createElement("div");
      tipEl.className = "vt-tip";
      tipEl.setAttribute("role", "tooltip");
      document.body.appendChild(tipEl);
    }
    function show(target, x, y) {
      var text = target.getAttribute("data-tip");
      if (!text) return;
      tipEl.textContent = "";
      text.split("\n").forEach(function (line, i) {
        var el = document.createElement(i === 0 ? "strong" : "div");
        el.textContent = line;
        tipEl.appendChild(el);
      });
      tipEl.style.display = "block";
      var r = tipEl.getBoundingClientRect();
      var left = Math.min(x + 14, window.innerWidth - r.width - 8);
      var top = y + 14 + r.height > window.innerHeight ? y - r.height - 10 : y + 14;
      tipEl.style.left = left + "px";
      tipEl.style.top = top + "px";
    }
    function hide() { tipEl.style.display = "none"; }
    root.addEventListener("pointermove", function (e) {
      var t = e.target.closest && e.target.closest("[data-tip]");
      if (t && root.contains(t)) show(t, e.clientX, e.clientY); else hide();
    });
    root.addEventListener("pointerleave", hide);
    root.addEventListener("focusin", function (e) {
      var t = e.target.closest && e.target.closest("[data-tip]");
      if (t) { var r = t.getBoundingClientRect(); show(t, r.left + r.width / 2, r.bottom); }
    });
    root.addEventListener("focusout", hide);
  }

  // ---- Piezas comunes ---------------------------------------------------------
  function tile(label, value, detail, tipLines) {
    return '<div class="vt-tile"' + (tipLines ? tip(tipLines) : "") + '><div class="label">' + esc(label) +
      '</div><div class="value">' + value + '</div><div class="detail">' + (detail || "") + "</div></div>";
  }
  function legend(items) {
    return '<div class="vt-legend">' + items.map(function (it) {
      return '<span><i class="vt-swatch" style="background:var(' + it[0] + ')"></i>' + esc(it[1]) + "</span>";
    }).join("") + "</div>";
  }
  function card(title, sub, body) {
    return '<section class="card"><h2>' + esc(title) + "</h2>" + (sub ? '<p class="sub">' + sub + "</p>" : "") + body + "</section>";
  }

  // Barras horizontales agrupadas (dos equipos) ------------------------------
  function groupedBars(categories, series) {
    // series: [{name, color, values:{cat:n}}]
    var max = 1;
    categories.forEach(function (c) { series.forEach(function (s) { max = Math.max(max, s.values[c] || 0); }); });
    var rowH = 18, gap = 2, groupGap = 14, labelW = 120, width = 520, plotW = width - labelW - 40;
    var h = categories.length * (series.length * (rowH + gap) + groupGap);
    var out = '<svg viewBox="0 0 ' + width + " " + h + '" role="img" aria-label="Origen de los puntos">';
    var y = 0;
    categories.forEach(function (c) {
      out += '<text x="0" y="' + (y + (series.length * (rowH + gap)) / 2 + 4) + '" style="fill:var(--text-primary);font-size:12px">' + esc(KIND[c] || c) + "</text>";
      series.forEach(function (s) {
        var v = s.values[c] || 0;
        var w = Math.max(v ? 4 : 0, (v / max) * plotW);
        out += '<g' + tip([v + " puntos", s.name + " · " + (KIND[c] || c)]) + ">" +
          '<rect x="' + labelW + '" y="' + (y - 1) + '" width="' + (plotW + 40) + '" height="' + (rowH + 2) + '" fill="transparent"/>' +
          '<rect x="' + labelW + '" y="' + y + '" width="' + w + '" height="' + rowH + '" rx="4" fill="var(' + s.color + ')"/>' +
          '<text x="' + (labelW + w + 6) + '" y="' + (y + rowH - 5) + '" style="fill:var(--text-primary)">' + v + "</text></g>";
        y += rowH + gap;
      });
      y += groupGap;
    });
    out += '<line x1="' + labelW + '" x2="' + labelW + '" y1="0" y2="' + (h - groupGap) + '" stroke="var(--axis)"/>';
    return '<div class="vt-chart">' + out + "</svg></div>";
  }

  // Evolución del marcador de un set (diferencia de puntos) ------------------
  function momentum(rallies, set, names) {
    var rs = rallies.filter(function (r) { return r.set === set && r.winner; });
    if (!rs.length) return "";
    var diffs = [0].concat(rs.map(function (r) { return r.score_a - r.score_b; }));
    var lim = Math.max(3, Math.max.apply(null, diffs.map(Math.abs)));
    var W = 320, H = 120, padL = 28, padR = 8, padT = 10, padB = 18;
    var pw = W - padL - padR, ph = H - padT - padB;
    function X(i) { return padL + (i / Math.max(1, diffs.length - 1)) * pw; }
    function Y(d) { return padT + ph / 2 - (d / lim) * (ph / 2); }
    var path = "M" + X(0) + "," + Y(0);
    for (var i = 1; i < diffs.length; i++) path += " H" + X(i) + " V" + Y(diffs[i]);
    var area = path + " H" + X(diffs.length - 1) + " V" + Y(0) + " Z";
    var id = "clip" + set + Math.random().toString(36).slice(2, 7);
    var out = '<svg viewBox="0 0 ' + W + " " + H + '" role="img" aria-label="Evolución del marcador del set ' + set + '">' +
      '<defs><clipPath id="' + id + 'a"><rect x="0" y="0" width="' + W + '" height="' + Y(0) + '"/></clipPath>' +
      '<clipPath id="' + id + 'b"><rect x="0" y="' + Y(0) + '" width="' + W + '" height="' + (H - Y(0)) + '"/></clipPath></defs>' +
      '<line x1="' + padL + '" x2="' + (W - padR) + '" y1="' + Y(0) + '" y2="' + Y(0) + '" stroke="var(--axis)"/>' +
      '<path d="' + area + '" fill="var(--team-a)" opacity=".25" clip-path="url(#' + id + 'a)"/>' +
      '<path d="' + area + '" fill="var(--team-b)" opacity=".25" clip-path="url(#' + id + 'b)"/>' +
      '<path d="' + path + '" fill="none" stroke="var(--text-primary)" stroke-width="2" stroke-linejoin="round"/>' +
      '<text x="' + (padL - 6) + '" y="' + (Y(lim) + 8) + '" text-anchor="end">+' + lim + "</text>" +
      '<text x="' + (padL - 6) + '" y="' + (Y(0) + 4) + '" text-anchor="end">0</text>' +
      '<text x="' + (padL - 6) + '" y="' + Y(-lim) + '" text-anchor="end">−' + lim + "</text>" +
      '<text x="' + (padL + 4) + '" y="' + (padT + 2) + '" style="font-size:10px">Ventaja ' + esc(names.A) + "</text>" +
      '<text x="' + (padL + 4) + '" y="' + (H - padB - 2) + '" style="font-size:10px">Ventaja ' + esc(names.B) + "</text>";
    // zonas de hover por rally
    rs.forEach(function (r, k) {
      var x0 = X(k + 0.5), x1 = X(Math.min(k + 1.5, diffs.length - 1));
      out += '<rect x="' + x0 + '" y="' + padT + '" width="' + Math.max(2, x1 - x0) + '" height="' + ph + '" fill="transparent"' +
        tip([r.score_a + " – " + r.score_b, "Punto para " + (r.winner === "A" ? names.A : names.B) + " (" + (KIND[r.point_kind] || "") + ")",
          "Rotación " + r.rotation + (r.phase === "sideout" ? " · recepción" : " · saque")]) + "/>";
    });
    var last = rs[rs.length - 1];
    out += '<text x="' + (W - padR) + '" y="' + (H - 2) + '" text-anchor="end" style="fill:var(--text-primary)">' + last.score_a + "–" + last.score_b + "</text>";
    return '<div class="vt-chart"><h3 style="font-size:.9rem;margin:0 0 4px">Set ' + set + "</h3>" + out + "</svg></div>";
  }

  // Línea simple (tendencia por partido) ---------------------------------------
  function trend(points, label, unit) {
    var vals = points.filter(function (p) { return p.v != null; });
    if (vals.length < 1) return '<div class="vt-empty">Sin datos de ' + esc(label.toLowerCase()) + "</div>";
    var W = 320, H = 130, padL = 34, padR = 10, padT = 12, padB = 22;
    var lo = Math.min(0, Math.min.apply(null, vals.map(function (p) { return p.v; })));
    var hi = Math.max(10, Math.max.apply(null, vals.map(function (p) { return p.v; })));
    var n = points.length;
    function X(i) { return padL + (n <= 1 ? 0.5 : i / (n - 1)) * (W - padL - padR); }
    function Y(v) { return padT + (1 - (v - lo) / (hi - lo)) * (H - padT - padB); }
    var out = '<svg viewBox="0 0 ' + W + " " + H + '" role="img" aria-label="' + esc(label) + '">';
    [lo, (lo + hi) / 2, hi].forEach(function (g) {
      out += '<line x1="' + padL + '" x2="' + (W - padR) + '" y1="' + Y(g) + '" y2="' + Y(g) + '" stroke="var(--grid)"/>' +
        '<text x="' + (padL - 6) + '" y="' + (Y(g) + 4) + '" text-anchor="end">' + Math.round(g) + "</text>";
    });
    if (lo < 0) out += '<line x1="' + padL + '" x2="' + (W - padR) + '" y1="' + Y(0) + '" y2="' + Y(0) + '" stroke="var(--axis)"/>';
    var d = "";
    points.forEach(function (p, i) { if (p.v != null) d += (d ? " L" : "M") + X(i) + "," + Y(p.v); });
    out += '<path d="' + d + '" fill="none" stroke="var(--team-a)" stroke-width="2"/>';
    points.forEach(function (p, i) {
      if (p.v == null) return;
      out += '<circle cx="' + X(i) + '" cy="' + Y(p.v) + '" r="4" fill="var(--team-a)" stroke="var(--surface-1)" stroke-width="2"/>' +
        '<circle cx="' + X(i) + '" cy="' + Y(p.v) + '" r="12" fill="transparent"' + tip([pct(p.v), p.label]) + "/>";
    });
    out += '<text x="' + padL + '" y="' + (H - 4) + '">' + esc(points[0].short) + "</text>" +
      '<text x="' + (W - padR) + '" y="' + (H - 4) + '" text-anchor="end">' + esc(points[n - 1].short) + "</text>";
    return '<div class="vt-chart"><h3 style="font-size:.9rem;margin:0 0 4px">' + esc(label) + " (" + unit + ")</h3>" + out + "</svg></div>";
  }

  // Campo con zonas y puntos ---------------------------------------------------
  function zoneOf(x, y, team) {
    var depth, lateral;
    if (team === "A") { depth = (y - 0.5) / 0.5; lateral = x; } else { depth = (0.5 - y) / 0.5; lateral = 1 - x; }
    depth = Math.min(Math.max(depth, 0), 0.9999); lateral = Math.min(Math.max(lateral, 0), 0.9999);
    return [[4, 3, 2], [7, 8, 9], [5, 6, 1]][Math.floor(depth * 3)][Math.floor(lateral * 3)];
  }
  function seqColor(frac) {
    if (frac <= 0) return "var(--mid)";
    return "var(" + SEQ[Math.min(SEQ.length - 1, Math.floor(frac * (SEQ.length - 0.001)))] + ")";
  }
  function halfCourt(points, side, caption, subcaption) {
    // Vista desde detrás de nuestro campo: el campo rival (B) con la red abajo,
    // el nuestro (A) con la red arriba.
    var S = 240, pad = 14, size = S - 2 * pad;
    function disp(p) {
      var dy = side === "B" ? p.y / 0.5 : (p.y - 0.5) / 0.5;
      return { x: pad + Math.min(Math.max(p.x, -0.05), 1.05) * size, y: pad + Math.min(Math.max(dy, -0.05), 1.05) * size };
    }
    var counts = {}, total = 0;
    points.forEach(function (p) { var z = zoneOf(p.x, p.y, side); counts[z] = (counts[z] || 0) + 1; total++; });
    var max = 0; for (var k in counts) max = Math.max(max, counts[k]);
    var out = '<svg viewBox="0 0 ' + S + " " + S + '" role="img" aria-label="' + esc(caption) + '">' +
      '<rect x="' + pad + '" y="' + pad + '" width="' + size + '" height="' + size + '" fill="var(--court)" stroke="var(--court-line)" stroke-width="2"/>';
    for (var r = 0; r < 3; r++) for (var c = 0; c < 3; c++) {
      var cx = (c + 0.5) / 3, cy = (r + 0.5) / 3;
      var px = cx, py = side === "B" ? cy * 0.5 : 0.5 + cy * 0.5;
      var z = zoneOf(px, py, side), n = counts[z] || 0;
      var frac = max ? n / max : 0;
      var fill = n ? seqColor(frac) : "transparent";
      var dark = frac > 0.55;
      var x = pad + (c * size) / 3, y = pad + (r * size) / 3;
      out += '<g' + tip([n + " de " + total + (total ? " (" + Math.round((100 * n) / total) + " %)" : ""), "Zona " + z]) + ">" +
        '<rect x="' + (x + 1) + '" y="' + (y + 1) + '" width="' + (size / 3 - 2) + '" height="' + (size / 3 - 2) + '" rx="3" fill="' + fill + '"/>' +
        '<text x="' + (x + 6) + '" y="' + (y + 14) + '" style="font-size:10px;fill:' + (dark ? "#fff" : "var(--text-secondary)") + '">Z' + z + "</text>" +
        (n ? '<text x="' + (x + size / 6) + '" y="' + (y + size / 6 + 6) + '" text-anchor="middle" style="font-size:16px;font-weight:650;fill:' + (dark ? "#fff" : "var(--text-primary)") + '">' + n + "</text>" : "") +
        "</g>";
    }
    // línea de ataque (3 m) y red
    var netY = side === "B" ? pad + size : pad, atkY = side === "B" ? pad + (2 * size) / 3 : pad + size / 3;
    out += '<line x1="' + pad + '" x2="' + (pad + size) + '" y1="' + atkY + '" y2="' + atkY + '" stroke="var(--court-line)" stroke-dasharray="4 3"/>' +
      '<line x1="' + (pad - 6) + '" x2="' + (pad + size + 6) + '" y1="' + netY + '" y2="' + netY + '" stroke="var(--text-primary)" stroke-width="4"/>' +
      '<text x="' + (pad + size / 2) + '" y="' + (side === "B" ? S - 1 : 10) + '" text-anchor="middle" style="font-size:9px">RED</text>';
    var r = points.length > 40 ? 2.5 : 4;
    points.forEach(function (p) {
      var d = disp(p);
      var label = [GRADE[p.grade] || p.grade, p.player || ""];
      if (p.grade === "#") out += '<circle cx="' + d.x + '" cy="' + d.y + '" r="' + r + '" fill="var(--text-primary)" stroke="var(--surface-1)" stroke-width="2"' + tip(label) + "/>";
      else if (p.grade === "=") out += '<path d="M' + (d.x - r) + "," + (d.y - r) + " L" + (d.x + r) + "," + (d.y + r) + " M" + (d.x + r) + "," + (d.y - r) + " L" + (d.x - r) + "," + (d.y + r) + '" stroke="var(--text-primary)" stroke-width="2"' + tip(label) + "/>";
      else out += '<circle cx="' + d.x + '" cy="' + d.y + '" r="' + r + '" fill="var(--surface-1)" stroke="var(--text-primary)" stroke-width="1.5"' + tip(label) + "/>";
    });
    out += "</svg>";
    return '<div class="vt-court"><figure><figcaption>' + esc(caption) + "<small>" + esc(subcaption) + "</small></figcaption>" + out + "</figure></div>";
  }
  function presenceCourt(points, caption) {
    var S = 240, pad = 14, size = S - 2 * pad, N = 6, grid = [], max = 0;
    for (var i = 0; i < N * N; i++) grid.push(0);
    points.forEach(function (p) {
      var dy = (p[1] - 0.5) / 0.5;
      if (dy < 0 || dy > 1 || p[0] < 0 || p[0] > 1) return;
      var k = Math.min(N - 1, Math.floor(dy * N)) * N + Math.min(N - 1, Math.floor(p[0] * N));
      grid[k]++; max = Math.max(max, grid[k]);
    });
    var out = '<svg viewBox="0 0 ' + S + " " + S + '" role="img" aria-label="' + esc(caption) + '">' +
      '<rect x="' + pad + '" y="' + pad + '" width="' + size + '" height="' + size + '" fill="var(--court)" stroke="var(--court-line)" stroke-width="2"/>';
    grid.forEach(function (n, k) {
      if (!n) return;
      var r = Math.floor(k / N), c = k % N, cell = size / N;
      out += '<rect x="' + (pad + c * cell + 1) + '" y="' + (pad + r * cell + 1) + '" width="' + (cell - 2) + '" height="' + (cell - 2) + '" rx="2" fill="' + seqColor(n / max) + '"' +
        tip([Math.round((100 * n) / points.length) + " % del tiempo", "Fila " + (r + 1) + ", columna " + (c + 1)]) + "/>";
    });
    out += '<line x1="' + (pad - 6) + '" x2="' + (pad + size + 6) + '" y1="' + pad + '" y2="' + pad + '" stroke="var(--text-primary)" stroke-width="4"/>' +
      '<line x1="' + pad + '" x2="' + (pad + size) + '" y1="' + (pad + size / 3) + '" y2="' + (pad + size / 3) + '" stroke="var(--court-line)" stroke-dasharray="4 3"/></svg>';
    return '<div class="vt-court"><figure><figcaption>' + esc(caption) + "<small>Posiciones detectadas por la IA durante los rallies</small></figcaption>" + out + "</figure></div>";
  }

  // ---- Tablas ---------------------------------------------------------------
  function playersTable(rows, clickable, totals) {
    function cell(v, filter, extraCls) {
      var cls = (extraCls || "") + (clickable && filter && v ? " clickable" : "");
      var attrs = clickable && filter && v ? " data-filter='" + esc(JSON.stringify(filter)) + "' title=\"Ver estas jugadas en el vídeo\"" : "";
      return '<td class="' + cls.trim() + '"' + attrs + ">" + num(v) + "</td>";
    }
    var head = '<thead><tr class="group"><th></th><th colspan="3">Total</th><th colspan="4" class="sep">Saque</th>' +
      '<th colspan="5" class="sep">Recepción</th><th colspan="5" class="sep">Ataque</th><th colspan="2" class="sep">Bloqueo</th><th colspan="2" class="sep">Defensa</th></tr>' +
      "<tr><th>Jugador/a</th><th title=\"Puntos directos: aces, ataques y bloqueos\">Pts</th><th>Err</th><th>+/−</th>" +
      '<th class="sep">Tot</th><th>Ace</th><th>Err</th><th title="(aces − errores) ÷ saques">Efic.</th>' +
      '<th class="sep">Tot</th><th title="Recepciones perfectas (#)">Perf.</th><th title="Positivas: # y +">Pos.</th><th>Err</th><th title="Media en escala 0-3">Media</th>' +
      '<th class="sep">Tot</th><th>Pts</th><th>Err</th><th>Bloq.</th><th title="(puntos − errores − bloqueados) ÷ ataques">Efic.</th>' +
      '<th class="sep">Pts</th><th>Toq.</th><th class="sep">Tot</th><th>OK</th></tr></thead>';
    function row(r, label, team, perPlayer) {
      var pid = r.player_id;
      function f(skill, grades) {
        var o = { team: team, skill: skill, grades: grades, label: label + " · " + SKILL[skill] + (grades ? " (" + grades.join(" ") + ")" : "") };
        if (perPlayer) o.player_id = pid;
        return o;
      }
      return "<tr><td>" + esc(label) + "</td>" +
        "<td>" + num(r.points) + "</td><td>" + num(r.errors) + "</td><td>" + signed(r.balance) + "</td>" +
        cell(r.serve.total, f("S"), "sep") + cell(r.serve.aces, f("S", ["#"])) + cell(r.serve.errors, f("S", ["="])) + "<td>" + signedPct(r.serve.efficiency) + "</td>" +
        cell(r.reception.total, f("R"), "sep") + "<td>" + pct(r.reception.perfect_pct) + "</td><td>" + pct(r.reception.positive_pct) + bar(r.reception.positive_pct) + "</td>" +
        cell(r.reception.errors, f("R", ["="])) + "<td>" + num(r.reception.average) + "</td>" +
        cell(r.attack.total, f("A"), "sep") + cell(r.attack.kills, f("A", ["#"])) + cell(r.attack.errors, f("A", ["="])) + cell(r.attack.blocked, f("A", ["/"])) +
        "<td>" + signedPct(r.attack.efficiency) + "</td>" +
        cell(r.block.points, f("B", ["#"]), "sep") + cell(r.block.total, f("B")) +
        cell(r.dig.total, f("D"), "sep") + "<td>" + pct(r.dig.success_pct) + "</td></tr>";
    }
    var body = rows.map(function (r) { return row(r, r.player_id == null ? "Sin asignar" : playerLabel(r), "A", true); }).join("");
    var foot = totals ? "<tfoot>" + row(totals, "Todo el equipo", "A", false) + "</tfoot>" : "";
    return '<table class="vt-table">' + head + "<tbody>" + body + "</tbody>" + foot + "</table>";
  }

  function teamCompare(teams, names) {
    var rows = [
      ["Puntos directos", teams.A.points, teams.B.points, "n"],
      ["Errores", teams.A.errors, teams.B.errors, "n"],
      ["Aces", teams.A.serve.aces, teams.B.serve.aces, "n"],
      ["Errores de saque", teams.A.serve.errors, teams.B.serve.errors, "n"],
      ["Eficacia de saque", teams.A.serve.efficiency, teams.B.serve.efficiency, "p"],
      ["Recepción positiva", teams.A.reception.positive_pct, teams.B.reception.positive_pct, "p"],
      ["Ataques", teams.A.attack.total, teams.B.attack.total, "n"],
      ["Puntos de ataque", teams.A.attack.kills, teams.B.attack.kills, "n"],
      ["% de acierto en ataque", teams.A.attack.kill_pct, teams.B.attack.kill_pct, "p"],
      ["Eficacia de ataque", teams.A.attack.efficiency, teams.B.attack.efficiency, "p"],
      ["Puntos de bloqueo", teams.A.block.points, teams.B.block.points, "n"],
    ];
    return '<table class="vt-table"><thead><tr><th></th><th><i class="vt-swatch" style="background:var(--team-a)"></i> ' + esc(names.A) +
      '</th><th><i class="vt-swatch" style="background:var(--team-b)"></i> ' + esc(names.B) + "</th></tr></thead><tbody>" +
      rows.map(function (r) {
        var f = r[3] === "p" ? pct : num;
        return "<tr><td>" + r[0] + "</td><td>" + f(r[1]) + "</td><td>" + f(r[2]) + "</td></tr>";
      }).join("") + "</tbody></table>" +
      '<p class="vt-note">Del rival solo se cuentan las acciones que se hayan etiquetado.</p>';
  }

  function rotationsTable(rotations, rallies) {
    var servers = {};
    (rallies || []).forEach(function (r) { if (r.server && !servers[r.rotation]) servers[r.rotation] = r.server; });
    var hasServers = Object.keys(servers).length > 0;
    return '<table class="vt-table"><thead><tr><th>Rotación</th>' + (hasServers ? '<th style="text-align:left">Saca</th>' : "") +
      '<th title="Puntos ganados cuando recibimos">Side-out</th><th></th><th title="Puntos ganados cuando sacamos">Break</th><th></th><th>+/−</th></tr></thead><tbody>' +
      rotations.map(function (r) {
        var diff = r.diff != null ? r.diff : (r.sideout_won + r.break_won) - ((r.sideout_rallies - r.sideout_won) + (r.break_rallies - r.break_won));
        return "<tr><td>R" + r.rotation + "</td>" + (hasServers ? "<td style=\"text-align:left\">" + esc(servers[r.rotation] || "") + "</td>" : "") +
          "<td>" + r.sideout_won + "/" + r.sideout_rallies + "</td><td>" + pct(r.sideout_pct) + bar(r.sideout_pct) + "</td>" +
          "<td>" + r.break_won + "/" + r.break_rallies + "</td><td>" + pct(r.break_pct) + bar(r.break_pct) + "</td>" +
          "<td>" + signed(diff) + "</td></tr>";
      }).join("") + "</tbody></table>" +
      '<p class="vt-note">Side-out: % de puntos ganados recibiendo. Break: % de puntos ganados sacando. Las rotaciones se cuentan desde la alineación inicial de cada set.</p>';
  }

  // ---- Informe de partido -----------------------------------------------------
  function renderMatch(data, opts) {
    var st = data.stats, names = { A: data.team.name, B: data.match.opponent };
    var players = {};
    (data.players || []).forEach(function (p) { players[p.id] = p; });
    var A = st.teams.A;
    var html = "";
    var official = data.match.result || [];
    var setChips = official.length
      ? official.map(function (s, i) { return '<span class="' + (s[0] > s[1] ? "won" : "") + '">Set ' + (i + 1) + ": " + s[0] + "–" + s[1] + "</span>"; }).join("") +
        '<span class="vt-muted">resultado oficial</span>'
      : st.sets.map(function (s) {
        return '<span class="' + (s.winner === "A" ? "won" : "") + '">Set ' + s.set + ": " + s.score_a + "–" + s.score_b + "</span>";
      }).join("");
    var big = official.length
      ? official.filter(function (s) { return s[0] > s[1]; }).length + "–" + official.filter(function (s) { return s[1] > s[0]; }).length
      : st.sets_won.A + "–" + st.sets_won.B;
    html += '<section class="card"><div class="vt-header"><div><h1>' + esc(names.A) + " vs " + esc(names.B) + "</h1>" +
      '<p class="sub">' + esc(data.match.date || "") + (data.match.title ? " · " + esc(data.match.title) : "") + "</p>" +
      '<div class="vt-sets">' + setChips + "</div></div>" +
      '<div class="vt-score"><div class="team"><i class="vt-swatch" style="background:var(--team-a)"></i>' + esc(names.A) + '</div><div class="big">' +
      big + '</div><div class="team">' + esc(names.B) + '<i class="vt-swatch" style="background:var(--team-b)"></i></div></div></div>' +
      (st.totals.ai_included ? '<p class="vt-note">Incluye ' + st.totals.ai_included + " acciones de la IA sin revisar. Pueden tener errores: revísalas en Sugerencias IA para afinar los números.</p>"
        : st.totals.pending_suggestions ? '<p class="vt-note">Hay ' + st.totals.pending_suggestions + " sugerencias de la IA sin revisar: no cuentan hasta que las aceptes.</p>" : "") +
      "</section>";

    if (!st.totals.events) {
      return html + '<section class="card"><div class="vt-empty">Todavía no hay acciones etiquetadas en este partido.</div></section>';
    }

    html += '<div class="vt-tiles" style="margin-bottom:16px">' +
      tile("Side-out", pct(st.phases.sideout.pct), st.phases.sideout.won + " de " + st.phases.sideout.rallies + " recibiendo",
        ["Side-out", "Puntos ganados cuando saca el rival"]) +
      tile("Break", pct(st.phases.break.pct), st.phases.break.won + " de " + st.phases.break.rallies + " sacando",
        ["Break-point", "Puntos ganados con nuestro saque"]) +
      tile("Eficacia de ataque", signedPct(A.attack.efficiency), A.attack.kills + " puntos, " + (A.attack.errors + A.attack.blocked) + " errores/bloqueos de " + A.attack.total,
        ["(puntos − errores − bloqueados) ÷ ataques"]) +
      tile("Recepción positiva", pct(A.reception.positive_pct), "media " + num(A.reception.average) + " sobre 3 · " + A.reception.total + " recepciones") +
      tile("Saque", A.serve.aces + " aces", A.serve.errors + " errores de " + A.serve.total + " saques") +
      tile("Puntos − errores", signed(A.balance), A.points + " puntos directos, " + A.errors + " errores") +
      "</div>";

    var cats = ["ataque", "bloqueo", "ace", "error_rival"];
    if ((st.point_kinds.A.otro || 0) + (st.point_kinds.B.otro || 0)) cats.push("otro");
    html += '<div class="vt-grid">' +
      card("Cómo se ganaron los puntos", "Origen de cada punto del marcador",
        legend([["--team-a", names.A], ["--team-b", names.B]]) +
        groupedBars(cats, [{ name: names.A, color: "--team-a", values: st.point_kinds.A || {} }, { name: names.B, color: "--team-b", values: st.point_kinds.B || {} }])) +
      card("Comparativa de equipos", "", teamCompare(st.teams, names)) +
      "</div>";

    var sets = st.sets.map(function (s) { return s.set; });
    html += card("Evolución del marcador", "Diferencia de puntos rally a rally. Pasa el ratón para ver el marcador.",
      '<div class="vt-grid">' + sets.map(function (s) { return momentum(st.rallies, s, names); }).join("") + "</div>");

    html += card("Estadísticas por jugador/a", opts.clickable ? "Pulsa en un número para ver esas jugadas en el vídeo." : "",
      playersTable(st.players, !!opts.clickable, st.teams.A));

    html += card("Rotaciones", "", rotationsTable(st.rotations, st.rallies));

    function pts(team, skill) {
      return ((st.heat[team] || {})[skill] || { points: [] }).points.map(function (p) {
        return { x: p.x, y: p.y, grade: p.grade, player: p.player_id && players[p.player_id] ? playerLabel(players[p.player_id]) : "" };
      });
    }
    var courts = [
      halfCourt(pts("A", "S"), "B", "Nuestros saques", "Dónde caen en el campo rival"),
      halfCourt(pts("A", "A"), "B", "Nuestros ataques", "Dónde terminan en el campo rival"),
      halfCourt(pts("B", "S"), "A", "Saques del rival", "Dónde caen en nuestro campo"),
      halfCourt(pts("B", "A"), "A", "Ataques del rival", "Dónde terminan en nuestro campo"),
    ];
    if (data.presence && data.presence.A && data.presence.A.length) courts.push(presenceCourt(data.presence.A, "Presencia de nuestro equipo"));
    var nPts = ["S", "A"].reduce(function (acc, s) { return acc + pts("A", s).length + pts("B", s).length; }, 0);
    html += card("Mapas de calor", "Vista desde detrás de nuestro campo. ● punto · ✕ error · ○ resto. Zonas numeradas como en DataVolley.",
      nPts ? '<div class="vt-courts">' + courts.join("") + "</div>" : '<div class="vt-empty">Marca dónde cae el balón (clic en el campo al etiquetar) para ver los mapas de calor.</div>');
    return html;
  }

  // ---- Informe de temporada -------------------------------------------------
  function renderSeason(data, opts) {
    var st = data.stats, ms = data.matches || [], up = data.upcoming || [];
    var tagged = ms.filter(function (m) { return m.tagged !== false; });
    var won = ms.filter(function (m) { return m.sets_won.A > m.sets_won.B; }).length;
    var setsFor = ms.reduce(function (a, m) { return a + m.sets_won.A; }, 0);
    var setsAgainst = ms.reduce(function (a, m) { return a + m.sets_won.B; }, 0);
    var html = '<section class="card"><h1>' + esc(data.team.name) + '</h1><p class="sub">Resumen de temporada · ' + ms.length + " partidos jugados" +
      (up.length ? " · " + up.length + " por jugar" : "") + "</p></section>";
    if (!ms.length && !up.length) return html + '<section class="card"><div class="vt-empty">Aún no hay partidos.</div></section>';
    var A = st.teams.A;
    html += '<div class="vt-tiles" style="margin-bottom:16px">' +
      tile("Partidos", ms.length, won + " ganados · " + (ms.length - won) + " perdidos") +
      tile("Sets", setsFor + "–" + setsAgainst, "a favor – en contra") +
      tile("Side-out", pct(st.phases.sideout.pct), st.phases.sideout.won + " de " + st.phases.sideout.rallies) +
      tile("Eficacia de ataque", signedPct(A.attack.efficiency), A.attack.total + " ataques") +
      tile("Recepción positiva", pct(A.reception.positive_pct), A.reception.total + " recepciones") +
      "</div>";
    function partials(m) {
      return (m.result || []).map(function (s) { return s[0] + "-" + s[1]; }).join(" · ");
    }
    function where(m) { return m.home == null ? "" : m.home ? "casa" : "fuera"; }
    if (ms.length) html += card("Partidos", tagged.length < ms.length ? "Los partidos sin etiquetar solo muestran el resultado oficial." : "",
      '<table class="vt-table"><thead><tr><th>Partido</th><th>Fecha</th><th>Sets</th><th>Parciales</th><th>Side-out</th><th>Break</th><th>Efic. ataque</th><th>Rec. positiva</th><th>Pts−Err</th></tr></thead><tbody>' +
      ms.map(function (m) {
        var w = m.sets_won.A > m.sets_won.B;
        return "<tr><td>vs " + esc(m.opponent) + (where(m) ? ' <span class="vt-muted">(' + where(m) + ")</span>" : "") + "</td><td>" + esc(m.date) +
          '</td><td><span class="' + (w ? "vt-pos" : "vt-neg") + '">' + m.sets_won.A + "–" + m.sets_won.B + "</span></td><td class=\"vt-muted\">" + esc(partials(m)) +
          "</td><td>" + pct(m.sideout_pct) + "</td><td>" + pct(m.break_pct) + "</td><td>" + signedPct(m.attack_eff) + "</td><td>" + pct(m.reception_pos) +
          "</td><td>" + (m.points == null ? "–" : signed(m.points - m.errors)) + "</td></tr>";
      }).join("") + "</tbody></table>");
    if (up.length) html += card("Próximos partidos", "", '<table class="vt-table"><thead><tr><th>Partido</th><th>Fecha</th><th>Jornada</th><th>Pabellón</th></tr></thead><tbody>' +
      up.map(function (m) {
        return "<tr><td>vs " + esc(m.opponent) + (where(m) ? ' <span class="vt-muted">(' + where(m) + ")</span>" : "") + "</td><td>" + esc(m.date) + "</td><td>" + esc(m.title) + "</td><td>" + esc(m.venue || "") + "</td></tr>";
      }).join("") + "</tbody></table>");
    function pts(key) { return tagged.map(function (m) { return { v: m[key], label: "vs " + m.opponent + " · " + m.date, short: m.date }; }); }
    if (tagged.length) html += card("Tendencias", "Un punto por partido etiquetado", '<div class="vt-grid">' +
      trend(pts("sideout_pct"), "Side-out", "%") + trend(pts("attack_eff"), "Eficacia de ataque", "%") + trend(pts("reception_pos"), "Recepción positiva", "%") + "</div>");
    if (!tagged.length) return html + card("Estadísticas por jugador/a", "", '<div class="vt-empty">Carga el vídeo de un partido y etiquétalo (o deja que la IA lo proponga) para ver las estadísticas por jugador/a y por rotación.</div>');
    html += card("Estadísticas por jugador/a (acumuladas)", "", playersTable(st.players, false, st.teams.A));
    html += card("Rotaciones (acumuladas)", "", rotationsTable(st.rotations, null));
    return html;
  }

  function render(el, data, opts) {
    opts = opts || {};
    var body = data.kind === "season" ? renderSeason(data, opts) : renderMatch(data, opts);
    var footer = opts.standalone
      ? '<p class="vt-footer">Informe generado con VolleyTrack el ' + esc((data.generated_at || "").replace("T", " a las ")) + ". Para guardarlo en PDF usa Imprimir → Guardar como PDF.</p>"
      : "";
    el.innerHTML = '<div class="vt-report">' + body + footer + "</div>";
    setupTooltip(el);
    if (opts.onSelect) {
      el.addEventListener("click", function (e) {
        var td = e.target.closest && e.target.closest("[data-filter]");
        if (td) opts.onSelect(JSON.parse(td.getAttribute("data-filter")));
      });
    }
  }

  global.VolleyReport = { render: render, zoneOf: zoneOf, SKILL: SKILL, GRADE: GRADE, esc: esc };
})(typeof window !== "undefined" ? window : this);
