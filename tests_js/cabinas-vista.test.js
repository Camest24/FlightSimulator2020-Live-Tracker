// Qué cabina le toca a cada avión en la vista de pasajero (static/vista/index.html).
'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const html = fs.readFileSync(path.join(__dirname, '../static/vista/index.html'), 'utf8');

test('cada tipo de avión abre su propia cabina', () => {
  const regla = /E\.avion = (\/\^AT.*?: 'a320');/.exec(html);
  assert.ok(regla, 'no está la regla que escoge la cabina');
  const cual = new Function('t', 'CAB', 'return ' + regla[1]);
  const casos = { AT45: 'atr', AT76: 'atr', B744: '747', B748: '747', A332: 'a330', A333: 'a330', A339: 'a330', A343: 'a330', B788: '787', B78X: '787', A20N: 'a320', B738: 'a320', E175: 'a320', '': 'a320' };
  for (const [t, c] of Object.entries(casos)) assert.equal(cual(t, { pasillos: /^(B7[478]|A3[34])/.test(t) && t !== 'B738' ? 2 : 1 }), c, t);
});

test('las cabinas de la regla existen en la tabla', () => {
  const tabla = html.slice(html.indexOf('AVIONES = {'));
  for (const c of ['a320', '787', 'a330', '747', 'atr']) assert.ok(new RegExp('[\\s{,]' + c + ':\\s*\\{').test(tabla.slice(0, 9000)), c);
});

test('en el código de las paredes no queda un «menos menos» por medidas negativas', () => {
  // El ATR es más angosto que el A320: su medida DX es negativa y `x--0.575` no compila en la tarjeta gráfica
  assert.ok(!/abs\(vP\.x\)-(\$\{DX|' \+ DX)/.test(html));
});
