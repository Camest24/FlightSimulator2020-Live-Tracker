// Pasajeros (static/js/pasajeros.js): panel de humor, puntaje y reseña.
'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const { cargarApp } = require('./entorno');

const app = cargarApp();
const js = app.js;

test('paxEstrellas y paxColor', () => {
  assert.equal(js('paxEstrellas(3)'), '★★★☆☆');
  assert.equal(js('paxColor(90)'), '#4ade80');
  assert.equal(js('paxColor(10)'), '#ef4444');
});

test('panel en vuelo: humor, puntaje, modo Auto con el efectivo y comentarios', () => {
  app.ctx.__p = { humor: 62, estado: 'Tranquilos', nervios: true, puntaje: 92, nota: 'A', modo: 'auto',
    modo_efectivo: 'estandar', sin_pasajeros: false, resena: null,
    todos: [{ texto: '¡Allá vamos!', tono: 'bien' }, { texto: 'Uy, esa curva', tono: 'mal' }] };
  const h = js('paxHtml(__p)');
  assert.match(h, /Tranquilos · nerviosos/);
  assert.match(h, /92 · A/);
  // 2026-12-21: sin "Lo que dicen" (los comentarios salen en el globito) ni Ajustes (van al icono)
  assert.ok(!h.includes('Lo que dicen') && !h.includes('data-pax-modo'));
  assert.match(js('paxHtmlAjustes(__p)'), /Auto \(Estándar\)/);
});

test('reseña al final con motivos', () => {
  app.ctx.__p = { humor: 70, estado: 'Tranquilos', puntaje: 75, nota: 'C', modo: 'chill', modo_efectivo: 'chill',
    resena: { estrellas: 3, nota: 'C', puntaje: 75, texto: 'Un vuelo normal.', motivos: [
      { motivo: 'Aterrizaje duro (-480 ft/min)', puntos: -20 }, { motivo: 'Llegada a tiempo', puntos: 5 }] },
    todos: [] };
  js("aeroMomentoActual = 'llegada'");
  const h = js('paxHtml(__p)');
  js("aeroMomentoActual = 'antes'");
  assert.match(h, /★★★☆☆/);
  assert.match(h, /Aterrizaje duro \(-480 ft\/min\)/);
  assert.match(h, /\+5/);
});

test('vuelo de carga', () => {
  app.ctx.__p = { humor: 75, puntaje: 100, nota: 'S', modo: 'auto', modo_efectivo: 'estandar', sin_pasajeros: true, todos: [] };
  assert.match(js('paxHtml(__p)'), /no hay pasajeros/);
});

test('pines en el mapa: interruptor apagado por defecto en la pestaña', () => {
  app.ctx.__p = { humor: 70, estado: 'Tranquilos', puntaje: 90, nota: 'A', modo: 'chill', modo_efectivo: 'chill', resena: null, todos: [] };
  const h = js('paxHtmlAjustes(__p)');
  assert.ok(h.includes('Pines en el mapa') && h.includes('data-pax-pines') && !h.includes('cab-toggle on'));
  js('aeroPines = true');
  assert.ok(js('paxHtmlAjustes(__p)').includes('cab-toggle on'));
  js('aeroPines = false');
  js('aeroPin("bien", "hola")');      // apagado: no hace nada (ni rompe sin mapa)
  assert.equal(js('aeroMarcas.length'), 0);
});

test('mapa de asientos: colores, libres, el que habla y el tocado', () => {
  app.ctx.__p = { humor: 60, estado: 'Tranquilos', puntaje: 90, nota: 'A', modo: 'auto', modo_efectivo: 'estandar', resena: null,
    filas: 2, letras: 'ABCDEF', asientos: { '1A': -15, '1C': 10, '2F': 0 },
    todos: [{ texto: 'Qué curva', tono: 'mal', asiento: '1A' }] };
  const h = js('paxHtmlAsientos(__p, "1A")');
  assert.equal((h.match(/pax-libre/g) || []).length, 9);
  assert.ok(h.includes('data-asiento="1A"') && /class="pax-ocupado sel habla dijo"/.test(h));
  assert.ok(h.includes('3 pasajeros') === false && h.includes('<b>1A</b> · Inquieto · de los nerviosos · «Qué curva»'));
  assert.ok(js('paxHtmlAsientos(__p, null)').includes('3 pasajeros a bordo de 12'));
  assert.equal(js('paxHtmlAsientos({ sin_pasajeros: true, asientos: {} })'), '');
});

test('nombres: corto en los comentarios y completo al tocar el asiento', () => {
  assert.equal(js('paxCorto("María José Gómez")'), 'María G.');
  app.ctx.__p = { humor: 70, estado: 'Tranquilos', puntaje: 90, nota: 'A', modo: 'auto', modo_efectivo: 'estandar', resena: null,
    filas: 1, letras: 'ABCDEF', asientos: { '1A': 0 }, nombres: { '1A': 'Laura Ríos' },
    todos: [{ texto: 'Bien', tono: 'bien', asiento: '1A', nombre: 'Laura Ríos' }] };
  assert.ok(js('paxHtmlAsientos(__p, "1A")').includes('<b>Laura Ríos</b> · 1A'));
});


