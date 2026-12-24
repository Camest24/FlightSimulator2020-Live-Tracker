// Pasaporte (static/js/pasaporte.js): sellos, globo y sello nuevo en la Llegada.
'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const { cargarApp } = require('./entorno');

const SELLO = { icao: 'SKBO', ciudad: 'Bogotá', pais: 'CO', continente: 'SA', lat: 4.7, lon: -74.1, primera: 1797000000, veces: 2, mejor_fpm: -120.4, duro: false };
const datos = (...s) => ({ sellos: s, paises: 1, continentes: 1, nuevo: null });

test('panel: cifras, países y sellos; los textos van escapados', () => {
  const app = cargarApp();
  app.ctx.__d = datos(SELLO, Object.assign({}, SELLO, { icao: 'ZZZZ', ciudad: '<b>x</b>', pais: null, duro: true, veces: 1 }));
  const h = app.js('pasHtml(__d)');
  assert.match(h, /Bogotá/); assert.match(h, /Colombia 1/); assert.match(h, /-120 ft\/min/); assert.match(h, /2 veces/);
  assert.match(h, /Aterrizaje duro/);
  assert.ok(!h.includes('<b>x</b>'));
  app.js("pasFiltro = 'CO'");
  assert.ok(!app.js('pasHtmlHoja(__d)').includes('ZZZZ'));
});

test('sin sellos, sin datos y con error', () => {
  const app = cargarApp();
  app.ctx.__d = datos();
  assert.match(app.js('pasHtml(__d)'), /en blanco/);
  assert.match(app.js("pasHtml(null, 'Sin red')"), /Sin red/);
});

test('la proyección pone el centro en el centro y esconde el otro lado', () => {
  const { js } = cargarApp();
  const c = js('pasProyectar(-74, 4, {lon:-74, lat:4})');
  assert.ok(Math.abs(c[0]) < 1e-9 && Math.abs(c[1]) < 1e-9 && c[2]);
  assert.equal(js('pasProyectar(106, -4, {lon:-74, lat:4})[2]'), false);
  assert.ok(js('pasProyectar(-60, 4, {lon:-74, lat:4})[0]') > 0 && js('pasProyectar(-74, 20, {lon:-74, lat:4})[1]') < 0);
});

test('lee el TopoJSON, con arcos al revés', () => {
  const app = cargarApp();
  app.ctx.__t = { transform: { scale: [1, 1], translate: [10, 20] }, arcs: [[[0, 0], [1, 0], [0, 1]], [[0, 0], [0, 1], [1, 0]]],
    objects: { countries: { geometries: [{ type: 'Polygon', id: '170', arcs: [[0, -2]] }, { type: 'Polygon', id: '999', arcs: [[0, -2]] }] } } };
  app.js('var m = pasLeerMundo(__t)');
  assert.equal(app.js('m[0].iso'), 'CO');
  assert.equal(app.js('m[1].iso'), null);
  assert.equal(app.js('JSON.stringify(m[0].anillos[0])'), '[[10,20],[11,20],[11,21],[10,21],[10,20]]');
});

test('sello nuevo: avisa y sale en la Llegada; si falla no cambia nada', async () => {
  const app = cargarApp();
  app.js('var avisos = []; aeroAviso = (t, x) => avisos.push(t + ": " + x)');
  app.setFetch(() => Promise.resolve({ ok: true, json: () => Promise.resolve(Object.assign(datos(SELLO), { nuevo: { icao: 'SKBO', ciudad: 'Bogotá', pais: 'CO', pais_nuevo: true } })) }));
  await app.js('pasRevisar()');
  assert.equal(app.js('avisos[0]'), 'Sello nuevo: Bogotá · primer sello de Colombia');
  assert.match(app.js('pasHtmlNuevo()'), /Primera vez que aterrizas en Colombia/);
  app.setFetch(() => Promise.resolve({ ok: false }));
  await app.js('pasRevisar()');
  assert.equal(app.js('pasDatos.sellos.length'), 1);
});

