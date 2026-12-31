// Pruebas de static/vista/hielo.js: los cristales, las huellas y el polvo del vidrio
const test = require('node:test');
const assert = require('node:assert');
const path = require('path');
const Hielo = require(path.resolve(__dirname, '../static/vista/hielo.js'));

const dado = () => { let s = 11; return () => (s = (s * 16807) % 2147483647) / 2147483647; };

test('los cristales caben en el vidrio y se amontonan en el agujerito', () => {
  const l = Hielo.cristales(dado()), [x0, y0] = Hielo.AGUJERO;
  assert.ok(l.length > 300);
  for (const k of l) { assert.ok(Math.abs(k.x) <= Hielo.ANCHO * 1.02 && Math.abs(k.y) <= Hielo.ALTO * 1.02); assert.ok(k.r > 0 && k.r < .008); }
  const cerca = l.filter(k => Math.hypot(k.x - x0, k.y - y0) < .035).length;
  assert.ok(cerca > l.length * .5, 'la mitad o más va junto al agujero');
});

test('el centro del vidrio queda limpio para mirar', () => {
  const l = Hielo.cristales(dado()).filter(k => Math.hypot(k.x / Hielo.ANCHO, k.y / Hielo.ALTO) < .42);
  assert.strictEqual(l.length, 0);
});

test('el mismo dado da los mismos cristales', () => {
  assert.deepStrictEqual(Hielo.cristales(dado()), Hielo.cristales(dado()));
});
