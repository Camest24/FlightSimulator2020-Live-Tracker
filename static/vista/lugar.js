/* lugar.js — A qué suena el sitio donde estás parado viendo pasar el avión (solo la cámara en tierra).

   Al usuario lo que más le gusta es estar en un pueblo y oír pasar un avión alto. Para saber si es ciudad, pueblo o campo no se pide
   nada nuevo: salen de las mismas luces de noche de la NASA que pintan el resplandor del cielo. Medido: el centro de Medellín da 1,0 en
   uno y en cuatro kilómetros; El Retiro, 0,66 y 0,20; Jardín, 0,51 y 0,05; el campo de La Ceja, 0.

   El avión manda: el sitio suena sin graves (ahí vive el rumor de un avión alto) y se agacha cuando pasa. */
(function (raiz) {
'use strict';
const RAD = Math.PI / 180, lim = (v, a, b) => Math.max(a, Math.min(b, v)), suave = (a, b, x) => { x = lim((x - a) / (b - a), 0, 1); return x * x * (3 - 2 * x); };
// Cada grabación viene a un volumen distinto: con esto quedan parejas, y ya con lo que suena de más una ciudad que un monte
const VOZ = { ciudad: .5, 'ciudad-noche': .125, pueblo: 1.15, 'pueblo-noche': .17, campo: 1.9, 'campo-noche': .24 };

// De la luz a un kilómetro y a cuatro: cuánto hay de ciudad, de pueblo y de campo (suman 1)
function clase(uno, cuatro) { const gente = suave(.1, .5, uno), ciudad = gente * suave(.4, .92, cuatro); return { ciudad, pueblo: gente - ciudad, campo: 1 - gente }; }
// El volumen de cada grabación. Se reparte con la raíz: dos sonidos distintos a la mitad suman menos que uno entero
function mezcla(c, noche) { const r = {}, n = lim(noche, 0, 1); for (const k of ['ciudad', 'pueblo', 'campo']) { r[k] = Math.sqrt(c[k] * (1 - n)) * VOZ[k]; r[k + '-noche'] = Math.sqrt(c[k] * n) * VOZ[k + '-noche']; } return r; }
// La luz promedio a uno y a cuatro kilómetros. `trae(url)`: los puntos del cuadro, como los da Nocturno.leer
async function medir(lat, lon, trae) {
  const n = 256, r = lat * RAD, fx = (lon + 180) / 360 * n, fy = (1 - Math.asinh(Math.tan(r)) / Math.PI) / 2 * n, km = 40075 * Math.cos(r) / n / 256, m = 4 / km / 256, l = [], s = [0, 0, 0, 0]; let hay = false;
  for (let y = Math.floor(fy - m); y <= Math.floor(fy + m); y++) for (let x = Math.floor(fx - m); x <= Math.floor(fx + m); x++) l.push([x, y]);
  await Promise.all(l.map(async ([x, y]) => { const d = await trae('/api/noche/ciudad/8/' + ((x + n) % n) + '/' + y + '.png').catch(() => null); if (!d) return; hay = true;
    for (let j = 0; j < 256; j++) for (let i = 0; i < 256; i++) { const e = Math.hypot((x - fx) * 256 + i + .5, (y - fy) * 256 + j + .5) * km; if (e > 4) continue; const v = d[(j * 256 + i) * 4] / 255; s[2] += v; s[3]++; if (e < 1) { s[0] += v; s[1]++; } } }));
  return hay && s[1] ? [s[0] / s[1], s[2] / s[3]] : null;
}
/* Suena por `salida`. Solo se baja lo que hace falta ahí: en el campo de día, un archivo */
function crear(X, salida, base = '/static/vista/audio/') {
  const sube = X.createBiquadFilter(), todo = X.createGain(), l = {}; sube.type = 'highpass'; sube.frequency.value = 190; sube.Q.value = .6; todo.gain.value = 0; sube.connect(todo).connect(salida);
  // El final se funde con el comienzo, para que no haga «tac» al repetirse
  const soldar = b => { const F = Math.min(b.length >> 2, b.sampleRate * 2 | 0), N = b.length - F, o = X.createBuffer(b.numberOfChannels, N, b.sampleRate); for (let c = 0; c < b.numberOfChannels; c++) { const d = b.getChannelData(c), q = o.getChannelData(c); q.set(d.subarray(0, N)); for (let i = 0; i < F; i++) { const k = i / F * Math.PI / 2; q[i] = d[i] * Math.sin(k) + d[N + i] * Math.cos(k); } } return o; };
  const traer = k => { const g = X.createGain(); g.gain.value = 0; g.connect(sube); const e = l[k] = { g, s: null }; fetch(base + k + '.mp3').then(r => (r.ok ? r.arrayBuffer() : Promise.reject(new Error(r.status)))).then(a => new Promise((si, no) => X.decodeAudioData(a, si, no))).then(b => { const s = X.createBufferSource(); s.buffer = soldar(b); s.loop = true; s.connect(g); s.start(0, Math.random() * s.buffer.duration); e.s = s; }).catch(() => { setTimeout(() => { if (l[k] === e && !e.s) delete l[k]; }, 20000); }); };
  // `c`: la clase del sitio, o null si no se sabe. `avion`: de 0 a 1, cuánto se oye ahora
  return { l, paso(c, noche, avion) { const ya = X.currentTime; todo.gain.setTargetAtTime(c ? 1 - .62 * lim(avion, 0, 1) : 0, ya, avion > .5 ? .9 : 2.2); if (!c) return; const m = mezcla(c, noche); for (const k in m) { if (m[k] > .06 * VOZ[k] && !l[k]) traer(k); if (l[k]) l[k].g.gain.setTargetAtTime(m[k], ya, 1.5); } } };
}
const API = { clase, mezcla, medir, crear, VOZ };
raiz.Lugar = API; if (typeof module !== 'undefined') module.exports = API;
})(typeof window !== 'undefined' ? window : globalThis);
