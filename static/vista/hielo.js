/* hielo.js — Lo que tiene pegado el vidrio de la ventana: cristales de hielo, huellas y polvo.

   Se copió de fotos reales de ventanillas (2026-12-31). Entre los dos vidrios hay un agujerito abajo por donde respira
   el aire húmedo de la cabina: ahí se amontonan los cristales, más hacia arriba que hacia los lados, y de ahí se van
   regando. Las marcas de haber limpiado son arcos, y las huellas y el polvo solo se ven a contraluz.
   Antes la escarcha se hacía en el shader con ruido y parecía un televisor sin señal. Todo va en UN dibujo que se hace
   al abrir: en cada cuadro cuesta una sola lectura de textura. Rojo: hielo. Verde: huellas y arcos. Azul: polvo. */
(function (raiz) {
'use strict';

// Medidas en metros desde el centro del vidrio. AGUJERO: el mismo sitio que pinta el shader del vidrio
const ANCHO = .152, ALTO = .215, AGUJERO = [0, -.68 * ALTO];

// Dónde va cada cristal: {x, y, r, giro, brillo, brazos}. Con brazos, una ramita de hielo torcida (parejas y de seis puntas parecían adornos de Navidad); sin ellos, un grano
function cristales(azar) {
  const l = [], pon = (x, y, r, brillo, brazos) => { if (Math.pow(Math.abs(x / ANCHO), 2.9) + Math.pow(Math.abs(y / ALTO), 2.9) < 1.05) l.push({ x, y, r, giro: azar() * 6.283, brillo, brazos }); };
  // El montoncito del agujero: apretado contra el borde y con una lengua hacia arriba
  for (let i = 0; i < 210; i++) { const a = azar() * 6.283, d = .0044 + .024 * Math.pow(azar(), 2.1), s = Math.sin(a); pon(AGUJERO[0] + Math.cos(a) * d * .8, AGUJERO[1] + s * d * (s > 0 ? 1.5 : .55), .0005 + azar() * .0011, .4 + azar() * .45, 0); }
  // Granos sueltos junto al borde de abajo, donde se escurre y se vuelve a congelar
  for (let i = 0; i < 150; i++) { const x = (azar() * 2 - 1) * ANCHO * .8, y = -ALTO * Math.pow(1 - Math.pow(Math.abs(x / ANCHO), 2.9), .3448) * .93; pon(x, y + Math.pow(azar(), 2) * .035, .0003 + azar() * .0007, .3 + azar() * .5, 0); }
  // Ramitas de hielo regadas, casi todas hacia los bordes: el centro queda limpio para mirar
  for (let i = 0; i < 34; i++) { const a = azar() * 6.283, k = .68 + .36 * Math.sqrt(azar()); pon(Math.cos(a) * k * ANCHO, Math.sin(a) * k * ALTO, .001 + azar() * azar() * .0045, .22 + azar() * .3, 3 + Math.floor(azar() * 4)); }
  return l;
}

// El dibujo. `lienzo`: un <canvas>; así se puede probar sin navegador
function pintar(lienzo, azar, lado = 1024) {
  lienzo.width = lienzo.height = lado; const g = lienzo.getContext('2d'); g.fillStyle = '#000'; g.fillRect(0, 0, lado, lado);
  g.globalCompositeOperation = 'lighter'; g.lineCap = 'round';
  // En metros y con el alto hacia arriba: el vidrio es más alto que ancho y sin esto los granos salían ovalados
  g.setTransform(lado / 2 / ANCHO, 0, 0, -lado / 2 / ALTO, lado / 2, lado / 2);
  const mancha = (x, y, r, c, v) => { const q = g.createRadialGradient(x, y, 0, x, y, r); q.addColorStop(0, c + v + ')'); q.addColorStop(1, c + '0)'); g.fillStyle = q; g.fillRect(x - r, y - r, r * 2, r * 2); };
  mancha(AGUJERO[0], AGUJERO[1] + .006, .03, 'rgba(255,0,0,', .3);
  for (const k of cristales(azar)) {
    if (!k.brazos) { mancha(k.x, k.y, k.r * 1.5, 'rgba(255,0,0,', k.brillo); continue; }
    g.strokeStyle = 'rgba(255,0,0,' + k.brillo + ')';
    for (let b = 0; b < k.brazos; b++) { const a = k.giro + b * 6.283 / k.brazos + (azar() - .5) * .7, r = k.r * (.3 + azar() * .7), dx = Math.cos(a), dy = Math.sin(a); g.lineWidth = .00025 + azar() * .0004; g.beginPath(); g.moveTo(k.x, k.y); g.lineTo(k.x + dx * r, k.y + dy * r);
      for (const [d, l] of [[.45, .34], [.72, .22]]) for (const s of [-1, 1]) { const q = a + s * 1.047; g.moveTo(k.x + dx * r * d, k.y + dy * r * d); g.lineTo(k.x + dx * r * d + Math.cos(q) * r * l, k.y + dy * r * d + Math.sin(q) * r * l); } g.stroke(); }
  }
  // Arcos de haber pasado el trapo, y manchas de dedos y de frentes apoyadas
  for (let f = 0; f < 5; f++) { const x = (azar() * 2 - 1) * .16, y = (azar() * 2 - 1) * .2, r = .07 + azar() * .08, a = azar() * 6.283; for (let i = 0; i < 9; i++) { g.lineWidth = .0003 + azar() * .0009; g.strokeStyle = 'rgba(0,255,0,' + (.06 + azar() * .22) + ')'; g.beginPath(); g.arc(x, y, r + i * .0035 + azar() * .002, a + azar() * .3, a + .8 + azar() * .7); g.stroke(); } }
  for (let i = 0; i < 9; i++) mancha((azar() * 2 - 1) * .11, (azar() * 2 - 1) * .13, .008 + azar() * .03, 'rgba(0,255,0,', .1 + azar() * .16);
  for (let i = 0; i < 420; i++) mancha((azar() * 2 - 1) * ANCHO, (azar() * 2 - 1) * ALTO, .0003 + azar() * azar() * .0011, 'rgba(0,0,255,', .25 + azar() * .7);
  return lienzo;
}

const API = { ANCHO, ALTO, AGUJERO, cristales, pintar };
raiz.Hielo = API;
if (typeof module !== 'undefined') module.exports = API;
})(typeof window !== 'undefined' ? window : globalThis);
