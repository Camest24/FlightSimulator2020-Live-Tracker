// La luz del cielo de la vista de pasajero (static/vista/luz.js): tiene que ser la misma del simulador.
const test = require('node:test');
const assert = require('node:assert');
const L = require('../static/vista/luz.js');
const en = (a, m, d, h, mi = 0) => L.dias(h * 3600 + mi * 60, (Date.UTC(a, m - 1, d) - Date.UTC(a, 0, 1)) / 864e5 + 1, a);

test('la luna es la de esa noche: llena, cuarto y el eclipse de 2024 donde se vio', () => {
  assert.ok(L.luna(en(2024, 12, 15, 9), 6, -75).llena > .99); assert.ok(Math.abs(L.luna(en(2024, 12, 8, 15, 27), 6, -75).llena - .5) < .02);
  const e = L.luna(en(2024, 4, 8, 18, 20), 25.3, -104.1); assert.ok(e.llena < .001); assert.ok(Math.abs(e.el - 69.9) < 1.5, String(e.el));
});
test('las estrellas están donde van: la Polar a la altura de la latitud y la Cruz del Sur nunca en Madrid', () => {
  for (const la of [6, 40, 60]) for (const h of [0, 7, 15]) { const p = L.alCielo(L.giro(en(2026, 12, 24, h), la, -75), ...L.fija([2.53, 89.26])); assert.ok(Math.abs(p.el - la) < 1); }
  for (let h = 0; h < 24; h++) assert.ok(L.alCielo(L.giro(en(2026, 5, 1, h), 40.4, -3.7), ...L.fija([12.443, -63.1])).el < 0);
});
test('el cielo pasa por todos los momentos en orden y sin saltos', () => {
  let antes = null; for (let p = 30; p > -30; p -= .1) { const [a, b, k] = L.momento(p), i = q => L.MOMENTOS.findIndex(m => m[0] === q), v = i(a) + (i(b) - i(a)) * k; if (antes !== null) assert.ok(v <= antes + 1e-9 && antes - v < .06, String(p)); antes = v; }
  assert.equal(L.momento(40)[1], 'dia'); assert.equal(L.momento(-40)[0], 'noche');
});
test('en el Atlántico Norte en crucero ya es pleno día con el sol a 6-12 grados, sin quedarse amaneciendo', () => {
  const baja = Math.sqrt(11 / 3185);
  assert.deepEqual(L.momento(L.sobre(6, baja)), ['dia', 'dia', 0]);
  assert.deepEqual(L.momento(L.sobre(12, baja)), ['dia', 'dia', 0]);
  // Con el sol justo en el horizonte visible (-3° a FL360) sigue en ocaso/amanecer, y a -14° ya es noche cerrada
  const [a, b] = L.momento(L.sobre(-3, baja)); assert.ok(a === 'ocaso' || b === 'ocaso', a + '->' + b);
  assert.deepEqual(L.momento(L.sobre(-14, baja)), ['noche', 'noche', 0]);
});
test('desde lo alto el sol se esconde después que en el suelo', () => { assert.ok(L.sobre(-1, Math.sqrt(11 / 3185)) > 1); assert.equal(L.sobre(-1, 0), -1); });
test('sin luna o con la luna escondida no hay claro de luna', () => { assert.equal(L.claroDeLuna(null), 0); assert.equal(L.claroDeLuna({ llena: 1, el: -5 }), 0); assert.ok(L.claroDeLuna({ llena: 1, el: 40 }) > .99); assert.ok(L.claroDeLuna({ llena: .5, el: 40 }) < .3); });
test('el ojo se acostumbra: la ventana encandila al mirarla y se asienta; de noche no cambia de golpe', () => {
  const o = L.ojo(), s = { dia: 1, fuera: 0, nube: 0, sombra: 0, sol: 0, prendida: 0 }; let r; for (let i = 0; i < 300; i++) r = o(.05, s); assert.ok(r.fuera > 1.2 && Math.abs(r.dentro - 1) < .05);
  assert.ok(o(.05, { ...s, fuera: 1 }).fuera > 1.15); for (let i = 0; i < 200; i++) r = o(.05, { ...s, fuera: 1 }); assert.ok(Math.abs(r.fuera - 1) < .03 && r.dentro < .85);
  for (let i = 0; i < 200; i++) r = o(.05, { ...s, fuera: 1, sol: 1 }); assert.ok(r.dentro < .7);
  const n = L.ojo(), z = { ...s, dia: 0 }; const a = n(.05, z).estrellas; for (let i = 0; i < 1000; i++) r = n(.05, z); assert.ok(r.estrellas > a + .3); assert.equal(r.fuera, 1);
});
test('relámpagos solo con tormenta', () => { const r = L.rayos(() => .5); for (let t = 0; t < 60; t += .05) assert.equal(r(t, false), null); let n = 0; for (let t = 60; t < 120; t += .02) if (r(t, true)) n++; assert.ok(n > 10 && n < 600); });
const solEn = (az, el, m) => { const a = az * Math.PI / 180, e = el * Math.PI / 180; return { x: Math.sin(a) * Math.cos(e), y: Math.sin(e), z: -Math.cos(a) * Math.cos(e), cz: 3, l: 1024, persi: 1.2, ...m }; };
test('la sombra del sol solo se rehace si cambia por dónde entra, tu persiana o el lugar', () => {
  const a = solEn(90, 40); assert.equal(L.sombraVieja(null, a), true, 'la primera vez'); assert.equal(L.sombraVieja(a, solEn(90, 40)), false, 'quieto en la puerta');
  assert.equal(L.sombraVieja(a, solEn(90.05, 40.02)), false, 'lo que se menea en crucero no mueve la sombra ni medio punto');
  for (const [s, q] of [[solEn(90.3, 40), 'girando'], [solEn(90, 40.2), 'subiendo la nariz'], [solEn(90, 40, { cz: 3.1 }), 'caminando'], [solEn(90, 40, { l: 2048 }), 'al levantarte'], [solEn(90, 40, { persi: 1.15 }), 'bajando la persiana']]) assert.equal(L.sombraVieja(a, s), true, q);
});
test('un giro despacio también mueve la sombra: se compara con la última que se hizo, no con el cuadro de antes', () => {
  let foto = solEn(0, 30), n = 0; for (let i = 1; i <= 3000; i++) { const s = solEn(i * .01, 30); if (L.sombraVieja(foto, s)) { foto = s; n++; } const [d] = [Math.acos(Math.min(1, foto.x * s.x + foto.y * s.y + foto.z * s.z)) * 180 / Math.PI]; assert.ok(d < .13, 'se quedó atrás ' + d); } assert.ok(n > 150 && n < 400, String(n));
});
// Una cabina de un pasillo: ventanas cada medio metro en las dos paredes
const CAB = { zs: Array.from({ length: 30 }, (_, i) => i * .53), x: 1.93, y: 1.2, an: .27, al: .4, hondo: .09 }, mira = (x, y, z, giro, baja = 0) => { const a = giro * Math.PI / 180, b = baja * Math.PI / 180, ca = Math.cos(a), sa = Math.sin(a), cb = Math.cos(b), sb = Math.sin(b); return [ca, 0, -sa, 0, sa * sb, cb, ca * sb, 0, sa * cb, -sb, ca * cb, 0, x, y, z, 1]; }, TV = Math.tan(31 * Math.PI / 180), TH = TV * 1180 / 820;
test('cuánta ventana se ve: pegado a ella llena la pantalla; mirando al frente desde el pasillo, casi nada', () => {
  const pegado = L.vidrio(mira(-1.5, 1.2, 7.95, 90), TV, TH, CAB), frente = L.vidrio(mira(-.5, 1.2, 8, 0), TV, TH, CAB), piso = L.vidrio(mira(-.5, 1.2, 8, 0, -80), TV, TH, CAB);
  assert.ok(pegado > .15 && pegado <= 1, String(pegado)); assert.ok(frente > .001 && frente < pegado / 4, String(frente)); assert.equal(piso, 0, 'mirando al piso no se ve ninguna');
});
test('la cuenta del tamaño es la de verdad: una ventana de frente, a un metro', () => {
  const v = L.vidrio(mira(0, 1.2, 0, 90), TV, TH, { zs: [0], x: 1, y: 1.2, an: .3, al: .4 }); assert.ok(Math.abs(v - .3 * .4 / (4 * TV * TH)) < .002, String(v));
  assert.equal(L.vidrio(mira(0, 1.2, 0, 0), TV, TH, { zs: [6], x: 1, y: 1.2, an: .3, al: .4 }), 0, 'las de atrás no cuentan');
});
test('lo que tapan el marco, el espaldar de adelante y el vecino no cuenta: así se sabe que mirando al pasillo no se ve ventana', () => {
  const una = z => ({ zs: [z], x: 1.93, y: 1.05, an: .27, al: .4, hondo: .09 }), ve = (z, giro, s, g) => L.vidrio(mira(-.5, 1.2, 8, giro), TV, TH, una(z), s, g);
  assert.ok(ve(6, 30) > 0); assert.equal(ve(.5, 15), 0, 'muy de lado se mete detrás de su marco'); assert.ok(L.vidrio(mira(-.5, 1.2, 8, 15), TV, TH, { ...una(.5), hondo: 0 }) > 0, 'sin marco sí se vería');
  assert.equal(ve(6, 30, [{ x: -1.3, z: 6.6 }]), 0, 'el espaldar de adelante'); assert.ok(ve(6, 30, [{ x: 1.3, z: 6.6 }, { x: -1.3, z: 9 }]) > 0, 'ni el del otro lado ni el de atrás tapan');
  assert.ok(ve(8, 90) > .02); assert.ok(ve(8, 90, [], [{ x: -1.45, z: 8, t: 1 }]) < ve(8, 90) * .8, 'la cabeza del vecino');
});
