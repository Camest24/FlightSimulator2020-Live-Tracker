// Cálculos de la página: distancias, rumbos, llegada estimada, perfiles de avión y la
// guía de descenso (regla 3:1). Lo que el README promete, con valores concretos.
'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const { cargarApp } = require('./entorno');

const app = cargarApp();
const js = app.js;
const cerca = (a, b, tol, msg) => assert.ok(Math.abs(a - b) <= tol, (msg || '') + ` ${a} ≉ ${b} (±${tol})`);

// Estado de la página antes de cada caso
function poner({ estado = {}, gs = 0, destino = null, elev = 0, perfil = null } = {}) {
  app.ctx.__e = estado;
  js('lastState = __e');
  js('lastGs = ' + gs);
  js('perfilElegido = ' + (perfil ? JSON.stringify(perfil) : 'null'));
  js('cruceroPlan = null');
  if (destino) {
    js(`routeTarget = {lat:${destino[0]}, lon:${destino[1]}, icao:${JSON.stringify(destino[2] || 'SKBO')}}`);
    js(`destInfo = {icao:${JSON.stringify(destino[2] || 'SKBO')}, elev_ft:${JSON.stringify(String(elev))}}`);
  } else {
    js('routeTarget = null; destInfo = null');
  }
}

// ---------------------------------------------------------------------------
// Distancias: "km primero, NM después, siempre las dos"
// ---------------------------------------------------------------------------
for (const [nm, km] of [[0, 0], [1, 2], [10, 19], [100, 185], [116, 215], [1000, 1852], [null, 0]]) {
  test(`${nm} NM son ${km} km`, () => assert.equal(js(`km(${nm})`), km));
}
for (const nm of [1, 50, 116, 500]) {
  test(`fmtDist(${nm}) muestra km y NM en ese orden`, () => {
    const t = js(`fmtDist(${nm})`);
    assert.match(t, /^[\d.,\s]+ km · \d+ NM$/);
    assert.ok(t.indexOf('km') < t.indexOf('NM'));
  });
}
test('Rionegro a Bogotá son unas 116 NM (igual que el servidor)', () => {
  cerca(js('haversineNM(6.1645,-75.4231,4.7016,-74.1469)'), 116.3, 1);
});
for (let g = 1; g <= 10; g++) {
  test(`${g} grado(s) de meridiano son ${g} × 60 NM`, () => cerca(js(`haversineNM(0,0,${g},0)`), g * 60.04, 0.05));
}

// ---------------------------------------------------------------------------
// Rumbos y puntos cardinales
// ---------------------------------------------------------------------------
const CARD = { 0: 'N', 22.5: 'NNE', 45: 'NE', 67.5: 'ENE', 90: 'E', 112.5: 'ESE', 135: 'SE', 157.5: 'SSE',
  180: 'S', 202.5: 'SSO', 225: 'SO', 247.5: 'OSO', 270: 'O', 292.5: 'ONO', 315: 'NO', 337.5: 'NNO', 360: 'N', 359: 'N', [-90]: 'O' };
for (const [g, c] of Object.entries(CARD)) {
  test(`${g}° es ${c}`, () => assert.equal(js(`cardinal(${g})`), c));
}
for (const [verd, magvar, mag] of [[90, 7, 83], [0, 7, 353], [5, 7, 358], [180, -10, 190], [270, 0, 270], [10, null, 10]]) {
  test(`rumbo verdadero ${verd}° con declinación ${magvar} es ${mag}° magnético`, () => {
    poner({ estado: { magvar } });
    cerca(js(`toMag(${verd})`), mag, 1e-9);
  });
}
test('el rumbo se muestra magnético, con 3 cifras y cardinal', () => {
  poner({ estado: { magvar: 7 } });
  assert.equal(js('fmtBrg(97)'), '090° E');
});
for (const [a, b, esperado] of [[350, 10, 0], [10, 350, 0], [0, 90, 45], [90, 0, 45], [300, 60, 0], [60, 300, 0], [359, 1, 0], [170, 200, 185]]) {
  test(`girar de ${a}° a ${b}° va por el lado corto (mitad: ${esperado})`, () => {
    const m = ((js(`lerpAngle(${a},${b},0.5)`) % 360) + 360) % 360;
    cerca(Math.min(Math.abs(m - esperado), 360 - Math.abs(m - esperado)), 0, 1e-9);
  });
}

