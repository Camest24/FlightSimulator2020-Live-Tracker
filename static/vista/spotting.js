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

// Se vuela una vez a pasos de 1/20 s y queda la tabla: así el toque y la rotación salen de la física y no de una curva a ojo
const PASO = .05;
function volar(e, vivir, fin) { const l = []; for (let t = 0; t <= fin; t += PASO) { vivir(e, t, PASO); l.push({ ...e }); } return l; }
const leer = (l, t) => { if (t < 0 || t > (l.length - 2) * PASO) return null; const k = t / PASO, i = Math.floor(k), f = k - i, a = l[i], b = l[i + 1], r = {}; for (const n in a) r[n] = a[n] + (b[n] - a[n]) * f; return r; };

function llegada() {
  const e = { s: -9000, h: 9300 * Math.tan(3 * RAD), v: 72, vz: 0, cab: 3.2, ban: 0, tren: 0, flaps: .55, slats: 1, frenos: 0, ale: 0, toco: 0 };
  return volar(e, (e, t, d) => {
    e.tren = suave(4, 18, t); e.flaps = .55 + .45 * suave(16, 30, t);
    if (!e.toco) { const senda = -e.v * Math.tan(3 * RAD) + (((300 - e.s) * Math.tan(3 * RAD)) - e.h) * .25, pide = e.h < 13 ? -(.75 + e.h * .24) : senda; e.vz += (pide - e.vz) * Math.min(1, d * (e.h < 13 ? 2.2 : 3)); e.h += e.vz * d;
      e.cab += ((e.h < 15 ? 6.2 : 3.2 + Math.sin(t * .7) * .25) - e.cab) * d * (e.h < 15 ? .62 : 1.2); if (e.h < 15) e.v -= 1.1 * d; const al = suave(20, 120, e.h); e.ban = (Math.sin(t * .53) * 1.1 + Math.sin(t * 1.27) * .6) * al; e.ale = Math.cos(t * 1.27) * .18 * al;
      if (e.h <= 0) { e.h = 0; e.toco = t; } }
    else { const p = t - e.toco; e.h = 0; e.vz = 0; e.ban *= 1 - d * 3; e.ale *= 1 - d * 3; e.cab += (-.2 - e.cab) * d * (p < 1 ? .25 : .75); e.frenos = suave(.5, 1.6, p); e.v = Math.max(14, e.v - d * 2.3 * suave(1, 5, p)); }
    e.s += e.v * d; }, 172);
}
function salida() {
  const e = { s: 90, h: 0, v: 0, vz: 0, cab: -.2, ban: 0, tren: 1, flaps: .35, slats: 1, frenos: 0, ale: 0, toco: 0 };
  return volar(e, (e, t, d) => {
    if (e.h <= 0 && !e.toco) { if (t > 3) e.v += 1.95 * d * suave(3, 7, t); if (e.v > 75) e.cab += 2.7 * d; if (e.cab > 8.6) e.toco = t; }
    else { const p = t - e.toco; e.v += (e.v < 88 ? .9 : .12) * d; e.cab += (13.5 - e.cab) * d * .7; e.vz += (13.2 - e.vz) * d * .55; e.h += e.vz * d; e.tren = 1 - suave(4.5, 16, p); e.flaps = .35 * (1 - suave(45, 62, p)); e.slats = 1 - suave(60, 75, p); e.ban = Math.sin(t * .5) * .9 * suave(2, 8, p); e.ale = Math.cos(t * .9) * .12 * suave(2, 8, p); }
    e.s += e.v * d; }, 135);
}
const comun = (r, p) => { const [lat, lon] = lugar(r.s, 0, p); return { lat, lon, alt: p.alt + r.h / 1000, v: r.v, vz: r.vz, rumbo: rumboPista(p), cabeceo: r.cab, banqueo: r.ban, tren: r.tren, flaps: r.flaps, slats: r.slats, frenos: r.frenos, aleron: r.ale, suelo: r.h <= 0, potencia: 0 }; };
function vuelos() {
  const L = llegada(), S = salida(), toque = L.findIndex(e => e.toco), rota = S.findIndex(e => e.toco), C = 11.28, VC = 241;
  const viva = enVivo();
  return {
    Llegada: { en: (t, p) => { const r = leer(L, t); if (!r) return null; const a = comun(r, p); a.potencia = r.toco && t > toque * PASO + 2 ? .75 * (1 - suave(9, 13, t - toque * PASO)) + .1 : .42; return a; }, toque: toque * PASO,
      sitios: { Cabecera: [...lugar(-430, 75), 2.5], 'Junto a la pista': [...lugar(700, 190), 3], 'Bajo la final': [...lugar(-2600, -60), 2.5], 'De lejos': [...lugar(-3600, 2600), 4] } },
    Salida: { en: (t, p) => { const r = leer(S, t); if (!r) return null; const a = comun(r, p); a.potencia = suave(2, 7, t); return a; }, toque: rota * PASO,
      sitios: { Rotación: [...lugar(S[rota].s + 260, 200), 3], 'Fin de pista': [...lugar(3900, 110), 2.5], Arranque: [...lugar(330, -190), 3], 'De lejos': [...lugar(4600, 2200), 4] } },
    // Pasa por encima a 37.000 pies: 25 km antes ya es un punto con estela
    Crucero: { fov: 50, en: (t, p) => { if (t > 210) return null; const s = -25000 + VC * t, r = 28 * RAD, c = Math.cos(p.lat * RAD); return { lat: p.lat + s / 1000 * Math.cos(r) / KM, lon: p.lon + s / 1000 * Math.sin(r) / (KM * c), alt: C, v: VC, vz: 0, rumbo: 28, cabeceo: 2.4, banqueo: 0, tren: 0, flaps: 0, slats: 0, frenos: 0, aleron: 0, suelo: false, potencia: .7 }; },
      sitios: { Debajo: [...lugar(0, 300), 2.5], 'De lado': [...lugar(1500, 9000), 3] } },
    'En vivo': viva,
  };
}

