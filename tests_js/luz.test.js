// La luz del cielo de la vista de pasajero (static/vista/luz.js): tiene que ser la misma del simulador.
const test = require('node:test');
const assert = require('node:assert');
const L = require('../static/vista/luz.js');
const en = (a, m, d, h, mi = 0) => L.dias(h * 3600 + mi * 60, (Date.UTC(a, m - 1, d) - Date.UTC(a, 0, 1)) / 864e5 + 1, a);

test('la luna es la de esa noche: llena, cuarto y el eclipse de 2024 donde se vio', () => {
  assert.ok(L.luna(en(2024, 12, 15, 9), 6, -75).llena > .99); assert.ok(Math.abs(L.luna(en(2024, 12, 8, 15, 27), 6, -75).llena - .5) < .02);
  const e = L.luna(en(2024, 4, 8, 18, 20), 25.3, -104.1); assert.ok(e.llena < .001); assert.ok(Math.abs(e.el - 69.9) < 1.5, String(e.el));
});
test('las estrellas están donde van: la Polar a la altura de la latitud y la Cruz del Sur nunca en Madrid', () => {
  for (const la of [6, 40, 60]) for (const h of [0, 7, 15]) { const p = L.alCielo(L.giro(en(2026, 12, 24, h), la, -75), ...L.fija([2.53, 89.26])); assert.ok(Math.abs(p.el - la) < 1); }
  for (let h = 0; h < 24; h++) assert.ok(L.alCielo(L.giro(en(2026, 5, 1, h), 40.4, -3.7), ...L.fija([12.443, -63.1])).el < 0);
});
test('el cielo pasa por todos los momentos en orden y sin saltos', () => {
  let antes = null; for (let p = 30; p > -30; p -= .1) { const [a, b, k] = L.momento(p), i = q => L.MOMENTOS.findIndex(m => m[0] === q), v = i(a) + (i(b) - i(a)) * k; if (antes !== null) assert.ok(v <= antes + 1e-9 && antes - v < .06, String(p)); antes = v; }
  assert.equal(L.momento(40)[1], 'dia'); assert.equal(L.momento(-40)[0], 'noche');
});
test('desde lo alto el sol se esconde después que en el suelo', () => { assert.ok(L.sobre(-1, Math.sqrt(11 / 3185)) > 1); assert.equal(L.sobre(-1, 0), -1); });
test('sin luna o con la luna escondida no hay claro de luna', () => { assert.equal(L.claroDeLuna(null), 0); assert.equal(L.claroDeLuna({ llena: 1, el: -5 }), 0); assert.ok(L.claroDeLuna({ llena: 1, el: 40 }) > .99); assert.ok(L.claroDeLuna({ llena: .5, el: 40 }) < .3); });
test('el ojo se acostumbra: la ventana encandila al mirarla y se asienta; de noche no cambia de golpe', () => {
  const o = L.ojo(), s = { dia: 1, fuera: 0, nube: 0, sombra: 0, sol: 0, prendida: 0 }; let r; for (let i = 0; i < 300; i++) r = o(.05, s); assert.ok(r.fuera > 1.2 && Math.abs(r.dentro - 1) < .05);
  assert.ok(o(.05, { ...s, fuera: 1 }).fuera > 1.15); for (let i = 0; i < 200; i++) r = o(.05, { ...s, fuera: 1 }); assert.ok(Math.abs(r.fuera - 1) < .03 && r.dentro < .85);
  for (let i = 0; i < 200; i++) r = o(.05, { ...s, fuera: 1, sol: 1 }); assert.ok(r.dentro < .7);
  const n = L.ojo(), z = { ...s, dia: 0 }; const a = n(.05, z).estrellas; for (let i = 0; i < 1000; i++) r = n(.05, z); assert.ok(r.estrellas > a + .3); assert.equal(r.fuera, 1);
});
test('relámpagos solo con tormenta', () => { const r = L.rayos(() => .5); for (let t = 0; t < 60; t += .05) assert.equal(r(t, false), null); let n = 0; for (let t = 60; t < 120; t += .02) if (r(t, true)) n++; assert.ok(n > 10 && n < 600); });