// ---------------------------------------------------------------------------
// Llegada estimada (README: "funciona con el avión parado: supone la velocidad de
// crucero típica según el tipo de motor y pasa al cálculo real al superar 40 nudos")
// ---------------------------------------------------------------------------
for (const gs of [0, 10, 39.9]) {
  test(`con ${gs} kt la llegada usa la velocidad de crucero del perfil + 15 min`, () => {
    poner({ gs, estado: { ac_icao: 'A20N' } });                       // A320: 450 kt
    cerca(js('etaMinutes(450)'), 60 + 15, 1e-9);
    assert.equal(js('isRealSpeed()'), false);
  });
}
for (const gs of [40, 120, 450, 500]) {
  test(`con ${gs} kt la llegada usa la velocidad real`, () => {
    poner({ gs, estado: { ac_icao: 'A20N' } });
    cerca(js('etaMinutes(300)'), 300 / gs * 60, 1e-9);
    assert.equal(js('isRealSpeed()'), true);
  });
}
for (const [icao, kt] of [['A20N', 450], ['B77W', 470], ['B748', 480], ['E190', 430], ['AT76', 270],
  ['C68A', 440], ['C172', 120]]) {
  test(`parado, un ${icao} supone ${kt} kt de crucero`, () => {
    poner({ gs: 0, estado: { ac_icao: icao } });
    cerca(js(`etaMinutes(${kt})`), 60 + 15, 1e-9);
  });
}
test('la hora estimada lleva ~ mientras no hay velocidad real', () => {
  poner({ gs: 0, estado: { ac_icao: 'A20N' } });
  assert.match(js('routeEta(450)'), /^~01:15$/);
  poner({ gs: 450, estado: { ac_icao: 'A20N' } });
  assert.equal(js('routeEta(450)'), '01:00');
});
for (const [min, txt] of [[0, '0m'], [5, '5m'], [59, '59m'], [60, '1h 0m'], [75, '1h 15m'], [600, '10h 0m']]) {
  test(`${min} minutos se muestran como "${txt}"`, () => assert.equal(js(`fmtHm(${min})`), txt));
}
for (const [local, min, txt] of [[36000, 30, '10:30'], [36000, 0, '10:00'], [86000, 30, '00:23'], [0, 90, '01:30'],
  [82800, 120, '01:00']]) {
  test(`con la hora del sim en ${local}s, llegar en ${min} min es a las ${txt} (hora del sim)`, () => {
    poner({ estado: { local_time: local } });
    const r = js(`horaLlegada(${min})`);
    assert.equal(r.txt, txt);
    assert.equal(r.sim, true);
  });
}

// ---------------------------------------------------------------------------
// Perfil del avión: código ICAO > nombre > motor y peso
// ---------------------------------------------------------------------------
const POR_ICAO = {
  A20N: 'narrow', A21N: 'narrow', A320: 'narrow', A319: 'narrow', B738: 'narrow', B38M: 'narrow', BCS3: 'narrow', A223: 'narrow',
  B748: 'heavy', B744: 'heavy', A388: 'heavy', A124: 'heavy',
  A333: 'wide', A339: 'wide', A359: 'wide', B77W: 'wide', B789: 'wide', B763: 'wide', MD11: 'wide',
  CRJ7: 'regional', E190: 'regional', E175: 'regional', E195: 'regional', E290: 'regional', SU95: 'regional',
  AT76: 'turboprop', AT45: 'turboprop', DH8D: 'turboprop', C208: 'turboprop', PC12: 'turboprop', TBM9: 'turboprop', BE20: 'turboprop', KODI: 'turboprop',
  C25C: 'bizjet', C68A: 'bizjet', C700: 'bizjet', GLF6: 'bizjet', CL60: 'bizjet', LJ35: 'bizjet', E55P: 'bizjet', HDJT: 'bizjet', SF50: 'bizjet',
  C172: 'ga', C152: 'ga', P28A: 'ga', DA40: 'ga', DA62: 'ga', SR22: 'ga', BE36: 'ga', M20P: 'ga',
};
for (const [icao, p] of Object.entries(POR_ICAO)) {
  test(`el código ${icao} es perfil ${p}`, () => assert.equal(js(`perfilPorIcao(${JSON.stringify(icao)})`), p));
}
for (const icao of ['', 'ZZZZ', 'XXXX', 'H160']) {
  test(`el código "${icao}" no se reconoce`, () => assert.equal(js(`perfilPorIcao(${JSON.stringify(icao)})`), null));
}

