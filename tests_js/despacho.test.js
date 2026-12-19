// Despacho de aerolínea (static/js/despacho.js): lo que muestra la hoja del viaje.
'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const { cargarApp } = require('./entorno');

const app = cargarApp();
const js = app.js;

const VIAJE = {
  aerolinea: 'satena', aerolinea_nombre: 'Satena', tipo: 'AT76', tipo_nombre: 'ATR 72-600',
  librea: 'ATR72-600 <SATENA>', sin_red: false, tramos: [
    { vuelo: '9R 1132', origen: 'SKBO', destino: 'SKUI', origen_nombre: 'Bogotá', destino_nombre: 'Quibdó',
      destino_lat: 5.69, destino_lon: -76.64, dist_nm: 180, bloque_min: 60, std: 38700, sta: 42300,
      estado: 'hecho', a_tiempo: false, retraso_min: 23 },
    { vuelo: '9R 1133', origen: 'SKUI', destino: 'SKMD', origen_nombre: 'Quibdó', destino_nombre: 'Medellín',
      destino_lat: 6.22, destino_lon: -75.59, dist_nm: 70, bloque_min: 35, std: 45000, sta: 47100,
      estado: 'pendiente' },
  ],
};

test('dspHora: segundos del sim a hh:mm, también pasada la medianoche', () => {
  assert.equal(js('dspHora(38700)'), '10:45');
  assert.equal(js('dspHora(0)'), '00:00');
  assert.equal(js('dspHora(86400 + 65*60)'), '01:05');
  assert.equal(js('dspHora(null)'), '—');
});

test('dspDuracion', () => {
  assert.equal(js('dspDuracion(45)'), '45 min');
  assert.equal(js('dspDuracion(125)'), '2 h 05');
  assert.equal(js('dspDuracion(180)'), '3 h');
});

test('la hoja del viaje marca el tramo hecho, el actual y escapa el texto de la librea', () => {
  app.ctx.__v = { viaje: VIAJE, tramo: 1, cambios_usados: 0, limite_cambios: 1 };
  const h = js('dspHtmlViaje(__v)');
  assert.match(h, /\+23 min/);                       // el primero llegó tarde
  assert.match(h, /dsp-actual[^]*9R 1133/);           // el segundo es el que sigue
  assert.match(h, /Trazar ruta a SKMD/);
  assert.match(h, /ATR72-600 &lt;SATENA&gt;/);        // nada de HTML crudo del aircraft.cfg
  assert.doesNotMatch(h, /<SATENA>/);
});

test('viaje terminado: sin botón de ruta', () => {
  app.ctx.__v = { viaje: VIAJE, tramo: 2 };
  const h = js('dspHtmlViaje(__v)');
  assert.match(h, /Viaje terminado/);
  assert.doesNotMatch(h, /Trazar ruta/);
});

test('sin flota: ofrece buscar los aviones', () => {
  app.ctx.__d = { flota: { existe: false, aerolineas: [], errores: [] }, estado: {} };
  assert.match(js('dspHtml(__d)'), /Buscar mis aviones/);
});

test('formulario: aerolíneas con red primero, posición detectada y cambios que quedan', () => {
  app.ctx.__d = {
    flota: { existe: true, errores: [], aerolineas: [
      { slug: 'satena', nombre: 'Satena', red: true, tipos: [{ tipo: 'AT76', nombre: 'ATR 72-600', libreas: 1 }] },
      { slug: 'copa', nombre: 'Copa Airlines', red: false, tipos: [{ tipo: 'B738', nombre: 'Boeing 737-800', libreas: 1 }] },
    ] },
    estado: { viaje: VIAJE, tramo: 1, cambios_usados: 0, limite_cambios: 1 },
    posicion_detectada: 'SKBO', hora_sim: 36000,
  };
  const h = js('dspHtml(__d)');
  assert.match(h, />Satena<\/option>[^]*sin red de rutas[^]*>Copa Airlines<\/option>[^]*id="dsp-tipo"><option value="">Cualquiera<\/option><option value="AT76">ATR 72-600/);
  assert.match(h, /value="SKUI"/);                    // con viaje activo: el origen del tramo
  assert.match(h, /te queda 1 cambio hoy/);
  assert.match(h, /Hora del sim 10:00/);
});

