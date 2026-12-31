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
  // 2026-12-21: sin selector de Jornada (siempre día normal)
  assert.ok(!hForm.includes('data-acc="modo"') && !hForm.includes('Vuelo rápido'));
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
  // Continuar guardado está como botón independiente fuera del grid de 2 paneles (NO dentro de los paneles)
  assert.ok(h.includes('data-bento-acc="abrir-saves"') && h.includes('Continuar guardado'));
  assert.ok(!h.includes('data-bento-card="saves"'));
  // Modal dedicado de slots contiene las tarjetas, Último abierto, tramo pendiente, delta y conflicto de avión
  const hSaves = js('bentoHtmlSavesModal(__bentoSt)');
  assert.ok(hSaves.includes('data-bento-card="saves"') && hSaves.includes('Último abierto'));
  assert.ok(hSaves.includes('Tramo 2 de 4 · Continuar en Tramo 3') && hSaves.includes('+650 kg'));
  assert.ok(hSaves.includes('Conflicto de avión') && hSaves.includes('AT46'));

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
  assert.ok(cssMain.includes('.bento-hub') && cssMain.includes('.bento-grid-2') && cssMain.includes('.bento-topbar') && cssMain.includes('@container (max-width: 720px)'));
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
  assert.ok(h5b.includes('Preparativo en menú') && h5b.includes('Combustible (kg)') && h5b.includes('Carga / Payload (kg)'));
  assert.ok(h5b.includes('Entrar a vuelo libre') && h5b.includes('Preparar vuelo') && h5b.includes('bento-saves-btn'));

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

  // 32: delta null -> "Sin dato" en modal dedicado de slots
  app.ctx.__bentoSinDelta = {
    visible: true, savesAbierto: true, estadoSim: 'En menú / Permanencia', perfil: 'carrera', ultimoSlotAbierto: 1,
    slots: [{ slot_id: 1, etiqueta: 'S1', modo_jornada: 'dia_normal', indice_tramo_jornada: 1, total_tramos_jornada: 3, tramo_pendiente: 2, avion_icao: 'A320', aerolinea_icao: 'AVA', origen_icao: 'SKBO', destino_icao: 'SKRG', delta_combustible_kg: null }],
  };
  const hSin = js('bentoHtmlSavesModal(__bentoSinDelta)');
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

  // 2. Completar long-press abre menú con 2 acciones (Continuar / Borrar) + Cancelar y bloquea click fantasma
  js(`{
    const origSetTimeout = globalThis.setTimeout;
    globalThis.__lpCb = null;
    globalThis.setTimeout = (fn) => { globalThis.__lpCb = fn; return 999; };
    bentoIniciarLongPress(2, 100, 100, null);
    globalThis.__lpCb();
    globalThis.setTimeout = origSetTimeout;
  }`);
  assert.equal(js('bentoLp.disparado'), true);
  assert.equal(js('bentoEstado.menuSlotId'), 2);
  const hConf = js('bentoHtmlSavesModal(bentoEstado)');
  assert.ok(hConf.includes('data-bento-slot-menu="2"') && hConf.includes('data-bento-cargar="2">Continuar</button>'));
  assert.ok(hConf.includes('data-bento-confirmar-del="2">Borrar</button>') && hConf.includes('Cancelar'));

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

test('Paso 5D/5F: Ver rutas en Nuevo viaje (no en Vuelo en línea), mapa interactivo, errores diferenciados y no-mutación', async () => {
  const fs = require('node:fs');
  const path = require('node:path');
  const htmlIdx = fs.readFileSync(path.join(__dirname, '..', 'templates', 'index.html'), 'utf8');
  assert.ok(htmlIdx.includes('id="bento-rutas-modal"'));
  // #bento-rutas-modal y #bento-saves-modal fuera de #aero-modal (aislamiento preservado)
  assert.ok(htmlIdx.indexOf('id="bento-rutas-modal"') < htmlIdx.indexOf('id="aero-modal"'));
  assert.ok(htmlIdx.indexOf('id="bento-saves-modal"') < htmlIdx.indexOf('id="aero-modal"'));

  // 1. El botón Ver rutas NO existe en Vuelo en línea (bentoHtmlHub) ni tiene clase CTA amarilla
  const hHub = js('bentoHtmlHub(bentoEstado)');
  assert.ok(!hHub.includes('Ver rutas') && !hHub.includes('data-bento-acc="ver-rutas"'));

  // 2. El botón de red de rutas SÍ existe en el modal de Nuevo viaje (dspHtmlForm) junto a #dsp-aero, solo-icono y clase secundaria
  const hForm = js(`dspHtmlForm({ estado: {}, flota: { aerolineas: [{ slug: 'avianca', nombre: 'Avianca', red: true, tipos: [] }] } })`);
  assert.ok(hForm.includes('id="dsp-aero"') && hForm.includes('class="dsp-btn dsp-sec dsp-rutas-btn"') && hForm.includes('data-acc="ver-rutas"'));
  assert.ok(hForm.includes('aria-label="Ver red de rutas"') && hForm.includes('title="Ver red de rutas"'));
  assert.ok(!hForm.includes('bento-cta" type="button" data-acc="ver-rutas"'));
  // Solo icono: sin texto visible dentro del botón
  const btnMatch = hForm.match(/<button[^>]*data-acc="ver-rutas"[^>]*>([\s\S]*?)<\/button>/);
  assert.ok(btnMatch && btnMatch[1].includes('<svg') && btnMatch[1].replace(/<[^>]+>/g, '').trim() === '');
  // Sin aerolínea seleccionada -> botón deshabilitado
  const hFormVacio = js(`dspHtmlForm({ estado: {}, flota: { aerolineas: [] } })`);
  assert.ok(hFormVacio.includes('data-acc="ver-rutas" disabled'));

  js(`{
    globalThis.__origFetch5D = globalThis.fetch;
    dspDestino = '';
    bentoMapaCache = {};
    bentoEstado.preparativo = { origen_icao: 'SKMD', destino_icao: 'SKUI', checklist: [{ id: 'c1', titulo: 'Check', ok: true }] };
    bentoEstado.slots = [{ slot_id: 1, etiqueta: 'S1' }];
    bentoMapaEstado = { abierto: false, cargando: false, error: null, desdeCache: false, aerolinea_icao: null, aerolinea_nombre: '', aeropuertos: [], rutas: [], filtroOrigen: null, zoom: 1, panX: 0, panY: 0 };
  }`);

  // 3. Errores diferenciados (404, 500, JSON inválido y red caída) NO mutan estado ni slots
  js(`globalThis.fetch = () => Promise.resolve({ ok: false, status: 404, json: () => Promise.resolve({}) });`);
  const r404 = await app.ctx.bentoAbrirMapaRutas('ZZZ');
  assert.equal(r404.ok, false);
  assert.match(js('bentoMapaUltimoError'), /no tiene red de rutas/i);
  assert.equal(js('bentoMapaEstado.abierto'), false);

  js(`globalThis.fetch = () => Promise.resolve({ ok: false, status: 500, json: () => Promise.resolve({}) });`);
  const r500 = await app.ctx.bentoAbrirMapaRutas('AVA');
  assert.equal(r500.ok, false);
  assert.match(js('bentoMapaUltimoError'), /HTTP 500/i);

  js(`globalThis.fetch = () => Promise.resolve({ ok: true, status: 200, json: () => Promise.reject(new SyntaxError('bad json')) });`);
  const rJson = await app.ctx.bentoAbrirMapaRutas('AVA');
  assert.equal(rJson.ok, false);
  assert.match(js('bentoMapaUltimoError'), /Respuesta inválida/i);

  js(`globalThis.fetch = () => Promise.reject(new Error('Offline'));`);
  const rNet = await app.ctx.bentoAbrirMapaRutas('AVA');
  assert.equal(rNet, null);
  assert.match(js('bentoMapaUltimoError'), /Sin conexión/i);
  assert.equal(js('bentoEstado.preparativo.origen_icao'), 'SKMD');
  assert.equal(js('bentoEstado.slots.length'), 1);

  // 4. Aerolínea válida con 0 rutas renderiza estado vacío limpio sin error fatal
  js(`globalThis.fetch = () => Promise.resolve({
    ok: true, status: 200,
    json: () => Promise.resolve({ ok: true, sin_rutas: true, aerolinea_icao: 'DLH', aerolinea_nombre: 'Lufthansa', aeropuertos: [], rutas: [] }),
  });`);
  const rVacia = await app.ctx.bentoAbrirMapaRutas('lufthansa');
  assert.equal(rVacia.ok, true);
  assert.ok(js('bentoHtmlMapaRutas(bentoMapaEstado)').includes('No hay rutas cargadas en el catálogo'));

  // 5. 200 OK abre mapa, filtra destinos, Ver todas limpia filtro y aplicar par rellena Nuevo viaje
  js(`globalThis.fetch = () => Promise.resolve({
    ok: true, status: 200,
    json: () => Promise.resolve({
      ok: true, aerolinea_icao: 'AVA', aerolinea_nombre: 'Avianca',
      aeropuertos: [
        { icao: 'SKBO', nombre: 'Bogotá', lat: 4.70, lon: -74.15 },
        { icao: 'SKRG', nombre: 'Rionegro', lat: 6.16, lon: -75.42 },
        { icao: 'SKCL', nombre: 'Cali', lat: 3.54, lon: -76.38 },
      ],
      rutas: [
        { origen_icao: 'SKBO', destino_icao: 'SKRG' },
        { origen_icao: 'SKRG', destino_icao: 'SKCL' },
      ],
    }),
  });`);
  const rOk = await app.ctx.bentoAbrirMapaRutas('avianca');
  assert.equal(rOk.ok, true);
  assert.equal(js('bentoMapaEstado.abierto'), true);

  js('bentoFiltrarMapaOrigen("SKBO");');
  const hFilt = js('bentoHtmlMapaRutas(bentoMapaEstado)');
  assert.ok(hFilt.includes('class="bento-ruta-arco activa" data-ruta-orig="SKBO" data-ruta-dest="SKRG"'));
  assert.ok(hFilt.includes('class="bento-ruta-arco atenuada" data-ruta-orig="SKRG" data-ruta-dest="SKCL"'));

  // Ver todas limpia filtro
  js('bentoFiltrarMapaOrigen(null);');
  assert.equal(js('bentoMapaEstado.filtroOrigen'), null);

  // Seleccionar par rellena campos de Nuevo viaje (#dsp-pos / #dsp-dest) y preserva checklist
  js(`{
    const mockPos = { value: '' };
    const mockDest = { value: '' };
    const origGet = document.getElementById;
    document.getElementById = id => id === 'dsp-pos' ? mockPos : (id === 'dsp-dest' ? mockDest : origGet.call(document, id));
    bentoAplicarParRuta('SKBO', 'SKRG');
    document.getElementById = origGet;
    globalThis.__posVal = mockPos.value;
    globalThis.__destVal = mockDest.value;
  }`);
  assert.equal(js('__posVal'), 'SKBO');
  assert.equal(js('__destVal'), 'SKRG');
  assert.equal(js('dspDestino'), 'SKRG');
  assert.equal(js('bentoEstado.preparativo.origen_icao'), 'SKBO');
  assert.equal(js('bentoEstado.preparativo.destino_icao'), 'SKRG');
  assert.equal(js('bentoEstado.preparativo.checklist.length'), 1);
  assert.equal(js('bentoMapaEstado.abierto'), false);

  js(`globalThis.fetch = globalThis.__origFetch5D;`);
});

