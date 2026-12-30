// Pruebas de static/vista/electro.js (Fase 4 / IDEA 5: ventanas electrocrómicas del 787)
const test = require('node:test');
const assert = require('node:assert/strict');
const path = require('node:path');

const Electro = require(path.resolve(__dirname, '../static/vista/electro.js'));

test('tiene exactamente 5 niveles crecientes y conserva cada ventana independiente', () => {
  assert.equal(Electro.NIVELES.length, 5);
  assert.equal(Electro.NIVELES[0], 0);
  assert.ok(Electro.NIVELES[4] > 0.9 && Electro.NIVELES[4] < 1);
  for (let i = 1; i < 5; i++) assert.ok(Electro.NIVELES[i] > Electro.NIVELES[i - 1]);

  const el = Electro.crear({ nVentanas: 10, idxMia: 2, inicial: 0 });
  assert.equal(el.nivelDe(2), 0);
  assert.equal(el.tocar(2, 1).nivel, 1);
  assert.equal(el.tocar(2, 1).nivel, 2);
  assert.equal(el.tocar(2, -1).nivel, 1);
  // No pasa de 0 ni de 4
  assert.equal(el.tocar(2, -5).nivel, 0);
  assert.equal(el.tocar(2, 9).nivel, 4);
  // Ciclar vuelve a 0 desde 4
  assert.equal(el.ciclar(2).nivel, 0);
  // Tocar otra ventana no pisa la tuya
  el.tocar(5, 3);
  assert.equal(el.nivelDe(2), 0);
});

test('transición gradual: modo rápido (~8 s) y modo tiempo real asimétrico (aclarar más lento que oscurecer)', () => {
  const rap = Electro.crear({ nVentanas: 4, idxMia: 0, inicial: 0, vel: 'rapido' });
  rap.tocar(0, 4);
  rap.paso(4, {});
  assert.ok(rap.valorDe(0) > 0.4 && rap.valorDe(0) < 0.6);
  rap.paso(5, {});
  assert.ok(Math.abs(rap.valorDe(0) - Electro.NIVELES[4]) < 1e-5);

  const real = Electro.crear({ nVentanas: 4, idxMia: 0, inicial: 0, vel: 'real' });
  real.tocar(0, 4);
  real.paso(30, {});
  const a30Osc = real.valorDe(0);
  assert.ok(a30Osc > 0.45 && a30Osc < 0.55);
  real.paso(35, {});
  assert.ok(Math.abs(real.valorDe(0) - Electro.NIVELES[4]) < 1e-5);

  // Al aclarar tarda el doble (120 s vs 60 s)
  real.tocar(0, -4);
  real.paso(30, {});
  const bajado = Electro.NIVELES[4] - real.valorDe(0);
  assert.ok(bajado > 0.2 && bajado < 0.3, `en 30 s debe aclarar ~0.25, dio ${bajado}`);
});

test('en vuelos largos la tripulación oscurece y bloquea para dormir, y aclara antes de aterrizar', () => {
  const el = Electro.crear({ nVentanas: 8, idxMia: 1, inicial: 0 });
  const r1 = el.paso(1, { largo: true, suelo: false, agl: 36000, vs: 0, postComida: true, min: 220 });
  assert.ok(r1.aviso && /oscureci/i.test(r1.aviso));
  assert.equal(el.bloqueo, true);
  assert.equal(el.nivelDe(1), 4);
  assert.equal(el.nivelDe(6), 4);
  // Mientras está bloqueada, tocarla no cambia el nivel y avisa bloqueada
  const bl = el.tocar(1, -1);
  assert.equal(bl.bloqueada, true);
  assert.equal(el.nivelDe(1), 4);

  // Al iniciar descenso / acercarse al aterrizaje se desbloquea y aclara todo
  const r2 = el.paso(1, { largo: true, suelo: false, agl: 12000, vs: -1200, min: 25 });
  assert.ok(r2.aviso && /aclar/i.test(r2.aviso));
  assert.equal(el.bloqueo, false);
  assert.equal(el.nivelDe(1), 0);
  assert.equal(el.nivelDe(6), 0);
});

test('oscuridadCabina sube cuando se oscurecen las ventanas y serializar guarda cada ventana', () => {
  const el = Electro.crear({ nVentanas: 6, idxMia: 2, inicial: 0, guardadas: { 0: 0, 1: 0, 2: 0, 3: 0, 4: 0, 5: 0 } });
  assert.equal(el.oscuridadCabina(2), 0);
  el.fijar(2, 4, true);
  const soloMia = el.oscuridadCabina(2);
  assert.ok(soloMia > 0.25 && soloMia < 0.6);
  for (let i = 0; i < 6; i++) el.fijar(i, 4, true);
  assert.ok(el.oscuridadCabina(2) > 0.9);
  const ser = el.serializar(2);
  assert.equal(ser.mio, 4);
  assert.equal(ser.mapa[2], 4);
});
