// El sonido de la vista de pasajero (static/vista/sonido.js): qué suena según lo que hace el avión.
const test = require('node:test');
const assert = require('node:assert');
const { niveles } = require('../static/vista/sonido.js');
const en = (o, a = 0) => niveles({ gs: 0, vs: 0, suelo: true, luces: { beacon: false }, ...o }, a);

test('apagado en la puerta solo se oye el aire; con la baliza, los motores en mínimo', () => {
  const p = en({}); assert.equal(p.potencia, 0); assert.equal(p.ruedas, 0); assert.ok(p.aire > 0);
  const m = en({ luces: { beacon: true } }).potencia; assert.ok(m > 0 && m < .3);
});
test('despegar es lo más fuerte, y subir suena más que bajar', () => {
  const v = { suelo: false, gs: 300 }, des = en({ gs: 80 }, 3).potencia, sube = en({ ...v, vs: 2000 }).potencia, cru = en({ ...v, vs: 0 }).potencia, baja = en({ ...v, vs: -1500 }).potencia;
  assert.ok(des > sube && sube > cru && cru > baja && baja > 0);
});
test('la reversa solo frenando rápido en la pista; las ruedas solo en el suelo', () => {
  assert.ok(en({ gs: 110 }, -4).reversa > .9); assert.equal(en({ gs: 20 }, -2).reversa, 0); assert.equal(en({ gs: 140, suelo: false }, -4).reversa, 0); assert.equal(en({ gs: 140, suelo: false }).ruedas, 0);
});
test('sin datos no revienta', () => { assert.ok(Object.values(niveles({}, 0)).every(Number.isFinite)); });