test('Paso 5G/5G.1: botón solo-icono fuera de <label>, ancho select preservado, resize rAF, zoom/pan/reset y caché local', async () => {
  const fs = require('node:fs');
  const path = require('node:path');
  const cssMain = fs.readFileSync(path.join(__dirname, '..', 'static', 'css', 'main.css'), 'utf8');
  assert.ok(cssMain.includes('flex:1 1 auto; min-width:0;') && cssMain.includes('flex:0 0 40px; width:40px; height:40px;'));

  // 1. El botón solo-icono NO está envuelto en <label> (evita bug táctil en Safari iPadOS)
  const hForm = js(`dspHtmlForm({ estado: {}, flota: { aerolineas: [{ slug: 'avianca', nombre: 'Avianca', red: true, tipos: [] }] } })`);
  assert.ok(hForm.includes('<label for="dsp-aero">') && hForm.includes('data-acc="ver-rutas"'));
  assert.ok(!/<label\b[^>]*>(?:(?!<\/label>).)*data-acc="ver-rutas"/s.test(hForm));

  // 2. Zoom (+ / - / clamps 1..6), paneo acotado y reset de vista + resize rAF
  js(`{
    bentoMapaEstado = {
      abierto: true, cargando: false, error: null, desdeCache: false,
      aerolinea_icao: 'AVA', aerolinea_nombre: 'Avianca',
      aeropuertos: [
        { icao: 'SKBO', nombre: 'Bogotá', lat: 4.70, lon: -74.15 },
        { icao: 'SKRG', nombre: 'Rionegro', lat: 6.16, lon: -75.42 },
      ],
      rutas: [{ origen_icao: 'SKBO', destino_icao: 'SKRG' }],
      filtroOrigen: null, zoom: 1, panX: 0, panY: 0,
    };
  }`);
  // Paso 5G.2 / 5H: asset offline desacoplado en static/data/mundo_continentes.json + contenedor Mapbox GL + escala acoplada al zoom
  const mundoJson = JSON.parse(fs.readFileSync(path.join(__dirname, '..', 'static', 'data', 'mundo_continentes.json'), 'utf8'));
  app.ctx.bentoEstablecerMundoOffline(mundoJson);
  const hMapa = js('bentoHtmlMapaRutas(bentoMapaEstado)');
  assert.ok(hMapa.includes('bento-rutas-visor') && hMapa.includes('data-mapa-zoom="in"') && hMapa.includes('data-mapa-zoom="out"') && hMapa.includes('data-mapa-zoom="reset"'));

  assert.equal(js('bentoMapaAjustarZoom(2)'), 2);
  assert.equal(js('bentoMapaAjustarZoom(10)'), 16);  // tope maxZoom = 16
  js('bentoMapaPanear(50, -30, 640, 360);');
  assert.notEqual(js('bentoMapaEstado.panX'), 0);
  js('bentoMapaResetVista();');
  assert.equal(js('bentoMapaEstado.zoom'), 1);
  assert.equal(js('bentoMapaEstado.panX'), 0);
  assert.equal(js('bentoMapaEstado.panY'), 0);

  assert.ok(hMapa.includes('id="bento-rutas-mapbox"') && hMapa.includes('data-capa="mapamundi"') && hMapa.includes('class="bento-mundo-tierra"'));
  assert.ok(hMapa.includes('data-capa="rutas"') && hMapa.includes('data-capa="aeropuertos"'));
  const vb1 = js('bentoMapaViewBox({ zoom: 1, panX: 0, panY: 0 })');
  const vb4 = js('bentoMapaViewBox({ zoom: 4, panX: 0, panY: 0 })');
  assert.equal(vb4.vw, vb1.vw / 4);
  assert.equal(vb4.vh, vb1.vh / 4);
  const geo = js('bentoMapaGlGeoJson(bentoMapaEstado)');
  assert.equal(geo.rutas.features.length, 1);
  assert.equal(geo.aps.features.length, 2);

  // rAF resize invocado sin errores
  js(`{
    globalThis.__rafCalls = 0;
    const origRaf = globalThis.requestAnimationFrame;
    globalThis.requestAnimationFrame = fn => { globalThis.__rafCalls++; fn(); };
    bentoMapaRedimensionar();
    globalThis.requestAnimationFrame = origRaf;
  }`);
  assert.equal(js('__rafCalls'), 1);

  // 3. Fallback de caché local válida si cae la red tras una carga previa
  js(`{
    globalThis.__origFetch5G = globalThis.fetch;
    bentoMapaCache = { AVA: { ok: true, aerolinea_icao: 'AVA', aerolinea_nombre: 'Avianca', aeropuertos: [{ icao: 'SKBO', nombre: 'Bogotá', lat: 4.7, lon: -74.15 }, { icao: 'SKRG', nombre: 'Rionegro', lat: 6.16, lon: -75.42 }], rutas: [{ origen_icao: 'SKBO', destino_icao: 'SKRG' }] } };
    globalThis.fetch = () => Promise.reject(new Error('Offline'));
  }`);
  const rCache = await app.ctx.bentoAbrirMapaRutas('AVA');
  assert.equal(rCache.ok, true);
  assert.equal(js('bentoMapaEstado.desdeCache'), true);
  assert.equal(js('bentoMapaEstado.abierto'), true);
  js(`globalThis.fetch = globalThis.__origFetch5G; bentoLimpiarCacheRutas();`);
});

test('Paso 5H: caché con timestamp y fallback sin conexión, asset offline desacoplado, click fantasma, prevalidación y visibilidad hub', async () => {
  const fs = require('node:fs');
  const path = require('node:path');

  // 1. Asset de continentes desacoplado en static/data/mundo_continentes.json (no embebido en despacho.js)
  const despachoSrc = fs.readFileSync(path.join(__dirname, '..', 'static', 'js', 'despacho.js'), 'utf8');
  assert.ok(!despachoSrc.includes('const BENTO_MUNDO_CONTINENTES ='));
  const mundoRaw = JSON.parse(fs.readFileSync(path.join(__dirname, '..', 'static', 'data', 'mundo_continentes.json'), 'utf8'));
  assert.ok(Array.isArray(mundoRaw.continentes) && mundoRaw.continentes.length >= 10);

  js(`{
    globalThis.__origFetch5H = globalThis.fetch;
    bentoMundoContinentes = null;
    bentoMundoPolisHtml = null;
    bentoMundoPromesa = null;
    globalThis.__mundoFetchCount = 0;
  }`);
  app.ctx.__mundoPayload = mundoRaw;
  js(`globalThis.fetch = url => {
    if (String(url).includes('/static/data/mundo_continentes.json')) {
      globalThis.__mundoFetchCount++;
      return Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve(globalThis.__mundoPayload) });
    }
    return Promise.resolve({ ok: false, status: 500, json: () => Promise.resolve({}) });
  };`);
  const resMundo1 = await app.ctx.bentoCargarMundoOffline();
  const resMundo2 = await app.ctx.bentoCargarMundoOffline();
  assert.equal(resMundo1.length, mundoRaw.continentes.length);
  assert.equal(resMundo2.length, mundoRaw.continentes.length);
  assert.equal(js('__mundoFetchCount'), 1); // cacheado en memoria tras primera carga

  // 2. Caché con timestamp en localStorage + memoria y fallback ante !r.ok y red caída sin mutar estado/slots
  js(`{
    bentoLimpiarCacheRutas();
    bentoEstado.preparativo = { origen_icao: 'SKBO', destino_icao: 'SKRG', checklist: [{ id: 'c1', titulo: 'Check', ok: true }] };
    bentoEstado.slots = [{ slot_id: 1, etiqueta: 'S1' }, { slot_id: 2, etiqueta: 'S2' }];
    globalThis.__avisos5H = [];
    globalThis.__origAviso5H = aeroAviso;
    aeroAviso = (tit, txt) => { globalThis.__avisos5H.push(tit + ':' + txt); };
  }`);
  const redAvianca = {
    ok: true,
    aerolinea_icao: 'AVA',
    aerolinea_nombre: 'Avianca',
    aeropuertos: [
      { icao: 'SKBO', nombre: 'Bogotá', lat: 4.70, lon: -74.15 },
      { icao: 'SKRG', nombre: 'Rionegro', lat: 6.16, lon: -75.42 },
    ],
    rutas: [{ origen_icao: 'SKBO', destino_icao: 'SKRG' }],
  };
  app.ctx.__redAvianca = redAvianca;
  js(`globalThis.fetch = url => {
    if (String(url).includes('/api/despacho/rutas_aerolinea')) {
      return Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve(globalThis.__redAvianca) });
    }
    return Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve(globalThis.__mundoPayload) });
  };`);
  const okRed = await app.ctx.bentoAbrirMapaRutas('avianca');
  assert.equal(okRed.ok, true);
  const entradaCache = js('bentoLeerCacheRutas("AVA")');
  assert.ok(entradaCache && typeof entradaCache.ts === 'number' && entradaCache.ts > 0);
  // Persiste en localStorage incluso si limpiamos la memoria
  js('bentoMapaCache = {};');
  const desdeLs = js('bentoLeerCacheRutas("avianca")');
  assert.ok(desdeLs && desdeLs.data && desdeLs.data.aerolinea_icao === 'AVA' && desdeLs.ts > 0);

  // Fallo !r.ok (HTTP 500) -> muestra caché con aviso explícito "Mostrando caché (sin conexión)" y sin mutar slots/preparativo
  js(`globalThis.fetch = () => Promise.resolve({ ok: false, status: 500, json: () => Promise.resolve({ ok: false }) });`);
  const fb500 = await app.ctx.bentoAbrirMapaRutas('avianca');
  assert.equal(fb500.ok, true);
  assert.equal(js('bentoMapaEstado.desdeCache'), true);
  assert.equal(js('bentoMapaEstado.avisoCache'), 'Mostrando caché (sin conexión)');
  assert.ok(js('bentoHtmlMapaRutas(bentoMapaEstado)').includes('Mostrando caché (sin conexión)'));
  assert.equal(js('bentoEstado.slots.length'), 2);
  assert.equal(js('bentoEstado.preparativo.origen_icao'), 'SKBO');

  // Fallo de red (reject) -> también muestra caché con aviso explícito sin mutar slots
  js(`globalThis.fetch = () => Promise.reject(new Error('Sin red'));`);
  const fbNet = await app.ctx.bentoAbrirMapaRutas('AVA');
  assert.equal(fbNet.ok, true);
  assert.equal(js('bentoMapaEstado.avisoCache'), 'Mostrando caché (sin conexión)');
  assert.ok(js('__avisos5H').some(a => a.includes('Mostrando caché (sin conexión)')));
  assert.equal(js('bentoEstado.slots.length'), 2);

  // 3. Bloqueo de click fantasma tras long-press (soltar no dispara Continuar / cargar)
  js(`{
    globalThis.__cargas5H = 0;
    globalThis.__origRest5H = bentoRestaurarSlot;
    bentoRestaurarSlot = () => { globalThis.__cargas5H++; };
    const origSetTimeout = globalThis.setTimeout;
    let cb = null;
    globalThis.setTimeout = fn => { cb = fn; return 777; };
    bentoIniciarLongPress(2, 50, 50, null);
    cb();
    globalThis.setTimeout = origSetTimeout;
    globalThis.__prevDef = false;
    const evFantasma = {
      target: { closest: sel => sel === '[data-bento-cargar]' ? { dataset: { bentoCargar: '2' } } : null },
      preventDefault: () => { globalThis.__prevDef = true; },
      stopPropagation: () => {},
    };
    globalThis.__clickRes1 = bentoManejarClickSavesModal(evFantasma, {});
    // Un segundo toque intencional sí dispara Continuar
    globalThis.__clickRes2 = bentoManejarClickSavesModal(evFantasma, {});
    bentoRestaurarSlot = globalThis.__origRest5H;
  }`);
  assert.equal(js('__clickRes1'), false);
  assert.equal(js('__prevDef'), true);
  assert.equal(js('__clickRes2'), true);
  assert.equal(js('__cargas5H'), 1);

  // 4. Prevalidación visual en Nuevo viaje (par válido vs fuera de red) sin bloquear botón Asignar vuelo
  const parOk = js('dspValidarParEnRed("avianca", "SKBO", "SKRG")');
  const parMal = js('dspValidarParEnRed("avianca", "SKBO", "KJFK")');
  assert.equal(parOk.estado, 'valida');
  assert.equal(parMal.estado, 'no_valida');
  js('dspAerolinea = "avianca"; dspDestino = "SKRG";');
  const hFormVal = js(`dspHtmlForm({ estado: { posicion: 'SKBO' }, flota: { aerolineas: [{ slug: 'avianca', nombre: 'Avianca', red: true, tipos: [] }] } })`);
  assert.ok(hFormVal.includes('data-par-estado="valida"'));
  js('dspDestino = "KJFK";');
  const hFormNoVal = js(`dspHtmlForm({ estado: { posicion: 'SKBO' }, flota: { aerolineas: [{ slug: 'avianca', nombre: 'Avianca', red: true, tipos: [] }] } })`);
  assert.ok(hFormNoVal.includes('data-par-estado="no_valida"'));
  assert.ok(hFormNoVal.includes('data-acc="asignar"') && !hFormNoVal.includes('data-acc="asignar" disabled'));

  // 5. Alternancia de visibilidad del hub sin tocar #aero-btn, #aero-modal ni #aero-aviso
  js(`{
    bentoEstado.vueloLibreActivo = false;
    bentoActualizarEstado(true, true, false);
  }`);
  assert.equal(js('bentoEstado.visible'), true);
  assert.equal(js('bentoEstado.estadoSim'), 'En menú / Permanencia');
  js('bentoActualizarEstado(false, true, false);');
  assert.equal(js('bentoEstado.visible'), false);
  assert.equal(js('bentoEstado.estadoSim'), 'En vuelo');

  // Limpieza de mocks
  js(`{
    globalThis.fetch = globalThis.__origFetch5H;
    aeroAviso = globalThis.__origAviso5H;
    dspOrigen = '';
    dspDestino = '';
    bentoLimpiarCacheRutas();
  }`);
});

