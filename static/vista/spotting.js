/* spotting.js — BETA (2027-01-01): las cuentas de la cámara en tierra (prueba-spotting.html).

   Cada vuelo responde `en(t, pista)`: dónde va el avión en ese segundo. `alt` es la altura de las RUEDAS en km sobre el mar;
   lo demás, en metros por segundo y grados (cabeceo: nariz arriba; banqueo: ala izquierda abajo, como en el juego). Los tres de mentira son en
   SKRG, por la 01; «En vivo» es el tuyo. Un sitio es [latitud, longitud, metros del ojo sobre el piso]. */
(function (raiz) {
'use strict';
const RAD = Math.PI / 180, lim = (v, a, b) => Math.max(a, Math.min(b, v)), suave = (a, b, x) => { x = lim((x - a) / (b - a), 0, 1); return x * x * (3 - 2 * x); };
const PISTA = { lat: 6.14927, lon: -75.423019, lat2: 6.180367, lon2: -75.423225, largo: 3440, alt: 2.142, icao: 'SKRG' };
const KM = 111.195;
// `s` metros a lo largo de la pista desde la cabecera 01 y `l` metros a la derecha
function lugar(s, l, p = PISTA) { const c = Math.cos(p.lat * RAD), dn = (p.lat2 - p.lat) * KM, de = (p.lon2 - p.lon) * KM * c, L = Math.hypot(dn, de), un = dn / L, ue = de / L; const n = (s * un - l * ue) / 1000, e = (s * ue + l * un) / 1000; return [p.lat + n / KM, p.lon + e / (KM * c)]; }
const rumboPista = p => (Math.atan2((p.lon2 - p.lon) * Math.cos(p.lat * RAD), p.lat2 - p.lat) / RAD + 360) % 360;

/* Cómo vuela y cómo suena cada avión, contado desde el A330 (el primero): `k`, qué tan rápido llega; `r`, qué tan rápido despega; `v` y
   `alto`, el crucero (m/s y km); `jala`, cuánto empuja; `db`, cuánto más duro suena; `tono`, qué tan agudas van las grabaciones, que son las
   del A330; `suyo`, lo mismo cuando el avión trae las suyas; `silbo`, la nota del ventilador a fondo (Hz) y `eje`, las vueltas por segundo. `helice`: la nota de las palas del ATR (seis palas a 20 vueltas) */
const FICHAS = { a330: { aire: .8, k: 1, r: 1, v: 241, alto: 11.28, jala: 1, db: 0, tono: 1, silbo: 894, eje: 44.7 }, a320: { aire: 1, k: .96, r: .96, v: 232, alto: 11.28, jala: 1.04, db: -4, tono: 1.17, silbo: 1170, eje: 65 }, b738: { aire: 1.02, k: 1.03, r: .98, v: 233, alto: 11.28, jala: 1.08, db: -2, tono: 1.24, silbo: 2070, eje: 86 },
  b788: { aire: .84, k: 1.01, r: 1, v: 250, alto: 12.19, jala: 1.04, db: -3, tono: 1.03, silbo: 894, eje: 44.7 }, b748: { aire: .7, k: 1.1, r: 1.08, v: 253, alto: 10.67, jala: .9, db: 3, tono: .97, silbo: 780, eje: 43 }, b77w: { aire: .73, k: 1.07, r: 1.08, v: 250, alto: 10.67, jala: .98, db: 2, tono: .88, silbo: 860, eje: 39 },
  at76: { aire: .6, k: .8, r: .74, v: 141, alto: 5.49, jala: .92, db: -5, tono: 1.1, suyo: 1.1, silbo: 0, eje: 20, helice: 120 }, e170: { aire: 1.14, k: .93, r: .9, v: 229, alto: 10.67, jala: 1.06, db: -5, tono: 1.34, silbo: 2500, eje: 90 } };
const ficha = id => FICHAS[String(id || '').slice(0, 4)] || FICHAS.a330;

// Se vuela una vez a pasos de 1/20 s y queda la tabla: así el toque y la rotación salen de la física y no de una curva a ojo
const PASO = .05;
function volar(e, vivir, fin) { const l = []; for (let t = 0; t <= fin; t += PASO) { vivir(e, t, PASO); l.push({ ...e }); } return l; }
const leer = (l, t) => { if (t < 0 || t > (l.length - 2) * PASO) return null; const k = t / PASO, i = Math.floor(k), f = k - i, a = l[i], b = l[i + 1], r = {}; for (const n in a) r[n] = a[n] + (b[n] - a[n]) * f; return r; };

/* El vuelo sale de un avión que de verdad se sostiene en el aire y de un piloto que corrige tarde, no de curvas por fases: al usuario
   le sonaba artificial, y con razón. En su aterrizaje grabado en SKRG (data/repeticiones) la nariz se mueve ±4°, las alas ±3°, el
   avión flota, rebota y llega de medio lado por el viento. `semilla` cambia el viento, las ráfagas y la mano del piloto: no hay dos iguales */
const G = 9.81, GR = 180 / Math.PI, azar = s => () => { s = (s + 0x6D2B79F5) | 0; let t = Math.imul(s ^ (s >>> 15), 1 | s); t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t; return ((t ^ (t >>> 14)) >>> 0) / 4294967296; };
const aire = (az, d) => { const e = { u: 0, w: 0, l: 0 }; const n = () => (az() + az() + az() - 1.5) * 2; return (fuerza, h) => { const b = Math.min(1, .25 + h / 40); e.u += (-e.u / 2.6) * d + n() * fuerza * Math.sqrt(2 * d / 2.6); e.w += (-e.w / 1.1) * d + n() * fuerza * .62 * b * Math.sqrt(2 * d / 1.1); e.l += (-e.l / 1.5) * d + n() * fuerza * Math.sqrt(2 * d / 1.5); return e; }; };
// Lo que no cambia entre llegar y salir: el ala da fuerza según el ángulo con que le pega el aire (`ref`: el que la sostiene justo a la velocidad `vr`)
const carga = (e, a, vr, ref, viento) => { const V = e.v + viento + a.u, al = e.cab - Math.atan2(e.vz - a.w, V) * GR, suelo = 1 + .07 * Math.exp(-e.h / 11); return Math.pow(V / vr, 2) * (al + 4) / (ref + 4) * suelo; };
const nariz = (e, pide, w, d) => { e.q += ((pide - e.cab) * w * w - e.q * 1.7 * w) * d; e.q = lim(e.q, -3.4, 3.4); e.cab += e.q * d; };
const alas = (e, pide, d, empuja) => { e.ale += (lim((pide - e.ban) * .2 - e.p * .1, -1, 1) - e.ale) * Math.min(1, d * 7); e.p += (e.ale * 13 - e.p * 1.5 + empuja) * d; e.ban += e.p * d; };
function llegada(semilla = 1, F = FICHAS.a330) {
  const az = azar(semilla * 7919), entre = (a, b) => a + (b - a) * az(), lado = az() < .5 ? -1 : 1;
  const M = { vr: entre(68, 74) * F.k, cruz: lado * entre(0, 8.5), cara: entre(-1, 6), raf: entre(.35, 1.7), punto: entre(290, 430), corta: entre(13, 19), toca: entre(.1, .95), tarde: entre(.35, .8), mano: entre(.7, 1.25), suelta: entre(5, 11), freno: entre(1.5, 2.6), nariz: entre(.9, 2.3), reversa: entre(.5, .85) };
  const e = { s: -7600, l: entre(-9, 9), lv: 0, h: 0, v: M.vr - M.cara + entre(-1, 3), vz: 0, cab: 3.4, q: 0, ban: 0, p: 0, crab: 0, tren: 1, flaps: 1, slats: 1, frenos: 0, ale: 0, toco: 0, pot: .42, piso: 0 }; e.h = (M.punto - e.s) * Math.tan(3 * RAD) + entre(-9, 9); e.vz = -e.v * Math.tan(3 * RAD); e.crab = Math.asin(M.cruz / e.v) * GR;
  const sopla = aire(az, PASO); let pide = 3.4, prox = 0, pideB = 0, proxB = 0, integra = 3.4, rebotes = 0, aire0 = 0, salto = 0;
  return volar(e, (e, t, d) => { const a = sopla(M.raf, e.h), T3 = Math.tan(3 * RAD);
    if (!e.piso) {
      // El piloto mira, piensa y mueve: cada medio segundo decide otra vez, con un poco de error
      if (t >= prox) { prox = t + M.tarde * entre(.6, 1.4) * (e.h < M.corta ? .45 : 1); const senda = -e.v * T3 - ((e.h - (M.punto - e.s) * T3) * .11), f = lim((e.h + e.vz * .6) / M.corta, 0, 1), quiere = e.h < M.corta && !salto ? Math.max(senda, -(M.toca + (e.v * T3 - M.toca) * Math.pow(f, .85))) : salto ? -.7 : senda, mal = quiere - e.vz; integra += lim(mal * .09, -.25, .25) * M.mano; integra = lim(integra, 1.5, 7.5); pide = lim(integra + mal * (e.h < M.corta ? 2.1 : .62) * M.mano + entre(-.6, .6) * M.mano * (e.h < M.corta ? .5 : 1), -1.5, e.h < M.corta ? 8.6 : 7); }
      if (t >= proxB) { proxB = t + M.tarde * entre(.7, 1.5); pideB = lim(-(e.l * .32 + e.lv * 1.9) + entre(-1, 1) * M.mano, -6, 6) * (e.h < 9 ? .4 : 1) + (e.h < 9 ? Math.sign(M.cruz) * Math.abs(M.cruz) * .22 : 0); }
      nariz(e, pide + a.w * .35, 1.75, d); alas(e, pideB, d, a.l * (e.h < 9 ? 1 : 2.3)); const n = carga(e, a, M.vr, 6.9, M.cara); e.vz += G * (n * Math.cos(e.ban * RAD) - 1) * d; e.h += e.vz * d;
      const corto = e.h < M.suelta || salto, V = e.v + M.cara + a.u, meta = corto ? .07 : lim(.42 + (M.vr + 2 - V) * .035, .2, .72); e.pot += (meta - e.pot) * d * (corto ? .75 : .55); e.v += ((e.pot - .42) * 2.7 - (e.cab - 3.4) * .06) * d;
      // De costado: el viento lo empuja y llega volando torcido; antes de tocar lo endereza con el pie
      e.lv += (G * Math.tan(e.ban * RAD) * (e.h < 9 ? .35 : 1) + a.l * .14 - e.lv * .12) * d; const queda = e.h < 8 ? .28 : 1; e.crab += (Math.asin(M.cruz / e.v) * GR * queda + a.l * .25 - e.crab) * d * (e.h < 8 ? .8 : .9);
      if (e.h <= 0) { if (!e.toco) e.toco = t; const pega = -e.vz; e.h = 0; if (pega > 1.05 && rebotes < 2 && !aire0) { rebotes++; salto = 1; e.vz = pega * entre(.28, .5); e.q += .8; } else { e.piso = t; e.vz = 0; } } }
    else { const p = t - e.piso; e.vz = 0; aire0 = 1; e.frenos = suave(.5, 1.5, p); e.pot += ((p > 1.9 && e.v > 37 ? M.reversa : .08) - e.pot) * d * .8;
      // La nariz baja con la mano del piloto y al apoyarse cabecea un poco sobre el amortiguador
      if (e.cab > .05 && !e.baja) { nariz(e, p < .6 ? e.cab : -.6, .55 * M.nariz, d); e.q = Math.max(e.q, -1.9); } else { e.baja = 1; nariz(e, -.25 - .22 * suave(0, 1.5, p - 2), 4.2, d); } alas(e, 0, d * 1.6, a.l * .5); e.ban *= 1 - d * 1.6;
      e.crab += (Math.sin(p * 2.1) * .5 * Math.exp(-p * .6) * lado - e.crab) * d * 1.9; e.lv += (-(e.l * .05) - e.lv * .9) * d; e.v = Math.max(13, e.v - d * M.freno * suave(.6, 4, p) * (e.v < 32 ? .55 : 1) - d * .25); }
    e.l += e.lv * d; e.s += e.v * d; }, 175);
}
function salida(semilla = 1, F = FICHAS.a330) {
  const az = azar(semilla * 104729), entre = (a, b) => a + (b - a) * az(), lado = az() < .5 ? -1 : 1;
  const M = { rota: entre(72, 79) * F.r, cruz: lado * entre(0, 7.5), raf: entre(.3, 1.5), jala: entre(2.1, 3.1), sube: entre(12.2, 15.5), empuja: entre(1.75, 2.1) * F.jala, tarde: entre(.4, .8), mano: entre(.7, 1.2) };
  const e = { s: 90, l: 0, lv: 0, h: 0, v: 0, vz: 0, cab: -.2, q: 0, ban: 0, p: 0, crab: 0, tren: 1, flaps: .35, slats: 1, frenos: 0, ale: 0, toco: 0, pot: .1, piso: 1 }, sopla = aire(az, PASO); let pide = -.2, prox = 0, pideB = 0;
  return volar(e, (e, t, d) => { const a = sopla(M.raf, e.h); e.pot += ((t > 1.5 ? 1 : .35) - e.pot) * d * .55;
    if (t >= prox) { prox = t + M.tarde * entre(.6, 1.4); pideB = lim(-(e.l * .12 + e.lv * 1.1) + entre(-.8, .8) * M.mano, -5, 5); if (e.toco) pide = lim(M.sube + (e.v - 84 * F.r) * .25 + entre(-.5, .5) * M.mano, 9, 17); }
    if (e.v < M.rota && !e.toco) { e.v += M.empuja * d * suave(2.5, 7, t); e.crab += (a.l * .12 - e.crab) * d * 2; e.cab = -.2 + Math.sin(e.s * .05) * .03 * Math.min(1, e.v / 40); }
    else { if (!e.toco) pide = Math.min(pide + M.jala * d, 13); nariz(e, pide + a.w * .3, 1.9, d); const n = carga(e, a, 80 * F.r, 9.6, 0); e.v += (e.toco ? lim((15.2 - e.cab) * .35 + (88 * F.r - e.v) * .05, -.6, 1.2) : M.empuja * .85) * d;
      if (e.toco || n > 1) { if (!e.toco) { e.toco = t; pide = Math.max(pide, 9); } e.vz += G * (n * Math.cos(e.ban * RAD) - 1) * d; e.h = Math.max(0, e.h + e.vz * d); if (e.h <= 0) e.vz = Math.max(0, e.vz); alas(e, pideB, d, a.l * 1.9); e.lv += (G * Math.tan(e.ban * RAD) + a.l * .2 - e.lv * .12) * d; e.crab += (Math.asin(M.cruz / e.v) * GR + a.l * .2 - e.crab) * d * .7; } }
    if (e.toco) { const p = t - e.toco; e.piso = 0; e.tren = 1 - suave(4.5, 16, p); e.flaps = .35 * (1 - suave(45, 62, p)); e.slats = 1 - suave(60, 75, p); if (p > 30) e.pot += (.86 - e.pot) * d * .5; }
    e.l += e.lv * d; e.s += e.v * d; }, 135);
}
const comun = (r, p) => { const [lat, lon] = lugar(r.s, r.l || 0, p); return { lat, lon, alt: p.alt + r.h / 1000, v: r.v, vz: r.vz, rumbo: (rumboPista(p) + (r.crab || 0) + 360) % 360, cabeceo: r.cab, banqueo: -r.ban, tren: r.tren, flaps: r.flaps, slats: r.slats, frenos: r.frenos, aleron: r.ale, suelo: r.h <= 0, potencia: r.pot }; };
function vuelos(F = FICHAS.a330) {
  const C = F.alto, VC = F.v, viva = enVivo();
  // `nuevo` lo vuela otra vez con otro viento y otra mano. Un tiempo antes del comienzo se responde con el primer punto: lo pide el sonido
  const hacer = (vuela, sitios) => { const yo = { sitios, nuevo(n) { yo.l = vuela(n, F); yo.toque = yo.l.findIndex(e => e.toco) * PASO; yo.semilla = n; }, en: (t, p) => { const r = leer(yo.l, t < 0 && t > -40 ? 0 : t); return r && comun(r, p); } }; yo.nuevo(1); return yo; };
  return {
    Llegada: hacer(llegada, { Cabecera: [...lugar(-430, 75), 2.5], 'Junto a la pista': [...lugar(700, 190), 3], 'Bajo la final': [...lugar(-2600, -60), 2.5], 'De lejos': [...lugar(-3600, 2600), 4] }),
    Salida: hacer(salida, { Rotación: [...lugar(1900 * F.r * F.r / F.jala, 200), 3], 'Fin de pista': [...lugar(3900, 110), 2.5], Arranque: [...lugar(330, -190), 3], 'De lejos': [...lugar(4600, 2200), 4] }),
    // Pasa por encima a 37.000 pies: 25 km antes ya es un punto con estela
    Crucero: { fov: 12.5, en: (t, p) => { if (t > 210) return null; const s = -25000 + VC * t, r = 28 * RAD, c = Math.cos(p.lat * RAD); return { lat: p.lat + s / 1000 * Math.cos(r) / KM, lon: p.lon + s / 1000 * Math.sin(r) / (KM * c), alt: C, v: VC, vz: 0, rumbo: 28, cabeceo: 2.4, banqueo: 0, tren: 0, flaps: 0, slats: 0, frenos: 0, aleron: 0, suelo: false, potencia: .7 }; },
      sitios: { Debajo: [...lugar(0, 300), 2.5], 'De lado': [...lugar(1500, 9000), 3], Pueblo: [6.0581, -75.5017, 2.5], Ciudad: [6.1536, -75.3743, 2.5], Campo: [6.02, -75.48, 2.5] } },          // El Retiro, Rionegro y el monte de al lado: cada uno suena a lo suyo
    'En vivo': viva,
  };
}

/* La escena: empieza poco antes de que el avión pase cerca de quien mira, no cuando está a nueve kilómetros (había que esperar dos
   minutos). El usuario pidió unos 15 segundos desde que aparece */
function escena(vu, obs, p, antes = 15, luego = 28) { let mejor = 0, d0 = 1e9; const c = Math.cos(obs[0] * RAD); for (let t = 0; t < 400; t += .25) { const a = vu.en(t, p); if (!a) break; const d = Math.hypot((a.lat - obs[0]) * KM, (a.lon - obs[1]) * KM * c, a.alt - p.alt); if (d < d0) { d0 = d; mejor = t; } } return { ini: Math.max(0, mejor - antes), pasa: mejor, fin: mejor + luego, d: d0 }; }

/* ---- Tu vuelo de verdad. El juego da unas cuatro lecturas por segundo, a ratos disparejas, y unirlas con rayas se ve a tirones.
   - Va al instante (el usuario no quiere retraso): desde la última lectura se sigue con la velocidad, el rumbo y lo que venía girando. Cuando
     llega la siguiente, lo poquito que se haya fallado se reparte con un resorte, así que ni la posición ni la velocidad dan brincos.
   - El sonido sí mira para atrás (sale del avión hace rato): para eso se pasa una curva por las lecturas viejas.
   - El reloj es propio: sigue al del servidor, pero nunca salta; si se corre, se acomoda de a 3 % por segundo.
   - Se pregunta justo cuando toca la lectura que sigue: menos pedidos y llega más fresca. */
// Cuánto pesa cada lectura para saber el valor en `q`: una curva de segundo grado por mínimos cuadrados, `w` segundos a cada lado
function pesos(ts, q, w) {
  const d = ts.map(t => t - q), k = d.map(x => { const u = 1 - (x / w) * (x / w); return u > 0 ? u * u : 0; }), S = [0, 0, 0, 0, 0]; let n = 0; d.forEach((x, i) => { if (k[i] > 1e-6) n++; let p = k[i]; for (let j = 0; j < 5; j++) { S[j] += p; p *= x; } });
  const A = S[2] * S[4] - S[3] * S[3], B = S[2] * S[3] - S[1] * S[4], C = S[1] * S[3] - S[2] * S[2], D = S[0] * A + S[1] * B + S[2] * C;
  if (n >= 4 && Math.abs(D) > 1e-7) return d.map((x, i) => k[i] * (A + B * x + C * x * x) / D);
  const E = S[0] * S[2] - S[1] * S[1]; if (n >= 2 && Math.abs(E) > 1e-7) return d.map((x, i) => k[i] * (S[2] - S[1] * x) / E);
  let m = 0; for (let i = 1; i < d.length; i++) if (Math.abs(d[i]) < Math.abs(d[m])) m = i; return d.map((x, i) => +(i === m));
}
/* Cuánto empujan los motores. El juego no nos lo manda, pero sale de las cuentas: lo que frena el aire, más lo que sube, más lo que acelera.
   Bajando por la senda da ,42; subiendo, casi ,9; corriendo para despegar, 1; planeando, casi nada */
const empuje = (a, v, vz, tren, flaps, frenos, suelo) => { if (suelo && v < 16) return .14 + lim(a * .5, 0, .3); if (suelo && a < .2) return frenos > .3 && v > 36 ? .7 : .1; const q = (suelo ? .03 : .056 + .02 * flaps + .038 * tren) + a / 9.81 + (suelo ? 0 : vz / Math.max(40, v)), P = [[0, .1], [.062, .42], [.15, .86], [.22, 1]]; for (let i = 1; i < 4; i++) if (q < P[i][0]) return lim(P[i - 1][1] + (P[i][1] - P[i - 1][1]) * (q - P[i - 1][0]) / (P[i][0] - P[i - 1][0]), .08, 1); return 1; };
const REPOSO = .003;          // parado en tierra, el juego mide unos 3 m desde el suelo hasta el avión
function enVivo(ahora = () => performance.now() / 1000) {
  const b = [], yo = { sitios: {}, b, entra, en }; let nuevo = false, pidiendo = false, prox = 0, corre = null, antes = 0, paso = .25, M = null, pote = null, corr = 0, corrT = 0, hV = 0, suJ = null;
  const pedir = () => { const ya = ahora(); if (pidiendo || ya < prox || typeof fetch === 'undefined') return; pidiendo = true; prox = ya + .07; const c = typeof AbortController === 'undefined' ? null : new AbortController(), x = setTimeout(() => c && c.abort(), 3000); fetch('/api/ventanilla', c ? { signal: c.signal } : {}).then(r => r.json()).then(entra).catch(() => {}).then(() => { clearTimeout(x); pidiendo = false; }); };
  function entra(d) {
    if (!d || !d.hay || d.lat == null || d.lon == null || !d.t) return; const u = b[b.length - 1]; if (u && d.t <= u.t) { if (u.t - d.t > 30) { b.length = 0; M = null; corre = null; } else return; }
    const cien = (n, v) => (v == null ? n : v > 1.5 ? v / 100 : v), e = { ...d, aqui: ahora(), v: (d.gs || 0) * .5144, vz: (d.vs || 0) * .00508, h: (d.alt || 0) * .0003048 - REPOSO, tr: cien((d.agl || 0) < 2500 ? 1 : 0, d.tren), fl: cien(0, d.flaps), fr: cien(0, d.frenos), al: lim(d.aleron || 0, -1, 1), ru: d.rumbo || 0, ba: d.banqueo || 0, ca: d.cabeceo || 0 };
    // Otro vuelo o un salto de sitio: se empieza de cero, no se cruza el mapa volando
    if (u) { const dt = d.t - u.t, km = Math.hypot((d.lat - u.lat) * KM, (d.lon - u.lon) * KM * Math.cos(d.lat * RAD)); if (dt > 12 || km > .4 + Math.max(e.v, u.v) * Math.max(1, d.ritmo || 1) * (dt + .5) * 2 / 1000) { b.length = 0; pote = null; corre = null; M = null; } else { e.ru = u.ru + ((((e.ru - u.ru + 540) % 360) + 360) % 360 - 180); paso += (lim(dt, .05, 2) - paso) * Math.max(.1, 1 / b.length); } }
    { let i = b.length - 1; while (i > 0 && d.t - b[i].t < 1.1) i--; const o = b[i], a = o && d.t - o.t > .3 ? (e.v - o.v) / (d.t - o.t) / Math.max(1, d.ritmo || 1) : 0, m = empuje(a, e.v, e.vz, e.tr, e.fl, e.fr, !!d.suelo), dt = b.length ? d.t - b[b.length - 1].t : 0; pote = pote === null ? m : pote + (m - pote) * (1 - Math.exp(-dt / 1.3)); e.po = pote; }
    // A qué altura tiene el juego el suelo de debajo. `agl` llega una vez por segundo: solo vale junto con la altura del momento en que cambia
    if (d.agl != null && (!u || u.agl !== d.agl)) suJ = e.h - Math.max(0, d.agl * .0003048 - REPOSO);
    b.push(e); if (b.length > 1500) b.shift(); nuevo = true; if (corre !== null) prox = Math.max(prox, Math.min(ahora() + paso, e.t + paso - corre + .02));
  }
  // El reloj: la lectura que menos tardó en llegar dice cuánto le lleva el servidor al de aquí
  const reloj = () => { const ya = ahora(), dt = lim(ya - antes, 0, .25); antes = ya; let m = -1e18; for (let i = Math.max(0, b.length - 30); i < b.length; i++) m = Math.max(m, b[i].t - b[i].aqui); const poco = d => lim(d * .5, -.03, .03) * dt; if (corre === null || b.length < 9 || Math.abs(m - corre) > 4) corre = m; corre += poco(m - corre); return ya + corre; };
  let Z = null; const VAN = ['lat', 'lon', 'h', 'ru', 'ca', 'ba', 'v', 'vz', 'tr', 'fl', 'fr', 'al', 'po'];
  // Dónde va según la última lectura: `s` segundos más de lo mismo. Pasado segundo y medio sin noticias se va quedando quieto
  const sigue = (e, s) => { s = Math.max(-1, s); if (s > 1.5) s = 1.5 + 1.5 * (1 - Math.exp(-(s - 1.5) / 1.5)); if (e.pausado) s = 0; const R = Math.max(1, e.ritmo || 1), g = e.g || {}, r = Math.min(s, .8), ru = e.ru + g.ru * r, me = (e.ru + g.ru * r * .5) * RAD, d = (e.v * s + g.v * r * r / 2) * R / 1000 / KM, x = {}; for (const n of VAN) x[n] = e[n];
    x.lat += Math.cos(me) * d; x.lon += Math.sin(me) * d / Math.cos(e.lat * RAD); x.h += (e.vz * s + g.vz * r * r / 2) * R / 1000; x.ru = ru; for (const n of ['ca', 'ba']) x[n] += g[n] * Math.min(s, .45) * .7; for (const n of ['v', 'vz']) x[n] += g[n] * r; if (e.suelo) x.h = e.h; return x; };
  // Lo que falta para estar donde toca es un resorte: se va a cero sin que se vea. Los ángulos se acomodan más rápido que la posición
  const avanzar = () => { const e = b[b.length - 1], ya = ahora(), s = Z - e.t;
    if (nuevo) { nuevo = false; let i = b.length - 1; while (i > 0 && e.t - b[i].t < .45) i--; const o = b[i], dt = e.t - o.t, tope = { ru: 12, ca: 6, ba: 15, v: 6, vz: 6 }; e.g = {}; for (const n in tope) e.g[n] = dt > .1 && dt < 2.5 ? lim((e[n] - o[n]) / dt, -tope[n], tope[n]) : 0; if (M) { const a = sigue(e, s), a2 = sigue(e, s + .02), v2 = sigue(M.e, M.s + .02), v1 = sigue(M.e, M.s); for (const n of VAN) { const va = (v2[n] - v1[n]) / .02 + M.ev[n]; M.er[n] = M.x[n] + va * Math.min(.05, ya - M.ya) - a[n]; M.ev[n] = va - (a2[n] - a[n]) / .02; } M.e = e; M.ya = ya; } }
    if (!M || !b.includes(M.e)) { M = { e, er: {}, ev: {}, x: null, ya }; if (!e.g) e.g = { ru: 0, ca: 0, ba: 0, v: 0, vz: 0 }; for (const n of VAN) M.er[n] = M.ev[n] = 0; }
    const dt = lim(ya - M.ya, 0, .1), x = sigue(M.e, s); for (const n of VAN) { const w = n === 'lat' || n === 'lon' || n === 'h' ? 3.2 : 5.5, E = Math.exp(-w * dt), q = M.ev[n] + w * M.er[n], r = M.er[n]; M.er[n] = (r + q * dt) * E; M.ev[n] = (M.ev[n] - w * q * dt) * E; x[n] += M.er[n]; } M.x = x; M.s = s; M.ya = ya; };
  function en(t, p, tau = 0) {
    if (!tau) { pedir(); if (b.length) Z = reloj(); } if (b.length < 2 || Z === null) return null; if (!tau) avanzar(); if (!M) return null;
    const c = b[b.length - 1], R = Math.max(1, c.ritmo || 1), cs = Math.cos(c.lat * RAD); let X;
    if (tau < 1.2) { const k = c.pausado ? 0 : tau * R / 1000; X = { ...M.x }; X.lat -= Math.cos(X.ru * RAD) * X.v * k / KM; X.lon -= Math.sin(X.ru * RAD) * X.v * k / KM / cs; X.h -= X.vz * k; }
    else { const q = lim(Z - tau, b[0].t, c.t), W = lim(paso * 4.2, 1.05, 3.4); let i = b.length - 1; while (i > 0 && b[i].t > q) i--; let a = i, z = i + 1; while (a > 0 && b[a - 1].t > q - W) a--; while (z < b.length && b[z].t < q + W) z++; if (z - a < 2) { a = Math.max(0, i - 1); z = Math.min(b.length, a + 2); }
      const l = b.slice(a, z), w = pesos(l.map(e => e.t), q, W); X = {}; for (const n of VAN) { const o = l[0][n]; let r = 0; for (let k = 0; k < l.length; k++) r += w[k] * (l[k][n] - o); X[n] = o + r; } }
    let h = X.h; const vz = X.vz;
    /* La pista del juego y la de la vista no están exactamente a la misma altura. Esa diferencia se reparte en lo que falta para tocar, y
       siempre como parte de lo que el avión ya está subiendo o bajando: baja un poco más lento o más rápido, pero bajando nunca sube.
       Antes se corregía en un segundo y con el terreno de antes de la pista: en Rionegro subía 47 pies en plena bajada (2027-01-01) */
    if (!tau) {
      const ya = ahora(), dt = lim(ya - corrT, 0, .2), en = p.alt + .0003, real = c.agl == null ? null : Math.max(.001, c.agl * .0003048 - REPOSO), cerca = real !== null && real < .09 && p.sobre !== false && suJ !== null, meta = cerca ? en - suJ : 0; corrT = ya;
      if (b.length < 6) { corr = c.suelo ? en - h : meta; } else if (c.suelo) corr = en - h + (hV - en) * Math.exp(-dt / .8);
      else { const falta = meta - corr, queda = Math.max(.0015, cerca ? h - suJ : h - en), paso = Math.abs(vz) * R / 1000 * dt; corr += lim(falta * Math.min(1, paso / queda), -paso * .8, paso * .7); }
      if (p.sobre !== false && h + corr < p.alt && h - p.alt > -.1) corr = p.alt - h; hV = h + corr;
    }
    h += corr;
    return { lat: X.lat, lon: X.lon, alt: h, v: Math.max(0, X.v), vz, rumbo: ((X.ru % 360) + 360) % 360, cabeceo: X.ca, banqueo: X.ba, tren: lim(X.tr, 0, 1), flaps: lim(X.fl, 0, 1), slats: lim(X.fl * 8, 0, 1), frenos: lim(X.fr, 0, 1), aleron: lim(X.al, -1, 1), suelo: !!c.suelo, potencia: lim(X.po, .05, 1), luces: c.luces, zulu: c.zulu, dia: c.dia, anio: c.anio, sol: c.sol, cielo: c.aire && c.aire.cielo, precip: c.aire && c.aire.precip };
  }
  // Un punto a `km` adelante del avión y `l` km a la derecha
  const adelante = (km, l) => () => { const a = b[b.length - 1]; if (!a) return null; const r = (a.rumbo || 0) * RAD, c = Math.cos(a.lat * RAD); return [a.lat + (km * Math.cos(r) - l * Math.sin(r)) / KM, a.lon + (km * Math.sin(r) + l * Math.cos(r)) / (KM * c), 3]; };
  yo.sitios = { '3 km adelante': adelante(3, .5), '8 km adelante': adelante(8, 1.2), Aquí: adelante(.3, .4) };
  return yo;
}

// ---- Las luces. `p` en metros del modelo; `cd`: su fuerza de verdad, en candelas
// Los faros de halógeno se ven amarillentos y los de LED, blancos (fotos de aproximaciones de noche, 2027-01-01)
function luces(l, led = true) {
  const faro = led ? [.97, .985, 1] : [1, .87, .66], r = [], pon = (n, c, cd, t) => { if (l[n]) r.push({ p: l[n], c, cd, t }); };
  pon('NavigationRedPoint', [1, .09, .06], 60, 'nav'); pon('NavigationGreenPoint', [.08, 1, .42], 60, 'nav'); pon('NavigationTailLeft', [1, .95, .86], 40, 'cola');
  for (const n of ['StrobeWingLeftOuterPoint', 'StrobeWingRightOuterPoint', 'StrobeTail']) pon(n, [.86, .93, 1], 9000, 'estrobo');
  pon('BeaconTop', [1, .1, .06], 2200, 'baliza'); pon('BeaconBelly', [1, .1, .06], 2200, 'baliza');
  for (const n of ['LandingLeft', 'LandingRight']) pon(n, faro, 6e5, 'aterriza');
  for (const n of ['Taxi_L', 'RunwayTurnOffLeft', 'RunwayTurnOffRight']) pon(n, faro, n === 'Taxi_L' ? 9e4 : 2.5e4, 'rueda');
  return r;
}
// Lo mismo para las lámparas que le pegan al propio avión (nocturno.js): de 0 a 1, sin importar desde dónde se mire
function prende(de, a, t) {
  const L = a.luces, si = n => !L || L[n] === undefined ? 1 : +!!L[n], bajo = a.alt < 5.2;
  if (de === 'nav') return si('nav'); if (de === 'baliza') { const f = (t + .5) % 1.02; return f < .13 ? si('beacon') * (1 - f / .16) : 0; }
  if (de === 'estrobo') { const f = t % 1.1; return f < .055 || (f > .16 && f < .215) ? si('strobe') : 0; }
  if (de === 'logo') return bajo ? si('logo') : 0; return bajo && (a.tren > .3 || a.v < 20) ? (L && L.wing !== undefined ? +!!L.wing : 1) : 0;
}
// Cuántas candelas manda hacia ti. `frente`: 1 si el avión viene derecho, -1 si se va. Cada luz alumbra para donde alumbra la de verdad
function brillo(l, a, t, frente) {
  const L = a.luces, prendida = n => !L || L[n] === undefined ? true : !!L[n], f0 = Math.max(0, frente);
  if (l.t === 'nav') return prendida('nav') ? l.cd * suave(-.45, -.1, frente) : 0;
  if (l.t === 'cola') return prendida('nav') ? l.cd * suave(.3, -.1, frente) : 0;
  if (l.t === 'estrobo') { const f = t % 1.1, d = f < .11 ? f : f - .16; return prendida('strobe') && d >= 0 && d < .075 ? l.cd * (1 - d / .09) : 0; }
  if (l.t === 'baliza') { const f = (t + .5) % 1.02; return prendida('beacon') && f < .16 ? l.cd * Math.sin(Math.PI * Math.min(1, f / .16)) : 0; }
  const baja = a.alt < 5.2 && (a.v > 20 || l.t === 'rueda');
  // Un faro: el chorro hacia adelante y, por fuera de él, el vidrio que apenas se ve prendido
  if (l.t === 'aterriza') return baja && prendida('landing') ? l.cd * (Math.pow(f0, 55) + .004 * suave(.05, .8, frente)) : 0;
  return baja && a.tren > .6 && prendida('taxi') ? l.cd * (Math.pow(f0, 26) + .01 * suave(.1, .8, frente)) : 0;
}
// Cómo se ve ese brillo: la luz que llega cae con el cuadrado de la distancia y algo se queda en el aire; el ojo y el lente la miden
// por cuántas veces le gana a lo que hay alrededor, no por cuánta es. Así una luz lejana es un punto que va creciendo y no un sol
// del mismo tamaño siempre. `cielo`: 0 a pleno sol, 1 con el sol en el horizonte, 2 de noche. Devuelve null si no alcanza a verse
function punto(cd, km, cielo) {
  if (!(cd > 0)) return null;
  const m = Math.max(.02, km), x = Math.log10(cd / (m * m * 1e6)) - .05 * m - (cielo < 1 ? -3 - 2.1 * Math.max(0, cielo) : -5.1 - 1.3 * Math.min(1, cielo - 1));
  if (x < .05) return null;
  return { fuerza: Math.min(1, .25 + x * .6) * suave(.05, .5, x), centro: Math.min(5, .75 + .04 * x * x), lado: Math.min(230, 6 + 4.3 * Math.pow(x, 1.62)), puntas: suave(5.4, 7.4, x) };
}

// ---- La estela: dos hilos que se ensanchan y se desarman. Solo arriba, donde el aire está helado
function estela({ T, U, CIELO, afuera, mundo, motores }) {
  const MO = motores && motores.length ? motores : [[-9.3, 0, 0], [9.3, 0, 0]], H = MO.length, N = 110, g = new T.BufferGeometry(), P = new Float32Array(N * 2 * H * 3), D = new Float32Array(N * 2 * H * 3), I = []; for (let h = 0; h < H; h++) for (let i = 0; i < N - 1; i++) { const a = h * N * 2 + i * 2; I.push(a, a + 1, a + 2, a + 2, a + 1, a + 3); }
  g.setAttribute('position', new T.BufferAttribute(P, 3)); g.setAttribute('q', new T.BufferAttribute(D, 3)); g.setIndex(I);
  const m = afuera(new T.ShaderMaterial({ transparent: true, depthWrite: false, side: T.DoubleSide, uniforms: Object.assign({}, U), vertexShader: 'attribute vec3 q;varying vec3 w,k;void main(){w=position;k=q;gl_Position=projectionMatrix*viewMatrix*vec4(position,1.);}', fragmentShader: CIELO + 'uniform vec3 sAlto;uniform float sPeso;varying vec3 w,k;void main(){float e=k.y,l=abs(k.x),n=fb(vec2(k.z*9.,k.x*1.7+e*.02))*.6+fb(vec2(k.z*31.,k.x*3.))*.4;float a=smoothstep(1.,.15,l+(n-.5)*(.5+e*.012))*smoothstep(.12,.5,e)*(1.-smoothstep(20.,62.,e))*(.55+.5*n);vec3 v=w-cameraPosition;float L=length(v);vec3 c=cAmb*1.25+mix(cSol*(1.-noche),sAlto,sPeso)*.78;c=mix(c,cielo(v/L),.1);gl_FragColor=vec4(c,clamp(a*.92,0.,1.));}' }));
  const M = new T.Mesh(g, m); M.frustumCulled = false; M.renderOrder = 6; M.visible = false; mundo.add(M);
  const hist = []; let cada = 0; const a = new T.Vector3(), b = new T.Vector3(), c = new T.Vector3(), lado = new T.Vector3();
  return { malla: M, limpiar() { hist.length = 0; },
    // Los puntos salen del mismo vuelo, hacia atrás: no hay que esperar a que se forme
    paso(A, AV, cam, dt, t, vu, O) { M.visible = A.alt > 7.6; if (!M.visible) return; lado.set(1, 0, 0).applyQuaternion(AV.quaternion); a.set(0, 0, -1).applyQuaternion(AV.quaternion); const v = A.v / 1000, dur = 62;
      for (let h = 0; h < H; h++) for (let i = 0; i < N; i++) { const e = Math.pow(i / (N - 1), 1.7) * dur, w = (1.5 + 3.2 * Math.sqrt(e) + e * .95) / 1000, k = (h * N * 2 + i * 2) * 3; b.copy(AV.position).addScaledVector(a, .009 + v * e).addScaledVector(lado, MO[h][0] / 1000); b.y -= .0015 + Math.min(.02, e * .0012); c.copy(b).sub(cam.position); const fino = c.length() * Math.tan(cam.fov * RAD / 2) * .0017; c.cross(a).normalize().multiplyScalar(Math.max(w, fino));
        P[k] = b.x - c.x; P[k + 1] = b.y - c.y; P[k + 2] = b.z - c.z; P[k + 3] = b.x + c.x; P[k + 4] = b.y + c.y; P[k + 5] = b.z + c.z; const z = (performance.now() / 1000 - e) * v; D[k] = -1; D[k + 1] = e; D[k + 2] = z; D[k + 3] = 1; D[k + 4] = e; D[k + 5] = z; }
      g.attributes.position.needsUpdate = g.attributes.q.needsUpdate = true; } };
}

/* ---- El sonido. Viaja a 340 m/s: lo que oyes salió del avión hace rato, así que de lejos el ruido viene de más atrás que el
   avión. Son cinco grabaciones del propio avión (las saca sacar_avion.py) que suben y bajan por separado: de frente manda el
   soplido con el silbido del motor, cuando ya pasó manda el rugido y de lejos solo queda el trueno.

   - Cuánto suena (`nivel`) va en decibeles, como se mide de verdad: un A330 aproximando da unos 92 dB a 120 m, pierde 6 cada vez que se
     dobla la distancia y algo más por el aire. A 11 km de altura quedan unos 45: un rumor apenas por encima del campo. Un parlante no
     da 60 dB de diferencia, así que se comprime (`ganancia`) sin que nada se vuelva cero.
   - Dónde iba el avión cuando salió ese ruido se le pregunta al vuelo (`antes`), no a una lista que se va llenando: la lista empezaba
     vacía y el ruido aparecía de la nada, entero, varios segundos después.
   - También: el rebote en el piso (barre el tono), el aire que nunca está quieto, el eco de las montañas, las llantas y el viento del campo. */
const nivel = (d, pot) => 92 + 24 * (pot - .42) * (pot < .42 ? .7 : .6) - 20 * Math.log10(Math.max(.02, d) / .12) - 1.5 * Math.pow(d, .9), ganancia = L => Math.min(1.25, Math.pow(10, (L - 100) * .029));
// Lo agudo se pierde en el camino: hasta qué nota llega a esa distancia (a un kilómetro ya se fue casi todo lo de arriba de 1.700 Hz)
const agudo = d => lim(1750 * Math.pow(Math.max(.02, d), -.64), 260, 16000);
/* A qué va el sonido, en km por segundo, a esa altura: solo depende del frío. Abajo 340 m/s y a 11 km, 295. `veloz` es el promedio del camino:
   el ruido de un avión en crucero tarda 27 s en llegar a Rionegro, y cuando llega él ya va 6 km adelante */
const soplo = h => .02005 * Math.sqrt(288.15 - 6.5 * lim(h, 0, 11)), veloz = (a, b) => (soplo(a) + 4 * soplo((a + b) / 2) + soplo(b)) / 6;
/* Lo que se come el aire de un avión alto (norma ISO 9613-1, sumada capa por capa desde 10,7 km): casi nada a 125 Hz, 10 dB a 250, 22 a 500 y
   53 a 1.000. Un solo filtro cae muy despacio y de lejos siseaba; desde los 2 km entra un segundo. De cerca no cambia nada */
const capa = d => Math.exp(mezcla(Math.log(18000), Math.log(430), suave(1.8, 7, d)));
/* De verdad un avión en crucero llega con unos 37 decibeles, un susurro. El usuario lo quiere duro, que se oiga por encima del pueblo: esto se
   le devuelve al que va alto (`h`, km por encima de ti). Es gusto, no física; el timbre, el vaivén y la demora sí son los reales */
const DURO = 2.9, duro = h => mezcla(1, DURO, suave(1.5, 6, h));
function sonido(urls, F = FICHAS.a330) {
  let X = null, n = {}, prendido = false, listas = {}, toco = null, olas = [0, 0, 0], tau = 0, rafa = [0, 0], antesT = 0, lugar = null, noche = 0;
  // Con la mezcla de afuera de su propio motor (`frente`, lo que sale por delante; `atras`, el chorro; cada una aproximando y a toda
  // potencia) el silbido y la sierra ya vienen grabados. Las otras cinco son las del ATR, que lleva la hélice encima.
  const propio = !!(urls && urls.frente), CAPAS = propio ? ['frente', 'frenteAlto', 'atras', 'atrasAlto', 'aire'] : ['lejos', 'trueno', 'rugido', 'soplido', 'aire'];
  const filtro = (t, f, q) => { const b = X.createBiquadFilter(); b.type = t; b.frequency.value = f; b.Q.value = q || .5; return b; }, gana = v => { const g = X.createGain(); g.gain.value = v; return g; };
  const deRuido = seg => { const s = X.sampleRate, b = X.createBuffer(2, s * seg, s); for (let c = 0; c < 2; c++) { const d = b.getChannelData(c); let p = 0, q = 0; for (let i = 0; i < d.length; i++) { const r = Math.random() * 2 - 1; p = p * .985 + r * .11; q = q * .8 + r * .2; d[i] = (p * .8 + q * .5) * .3; } } return b; };
  // Una grabación que se repite hace «tac» donde se junta: el final se funde con el comienzo
  const soldar = b => { const F = Math.min(b.length >> 2, b.sampleRate * .9 | 0), N = b.length - F, o = X.createBuffer(b.numberOfChannels, N, b.sampleRate); for (let c = 0; c < b.numberOfChannels; c++) { const d = b.getChannelData(c), q = o.getChannelData(c); q.set(d.subarray(0, N)); for (let i = 0; i < F; i++) { const k = i / F * Math.PI / 2; q[i] = d[i] * Math.sin(k) + d[N + i] * Math.cos(k); } } return o; };
  // Dos copias corridas y apenas desafinadas: son dos motores, y así no se nota que se repite
  const poner = (que, buf) => { const l = (propio ? [1, 1.006] : [1, .965]).map(k => { const s = X.createBufferSource(); s.buffer = buf; s.loop = true; s.k = k; s.playbackRate.value = k; s.connect(n[que].filtro); s.start(0, Math.random() * buf.duration * .9); return s; }); (n[que].s || []).forEach(s => s.stop()); n[que].s = l; };
  const armar = () => { X = (urls && urls.audio && urls.audio()) || new (raiz.AudioContext || raiz.webkitAudioContext)();          // dentro de la app, el que ella despertó con el toque
    n.suma = gana(.72); n.capa = filtro('lowpass', 18000, .6); n.rebote = X.createDelay(.06); n.gr = gana(.5); n.medio = filtro('lowpass', 2200); n.pan = X.createStereoPanner ? X.createStereoPanner() : gana(1); n.tope = X.createDynamicsCompressor(); n.tope.threshold.value = -9; n.tope.knee.value = 12; n.tope.ratio.value = 6; n.tope.attack.value = .01; n.tope.release.value = .4; n.entra = gana(.02); n.fin = gana(1);
    n.suma.connect(n.capa); n.capa.connect(n.pan); n.capa.connect(n.rebote).connect(n.medio).connect(n.gr).connect(n.pan); n.pan.connect(n.entra).connect(n.tope).connect(n.fin).connect(X.destination);
    // El eco: tres segundos de ruido grave que se apaga, con medio segundo de ida y vuelta al cerro
    { const s = X.sampleRate, b = X.createBuffer(2, s * 3.6, s); for (let c = 0; c < 2; c++) { const d = b.getChannelData(c); let p = 0; for (let i = s * .5 | 0; i < d.length; i++) { const t = i / s - .5; p = p * .93 + (Math.random() * 2 - 1) * .07; d[i] = p * Math.exp(-t * 1.5) * (1 + .8 * Math.sin(t * 9 + c)) * Math.min(1, t * 5); } } n.eco = X.createConvolver(); n.eco.buffer = b; n.ge = gana(.35); n.capa.connect(n.eco).connect(n.ge).connect(n.entra); }
    const falso = soldar(deRuido(6)); for (const que of CAPAS) { const f = { lejos: 300, trueno: 600, rugido: 5000, atras: 5000, atrasAlto: 5000, aire: 9000 }[que] || 7000; n[que] = { filtro: filtro('lowpass', f), g: gana(0) }; n[que].filtro.connect(n[que].g).connect(n.suma); poner(que, listas[que] || falso);
      if (urls && urls[que] && !listas[que]) fetch(urls[que]).then(r => (r.ok ? r.arrayBuffer() : Promise.reject(new Error(r.status)))).then(a => new Promise((si, no) => X.decodeAudioData(a, si, no))).then(b => { listas[que] = soldar(b); poner(que, listas[que]); }).catch(() => {}); }
    // El campo: viento entre el pasto. Siempre está, así el silencio nunca es de estudio y el avión va saliendo de ahí
    n.campo = filtro('lowpass', 420); n.gc = gana(.03); n.hoja = filtro('bandpass', 2600, .6); n.gh = gana(.008); { const s = X.createBufferSource(); s.buffer = soldar(deRuido(13)); s.loop = true; s.connect(n.campo).connect(n.gc).connect(n.fin); s.connect(n.hoja).connect(n.gh).connect(n.fin); s.start(); }
    if (raiz.Lugar) n.lugar = raiz.Lugar.crear(X, n.fin);
    // El silbido del ventilador: la nota de las aspas y sus compañeras, apenas desafinadas entre los dos motores
    if (!propio) {
    n.silbo = gana(0); n.silbo.connect(n.suma); n.o = [[1, .5], [1.007, .5], [.5, .22], [2.01, .16]].map(([k, v]) => { const o = X.createOscillator(), g = gana(v); o.type = 'sine'; o.connect(g).connect(n.silbo); o.start(); return [o, k]; });
    // El zumbido de sierra del despegue: a toda potencia la punta de las aspas pasa el sonido, y de frente se oye la vuelta del eje con todas sus notas
    { const re = new Float32Array(40), im = new Float32Array(40); let p = 5; for (let i = 3; i < 40; i++) { p = (p * 16807) % 2147483647; im[i] = (.25 + p / 2147483647) * Math.exp(-Math.pow((i - 13) / 12, 2)); } n.sierra = X.createOscillator(); n.sierra.setPeriodicWave(X.createPeriodicWave(re, im)); n.gs = gana(0); n.fs = filtro('lowpass', 1600); n.sierra.connect(n.fs).connect(n.gs).connect(n.suma); n.sierra.start(); }
    }
    // La hélice: no silba, golpea. Una nota grave con todas sus compañeras, dos veces y apenas desafinada: entre las dos hacen ese «uom-uom» del ATR
    if (F.helice) { const re = new Float32Array(14), im = new Float32Array(14); for (let i = 1; i < 14; i++) im[i] = Math.pow(.66, i - 1); const w = X.createPeriodicWave(re, im); n.gh2 = gana(0); n.fh = filtro('lowpass', 900); n.fh.connect(n.gh2).connect(n.suma); n.h = [1, 1.009].map(k => { const o = X.createOscillator(); o.setPeriodicWave(w); o.connect(n.fh); o.start(); return [o, k]; }); }
    n.ruido = deRuido(2); };
  // El toque: un golpe grave y las llantas que chirrían un instante. Suena cuando el ruido llega a donde estás
  const tocar = fuerte => { const ya = X.currentTime; for (const [d, f, q, v, dura] of [[0, 90, .8, 1.5, .35], [0, 1500, 5, .8, .5], [.13, 1750, 6, .6, .45], [.05, 480, 1, .7, 1.1]]) { const s = X.createBufferSource(), b = filtro('bandpass', f, q), g = gana(0); s.buffer = n.ruido; s.connect(b).connect(g).connect(n.suma); g.gain.setValueAtTime(0, ya + d); g.gain.linearRampToValueAtTime(v * fuerte, ya + d + .025); g.gain.exponentialRampToValueAtTime(.0008, ya + d + dura); b.frequency.linearRampToValueAtTime(f * .8, ya + d + dura); s.start(ya + d, Math.random()); s.stop(ya + d + dura + .05); } };
  // Al empezar una escena el avión ya venía sonando de antes: entra creciendo desde un rumor, nunca de golpe ni desde cero
  const entrar = () => { toco = null; tau = 0; if (!X) return; const g = n.entra.gain, ya = X.currentTime; g.cancelScheduledValues(ya); g.setValueAtTime(Math.max(.02, g.value), ya); g.exponentialRampToValueAtTime(.06, ya + .25); g.exponentialRampToValueAtTime(1, ya + 4.5); };
  return { get X() { return X; }, get prendido() { return prendido; }, get n() { return n; }, get niveles() { return Object.fromEntries(CAPAS.filter(k => n[k]).map(k => [k, +n[k].g.gain.value.toFixed(3)])); }, get cargadas() { return Object.keys(listas); }, get tau() { return tau; }, entrar, sitio(c, n) { lugar = c; noche = n; }, prender() { if (!X) armar(); prendido = !prendido; X[prendido ? 'resume' : 'suspend'](); if (prendido) entrar(); return prendido; },
    // `antes(tau)`: dónde iba el avión hace `tau` segundos, en kilómetros del mundo
    paso(antes, cam, yaw, corre, ojo) { if (!prendido) return; const ya = X.currentTime, pon = (a, v, k = .09) => a.setTargetAtTime(v, ya, k); for (let i = 0; i < 3; i++) olas[i] += ((Math.random() * 2 - 1) - olas[i]) * [.02, .05, .12][i]; const campo = lugar ? 1 - .7 * lugar.ciudad : 1;
      // El viento sube y baja lo que llega de lejos: se mueve despacio y va en decibeles. Cuenta el tiempo, no los cuadros: un iPad a 40 oye lo mismo
      { const dt = lim(ya - antesT, 0, .5); antesT = ya; rafa = rafa.map((v, i) => { const k = Math.exp(-dt / [6.5, 1.6][i]); return v * k + [3.2, 2.2][i] * Math.sqrt(1 - k * k) * (Math.random() + Math.random() + Math.random() - 1.5) * 2; }); }
      const fondo = a => { pon(n.gc.gain, .03 * campo * (1 - .5 * a) * Math.max(.3, 1 + olas[0] * 7), .4); pon(n.gh.gain, .008 * campo * (1 - .5 * a) * Math.max(.2, 1 + olas[0] * 9 + olas[1] * 3), .4); if (n.lugar) n.lugar.paso(lugar, noche, a); };
      let q = corre ? antes(tau) : null, d = 0; if (!q) { for (const k of CAPAS) pon(n[k].g.gain, 0, .3); if (!propio) { pon(n.silbo.gain, 0); pon(n.gs.gain, 0); } if (n.h) pon(n.gh2.gain, 0); toco = null; fondo(0); return; }
      for (let i = 0; i < 5; i++) { d = Math.hypot(q.x - cam.position.x, q.y - cam.position.y, q.z - cam.position.z); tau = d / veloz(cam.position.y, q.y); q = antes(tau) || q; }
      const dx = cam.position.x - q.x, dy = cam.position.y - q.y, dz = cam.position.z - q.z; void dy; const fr = (dx * Math.sin(q.r * RAD) - dz * Math.cos(q.r * RAD)) / d, son = soplo(q.y) * 1000, dop = lim(son / (son - q.v * fr), .6, 1.9), va = suave(1.5, 6, d) * (rafa[0] + rafa[1]), cerca = ganancia(nivel(d, q.pot) + F.db) * (propio ? duro(q.y - cam.position.y) : 1) * Math.pow(10, va / 20), chorro = F.helice ? .4 : 1, lejos = suave(.25, 2.5, d);
      pon(n.capa.frequency, propio ? Math.min(18000, capa(d) * Math.pow(10, va / 40)) : 18000, .2); fondo(suave(.02, .16, cerca));
      // Para dónde suena cada cosa: el ventilador hacia adelante (unos 55° de la nariz) y el chorro hacia atrás (unos 135°)
      const ang = Math.acos(lim(fr, -1, 1)) / RAD, campana = (c, w) => Math.exp(-Math.pow((ang - c) / w, 2)), frente = .18 + .9 * campana(50, 42), detras = .22 + .95 * campana(135, 42);
      if (toco === false && q.suelo && q.v > 40) tocar(Math.min(1, cerca) * .9); toco = !!q.suelo;
      // El aire en medio: dos vaivenes lentos al azar, más fuertes cuanto más lejos
      const ola = k => Math.max(.3, 1 + (olas[0] * 5 + olas[1] * 2.5 + olas[2]) * k * mezcla(.14, .55, lejos)), f = agudo(d), giro = .4 + .57 * q.pot; pon(n.medio.frequency, Math.min(3600, f)); pon(n.aire.filtro.frequency, Math.min(15000, f * 1.4)); pon(n.aire.g.gain, cerca * .42 * lim(q.v / 75, 0, 1.3) * suave(1.6, .05, d) * ola(.4));
      const gira = (que, v) => { for (const s of n[que].s || []) s.playbackRate.setTargetAtTime(v * s.k, ya, .1); };
      if (propio) {
        // De una potencia a la otra se cruzan las dos grabaciones, y mientras tanto cada una sube de tono con las vueltas del motor: el
        // ventilador casi lo mismo que giran las aspas, el chorro mucho menos. Lejos, el filtro se come casi todo y se le devuelve fuerza
        const s = suave(.5, .88, q.pot), b = Math.cos(s * Math.PI / 2), a = Math.sin(s * Math.PI / 2), gf = cerca * 1.5 * frente * (.75 + .3 * q.pot) * ola(.5) * (1 + .6 * lejos), ga = cerca * 1.9 * detras * (.5 + .55 * q.pot) * ola(.7) * (1 + 1.1 * lejos), base = urls.propias ? 1 : F.tono, cf = Math.min(12000, f * (.6 + .75 * frente)), ca = Math.min(7000, f * (.4 + .5 * detras));
        for (const [que, g, k, v, w, c] of [['frente', gf, b, .64, .9, cf], ['frenteAlto', gf, a, .95, .9, cf], ['atras', ga, b, .64, .35, ca], ['atrasAlto', ga, a, .95, .35, ca]]) { pon(n[que].g.gain, g * k); pon(n[que].filtro.frequency, c); gira(que, (1 + (dop - 1) * (w > .5 ? 1 : .85)) * Math.pow(giro / v, w) * base); }
        gira('aire', (1 + (dop - 1) * .6) * (F.aire || 1));
      } else {
      pon(n.lejos.filtro.frequency, 420); pon(n.trueno.filtro.frequency, Math.min(1400, f)); pon(n.rugido.filtro.frequency, Math.min(7000, f * (.55 + .6 * detras))); pon(n.soplido.filtro.frequency, Math.min(12000, f * 1.4));
      pon(n.lejos.g.gain, cerca * chorro * (.75 + .5 * q.pot) * (.6 + .5 * detras) * (.7 + .8 * lejos) * ola(1)); pon(n.trueno.g.gain, cerca * chorro * (.45 + .9 * q.pot) * (.4 + .85 * detras) * (.9 + .25 * lejos) * ola(.9)); pon(n.rugido.g.gain, cerca * chorro * 1.3 * (.3 + q.pot) * detras * ola(.6)); pon(n.soplido.g.gain, cerca * chorro * 1.55 * (.45 + .45 * q.pot) * frente * ola(.5)); pon(n.silbo.gain, cerca * chorro * suave(3.5, .05, d) * .05 * (.4 + .7 * q.pot) * frente); pon(n.gs.gain, cerca * chorro * suave(.72, .95, q.pot) * .16 * frente * suave(4, .2, d) * (q.v < 130 ? 1 : .3)); pon(n.fs.frequency, Math.min(1800, f));
      for (const [k, v] of [['lejos', .5], ['trueno', .7], ['rugido', 1], ['soplido', 1], ['aire', .6]]) gira(k, (1 + (dop - 1) * v) * (.9 + .16 * q.pot) * (urls && urls.propias ? F.suyo || 1 : F.tono)); for (const [o, k] of n.o) o.frequency.setTargetAtTime((F.silbo || 20) * giro * k * dop, ya, .1); n.sierra.frequency.setTargetAtTime(F.eje * giro * dop, ya, .1);
      }
      if (n.h) { for (const [o, k] of n.h) o.frequency.setTargetAtTime(F.helice * (.8 + .2 * suave(.5, .9, q.pot)) * k * dop, ya, .1); pon(n.fh.frequency, Math.min(1500, f * .8)); pon(n.gh2.gain, cerca * (.2 + .22 * q.pot) * (1 - .35 * Math.abs(fr)) * ola(.5)); }          // un Trent 7000 da 2.683 vueltas por minuto y tiene 20 aspas
      // El rebote en el piso: cuánto más largo es su camino que el directo
      pon(n.rebote.delayTime, lim(2 * (ojo || 1.7) * Math.max(.002, q.y - cam.position.y + .004) / d / 340, .0004, .05), .05); pon(n.ge.gain, .22 + .5 * lejos);
      if (n.pan.pan) { const a = Math.atan2(q.x - cam.position.x, -(q.z - cam.position.z)) - yaw * RAD; pon(n.pan.pan, Math.sin(a) * .8 * suave(0, .12, d)); } } };
}
/* Cuál de los aviones sacados es el que vuelas, por el nombre que da el juego («Airbus A320 Neo Viva Aerobus (XA-VIJ)»). Primero el modelo;
   entre los del mismo modelo, la aerolínea. Si no hay ninguno de ese modelo da null */
function cual(l, titulo, icao) { const j = s => String(s || '').normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase().replace(/[^a-z0-9]/g, ''), t = j(titulo), o = j(icao), T = { a330: /a33|a339/, a320: /a32|a20n|a319|a21n|a318/, b738: /737|b73|b38m|b39m/, b788: /787|b78/, b748: /747|b74/, b77w: /777|b77/, at76: /atr|at7|at4/, e170: /e1[79]|embraer|erj/ }; let m = null, n = 0; for (const a of l) { const r = T[a.id.slice(0, 4)]; if (!r || !(r.test(t) || r.test(o))) continue; const e = j(a.aerolinea), p = 1 + (e && t.includes(e) ? 5 : 0); if (p > n) { n = p; m = a.id; } } return m; }
const mezcla = (a, b, t) => a + (b - a) * t;
const API = { FICHAS, ficha, PISTA, lugar, vuelos, llegada, salida, leer, PASO, luces, brillo, punto, prende, estela, sonido, enVivo, escena, nivel, ganancia, agudo, veloz, capa, duro, pesos, empuje, cual };
raiz.Spotting = API; if (typeof module !== 'undefined') module.exports = API;
})(typeof window !== 'undefined' ? window : globalThis);