test('vuelo de carga: manifiesto y estado de la carga', () => {
  app.ctx.__p = { humor: 75, estado: 'Tranquilos', puntaje: 82, nota: 'B', modo: 'auto', modo_efectivo: 'estandar', resena: null, todos: [],
    sin_pasajeros: true, estado_carga: 'Bien, algún golpe', carga: { nombre: 'Flores frescas', kg: 15300, fragil: false, perecedero: true } };
  const h = js('paxHtml(__p)');
  assert.ok(h.includes('Flores frescas') && h.includes('15,3 t') && h.includes('perecedera') && h.includes('Bien, algún golpe'));
  assert.ok(!h.includes('pax-avion'));
});

test('personalidad del pasajero debajo del nombre al tocar un asiento', () => {
  app.ctx.__p = { humor: 70, estado: 'Tranquilos', puntaje: 90, nota: 'A', modo: 'auto', modo_efectivo: 'estandar', resena: null,
    filas: 1, letras: 'ABCDEF', asientos: { '1A': -12, '1B': 8 }, nombres: { '1A': 'Laura Ríos', '1B': 'Carlos Díaz' },
    perfiles: { '1A': 'nervioso', '1B': 'medico' }, todos: [] };
  const h = js('paxHtmlAsientos(__p, "1A")');
  assert.ok(h.includes('<div class="pax-asiento-cab"><b>Laura Ríos</b> · 1A</div><div class="pax-asiento-perfil">Nervioso</div>'));
  assert.ok(js('paxHtmlAsientos(__p, "1B")').includes('<div class="pax-asiento-perfil">Médico a bordo</div>'));
});

test('evento raro en cabina: desvío recomendado y médico a bordo', () => {
  app.ctx.__p = { humor: 62, estado: 'Tranquilos', puntaje: 95, nota: 'S', modo: 'auto', modo_efectivo: 'estandar', resena: null, todos: [],
    evento_raro: { clave: 'desmayo', titulo: 'Emergencia médica en cabina', mensaje: 'Ana se desmayó en 1A <urgente>',
      requiere_desvio: true, medico_a_bordo: true } };
  const h = js('paxHtml(__p)');
  assert.ok(h.includes('pax-evento-raro desvio') && h.includes('Desvío recomendado') && h.includes('Médico a bordo asistiendo') && !h.includes('<urgente>'));
  assert.equal(js('paxHtmlEventoRaro(null)'), '');
});

test('edad y género visibles al tocar un asiento, con fallback seguro si faltan', () => {
  app.ctx.__p = { humor: 70, estado: 'Tranquilos', puntaje: 90, nota: 'A', modo: 'auto', modo_efectivo: 'estandar', resena: null,
    filas: 1, letras: 'ABCDEF', asientos: { '1A': -12, '1B': 8, '1C': 0 },
    nombres: { '1A': 'Laura Ríos', '1B': 'Carlos Díaz', '1C': 'Sofía Paz' },
    perfiles: { '1A': 'nervioso', '1B': 'medico', '1C': 'turista' },
    edades: { '1A': 25, '1B': 41 }, generos: { '1A': 'F', '1B': 'M' }, todos: [] };
  const hA = js('paxHtmlAsientos(__p, "1A")');
  assert.ok(hA.includes('<div class="pax-asiento-perfil">Nervioso</div><div class="pax-asiento-demo">25 años · Mujer</div>'));
  const hB = js('paxHtmlAsientos(__p, "1B")');
  assert.ok(hB.includes('<div class="pax-asiento-demo">41 años · Hombre</div>'));
  const hC = js('paxHtmlAsientos(__p, "1C")');
  assert.ok(hC.includes('<div class="pax-asiento-perfil">Turista</div>') && !hC.includes('pax-asiento-demo') && !hC.includes('undefined'));
});


test('con un dedo en el avión, o mientras desliza, el refresco espera', () => {
  js(`
    globalThis.__body = { innerHTML: '', querySelector: () => null };
    const origGet = document.getElementById;
    document.getElementById = id => id === 'pax-body' ? globalThis.__body : origGet.call(document, id);
    aeroAbierto = () => true;
    dspPestana = 'pasajeros';
    paxDatos = { humor: 70, estado: 'Tranquilos', puntaje: 90, nota: 'A', modo: 'auto', modo_efectivo: 'estandar',
      resena: null, filas: 2, letras: 'ABCDEF', asientos: { '1A': 0 }, todos: [] };
    paxTocando = true;
    paxPintar();
    globalThis.__pospuesto = paxPintarPendiente && globalThis.__body.innerHTML === '';
    paxTocando = false;
    paxPintar(true);
    globalThis.__pintado = globalThis.__body.innerHTML.length > 0 && !paxPintarPendiente;
    document.getElementById = origGet;
  `);
  assert.equal(js('__pospuesto'), true);
  assert.equal(js('__pintado'), true);
});

