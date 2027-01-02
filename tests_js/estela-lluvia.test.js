// La estela, la lluvia y el pulso de la cámara en tierra (estela.js, lluvia.js, lente.js)
const { test } = require('node:test'), assert = require('node:assert'), fs = require('fs'), path = require('path');
const V = path.join(__dirname, '../static/vista'), E = require(V + '/estela.js'), L = require(V + '/lluvia.js'), C = require(V + '/lente.js'), G = require(V + '/generos.js');

test('la estela solo sale donde hace frío de verdad: a 37.000 pies sí con -57, no con -43', () => {
  for (const hr of [0, .5, 1, 1.3]) { const c = E.critica(11.28, hr); assert.ok(c > -54 && c < -46, hr + ': ' + c); }
  assert.ok(E.critica(11.28, 1) > E.critica(11.28, 0), 'húmedo sale más fácil'); assert.ok(E.critica(12.2, .5) < E.critica(9, .5), 'más arriba pide más frío');
  assert.ok(E.critica(3, .5) < 0 && Number.isFinite(E.critica(0, 2)));
});
test('en seco dura segundos, en húmedo se queda, y el cuatrimotor nunca menos de dos minutos', () => {
  assert.ok(E.vida(.2, 2) <= 5 && E.vida(1.2, 2) > 600); assert.ok(E.vida(.2, 4) >= 120); let a = 0; for (let h = 0; h < 1.5; h += .01) { const v = E.vida(h, 2); assert.ok(v >= a); a = v; }
});
test('sin cirros la humedad nunca alcanza para que se quede; con velo de cirros, casi siempre', () => {
  let n = 0, t = 0; for (let la = -40; la < 50; la += 3.1) for (let lo = -120; lo < 60; lo += 7.3) { const s = E.humedad([{ g: 'sc' }], la, lo, 15); assert.ok(s >= .25 && s < .95); t++; n += E.humedad([{ g: 'cs' }], la, lo, 15) > 1; } assert.ok(n / t > .8);
  for (let x = 0; x < 2; x += .01) assert.ok(Math.abs(E.humedad([], 6, -75 + x, 15) - E.humedad([], 6, -75 + x + .01, 15)) < .04, 'los parches no brincan');
});
test('el tubo crece, el remolino lo adelgaza y lo regado no se encoge', () => {
  const r = e => E.etapa(e, 1.1); assert.ok(r(.3).r < r(5).r && r(90).r < r(20).r); assert.equal(r(3).junta, 0); assert.equal(r(40).junta, 1); let a = 0; for (let e = 0; e < 600; e += 5) { assert.ok(r(e).rie >= a && r(e).r > 0); a = r(e).rie; }
});

const met = s => G.leer('SKRG 011500Z ' + s);
test('llueve donde estás tú, no donde va el avión', () => {
  const agua = (A, m, km, agl) => L.cuanta(A, m && met(m), km, agl).agua;
  assert.ok(agua({}, '35006KT 6000 RA SCT022 OVC060 17/16 Q1020', 11, 9) > .4, 'en crucero encima del aguacero'); assert.equal(agua({ precip: 2, vis: 12000, temp: 20 }, '35006KT 9999 FEW025 21/14 Q1024', 3, .5), 0);
  assert.equal(agua({ precip: 4, vis: 5000, temp: -50 }, null, 11, 9), 0, 'lo que le cae arriba no te moja'); assert.ok(agua({ precip: 4, vis: 2500, temp: 16 }, null, 3, .5) > agua({ precip: 4, vis: 9000, temp: 16 }, null, 3, .5));
  assert.equal(L.cuanta({ precip: 2, vis: 9000, temp: 17 }, { ...met('35006KT 6000 RA OVC060 17/16 Q1020'), dudoso: 1 }, 2, .4).agua, 0, 'bajo y cerca, el juego sabe más que el informe');
});
test('nieve con 15 grados es lluvia, y con -3 sí es nieve', () => { const q = t => L.cuanta({ precip: 8, vis: 6000, temp: t }, null, 2, .5); assert.ok(q(15).agua > .3 && q(15).nieve === 0); assert.ok(q(-3).nieve > .3 && q(-3).agua === 0); });
test('seco se ve como en la ventana, y con aguacero se pierde lo lejano', () => { assert.equal(L.bruma(99, 0), 30); assert.ok(Math.abs(L.bruma(10, 0) - 14.5) < .1); assert.ok(L.bruma(2.2, 1) < 1); assert.ok(L.pasa(1, 6) > .5 && L.pasa(8, 2.2) < .001); });
test('el sonido de la lluvia no se satura ni sale mudo', () => { let p = 5; const d = L.gotas(24000, 1, 800, () => (p = (p * 16807) % 2147483647) / 2147483647); let s = 0; for (const v of d) { assert.ok(Math.abs(v) <= 1); s += v * v; } s = Math.sqrt(s / d.length); assert.ok(s > .05 && s < .2, 'rms ' + s); });

test('el pulso se nota más con zoom, pero nunca saca al avión de la pantalla ni da brincos', () => {
  const pico = f => { let m = 0; for (let t = 0; t < 120; t += .05) m = Math.max(m, Math.hypot(...Object.values(C.pulso(t, f))) / f); return m; }; assert.ok(pico(2.5) > pico(12.5) && pico(12.5) > pico(50) && pico(1) < .05);
  for (let t = 0; t < 60; t += 1 / 60) { const a = C.pulso(t, 12.5), b = C.pulso(t + 1 / 60, 12.5); assert.ok(Math.abs(a.x - b.x) < .006 && Math.abs(a.y - b.y) < .006); }
});
test('el aire hierve al mediodía seco, no de noche ni lloviendo', () => { assert.ok(C.calor(50, 0, 0, 0) > .9); assert.ok(C.calor(4, 0, 0, 0) < .01); assert.equal(C.calor(50, 0, .5, 0), 0); assert.equal(C.calor(50, 0, 0, 1), 0); });
test('la página engancha lo suyo: la pista mojada y la estela dentro de las nubes', () => {
  const h = fs.readFileSync(V + '/prueba-spotting.html', 'utf8'), a = fs.readFileSync(V + '/aeropuerto.js', 'utf8'), e = fs.readFileSync(V + '/estela.js', 'utf8');
  for (const f of ['estela.js', 'lluvia.js', 'lente.js']) assert.ok(h.includes(`src="${f}"`)); assert.ok(a.includes('uniform sampler2D letras;') && a.includes('gl_FragColor=vec4(niebla(c,d,L,w.y),a*lejos);'), 'lo que cambia MOJADA'); assert.ok(e.includes('varying vec3 w,k;') && e.includes('clamp(a*.92,0.,1.)'), 'lo que cambia conNube');
});
