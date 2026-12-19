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

test('Paso 5: Bento Hub renderiza Vuelo libre, Vuelo de línea con checklist, Continuar guardado y conflicto de avión sin mutar en error', async () => {
  app.ctx.__bentoSt = {
    visible: true,
    estadoSim: 'En menú / Permanencia',
    perfil: 'carrera',
    ultimoSlotAbierto: 2,
    preparativo: {
      origen_icao: 'SKBO', destino_icao: 'SKRG', aerolinea_icao: 'AVA', avion_icao: 'A320',
      modo_jornada: 'dia_normal', combustible_objetivo_kg: 3800, peso_carga_borrador_kg: 12000,
      checklist: [
        { id: 'ruta_y_pista', titulo: 'Origen SKBO y destino SKRG verificados', ok: true },
        { id: 'plan_cargado_sim', titulo: 'Plan cargado en MSFS / SimBrief antes de pasar a cabina', ok: false },
      ],
    },
    slots: [
      {
        slot_id: 2, etiqueta: 'Noche en Medellín', modo_jornada: 'dia_normal',
        indice_tramo_jornada: 2, total_tramos_jornada: 4, tramo_pendiente: 3,
        avion_icao: 'AT46', aerolinea_icao: 'NSE', origen_icao: 'SKMD', destino_icao: 'SKUI',
        horas_servicio_estimadas: 4.5, nivel_fatiga_final: 0.42, delta_combustible_kg: 650,
        es_ultimo_abierto: true,
      },
    ],
    conflictoAvion: { conflicto_avion: true, motivo: 'El guardado requiere AT46, pero tienes B788.' },
  };
  const h = js('bentoHtmlHub(__bentoSt)');
  assert.ok(h.includes('data-bento-card="libre"') && h.includes('Vuelo libre'));
  assert.ok(h.includes('data-bento-card="linea"') && h.includes('Plan cargado en MSFS / SimBrief'));
  assert.ok(h.includes('data-bento-card="saves"') && h.includes('Último abierto'));
  assert.ok(h.includes('Tramo 2 de 4 · Continuar en Tramo 3') && h.includes('+650 kg'));
  assert.ok(h.includes('Conflicto de avión') && h.includes('AT46'));

  // No-mutación ante fallo HTTP 500 o error de red
  js(`{ globalThis.__origFetchB5 = globalThis.fetch; bentoEstado.preparativo = null; bentoEstado.ultimoSlotAbierto = 2; }`);
  js(`globalThis.fetch = () => Promise.resolve({ ok: false, status: 500, json: () => Promise.resolve({ ok: false, motivo: 'Error interno' }) });`);
  const rErr = await app.ctx.bentoEnviarPreparativo({ origen_icao: 'SKBO', destino_icao: 'SKRG' });
  assert.equal(rErr.ok, false);
  assert.equal(js('bentoEstado.preparativo'), null);

  js(`globalThis.fetch = () => Promise.reject(new Error('Offline'));`);
  const rNet = await app.ctx.bentoRestaurarSlot(2, 'AT46', false);
  assert.equal(rNet, null);
  assert.equal(js('bentoEstado.ultimoSlotAbierto'), 2);
  js(`globalThis.fetch = globalThis.__origFetchB5;`);
});

