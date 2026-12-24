// Cómo se ve cada pasajero en la vista 3D (static/vista/aspecto.js): como dice su ficha.
const test = require('node:test');
const assert = require('node:assert');
const { aspecto, semilla, LARGO, MONO, CALVO } = require('../static/vista/aspecto.js');
const muchos = (s, e, n = 400) => Array.from({ length: n }, (_, i) => aspecto(s, e, semilla('p' + i))), parte = (l, f) => l.filter(f).length / l.length;

test('José, de 35 años, nunca parece una abuela', () => {
  assert.ok(muchos('M', 35).every(p => p.canas === 0 && p.pelo !== LARGO && p.pelo !== MONO));
  assert.ok(muchos('F', 35).every(p => p.canas === 0 && !p.barba && p.pelo !== CALVO && p.pelo !== 0));
});
test('las canas llegan con la edad', () => {
  const c = [39, 50, 60, 74].map(e => muchos('M', e).reduce((a, p) => a + p.canas, 0) / 400);
  assert.equal(c[0], 0); assert.ok(c[1] < .3 && c[1] < c[2] && c[2] < c[3] && c[3] > .9, String(c));
});
test('la niñez se nota en el tamaño, y sin barba ni calva', () => {
  const n = muchos('M', 7); assert.ok(n.every(p => p.nino && p.talla < .9 && !p.barba && p.pelo !== CALVO && p.canas === 0));
  assert.ok(muchos('M', 17).every(p => !p.barba)); assert.ok(aspecto('F', 4, 9).talla < aspecto('F', 12, 9).talla);
});
test('cada persona se ve siempre igual, y distinta de las demás', () => {
  assert.deepEqual(aspecto('F', 40, 77), aspecto('F', 40, 77)); assert.ok(new Set(muchos('F', 40).map(p => p.piel.toFixed(3))).size > 300);
  const g = parte(muchos('M', 30), p => p.barba); assert.ok(g > .2 && g < .45, String(g));
});
test('sin sexo ni edad no se inventa nada raro', () => {
  assert.ok(muchos(null, null).every(p => p.canas < .3 && !p.barba && Number.isFinite(p.talla)));
});
test('la cara sigue a cómo se siente cada uno', () => {
  const { gesto } = require('../static/vista/aspecto.js'), ve = a => { const s = new Set(); for (let t = 0; t < 120; t++) s.add(gesto(a, 0, false, t, 1)); return s; };
  assert.ok(ve(90).has('feliz') && !ve(90).has('triste')); assert.ok(ve(20).has('triste') && !ve(20).has('feliz')); assert.deepEqual([...ve(50)], ['normal']);
  assert.equal(gesto(90, .8, true, 0, 0), 'susto'); assert.equal(gesto(90, .8, false, 0, 0, .9), 'triste'); assert.equal(gesto(90, 0, true, 0, 0), 'normal'); assert.ok(ve(null).size);
});
