// Por tierra (static/js/tierra.js): cuándo pide, qué avisa y qué se ve.
const test = require('node:test');
const assert = require('node:assert/strict');
const { cargarApp } = require('./entorno');

function listo(app) {
  app.js(`dspDatos = { estado: { tramo: 0, viaje: { tramos: [
    { vuelo: 'AV1', origen: 'SKRG', destino: 'SKCL', origen_lat: 0, origen_lon: 0, destino_lat: 3, destino_lon: 0, plan: { par: 'SKRG-SKCL', pista_salida: '01', pista_llegada: '02' } },
    { vuelo: 'AV2', origen: 'SKCL', destino: 'SKBO', origen_lat: 3, origen_lon: 0, destino_lat: 5, destino_lon: 1 }] } } };
    cur = { lat: 0, lng: 0 }; lastState = { connected: true, on_ground: true, gs: 0 };
    __urls = []; __avisos = []; __voz = [];
    __r = { ok: true, puesto: 'Puerta 9', nombre: 'Medellín <b>', metros: 1200, puntos: [[0, 0], [0.01, 0]], dice: 'Rueda por A hasta la pista 01.', radio: [{ que: 'Torre', frec: ['118.35'] }] };
    fetch = u => { __urls.push(u); return Promise.resolve({ ok: true, json: () => Promise.resolve(__r) }); };
    aeroAviso = (t, x) => __avisos.push(t + ': ' + x); copDecir = x => __voz.push(x);`);
}

test('en la puerta pide una vez, y al empezar a rodar lo dice una vez', async () => {
  const app = cargarApp(); listo(app);
  await app.js('tieVigilar()'); await app.js('tieVigilar()');
  assert.deepEqual(JSON.parse(app.js('JSON.stringify(__urls)')), ['/api/tierra?modo=salida&tramo=0']);
  assert.equal(app.js('__avisos.length'), 0, 'parado no molesta');
  app.js('lastState.gs = 8'); app.js('tieVigilar()'); app.js('tieVigilar()');
  assert.deepEqual(JSON.parse(app.js('JSON.stringify(__avisos)')), ['Rodaje: Rueda por A hasta la pista 01. Torre en 118.35.']);
  const h = app.js("tieHtml('salida')");
  assert.match(h, /Puerta 9/); assert.match(h, /118\.35/); assert.ok(!h.includes('Medellín <b>'));
  assert.match(app.js("tieHtml('llegada')"), /hidden/, 'la caja de la otra pantalla queda vacía');
});

test('si te sales de la línea la vuelve a pedir desde donde estás', async () => {
  const app = cargarApp(); listo(app);
  await app.js('tieVigilar()');
  app.js('lastState.gs = 10; cur = { lat: 0.005, lng: 0.002 }; tieVigilar()');
  assert.equal(app.js('__urls.length'), 1, 'recién pedida, espera');
  await app.js('tie.pedido -= 20000; tieVigilar()');
  assert.equal(app.js('__urls.length'), 2);
});

test('al llegar sigue mostrando tu puerta aunque el tramo ya se haya archivado, y termina al parquear', async () => {
  const app = cargarApp(); listo(app);
  app.js("lastState.on_ground = false; cur = { lat: 2, lng: 0 }; __r.sitio = [3.01, 0]; __r.puntos = null; __r.dice = undefined; __r.frustrada = 'Sigue a MRN.'");
  await app.js('tieVigilar()');
  assert.match(app.js("tieHtml('llegada')"), /Llegas a Puerta 9[\s\S]*Si te vas al aire/);
  app.js("lastState.on_ground = true; lastState.gs = 0; cur = { lat: 3, lng: 0 }; __r.puntos = [[3, 0], [3.01, 0]]; __r.dice = 'Rueda por B.'; dspDatos.estado.tramo = 1");
  await app.js('tieVigilar()');
  assert.equal(app.js('__urls[__urls.length - 1]'), '/api/tierra?modo=llegada&tramo=0');
  app.js('cur = { lat: 3.01, lng: 0 }'); await app.js('tieVigilar()');
  assert.equal(app.js('tie.fin'), true);
  await app.js('tieVigilar()');
  assert.equal(app.js('tie.modo'), 'salida', 'parqueado, ya toca el siguiente tramo');
});

test('sin datos del juego no aparece nada ni insiste', async () => {
  const app = cargarApp(); listo(app);
  app.js('__r = { ok: false }');
  await app.js('tieVigilar()'); await app.js('tieVigilar()');
  assert.equal(app.js('__urls.length'), 1);
  assert.match(app.js("tieHtml('salida')"), /hidden/);
});