test('Paso 5 Aceptación (27–29, 32–36, 40–41): sin overlay bloqueante, pills de estado, delta Sin dato y aislamiento DOM', async () => {
  const fs = require('node:fs');
  const path = require('node:path');
  const htmlIdx = fs.readFileSync(path.join(__dirname, '..', 'templates', 'index.html'), 'utf8');
  const cssMain = fs.readFileSync(path.join(__dirname, '..', 'static', 'css', 'main.css'), 'utf8');

  // 27 & 36: sin #waiting bloqueante y #aero-btn/#aero-modal/#aero-aviso intactos fuera de #bento-hub
  assert.ok(!htmlIdx.includes('id="waiting"'));
  assert.ok(htmlIdx.includes('id="bento-hub"') && htmlIdx.includes('id="sim-estado-pill"'));
  assert.ok(htmlIdx.includes('id="aero-btn"') && htmlIdx.includes('id="aero-modal"') && htmlIdx.includes('id="aero-aviso"'));
  // 35: CSS responsivo horizontal/vertical en iPad + barra flotante, 1.jpeg/2.jpeg y ocultación de telemetría
  assert.ok(cssMain.includes('.bento-hub') && cssMain.includes('.bento-grid-2') && cssMain.includes('.bento-topbar') && cssMain.includes('@media (max-width: 720px)'));
  assert.ok(cssMain.includes("url('/static/img/1.jpeg')") && cssMain.includes("url('/static/img/2.jpeg')"));
  assert.ok(fs.existsSync(path.join(__dirname, '..', 'static', 'img', '1.jpeg')));
  assert.ok(fs.existsSync(path.join(__dirname, '..', 'static', 'img', '2.jpeg')));
  assert.ok(cssMain.includes('body.bento-activo #dock-pila') && cssMain.includes('body.bento-activo #dock-estante') && cssMain.includes('body.bento-activo #toolbar'));

  // Telemetría oculta cuando #bento-hub está visible (bento-activo) y visible al cerrarlo
  js(`{
    const cl = new Set();
    document.body = { classList: { toggle: (c, on) => on ? cl.add(c) : cl.delete(c), contains: c => cl.has(c) } };
    bentoActualizarEstado(true, true, false);
  }`);
  assert.equal(js('document.body.classList.contains("bento-activo")'), true);
  js('bentoActualizarEstado(false, true, false);');
  assert.equal(js('document.body.classList.contains("bento-activo")'), false);

  const h5b = js('bentoHtmlHub(__bentoSt)');
  assert.ok(h5b.includes('bento-topbar') && h5b.includes('bento-grid-2') && h5b.includes('bento-hero-libre') && h5b.includes('bento-hero-linea'));
  assert.ok(h5b.includes('Acceso directo a mapa, telemetría y cabina sin turno, sin límite de servicio ni penalizaciones.'));
  assert.ok(h5b.includes('Preparativo en menú') && h5b.includes('Combustible (kg)') && h5b.includes('Carga de combustible (kg)'));
  assert.ok(h5b.includes('Entrar a vuelo libre') && h5b.includes('Preparar vuelo') && h5b.includes('bento-saves-tray'));

  // 29: pill para los 4 estados reales
  js('bentoEstado.vueloLibreActivo = false;');
  js('bentoActualizarEstado(false, true, false);');
  assert.equal(js('bentoEstado.estadoSim'), 'En vuelo');
  js('bentoActualizarEstado(false, true, true);');
  assert.equal(js('bentoEstado.estadoSim'), 'Pausa en simulador');
  js('bentoActualizarEstado(true, true, false);');
  assert.equal(js('bentoEstado.estadoSim'), 'En menú / Permanencia');
  js('bentoActualizarEstado(true, false, false);');
  assert.equal(js('bentoEstado.estadoSim'), 'Sin enlace SimConnect');

  // 32: delta null -> "Sin dato"
  app.ctx.__bentoSinDelta = {
    visible: true, estadoSim: 'En menú / Permanencia', perfil: 'carrera', ultimoSlotAbierto: 1,
    slots: [{ slot_id: 1, etiqueta: 'S1', modo_jornada: 'dia_normal', indice_tramo_jornada: 1, total_tramos_jornada: 3, tramo_pendiente: 2, avion_icao: 'A320', aerolinea_icao: 'AVA', origen_icao: 'SKBO', destino_icao: 'SKRG', delta_combustible_kg: null }],
  };
  const hSin = js('bentoHtmlHub(__bentoSinDelta)');
  assert.ok(hSin.includes('Delta comb.: Sin dato') && hSin.includes('Último abierto'));

  // 40: HTTP 409 / 404 no borra slots ni muta ultimoSlotAbierto
  js(`{ globalThis.__origFetchA5 = globalThis.fetch; bentoEstado.slots = __bentoSinDelta.slots; bentoEstado.ultimoSlotAbierto = 1; }`);
  js(`globalThis.fetch = () => Promise.resolve({ ok: false, status: 409, json: () => Promise.resolve({ ok: false, conflicto_avion: true, motivo: 'Conflicto B788' }) });`);
  const r409 = await app.ctx.bentoRestaurarSlot(1, 'B788', false);
  assert.equal(r409.conflicto_avion, true);
  assert.equal(js('bentoEstado.slots.length'), 1);
  assert.equal(js('bentoEstado.ultimoSlotAbierto'), 1);
  js(`globalThis.fetch = globalThis.__origFetchA5; bentoEstado.conflictoAvion = null;`);
});

