// Pasajeros (static/js/pasajeros.js): panel de humor, puntaje y reseña.
'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const { cargarApp } = require('./entorno');

const app = cargarApp();
const js = app.js;

test('paxEstrellas y paxColor', () => {
  assert.equal(js('paxEstrellas(3)'), '★★★☆☆');
  assert.equal(js('paxColor(90)'), '#4ade80');
  assert.equal(js('paxColor(10)'), '#ef4444');
});

test('panel en vuelo: humor, puntaje, modo Auto con el efectivo y comentarios', () => {
  app.ctx.__p = { humor: 62, estado: 'Tranquilos', nervios: true, puntaje: 92, nota: 'A', modo: 'auto',
    modo_efectivo: 'estandar', sin_pasajeros: false, resena: null,
    todos: [{ texto: '¡Allá vamos!', tono: 'bien' }, { texto: 'Uy, esa curva', tono: 'mal' }] };
  const h = js('paxHtml(__p)');
  assert.match(h, /Tranquilos · nerviosos/);
  assert.match(h, /92 · A/);
  assert.match(h, /Auto \(Estándar\)/);
  assert.ok(h.indexOf('Uy, esa curva') < h.indexOf('¡Allá vamos!'));   // lo último arriba
});

test('reseña al final con motivos', () => {
  app.ctx.__p = { humor: 70, estado: 'Tranquilos', puntaje: 75, nota: 'C', modo: 'chill', modo_efectivo: 'chill',
    resena: { estrellas: 3, nota: 'C', puntaje: 75, texto: 'Un vuelo normal.', motivos: [
      { motivo: 'Aterrizaje duro (-480 ft/min)', puntos: -20 }, { motivo: 'Llegada a tiempo', puntos: 5 }] },
    todos: [] };
  const h = js('paxHtml(__p)');
  assert.match(h, /★★★☆☆/);
  assert.match(h, /Aterrizaje duro \(-480 ft\/min\)/);
  assert.match(h, /\+5/);
});

test('vuelo de carga', () => {
  app.ctx.__p = { humor: 75, puntaje: 100, nota: 'S', modo: 'auto', modo_efectivo: 'estandar', sin_pasajeros: true, todos: [] };
  assert.match(js('paxHtml(__p)'), /no hay pasajeros/);
});

test('pines en el mapa: interruptor apagado por defecto en la pestaña', () => {
  app.ctx.__p = { humor: 70, estado: 'Tranquilos', puntaje: 90, nota: 'A', modo: 'chill', modo_efectivo: 'chill', resena: null, todos: [] };
  const h = js('paxHtml(__p)');
  assert.ok(h.includes('Pines en el mapa') && h.includes('data-pax-pines') && !h.includes('cab-toggle on'));
  js('aeroPines = true');
  assert.ok(js('paxHtml(__p)').includes('cab-toggle on'));
  js('aeroPines = false');
  js('aeroPin("bien", "hola")');      // apagado: no hace nada (ni rompe sin mapa)
  assert.equal(js('aeroMarcas.length'), 0);
});

test('mapa de asientos: colores, libres, el que habla y el tocado', () => {
  app.ctx.__p = { humor: 60, estado: 'Tranquilos', puntaje: 90, nota: 'A', modo: 'auto', modo_efectivo: 'estandar', resena: null,
    filas: 2, letras: 'ABCDEF', asientos: { '1A': -15, '1C': 10, '2F': 0 },
    todos: [{ texto: 'Qué curva', tono: 'mal', asiento: '1A' }] };
  const h = js('paxHtmlAsientos(__p, "1A")');
  assert.equal((h.match(/pax-libre/g) || []).length, 9);
  assert.ok(h.includes('data-asiento="1A"') && /class="pax-ocupado sel habla dijo"/.test(h));
  assert.ok(h.includes('3 pasajeros') === false && h.includes('<b>1A</b> · Inquieto · de los nerviosos · «Qué curva»'));
  assert.ok(js('paxHtmlAsientos(__p, null)').includes('3 pasajeros a bordo de 12'));
  assert.equal(js('paxHtmlAsientos({ sin_pasajeros: true, asientos: {} })'), '');
  assert.ok(js('paxHtml(__p)').includes('<span class="pax-quien">1A</span>'));
});

test('nombres: corto en los comentarios y completo al tocar el asiento', () => {
  assert.equal(js('paxCorto("María José Gómez")'), 'María G.');
  app.ctx.__p = { humor: 70, estado: 'Tranquilos', puntaje: 90, nota: 'A', modo: 'auto', modo_efectivo: 'estandar', resena: null,
    filas: 1, letras: 'ABCDEF', asientos: { '1A': 0 }, nombres: { '1A': 'Laura Ríos' },
    todos: [{ texto: 'Bien', tono: 'bien', asiento: '1A', nombre: 'Laura Ríos' }] };
  assert.ok(js('paxHtml(__p)').includes('Laura R. · 1A'));
  assert.ok(js('paxHtmlAsientos(__p, "1A")').includes('<b>Laura Ríos</b> · 1A'));
});

test('dilema pendiente arriba de todo, con un botón por opción', () => {
  app.ctx.__p = { humor: 70, estado: 'Tranquilos', puntaje: 90, nota: 'A', modo: 'auto', modo_efectivo: 'estandar', resena: null, todos: [],
    dilema: { id: 3, texto: 'Hoy cumple <años>', quedan_s: 250, opciones: [{ id: 'si', texto: 'Saludarla' }, { id: 'no', texto: 'Mejor no' }] } };
  const h = js('paxHtml(__p)');
  assert.ok(h.indexOf('pax-dilema') < h.indexOf('pax-humor'));
  assert.ok(h.includes('data-dilema="3" data-op="si"') && h.includes('quedan 4 min') && !h.includes('<años>'));
  assert.equal(js('paxHtmlDilema(null)'), '');
});

test('vuelo de carga: manifiesto y estado de la carga', () => {
  app.ctx.__p = { humor: 75, estado: 'Tranquilos', puntaje: 82, nota: 'B', modo: 'auto', modo_efectivo: 'estandar', resena: null, todos: [],
    sin_pasajeros: true, estado_carga: 'Bien, algún golpe', carga: { nombre: 'Flores frescas', kg: 15300, fragil: false, perecedero: true } };
  const h = js('paxHtml(__p)');
  assert.ok(h.includes('Flores frescas') && h.includes('15,3 t') && h.includes('perecedera') && h.includes('Bien, algún golpe'));
  assert.ok(!h.includes('pax-avion'));
});
