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
const API = { menu, elige, pantalla, semilla, CARTA };
raiz.Bordo = API; if (typeof module !== 'undefined') module.exports = API;
})(typeof window !== 'undefined' ? window : globalThis);