test('Paso 5H.2: Usar como origen actualiza Origen, limpia Destino igual, filtra, refresca #dsp-par-estado, cierra modal y no se bloquea por LP ni drag', async () => {
  const fs = require('node:fs');
  const path = require('node:path');
  const htmlIdx = fs.readFileSync(path.join(__dirname, '..', 'templates', 'index.html'), 'utf8');
  const cssMain = fs.readFileSync(path.join(__dirname, '..', 'static', 'css', 'main.css'), 'utf8');

  // 1. Aislamiento intacto de #aero-btn, #aero-modal y #aero-aviso + telemetría oculta cuando hub visible
  assert.ok(htmlIdx.includes('id="aero-btn"') && htmlIdx.includes('id="aero-modal"') && htmlIdx.includes('id="aero-aviso"'));
  assert.ok(htmlIdx.indexOf('id="bento-rutas-modal"') < htmlIdx.indexOf('id="aero-modal"'));
  assert.ok(cssMain.includes('body.bento-activo #dock-pila'));
  assert.ok(cssMain.includes('.bento-hero-libre{ background-image:url(\'/static/img/1.jpeg\')'));
  assert.ok(cssMain.includes('.bento-hero-linea{ background-image:url(\'/static/img/2.jpeg\')'));

  // 2. Preparar estado de red, caché, DOM simulado de Nuevo viaje y slots intactos
  js(`{
    globalThis.__origFetch5H2 = globalThis.fetch;
    globalThis.__fetchCalls5H2 = [];
    globalThis.fetch = (url, opts) => {
      globalThis.__fetchCalls5H2.push({ url: String(url), method: (opts && opts.method) || 'GET' });
      return Promise.resolve({ ok: false, status: 500, json: () => Promise.resolve({ ok: false }) });
    };
    bentoLimpiarCacheRutas();
    const red = {
      ok: true,
      aerolinea_icao: 'AVA',
      aerolinea_nombre: 'Avianca',
      aeropuertos: [
        { icao: 'SKBO', nombre: 'Bogotá', lat: 4.70, lon: -74.15 },
        { icao: 'SKRG', nombre: 'Rionegro', lat: 6.16, lon: -75.42 },
        { icao: 'SKCL', nombre: 'Cali', lat: 3.54, lon: -76.38 },
      ],
      rutas: [
        { origen_icao: 'SKBO', destino_icao: 'SKRG' },
        { origen_icao: 'SKRG', destino_icao: 'SKCL' },
      ],
    };
    bentoGuardarCacheRutas('avianca', red);
    bentoMapaEstado = {
      abierto: true, cargando: false, error: null, desdeCache: false, cacheTs: Date.now(), avisoCache: null,
      mapaBase: 'offline_mundo', aerolinea_icao: 'AVA', aerolinea_nombre: 'Avianca',
      aeropuertos: red.aeropuertos, rutas: red.rutas, filtroOrigen: 'SKBO',
      zoom: 2, panX: 0, panY: 0, baseZoom: 2, basePanX: 0, basePanY: 0,
    };
    bentoEstado.preparativo = { origen_icao: 'SKMD', destino_icao: 'SKBO', checklist: [{ id: 'c1', titulo: 'Check', ok: true }] };
    bentoEstado.slots = [{ slot_id: 1, etiqueta: 'S1' }, { slot_id: 2, etiqueta: 'S2' }];
    dspAerolinea = 'avianca';
    dspOrigen = 'SKMD';
    dspDestino = 'SKBO'; // igual al nuevo origen -> debe limpiarse
  }`);

  // Verificar que el botón tiene type="button" y el filtro de salidas desde SKBO atenúa otras rutas y lista SKRG
  const hPie = js('bentoHtmlMapaRutas(bentoMapaEstado)');
  assert.ok(hPie.includes('<button class="dsp-btn dsp-prim" type="button" data-mapa-usar-origen="SKBO">Usar como origen</button>'));
  assert.ok(hPie.includes('class="bento-ruta-arco activa" data-ruta-orig="SKBO" data-ruta-dest="SKRG"'));
  assert.ok(hPie.includes('class="bento-ruta-arco atenuada" data-ruta-orig="SKRG" data-ruta-dest="SKCL"'));
  assert.ok(hPie.includes('data-mapa-dest="SKRG"'));

  // 3. Activar bloqueo post-long-press de slots Y drag previo en el mapa -> "Usar como origen" NO debe quedar bloqueado
  js(`{
    bentoLp.disparado = true;
    bentoLp.bloquearClickHasta = Date.now() + 5000;
    bentoMapaDrag.movido = true;
    bentoMapaDrag.movidoHasta = Date.now() + 5000;

    globalThis.__evPos = [];
    globalThis.__evDest = [];
    const mockAero = { value: 'avianca' };
    const mockPos = { value: 'SKMD', dispatchEvent: ev => globalThis.__evPos.push(ev.type) };
    const mockDest = { value: 'SKBO', dispatchEvent: ev => globalThis.__evDest.push(ev.type) };
    const mockPar = { dataset: {}, className: '', textContent: '' };
    const origGet = document.getElementById;
    document.getElementById = id => {
      if (id === 'dsp-aero') return mockAero;
      if (id === 'dsp-pos') return mockPos;
      if (id === 'dsp-dest') return mockDest;
      if (id === 'dsp-par-estado') return mockPar;
      return origGet.call(document, id);
    };
    const evClickUsar = {
      target: {
        closest: sel => sel === '[data-mapa-usar-origen]'
          ? { dataset: { mapaUsarOrigen: 'SKBO' } }
          : null,
      },
    };
    globalThis.__resUsarOrigen = bentoManejarClickMapa(evClickUsar, {});

    // 4. Ahora elegir destino SKRG desde el chip del mapa -> rellena Destino y actualiza #dsp-par-estado a "valida"
    bentoMapaEstado.abierto = true;
    bentoMapaEstado.filtroOrigen = 'SKBO';
    const evClickDest = {
      target: {
        closest: sel => sel === '[data-mapa-dest]'
          ? { dataset: { mapaDest: 'SKRG' } }
          : null,
      },
    };
    globalThis.__resDestVal = bentoManejarClickMapa(evClickDest, {});
    globalThis.__parEstadoVal = mockPar.dataset.parEstado;
    globalThis.__posDespues = mockPos.value;
    globalThis.__destDespues = mockDest.value;

    // Destino fuera de red -> #dsp-par-estado pasa a "no_valida"
    mockDest.value = 'KJFK';
    dspDestino = 'KJFK';
    dspActualizarPrevalidacion();
    globalThis.__parEstadoNoVal = mockPar.dataset.parEstado;

    document.getElementById = origGet;
  }`);

  // Validaciones estrictas
  assert.equal(js('__resUsarOrigen'), true);
  assert.equal(js('dspOrigen'), 'SKBO');
  assert.equal(js('__posDespues'), 'SKBO');
  assert.ok(js('__evPos').includes('input') && js('__evPos').includes('change'));
  // Se limpió Destino (SKBO === SKBO) al pulsar Usar como origen y luego se aplicó SKRG
  assert.ok(js('__evDest').includes('input') && js('__evDest').includes('change'));
  assert.equal(js('__destDespues'), 'SKRG');
  assert.equal(js('__parEstadoVal'), 'valida');
  assert.equal(js('__parEstadoNoVal'), 'no_valida');
  // Paso 6: Modal permanece abierto hasta pulsar "Aplicar y cerrar", filtro mantenido en SKBO, cero POST /api/jornada/preparativo, slots intactos
  assert.equal(js('bentoMapaEstado.abierto'), true);
  assert.equal(js('bentoMapaEstado.filtroOrigen'), 'SKBO');
  assert.equal(js('bentoAplicarYCerrarMapa()'), true);
  assert.equal(js('bentoMapaEstado.abierto'), false);
  assert.equal(js('bentoEstado.preparativo.origen_icao'), 'SKBO');
  assert.equal(js('bentoEstado.slots.length'), 2);
  assert.ok(!js('__fetchCalls5H2').some(c => c.url.includes('/api/jornada/preparativo')));
  // El bloqueo post-long-press de slots sigue intacto para su propio modal (no fue consumido por el mapa)
  assert.equal(js('bentoLp.disparado'), true);

  // 5. Error HTTP !r.ok o de red en bentoEnviarPreparativo y bentoEliminarSlot NO muta preparativo ni slots
  const prevOrig = js('bentoEstado.preparativo.origen_icao');
  const prevSlots = js('bentoEstado.slots.length');
  await app.ctx.bentoEnviarPreparativo({ origen_icao: 'KJFK', destino_icao: 'EGLL' });
  await app.ctx.bentoEliminarSlot(1);
  assert.equal(js('bentoEstado.preparativo.origen_icao'), prevOrig);
  assert.equal(js('bentoEstado.slots.length'), prevSlots);

  js(`globalThis.fetch = () => Promise.reject(new Error('Offline'));`);
  await app.ctx.bentoEnviarPreparativo({ origen_icao: 'KJFK', destino_icao: 'EGLL' });
  await app.ctx.bentoEliminarSlot(1);
  assert.equal(js('bentoEstado.preparativo.origen_icao'), prevOrig);
  assert.equal(js('bentoEstado.slots.length'), prevSlots);

  // Limpieza
  js(`{
    globalThis.fetch = globalThis.__origFetch5H2;
    bentoLp.disparado = false;
    bentoLp.bloquearClickHasta = 0;
    bentoMapaDrag.movido = false;
    bentoMapaDrag.movidoHasta = 0;
    dspOrigen = '';
    dspDestino = '';
    bentoLimpiarCacheRutas();
  }`);
});

test('Auditoría completa: sincronización perfil carrera/casual_hermano, .hist-tab aislado, destino en asignar, !r.ok, borrador hub y Escape/accesibilidad', async () => {
  const fs = require('node:fs');
  const path = require('node:path');
  const toolsSrc = fs.readFileSync(path.join(__dirname, '..', 'static', 'js', 'tools-ui.js'), 'utf8');
  const geoSrc = fs.readFileSync(path.join(__dirname, '..', 'static', 'js', 'geo-utils.js'), 'utf8');
  const fpSrc = fs.readFileSync(path.join(__dirname, '..', 'static', 'js', 'flightplan.js'), 'utf8');
  const htmlIdx = fs.readFileSync(path.join(__dirname, '..', 'templates', 'index.html'), 'utf8');

  // 1. ALTA #2: tools-ui.js acota .hist-tab a #hist-modal (nunca toca #aero-tabs) y delega #hist-body / #st-body sin onclick inline
  assert.ok(!toolsSrc.includes("querySelectorAll('.hist-tab')"));
  assert.ok(toolsSrc.includes("querySelectorAll('#hist-modal .hist-tab')"));
  assert.ok(!toolsSrc.includes('onclick="abrirVuelo(') && !toolsSrc.includes('onclick="cmd('));
  assert.ok(toolsSrc.includes('data-hist-id') && toolsSrc.includes('data-st-cmd'));

  // 2. ALTA #1: bentoSincronizarPerfil cambia perfil y recarga slots del perfil correcto sin mezclar carrera vs casual_hermano
  js(`{
    globalThis.__origFetchAud = globalThis.fetch;
    globalThis.__urlsAud = [];
    globalThis.fetch = (url, opts) => {
      globalThis.__urlsAud.push({ url: String(url), body: opts && opts.body ? JSON.parse(opts.body) : null });
      if (String(url).includes('/api/jornada/saves')) {
        return Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve({ ok: true, perfil: 'casual_hermano', slots: [], ultimo_slot_abierto: null }) });
      }
      if (String(url).includes('/api/despacho/asignar')) {
        return Promise.resolve({ ok: false, status: 500, json: () => Promise.resolve({ ok: false, motivo: 'Fallo controlado' }) });
      }
      return Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve({ ok: true }) });
    };
  }`);
  assert.equal(js('bentoSincronizarPerfil("casual_hermano")'), true);
  assert.equal(js('bentoEstado.perfil'), 'casual_hermano');
  assert.ok(js('__urlsAud').some(u => u.url.includes('/api/jornada/saves?perfil=casual_hermano')));
  assert.equal(js('bentoSincronizarPerfil("invalido")'), false);

  // 3. ALTA #3 + MEDIA #7: dspAccion('asignar') envía destino opcional y dspPedir no muta dspDatos ante HTTP 500
  js(`{
    dspDatos = { ok: true, estado: { aerolinea: 'avianca', posicion: 'SKBO' }, flota: { existe: true, aerolineas: [] } };
    dspAerolinea = 'avianca';
    dspOrigen = 'SKBO';
    dspDestino = 'SKRG';
    const mockAero = { value: 'avianca' };
    const mockPos = { value: 'SKBO' };
    const mockDest = { value: 'SKRG' };
    const mockTipo = { value: 'A320' };
    const origGet = document.getElementById;
    document.getElementById = id => {
      if (id === 'dsp-aero') return mockAero;
      if (id === 'dsp-pos') return mockPos;
      if (id === 'dsp-dest') return mockDest;
      if (id === 'dsp-tipo') return mockTipo;
      return origGet.call(document, id);
    };
    dspAccion({ dataset: { acc: 'asignar' } });
    document.getElementById = origGet;
  }`);
  await new Promise(r => setTimeout(r, 15));
  const callAsig = js('__urlsAud').find(u => u.url.includes('/api/despacho/asignar'));
  assert.ok(callAsig && callAsig.body && callAsig.body.destino === 'SKRG' && callAsig.body.posicion === 'SKBO');
  assert.equal(js('dspDatos.estado.posicion'), 'SKBO'); // no mutado ante 500

  // 4. MEDIA #4 y #5: borrador de inputs en hub preservado y aviso inline en modal de saves
  js(`{
    bentoEstado.borrador = { origen_icao: 'SKMD', destino_icao: 'SKUI', aerolinea_icao: 'NSE', avion_icao: 'AT42', modo_jornada: 'vuelo_rapido', combustible_objetivo_kg: '2200', peso_carga_borrador_kg: '3500' };
    bentoEstado.avisoSaves = 'Sin conexión; no se eliminó el slot.';
  }`);
  const hHubBor = js('bentoHtmlHub(bentoEstado)');
  assert.ok(hHubBor.includes('value="SKMD"') && hHubBor.includes('value="SKUI"') && hHubBor.includes('value="AT42"'));
  const hSavAv = js('bentoHtmlSavesModal(bentoEstado)');
  assert.ok(hSavAv.includes('class="bento-modal-aviso"') && hSavAv.includes('Sin conexión; no se eliminó el slot.'));

  // 5. MEDIA #6 + BAJA #8/#9: geo-utils incluye modales nuevos, time-modal sin alert() y con backdrop, botones y cierres accesibles
  assert.ok(geoSrc.includes("'aero-modal','bento-hub','bento-rutas-modal','bento-saves-modal'"));
  assert.ok(!fpSrc.includes("alert('No se pudo cambiar la hora") && fpSrc.includes("e.target.id==='time-modal'"));
  assert.ok(htmlIdx.includes('id="aero-close" role="button" tabindex="0" aria-label="Cerrar"'));
  assert.ok(htmlIdx.includes('<button id="aero-btn" class="glass" type="button"'));
  assert.ok(toolsSrc.includes("if(e.key!=='Escape') return;"));

  // 6. MEDIA nuevos: hidratación inicial de perfil antes del primer polling, botón saves en vivo y focus-trap Tab
  js(`{
    globalThis.__urlsInit = [];
    globalThis.fetch = url => {
      globalThis.__urlsInit.push(String(url));
      if (String(url).includes('/api/cabina')) {
        return Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve({ pasajeros: { perfil_vuelo: 'casual_hermano' } }) });
      }
      return Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve({ ok: true, perfil: 'casual_hermano', slots: [{ slot_id: 1, etiqueta: 'CH1' }], ultimo_slot_abierto: 1 }) });
    };
    bentoEstado.perfil = 'carrera';
  }`);
  await app.ctx.bentoInicializarPerfilSaves();
  assert.equal(js('bentoEstado.perfil'), 'casual_hermano');
  assert.ok(js('__urlsInit').some(u => u.includes('/api/jornada/saves?perfil=casual_hermano')));
  assert.ok(js('bentoHtmlSavesBtn(bentoEstado)').includes('Continuar guardado') && js('bentoHtmlSavesBtn(bentoEstado)').includes('1/5'));

  // Focus-trap Tab en modal (vuelve al primero al llegar al último)
  js(`{
    let focoEn = null;
    const b1 = { classList: { contains: () => false }, focus: () => { focoEn = 'b1'; } };
    const b2 = { classList: { contains: () => false }, focus: () => { focoEn = 'b2'; } };
    const mockModal = { querySelectorAll: () => [b1, b2], contains: el => el === b1 || el === b2 };
    const origAct = Object.getOwnPropertyDescriptor(document, 'activeElement');
    Object.defineProperty(document, 'activeElement', { configurable: true, get: () => b2 });
    let prev = false;
    bentoAtraparTabModal({ key: 'Tab', shiftKey: false, preventDefault: () => { prev = true; } }, mockModal);
    if (origAct) Object.defineProperty(document, 'activeElement', origAct); else delete document.activeElement;
    globalThis.__tabFoco = focoEn;
    globalThis.__tabPrev = prev;
  }`);
  assert.equal(js('__tabFoco'), 'b1');
  assert.equal(js('__tabPrev'), true);

  // Limpieza
  js(`{
    globalThis.fetch = globalThis.__origFetchAud;
    bentoEstado.perfil = 'carrera';
    bentoEstado.slots = [];
    bentoEstado.borrador = null;
    bentoEstado.avisoSaves = null;
    dspOrigen = '';
    dspDestino = '';
  }`);
});

