/* fisica.js — Cómo se mueve el avión alrededor tuyo (vista de pasajero). Lógica pura, sin dibujo.

   Las cifras salen de mediciones en cabinas de verdad: la NASA (NTRS 19750020964) encontró que más del 90 % de lo que
   vibra una cabina está por debajo de 3 Hz, con 0,0085 g en crucero tranquilo y hasta 0,12 g en lo demás. Eso es un
   vaivén lento de uno o dos milímetros en crucero y de más de un centímetro cuando se mueve feo; lo rápido (el
   traqueteo de la pista y de la reversa) casi no desplaza: se siente. Todo va en segundos reales, aunque el simulador
   vaya a x4: lo que se acelera es el vuelo, no la cabeza de quien va sentado. */
(function (raiz) {
'use strict';
const lim = (x, a, b) => Math.max(a, Math.min(b, x)), suave = (a, b, x) => { x = lim((x - a) / (b - a), 0, 1); return x * x * (3 - 2 * x); }, RAD = Math.PI / 180;

// Cuánto se mueve el aire: la fuerza G de más, sin contar la que pide la curva (a 30 grados son 1,15 y nadie tiembla)
function turbulencia(d) { if (d.g == null || d.suelo) return 0; const pide = 1 / Math.max(.5, Math.cos((d.banqueo || 0) * RAD)); return lim((Math.abs(d.g / pide - 1) - .03) * 3.2, 0, 1); }
// Cuánto carga el ala, en veces el peso del avión. En la pista va subiendo con la velocidad hasta que lo levanta
function carga(d) { const peso = lim(d.peso == null ? .75 : d.peso, .4, 1), v = d.ias == null ? d.gs || 0 : d.ias; return (d.suelo ? Math.min(.92, Math.pow(v / 145, 2)) * (d.frenos > .5 ? .2 : 1) : d.g == null ? 1 : lim(d.g, -.5, 2.5)) * (.55 + .6 * peso); }
const REPOSO = -.12, VUELO = .34;      // lo que da `alas.flexar`: el ala caída en la puerta y doblada en el aire
/* El ala es un resorte con poco freno: se dobla con la carga y se queda meciendo a su ritmo (los aviones grandes, más
   lento). `blanda`: la flexión del modelo. Devuelve cuánto se dobla ahora */
function ala(blanda) {
  const w = 6.2832 * (blanda > 2 ? 1.05 : 1.7); let f = null, v = 0;
  return (dt, t, d, mueve) => {
    const meta = REPOSO + (VUELO - REPOSO) * carga(d), ruido = Math.sin(t * w * .93) * Math.sin(t * .83 + 1) + .6 * Math.sin(t * w * 1.21 + 2) * Math.sin(t * .47), bache = d.suelo ? lim((d.gs || 0) / 140, 0, 1) * .25 : .06 + mueve; if (f === null) f = meta;
    for (let n = Math.max(1, Math.ceil(dt / .02)), h = dt / n; n > 0; n--) { v += ((meta - f) * w * w - v * w * .24 + ruido * bache * .055 * w * w) * h; f += v * h; }
    return f = lim(f, -.4, .95); };
}
// Hasta qué punto está frenando con todo (reversa y frenos): los nudos que pierde por segundo del simulador
function frenada() { let a = null, u = 0; return (d, ahora) => { if (!d.suelo || (d.gs || 0) < 35) { a = null; return u = Math.max(0, u - .1); } if (!a || ahora - a.t > 3) { a = { t: ahora, v: d.gs }; return u; } const dt = ahora - a.t; if (dt < .45) return u; const pierde = (a.v - d.gs) / dt / Math.max(1, d.ritmo || 1); a = { t: ahora, v: d.gs }; u += (suave(1.5, 5, pierde) - u) * .5; return u; }; }
/* El temblor de la cabeza: {x, y} en metros, {ban, cab} en radianes. `tierra`: qué tan rápido rueda (0 a 1); `aire`:
   turbulencia; `reversa`; `golpe`: {hace, k}, los segundos desde que tocó la pista y con qué fuerza */
function vibra(t, { tierra = 0, aire = 0, reversa = 0, golpe = null }) {
  const S = Math.sin, rafaga = .6 + .4 * S(t * .71) * S(t * .37 + 1), lento = S(t * 5.1) * .45 + S(t * 8.7 + 1) * .25 + S(t * 13.3 + 4) * .2 + S(t * 2.9 + 2) * .4, otro = S(t * 4.3 + 3) * .5 + S(t * 7.1) * .3 + S(t * 11.9 + 5) * .2;
  const rapido = S(t * 41) * .5 + S(t * 57.7 + 1) * .3 + S(t * 71.3 + 2) * .2, tr = tierra * (.75 + .25 * S(t * 1.7)) + reversa * .9; aire *= rafaga;
  const r = { x: otro * (.0006 + .008 * aire + .002 * tr) + rapido * .0006 * tr, y: lento * (.0013 + .015 * aire + .0036 * tr) + rapido * (.0013 * tr + .0008 * aire), ban: otro * (.0003 + .0062 * aire + .0016 * tr) + rapido * .0005 * tr, cab: lento * (.0002 + .0036 * aire + .001 * tr) + rapido * (.0007 * tr + .0003 * aire) };
  if (golpe && golpe.hace < 1.6) { const e = golpe.k * Math.exp(-golpe.hace * 3.6); r.y -= S(golpe.hace * 15) * .02 * e; r.cab -= S(golpe.hace * 11) * .011 * e; }
  return r;
}
// Alerones y frenos de aire de cada ala: {izq, der} con `ale` (-1 arriba, 1 abajo) y `spo` (0 a 1). A la derecha baja el
// alerón izquierdo y sube el derecho; con la palanca muy echada, el freno de aire de ese lado ayuda
function mandos(d) { const p = lim(d.aleron || 0, -1, 1), s = lim(d.frenos || 0, 0, 1), rol = d.suelo ? 0 : q => suave(.25, 1, q) * .45; return { izq: { ale: p, spo: Math.max(s, rol && rol(-p)) }, der: { ale: -p, spo: Math.max(s, rol && rol(p)) } }; }
/* Cuántos cuadros por segundo hacen falta. Con turbulencia, cerca del suelo, caminando o recién tocada la pantalla, 60;
   sentado y quieto en crucero, 30: afuera todo pasa despacio y la batería dura mucho más. En la puerta también, si nadie
   anda por el pasillo: media hora de escala a 60 era media hora pintando lo mismo */
const ritmoCuadros = e => (e.ahorro && (e.crucero || e.puerta && !e.andan) && !e.ocupado && e.quieto > 8 && !(e.mueve > .25) ? 30 : 60);
/* Cuántos puntos se pintan por cada punto de la página. Con 1,5 se ve casi igual que con 2 (cambia menos del 2 % de los
   puntos, casi todos en los bordes) y la tarjeta gráfica trabaja una cuarta parte menos: en el iPad eso es lo que deja
   prendido el desenfoque. Lo que se LEE (la pantalla de cerca, la revista, la hojita) y las fotos van con todo.
   `baja`: 1, o menos si el aparato no daba abasto (`masBaja`) */
const MIRAR = 1.5, LEER = 2, MINIMA = .9;
const nitidez = e => (e.foto ? Math.min(e.pantalla, LEER) : Math.min(e.pantalla, e.lee ? LEER : MIRAR) * e.baja);
const masBaja = (baja, fps, pantalla) => { const b = Math.min(pantalla, MIRAR); return b <= MINIMA ? baja : Math.max(MINIMA / b, baja * (fps < 28 ? .76 : .87)); };
// Cuántos segundos seguidos va lento. No cuentan los primeros, que se van en preparar todo y bajar el paisaje (el desenfoque
// se apagaba para toda la sesión por culpa del arranque), ni el que pasó en otra pestaña
const lento = (antes, { fps, tope, abierto, paso }) => (abierto > 6 && paso < 3 && fps < Math.min(48, tope * .8) ? antes + 1 : 0);
const API = { ritmoCuadros, nitidez, masBaja, lento, turbulencia, carga, ala, frenada, vibra, mandos, REPOSO, VUELO };
raiz.Fisica = API; if (typeof module !== 'undefined') module.exports = API;
})(typeof window !== 'undefined' ? window : globalThis);
