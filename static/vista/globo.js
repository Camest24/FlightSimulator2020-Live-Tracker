/* globo.js — La Tierra entera en la pantalla del asiento, con el día y la noche donde van de verdad.

   Se arma con los 16 cuadros del mapa del zoom 2, punto por punto, y se guarda: solo se vuelve a hacer cuando el avión o el
   sol se han movido algo. Las cuentas (`subsolar`, `ver`) son puras. Ángulos en grados. */
(function (raiz) {
'use strict';
const R = Math.PI / 180;
// Dónde está el sol en todo lo alto, a partir de cómo lo ve el avión (azimut desde el norte y altura)
function subsolar(lat, lon, az, el) {
  const e = Math.sin(az * R) * Math.cos(el * R), n = Math.cos(az * R) * Math.cos(el * R), u = Math.sin(el * R), sf = Math.sin(lat * R), cf = Math.cos(lat * R), sl = Math.sin(lon * R), cl = Math.cos(lon * R);
  const x = -sl * e - sf * cl * n + cf * cl * u, y = cl * e - sf * sl * n + cf * sl * u, z = cf * n + sf * u; return [Math.asin(Math.max(-1, Math.min(1, z))) / R, Math.atan2(y, x) / R];
}
// Un sitio en el disco visto desde encima de `c`: [x, y, delante], de -1 a 1 y con el norte arriba
function ver(p, c) { const la = p[0] * R, dl = (p[1] - c[1]) * R, f = c[0] * R; return [Math.cos(la) * Math.sin(dl), -(Math.cos(f) * Math.sin(la) - Math.sin(f) * Math.cos(la) * Math.cos(dl)), Math.sin(f) * Math.sin(la) + Math.cos(f) * Math.cos(la) * Math.cos(dl)]; }
const deMerc = ([x, y]) => [Math.atan(Math.sinh(Math.PI * (1 - 2 * y))) / R, x * 360 - 180];
/* `cuadro(z, x, y)`: la imagen o null si no ha llegado. `pintar` devuelve false mientras falten */
function crear(cuadro, lienzo) {
  let tex = null, sale = null, clave = ''; const D = 460;
  const textura = () => { if (tex) return tex; const l = []; for (let y = 0; y < 4; y++) for (let x = 0; x < 4; x++) l.push([x, y, cuadro(2, x, y)]); if (l.some(q => !q[2])) return null; const c = lienzo(1024, 1024), g = c.getContext('2d', { willReadFrequently: true }); for (const [x, y, i] of l) g.drawImage(i, x * 256, y * 256, 256, 256); return (tex = g.getImageData(0, 0, 1024, 1024).data); };
  const armar = (c0, sol) => {
    const t = textura(); if (!t) return false; sale = sale || lienzo(D, D); const g = sale.getContext('2d'), im = g.createImageData(D, D), d = im.data, sf = Math.sin(c0[0] * R), cf = Math.cos(c0[0] * R), s = sol ? ver(sol, c0) : [0, 0, 1], r = D / 2 - 1;
    for (let j = 0; j < D; j++) for (let i = 0; i < D; i++) { const x = (i - D / 2 + .5) / r, y = (D / 2 - j - .5) / r, q = x * x + y * y; if (q > 1) continue; const z = Math.sqrt(1 - q), la = Math.asin(y * cf + z * sf), lo = c0[1] * R + Math.atan2(x, z * cf - y * sf), k = Math.max(-1.484, Math.min(1.484, la)), u = ((lo / (2 * Math.PI) + 1.5) % 1) * 1023 | 0, v = Math.min(1023, (1 - Math.log(Math.tan(k) + 1 / Math.cos(k)) / Math.PI) / 2 * 1024 | 0), a = (v * 1024 + u) * 4, b = (j * D + i) * 4;
      // La noche entra suave, como el atardecer: de 0 a 1 entre 7 grados bajo el horizonte y 4 encima
      const luz = Math.max(0, Math.min(1, (x * s[0] - y * s[1] + z * s[2] + .12) / .19)), w = (.1 + .9 * luz) * (.62 + .38 * Math.pow(z, .55)) * 1.12, aire = Math.pow(1 - z, 3) * (.25 + .75 * luz) * 90;
      d[b] = t[a] * w + aire * .5; d[b + 1] = t[a + 1] * w + aire * .8; d[b + 2] = t[a + 2] * w * 1.04 + aire + (1 - luz) * 9; d[b + 3] = Math.min(1, (1 - Math.sqrt(q)) * r) * 255; }
    g.putImageData(im, 0, 0); return true;
  };
  return { ver, pintar(c, cx, cy, r, c0, sol) {
    const k = [c0[0], c0[1]].concat(sol || []).map(v => Math.round(v * 1.5)).join(); if (k !== clave && armar(c0, sol)) clave = k; if (!sale || !clave) return false;
    const g = c.createRadialGradient(cx, cy, r * .96, cx, cy, r * 1.16); g.addColorStop(0, 'rgba(120,180,255,.5)'); g.addColorStop(.3, 'rgba(90,150,255,.18)'); g.addColorStop(1, 'rgba(70,130,255,0)'); c.fillStyle = g; c.beginPath(); c.arc(cx, cy, r * 1.16, 0, 7); c.fill(); c.drawImage(sale, cx - r, cy - r, r * 2, r * 2); return true; } };
}
const API = { crear, subsolar, ver, deMerc };
raiz.Globo = API; if (typeof module !== 'undefined') module.exports = API;
})(typeof window !== 'undefined' ? window : globalThis);
