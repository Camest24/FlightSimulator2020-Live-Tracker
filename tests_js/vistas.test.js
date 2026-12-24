// Avisos de vistas (static/js/vistas.js) y tema por aerolínea (despacho.js)
'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const { cargarApp } = require('./entorno');

test('el sol está donde debe', () => {
  const { js } = cargarApp();
  // Equinoccio en el ecuador: al mediodía encima; al caer la tarde, en el horizonte y al oeste
  assert.ok(js('visSol(43200 + 450, 80, 0, 0).alt') > 88);
  const p = JSON.parse(js('JSON.stringify(visSol(64800 + 450, 80, 0, 0))'));
  assert.ok(Math.abs(p.alt) < 1 && Math.abs(p.az - 270) < 2, JSON.stringify(p));
  // Bogotá, 23 de diciembre: el sol se pone a las 17:50 (22:50 Z), hacia el suroeste
  const b = JSON.parse(js('JSON.stringify(visSol(22 * 3600 + 50 * 60, 357, 4.7, -74.1))'));
  assert.ok(Math.abs(b.alt) < 1.5 && Math.abs(b.az - 246) < 3, JSON.stringify(b));
});

const VUELO = `var dichos = []; copAvisar = t => dichos.push(t); copAvisa = true;
  lastState = { connected: true, on_ground: false, lat: 4.2, lon: -75.6, alt: 30000, gs: 420, vs: 0, bank: 0, heading: 0, zulu_dia: 357, zulu_time: 17 * 3600 };`;

test('avisa una vez del nevado, con el lado, y no de noche ni en la aproximación', () => {
  const { js } = cargarApp(); js(VUELO);
  js('visVigilar(); visVigilar()');
  assert.equal(js('dichos.length'), 1);
  assert.match(js('dichos[0]'), /Nevado del (Ruiz|Tolima), por la derecha/);
  js("vis = { sol: {}, lugares: {}, n: 0, ultimo: 0 }; dichos = []; lastState.zulu_time = 5 * 3600; visVigilar(); lastState.zulu_time = 17 * 3600; lastState.alt = 7000; visVigilar()");
  assert.equal(js('dichos.length'), 0);
});

test('el atardecer se avisa antes, una vez y de qué lado', () => {
  const { js } = cargarApp(); js(VUELO + 'lastState.lat = -2; lastState.lon = -88;');
  js('for (let t = 21 * 3600; t < 25.5 * 3600; t += 60) { lastState.zulu_time = t % 86400; lastState.zulu_dia = t < 86400 ? 357 : 358; const n = dichos.length; visVigilar(); if (dichos.length > n) var cuando = t; }');
  assert.equal(js('dichos.length'), 1);
  assert.match(js('dichos[0]'), /atardecer, por la izquierda/);
  const h = js('visSol(cuando % 86400, 357, -2, -88).alt + visHundido(30000)');
  assert.ok(h > 4 && h < 8, String(h));
});

test('cada aerolínea trae su color y sin saber cuál no hay tema', () => {
  const { js } = cargarApp();
  js("AERO_LOGOS = { lufthansa: '/static/logos/LH.png' }; AERO_COLORES = { LH: ['#905c0e', '#f0a030'] };");
  assert.equal(js("aeroColor('lufthansa', 'Lufthansa')[1]"), '#f0a030');
  assert.equal(js("aeroColor('avianca', 'Avianca')[0]"), '#d4002a');
  assert.equal(js("aeroColor('nadie', 'Nadie')"), null);
});

test('LATAM y JetSMART llevan el logo claro sobre el vidrio y el normal en el papel', () => {
  const { js } = cargarApp();
  js("AERO_LOGOS = { latam: '/static/logos/LA.png', avianca: '/static/logos/AV.png' };");
  assert.match(js("aeroLogo('latam', 'LATAM')"), /logos\/luz\/LA\.png/);
  assert.match(js("aeroLogo('latam', 'LATAM', true, true)"), /logos\/LA\.png/);
  assert.match(js("aeroLogo('avianca', 'Avianca')"), /logos\/AV\.png/);
});
