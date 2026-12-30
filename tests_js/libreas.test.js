// Pruebas de libreas.js (152 aerolíneas + 40 Plus), mood lighting Plus y filtro PA DSP de cabina.js
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const RAIZ = path.resolve(__dirname, '..');
const Libreas = require(path.join(RAIZ, 'static/vista/libreas.js'));
const Caracter = require(path.join(RAIZ, 'static/vista/caracter.js'));
const BD = JSON.parse(fs.readFileSync(path.join(RAIZ, 'static/vista/datos/aerolineas_3d_plus.json'), 'utf8'));
const AUDIO_BD = JSON.parse(fs.readFileSync(path.join(RAIZ, 'static/vista/datos/audio_cabina.json'), 'utf8'));

test('todos los alias de flota.txt apuntan a una aerolínea válida de aerolineas_3d_plus.json', () => {
  const slugs = Object.keys(BD);
  assert.equal(slugs.length, 152);
  for (const [alias, destino] of Object.entries(Libreas.ALIAS)) {
    assert.ok(BD[destino], `alias "${alias}" -> "${destino}" no existe en el JSON`);
    assert.equal(Libreas.resolverSlug(alias, BD), destino);
  }
});

test('las colombianas con fijoExt conservan su exterior de fotos reales y heredan Plus (mood + uniforme)', () => {
  const baseAv = { fijoExt: 1, fina: 1, logo: 'AV.png', puntaDis: 'avianca', canoaPunta: '#a61c2a', ala: '#eceff3', motor: '#c4182a', marca: '#d4002a', aros: [] };
  const av = Libreas.armar('avianca', BD, baseAv, 'AV.png', null);
  assert.equal(av.ala, '#eceff3');           // conserva sharklet blanco real, no el rojo genérico del JSON
  assert.equal(av.motor, '#c4182a');
  assert.equal(av.puntaDis, 'avianca');
  assert.equal(av.canoaPunta, '#a61c2a');
  assert.equal(av.plus, true);
  assert.ok(av.mood && av.mood.tieneLedDinamico);
  assert.ok(av.uniforme && av.uniforme.principal && av.uniforme.detalle);
});

test('aerolíneas internacionales (con alias y Plus) resuelven motor, punta, cabina e IFE reales', () => {
  const af = Libreas.armar('air_france', BD, null, null, null);
  assert.equal(af.motor, '#e9edf1');
  assert.equal(af.ala, '#0b2360');
  assert.equal(af.puntaPatron, 'bicolor');
  assert.equal(af.alaSecundario, '#d22630');
  assert.equal(af.fina, false);              // ife === 'pantalla'
  assert.equal(af.plus, true);

  const klm = Libreas.armar('klm', BD, null, null, null);
  assert.equal(klm.motor, '#00a1de');
  assert.equal(klm.ala, '#00a1de');
  assert.equal(klm.puntaPatron, 'solido');

  const delta = Libreas.armar('delta', BD, null, null, null);
  assert.equal(delta.plus, true);
  assert.ok(delta.mood && delta.mood.embarque);

  const ryr = Libreas.armar('ryanair', BD, null, null, null);
  assert.equal(ryr.motor, '#073590');
  assert.equal(ryr.fina, true);              // ife === 'ninguno'
  assert.equal(ryr.bajoCosto, true);
});

test('aerolíneas marcadas con duda=true no reciben aros ni patrones inventados', () => {
  const dudosas = Object.keys(BD).filter(k => BD[k].duda);
  assert.ok(dudosas.length > 0);
  for (const k of dudosas) {
    const a = Libreas.armar(k, BD, null, null, null);
    assert.equal(a.duda, true);
    assert.deepEqual(a.aros, []);
    assert.ok(a.puntaPatron === 'solido' || a.puntaPatron === 'ninguno');
  }
});

test('Caracter.ambiente usa las 8 fases del moodLighting Plus cuando está disponible', () => {
  const c = Caracter.de('787', 'B788');
  const mood = BD.klm.plus.moodLighting;
  const emb = Caracter.ambiente({ suelo: true, gs: 0 }, 0, false, c, '#00a1de', mood);
  assert.equal(emb.fase, 'puerta');
  assert.equal(emb.color, mood.embarque);
  const noche = Caracter.ambiente({ suelo: false, agl: 35000, vs: 0 }, 1, false, c, '#00a1de', mood);
  assert.equal(noche.fase, 'crucero');
  assert.equal(noche.color, mood.cruceroNoche);

  // Sin LED dinámico (ej. ATR / Clic) vuelve al tubo clásico sin teñir
  const moodNo = BD.clic_air.plus.moodLighting;
  const sinLed = Caracter.ambiente({ suelo: true, gs: 0 }, 0, false, c, '#ff6a00', moodNo);
  assert.equal(sinLed.mezcla, 0);
});

test('cabElegirFiltroPA selecciona el preset DSP correcto según avión y aerolínea sin romper diálogos', () => {
  const src = fs.readFileSync(path.join(RAIZ, 'static/js/cabina.js'), 'utf8');
  const ctx = vm.createContext({
    document: { getElementById: () => null, querySelector: () => null, querySelectorAll: () => [], addEventListener: () => {}, readyState: 'loading' },
    window: { addEventListener: () => {} },
    fetch: () => Promise.resolve(null),
    localStorage: { getItem: () => null, setItem: () => {} },
    console, Math, Date, Number, String, Array, Object, RegExp, Set, Map, Promise,
    setTimeout: () => 0, clearTimeout: () => {}, setInterval: () => 0, clearInterval: () => {},
  });
  vm.runInContext(src, ctx);

  assert.equal(ctx.cabElegirFiltroPA('AT76', 'clic', AUDIO_BD).nombre, 'turboprop_regional');
  assert.equal(ctx.cabElegirFiltroPA('AT76', 'avianca', AUDIO_BD).nombre, 'turboprop_regional');
  assert.equal(ctx.cabElegirFiltroPA('A20N', 'avianca', AUDIO_BD).nombre, 'moderno_digital');
  assert.equal(ctx.cabElegirFiltroPA('B788', 'klm', AUDIO_BD).nombre, 'lujo_widebody');
  assert.equal(ctx.cabElegirFiltroPA('A320', 'aces', AUDIO_BD).nombre, 'retro_analogico');
  assert.equal(ctx.cabElegirFiltroPA('B738', 'ryanair', AUDIO_BD).nombre, 'boeing_clasico');
  assert.equal(ctx.cabElegirFiltroPA('A333', 'iberia', AUDIO_BD).nombre, 'lujo_widebody');
  assert.equal(ctx.cabElegirFiltroPA('B789', 'desconocida', AUDIO_BD).nombre, 'lujo_widebody');
});
