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
  assert.ok(h.includes('LATAM') && h.includes('data-car="aceptar:2026-12-17-latam"') && /vence (hoy|mañana|en \d+ días)/.test(h));
  assert.ok(h.includes('✓ Horas de vuelo') && h.includes('9,5 / 8 h') && h.includes('1 / 3'));
  assert.ok(js(`carHtml(${d}, 'aceptar:2026-12-17-latam')`).includes('Toca otra vez'));
});

test('carrera: reputación con cada aerolínea', () => {
  const h = js(`carHtml({ activo: 'p1', perfiles: [{ id: 'p1', nombre: 'Camilo', aerolinea: null, empleos: [] }],
    carrera: { reputaciones: [{ slug: 'satena', nombre: 'Satena', valor: 82, vuelos: 4, palabra: 'Muy buena' }] } })`);
  assert.ok(h.includes('Reputación') && h.includes('Muy buena · 4 vuelos') && h.includes('width:82%'));
});

test('2026-12-21: carrera con una barra por requisito y ofertas con días para vencer', () => {
  app.ctx.__c = { siguiente: 'Bajo costo', en_empresa: 3, en_empresa_pide: 6, reputacion: 80, reputacion_pide: 55,
    requisitos: [{ texto: 'Horas de vuelo', pide: '40', tiene: 10, ok: false }, { texto: 'Raro', pide: 'algo', tiene: null, ok: false }],
    ofertas: [{ id: 'o1', aerolinea: 'latam', nombre: 'LATAM', nivel: 'Completo', vence: js('carIsoDentroDe(2)') }] };
  const h = js(`carHtmlCarrera(__c, { aerolinea: 'satena', aerolinea_nombre: 'Satena' }, null)`);
  assert.ok(h.includes('style="width:25%"'));   // 10 / 40
  assert.ok(h.includes('style="width:50%"'));   // 3 / 6
  assert.ok(h.includes('style="width:100%"'));  // reputación 80 / 55
  assert.ok(h.includes('style="width:0%"'));    // sin dato
  assert.ok(h.includes('vence en 2 días'));
  assert.equal(js(`carDiasPara(carIsoDentroDe(0))`), 0);
  assert.ok(js(`carHtmlCarrera({ ofertas: [{ id: 'o', nombre: 'X', vence: carIsoDentroDe(1) }] }, {}, null)`).includes('vence mañana'));
});

// ---- Una pantalla que se quedó con el piloto anterior (2026-12-24) ----
const espera = () => new Promise(r => setImmediate(r));
function conServidor(contesta) {
  const pedidos = [], avisos = [];
  const a = cargarApp({ fetch: (url, op) => { pedidos.push([url, op || {}]); const [st, d] = contesta(url, op || {}); return Promise.resolve({ ok: st < 400, status: st, json: () => Promise.resolve(d) }); } });
  a.ctx.__avisos = avisos;
  a.js(`aeroAviso = (t, x) => { __avisos.push([t, x]); }; dspDatos = { ok: true, perfil: { id: 'p1', nombre: 'Camilo' }, estado: { viaje: null }, flota: { existe: true, aerolineas: [] } }`);
  pedidos.length = 0;
  return { a, pedidos, avisos };
}
const deOtro = [409, { ok: false, codigo: 'otro_piloto', motivo: 'Ahora está Ana.' }];

test('cada orden del modo aerolínea dice con qué piloto está esta pantalla', async () => {
  const { a, pedidos } = conServidor(() => [200, { ok: false }]);
  a.js(`dspPedir('/api/despacho/cancelar', {}); bentoGuardarJornada(); bentoRestaurarSlot(1); bentoEliminarSlot(1); planEnviar({})`);
  await espera();
  const ordenes = pedidos.filter(([, o]) => o.method === 'POST');
  assert.equal(ordenes.length, 5);
  ordenes.forEach(([u, o]) => assert.equal(o.headers['X-Piloto'], 'p1', u));
});

test('si ahora está otro piloto, la pantalla se pone al día y lo dice', async () => {
  const { a, pedidos, avisos } = conServidor((u, o) => (o.method === 'POST' ? deOtro : [200, { ok: true, perfil: { id: 'p2', nombre: 'Ana' }, estado: { viaje: null }, flota: { existe: true, aerolineas: [] } }]));
  a.js(`dspPedir('/api/despacho/cancelar', {})`);
  for (let i = 0; i < 6; i++) await espera();
  assert.ok(pedidos.some(([u, o]) => u === '/api/despacho' && !o.method));
  assert.equal(a.js('dspDatos.perfil.id'), 'p2');
  assert.equal(a.js('dspUltimoError'), null);
  assert.deepEqual(avisos.map(x => x[1]), ['Ahora está Ana.']);
});

test('elegir, crear o borrar pilotos no depende de con cuál está la pantalla', () => {
  assert.equal(js(`carCabeceras('/api/perfiles/elegir', 'p1')['X-Piloto']`), undefined);
  assert.equal(js(`carCabeceras('/api/perfiles/borrar', 'p1')['X-Piloto']`), undefined);
  for (const u of ['/api/perfiles/renunciar', '/api/perfiles/borrar_empleo', '/api/carrera/aceptar', '/api/carrera/rechazar']) {
    assert.equal(js(`carCabeceras('${u}', 'p1')['X-Piloto']`), 'p1');
  }
});
