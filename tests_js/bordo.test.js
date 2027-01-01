// La comida y las pantallas de la vista de pasajero (static/vista/bordo.js)
'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const B = require('../static/vista/bordo.js');
const V = { min: 55, estilo: 'completo', hora: 13 * 3600, pais: 'CO', clave: 'AV1' };

test('mientras más largo el vuelo, mejor la comida', () => {
  assert.deepEqual([55, 150, 600].map(min => B.menu({ ...V, min }).nivel), [0, 1, 2]);
  const l = B.menu({ ...V, min: 600 }); assert.ok(l.opciones.every(o => o.cosas.some(c => c.que === 'plato'))); assert.ok(l.ejecutiva.cosas.some(c => c.que === 'losa'));
  assert.equal(B.menu({ ...V, min: 60, estilo: 'regional' }).nivel, 0); assert.equal(B.menu({ ...V, min: 600, estilo: 'bajo_costo' }).nivel, 1);
});
test('la comida cambia de un vuelo a otro y no a mitad del mismo', () => {
  const n = clave => B.menu({ ...V, min: 600, clave }).opciones.map(o => o.nombre).join('|');
  assert.equal(n('AV1'), n('AV1')); assert.ok(new Set(Array.from({ length: 20 }, (_, i) => n('AV' + i))).size > 5);
});
test('de mañana hay desayuno, y lo de aquí solo en las de aquí', () => {
  for (let i = 0; i < 40; i++) {
    const m = B.menu({ ...V, min: 600, clave: i, hora: 7 * 3600 }), t = B.menu({ ...V, min: 600, clave: i, pais: 'US' });
    assert.ok(!/pasta|carne|pescado|lechona/.test(m.opciones[0].nombre + m.opciones[1].nombre)); assert.ok(!/lechona|arepa|omelette/.test(t.opciones[0].nombre + t.opciones[1].nombre));
    assert.notEqual(m.opciones[0].nombre, m.opciones[1].nombre);
  }
});
test('en las de bajo costo compran pocos', () => {
  const toman = estilo => { const m = B.menu({ ...V, estilo }); let n = 0; for (let i = 0; i < 1000; i++) n += B.elige(m, i * 7919, 'y') >= 0; return n / 1000; };
  assert.ok(toman('completo') > .8); assert.ok(toman('bajo_costo') < .5 && toman('bajo_costo') > .25); assert.equal(B.elige(B.menu(V), 12, 'j'), 2);
});
test('la tripulación pasa cada tantos minutos del simulador, sirve y después recoge', () => {
  const R = require('../static/vista/bordo.js'), v = new Set(); let pasa = 0; for (let t = 0; t < R.CADA * 6; t += 5) { const r = R.ronda(t, 'AV1', 30); v.add(r.que); pasa += r.pasa; assert.ok(r.u >= 0 && r.u <= 1); } assert.deepEqual([...v].sort(), ['agua', 'basura', 'bebidas']); assert.ok(pasa * 5 > 1000 && pasa * 5 < 1700); assert.equal(R.ronda(null, 'AV1', 30), null); assert.deepEqual(R.ronda(900, 'AV1', 30), R.ronda(900, 'AV1', 30));
});
test('la comida se acaba a bocados, y fuera de la comida el toque es de la mesita', () => {
  const R = require('../static/vista/bordo.js'), c = [{ que: 'bandeja', color: [] }, { que: 'plato', color: [] }, { que: 'vaso', color: [] }]; let q = null, n = 0; for (; n < 20; n++) { const r = R.comer(c, q, -.07, .03); assert.equal(r.i, 1); if (r.ya) break; q = r.queda; } assert.equal(n, R.BOCADOS.plato); assert.deepEqual(q, [1, 0, 1]); assert.equal(R.comer(c, q, .12, -.05).bebe, true); assert.equal(R.comer(c, q, -.16, -.1), null);
  for (const nivel of R.CARTA) for (const [, x] of nivel) for (const y of x.split(' ')) { const k = y.split('#')[0]; assert.ok(k === 'bandeja' || R.BOCADOS[k], k); }
});
