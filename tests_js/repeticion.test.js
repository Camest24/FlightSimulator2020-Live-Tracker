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

test('rebobinar abre el último vuelo un minuto antes de tocar, y el mismo botón lo cierra', async () => {
  const { js } = cargarApp(); js(BASE);
  js(`__p = []; fetch = (u, o) => { __p.push(JSON.parse(o.body)); return Promise.resolve({ json: () => Promise.resolve({ ok: true, info: { activo: true, silla: '15A', t: 0, duracion: 1200, t_aterrizaje: 1000, t_despegue: 20, vel: 1 } }) }); }; repRebobinar()`);
  await espera(); await espera();
  assert.equal(js('__p[0].id'), 'ultimo'); assert.equal(js('__p[1].valor'), 940);
  js('repRebobinar()'); await espera(); assert.equal(js('__p[2].accion'), 'salir'); assert.equal(js('repEstado'), null);
});

test('desde el suelo: la cámara queda al lado de la pista, del aterrizaje o del despegue según lo que se mira', () => {
  const { js } = cargarApp(); js(BASE);
  const info = "{ t_aterrizaje: 1000, t_despegue: 20, sitio_aterrizaje: [6, -75, 0], sitio_despegue: [7, -76, 90], t: ";
  for (let i = 0; i < js('REP_SITIOS.length'); i++) {
    const a = JSON.parse(js(`JSON.stringify(repLugar(${info}990 }, ${i}))`)), d = JSON.parse(js(`JSON.stringify(repLugar(${info}40 }, ${i}))`));
    assert.ok(Math.abs(a[1] - 6) < .02 && Math.abs(a[0] + 75) < .002, 'cerca de donde tocó'); assert.ok(Math.abs(a[0] + 75) * 111320 * Math.cos(6 * Math.PI / 180) > 35, 'nunca en plena pista');
    assert.ok(Math.abs(d[1] - 7) < .002, 'cerca de donde despegó');
  }
  assert.equal(js(`repLugar({ t: 5 }, 0)`), null);
});

test('la cámara que pusiste tú en el suelo no se cierra al abrir ni al salir de la repetición', async () => {
  const { js } = cargarApp(); js(BASE);
  js(`venCerrar = () => { __cerro = true; }; __cerro = false; ven = { suelo: true }; repSuelo = -1; repEstado = ${INFO}; repSalir()`);
  assert.equal(js('__cerro'), false); js(`repEstado = ${INFO}; repSuelo = 0; repSalir()`); assert.equal(js('__cerro'), true);
});
