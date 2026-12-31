// Qué nubes salen de cada METAR (static/vista/generos.js)
const test = require('node:test'), assert = require('node:assert');
const G = require('../static/vista/generos.js');
const son = (raw, o) => G.capas(raw, Object.assign({ elev: 0, lat: 47 }, o)).map(c => c.g).join(' ');

test('CB y TCU los nombra el METAR; lo demás se deduce y lo dice', () => {
  const c = G.capas('SKRG 301800Z 09008KT 9999 VCTS FEW018CB SCT025 BKN080 19/15 Q1024', { elev: 7000, lat: 6 });
  assert.deepEqual(c.map(q => [q.g, q.seguro]), [['cb', true], ['mediocris', false], ['as', false]]);
  assert.ok(c[0].techo > 13, 'en el trópico pasan de 13 km'); assert.ok(Math.abs(c[0].base - 8800 * .0003048) < 1e-6);
  assert.ok(G.capas('X 301800Z FEW020CB 05/02 Q1000', { lat: 68 })[0].techo < 9, 'cerca del polo se quedan bajitos');
  assert.equal(son('SKCL 302000Z 36010KT 9999 SCT030TCU 31/21 Q1010'), 'congestus');
});
test('Nubes bajas', () => {
  assert.equal(son('LSZH 301220Z 24006KT 9999 FEW035 22/11 Q1021'), 'humilis');
  assert.equal(son('LSZH 301220Z 24006KT 9999 SCT040 24/11 Q1021'), 'mediocris');
  assert.equal(son('LSZH 301220Z 24006KT 9999 BKN030 12/08 Q1021'), 'sc');
  assert.equal(son('EGLL 301220Z 24006KT 3000 -DZ BR OVC006 09/08 Q1009'), 'st');
  assert.equal(son('EHAM 301220Z 24016KT 6000 RA BKN008 OVC018 08/07 Q0998'), 'st ns');
  assert.equal(son('EHAM 301220Z 24016KT 6000 RA SCT008 OVC018 08/07 Q0998'), 'fractus ns');
  assert.equal(son('LSZH 300220Z 00000KT 9999 SCT030 08/06 Q1021', { noche: true }), 'sc');
  assert.equal(son('LSZH 301220Z 24012KT 9999 SHRA SCT025 14/10 Q1008'), 'congestus');
});
test('Nubes medias y altas, según la latitud', () => {
  assert.equal(son('LSZH 301220Z 24006KT 9999 FEW090 SCT120 22/11 Q1021'), 'ac ac');
  assert.equal(son('LSZH 301220Z 24006KT 9999 BKN100 22/11 Q1021'), 'as');
  assert.equal(son('LSZH 301220Z 24006KT 9999 FEW250 22/11 Q1021'), 'ci');
  assert.equal(son('LSZH 301220Z 24006KT 9999 BKN250 22/11 Q1021'), 'cs'); assert.equal(son('LSZH 301220Z 24006KT 9999 FEW140 SCT240 22/11 Q1021'), 'ac cc', 'el más raro: solo con altocúmulos debajo');
  assert.equal(son('LSZH 301220Z 24006KT 9999 OVC250 22/11 Q1021'), 'cs');
  assert.equal(son('X 301220Z SCT200 22/11 Q1021', { lat: 5 }), 'ac'); assert.equal(son('X 301220Z SCT200 02/M01 Q1021', { lat: 50 }), 'ci');
});
test('Truenos sin CB nombrado: la tormenta igual existe', () => {
  const c = G.capas('KMIA 302053Z 10SM +TSRA BKN030 OVC100 27/24 A2992', { lat: 26 });
  const cb = c.find(q => q.g === 'cb'); assert.ok(cb && !cb.seguro && cb.lluvia === 1 && cb.cubre < .3);
});
test('Si llueve, de alguna nube cae', () => {
  const c = G.capas('LSZH 310420Z AUTO 19005KT 9999 -SHRA BKN025 07/05 Q1004 TEMPO RA', { lat: 47 });
  assert.deepEqual(c.map(q => q.g).sort(), ['congestus', 'sc']); assert.ok(c.find(q => q.g === 'congestus').lluvia > 0);
  assert.equal(son('LSZH 310420Z 19005KT 9999 RA BKN025 BKN070 07/05 Q1004'), 'sc ns');
  assert.equal(son('LSZH 310420Z 19005KT 9999 RA FEW250 07/05 Q1004'), 'ci', 'de un cirro no llueve');
});
test('El mal tiempo apaga la luz, y encima de una tormenta está su yunque', () => {
  const p = r => G.penumbra(G.leer(r)), en = 'SKRG 301800Z 09008KT 9999 TSRA FEW018CB BKN250 19/15', lejos = en.replace('TSRA', 'VCTS');
  assert.ok(p(en) > p(lejos) && p(lejos) > p('SKRG 301800Z 09008KT 9999 SHRA SCT018 19/15')); assert.equal(p('SKRG 301800Z 09008KT 9999 SCT018 19/15'), 0); assert.equal(G.penumbra(null), 0);
  assert.equal(son(en), 'cb yunque'); assert.equal(son(en.replace(' BKN250', '')), 'cb yunque'); assert.equal(son(lejos), 'cb cs');
  assert.equal(G.semilla(en), G.semilla(en)); assert.notEqual(G.semilla(en), G.semilla(lejos));
});
test('Lo que no dice no se inventa', () => {
  for (const r of ['LSZH 301220Z 24006KT CAVOK 22/11 Q1021', 'X 301220Z 9999 NSC 22/11 Q1021', 'X 301220Z 9999 ////// 22/11 Q1021', '', null]) assert.deepEqual(G.capas(r), []);
  assert.equal(G.leer('LSZH 301220Z 24006KT CAVOK 22/11 Q1021').dice, true); assert.equal(G.leer('X 301220Z 9999 ////// 22/11').dice, false);
  assert.equal(son('LSZH 301220Z 24006KT 9999 FEW035 22/11 Q1021 TEMPO SHRA BKN015CB'), 'humilis', 'el pronóstico no es el cielo de ahora');
  assert.equal(son('KJFK 301251Z 10SM FEW250 22/11 A3001 RMK CB DSNT W OVC010'), 'ci');
});
test('Temperatura, visibilidad y niebla', () => {
  let m = G.leer('ENGM 301220Z 24006KT 0200 FZFG VV001 M05/M06 Q1021'); assert.deepEqual([m.temp, m.rocio, m.vis, m.niebla], [-5, -6, 200, true]); assert.equal(son('ENGM 301220Z 0200 FZFG VV001 M05/M06 Q1021'), 'st');
  m = G.leer('KSFO 301256Z 28006KT 1 1/2SM BR OVC004 11/10 A3010'); assert.equal(m.vis, 2414);
  assert.equal(G.leer('KSFO 301256Z 28006KT 10SM CLR 11/10 A3010').vis, 16090);
});
test('El viento lleva las nubes hacia donde sopla, y arriba más', () => {
  const v = G.leer('SKRG 301800Z 09010G22KT 9999 FEW018 19/15 Q1024').viento; assert.deepEqual(v, { de: 90, kt: 10 }); assert.equal(G.leer('X VRB02KT 9999 FEW018 19/15').viento.de, null); assert.ok(Math.abs(G.leer('UUEE 27005MPS 9999').viento.kt - 9.72) < .01);
  const abajo = G.viento(v, 2, 2.05), nube = G.viento(v, 2, 3.5), alta = G.viento(v, 2, 13); assert.ok(abajo.x < -4.9 && Math.abs(abajo.z) < .5, 'del este: van al oeste'); assert.ok(Math.hypot(nube.x, nube.z) > Math.hypot(abajo.x, abajo.z) * 1.5);
  assert.ok(alta.x > 20, 'a 11 km sobre la pista manda el del oeste'); assert.ok(G.viento(v, 0, 2, false).z * G.viento(v, 0, 2, true).z < 0, 'en el sur gira al revés'); assert.ok(Number.isFinite(G.viento(null, 0, 1).x));
});
test('Con el vuelo real: informe, juego o nada', () => {
  assert.equal(G.delJuego(null), null); assert.equal(G.delJuego({ cubre: null, raw: null }), null, 'sin dato no se inventa');
  const m = G.delJuego({ raw: 'SKRG 301800Z 09008KT 9999 SCT025 19/15 Q1024', elev: 7000 }, { lat: 6 });
  assert.equal(m.capas.length, 1); assert.ok(m.capas[0].base > 2.8, 'la base se cuenta desde el aeropuerto, no desde el mar');
  const j = G.delJuego({ cubre: .9, base: 5000, techo: 9000, fuente: 'juego' }, { lat: 6 });
  assert.deepEqual(j.capas.map(c => c.g), ['sc']); assert.equal(j.raw, 'JUEGO');
  assert.equal(G.delJuego({ cubre: .9, base: 5000, techo: 9000, fuente: 'juego' }, { lat: 6, llueve: true }).capas[0].g, 'ns');
});
test('Las nubes sueltas no suben y bajan con cada cerro', () => {
  const s = G.sueltas(), b = p => s(p).capas[0].base, a = b(1); assert.equal(b(1.5), a); assert.equal(b(.2), a); assert.ok(b(3) > 3, 'pero nunca quedan enterradas');
});
test('El mismo cielo a otra hora no se vuelve a sembrar', () => {
  const f = r => { const x = G.delJuego({ raw: r, elev: 0 }, { lat: 6 }); return G.firma(x.capas, x.met); };
  assert.equal(f('SKRG 301800Z 09008KT 9999 SCT025 19/15 Q1024'), f('SKRG 301900Z 10009KT 9999 SCT025 20/15 Q1023')); assert.notEqual(f('SKRG 301800Z 09008KT 9999 SCT025 19/15 Q1024'), f('SKRG 301800Z 09008KT 9999 TSRA BKN025CB 19/15 Q1024'));
});
test('La neblina de la vista se puede llevar al terreno nuevo', () => {
  const html = require('fs').readFileSync(require('path').join(__dirname, '../static/vista/index.html'), 'utf8'), c = html.match(/const CIELO = `([\s\S]*?)`;/)[1];
  const P = require('../static/vista/paisaje2.js'), n = P.neblina(c); assert.notEqual(n, c); assert.throws(() => P.neblina('otra cosa'), /cambió la neblina/);
});
test('La tormenta oscurece y sin tormenta no toca nada', () => {
  const A = require('../static/vista/aire.js'), h = { cAmb: [1, 1, 1], hor: [1, 1, 1], alto: [1, 1, 1], op: [1, 1, 1], claro: 1 };
  assert.equal(A.tormentoso(h, 0, 0), h); const t = A.tormentoso(h, 0, 1); assert.ok(t.claro < 1 && t.alto[0] < t.alto[2] && t.hor[0] < 1); assert.equal(h.claro, 1, 'no cambia la hora original');
});
