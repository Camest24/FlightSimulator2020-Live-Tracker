// Lo que pasa cuando el avión te pasa cerca (static/vista/toque.js), y la cámara lenta en la vista desde el suelo
'use strict';
const test = require('node:test'), assert = require('node:assert'), K = require('../static/vista/toque.js'), S = require('../static/vista/spotting.js');

test('el sol tapado: debajo del tubo y del ala sí; al lado, detrás y de noche no', () => {
  const f = { radio: 2, nariz: 15, cola: -21, media: 17, raiz: -3, punta: -6 }, arriba = [0, 1, 0];
  assert.ok(K.tapaSol([0, -50, 0], arriba, f) > .9); assert.ok(K.tapaSol([8, -50, -1], arriba, f) > .9, 'bajo el ala'); assert.equal(K.tapaSol([8, -50, 12], arriba, f), 0, 'adelante del ala');
  assert.equal(K.tapaSol([30, -50, 0], arriba, f), 0); assert.equal(K.tapaSol([0, -50, 40], arriba, f), 0); assert.equal(K.tapaSol([0, 50, 0], arriba, f), 0, 'el avión va por debajo');
  assert.ok(K.tapaSol([0, -2000, 0], arriba, f) < .5, 'muy alto ya casi no tapa: el sol es más ancho que el tubo'); assert.equal(K.tapaSol([0, -50, 0], [1, 0, 0], f), 0);
});
test('la cámara tiembla debajo de un despegue y no en una aproximación lejana, y nunca se vuelve loca', () => {
  assert.equal(K.fuerte(S.nivel(.3, .42)), 0); assert.ok(K.fuerte(S.nivel(.06, 1)) > .6); assert.deepEqual(K.tiembla(0, 5, 50), { x: 0, y: 0 });
  for (let t = 0; t < 20; t += .013) { const v = K.tiembla(1, t, 50); assert.ok(Math.hypot(v.x, v.y) < .4); }
  assert.ok(Math.abs(K.tiembla(1, 3.1, 5).x * 10 - K.tiembla(1, 3.1, 50).x) < 1e-9, 'con zoom se corre lo mismo en la pantalla');
});
test('el chorro acuesta el pasto solo con potencia y cerca del piso', () => { assert.ok(K.chorro(1, 0) > .9); assert.equal(K.chorro(.25, 0), 0); assert.ok(K.chorro(1, 120) < .01); assert.ok(K.chorro(1, 0, 6) < K.chorro(1, 0)); });
test('el silbido: una vez por pasada, unos segundos después, y solo si pasó bajito y casi encima', () => {
  const pasa = (agl, lado, suelo) => { const p = K.pasada(), r = []; for (let x = -2; x < 2; x += .002) { const v = p.paso(Math.hypot(x, lado, agl / 1000), agl, suelo, 30); if (v) r.push(v); } return r; };
  const r = pasa(40, .02); assert.equal(r.length, 1); assert.ok(r[0].en > 4 && r[0].en < 20 && r[0].fuerza > .5);
  assert.equal(pasa(40, .3).length, 0); assert.equal(pasa(600, 0).length, 0); assert.equal(pasa(0, .05, true).length, 0);
});
test('el humo: uno por cada toque, rodando no, y cada bola se queda donde nació aunque el mundo se corra', () => {
  class A { constructor(a, n) { this.array = a; this.n = n; } setXYZ(i, x, y, z) { this.array.set([x, y, z], i * 3); } }
  const T = { BufferGeometry: class { setAttribute() {} }, BufferAttribute: A, ShaderMaterial: class { constructor(o) { this.uniforms = o.uniforms; } }, Points: class {} }, h = K.crearHumo({ T, U: {}, mundo: { add() {} }, ruedas: { x: .004, z: .002 } });
  const O = { x: 0, z: 0, esc: 1 }, vuelo = t => ({ suelo: t > 1 && !(t > 1.5 && t < 2.5), v: 70, vz: -2 }); for (let t = 0; t < 4; t += .02) h.paso({ t, A: vuelo(t), hace: s => ({ x: 0, z: -(t - s) * .07, r: 0 }), O, piso: 2, vi: { x: 0, z: 0 }, alto: 400 });
  assert.equal(h.toques.length, 2, 'tocó, rebotó y volvió a tocar'); assert.ok(h.malla.visible); const b = h.toques[1].b[5]; assert.ok(Math.abs(b.z + .07 * 1.125) < .004, 'donde iba en ese instante: ' + b.z);
  h.paso({ t: 40, A: vuelo(40), hace: () => null, O, piso: 2, vi: { x: 0, z: 0 }, alto: 400 }); assert.ok(!h.malla.visible, 'y se acaba');
});
test('en cámara lenta el avión avanza lo que dice la grabación', () => {
  let ya = 100; const V = S.vuelos(S.ficha('a320'), () => ya); assert.ok(V['En vivo'].entra); const e = V['En vivo'], P = { alt: 2, sobre: false };
  const lee = t => e.entra({ hay: true, t: 1e9 + t, lat: 6 + t * .25 * 70 / 111195, lon: -75, alt: 9000, gs: 70 / .5144, vs: 0, rumbo: 0, ritmo: .25, suelo: false });
  for (let t = 0; t < 4; t += .25) lee(t); const a = e.en(0, P); assert.ok(a && a.ritmo === .25);
  const m = (a.lat - e.en(0, P, 1).lat) * 111195; assert.ok(Math.abs(m - 17.5) < 2, 'en un segundo, ' + m.toFixed(1) + ' m y no 70');
});
