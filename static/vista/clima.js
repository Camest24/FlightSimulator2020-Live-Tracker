/* clima.js — El cielo, la lluvia y el vapor según el clima del juego (vista de pasajero). Lógica pura: lo dibuja index.html.

   Lo que se sabe del cielo lo arma server/cielo.py y llega en `aire.cielo`: {cubre 0 a 1, base y techo en pies}. Sin ese
   dato quedan las nubes de siempre. Las nubes son sencillas a propósito (lo pidió el usuario): racimos y una capa plana. */
(function (raiz) {
'use strict';
const lim = (x, a, b) => Math.max(a, Math.min(b, x)), suave = (a, b, x) => { x = lim((x - a) / (b - a), 0, 1); return x * x * (3 - 2 * x); }, KM = .0003048;
/* `alt` en kilómetros. Devuelve:
   racimos: qué parte de las nubes sueltas se ve (0 a 1); sube: a cuántos km está su base, o null; capa: cuánto tapa la
   capa pareja (0: no hay) y a qué altura se dibuja; sombra: cuánto sol se pierde por ir debajo; lluvia y nieve (0 a 1) */
function cielo(aire, alt) {
  const a = aire || {}, c = a.cielo, p = a.precip | 0, r = { racimos: 1, sube: null, capa: 0, nivel: 0, sombra: 0, arriba: false, lluvia: p & 4 ? 1 : 0, nieve: p & 8 ? 1 : 0 };
  // La niebla también tapa el sol, aunque no se sepa de ninguna nube
  if (a.vis_m != null && a.vis_m < 5000) r.sombra = suave(5000, 1500, a.vis_m) * .8;
  if (!c || c.cubre == null) return r;
  const b = c.base == null ? null : c.base * KM, t = c.techo == null ? (b || 0) + .6 : c.techo * KM; r.sube = b; r.racimos = c.cubre >= .95 ? .3 : c.cubre >= .7 ? .85 : lim(c.cubre * 1.7, 0, 1);
  if (c.cubre >= .7 && b != null) { r.capa = c.cubre; r.base = b; r.techo = t; r.arriba = alt > (b + t) / 2; r.nivel = r.arriba ? t : b; r.sombra = Math.max(r.sombra, (c.cubre >= .95 ? 1 : .6) * (1 - suave(b, t, alt))); }
  return r;
}
// Las gotas del vidrio: hacia dónde corren (x hacia la cola, y hacia abajo) y qué tan rápido. Quieto, resbalan por su
// peso; desde unos 60 nudos el aire las acuesta y en vuelo pasan casi derechas. Con mucha velocidad quedan pocas
function gotas(ias) { const v = Math.max(0, ias || 0), u = suave(12, 85, v), g = 1.35 * (1 - u) + .1; return { ang: Math.atan2(Math.sin(g), Math.cos(g)), vel: .22 + 5.5 * suave(20, 170, v), pega: 1 - suave(30, 110, v) }; }
// El vapor que sale de la punta de los flaps y se pega sobre el ala: aire húmedo, flaps afuera y el ala cargando
function vapor(d) {
  if (!d || d.suelo || !(d.flaps > .1) || !(d.ias > 90) || d.agl != null && d.agl > 9000) return 0;
  const a = d.aire || {}, c = a.cielo, alt = d.alt || 0, cerca = c && c.cubre > .4 && c.base != null ? suave(3500, 600, c.base - alt) * (alt < (c.techo || c.base) + 500 ? 1 : 0) : 0;
  const humedo = Math.max(a.nube ? 1 : 0, (a.precip | 0) & 12 ? .95 : 0, a.vis_m != null ? suave(12000, 5000, a.vis_m) * .8 : 0, cerca * .75); return humedo * (.35 + .65 * lim(d.flaps, 0, 1)) * suave(.8, 1.15, d.g == null ? 1 : d.g);
}
const API = { cielo, gotas, vapor };
raiz.Clima = API; if (typeof module !== 'undefined') module.exports = API;
})(typeof window !== 'undefined' ? window : globalThis);