test('acercar deja quieto lo que está bajo los dedos y nunca se sale de los bordes', () => {
  js('globalThis.__m = { W: 400, H: 400, w: 400, h: 1200 }');
  const v = JSON.parse(js('JSON.stringify(paxVisorAcercar({ z: 1, x: 0, y: -300 }, __m, 2, 100, 150))'));
  assert.deepEqual(v, { z: 2, x: -100, y: -750 });          // el punto (100, 450) del avión sigue en (100, 150)
  const lim = e => JSON.parse(js('JSON.stringify(paxVisorLimitar(' + e + ', __m))'));
  assert.deepEqual(lim('{ z: 1, x: 90, y: 50 }'), { z: 1, x: 0, y: 0 });
  assert.deepEqual(lim('{ z: 1, x: 0, y: -5000 }'), { z: 1, x: 0, y: -800 });
  assert.equal(lim('{ z: 99, x: 0, y: 0 }').z, 4);
  const todo = lim('{ z: 0.01, x: 0, y: 0 }');              // lo más lejos: el avión entero, centrado
  assert.ok(Math.abs(todo.z - 1 / 3) < 1e-9 && Math.abs(todo.y) < 1e-9 && todo.x > 130);
});

test('desembarque simple en puerta: barra de progreso y asientos atenuados', () => {
  app.ctx.__p = { humor: 80, estado: 'Contentos', puntaje: 100, nota: 'S', modo: 'auto', modo_efectivo: 'estandar', resena: null,
    filas: 1, letras: 'ABCDEF', asientos: { '1A': 0, '1B': 5 },
    desembarque: { activo: true, completado: false, inicial: 2, bajados: 1, restantes: 1, progreso: 50, asientos_fuera: ['1A'] },
    todos: [] };
  const h = js('paxHtml(__p)');
  assert.ok(h.includes('Desembarcando · 1 / 2 pasajeros') && h.includes('width:50%'));
  assert.ok(h.includes('class="pax-ocupado bajo" data-asiento="1A"'));
  assert.ok(js('paxHtmlDesembarque({ completado: true, inicial: 2, progreso: 100 })').includes('Desembarque completo · 2 pasajeros'));
  assert.equal(js('paxHtmlDesembarque(null)'), '');
});

test('tarjeta del asiento con memoria en vuelo, desembarque y fila actual', () => {
  app.ctx.__p = { humor: 75, estado: 'Contentos', puntaje: 98, nota: 'S', modo: 'auto', modo_efectivo: 'estandar', resena: null,
    filas: 2, letras: 'ABCDEF', asientos: { '1A': -10, '2B': 6 },
    nombres: { '1A': 'Laura Ríos', '2B': 'Carlos Díaz' },
    perfiles: { '1A': 'nervioso', '2B': 'frecuente' },
    edades: { '1A': 29, '2B': 44 }, generos: { '1A': 'F', '2B': 'M' },
    memoria: { '1A': { malas: 2, buenas: 0 } },
    desembarque: { activo: true, completado: false, inicial: 2, bajados: 1, restantes: 1, progreso: 50, fila_actual: 2, asientos_fuera: ['1A'] },
    todos: [] };
  const h = js('paxHtmlAsientos(__p, "1A", 1.35)');
  assert.ok(h.includes('class="pax-ocupado sel bajo" data-asiento="1A"'));
  assert.ok(h.includes('<b>Laura Ríos</b> · 1A') && h.includes('Nervioso') && h.includes('29 años · Mujer'));
  assert.ok(h.includes('pax-asiento-mem') && h.includes('2 quejas previas') && h.includes('Ya desembarcó'));
  assert.ok(js('paxHtmlDesembarque(__p.desembarque)').includes('50% · Fila 2'));
});

test('Fase 4/5: paxHtmlEmergencia muestra estado de impacto y consecuencias humanas', () => {
  app.ctx.__pEmerg = {
    estado_emergencia: 'EVACUACION_IMPACTO',
    consecuencias: { causa: 'accidente_impacto', severidad: 0.85, ocupacion: 100, ilesos: 40, heridos_leves: 30, heridos_graves: 20, fallecidos: 10 },
  };
  const h = js('paxHtmlEmergencia(__pEmerg)');
  assert.ok(h.includes('pax-emergencia crit'));
  assert.ok(h.includes('Impacto / Evacuación'));
  assert.ok(h.includes('Ilesos: <b>40</b>') && h.includes('Heridos leves: <b>30</b>'));
  assert.ok(h.includes('Heridos graves: <b>20</b>') && h.includes('Fallecidos: <b>10</b>'));
  assert.equal(js('paxHtmlEmergencia({ estado_emergencia: "NORMAL", consecuencias: null })'), '');
});

test('Fase 1: paxHtmlServicio renderiza estados disponibles, progreso, suspendido y vuelo corto', () => {
  const disp = js('paxHtmlServicio({ estado: "NO_INICIADO", disponible: true, motivo: "Listo para iniciar servicio" })');
  assert.ok(disp.includes('data-pax-servicio="1"') && disp.includes('Iniciar servicio'));
  const corto = js('paxHtmlServicio({ estado: "NO_INICIADO", disponible: false, motivo: "No disponible en vuelo corto (< 40 min)" })');
  assert.ok(!corto.includes('data-pax-servicio') && corto.includes('vuelo corto'));
  const prog = js('paxHtmlServicio({ estado: "OFRECIENDO_BEBIDA_SNACK", disponible: false, progreso: 45, motivo: "Sirviendo…" })');
  assert.ok(prog.includes('45%') && prog.includes('width:45%'));
  const susp = js('paxHtmlServicio({ estado: "SUSPENDIDO_TURBULENCIA", disponible: true, motivo: "Listo para reanudar servicio" })');
  assert.ok(susp.includes('pax-servicio susp') && susp.includes('Reanudar servicio'));
});

