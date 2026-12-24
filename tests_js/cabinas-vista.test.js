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
  const cual = new Function('t', 'CAB', 'ARRIBA', 'return ' + regla[1]);
  const casos = { AT45: 'atr', AT76: 'atr', B744: '747', B748: '747', A332: 'a330', A333: 'a330', A339: 'a330', A343: 'a330', B788: '787', B78X: '787', A20N: 'a320', A03N: 'a320', B737: '737', B738: '737', B38M: '737', B77W: '777', E170: 'e170', E175: 'e170', E190: 'e170', E195: 'e170', '': 'a320' };
  for (const [t, c] of Object.entries(casos)) assert.equal(cual(t, { pasillos: /^(B7[478]|A3[34])/.test(t) && !/^B7[37]/.test(t) ? 2 : 1 }, false), c, t);
  assert.equal(cual('B748', { pasillos: 2 }, true), '747s');
});

test('las cabinas de la regla existen en la tabla', () => {
  const tabla = html.slice(html.indexOf('AVIONES = {'));
  for (const c of ['a320', '787', 'a330', '747', 'atr', '737', 'e170', '777']) assert.ok(new RegExp('[\\s{,]' + c + ':\\s*\\{').test(tabla.slice(0, 14000)), c);
});

test('en el código de las paredes no queda un «menos menos» por medidas negativas', () => {
  // El ATR es más angosto que el A320: su medida DX es negativa y `x--0.575` no compila en la tarjeta gráfica
  assert.ok(!/abs\(vP\.x\)-(\$\{DX|' \+ DX)/.test(html));
});