// ---- Tu vuelo de verdad. Se pinta 0,7 s atrás, entre dos lecturas que ya llegaron: así no hay que adivinar
function enVivo() {
  const b = []; let pidiendo = false, prox = 0; const ATRAS = .7, yo = { sitios: {}, b };
  const pedir = () => { const ya = performance.now(); if (pidiendo || ya < prox || typeof fetch === 'undefined') return; pidiendo = true; prox = ya + 280; fetch('/api/ventanilla').then(r => r.json()).then(d => { if (d.hay && d.lat != null && (!b.length || d.t > b[b.length - 1].t)) { b.push({ ...d, aqui: performance.now() / 1000 }); if (b.length > 400) b.shift(); } }).catch(() => {}).then(() => { pidiendo = false; }); };
  const giro = (a, c, f) => a + ((((c - a + 540) % 360) + 360) % 360 - 180) * f;
  yo.en = (t, p) => { pedir(); if (b.length < 2) return null; const u = b[b.length - 1], q = u.t + Math.min(1.5, performance.now() / 1000 - u.aqui) - ATRAS + (yo.corre || 0); let i = b.length - 2; while (i > 0 && b[i].t > q) i--; const a = b[i], c = b[i + 1], f = lim((q - a.t) / Math.max(.01, c.t - a.t), 0, 1.6), m = n => (a[n] == null || c[n] == null ? c[n] || 0 : a[n] + (c[n] - a[n]) * f);
    const suelo = !!c.suelo, alt = m('alt') * .0003048 - .0045; return { lat: m('lat'), lon: m('lon'), alt: suelo ? p.alt : alt, v: m('gs') * .5144, vz: m('vs') * .00508, rumbo: giro(a.rumbo || 0, c.rumbo || 0, f), cabeceo: m('cabeceo'), banqueo: m('banqueo'), tren: c.tren == null ? (m('agl') < 2500 ? 1 : 0) : m('tren') / (c.tren > 1.5 ? 100 : 1), flaps: m('flaps') / (c.flaps > 1.5 ? 100 : 1), slats: m('flaps') > 0 ? 1 : 0, frenos: m('frenos') / (c.frenos > 1.5 ? 100 : 1), aleron: lim(m('aleron'), -1, 1), suelo, potencia: .6, luces: c.luces, sol: c.sol, cielo: c.aire && c.aire.cielo, precip: c.aire && c.aire.precip }; };
  // Un punto a `km` adelante del avión y `l` km a la derecha
  const adelante = (km, l) => () => { const a = b[b.length - 1]; if (!a) return null; const r = (a.rumbo || 0) * RAD, c = Math.cos(a.lat * RAD); return [a.lat + (km * Math.cos(r) - l * Math.sin(r)) / KM, a.lon + (km * Math.sin(r) + l * Math.cos(r)) / (KM * c), 3]; };
  yo.sitios = { '3 km adelante': adelante(3, .5), '8 km adelante': adelante(8, 1.2), Aquí: adelante(.3, .4) };
  return yo;
}

