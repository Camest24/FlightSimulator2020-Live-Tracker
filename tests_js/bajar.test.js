// «Bajar a»: el ritmo que recomienda la app es el mismo del piloto automático (server/piloto.py).
'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const { cargarApp } = require('./entorno');

test('recomienda llegar a la senda, más suave cerca del suelo', () => {
  const app = cargarApp(), r = (...a) => app.js('vsRecomendado(' + a.join(',') + ')');
  assert.equal(r(9950, 0, 33, 300).fpm, 1500);      // 9.000 pies en 30 millas a 5 por minuto
  assert.equal(r(1000, 0, 3, 140).fpm, 750);        // en la final, los 3 grados
  assert.equal(r(500, 0, 60, 300).fpm, 0);
  const alto = r(2900, 0, 5, 200);
  assert.equal(alto.fpm, 1500);      // el tope de ahí (1.200) y una cuarta parte más, porque no alcanza
  assert.equal(alto.tarde, true);
});

test('a la altura de llegada pero todavía bajando lejos de la pista: pide dejar de bajar', () => {
  const app = cargarApp();
  app.js("routeTarget = { icao: 'SKMD' }; destInfo = { icao: 'SKMD', elev_ft: 4900 }; __vnav = ''; pgFila = (r, id, k, v) => { if (id === 'pg-vnav') __vnav = v; }; lastState = { alt: 5470, max_alt: 18000, vs: -2455, ias: 258, gs: 288, on_ground: false }; updateVnav(31);");
  assert.match(app.js("__vnav"), /deja de bajar/);
  app.js("updateVnav(5);");
  assert.match(app.js("__vnav"), /altura de llegada/);
});

test('con aire caliente cuenta la altura de verdad, no la del altímetro', () => {
  const app = cargarApp();
  app.js("routeTarget = { icao: 'SKRG' }; destInfo = { icao: 'SKRG', elev_ft: 6978 }; lastGs = 434; cruceroManual = 26500; lastState = { alt: 26500, vs: 0, gs: 434, ias: 280, on_ground: false };");
  const antes = app.js('calcVnav(150).todDest');
  app.js('lastState.alt_real = 28400;');
  const ahora = app.js('calcVnav(150).todDest');
  assert.ok(Math.abs(ahora - antes - 1900 / 300) < .01, `${antes} -> ${ahora}`);
  app.js('lastState.alt_real = null;');
  assert.equal(app.js('calcVnav(150).todDest'), antes);
});

// Los mismos casos los corre tests/test_piloto.py contra el piloto automático: el menú y él no pueden decir cosas distintas
const CASOS = require('../tests/casos_bajada.json');
function delMenu(c) {
  const app = cargarApp();
  app.ctx.__c = c;
  app.js(`routeTarget = { icao: 'DEST', lat: 0, lon: 0 }; destInfo = { icao: 'DEST', elev_ft: __c.elev }; lastGs = __c.gs; lastNmLeft = __c.nm; cruceroManual = __c.crucero;
    perfilActivo = () => Object.assign({}, PERFILES.narrow, { margenTod: __c.margen });
    pilRuta = () => ({ crucero: __c.crucero, final: __c.final || 300, puntos: __c.puntos.map(p => Object.assign({ lat: -p.falta / 60 * 1.0, lon: 0 }, p)).concat([{ id: 'la pista', lat: 0, lon: 0, ft: null }]) });
    lastState = { alt: __c.alt, alt_real: __c.alt_real || null, qnh_mb: __c.qnh_mb, baro_mb: __c.baro_mb, max_alt: __c.crucero, gs: __c.gs, ias: 280, vs: __c.bajando ? -1500 : 0, on_ground: false };
    __filas = {}; pgFila = (r, id, k, v) => { __filas[id] = k + ' | ' + v; }; updateVnav(__c.nm); updateVs(__c.nm);`);
  return app.js('JSON.parse(JSON.stringify({ toca: calcVnav(__c.nm).tod == null, b: bajadaAhora(__c.nm), filas: __filas, tabla: ahoraTabla(perfilActivo(), __c.nm, [999], null).replace(/<[^>]+>/g, " "), cop: copGuia().vs_rec || null }))');
}
for (const c of CASOS) {
  test('la bajada del menú: ' + c.nombre, () => {
    const r = delMenu(c);
    assert.equal(r.toca, c.espera.toca);
    if (!r.toca) return;
    assert.ok(Math.abs(r.b.fpm - c.espera.fpm) <= 50, `${r.b.fpm} y se espera ${c.espera.fpm}`);
    assert.equal(r.b.por ? r.b.por.id : null, c.espera.por || null);
    assert.equal(r.b.estado, c.espera.estado);
    assert.deepEqual(r.b.despacio ? [r.b.despacio.id, r.b.despacio.kt] : null, c.espera.despacio || null);
    // Menú, tabla y copiloto dicen el mismo número, y nunca «Nivela» con el menú pidiendo bajar
    const n = r.b.fpm.toLocaleString('de-DE');
    assert.ok(r.filas['pg-vs'].replace(/[.,\s]/g, '').includes('−' + n.replace(/\./g, '')), r.filas['pg-vs']);
    assert.equal(r.cop, r.b.fpm);
    assert.ok(!/Nivela|mantén/.test(r.tabla + r.filas['pg-vnav']), 'pide bajar y a la vez no');
    assert.equal(/Baja más rápido/.test(r.tabla), /Vas alto/.test(r.filas['pg-vnav']));
  });
}
