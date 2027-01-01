// La ruta de un vuelo que ya se hizo (static/js/flightplan.js y tools-ui.js). El 2026-12-31, saliendo de Medellín para Bogotá, la
// app seguía con la ruta y la línea del Panamá-Medellín de la mañana, y «Eliminar ruta» no la quitaba.
const test = require('node:test');
const assert = require('node:assert/strict');
const { cargarApp } = require('./entorno');

const SKRG = { lat: 6.1645, lon: -75.4231 }, LINEA = [[9.07, -79.38, 100], [7.5, -77, 30000], [6.1645, -75.4231, 7000]];
function app(estado, extra) {
  const a = cargarApp();
  a.js(`ponerDatos = () => {}; drawRoute = () => {}; syncProgressButton = () => {}; showToast = () => {}; updateRoute = r => { __linea = r; }; __linea = null;
    cur = { lat: ${SKRG.lat}, lng: ${SKRG.lon} }; lastState = Object.assign({ connected: true, lat: cur.lat, lon: cur.lng, on_ground: true, gs: 0 }, ${JSON.stringify(estado || {})}); lastRoute = ${JSON.stringify(LINEA)}; ${extra || ''}`);
  return a;
}
const guardar = (a, edad, target) => a.js(`localStorage.setItem(RUTA_KEY, JSON.stringify({ t: Date.now() - ${edad}, target: ${JSON.stringify(Object.assign({ icao: 'SKRG' }, SKRG, target))}, wps: [] }))`);
const destino = a => a.js('routeTarget ? routeTarget.icao : null');
const volar = a => a.js('lastState.on_ground = false; lastState.lat = 7.5; lastState.lon = -77; cur = { lat: 7.5, lng: -77 }; guardarRuta();');
const parar = (a, lat, lon) => a.js(`lastState.on_ground = true; lastState.gs = 0; lastState.lat = ${lat}; lastState.lon = ${lon}; cur = { lat: ${lat}, lng: ${lon} }; guardarRuta();`);
const esperar = a => a.js('{ const D = Date.now; Date.now = () => D() + 61000; guardarRuta(); Date.now = D; }');

test('al abrir la app parado en el destino, la ruta de la mañana no vuelve', () => {
  const a = app(); guardar(a, 7 * 3600e3); a.js('restaurarRuta()');
  assert.equal(destino(a), null); assert.equal(a.js('localStorage.getItem(RUTA_KEY)'), null);
});

test('una ruta recién puesta, o hacia otro lado, sí sobrevive a la recarga', () => {
  let a = app(); guardar(a, 60e3); a.js('restaurarRuta()'); assert.equal(destino(a), 'SKRG');
  a = app(); guardar(a, 5 * 3600e3, { icao: 'SKBO', lat: 4.7, lon: -74.15 }); a.js('restaurarRuta()'); assert.equal(destino(a), 'SKBO');
  a = app({ on_ground: false, gs: 400 }); guardar(a, 5 * 3600e3); a.js('restaurarRuta()'); assert.equal(destino(a), 'SKRG');
});

test('con la página abierta: llega, para, y al minuto la ruta se va sola', () => {
  const a = app(); a.js(`routeTarget = ${JSON.stringify(Object.assign({ icao: 'SKRG' }, SKRG))}`);
  volar(a); parar(a, SKRG.lat, SKRG.lon); assert.equal(destino(a), 'SKRG');
  esperar(a); assert.equal(destino(a), null);
});

test('si cargas otro vuelo en otra parte, la ruta de antes también se va', () => {
  const a = app(); a.js(`routeTarget = ${JSON.stringify(Object.assign({ icao: 'SKRG' }, SKRG))}`);
  volar(a); a.js('lastRoute = [[3.54, -76.38, 3000]]'); parar(a, 3.54, -76.38); esperar(a); assert.equal(destino(a), null);
});

test('una escala a medio camino, un circuito o la ruta que pones antes de salir no se borran', () => {
  let a = app(); a.js('routeTarget = { icao: "SKBO", lat: 4.7, lon: -74.15 }');
  volar(a); parar(a, 7.5, -77); esperar(a); assert.equal(destino(a), 'SKBO');
  a = app(); a.js(`routeTarget = ${JSON.stringify(Object.assign({ icao: 'SKRG' }, SKRG))}`);      // circuito: nunca se alejó
  a.js('lastState.on_ground = false; guardarRuta()'); parar(a, SKRG.lat, SKRG.lon); esperar(a); assert.equal(destino(a), 'SKRG');
  a = app(); a.js('routeTarget = { icao: "SKBO", lat: 4.7, lon: -74.15 }; guardarRuta()'); esperar(a); assert.equal(destino(a), 'SKBO');
});

test('ver una repetición no le borra la ruta al vuelo de verdad', () => {
  const a = app(); a.js(`routeTarget = Object.assign({ icao: 'SKRG', volo: true }, ${JSON.stringify(SKRG)}); lastState.repeticion_info = {}; guardarRuta()`);
  esperar(a); assert.equal(destino(a), 'SKRG');
});

test('«Eliminar ruta» quita también la línea del vuelo guardado, y el vuelo nuevo se dibuja', () => {
  const a = app({ rastro_guardado: true }); a.js('handleRoute(lastRoute)'); assert.equal(a.js('__linea.length'), 3);
  assert.equal(a.js('rastroViejo()'), true); a.js('ocultarRastro()'); assert.equal(a.js('__linea.length'), 1); assert.equal(a.js('rastroViejo()'), false);
  a.js('handleRoute(lastRoute.concat([[6.17, -75.42, 7000]]))'); assert.equal(a.js('__linea.length'), 2);      // rodando: solo lo nuevo
  a.js('handleRoute([[6.16, -75.42, 7000], [6.2, -75.42, 7500]])'); assert.equal(a.js('__linea.length'), 2); assert.equal(a.js('localStorage.getItem("rastro.quitado")'), null);
});

test('la línea del vuelo de ahora no se puede esconder', () => {
  const a = app({ rastro_guardado: false }); a.js('ocultarRastro(); handleRoute(lastRoute)'); assert.equal(a.js('__linea.length'), 3);
});

test('un plan de MSFS que quitaste no vuelve al recargar', async () => {
  const plan = { ok: true, departure: 'SKRG', destination: 'SKBO', mtime: 5, age_h: 1, dest_lat: 4.7, dest_lon: -74.15, dep_lat: SKRG.lat, dep_lon: SKRG.lon, waypoints: [] };
  const a = app(); a.setFetch(() => Promise.resolve({ json: () => Promise.resolve(plan) }));
  assert.equal(await a.js('checkMsfsPlan(false)'), true); a.js('clearRoute(); msfsPlanKey = null');
  assert.equal(await a.js('checkMsfsPlan(false)'), false); assert.equal(destino(a), null);
  assert.equal(await a.js('checkMsfsPlan(true)'), true);          // pedido a mano, sí
});