test('Cierre de los 11 huecos UX: Usar como destino, pre-filtro origen, Inspeccionar, Hub completo, cambio piloto y aero-cerrar', async () => {
  const fs = require('node:fs');
  const path = require('node:path');
  const cabSrc = fs.readFileSync(path.join(__dirname, '..', 'static', 'js', 'cabina.js'), 'utf8');
  const paxSrc = fs.readFileSync(path.join(__dirname, '..', 'static', 'js', 'pasajeros.js'), 'utf8');
  const pfSrc = fs.readFileSync(path.join(__dirname, '..', 'static', 'js', 'perfiles.js'), 'utf8');

  // 1. Hueco #1: Usar como destino en mapa de rutas + pre-filtro desde #dsp-pos + bloqueo destino == origen
  js(`{
    globalThis.__origFetchH11 = globalThis.fetch;
    bentoLimpiarCacheRutas();
    const red = {
      ok: true, aerolinea_icao: 'AVA', aerolinea_nombre: 'Avianca',
      aeropuertos: [
        { icao: 'SKBO', nombre: 'Bogotá', lat: 4.70, lon: -74.15 },
        { icao: 'SKRG', nombre: 'Rionegro', lat: 6.16, lon: -75.42 },
        { icao: 'KJFK', nombre: 'New York', lat: 40.64, lon: -73.78 },
      ],
      rutas: [{ origen_icao: 'SKBO', destino_icao: 'SKRG' }],
    };
    bentoGuardarCacheRutas('avianca', red);
    dspAerolinea = 'avianca';
    dspOrigen = 'SKBO';
    dspDestino = '';
    bentoAplicarEstadoMapa(red, { desdeCache: false });
  }`);
  // Pre-filtra automáticamente SKBO al abrir
  assert.equal(js('bentoMapaEstado.filtroOrigen'), 'SKBO');
  const hPieD = js('bentoHtmlMapaRutasPie(bentoMapaEstado)');
  assert.ok(hPieD.includes('data-mapa-usar-origen="SKBO"') && hPieD.includes('data-mapa-usar-destino="SKBO"'));

  // Tocar "Usar como destino" en SKBO (igual al origen actual) -> rechazado sin cerrar ni mutar dspDestino
  assert.equal(js('bentoUsarComoDestino("SKBO")'), false);
  assert.equal(js('dspDestino'), '');

  // Tocar "Usar como destino" en KJFK (fuera de red) vía delegación -> fija destino, refresca #dsp-par-estado y cierra modal
  js(`{
    globalThis.__evDest11 = [];
    const mockAero = { value: 'avianca' };
    const mockPos = { value: 'SKBO', dispatchEvent: () => {} };
    const mockDest = { value: '', dispatchEvent: ev => globalThis.__evDest11.push(ev.type) };
    const mockPar = { dataset: {}, className: '', textContent: '' };
    const origGet = document.getElementById;
    document.getElementById = id => {
      if (id === 'dsp-aero') return mockAero;
      if (id === 'dsp-pos') return mockPos;
      if (id === 'dsp-dest') return mockDest;
      if (id === 'dsp-par-estado') return mockPar;
      return origGet.call(document, id);
    };
    const evD = { target: { closest: sel => sel === '[data-mapa-usar-destino]' ? { dataset: { mapaUsarDestino: 'KJFK' } } : null } };
    globalThis.__okDest11 = bentoManejarClickMapa(evD, {});
    globalThis.__destVal11 = mockDest.value;
    globalThis.__par11 = mockPar.dataset.parEstado;
    document.getElementById = origGet;
  }`);
  assert.equal(js('__okDest11'), true);
  assert.equal(js('__destVal11'), 'KJFK');
  assert.equal(js('dspDestino'), 'KJFK');
  assert.ok(js('__evDest11').includes('input') && js('__evDest11').includes('change'));
  assert.equal(js('__par11'), 'no_valida');
  // Paso 6: el modal permanece abierto hasta pulsar "Aplicar y cerrar"
  assert.equal(js('bentoMapaEstado.abierto'), true);
  js(`{
    const evAp = { target: { closest: sel => sel === '[data-mapa-acc]' ? { dataset: { mapaAcc: 'aplicar' } } : null } };
    bentoManejarClickMapa(evAp, {});
  }`);
  assert.equal(js('bentoMapaEstado.abierto'), false);

  // 2. Huecos #3, #4, #5 y #6: Carga / Payload (kg), aerolíneas de flota en #bento-aero, botón entrar-linea, Volver al Hub e Inspeccionar
  js(`{
    dspDatos = { ok: true, estado: {}, flota: { existe: true, aerolineas: [{ slug: 'iberia', nombre: 'Iberia', red: true, tipos: [] }] } };
    bentoEstado.preparativo = { origen_icao: 'SKBO', destino_icao: 'SKRG', checklist: [{ id: 'c1', titulo: 'Plan listo', ok: true }] };
  }`);
  const hHub11 = js('bentoHtmlHub(bentoEstado)');
  assert.ok(hHub11.includes('Carga / Payload (kg)') && !hHub11.includes('Carga de combustible (kg)'));
  assert.ok(hHub11.includes('Iberia') && hHub11.includes('data-bento-acc="entrar-linea"'));
  const hDsp11 = js('dspHtml(dspDatos)');
  // 2026-12-21: sin viaje activo no se muestra Guardar jornada (solo Volver al Hub)
  assert.ok(!hDsp11.includes('data-acc="guardar-jornada"') && hDsp11.includes('data-acc="abrir-hub"'));

  // Inspeccionar slot muestra ficha .bento-slot-detalle sin cerrar modal ni mutar viaje
  js(`{
    bentoEstado.savesAbierto = true;
    bentoEstado.slots = [{ slot_id: 1, etiqueta: 'Turno 1', avion_icao: 'A320', aerolinea_icao: 'AVA', origen_icao: 'SKBO', destino_icao: 'SKRG' }];
    globalThis.fetch = () => Promise.resolve({
      ok: true, status: 200,
      json: () => Promise.resolve({
        ok: true, solo_lectura: true,
        slot: {
          slot_id: 1, etiqueta: 'Turno 1',
          aeronave_y_ruta: { avion_icao: 'A320', aerolinea_icao: 'AVA', origen_icao: 'SKBO', destino_icao: 'SKRG' },
          jornada: { indice_tramo_jornada: 2, total_tramos_jornada: 4 },
          turnaround_y_pesos: { etapa_turnaround: 'embarque', combustible_objetivo_kg: 5400 },
          cabina_y_pasajeros: { animo_promedio: 78 },
        },
      }),
    });
  }`);
  const rInsp = await app.ctx.bentoRestaurarSlot(1, null, true);
  assert.equal(rInsp.ok, true);
  assert.equal(js('bentoEstado.savesAbierto'), true);
  const hSavesDet = js('bentoHtmlSavesModal(bentoEstado)');
  assert.ok(hSavesDet.includes('class="bento-slot-detalle"') && hSavesDet.includes('5400 kg') && hSavesDet.includes('data-bento-cerrar-detalle="1"'));

  // 3. Hueco #7, #8, #9 y #11: dspAlCambiarPiloto limpia cachés, aero-cerrar en cabina.js y perfiles.js sincronizado
  js(`{
    dspHoja = { totales: { vuelos: 3 } };
    dspOrigen = 'SKBO';
    dspDestino = 'SKRG';
    globalThis.fetch = () => Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve({ ok: true, estado: {}, flota: { existe: true, aerolineas: [] } }) });
    dspAlCambiarPiloto();
  }`);
  assert.equal(js('dspHoja'), null);
  assert.equal(js('dspOrigen'), '');
  assert.equal(js('dspDestino'), '');
  assert.equal(js('bentoEstado.slotInspeccionado'), null);
  assert.ok(cabSrc.includes("document.addEventListener('aero-cerrar', limpiarAlCerrar)"));
  assert.ok(cabSrc.includes('cabTurnaroundOcultoClave'));
  assert.ok(pfSrc.includes('dspAlCambiarPiloto'));

  // Limpieza
  js(`{
    globalThis.fetch = globalThis.__origFetchH11;
    bentoEstado.preparativo = null;
    bentoEstado.slots = [];
    bentoEstado.savesAbierto = false;
    bentoEstado.slotInspeccionado = null;
    dspOrigen = '';
    dspDestino = '';
    bentoLimpiarCacheRutas();
  }`);
});