test('Fase 5: badge discreto Ya voló contigo en mapa y tarjeta de asiento', () => {
  app.ctx.__pVip = {
    humor: 80, estado: 'Contentos', puntaje: 96, nota: 'A', modo: 'auto', modo_efectivo: 'estandar', resena: null,
    filas: 2, letras: 'ABCDEF', asientos: { '1A': 8 },
    nombres: { '1A': 'Sofía Herrera' }, perfiles: { '1A': 'frecuente' }, edades: { '1A': 38 }, generos: { '1A': 'F' },
    recurrentes: { '1A': { nombre: 'Sofía Herrera', recurrente: true, ultimo_destino: 'SKCG' } },
    todos: [],
  };
  const h = js('paxHtmlAsientos(__pVip, "1A", 1)');
  assert.ok(h.includes('pax-ocupado sel vip'));
  assert.ok(h.includes('pax-vip-badge') && h.includes('Ya voló contigo'));
  assert.ok(h.includes('Voló contigo a SKCG'));
});

test('Fase 7: paxHtmlEmergencia renderiza botones táctiles de alternos cercanos y estado de desvío', () => {
  app.ctx.__pAlt = {
    estado_emergencia: 'EMERGENCIA_ACTIVA',
    desvio: { desvio: true, destino_original: 'SKCL', destino_alterno: 'SKPE', nombre_alterno: 'Pereira' },
    alternos: [
      { icao: 'SKPE', nombre: 'Pereira', distancia_nm: 42.5, rumbo_deg: 195, eta_min: 11 },
      { icao: 'SKBO', nombre: 'Bogotá', distancia_nm: 88.0, rumbo_deg: 120, eta_min: 19 },
    ],
  };
  const h = js('paxHtmlEmergencia(__pAlt)');
  assert.ok(h.includes('data-pax-desviar="SKPE"') && h.includes('42.5 NM') && h.includes('195°') && h.includes('~11 min'));
  assert.ok(h.includes('Desviando a <b>SKPE</b>'));
});

test('Fase 1: paxHtmlAsientos muestra hecho confirmado (Estatus: Diamond) en la tarjeta del asiento', () => {
  app.ctx.__pHecho = {
    humor: 78, estado: 'Contentos', puntaje: 95, nota: 'A', modo: 'auto', modo_efectivo: 'estandar', resena: null,
    filas: 2, letras: 'ABCDEF', asientos: { '2A': 4 },
    nombres: { '2A': 'Camila Soto' }, perfiles: { '2A': 'ejecutivo' }, edades: { '2A': 34 }, generos: { '2A': 'F' },
    hechos_confirmados: [{ tipo: 'estatus', valor: 'Diamond', asiento: '2A', resumen: 'Camila Soto (2A) tiene estatus Diamond' }],
    todos: [],
  };
  const h = js('paxHtmlAsientos(__pHecho, "2A", 1)');
  assert.ok(h.includes('Estatus: Diamond'));
});

test('Fase 3: paxHtmlEmergencia muestra destino alterno + destino_original y paxDesviarAlterno no muta ante fallo de red', async () => {
  app.ctx.__pDesvF3 = {
    estado_emergencia: 'EMERGENCIA_ACTIVA',
    desvio: { desvio: true, destino_original: 'SKCL', destino_alterno: 'SKPE', nombre_alterno: 'Pereira' },
  };
  const h = js('paxHtmlEmergencia(__pDesvF3)');
  assert.ok(h.includes('Desviando a <b>SKPE</b>') && h.includes('antes SKCL') && h.includes('MSFS 2020'));

  // Fallo de red en paxDesviarAlterno NO muta paxDatos
  js(`{
    paxDatos = { humor: 70, desvio: { desvio: false, destino_original: 'SKCL' } };
    globalThis.__origFetchF3 = globalThis.fetch;
    globalThis.fetch = () => Promise.reject(new Error('NetworkError'));
  }`);
  const rErr = await app.ctx.paxDesviarAlterno('SKPE');
  assert.equal(rErr.ok, false);
  assert.equal(js('paxDatos.desvio.desvio'), false);

  // Éxito actualiza paxDatos preservando destino_original
  js(`globalThis.fetch = () => Promise.resolve({
    ok: true,
    json: () => Promise.resolve({
      ok: true, icao: 'SKPE', nombre: 'Pereira', destino_original: 'SKCL',
      aviso_plan: 'Desvío activo a Pereira (SKPE). Recuerda actualizar el destino en MSFS 2020.',
      pasajeros: { humor: 65, desvio: { desvio: true, destino_original: 'SKCL', destino_alterno: 'SKPE', nombre_alterno: 'Pereira' } },
    }),
  });`);
  const rOk = await app.ctx.paxDesviarAlterno('SKPE');
  assert.equal(rOk.ok, true);
  assert.equal(js('paxDatos.desvio.destino_alterno'), 'SKPE');
  assert.equal(js('paxDatos.desvio.destino_original'), 'SKCL');
  js(`globalThis.fetch = globalThis.__origFetchF3;`);
});

