/* avioncito.js — El avión visto desde arriba, para los mapas de la pantalla del asiento.

   Cada familia con sus medidas de verdad (largo, envergadura, motores) y la cola, los motores y las puntas del ala del color
   de la aerolínea. Medidas en mitades del largo: la nariz queda en y = -1 y la cola en y = 1. */
(function (raiz) {
'use strict';
/* r: medio ancho del fuselaje; ala: [y donde nace adelante, y donde nace atrás, x de la punta, y de la punta, ancho en la
   punta]; quiebre: dónde se endereza el borde de atrás; cola: lo mismo para el estabilizador; motores: [x, y de la boca, r, largo] */
const TIPOS = {
  a320: { r: .105, ala: [-.24, .13, .95, .2, .085], quiebre: .36, cola: [.72, .9, .33, .9, .07], motores: [[.31, -.27, .062, .25]] },
  '737': { r: .095, ala: [-.2, .13, .9, .22, .075], quiebre: .32, cola: [.72, .9, .36, .91, .07], motores: [[.25, -.27, .055, .24]] },
  '787': { r: .092, ala: [-.26, .1, .955, .3, .035], quiebre: .32, cola: [.74, .9, .32, .92, .06], motores: [[.315, -.29, .06, .23]], flecha: true },
  '777': { r: .084, ala: [-.24, .1, .88, .3, .045], quiebre: .3, cola: [.76, .91, .29, .93, .06], motores: [[.265, -.28, .062, .21]] },
  a330: { r: .088, ala: [-.27, .08, .94, .27, .06], quiebre: .32, cola: [.75, .91, .31, .92, .06], motores: [[.31, -.27, .052, .22]] },
  '747': { r: .092, ala: [-.32, .06, .9, .32, .065], quiebre: .32, cola: [.74, .91, .31, .93, .07], motores: [[.33, -.26, .042, .18], [.59, -.05, .042, .18]], joroba: true },
  e170: { r: .1, ala: [-.18, .16, .87, .2, .085], quiebre: .33, cola: [.72, .9, .34, .9, .08], motores: [[.28, -.24, .052, .24]] },
  atr: { r: .105, ala: [-.2, .05, .995, -.07, .1], quiebre: .4, cola: [.82, .97, .3, .95, .1], motores: [[.3, -.36, .045, .4]], helice: true },
};
const mezcla = (a, b, k) => { const n = h => { h = String(h).replace('#', ''); if (h.length === 3) h = [...h].map(c => c + c).join(''); return [0, 2, 4].map(i => parseInt(h.slice(i, i + 2), 16) || 0); }, p = n(a), q = n(b); return 'rgb(' + p.map((v, i) => Math.round(v + (q[i] - v) * k)).join(',') + ')'; };
/* Pinta en (0, 0) con la nariz hacia arriba. `e`: píxeles de medio avión; `giro`: hélices, en vueltas */
function pintar(c, tipo, marca, e, giro = 0) {
  const t = TIPOS[String(tipo).replace('747s', '747')] || TIPOS.a320, M = marca || '#3c6ea5', fino = e > 34, [y0, y1, xt, yt, cp] = t.ala; c.save(); c.scale(e, e); c.lineJoin = c.lineCap = 'round';
  const camino = l => { c.beginPath(); l.forEach(([x, y], i) => c[i ? 'lineTo' : 'moveTo'](x, y)); c.closePath(); };
  const cuerpo = r => { c.beginPath(); c.moveTo(0, -1); c.bezierCurveTo(r * .75, -.985, r, -.87, r, -.74); c.lineTo(r, .42); c.bezierCurveTo(r, .68, r * .42, .88, r * .16, 1); c.lineTo(-r * .16, 1); c.bezierCurveTo(-r * .42, .88, -r, .68, -r, .42); c.lineTo(-r, -.74); c.bezierCurveTo(-r, -.87, -r * .75, -.985, 0, -1); c.closePath(); };
  const ala = s => { c.beginPath(); c.moveTo(0, y0 - .02); c.lineTo(s * t.r, y0); c.lineTo(s * xt, yt); if (t.flecha) c.quadraticCurveTo(s * (xt + .02), yt + cp * .6, s * (xt + .01), yt + cp * 1.6); else c.lineTo(s * xt, yt + cp); c.lineTo(s * t.quiebre, Math.max(y1 - .01, yt * .45 + y1 * .5)); c.lineTo(s * t.r, y1 + .03); c.lineTo(0, y1 + .04); c.closePath(); };
  const cola = s => { const [a, b, x, y, p] = t.cola; camino([[0, a - .02], [s * x, y - p * .2], [s * x, y + p * .75], [0, b + .02]]); };
  // La sombra de todo el avión, de una vez
  c.save(); c.shadowColor = 'rgba(0,0,0,.6)'; c.shadowBlur = e * .16; c.shadowOffsetX = e * .05; c.shadowOffsetY = e * .09; c.fillStyle = '#dfe4ea'; cuerpo(t.r); c.fill(); for (const s of [-1, 1]) { ala(s); c.fill(); cola(s); c.fill(); } c.restore();
  const metal = c.createLinearGradient(0, y0, 0, yt + cp + .05); metal.addColorStop(0, '#f6f8fa'); metal.addColorStop(.55, '#d3d9e0'); metal.addColorStop(1, '#aeb7c2');
  if (!t.helice) motores();
  for (const s of [-1, 1]) {
    ala(s); c.fillStyle = metal; c.fill(); cola(s); const g = c.createLinearGradient(0, t.cola[0], 0, t.cola[1] + .05); g.addColorStop(0, '#f3f5f8'); g.addColorStop(1, '#b7c0ca'); c.fillStyle = g; c.fill();
    // La punta del ala, del color de la casa, y las juntas de los alerones
    if (!t.helice) { c.save(); ala(s); c.clip(); c.fillStyle = M; c.fillRect(s > 0 ? xt - .045 : -xt - .05, yt - .1, .1, cp + .3); c.restore(); }
    if (fino) { c.strokeStyle = 'rgba(70,82,98,.45)'; c.lineWidth = .008; c.beginPath(); c.moveTo(s * (t.r + .02), y1 - .02); c.lineTo(s * t.quiebre, yt * .4 + y1 * .46 - .02); c.lineTo(s * xt * .93, yt + cp * .55); c.stroke(); c.beginPath(); c.moveTo(s * xt * .66, yt * .7 + y0 * .3 + (y1 - y0) * .34); c.lineTo(s * xt * .66, yt * .7 + y1 * .3 + cp); c.stroke(); }
  }
  if (t.helice) motores();
  const g = c.createLinearGradient(-t.r, 0, t.r, 0); for (const [p, q] of [[0, '#a5afbb'], [.22, '#e9edf1'], [.46, '#ffffff'], [.74, '#dfe4ea'], [1, '#939eab']]) g.addColorStop(p, q); cuerpo(t.r); c.fillStyle = g; c.fill();
  if (t.joroba) { const j = c.createLinearGradient(-t.r * .7, 0, t.r * .7, 0); j.addColorStop(0, 'rgba(140,152,166,.7)'); j.addColorStop(.45, '#fff'); j.addColorStop(1, 'rgba(140,152,166,.7)'); c.fillStyle = j; c.beginPath(); c.ellipse(0, -.62, t.r * .68, .25, 0, 0, 7); c.fill(); }
  // Atrás, la pintura de la cola; adelante, los vidrios de la cabina de mando
  c.save(); cuerpo(t.r); c.clip(); const f = c.createLinearGradient(-t.r, 0, t.r, 0); f.addColorStop(0, mezcla(M, '#000000', .35)); f.addColorStop(.45, mezcla(M, '#ffffff', .16)); f.addColorStop(1, mezcla(M, '#000000', .35)); c.fillStyle = f; c.beginPath(); c.moveTo(-1, .66); c.lineTo(0, .54); c.lineTo(1, .66); c.lineTo(1, 1.1); c.lineTo(-1, 1.1); c.fill();
  c.fillStyle = '#1b2430'; c.beginPath(); c.moveTo(-t.r * .8, -.865); c.quadraticCurveTo(0, -.955, t.r * .8, -.865); c.lineTo(t.r * .62, -.835); c.quadraticCurveTo(0, -.9, -t.r * .62, -.835); c.fill(); c.restore();
  // El timón, de canto: una cuchilla con su brillo
  c.fillStyle = mezcla(M, '#000000', .3); camino([[0, .6], [.017, .8], [.014, 1.02], [-.014, 1.02], [-.017, .8]]); c.fill(); c.fillStyle = mezcla(M, '#ffffff', .45); camino([[0, .62], [.005, .82], [.004, 1.01], [-.004, 1.01], [-.005, .82]]); c.fill();
  c.restore();
  function motores() { for (const [x, y, r, l] of t.motores) for (const s of [-1, 1]) { const m = c.createLinearGradient(s * x - r, 0, s * x + r, 0); m.addColorStop(0, '#8d97a4'); m.addColorStop(.4, '#ffffff'); m.addColorStop(1, '#8a94a1'); c.fillStyle = t.helice ? m : mezcla(M, '#ffffff', .1); c.beginPath(); c.moveTo(s * x - r * .82, y); c.quadraticCurveTo(s * x - r * 1.12, y + l * .4, s * x - r * .6, y + l); c.lineTo(s * x + r * .6, y + l); c.quadraticCurveTo(s * x + r * 1.12, y + l * .4, s * x + r * .82, y); c.closePath(); c.fill();
    if (t.helice) { c.fillStyle = 'rgba(220,228,238,.28)'; c.beginPath(); c.ellipse(s * x, y, .15, .022, 0, 0, 7); c.fill(); c.strokeStyle = 'rgba(30,36,44,.75)'; c.lineWidth = .014; for (let k = 0; k < 3; k++) { const a = Math.cos((giro + k / 6) * Math.PI * 2) * .145; c.beginPath(); c.moveTo(s * x - a, y - .004); c.lineTo(s * x + a, y + .004); c.stroke(); } }
    else { c.globalAlpha = .4; c.fillStyle = m; c.fill(); c.globalAlpha = 1; c.strokeStyle = '#eef2f6'; c.lineWidth = .014; c.beginPath(); c.moveTo(s * x - r * .8, y); c.lineTo(s * x + r * .8, y); c.stroke(); } } }
}
const API = { pintar, TIPOS, mezcla };
raiz.Avioncito = API; if (typeof module !== 'undefined') module.exports = API;
})(typeof window !== 'undefined' ? window : globalThis);
