// Pantalla de pasajero (static/js/asiento.js)
'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const { cargarApp } = require('./entorno');

const VOLANDO = `cur = { lat: 5, lng: -75 }; routeTarget = { icao: 'SKCG', lat: 10.4, lon: -75.5 }; lastNmLeft = 200;
  lastState = { connected: true, on_ground: false, lat: 5, lon: -75, alt: 35000, gs: 400, heading: 0, distance_nm: 100, local_time: 36000, route: [[2, -75]] };
  etaMinutes = () => 65; __mov = []; map.fitBounds = b => __mov.push(['ruta', b]); map.easeTo = o => __mov.push(['zoom', o.zoom]); map.jumpTo = o => __mov.push(['vuelve', o.zoom]);
  map.getZoom = () => 7; map.getPitch = () => 0; map.getBearing = () => 0; followMode = true; autoRecentrar = true; asiVista0 = 0;
  __r = { ok: true, ciudad: 'Cali <b>', lat: 5, lon: -74.5, nm: 30 }; fetch = () => Promise.resolve({ ok: true, json: () => Promise.resolve(__r) });`;

test('muestra lo que falta, por dónde pasas y de qué lado', async () => {
  const { js } = cargarApp(); js(VOLANDO);
  js('asi = { lugar: null, lugarT: 0, frase: 0, pasos: 0 }');
  await js('asiPedirLugar()');
  const h = js('asiHtml()');
  assert.match(h, /Pasamos cerca de Cali &lt;b&gt;, por la derecha, a 56 km/);
  assert.match(h, /1 h 05/); assert.match(h, /10,7<i>km/); assert.match(h, /741<i>km\/h/); assert.match(h, /width:33\.3%/);
});

test('sin ruta ni lugar no inventa nada', () => {
  const { js } = cargarApp(); js(VOLANDO);
  js('routeTarget = null; lastState.alt = 9000; asi = { lugar: null, frase: 0 }');
  const h = js('asiHtml()');
  assert.ok(!/asi-dice|asi-ruta|Faltan|Llegamos|NaN|undefined/.test(h), h);
});

test('de qué lado queda', () => {
  const { js } = cargarApp();
  assert.equal(js('asiLado(350, 80)'), 'por la derecha');
  assert.equal(js('asiLado(10, 280)'), 'por la izquierda');
  assert.equal(js('asiLado(355, 5)'), 'al frente');
  assert.equal(js('asiLado(0, 180)'), 'ya atrás');
});

test('turna las vistas, espera si mueves el mapa y al salir lo deja como estaba', async () => {
  const { js } = cargarApp(); js(VOLANDO);
  js('asiAbrir()');
  assert.equal(js('followMode || autoRecentrar'), false);
  js('asi.desde = 0; asi.quieto = Date.now() + 9999; asiPaso()');
  assert.equal(js('__mov.length'), 1, 'con el dedo encima no se mueve');
  js('asi.quieto = 0; asiPaso(); asi.desde = 0; asiPaso(); asi.desde = 0; asiPaso()');
  assert.deepEqual(JSON.parse(js('JSON.stringify(__mov.map(m => m[0] === "ruta" ? "ruta" : m[1]))')), ['ruta', 6, 9.5, 'ruta']);
  js('asiCerrar()');
  assert.equal(js('followMode && autoRecentrar && asi === null'), true);
  assert.equal(js('__mov[__mov.length - 1][1]'), 7);
});
