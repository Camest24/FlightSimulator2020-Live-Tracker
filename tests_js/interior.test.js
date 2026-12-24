// La cabina por dentro: el carácter de cada avión, las cortinas, los baños, las luces y la revista (static/vista/)
'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const C = require('../static/vista/caracter.js');
const Popa = require('../static/vista/popa.js');
const I = require('../static/vista/interior.js');
const Hoja = require('../static/vista/hoja.js');
globalThis.Hoja = Hoja;
const R = require('../static/vista/revista.js');
const AV = ['a320', '737', 'e170', 'atr', '787', '777', 'a330', '747'];

test('no hay dos aviones iguales por dentro', () => {
  assert.equal(new Set(AV.map(a => JSON.stringify(C.de(a)))).size, AV.length);
  assert.equal(C.de('737').palanca, 'barra'); assert.equal(C.de('a320').palanca, 'caja');
  assert.deepEqual(C.de('747s'), C.de('747')); assert.ok(C.de('747', 'B748').led && !C.de('747', 'B744').led); assert.equal(C.de('a320', 'A320').led, 0); assert.equal(C.de('a320', 'A20N').led, 1);
});
test('las filas de salida y las de otra clase van más separadas, y ninguna se monta en otra', () => {
  const cl = f => (f <= 3 ? 'j' : 'y'), clase = Array.from({ length: 31 }, (_, f) => cl(f)), r = C.filas(30, clase, [12, 13], { paso: .8 }), d = f => r.z[f] - r.z[f - 1];
  assert.deepEqual([...r.muro], [4]); assert.deepEqual([...r.extra], [12, 13]); for (let f = 1; f < r.z.length; f++) assert.ok(d(f) >= .79, 'fila ' + f);
  assert.ok(d(12) > d(10) + .1 && d(4) > d(10) + .3 && d(2) > d(10) + .1); assert.equal(r.z.length, 33);
  assert.equal(C.en(r.z, 5), r.z[5]); assert.ok(Math.abs(C.en(r.z, 5.5) - (r.z[5] + r.z[6]) / 2) < 1e-9);
});
test('las luces siguen el vuelo, y sin LED solo cambian de intensidad', () => {
  const c = C.de('787'), f = (d, n = 0, s = false, q = c) => C.ambiente(d, n, s, q, '#112233');
  assert.deepEqual([f({ suelo: true, gs: 0 }), f({ suelo: true, gs: 15 }), f({ agl: 3000, vs: 1800 }), f({ agl: 33000, vs: 0 }), f({ agl: 33000 }, 0, true), f({ agl: 9000, vs: -900 })].map(x => x.fase), ['puerta', 'rodaje', 'subida', 'crucero', 'comida', 'llegada']);
  assert.equal(f({ agl: 33000 }, 1).color, '#112233'); assert.equal(f({ agl: 33000 }, 1, false, C.de('atr')).mezcla, 0);
});
test('la cortina se recoge en tierra, con cinturones y cuando alguien pasa, también a x4', () => {
  const d = { suelo: false, cinturones: false, agl: 30000 }; assert.ok(I.cortina(d, 9)); assert.ok(!I.cortina({ ...d, suelo: true }, 9)); assert.ok(!I.cortina({ ...d, cinturones: true }, 9)); assert.ok(!I.cortina({ ...d, agl: 4000 }, 9));
  assert.ok(!I.cortina(d, .9)); assert.ok(I.cortina(d, 1.6, 1)); assert.ok(!I.cortina(d, 1.6, 4)); assert.ok(!I.cortina(null, 9));
});
test('los baños se ocupan por ratos, nunca con la señal puesta', () => {
  let n = 0; for (let t = 0; t < 6000; t += 5) { if (C.ocupado(t, 1, true)) n++; assert.equal(C.ocupado(t, 1, false), false); } assert.ok(n > 80 && n < 700, String(n));
});
test('alguien llama a la tripulación de vez en cuando, nunca con cinturones', () => {
  const q = C.llamadas(() => .5), d = { suelo: false, cinturones: false }; let n = 0; for (let t = 0; t < 3600; t++) if (q(d, t, false)) n++; assert.ok(n >= 6 && n <= 14, String(n));
  const p = C.llamadas(() => 0); for (let t = 0; t < 3000; t++) assert.equal(p({ suelo: false, cinturones: true }, t, false), false);
});
test('atrás caben los baños, el paso y la cocina, en ese orden, y se camina entre ellos', () => {
  for (const [CHICO, ANCHO] of [[true, false], [false, false], [false, true]]) { const m = Popa.medidas({ CHICO, ANCHO, Z1: 10 }); assert.ok(10 < m.zb && m.zb < m.zp && m.zp < m.zg && m.zg < m.zf);
    const PAS = ANCHO ? [-1.3, 1.3] : [0], z = Popa.zonas(m, { PARED: ANCHO ? 2.7 : 1.8, Z1: 10, PASILLOS: PAS, CHICO }); assert.equal(z.length, PAS.length + 1); const cruz = z[z.length - 1]; for (const q of z.slice(0, -1)) assert.ok(q[3] > cruz[2], 'no llega al paso'); }
});
test('el laberinto tiene siempre salida', () => {
  for (let s = 0; s < 40; s++) { const n = 15, m = 17, c = R.laberinto(n, m, R.dado(s)), v = new Set([0]), l = [0]; while (l.length) { const p = l.pop(); [[1, -n], [2, 1], [4, n], [8, -1]].forEach(([b, d]) => { if (c[p] & b && !v.has(p + d)) { v.add(p + d); l.push(p + d); } }); } assert.equal(v.size, n * m); }
});
test('la sopa de letras trae todas las palabras que promete', () => {
  for (const id of ['es', 'en']) for (let s = 0; s < 30; s++) { const { g, n, puestas } = R.sopa(['Medellín', ...R.TX[id].palabras], 13, R.dado(id + s)); assert.ok(puestas.length >= 9); assert.ok(puestas.some(q => q.p === 'MEDELLIN')); assert.ok(g.every(c => /^[A-Z]$/.test(c)));
    for (const { p, x, y, a, b } of puestas) assert.equal([...p].map((_, i) => g[(y + b * i) * n + x + a * i]).join(''), p); }
});
test('la revista va de a dos caras y el avión que cuenta es el tuyo', () => {
  assert.equal(R.paginas({ idioma: 'es', tipo: 'A20N', clave: 'x' }).length % 2, 0); assert.deepEqual(['A20N', 'B738', 'B789', 'B77W', 'A339', 'B748', 'E190', 'AT76', 'C172'].map(R.familia), ['a320', '737', '787', '777', 'a330', '747', 'e170', 'atr', '']);
  for (const id of ['es', 'en']) assert.deepEqual(Object.keys(R.TX[id].avion).sort(), [...AV].sort());
});
test('la página carga cada pieza antes de usarla', () => {
  const h = fs.readFileSync(path.join(__dirname, '../static/vista/index.html'), 'utf8'); for (const f of ['caracter', 'popa', 'interior', 'revista', 'proa']) assert.ok(h.includes('<script src="' + f + '.js"></script>'), f); assert.ok(h.indexOf('src="hoja.js"') < h.indexOf('src="revista.js"'));
});
test('los paneles del mamparo no tapan la puerta, ni se pisan, ni se salen', () => {
  const casos = [[[-1.54, -.52, .52, 1.54], [0], .56, .34, 1.86], [[-2.29, -1.77, -.78, .78, 1.77, 2.29], [-1.275, 1.275], .42, .34, 2.64], [[-2.4, -.49, .49, 2.4], [-.955, .955], .56, .34, 2.72], [[-2.73, -1.73, -.75, .75, 1.73, 2.73], [-1.24, 1.24], .56, .34, 3.05], [[-.955, -.495, .495, .955], [0], .39, .27, 1.285], [[-1.03, .54, 1.03], [0], .42, .27, 1.37]];
  for (const [xs, pas, w, mp, pared] of casos) { const r = C.paneles(xs, pas, w, mp, pared), o = [...r].sort((a, b) => a - b); for (const x of r) { assert.ok(Math.abs(x) + w / 2 <= pared, 'pared ' + x); for (const p of pas) assert.ok(Math.abs(x - p) >= mp + w / 2 - .03, `puerta ${x} en ${p}`); } for (let i = 1; i < o.length; i++) assert.ok(o[i] - o[i - 1] >= w - .001, 'se pisan ' + o); r.forEach((x, i) => assert.ok(Math.abs(x - xs[i]) < .3)); }
});
test('lo que hay detrás de una cortina cerrada no se dibuja, y vuelve antes de que se abra', () => {
  const t = (z, u, meta, x = 0) => ({ x, z, u, meta }), libre = [-1e3, 1e3];
  assert.deepEqual(I.tapado([t(-8, 1, 1)], 0), [-8, 1e3]); assert.deepEqual(I.tapado([t(-8, 1, 1)], -10), [-1e3, -8]); assert.deepEqual(I.tapado([t(-8, 1, 0)], 0), libre); assert.deepEqual(I.tapado([t(-8, .9, 1)], 0), libre);
  assert.deepEqual(I.tapado([t(-8, 1, 1, -1.3), t(-8, .2, 0, 1.3)], 0), libre); assert.deepEqual(I.tapado([t(-8, 1, 1), t(-3, 1, 1)], -5), [-8, -3]); assert.deepEqual(I.tapado([{ ...t(9, 1, 1), atras: 1 }], 0), libre); assert.deepEqual(I.tapado([t(-8, 1, 1)], -8.2), libre);
});
