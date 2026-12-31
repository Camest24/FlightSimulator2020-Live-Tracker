/* luz.js — La luz del cielo a la hora de tu vuelo (vista de pasajero). Lógica pura: la pinta index.html.

   La ventana tiene que mostrar lo mismo que el simulador: por eso nada va «por la hora del reloj». El sol, la luna y las
   estrellas salen de la latitud, la longitud, la hora Zulu y la fecha del juego. Desde lo alto el horizonte queda más
   abajo, así que el sol se oculta después que en el suelo: `sobre` cuenta desde el horizonte que se ve. */
(function (raiz) {
'use strict';
const RAD = Math.PI / 180, lim = (x, a, b) => Math.max(a, Math.min(b, x)), suave = (a, b, x) => { x = lim((x - a) / (b - a), 0, 1); return x * x * (3 - 2 * x); }, sen = g => Math.sin(g * RAD), cose = g => Math.cos(g * RAD);

// A cuántos grados sobre el horizonte visible está cada momento del cielo.
// Antes `dia` llegaba recién a 16° y `tarde` iba a 4,5° con franja naranja al 100 %: en latitudes altas
// (Atlántico Norte en invierno el sol apenas sube a 12-16° al mediodía) la ventana seguía amaneciendo
// durante horas cuando en el simulador ya era pleno día.
const MOMENTOS = [['noche', -10.5], ['azul', -4.5], ['ocaso', -.5], ['tarde', 2.2], ['dia', 8]];
// Entre qué dos momentos va y cuánto: [de, a, 0 a 1]
function momento(sobre) {
  if (!(sobre > MOMENTOS[0][1])) return ['noche', 'noche', 0];
  for (let i = 1; i < MOMENTOS.length; i++) if (sobre <= MOMENTOS[i][1]) { const [a, x] = MOMENTOS[i - 1], [b, y] = MOMENTOS[i]; return [a, b, (sobre - x) / (y - x)]; }
  return ['dia', 'dia', 0];
}
const sobre = (el, baja) => el + (baja || 0) / RAD * .8;      // `baja`: cuánto cae el horizonte, en radianes. El aire tapa el último pedazo

// Días desde el año 2000, con la hora y la fecha del juego
const dias = (zulu, dia, anio) => Date.UTC(anio || new Date().getUTCFullYear(), 0, dia) / 864e5 - 10957.5 + zulu / 86400;
const sidereo = (d, lon) => ((280.46061837 + 360.98564736629 * d + lon) % 360 + 360) % 360;
// De lo que se ve (x este, y arriba, z sur) a las coordenadas fijas de las estrellas: las tres columnas de la matriz
function giro(d, lat, lon) {
  const t = sidereo(d, lon), a = cose(lat), b = sen(lat), c = cose(t), s = sen(t);
  return [-s, c, 0, a * c, a * s, b, b * c, b * s, -a];
}
const alCielo = (g, x, y, z) => ({ az: ((Math.atan2(x * g[0] + y * g[1] + z * g[2], -(x * g[6] + y * g[7] + z * g[8])) / RAD) % 360 + 360) % 360, el: Math.asin(lim(x * g[3] + y * g[4] + z * g[5], -1, 1)) / RAD });
// La luna de esa noche: dónde está y qué parte se ve prendida (0 nueva, 1 llena). Error de medio grado, más o menos
function luna(d, lat, lon) {
  const T = d / 36525, l = 218.32 + 481267.881 * T + 6.29 * sen(135 + 477198.87 * T) - 1.27 * sen(259.3 - 413335.36 * T) + .66 * sen(235.7 + 890534.22 * T) + .21 * sen(269.9 + 954397.74 * T) - .19 * sen(357.5 + 35999.05 * T) - .11 * sen(186.5 + 966404.03 * T);
  const b = 5.13 * sen(93.3 + 483202.02 * T) + .28 * sen(228.2 + 960400.89 * T) - .28 * sen(318.3 + 6003.15 * T) - .17 * sen(217.6 - 407332.21 * T), e = 23.439 - .0000004 * d;
  const g = 357.528 + .9856003 * d, ls = 280.46 + .9856474 * d + 1.915 * sen(g) + .02 * sen(2 * g);
  const x = cose(b) * cose(l), y0 = cose(b) * sen(l), z0 = sen(b), q = alCielo(giro(d, lat, lon), x, cose(e) * y0 - sen(e) * z0, sen(e) * y0 + cose(e) * z0);
  q.llena = (1 - cose(b) * cose(l - ls)) / 2; return q;
}
// Cuánto alumbra: media luna da mucho menos de la mitad que una llena, y recién salida casi nada
const claroDeLuna = q => (q ? Math.pow(q.llena, 2.2) * suave(-1, 22, q.el) : 0);

// Las estrellas que uno reconoce: ascensión recta (horas), declinación (grados), brillo (magnitud) y color (-1 azul, 1 naranja)
const ESTRELLAS = [[6.752, -16.72, -1.46, -.6], [6.399, -52.7, -.74, -.1], [14.66, -60.83, -.27, .3], [14.261, 19.18, -.05, .8], [18.616, 38.78, .03, -.5], [5.278, 46, .08, .3], [5.242, -8.2, .13, -.8], [7.655, 5.22, .34, 0], [1.629, -57.24, .46, -.8], [5.919, 7.41, .5, 1],
  [14.064, -60.37, .61, -.8], [19.846, 8.87, .76, -.2], [12.443, -63.1, .76, -.8], [4.599, 16.51, .86, .9], [16.49, -26.43, .96, 1], [13.42, -11.16, .97, -.8], [7.755, 28.03, 1.14, .5], [22.961, -29.62, 1.16, -.2], [20.69, 45.28, 1.25, -.4], [12.795, -59.69, 1.25, -.8],
  [10.139, 11.97, 1.39, -.6], [6.977, -28.97, 1.5, -.8], [7.577, 31.89, 1.58, -.3], [12.519, -57.11, 1.63, 1], [17.56, -37.1, 1.63, -.8], [5.419, 6.35, 1.64, -.8], [5.438, 28.61, 1.65, -.6], [9.22, -69.72, 1.69, -.2], [5.604, -1.2, 1.69, -.8], [22.137, -46.96, 1.74, -.6],
  [5.679, -1.94, 1.77, -.8], [12.9, 55.96, 1.77, -.3], [3.405, 49.86, 1.79, .1], [11.062, 61.75, 1.79, .5], [7.14, -26.39, 1.84, .2], [18.403, -34.38, 1.85, -.4], [13.792, 49.31, 1.86, -.7], [8.375, -59.51, 1.86, .7], [17.622, -43, 1.87, .1], [5.992, 44.95, 1.9, -.2],
  [16.811, -69.03, 1.92, .8], [6.629, 16.4, 1.93, -.2], [20.427, -56.74, 1.94, -.7], [2.53, 89.26, 1.98, .2], [6.378, -17.96, 1.98, -.8], [9.46, -8.66, 1.98, .8], [10.333, 19.84, 2.01, .6], [2.119, 23.46, 2, .6], [5.533, -.3, 2.23, -.8], [5.796, -9.67, 2.06, -.8], [11.031, 56.38, 2.37, -.2], [11.897, 53.69, 2.44, -.2], [12.257, 57.03, 3.3, 0], [13.399, 54.93, 2.04, -.1],
  [.139, 29.09, 2.06, -.4], [1.162, 35.62, 2.05, .9], [.675, 56.54, 2.23, .6], [.153, 59.15, 2.27, .2], [.945, 60.72, 2.47, -.6], [1.43, 60.24, 2.68, -.1], [1.907, 63.67, 3.38, -.6], [12.253, -58.75, 2.8, -.8], [16.005, -22.62, 2.32, -.7], [16.091, -19.81, 2.62, -.7], [15.981, -26.11, 2.89, -.7], [16.598, -28.22, 2.82, -.8], [16.836, -34.29, 2.29, .6], [17.708, -39.03, 2.41, -.8], [19.043, -29.88, 2.59, -.1], [18.35, -29.83, 2.7, .7], [3.791, 24.11, 2.87, -.6], [3.82, 24.05, 3.63, -.6], [3.748, 24.11, 3.7, -.6], [3.763, 24.37, 3.87, -.6], [20.37, 40.26, 2.2, .2], [19.512, 27.96, 3.1, .3], [20.77, 33.97, 2.46, .5], [19.75, 45.13, 2.87, -.4]];
const fija = ([ar, de]) => [cose(de) * cose(ar * 15), cose(de) * sen(ar * 15), sen(de)];

/* El ojo se acomoda a la luz: mirar un rato adentro deja la ventana encandilada al principio, el sol de frente oscurece
   la cabina y al salir de una nube todo llega de golpe. Se demora más en acostumbrarse a lo oscuro. Es tu ojo: va con
   el reloj de verdad aunque el juego vaya a x4.
   `s`: dia (0 a 1), fuera (0 miras adentro, 1 por la ventana), nube, sombra (0 a 1), sol (0 a 1, qué tan de frente), prendida
   (la luz de la cabina). Da por cuánto se multiplica lo de afuera, lo de adentro y las estrellas */
function ojo() {
  let a = null, oscuro = 0;
  return (dt, s) => {
    const ve = (1 - .55 * (1 - s.fuera)) * (1 - .3 * Math.max(s.nube, s.sombra)) + .75 * s.sol * s.fuera * (1 - s.nube); if (a === null) a = ve;
    a += (ve - a) * (1 - Math.exp(-dt / (ve > a ? .9 : 2.6)));
    oscuro = lim(oscuro + (s.dia < .1 && s.prendida < .3 ? dt / 35 : -dt / 2), 0, 1);
    return { fuera: 1 + (lim(1 + .55 * (1 - a), .74, 1.32) - 1) * s.dia, dentro: 1 + (lim(1 + .56 * (.45 - a), .55, 1.1) - 1) * s.dia + .12 * oscuro, estrellas: .85 + .5 * oscuro };
  };
}
// Un relámpago lejano: dos o tres destellos seguidos y un rato de calma. Por el reloj de verdad: a x4 no parpadea más
function rayos(azar) {
  azar = azar || Math.random; let sigue = null, l = [], rumbo = 0;
  return (t, hay) => { if (!hay) { sigue = null; l = []; return null; } if (sigue === null) sigue = t + 2 + azar() * 6;
    if (t >= sigue) { rumbo = azar() * 2 - 1; l = [0, .09 + azar() * .08, .25 + azar() * .2].slice(0, 1 + azar() * 3 | 0).map(q => [t + q, .45 + azar() * .55]); sigue = t + 4 + azar() * 14; }
    const f = l.reduce((m, [q, v]) => Math.max(m, t < q ? 0 : v * Math.exp(-(t - q) * 13)), 0); return f > .01 ? { fuerza: f, rumbo } : null; };
}
/* ¿Hay que rehacer la foto de la sombra del sol? Lo que hace sombra en la cabina está quieto (paredes, techo y sillas; la
   gente no hace), así que solo cambia si el sol entra por otro lado, si mueves tu persiana o si la foto se toma en otro
   sitio. Se rehacía 15 veces por segundo para pintar lo mismo: entre 5 y 16 % de la tarjeta gráfica. Una décima de grado
   son 5 milímetros a tres metros, menos de medio punto de la foto. `a`: con qué se hizo la última; `b`: cómo está ahora:
   {x, y, z} hacia el sol, `cz` el centro, `l` el tamaño y `persi` la altura de tu persiana */
const sombraVieja = (a, b) => !a || a.l !== b.l || Math.abs(a.persi - b.persi) > .002 || Math.abs(a.cz - b.cz) > .02 || Math.hypot(a.x - b.x, a.y - b.y, a.z - b.z) > .1 * RAD;
/* Qué parte de la pantalla ocupan las ventanas, de 0 a 1. Mirando hacia adentro se ablanda lo de afuera, y para eso se copia
   la pantalla entera en cada cuadro: si por las ventanas no se ve casi nada, es trabajo perdido. Se tiran seis rayos a cada
   ventana y se descuenta lo que tapan su marco (`hondo`: lo que se hunde en la pared), los espaldares y la gente. Contra la
   medida de verdad, en cinco aviones, cuenta de más (hasta el doble) y casi nunca de menos. `m`: la matriz de la cámara (por
   columnas, como las de three.js); `tv` y `th`: las tangentes de medio ángulo de visión, a lo alto y a lo ancho; `zs` dónde
   va cada ventana, `x` la pared, `y` el centro, `an` y `al` lo que mide. Las sillas son {x, z} y la gente {x, z, t: tamaño} */
function vidrio(m, tv, th, { zs, x, y, an, al, hondo = 0 }, sillas = [], gente = []) {
  const px = m[12], py = m[13], pz = m[14], cerca = q => Math.abs(q.z - pz) < 9, S = sillas.filter(cerca), G = gente.filter(cerca); let s = 0;
  const tapa = (dx, dy, dz) => {
    for (const q of S) { const k = (q.z + .29 - pz) / dz; if (k > .04 && k < 1 && Math.abs(px + dx * k - q.x) < .225 && py + dy * k < 1.2) return true; }
    const d = dx * dx + dy * dy + dz * dz, bola = (q, gy, r) => { const ax = q.x - px, ay = gy - py, az = q.z + .02 - pz, k = (ax * dx + ay * dy + az * dz) / d; return k > .05 && k < 1 && ax * ax + ay * ay + az * az - k * k * d < r * r; };
    for (const q of G) { const h = .5 + .655 * q.t; if (bola(q, h, .115) || bola(q, h - .2, .17) || bola(q, .8, .2)) return true; }
    return false; };
  for (const l of [-1, 1]) { const X = l * x - px, aX = Math.abs(X); for (const z0 of zs) { const dz = z0 - pz, a = an - hondo * Math.abs(dz) / aX, b = al - hondo * Math.abs(y - py) / aX; if (a <= 0 || b <= 0) continue;
    for (let i = 0; i < 6; i++) { const Y = y + ((i / 2 | 0) - 1) / 3 * b - py, Z = dz + (i % 2 - .5) / 2 * a, w = -(X * m[8] + Y * m[9] + Z * m[10]); if (w < .05) continue;
      if (Math.abs(X * m[0] + Y * m[1] + Z * m[2]) < w * th && Math.abs(X * m[4] + Y * m[5] + Z * m[6]) < w * tv && !tapa(X, Y, Z)) s += a * b / 6 * aX / (w * w * w) / (4 * tv * th); } } }
  return Math.min(1, s);
}
const API = { MOMENTOS, momento, sobre, dias, giro, alCielo, luna, claroDeLuna, ESTRELLAS, fija, ojo, rayos, sombraVieja, vidrio };
raiz.Luz = API; if (typeof module !== 'undefined') module.exports = API;
})(typeof window !== 'undefined' ? window : globalThis);
