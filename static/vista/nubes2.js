/* nubes2.js — Las nubes de la vista con el vuelo real (y de prueba-terreno.html): todos los géneros, según el METAR (generos.js).

   Hay dos clases de nube. Las que tienen cuerpo (cúmulos, torres, cumulonimbos, estratocúmulos, jirones) van en imágenes:
   la lámina nubes.webp la hace tools/hornear_nubes.html (nubes 3D con volumen, una sola vez, en el PC) y la junta
   tools/hornear_nubes.py, que también imprime CAJA y SITIO. Son veintiuna nubes vistas desde −18°, 10° y 42°. Cada punto trae
   cuánta luz recibe con el sol a la derecha (R), a la izquierda (G) y a la espalda de quien mira (B): aquí se mezclan según
   dónde esté el sol, así que la misma imagen sirve a cualquier hora.
   Las que son una capa (estratos, nimbostratos, altostratos, cirros y su familia) van en mantos: un disco a esa altura con
   una textura que se fabrica una vez al abrir. Nada de esto hace cuentas de volumen en el iPad. */
(function (raiz) {
'use strict';
// Por nube y vista: qué parte del cuadro ocupa (−1 a 1) y dónde está en la lámina (0 a 1, desde arriba)
const CAJA = [-0.7005, -0.4635, 0.7292, 0.5964, -0.7031, -0.4297, 0.7292, 0.6927, -0.7031, -0.6172, 0.7292, 0.6536, -0.7865, -0.4948, 0.6224, 0.263, -0.7891, -0.4245, 0.6224, 0.3073, -0.7891, -0.4922, 0.6224, 0.4427, -0.6562, -0.474, 0.7188, 0.3359, -0.6562, -0.4635, 0.7188, 0.3099, -0.6562, -0.5182, 0.7188, 0.3255, -0.7057, -0.4531, 0.7734, 0.0573, -0.7057, -0.4635, 0.7734, 0.0729, -0.7057, -0.5599, 0.7734, 0.2786, -0.4531, -0.4505, 0.4792, 0.0729, -0.4531, -0.4193, 0.4766, 0.1068, -0.4531, -0.4792, 0.4792, 0.25, -0.6667, -0.4297, 0.6536, 0.0026, -0.6667, -0.4557, 0.6536, -0.0469, -0.6667, -0.4974, 0.6536, 0.0495, -0.6354, -0.5365, 0.6797, 0.6016, -0.6354, -0.4323, 0.6797, 0.5833, -0.6354, -0.5365, 0.6797, 0.5573, -0.6146, -0.4479, 0.9427, 0.8438, -0.6146, -0.4115, 0.9427, 0.7812, -0.6146, -0.4844, 0.9427, 0.9714, -0.9661, -0.4479, 0.7448, 0.7839, -0.9661, -0.4271, 0.7448, 0.8229, -0.9661, -0.4922, 0.7422, 1.0, -0.8906, -0.5781, 0.8333, 0.0911, -0.8906, -0.4974, 0.8333, -0.0156, -0.8906, -0.8021, 0.8333, 0.3203, -0.8516, -0.5833, 0.901, 0.0677, -0.8516, -0.5078, 0.901, -0.0625, -0.8516, -0.7344, 0.901, 0.3646, -0.6458, -0.4714, 0.6016, -0.0234, -0.6458, -0.4036, 0.6016, -0.0286, -0.6458, -0.4583, 0.6016, 0.0807, -0.8333, -0.5677, 0.8281, 0.0781, -0.8333, -0.4818, 0.8281, 0.0781, -0.8333, -0.7448, 0.8281, 0.3229, -0.7891, -0.5182, 0.6328, 0.6198, -0.7891, -0.4635, 0.6354, 0.7135, -0.7891, -0.5391, 0.6354, 0.651, -0.9167, -0.4688, 0.888, 0.5391, -0.9167, -0.4427, 0.888, 0.513, -0.9167, -0.5286, 0.888, 0.4583, -0.7422, -0.4896, 0.8125, 0.6224, -0.7396, -0.4427, 0.8125, 0.6667, -0.7396, -0.5104, 0.8125, 0.5755, -0.7031, -0.4609, 0.6745, 0.0677, -0.7031, -0.4375, 0.6745, 0.0911, -0.7031, -0.5625, 0.6745, 0.1693, -0.8646, -0.4531, 0.7943, 0.0312, -0.8672, -0.4271, 0.7943, 0.0052, -0.8672, -0.4948, 0.7943, 0.1615, -0.5339, -0.4844, 0.5729, 0.2708, -0.5339, -0.4531, 0.5729, 0.2083, -0.5339, -0.5104, 0.5729, 0.1615, -0.3646, -0.5052, 0.5417, -0.0755, -0.3646, -0.4089, 0.5417, 0.0417, -0.3646, -0.4062, 0.5417, 0.1849, -0.7135, -0.4505, 0.8411, 0.862, -0.7135, -0.4062, 0.8411, 0.8229, -0.7057, -0.4661, 0.8385, 0.9557];
const SITIO = [0.1875, 0.60815, 0.40186, 0.52856, 0.23877, 0.52759, 0.45361, 0.44336, 0.0, 0.44336, 0.21484, 0.34814, 0.375, 0.79834, 0.57031, 0.74585, 0.57031, 0.79663, 0.76611, 0.74585, 0.45605, 0.74438, 0.65186, 0.67944, 0.19434, 0.79907, 0.375, 0.74585, 0.76611, 0.79663, 0.94678, 0.74585, 0.65186, 0.73486, 0.83252, 0.67944, 0.0, 0.91675, 0.19434, 0.8833, 0.41211, 0.87842, 0.60645, 0.84326, 0.0, 0.80078, 0.19434, 0.74585, 0.72754, 0.94336, 0.82178, 0.91675, 0.82178, 0.94336, 0.91602, 0.91675, 0.31787, 0.88013, 0.41211, 0.84326, 0.11719, 0.97119, 0.26562, 0.94678, 0.26562, 0.96973, 0.41406, 0.94678, 0.30664, 0.91406, 0.45508, 0.8833, 0.0, 0.60962, 0.1875, 0.52856, 0.58936, 0.60083, 0.77686, 0.52856, 0.40186, 0.60645, 0.58936, 0.52856, 0.26807, 0.23999, 0.53662, 0.12866, 0.56299, 0.34473, 0.83154, 0.24194, 0.29492, 0.12549, 0.56348, 0.0, 0.0, 0.34814, 0.29492, 0.24194, 0.53662, 0.23657, 0.83154, 0.12866, 0.0, 0.12866, 0.29492, 0.0, 0.16016, 0.84229, 0.37354, 0.80078, 0.0918, 0.94653, 0.30518, 0.91675, 0.25049, 0.67896, 0.46387, 0.60962, 0.5791, 0.84106, 0.7959, 0.80078, 0.30518, 0.94434, 0.52197, 0.91675, 0.71436, 0.67773, 0.93115, 0.60962, 0.59766, 0.96777, 0.71484, 0.94678, 0.71484, 0.96436, 0.83203, 0.94678, 0.0, 0.97217, 0.11719, 0.94678, 0.0, 0.8833, 0.20557, 0.84326, 0.60645, 0.87793, 0.81201, 0.84326, 0.25049, 0.74561, 0.45605, 0.67944, 0.69238, 0.52661, 0.90039, 0.44336, 0.42334, 0.43433, 0.63184, 0.34814, 0.21484, 0.43506, 0.42334, 0.34814, 0.0, 0.67944, 0.25049, 0.60962, 0.0, 0.74585, 0.25049, 0.67944, 0.46387, 0.67798, 0.71436, 0.60962, 0.63184, 0.43359, 0.87109, 0.34814, 0.0, 0.52856, 0.23877, 0.44336, 0.45361, 0.52686, 0.69238, 0.44336, 0.45508, 0.91406, 0.61523, 0.8833, 0.61523, 0.91406, 0.77539, 0.8833, 0.0, 0.84326, 0.16016, 0.80078, 0.77539, 0.91333, 0.98047, 0.8833, 0.52197, 0.9436, 0.72754, 0.91675, 0.37354, 0.84131, 0.5791, 0.80078, 0.20557, 0.88159, 0.31787, 0.84326, 0.19434, 0.91675, 0.30664, 0.8833, 0.81201, 0.8772, 0.92432, 0.84326, 0.50586, 0.96851, 0.59766, 0.94678, 0.41406, 0.96948, 0.50586, 0.94678, 0.0, 0.94678, 0.0918, 0.91675, 0.0, 0.24194, 0.26807, 0.12866, 0.29492, 0.3479, 0.56299, 0.24194, 0.56348, 0.12256, 0.83008, 0.0];
const MAX = 4200, TIPOS = CAJA.length / 12;
const lim = (v, a, b) => Math.max(a, Math.min(b, v)), mez = (a, b, t) => a + (b - a) * t;
const azares = s => () => { s = s + 0x6D2B79F5 | 0; let t = Math.imul(s ^ s >>> 15, 1 | s); t = t + Math.imul(t ^ t >>> 7, 61 | t) ^ t; return ((t ^ t >>> 14) >>> 0) / 4294967296; };

/* Las que van en imágenes. t: de qué piezas de la lámina se arma el cuerpo; b: con cuáles se rellena; s: medio ancho en km, de la
   más chica a la más grande; v: km de lado del cielo que se repite alrededor del avión (las chicas de lejos ni se ven); n: cuántas
   si taparan todo; k: de cuántas piezas; vive: segundos que dura una; junta: en racimos y con claros, como en una tarde de sol */
const CUERPO = {
  humilis: { t: [11, 4, 18, 2, 17], b: [5, 11, 19, 16], s: [.5, 1.85], v: 62, n: 3400, k: [1, 3], vive: 1100, junta: 1 },
  mediocris: { t: [1, 2, 3, 14, 17, 18, 4], b: [2, 3, 4, 11, 16, 18, 5], s: [1.05, 4.3], v: 84, n: 2000, k: [2, 4], vive: 1700, junta: 1 },
  congestus: { t: [0, 6, 13, 14, 15, 1], b: [1, 2, 3, 4, 17, 18, 6, 13], s: [1.3, 4.5], v: 98, n: 640, k: [3, 6], vive: 2600, junta: 1 },
  fractus: { t: [5, 19, 16], b: [19, 5], s: [.25, 1], v: 60, n: 560, k: [1, 3], vive: 500 },
  sc: { t: [9, 10, 12, 17, 3], b: [9, 10, 12], s: [1.3, 3.5], v: 88, n: 1300, k: [1, 2], vive: 0 } };
// Las que van en mantos: el modo del dibujo. Un estratocúmulo cerrado lleva las dos cosas: el manto y los panes encima
const MANTO = { sc: 0, ac: 1, cc: 2, ci: 3, cs: 4, as: 5, st: 6, ns: 7, yunque: 8 };
// Cuánto sol se pierde por ir debajo
const TAPA = { sc: .72, st: .92, ns: 1, as: .7, cs: .12, cc: .05, yunque: .62, cb: 0 };

/* Cómo nace un cielo. Cada nube es un racimo de torres sobre la misma base (así crece un cúmulo: una burbuja de aire tibio tras otra),
   y cada torre sale de la lámina estirada, ladeada y deformada con su propio número (`se`), para que no haya dos iguales. Los tamaños
   siguen la ley de verdad: muchas chicas y pocas grandes. Con viento se forman en calles, a lo largo de él.
   `fase` y `vive`: en qué momento de su vida va y cuánto dura; nacen chatas, suben, se deshilachan y se apagan */
function sembrar(capa, semilla, vi, encima) {
  const l = [], az = azares(semilla), base = capa.base, de = lista => lista[az() * lista.length | 0], kt = vi ? vi.kt : 0, rumbo = ((vi && vi.de != null ? vi.de : 270) + 180) * Math.PI / 180, ux = Math.sin(rumbo), uz = -Math.cos(rumbo);
  const mete = o => l.push(Object.assign({ y: base, v: 112, giro: az() < .5 ? -1 : 1, q: 0, os: .15, se: az(), ax: mez(.82, 1.3, az()), ay: mez(.78, 1.22, az()), fase: .45, vive: 0 }, o));
  if (capa.g === 'cb') {                               // pocas y enormes, en anillo; si truena sobre la pista, una está casi encima
    const n = Math.round(mez(encima ? 7 : 4, 10, capa.cubre)), s = (capa.techo - base) / 1.22, a0 = az() * 6.283;
    for (let i = 0; i < n; i++) { const a = a0 + (i + az() * .6) / n * 6.283, r = encima ? i ? 21 + az() * 22 : 13 + az() * 4 : 27 + az() * 26, x = Math.cos(a) * r, z = Math.sin(a) * r, e = s * mez(.68, 1.05, az()), joven = i && az() < .3;
      mete({ x, z, s: e * (joven ? .72 : 1), t: joven ? 15 : [7, 8, 20][i % 3], v: 116, os: .75, ax: joven ? 1 : mez(1.25, 1.75, az()), ay: 1, nudo: !joven });
      // Al pie le crecen torres más chicas, unas pegadas y otras sueltas; y si llueve, la cortina de agua va hasta el suelo
      for (let j = 0, m = 5 + az() * 5; j < m; j++) { const b = az() * 6.283, d = e * mez(.3, .95, az()); mete({ x: x + Math.cos(b) * d, z: z + Math.sin(b) * d, y: base + az() * .1, s: mez(1, 3, az() * az()), t: de([0, 6, 1, 2, 13, 14, 15, 3]), v: 116, os: .6 }); }
      if (capa.lluvia) mete({ x, z, y: base + .3, s: e * .36, t: -1, v: 116, giro: 1, os: capa.lluvia, ax: 1, ay: 1 }); }
    return l;
  }
  const C = CUERPO[capa.g]; if (!C) return l; const V = C.v, n = Math.round(C.n * capa.cubre), calle = 1 + Math.min(2.4, Math.max(0, kt - 6) / 7), focos = Array.from({ length: 26 }, () => [az() * V, az() * V, (3 + az() * 11) * V / 112]), lado = Math.ceil(Math.sqrt(n));
  const os = capa.g === 'congestus' ? .72 : capa.g === 'fractus' ? .55 : capa.g === 'sc' && capa.cubre > .6 ? .85 : capa.g === 'mediocris' ? .26 : .22, [s0, s1] = C.s, ley = 1 - Math.pow(s0 / s1, 1.2);
  for (let i = 0; i < n; i++) { let x, z, centro = 0;
    if (C.junta && az() > .34 + .45 * capa.cubre) { const f = de(focos), a = az() * 6.283, r = Math.sqrt(-2 * Math.log(1 - az() * .98)) * f[2] * .8, p = Math.cos(a) * r * calle, w = Math.sin(a) * r / Math.sqrt(calle); x = f[0] + ux * p - uz * w; z = f[1] + uz * p + ux * w; centro = Math.max(0, 1 - r / f[2]); }
    else { x = (i % lado + az()) / lado * V; z = ((i / lado | 0) + az()) / lado * V; }
    // En el medio de los racimos, las más grandes
    const s = s0 * Math.pow(1 - lim(az() * .82 + centro * .3, 0, .995) * ley, -1 / 1.2), gorda = (s - s0) / (s1 - s0), k = Math.round(mez(C.k[0], C.k[1], lim(gorda * 1.3 + az() * .35, 0, 1))), q = az(), fase = az(), vive = C.vive * mez(.7, 1.5, az()) * (1 + gorda), y = base + az() * .08 * Math.min(1, s), plana = capa.g === 'sc' ? capa.cubre >= .8 && capa.cubre < .97 ? Math.max(.16, .25 / s) : .6 : mez(.72, 1.2, az());          // el estratocúmulo es chato: alto como un cúmulo tapaba al avión que ya iba por encima
    for (let j = 0; j < k; j++) { const a = az() * 6.283, d = j ? s * mez(.35, .95, az()) : 0; mete({ x: x + Math.cos(a) * d * 1.15, z: z + Math.sin(a) * d * .8, y, s: j ? s * mez(.3, .68, az()) : s * (k > 1 ? .82 : 1), t: de(j ? C.b : C.t), v: V, q, os, ay: plana * mez(.85, 1.15, az()), fase: (fase + (j ? (az() - .5) * .16 : 0) + 1) % 1, vive }); }
    if (capa.lluvia && capa.g === 'congestus' && gorda > .12 && az() < .4) mete({ x, z, y: base + .1, s: s * .4, t: -1, v: V, giro: 1, os: capa.lluvia, ax: 1, ay: 1 }); }
  // Los lomos de un manto cerrado: montículos chicos cerca del avión, que solo se ven desde arriba (os .97)
  if (capa.g === 'sc' && capa.cubre >= .8) for (let i = 0; i < 961; i++) mete({ x: (i % 31 + az()) / 31 * 34, z: ((i / 31 | 0) + az()) / 31 * 34, y: (capa.lomo ? capa.lomo - .05 : base + (capa.cubre < .97 ? .05 : .3)) + az() * .08, s: mez(.55, capa.cubre < .97 ? 1.3 : 1.9, az() * az()), t: de([9, 10, 12, 17, 3, 2, 18]), v: 34, os: .97, ay: capa.cubre < .97 ? mez(.18, .32, az()) : mez(.6, 1, az()) });
  return l;
}

/* La textura de las nubes de hielo y las aborregadas, sin costuras. Los cirros se hacen como en la vida real: de una cabecita (R)
   cae hielo, y como abajo sopla menos, el rastro se estira y se dobla en coma. Por cada punto se camina el rastro al revés y se suma
   el hielo que le llega. G: fibras finas. B: ondas menudas de cirrocúmulo. A: panes de altocúmulo */
const ALTAS = `precision highp float;varying vec2 u;
 float az(vec2 p){vec3 q=fract(vec3(p.xyx)*.1031);q+=dot(q,q.yzx+33.33);return fract((q.x+q.y)*q.z);}
 vec2 az2(vec2 p){vec3 q=fract(vec3(p.xyx)*vec3(.1031,.1030,.0973));q+=dot(q,q.yzx+33.33);return fract((q.xx+q.yz)*q.zy);}
 float va(vec2 p,vec2 P){vec2 i=floor(p),f=fract(p);f=f*f*(3.-2.*f);return mix(mix(az(mod(i,P)),az(mod(i+vec2(1,0),P)),f.x),mix(az(mod(i+vec2(0,1),P)),az(mod(i+1.,P)),f.x),f.y);}
 float wo(vec2 p,vec2 P){vec2 i=floor(p),f=fract(p);float m=9.;for(int y=-1;y<2;y++)for(int x=-1;x<2;x++){vec2 g=vec2(x,y),q=g+az2(mod(i+g,P))-f;m=min(m,dot(q,q));}return 1.-min(1.,sqrt(m));}
 float fv(vec2 p,vec2 P){return va(p,P)*.5+va(p*2.,P*2.)*.25+va(p*4.,P*4.)*.15+va(p*8.,P*8.)*.1;}
 void main(){float cu=va(u*4.+3.,vec2(4.))-.5,ci=0.,fi=0.,pe=0.;
  for(int i=0;i<64;i++){float s=(float(i)+.5)/64.,w=pow(1.-s,1.4);vec2 q=u-vec2(.34*s,.05*(1.-exp(-s*6.))+cu*.16*s*s);
   float gr=smoothstep(.45,.68,fv(q*vec2(6.,9.)+7.,vec2(6.,9.)));ci+=w*gr*smoothstep(.6,.95,va(q*vec2(64.,150.),vec2(64.,150.))*.7+va(q*vec2(120.,310.)+5.,vec2(120.,310.))*.4);
   vec2 q2=u-vec2(.2*s,cu*.05*s);fi+=w*(va(q2*vec2(30.,170.)+2.,vec2(30.,170.))*.6+va(q2*vec2(60.,390.)+8.,vec2(60.,390.))*.4);pe+=w;}
  ci=1.-exp(-ci/pe*9.);fi=smoothstep(.36,.64,fi/pe);
  vec2 k=u+(vec2(fv(u*5.,vec2(5.)),fv(u*5.+3.,vec2(5.)))-.5)*.06;
  float on=.5+.5*sin(6.28318*(k.x*31.+k.y*12.)),cc=wo(k*vec2(76.,88.),vec2(76.,88.))*.7+on*.22+(fv(u*9.,vec2(9.))-.5)*.35;
  float an=.5+.5*sin(6.28318*(k.x*7.-k.y*13.)),ac=wo(k*vec2(40.,46.),vec2(40.,46.))*.66+wo(k*97.,vec2(97.))*.2+an*.1+(fv(u*6.+4.,vec2(6.))-.5)*.4;
  gl_FragColor=clamp(vec4(ci,fi,cc,ac),0.,1.);}`;
// La textura de los mantos, sin costuras: panes de estratocúmulo (R), borreguitos (G), pelos de cirro (B) y ondas suaves (A)
const TELA = `precision highp float;varying vec2 u;
 float az(vec2 p){vec3 q=fract(vec3(p.xyx)*.1031);q+=dot(q,q.yzx+33.33);return fract((q.x+q.y)*q.z);}
 vec2 az2(vec2 p){vec3 q=fract(vec3(p.xyx)*vec3(.1031,.1030,.0973));q+=dot(q,q.yzx+33.33);return fract((q.xx+q.yz)*q.zy);}
 float va(vec2 p,vec2 P){vec2 i=floor(p),f=fract(p);f=f*f*(3.-2.*f);return mix(mix(az(mod(i,P)),az(mod(i+vec2(1,0),P)),f.x),mix(az(mod(i+vec2(0,1),P)),az(mod(i+1.,P)),f.x),f.y);}
 float wo(vec2 p,vec2 P){vec2 i=floor(p),f=fract(p);float m=9.;for(int y=-1;y<2;y++)for(int x=-1;x<2;x++){vec2 g=vec2(x,y),q=g+az2(mod(i+g,P))-f;m=min(m,dot(q,q));}return 1.-min(1.,sqrt(m));}
 float fv(vec2 p,vec2 P){return va(p,P)*.5+va(p*2.,P*2.)*.25+va(p*4.,P*4.)*.15+va(p*8.,P*8.)*.1;}
 void main(){vec2 q=u+(vec2(fv(u*6.,vec2(6.)),fv(u*6.+3.,vec2(6.)))-.5)*.07;
  float sc=wo(q*9.,vec2(9.))*.46+wo(q*19.,vec2(19.))*.26+wo(q*40.,vec2(40.))*.15+wo(q*83.,vec2(83.))*.08+(fv(u*5.,vec2(5.))-.5)*.5;
  float ac=smoothstep(.3,.85,wo(q*26.,vec2(26.))*.8+wo(q*61.,vec2(61.))*.25)*smoothstep(.3,.6,fv(u*4.+9.,vec2(4.)));
  // Los cirros son hielo que cae y el viento estira: pelos largos que nacen de una punta más densa
  vec2 c=vec2(u.x,u.y+(fv(u*vec2(3.,4.),vec2(3.,4.))-.5)*.32);float pe=fv(c*vec2(5.,46.),vec2(5.,46.))*.62+fv(c*vec2(11.,120.),vec2(11.,120.))*.38,ma=fv(u*vec2(4.,7.)+5.,vec2(4.,7.));float ci=smoothstep(.36,.8,pe)*smoothstep(.4,.66,ma);
  gl_FragColor=vec4(clamp(sc,0.,1.),ac,ci,fv(u*7.,vec2(7.)));}`;

function crear({ T, U, CIELO, afuera, mundo, render, url }) {
  let N = [], capas = []; const grupo = new T.Group(); mundo.add(grupo);
  // ---- Las que van en imágenes
  const q = new T.PlaneGeometry(1, 1), g = new T.InstancedBufferGeometry(); g.index = q.index; g.setAttribute('position', q.attributes.position); g.setAttribute('uv', q.attributes.uv);
  const A = new T.InstancedBufferAttribute(new Float32Array(MAX * 4), 4), B = new T.InstancedBufferAttribute(new Float32Array(MAX * 4), 4); A.setUsage(T.DynamicDrawUsage); B.setUsage(T.DynamicDrawUsage); const E = new T.InstancedBufferAttribute(new Float32Array(MAX * 4), 4); E.setUsage(T.DynamicDrawUsage); g.setAttribute('a', A); g.setAttribute('b', B); g.setAttribute('e', E); g.instanceCount = 0;
  const cuatro = l => Array.from({ length: l.length / 4 }, (_, i) => new T.Vector4(...l.slice(i * 4, i * 4 + 4)));
  const tx = new T.TextureLoader().load(url || 'nubes.webp', () => { yo.lista = true; }); tx.flipY = false; tx.minFilter = T.LinearMipmapLinearFilter; tx.anisotropy = 2;
  const lleva = Array.from({ length: 6 }, () => new T.Vector2());          // cuánto ha corrido cada capa desde la última vez que se ordenaron
  // tv: el reloj de las nubes (corre con el viento, no con el video); ladea: hacia dónde se inclinan; chispa: el relámpago (dónde,
  // qué tan fuerte y a cuántos km alumbra por dentro); nudo: la tormenta de la que sale el yunque
  const tv = { value: 0 }, ladea = { value: new T.Vector2() }, chispa = { value: new T.Vector4(0, 0, 0, 9) }, cuerpo = { value: 0 }, fuerza = { value: 1 }, nudo = { value: new T.Vector2() };
  // En qué momento de su vida va: g crece, de se deshace, er cuánto le falta (0 a 1), esc cómo se estira
  const VIDA = `attribute vec4 a,b,e;uniform float tv;uniform vec2 lleva[6];float gi,er;vec2 esc;
     void vida(){gi=sign(b.y);float T=abs(b.y),f=T>1.5?fract(tv/T+e.w):.45,g=smoothstep(0.,.32,f),de=smoothstep(.6,1.,f);er=max(1.-smoothstep(0.,.14,f),de);esc=vec2(e.y*mix(.62,1.,g),e.z*mix(.42,1.,g)*mix(1.,.72,de));}`;
  const SOMBRA = 'vec3 som=mix(cAlto,cOp,.8);som=mix(som,vec3(dot(som,vec3(.333))),.35)*.66+cAmb*.12;';
  const m = afuera(new T.ShaderMaterial({ transparent: true, depthWrite: false, uniforms: Object.assign({ lamina: { value: tx }, caja: { value: cuatro(CAJA) }, sitio: { value: cuatro(SITIO) }, lleva: { value: lleva }, tv, ladea, chispa, fuerza }, U),
    // Cada nube le da la cara a la cámara (no a la pantalla: si no, girarían al inclinar la cabeza). Según desde qué altura se
    // mira, se mezclan las dos vistas más cercanas; el rectángulo cubre las dos cajas. b.x < 0: es una cortina de lluvia
    vertexShader: VIDA + `uniform float piso,t,fuerza;uniform vec2 ladea;uniform vec4 caja[${TIPOS * 3}],sitio[${TIPOS * 3}];varying vec2 p1,ej;varying vec3 w;varying vec4 z;varying float k,cerca,os,agua,ve;varying vec4 c1,c2,s1,s2;
     void main(){vida();float ca=floor(b.w*.5);os=b.w-ca*2.;vec2 lv=lleva[int(ca+.5)];agua=step(b.x,-.5);vec3 o=vec3(a.x+lv.x,a.y+.42*a.w*(1.-agua),a.z+lv.y);vec2 q=o.xz-cameraPosition.xz;float cu=dot(q,q)/12742.;o.y-=cu;vec3 D=o-cameraPosition;float L=length(D);D/=L;vec3 R=normalize(vec3(-D.z,0.,D.x)),V=cross(R,D);ej=R.xz*gi;ve=b.z*fuerza;z=vec4(e.x,er,os>.96?smoothstep(a.y-.3,a.y+.02,cameraPosition.y):smoothstep(a.y-.05,a.y+min(.45*a.w,1.2),cameraPosition.y),step(4.,a.w));
      if(agua>.5){p1=uv;w=vec3(o.x,0.,o.z)+R*(uv.x-.5)*2.*a.w;w.y=mix(piso-cu-.2,a.y-cu,uv.y);w.xz-=vec2(.1,.04)*(1.-uv.y)*(a.y-piso)*2.;k=0.;c1=c2=s1=s2=vec4(0.);cerca=smoothstep(1.,3.,L/a.w);}
      else{float e1=degrees(asin(clamp(-D.y,-1.,1.))),v=e1<10.?0.:1.;k=v<.5?clamp((e1+18.)/28.,0.,1.):clamp((e1-10.)/32.,0.,1.);int i=int(b.x*3.+v+.5);c1=caja[i];c2=caja[i+1];s1=sitio[i];s2=sitio[i+1];
       // El rectángulo va holgado: adentro la forma se deforma. Se estira desde la base y arriba el viento la ladea
       p1=mix(min(c1.xy,c2.xy)-.1,max(c1.zw,c2.zw)+.1,uv);float ar=clamp(-D.y,0.,1.),pl=ar/(ar+.5*sqrt(1.-ar*ar)),al=(p1.y+.42)*mix(min(esc.y,esc.x*1.2),esc.x*.92,pl);          // desde arriba se le ve el ancho, no lo alta que es: las chatas salían como agujas y las altas, chorreando
       if(os>.96)ve*=1.-smoothstep(.4,.65,ar);          // los lomos del manto solo se notan de refilón: de frente ya tiene su propio relieve
       w=o+(R*(p1.x*gi*esc.x+dot(ladea,R.xz)*max(al,0.))+V*(al-.42))*a.w*1.08;cerca=smoothstep(.3,.9,L/a.w);}
      gl_Position=projectionMatrix*viewMatrix*vec4(w,1.);}`,
    fragmentShader: CIELO + `uniform sampler2D lamina;uniform float tv;uniform vec4 chispa;varying vec2 p1,ej;varying vec3 w;varying vec4 z;varying float k,cerca,os,agua,ve;varying vec4 c1,c2,s1,s2;
     vec4 saca(vec2 p,vec4 c,vec4 s){vec2 f=(p-c.xy)/(c.zw-c.xy);vec4 r=texture2D(lamina,mix(s.xy,s.zw,f));vec2 d=step(vec2(0.),f)*step(f,vec2(1.));r.a*=d.x*d.y;return r;}
     void main(){vec3 v=w-cameraPosition;float L=length(v);vec3 d=v/L;${SOMBRA}vec2 lr=w.xz-chispa.xy;float ra=chispa.z*exp(-dot(lr,lr)/(chispa.w*chispa.w));
      if(agua>.5){float f=fb(vec2(p1.x*7.+ej.x*3.,p1.y*.9+t*.25))*.6+fb(vec2(p1.x*21.,p1.y*1.7+t*.5+5.))*.4,a=smoothstep(.0,.28,p1.x)*smoothstep(1.,.72,p1.x)*smoothstep(1.,.86,p1.y)*mix(.5,1.,smoothstep(.25,.7,f))*(.6+.35*p1.y)*mix(.6,1.,os)*cerca*ve;if(a<.01)discard;
       gl_FragColor=vec4(niebla(mix(som*.72,cSol*.25,.12)*(1.-.8*noche)+vec3(.3,.34,.42)*ra*.5,d,L,w.y),a);return;}
      // Cada una con su forma: un ruido grande la tuerce entera (la base casi no: es plana) y uno chico le hierve los bordes
      vec2 se=vec2(z.x*31.,z.x*57.+9.);float firme=smoothstep(-.5,.4,p1.y);          // (franja ancha: en una angosta la base se estiraba hacia abajo, como chorreando)
      // (con senos y no con el ruido: sus puntas finas la peinaban como pelo)
      vec2 hi=p1+.085*vec2(sin(p1.y*2.9+se.x)+.55*sin(p1.x*4.3+se.y)+.16*sin(p1.y*8.3+se.y),sin(p1.x*2.6+se.y*1.3)+.5*sin(p1.y*4.1+se.x*1.7)+.16*sin(p1.x*7.7+se.x))*vec2(mix(.4,1.,firme),firme)+(vec2(fb(p1*3.+vec2(tv*.009,ej.x)+se),fb(p1*3.+vec2(ej.y+4.,-tv*.0073)+se))-.5)*.04;          // ruido ancho y suave: el apretado corría los puntos más de lo que hay entre ellos y salían hilos
      vec4 m1=saca(hi,c1,s1),m2=saca(hi,c2,s2);float a=mix(m1.a,m2.a,k);if(a<.006)discard;float eq=max(z.y,1.-cerca);          // la que queda pegada a la cámara se deshilacha, no se vuelve un vidrio gris
      // Al nacer y al morir se carcome con ruido; las de vida quieta traen apenas unos mordiscos
      float co1=fb(p1*3.1+se*1.7+tv*.0025)*.62+fb(p1*7.+se)*.38,co2=max(eq,(.1+.2*fract(z.x*7.))*(1.-z.w))*1.08-.08;a*=smoothstep(co2-.16,co2+.16,co1+a*.2)*(1.-eq*eq*eq);a*=mix(a,1.,smoothstep(.15,.75,a));if(a<.006)discard;
      a*=mix(1.,smoothstep(-.45,-.16,p1.y),z.z*step(.82,os))*mix(1.,z.z,step(.96,os));          // sobre un manto, el pie se hunde en él
      vec3 m=mix(m1.rgb*m1.a,m2.rgb*m2.a,k)/max(mix(m1.a,m2.a,k),.001);
      vec2 sh=normalize(sol.xz+1e-5),h=normalize(d.xz);
      // De qué lado le pega el sol, y cuánto. De frente al sol la nube se ve por la sombra, con la orilla prendida
      float r=dot(sh,ej),f=-dot(sh,h),alto=smoothstep(.55,1.,sol.y);vec3 pe=vec3(max(r,0.),max(-r,0.),max(f,0.));pe*=pe;float at=max(-f,0.);at*=at;
      float lu=dot(m,pe)+at*mix(min(m.r,m.g)*.75+.1,1.25,pow(1.-a,1.5));lu=mix(lu,dot(m,vec3(.36)),alto*.6);
      float co=max(dot(d,astro),0.),bor=(pow(co,6.)*.35+pow(co,40.)*.9)*(1.-a*.8);
      lu*=1.+.12*alto;vec3 c=som*(.5+.62*dot(m,vec3(.333)))+(cSol+vec3(.62,.24,.13)*franja*smoothstep(3.,10.,w.y)*(1.-noche))*pow(lu,1.3)*1.1+cHalo*bor*(1.-noche*.85);c*=mix(vec3(.8,.84,.9),vec3(1.),smoothstep(-.44,.1,p1.y+z.z*.2))*(1.-.1*smoothstep(.75,1.15,lu));c*=(1.-vec3(.62,.55,.44)*os*smoothstep(.3,-.36,p1.y)*(1.-z.z))*(.95+.1*fract(z.x*13.))*mix(vec3(1.),mix(vec3(.6,.67,.77),vec3(1.04),smoothstep(-.42,.12,p1.y)),z.z*step(.82,os))*mix(vec3(1.),vec3(.97,1.,.94),.6*smoothstep(0.,-.4,p1.y)*(1.-z.z));          // la panza de las que van a llover es oscura
      c=mix(c,vec3(.07,.082,.125)+vec3(.9,1.,1.25)*pow(lu,1.4)*.13,noche);c+=vec3(.72,.8,1.)*ra*(.35+.65*m.b);gl_FragColor=vec4(niebla(c,d,L,w.y),a*ve);}` }));
  const nubes = new T.Mesh(g, m); nubes.frustumCulled = false; nubes.renderOrder = 5; grupo.add(nubes);

  // ---- Las que van en mantos
  // Se hacen por franjas, una por cuadro: de un solo golpe la página se quedaba congelada más de un segundo al abrir
  const porHacer = [], fabrica = (lado, dibujo, franjas) => { const o = { wrapS: T.RepeatWrapping, wrapT: T.RepeatWrapping, minFilter: T.LinearMipmapLinearFilter, magFilter: T.LinearFilter, generateMipmaps: false, depthBuffer: false }, tela = new T.WebGLRenderTarget(lado, lado, o); tela.texture.anisotropy = 8;
    const e = new T.Scene(), x = new T.Mesh(new T.PlaneGeometry(2, 2), new T.ShaderMaterial({ depthTest: false, vertexShader: 'varying vec2 u;void main(){u=uv;gl_Position=vec4(position.xy,0.,1.);}', fragmentShader: dibujo })), alto = lado / franjas; x.frustumCulled = false; e.add(x);
    tela.scissorTest = true; for (let i = 0; i < franjas; i++) porHacer.push(() => { const antes = render.getRenderTarget(), limpia = render.autoClear; render.autoClear = false; tela.scissor.set(0, i * alto, lado, alto); tela.texture.generateMipmaps = i === franjas - 1; render.setRenderTarget(tela); render.render(e, new T.Camera()); render.setRenderTarget(antes); render.autoClear = limpia; if (i === franjas - 1) { x.geometry.dispose(); x.material.dispose(); } }); return tela; }, tela = fabrica(1024, TELA, 2), alta = fabrica(1280, ALTAS, 20);
  const disco = (() => { const P = [], I = [], F = [0, .15, .4, 1, 2, 4, 7, 11, 16, 23, 32, 44, 60, 80, 105, 140, 190], K = 56; F.forEach((r, j) => { for (let i = 0; i < K; i++) { const a = i / K * 6.28319; P.push(Math.cos(a) * r, 0, Math.sin(a) * r); if (j) { const n = (i + 1) % K, o = j * K; I.push(o - K + i, o - K + n, o + i, o - K + n, o + n, o + i); } } }); const d = new T.BufferGeometry(); d.setAttribute('position', new T.Float32BufferAttribute(P, 3)); d.setIndex(I); return d; })();
  const mantos = Array.from({ length: 5 }, () => {
    const u = { tela: { value: tela.texture }, alta: { value: alta.texture }, ladea, chispa, nudo, fuerza, cuerpo, corre: { value: new T.Vector2() }, nivel: { value: 0 }, cubre: { value: 0 }, modo: { value: 0 }, sem: { value: 0 }, vira: { value: new T.Vector4(1, 0, 1, 1) } };
    const o = new T.Mesh(disco, afuera(new T.ShaderMaterial({ side: T.DoubleSide, transparent: true, depthWrite: false, uniforms: Object.assign(u, U),
      vertexShader: 'uniform float nivel;varying vec3 w;void main(){w=vec3(position.x+cameraPosition.x,nivel-dot(position.xz,position.xz)/12742.,position.z+cameraPosition.z);gl_Position=projectionMatrix*viewMatrix*vec4(w,1.);}',
      fragmentShader: CIELO + `uniform sampler2D tela,alta;uniform vec2 corre,ladea,nudo;uniform vec4 chispa;uniform float nivel,cubre,modo,sem,fuerza,cuerpo;uniform vec4 vira;varying vec3 w;
       /* El altocúmulo con grosor (cuerpo, 2027-01-01). Plano se veía bien de lado, pero desde el suelo eran manchas de algodón: se camina
          el rayo por dentro de la capa y cada bulto tapa al de atrás y se hace sombra. bu: qué tan adentro de un bulto cae el punto (h: 0 la panza, 1 el lomo) */
       float bu(vec2 p,float h,float gm,float co1,float fino){float n=mix(texture2D(alta,p/9.+sem).a,texture2D(alta,p.yx/23.+sem).a,gm)+sin(dot(p,vec2(.8,.6))*4.6+texture2D(tela,p/60.+.2).a*16.)*.11*(1.-gm),q=h<.3?(.3-h)*(.3-h)*2.6:(h-.3)*(h-.3)*.95;
         n-=co1+q;if(fino>0.)n+=(texture2D(tela,p/2.3+h*.06).r-.5)*.46+(texture2D(tela,p.yx/.83+h*.1).r-.5)*.3*fino+(texture2D(tela,p/.31-h*.13).r-.5)*.16*fino*fino;return n;}
       vec4 bultos(vec2 p,vec3 d,float L,float ba,float arr,vec3 som,vec3 luz,float co){float gm=smoothstep(.36,.62,texture2D(tela,p/43.+sem).a),co1=mix(.84,.46,ba),T=1.,el=max(abs(d.y),.07),j=fract(52.9829*fract(dot(gl_FragCoord.xy,vec2(.06711,.00584)))),paso=1./20.;vec2 va2=d.xz/el*.22;float fi=clamp(.05/(length(va2)*paso+.001),.15,1.);          // de refilón los pasos son largos: el detalle más chico que un paso salía como una trama de rayitas
         vec2 so=sol.xz/max(sol.y,.3)*.085;vec3 c=vec3(0.);float gru=min(1./el,2.6)*paso*7.5;
         // Tres miradas rápidas: si por aquí no pasa ningún bulto, es cielo limpio y no se camina
         {vec3 m3=vec3(.12,.34,.62);if(arr>.5)m3=1.-m3;if(max(bu(p+va2*.12,m3.x,gm,co1,0.),max(bu(p+va2*.34,m3.y,gm,co1,0.),bu(p+va2*.62,m3.z,gm,co1,0.)))<-.3)return vec4(som,0.);}
         for(int i=0;i<20;i++){float h=(float(i)+.25+j*.5)*paso;vec2 q=p+va2*h;if(arr>.5)h=1.-h;float n=bu(q,h,gm,co1,fi);if(n>0.){float de=clamp(n*3.2,0.,1.),s1=max(bu(q+so,min(1.,h+.25),gm,co1,0.),0.),s2=max(bu(q+so*2.4,min(1.,h+.5),gm,co1,0.),0.),l=exp(-(s1*5.+s2*4.))*mix(.5,1.,h)+.1,ab=1.-exp(-de*gru);
           c+=T*ab*(som*(.66+.42*h)+luz*(.17+.78*l+(1.-de)*(.16+pow(co,10.)*.7)));T*=1.-ab;if(T<.03)break;}}
         float a=1.-T;return vec4(a>.001?c/a:som,a);}
       float panes(vec2 p){return texture2D(tela,p/30.+sem).r*.72+texture2D(tela,p.yx/71.+sem*2.).r*.4;}
       float grumos(vec2 p,float c1,float c2){return (texture2D(tela,p/6.7+.31).r-.52)*.42*c1+(texture2D(tela,p.yx/1.9+.17).r-.52)*.4*c2;}
       void main(){vec3 v=w-cameraPosition;float L=length(v);vec3 d=v/L;vec2 p=w.xz-corre;${SOMBRA}float arr=step(nivel,cameraPosition.y),co=max(dot(d,astro),0.),a=1.;vec3 c,luz=(cSol+vec3(1.25,.42,.24)*franja*smoothstep(3.,9.,nivel))*(1.-noche);          // al ponerse el sol, a las altas todavía les llega: se ponen rosadas
        
        if(cuerpo>.5&&modo>.5&&modo<1.5){float ma=texture2D(tela,p/37.+sem*3.).a*.6+texture2D(tela,p/vec2(150.,90.)+sem*5.).a*.4,te=.67-cubre*.36,ba=smoothstep(te-.05,te+.16,ma);vec4 k=ba>.01?bultos(p,d,L,ba,arr,som,luz,co):vec4(som,0.);float ve=ba*ba*.13*(1.-k.a);a=k.a+ve;c=mix(som*.9+luz*.5,k.rgb,k.a/max(a,.001));}
        else if(modo<.5){          // estratocúmulo: panes con relieve, corridos según la altura de cada uno. De cerca salen grumos más chicos: sin ellos, por arriba era una sábana
         float um=.8-.46*cubre,h=panes(p),ce1=exp(-L/30.),ce2=exp(-L/7.);vec2 pa=d.xz/max(abs(d.y),.25)*(arr>.5?-.11:.26);for(int i=0;i<2;i++)h=panes(p+pa*(h-.55));vec2 pq=p+pa*(h-.55);
         float gr=h-um+grumos(pq,ce1,ce2)*.5;a=smoothstep(-.05,.09,gr);if(cubre>.97)a=max(a,.96);
         if(arr>.5){vec2 ha=normalize(sol.xz+1e-4);float h1=h+grumos(pq,ce1,ce2),h2=panes(pq+ha*.6),h3=h+grumos(pq+ha*.16,ce1,ce2),re=(h-h2)*2.4+(h1-h3)*2.6;c=(som*(.4+.55*h1)+luz*clamp(.48+re*1.5,.03,1.1)*(.42+.5*h1))*mix(.74,.95,smoothstep(.0,.34,gr));}
         else{float fi=exp(-max(gr,0.)*4.2),le=smoothstep(70.,14.,L);c=som*(.56+.5*mix(.5,fi,le))+luz*mix(.3,fi,le)*.42+luz*pow(co,12.)*fi*.4;}}
        else if(modo<4.5){          // las de arriba. Van en bancos, con cielo limpio en medio; ma: dónde hay banco (0 a 1)
         vec2 vi=normalize(ladea+vec2(1e-4,0.));vi=vec2(vi.x*vira.x-vi.y*vira.y,vi.x*vira.y+vi.y*vira.x);vec2 r=vec2(dot(p,vi),dot(p,vec2(-vi.y,vi.x))*vira.z);if(modo>2.5)r.y+=8.*sin(r.x/31.+sem*40.)+4.5*sin(r.x/13.+r.y/47.+sem*70.)+r.x*.22*sin(r.y/60.+sem*9.);          // el viento de arriba no va derecho: los cirros se curvan y se abren en abanico. Solo se corren de lado: torcidos en los dos sentidos salían remolinos de mármol
         float ma=texture2D(tela,p/(modo<1.5?37.:58.)+sem*3.).a*.6+texture2D(tela,r/vec2(150.,90.)+sem*5.).a*.4,te=(modo<1.5?.67:modo>2.5&&modo<3.5?.66:.71)-cubre*.36,ba=smoothstep(te,te+.11,ma);
         // Volando apenas por encima, las fibras del hielo se ven de canto y se abren en abanico: parecían rayos de sol sobre el suelo
         float ras=arr*smoothstep(3.6,.8,cameraPosition.y-nivel);
         if(modo<1.5){          // altocúmulo: grumos de varios tamaños que se pegan entre sí, con velo en medio (parejos parecían palomitas)
          vec2 so=normalize(sol.xz+1e-4);float gm=smoothstep(.36,.62,texture2D(tela,p/43.+sem).a),n=mix(texture2D(alta,p/9.+sem).a,texture2D(alta,p.yx/23.+sem).a,gm),n2=mix(texture2D(alta,(p+so*.07)/9.+sem).a,texture2D(alta,(p+so*.16).yx/23.+sem).a,gm),co1=mix(.66,.38,ba);float on=sin(dot(p,vec2(.8,.6))*4.6+texture2D(tela,p/60.+.2).a*16.)*smoothstep(.62,.4,gm);n+=on*.17;n2+=on*.13;float ce=exp(-L/3.6);n+=((texture2D(alta,p.yx/3.1+.4).a-.5)*.5+(texture2D(tela,p/1.3+.2).r-.52)*.34*exp(-L/1.6))*ce;          // de cerca, grumos dentro del grumo y menos velo: sin eso eran óvalos lechosos
          a=max(smoothstep(co1,co1+mix(.3,.2,ce),n)*smoothstep(0.,.5,ba),ba*ba*(.42+.34*gm+.1*on)*(1.-.7*ce));c=arr>.5?som*.6+luz*clamp(.7+(n-n2)*1.6,.3,1.05):som*(1.02-.2*n)+luz*clamp(.46+(n-n2)*.9+(1.-a)*.22,.16,.8);a*=.94;}
         else if(modo<2.5){          // cirrocúmulo: arena finita y ondas, casi transparente y sin sombra
          float n=texture2D(alta,r/12.+sem).b;a=ba*(.1+.62*smoothstep(.36,.78,n))*mix(.75,1.,smoothstep(.4,.6,ma));c=som*.5+luz*.86;}
         else if(modo<3.5){          // cirros: comas y mechones en unas partes, velo peinado en otras
          float ti=texture2D(tela,p/210.+sem*7.).a,m1=texture2D(alta,r/vec2(58.,52.)+sem).r,m2=texture2D(alta,r/vec2(29.,31.)+sem*2.+.3).r,f=mix(texture2D(alta,r/vec2(41.,38.)+sem).g,.5,.8*ras);
          a=(m1*1.05+m2*.5*smoothstep(.42,.6,ti))*(.82+.24*f)*mix(.2,1.,ba)+ba*(.05+.09*f)*smoothstep(.6,.4,ti);float f2=mix(texture2D(alta,r/vec2(17.,15.)+sem*3.).g,.5,.8*ras),f3=texture2D(alta,r/vec2(24.,23.)+.6).r;a*=.72+.42*f2;a+=f3*.32*ba;a=1.-exp(-a*a*1.5-a*.45);          // como hielo: el medio denso y la orilla que se desvanece, nunca un borde duro
          c=som*.5+luz*.95;}
         else{          // cirrostrato: velo parejo y peinado. El hielo dobla la luz 22° y arma el halo alrededor del sol
          float f=mix(texture2D(alta,r/vec2(60.,40.)+sem).g,.5,.8*ras),o=texture2D(tela,p/140.+sem).a;a=(.26+.3*f*smoothstep(.35,.6,o)+.3*o)*mix(ba,1.,step(.97,cubre));c=mix(som,cOp,.5)*.62+luz*(.42+.2*f);float an=acos(clamp(dot(d,astro),-1.,1.))*57.3;vec3 an3=(an-vec3(21.9,22.35,22.8))/vec3(.55,.7,1.);vec3 ha=exp(-an3*an3)+vec3(.16)*smoothstep(21.6,23.,an)*exp(-(an-22.)*.22);float dv=(1.-noche)*(1.-arr)*step(.97,cubre);c+=ha*.2*dv*cSol;a=clamp(a+dot(ha,vec3(.3))*dv*.35,0.,.95);c+=luz*pow(co,90.)*.6;}
         // Desde el suelo hay mucho aire en medio: se ven pálidas y cerca del horizonte se pierden. Subiendo toman cuerpo
         if(modo>1.5)a*=vira.w*mix(smoothstep(.03,.3,d.y)*mix(.7,1.,smoothstep(1.5,7.,cameraPosition.y)),.8-.3*ras,arr);}
        else if(modo>7.5){          // el yunque: hielo regado en abanico desde la tormenta. Por debajo es un techo oscuro; lejos se deshilacha y deja ver el cielo
         vec2 q=w.xz-nudo;float r=length(q),g=atan(q.y,q.x)/6.28318,f=mix(.45,texture2D(alta,vec2(r/90.,g)).g,smoothstep(9.,34.,r)*mix(1.,.35,arr)),o=texture2D(tela,p/40.+sem).a,o2=texture2D(tela,p.yx/13.+sem).a,bo=texture2D(tela,p/11.+sem).r;
         float R=mix(36.,66.,texture2D(tela,vec2(g*2.,.3)).a)+(f-.5)*7.+(o2-.5)*14.;R*=mix(1.,.42,smoothstep(0.,1.2,cameraPosition.y-nivel));          // desde encima se ve el yunque de cada tormenta, no un techo sin fin
         a=smoothstep(R,R-26.,r);a=clamp(a*(.9+.3*o),0.,.985);float hon=smoothstep(R,R-40.,r);
         c=arr>.5?som*.7+luz*(.55+.3*f):(som*1.1+cAmb*.3+luz*.2)*mix(1.05,.62,hon)*(.72+.4*o+.16*o2)*(1.-.24*smoothstep(.3,.9,bo)*hon);}
        else{          // altostrato (5), estrato (6) y nimbostrato (7): tapan todo
         float o=texture2D(tela,p/46.+sem).a*.65+texture2D(tela,p/13.+sem).a*.35,os=modo<5.5?0.:modo<6.5?.12:.38;a=modo<5.5?.93+.07*smoothstep(.4,.6,o):1.;if(cubre<.97)a*=smoothstep(.22,.42,o+.12);
         if(arr>.5){float o2=texture2D(tela,(p+normalize(sol.xz+1e-4)*1.6)/46.+sem).a*.65+texture2D(tela,(p+normalize(sol.xz+1e-4)*1.6)/13.+sem).a*.35;c=som*.75+luz*clamp(.72+(o-o2)*1.9,.3,1.05)*.86;}
         else{c=(som*.9+luz*.1+cAmb*.35)*(1.-os)*(.8+.42*o);if(modo<5.5)c+=cHalo*(pow(co,60.)*.75+pow(co,9.)*.2)*(1.-noche);}}          // detrás de un altostrato el sol se ve como por un vidrio esmerilado
        c=mix(c,vec3(.06,.07,.105)*(modo>.5&&modo<4.5?1.9:1.)+conta*vec3(.05,.035,.02),noche);{vec2 lr=w.xz-chispa.xy;c+=vec3(.62,.7,.95)*chispa.z*exp(-dot(lr,lr)/(chispa.w*chispa.w*2.5))*step(4.5,modo);}a*=smoothstep(.01,clamp(abs(cameraPosition.y-nivel),.05,.3),L)*(1.-smoothstep(112.,150.,L))*fuerza;if(a<.008)discard;gl_FragColor=vec4(niebla(c,d,L,w.y),a);}` })));
    o.u = u; o.visible = false; o.frustumCulled = false; grupo.add(o); return o; });

  const yo = { grupo, cuerpo, lista: false, cuantas: 0, racimos: 1, get visible() { return grupo.visible; }, set visible(v) { grupo.visible = v; } };
  // `l`: lo que da Generos.capas. Solo se vuelve a sembrar si cambió el cielo
  // `m`: el METAR leído (viento y mal tiempo) y `raw`, de donde sale la semilla: cada informe trae su propio cielo
  let hecho = '', pena = 0, nubo = null; yo.poner = (l, m, raw) => { const k = raw + JSON.stringify(l.map(c => [c.g, c.cubre, c.base, c.techo, c.lluvia])); if (k === hecho) return; hecho = k; capas = l; const vi = m && m.viento, encima = m && m.tormenta && !m.lejos, s0 = Generos.semilla(raw); pena = Generos.penumbra(m); lleva.forEach(v => v.set(0, 0));
    N = l.flatMap((c, i) => sembrar(c, (s0 + i * 7919) >>> 0, vi, encima).map(n => Object.assign(n, { c: Math.min(i, 5) }))); if (N.length > MAX) N = N.filter((n, i) => i % N.length < MAX); nubo = N.find(n => n.nudo) || null; mantos.forEach(o => o.u.corre.value.set(s0 % 977, s0 % 613));
    let i = 0; for (const c of l) { const mo = MANTO[c.g]; if (mo === undefined || c.g === 'sc' && c.cubre < .4 || i >= mantos.length) continue; const o = mantos[i++]; o.visible = true; o.u.modo.value = mo; o.u.cubre.value = c.cubre; o.u.nivel.value = c.base; o.u.sem.value = (.137 * (i + mo) + s0 % 1009 / 1009) % 1; { const q = azares((s0 ^ i * 40503) >>> 0), g = (q() - .5) * 1.5; o.u.vira.value.set(Math.cos(g), Math.sin(g), q() < .5 ? -1 : 1, mez(.68, 1.08, q())); } o.c = c; } for (; i < mantos.length; i++) { mantos[i].visible = false; mantos[i].c = null; } };
  // Una capa que tapa se ve por la panza desde abajo y por el lomo desde arriba. Adentro no se ve nada: dice cuánto (0 a 1)
  // El cielo cambia de a poco: el de antes se desvanece y ahí nace el otro. `firma` dice si de verdad es otro cielo; si es el
  // mismo solo se corrigen los techos (cruzando una capa se va sabiendo dónde acaba)
  let puesta = null, pide = null;
  yo.pedir = (l, m, raw) => { const f = Generos.firma(l, m); if (f === puesta) { pide = null; capas.forEach((c, i) => { if (l[i]) { c.techo = l[i].techo; c.lomo = l[i].lomo; } }); return; } pide = { l, m, raw, f }; if (puesta === null) { yo.poner(l, m, raw); puesta = f; pide = null; } };
  // `dt` de verdad, no el del juego. Devuelve true cuando acaba de nacer otro cielo y hay que ordenarlo ya
  yo.fundir = dt => { if (!pide) { fuerza.value = Math.min(1, fuerza.value + dt / 3); return false; } fuerza.value = Math.max(0, fuerza.value - dt / 2.5); if (fuerza.value > 0) return false; yo.poner(pide.l, pide.m, pide.raw); puesta = pide.f; pide = null; return true; };
  const lomo = c => c.lomo ? c.lomo : c.g === 'sc' ? c.base + (c.cubre < .97 ? .12 : .35) : c.techo;
  yo.adentro = alt => { let d = 0; for (const o of mantos) if (o.c && o.u.modo.value !== 1 && o.u.modo.value !== 2 && o.u.modo.value !== 3 && o.u.modo.value !== 4) { const b = o.c.base, t = lomo(o.c); o.u.nivel.value = alt > (b + t) / 2 ? t : b; if (o.c.cubre >= .97) d = Math.max(d, lim((alt - b) / .12 + 1, 0, 1) * lim((t - alt) / .12 + 1, 0, 1)); } return d; };
  yo.correr = (dx, dz) => { for (const n of N) { n.x += dx; n.z += dz; } for (const o of mantos) { o.u.corre.value.x += dx; o.u.corre.value.y += dz; } };
  // El viento: `vi` es {de (grados), kt} de la superficie. Arriba sopla más y gira hacia la derecha (izquierda en el sur)
  yo.paso = (dt, vi, sur) => { if (porHacer.length) porHacer.shift()(); tv.value += dt; { const v = Generos.viento(vi, 0, 2, sur), h = Math.hypot(v.x, v.z) || 1, k = Math.min(.5, h / 32); ladea.value.set(v.x / h * k, v.z / h * k); } capas.forEach((c, i) => { const v = Generos.viento(vi, c.base - (c.pies || 0) * .0003048, c.base, sur), k = dt / 1000, x = v.x * k, z = v.z * k; if (i < 6) { lleva[i].x += x; lleva[i].y += z; } for (const o of mantos) if (o.c === c) { o.u.corre.value.x += x; o.u.corre.value.y += z; } }); };
  // Los relámpagos: cada tanto una de las tormentas se prende por dentro, con dos o tres pulsos seguidos. `dt` es tiempo de verdad
  let falta = 3, pulso = 9, pulsos = []; yo.rayos = dt => { if (pena < .4) { chispa.value.z = 0; return null; } falta -= dt; pulso += dt;
    if (falta < 0) { const T1 = N.filter(n => n.nudo && n.h < 60), n = Math.random() < .55 ? T1.reduce((m, t) => !m || t.h < m.h ? t : m, null) : T1[Math.random() * T1.length | 0]; falta = 2.5 + Math.random() * 7; if (n) { pulso = 0; pulsos = [0, .09 + Math.random() * .08, .26 + Math.random() * .2].slice(0, 2 + (Math.random() < .6)); chispa.value.set(n.x + lleva[n.c].x + (Math.random() - .5) * n.s, n.z + lleva[n.c].y + (Math.random() - .5) * n.s, 0, n.s * mez(.4, .85, Math.random())); } }
    chispa.value.z = pulsos.reduce((s, p) => s + (pulso > p ? Math.exp(-(pulso - p) * 13) : 0), 0) * .75; return chispa.value; };
  // Qué tan oscuro pone todo el mal tiempo aquí (0 a 1): cerca de la tormenta mucho, a 50 km poco, y encima del yunque nada
  yo.penumbra = p => { if (!pena) return 0; const y = capas.find(c => c.g === 'yunque'), te = y ? y.base : capas.length ? capas[0].techo + 1 : 0, h = nubo ? N.reduce((m, n) => n.nudo && n.h < m ? n.h : m, 99) : 0; return fuerza.value * pena * lim((te - p.y) / 1.5, 0, 1) * mez(1, .35, lim((h - 16) / 34, 0, 1)); };
  // Cuánto sol falta a esa altura (0 a 1) por las capas que quedan encima
  yo.sombra = alt => fuerza.value * capas.reduce((s, c) => c.cubre >= .8 && TAPA[c.g] && c.base > alt ? Math.max(s, TAPA[c.g] * (c.cubre >= 1 ? 1 : .75)) : s, 0);
  // De la más lejana a la más cercana, y siempre alrededor de la cámara: las que quedan atrás pasan adelante
  yo.ordenar = p => { for (const n of N) { n.x += lleva[n.c].x; n.z += lleva[n.c].y; } lleva.forEach(v => v.set(0, 0)); for (const n of N) { n.x += Math.round((p.x - n.x) / n.v) * n.v; n.z += Math.round((p.z - n.z) / n.v) * n.v; n.h = Math.hypot(n.x - p.x, n.z - p.z); n.d = n.h * n.h + (n.y - p.y) ** 2 + (n.t < 0 ? 1 : 0); } N.sort((a, b) => b.d - a.d); let i = 0;
    for (const n of N) { const v = lim((yo.racimos * 1.1 - n.q) * 10, 0, 1) * lim((n.v * .5 - n.h) / (n.v * .12), 0, 1); if (!v) continue; A.setXYZW(i, n.x, n.y, n.z, n.s); B.setXYZW(i, n.t, n.giro * Math.max(1, n.vive), v, n.os + n.c * 2); E.setXYZW(i++, n.se, n.ax, n.ay, n.fase); } g.instanceCount = yo.cuantas = i; A.needsUpdate = B.needsUpdate = E.needsUpdate = true; if (nubo) nudo.value.set(nubo.x, nubo.z);
    // Los mantos, del más lejano al más cercano: por debajo del avión van antes que las nubes de encima, y al revés
    for (const o of mantos) if (o.visible) { const y = o.u.nivel.value; o.renderOrder = y > p.y ? 4.9 - y / 100 : N.length && N[0].y > y + 1.5 ? 4 + y / 100 : o.c.g === 'sc' ? 4.5 : 5 + y / 100; } };
  // La sombra de cada nube en el suelo: un mapa de 80 km alrededor del avión, visto desde el sol. El terreno lo lee (paisaje2.js)
  const zona = { value: new T.Vector4(0, 0, 1 / 80, 0) }, mapa = new T.WebGLRenderTarget(512, 512, { depthBuffer: false, minFilter: T.LinearFilter, magFilter: T.LinearFilter, generateMipmaps: false }), plano = new T.Scene(), ojo = new T.Camera();
  { const x = new T.Mesh(g, new T.ShaderMaterial({ transparent: true, depthTest: false, depthWrite: false, uniforms: { lleva: { value: lleva }, tv, fuerza, zona, sol: U.sol, piso: U.piso, ruido: U.ruido },
    vertexShader: VIDA + `uniform vec4 zona;uniform vec3 sol;uniform float piso,fuerza;varying vec2 p;varying float f,se;void main(){vida();vec2 lv=lleva[int(floor(b.w*.5)+.5)],c=a.xz+lv-sol.xz/max(sol.y,.2)*max(a.y-piso,0.);p=position.xy*2.;se=e.x;f=(1.-er)*b.z*fuerza*step(-.5,b.x)*step(b.w-2.*floor(b.w*.5),.96);vec2 q=c+p*a.w*vec2(esc.x,.75)*.92;gl_Position=vec4((q-zona.xy)*zona.z*2.,0.,1.);}`,
    fragmentShader: `uniform sampler2D ruido;varying vec2 p;varying float f,se;void main(){float r=length(p)+(texture2D(ruido,(p*2.+se*40.)/32.).r-.5)*.9;gl_FragColor=vec4(1.,1.,1.,smoothstep(.86,.6,r)*f);}` })); x.frustumCulled = false; x.renderOrder = 1; plano.add(x); }
  // Un estratocúmulo roto deja pasar el sol por los huecos: en el suelo se ven las manchas de luz, y son las mismas del manto
  const roto = { tela: { value: tela.texture }, corre: { value: new T.Vector2() }, cubre: { value: 0 }, sem: { value: 0 }, alza: { value: 0 }, zona, sol: U.sol }, hueco = new T.Mesh(new T.PlaneGeometry(2, 2), new T.ShaderMaterial({ transparent: true, depthTest: false, depthWrite: false, uniforms: roto, vertexShader: 'varying vec2 u;void main(){u=position.xy*.5;gl_Position=vec4(position.xy,0.,1.);}',
    fragmentShader: 'uniform sampler2D tela;uniform vec4 zona;uniform vec3 sol;uniform vec2 corre;uniform float cubre,sem,alza;varying vec2 u;void main(){vec2 p=zona.xy+u/zona.z+sol.xz/max(sol.y,.2)*alza-corre;float h=texture2D(tela,p/30.+sem).r*.72+texture2D(tela,p.yx/71.+sem*2.).r*.4,um=.8-.46*cubre;gl_FragColor=vec4(1.,1.,1.,smoothstep(-.02,.14,h-um)*.96);}' })); hueco.frustumCulled = false; plano.add(hueco);
  // Lo que queda a la sombra en promedio, para lo que está más allá del mapa
  yo.chispa = chispa.value; yo.nudo = nudo.value; yo.media = { value: 0 }; yo.hasta = { value: 0 };          // hasta: a qué altura (km) ya se está encima de lo que tapa; a los picos que se asoman les da el sol
  yo.mapa = mapa.texture; yo.zona = zona; yo.sombrear = p => { const px = 80 / 512, pi = U.piso.value, sc = mantos.find(o => o.c && o.c.g === 'sc' && o.c.cubre < .97); zona.value.set(Math.round(p.x / px) * px, Math.round(p.z / px) * px, 1 / 80, 1);
    // Parejo: lo que tapan las capas cerradas y lo que se come la tormenta. Encima van las manchas
    let par = Math.max(...capas.map(c => c.cubre >= .97 || c.g !== 'sc' && c.cubre >= .8 ? (TAPA[c.g] || 0) * (c.cubre >= .97 ? 1 : .8) : 0), 0) * fuerza.value; par = Math.max(par, yo.penumbra({ x: p.x, y: pi, z: p.z }));
    hueco.visible = !!sc; if (sc) { roto.corre.value.copy(sc.u.corre.value); roto.cubre.value = sc.c.cubre; roto.sem.value = sc.u.sem.value; roto.alza.value = Math.max(0, sc.c.base - pi); }
    yo.media.value = Math.max(par, capas.reduce((s, c) => Math.max(s, c.g === 'sc' ? c.cubre * .8 : CUERPO[c.g] ? c.cubre * .3 : 0), 0) * fuerza.value);
    yo.hasta.value = capas.reduce((s, c) => CUERPO[c.g] || c.cubre >= .8 && TAPA[c.g] ? Math.max(s, c.base + .15) : s, 0);
    const antes = render.getRenderTarget(), co = render.getClearColor(new T.Color()), al = render.getClearAlpha(); render.setRenderTarget(mapa); render.setClearColor(new T.Color(par, par, par), 1); render.clear(); render.render(plano, ojo); render.setRenderTarget(antes); render.setClearColor(co, al); };
  return yo;
}
const API = { crear, sembrar, CUERPO, MANTO };
raiz.Nubes2 = API; if (typeof module !== 'undefined') module.exports = API;
})(typeof window !== 'undefined' ? window : globalThis);
