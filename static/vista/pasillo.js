/* pasillo.js — La gente que sube y baja del avión, y por dónde se puede caminar (vista de pasajero). Lógica pura.

   El camino de cada quien se mide desde afuera: `r` son los metros que lleva desde la punta de la pasarela. Primero va
   derecho por la puerta hasta su pasillo, ahí dobla y sigue hasta su fila, sin pasar por encima del que tiene delante:
   de ahí sale la fila de siempre. `lado` va de 0 (sentado) a 1 (en el pasillo). La `z` crece hacia la cola y la `x`
   hacia la derecha; la puerta queda a la izquierda. */
(function (raiz) {
'use strict';
const PASO = 1.05, HUECO = .52, LADO_S = 1.5;       // metros por segundo, distancia entre dos personas y lo que tarda sentarse
const PACIENCIA = 5;                                // segundos que alguien espera a que te quites antes de pasar como pueda
const suave = (a, b, x) => { x = Math.max(0, Math.min(1, (x - a) / (b - a))); return x * x * (3 - 2 * x); };
/* `g`: {pasillos: [x], puertaZ, puertaX, afuera: largo de la pasarela, bano: {x, z}} */
function crear(g) {
  const l = [], cola = []; const yo = { l, cola, estorba: null };
  const esquina = q => (q.bano ? g.pasillos[q.pasillo] - g.bano.x : g.pasillos[q.pasillo] - g.puertaX + g.afuera), quiebre = q => (q.bano ? g.bano.z : g.puertaZ);
  const rDe = (q, z) => esquina(q) + z - quiebre(q);
  // Dónde está parado y para dónde mira (0: hacia adelante del avión, media vuelta: hacia la cola)
  yo.sitio = (q, r = q.r) => { const e = esquina(q), u = suave(-.4, .4, r - e); return { x: g.pasillos[q.pasillo] - Math.max(0, e - r), z: quiebre(q) + Math.max(0, r - e), gira: q.sube ? -Math.PI / 2 * (1 + u) : Math.PI / 2 * (1 - u), afuera: q.bano ? 0 : Math.max(0, g.afuera - r) }; };
  const juntos = (q, o) => q !== o && o.lado > .3 && !q.bano === !o.bano && (q.pasillo === o.pasillo || Math.max(q.r, o.r) < Math.min(esquina(q), esquina(o)));
  const libre = (q, r) => !l.some(o => juntos(q, o) && Math.abs(o.r - r) < HUECO);
  /* `q`: {id, silla: z de su fila, pasillo: cuál, sube}. Quien baja espera sentado a que le den paso. `guarda`: segundos
     que se demora en el pasillo subiendo su maleta (y tranca a los de atrás). `visitas`: filas donde se detiene quien
     limpia, `rato` segundos en cada una; después de la última se devuelve. `yo.meter(q, z)`: ya va a pie por ahí */
  // `saca`: al bajarse, los segundos que tarda en alcanzar su maleta, ya parado en el pasillo. `arrastra`: metros que
  // ocupa detrás la maleta de ruedas, para que el de atrás no la pise
  yo.meter = (q, z) => { if (z !== undefined || q.sube) q.saca = 0; q.hasta = rDe(q, q.silla); Object.assign(q, { r: z !== undefined ? rDe(q, z) : q.sube ? 0 : q.hasta, lado: q.sube || z !== undefined ? 1 : 0, anda: 0, paso: 0, alza: 0, espera: 0, vel: q.vel || 1 }); (q.sube && z === undefined ? cola : l).push(q); return q; };
  yo.quien = id => l.find(q => q.id === id) || cola.find(q => q.id === id) || null;
  // `k` acelera todo (el tiempo del simulador). Devuelve quiénes terminaron en este paso
  yo.paso = (dt, k = 1) => {
    const fin = [], real = Math.min(.1, dt); dt = real * k;
    for (let i = 0; i < cola.length; i++) if (libre(cola[i], 0)) l.push(cola.splice(i--, 1)[0]);
    // Primero el que va adelante, para que el de atrás ocupe el hueco que deja
    l.sort((a, b) => (a.sube && b.sube ? b.r - a.r : 0) || (a.sube ? 1 : 0) - (b.sube ? 1 : 0) || a.r - b.r);
    const andar = (q, meta) => { const s = q.sube ? 1 : -1, r = s > 0 ? Math.min(meta, q.r + PASO * q.vel * dt) : Math.max(meta, q.r - PASO * q.vel * dt);
      if (l.some(o => juntos(q, o) && !o.sube === !q.sube && (o.r - q.r) * s >= 0 && (o.r - r) * s < HUECO + (o.saca > 0 ? 0 : o.arrastra || 0))) return;
      // Cortesía: al que lleva rato esperando para salir de su fila, el de atrás le da paso
      if (s < 0 && q.r > g.pasillos[q.pasillo] - g.puertaX + g.afuera && l.some(o => o.cede && o !== q && o.pasillo === q.pasillo && q.r - o.r >= HUECO && r - o.r < HUECO)) return;
      if (yo.estorba && !q.mio && yo.estorba(q, yo.sitio(q, r)) && q.espera < PACIENCIA) { q.espera += real; return; } if (q.espera > 0 && !(yo.estorba && yo.estorba(q, yo.sitio(q, r)))) q.espera = 0;
      q.anda = r !== q.r ? 1 : 0; q.paso += Math.abs(r - q.r); q.r = r; };
    for (const q of l) { q.anda = 0;
      if (q.sube) { const meta = q.visitas && q.visitas.length ? rDe(q, q.visitas[0]) : q.hasta;
        if (q.r < meta) andar(q, meta);
        else if (q.visitas) { q.alza = 0; q.hace = (q.hace || 0) + dt; if (q.hace > q.rato) { q.hace = 0; q.visitas.shift(); if (!q.visitas.length) { q.visitas = null; q.sube = false; q.hasta = 0; } } }
        else if (q.guarda > 0) { q.total = q.total || q.guarda; q.guarda = Math.max(0, q.guarda - dt); q.alza = 1 - q.guarda / q.total; }
        else { q.lado = Math.max(0, q.lado - dt * (q.agil || 1) / LADO_S); if (q.lado === 0) fin.push(q); } }
      else if (q.lado < 1) { if (q.lado > .3 || libre(q, q.r) && !(q.tapado && (q.tras = (q.tras || 0) + real) < (q.mio ? 2 : 9 / k) && q.tapado())) q.lado = Math.min(1, q.lado + dt * (q.agil || 1) / LADO_S); else { q.quieto = (q.quieto || 0) + dt; q.cede = q.quieto > (q.mio ? 2 : 9) && !l.some(o => o !== q && o.cede && o.pasillo === q.pasillo && Math.abs(o.r - q.r) < 1.5); } if (q.lado > .3) q.cede = false; }
      else if (q.saca > 0) { q.total = q.total || q.saca; q.saca = Math.max(0, q.saca - dt); q.alza = q.saca / q.total; }
      else { andar(q, 0); if (q.r <= 0) fin.push(q); } }
    for (const q of fin) l.splice(l.indexOf(q), 1); return fin;
  };
  /* Quién sube primero: los de atrás, y en cada lado de la fila el de la ventana antes que el del pasillo, para que nadie
     tenga que atravesar a otro. Cada quien trae `silla` (z) y `x`. `revuelto(q)`: metros que se desordena, como en la vida real */
  yo.ordenar = revuelto => { const xp = q => g.pasillos[q.pasillo], grupo = q => Math.round(q.silla * 20) + '/' + q.pasillo + (q.x < xp(q) ? 'i' : 'd'); cola.sort((a, b) => b.silla - a.silla + revuelto(b) - revuelto(a)); const m = new Map(); cola.forEach((q, i) => { const k = grupo(q); (m.get(k) || m.set(k, []).get(k)).push(i); });
    for (const l_ of m.values()) { const gente = l_.map(i => cola[i]).sort((a, b) => Math.abs(b.x - xp(b)) - Math.abs(a.x - xp(a))); l_.forEach((i, n) => { cola[i] = gente[n]; }); } };
  yo.sacar = q => { for (const x of [l, cola]) { const i = x.indexOf(q); if (i >= 0) x.splice(i, 1); } };
  yo.vaciar = () => { l.length = cola.length = 0; };
  return yo;
}
/* Caminar libremente: `zonas()` da rectángulos [x0, x1, z0, z1] donde cabes parado. Contra una pared se resbala, y si
   vas derecho hacia un pasillo sin apuntarle bien, te acomoda en la boca */
function pies(zonas, bocas) {
  const cabe = (x, z) => zonas().some(q => x >= q[0] && x <= q[1] && z >= q[2] && z <= q[3]);
  const mover = (p, dx, dz) => { const n = Math.max(1, Math.ceil(Math.hypot(dx, dz) / .04)); dx /= n; dz /= n; let hizo = 0;
    for (let i = 0; i < n; i++) { let { x, z } = p; if (cabe(x + dx, z + dz)) { x += dx; z += dz; } else if (Math.abs(dz) >= Math.abs(dx) ? cabe(x, z + dz) : false) z += dz; else if (cabe(x + dx, z)) x += dx; else if (cabe(x, z + dz)) z += dz;
      else break; hizo += Math.hypot(x - p.x, z - p.z); p.x = x; p.z = z; }
    if (hizo < Math.abs(dz) * n * .3 && Math.abs(dz) > Math.abs(dx) * .8) { const b = bocas.reduce((a, q) => (Math.abs(q - p.x) < Math.abs(a - p.x) ? q : a), 99), s = Math.sign(b - p.x) * Math.min(Math.abs(b - p.x), Math.abs(dz) * n); if (Math.abs(b - p.x) < 1.5 && s && cabe(p.x + s, p.z)) { p.x += s; hizo += Math.abs(s); } }
    return hizo; };
  return { cabe, mover };
}
const API = { crear, pies, PASO, HUECO, PACIENCIA };
raiz.Pasillo = API; if (typeof module !== 'undefined') module.exports = API;
})(typeof window !== 'undefined' ? window : globalThis);