test('Fase 4: paxHtmlDesembarque bloquea desembarque sin parking confirmado y paxPedir conserva estado ante error HTTP', async () => {
  assert.equal(js('paxHtmlDesembarque({ activo: true, parking_confirmado: false, bajados: 1, inicial: 10, progreso: 10 })'), '');
  const okHtml = js('paxHtmlDesembarque({ activo: true, parking_confirmado: true, bajados: 4, inicial: 10, progreso: 40, fila_actual: 2 })');
  assert.ok(okHtml.includes('Desembarcando · 4 / 10'));

  const panelEnc = js('paxHtml({ humor: 68, estado: "Tranquilos", puntaje: 92, nota: "A", modo: "auto", modo_efectivo: "estandar", tramo_encadenado: 1, evacuacion_activa: false, desembarque: null, todos: [] })');
  assert.ok(panelEnc.includes('Tramo encadenado #1'));

  // Error HTTP 500 en paxPedir conserva paxDatos intacto
  js(`{
    paxDatos = { humor: 77, estado: 'Contentos', tramo_encadenado: 1, desembarque: null };
    globalThis.__origFetchF4 = globalThis.fetch;
    globalThis.fetch = () => Promise.resolve({ ok: false, status: 500, json: () => Promise.resolve({ ok: false }) });
    paxPedir();
  }`);
  await new Promise(r => setImmediate(r));
  assert.equal(js('paxDatos.humor'), 77);
  assert.equal(js('paxDatos.tramo_encadenado'), 1);
  js(`globalThis.fetch = globalThis.__origFetchF4;`);
});

test('Fase 5: badge de alerta con código/causa/acción y cambio de perfil sin mutar ante error de red', async () => {
  app.ctx.__pAlF5 = {
    estado_emergencia: 'EMERGENCIA_ACTIVA',
    ultima_alerta: { codigo: 'MED', causa: 'Emergencia médica en cabina', accion: 'desviar' },
    desvio: { desvio: true, destino_original: 'SKCL', destino_alterno: 'SKPE', nombre_alterno: 'Pereira' },
  };
  const h = js('paxHtmlEmergencia(__pAlF5)');
  assert.ok(h.includes('[MED]') && h.includes('Emergencia médica en cabina') && h.includes('Evaluar desvío'));
  assert.ok(h.includes('Desviando a <b>SKPE</b>'));

  // Cambio de perfil falla por red -> no muta paxDatos.perfil_vuelo
  js(`{
    paxDatos = { humor: 75, perfil_vuelo: 'carrera' };
    globalThis.__origFetchF5 = globalThis.fetch;
    globalThis.fetch = () => Promise.reject(new Error('Offline'));
  }`);
  const rErr = await app.ctx.paxCambiarPerfilVuelo('casual_hermano');
  assert.equal(rErr.ok, false);
  assert.equal(js('paxDatos.perfil_vuelo'), 'carrera');

  // Cambio exitoso sí actualiza paxDatos.perfil_vuelo
  js(`globalThis.fetch = () => Promise.resolve({ ok: true, json: () => Promise.resolve({ ok: true, perfil_vuelo: 'casual_hermano' }) });`);
  const rOk = await app.ctx.paxCambiarPerfilVuelo('casual_hermano');
  assert.equal(rOk.ok, true);
  assert.equal(js('paxDatos.perfil_vuelo'), 'casual_hermano');
  js(`globalThis.fetch = globalThis.__origFetchF5;`);
});

test('Fase 6 E2E: paxHtml muestra badge Crucero relax + Silencio nocturno junto a desvío sin perder destino_original', () => {
  const h = js('paxHtml({ humor: 82, estado: "Contentos", puntaje: 98, nota: "A+", modo: "auto", modo_efectivo: "estandar", modo_relax_crucero: true, modo_nocturno_silencio: true, desvio: { desvio: true, destino_original: "SKBO", destino_alterno: "SKRG", nombre_alterno: "Rionegro" }, estado_emergencia: "EMERGENCIA_ACTIVA", todos: [] })');
  assert.ok(h.includes('Crucero relax') && h.includes('Silencio nocturno'));
  assert.ok(h.includes('Desviando a <b>SKRG</b>') && h.includes('antes SKBO'));
});

test('Fase 7: badge de tramo encadenado muestra salto, conexión parcial o sin escala en terminal regional y fatiga', () => {
  const hHub = js('paxHtml({ humor: 64, estado: "Tranquilos", puntaje: 90, nota: "A", modo: "auto", modo_efectivo: "estandar", tramo_encadenado: 2, numero_tramo: 3, nivel_fatiga: 0.4, categoria_ruta_previa: "hub_conexion", proporcion_conexion: 0.35, resumen_tramo_anterior: { numero_tramo: 2, destino_icao: "SKBO", toque_duro: true, hubo_desvio: false }, todos: [] })');
  assert.ok(hHub.includes('Tramo encadenado #2') && hHub.includes('Salto 3') && hHub.includes('Conexión 35%') && hHub.includes('Fatiga 40%') && hHub.includes('Recuerdan toque duro'));

  const hReg = js('paxHtml({ humor: 75, estado: "Contentos", puntaje: 95, nota: "A", modo: "auto", modo_efectivo: "estandar", tramo_encadenado: 1, numero_tramo: 2, nivel_fatiga: 0.04, categoria_ruta_previa: "regional_terminal", proporcion_conexion: 0, resumen_tramo_anterior: { numero_tramo: 1, destino_icao: "SKRH", toque_duro: false, hubo_desvio: false }, todos: [] })');
  assert.ok(hReg.includes('Sin escala en SKRH') && !hReg.includes('Recuerdan toque duro'));
});

