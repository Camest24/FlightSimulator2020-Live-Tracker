/* aspecto.js — Cómo se ve cada pasajero en la vista 3D, según su sexo y su edad de verdad.

   Antes el pelo salía al azar: quien iba a tu lado podía llamarse José, tener 35 años y verse como una
   señora canosa. Aquí el sexo decide el peinado y la contextura; la edad, las canas, la calva, las gafas y
   el tamaño. `sem` es un número propio de cada persona: siempre la misma cara, aunque cambie de vuelo.
   El tono de piel sale de `sem` y de nada más: el nombre o el país no dicen cómo se ve alguien. */
(function (raiz) {
'use strict';
const CORTO = 0, LARGO = 1, MONO = 2, RIZADO = 3, CALVO = 4;      // el orden de `pelos` en index.html
const lim = (x, a, b) => Math.max(a, Math.min(b, x));

// Azar repetible. Cada rasgo pide el suyo por número: agregar uno nuevo no le cambia la cara a nadie
const dado = (sem, n) => { let h = (Math.imul((sem >>> 0) ^ 0x9e3779b9, 2654435761) + Math.imul(n + 1, 1597334677)) >>> 0; h = Math.imul(h ^ (h >>> 15), 2246822519) >>> 0; h = Math.imul(h ^ (h >>> 13), 3266489917) >>> 0; return ((h ^ (h >>> 16)) >>> 0) / 4294967296; };
// Para cuando el servidor no manda el número de la persona
const semilla = t => { let h = 2166136261; for (const c of String(t)) h = Math.imul(h ^ c.charCodeAt(0), 16777619) >>> 0; return h; };

function aspecto(sexo, edad, sem) {
  const e = edad == null ? 25 + dado(sem, 0) * 20 : edad, d = n => dado(sem, n), F = sexo === 'F', H = sexo === 'M', nino = e < 13, mayor = e >= 60;
  let pelo = F ? (nino ? (d(1) < .65 ? LARGO : MONO) : mayor ? (d(1) < .4 ? MONO : d(1) < .75 ? RIZADO : LARGO) : d(1) < .62 ? LARGO : d(1) < .84 ? MONO : RIZADO) : d(1) < .76 ? CORTO : RIZADO;
  if (H && e >= 32 && d(2) < .06 + .34 * lim((e - 32) / 35, 0, 1)) pelo = CALVO;
  // Las canas empiezan entre los 40 y los 58 y tardan unos veinte años; algunas mujeres se tiñen
  const empieza = 40 + d(3) * 18; let canas = lim((e - empieza) / 20, 0, 1); if (F && e < 72 && d(4) < .4) canas = 0;
  const gorra = !mayor && (!F || pelo === LARGO) && d(5) < .1, crece = lim(e / 13, 0, 1);
  return { pelo: gorra && pelo !== LARGO ? CORTO : pelo, canas, gorra, nino,
    talla: nino ? .68 + .22 * crece : (F ? .93 : H ? .99 : .96) + d(6) * .07 + (e > 17 && d(20) < .07 ? .05 : 0) - (e > 65 ? .02 : 0), ancho: nino ? .94 : (F ? .9 : H ? 1.02 : .96) + d(7) * .08, cabeza: nino ? 1.14 - .1 * crece : F ? .985 : 1,
    barba: H && e >= 20 && d(8) < .32, gafas: d(9) < (nino ? .06 : e < 45 ? .16 : e < 60 ? .34 : .56), audi: !gorra && !mayor && d(10) < .17, piel: d(11), tinte: d(12), ropa: d(13) };
}
// La cara que pone: sale de cómo se siente (0 a 100, la misma cuenta del dibujo del avión) y del susto que haya a bordo.
// Nadie sonríe sin parar: el que va contento descansa la cara de a ratos, y no todos al tiempo
// Con el mismo susto unos abren la boca y otros solo se ponen serios: que no sea un coro. `po` es propio de cada quien
const asustado = (susto, po) => susto > .4 && po < (susto - .4) * .9 + .12;
function gesto(animo, susto, duerme, t, fase, po = 0) {
  if (susto > .4) return asustado(susto, po) ? 'susto' : 'triste'; if (duerme) return 'normal';
  const a = animo == null ? 65 : animo, s = Math.sin(t * .13 + fase * 5);
  return a >= 74 ? (s > -.4 ? 'feliz' : 'normal') : a >= 58 ? (s > .45 ? 'feliz' : 'normal') : a >= 42 ? 'normal' : s > -.5 ? 'triste' : 'normal';
}
// Qué trae cada quien: no todo el mundo viaja con maleta. La maleta de ruedas va siempre en el maletero; el morral, a
// veces ahí y a veces a los pies; el bolso nunca se suelta. Los niños van con las manos libres
function equipaje(sem, nino) { const d = nino ? 1 : dado(sem, 14); return d < .4 ? { es: 'maleta', arriba: true } : d < .66 ? { es: 'morral', arriba: dado(sem, 15) < .5 } : d < .86 ? { es: 'bolso', arriba: false } : { es: '', arriba: false }; }
// Un número propio de cada quien: antes salía al azar al abrir la vista, y según la silla desde donde miraras el vecino
// dormía o leía. `fase` corre los movimientos para que no vayan todos al tiempo
const propio = sem => ({ po: dado(sem, 16), fase: dado(sem, 17) * 6.283 });
// ¿Va dormido? En tierra nadie; de noche, arriba, muchos más
const duerme = (po, noche, suelo) => !suelo && po < .17 + .3 * noche;
/* Cómo va sentado: `hace` dice en qué anda y `brazos`, cómo los lleva. `v`: {duerme, ventana: junto a la ventana, nino}.
   Quien duerme a veces trae su almohada de cuello; con ella la cabeza se cae menos */
function pose(sem, po, v) {
  const d = n => dado(sem, n); if (v.duerme) { const al = !v.nino && d(21) < .45; return { hace: 'duerme', almohada: al, brazos: d(22) < .6 ? 'cruzados' : 'mesa', cae: (d(23) < .5 && !v.ventana ? -1 : 1) * (al ? .1 : .12 + d(24) * .2), baja: al ? -.16 : -.4 }; }
  if (po > .88) return { hace: 'libro', almohada: false, brazos: 'lee' }; if (po > (v.nino ? .55 : .74)) return { hace: 'celu', almohada: false, brazos: 'lee' };
  if (v.ventana && d(25) < (v.nino ? .8 : .42)) return { hace: 'ventana', almohada: false, brazos: 'mesa' };
  return { hace: 'nada', almohada: !v.nino && d(26) < .05, brazos: d(22) < .22 ? 'cruzados' : 'mesa' };
}
// Para dónde mira: escoge un punto, llega en medio segundo y se queda ahí un rato, como la gente. Antes la cabeza iba y
// venía sin parar, igual que un ventilador. {y: giro, x: arriba o abajo}, en radianes
function mirada(sem, t) { const T = 3.5 + dado(sem, 27) * 5, u = t / T + dado(sem, 28) * 50, k = Math.floor(u), de = n => { const g = dado(sem, 100 + n % 9973), q = dado(sem, 300 + n % 9967); return g < .45 ? [(q - .5) * .25, 0] : g < .8 ? [(q - .5) * 1.1, -.05] : [(q - .5) * 1.9, .06]; }, a = de(k), b = de(k + 1), s = (x => x * x * (3 - 2 * x))(Math.max(0, Math.min(1, ((u - k) * T - (T - .55)) / .55))); return { y: a[0] + (b[0] - a[0]) * s, x: a[1] + (b[1] - a[1]) * s }; }
// La luz de su pantalla o su celular en la cara, con la cabina oscura: cuánto y de qué color. Titila con las tomas
function resplandor(que, oscuro, t, fase) { if (!(oscuro > .15) || !que) return null; const k = oscuro * (que === 'celu' ? .8 : que === 'mapa' ? .75 : 1) * (que === 'cine' ? .78 + .22 * Math.sin(t * .9 + fase * 7) * Math.sin(t * 2.3 + fase) : 1); return [1 + 1.1 * k, 1 + 1.45 * k, 1 + 2.1 * k]; }
const API = { aspecto, equipaje, propio, duerme, pose, mirada, resplandor, gesto, asustado, semilla, CORTO, LARGO, MONO, RIZADO, CALVO };
raiz.Aspecto = API; if (typeof module !== 'undefined') module.exports = API;
})(typeof window !== 'undefined' ? window : globalThis);
