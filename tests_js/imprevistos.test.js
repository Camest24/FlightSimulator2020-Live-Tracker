// El día se complica: tarjeta de Operaciones, respuesta y aviso.
'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const { cargarApp } = require('./entorno');

const P = { clave: 'conexion', viaje: 'ab', tramo: 1, titulo: '9 pasajeros <b>x</b>', texto: 'Sales 20 min después.', si: 'Esperarlos', no: 'Salir a tiempo' };

test('la tarjeta sale en Antes de salir y en la Llegada, con las dos respuestas', () => {
  const app = cargarApp();
  app.ctx.__d = { imprevisto: P };
  const h = app.js('dspHtmlImprevisto(__d)');
  assert.match(h, /Esperarlos/); assert.match(h, /Salir a tiempo/); assert.ok(!h.includes('<b>x</b>'));
  assert.equal(app.js('dspHtmlImprevisto({})'), '');
  assert.match(app.js("dspDatos = __d; paxHtmlLlegada({ sin_pasajeros: true, puntaje: 100, humor: 70 }, {})"), /Esperarlos/);
});

test('el relevo del copiloto se avisa sin botones, y convive con una propuesta', () => {
  const app = cargarApp();
  app.ctx.__d = { relevo: { sale: 'Mónica <i>', entra: 'Jorge Fajardo' } };
  const h = app.js('dspHtmlImprevisto(__d)');
  assert.match(h, /Sigues con Jorge Fajardo/); assert.ok(!h.includes('<i>') && !h.includes('<button'));
  app.ctx.__d.imprevisto = P;
  assert.match(app.js('dspHtmlImprevisto(__d)'), /Cambio de copiloto[^]*Esperarlos/);
});

test('responde lo que se tocó y avisa una sola vez', () => {
  const app = cargarApp();
  app.ctx.__d = { imprevisto: P };
  app.js('var pedidos = [], avisos = []; dspPedir = (u, c) => { pedidos.push(u + JSON.stringify(c)); return Promise.resolve(); }; aeroAviso = t => avisos.push(t)');
  app.js("dspAccion({ dataset: { acc: 'imprevisto', si: '0' } }); dspAccion({ dataset: { acc: 'imprevisto', si: '1' } })");
  assert.equal(app.js('pedidos.join()'), '/api/despacho/imprevisto{"acepta":false},/api/despacho/imprevisto{"acepta":true}');
  app.js('dspAvisarImprevisto(__d); dspAvisarImprevisto(__d); dspAvisarImprevisto({})');
  assert.equal(app.js('avisos.length'), 1);
});