test('formulario: chips de vuelos nacionales / internacionales', () => {
  const h = js(`dspHtmlForm({ estado: {}, flota: { aerolineas: [{ slug: 'avianca', nombre: 'Avianca', red: true, tipos: [] }] } })`);
  assert.ok(h.includes('data-alc="nacional"') && h.includes('data-alc="internacional"') && h.includes('class="dsp-chip on" data-acc="alcance" data-alc=""'));
});

test('Fase 2: dspHtmlHoja renderiza reputación acumulada, rango y desglose por aerolínea', () => {
  app.ctx.__h = {
    totales: { vuelos: 3, horas: 4.5, nm: 420, puntualidad_pct: 100, con_horario: 3, a_tiempo: 3, desviados: 0, fpm_prom: -155, aterrizajes: 3, suaves: 3, duros: 0, aeropuertos: 4, estrellas_prom: 4.8 },
    racha_a_tiempo: 3,
    rango: { nombre: 'Primer oficial', siguiente: 'Capitán', faltan_h: 20.5 },
    reputacion: { indice: 91, rango: 'Top Aerolínea', tasa_sin_emergencias: 100, accidentes: 0, incidentes_graves: 0, satisfaccion_media: 88, bajo_revision: false },
    aerolineas: [{ slug: 'avianca', nombre: 'Avianca', vuelos: 3, horas: 4.5, puntualidad_pct: 100, reputacion: { indice: 91, rango: 'Top Aerolínea' } }],
    aviones: [{ nombre: 'Airbus A320neo', vuelos: 3, horas: 4.5 }],
    ultimos: [],
  };
  const html = js('dspHtmlHoja(__h)');
  assert.ok(html.includes('dsp-rep-global') && html.includes('91/100 · Top Aerolínea') && html.includes('100% sin emergencias'));
  assert.ok(html.includes('91/100 Top Aerolínea'));
});

test('Paso 2: formulario solo expone Vuelo rápido y Día normal y tarjeta muestra resumen de jornada', () => {
  const hForm = js(`dspHtmlForm({ estado: {}, flota: { aerolineas: [{ slug: 'avianca', nombre: 'Avianca', red: true, tipos: [] }] } })`);
  assert.ok(hForm.includes('data-acc="modo" data-modo="vuelo_rapido">Vuelo rápido</button>'));
  assert.ok(hForm.includes('data-acc="modo" data-modo="dia_normal">Día normal</button>'));
  assert.ok(!hForm.includes('data-acc="min"'));

  app.ctx.__vd = {
    viaje: Object.assign({}, VIAJE, {
      modo_jornada: 'dia_normal',
      resumen_jornada: { modo: 'dia_normal', tramos_asignados: 2, horas_servicio_estimadas: 6.5 },
    }),
    tramo: 0,
  };
  const hDia = js('dspHtmlViaje(__vd)');
  assert.ok(hDia.includes('Día normal · Tramo 1 de 2 · Servicio est. ~6.5 h'));

  app.ctx.__vr = {
    viaje: Object.assign({}, VIAJE, {
      modo_jornada: 'vuelo_rapido',
      tramos: [VIAJE.tramos[0]],
      resumen_jornada: { modo: 'vuelo_rapido', tramos_asignados: 1, horas_servicio_estimadas: 1.8 },
    }),
    tramo: 0,
  };
  const hRap = js('dspHtmlViaje(__vr)');
  assert.ok(hRap.includes('Vuelo rápido · 1 tramo · Servicio est. ~1.8 h'));
});

test('Paso 2B: vuelo preplaneado desde menú muestra etiqueta de aerolínea y aviso no bloqueante', () => {
  app.ctx.__vm = {
    viaje: Object.assign({}, VIAJE, {
      modo_jornada: 'vuelo_rapido',
      origen_plan: 'menu_aerolinea',
      aviso_compatibilidad: { codigo: 'incompatibilidad_pista', detalle: 'Pista insuficiente en SKNQ (1200 m < 1900 m para A320).', bloqueante: false },
      tramos: [Object.assign({}, VIAJE.tramos[1], { origen: 'SKMD', destino: 'SKNQ' })],
      resumen_jornada: { modo: 'vuelo_rapido', tramos_asignados: 1, horas_servicio_estimadas: 1.4 },
    }),
    tramo: 0,
  };
  const hMenu = js('dspHtmlViaje(__vm)');
  assert.ok(hMenu.includes('Vuelo rápido · Asignado por aerolínea'));
  assert.ok(hMenu.includes('dsp-aviso-compat') && hMenu.includes('Pista insuficiente en SKNQ'));
  assert.ok(hMenu.includes('Trazar ruta a SKNQ'));
});

