// Transbordos en la vista de pasajero (static/vista/tramo.js): al cambiar de destino cambia todo lo que habla de él
'use strict';
const test = require('node:test'), assert = require('node:assert/strict');
const Tr = require('../static/vista/tramo.js');
const RG = [6.16, -75.42], BO = [4.70, -74.15], SP = [12.58, -81.71];
const cab = (n, o) => ({ vuelo_n: n, tipo: 'A20N', slug: 'avianca', ...o }), fol = (de, a, o) => ({ idioma: 'es', origen: { icao: de }, destino: a && { icao: a }, ...o });

test('SKRG-SKBO y después SKBO-SKSP: el tramo nuevo se arma entero', () => {
  const uno = { cabina: cab(3), folleto: fol('SKRG', 'SKBO') };
  assert.equal(Tr.cambio(uno, uno), '');
  assert.equal(Tr.cambio(uno, { cabina: cab(4), folleto: fol('SKBO', 'SKSP') }), 'todo');
  // En el transbordo la gente puede cambiar antes que el destino, o al revés: cada paso se nota
  assert.equal(Tr.cambio(uno, { cabina: cab(4), folleto: fol('SKRG', 'SKBO') }), 'todo');
  assert.equal(Tr.cambio(uno, { cabina: cab(3), folleto: fol('SKBO', 'SKSP') }), 'destino');
  assert.equal(Tr.cambio(uno, { cabina: cab(3, { tipo: 'B789' }), folleto: fol('SKRG', 'SKBO') }), 'todo');
  assert.equal(Tr.cambio(uno, { cabina: cab(3, { slug: 'latam' }), folleto: fol('SKRG', 'SKBO') }), 'todo');
});
test('un desvío, quedarse sin destino o conocer la matrícula no bajan a nadie del avión', () => {
  const uno = { cabina: cab(3), folleto: fol('SKRG', 'SKBO') };
  assert.equal(Tr.cambio(uno, { cabina: cab(3), folleto: fol('SKRG', 'SKCL') }), 'destino');
  assert.equal(Tr.cambio(uno, { cabina: cab(3), folleto: fol('SKRG', null) }), 'destino');
  assert.equal(Tr.cambio(uno, { cabina: cab(3), folleto: fol('SKRG', 'SKBO', { matricula: 'HK-5319' }) }), 'papel');
});
test('la ruta que quedó en el mapa del tramo anterior no manda', () => {
  const s = { destino: 'San Andrés', destino_pos: SP, origen_pos: BO, nm: 640, min: null, vuelo: 'AV 9' };
  const vieja = { ruta: [[5.5, -74.8], BO], nm: 3, min: 1, llega: '10:20', destino: 'SKBO' };
  assert.deepEqual(Tr.viaje(s, vieja), s);
  const buena = { ruta: [[8, -77], [12.6, -81.7]], nm: 655, min: 95, llega: '12:05', destino: 'SKSP' }, v = Tr.viaje(s, buena);
  assert.equal(v.min, 95); assert.equal(v.llega, '12:05'); assert.equal(v.destino, 'San Andrés'); assert.equal(v.ruta.length, 2);
  assert.equal(Tr.viaje({}, vieja).destino, 'SKBO');             // sin nada del servidor, sirve la del mapa
  assert.deepEqual(Tr.viaje(s, null), s); assert.deepEqual(Tr.viaje(null, null), {});
});

const espera = () => new Promise(r => setImmediate(r));
test('las fotos siguen al destino y las viejas nunca pisan a las nuevas', async () => {
  const sueltan = {}, D = Tr.fotos(i => new Promise(r => { sueltan[i] = r; }), () => { avisos++; }); let avisos = 0;
  assert.equal(D.poner('SKBO'), true); assert.equal(D.poner('SKBO'), false); D.poner('SKSP'); assert.deepEqual(D.fotos, []);
  sueltan.SKSP(['sp']); await espera(); assert.deepEqual(D.fotos, ['sp']);
  sueltan.SKBO(['bo']); await espera(); assert.deepEqual(D.fotos, ['sp']);      // llegó tarde
  const n = avisos; D.poner(null); assert.deepEqual(D.fotos, []); assert.equal(avisos, n + 1);      // sin destino se repinta sin foto
});
test('si la foto no llega se insiste, cada vez menos, y se para al cambiar de destino', async () => {
  const cola = [], pedidas = []; let sale = false;
  const D = Tr.fotos(async i => { pedidas.push(i); if (!sale) { if (pedidas.length % 2) throw Error('429'); return []; } return ['f']; }, () => {}, (f, ms) => cola.push([f, ms]));
  D.poner('SKCL'); await espera(); assert.equal(cola[0][1], 15000); cola[0][0](); await espera(); assert.equal(cola[1][1], 40000);
  D.poner('SKBO'); await espera(); const n = pedidas.length; cola[1][0](); await espera(); assert.equal(pedidas.length, n);      // el reintento de Cali ya no vale
  sale = true; cola[2][0](); await espera(); assert.deepEqual(D.fotos, ['f']); assert.equal(D.icao, 'SKBO');
  assert.ok(Tr.ESPERAS.every((e, i, l) => !i || e >= l[i - 1]));
});
