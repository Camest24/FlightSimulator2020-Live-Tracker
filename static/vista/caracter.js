/* caracter.js — En qué se distingue un avión de otro por dentro, y cómo cambian sus luces. Lógica pura.

   Todas las cabinas salen del mismo taller de piezas y al principio se sentían iguales, solo que más anchas o más angostas
   (lo dijo el usuario). Aquí va lo propio de cada una: qué letrero de salida lleva, si las luces cambian de color, cómo es
   el camino de emergencia, de qué color son los paneles y cómo van cosidas las sillas. */
(function (raiz) {
'use strict';
const lim = (x, a, b) => Math.max(a, Math.min(b, x)), suave = (a, b, x) => { x = lim((x - a) / (b - a), 0, 1); return x * x * (3 - 2 * x); };
/* exit: letrero rojo con la palabra (los de Boeing de siempre) o el muñeco verde (Airbus y 787). aviso: `cig` prohíbe fumar;
   `disp` es el de los aviones nuevos: apagar los aparatos electrónicos. led: luces de colores; sin él, tubo blanco que solo sube
   y baja. camino: franjas que brillan solas (`franja`) o bombillitos (`punto`). costura: 0 dos líneas, 1 canales a lo ancho,
   2 rectángulos, 3 lisa. boton: forma del timbre. palanca: cómo se arma el tobogán: `caja` (Airbus) o `barra` en el piso (Boeing) */
const BASE = { exit: 'verde', aviso: 'cig', led: 0, camino: 'franja', costura: 0, boton: 'cuadro', palanca: 'caja', espejo: 0, tubo: '#fff1dc', pared: '#e4e1da', bajo: '#d3d0c9', maletero: '#ece9e3', mampara: '#c9c4ba', veta: null, techo: '#efece6', cortina: 1 };
const AVION = {
  a320: {},
  737: { exit: 'rojo', palanca: 'barra', boton: 'redondo', espejo: 1, led: 1, costura: 1, pared: '#e8e6e0', bajo: '#cfcdc8', maletero: '#f1f0ec', mampara: '#b9bcc2' },
  e170: { costura: 3, pared: '#e9e9e6', bajo: '#cbccce', maletero: '#eeeeec', mampara: '#a9b0b8', tubo: '#f4f3ff' },
  atr: { costura: 3, camino: 'punto', tubo: '#f1f6ff', pared: '#dfe0dd', bajo: '#c3c5c6', maletero: '#e2e3e1', mampara: '#b4b8bb', cortina: 0 },
  787: { aviso: 'disp', led: 1, palanca: 'barra', boton: 'redondo', espejo: 1, costura: 2, pared: '#eae7e1', bajo: '#d9d5cd', maletero: '#f3f0ea', mampara: '#6d5644', veta: '#5b4636' },
  777: { exit: 'rojo', palanca: 'barra', boton: 'redondo', espejo: 1, led: 1, costura: 1, pared: '#e6e2d8', bajo: '#cfc9bd', maletero: '#ebe7dd', mampara: '#a08a6c', veta: '#8f7a5e' },
  a330: { costura: 2, led: 1, pared: '#e2e0dc', bajo: '#cbc9c6', maletero: '#e8e6e2', mampara: '#8b94a0' },
  747: { exit: 'rojo', palanca: 'barra', camino: 'punto', costura: 1, espejo: 1, tubo: '#ffeccb', pared: '#e5ddcc', bajo: '#cdc4b1', maletero: '#eae2d2', mampara: '#94785a', veta: '#836a4e' } };
// Dentro de una misma familia también hay viejos y nuevos: el A320neo, el 737 MAX, el A330neo y el 747-8 traen lo moderno
function de(avion, tipo = '') {
  const c = Object.assign({}, BASE, AVION[avion === '747s' ? '747' : avion] || {}), t = String(tipo);
  if (/^A(20|21|19|03)N/.test(t) || avion === 'a320' && !t) Object.assign(c, { aviso: 'disp', led: 1 });
  if (/^B3[789]M/.test(t)) c.aviso = 'disp'; if (/^A33[89]/.test(t) || /^A35/.test(t)) Object.assign(c, { aviso: 'disp' }); if (/^A34/.test(t)) c.led = 0; if (/^A35/.test(t)) Object.assign(c, { costura: 3, mampara: '#4d5561', veta: '#434a55' });
  if (/^B748/.test(t)) Object.assign(c, { led: 1, camino: 'franja', tubo: '#fff1dc', maletero: '#efece5', pared: '#e8e4da' }); if (/^A388/.test(t)) Object.assign(c, { exit: 'verde', palanca: 'caja', led: 1, camino: 'franja', mampara: '#8d7a62' });
  return c;
}
// Las de bajo costo no llevan paño en la cabecera ni dónde cargar el celular
const BAJO_COSTO = ['jetsmart', 'wingo', 'viva_air', 'viva_aerobus', 'volaris', 'southwest', 'spirit', 'frontier', 'ryanair', 'easyjet', 'sky'];

/* A qué distancia va cada fila. `clase[f]` (1..n), `salidas`: filas de salida de emergencia, `ancho`: de dos pasillos.
   Devuelve {z: [posición de cada fila desde la 0], muro: Set de la primera fila de cada clase, extra: Set de las de salida} */
function filas(n, clase, salidas, { ancho = false, chico = false, paso = .8 } = {}) {
  const z = [0], muro = new Set(), extra = new Set(salidas.filter(f => f > 1 && f <= n));
  const de_ = c => (c === 'j' || c === 'f' ? (ancho ? 1.3 : chico ? .92 : 1.0) : c === 'w' ? .98 : paso);
  for (let f = 1; f <= n + 2; f++) { const c = clase[Math.min(f, n)] || 'y', m = f > 1 && f <= n && c !== (clase[f - 1] || 'y'); if (m) muro.add(f);
    let d = f > n ? paso : f === 1 ? paso + (de_(c) - paso) * .6 : de_(c); if (m) d = Math.max(d, paso) + (ancho ? .6 : .36); if (extra.has(f)) d += ancho ? .8 : m ? 0 : .2; z.push(+(z[f - 1] + d).toFixed(4)); }
  return { z, muro, extra };
}
/* Dónde va el panel (mesa, pantalla y bolsillo) de cada puesto de la primera fila: en el mamparo, frente a su silla, pero sin
   montarse en la puerta del pasillo, ni en el de al lado, ni salirse por la pared. `mp`: medio ancho de la puerta */
function paneles(xs, pasillos, w, mp, pared) {
  const a = Math.max(...pasillos.map(Math.abs)), r = xs.slice(), op = mp + w / 2 + .01, tope = pared - .04 - w / 2;
  for (const l of [-1, 1]) {
    const f = xs.map((x, i) => i).filter(i => xs[i] * l > a + 1e-6).sort((i, j) => xs[i] * l - xs[j] * l); let u = a + op - w - .01;
    for (const i of f) { u = Math.max(xs[i] * l, u + w + .01); r[i] = u * l; } u = tope + w + .01; for (const i of f.reverse()) { u = Math.min(r[i] * l, u - w - .01); r[i] = u * l; }
    if (a) { let v = a - op + w + .01; for (const i of xs.map((x, k) => k).filter(k => xs[k] * l > 1e-6 && xs[k] * l < a).sort((i, j) => xs[j] * l - xs[i] * l)) { v = Math.min(xs[i] * l, v - w - .01); r[i] = v * l; } }
  }
  return r;
}
const en = (z, f) => { const i = lim(Math.floor(f), 0, z.length - 2); return z[i] + (z[i + 1] - z[i]) * (f - i); };

/* Las luces según lo que pasa a bordo: {color, mezcla: cuánto tiñe el ambiente, nivel: cuánta luz}. `noche` 0 a 1; `sirven`:
   el carrito está pasando; `marca`: el color de noche de la aerolínea; `mood`: paleta Plus de 8 fases si la aerolínea la trae.
   Sin LED de colores solo cambia la intensidad */
function ambiente(d, noche, sirven, c, marca, mood) {
  const suelo = !!d.suelo, quieto = suelo && (d.gs || 0) < 4, alto = d.agl == null ? 30000 : d.agl, bajando = !suelo && alto < 12000 && (d.vs || 0) < -300, fase = quieto ? 'puerta' : suelo ? 'rodaje' : sirven ? 'comida' : bajando ? 'llegada' : alto < 10000 ? 'subida' : 'crucero';
  if (!c.led || (mood && mood.tieneLedDinamico === false)) return { fase, color: c.tubo, mezcla: 0, nivel: fase === 'crucero' ? 1 - .35 * noche : 1 };
  if (mood && mood.tieneLedDinamico) {
    const p = {
      puerta: [mood.embarque || '#fff0dd', .24, 1],
      rodaje: [mood.rodaje || (noche > .5 ? '#6f86ff' : '#fff4e6'), noche > .5 ? .32 : .08, 1],
      subida: [mood.despegue || (noche > .5 ? '#6f86ff' : '#dcebff'), noche > .5 ? .45 : .18, 1],
      crucero: [noche > .5 ? (mood.cruceroNoche || marca) : (mood.cruceroDia || '#cfe3ff'), noche > .5 ? .62 : .16, 1 - .25 * noche],
      comida: [mood.comida || '#ffc27d', .34, 1],
      llegada: [mood.aterrizaje || (noche > .5 ? '#ff9a6a' : '#ffd3a3'), noche > .5 ? .42 : .26, 1],
    }[fase];
    return { fase, color: p[0], mezcla: p[1], nivel: p[2] };
  }
  const l = { puerta: ['#fff0dd', .1, 1], rodaje: [noche > .5 ? '#6f86ff' : '#fff4e6', noche > .5 ? .5 : .05, 1], subida: [noche > .5 ? '#6f86ff' : '#dcebff', noche > .5 ? .5 : .16, 1], crucero: [noche > .5 ? marca : '#cfe3ff', noche > .5 ? .6 : .2, 1 - .25 * noche], comida: ['#ffc27d', .34, 1], llegada: [noche > .5 ? '#ff9a6a' : '#ffd3a3', noche > .5 ? .42 : .26, 1] }[fase];
  return { fase, color: l[0], mezcla: l[1], nivel: l[2] };
}
// ¿Hay alguien en este baño? Arriba, con la señal apagada, cada uno se ocupa por ratos y no todos al tiempo
const ocupado = (t, i, libre) => { if (!libre) return false; const p = 170 + i * 47, u = ((t + i * 61) % p) / p, k = Math.floor((t + i * 61) / p); return (k * 7 + i * 3) % 5 < 3 && u > .3 && u < .75; };
/* Quién más llama a la tripulación: `paso` dice cada cuánto (segundos). Nunca con el cinturón prendido ni con el carrito pasando */
function llamadas(azar = Math.random) { let prox = null; return (d, ahora, ocup) => { if (!d || d.pausado) return false; if (d.suelo || d.cinturones || ocup) { prox = null; return false; } if (prox === null) prox = ahora + 70 + 120 * azar(); if (ahora < prox) return false; prox = ahora + 180 + 300 * azar(); return true; }; }
const API = { de, filas, paneles, en, ambiente, ocupado, llamadas, BAJO_COSTO, suave };
raiz.Caracter = API; if (typeof module !== 'undefined') module.exports = API;
})(typeof window !== 'undefined' ? window : globalThis);
