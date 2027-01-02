/* estela.js — La estela que deja un avión alto, vista desde el suelo (solo la cámara en tierra).

   Antes eran dos hilos siempre iguales. Una de verdad cambia con el frío y la humedad de allá arriba y pasa por etapas:
   1. No nace pegada al motor: el vapor tarda media ala en congelarse. Sale un tubo por cada motor.
   2. Entre los 6 y los 22 segundos los dos remolinos de las alas se los tragan: quedan dos tubos, a 0,78 del ancho del avión, que bajan
      casi dos metros por segundo. En un bimotor desde abajo ya parecen uno solo.
   3. Hacia los 75 a 100 segundos los remolinos se ondulan y se tocan (inestabilidad de Crow): quedan anillos y huecos.
   4. En aire seco ahí se acaba, o mucho antes. En aire húmedo se riega y se queda, con costillas de lado a lado.
   Tiempos de Sussmann y Gierens (2001); la forma, comparada con fotos reales. Un bimotor en aire seco: dos hilitos de un kilómetro. */
(function (raiz) {
'use strict';
const RAD = Math.PI / 180, lim = (v, a, b) => Math.max(a, Math.min(b, v)), suave = (a, b, x) => { x = lim((x - a) / (b - a), 0, 1); return x * x * (3 - 2 * x); }, KM = 111.195;

// La presión (pascales) y la temperatura de una atmósfera de libro a esa altura, en km. Solo si el juego no dice el frío
const presion = h => (h < 11 ? 101325 * Math.pow(1 - .0065 * h * 1000 / 288.15, 5.2559) : 22632 * Math.exp(-(h - 11) / 6.3416)), libro = h => (h < 11 ? 15 - 6.5 * h : -56.5);
const vapor = t => 611.2 * Math.exp(17.62 * t / (243.12 + t));          // sobre agua
/* Hasta qué temperatura se forma, a esa altura y con esa humedad (criterio de Schmidt y Appleman, con un motor de hoy). En el trópico el nivel
   350 es tibio y muchas veces no alcanza: eso es de verdad, no una falla. `hr`: humedad sobre el hielo, 1 es saturado */
function critica(h, hr) {
  const G = 1.25 * 1004 * presion(h) / (.622 * 43.2e6 * .65), l = Math.log(Math.max(.01, G - .053)), T = -46.46 + 9.43 * l + .72 * l * l; let c = T;
  for (let i = 0; i < 12; i++) { const u = lim(hr * .62, 0, 1); c = T - Math.max(0, vapor(T) - u * vapor(c)) / G; }          // a -50 °C, saturado de hielo es un 62 % sobre agua
  return c;
}
/* Cuántos segundos dura. En aire seco, cuatro; saturado, se queda. Con cuatro motores hay el doble de hielo: nunca menos de dos minutos */
const DURA = [[.2, 4], [.5, 14], [.7, 32], [.85, 70], [1, 170], [1.1, 900]];
function vida(hr, motores) { let v = hr <= DURA[0][0] ? DURA[0][1] : DURA[DURA.length - 1][1]; for (let i = 1; i < DURA.length; i++) { const [a, x] = DURA[i - 1], [b, y] = DURA[i]; if (hr > a && hr <= b) v = x * Math.pow(y / x, (hr - a) / (b - a)); } return motores > 2 ? Math.max(130, v) : v; }
/* La humedad de arriba no la da el juego. Se deduce: si hay cirros, ese aire está casi saturado (de eso están hechos); si no, va de seco a
   regular. Además viene a parches de unos 60 km, por eso una misma estela tiene pedazos largos y cortos. El parche es siempre el mismo para
   ese lugar y esa hora. Sin cirros nunca llega a quedarse */
const azar = (x, y) => { const s = Math.sin(x * 127.1 + y * 311.7) * 43758.5453; return s - Math.floor(s); };
function parche(lat, lon, hora) { const x = lon * 1.8 + hora * .7, y = lat * 1.8, i = Math.floor(x), j = Math.floor(y), u = suave(0, 1, x - i), v = suave(0, 1, y - j); return (azar(i, j) * (1 - u) + azar(i + 1, j) * u) * (1 - v) + (azar(i, j + 1) * (1 - u) + azar(i + 1, j + 1) * u) * v; }
const HIELO = { ci: 1, cc: 1.02, cs: 1.14, yunque: 1.2 };
function humedad(capas, lat, lon, hora) { const c = Math.max(0, ...(capas || []).map(q => HIELO[q.g] || 0)), p = parche(lat, lon, hora || 0); return c ? c - .12 + .3 * p : .28 + .62 * p; }

/* Cómo es el pedazo que tiene `e` segundos, con los remolinos a `b0` metros uno del otro. En metros: `r`, el radio de cada tubo, que crece y
   después se adelgaza, porque el remolino aprieta lo suyo y el resto se queda arriba; `junta`, 0 cuando sale de los motores y 1 cuando ya es de
   los remolinos; `cae`, lo que ha bajado; `rie`, el radio de lo regado, que se queda arriba */
const CAE = 1.7, etapa = (e, hr, b0 = 28) => ({ r: mezcla(1.1 + 3 * Math.sqrt(Math.min(e, 60)), b0 * .25 + .05 * Math.max(0, e - 90), suave(22, 70, e)), junta: suave(6, 22, e), cae: CAE * Math.min(e, 105), rie: 14 + Math.pow(Math.max(0, e - 15), .92) * lim(.35 + 1.1 * (hr - .8), .35, 1) }), mezcla = (a, b, t) => a + (b - a) * t;

const N = 190, TOPE = 620;
function crear({ T, U, CIELO, afuera, mundo, motores, ancho }) {
  const mo = (motores && motores.length ? motores : [[-9.3, 0, 0], [9.3, 0, 0]]).map(m => m[0]).slice(0, 4), b0 = ancho * 785;          // ancho, en km
  const g = new T.BufferGeometry(), at = n => { const a = new T.BufferAttribute(new Float32Array(N * 2 * n), n); a.setUsage(T.DynamicDrawUsage); return a; }, P = at(3), K = at(4), H = at(4), G = at(4), I = []; for (let i = 0; i < N - 1; i++) { const a = i * 2; I.push(a, a + 1, a + 2, a + 2, a + 1, a + 3); }
  for (const [n, a] of [['position', P], ['qk', K], ['qh', H], ['qg', G]]) g.setAttribute(n, a); g.setIndex(I);
  /* Una sola cinta mira siempre a la cámara, y los tubos se dibujan adentro con cuentas: dos o cuatro cintas separadas no pueden
     enrollarse ni ondularse, y costaban más. qk: metros de lado, edad, kilómetros de camino, sol de lado. qh: cuánto se ve de lo que está a
     los lados y de lo que está arriba, qué tan de punta se mira, y si alcanzó a nacer. qg: radio, lo regado, vida y cuánto ha bajado */
  const m = afuera(new T.ShaderMaterial({ transparent: true, depthWrite: false, side: T.DoubleSide, uniforms: Object.assign({ b0: { value: b0 }, mx: { value: new T.Vector4(...[0, 1, 2, 3].map(i => (mo[i] === undefined ? 1e5 : mo[i]))) } }, U),
    vertexShader: 'attribute vec4 qk,qh,qg;varying vec4 K,H,G;varying vec3 w,k;void main(){w=position;K=qk;H=qh;G=qg;k=vec3(0.);gl_Position=projectionMatrix*viewMatrix*vec4(position,1.);}',
    fragmentShader: CIELO + `uniform vec3 sAlto;uniform float sPeso,b0;uniform vec4 mx;varying vec3 w,k;varying vec4 K,H,G;
float tubo(float x,float r,float n){return smoothstep(1.,.18,abs(x)/r+(n-.5)*1.05);}
void main(){float e=K.y,s=K.z,x=K.x,r=G.x,ju=smoothstep(6.,22.,e),vi=G.z;
 float gr=fb(vec2(s*9.,x*.006+3.)),me=fb(vec2(s*46.,x*.05)),fi=fb(vec2(s*170.,x*.19)),n=mix(mix(fi,me,smoothstep(2.,14.,e)),gr*.5+me*.5,smoothstep(50.,110.,e));
 // Los remolinos: se ondulan, se tocan y se cortan
 float lo=fb(vec2(s*1.9,7.5)),fo=6.28318*s*1000./(b0*8.)+(fb(vec2(s*1.1,.5))-.5)*16.+(fb(vec2(s*3.7,2.5))-.5)*5.,o=cos(fo),am=exp(min(0.,(e-72.-100.*(lo-.5))/12.)),co=1.-smoothstep(.72,1.,am)*smoothstep(72.,92.,e)*smoothstep(-.1,.45,o+(me-.5)*.9+(lo-.5)*1.6);
 float se=b0*.5*(1.-.96*am*o),al=b0*.34*am*o*H.y+(fb(vec2(s*6.,11.5))-.5)*b0*.5*smoothstep(50.,110.,e),d=0.,la=0.,a;
 for(int i=0;i<4;i++){float m=i==0?mx.x:i==1?mx.y:i==2?mx.z:mx.w;if(m>9e4)break;float q=x-mix(m,sign(m)*se,ju)*H.x-al;a=tubo(q,r,n);d+=a*(mx.z>9e4?1.:.72);la+=a*q/r;}
 d*=mix(1.9,1.,smoothstep(3.,40.,e))*co*(.5+n)*mix(1.,clamp(me*3.4-.75,.15,1.6),smoothstep(55.,90.,e));
 // Lo regado: se queda a la altura por donde pasó el avión, con costillas de lado a lado
 float y=(x-G.w*H.y)/G.y,co2=fb(vec2(s*13.+y*.5,y*.35)),re=smoothstep(1.,.05,abs(y)+(gr-.5)*.7)*smoothstep(18.,95.,e)*mix(.42,.95,smoothstep(150.,500.,vi))*(.35+1.3*smoothstep(.3,.68,co2*.6+me*.4))*(.8+.35*o);
 float fin=1.-smoothstep(vi*.5,vi,e*(.72+.56*gr)),nace=smoothstep(.06,.32,e);
 float op=(d*1.5+re*.85)*fin*nace*H.w;a=1.-exp(-op*H.z);if(a<.004)discard;
 vec3 v=w-cameraPosition;float L=length(v);v/=L;
 // Los bultos: cada uno con su lado al sol; y de cara al sol el hielo encandila
 float bu=1.+(n-.5)*.75+.3*clamp(la/max(d,.3),-1.,1.)*K.w,de=.5*pow(max(dot(v,sol),0.),7.);
 vec3 c=cAmb*1.18+mix(cSol*(1.-noche),sAlto,sPeso)*(.8*bu+de);c=mix(c,cielo(v),clamp(1.-exp(-L/110.),0.,.9));gl_FragColor=vec4(c,clamp(a*.92,0.,1.));}` }));
  const M = new T.Mesh(g, m); M.frustumCulled = false; M.renderOrder = 6; M.visible = false; mundo.add(M);
  // Por dónde ha pasado, solo para el vuelo de verdad: [x, z, alto, km recorridos]. En coordenadas del mapa, porque el mundo se corre
  const H0 = []; let va = 0, S = 0, tope = 60; const b = new T.Vector3(), c = new T.Vector3(), ta = new T.Vector3(), la = new T.Vector3(), Y = new T.Vector3(0, 1, 0), pts = Array.from({ length: N }, () => ({ x: 0, y: 0, z: 0, hr: 0, f: 0, e: 0 }));
  const yo = { malla: M, dura: 0, nace: false, limpiar() { H0.length = 0; va = 0; },
    /* `o.atras(e)`: dónde iba hace `e` segundos {lat, lon, alt}, o null para que lo recuerde sola. `o.mundo(lat, lon)`: [x, z] en km.
       `o.temp`: el frío donde va; `o.hr(lat, lon)`: la humedad; `o.viento`: {x, z} en km por segundo */
    paso(A, AV, cam, o) {
      const v = Math.max(.05, A.v / 1000), T0 = o.temp == null ? libro(A.alt) + 4 : o.temp; M.visible = A.alt > 5 && T0 < -28; if (!M.visible) { yo.dura = 0; H0.length = 0; return; }
      if (!o.atras) { const u = H0[H0.length - 1], cs = Math.cos(A.lat * RAD); if (!u) { H0.push([A.lat, A.lon, A.alt, 0]); va = 0; S = 0; } else { const d = Math.hypot((A.lat - u[0]) * KM, (A.lon - u[1]) * KM * cs); if (d > 6) { H0.length = 0; return; } S = u[3] + d; if (d > .2) { H0.push([A.lat, A.lon, A.alt, S]); if (H0.length > 1200) H0.shift(); } } } else S = o.S;
      // Lo que pasó antes de abrir la página no se sabe: se supone que venía derecho
      const donde = e => { if (o.atras) return o.atras(e); const d = S - e * v; let i = H0.length - 1; if (i < 0) return A; if (d >= H0[i][3]) { const u = H0[i], k = S > u[3] ? (d - u[3]) / (S - u[3]) : 1; return { lat: u[0] + (A.lat - u[0]) * k, lon: u[1] + (A.lon - u[1]) * k, alt: u[2] + (A.alt - u[2]) * k }; } while (i > 0 && H0[i][3] > d) i--; const p = H0[i], q = H0[i + 1]; if (d >= p[3] && q) { const k = (d - p[3]) / (q[3] - p[3]); return { lat: p[0] + (q[0] - p[0]) * k, lon: p[1] + (q[1] - p[1]) * k, alt: p[2] + (q[2] - p[2]) * k }; }
        const f = d - p[3], r = A.rumbo * RAD; return { lat: p[0] + Math.cos(r) * f / KM, lon: p[1] + Math.sin(r) * f / KM / Math.cos(p[0] * RAD), alt: p[2] }; };
      let hasta = 0; const W = o.viento || { x: 0, z: 0 };
      for (let i = 0; i < N; i++) { const e = Math.pow(i / (N - 1), 2.1) * tope, q = donde(e), [x, z] = o.mundo(q.lat, q.lon), p = pts[i], hr = o.hr(q.lat, q.lon); p.e = e; p.hr = hr; p.vi = vida(hr, mo.length); p.f = suave(-.3, 1.2, critica(q.alt, hr) - (T0 + 6.5 * (A.alt - q.alt))); p.x = x + W.x * e; p.z = z + W.z * e; p.y = q.alt; if (p.f > .02 && e < p.vi) hasta = Math.max(hasta, e); }
      yo.nace = pts[0].f > .3; yo.dura = hasta; const meta = lim(Math.max(hasta * 1.25, 12), 12, TOPE); tope = hasta >= tope * .97 ? Math.min(TOPE, tope * 1.3 + 2) : tope + (meta - tope) * .2; if (!hasta) { M.visible = false; return; }
      const px = 2 * Math.tan(cam.fov * RAD / 2) / (o.alto || 820) * 1000, ry = o.ruedas || 0;
      for (let i = 0; i < N; i++) { const p = pts[i], q = pts[Math.min(N - 1, i + 1)], a = pts[Math.max(0, i - 1)], t = etapa(p.e, p.hr, b0); ta.set(a.x - q.x, (a.y - q.y), a.z - q.z).normalize(); la.crossVectors(ta, Y).normalize();
        b.set(p.x, p.y + ry - (t.cae + 1.5) / 1000, p.z).addScaledVector(ta, .004 * (i ? 0 : 1)); c.copy(b).sub(cam.position); const L = c.length(); c.multiplyScalar(1 / L); const de = Math.abs(c.dot(ta)), pu = Math.sqrt(Math.max(.0004, 1 - de * de)); c.cross(ta).multiplyScalar(1 / pu);
        // Lo que mide menos que un punto de la pantalla se engorda hasta un punto y se aclara lo mismo
        const pm = L * px * .85, r = Math.max(t.r, pm), rie = Math.max(t.rie, pm), pl = c.dot(la), pa = c.dot(Y), me = Math.max(Math.max(...mo.map(Math.abs)) * (1 - t.junta) + b0 * t.junta, 1) * Math.abs(pl) + b0 * (.35 * Math.abs(pa) + .3) + r * 1.6, w = Math.max(me, p.e > 15 ? Math.abs(t.cae * pa) + rie * 1.4 : 0), k = i * 2;
        for (const s of [0, 1]) { const l = s ? w : -w, j = k + s; P.setXYZ(j, b.x + c.x * l / 1000, b.y + c.y * l / 1000, b.z + c.z * l / 1000); K.setXYZW(j, l, p.e, S - p.e * v, c.dot(U.sol.value)); H.setXYZW(j, pl, pa, Math.min(3.2, Math.pow(1 / pu, .8)) * Math.pow(t.r / r, .75), p.f); G.setXYZW(j, r, rie, p.vi, t.cae); } }
      P.needsUpdate = K.needsUpdate = H.needsUpdate = G.needsUpdate = true; } };
  return yo;
}
const API = { presion, libro, critica, vida, parche, humedad, etapa, crear };
raiz.Estela = API; if (typeof module !== 'undefined') module.exports = API;
})(typeof window !== 'undefined' ? window : globalThis);
