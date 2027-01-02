/* toque.js — Lo que pasa cuando el avión te pasa cerca (solo la cámara en tierra): el humo de las llantas, la sombra que te tapa el sol, la
   cámara que tiembla, el pasto que se acuesta y el silbido que queda en el aire después de que pasó.

   Todo está apagado casi siempre y cuesta solo mientras se ve: un dibujo para el humo y nada más; lo demás son cuentas o sonido. */
(function (raiz) {
'use strict';
const lim = (v, a, b) => Math.max(a, Math.min(b, v)), suave = (a, b, x) => { x = lim((x - a) / (b - a), 0, 1); return x * x * (3 - 2 * x); };

/* ¿El avión le tapa el sol a la cámara? `o`: la cámara y `d`: hacia dónde queda el sol, en metros del modelo (x a un lado, y arriba, z la nariz).
   `f`: {radio, nariz, cola, media (media envergadura), raiz y punta (dónde termina el ala atrás)}. Da de 0 a 1; la orilla es más borrosa
   mientras más alto pasa, porque el sol mide medio grado */
function tapaSol(o, d, f) {
  if (Math.abs(d[1]) < .05) return 0; const s = -o[1] / d[1]; if (s <= 0) return 0;
  const x = Math.abs(o[0] + d[0] * s), z = o[2] + d[2] * s, b = .15 + s * .0047, dentro = v => suave(b, -b, v);
  const parte = ancho => Math.min(1, ancho / (s * .0093 + .01)), cuerpo = parte(2 * f.radio) * dentro(x - f.radio) * dentro(z - f.nariz) * dentro(f.cola - z); if (x > f.media + b) return cuerpo;
  const k = lim(x / f.media, 0, 1), atras = f.raiz + (f.punta - f.raiz) * k, cuerda = f.media * (.34 + (.09 - .34) * k);
  return Math.max(cuerpo, parte(cuerda) * dentro(x - f.media) * dentro(atras - z) * dentro(z - atras - cuerda));
}

/* Cuánto tiembla la mano con el ruido, de 0 a 1, por los decibeles que llegan: nada en una aproximación normal a 300 m, todo debajo de un
   despegue. Y el temblor en grados {x, y}: va con el ancho de la imagen, así con zoom se corre los mismos puntos de la pantalla */
const fuerte = db => suave(93, 108, db);
function tiembla(n, t, fov) {
  if (n <= 0) return { x: 0, y: 0 }; const s = (f, a) => Math.sin(t * f * 6.28318 + a), a = fov * .0042 * n * (.7 + .3 * s(1.3, 0));
  return { x: a * (.5 * s(7.3, 0) + .34 * s(11.9, 2) + .22 * s(17.1, 4)), y: a * (.55 * s(8.1, 1) + .36 * s(13.3, 3) + .24 * s(19.7, 5)) };
}

// Qué tan duro sopla el chorro en el pasto: manda la potencia, y se acaba si el avión va alto. Una hélice sopla menos
const chorro = (pot, agl, helice) => lim((pot - .3) * 1.7, 0, 1) * Math.exp(-Math.max(0, agl) / 18) * (helice ? .55 : 1);

/* El silbido de después. Las puntas de las alas dejan dos remolinos que bajan despacio; cuando llegan al suelo, el aire suena como si se
   rasgara. Pasa cerca de la cabecera, con el avión bajito y casi encima. `pasada` mira cuándo fue lo más cerca y dice en cuántos segundos
   llega y qué tan fuerte; da algo una sola vez por pasada */
function pasada() {
  let menos = 1e9, agl = 0, listo = false, antes = 1e9;
  return { otra() { menos = antes = 1e9; listo = false; },
    paso(km, alto, suelo, media) { if (km > antes + .4 || km > 2.5) { menos = 1e9; listo = false; } antes = km; if (km < menos) { menos = km; agl = alto; return null; }
      if (listo || km < menos + .03) return null; listo = true; if (suelo || agl < 8 || agl > 170) return null;
      const lado = Math.sqrt(Math.max(0, menos * menos * 1e6 - agl * agl)), f = suave(150, 30, lado) * suave(170, 90, agl) * lim(media / 30, .35, 1.15); return f < .05 ? null : { en: lim(3.5 + agl * .15, 4.5, 20), fuerza: f }; } };
}
function silbido(X, salida, fuerza) {
  const ya = X.currentTime + .05, dura = 6.5 + 2.5 * Math.random(), seg = 3, s = X.sampleRate, b = X.createBuffer(1, s * seg, s), d = b.getChannelData(0); for (let i = 0; i < d.length; i++) d[i] = Math.random() * 2 - 1;
  const g = X.createGain(), pan = X.createStereoPanner ? X.createStereoPanner() : X.createGain(); g.gain.setValueAtTime(0, ya); g.connect(pan).connect(salida); if (pan.pan) { const l = Math.random() < .5 ? -1 : 1; pan.pan.setValueAtTime(.5 * l, ya); pan.pan.linearRampToValueAtTime(-.5 * l, ya + dura); }
  // Tres tiras de ruido que cambian de nota cada una por su lado, y a latigazos: parejo sonaba a viento de película
  const src = X.createBufferSource(); src.buffer = b; src.loop = true; for (const [f, q, v] of [[420, 2.2, .9], [900, 5, .8], [1700, 7, .42]]) { const fi = X.createBiquadFilter(), ga = X.createGain(); fi.type = 'bandpass'; fi.Q.value = q; let n = f, t = ya; fi.frequency.setValueAtTime(f, ya); ga.gain.setValueAtTime(0, ya);
    while (t < ya + dura) { const p = .05 + Math.random() * .22; t += p; n += (f * (.65 + .8 * Math.random()) - n) * .5; fi.frequency.linearRampToValueAtTime(n, t); ga.gain.linearRampToValueAtTime(v * (Math.random() < .3 ? 1 : .18 + .45 * Math.random()), t); } src.connect(fi).connect(ga).connect(g); }
  g.gain.linearRampToValueAtTime(fuerza, ya + 1.1); g.gain.setValueAtTime(fuerza, ya + dura * .45); g.gain.exponentialRampToValueAtTime(.001, ya + dura); src.start(ya); src.stop(ya + dura + .05); return dura;
}

/* ---- El humo de las llantas. Salen de cero a 240 km/h en un instante. Cada bola nace donde pasó la rueda y ahí se queda: crece, sube y el viento
   se la lleva. Cada rebote echa el suyo. Las bolas guardan su sitio en el mapa, no en la pantalla: el mundo se corre cuando te mueves */
function crearHumo({ T, U, mundo, ruedas }) {
  const TO = 3, N = 46, n = TO * N, g = new T.BufferGeometry(), po = new T.BufferAttribute(new Float32Array(n * 3), 3), da = new T.BufferAttribute(new Float32Array(n * 3), 3); g.setAttribute('position', po); g.setAttribute('da', da);
  const m = new T.ShaderMaterial({ transparent: true, depthWrite: false, uniforms: { ruido: U.ruido, cAmb: U.cAmb, cSol: U.cSol, sol: U.sol, alto: { value: 1 } }, vertexShader: 'attribute vec3 da;uniform float alto;varying vec2 k;void main(){k=da.yz;vec4 p=viewMatrix*vec4(position,1.);gl_Position=projectionMatrix*p;gl_PointSize=da.y<.003?0.:min(900.,da.x*projectionMatrix[1][1]*alto/max(.01,-p.z));}',
    fragmentShader: 'uniform sampler2D ruido;uniform vec3 cAmb,cSol;varying vec2 k;void main(){vec2 q=gl_PointCoord-.5;float n=texture2D(ruido,q*.3+k.y).r*.6+texture2D(ruido,q*.85+k.y*3.).r*.4,a=smoothstep(.5,.04,length(q)+(n-.5)*.55)*k.x;if(a<.004)discard;gl_FragColor=vec4(min(vec3(.96),(cAmb*1.05+cSol*.48)*mix(vec3(.8,.83,.88),vec3(1.),.5-q.y+(n-.5)*.6)),a);}' }), M = new T.Points(g, m); M.frustumCulled = false; M.renderOrder = 12; M.visible = false; mundo.add(M);
  let l = [], ultimo = null, tAntes = 0; const DURA = 7;
  return { malla: M, get toques() { return l; }, limpiar() { l = []; ultimo = null; M.visible = false; },
    /* `t`: reloj del vuelo; `fijo`: cuándo tocó, si el reloj está quieto; `hace(s)`: dónde iba; `O`: el origen del mundo; `vi`: viento en m/s */
    paso({ t, A, fijo, hace, O, piso, vi, alto }) {
      if (t < tAntes - .5) { l = []; ultimo = null; } tAntes = t;
      if (fijo != null) { if (!l.length || l[0].t !== fijo) l = fijo > 0 ? [{ t: fijo, f: 1, b: [] }] : []; } else { if (ultimo === false && A.suelo && A.v > 38) { l.unshift({ t, f: lim(.55 + Math.abs(A.vz || 0) * .28, .5, 1.25) * lim(A.v / 68, .6, 1.1), b: [] }); l.length = Math.min(l.length, TO); } ultimo = !!A.suelo; }
      M.visible = l.some(k => t > k.t && t < k.t + DURA); if (!M.visible) return; m.uniforms.alto.value = alto;
      for (let j = 0; j < TO; j++) { const k = l[j], e = k ? t - k.t : -1; for (let i = 0; i < N; i++) { const q = j * N + i, par = i >> 1, nace = par * .021, v = e - nace; if (v <= 0 || e > DURA) { da.setXYZ(q, .001, 0, 0); continue; }
        if (!k.b[par]) { const h = hace(v); if (!h) { da.setXYZ(q, .001, 0, 0); continue; } k.b[par] = { x: h.x / O.esc + O.x, z: h.z / O.esc + O.z, s: Math.sin(h.r * Math.PI / 180), c: Math.cos(h.r * Math.PI / 180) }; }
        const b = k.b[par], az = Math.sin(i * 12.9898) * 43758.5453 % 1, lado = i & 1 ? 1 : -1, fr = 1 - Math.exp(-v * 2.2), r = (.0011 + .0044 * (1 - Math.exp(-v * 1.25)) + v * .0008) * (1 + az * .35), x = lado * (ruedas.x + fr * .0022 + az * .0011), z = ruedas.z - .003 * fr + az * .002, va = v - (1 - Math.exp(-v * .9)) / .9 * .8;
        po.setXYZ(q, (b.x - O.x) * O.esc + b.c * x + b.s * -z + vi.x / 1000 * va * .7, piso + r * .42 + .0011 * fr + v * .00055, (b.z - O.z) * O.esc + b.s * x + b.c * z + vi.z / 1000 * va * .7);
        da.setXYZ(q, r * 2, .5 * k.f * Math.exp(-v * .62) * Math.min(1, v * 16) * (1 - par / (N / 2) * .72), (i * .618) % 1); } }
      po.needsUpdate = da.needsUpdate = true; } };
}
const API = { tapaSol, fuerte, tiembla, chorro, pasada, silbido, crearHumo };
raiz.Toque = API; if (typeof module !== 'undefined') module.exports = API;
})(typeof window !== 'undefined' ? window : globalThis);
