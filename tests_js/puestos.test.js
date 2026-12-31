// Pantalla Cabina del modo aerolínea (static/js/puestos.js)
'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const { cargarApp } = require('./entorno');

const P = `paxDatos = { cabina: 'A320', humor: 70, estado: 'Contentos', zonas: [{ filas: 1, letras: 'AC_DF', clase: 'j' }, { filas: 3, letras: 'ABC_DEF', clase: 'y' }],
  asientos: { '1A': 0, '2A': 5, '3C': -40, '3F': 0, '4B': 2, '10A': 0 }, nombres: { '2A': 'Ana <i>' }, perfiles: {}, todos: [{ asiento: '3F', texto: 'Qué vista' }], recurrentes: { '4B': {} } };
  paxPlanoPara = () => ({ familia: 'narrowbody', alas: { desde_fila: 3, hasta_fila: 4 } }); par.silla = null; paxAsiento = null;`;
const listas = js => JSON.parse(js('JSON.stringify(pstListas(paxDatos))'));

test('los filtros dejan a los que son, y el que no deja a nadie no se ofrece', () => {
  const { js } = cargarApp(); js(P);
  const l = listas(js);
  assert.deepEqual(l.todos, ['1A', '2A', '3C', '3F', '4B', '10A'], 'por fila, no por letra: la 10 va después de la 4');
  assert.deepEqual(l.ventana, ['1A', '2A', '3F']); assert.deepEqual(l.ala, ['3F']); assert.deepEqual(l.pasillo, ['3C']);
  assert.deepEqual(l.ejecutiva, ['1A']); assert.deepEqual(l.molestos, ['3C']); assert.deepEqual(l.hablaron, ['3F']); assert.deepEqual(l.conocidos, ['4B']);
  js('paxDatos.todos = []; paxDatos.recurrentes = {}');
  assert.ok(!/hablaron|conocidos/.test(js('pstHtmlFiltros(pstListas(paxDatos))')));
});

test('siempre hay alguien escogido, y si se fue pasa a otro', () => {
  const { js } = cargarApp(); js(P);
  assert.ok(js('!!paxDatos.asientos[pstElegido(paxDatos)]'));
  js(`par.silla = '3F'`); assert.equal(js('pstElegido(paxDatos)'), '3F');
  js(`paxAsiento = '4B'`); assert.equal(js('pstElegido(paxDatos)'), '4B', 'lo que tocaste manda sobre la última silla');
  js(`delete paxDatos.asientos['4B']`); assert.equal(js('pstElegido(paxDatos)'), '3F');
});

test('escoger a alguien nunca quita el total ni la lista', () => {
  const { js } = cargarApp(); js(P + `
    const __q = {}; const __caja = c => (__q[c] = __q[c] || { innerHTML: '', querySelector: () => null });
    __cont = { innerHTML: '', querySelector: c => __caja(c) }; const __g = document.getElementById; document.getElementById = id => (id === 'aero-p-cabina' ? __cont : __g.call(document, id));
    globalThis.__caja = __caja; aeroAbierto = () => true; dspPestana = 'cabina'; venInterior = () => {}; pstCentrar = () => {};`);
  js(`pstPintar(); pstElegir('3C')`);
  assert.match(js(`__caja('.pst-total').innerHTML`), /<b>6<\/b> de 22 a bordo/);
  assert.equal((js(`__caja('.pst-lista').innerHTML`).match(/pst-fila/g) || []).length, 6);
  assert.match(js(`__caja('.pst-ficha').innerHTML`), /data-ven="3C">Entrar al avión<small>en la 3C, pasillo/);
  assert.ok(js(`__caja('.pst-lista').innerHTML`).includes('Ana &lt;i&gt;'));
  // Con el dedo puesto no se rehace: se comería el toque
  js(`pstDedo = true; paxDatos.estado = 'Molestos'; pstPintar()`); assert.ok(!js(`__caja('.pst-total').innerHTML`).includes('Molestos'));
  js(`pstDedo = false; pstPintar()`); assert.ok(js(`__caja('.pst-total').innerHTML`).includes('Molestos'));
  js(`paxTocando = true; paxDatos.estado = 'Contentos'; pstPintar()`); assert.equal(js('paxPintarPendiente'), true);
});

test('sin pasajeros o en un avión sin vista lo dice, y no ofrece entrar', () => {
  const { js } = cargarApp(); js(P);
  js(`paxPlanoPara = () => ({ familia: 'avioneta' })`);
  assert.ok(!js(`pstHtmlFicha(paxDatos, '2A')`).includes('data-ven')); assert.match(js(`pstHtmlFicha(paxDatos, '2A')`), /no tiene vista por dentro/);
});

test('la tarjeta de cada momento trae el total, la lista y la entrada', () => {
  const { js } = cargarApp(); js(P);
  const h = js('paxHtmlCabinaSec(paxDatos)');
  assert.match(h, /<b>6<\/b> de 22 a bordo/); assert.match(h, /data-cabina="1"/); assert.match(h, /data-ven="[^"]+">Entrar al avión/);
  assert.equal((h.match(/<rect/g) || []).length, 22);
});