// ---- Las luces. `p` en metros del modelo; `g`: qué tan grande es su brillo
function luces(l) {
  const r = [], pon = (n, c, g, t, lado) => { if (l[n]) r.push({ p: l[n], c, g, t, lado }); };
  pon('NavigationRedPoint', [1, .1, .07], 13, 'nav', 1); pon('NavigationGreenPoint', [.12, 1, .38], 13, 'nav', -1); pon('NavigationTailLeft', [1, .96, .88], 11, 'cola', 0);
  for (const n of ['StrobeWingLeftOuterPoint', 'StrobeWingRightOuterPoint', 'StrobeTail']) pon(n, [.93, .97, 1], 42, 'estrobo', 0);
  pon('BeaconTop', [1, .12, .08], 26, 'baliza', 0); pon('BeaconBelly', [1, .12, .08], 26, 'baliza', 0);
  for (const n of ['LandingLeft', 'LandingRight']) pon(n, [1, .97, .9], 70, 'aterriza', 0);
  for (const n of ['Taxi_L', 'RunwayTurnOffLeft', 'RunwayTurnOffRight']) pon(n, [1, .95, .85], 34, 'rueda', 0);
  return r;
}
// `frente`: 1 si el avión viene derecho hacia ti, -1 si se va. Cada luz alumbra para donde alumbra la de verdad
function brillo(l, a, t, frente, km) {
  const L = a.luces, prendida = n => !L || L[n] === undefined ? true : !!L[n];
  if (l.t === 'nav') return prendida('nav') ? .5 * suave(-.45, -.1, frente) : 0;
  if (l.t === 'cola') return prendida('nav') ? .45 * suave(.3, -.1, frente) : 0;
  if (l.t === 'estrobo') { const f = t % 1.1; return prendida('strobe') && (f < .055 || (f > .16 && f < .215)) ? 1.5 : 0; }
  if (l.t === 'baliza') { const f = (t + .5) % 1.02; return prendida('beacon') && f < .11 ? 1.1 : 0; }
  const baja = a.alt < 5.2 && (a.v > 20 || l.t === 'rueda');
  if (l.t === 'aterriza') return baja && prendida('landing') ? .1 * suave(.1, .8, frente) + 2.4 * Math.pow(Math.max(0, frente), 40) : 0;
  return baja && a.tren > .6 && prendida('taxi') ? .08 * suave(.2, .8, frente) + 1.3 * Math.pow(Math.max(0, frente), 26) : 0;
}

