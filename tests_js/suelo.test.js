// La vista del suelo al lado del mapa de la app (static/js/suelo.js)
'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const { cargarApp } = require('./entorno');

const A_BORDO = `paxDatos = { asientos: { '14A': 2, '20A': 1 }, humor: 70 }; paxPlanoPara = () => ({ familia: 'narrowbody', zonas: [] });
  __abiertos = 0; abrirDespacho = () => { __abiertos += 1; }; cerrarDespacho = () => {}; cur = { lat: 6.10, lng: -75.42, hdg: 2 };`;

test('poner la cámara parte la pantalla con el mapa de siempre y no abre otra página', () => {
  const { js } = cargarApp(); js(A_BORDO);
  js(`__otra = 0; window.open = () => { __otra += 1; return {}; }; sueloAbrir(6.15, -75.42)`);
  assert.equal(js('par.modo'), 'partida'); assert.equal(js('__otra'), 0); assert.match(js('ven.marco.src'), /marco=1.*obs=6\.15,-75\.42/);
});

test('moverla de sitio no recarga la vista', () => {
  const { js } = cargarApp(); js(A_BORDO + `sueloAbrir(6.15, -75.42); __m = ven.marco; __s = ven.marco.src; sueloAbrir(6.17, -75.43)`);
  assert.ok(js('ven.marco === __m && ven.marco.src === __s')); assert.deepEqual(JSON.parse(js('JSON.stringify(suelo.obs)')), [6.17, -75.43]);
});

test('salir deja el mapa, no abre el panel de pasajeros y la cabina se abre como antes', () => {
  const { js } = cargarApp(); js(A_BORDO + `parVuelve = 'cabina'; sueloAbrir(6.15, -75.42); venCerrar()`);
  assert.equal(js('ven'), null); assert.equal(js('suelo'), null); assert.equal(js('__abiertos'), 0); assert.equal(js('parVuelve'), 'cabina');
});

test('la cabina y el suelo se cambian uno por otro, nunca quedan los dos', () => {
  const { js } = cargarApp(); js(A_BORDO + `sueloAbrir(6.15, -75.42); venAbrir('14A')`);
  assert.equal(js('suelo'), null); assert.equal(js('ven.silla'), '14A'); assert.match(js('ven.marco.src'), /silla=14A/);
  js('sueloAbrir(6.15, -75.42)'); assert.equal(js('ven.silla'), null); assert.ok(js('ven.suelo')); assert.ok(js('!!suelo'));
});

test('el cono mira al avión, llega un poco más allá y se va apagando', () => {
  const { js } = cargarApp(); js(A_BORDO);
  const c = JSON.parse(js(`JSON.stringify(sueloCono([6.15, -75.42], bearingTo(6.15, -75.42, 6.10, -75.42), 10, sueloLargo(5560)))`));
  const lats = c.caras.flatMap(f => f.geometry.coordinates[0].map(p => p[1]));
  assert.ok(Math.min(...lats) < 6.10 && Math.min(...lats) > 6.08, 'pasa apenas del avión'); assert.ok(Math.max(...lats) < 6.1501);
  const o = c.caras.slice(0, 14).map(f => f.properties.o); assert.ok(o.every((v, i) => !i || v < o[i - 1])); assert.ok(c.caras.every(f => f.geometry.coordinates[0].flat().every(Number.isFinite)));
});
