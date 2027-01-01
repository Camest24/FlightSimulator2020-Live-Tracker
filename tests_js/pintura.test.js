// La pintura de las sillas (static/vista/pintura.js): qué patrón le toca a cada aerolínea y que el dibujo caiga donde va
const test = require('node:test'), assert = require('node:assert'), P = require('../static/vista/pintura.js');

test('las que se miraron en fotos tienen su dibujo; las demás salen de sus colores', () => {
  assert.equal(P.patron({}, 'avianca').tipo, 'avianca'); assert.equal(P.patron({}, 'ryanair').silla.espalda, '#f0be1c'); assert.equal(P.patron({}, 'southwest_airlines').tipo, 'cojin');
  const w = P.patron({ borde: '#5c2d91', marca: '#5c2d91', bajoCosto: true, costura: [0, .7, .66] }, 'wingo'); assert.deepEqual([w.tipo, w.color, w.cuerpo], ['banda', '#5c2d91', 'barras']);
  assert.equal(P.patron({ borde: '#004b93', cabeceraTipo: 'antimacassar_tela' }, 'conviasa').tipo, 'pano');
  assert.equal(P.patron({ borde: '#123456', material: 'tela' }, 'otra').color, '#ece8df');
});
test('cada zona de la imagen queda en su lugar, sin montarse', () => {
  assert.deepEqual(P.enEsp(0, P.ESP.y1), [256, 0]); assert.deepEqual(P.enFrente(0, P.ESP.y0), [P.FRENTE + 256, P.H]);
  assert.equal(P.enMesa(-P.MESA.x, 0)[0], P.CORTE); assert.equal(P.enMesa(P.MESA.x, 0)[0], P.FRENTE); assert.equal(P.enMesa(0, 0)[1], P.ALTO);
  for (const k of [0, 1]) { const [u, v] = P.enMuro(k)(0, P.MURO.y[k]); assert.equal(u, P.CORTE + 256 + k * 512); assert.equal(v, P.H); }
});
test('los letreros van en el idioma de la aerolínea y en inglés', () => {
  assert.match(P.avisos('es')[0].join(' '), /cinturón.*Fasten/); assert.equal(P.avisos('ja')[0][0], 'Fasten seat belt');
});
test('cada patrón de fotos es de una aerolínea que existe y trae todos sus colores bien escritos', () => {
  const D = require('../static/vista/datos/aerolineas_3d_plus.json');
  for (const [slug, p] of Object.entries(P.PATRONES)) { assert.ok(slug in D, slug); assert.ok(['avianca', 'entera', 'cojin', 'lisa', 'pano'].includes(p.tipo), slug);
    for (const [k, v] of Object.entries({ ...p.silla, fina: undefined, ...(p.color && { color: p.color }) })) if (v !== undefined) assert.match(v, /^#[0-9a-f]{6}$/, slug + '.' + k);
    if (p.silla) assert.ok(p.silla.cuero && p.silla.cuero2, slug); }
});
