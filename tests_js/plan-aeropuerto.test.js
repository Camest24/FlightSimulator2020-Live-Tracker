// Los datos de los dos aeropuertos pueden tardar o faltar: el plan nunca se queda en «Buscando la ruta…».
'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const { cargarApp } = require('./entorno');

const AP = (icao, lat) => ({ icao, name: icao, lat, lon: -75, elev_ft: '100', runways: [{ center: [lat, -75], hdg: 10, len_m: 3500, wid_m: 45, name: '01/19' }] });
async function abrir(vacias) {
  const app = cargarApp();
  app.ctx.__n = 0; app.ctx.__vacias = vacias; app.ctx.__ap = { SKRG: AP('SKRG', 6), SPJC: AP('SPJC', -12) };
  app.js("dspDatos = { estado: { tramo: 0, viaje: { tramos: [{ vuelo: 'AV1', origen: 'SKRG', destino: 'SPJC' }] } } }; planPintar = () => {}; setTimeout = f => { Promise.resolve().then(f); return 1; };"
    + "fetch = u => { let d = null; const ic = (u.match(/icao=(\\w+)/) || [])[1];"
    + " if (/despacho\\/plan/.test(u)) d = { ok: true, clave: '0|AV1|SKRG-SPJC', datos: { tipo: 'A333', pista_m: 2400 }, plan: null };"
    + " else if (/api\\/airport/.test(u)) d = ic === 'SPJC' && __n++ < __vacias ? {} : __ap[ic];"
    + " else if (/genroute_awy/.test(u)) d = { ok: true, options: [{ waypoints: [{ id: 'MQU', lat: -3, lon: -75 }], airways: ['W65'] }] };"
    + " return Promise.resolve({ ok: !!d, json: () => Promise.resolve(d) }); };");
  app.js('planPedir()');
  for (let i = 0; i < 40; i++) await new Promise(r => setImmediate(r));
  return app;
}

test('si la app todavía está leyendo los aeropuertos, insiste y encuentra la ruta', async () => {
  const app = await abrir(3);
  assert.ok(app.js('planRutaLista() && !!planCalcular()'));
  assert.doesNotMatch(app.js('planHtmlPistas()'), /Buscando la ruta/);
});

test('si de verdad no lo tiene, lo dice en vez de buscar para siempre', async () => {
  const app = await abrir(999), h = app.js('planHtmlPistas()');
  assert.match(h, /No pude traer los datos de SPJC/); assert.doesNotMatch(h, /Buscando la ruta/);
  assert.equal(app.ctx.__n, 8);
});
