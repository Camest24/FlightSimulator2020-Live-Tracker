/* mapaspot.js — BETA: la otra mitad de la pantalla partida del observador en tierra (prueba-spotting.html).

   Un mapa chico y propio, pintado en un canvas: la foto del satélite, el avión con su recorrido y tú con el pedazo que estás mirando.
   No es Mapbox a propósito: sería otra tarjeta 3D entera prendida al lado de esta, y aquí lo primero son los fps. Se pinta diez veces por
   segundo y solo si algo cambió. Mantener pulsado deja una marca y sale «Poner cámara aquí»; el círculo es hasta dónde se alcanza a ver bien el avión. */
(function (raiz) {
'use strict';
const RAD = Math.PI / 180, FOTO = 'https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/', lim = (v, a, b) => Math.max(a, Math.min(b, v));
// Del mundo entero a un cuadro de 0 a 1 (Mercator) y de vuelta
const aMapa = (lat, lon) => { const s = Math.sin(lat * RAD); return [(lon + 180) / 360, .5 - Math.log((1 + s) / (1 - s)) / (4 * Math.PI)]; };
const aTierra = (x, y) => [(2 * Math.atan(Math.exp(Math.PI * (1 - 2 * y))) - Math.PI / 2) / RAD, x * 360 - 180];
const kmDe = (a, b) => Math.hypot((a[0] - b[0]) * 111.195, (a[1] - b[1]) * 111.195 * Math.cos(a[0] * RAD));
// El punto más lejano que se permite hacia ese lado: si tocas por fuera del círculo quedas en la orilla
function dentro(p, centro, km) { const d = kmDe(centro, p); if (d <= km) return p; const k = km / d; return [centro[0] + (p[0] - centro[0]) * k, centro[1] + (p[1] - centro[1]) * k]; }
// Centro y acercamiento para que quepan los puntos, con aire alrededor
function encuadre(l, w, h) { const q = l.map(p => aMapa(p[0], p[1])), x = q.map(p => p[0]), y = q.map(p => p[1]), a = Math.min(...x), b = Math.max(...x), c = Math.min(...y), d = Math.max(...y); return { x: (a + b) / 2, y: (c + d) / 2, z: lim(Math.log2(Math.min(w * .6 / 256 / Math.max(b - a, 1e-7), h * .5 / 256 / Math.max(d - c, 1e-7))), 9, 15.6) }; }

function crear({ canvas, leer, tocar, marcar = () => {} }) {
  const X = canvas.getContext('2d', { alpha: false }), fotos = new Map(), V = { x: .5, y: .5, z: 13 }; let suelto = false, prox = 0, antes = '', llega = 0, w = 0, h = 0, K = 1;
  const medir = () => { K = Math.min(1.5, raiz.devicePixelRatio || 1); w = canvas.clientWidth; h = canvas.clientHeight; if (canvas.width !== Math.round(w * K) || canvas.height !== Math.round(h * K)) { canvas.width = Math.round(w * K); canvas.height = Math.round(h * K); antes = ''; } };
  const foto = (z, x, y) => { const n = 1 << z; x = ((x % n) + n) % n; if (y < 0 || y >= n) return null; const k = z + '/' + y + '/' + x; let f = fotos.get(k); if (f) { fotos.delete(k); fotos.set(k, f); } else { f = new Image(); f.onload = () => { f.ya = true; llega++; }; f.onerror = () => fotos.delete(k); f.src = FOTO + k; fotos.set(k, f); if (fotos.size > 220) fotos.delete(fotos.keys().next().value); } return f; };
  const px = (lat, lon) => { const [x, y] = aMapa(lat, lon), t = 256 * Math.pow(2, V.z); return [(x - V.x) * t + w / 2, (y - V.y) * t + h / 2]; };
  const en = (a, b) => { const t = 256 * Math.pow(2, V.z); return aTierra((a - w / 2) / t + V.x, (b - h / 2) / t + V.y); };
  const AVION = new Path2D('M0-15C1.6-15 2.1-11 2.1-7L2.1-4.5 15 4.2 15 7 2.1 3 1.7 9.6 5.6 12.6 5.6 14.6 0 13 -5.6 14.6 -5.6 12.6 -1.7 9.6 -2.1 3 -15 7 -15 4.2 -2.1-4.5 -2.1-7C-2.1-11-1.6-15 0-15Z');
  const fondo = () => { const z = Math.floor(V.z + .35 + Math.log2(K) * .5), n = 1 << z, t = 256 * Math.pow(2, V.z - z), x0 = V.x * n - w / 2 / t, y0 = V.y * n - h / 2 / t; X.fillStyle = '#1b2430'; X.fillRect(0, 0, w, h);
    for (let j = Math.floor(y0); j <= y0 + h / t; j++) for (let i = Math.floor(x0); i <= x0 + w / t; i++) { const f = foto(z, i, j), a = (i - x0) * t, b = (j - y0) * t; if (!f) continue; if (f.ya) { X.drawImage(f, a, b, t + .6, t + .6); continue; }
      // mientras llega, el pedazo que le toca de una más grande que ya esté
      for (let k = 1; k < 6 && z - k > 3; k++) { const m = 1 << k, g = fotos.get((z - k) + '/' + (j >> k) + '/' + (i >> k)); if (g && g.ya) { const s = 256 / m; X.drawImage(g, (i & (m - 1)) * s, (j & (m - 1)) * s, s, s, a, b, t + .6, t + .6); break; } } } };
  const linea = (l, color, ancho, raya) => { if (l.length < 2) return; X.beginPath(); l.forEach((p, i) => { const q = px(p[0], p[1]); if (i) X.lineTo(q[0], q[1]); else X.moveTo(q[0], q[1]); }); X.setLineDash(raya || []); X.lineWidth = ancho; X.strokeStyle = color; X.stroke(); X.setLineDash([]); };
  const yo = { V, px, en, marca: null, quitar() { yo.marca = null; antes = ''; marcar(null); }, aqui() { const m = yo.marca; if (!m) return; yo.quitar(); tocar(m); }, centrar() { suelto = false; antes = ''; },
    paso(ya) { if (ya < prox || !canvas.clientWidth) return; prox = ya + 100; medir(); const d = leer(); if (!d) return; if (!suelto) { const e = encuadre([d.obs, d.avion], w, h), k = antes ? .18 : 1; V.x += (e.x - V.x) * k; V.y += (e.y - V.y) * k; V.z += (e.z - V.z) * k; }
      const f = [V.x.toFixed(8), V.y.toFixed(8), V.z.toFixed(3), d.avion[0].toFixed(6), d.avion[1].toFixed(6), d.obs[0], d.obs[1], d.yaw.toFixed(0), d.fov.toFixed(0), yo.marca, llega, w, h].join(); if (f === antes) return; antes = f;
      X.setTransform(K, 0, 0, K, 0, 0); fondo(); X.lineJoin = X.lineCap = 'round';
      { const c = px(...d.centro), r = Math.abs(px(d.centro[0] + d.km / 111.195, d.centro[1])[1] - c[1]); X.beginPath(); X.arc(c[0], c[1], r, 0, 7); X.lineWidth = 1.5; X.strokeStyle = 'rgba(255,255,255,.5)'; X.setLineDash([2, 7]); X.stroke(); X.setLineDash([]); }
      linea(d.viene, 'rgba(12,17,26,.55)', 5, [1, 9]); linea(d.viene, 'rgba(255,255,255,.85)', 2.5, [1, 9]); linea(d.pasado, 'rgba(12,17,26,.55)', 6); linea(d.pasado, '#fbbf24', 3);
      // Lo que estás mirando: el abanico de la cámara
      const o = px(d.obs[0], d.obs[1]), a = (d.yaw - 90) * RAD, m = Math.max(d.fov * d.asp / 2, 1.2) * RAD, R = Math.hypot(w, h), g = X.createRadialGradient(o[0], o[1], 0, o[0], o[1], R * .55); g.addColorStop(0, 'rgba(125,211,252,.5)'); g.addColorStop(1, 'rgba(125,211,252,0)'); X.beginPath(); X.moveTo(o[0], o[1]); X.arc(o[0], o[1], R * .55, a - m, a + m); X.closePath(); X.fillStyle = g; X.fill();
      X.beginPath(); X.arc(o[0], o[1], 7, 0, 7); X.fillStyle = '#7dd3fc'; X.fill(); X.lineWidth = 2.5; X.strokeStyle = '#0c111a'; X.stroke();
      const p = px(d.avion[0], d.avion[1]); X.save(); X.translate(p[0], p[1]); X.rotate(d.rumbo * RAD); X.lineWidth = 3; X.strokeStyle = 'rgba(12,17,26,.8)'; X.stroke(AVION); X.fillStyle = '#fff'; X.fill(AVION); X.restore();
      if (yo.marca) { const m = px(...yo.marca); X.beginPath(); X.moveTo(m[0], m[1]); X.bezierCurveTo(m[0] - 4, m[1] - 12, m[0] - 13, m[1] - 17, m[0] - 13, m[1] - 27); X.arc(m[0], m[1] - 27, 13, Math.PI, 0); X.bezierCurveTo(m[0] + 13, m[1] - 17, m[0] + 4, m[1] - 12, m[0], m[1]); X.fillStyle = '#fbbf24'; X.fill(); X.lineWidth = 2; X.strokeStyle = '#0c111a'; X.stroke(); X.beginPath(); X.arc(m[0], m[1] - 27, 5, 0, 7); X.fillStyle = '#0c111a'; X.fill(); } } };
  // Un dedo mueve, dos acercan y mantener pulsado marca el punto donde quieres la cámara
  const D = new Map(); let pin = 0, ini = null, reloj = 0; const sitio = e => { const r = canvas.getBoundingClientRect(); return [e.clientX - r.left, e.clientY - r.top]; }, mover = (a, b) => { const t = 256 * Math.pow(2, V.z); V.x -= a / t; V.y = lim(V.y - b / t, .01, .99); suelto = true; antes = ''; prox = 0; };
  const acercar = (k, a, b) => { const q = 256 * Math.pow(2, V.z), x = V.x + (a - w / 2) / q, y = V.y + (b - h / 2) / q; V.z = lim(V.z + k, 5, 17.5); const t = 256 * Math.pow(2, V.z); V.x = x - (a - w / 2) / t; V.y = y - (b - h / 2) / t; suelto = true; antes = ''; prox = 0; };
  canvas.onpointerdown = e => { try { canvas.setPointerCapture(e.pointerId); } catch (x) { /* sin captura igual sirve */ } const p = sitio(e); D.set(e.pointerId, p); pin = 0; clearTimeout(reloj); ini = D.size === 1 ? { p } : null; if (ini) reloj = setTimeout(() => { const d = leer(); if (!ini || !d) return; yo.marca = dentro(en(...ini.p), d.centro, d.km); ini = { p: ini.p, puso: 1 }; antes = ''; prox = 0; marcar(yo.marca); }, 420); };
  canvas.onpointermove = e => { const a = D.get(e.pointerId); if (!a) return; const p = sitio(e); if (ini && Math.hypot(p[0] - ini.p[0], p[1] - ini.p[1]) > 9 && !ini.puso) { ini = null; clearTimeout(reloj); } if (D.size === 1 && !ini) mover(p[0] - a[0], p[1] - a[1]); if (D.size === 1 && ini) return; D.set(e.pointerId, p); if (D.size === 2) { const [q, r] = [...D.values()], l = Math.hypot(q[0] - r[0], q[1] - r[1]); if (pin) acercar(Math.log2(l / pin), (q[0] + r[0]) / 2, (q[1] + r[1]) / 2); pin = l; } };
  canvas.onpointerup = canvas.onpointercancel = e => { D.delete(e.pointerId); pin = 0; clearTimeout(reloj); if (ini && !ini.puso && yo.marca) yo.quitar(); ini = null; };
  canvas.oncontextmenu = e => e.preventDefault();
  canvas.onwheel = e => { e.preventDefault(); acercar(-e.deltaY * .0022, ...sitio(e)); };
  return yo;
}
const API = { crear, aMapa, aTierra, kmDe, dentro, encuadre };
raiz.MapaSpot = API; if (typeof module !== 'undefined') module.exports = API;
})(typeof window !== 'undefined' ? window : globalThis);
