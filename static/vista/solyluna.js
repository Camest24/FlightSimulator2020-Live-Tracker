/* solyluna.js — El sol, la luna y el aire de la cámara en tierra (tanda 2 del crucero realista).

   - El sol no lleva foto: a ojo y en cámara es un disco que quema, con un resplandor alrededor. Su color sale de cuánto aire atraviesa
     (Kasten y Young): blanco arriba, amarillo a 10°, naranja y achatado al tocar el horizonte.
   - La luna sí: `luna.webp` es el mapa de la NASA (CGI Moon Kit, cámara LROC) visto de frente. Va con el norte hacia el polo del cielo:
     cerca del ecuador sale acostada, como se ve de verdad en Colombia.
   - Arriba el sol se esconde después que abajo. A 37.000 pies el horizonte baja 3°, así que con el suelo ya a oscuras el avión y su
     estela siguen naranjas unos trece minutos. */
(function (raiz) {
'use strict';
const RAD = Math.PI / 180, lim = (v, a, b) => Math.max(a, Math.min(b, v)), suave = (a, b, x) => { x = lim((x - a) / (b - a), 0, 1); return x * x * (3 - 2 * x); }, mez = (a, b, t) => a + (b - a) * t;

// Cuántas veces más aire que mirando derecho arriba, y el color que le queda a la luz (el rojo siempre en 1)
const masa = el => { const e = Math.max(0, el); return Math.min(24, 1 / (Math.sin(e * RAD) + .50572 * Math.pow(e + 6.07995, -1.6364))); };
const tinte = (el, cuanto = 1) => { const m = masa(el) * cuanto; return [1, Math.exp(-.05 * m), Math.exp(-.15 * m)]; };
// Cómo se pinta el disco: qué tanto quema y cuánto lo achata el aire pegado al horizonte
const disco = el => ({ tinte: [1, tinte(el)[1], Math.exp(-.23 * masa(el))], fuerza: mez(1.5, 60, suave(3, 24, el)), dora: 1 - suave(4, 16, el), alto: mez(.8, 1, suave(-.5, 5, el)) });

/* El sol que le da a algo que va `km` por encima del suelo, con el sol a `el` grados para el que está abajo. El horizonte le baja
   acos(R / (R + km)) y el aire dobla la luz otro medio grado. `f`: cuánto le da todavía; `peso`: cuánto manda esto sobre la luz de abajo */
function arriba(el, km) { const e = el + Math.acos(6371 / (6371 + Math.max(0, km))) / RAD + .5; return { el: e, f: suave(-.3, 1.1, e), c: tinte(e, .8), peso: 1 - suave(4, 9, el) }; }

/* El brillo del sol en el fuselaje. Un tubo devuelve el sol hacia ti cuando la mitad del camino entre el sol y tú queda justo de lado a su
   eje: pasa una vez, dura unos segundos y se va. `s`: hacia el sol; `v`: hacia quien mira; `eje`: el del avión (todos de largo 1) */
function destello(s, v, eje) { const h = [s[0] + v[0], s[1] + v[1], s[2] + v[2]], l = Math.hypot(...h); if (l < .15) return 0; const a = Math.asin(lim((h[0] * eje[0] + h[1] * eje[1] + h[2] * eje[2]) / l, -1, 1)) / RAD; return Math.exp(-Math.pow(a / 2.2, 2)); }

/* La luz de cualquier momento, mezclando las paletas de dos horas vecinas. En vivo se pasaba de una a otra de golpe */
const PASOS = [[-9, 'noche'], [-5, 'azul'], [-1.2, 'ocaso'], [9, 'tarde'], [30, 'dia']];
function deHora(H, el) {
  let i = 0; while (i < PASOS.length - 2 && el > PASOS[i + 1][0]) i++; const [a, x] = PASOS[i], [b, y] = PASOS[i + 1], k = lim((el - a) / (b - a), 0, 1), A = H[x], B = H[y], r = {};
  for (const n of new Set([...Object.keys(A), ...Object.keys(B)])) { const p = A[n], q = B[n]; if (Array.isArray(p) && Array.isArray(q)) r[n] = p.map((v, j) => mez(v, q[j], k)); else if (typeof p === 'number' || typeof q === 'number') r[n] = mez(p || 0, q || 0, k); else r[n] = p === undefined ? q : p; }
  return r;
}

const SOL = `uniform vec3 tSol;uniform vec3 pSol;
 vec3 elSol(vec3 c,vec3 e){float s=dot(e,astro);if(noche>.5||s<.7)return c;vec3 o=e-astro;o.y/=pSol.y;float r=length(o),q=r/.00465,cl=(1.-.9*nubSom)*(1.-smoothstep(.2,.5,noche));
  // Bajito (fotos reales): el aire de alrededor se dora y queda más oscuro que el disco, que es crema por dentro, naranja abajo y con un borde de fuego
  c=mix(c,vec3(1.,.6,.3),pSol.z*cl*(.5*exp(-r*5.)+.3*exp(-r*22.)))+vec3(1.,.36,.07)*pSol.z*cl*.45*exp(-max(r-.0046,0.)*230.);
  c+=tSol*mix(max(pSol.x,13.),1.,pSol.z)*cl*(.05*exp(-r*r*7000.)+.011*exp(-r*34.)+.0028*exp(-r*8.));
  return mix(c,mix(tSol*pSol.x*(.5+.5*sqrt(max(0.,1.-q*q))),mix(vec3(2.3,.66,.2),vec3(3.2,2.,.95),smoothstep(-.95,.5,o.y/.00465)),pSol.z),smoothstep(1.,.86,q)*cl);}`;
/* El grano que esconde los escalones de color del cielo. El de antes era un dibujo que se repite y él mismo hacía anillos; este es al azar,
   distinto en cada color y repartido en triángulo, que es como no se nota */
const GRANO = 'vec3 g3=fract(gl_FragCoord.xyx*vec3(.1031,.103,.0973));g3+=dot(g3,g3.yzx+33.33);g3=fract((g3.xxy+g3.yzz)*g3.zyx)*2.-1.;g3=sign(g3)*(1.-sqrt(1.-abs(g3)));';
/* El aire de verdad, parado en el suelo. La neblina de la ventana está hecha para mirar hacia abajo desde un avión: desde el piso dejaba los
   montes de 15 km casi sin velo, verde oscuro. Estos son los números de Rayleigh, por km: se lleva poco rojo y mucho azul */
const AIRE = ['vec3(.0138,.0162,.0242)', 'vec3(.0075,.0155,.0335)'];
const aireDe = c => { if (!c.includes(AIRE[0])) throw new Error('cambió el aire de index.html'); return c.replace(AIRE[0], AIRE[1]); };

/* Para probar la luna sin esperar al mes: el próximo día, a partir de hoy, en que se ve esa fase, a una hora de la noche en que está
   alta. `luna(dia, zulu, anio)` da { llena, el, az } como Luz.luna */
function cuando(fase, luna, lon, hoy = new Date()) {
  const anio = hoy.getUTCFullYear(), d0 = Math.floor((Date.UTC(anio, hoy.getUTCMonth(), hoy.getUTCDate()) - Date.UTC(anio, 0, 0)) / 864e5), h = { Llena: 22, Creciente: 19.5, Menguante: 29 }[fase], zulu = (h - lon / 15) * 3600; let m = null, n = -1;
  for (let d = d0; d < d0 + 31; d++) { const a = luna(d, zulu, anio), b = luna(d + 1, zulu, anio), sube = b.llena > a.llena, v = a.el < 20 ? -1 : fase === 'Llena' ? a.llena : sube !== (fase === 'Creciente') ? -1 : 1 - Math.abs(a.llena - .45); if (v > n) { n = v; m = d; } } return m === null ? null : { dia: m, zulu, anio };
}

const API = { cuando,  masa, tinte, disco, arriba, destello, deHora, SOL, GRANO, aireDe };
raiz.SolyLuna = API; if (typeof module !== 'undefined') module.exports = API;
})(typeof window !== 'undefined' ? window : globalThis);