// ---- La estela: dos hilos que se ensanchan y se desarman. Solo arriba, donde el aire está helado
function estela({ T, U, CIELO, afuera, mundo }) {
  const N = 110, g = new T.BufferGeometry(), P = new Float32Array(N * 4 * 3), D = new Float32Array(N * 4 * 3), I = []; for (let h = 0; h < 2; h++) for (let i = 0; i < N - 1; i++) { const a = h * N * 2 + i * 2; I.push(a, a + 1, a + 2, a + 2, a + 1, a + 3); }
  g.setAttribute('position', new T.BufferAttribute(P, 3)); g.setAttribute('q', new T.BufferAttribute(D, 3)); g.setIndex(I);
  const m = afuera(new T.ShaderMaterial({ transparent: true, depthWrite: false, side: T.DoubleSide, uniforms: Object.assign({}, U), vertexShader: 'attribute vec3 q;varying vec3 w,k;void main(){w=position;k=q;gl_Position=projectionMatrix*viewMatrix*vec4(position,1.);}', fragmentShader: CIELO + 'varying vec3 w,k;void main(){float e=k.y,l=abs(k.x),n=fb(vec2(k.z*9.,k.x*1.7+e*.02))*.6+fb(vec2(k.z*31.,k.x*3.))*.4;float a=smoothstep(1.,.15,l+(n-.5)*(.5+e*.012))*smoothstep(.12,.5,e)*(1.-smoothstep(20.,62.,e))*(.55+.5*n);vec3 v=w-cameraPosition;float L=length(v);vec3 c=cAmb*1.25+cSol*.78*(1.-noche);c=mix(c,cielo(v/L),.1);gl_FragColor=vec4(c,clamp(a*.92,0.,1.));}' }));
  const M = new T.Mesh(g, m); M.frustumCulled = false; M.renderOrder = 6; M.visible = false; mundo.add(M);
  const hist = []; let cada = 0; const a = new T.Vector3(), b = new T.Vector3(), c = new T.Vector3(), lado = new T.Vector3();
  return { malla: M, limpiar() { hist.length = 0; },
    // Los puntos salen del mismo vuelo, hacia atrás: no hay que esperar a que se forme
    paso(A, AV, cam, dt, t, vu, O) { M.visible = A.alt > 7.6; if (!M.visible) return; lado.set(1, 0, 0).applyQuaternion(AV.quaternion); a.set(0, 0, -1).applyQuaternion(AV.quaternion); const v = A.v / 1000, dur = 62;
      for (let h = 0; h < 2; h++) for (let i = 0; i < N; i++) { const e = Math.pow(i / (N - 1), 1.7) * dur, w = (1.5 + 3.2 * Math.sqrt(e) + e * .95) / 1000, k = (h * N * 2 + i * 2) * 3; b.copy(AV.position).addScaledVector(a, .009 + v * e).addScaledVector(lado, (h ? 1 : -1) * .0093); b.y -= .0015 + Math.min(.02, e * .0012); c.copy(b).sub(cam.position); const fino = c.length() * Math.tan(cam.fov * RAD / 2) * .0017; c.cross(a).normalize().multiplyScalar(Math.max(w, fino));
        P[k] = b.x - c.x; P[k + 1] = b.y - c.y; P[k + 2] = b.z - c.z; P[k + 3] = b.x + c.x; P[k + 4] = b.y + c.y; P[k + 5] = b.z + c.z; const z = (performance.now() / 1000 - e) * v; D[k] = -1; D[k + 1] = e; D[k + 2] = z; D[k + 3] = 1; D[k + 4] = e; D[k + 5] = z; }
      g.attributes.position.needsUpdate = g.attributes.q.needsUpdate = true; } };
}

/* ---- El sonido. Viaja a 340 m/s: lo que oyes salió del avión hace rato, así que de lejos el ruido viene de más atrás que el
   avión. Son cinco grabaciones del propio avión (las saca sacar_avion.py) que suben y bajan por separado: de frente manda el
   soplido con el silbido del motor, cuando ya pasó manda el rugido y de lejos solo queda el trueno, porque lo agudo se pierde en
   el camino. Lo que lo hacía sonar plano y ahora lleva:
   - el rebote en el piso: llega un pelo después que el sonido directo y al cambiar la distancia barre el tono (el «fiuuu» de un avión que pasa);
   - el aire, que nunca está quieto: de lejos el trueno va y viene;
   - el eco de las montañas, y el chirrido de las llantas al tocar. */
