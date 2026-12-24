// Lo que pasa de vez en cuando en la vista de pasajero (static/vista/detalles.js): cuándo, no cómo se ve
'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const D = require('../static/vista/detalles.js');
const aire = { suelo: false, alt_cabina: 36000, vs: 0, gs: 450, lat: 5 };

const corre = (m, d, de, a, emergencia = false) => { let r; for (let t = de; t <= a; t += .5) r = m({ ...aire, ...d }, t, emergencia); return r; };
test('las máscaras solo caen si el avión se va al suelo de verdad', () => {
  const m = D.mascaras(); assert.equal(corre(m, { vs: -4500 }, 0, 30), false);                      // bajando rápido
  assert.equal(corre(m, { vs: -200, banqueo: 80, g: 3 }, 30, 60), false);                         // un viraje de locos
  assert.equal(corre(m, { vs: -9000 }, 60, 62), false); assert.equal(corre(m, { vs: -300 }, 62.5, 70), false);      // un bache
  assert.equal(corre(m, { vs: -900, agl: 200 }, 70, 90), false);                                  // la final de siempre
  assert.equal(corre(m, { vs: -9000 }, 100, 104), true);
  assert.equal(corre(D.mascaras(), { vs: -4000, agl: 1200, alt_cabina: 3000 }, 0, 4), true);      // bajo y sin tiempo
  assert.equal(corre(D.mascaras(), { vs: -5000 }, 0, 4, true), true);                             // con emergencia declarada
  assert.equal(corre(D.mascaras(), { vs: -9000, pausado: true }, 0, 9), false);
});
test('si el avión se recupera se guardan, y en tierra también', () => {
  const m = D.mascaras(); corre(m, { vs: -9000 }, 0, 5); assert.equal(corre(m, { vs: 0 }, 5.5, 25), true); assert.equal(corre(m, { vs: 0 }, 25.5, 32), false);
  corre(m, { vs: -9000 }, 40, 45); corre(m, { vs: 0 }, 45.5, 60); corre(m, { vs: -4000 }, 60.5, 61); assert.equal(corre(m, { vs: 0 }, 61.5, 80), true);      // otra picada: la cuenta empieza de nuevo
  assert.equal(m({ suelo: true }, 81, false), false);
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
test('alguien va al baño solo arriba, con la señal apagada y el pasillo libre', () => {
  const p = D.paseo(() => .5), v = { agl: 30000, suelo: false, cinturones: false }, n = []; for (let t = 0; t < 700; t++) if (p(v, t, false)) n.push(t); assert.ok(n.length >= 2 && n[0] > 40 && n.length < 6);
  for (const x of [{ ...v, cinturones: true }, { ...v, agl: 5000 }, { ...v, suelo: true }, { ...v, pausado: true }]) { const q = D.paseo(() => .5); for (let t = 0; t < 700; t++) assert.equal(q(x, t, false), 0); } const q = D.paseo(() => .5); for (let t = 0; t < 700; t++) assert.equal(q(v, t, true), 0);
});
test('las luces bajan de noche al despegar y al aterrizar', () => {
  assert.deepEqual([D.penumbra({ suelo: true, gs: 12 }, 1), D.penumbra({ suelo: true, gs: 0 }, 1), D.penumbra({ agl: 1500 }, 1), D.penumbra({ agl: 20000 }, 1), D.penumbra({ agl: 1500 }, 0), D.penumbra(null, 1)], [1, 0, 1, 0, 0, 0]);
});
test('lo que se espera entre una y otra', () => { for (const q of ['cruce', 'fugaz']) for (const a of [0, .5, .99]) assert.ok(D.espera(q, true, a) < D.espera(q, false, a) + 1 && D.espera(q, true, a) >= 40); });
