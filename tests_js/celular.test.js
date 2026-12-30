const test = require('node:test');
const assert = require('node:assert/strict');
const Celular = require('../static/vista/celular.js');

test('embarque arranca con mensajes reales y no repite lote en vuelos seguidos', () => {
  const v1 = Celular.crear({ claveVuelo: 'SKRG-SKBO-1', destino: 'Bogotá', hora: 9 * 3600 });
  const v2 = Celular.crear({ claveVuelo: 'SKRG-SKBO-1', destino: 'Bogotá', hora: 12 * 3600, previo: { idxEmb: v1.idxEmb, idxAte: v1.idxAte } });
  assert.ok(Celular.sinLeerTotal(v1) >= 2);
  assert.notEqual(v1.idxEmb, v2.idxEmb);
  assert.notEqual(v1.idxAte, v2.idxAte);
});

test('en crucero no hay señal y los mensajes escritos quedan en enviando hasta aterrizar', () => {
  const st = Celular.crear({ claveVuelo: 'SKRG-SKPE', destino: 'Pereira', hora: 14 * 3600 });
  // Rodaje recuerda modo avión
  const rRod = Celular.actualizar(st, { suelo: true, gs: 18, agl: 0 });
  assert.equal(rRod.recordatorioModoAvion, true);
  Celular.alternarModoAvion(st, true);
  assert.equal(st.senal, false);

  // Crucero con turbulencia
  Celular.actualizar(st, { suelo: false, gs: 420, agl: 28000, turb: 0.72, hora: 14.5 * 3600 });
  assert.equal(st.senal, false);
  const enviado = Celular.enviar(st, 'mama', 'Todo bien por acá arriba');
  assert.equal(enviado.estado, 'enviando');

  // Aterriza duro pero sigue en modo avión -> todavía sin señal, mensajes esperando
  Celular.actualizar(st, { suelo: true, gs: 40, agl: 0, aterrizajeFpm: -460, hora: 15 * 3600 });
  assert.equal(st.senal, false);
  assert.equal(enviado.estado, 'enviando');
  assert.ok(st.colaEntrante.length >= 4); // normales + turbulencia + aterrizaje duro

  // Quita modo avión -> vuelve señal, sale el pendiente y llega la ráfaga completa
  const res = Celular.alternarModoAvion(st, false);
  assert.equal(res.senal, true);
  assert.ok(res.rafaga >= 4);
  assert.equal(enviado.estado, 'enviado');
  assert.equal(st.colaEntrante.length, 0);
});

test('reacciona a retraso y desvío al aterrizar', () => {
  const st = Celular.crear({ claveVuelo: 'SKBO-SKCG', destino: 'Cartagena', retraso: true });
  Celular.actualizar(st, { suelo: false, gs: 410, agl: 30000, desvio: true });
  const r = Celular.actualizar(st, { suelo: true, gs: 12, agl: 0, destino: 'Barranquilla' });
  assert.ok(r.rafaga >= 4);
  const todos = Object.values(st.hilos).flatMap(h => h.mensajes.map(m => m.texto)).join(' ');
  assert.ok(/tarde|demora|retraso/i.test(todos));
  assert.ok(/otro lado|Barranquilla/i.test(todos));
});

test('galería guarda fotos con ruta, altitud, hora y zoom', () => {
  const st = Celular.crear({ claveVuelo: 'SKRG-KMIA', ruta: 'SKRG → KMIA', hora: 16 * 3600 + 300 });
  const f = Celular.agregarFoto(st, { dataUrl: 'data:image/jpeg;base64,AAA', alt: 34999.7, zoom: 2 });
  assert.equal(st.fotos.length, 1);
  assert.equal(f.ruta, 'SKRG → KMIA');
  assert.equal(f.alt, 35000);
  assert.equal(f.hora, '16:05');
  assert.equal(f.zoom, 2);
});
