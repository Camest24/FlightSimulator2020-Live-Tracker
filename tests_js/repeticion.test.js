// Repetición del vuelo en la página (static/js/repeticion.js, cabina.js, ventanilla.js)
'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const { cargarApp } = require('./entorno');

const INFO = "{ activo: true, titulo: 'SKRG a SKBO', silla: '15A', t: 0, duracion: 180, vel: 1 }";
const BASE = "paxDatos = null; abrirDespacho = () => { __panel = true; }; cerrarDespacho = () => {}; aeroPestana = () => {}; showToast = () => {}; __panel = false;";
const espera = () => new Promise(r => setImmediate(() => setImmediate(() => setImmediate(r))));

test('«Cabina» parte la pantalla y se sienta en una silla del avión grabado, aunque ahora no haya pasajeros', async () => {
  const { js } = cargarApp(); js(BASE);
  js(`par.silla = '82A'; fetch = () => Promise.resolve({ json: () => Promise.resolve({ ok: true, info: ${INFO} }) }); repIniciar('x', true)`);
  await espera();
  assert.equal(js('par.modo'), 'partida'); assert.equal(js('ven.silla'), '15A');
  js('repSalir()');
  assert.equal(js('ven'), null, 'la cabina grabada no queda abierta'); assert.equal(js('par.silla'), '82A', 'vuelve tu silla');
  assert.equal(js('__panel'), false); assert.equal(js('repEstado'), null);
});

test('al abrir una repetición se cierra la cabina del vuelo de ahora', async () => {
  const { js } = cargarApp(); js(BASE);
  js(`paxDatos = { asientos: { '3A': 1 }, humor: 70 }; paxPlanoPara = () => ({ familia: 'narrowbody', zonas: [] }); venAbrir('3A'); par.modo = 'cabina'; __m = ven.marco;`);
  js(`fetch = () => Promise.resolve({ json: () => Promise.resolve({ ok: true, info: ${INFO} }) }); repIniciar('x', false)`);
  await espera();
  assert.equal(js('ven'), null);
  js('repCabina()'); assert.equal(js('ven.silla'), '15A'); assert.equal(js('par.modo'), 'partida');
});

test('los anuncios grabados suenan, y al salir no se repiten los del vuelo de ahora', async () => {
  const { js } = cargarApp();
  js(`__cola = []; cabEncolar = (c, n) => { n.forEach(a => __cola.push(a.id)); return []; }; cabCeder = cabSiguiente = cabCallar = () => {};
    __da = d => { fetch = () => Promise.resolve({ ok: true, json: () => Promise.resolve(d) }); cabPedir(); }; cabUltimoId = 37;`);
  js(`__da({ repeticion: true, ultimo_id: 900001, anuncios: [{ id: 900001, texto: 'a' }] })`); await espera();
  assert.equal(js('JSON.stringify(__cola)'), '[900001]');
  js(`__da({ repeticion: true, ultimo_id: 900001, anuncios: [{ id: 900001, texto: 'a' }] })`); await espera();
  assert.equal(js('__cola.length'), 1, 'una sola vez');
  js(`__da({ ultimo_id: 37, anuncios: [{ id: 36, texto: 'b' }, { id: 37, texto: 'c' }] })`); await espera();
  assert.equal(js('__cola.length'), 1); assert.equal(js('cabUltimoId'), 37);
});
