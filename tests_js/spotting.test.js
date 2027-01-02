// La beta de spotting: que el avión de mentira vuele como uno de verdad, sea cual sea el viento que le toque, y que el ruido nunca salga de la nada
const test = require('node:test'), assert = require('node:assert'), path = require('path');
const S = require(path.join(__dirname, '..', 'static', 'vista', 'spotting.js'));
const mitad = l => l.slice().sort((a, b) => a - b)[l.length >> 1];

test('200 aterrizajes distintos tocan la pista, dentro del ancho y sin estrellarse', () => {
  const toca = [], lugar = new Set();
  for (let k = 1; k <= 200; k++) {
    const l = S.llegada(k), i = l.findIndex(e => e.toco); assert.ok(i > 0, 'no tocó: ' + k); const e = l[i];
    assert.ok(e.s > 150 && e.s < 1000, 'tocó a ' + e.s); assert.ok(Math.abs(e.l) < 18, 'de lado ' + e.l); assert.ok(l[i - 1].vz > -3, 'muy duro ' + l[i - 1].vz);
    assert.ok(e.cab > 2 && e.cab < 9.5 && Math.abs(e.ban) < 5, 'mal puesto ' + e.cab + ' ' + e.ban); assert.ok(l.every(q => q.h >= 0 && Number.isFinite(q.cab + q.ban + q.v)));
    toca.push(l[i - 1].vz * -196.85); lugar.add(Math.round(e.s / 20)); }
  assert.ok(mitad(toca) > 120 && mitad(toca) < 320, 'pies por minuto: ' + mitad(toca)); assert.ok(lugar.size > 8, 'todos iguales');
});
test('200 despegues se van al aire y no vuelven a bajar', () => {
  for (let k = 1; k <= 200; k++) { const l = S.salida(k), i = l.findIndex(e => e.toco); assert.ok(i > 0 && l[i].s < 2600 && l[i].cab < 11.5, k + ''); assert.ok(l[i + 300].h > 70 && Math.max(...l.map(e => e.cab)) < 18.5); assert.ok(l.slice(i + 60).every(e => e.h > 0)); }
});
test('en cada sitio la escena empieza cuando el avión está por llegar', () => {
  const V = S.vuelos(); for (const v of ['Llegada', 'Salida']) for (const s in V[v].sitios) { const e = S.escena(V[v], V[v].sitios[s], S.PISTA); assert.ok(e.pasa - e.ini <= 15 && e.fin > e.pasa); assert.ok(V[v].en(e.ini, S.PISTA)); }
});
test('el ruido se apaga con la distancia pero nunca es cero, ni salta', () => {
  const g = d => S.ganancia(S.nivel(d, .7)); let antes = g(.03); for (let d = .04; d < 15; d *= 1.1) { const x = g(d); assert.ok(x > .005 && x <= antes + 1e-9 && x > antes * .8, d + ' km'); antes = x; }
  assert.ok(Math.abs(S.nivel(10.5, .7) - 46) < 6);          // un avión en crucero se oye en tierra a unos 40 o 50 dB
  assert.ok(S.agudo(.05) > 9000 && S.agudo(10) < 500);
});
test('el sonido puede preguntar por el avión antes de que empiece el vuelo', () => {
  const V = S.vuelos(); for (const v of ['Llegada', 'Salida', 'Crucero']) assert.ok(V[v].en(-20, S.PISTA), v);
});