test('Fase 8: badge compacto de escala cumplida (+35 min) en paxHtml', () => {
  const h = js('paxHtml({ humor: 80, estado: "Contentos", puntaje: 95, nota: "A", modo: "auto", modo_efectivo: "estandar", escala_cumplida: true, ultima_escala_min: 35, todos: [] })');
  assert.ok(h.includes('Escala cumplida · +35 min'));
});

test('Paso 6 (2026-12-21: en Llegada y como botón normal): Desembarcar junto a la barra de desembarque', () => {
  js("aeroMomentoActual = 'llegada'");
  const h = js('paxHtml({ humor: 78, estado: "Contentos", puntaje: 92, nota: "A", modo: "auto", modo_efectivo: "estandar", desembarque: { activo: true, parking_confirmado: true, total: 80, desembarcados: 20, progreso: 0.25 }, todos: [] })');
  assert.ok(h.includes('data-cab-desembarcar="1"'));
  js("aeroMomentoActual = 'antes'");
  assert.ok(h.includes('class="pax-desembarque-resp"') && h.includes('class="dsp-chip"'));
  assert.ok(!h.includes('dsp-btn dsp-sec cab-desembarque-btn'));
  // Mantiene intacto el contrato de paxHtmlDesembarque cuando no hay parking confirmado
  const hBloq = js('paxHtmlDesembarque({ activo: true, parking_confirmado: false, progreso: 0.5 })');
  assert.equal(hBloq, '');
});

test('Tanda 4 #2: cabinas genéricas (Avioneta 2 filas A_B, Avión ejecutivo, Regional, Fuselaje ancho) dibujan SVG válido', () => {
  const casos = [
    { cabina: 'Avioneta', zonas: [{ filas: 2, letras: 'A_B', clase: 'y' }], asientos: { '1A': 0, '2B': 5 }, titulo: 'Avioneta · 2 filas' },
    { cabina: 'Avión ejecutivo', zonas: [{ filas: 4, letras: 'A_D', clase: 'j' }], asientos: { '1A': 4, '4D': -2 }, titulo: 'Avión ejecutivo · 4 filas' },
    { cabina: 'Regional', zonas: [{ filas: 12, letras: 'AB_CD', clase: 'y' }], asientos: { '1A': 0, '12D': 0 }, titulo: 'Regional · 12 filas' },
    { cabina: 'Fuselaje ancho', zonas: [{ filas: 4, letras: 'A_CD_G', clase: 'j' }, { filas: 20, letras: 'ABC_DEF_GHJ', clase: 'y' }], asientos: { '1A': 2, '10E': -4 }, titulo: 'Fuselaje ancho · 24 filas' },
  ];
  casos.forEach(c => {
    app.ctx.__pCab = {
      humor: 76, estado: 'Contentos', puntaje: 94, nota: 'A', modo: 'auto', modo_efectivo: 'estandar',
      sin_pasajeros: false, cabina: c.cabina, zonas: c.zonas, asientos: c.asientos, todos: [],
    };
    const svg = js('paxHtmlAsientos(__pCab, null)');
    assert.ok(svg.includes('class="pax-avion"'), c.cabina);
    assert.ok(!svg.includes('NaN'), 'No debe haber NaN en SVG de ' + c.cabina);
    const vb = svg.match(/viewBox="0 0 ([0-9.-]+) ([0-9.-]+)"/);
    assert.ok(vb, 'Debe tener viewBox válido en ' + c.cabina);
    assert.ok(Number(vb[1]) > 0 && Number(vb[2]) > 0, 'Ancho y alto positivos en ' + c.cabina);
    const full = js('paxHtml(__pCab)');
    assert.ok(full.includes(c.titulo), 'Debe mostrar título ' + c.titulo);
  });
});

test('Tanda 4 #3: vuelo de carga sin manifiesto (sin_pasajeros: true, carga: null) solo muestra Carga a bordo y puntaje, y puntito sin color', () => {
  const { cargarApp } = require('./entorno');
  const iso = cargarApp();
  iso.ctx.__pCarga = {
    humor: 75, estado: 'Contentos', puntaje: 96, nota: 'A+', modo: 'auto', modo_efectivo: 'estandar',
    sin_pasajeros: true, carga: null,
    asientos: { '1A': 0 },
    todos: [{ texto: 'Comentario residual de pasajero', tono: 'bien', asiento: '1A', nombre: 'Ana Ruiz' }],
  };
  const h = iso.js('paxHtml(__pCarga)');
  assert.ok(h.includes('Carga a bordo'));
  assert.ok(h.includes('Puntaje del vuelo') && h.includes('96 · A+'));
  assert.ok(!h.includes('Ánimo a bordo'), 'No debe mostrar ánimo de pasajeros');
  assert.ok(!h.includes('pax-avion'), 'No debe mostrar mapa de asientos');
  assert.ok(!h.includes('Lo que dicen'), 'No debe mostrar sección Lo que dicen');
  assert.ok(!h.includes('Comentario residual de pasajero'), 'No debe mostrar comentarios de pasajeros');
  assert.ok(!h.includes('data-cab-desembarcar'), 'No debe mostrar botón de desembarcar pasajeros');

  // El puntito de humor del botón no muestra color cuando sin_pasajeros es true
  const bg = iso.js(`(() => {
    const puntoMock = { style: { background: '#4ade80' } };
    const origGet = document.getElementById;
    document.getElementById = id => id === 'pax-punto' ? puntoMock : origGet.call(document, id);
    paxDatos = __pCarga;
    paxPintar();
    document.getElementById = origGet;
    return puntoMock.style.background;
  })()`);
  assert.equal(bg, 'transparent');
});

