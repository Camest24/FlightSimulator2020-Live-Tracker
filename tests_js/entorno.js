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

// Reloj determinista para probar temporizadores (long-press, polling, debounce, VAD)
// sin depender de waits reales ni flakiness.
function crearRelojControlado(ahoraInicial) {
  let ahora = typeof ahoraInicial === 'number' ? ahoraInicial : 1000;
  let nextId = 1;
  const cola = new Map();

  function programar(fn, ms, repetitivo) {
    const id = nextId++;
    const delay = Math.max(0, Number(ms) || 0);
    cola.set(id, { id, fn, cuando: ahora + delay, cada: repetitivo ? Math.max(1, delay) : 0 });
    return id;
  }

  function cancelar(id) {
    cola.delete(id);
  }

  function avanzar(ms) {
    const meta = ahora + Math.max(0, Number(ms) || 0);
    let pasos = 0;
    while (pasos < 1000) {
      let sig = null;
      for (const item of cola.values()) {
        if (item.cuando <= meta && (!sig || item.cuando < sig.cuando || (item.cuando === sig.cuando && item.id < sig.id))) {
          sig = item;
        }
      }
      if (!sig) break;
      ahora = sig.cuando;
      if (sig.cada > 0) {
        sig.cuando = ahora + sig.cada;
      } else {
        cola.delete(sig.id);
      }
      pasos += 1;
      if (typeof sig.fn === 'function') sig.fn();
    }
    ahora = meta;
  }

  return {
    now: () => ahora,
    setTimeout: (fn, ms) => programar(fn, ms, false),
    clearTimeout: cancelar,
    setInterval: (fn, ms) => programar(fn, ms, true),
    clearInterval: cancelar,
    requestAnimationFrame: fn => programar(fn, 16, false),
    cancelAnimationFrame: cancelar,
    avanzar,
    pendientes: () => [...cola.values()],
    limpiar: () => { cola.clear(); },
  };
}

// Devuelve una app recién cargada. `js(codigo)` evalúa código dentro de la página, con
// acceso a sus variables (lastState, routeTarget...) y funciones.
// `opts` opcional: { fetch, relojControlado, ahoraInicial }.
function cargarApp(opts) {
  const o = opts || {};
  const almacen = {};
  const defaultFetch = () => new Promise(() => {});
  const reloj = o.relojControlado ? crearRelojControlado(o.ahoraInicial) : null;
  let fetchActivo = typeof o.fetch === 'function' ? o.fetch : defaultFetch;
  const fetchProxy = (...args) => fetchActivo(...args);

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
    fetch: fetchProxy,
    setTimeout: reloj ? reloj.setTimeout : () => 0,
    clearTimeout: reloj ? reloj.clearTimeout : () => {},
    setInterval: reloj ? reloj.setInterval : () => 0,
    clearInterval: reloj ? reloj.clearInterval : () => {},
    requestAnimationFrame: reloj ? reloj.requestAnimationFrame : () => 0,
    cancelAnimationFrame: reloj ? reloj.cancelAnimationFrame : () => {},
    matchMedia: () => ({ matches: false, addEventListener() {}, addListener() {} }),
    alert() {}, addEventListener() {}, removeEventListener() {},
    performance: { now: () => (reloj ? reloj.now() : Date.now()) },
    MAPBOX_TOKEN: 'pk.prueba',
  };
  ctx.window = ctx; ctx.self = ctx; ctx.globalThis = ctx;
  vm.createContext(ctx);
  for (const s of scriptsDeLaPagina()) {
    const codigo = fs.readFileSync(path.join(RAIZ, 'static', 'js', s), 'utf8');
    vm.runInContext(codigo, ctx, { filename: s });
  }
  const js = codigo => vm.runInContext(codigo, ctx);
  const setFetch = fn => {
    fetchActivo = typeof fn === 'function' ? fn : defaultFetch;
    ctx.fetch = fetchProxy;
  };
  const resetFetch = () => {
    fetchActivo = defaultFetch;
    ctx.fetch = fetchProxy;
  };
  return { ctx, js, timers: reloj, setFetch, resetFetch };
}

module.exports = { cargarApp, crearRelojControlado, scriptsDeLaPagina, RAIZ };
