// Lo que pasa de vez en cuando en la vista de pasajero (static/vista/detalles.js): cuándo, no cómo se ve
'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const D = require('../static/vista/detalles.js');
const aire = { suelo: false, alt_cabina: 36000, vs: 0, gs: 450, lat: 5 };

test('las máscaras no caen en un vuelo normal, ni bajando rápido sin emergencia', () => {
  const m = D.mascaras(); for (let t = 0; t < 60; t++) assert.equal(m({ ...aire, vs: -4500 }, t, .3, false), false);
  for (let t = 60; t < 90; t++) assert.equal(m({ ...aire, alt_cabina: 9000 }, t, 1, true), false);      // abajo sobra el aire
});
test('caen si la caída se sostiene o hay emergencia bajando a toda, y se guardan en tierra', () => {
  let m = D.mascaras(); assert.equal(m(aire, 0, 1, false), false); assert.equal(m(aire, 1, .2, false), false); assert.equal(m(aire, 2, 1, false), false); assert.equal(m(aire, 5, 1, false), true);
  assert.equal(m({ ...aire, alt_cabina: 8000 }, 60, 0, false), true); assert.equal(m({ suelo: true }, 900, 0, false), false);
  m = D.mascaras(); m({ ...aire, vs: -5000 }, 0, .45, true); assert.equal(m({ ...aire, vs: -5000 }, 3, .45, true), true);
  m = D.mascaras(); m({ ...aire, pausado: true }, 0, 1, true); assert.equal(m({ ...aire, pausado: true }, 9, 1, true), false);
});
const vuela = (vsToque, n = 200) => { const l = D.llegada(), o = []; let t = 0; for (; t < n; t++) o.push(...l({ ...aire, vs: vsToque, cinturones: true }, t)); return { paso: (d, k = 1) => { for (let i = 0; i < k; i++) o.push(...l({ suelo: true, lat: 5, gs: 120, cinturones: true, ...d }, t++)); return o; } }; };
test('se aplaude un toque suave, una sola vez; uno duro no', () => {
  const s = vuela(-150); s.paso({}, 10); assert.deepEqual(s.paso({ gs: 90 }, 5), ['aplauso']); s.paso({ gs: 20 }, 30); assert.deepEqual(s.paso({ gs: 0 }, 60), ['aplauso', 'mensajes']);
  assert.deepEqual(s.paso({ gs: 0, cinturones: false }, 5), ['aplauso', 'mensajes', 'hebillas']);
  assert.deepEqual(vuela(-700).paso({}, 12), []);
});
test('abrir la vista ya en tierra o teletransportarse no cuenta como llegar', () => {
  const l = D.llegada(); for (let t = 0; t < 60; t++) assert.deepEqual(l({ suelo: true, gs: 0, cinturones: null, lat: 5 }, t), []);
  const k = D.llegada(), o = []; for (let t = 0; t < 200; t++) o.push(...k(aire, t)); for (let t = 200; t < 260; t++) o.push(...k({ suelo: true, gs: 0, lat: 9 }, t)); assert.deepEqual(o, []);
  assert.deepEqual(vuela(-100, 60).paso({}, 40), []);      // un salto corto no es un vuelo
});
test('lo que se espera entre una y otra', () => { for (const q of ['cruce', 'fugaz']) for (const a of [0, .5, .99]) assert.ok(D.espera(q, true, a) < D.espera(q, false, a) + 1 && D.espera(q, true, a) >= 40); });
