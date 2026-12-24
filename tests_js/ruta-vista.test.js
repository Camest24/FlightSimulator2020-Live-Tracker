// La línea al destino en las pantallas del avión (static/vista/ruta.js)
'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const R = require('../static/vista/ruta.js');
const MDE = [6.16, -75.42], MIA = [25.79, -80.29], BOG = [4.7, -74.14];

test('sin ruta en el mapa une origen y destino; sin destino no inventa nada', () => {
  const m = R.linea(null, MDE, MIA, null);
  assert.equal(m.length, 33); assert.deepEqual(m[0], R.merc(MDE)); assert.ok(Math.hypot(m[32][0] - R.merc(MIA)[0], m[32][1] - R.merc(MIA)[1]) < 1e-9);
  assert.equal(R.linea(null, MDE, null, null), null); assert.equal(R.linea([], null, MIA, null), null);
  assert.equal(R.linea([MDE, BOG], null, null, null).length, 2);
});
test('lo que falta sale del avión y termina en el destino', () => {
  const m = R.linea([MDE, BOG, MIA], null, null, null), p = R.partir(m, [15, -77]);
  assert.deepEqual(p.falta[0], p.avion); assert.deepEqual(p.falta.at(-1), R.merc(MIA)); assert.equal(p.falta.length, 2); assert.equal(p.volado.length, 3);
  assert.equal(R.partir(m, MDE).falta.length, 3);
});
test('cruzar el Pacífico no parte la línea en dos', () => {
  const m = R.linea(null, [35.5, 139.8], [33.9, -118.4], null);
  for (let i = 1; i < m.length; i++) assert.ok(Math.abs(m[i][0] - m[i - 1][0]) < .1);
  const p = R.partir(m, [45, -170]); assert.ok(p.volado.length > 5 && p.falta.length > 5 && Math.abs(p.avion[0] - p.volado.at(-1)[0]) < .02);
});
test('el encuadre mete todo y pide pocos cuadros', () => {
  for (const r of [[MDE, BOG], [MDE, MIA], [[4.7, -74.1], [40.5, -3.6]], [[35.5, 139.8], [33.9, -118.4]]]) {
    const m = R.linea(null, r[0], r[1], null), q = R.encuadre(m, 320, 150);
    for (const [x, y] of m) { assert.ok(Math.abs((x - q.x) * q.e) <= 134.01); assert.ok(Math.abs((y - q.y) * q.e) <= 49.01); }
    const c = R.cuadros(q, 320, 150); assert.ok(c.length >= 1 && c.length <= 12, String(c.length)); assert.ok(c.every(k => k.x >= 0 && k.x < 2 ** k.z));
  }
});