test('Paso 6: Turnaround en Viaje, Permanencia, Hub unificado, Barra Origen/Destino mapa, Pill Carrera|Casual y Guardar jornada real', async () => {
  js(`{
    globalThis.__origFetchP6 = globalThis.fetch;
    globalThis.__callsP6 = [];
    bentoEstado.perfil = 'carrera';
    bentoEstado.visible = true;
    bentoEstado.preparativo = {
      aerolinea_icao: 'AVA',
      origen_icao: 'SKBO',
      destino_icao: 'SKRG',
      modo_jornada: 'dia_normal',
      checklist: [{ id: 'c1', titulo: 'Plan listo', ok: true }],
    };
    bentoEstado.slots = [{ slot_id: 1, etiqueta: 'Carrera 1', avion_icao: 'A320', aerolinea_icao: 'AVA', origen_icao: 'SKBO', destino_icao: 'SKRG' }];
    dspDatos = { ok: true, estado: {}, flota: { existe: true, aerolineas: [{ slug: 'avianca', nombre: 'Avianca', red: true, tipos: [] }] } };
  }`);

  // 1. Hub: tarjeta renombrada "Modo Aerolínea / Carrera", pill Carrera|Casual y Guardar jornada deshabilitado sin viaje activo
  const hHubSinViaje = js('bentoHtmlHub(bentoEstado)');
  assert.ok(hHubSinViaje.includes('Modo Aerolínea / Carrera'));
  assert.ok(hHubSinViaje.includes('data-bento-perfil="carrera"') && hHubSinViaje.includes('data-bento-perfil="casual_hermano"'));
  assert.ok(hHubSinViaje.includes('data-bento-acc="guardar" disabled title="Sin viaje activo"'));
  const hDspSinViaje = js('dspHtml(dspDatos)');
  assert.ok(!hDspSinViaje.includes('data-acc="guardar-jornada"'));

  // 2. Con viaje activo: Guardar jornada habilitado con "Tramo 2/4" en Hub y Viaje, y Turnaround embebido en Viaje
  js(`{
    const mkTramo = (o, d, num) => ({
      vuelo: num, origen: o, origen_nombre: o, destino: d, destino_nombre: d,
      dist_nm: 116, bloque_min: 50, std: 28800, sta: 31800, estado: 'pendiente',
    });
    dspDatos = {
      ok: true,
      estado: {
        tramo: 1,
        viaje: {
          aerolinea: 'avianca', aerolinea_nombre: 'Avianca',
          tipo: 'A320', tipo_nombre: 'Airbus A320',
          tramos: [
            Object.assign(mkTramo('SKRG', 'SKBO', 'AV9209'), { estado: 'hecho' }),
            mkTramo('SKBO', 'SKRG', 'AV9210'),
            mkTramo('SKRG', 'SKCG', 'AV9211'),
            mkTramo('SKCG', 'SKBO', 'AV9212'),
          ],
        },
      },
      flota: { existe: true, aerolineas: [{ slug: 'avianca', nombre: 'Avianca', red: true, tipos: [] }] },
    };
    cabTurnaroundEstado = {
      etapa: 'embarque',
      etapas: ['llegada_cerrada', 'desembarque', 'carga_y_pesos', 'embarque', 'listo_despacho'],
      pasajeros: { pasajeros_desembarcan: 80, pasajeros_conexion: 15, pasajeros_embarcan_nuevos: 90, total_manifiesto_siguiente: 105 },
      combustible: { combustible_actual_kg: 3000, combustible_objetivo_kg: 4500, delta_combustible_kg: 1500, estimado: true },
      listas_verificacion: { puertas_ok: true, combustible_ok: true, manifiesto_ok: true, meteorologia_ok: true },
      fin_jornada: false,
    };
    cabTrError = null;
  }`);
  const hHubActivo = js('bentoHtmlHub(bentoEstado)');
  assert.ok(hHubActivo.includes('Guardar jornada (Tramo 2/4)'));
  assert.ok(!hHubActivo.includes('data-bento-acc="guardar" disabled'));
  const hViajeActivo = js('dspHtmlViaje(dspDatos.estado)');
  assert.ok(hViajeActivo.includes('Turnaround y despacho') && hViajeActivo.includes('data-etapa="embarque"'));
  const hDspActivo = js('dspHtml(dspDatos)');
  assert.ok(hDspActivo.includes('Guardar jornada (Tramo 2/4)'));

  // Error de turnaround muestra botón de reintento sin borrar el viaje activo
  js(`cabTurnaroundEstado = null; cabTrError = 'Error al cargar turnaround (HTTP 503).';`);
  const hViajeErr = js('dspHtmlViaje(dspDatos.estado)');
  assert.ok(hViajeErr.includes('data-cab-tr-reintentar="1"') && hViajeErr.includes('HTTP 503'));
  assert.ok(hViajeErr.includes('AV9210'), 'El vuelo activo permanece intacto ante error de turnaround');

  // Abrir pestaña Viaje con viaje activo dispara cabPedirTurnaround()
  js(`{
    globalThis.__origCabPedirTrP6 = cabPedirTurnaround;
    globalThis.__trViajeCalls = 0;
    if (typeof CustomEvent === 'undefined') {
      globalThis.CustomEvent = function(t, o) { this.type = t; this.detail = o && o.detail; };
    }
    cabPedirTurnaround = () => { globalThis.__trViajeCalls += 1; return Promise.resolve(null); };
    aeroPestana('viaje');
  }`);
  assert.equal(js('__trViajeCalls'), 1);

  // 3. Permanencia (/api/jornada/permanencia) disparada en menu_sim / pausa_sim / editado_en_menu, sin mutar estado en !r.ok
  js(`{
    bentoPermUltClave = '';
    bentoPermEstado = null;
    globalThis.fetch = (url, opts) => {
      globalThis.__callsP6.push({ url: String(url), opts: opts || {} });
      if (String(url).includes('/api/jornada/permanencia')) {
        return Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve({ ok: true, permanencia: { accion: 'mantener' } }) });
      }
      if (String(url).includes('/api/cabina/perfil_vuelo')) {
        const body = JSON.parse((opts && opts.body) || '{}');
        return Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve({ ok: true, perfil_vuelo: body.perfil || body.perfil_vuelo }) });
      }
      if (String(url).includes('/api/jornada/saves')) {
        return Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve({ ok: true, perfil: 'casual_hermano', slots: [{ slot_id: 2, etiqueta: 'Casual 1', avion_icao: 'C172', aerolinea_icao: 'SAT', origen_icao: 'SKMD', destino_icao: 'SKNQ' }] }) });
      }
      if (String(url).includes('/api/despacho/asignar')) {
        return Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve({ ok: true, viaje: { numero: 'AV100' }, estado: dspDatos.estado }) });
      }
      return Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve({ ok: true }) });
    };
  }`);
  await app.ctx.bentoSincronizarPermanencia({ editado_en_menu: true, campos_editados: ['bento-orig'] });
  const permCalls = js('__callsP6.filter(c => c.url.includes("/api/jornada/permanencia"))');
  assert.equal(permCalls.length, 1);
  assert.ok(permCalls[0].opts.body.includes('"editado_en_menu":true'));
  assert.ok(permCalls[0].opts.body.includes('"campos_editados":["bento-orig"]'));
  assert.ok(!permCalls[0].opts.body.includes('"estado_sim"'), 'Nunca debe enviar telemetría inventada');

  // 4. Pill Carrera | Casual en Hub sincroniza /api/cabina/perfil_vuelo y recarga slots del perfil sin mezclar
  const rPerf = await app.ctx.bentoCambiarPerfilVuelo('casual_hermano');
  await new Promise(r => setTimeout(r, 15));
  assert.equal(rPerf.ok, true);
  assert.equal(js('bentoEstado.perfil'), 'casual_hermano');
  assert.equal(js('bentoEstado.slots[0].etiqueta'), 'Casual 1');

  // Error HTTP en cambio de perfil NO muta perfil ni slots
  js(`globalThis.fetch = () => Promise.resolve({ ok: false, status: 500, json: () => Promise.resolve({ ok: false }) });`);
  const rPerfFail = await app.ctx.bentoCambiarPerfilVuelo('carrera');
  assert.equal(rPerfFail.ok, false);
  assert.equal(js('bentoEstado.perfil'), 'casual_hermano');
  assert.equal(js('bentoEstado.slots[0].etiqueta'), 'Casual 1');

  // 5. Hub unificado -> "Entrar al mapa con este preparativo" despacha directo a /api/despacho/asignar mapeando AVA -> avianca
  js(`{
    globalThis.__callsP6 = [];
    bentoEstado.visible = true;
    globalThis.fetch = (url, opts) => {
      globalThis.__callsP6.push({ url: String(url), opts: opts || {} });
      if (String(url).includes('/api/despacho/asignar')) {
        return Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve({ ok: true, viaje: { numero: 'AV999', aerolinea: 'avianca', origen: 'SKBO', destino: 'SKRG' }, estado: dspDatos.estado, flota: dspDatos.flota }) });
      }
      return Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve({ ok: true, estado: dspDatos.estado, flota: dspDatos.flota }) });
    };
  }`);
  const rHubEntrar = await app.ctx.bentoEntrarModoAerolineaDesdeHub();
  assert.equal(rHubEntrar.ok, true);
  assert.equal(js('bentoEstado.visible'), false);
  const asigCall = js('__callsP6.find(c => c.url.includes("/api/despacho/asignar"))');
  assert.ok(asigCall && asigCall.opts.body.includes('"aerolinea":"avianca"') && asigCall.opts.body.includes('"posicion":"SKBO"') && asigCall.opts.body.includes('"destino":"SKRG"'));

  // 6. Mapa de rutas: barra fija .bento-rutas-barra con Origen · Destino · Limpiar · Aplicar y cerrar
  js(`{
    dspOrigen = 'SKBO';
    dspDestino = '';
    bentoMapaEstado.abierto = true;
    bentoMapaEstado.aerolinea = 'avianca';
    bentoMapaEstado.aerolineaNombre = 'Avianca';
    bentoMapaEstado.seleccionado = 'SKBO';
    bentoMapaEstado.filtroOrigen = 'SKBO';
    bentoMapaEstado.nodos = [
      { icao: 'SKBO', nombre: 'Bogotá', lat: 4.7, lon: -74.1, hub: true },
      { icao: 'SKRG', nombre: 'Rionegro', lat: 6.16, lon: -75.42, hub: false },
    ];
    bentoMapaEstado.aristas = [{ origen: 'SKBO', destino: 'SKRG', aeronaves: ['A320'] }];
  }`);
  const hMapaP6 = js('bentoHtmlMapaRutas(bentoMapaEstado)');
  assert.ok(hMapaP6.includes('class="bento-rutas-barra"'));
  assert.ok(hMapaP6.includes('data-mapa-acc="limpiar"') && hMapaP6.includes('data-mapa-acc="aplicar"'));
  assert.ok(hMapaP6.includes('Origen:') && hMapaP6.includes('SKBO') && hMapaP6.includes('Aplicar y cerrar'));

  // Usar como origen NO cierra modal; Usar como destino tampoco; Limpiar vacía ambos; Aplicar y cerrar cierra modal
  assert.equal(js('bentoUsarComoOrigen("SKBO")'), true);
  assert.equal(js('bentoMapaEstado.abierto'), true);
  assert.equal(js('bentoUsarComoDestino("SKRG")'), true);
  assert.equal(js('dspDestino'), 'SKRG');
  assert.equal(js('bentoMapaEstado.abierto'), true);
  assert.equal(js('bentoLimpiarSeleccionMapa()'), true);
  assert.equal(js('dspOrigen'), '');
  assert.equal(js('dspDestino'), '');
  assert.equal(js('bentoMapaEstado.abierto'), true);
  assert.equal(js('bentoAplicarYCerrarMapa()'), true);
  assert.equal(js('bentoMapaEstado.abierto'), false);

  // Limpieza
  js(`{
    globalThis.fetch = globalThis.__origFetchP6;
    cabTurnaroundEstado = null;
    cabTrError = null;
    if (globalThis.__origCabPedirTrP6) cabPedirTurnaround = globalThis.__origCabPedirTrP6;
    bentoEstado.perfil = 'carrera';
    bentoEstado.slots = [];
    bentoEstado.preparativo = null;
    dspOrigen = '';
    dspDestino = '';
    dspDatos = null;
  }`);
});

test('Corrección #3: bentoPintar y bentoPintarSavesModal no rehacen innerHTML sin cambios y preservan long-press', () => {
  const iso = cargarApp({ relojControlado: true });
  iso.setFetch(() => Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve({ ok: true }) }));
  const res = iso.js(`(() => {
    let hubWrites = 0;
    let savesWrites = 0;
    const mkEl = onWrite => {
      let _html = '';
      return {
        classList: { toggle() {} },
        contains: () => false,
        get innerHTML() { return _html; },
        set innerHTML(v) { _html = v; onWrite(); },
      };
    };
    const hubEl = mkEl(() => { hubWrites += 1; });
    const savesEl = mkEl(() => { savesWrites += 1; });
    const origGet = document.getElementById;
    document.getElementById = id => {
      if (id === 'bento-hub') return hubEl;
      if (id === 'bento-saves-modal') return savesEl;
      return origGet.call(document, id);
    };

    bentoEstado.slots = [{ slot_id: 1, etiqueta: 'Turno 1', avion_icao: 'A320', aerolinea_icao: 'AVA', origen_icao: 'SKBO', destino_icao: 'SKRG' }];
    bentoEstado.savesAbierto = true;
    // 8 ticks idénticos (simula 4 Hz durante 2 s en espera)
    for (let i = 0; i < 8; i++) {
      bentoActualizarEstado(true, true, false);
    }
    const tras8Ticks = { hubWrites, savesWrites };

    // Inicia long-press en slot 1: incluso si cambia un dato externo, el modal de guardados no destruye el DOM hasta que venza el timer
    bentoIniciarLongPress(1, 50, 50, { classList: { add() {}, remove() {} } });
    bentoEstado.avisoSaves = 'Aviso concurrente';
    bentoActualizarEstado(true, true, false);
    const duranteLp = savesWrites;

    return { tras8Ticks, duranteLp, lpActivo: bentoLp.timer != null, getSavesWrites: () => savesWrites, restore: () => { document.getElementById = origGet; } };
  })()`);

  assert.equal(res.tras8Ticks.hubWrites, 1);
  assert.equal(res.tras8Ticks.savesWrites, 1);
  assert.equal(res.lpActivo, true);
  assert.equal(res.duranteLp, 1);

  // Al avanzar 600 ms en el reloj controlado, el long-press dispara y abre el menú del slot (repinta 1 vez)
  iso.timers.avanzar(600);
  assert.equal(iso.js('bentoEstado.menuSlotId'), 1);
  assert.equal(res.getSavesWrites(), 2);
  res.restore();
});

test('Corrección #4: Volver al Hub en vuelo se mantiene abierto y cargar un slot no reabre el Hub y refresca Viaje y escala', async () => {
  const iso = cargarApp({ relojControlado: true });
  const urls = [];
  iso.setFetch((url, opts) => {
    urls.push(String(url));
    if (String(url).includes('/api/jornada/cargar')) {
      return Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve({ ok: true, ultimo_slot_abierto: 2 }) });
    }
    if (String(url).includes('/api/despacho')) {
      return Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve({ ok: true, estado: {}, flota: { existe: true, aerolineas: [] } }) });
    }
    if (String(url).includes('/api/cabina/turnaround')) {
      return Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve({ ok: true, turnaround: { etapa: 'embarque', etapas: ['embarque'], fin_jornada: false } }) });
    }
    return Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve({ ok: true }) });
  });

  // 1. Estando en vuelo (enEspera=false), pulsar "Volver al Hub" abre el Hub y los ticks siguientes NO lo cierran
  iso.js(`dspAccion({ dataset: { acc: 'abrir-hub' } });`);
  assert.equal(iso.js('bentoEstado.visible'), true);
  assert.equal(iso.js('bentoEstado.hubManual'), true);
  iso.js(`bentoActualizarEstado(false, true, false);`);
  iso.js(`bentoActualizarEstado(false, true, false);`);
  assert.equal(iso.js('bentoEstado.visible'), true);

  // 2. Cargar un slot en menú cierra el Hub, NO reaparece en ticks de menú siguientes, y refresca Viaje (/api/despacho) + escala (/api/cabina/turnaround)
  urls.length = 0;
  const rLoad = await iso.ctx.bentoRestaurarSlot(2, 'A320', false);
  assert.equal(rLoad.ok, true);
  assert.equal(iso.js('bentoEstado.visible'), false);
  assert.equal(iso.js('bentoEstado.hubManual'), false);
  assert.equal(iso.js('bentoEstado.vueloLibreActivo'), true);
  iso.js(`bentoActualizarEstado(true, true, false);`);
  assert.equal(iso.js('bentoEstado.visible'), false);
  assert.ok(urls.some(u => u.includes('/api/despacho')), 'Debe refrescar /api/despacho');
  assert.ok(urls.some(u => u.includes('/api/cabina/turnaround')), 'Debe refrescar /api/cabina/turnaround');
  assert.ok(urls.some(u => u.includes('/api/cabina?')), 'Debe refrescar pasajeros/cabina');

  // 3. Si falla cargar slot (409), NO cierra el Hub ni cambia vueloLibreActivo
  iso.js(`bentoEstado.visible = true; bentoEstado.savesAbierto = true; bentoEstado.vueloLibreActivo = false;`);
  iso.setFetch(() => Promise.resolve({ ok: false, status: 409, json: () => Promise.resolve({ ok: false, motivo: 'Vuelo en curso', codigo: 'vuelo_en_curso' }) }));
  const rFail = await iso.ctx.bentoRestaurarSlot(2, 'A320', false);
  assert.equal(rFail.ok, false);
  assert.equal(iso.js('bentoEstado.visible'), true);
  assert.equal(iso.js('bentoEstado.vueloLibreActivo'), false);
});

test('Corrección #6: handleState pasa s.pausado a showWaiting y refleja Pausa en simulador', () => {
  const iso = cargarApp();
  iso.js(`handleState({ connected: true, lat: 4.7, lon: -74.1, pausado: true });`);
  assert.equal(iso.js('bentoEstado.estadoSim'), 'Pausa en simulador');
  iso.js(`handleState({ connected: true, lat: 4.7, lon: -74.1, pausado: false });`);
  assert.equal(iso.js('bentoEstado.estadoSim'), 'En vuelo');
});

