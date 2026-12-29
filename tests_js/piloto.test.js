// El piloto automático que sigue la ruta, del lado de la página (static/js/plan.js).
'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const { cargarApp } = require('./entorno');

const pt = (id, lat, ft, tuyo) => ({ id, lat, lon: 0, ft, kt: 250, tuyo: !!tuyo });
const PLAN = { firmado: true, par: 'SKRG-MMUN', pista_llegada: '09', crucero: 20000, puntos: [pt('SALIDA 09', .1, 3000), pt('MED', 1.5, 20000), pt('FINAL 09 · 20 km', 2.8, 4000), pt('FINAL 09 · 10 km', 2.9, 2000)] };
function montar(plan) {
  const app = cargarApp();
  app.ctx.__t = { vuelo: 'AV1', origen: 'SKRG', destino: 'MMUN', plan };
  app.ctx.__env = []; app.ctx.__av = []; app.ctx.__resp = { ok: true, piloto: { estado: 'armado', a: 'SALIDA 09', n: 4, texto: 'Listo', hechos: [] } };
  app.js("dspDatos = { estado: { tramo: 0, viaje: { tramos: [__t] } } }; lastState = { connected: true, on_ground: true, alt: 100, piloto: null };"
    + "aeroAviso = (a, b) => { __av.push(b); }; copDecir = () => {}; drawRoute = () => {};"
    + "fetch = (u, o) => { __env.push([u, JSON.parse(o.body)]); return Promise.resolve({ ok: __resp.ok, json: () => Promise.resolve(__resp) }); };"
    + "routeTarget = { icao: 'MMUN', lat: 3, lon: 0, pista: '09' };"
    + "routeWaypoints = [['SALIDA 09', .1], ['MED', 1.5], ['FINAL 09 · 20 km', 2.8], ['FINAL 09 · 10 km', 2.9]].map(([name, lat]) => ({ name, lat, lon: 0, marker: { remove() {} } }));");
  return app;
}

test('manda la ruta con las alturas del plan, y sin plan firmado solo el rumbo', async () => {
  const app = montar(PLAN);
  assert.equal(await app.js('pilPrender(true)'), true);
  const d = app.ctx.__env[0][1];
  assert.equal(d.prender, true); assert.equal(d.crucero, 20000);
  assert.deepEqual(d.puntos.map(p => p.id), ['SALIDA 09', 'MED', 'FINAL 09 · 20 km', 'FINAL 09 · 10 km', 'la pista 09']);
  assert.deepEqual(d.puntos.map(p => !!p.baja), [false, false, true, true, false]);
  assert.equal(d.puntos[4].ft, null);
  assert.match(app.js('pilHtml()'), /data-plan="soltar"/);
  const sin = montar(null);
  assert.equal(sin.js('pilRuta().crucero'), null); assert.ok(sin.js('pilRuta().puntos.every(p => p.ft === null)'));
  sin.js('routeTarget = null');
  assert.equal(await sin.js('pilPrender(true)'), false); assert.equal(sin.ctx.__env.length, 0);
});

test('quita del mapa los puntos volados y pasa los cambios una sola vez', async () => {
  const app = montar(PLAN);
  await app.js('pilPrender(true)');
  app.js("lastState.piloto = { estado: 'sigue', a: 'MED', n: 5, texto: 'Voy a MED', nm: 10, rumbo: 9, alt: 20000, alturas: true, hechos: ['0.100,0.000'] }");
  assert.equal(await app.js('pilVigilar()'), true);
  assert.equal(app.js('routeWaypoints.length'), 3); assert.ok(app.ctx.__av.includes('Voy a MED'));
  const ultimo = app.ctx.__env[app.ctx.__env.length - 1][1];
  assert.equal(ultimo.prender, undefined); assert.equal(ultimo.puntos[0].id, 'MED');
  const n = app.ctx.__env.length;
  await app.js('pilVigilar()');
  assert.equal(app.ctx.__env.length, n);
  const h = app.js('pilHtmlDentro()');
  assert.match(h, /Voy a MED/); assert.match(h, /rumbo 009/); assert.match(h, /subiendo a 20\.000 ft/);
  app.js("pilSerMio(false); routeWaypoints.pop()");
  await app.js('pilVigilar()');
  assert.equal(app.ctx.__env.length, n, 'otra pantalla no le cambia la ruta');
});

