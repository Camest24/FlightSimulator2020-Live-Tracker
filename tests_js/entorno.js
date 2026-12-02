// Carga los scripts de la página (static/js/*.js) en Node, sin navegador, para probar sus
// cálculos (ETA, regla 3:1, perfiles de avión...). No hace falta instalar nada: usa
// node:test, que viene con Node 18 o más nuevo.
//
// Correr:  node --test tests_js/
//
// Cómo funciona: los scripts se ejecutan en un "contexto" aislado, en el MISMO orden que
// tienen en templates/index.html. Todo lo del navegador (document, el mapa de Mapbox,
// Chart.js...) se reemplaza por un objeto comodín que acepta cualquier cosa y no hace
// nada. Así se cargan igual que en el iPad y se pueden llamar sus funciones.
'use strict';
const vm = require('vm');
const fs = require('fs');
const path = require('path');

const RAIZ = path.resolve(__dirname, '..');

// Objeto comodín: cualquier propiedad, llamada o `new` devuelve otro comodín.
function comodin() {
  const f = function () {};
  return new Proxy(f, {
    get(t, k) {
      if (k === Symbol.toPrimitive) return () => 0;
      if (k === 'then') return undefined;                 // que no parezca una promesa
      if (k === Symbol.iterator) return function* () {};
      if (k === 'length') return 0;
      if (!(k in t)) t[k] = comodin();
      return t[k];
    },
    set(t, k, v) { t[k] = v; return true; },
    apply() { return comodin(); },
    construct() { return comodin(); },
  });
}

function scriptsDeLaPagina() {
  const html = fs.readFileSync(path.join(RAIZ, 'templates', 'index.html'), 'utf8');
  return [...html.matchAll(/<script src="\/static\/js\/([^"]+)"/g)].map(m => m[1]);
}

// Devuelve una app recién cargada. `js(codigo)` evalúa código dentro de la página, con
// acceso a sus variables (lastState, routeTarget...) y funciones.
function cargarApp() {
  const almacen = {};
  const ctx = {
    console, Math, Date, JSON, Number, String, Array, Object, Map, Set, RegExp, Error, Promise,
    Symbol, Intl, parseFloat, parseInt, isNaN, isFinite, Boolean,
    document: comodin(), navigator: comodin(), location: comodin(),
    mapboxgl: comodin(), Chart: comodin(), Image: function () { return comodin(); },
    ResizeObserver: function () { return comodin(); },
    localStorage: {
      getItem: k => (k in almacen ? almacen[k] : null),
      setItem: (k, v) => { almacen[k] = String(v); },
      removeItem: k => { delete almacen[k]; },
    },
    fetch: () => new Promise(() => {}),          // nunca responde: no hay servidor
    setTimeout: () => 0, clearTimeout() {}, setInterval: () => 0, clearInterval() {},
    requestAnimationFrame: () => 0, cancelAnimationFrame() {},
    matchMedia: () => ({ matches: false, addEventListener() {}, addListener() {} }),
    alert() {}, addEventListener() {}, removeEventListener() {},
    performance: { now: () => Date.now() },
    MAPBOX_TOKEN: 'pk.prueba',
  };
  ctx.window = ctx; ctx.self = ctx; ctx.globalThis = ctx;
  vm.createContext(ctx);
  for (const s of scriptsDeLaPagina()) {
    const codigo = fs.readFileSync(path.join(RAIZ, 'static', 'js', s), 'utf8');
    vm.runInContext(codigo, ctx, { filename: s });
  }
  const js = codigo => vm.runInContext(codigo, ctx);
  return { ctx, js };
}

module.exports = { cargarApp, scriptsDeLaPagina, RAIZ };