test('Corrección #9: tocar un pin destino en el mapa no cierra el modal y los pines tienen área táctil de 44 px', () => {
  const fs = require('node:fs');
  const path = require('node:path');
  const iso = cargarApp();
  const res = iso.js(`(() => {
    bentoMapaEstado.abierto = true;
    bentoMapaEstado.aerolinea_icao = 'AVA';
    bentoMapaEstado.aerolinea_nombre = 'Avianca';
    bentoMapaEstado.filtroOrigen = 'SKBO';
    bentoMapaEstado.selOrigen = 'SKBO';
    bentoMapaEstado.selDestino = null;
    bentoMapaEstado.aeropuertos = [
      { icao: 'SKBO', nombre: 'Bogotá', lat: 4.7, lon: -74.1 },
      { icao: 'SKRG', nombre: 'Rionegro', lat: 6.16, lon: -75.42 },
    ];
    bentoMapaEstado.rutas = [{ origen_icao: 'SKBO', destino_icao: 'SKRG', aeronaves: ['A320'] }];

    const html = bentoHtmlMapaRutas(bentoMapaEstado);
    const evTapDest = { target: { closest: sel => sel === '[data-mapa-ap]' ? { dataset: { mapaAp: 'SKRG' } } : null } };
    const ok = bentoManejarClickMapa(evTapDest, {});
    return {
      html, ok,
      abierto: bentoMapaEstado.abierto,
      selOrigen: bentoMapaEstado.selOrigen,
      selDestino: bentoMapaEstado.selDestino,
      dspDestino,
    };
  })()`);

  assert.equal(res.ok, true);
  assert.equal(res.abierto, true, 'Tocar un pin destino NO debe cerrar el mapa');
  assert.equal(res.selOrigen, 'SKBO');
  assert.equal(res.selDestino, 'SKRG');
  assert.equal(res.dspDestino, 'SKRG');
  assert.ok(res.html.includes('class="bento-ap-hit"') && res.html.includes('class="bento-ap-dot"'));
  assert.ok(!res.html.includes('r="NaN"'), 'Ningún círculo del SVG puede renderizar r="NaN"');
  const hitRadii = [...res.html.matchAll(/class="bento-ap-hit"[^>]*\br="([^"]+)"/g)].map(m => Number(m[1]));
  assert.ok(hitRadii.length >= 2 && hitRadii.every(r => Number.isFinite(r) && r > 0), 'Todo pin hit SVG debe tener r > 0 finito');

  const dspSrc = fs.readFileSync(path.join(__dirname, '..', 'static', 'js', 'despacho.js'), 'utf8');
  const cssSrc = fs.readFileSync(path.join(__dirname, '..', 'static', 'css', 'main.css'), 'utf8');
  assert.ok(dspSrc.includes("id: 'bento-aps-hit'") && dspSrc.includes("'circle-radius': 22"));
  assert.ok(cssSrc.includes('.bento-ap-pin circle.bento-ap-hit') && cssSrc.includes('min-height:44px'));
});

test('Corrección #10: dspAlCambiarPiloto limpia escala (turnaround), aerolínea y avión elegidos', () => {
  const iso = cargarApp();
  iso.setFetch(() => Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve({ ok: true, estado: {}, flota: { existe: true, aerolineas: [] } }) }));
  const res = iso.js(`(() => {
    dspAerolinea = 'avianca';
    dspTipo = 'A320';
    localStorage.setItem('dsp-aerolinea', 'avianca');
    localStorage.setItem('dsp-tipo', 'A320');
    cabTurnaroundEstado = { etapa: 'embarque', fin_jornada: false };
    cabTurnaroundOcultoClave = 'vieja';
    cabTrError = 'Error previo';
    cabTrUltimoFetchMs = 999999;

    dspAlCambiarPiloto();
    return {
      dspAerolinea,
      dspTipo,
      lsAero: localStorage.getItem('dsp-aerolinea'),
      lsTipo: localStorage.getItem('dsp-tipo'),
      cabTurnaroundEstado,
      cabTurnaroundOcultoClave,
      cabTrError,
      cabTrUltimoFetchMs,
    };
  })()`);

  assert.equal(res.dspAerolinea, null);
  assert.equal(res.dspTipo, '');
  assert.equal(res.lsAero, null);
  assert.equal(res.lsTipo, null);
  assert.equal(res.cabTurnaroundEstado, null);
  assert.equal(res.cabTurnaroundOcultoClave, null);
  assert.equal(res.cabTrError, null);
  assert.equal(res.cabTrUltimoFetchMs, 0);
});

test('Correcciones #1 y #2: Hub envía borrador editado + combustible/carga, muestra aviso de flota, y al fallar conserva campos y motivo en Viaje', async () => {
  const iso = cargarApp({ relojControlado: true });
  const envios = [];
  const avisos = [];
  iso.js(`{
    if (typeof CustomEvent === 'undefined') globalThis.CustomEvent = function(t, o) { this.type = t; this.detail = o && o.detail; };
    aeroAviso = (tit, txt) => { globalThis.__av12.push({ tit, txt }); };
    globalThis.__av12 = [];
    dspDatos = { ok: true, estado: {}, flota: { existe: true, aerolineas: [{ slug: 'avianca', nombre: 'Avianca', red: true, tipos: [{ tipo: 'A20N', nombre: 'A320neo' }] }] } };
    // Preparativo viejo vs borrador editado después
    bentoEstado.preparativo = { origen_icao: 'SKBO', destino_icao: 'SKRG', aerolinea_icao: 'AVA', avion_icao: 'A320', modo_jornada: 'dia_normal', combustible_objetivo_kg: 3000, peso_carga_borrador_kg: 9000 };
    bentoEstado.borrador = { origen_icao: 'SKCL', destino_icao: 'SKCG', aerolinea_icao: 'ARE', avion_icao: 'B738', modo_jornada: 'vuelo_rapido', combustible_objetivo_kg: 5200, peso_carga_borrador_kg: 14500 };
  }`);

  // 1. Fallo con HTTP 200 ok:false + avion_no_disponible -> envía borrador editado, conserva aerolínea/avión/origen/destino y pinta motivo en Viaje
  iso.setFetch((url, opts) => {
    envios.push({ url: String(url), body: opts && opts.body ? JSON.parse(opts.body) : null });
    return Promise.resolve({
      ok: true, status: 200,
      json: () => Promise.resolve({
        ok: false, codigo: 'avion_no_disponible',
        tipos_disponibles: ['A20N', 'A319'],
        motivo: 'No tienes ningún B738 de LATAM en la flota.',
      }),
    });
  });

  iso.js(`{
    const origGet = document.getElementById;
    globalThis.__despBody12 = { innerHTML: '' };
    document.getElementById = id => {
      if (id === 'desp-body') return globalThis.__despBody12;
      if (id.startsWith('bento-')) return null;
      return origGet.call(document, id);
    };
  }`);
  const rFail = await iso.ctx.bentoEntrarModoAerolineaDesdeHub();
  assert.equal(rFail.ok, false);
  const sent = envios[0].body;
  assert.equal(sent.aerolinea, 'latam');
  assert.equal(sent.posicion, 'SKCL');
  assert.equal(sent.destino, 'SKCG');
  assert.equal(sent.tipo, 'B738');
  assert.equal(sent.modo, 'vuelo_rapido');
  assert.equal(sent.combustible_objetivo_kg, 5200);
  assert.equal(sent.peso_carga_kg, 14500);
  // Conserva campos en Viaje y muestra motivo + tipos disponibles
  assert.equal(iso.js('dspAerolinea'), 'latam');
  assert.equal(iso.js('dspTipo'), 'B738');
  assert.equal(iso.js('dspOrigen'), 'SKCL');
  assert.equal(iso.js('dspDestino'), 'SKCG');
  const htmlViaje = iso.js('__despBody12.innerHTML');
  assert.ok(htmlViaje.includes('dsp-error') && htmlViaje.includes('B738') && htmlViaje.includes('A20N'));

  // 2. Éxito con ok:true + aviso de flota -> muestra el aviso y limpia dspUltimoError
  iso.setFetch(() => Promise.resolve({
    ok: true, status: 200,
    json: () => Promise.resolve({
      ok: true,
      aviso: 'Sale con A320neo: no tienes A320 de Avianca.',
      estado: { viaje: { aerolinea: 'avianca', tramos: [] } },
      flota: { existe: true, aerolineas: [] },
    }),
  }));
  const rOk = await iso.ctx.bentoEntrarModoAerolineaDesdeHub();
  assert.equal(rOk.ok, true);
  assert.equal(iso.js('dspUltimoError'), null);
  avisos.push(...iso.js('__av12'));
  assert.ok(avisos.some(a => a.txt && a.txt.includes('A320neo')));
});

test('Contrato nuevo: despacho_rev en /api/state, plan_msfs_sugerido + usar_plan_msfs, vuelo_libre y errores 409/503 en saves', async () => {
  const iso = cargarApp({ relojControlado: true });
  const calls = [];
  iso.setFetch((url, opts) => {
    calls.push({ url: String(url), body: opts && opts.body ? JSON.parse(opts.body) : null });
    if (String(url) === '/api/despacho') {
      return Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve({ ok: true, estado: {}, flota: { existe: true, aerolineas: [] }, vuelo_libre: false, plan_msfs_sugerido: { origen: 'SKBO', destino: 'SKRG' } }) });
    }
    if (String(url) === '/api/despacho/usar_plan_msfs') {
      return Promise.resolve({ ok: false, status: 409, json: () => Promise.resolve({ ok: false, codigo: 'vuelo_en_curso', motivo: 'Aterriza antes de cambiar de viaje.' }) });
    }
    if (String(url) === '/api/despacho/vuelo_libre') {
      return Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve({ ok: true, estado: {}, flota: { existe: true, aerolineas: [] }, vuelo_libre: true }) });
    }
    if (String(url) === '/api/jornada/guardar') {
      return Promise.resolve({ ok: false, status: 409, json: () => Promise.resolve({ ok: false, codigo: 'slots_llenos', motivo: 'Los 5 guardados están llenos.' }) });
    }
    if (String(url) === '/api/jornada/cargar') {
      return Promise.resolve({ ok: false, status: 503, json: () => Promise.resolve({ ok: false, motivo: 'No se pudo escribir despacho.json.' }) });
    }
    return Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve({ ok: true }) });
  });

  // 1. despacho_rev: primera lectura inicializa sin re-pedir; al cambiar vuelve a pedir /api/despacho
  iso.js(`handleState({ connected: true, lat: 0, lon: 0, despacho_rev: 1 });`);
  assert.equal(calls.filter(c => c.url === '/api/despacho').length, 0);
  iso.js(`handleState({ connected: true, lat: 0, lon: 0, despacho_rev: 2 });`);
  assert.equal(calls.filter(c => c.url === '/api/despacho').length, 1);
  await new Promise(r => setTimeout(r, 0));

  // 2. Render de plan_msfs_sugerido y vuelo_libre en dspHtml
  const htmlSug = iso.js(`dspHtml({ ok: true, estado: {}, flota: { existe: true, aerolineas: [{ slug: 'avianca', nombre: 'Avianca', red: true, tipos: [] }] }, vuelo_libre: true, plan_msfs_sugerido: { origen: 'SKBO', destino: 'SKRG' } })`);
  assert.ok(htmlSug.includes('data-acc="usar-plan-msfs"') && htmlSug.includes('SKBO') && htmlSug.includes('SKRG'));
  assert.ok(htmlSug.includes('data-acc="salir-vuelo-libre"'));

  // 3. usar_plan_msfs con 409 vuelo_en_curso muestra error sin mutar dspDatos
  iso.js(`dspDatos = { ok: true, estado: { viaje: { aerolinea: 'avianca', tramos: [] } }, flota: { existe: true, aerolineas: [] } };`);
  await iso.ctx.dspPedir('/api/despacho/usar_plan_msfs', {});
  assert.ok(iso.js('dspUltimoError').includes('Aterriza'));
  assert.equal(iso.js('dspDatos.estado.viaje.aerolinea'), 'avianca');

  // 4. vuelo_libre envía { activo: true }
  const rVl = await iso.ctx.dspCambiarVueloLibre(true);
  assert.equal(rVl.ok, true);
  assert.ok(calls.some(c => c.url === '/api/despacho/vuelo_libre' && c.body && c.body.activo === true));

  // 5. guardar 409 slots_llenos y cargar 503 NO mutan slots ni cierran modal
  iso.js(`bentoEstado.slots = [{ slot_id: 1 }]; bentoEstado.savesAbierto = true; bentoEstado.visible = true;`);
  const rG = await iso.ctx.bentoGuardarJornada('Extra', null);
  assert.equal(rG.ok, false);
  assert.equal(iso.js('bentoEstado.slots.length'), 1);
  assert.ok(iso.js('bentoEstado.avisoSaves').includes('5 guardados'));

  const rC = await iso.ctx.bentoRestaurarSlot(1, 'A320', false);
  assert.equal(rC.ok, false);
  assert.equal(iso.js('bentoEstado.visible'), true);
  assert.equal(iso.js('bentoEstado.savesAbierto'), true);
  assert.ok(iso.js('bentoEstado.avisoSaves').includes('despacho.json'));
});

