// Cuánta nube se siembra (static/vista/nubes2.js): más octavos, más nube, sin pasarse de lo que cabe en la tarjeta.
const test = require('node:test');
const assert = require('node:assert');
const { sembrar } = require('../static/vista/nubes2.js');
const capa = (g, cubre) => ({ g, cubre, base: 3, techo: 5, lluvia: 0 }), VI = { kt: 10, de: 240 };
const area = l => l.reduce((s, n) => s + n.s * n.s * n.ax, 0) / (l[0].v * l[0].v);

test('SCT trae bastante más nube que FEW', () => {
  for (const s of [3, 77, 901]) assert.ok(area(sembrar(capa('mediocris', .45), s, VI)) > 1.6 * area(sembrar(capa('mediocris', .2), s, VI)));
});
test('dos capas sueltas caben en la tarjeta', () => {
  for (const s of [3, 77, 901]) assert.ok(sembrar(capa('humilis', .2), s, VI).length + sembrar(capa('mediocris', .45), s, VI).length <= 4200);
});
test('el mismo informe siembra siempre el mismo cielo, y otro informe, otro', () => {
  const a = sembrar(capa('mediocris', .45), 5, VI), b = sembrar(capa('mediocris', .45), 5, VI), c = sembrar(capa('mediocris', .45), 6, VI);
  assert.deepEqual(a, b); assert.notDeepEqual(a[0], c[0]);
});
test('si truena, hay varias torres alrededor y una casi encima', () => {
  const t = sembrar({ g: 'cb', cubre: .2, base: 3, techo: 14, lluvia: 1 }, 9, VI, true).filter(n => n.v === 116 && n.os === .75), d = t.map(n => Math.hypot(n.x, n.z));
  assert.ok(t.length >= 7 && Math.min(...d) < 18 && Math.max(...d) < 45);
});
test('un estratocúmulo roto queda chato: el avión que va por encima no lo tiene de pared', () => {
  const l = sembrar(capa('sc', .8), 4, VI); assert.ok(Math.max(...l.map(n => n.s * n.ay)) < .9);
});