test('Paso 5C: long-press dispara confirmación sin cargar, scroll cancela y error HTTP/red no muta slots', async () => {
  js(`{
    bentoEstado.slots = [
      { slot_id: 1, etiqueta: 'S1', modo_jornada: 'dia_normal', indice_tramo_jornada: 1, total_tramos_jornada: 3, avion_icao: 'A320', aerolinea_icao: 'AVA', origen_icao: 'SKBO', destino_icao: 'SKRG' },
      { slot_id: 2, etiqueta: 'S2', modo_jornada: 'dia_normal', indice_tramo_jornada: 2, total_tramos_jornada: 3, avion_icao: 'A320', aerolinea_icao: 'AVA', origen_icao: 'SKRG', destino_icao: 'SKCL' },
    ];
    bentoEstado.ultimoSlotAbierto = 2;
    bentoEstado.confirmarEliminarSlot = null;
    bentoEstado.visible = true;
  }`);

  // 1. Cancelación por scroll (> 10 px) antes de 700 ms NO abre confirmación
  js('bentoIniciarLongPress(2, 100, 100, null); bentoMoverLongPress(100, 125);');
  assert.equal(js('bentoLp.timer'), null);
  assert.equal(js('bentoEstado.confirmarEliminarSlot'), null);

  // 2. Completar long-press abre confirmación explícita y marca disparado (bloqueando click accidental)
  js(`{
    const origSetTimeout = globalThis.setTimeout;
    globalThis.__lpCb = null;
    globalThis.setTimeout = (fn) => { globalThis.__lpCb = fn; return 999; };
    bentoIniciarLongPress(2, 100, 100, null);
    globalThis.__lpCb();
    globalThis.setTimeout = origSetTimeout;
  }`);
  assert.equal(js('bentoLp.disparado'), true);
  assert.equal(js('bentoEstado.confirmarEliminarSlot'), 2);
  const hConf = js('bentoHtmlHub(bentoEstado)');
  assert.ok(hConf.includes('data-bento-confirmar-del="2"') && hConf.includes('Eliminar slot') && hConf.includes('Cancelar'));

  // 3. Error HTTP 500 o error de red en bentoEliminarSlot NO muta bentoEstado.slots
  js(`globalThis.__origFetch5C = globalThis.fetch;`);
  js(`globalThis.fetch = () => Promise.resolve({ ok: false, status: 500, json: () => Promise.resolve({ ok: false, motivo: 'Fallo disco' }) });`);
  const rErr = await app.ctx.bentoEliminarSlot(2);
  assert.equal(rErr.ok, false);
  assert.equal(js('bentoEstado.slots.length'), 2);

  js(`globalThis.fetch = () => Promise.reject(new Error('Offline'));`);
  const rNet = await app.ctx.bentoEliminarSlot(2);
  assert.equal(rNet, null);
  assert.equal(js('bentoEstado.slots.length'), 2);

  // 4. Borrado exitoso actualiza slots y ultimoSlotAbierto
  js(`globalThis.fetch = () => Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve({ ok: true, slot_eliminado: 2, ultimo_slot_abierto: 1 }) });`);
  const rOk = await app.ctx.bentoEliminarSlot(2);
  assert.equal(rOk.ok, true);
  assert.equal(js('bentoEstado.slots.length'), 1);
  assert.equal(js('bentoEstado.ultimoSlotAbierto'), 1);
  assert.equal(js('bentoEstado.confirmarEliminarSlot'), null);

  js(`globalThis.fetch = globalThis.__origFetch5C; bentoLp.disparado = false;`);
});