test('Tanda 3 #2: mapa elige el aeropuerto más cercano entre SKRG y SKMD en SVG y con un solo handler en Mapbox', () => {
  const iso = cargarApp();
  const res = iso.js(`(() => {
    bentoMapaEstado.abierto = true;
    bentoMapaEstado.zoom = 8;
    bentoMapaEstado.panX = 0;
    bentoMapaEstado.panY = 0;
    bentoMapaEstado.filtroOrigen = null;
    bentoMapaEstado.selOrigen = null;
    bentoMapaEstado.selDestino = null;
    // SKRG y SKMD están a ~10 NM: sus círculos táctiles de 44 px se solapan
    bentoMapaEstado.aeropuertos = [
      { icao: 'SKRG', nombre: 'Rionegro', lat: 6.1645, lon: -75.4231 },
      { icao: 'SKMD', nombre: 'Olaya Herrera', lat: 6.2200, lon: -75.5905 },
    ];
    bentoMapaEstado.rutas = [
      { origen_icao: 'SKRG', destino_icao: 'SKMD', aeronaves: ['AT76'] },
      { origen_icao: 'SKMD', destino_icao: 'SKRG', aeronaves: ['AT76'] },
    ];

    // 1. SVG: aunque el target DOM reportado sea SKMD (círculo pintado encima), tocar en el punto de SKRG elige SKRG
    const vb = bentoMapaViewBox(bentoMapaEstado);
    const pRg = bentoProyectarMundo(6.1645, -75.4231);
    const pMd = bentoProyectarMundo(6.2200, -75.5905);
    const rect = { left: 0, top: 0, width: 640, height: 360 };
    const escala = Math.min(rect.width / vb.vw, rect.height / vb.vh);
    const offX = (rect.width - vb.vw * escala) / 2;
    const offY = (rect.height - vb.vh * escala) / 2;
    const toClient = p => ({ x: offX + (p.x - vb.vx) * escala, y: offY + (p.y - vb.vy) * escala });
    const cRg = toClient(pRg);
    const cMd = toClient(pMd);
    const svgMock = { getBoundingClientRect: () => rect };

    // Target reporta SKMD (como si tapara a SKRG), pero coordenadas son las de SKRG
    const evCercaRg = {
      clientX: cRg.x, clientY: cRg.y,
      target: { closest: sel => sel === '.bento-rutas-svg' ? svgMock : (sel === '[data-mapa-ap]' ? { dataset: { mapaAp: 'SKMD' } } : null) },
    };
    bentoManejarClickMapa(evCercaRg, { querySelector: () => svgMock });
    const origElegido = bentoMapaEstado.filtroOrigen;

    // Ahora con filtroOrigen=SKRG, tocar en el punto de SKMD (aunque target sea SKRG) elige SKMD como destino sin cerrar
    const evCercaMd = {
      clientX: cMd.x, clientY: cMd.y,
      target: { closest: sel => sel === '.bento-rutas-svg' ? svgMock : (sel === '[data-mapa-ap]' ? { dataset: { mapaAp: 'SKRG' } } : null) },
    };
    bentoManejarClickMapa(evCercaMd, { querySelector: () => svgMock });
    const destElegido = bentoMapaEstado.selDestino;
    const abiertoTrasSvg = bentoMapaEstado.abierto;

    // 2. Mapbox GL: se registra EXACTAMENTE 1 handler 'click' (no 3 por capas) y elige el más cercano (SKRG vs SKMD)
    const clickHandlers = [];
    let tapCount = 0;
    const origTap = bentoAplicarTapAeropuertoMapa;
    bentoAplicarTapAeropuertoMapa = cod => { tapCount += 1; return origTap(cod); };
    const origMap = mapboxgl.Map;
    const origGet = document.getElementById;
    const mockCont = { style: {} };
    document.getElementById = id => id === 'bento-rutas-modal'
      ? { querySelector: s => s === '#bento-rutas-mapbox' ? mockCont : null }
      : origGet.call(document, id);
    mapboxgl.Map = function() {
      const listeners = {};
      return {
        on(ev, a, b) {
          if (ev === 'click') clickHandlers.push(typeof a === 'function' ? a : b);
          else listeners[ev] = a;
        },
        addSource() {}, addLayer() {}, fitBounds() {}, resize() {}, remove() {},
        project([lon, lat]) {
          // Proyección en píxeles con SKRG en (200, 150) y SKMD en (212, 144) (a 13.4 px: dentro de 22 px ambos)
          return lon > -75.5 ? { x: 200, y: 150 } : { x: 212, y: 144 };
        },
        _triggerLoad() { if (listeners.load) listeners.load(); },
      };
    };

    bentoMapaEstado.filtroOrigen = null;
    bentoMapaEstado.selDestino = null;
    bentoMapaMontarGL();
    bentoMapaGL._triggerLoad();

    // Un toque en (202, 149) está a 2.2 px de SKRG y 11.2 px de SKMD -> elige SKRG en 1 sola invocación
    clickHandlers[0]({ point: { x: 202, y: 149 } });
    const glOrig = bentoMapaEstado.filtroOrigen;
    const tapsTras1 = tapCount;

    // Un toque en (211, 145) está a 1.4 px de SKMD -> elige SKMD como destino en 1 sola invocación sin cerrar
    clickHandlers[0]({ point: { x: 211, y: 145 } });
    const glDest = bentoMapaEstado.selDestino;
    const tapsTras2 = tapCount;
    const abiertoTrasGl = bentoMapaEstado.abierto;

    bentoAplicarTapAeropuertoMapa = origTap;
    mapboxgl.Map = origMap;
    document.getElementById = origGet;
    bentoMapaDestruirGL();

    return { origElegido, destElegido, abiertoTrasSvg, nClickHandlers: clickHandlers.length, glOrig, tapsTras1, glDest, tapsTras2, abiertoTrasGl };
  })()`);

  assert.equal(res.origElegido, 'SKRG');
  assert.equal(res.destElegido, 'SKMD');
  assert.equal(res.abiertoTrasSvg, true);
  assert.equal(res.nClickHandlers, 1, 'Mapbox debe registrar exactamente 1 manejador click');
  assert.equal(res.glOrig, 'SKRG');
  assert.equal(res.tapsTras1, 1);
  assert.equal(res.glDest, 'SKMD');
  assert.equal(res.tapsTras2, 2);
  assert.equal(res.abiertoTrasGl, true);
});

test('Tanda 3 #3: combustible estimado del preparativo no se envía al cambiar de avión; solo si lo escribió el usuario', async () => {
  const iso = cargarApp({ relojControlado: true });
  const envios = [];
  iso.setFetch((url, opts) => {
    const body = opts && opts.body ? JSON.parse(opts.body) : null;
    envios.push({ url: String(url), body });
    if (String(url).includes('/api/jornada/preparativo')) {
      return Promise.resolve({
        ok: true, status: 200,
        json: () => Promise.resolve({
          ok: true,
          preparativo: {
            origen_icao: 'SKBO', destino_icao: 'SKRG', aerolinea_icao: 'AVA', avion_icao: 'A320',
            modo_jornada: 'dia_normal', combustible_objetivo_kg: 2875, peso_carga_borrador_kg: 12000,
          },
        }),
      });
    }
    return Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve({ ok: true, estado: {}, flota: { existe: true, aerolineas: [] } }) });
  });

  // 1. "Preparar vuelo" sin escribir combustible -> servidor estima 2875 kg; #bento-comb queda vacío con placeholder
  await iso.ctx.bentoEnviarPreparativo({ origen_icao: 'SKBO', destino_icao: 'SKRG', aerolinea_icao: 'AVA', avion_icao: 'A320', combustible_objetivo_kg: null });
  const htmlHub = iso.js('bentoHtmlHub(bentoEstado)');
  assert.ok(htmlHub.includes('id="bento-comb" type="number" value="" placeholder="Estimado: 2875 kg"'));

  // 2. Usuario cambia avión a B788 sin tocar #bento-comb -> asignar NO envía combustible_objetivo_kg
  iso.js(`{
    const domVals = { 'bento-orig': 'SKBO', 'bento-dest': 'SKRG', 'bento-aero': 'AVA', 'bento-avion': 'B788', 'bento-modo': 'dia_normal', 'bento-comb': '', 'bento-carga': '12000' };
    const origGet = document.getElementById;
    document.getElementById = id => (id in domVals) ? { value: domVals[id] } : origGet.call(document, id);
    bentoCapturarBorradorDom();
    globalThis.__domValsT3 = domVals;
  }`);
  await iso.ctx.bentoEntrarModoAerolineaDesdeHub();
  const asig1 = envios.find(e => e.url.includes('/api/despacho/asignar'));
  assert.equal(asig1.body.tipo, 'B788');
  assert.equal('combustible_objetivo_kg' in asig1.body, false, 'No debe enviar el estimado 2875 kg si el usuario no lo escribió');

  // 3. Usuario SÍ escribe 18500 en #bento-comb -> asignar SÍ envía combustible_objetivo_kg: 18500
  envios.length = 0;
  iso.js(`__domValsT3['bento-comb'] = '18500'; bentoCapturarBorradorDom();`);
  await iso.ctx.bentoEntrarModoAerolineaDesdeHub();
  const asig2 = envios.find(e => e.url.includes('/api/despacho/asignar'));
  assert.equal(asig2.body.combustible_objetivo_kg, 18500);
});

test('Tanda 3 #4: 409 slots_llenos abre guardados y reemplazar un slot exige segundo toque para llamar bentoGuardarJornada(null, slotId)', async () => {
  const iso = cargarApp({ relojControlado: true });
  const envios = [];
  iso.setFetch((url, opts) => {
    const body = opts && opts.body ? JSON.parse(opts.body) : null;
    envios.push({ url: String(url), body });
    if (String(url) === '/api/jornada/guardar' && body && body.slot_id == null) {
      return Promise.resolve({ ok: false, status: 409, json: () => Promise.resolve({ ok: false, codigo: 'slots_llenos', motivo: 'Los 5 guardados están llenos: elige cuál reemplazar.' }) });
    }
    if (String(url) === '/api/jornada/guardar' && body && body.slot_id === 3) {
      return Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve({ ok: true, slot_id: 3 }) });
    }
    return Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve({ ok: true, slots: [{ slot_id: 3, etiqueta: 'Reemplazado' }] }) });
  });

  iso.js(`bentoEstado.slots = [1, 2, 3, 4, 5].map(id => ({ slot_id: id, etiqueta: 'Turno ' + id, avion_icao: 'A320', aerolinea_icao: 'AVA', origen_icao: 'SKBO', destino_icao: 'SKRG' }));`);
  iso.js(`bentoEstado.savesAbierto = false;`);

  // 1. Guardar sin slot_id con 5 llenos -> 409 slots_llenos abre el modal de guardados con el aviso
  const rFull = await iso.ctx.bentoGuardarJornada(null, null);
  assert.equal(rFull.ok, false);
  assert.equal(iso.js('bentoEstado.savesAbierto'), true);
  assert.ok(iso.js('bentoEstado.avisoSaves').includes('elige cuál reemplazar'));
  const htmlAntes = iso.js('bentoHtmlSavesModal(bentoEstado)');
  assert.ok(htmlAntes.includes('data-bento-reemplazar="3"') && htmlAntes.includes('>Reemplazar<'));

  // 2. Primer toque en "Reemplazar" del slot 3 -> arma confirmación sin enviar POST todavía
  envios.length = 0;
  iso.js(`bentoManejarClickSavesModal({ target: { closest: sel => sel === '[data-bento-reemplazar]' ? { dataset: { bentoReemplazar: '3' } } : null } }, {});`);
  assert.equal(iso.js('bentoEstado.confirmarReemplazarSlot'), 3);
  assert.equal(envios.length, 0, 'El primer toque solo arma la confirmación');
  const htmlArmado = iso.js('bentoHtmlSavesModal(bentoEstado)');
  assert.ok(htmlArmado.includes('¿Reemplazar? Toca otra vez'));

  // 3. Segundo toque en "Reemplazar" del slot 3 -> llama bentoGuardarJornada(null, 3)
  iso.js(`bentoManejarClickSavesModal({ target: { closest: sel => sel === '[data-bento-reemplazar]' ? { dataset: { bentoReemplazar: '3' } } : null } }, {});`);
  await new Promise(r => setTimeout(r, 0));
  const saveReemp = envios.find(e => e.url === '/api/jornada/guardar');
  assert.ok(saveReemp && saveReemp.body && saveReemp.body.slot_id === 3);
  assert.equal(iso.js('bentoEstado.confirmarReemplazarSlot'), null);
});

test('Tanda 4 #1: aviso avion_ajeno aparece en la tarjeta del viaje y desaparece cuando es null', () => {
  const iso = cargarApp();
  const base = {
    ok: true,
    estado: { tramo: 0, viaje: VIAJE },
    flota: { existe: true, aerolineas: [{ slug: 'satena', nombre: 'Satena', red: true, tipos: [] }] },
  };
  iso.ctx.__dAjeno = Object.assign({}, base, {
    avion_ajeno: { cargado: 'Pilatus PC-6 Porter', viaje: 'Airbus A320neo' },
  });
  const htmlCon = iso.js('dspHtml(__dAjeno)');
  assert.ok(htmlCon.includes('class="dsp-aviso-ajeno"'));
  assert.ok(htmlCon.includes('Tienes cargado Pilatus PC-6 Porter; este viaje es en Airbus A320neo. Lo que vueles con ese avión no cuenta como tramo.'));
  // Va dentro de .dsp-viaje (panel #aero-modal)
  assert.ok(htmlCon.indexOf('class="dsp-viaje"') < htmlCon.indexOf('class="dsp-aviso-ajeno"'));

  iso.ctx.__dNull = Object.assign({}, base, { avion_ajeno: null });
  const htmlSin = iso.js('dspHtml(__dNull)');
  assert.ok(!htmlSin.includes('dsp-aviso-ajeno'));
  assert.ok(!htmlSin.includes('no cuenta como tramo'));
});


// ---- Panel por momento del vuelo (2026-12-21) ----
test('aeroMomento: la fase decide qué se ve', () => {
  const casos = { null: 'antes', puerta: 'antes', rodaje_salida: 'antes', despegue: 'vuelo', ascenso: 'vuelo',
    crucero: 'vuelo', descenso: 'vuelo', aproximacion: 'vuelo', aterrizaje: 'vuelo',
    rodaje_llegada: 'llegada', llegada: 'llegada' };
  for (const [f, m] of Object.entries(casos)) {
    assert.equal(js('aeroMomento(' + (f === 'null' ? 'null' : JSON.stringify(f)) + ')'), m, f);
  }
});

