const test = require('node:test');
const assert = require('node:assert/strict');
const Asientos = require('../static/vista/asientos.js');

test('resuelve las 4 bases combinables según aerolínea, avión y clase', () => {
  assert.equal(Asientos.resolverBase({ bajoCosto: true, ifeTipo: 'ninguno' }, { ancho: false }), 'bajo_costo');
  assert.equal(Asientos.resolverBase({ bajoCosto: true, ifeTipo: 'soporte_movil' }, { ancho: false }), 'estandar');
  assert.equal(Asientos.resolverBase({ bajoCosto: true, ifeTipo: 'soporte_movil' }, { ancho: true }), 'largo_recorrido');
  assert.equal(Asientos.resolverBase({ bajoCosto: false, fina: true }, { ancho: false }), 'estandar');
  assert.equal(Asientos.resolverBase({ bajoCosto: false, fina: false }, { ancho: false }), 'largo_recorrido');
  assert.equal(Asientos.resolverBase({ bajoCosto: false, fina: true }, { ancho: true }), 'largo_recorrido');
  assert.equal(Asientos.resolverBase({ bajoCosto: false }, { clase: 'j' }), 'ejecutiva');
});

test('distingue cuero vs tela de forma real por aerolínea', () => {
  const av = Asientos.perfil({ material: 'cuero_sintetico', fina: true }, { slug: 'avianca', avion: 'a320' });
  assert.equal(av.material, 'cuero');
  assert.equal(av.esTela, false);
  assert.ok(av.shininess > 20);

  const ib = Asientos.perfil({ material: 'tela', fina: false }, { slug: 'iberia', avion: 'a330', ancho: true });
  assert.equal(ib.material, 'tela');
  assert.equal(ib.esTela, true);
  assert.ok(ib.shininess < 15);
  assert.equal(ib.base, 'largo_recorrido');
  assert.equal(ib.aletas, 1);

  const af = Asientos.perfil({}, { slug: 'air_france', avion: '787', ancho: true });
  assert.equal(af.esTela, true);
  assert.equal(af.desgaste, 0);
});

test('bajo costo quita pantalla, USB, paño y aletas', () => {
  const js = Asientos.perfil({ bajoCosto: true, fina: true }, { slug: 'jetsmart', avion: 'a320' });
  assert.equal(js.base, 'bajo_costo');
  assert.equal(js.pantalla, false);
  assert.equal(js.usb, false);
  assert.equal(js.pano, false);
  assert.equal(js.aletas, 0);
  assert.ok(js.acolchado < 0.85);
});

test('desgaste en 3 niveles (nuevo=0, usado=1, viejo=2) y override por parámetro', () => {
  assert.equal(Asientos.resolverDesgaste('avianca', { avion: '787' }), 0);
  assert.equal(Asientos.resolverDesgaste('avianca', { avion: 'a320' }), 1);
  assert.equal(Asientos.resolverDesgaste('aces', { avion: 'a320' }), 2);
  assert.equal(Asientos.resolverDesgaste('avianca', { avion: '787', forzado: '2' }), 2);
  assert.equal(Asientos.resolverDesgaste('aces', { avion: 'a320', forzado: '0' }), 0);
  assert.equal(Asientos.resolverDesgaste('avianca', { avion: 'a320', forzado: '99' }), 2);
});

test('variación determinista de tarjetas y revistas evita clones entre sillas', () => {
  const a1 = Asientos.variarPapel(1400, 0);
  const a2 = Asientos.variarPapel(1401, 0);
  const b1 = Asientos.variarPapel(1400, 1);
  assert.deepEqual(a1, Asientos.variarPapel(1400, 0));
  assert.notEqual(a1.rz, a2.rz);
  assert.notEqual(a1.dx, b1.dx);
  assert.ok(Math.abs(a1.dx) <= 0.015 && Math.abs(a1.dy) <= 0.012 && Math.abs(a1.rz) <= 0.08);
});