// El juego y la vista no tienen la pista a la misma altura, y antes de ella el terreno es otro: bajando nunca se ve subir
function aterriza(falta, hueco, alFinal) {
  let T = 0; const E = Spotting.enVivo(() => T), p = { alt: 2.1 }, L = [], V = 3.5, toca = 60; let agl = 0;
  for (let t = 0; t < 70; t += .25) {
    const h = Math.max(0, (toca - t) * V), sube = alFinal && t > toca - 5 ? (t - toca + 5) * 9 : 0, hh = sube ? 5 * V + sube : h, piso = t < 48 ? hueco : 0;
    if (Math.abs(t - Math.round(t)) < .01) agl = hh - piso + 3;
    L.push({ hay: true, t: 1e9 + t, lat: 6 + t * 70 / 111195, lon: -75, alt: (2100 - falta + hh + 3) / .3048, agl: agl / .3048, vs: (sube ? 9 : h > 0 ? -V : 0) / .00508, gs: 136, rumbo: 0, banqueo: 0, cabeceo: 3, tren: 1, flaps: 1, suelo: hh <= 0, ritmo: 1 });
  }
  const r = []; let i = 0;
  for (; T < 69; T += 1 / 30) { while (i < L.length && L[i].t - 1e9 <= T) E.entra(L[i++]); p.sobre = T > 48; const a = E.en(0, p); if (a && T > 3) r.push([T, (a.alt - p.alt) * 1000]); }
  return r;
}
test('en vivo: aterrizando la altura nunca sube aunque la pista del juego esté más abajo o el terreno tenga un hueco', () => {
  for (const [falta, hueco] of [[0, -25], [11, 20], [-11, -25]]) {
    const r = aterriza(falta, hueco); let min = 1e9, sube = 0, salto = 0;
    r.forEach(([t, h], k) => { min = Math.min(min, h); if (t < 59) sube = Math.max(sube, h - min); if (k) salto = Math.max(salto, Math.abs(h - r[k - 1][1]) * 30); });
    assert.ok(sube < .5, `subió ${sube.toFixed(1)} m (falta ${falta}, hueco ${hueco})`);
    assert.ok(salto < 8, `corrigió a ${salto.toFixed(1)} m/s`);
    assert.ok(Math.abs(r[r.length - 1][1]) < .6, 'termina sobre la pista');
  }
});
test('en vivo: si se va al aire, se ve subir', () => {
  const r = aterriza(5, -10, true), a = r.find(([t]) => t > 56)[1], b = r.find(([t]) => t > 64)[1];
  assert.ok(b - a > 50, `subió ${(b - a).toFixed(0)} m`);
});

// ---- Las luces
const LUZ = { NavigationRedPoint: [17, 2, -7], NavigationGreenPoint: [-17, 2, -7], StrobeWingLeftOuterPoint: [17.5, 2, -8], LandingLeft: [2, 0, -3], Taxi_L: [0, 0, 8] };
const VA = { alt: 2.3, v: 68, tren: 1, luces: { nav: true, strobe: true, landing: true, taxi: true, beacon: true } };
test('de lejos las luces son un punto que crece al acercarse, no un sol del mismo tamaño', () => {
  const faro = S.luces(LUZ).find(l => l.t === 'aterriza'), a = [12, 6, 2.5, .9, .3].map(k => S.punto(S.brillo(faro, VA, 0, 1), k, 2));
  for (let i = 1; i < a.length; i++) assert.ok(a[i].centro > a[i - 1].centro * 1.1 && a[i].lado > a[i - 1].lado, 'no crece');
  assert.ok(a[0].centro < 2.2, 'muy gorda a 12 km: ' + a[0].centro); assert.ok(a[1].puntas < .3 && a[4].puntas > .8);
});
test('cada luz se ve hasta donde se ve la de verdad', () => {
  const l = S.luces(LUZ), nav = l.find(x => x.t === 'nav'), es = l.find(x => x.t === 'estrobo'), fa = l.find(x => x.t === 'aterriza'), ve = (x, k, c) => !!S.punto(S.brillo(x, VA, 0, 1), k, c);
  assert.ok(ve(nav, 2, 2) && !ve(nav, 25, 2), 'la de la punta, de noche'); assert.ok(!ve(nav, .9, 0), 'y a pleno sol no');
  assert.ok(ve(es, 12, 2) && ve(fa, 6, 0) && !ve(fa, 40, 0)); assert.equal(S.punto(0, 1, 2), null);
});
test('apagada en el avión, apagada aquí; y el faro solo encandila de frente', () => {
  const fa = S.luces(LUZ).find(x => x.t === 'aterriza'); assert.equal(S.brillo(fa, { ...VA, luces: { landing: false } }, 0, 1), 0); assert.ok(S.brillo(fa, VA, 0, .7) < S.brillo(fa, VA, 0, 1) / 100); assert.equal(S.brillo(fa, VA, 0, -1), 0);
});

