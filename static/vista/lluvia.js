/* lluvia.js — La lluvia del juego vista desde el suelo (solo la cámara en tierra): las gotas que caen, cuánto tapan, la nube de agua que
   levantan las ruedas y cómo suena.

   Lo que de verdad hace la lluvia en una foto no son las rayas, que casi no se notan: es que lo lejano se va perdiendo en gris, que las luces
   quedan con halo y que la pista brilla. Las rayas van suaves a propósito. */
(function (raiz) {
'use strict';
const lim = (v, a, b) => Math.max(a, Math.min(b, v)), suave = (a, b, x) => { x = lim((x - a) / (b - a), 0, 1); return x * x * (3 - 2 * x); };
/* Cuánta agua cae (0 a 1) y hasta cuántos km se ve. Donde estás parado, no donde va el avión: un avión en crucero va seco encima del
   aguacero. Por eso manda el informe del aeropuerto si el juego lleva ese clima; lo que le cae al avión solo cuenta si va bajo y cerca.
   El juego dice si llueve, no qué tan duro: sin informe, eso se saca de qué tan lejos se ve */
function cuanta(A, met, km, agl) {
  const m = met || {}, cerca = agl != null && agl < 2.2 && km < 12, crudo = cerca ? A.precip | 0 : 0, p = (crudo & 8) && A.temp > 2 ? 4 : crudo,          // el juego dijo «nieve» a 15 grados bajando a Medellín
     v = [m.vis != null && m.vis < 9000 ? m.vis : null, cerca && A.vis != null && A.vis < 45000 ? A.vis : null].filter(x => x !== null), vis = v.length ? Math.min(...v) / 1000 : 99;
  let agua = m.lluvia || m.chubasco || m.tormenta && !m.lejos ? (m.fuerte ? 1 : .55) : m.llovizna ? .2 : 0; if (A.precip != null && cerca && !(p & 12) && m.dudoso) agua = 0;
  if ((p & 4) && !agua) agua = .35 + .6 * suave(9, 2.5, vis); const nieve = (p & 8) ? Math.max(.4, agua) : 0; if (nieve) agua = 0;
  return { agua, nieve, vis: agua || nieve ? Math.min(vis, 12 - 8.5 * Math.max(agua, nieve)) : vis };
}
/* Cuánta bruma pinta el mundo. Seco, la misma cuenta de la ventana del pasajero (el juego da de 4 a 20 km en un día normal de Colombia, y eso no se
   ve tapado); con lluvia sí se pierde lo lejano */
const bruma = (vis, agua) => lim(vis * (1.45 - 1.1 * suave(.05, .5, agua)), .7, 30);
// Cuánta luz de un faro atraviesa esa agua: al alcance de la vista queda un 2 %
const pasa = (km, vis) => Math.exp(-3.9 * km / Math.max(.3, vis));

function crear({ T, U, mundo }) {
  const u = { eje: { value: new T.Vector3(0, 1, 0) }, ex: { value: new T.Vector3(1, 0, 0) }, ez: { value: new T.Vector3(0, 0, 1) }, cam: { value: new T.Matrix3() }, tan: { value: new T.Vector2(1, 1) }, agua: { value: 0 }, nieve: { value: 0 }, cae: { value: 0 }, zk: { value: 1 }, px: { value: .001 }, cAmb: U.cAmb, cSol: U.cSol, cOp: U.cOp, noche: U.noche };
  /* Cuatro cilindros de gotas alrededor de la cámara, con el eje por donde caen. Así salen bien mires para donde mires: de frente son
     rayas y mirando arriba se abren desde el centro. Con zoom los cilindros se alejan, como enfoca un lente largo */
  const m = new T.ShaderMaterial({ transparent: true, depthWrite: false, depthTest: false, uniforms: u, vertexShader: 'varying vec2 p;void main(){p=position.xy;gl_Position=vec4(position.xy,0.,1.);}',
    fragmentShader: `uniform vec3 eje,ex,ez,cAmb,cSol,cOp;uniform mat3 cam;uniform vec2 tan;uniform float agua,nieve,cae,zk,px,noche;varying vec2 p;
float hz(vec3 q){q=fract(q*vec3(.1031,.1030,.0973));q+=dot(q,q.yzx+33.33);return fract((q.x+q.y)*q.z);}
void main(){vec3 e=normalize(cam*vec3(p*tan,-1.));float c=dot(e,eje),sn=max(length(e-eje*c),.03),co=c/sn,an=atan(dot(e,ex),dot(e,ez))/6.28318+.5,s=0.,can=max(agua,nieve);
 for(int i=0;i<4;i++){float f=float(i),R0=i==0?1.5:i==1?3.6:i==2?8.:17.,R=R0*zk,nc=floor(6.28318/(.05+.012*f)*zk),x=an*nc,ci=floor(x),h=hz(vec3(ci,f*7.,3.)),la=nieve>.01?.5*R0*.2:.95+R0*.11,y=(co*R+cae*(.88+.24*h))/la+h*19.,fi=floor(y),r=hz(vec3(ci,fi,f*13.+1.));
  if(r>can*.62)continue;float an1=6.28318*R/nc,pm=R/sn*px,w=max(nieve>.01?.006:.0011,pm*.62),dx=(fract(x)-.5-(hz(vec3(fi,ci,f))-.5)*.72)*an1,yy=fract(y)*la,l=nieve>.01?.012+pm:.13+.07*r+pm;
  float a=smoothstep(w,w*.25,abs(dx))*smoothstep(0.,l*.3,yy)*smoothstep(l,l*.55,yy)*min(1.,(nieve>.01?.006:.0011)/w*1.9);s+=a*(1.-.1*f);}
 // Casi derecho por donde caen no hay rayas que pintar
 s*=smoothstep(.03,.3,sn);float a=clamp(s*(nieve>.01?.8:.42+.2*can),0.,.6)*(1.-.8*noche);if(a<.004)discard;
 gl_FragColor=vec4(min(vec3(.98),cOp*.55+cAmb*.75+cSol*.12),a);}` });
  const Q = new T.Mesh(new T.PlaneGeometry(2, 2), m); Q.frustumCulled = false; Q.renderOrder = 60; Q.visible = false; mundo.add(Q);

  /* La nube de agua detrás de las ruedas en la pista mojada, y la que sopla el reversible hacia los lados: bolas que nacen donde iba el avión, suben y se quedan */
  const n = 96, g = new T.BufferGeometry(), po = new T.BufferAttribute(new Float32Array(n * 3), 3), da = new T.BufferAttribute(new Float32Array(n * 2), 2); g.setAttribute('position', po); g.setAttribute('da', da);
  const mR = new T.ShaderMaterial({ transparent: true, depthWrite: false, uniforms: { ruido: U.ruido, cAmb: U.cAmb, cSol: U.cSol, noche: U.noche, alto: { value: 1 }, rn: { value: 0 } }, vertexShader: 'attribute vec2 da;uniform float alto;varying float a,s;void main(){a=da.y;s=fract(float(gl_VertexID)*.618);vec4 p=viewMatrix*vec4(position,1.);gl_Position=projectionMatrix*p;gl_PointSize=a<.003?0.:min(1100.,da.x*projectionMatrix[1][1]*alto/max(.01,-p.z));}'.replace('float(gl_VertexID)', 'da.x*9137.'), fragmentShader: 'uniform sampler2D ruido;uniform vec3 cAmb,cSol;uniform float noche;varying float a,s;void main(){vec2 q=gl_PointCoord-.5;float n=texture2D(ruido,q*.3+s).r*.65+texture2D(ruido,q*.9+s*3.).r*.35,b=smoothstep(.5,.06,length(q)+(n-.5)*.5)*a;if(b<.004)discard;gl_FragColor=vec4(min(vec3(.95),(cAmb*1.12+cSol*.35)*(.86+.3*n)*mix(1.,.82,smoothstep(-.1,.5,q.y))),b);}' });
  const N = new T.Points(g, mR); N.frustumCulled = false; N.renderOrder = 12; N.visible = false; mundo.add(N);
  const r = new T.Matrix4(), V = new T.Vector3(); let agua = 0, nieve = 0, vis = 99;
  const yo = { malla: Q, nube: N, get agua() { return agua; }, get nieve() { return nieve; }, get vis() { return vis; },
    /* `c`: lo que da `cuanta`; `vi`: el viento en metros por segundo; `ya` de una vez (sin esperar) */
    paso(c, cam, dt, vi, alto, ya) { const k = ya ? 1 : 1 - Math.exp(-dt / 2.5); agua += (c.agua - agua) * k; nieve += (c.nieve - nieve) * k; if (agua < .004) agua = 0; if (nieve < .004) nieve = 0; const meta = Math.min(99, c.vis); vis = Math.exp(Math.log(vis) + (Math.log(meta) - Math.log(vis)) * k);
      Q.visible = agua + nieve > .01; if (!Q.visible) return; const v = nieve > agua ? 1.3 : 6.2 + 2.6 * agua; u.eje.value.set(-vi.x * .55, v, -vi.z * .55); const rap = u.eje.value.length(); u.eje.value.normalize(); u.ex.value.set(1, 0, 0).addScaledVector(u.eje.value, -u.eje.value.x).normalize(); u.ez.value.crossVectors(u.ex.value, u.eje.value);
      u.cam.value.setFromMatrix4(r.extractRotation(cam.matrixWorld)); const t = Math.tan(cam.fov * Math.PI / 360); u.tan.value.set(t * cam.aspect, t); u.agua.value = agua; u.nieve.value = nieve; u.cae.value = (u.cae.value + rap * dt) % 5000; u.zk.value = Math.pow(Math.max(1, .466 / t), .85); u.px.value = 2 * t / alto; },
    /* `hace(s)`: dónde iba el avión hace `s` segundos {x, y, z, v, r (rumbo), suelo, pot, fr}; `ruedas`: a cuántos km del centro van las de atrás */
    rocio(hace, ruedas, piso, alto, motor) { const A = hace(0); N.visible = agua > .05 && !!A && A.v > 14; if (!N.visible) return; mR.uniforms.alto.value = alto; let hay = false;
      for (let i = 0; i < n; i++) { const e = Math.pow((i + .5) / n, 1.5) * 3.4, q = hace(e), lado = i % 3 === 0 ? 0 : i % 3 === 1 ? 1 : -1; if (!q || !q.suelo || q.v < 14) { da.setXY(i, .001, 0); continue; } hay = true; const k = suave(14, 62, q.v), R = q.r * Math.PI / 180, ba = ruedas + .002 * Math.sin(i * 7.7), rev = q.fr > .3 && q.v > 20 ? 1 : 0, sopla = rev && lado ? (q.v * .75 + 12) * (1 - Math.exp(-e * 1.3)) / 1300 + .004 : 0          /* el reversible la echa hacia adelante: la nube va con el motor y lo pasa cuando el avión frena */, s = (sopla ? .0016 + Math.min(.0062, e * .0042) : .0022 + e * .0032) * (1 + .25 * Math.sin(i * 3.1)), l = lado * (motor * (rev ? .9 : .55)) + .0016 * Math.sin(i * 12.9) * (1 + e), su = .0006 + Math.min(sopla ? .0042 : .009, e * .0034) * k, at = sopla ? -sopla : ba;
        V.set(q.x - Math.sin(R) * at + Math.cos(R) * l, piso + su + s * .25, q.z + Math.cos(R) * at + Math.sin(R) * l); po.setXYZ(i, V.x, V.y, V.z); da.setXY(i, s * 2, .27 * k * Math.sqrt(agua) * Math.exp(-e * .95) * suave(0, .1, e) * (sopla ? 1.5 : 1)); }
      N.visible = hay; po.needsUpdate = da.needsUpdate = true; } };
  return yo;
}

/* Cómo suena. No hay grabación: es lo que hace de verdad. Cada gota da un golpecito (ruido cortísimo) y las que caen en un charco encierran una
   burbuja que pita entre 1.500 y 6.000 Hz. Miles por segundo son el siseo; unas pocas cercanas son las que se distinguen */
function gotas(s, seg, por, azar = Math.random) { const d = new Float32Array(s * seg | 0), N = d.length, n = por * seg | 0;
  for (let i = 0; i < n; i++) { const c = Math.pow(azar(), 7) * .9 + .035, a = azar() * N | 0, burb = azar() < .22; if (burb) { const f = 1500 * Math.pow(4, azar()) / s * 6.28318, l = s * (.004 + .01 * azar()) | 0; for (let k = 0; k < l; k++) d[(a + k) % N] += Math.sin(k * f * (1 + k / l * .12)) * Math.exp(-k / l * 5) * Math.min(1, k / 12) * c * .5; }
    else { const l = s * (.0006 + .0022 * azar()) | 0, q = .25 + .6 * azar(); let p = 0; for (let k = 0; k < l; k++) { p += ((azar() * 2 - 1) - p) * q; d[(a + k) % N] += p * Math.exp(-k / l * 4) * c; } } }
  let m = 0; for (let i = 0; i < N; i++) m += d[i] * d[i]; m = .12 / Math.sqrt(m / N || 1); for (let i = 0; i < N; i++) d[i] = Math.tanh(d[i] * m); return d; }
function sonido(X, salida) {
  const g = X.createGain(), cerca = X.createGain(), fondo = X.createGain(), f = X.createBiquadFilter(), su = X.createBiquadFilter(); g.gain.value = 0; f.type = 'lowpass'; f.frequency.value = 5200; su.type = 'highpass'; su.frequency.value = 240; cerca.connect(g); fondo.connect(f).connect(g); g.connect(su).connect(salida);
  const pone = (seg, por, a, v) => { const b = X.createBuffer(2, X.sampleRate * seg | 0, X.sampleRate), d = gotas(X.sampleRate, seg, por), m = d.length * .43 | 0; b.getChannelData(0).set(d); b.getChannelData(1).set(d.subarray(m)); b.getChannelData(1).set(d.subarray(0, m), d.length - m);          // el otro oído oye lo mismo corrido: hacer dos costaba el doble
     const s = X.createBufferSource(); s.buffer = b; s.loop = true; s.playbackRate.value = v; s.connect(a); s.start(); };
  pone(6, 300, cerca, 1); setTimeout(() => pone(3.7, 2300, fondo, .8), 500);          // de a uno: los dos juntos trababan la imagen
  // El .2 está medido: a todo volumen el aguacero tapaba al avión por 10 a 20 decibeles, y el avión manda
  return { g, paso(agua, avion) { const ya = X.currentTime; g.gain.setTargetAtTime(.2 * Math.pow(agua, .7) * (1 - .35 * lim(avion, 0, 1)), ya, .8); cerca.gain.setTargetAtTime(.5 - .15 * agua, ya, .8); fondo.gain.setTargetAtTime(.15 + .85 * agua, ya, .8); } };
}
const API = { cuanta, bruma, pasa, crear, gotas, sonido };
raiz.Lluvia = API; if (typeof module !== 'undefined') module.exports = API;
})(typeof window !== 'undefined' ? window : globalThis);
