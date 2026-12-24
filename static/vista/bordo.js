/* bordo.js — Qué se come y qué se ve en las pantallas durante el vuelo (vista de pasajero).

   Lógica pura: index.html dibuja lo que esto decide. La comida depende del vuelo (duración, aerolínea, hora y un número
   propio de ese vuelo) y cada quien elige lo suyo. Las pantallas siguen lo que se sabe de cómo las usa la gente: el
   mapa es lo más visto en Delta (45 % en 2024) y el 20 % no ve otra cosa; de los que ven algo, casi la mitad lo hace
   en su propio celular (SITA, 7.395 pasajeros). O sea: ni todas prendidas ni todas en lo mismo. */
(function (raiz) {
'use strict';
const revuelto = (sem, n) => { let h = (Math.imul((sem >>> 0) ^ 0x51ed270b, 2654435761) + Math.imul(n + 1, 1597334677)) >>> 0; h = Math.imul(h ^ (h >>> 15), 2246822519) >>> 0; h = Math.imul(h ^ (h >>> 13), 3266489917) >>> 0; return ((h ^ (h >>> 16)) >>> 0) / 4294967296; };
const semilla = t => { let h = 2166136261; for (const c of String(t)) h = Math.imul(h ^ c.charCodeAt(0), 16777619) >>> 0; return h; };

// [nombre, cosas en la mesa, cuándo: d solo de mañana, n nunca de mañana; co: solo aerolíneas de Colombia].
// Cada cosa es un nombre y, si hace falta, sus colores: plato = lo principal, el acompañamiento y lo verde
const CARTA = [
  [['café y galleta', 'cafe galleta'], ['jugo de naranja y maní', 'vaso#f2a33a bolsa#c98a2e'], ['agua y galletas saladas', 'vaso#dfeaf2 bolsa#3f7f5a'], ['gaseosa y papas', 'vaso#4a2618 bolsa#c8312b', 'n'], ['tinto y bocadillo con queso', 'cafe bocadillo', 'co'], ['jugo de lulo y achiras', 'vaso#b9c04a bolsa#e0b04a', 'co']],
  [['sándwich de pavo y jugo', 'sandwich#d99a86 vaso#f2a33a'], ['sándwich de queso y café', 'sandwich#f0c04a cafe'], ['cruasán, fruta y café', 'pan#c98338 fruta cafe', 'd'], ['ensalada de pollo y agua', 'cuenco#c98f5a vaso#dfeaf2', 'n'], ['empanadas y gaseosa', 'empanadas vaso#4a2618', 'co n'], ['arepa con queso y chocolate', 'arepa cafe', 'co d']],
  [['pollo con arroz', 'bandeja plato#b8743a#f4efe2#5f8f3f cuenco pan#d9a45c vaso#dfeaf2 postre#5a3222', 'n'], ['pasta con tomate', 'bandeja plato#c23f28#ecc877#4f8a3c cuenco pan#d9a45c vaso#f2a33a postre#d98aa0', 'n'], ['carne con puré', 'bandeja plato#6e3b26#f0dfa8#6a9a44 cuenco pan#d9a45c vaso#4a2618 postre#f0d68a', 'n'], ['pescado con papas', 'bandeja plato#e6c79a#e8c25e#5f8f3f cuenco pan#d9a45c vaso#dfeaf2 postre#c9622e', 'n'], ['omelette con papas', 'bandeja plato#f2c53d#c98a4a#5f8f3f fruta pan#c98338 cafe', 'd'], ['pancakes con fruta', 'bandeja plato#d9a050#d9a050#b5283a fruta pan#d9a45c cafe', 'd'], ['huevos con arepa', 'bandeja plato#f2c53d#efe2bd#c23f28 fruta pan#d9a45c cafe', 'co d'], ['lechona con arroz', 'bandeja plato#a8642f#f1e3b8#5f8f3f cuenco pan#efe2bd vaso#b9c04a postre#8a1f2a', 'co n']],
  [['lomo en salsa con vino', 'bandeja losa#5a2c1c#f0dfa8#5f8f3f cuenco pan#d9a45c copa#5e1022 postre#5a3222', 'n'], ['salmón con vegetales', 'bandeja losa#ec8b62#f4efe2#4f8a3c cuenco pan#d9a45c copa#e9dfa0 postre#d98aa0', 'n'], ['huevos, fruta y pan recién hecho', 'bandeja losa#f2c53d#b8743a#5f8f3f fruta pan#c98338 cafe', 'd']]];
/* `v`: {min: duración del vuelo, estilo de la aerolínea, hora local en segundos, pais, clave del vuelo}.
   Devuelve dos opciones para económica, una para ejecutiva y a cuántos les llega algo (en las de bajo costo se compra) */
function menu(v) {
  const m = v.min || 60, h = v.hora == null ? 12 : v.hora / 3600 % 24, manana = h >= 4 && h < 10, sem = semilla(v.clave || ''), barata = v.estilo === 'bajo_costo';
  const nivel = v.estilo === 'regional' ? (m > 120 ? 1 : 0) : barata ? (m > 60 ? 1 : 0) : m < 80 ? 0 : m < 210 ? 1 : 2;
  const de = n => CARTA[n].filter(x => { const c = (x[2] || '').split(' '); return !(c.includes('d') && !manana) && !(c.includes('n') && manana) && !(c.includes('co') && v.pais !== 'CO'); }).map((x, i) => [revuelto(sem, i + n * 20), x]).sort((a, b) => a[0] - b[0]).map(([, x]) => ({ nombre: x[0], cosas: x[1].split(' ').map(c => { const [que, ...color] = c.split('#'); return { que, color: color.map(q => '#' + q) }; }) }));
  const l = de(nivel); return { nivel, opciones: [l[0], l[1] || l[0]], ejecutiva: de(Math.min(3, nivel + 1))[0], toman: barata ? .38 : v.estilo === 'regional' ? .8 : .9 };
}
// Lo que elige cada quien: 0 o 1 de las opciones, 2 la de ejecutiva, -1 nada
const elige = (m, sem, clase) => revuelto(sem, 3) > (clase === 'j' || clase === 'f' ? .94 : m.toman) ? -1 : clase === 'j' || clase === 'f' ? 2 : revuelto(sem, 4) < .55 ? 0 : 1;

// Qué tiene alguien en su pantalla. `p`: {sem, duerme, ocupado (celular o libro), nino, vacia}; `min`: minutos de vuelo.
// Cada quien cambia de idea a su ritmo, más o menos cada cuarto de hora
function pantalla(p, min, suelo) {
  if (suelo) return 'bienvenida'; const q = revuelto(p.sem, 20 + Math.floor(min / 14 + revuelto(p.sem, 6))), g = revuelto(p.sem, 9);
  if (p.vacia) return g < .5 ? 'bienvenida' : 'apagada';
  if (p.duerme) return q < .2 ? 'mapa' : 'apagada';
  if (p.ocupado) return q < .34 ? 'mapa' : q < .4 ? 'cine' : 'apagada';
  if (p.nino) return q < .55 ? 'dibujos' : q < .82 ? 'juego' : q < .92 ? 'mapa' : 'apagada';
  if (g < .2) return q < .9 ? 'mapa' : 'apagada';                                // los que no ven otra cosa
  return q < .14 ? 'mapa' : q < .4 ? 'drama' : q < .6 ? 'cine' : q < .65 ? 'dibujos' : q < .74 ? 'menu' : q < .79 ? 'juego' : 'apagada';
}

/* Las rondas de la tripulación en crucero, además del servicio que ordena el capitán (2026-12-24: el usuario nunca había
   visto el carrito, porque salía una sola vez por vuelo). `t`: segundos del reloj del simulador, para que a x4 vaya igual;
   `clave` corre el horario de cada vuelo. {que, u: por dónde va de 0 a 1, k: cuál ronda es} o null si no hay nadie */
const RONDAS = ['bebidas', 'basura', 'agua'], CADA = 660, POR_FILA = 7;
function ronda(t, clave, filas) { if (t == null) return null; const s = t + semilla(clave || '') % CADA, k = Math.floor(s / CADA), u = (s - k * CADA) / Math.min(CADA * .5, Math.max(60, filas * POR_FILA)); return { que: RONDAS[k % 3], u: Math.min(1, u), k, pasa: u < 1 }; }
// Cuántos segundos del simulador faltan para la ronda que sigue
const falta = (t, clave) => (t == null ? CADA : CADA - (t + semilla(clave || '') % CADA) % CADA);
/* Qué tiene alguien en su mesita cuando no está comiendo: laptop, cafe, vaso, libro o audifonos; '' si nada. `r`: la ronda
   de ahora; `fila` de 0 a 1. Lo que sirvieron en una ronda se queda hasta que pasan recogiendo */
function objeto(p, r, fila) {
  if (p.duerme) return ''; const q = revuelto(p.sem, 40), sirvio = r && (r.que === 'basura' ? r.u < fila : r.u >= fila), g = r ? r.k - (r.que === 'basura' ? 1 : 0) : 0;
  if (sirvio && revuelto(p.sem, 50 + g % 97) < .55) return r.que !== 'agua' && !p.nino && revuelto(p.sem, 41) < .5 ? 'cafe' : 'vaso';
  return p.nino ? '' : q < .13 ? 'laptop' : q < .19 ? 'libro' : q < .25 ? 'audifonos' : '';
}
// Comer de verdad: en cuántos toques se acaba cada cosa y dónde está en la mesita [x, y], para saber cuál se tocó
const BOCADOS = { cafe: 4, vaso: 4, copa: 4, galleta: 2, bolsa: 3, bocadillo: 2, sandwich: 4, empanadas: 4, arepa: 3, plato: 6, losa: 6, cuenco: 3, fruta: 3, pan: 2, postre: 3 }, BEBE = ['cafe', 'vaso', 'copa'];
const lugar = (que, bandeja) => (que === 'cafe' ? bandeja ? [.125, -.055] : [.1, .015] : que === 'vaso' || que === 'copa' ? bandeja ? [.125, -.055] : [.11, -.03] : que === 'plato' || que === 'losa' ? [-.075, .03] : que === 'postre' ? [.132, .045] : bandeja ? que === 'pan' ? [-.02, -.062] : [.06, .05] : [-.055, .005]);
/* `queda`: cuánto queda de cada cosa, de 1 a 0. Devuelve {i, queda, bebe} con el bocado ya dado, o null si ahí no hay nada
   que comer (entonces el toque es para la mesita) */
function comer(cosas, queda, x, y) {
  const b = cosas.some(c => c.que === 'bandeja'); let m = -1, d = .068; cosas.forEach((c, i) => { if (!BOCADOS[c.que]) return; const l = lugar(c.que, b), r = Math.hypot(l[0] - x, l[1] - y) * (c.que === 'plato' || c.que === 'losa' ? .75 : 1); if (r < d) { d = r; m = i; } });
  if (m < 0) return null; const q = cosas.map((c, i) => (queda && queda[i] != null ? queda[i] : 1)), ya = q[m] <= 0; q[m] = Math.max(0, Math.round((q[m] - 1 / BOCADOS[cosas[m].que]) * 1000) / 1000); if (q[m] < .02) q[m] = 0; return { i: m, queda: q, bebe: BEBE.includes(cosas[m].que), ya };
}
const API = { menu, elige, pantalla, semilla, CARTA, ronda, falta, objeto, comer, lugar, BOCADOS, CADA };
raiz.Bordo = API; if (typeof module !== 'undefined') module.exports = API;
})(typeof window !== 'undefined' ? window : globalThis);