function sonido(urls) {
  let X = null, n = {}, prendido = false, listas = {}, toco = null, olas = [0, 0, 0], giro = 0;
  const filtro = (t, f, q) => { const b = X.createBiquadFilter(); b.type = t; b.frequency.value = f; b.Q.value = q || .5; return b; }, gana = v => { const g = X.createGain(); g.gain.value = v; return g; };
  const deRuido = seg => { const s = X.sampleRate, b = X.createBuffer(2, s * seg, s); for (let c = 0; c < 2; c++) { const d = b.getChannelData(c); let p = 0, q = 0; for (let i = 0; i < d.length; i++) { const r = Math.random() * 2 - 1; p = p * .985 + r * .11; q = q * .8 + r * .2; d[i] = (p * .8 + q * .5) * .3; } } return b; };
  const poner = (que, buf) => { const s = X.createBufferSource(); s.buffer = buf; s.loop = true; s.connect(n[que].filtro); s.start(0, Math.random() * buf.duration * .8); if (n[que].s) n[que].s.stop(); n[que].s = s; };
  const armar = () => { X = new (raiz.AudioContext || raiz.webkitAudioContext)();
    n.suma = gana(1); n.rebote = X.createDelay(.06); n.gr = gana(.5); n.medio = filtro('lowpass', 2200); n.pan = X.createStereoPanner ? X.createStereoPanner() : gana(1); n.tope = X.createDynamicsCompressor(); n.tope.threshold.value = -16; n.tope.ratio.value = 5; n.tope.attack.value = .02; n.tope.release.value = .5; n.fin = gana(1.02);
    n.suma.connect(n.pan); n.suma.connect(n.rebote).connect(n.medio).connect(n.gr).connect(n.pan); n.pan.connect(n.tope).connect(n.fin).connect(X.destination);
    // El eco: tres segundos de ruido grave que se apaga, con medio segundo de ida y vuelta al cerro
    { const s = X.sampleRate, b = X.createBuffer(2, s * 3.6, s); for (let c = 0; c < 2; c++) { const d = b.getChannelData(c); let p = 0; for (let i = s * .5 | 0; i < d.length; i++) { const t = i / s - .5; p = p * .93 + (Math.random() * 2 - 1) * .07; d[i] = p * Math.exp(-t * 1.5) * (1 + .8 * Math.sin(t * 9 + c)) * Math.min(1, t * 5); } } n.eco = X.createConvolver(); n.eco.buffer = b; n.ge = gana(.35); n.suma.connect(n.eco).connect(n.ge).connect(n.tope); }
    const falso = deRuido(5); for (const [que, f] of [['lejos', 300], ['trueno', 600], ['rugido', 5000], ['soplido', 7000], ['aire', 9000]]) { n[que] = { filtro: filtro('lowpass', f), g: gana(0) }; n[que].filtro.connect(n[que].g).connect(n.suma); poner(que, listas[que] || falso);
      if (urls && urls[que] && !listas[que]) fetch(urls[que]).then(r => (r.ok ? r.arrayBuffer() : Promise.reject(new Error(r.status)))).then(a => new Promise((si, no) => X.decodeAudioData(a, si, no))).then(b => { listas[que] = b; poner(que, b); }).catch(() => {}); }
    // El silbido del ventilador: la nota de las aspas y sus compañeras, apenas desafinadas entre los dos motores
    n.silbo = gana(0); n.silbo.connect(n.suma); n.o = [[1, .5], [1.007, .5], [.5, .22], [2.01, .16]].map(([k, v]) => { const o = X.createOscillator(), g = gana(v); o.type = 'sine'; o.connect(g).connect(n.silbo); o.start(); return [o, k]; });
    n.ruido = deRuido(2); };
  // El toque: un golpe grave y las llantas que chirrían un instante. Suena cuando el ruido llega a donde estás
  const tocar = fuerte => { const ya = X.currentTime; for (const [d, f, q, v, dura] of [[0, 90, .8, 1.5, .35], [0, 1500, 5, .8, .5], [.13, 1750, 6, .6, .45], [.05, 480, 1, .7, 1.1]]) { const s = X.createBufferSource(), b = filtro('bandpass', f, q), g = gana(0); s.buffer = n.ruido; s.connect(b).connect(g).connect(n.suma); g.gain.setValueAtTime(0, ya + d); g.gain.linearRampToValueAtTime(v * fuerte, ya + d + .025); g.gain.exponentialRampToValueAtTime(.0008, ya + d + dura); b.frequency.linearRampToValueAtTime(f * .8, ya + d + dura); s.start(ya + d, Math.random()); s.stop(ya + d + dura + .05); } };
  const cola = [];
  return { get cola() { return cola; }, get X() { return X; }, get n() { return n; }, get niveles() { return Object.fromEntries(['lejos', 'trueno', 'rugido', 'soplido', 'aire'].filter(k => n[k]).map(k => [k, +n[k].g.gain.value.toFixed(3)])); }, get cargadas() { return Object.keys(listas); }, prender() { if (!X) armar(); prendido = !prendido; X[prendido ? 'resume' : 'suspend'](); return prendido; },
    paso(t, A, p, cam, yaw, corre, ojo) { if (!corre || !prendido) return; if (cola.length && t < cola[cola.length - 1].t) cola.length = 0; cola.push({ t, x: p.x, y: p.y, z: p.z, r: A.rumbo, pot: A.potencia, v: A.v, suelo: A.suelo }); if (cola.length > 9000) cola.shift();
      let q = null, d = 0; for (let i = cola.length - 1; i >= 0; i--) { const c = cola[i]; d = Math.hypot(c.x - cam.position.x, c.y - cam.position.y, c.z - cam.position.z); if (t - c.t >= d / .34) { q = c; break; } } const ya = X.currentTime, pon = (a, v, k = .09) => a.setTargetAtTime(v, ya, k), todas = ['lejos', 'trueno', 'rugido', 'soplido', 'aire']; if (!q) { for (const k of todas) pon(n[k].g.gain, 0); pon(n.silbo.gain, 0); toco = null; return; } while (cola[0] !== q && cola.length > 2 && q.t - cola[0].t > 2) cola.shift();
      const dx = cam.position.x - q.x, dy = cam.position.y - q.y, dz = cam.position.z - q.z, fr = (dx * Math.sin(q.r * RAD) - dz * Math.cos(q.r * RAD)) / d, dop = lim(340 / (340 - q.v * fr), .6, 1.9), cerca = Math.min(1.25, Math.pow(.17 / Math.max(.05, d), .95)), detras = suave(.3, -.7, fr), frente = suave(-.35, .6, fr), lejos = suave(.25, 2.5, d);
      if (toco === false && q.suelo && q.v > 40) tocar(cerca * .9); toco = !!q.suelo;
      // El aire en medio: dos vaivenes lentos al azar, más fuertes cuanto más lejos
      for (let i = 0; i < 3; i++) olas[i] += ((Math.random() * 2 - 1) - olas[i]) * [.02, .05, .12][i]; const ola = k => Math.max(.25, 1 + (olas[0] * 5 + olas[1] * 2.5 + olas[2]) * k * mezcla(.16, .62, lejos));
      const aire = f => lim(f * Math.exp(-d / 1.25), 140, f); pon(n.lejos.filtro.frequency, 420); pon(n.trueno.filtro.frequency, aire(1400)); pon(n.rugido.filtro.frequency, aire(7000 * (.45 + .55 * detras))); pon(n.soplido.filtro.frequency, aire(11000)); pon(n.aire.filtro.frequency, aire(15000)); pon(n.medio.frequency, aire(3600));
      pon(n.lejos.g.gain, cerca * (.5 + .8 * q.pot) * (.55 + .6 * detras) * (.6 + .75 * lejos) * ola(1)); pon(n.trueno.g.gain, cerca * (.2 + 1.15 * q.pot) * (.35 + .95 * detras) * (.85 + .2 * lejos) * ola(.9)); pon(n.rugido.g.gain, cerca * 1.35 * (.16 + 1.1 * q.pot) * (.22 + .95 * detras) * ola(.6)); pon(n.soplido.g.gain, cerca * 1.5 * (.3 + .5 * q.pot) * (.3 + .8 * frente) * ola(.5)); pon(n.aire.g.gain, cerca * cerca * .34 * lim(q.v / 75, 0, 1.3) * ola(.4)); pon(n.silbo.gain, cerca * Math.exp(-d / .6) * .05 * (.35 + .75 * q.pot) * frente);
      for (const [k, v] of [['lejos', .5], ['trueno', .7], ['rugido', 1], ['soplido', 1], ['aire', .6]]) if (n[k].s) n[k].s.playbackRate.setTargetAtTime((1 + (dop - 1) * v) * (.9 + .16 * q.pot), ya, .1); for (const [o, k] of n.o) o.frequency.setTargetAtTime((900 + 1150 * q.pot) * k * dop, ya, .1);
      // El rebote en el piso: cuánto más largo es su camino que el directo
      pon(n.rebote.delayTime, lim(2 * (ojo || 1.7) * Math.max(.002, q.y - cam.position.y + .004) / d / 340, .0004, .05), .05); pon(n.ge.gain, .22 + .5 * lejos);
      if (n.pan.pan) { const a = Math.atan2(q.x - cam.position.x, -(q.z - cam.position.z)) - yaw * RAD; pon(n.pan.pan, Math.sin(a) * .8); } } };
}
const mezcla = (a, b, t) => a + (b - a) * t;
const API = { PISTA, lugar, vuelos, llegada, salida, leer, PASO, luces, brillo, estela, sonido, enVivo };
raiz.Spotting = API; if (typeof module !== 'undefined') module.exports = API;
})(typeof window !== 'undefined' ? window : globalThis);
