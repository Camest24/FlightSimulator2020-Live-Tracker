// Selector de perfiles a la entrada (static/js/perfiles.js): perfHtml es pura.
'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const { cargarApp } = require('./entorno');

const app = cargarApp();
const js = app.js;

test('muestra cada piloto con foto o inicial, y el botón de agregar', () => {
  const h = js(`perfHtml({ perfiles: [
    { id: 'p1', nombre: 'Camilo', con_foto: false },
    { id: 'p2', nombre: 'Esteban', con_foto: true, aerolinea_nombre: 'Satena' }] })`);
  assert.ok(h.includes('data-pf="p1"') && h.includes('>C<'));
  assert.ok(h.includes('/api/perfiles/avatar/p2') && h.includes('Satena'));
  assert.ok(h.includes('data-pf="+"'));
  assert.ok(!h.includes('pf-input'));
  assert.ok(js(`perfHtml({ perfiles: [] }, true)`).includes('pf-input'));
});

test('escapa los nombres', () => {
  assert.ok(!js(`perfHtml({ perfiles: [{ id: 'x', nombre: '<b>' }] })`).includes('<b>'));
});