const POR_TITULO = {
  'boeing 747-8i lufthansa': 'heavy', 'airbus a380 emirates': 'heavy',
  'airbus a330-900 neo': 'wide', 'boeing 787-10 dreamliner': 'wide', 'boeing 777-300er': 'wide', 'a350-1000': 'wide',
  'crj 700 avianca': 'regional', 'embraer 190': 'regional', 'e-jet e175': 'regional',
  'atr 72-600 avianca': 'turboprop', 'dash 8 q400': 'turboprop', 'cessna 208 caravan': 'turboprop', 'king air 350': 'turboprop', 'tbm 930': 'turboprop',
  'cessna citation longitude': 'bizjet', 'learjet 35': 'bizjet', 'hondajet': 'bizjet', 'cirrus vision jet sf50': 'bizjet',
  'fenix a320 avianca': 'narrow', 'flybywire a32nx': 'narrow', 'boeing 737-800': 'narrow', 'airbus a320 neo': 'narrow',
  'cessna 172 skyhawk': 'ga', 'piper cherokee': 'ga', 'diamond da40': 'ga', 'cirrus sr22': 'ga', 'beechcraft bonanza': 'ga',
};
for (const [t, p] of Object.entries(POR_TITULO)) {
  test(`el nombre "${t}" es perfil ${p}`, () => assert.equal(js(`perfilPorTitulo(${JSON.stringify(t)})`), p));
}
test('un nombre de librea sin datos del avión no se reconoce', () => {
  assert.equal(js('perfilPorTitulo("avianca hk-5555 livery")'), null);
});

for (const [motor, peso, p] of [[0, 2500, 'ga'], [3, 5000, 'ga'], [5, 12000, 'ga'], [5, 50000, 'turboprop'],
  [1, 990000, 'heavy'], [1, 560000, 'wide'], [1, 174000, 'narrow'], [1, 85000, 'regional'], [1, 30000, 'bizjet'],
  [1, null, null], [2, 100000, null]]) {
  test(`motor ${motor} y ${peso} lb dan perfil ${p}`, () => assert.equal(js(`perfilPorPeso(${motor},${peso})`), p));
}

test('el código ICAO manda sobre el nombre de la librea', () => {
  poner({ estado: { ac_icao: 'B748', aircraft: 'Cessna 172 de mentira' } });
  assert.deepEqual(JSON.parse(JSON.stringify(js('deteccionAvion()'))), { perfil: 'heavy', fuente: 'B748' });
});
test('sin código manda el nombre', () => {
  poner({ estado: { aircraft: 'ATR 72-600', eng_type: 1, ac_mtow_lb: 900000 } });
  assert.equal(js('deteccionAvion().perfil'), 'turboprop');
});
test('sin código ni nombre conocido, manda el motor y el peso', () => {
  poner({ estado: { aircraft: 'Mi avión', eng_type: 1, ac_mtow_lb: 560000 } });
  assert.deepEqual(JSON.parse(JSON.stringify(js('deteccionAvion()'))), { perfil: 'wide', fuente: 'por motor y peso' });
});
test('sin ningún dato se asume un A320', () => {
  poner({ estado: {} });
  assert.deepEqual(JSON.parse(JSON.stringify(js('deteccionAvion()'))), { perfil: 'narrow', fuente: 'sin datos' });
});
test('si elegís un perfil a mano, manda sobre la detección', () => {
  poner({ estado: { ac_icao: 'A20N' }, perfil: 'ga' });
  assert.equal(js('perfilActivo().kt'), 120);
});

// ---------------------------------------------------------------------------
// Regla 3:1 (README: "3 millas por cada 1000 pies a perder, teniendo en cuenta la
// elevación del aeropuerto de destino")
// ---------------------------------------------------------------------------
for (const [nm, elev, alt] of [[10, 0, 3000], [30, 0, 9000], [100, 0, 30000], [10, 8361, 11400], [20, 8361, 14400],
  [1, 0, 300], [0, 4949, 4900], [50, 98, 15100]]) {
  test(`a ${nm} NM de un aeropuerto a ${elev} ft hay que ir a ${alt} ft`, () => {
    poner({ destino: [4.7, -74.1, 'DEST'], elev });
    assert.equal(js(`altEnNm(${nm})`), alt);
  });
}

