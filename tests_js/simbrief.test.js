// "Traer ruta" de simBrief (static/js/flightplan.js): pone los puntos, y si falla no toca la ruta.
'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const { cargarApp } = require('./entorno');

const PLAN = { origen: 'SKRG', destino: 'SKBO', dest_lat: 4.7, dest_lon: -74.14, crucero_ft: 21000, airac: '2601',
  waypoints: [{ id: 'AAA', lat: 5.5, lon: -75 }, { id: 'BBB', lat: 5, lon: -74.6 }] };
const PREPARA = "var avisos = []; showToast = m => { avisos.push(m); }; cur = { lat: 6.1, lng: -75.4 };";

test('pone destino, puntos en orden y crucero', async () => {
  const { js, setFetch } = cargarApp();
  js(PREPARA);
  setFetch(() => Promise.resolve({ ok: true, json: () => Promise.resolve({ ok: true, plan: PLAN }) }));
  assert.equal(await js("traerSimbrief('piloto')"), true);
  assert.equal(js('routeTarget.icao'), 'SKBO');
  assert.equal(js("routeWaypoints.map(w => w.name).join()"), 'AAA,BBB');
  assert.equal(js('cruceroPlan'), 21000);
});

test('si falla, la ruta que había se queda', async () => {
  const { js, setFetch } = cargarApp();
  js(PREPARA + "routeTarget = { lat: 3.5, lon: -76.4, icao: 'SKCL' };");
  setFetch(() => Promise.resolve({ ok: false, json: () => Promise.resolve({ ok: false, motivo: 'No hay plan' }) }));
  assert.equal(await js("traerSimbrief('nadie')"), false);
  assert.equal(js('routeTarget.icao'), 'SKCL');
  assert.equal(js('avisos.pop()'), 'No hay plan');
  assert.equal(js('sbTrayendo'), false);
});