// ---- Cabina real del avión cargado (server/datos/cabinas.json, 2026-12-21) ----
const PLANOS = JSON.parse(require('fs').readFileSync(require('path').join(__dirname, '..', 'server', 'datos', 'cabinas.json'), 'utf8'));

test('paxSvgCabina dibuja los 49 aviones sin NaN y con todos sus asientos', () => {
  for (const [icao, c] of Object.entries(PLANOS)) {
    if (icao.startsWith('_')) continue;
    app.ctx.__c = c;
    const h = js('paxSvgCabina(__c, null, null)');
    assert.ok(!/NaN|undefined|Infinity/.test(h), icao);
    if (c.pasajeros === false) continue;
    const total = c.zonas.reduce((a, z) => a + z.filas * z.letras.replace(/_/g, '').length, 0);
    const n = (h.match(/class="pax-(libre|ocupado)/g) || []).length;
    assert.equal(n, total, icao);
  }
});

test('paxSvgCabina: sin pasajeros, y asientos ocupados con su humor', () => {
  app.ctx.__c = PLANOS.FA18;
  const h = js('paxSvgCabina(__c, null, null)');
  assert.ok(h.includes('SIN PASAJEROS') && !h.includes('data-asiento'));
  app.ctx.__c = PLANOS.AT76;
  app.ctx.__p = { humor: 80, asientos: { '1A': 0, '2C': -70 }, todos: [{ asiento: '2C', texto: 'uy', tono: 'mal' }] };
  const h2 = js('paxSvgCabina(__c, __p, "1A")');
  assert.ok(h2.includes('data-asiento="1A"') && h2.includes('class="pax-ocupado sel"'));
  assert.ok(/class="pax-ocupado habla dijo" data-asiento="2C"[^>]*fill="#ef4444"/.test(h2));
});

test('paxPedirPlano: con !r.ok o sin red no pisa el último plano', async () => {
  js('paxPlano = { nombre: "bueno" }');
  js('globalThis.__f = globalThis.fetch; globalThis.fetch = () => Promise.resolve({ ok: false, json: () => Promise.resolve({}) })');
  await js('paxPedirPlano("B788")');
  assert.equal(js('paxPlano.nombre'), 'bueno');
  js('globalThis.fetch = () => Promise.reject(new Error("red"))');
  await js('paxPedirPlano("B788")');
  assert.equal(js('paxPlano.nombre') + js('String(paxPlanoDe)'), 'buenonull');
  js('globalThis.fetch = globalThis.__f');
});

test('paxBandera: imagen por país, nada si no hay bandera; va en la tarjeta del asiento', () => {
  assert.ok(js("paxBandera('co')").includes('src="/static/img/banderas/co.svg"'));
  assert.equal(js("paxBandera('xx')"), '');
  assert.equal(js('paxBandera(null)'), '');
  const fs = require('fs'), path = require('path');
  for (const iso of js('Object.keys(PAX_BANDERAS)')) {
    assert.ok(fs.existsSync(path.join(__dirname, '..', 'static', 'img', 'banderas', iso + '.svg')), iso);
  }
  app.ctx.__p = { humor: 70, asientos: { '1A': 0 }, nombres: { '1A': 'Lucía Pérez' }, paises: { '1A': 'ar' }, todos: [],
    filas: 1, letras: 'ABCDEF' };
  assert.ok(js('paxHtmlAsientos(__p, "1A")').includes('banderas/ar.svg'));
});

test('En vuelo: la cabina arriba, servicio con cuándo empieza, sin comentarios ni ajustes', () => {
  app.ctx.__p = { humor: 70, estado: 'Tranquilos', puntaje: 90, nota: 'A', modo: 'auto', modo_efectivo: 'estandar',
    filas: 2, letras: 'ABCDEF', asientos: { '1A': 0 }, cabina: 'Airbus A320', todos: [{ texto: 'hola', tono: 'bien', asiento: '1A' }],
    servicio: { estado: 'NO_INICIADO', disponible: false, motivo: 'Empieza al llegar a crucero' } };
  const h = js('paxHtmlVuelo(__p)');
  assert.ok(h.indexOf('pax-avion') >= 0 && h.indexOf('pax-avion') < h.indexOf('Ánimo a bordo'));
  assert.ok(h.includes('Empieza al llegar a crucero'));
  assert.ok(!h.includes('Lo que dicen') && !h.includes('data-pax-modo') && !h.includes('data-cab-desembarcar') && !h.includes('pax-resena'));
});

test('Llegada: reseña en tarjetas, desembarque normal y siguiente tramo', () => {
  app.ctx.__p = { humor: 70, estado: 'Tranquilos', puntaje: 88, nota: 'A', modo: 'auto', modo_efectivo: 'estandar', todos: [],
    resena: { estrellas: 4, nota: 'A', puntaje: 88, texto: 'Buen vuelo.', motivos: [
      { motivo: 'Aterrizaje suave', puntos: 6 }, { motivo: 'Llegada 10 min tarde', puntos: -3 }] } };
  app.ctx.__est = { tramo: 1, viaje: { tramos: [{ vuelo: 'AV 1', destino: 'SKRG', estado: 'hecho' }, { vuelo: 'AV 2', destino: 'SKCG', estado: 'pendiente' }] } };
  const h = js('paxHtmlLlegada(__p, __est)');
  assert.ok(h.includes('★★★★☆') && h.includes('88 · A'));
  assert.ok(h.includes('Lo mejor') && h.includes('Aterrizaje suave') && h.includes('Lo peor') && h.includes('Llegada 10 min tarde'));
  assert.ok(h.includes('data-siguiente-tramo') && h.includes('AV 2') && h.includes('SKCG'));
  assert.ok(!js('paxHtmlLlegada(__p, { tramo: 2, viaje: __est.viaje })').includes('data-siguiente-tramo'));
});

test('El avión con asientos se ve también antes de salir y en toda la llegada', () => {
  app.ctx.__p = { humor: 70, estado: 'Tranquilos', puntaje: 88, nota: 'A', todos: [], resena: null, cabina: 'A320',
    asientos: [{ id: '1A', fila: 1, letra: 'A', humor: 70 }] };
  assert.ok(js('paxHtmlLlegada(__p, {})').includes('pax-cabina-sec'));
  js('paxDatos = __p');
  assert.ok(js('dspHtmlCabinaAntes()').includes('pax-cabina-sec'));
  js('paxDatos = Object.assign({}, __p, { sin_pasajeros: true })');
  assert.equal(js('dspHtmlCabinaAntes()'), '');
  js('paxDatos = null');
});

test('El icono Viaje también muestra el avión mientras hay tramo pendiente', () => {
  js("paxDatos = { cabina: 'A320', asientos: [{ id: '1A', fila: 1, letra: 'A', humor: 70 }] }");
  app.ctx.__e = { tramo: 0, viaje: { aerolinea: 'avianca', tipo_nombre: 'A320', tramos: [{ vuelo: 'AV 1', origen: 'SKBO', destino: 'SKCG', estado: 'pendiente', dist_nm: 354, bloque_min: 75 }] } };
  assert.ok(js('dspHtmlViajeDia(__e)').includes('pax-cabina-sec'));
  app.ctx.__e.tramo = 1;
  assert.ok(!js('dspHtmlViajeDia(__e)').includes('pax-cabina-sec'));
  js('paxDatos = null');
});

test('desvío del capitán: solo en el aire, elegir y confirmar por separado', () => {
  app.ctx.__p = { alternos: [] };
  js('lastState = { on_ground: true }');
  assert.equal(js('paxHtmlDesvio(__p)'), '');
  js('lastState = { on_ground: false }');
  assert.match(js('paxHtmlDesvio(__p)'), /data-pax-desvio="abrir"/);
  js("paxDesv = { abierto: true, motivo: 'clima', elegido: null, lista: [{ icao: 'SKPE', nombre: 'Pereira', distancia_nm: 42.4, rumbo_deg: 95, eta_min: 11 }] }");
  let h = js('paxHtmlDesvio(__p)');
  assert.ok(h.includes('data-pax-desvio-elegir="SKPE"') && !h.includes('data-pax-desviar='));
  js("paxDesv.elegido = 'SKPE'");
  h = js('paxHtmlDesvio(__p)');
  assert.ok(h.includes('data-pax-desviar="SKPE" data-motivo="clima"'));
  // Con el desvío puesto se ofrece volver, no desviarse otra vez
  app.ctx.__p = { estado_emergencia: 'NORMAL', desvio: { destino_alterno: 'SKPE', destino_original: 'SKCL' } };
  assert.equal(js('paxHtmlDesvio(__p)'), '');
  h = js('paxHtmlEmergencia(__p)');
  assert.ok(h.includes('data-pax-desvio="volver"') && !h.includes('⚠️'));
  js("paxDesv = { abierto: false, lista: null, motivo: 'clima', elegido: null }; lastState = null");
});

test('el 747 dibuja el piso de arriba aparte, con sus filas 81 en adelante, y los otros no', () => {
  const { js } = cargarApp();
  js(`__c = { familia: 'widebody', fuselaje: { ancho: 1.6 }, alas: { desde_fila: 1, hasta_fila: 2 }, motores: { donde: 'ala', n: 4 }, pasajeros: true,
    zonas: [{ clase: 'y', filas: 3, letras: 'ABC_DEFG_HJK' }, { clase: 'j', filas: 2, letras: 'AC_HK', desde: 81 }] }`);
  const s = js(`paxSvgCabina(__c, { asientos: { '3A': 0, '81A': 0, '82K': 0 }, humor: 70 }, null)`);
  assert.match(s, /PISO DE ARRIBA/);
  for (const a of ['3A', '81A', '82K']) assert.ok(s.includes(`data-asiento="${a}"`), a);
  assert.ok(!s.includes('data-asiento="4'));
  assert.ok(!/NaN/.test(s));
  js(`__c.zonas.pop()`);
  assert.doesNotMatch(js(`paxSvgCabina(__c, { asientos: {}, humor: 70 }, null)`), /PISO DE ARRIBA/);
});
