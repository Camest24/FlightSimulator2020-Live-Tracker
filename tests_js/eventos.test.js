// Eventos especiales en «¿Qué vuelas hoy?»: el formulario llega lleno y manda lo que cambies.
'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const { cargarApp } = require('./entorno');

const EVENTOS = { lista: [
  { clave: 'entrega', icono: '🏭', nombre: 'Entrega de avión', corto: 'De la fábrica a casa', detalle: 'Recoges un avión.', pasajeros: 0, carga_t: 1, vuelo: 900, desde: 'fabrica', hasta: 'base', nivel_ancho: 350 },
  { clave: 'inaugural', icono: '🎀', nombre: 'Inaugural', corto: 'La primera vez', detalle: 'Estreno.', pasajeros: 0.95, carga_t: 1.5, vuelo: 1, desde: 'aqui', hasta: '' }],
  fabricas: { A339: { icao: 'LFBO', nombre: 'Toulouse' }, B788: { icao: 'KCHS', nombre: 'Charleston' } }, bases: { avianca: 'SKBO' },
  asientos: { A339: 300, 'A339/avianca': 377, B788: 250 }, anchos: ['A339', 'B788'], preferido: { avianca: 'A339' } };
const datos = () => ({ flota: { existe: true, aerolineas: [{ slug: 'avianca', nombre: 'Avianca', red: true, tipos: [{ tipo: 'B788', nombre: '787-8' }, { tipo: 'A339', nombre: 'A330-900' }] }] },
  estado: {}, posicion_detectada: 'SKRG', eventos: EVENTOS });

function abrir() {
  const app = cargarApp();
  app.ctx.__d = datos();
  app.js("dspDatos = __d; dspTipoViaje = 'evento'; dspTipo = ''; dspAerolinea = 'avianca'; dspEvento = { clave: 'entrega', mio: {} }; dspPedir = (u, c) => { globalThis.__p = c; return Promise.resolve({ ok: true }); };");
  return app;
}

test('la entrega llega lista: del A330-900 en Toulouse a Bogotá, vacío y a FL350', () => {
  const { js } = abrir();
  const h = js('dspHtmlAntes(__d, null)');
  assert.ok(h.includes('data-tipo-viaje="evento"') && h.includes('data-evento="inaugural"'));
  assert.match(h, /data-ev="desde"[^>]*value="LFBO"/); assert.match(h, /data-ev="hasta"[^>]*value="SKBO"/); assert.match(h, /data-ev="nivel"[^>]*value="350"/);
  assert.match(h, /value="A339" selected/); assert.ok(h.includes('máx. 377') && h.includes('Toulouse'));
  js("dspAccion({ dataset: { acc: 'armar-evento' } })");
  assert.equal(js('JSON.stringify(__p)'), JSON.stringify({ aerolinea: 'avianca', tipo: 'A339', posicion: 'LFBO', destino: 'SKBO', tipo_viaje: 'evento',
    evento: { clave: 'entrega', pasajeros: '0', carga_t: '1', vuelo: '900', nivel: '350' } }));
});

test('manda lo que cambias, la coma vale, y otro evento empieza de cero', () => {
  const { js } = abrir();
  js("dspEvento.mio = { pax: '12', carga: '2,5', hasta: 'skrg', nivel: '' }; dspAccion({ dataset: { acc: 'armar-evento' } })");
  assert.equal(js('__p.evento.pasajeros + "|" + __p.evento.carga_t + "|" + __p.destino + "|" + __p.evento.nivel'), '12|2.5|SKRG|null');
  js("dspAccion({ dataset: { acc: 'evento', evento: 'inaugural' } })");
  const h = js('dspHtmlEvento(__d)');
  assert.match(h, /data-ev="desde"[^>]*value="SKRG"/); assert.match(h, /data-ev="hasta"[^>]*value=""/); assert.match(h, /data-ev="pax"[^>]*value="238"/);
  js("__p = null; dspAccion({ dataset: { acc: 'armar-evento' } })");
  assert.equal(js('__p'), null);          // sin destino no se pide nada
});

test('el tramo dice con qué va, y un avión vacío no dice 0 t', () => {
  const app = abrir();
  const T = { vuelo: 'AV 900', origen: 'LFBO', destino: 'SKBO', std: 0, sta: 0, dist_nm: 4580, bloque_min: 610, estado: 'pendiente', pax_evento: 0, crucero_ft: 35000, escalones: [[3069, 37000], [1511, 39000]] };
  app.ctx.__d.estado = { tramo: 0, viaje: { aerolinea: 'avianca', aerolinea_nombre: 'Avianca', tipo_viaje: 'evento', evento_nombre: 'Entrega de avión', tramos: [{ ...T, carga: { nombre: 'Repuestos', kg: 1000 } }] } };
  assert.match(app.js('dspHtmlAntes(__d)'), /Repuestos · 1 t · Crucero FL350 → 370 → 390/);
  assert.ok(app.js('dspHtmlAntes(__d)').includes('Entrega de avión · Tramo 1 de 1'));
  assert.equal(app.js("dspTxtCarga({ nombre: 'Avión vacío', kg: 0 }, ' · ')"), 'Avión vacío');
  assert.ok(app.js("paxHtmlCarga({ carga: { nombre: 'Avión vacío', kg: 0 } })").includes('Solo va la tripulación'));
  assert.equal(app.js("cabQuienDice({ quien: 'copiloto' })"), 'Copiloto');
});
