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
test('las pantallas se reparten como en la vida real: ni todas prendidas ni todas en lo mismo', () => {
  const c = {}, N = 4000; for (let i = 0; i < N; i++) { const q = B.pantalla({ sem: B.semilla('p' + i) }, 90, false); c[q] = (c[q] || 0) + 1 / N; }
  assert.ok(c.mapa > .22 && c.mapa < .45, 'mapa ' + c.mapa); assert.ok(c.apagada > .12 && c.apagada < .35, 'apagada ' + c.apagada); assert.ok(c.drama + c.cine + c.dibujos > .3); assert.ok(c.juego + c.menu < .2);
  let off = 0; for (let i = 0; i < 500; i++) off += B.pantalla({ sem: B.semilla(i), duerme: true }, 90, false) === 'apagada'; assert.ok(off > 350);
  assert.equal(B.pantalla({ sem: 4 }, 0, true), 'bienvenida');
});