test('el mapa no le quita puntos al piloto, y en una vuelta no quita los que faltan', () => {
  const app = montar(PLAN);
  const quedan = () => app.js("routeWaypoints.map(w => w.name).join()");
  app.js("showToast = () => {}; cur = { lat: 1.5, lng: .02 }; lastState.heading = 180; lastState.piloto = { estado: 'sigue', a: 'SALIDA 09', hechos: [] }");
  assert.equal(app.js('limpiarPuntosPasados()'), false); assert.match(quedan(), /MED/);
  app.js('lastState.piloto = null');
  assert.equal(app.js('limpiarPuntosPasados()'), false, 'al revés de la ruta: todavía falta');
  app.js('lastState.heading = 5');
  assert.equal(app.js('limpiarPuntosPasados()'), true); assert.doesNotMatch(quedan(), /MED/);
  app.js("cur = { lat: .1, lng: 0 }; lastState.heading = 180");
  assert.equal(app.js('limpiarPuntosPasados()'), true, 'el que sigue sale siempre');
});

test('lo que mueves en el avión sale como tuyo, con el botón para volver a la ruta', async () => {
  const app = montar(PLAN);
  await app.js('pilPrender(true)');
  assert.equal(app.ctx.__env[0][1].destino, 'MMUN');
  app.js("lastState.piloto = { estado: 'sigue', a: 'MED', n: 6, texto: 'Moviste el rumbo', alturas: false, tuyo: ['rumbo'], hechos: [] }");
  assert.match(app.js('pilHtmlDentro()'), /son tuyos.*data-plan="seguir".*Volver a la ruta.*data-plan="soltar"/);
  app.js("lastState.piloto.tuyo = ['alt']");
  assert.match(app.js('pilHtmlDentro()'), /la altura es tuya.*Volver a la ruta/);
  app.js("lastState.piloto.tuyo = []");
  assert.doesNotMatch(app.js('pilHtmlDentro()'), /Volver a la ruta/);
});

test('dando vueltas lo dice y deja quitarlas', async () => {
  const app = montar(PLAN);
  await app.js('pilPrender(true)');
  app.js("lastState.piloto = { estado: 'sigue', a: 'MED', n: 5, alturas: true, hechos: [], vuelta: { en: 'MED', ft: 12000, dando: true } }");
  assert.match(app.js('pilHtmlDentro()'), /Dando vueltas en MED hasta bajar a 12\.000 ft.*data-plan="sinvueltas"/);
  assert.equal(await app.js("planAccion('sinvueltas')"), true);
  assert.deepEqual(app.ctx.__env[app.ctx.__env.length - 1][1], { vueltas: false });
  app.js('lastState.piloto.vuelta = null');
  assert.doesNotMatch(app.js('pilHtmlDentro()'), /sinvueltas/);
});

test('si falla no se da por activado, y si la app se reinicia lo dice', async () => {
  const app = montar(PLAN);
  app.ctx.__resp = { ok: false, motivo: 'Primero abre el vuelo en MSFS.' };
  assert.equal(await app.js('pilPrender(true)'), false);
  assert.equal(app.js('pilMio'), false); assert.match(app.js('pilHtml()'), /Primero abre el vuelo/); assert.match(app.js('pilHtml()'), /Activar/);
  app.ctx.__resp = { ok: true, piloto: { estado: 'armado', a: 'MED', n: 1, texto: null, hechos: [] } };
  await app.js('pilPrender(true)');
  app.js('lastState = { connected: true }');
  await app.js('pilVigilar()');
  assert.match(app.ctx.__av[app.ctx.__av.length - 1], /se reinició/); assert.equal(app.js('pilMio'), false);
});
