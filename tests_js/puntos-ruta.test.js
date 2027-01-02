// Cada punto de la ruta con el símbolo de lo que es (flightplan.js y /api/puntos)
'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const { cargarApp } = require('./entorno');

test('cada punto se pregunta una sola vez y queda con su símbolo', async () => {
  const { js } = cargarApp();
  js(`__n = 0; __u = ''; fetch = u => { __n += 1; __u = decodeURIComponent(u); return Promise.resolve({ json: () => Promise.resolve({ ok: true, puntos: [{ tipo: 'vordme', nombre: 'Rionegro', freq: '115.10' }, { tipo: 'fijo' }] }) }); };
    routeWaypoints = [{ name: 'RNG', lat: 5.98, lon: -75.42 }, { name: 'MUGOP', lat: 5.84, lon: -75.05 }, { name: null, lat: 5, lon: -75 }, { name: 'FINAL 01 · 15 km', lat: 6, lon: -75 }]; wpAveriguar(); wpAveriguar()`);
  await new Promise(r => setTimeout(r, 20));
  js('wpAveriguar()');
  assert.equal(js('__n'), 1); assert.match(js('__u'), /p=RNG,5\.9800,-75\.4200;MUGOP,5\.8400,-75\.0500$/);
  assert.equal(js(`routeWaypoints.map(w => wpClase(w).n).join()`), 'VOR/DME,Intersección,Puesto a mano,Aproximación');
  assert.match(js('wpPopupHTML(routeWaypoints[0])'), /VOR\/DME[\s\S]*Rionegro · 115\.10 MHz/);
});
test('lo que la base no conoce se dibuja, sin inventarle un tipo', () => {
  const { js } = cargarApp(); assert.equal(js(`wpClase({ name: 'XYZ', es: null }).n`), 'Punto de la ruta');
});
