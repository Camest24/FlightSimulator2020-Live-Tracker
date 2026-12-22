// Altura mínima, esperas (static/js/tierra.js) y las cuentas de simBrief (static/js/plan.js)
const test = require('node:test');
const assert = require('node:assert/strict');
const { cargarApp } = require('./entorno');

function volando(app, lat, lng, alt, extra) {
  app.js(`dspDatos = { estado: { tramo: 0, viaje: { tramos: [{ vuelo: 'AV1', origen: 'SKCL', destino: 'SKRG', origen_lat: 3, origen_lon: -76, destino_lat: 6, destino_lon: -75, plan: null }] } } };
    __voz = []; aeroAviso = () => {}; copDecir = x => __voz.push(x); cur = { lat: ${lat}, lng: ${lng} };
    lastState = Object.assign({ connected: true, on_ground: false, gs: 250, alt: ${alt}, vs: -500 }, ${JSON.stringify(extra || {})});
    tie = { modo: 'llegada', i: 0, d: { seguridad: { anio: 2018, elev: 7000, finales: [[6, -75, 0]], msa: [{ de: 'RNG', lat: 6, lon: -75, nm: 25, sectores: [{ de: 0, ft: 12000 }, { de: 180, ft: 13000 }] }],
      esperas: [{ id: 'GEMLI', lat: 5.8, lon: -75, rumbo: 6, cierto: 0, giro: 'L', min: 1, nm: null, ft: 12000, kt: 230, vieja: true }] } } };
    __c = { modo: 'llegada', i: 0 }; __mirar = n => { for (let i = 0; i < n; i++) tieVigilarMinima(__c, lastState); return __voz.length; };`);
}

test('avisa una sola vez si vas bajo, y no por una lectura suelta', () => {
  const app = cargarApp(); volando(app, 6, -75.3, 9000);
  assert.equal(app.js('__mirar(1)'), 0); assert.equal(app.js('__mirar(5)'), 1);
  assert.match(app.js('__voz[0]'), /13\.000 pies/);
});

test('no molesta en la final, subiendo, alto, lejos ni siguiendo el plan', () => {
  const app = cargarApp();
  volando(app, 5.8, -75, 10500); assert.equal(app.js('__mirar(3)'), 0, 'en la final a 12 millas');
  volando(app, 6, -75.3, 9000, { vs: 1500 }); assert.equal(app.js('__mirar(3)'), 0, 'subiendo');
  volando(app, 6, -75.3, 13500); assert.equal(app.js('__mirar(3)'), 0, 'por encima');
  volando(app, 8, -75.3, 3000); assert.equal(app.js('__mirar(3)'), 0, 'fuera del círculo');
  volando(app, 6, -75.3, 9000); app.js("dspDatos.estado.viaje.tramos[0].plan = { par: 'SKCL-SKRG', puntos: [{ lat: 6.2, lon: -75.3, ft: 9000 }, { lat: 5.8, lon: -75.3, ft: 9000 }] }");
  assert.equal(app.js('__mirar(3)'), 0, 'como dice el plan');
});

test('el hipódromo vuelve al punto, gira hacia su lado y dice cómo se entra', () => {
  const app = cargarApp(); volando(app, 5, -75, 15000);
  const ps = JSON.parse(app.js('JSON.stringify(tieHipodromo(tieEsperas()[0]))'));
  const z = ps[ps.length - 2];
  assert.deepEqual(ps[0].map(x => +x.toFixed(6)), [5.8, -75]); assert.deepEqual(ps[ps.length - 1], [5.8, -75]);
  assert.ok(z[0] < 5.75 && Math.abs(z[1] + 75) < .001, 'el último tramo viene derecho hacia el punto');
  assert.ok(Math.min(...ps.map(p => p[1])) < -75.03 && Math.max(...ps.map(p => p[1])) < -74.999, 'a la izquierda volando al norte');
  assert.match(app.js('tieTxtEspera(tieEsperas()[0])'), /Rumbo 006 · virajes a la izquierda · tramos de 1 minuto · a 12\.000 ft o más · máximo 230 kt · entras directo/);
  app.js("tieEsperaId = 'GEMLI'"); assert.match(app.js("tieHtml('llegada')"), /dato de 2018/);
});

test('las cuentas de simBrief salen al lado de las tuyas, y solo cuando terminaste', () => {
  const app = cargarApp();
  app.js(`planD = { datos: { alterno: { icao: 'SKPE' } }, plan: { valores: { viaje: 1000, impr: 50, alt: 700, res: 1100, tot: 3000, zfw: 60000, tow: 63000, ldw: 62000 } }, revision: { todo_bien: false },
    simbrief: { enlace: 'https://dispatch.simbrief.com/options/custom?orig=SKRG&dest=SKCL', usuario: false, cuentas: null } };`);
  assert.equal(app.js('planHtmlContraSb()'), '');
  app.js('planD.revision.todo_bien = true');
  const h = app.js('planHtmlContraSb()'); assert.match(h, /plan-sb-usuario/); assert.match(h, /href="https:\/\/dispatch\.simbrief\.com[^"]*orig=SKRG&amp;dest=SKCL"/);
  app.js("planD.simbrief.cuentas = { viaje: 1500, impr: 50, alt: 700, res: 1100, tot: 3500, zfw: 60000, tow: 63400, ldw: 62000, alterno: 'SKPE' }");
  assert.match(app.js('planHtmlContraSb()'), /−500/); assert.match(app.js('planHtmlContraSb()'), /500 kg menos/);
  app.js("planD.simbrief.cuentas.alterno = 'SKBO'"); assert.match(app.js('planHtmlContraSb()'), /otro alterno, SKBO/);
});

test('la altura mínima dice de dónde sale y cuánto mide el cerro', () => {
  const app = cargarApp(); volando(app, 6, -75.3, 15000);
  assert.match(app.js("tieHtml('llegada')"), /Dato de 2018/);
  app.js("tie.d.seguridad.msa_dato = 'Carta oficial de 2026'; tie.d.seguridad.msa[0].sectores[1].cerro = 10900");
  const h = app.js("tieHtml('llegada')");
  assert.match(h, /Carta oficial de 2026 · cerro más alto de este lado: 10\.900 ft/); assert.match(h, /13\.000 ft/);
});

test('un punto dañado del relieve en la costa no sale como cerro', () => {
  const app = cargarApp();
  app.js("__d = new Uint8ClampedArray(256 * 256 * 4); __p = (x, y, m) => { const n = m + 32768, i = (y * 256 + x) * 4; __d[i] = n >> 8; __d[i + 1] = n & 255; }; for (let y = 0; y < 256; y++) for (let x = 0; x < 256; x++) __p(x, y, 5);");
  app.js('__p(50, 50, 1500)'); assert.equal(app.js('planAltoCerca(__d, 50, 50)'), 1500, 'un cerro de verdad');
  app.js('__p(100, 100, 2354); __p(100, 98, -579)'); assert.equal(app.js('planAltoCerca(__d, 100, 100)'), 0);
});

test('cerca de la radioayuda vale la altura del anillo', () => {
  const app = cargarApp();
  app.js('__s = { msa: [{ de: "CLO", lat: 3, lon: -76, nm: 25, sectores: [{ de: 0, ft: 16000, cerro: 13000, anillos: [[10, 10600]] }] }] }');
  assert.equal(app.js('tieMinima(__s, 3, -75.75)'), 16000); assert.equal(app.js('tieMinima(__s, 3, -75.9)'), 10600);
  assert.equal(app.js('tieSector(__s, 3, -75.9).cerro'), undefined, 'ese cerro queda más lejos');
});