const CUADRO = (a, b, c, d) => [[a, b], [c, b], [c, d], [a, d], [a, b]];
function conMundo() {
  const app = cargarApp();
  app.ctx.__d = datos(SELLO, Object.assign({}, SELLO, { icao: 'SKSP', ciudad: 'San Andrés', lat: 12.6, lon: -81.7 }));
  app.ctx.__a = [CUADRO(-79, -4, -67, 12)]; app.ctx.__b = [CUADRO(-66, -30, -40, 4)];
  app.js("pasDatos = __d; pasMundo = [{iso:'CO', anillos:__a, cajas:__a.map(pasCaja)}, {iso:'BR', anillos:__b, cajas:__b.map(pasCaja)}]; pasGiro = {lon:-72, lat:4, z:1}");
  app.js('var elegido = []; pasElegir = i => { elegido.push(i); pasFiltro = i; }');
  return app;
}

test('desproyectar deshace la proyección, también acercado', () => {
  const { js } = cargarApp();
  [[-74, 4], [-100, 40], [-20, -35]].forEach(([lon, lat]) => {
    const r = js(`(() => { const g = {lon:-60, lat:10}, q = pasProyectar(${lon}, ${lat}, g); return pasDesproyectar(q[0], q[1], g); })()`);
    assert.ok(Math.abs(r[0] - lon) < 1e-6 && Math.abs(r[1] - lat) < 1e-6);
  });
  assert.equal(js('pasDesproyectar(1.2, 0, {lon:0, lat:0})'), null);
});

test('tocar un país visitado lo elige; otro país o el mar lo sueltan', () => {
  const app = conMundo();
  app.js('pasToque(0, 0, 150)');
  assert.equal(app.js('elegido.join()'), 'CO');
  app.js('var q = pasProyectar(-50, -10, pasGiro); pasToque(q[0] * 150, q[1] * 150, 150)');
  assert.equal(app.js('elegido.length === 2 && elegido[1] === null'), true);
  app.js('pasToque(0, -140, 150)');               // sin nada elegido no hace nada
  assert.equal(app.js('elegido.length'), 2);
  // La isla no está en el contorno: vale tocar cerca de su aeropuerto
  app.js('q = pasProyectar(-81.7, 12.6, pasGiro); pasToque(q[0] * 150 + 6, q[1] * 150, 150)');
  assert.equal(app.js('elegido[2]'), 'CO');
});

test('el encuadre deja todos los aeropuertos dentro, también cruzando el meridiano 180', () => {
  const app = conMundo();
  const dentro = "(() => { const e = pasEncuadre('CO'); return pasDatos.sellos.every(s => { const q = pasProyectar(s.lon, s.lat, e); return q[2] && Math.hypot(q[0], q[1]) * e.z < 0.95; }) && e.z; })()";
  assert.ok(app.js(dentro) > 2);
  app.js('pasDatos.sellos[0].lon = 179; pasDatos.sellos[1].lon = -178');
  assert.ok(app.js(dentro) > 2);
  assert.equal(app.js("pasEncuadre('FR')"), null);
});

test('el zoom tiene tope por los dos lados', () => {
  const app = conMundo();
  app.js('pasMover(0, 0, 100)'); assert.equal(app.js('pasGiro.z'), app.js('PAS_ZOOM_MAX'));
  app.js('pasMover(0, 0, 0.0001)'); assert.equal(app.js('pasGiro.z'), 1);
});
test('postal: solo dice lo que la foto sabe, y el botón va y vuelve', () => {
  const app = cargarApp();
  app.ctx.__f = { id: '7', lugar: 'San Andrés', aerolinea: 'Avianca', vuelo: 'AV 2667', origen: 'Cali', destino: 'San Andrés', asiento: '14A', alt: 21000, hora: 65000, t: 1798123765 };
  const t = app.js('postalTextos(__f)'); assert.equal(t.antes, 'Volando cerca de'); assert.equal(t.hora, '18:03'); assert.match(t.pie, /Avianca.*AV 2667.*Cali a San Andrés.*silla 14A.*21.000 pies/);
  const v = app.js("postalTextos({ id: '8', t: null })"); assert.equal(v.lugar, 'las nubes'); assert.equal(v.pie + v.hora + v.vuelo + v.ruta + v.fecha, '');
  app.js("fotLista = [__f]; fotAbierta = '7'"); assert.match(app.js('fotHtml()'), /data-fot="postal">Postal/);
  app.js("fotPostal = { id: '7', url: 'blob:x', b: {} }"); assert.match(app.js('fotHtml()'), /img src="blob:x"/); assert.match(app.js('fotHtml()'), /aria-pressed="true" data-fot="postal"/);
  app.js("fotPostal.url = ''; fotHacer('lista')"); assert.equal(app.js('fotPostal'), null);
});