// enDescenso: perder = alt - (elev + 1500); toca si nm <= perder/1000*3 + 10
for (const [alt, elev, nm, toca] of [
  [35000, 0, 110, true], [35000, 0, 111, false], [35000, 0, 60, true],
  [35000, 8361, 85, true], [35000, 8361, 86, false],               // Bogotá: empieza más cerca
  [9000, 0, 32, true], [9000, 0, 33, false],                       // salto corto
  [1700, 0, 25, true], [1700, 0, 26, false],                       // ya bajo: solo en la llegada
]) {
  test(`a ${alt} ft, destino a ${elev} ft y ${nm} NM: ${toca ? 'ya toca bajar' : 'todavía no'}`, () => {
    poner({ estado: { alt, on_ground: false }, destino: [4.7, -74.1, 'DEST'], elev });
    assert.equal(js(`enDescenso(${nm})`), toca);
  });
}
test('en tierra nunca se está en descenso', () => {
  poner({ estado: { alt: 30000, on_ground: true }, destino: [4.7, -74.1, 'DEST'] });
  assert.equal(js('enDescenso(50)'), false);
});
test('con destino "PUNTO" (punto del mapa, no aeropuerto) no hay descenso', () => {
  poner({ estado: { alt: 30000, on_ground: false }, destino: [4.7, -74.1, 'PUNTO'] });
  assert.equal(js('enDescenso(50)'), false);
});

// ---------------------------------------------------------------------------
// Tope de descenso (T/D) y techo en rutas cortas (calcVnav)
// ---------------------------------------------------------------------------
for (const [perfil, margen] of [['narrow', 5], ['wide', 8], ['heavy', 12], ['regional', 4], ['turboprop', 0], ['ga', 0]]) {
  test(`T/D del perfil ${perfil}: 3:1 desde la altura actual + ${margen} NM de margen`, () => {
    const alt = perfil === 'ga' ? 7000 : (perfil === 'turboprop' ? 20000 : 33000);
    poner({ estado: { alt, on_ground: false, vs: 0, max_alt: alt, distance_nm: 300 }, gs: 300, destino: [4.7, -74.1, 'DEST'], elev: 0, perfil });
    const v = js('calcVnav(400)');
    cerca(v.todDest, Math.max(v.techo, alt) / 300 + margen, 1e-6);
    cerca(v.tod, 400 - v.todDest, 1e-6);
  });
}
for (const nm of [40, 60, 80, 100]) {
  test(`en una ruta corta de ${nm} NM el techo baja para poder subir y bajar`, () => {
    poner({ estado: { alt: 7000, on_ground: false, vs: 0, max_alt: 7000, distance_nm: 0 }, gs: 250, destino: [4.7, -74.1, 'DEST'], elev: 8000, perfil: 'narrow' });
    const v = js(`calcVnav(${nm})`);
    assert.ok(v.techo < 35000, 'no debería pedir FL350 para ' + nm + ' NM');
    assert.equal(v.techo % 1000, 0, 'niveles redondos');
  });
}
test('sin destino de aeropuerto no hay cálculo vertical', () => {
  poner({ estado: { alt: 30000, on_ground: false } });
  assert.equal(js('calcVnav(100)'), null);
});
test('si ya volaste más alto que la estimación, manda la altura real', () => {
  poner({ estado: { alt: 39000, on_ground: false, vs: 0, max_alt: 39000, distance_nm: 50 }, gs: 450, destino: [4.7, -74.1, 'DEST'], elev: 0, perfil: 'narrow' });
  assert.ok(js('calcVnav(500)').techo >= 39000);
});
test('con plan de MSFS, el crucero es el del plan', () => {
  poner({ estado: { alt: 5000, on_ground: false, vs: 2000, max_alt: 5000, distance_nm: 10 }, gs: 250, destino: [4.7, -74.1, 'DEST'], elev: 0, perfil: 'narrow' });
  js('cruceroPlan = 28000');
  const v = js('calcVnav(600)');
  assert.equal(v.fuente, 'plan');
  assert.equal(v.techo, 28000);
});