// Un parlante de mentira: anota qué se creó y qué quedó puesto en cada perilla
function parlante() {
  const hecho = { osc: 0, pedidos: [] }, perilla = v => ({ value: v, setTargetAtTime(x) { this.value = x; }, setValueAtTime(x) { this.value = x; }, linearRampToValueAtTime() {}, exponentialRampToValueAtTime() {}, cancelScheduledValues() {} });
  const nodo = () => ({ connect: o => o, start() {}, stop() {}, setPeriodicWave() {}, gain: perilla(1), frequency: perilla(1), Q: perilla(1), delayTime: perilla(0), pan: perilla(0), playbackRate: perilla(1), threshold: perilla(0), knee: perilla(0), ratio: perilla(0), attack: perilla(0), release: perilla(0) });
  const X = { sampleRate: 800, currentTime: 0, destination: nodo(), resume() {}, suspend() {}, createPeriodicWave: () => ({}), createBuffer: (c, n, s) => { const d = [...Array(c)].map(() => new Float32Array(n)); return { numberOfChannels: c, length: n, sampleRate: s, duration: n / s, getChannelData: k => d[k] }; }, createOscillator: () => { hecho.osc++; return nodo(); } };
  for (const k of ['BiquadFilter', 'Gain', 'BufferSource', 'Delay', 'StereoPanner', 'DynamicsCompressor', 'Convolver']) X['create' + k] = nodo;
  return [X, hecho];
}
test('cada avión suena con las grabaciones de su motor, y el ATR con su hélice', () => {
  const antes = globalThis.fetch; globalThis.fetch = () => new Promise(() => {});
  try {
    const oye = (urls, F, pot, x) => { const [X, hecho] = parlante(), s = S.sonido({ ...urls, propias: true, audio: () => X }, F); s.prender(); s.paso(() => ({ x, y: .1, z: .05, r: 90, pot, v: 70, suelo: false }), { position: { x: 0, y: 0, z: 0 } }, 0, true, 1.7); return { n: s.niveles, osc: hecho.osc, rate: s.n.frente && s.n.frente.s[0].playbackRate.value }; };
    const jet = { frente: 'a', frenteAlto: 'b', atras: 'c', atrasAlto: 'd', aire: 'e' }, viejo = { lejos: 'a', trueno: 'b', rugido: 'c', soplido: 'd', aire: 'e' };
    const llega = oye(jet, S.ficha('a320'), .42, -.5), va = oye(jet, S.ficha('a320'), .42, .5), sale = oye(jet, S.ficha('a320'), 1, -.5);
    assert.strictEqual(llega.osc, 0);                                       // ni silbido ni sierra de mentira: vienen grabados
    assert.ok(llega.n.frente > llega.n.atras * 1.5 && va.n.atras > va.n.frente * 1.5);          // de frente el ventilador, por detrás el chorro
    assert.ok(llega.n.frenteAlto < .01 && sale.n.frente < .01 && sale.n.frenteAlto > .1);       // la de despegue solo a toda potencia
    assert.ok(llega.rate > va.rate * 1.3);                                  // el Doppler
    assert.ok(oye(viejo, S.ficha('at76'), .42, -.5).osc >= 2);
    assert.equal(oye(jet, S.ficha('at76'), .42, -.5).osc, 0);                                 // las hélices del ATR vienen grabadas: nada fabricado encima
  } finally { globalThis.fetch = antes; }
});

test('crucero: el ruido tarda lo que tarda de verdad, llega grave y de cerca no cambia nada', () => {
  const t = 8.6 / S.veloz(2.1, 10.7); assert.ok(t > 26.5 && t < 28, 'tarda ' + t); assert.ok(Math.abs(S.veloz(0, 0) - .34) < .001);
  assert.ok(S.capa(.5) > 17000 && S.capa(1.5) > 17000); assert.ok(S.capa(9) < 450);
  assert.equal(S.duro(.5), 1); assert.ok(S.duro(9) > 2 && S.duro(9) < 4);
});
