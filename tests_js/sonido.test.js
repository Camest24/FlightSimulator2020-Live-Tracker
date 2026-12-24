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
test('la gente solo se asusta si el avión de verdad se cae', () => {
  const { peligro } = require('../static/vista/sonido.js'), v = { suelo: false, vs: 0, agl: 20000, banqueo: 0, cabeceo: 2, g: 1 };
  for (const o of [{}, { banqueo: 45 }, { vs: -5500 }, { agl: 900, vs: -900 }, { agl: 3000, vs: -2000 }, { cabeceo: 18, vs: 3000 }]) assert.ok(peligro({ ...v, ...o }) < .2, JSON.stringify(o));
  for (const o of [{ banqueo: -85 }, { cabeceo: -45 }, { vs: -11000 }, { agl: 700, vs: -5000 }, { g: 3.5 }]) assert.ok(peligro({ ...v, ...o }) > .9, JSON.stringify(o));
  assert.equal(peligro({ ...v, banqueo: 90, pausado: true }), 0); assert.equal(peligro({ ...v, banqueo: 90, suelo: true }), 0); assert.equal(peligro(null), 0); assert.equal(peligro({}), 0);
});
test('un solo dato malo no hace gritar, y el susto se queda un momento', () => {
  const { nervios } = require('../static/vista/sonido.js'), mal = { vs: -12000, agl: 9000 }, bien = { vs: 0, agl: 9000 }, n = nervios();
  assert.ok(n(mal, 0) < .5); for (let i = 1; i < 6; i++) n(bien, i * .3); let s = 0; for (let i = 6; i < 12; i++) s = n(mal, i * .3); assert.ok(s > .6);
  assert.ok(n(bien, 4) >= .5); assert.equal(n({ ...mal, pausado: true }, 4.3), 0); for (let i = 0; i < 40; i++) s = n(bien, 5 + i * .3); assert.ok(s < .05);
});
test('el «perro» del A320: al prender el segundo motor y al apagar uno en tierra, nunca en otro avión ni volando', () => {
  const { puerta } = require('../static/vista/sonido.js'), v = { suelo: true, gs: 0, ptu: true }, p = puerta();
  assert.deepEqual(p({ ...v, motores: 0 }), []); assert.deepEqual(p({ ...v, motores: 1 }), ['arranca', 'ptu'].slice(0, 1)); assert.deepEqual(p({ ...v, motores: 2 }), ['arranca', 'ptu']); assert.deepEqual(p({ ...v, motores: 2 }), []); assert.deepEqual(p({ ...v, motores: 1 }), ['ptu']);
  const b = puerta(); b({ suelo: true, motores: 1 }); assert.deepEqual(b({ suelo: true, motores: 2 }), ['arranca']); const c = puerta(); c({ ...v, suelo: false, motores: 2 }); assert.deepEqual(c({ ...v, suelo: false, motores: 1 }), []);
  const d = puerta(); assert.deepEqual(d({ ...v, motores: null }), []); assert.deepEqual(d({ ...v, motores: 2 }), []);      // recién abierta: no se sabe qué pasó antes
});
test('las campanas de los 10.000 pies suenan una vez al subir y una al bajar', () => {
  const { diezMil } = require('../static/vista/sonido.js'), f = diezMil(); let n = 0; for (let h = 0; h < 20000; h += 90) n += f({ alt_cabina: h }); assert.equal(n, 1); for (let h = 20000; h > 0; h -= 90) n += f({ alt_cabina: h }); assert.equal(n, 2);
  for (let i = 0; i < 40; i++) n += f({ alt_cabina: 10000 + (i % 2 ? 100 : -100) }); assert.equal(n, 2);
});
// Un AudioContext de mentira que cuenta lo que quedó andando
function audioFalso() {
  const vivas = new Set(), param = () => ({ value: 0, setTargetAtTime() {}, setValueAtTime() {}, linearRampToValueAtTime() {}, exponentialRampToValueAtTime() {}, cancelScheduledValues() {} });
  const nodo = () => ({ connect() {}, disconnect() {}, gain: param(), frequency: param(), Q: param(), pan: param() });
  const fuente = () => { const s = Object.assign(nodo(), { start() { vivas.add(s); }, stop() { vivas.delete(s); } }); return s; };
  return { vivas, sampleRate: 800, currentTime: 0, createGain: nodo, createBiquadFilter: nodo, createStereoPanner: nodo, createOscillator: fuente, createBufferSource: fuente,
    createBuffer: (c, n) => ({ numberOfChannels: c, length: n, sampleRate: 800, getChannelData: () => new Float32Array(n) }) };
}
test('al recargar la vista el sonido viejo se apaga entero: antes quedaba debajo del nuevo y se iba sumando', () => {
  const { crear } = require('../static/vista/sonido.js'), au = audioFalso(), d = { gs: 250, vs: 0, suelo: false, luces: {} };
  const uno = crear(au, {}); uno.arrullo('mar'); uno.paso(d, 1, .5, 1); const sonando = au.vivas.size; assert.ok(sonando > 12, sonando + ' fuentes');
  uno.apagar(); assert.equal(au.vivas.size, 0);
  uno.arrullo('lluvia'); uno.apagar(); assert.equal(au.vivas.size, 0, 'apagado no vuelve a prender nada');
  const dos = crear(au, {}); dos.arrullo('mar'); assert.equal(au.vivas.size, sonando);
});
