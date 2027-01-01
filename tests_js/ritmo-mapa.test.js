// El mapa solo se dibuja cuando algo cambió (map-setup.js, geo-utils.js y telemetry.js). El 2026-12-31 se midió que con el avión
// parqueado se dibujaba 160 veces por segundo y se comía un núcleo: todo se volvía a mandar aunque fuera igual.
'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const { cargarApp } = require('./entorno');

const MAPA = `__z = 8; __c = { lng: -75, lat: 6 }; __pone = 0; __centra = 0; map.getZoom = () => __z; map.getCenter = () => __c; map.setCenter = c => { __centra += 1; __c = { lng: c[0], lat: c[1] }; };
  meMarker = { setLngLat() { __pone += 1; }, setRotation() {} };`;

test('el avión quieto no mueve ni el ícono ni el mapa', () => {
  const { js } = cargarApp(); js(MAPA);
  for (let i = 0; i < 5; i++) js('ponerAvion({ lng: -75, lat: 6, hdg: 90 }); ponerCentro([-75, 6])');
  assert.equal(js('__pone'), 1, 'la primera vez sí se pone'); assert.equal(js('__centra'), 0);
  js('ponerAvion({ lng: -75, lat: 6, hdg: 91 })'); assert.equal(js('__pone'), 2, 'girar en el sitio cuenta');
  js('ponerAvion({ lng: -75, lat: 6.01, hdg: 91 }); ponerCentro([-75, 6.01])'); assert.equal(js('__pone'), 3); assert.equal(js('__centra'), 1);
  js('meMarker = { setLngLat() { __pone += 1; }, setRotation() {} }; ponerAvion({ lng: -75, lat: 6.01, hdg: 91 })'); assert.equal(js('__pone'), 4, 'un ícono nuevo se pone siempre');
});

test('lo muy lento no se pierde: los pasitos se van sumando hasta verse', () => {
  const { js } = cargarApp(); js(MAPA + '__z = 16;');
  js('ponerAvion({ lng: -75, lat: 6, hdg: 0 }); for (let i = 1; i <= 400; i++) ponerAvion({ lng: -75, lat: 6 + i * 1e-7, hdg: 0 })');
  assert.ok(js('__pone') > 10, 'rodando despacio se sigue moviendo'); assert.ok(Math.abs(js('avionPuesto.lat') - (6 + 400e-7)) < js('grados()'), 'y nunca queda atrás más de lo que no se ve');
});

test('pasar por el norte no hace girar el ícono de más', () => {
  const { js } = cargarApp(); js(MAPA);
  js('ponerAvion({ lng: -75, lat: 6, hdg: 359.99 }); ponerAvion({ lng: -75, lat: 6, hdg: 0.01 })'); assert.equal(js('__pone'), 1);
});

test('los mismos datos no se mandan dos veces, pero a una capa nueva sí', () => {
  const { js } = cargarApp(); js('__n = 0; __f = () => ({ setData() { __n += 1; } }); __a = __f()');
  js('ponerDatos(__a, { v: 1 }); ponerDatos(__a, { v: 1 })'); assert.equal(js('__n'), 1);
  js('ponerDatos(__a, { v: 2 })'); assert.equal(js('__n'), 2);
  js('ponerDatos(__f(), { v: 2 })'); assert.equal(js('__n'), 3, 'al cambiar de estilo las capas nacen vacías'); js('ponerDatos(undefined, {})');
});

test('un solo cuadro lento no cambia la velocidad de la pantalla que se usa para el ritmo', () => {
  const { js } = cargarApp(); js('cuadroAntes = 0; pasoPantalla = 16.7; let t = 1000; for (let i = 0; i < 60; i++) contarCuadro(t += 8.3); contarCuadro(t += 900)');
  assert.ok(js('pasoPantalla') < 12, String(js('pasoPantalla')));
});