// ---------------------------------------------------------------------------
// Velocidades y flaps de la tabla de descenso
// ---------------------------------------------------------------------------
for (const [nm, vel] of [[120, '280 kt'], [100, '280 kt'], [41, '280 kt'], [40, '250 kt'], [21, '250 kt'],
  [20, '210 kt'], [15, '180-190 kt'], [11, '180-190 kt'], [10, '170 kt'], [3, '170 kt']]) {
  test(`A320 a ${nm} NM: ${vel}`, () => assert.equal(js(`velEnNm(PERFILES.narrow, ${nm})`), vel));
}
for (const [nm, flap] of [[9, null], [8, 'Flaps 1'], [7, 'Flaps 1'], [6, 'Flaps 2'], [4, 'Flaps 3'], [1, 'Flaps 3']]) {
  test(`A320 a ${nm} NM: ${flap || 'limpio'}`, () => assert.equal(js(`flapsEnNm(${nm}, PERFILES.narrow)`), flap));
}
for (const [nm, flap] of [[9, null], [8, 'Flaps 15'], [5, 'Flaps 15'], [4, 'Flaps 30 / final']]) {
  test(`ATR a ${nm} NM: ${flap || 'limpio'}`, () => assert.equal(js(`flapsEnNm(${nm}, PERFILES.turboprop)`), flap));
}
for (const [p, campos] of Object.entries({ narrow: 0, wide: 0, heavy: 0, regional: 0, turboprop: 0, bizjet: 0, ga: 0 })) {
  test(`el perfil ${p} tiene todos los datos que usa la guía`, () => {
    const P = JSON.parse(JSON.stringify(js(`PERFILES.${p}`)));
    for (const k of ['nombre', 'vapp', 'sube', 'crucero', 'kt', 'vel']) assert.ok(k in P, p + ' sin ' + k);
    const desde = P.vel.map(x => x[0]);
    assert.deepEqual(desde, [...desde].sort((a, b) => b - a), 'las velocidades van de lejos a cerca');
  });
}

// ---------------------------------------------------------------------------
// Utilidades varias
// ---------------------------------------------------------------------------
for (const [ft, txt] of [[35000, 'FL350'], [18000, 'FL180'], [36990, 'FL370'], [9000, '9.000 ft'], [12500, '12.500 ft']]) {
  test(`${ft} ft se escribe ${txt}`, () => {
    const r = js(`fmtFL(${ft})`);
    if (txt.startsWith('FL')) assert.equal(r, txt);
    else assert.match(r, /^[\d.,\s]+ ft$/);
  });
}
for (const [ft, banda] of [[0, 0], [700, 0], [800, 1], [1500, 1], [30000, 20], [-500, 0], [null, 0]]) {
  test(`altura ${ft} ft cae en la banda de color ${banda}`, () => assert.equal(js(`altBanda(${ft})`), banda));
}
for (const [v, def, r] of [['5', 0, 0], [NaN, 7, 7], [Infinity, 1, 1], [3.5, 0, 3.5], [null, 2, 2], [0, 9, 0]]) {
  test(`finiteNum(${String(v)}) da ${r}`, () => {
    app.ctx.__v = v;
    assert.equal(js(`finiteNum(__v, ${def})`), r);
  });
}
test('densificar un tramo largo lo parte en pedazos cortos y termina en el destino', () => {
  const pts = JSON.parse(JSON.stringify(js('densify([-75,6],[-60,0],20)')));
  assert.ok(pts.length > 10 && pts.length <= 64);
  assert.deepEqual(pts[pts.length - 1], [-60, 0]);
});
test('un tramo corto no se densifica', () => {
  assert.equal(js('densify([-75,6],[-75.1,6],20).length'), 1);
});
test('puntoEnRuta a 0 NM es el inicio y más allá del final es el final', () => {
  const nodos = '[[-75,6],[-74,5],[-73,4]]';
  assert.deepEqual(JSON.parse(JSON.stringify(js(`puntoEnRuta(${nodos},0)`))), [-75, 6]);
  assert.deepEqual(JSON.parse(JSON.stringify(js(`puntoEnRuta(${nodos},99999)`))), [-73, 4]);
});