test('el momento manda; un icono abierto no se cierra solo al cambiar de fase', () => {
  js(`{ if (typeof CustomEvent === 'undefined') globalThis.CustomEvent = function(t, o) { this.type = t; this.detail = o && o.detail; };
    cabFaseActual = 'puerta'; aeroPestana('momento'); }`);
  assert.equal(js('aeroVista'), 'momento');
  assert.equal(js('dspPestana'), 'viaje');
  js(`{ cabFaseActual = 'crucero'; aeroPestana('momento'); }`);
  assert.equal(js('dspPestana'), 'pasajeros');
  js(`{ aeroPestana('hoja'); aeroAbierto = () => true; cabFaseActual = 'llegada'; aeroAlCambiarFase(); }`);
  assert.equal(js('aeroVista'), 'hoja');
  assert.equal(js('dspPestana'), 'hoja');
  js(`aeroPestana('momento')`);
  assert.equal(js('aeroMomentoActual'), 'llegada');
  assert.equal(js('dspPestana'), 'pasajeros');
  // Vuelo nuevo (teletransporte o archivado): la fase vuelve a puerta
  js(`{ cabFaseActual = 'puerta'; aeroAlCambiarFase(); }`);
  assert.equal(js('dspPestana'), 'viaje');
  // Ajustes muestra lo de anuncios (aerolínea, idioma)
  js(`aeroPestana('ajustes')`);
  assert.equal(js('dspPestana'), 'anuncios');
});

test('panel sin columna de pestañas: iconos en la cabecera y alto según el contenido', () => {
  const fs = require('fs'), path = require('path');
  const html = fs.readFileSync(path.join(__dirname, '..', 'templates', 'index.html'), 'utf8');
  assert.ok(!html.includes('aero-tabs'));
  for (const v of ['viaje', 'hoja', 'carrera', 'ajustes']) {
    assert.ok(new RegExp('id="aero-iconos"[\\s\\S]*data-vista="' + v + '"').test(html), v);
  }
  assert.ok(html.includes('id="aero-volver"'));
  const css = fs.readFileSync(path.join(__dirname, '..', 'static', 'css', 'main.css'), 'utf8');
  const card = css.match(/\.aero-card\{[^}]*\}/)[0];
  assert.ok(!/height:min\(88vh,660px\)/.test(card) && /max-height:calc\(/.test(card), card);
});

test('Antes de salir: el tramo con sus horas, Ver ruta por tramo y sin Escuchar', () => {
  app.ctx.__d = { flota: { existe: true, aerolineas: [{ slug: 'avianca', nombre: 'Avianca', red: true, tipos: [] }] },
    estado: { tramo: 0, viaje: { aerolinea: 'avianca', aerolinea_nombre: 'Avianca', tipo_nombre: 'A320', tipo_dia: 'tipico',
      pernocta: true, tramos: [
        { vuelo: 'AV 9312', origen: 'SKBO', destino: 'SKRG', origen_nombre: 'Bogotá', destino_nombre: 'Rionegro', dist_nm: 117,
          bloque_min: 55, std: 36000, sta: 39300, estado: 'pendiente', origen_lat: 4.7, origen_lon: -74.1, destino_lat: 6.2, destino_lon: -75.4 },
        { vuelo: 'AV 9313', origen: 'SKRG', destino: 'SKCG', origen_nombre: 'Rionegro', destino_nombre: 'Cartagena', dist_nm: 300,
          bloque_min: 70, std: 42000, sta: 46200, estado: 'pendiente', destino_lat: 10.4, destino_lon: -75.5 }] } } };
  const h = js('dspHtmlAntes(__d, null)');
  assert.ok(h.includes('AV 9312') && h.includes('SKBO') && h.includes('10:00') && h.includes('10:55'));
  assert.ok(h.includes('data-ver-ruta="0"') && h.includes('data-ver-ruta="1"'));
  assert.ok(!h.includes('Escuchar') && !h.includes('data-acc="cancelar"'));
  assert.ok(h.includes('Día típico') && h.includes('Duermes fuera'));
  app.ctx.__aj = { cargado: 'Pilatus PC-12', viaje: 'A320' };
  assert.ok(js('dspHtmlAntes(__d, __aj)').includes('dsp-aviso-ajeno'));
});

test('Antes de salir sin viaje: ¿Qué vuelas hoy? con los cinco tipos', () => {
  app.ctx.__d = { flota: { existe: true, aerolineas: [{ slug: 'avianca', nombre: 'Avianca', red: true, tipos: [] }] }, estado: {} };
  js("dspTipoViaje = 'aerolinea'");
  const h = js('dspHtmlAntes(__d, null)');
  assert.ok(h.includes('¿Qué vuelas hoy?'));
  for (const t of ['aerolinea', 'charter', 'carga', 'evento', 'libre']) assert.ok(h.includes('data-tipo-viaje="' + t + '"'), t);
  assert.ok(!h.includes('id="dsp-dest"'));   // en aerolínea el destino lo pone la app
  js("dspTipoViaje = 'charter'");
  assert.ok(js('dspHtmlAntes(__d, null)').includes('id="dsp-dest"'));
  js("dspTipoViaje = 'libre'");
  assert.ok(js('dspHtmlAntes(__d, null)').includes('data-acc="entrar-vuelo-libre"'));
  js("dspTipoViaje = 'aerolinea'");
});

test('dspVerRuta dibuja el tramo en el mapa y se limpia', () => {
  js(`{
    globalThis.__capas = {}; globalThis.__fuentes = {}; globalThis.__bounds = null;
    globalThis.map = { getSource: id => globalThis.__fuentes[id], addSource: (id, s) => { globalThis.__fuentes[id] = s; },
      getLayer: id => globalThis.__capas[id], addLayer: l => { globalThis.__capas[l.id] = l; },
      removeLayer: id => { delete globalThis.__capas[id]; }, removeSource: id => { delete globalThis.__fuentes[id]; },
      fitBounds: b => { globalThis.__bounds = b; } };
    dspDatos = __d; dspDatos.estado = { tramo: 0, viaje: { tramos: [
      { origen_lat: 4.7, origen_lon: -74.1, destino_lat: 6.2, destino_lon: -75.4 },
      { destino_lat: 10.4, destino_lon: -75.5 }] } };
  }`);
  assert.equal(js('dspVerRuta(1, globalThis.map)'), true);   // sin origen propio: sale del destino del anterior
  assert.ok(js('!!__capas["aero-tramo"]') && js('JSON.stringify(__fuentes["aero-tramo"].data.geometry.coordinates)') === '[[-75.4,6.2],[-75.5,10.4]]');
  js('dspQuitarRuta(globalThis.map)');
  assert.ok(js('!__capas["aero-tramo"] && !__fuentes["aero-tramo"]'));
});

test('2026-12-21: el viaje del día en una tarjeta "Tu día", sin el botón Escuchar', () => {
  app.ctx.__vt = { viaje: VIAJE, tramo: 1 };
  const h = js('dspHtmlViajeDia(__vt)');
  assert.ok(h.includes('<div class="aero-sec-t">Tu día'));
  assert.ok(h.includes('dsp-hecho') && h.includes('dsp-actual'));
  assert.ok(h.includes('data-acc="cancelar"'));
  assert.ok(!h.includes('data-acc="oir"'));
});

test('2026-12-21: el turnaround solo sale entre tramos (no antes del primero ni con el viaje terminado)', () => {
  js(`cabTurnaroundEstado = { etapa: 'llegada_cerrada', pasajeros: {}, combustible: {}, listas_verificacion: {} }; cabTrError = null;`);
  const tramos = '[{vuelo:"A",origen:"SKRG",destino:"SKCL",estado:"pendiente"},{vuelo:"B",origen:"SKCL",destino:"SKSP",estado:"pendiente"}]';
  assert.equal(js(`dspHtmlTurnaroundEnViaje({ tramo: 0, viaje: { tramos: ${tramos} } })`), '');
  assert.ok(js(`dspHtmlTurnaroundEnViaje({ tramo: 1, viaje: { tramos: ${tramos} } })`).includes('Turnaround y despacho'));
  assert.equal(js(`dspHtmlTurnaroundEnViaje({ tramo: 2, viaje: { tramos: ${tramos} } })`), '');
  js('cabTurnaroundEstado = null;');
});

test('2026-12-21: el país del pasajero se lee escrito, no solo en la bandera', () => {
  assert.ok(js(`paxBandera('ar', true)`).includes('<span class="pax-pais">Argentina</span>'));
  assert.ok(!js(`paxBandera('ar')`).includes('pax-pais'));
});

test('Chárter: sin filtros de la red, y el destino es solo el que está escrito', () => {
  app.ctx.__d = { flota: { existe: true, aerolineas: [{ slug: 'avianca', nombre: 'Avianca', red: true, tipos: [] }] }, estado: {} };
  js("dspTipoViaje = 'charter'; dspDestino = 'SKSP'");
  assert.ok(!js('dspHtmlAntes(__d, null)').includes('data-acc="alcance"'));
  // Al pasar a Aerolínea (sin casilla de destino) el del chárter no queda escondido
  js("dspAccion({ dataset: { acc: 'tipo-viaje', tipoViaje: 'aerolinea' } })");
  assert.equal(js('dspDestino'), '');
  // Casilla vacía = sin destino, y desde el icono Viaje un chárter viejo no frena el pedido
  js(`{
    dspTipoViaje = 'charter'; dspDestino = 'SKSP';
    const pedir = dspPedir, get = document.getElementById, uno = document.querySelector;
    dspPedir = (u, c) => { globalThis.__pedido = c; };
    document.getElementById = id => (id === 'dsp-dest' ? { value: '' } : id === 'dsp-pos' ? { value: 'SKRG' } : null);
    document.querySelector = () => null;
    dspAccion({ dataset: { acc: 'asignar' } });
    dspPedir = pedir; document.getElementById = get; document.querySelector = uno;
    dspTipoViaje = 'aerolinea';
  }`);
  assert.equal(js('__pedido.destino'), null);
  assert.equal(js('__pedido.tipo_viaje'), 'aerolinea');
  // Con destino escrito desde el icono Viaje: directo ahí, sin más tramos
  js(`{
    const pedir = dspPedir, get = document.getElementById, uno = document.querySelector;
    dspPedir = (u, c) => { globalThis.__pedido = c; };
    document.getElementById = id => (id === 'dsp-dest' ? { value: 'skrg' } : id === 'dsp-pos' ? { value: 'SKBO' } : null);
    document.querySelector = () => null;
    dspAccion({ dataset: { acc: 'asignar' } });
    dspPedir = pedir; document.getElementById = get; document.querySelector = uno; dspDestino = '';
  }`);
  assert.equal(js('__pedido.destino'), 'SKRG');
  assert.equal(js('__pedido.tipo_viaje'), 'charter');
});

test('Chárter: salen todas las aerolíneas de la flota; en Aerolínea, solo la tuya', () => {
  app.ctx.__d = { flota: { existe: true, aerolineas: [{ slug: 'avianca', nombre: 'Avianca', red: true, tipos: [] }, { slug: 'latam', nombre: 'LATAM', red: true, tipos: [] }] },
    perfil: { nombre: 'P', aerolinea: 'avianca', aerolinea_nombre: 'Avianca' }, estado: {} };
  js("dspTipoViaje = 'charter'");
  assert.ok(js('dspHtmlAntes(__d, null)').includes('value="latam"'));
  js("dspTipoViaje = 'aerolinea'");
  assert.ok(!js('dspHtmlAntes(__d, null)').includes('value="latam"'));
});

test('Al terminar un vuelo se puede volar otra cosa y volver al viaje en pausa', () => {
  const flota = { existe: true, aerolineas: [{ slug: 'avianca', nombre: 'Avianca', red: true, tipos: [] }] };
  const tr = (o, d, estado) => ({ vuelo: 'AV 1', origen: o, destino: d, estado, dist_nm: 100, bloque_min: 50 });
  const viaje = { aerolinea: 'avianca', aerolinea_nombre: 'Avianca', tramos: [tr('SKYP', 'SKBO', 'hecho'), tr('SKBO', 'SKSP', 'pendiente')] };
  app.ctx.__p = { sin_pasajeros: true, puntaje: 80 };
  app.ctx.__e = { viaje, tramo: 1 };
  assert.ok(js('paxHtmlLlegada(__p, __e)').includes('data-acc="otra-cosa"'));
  app.ctx.__e = { viaje: null, tramo: 0, pausado: { viaje, tramo: 1 } };
  const h = js('paxHtmlLlegada(__p, __e)');
  assert.ok(h.includes('data-acc="seguir-viaje"') && h.includes('SKBO → SKSP'));
  assert.equal((h.match(/seguir-viaje/g) || []).length, 1);
  // Con dos en pausa salen los dos, cada uno con su botón
  const carga = { ...viaje, tipo_viaje: 'carga', tramos: [tr('SKCL', 'SKBQ', 'pendiente')] };
  app.ctx.__e2 = { viaje: null, tramo: 0, pausado: { viaje: carga, tramo: 0, antes: { viaje, tramo: 1 } } };
  const dos = js('dspHtmlPausado(__e2)');
  assert.ok(dos.indexOf('SKCL → SKBQ') < dos.indexOf('data-cual="0"') && dos.indexOf('data-cual="0"') < dos.indexOf('SKBO → SKSP')
    && dos.indexOf('SKBO → SKSP') < dos.indexOf('data-cual="1"'), dos);
  // Desde la Llegada se llega al icono Viaje: ahí también se elige qué volar
  app.ctx.__d = { flota, estado: app.ctx.__e };
  assert.ok(js('dspHtml(__d, null)').includes('data-tipo-viaje="charter"'));
  app.ctx.__d = { flota, estado: { viaje, tramo: 1 } };
  assert.ok(!js('dspHtml(__d, null)').includes('data-tipo-viaje="charter"'));
});
