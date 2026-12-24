/* ruta.js — La línea hacia el destino en la pantalla del asiento (vista de pasajero). Lógica pura.

   `ruta`: puntos [lat, lon] desde el origen hasta el destino, los del mapa de la app. Si no hay ruta en el mapa se
   une el origen con el destino por el camino más corto. Se trabaja en Mercator de 0 a 1, como los cuadros del mapa. */
(function (raiz) {
'use strict';
const RAD = Math.PI / 180, lim = (x, a, b) => Math.max(a, Math.min(b, x));
const merc = ([lat, lon]) => { const l = lim(lat, -85, 85) * RAD; return [(lon + 180) / 360, (1 - Math.log(Math.tan(l) + 1 / Math.cos(l)) / Math.PI) / 2]; };
const bueno = p => Array.isArray(p) && Number.isFinite(p[0]) && Number.isFinite(p[1]);

// Camino más corto entre dos sitios, en `n` tramos
function granCirculo(a, b, n = 32) {
  const v = ([la, lo]) => [Math.cos(la * RAD) * Math.cos(lo * RAD), Math.cos(la * RAD) * Math.sin(lo * RAD), Math.sin(la * RAD)], p = v(a), q = v(b), w = Math.acos(lim(p[0] * q[0] + p[1] * q[1] + p[2] * q[2], -1, 1));
  if (w < 1e-6 || Math.PI - w < 1e-3) return [a, b];
  return Array.from({ length: n + 1 }, (_, i) => { const s = Math.sin((1 - i / n) * w) / Math.sin(w), t = Math.sin(i / n * w) / Math.sin(w), x = p.map((c, k) => c * s + q[k] * t); return [Math.atan2(x[2], Math.hypot(x[0], x[1])) / RAD, Math.atan2(x[1], x[0]) / RAD]; });
}
// Lista de puntos en Mercator, sin saltos al cruzar la línea de cambio de fecha. null si no se sabe a dónde va
function linea(ruta, origen, destino, avion) {
  let l = (ruta || []).filter(bueno); if (l.length < 2) { const a = bueno(origen) ? origen : bueno(avion) ? avion : null; if (!a || !bueno(destino)) return null; l = granCirculo(a, destino); }
  const m = l.map(merc); for (let i = 1; i < m.length; i++) m[i][0] -= Math.round(m[i][0] - m[i - 1][0]); return m;
}
// Parte la línea donde va el avión: lo volado y lo que falta (que sale del avión, no de la línea)
function partir(m, avion) {
  const a = merc(avion); a[0] -= Math.round(a[0] - m[0][0]); let mejor = Infinity, k = 0;
  for (let i = 0; i < m.length - 1; i++) for (const c of [a[0] - 1, a[0], a[0] + 1]) { const p = m[i], q = m[i + 1], dx = q[0] - p[0], dy = q[1] - p[1], l = dx * dx + dy * dy, t = l ? lim(((c - p[0]) * dx + (a[1] - p[1]) * dy) / l, 0, 1) : 0, x = p[0] + dx * t, y = p[1] + dy * t, d = Math.hypot(c - x, a[1] - y); if (d < mejor - 1e-12) { mejor = d; k = i; a[0] = c; } }
  return { avion: a, volado: m.slice(0, k + 1).concat([a]), falta: [a].concat(m.slice(k + 1)) };
}
// Encuadre para que quepa todo en w × h con margen: {x, y, e}, pantalla = (punto - centro) * e + mitad
function encuadre(m, w, h, margen = 26) {
  const xs = m.map(p => p[0]), ys = m.map(p => p[1]), x0 = Math.min(...xs), x1 = Math.max(...xs), y0 = Math.min(...ys), y1 = Math.max(...ys);
  return { x: (x0 + x1) / 2, y: (y0 + y1) / 2, e: Math.min((w - margen * 2) / Math.max(x1 - x0, 1e-5), (h - margen * 2) / Math.max(y1 - y0, 1e-5), 40000) };
}
// Los cuadros del mapa que llenan ese encuadre, pocos: [z, x, y] con la x ya dentro del mundo y `u` donde se pinta
function cuadros(q, w, h, tope = 12) {
  const z = lim(Math.round(Math.log2(q.e / 256)), 1, tope), n = 2 ** z, r = [], a = v => Math.floor(v * n);
  for (let x = a(q.x - w / 2 / q.e); x <= a(q.x + w / 2 / q.e); x++) for (let y = Math.max(0, a(q.y - h / 2 / q.e)); y <= Math.min(n - 1, a(q.y + h / 2 / q.e)); y++) r.push({ z, x: ((x % n) + n) % n, y, u: x / n, v: y / n, l: 1 / n });
  return r;
}
// Qué parte del camino va, de 0 a 1, de lo que devuelve `partir`
const parte = r => { const l = m => { let s = 0; for (let i = 1; i < m.length; i++) s += Math.hypot(m[i][0] - m[i - 1][0], m[i][1] - m[i - 1][1]); return s; }, a = l(r.volado), b = l(r.falta); return a + b ? a / (a + b) : 0; };
const API = { parte, merc, granCirculo, linea, partir, encuadre, cuadros };
raiz.Ruta = API; if (typeof module !== 'undefined') module.exports = API;
})(typeof window !== 'undefined' ? window : globalThis);
