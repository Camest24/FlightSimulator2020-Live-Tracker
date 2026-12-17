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

test('carrera: empleador, renunciar con dos toques y la lista de pilotos', () => {
  const d = `{ activo: 'p1', perfiles: [
    { id: 'p1', nombre: 'Camilo', aerolinea: 'satena', aerolinea_nombre: 'Satena',
      empleos: [{ aerolinea: 'latam', nombre: 'LATAM', desde: '2026-12-01', hasta: '2026-12-10' },
                { aerolinea: 'satena', nombre: 'Satena', desde: '2026-12-10', hasta: null }] },
    { id: 'p2', nombre: 'Esteban', aerolinea: null, empleos: [] }] }`;
  const h = js(`carHtml(${d})`);
  assert.ok(/Piloto de <span class="aero-logo-gen grande" title="Satena">[^]*?Satena<\/span> desde el 10 dic 2026/.test(h));
  assert.ok(h.includes('LATAM') && h.includes('data-car="usar:p2"') && !h.includes('data-car="usar:p1"'));
  assert.ok(!h.includes('data-car="borrar:p1"'));             // el activo no se borra
  assert.ok(js(`carHtml(${d}, 'renunciar')`).includes('Toca otra vez'));
  assert.ok(js(`carHtml(${d}, 'borrar:p2')`).includes('¿Borrar?'));
  assert.ok(js(`carHtml(${d}, null, 'p2')`).includes('id="car-nombre"'));
  assert.ok(js(`carHtml(${d}, null, null, true)`).includes('id="car-nuevo"'));
});

test('formulario de viaje: el piloto contratado solo ve su aerolínea', () => {
  const h = js(`dspHtmlForm({ estado: {}, perfil: { nombre: 'Camilo', aerolinea: 'satena', aerolinea_nombre: 'Satena' },
    flota: { aerolineas: [{ slug: 'avianca', nombre: 'Avianca', red: true, tipos: [] },
                          { slug: 'satena', nombre: 'Satena', red: true, tipos: [] }] } })`);
  assert.ok(h.includes('value="satena"') && !h.includes('value="avianca"') && /piloto de <span class="aero-logo-gen" title="Satena">/.test(h));
});

test('carrera: ofertas con aceptar en dos toques y requisitos del siguiente nivel', () => {
  const d = `{ activo: 'p1', perfiles: [{ id: 'p1', nombre: 'Camilo', aerolinea: 'satena', aerolinea_nombre: 'Satena', empleos: [] }],
    carrera: { nivel: 'Regional', siguiente: 'Bajo costo', en_empresa: 1, en_empresa_pide: 3,
      requisitos: [{ clave: 'horas', texto: 'Horas de vuelo', pide: '8 h', tiene: 9.5, ok: true }],
      ofertas: [{ id: '2026-12-17-latam', nombre: 'LATAM', nivel: 'Línea completa', vence: '2026-12-20' }] } }`;
  const h = js(`carHtml(${d})`);
  assert.ok(h.includes('LATAM') && h.includes('data-car="aceptar:2026-12-17-latam"') && h.includes('20 dic 2026'));
  assert.ok(h.includes('✓ Horas de vuelo') && h.includes('9,5 / 8 h') && h.includes('1 / 3'));
  assert.ok(js(`carHtml(${d}, 'aceptar:2026-12-17-latam')`).includes('Toca otra vez'));
});

test('carrera: reputación con cada aerolínea', () => {
  const h = js(`carHtml({ activo: 'p1', perfiles: [{ id: 'p1', nombre: 'Camilo', aerolinea: null, empleos: [] }],
    carrera: { reputaciones: [{ slug: 'satena', nombre: 'Satena', valor: 82, vuelos: 4, palabra: 'Muy buena' }] } })`);
  assert.ok(h.includes('Reputación') && h.includes('Muy buena · 4 vuelos') && h.includes('width:82%'));
});
