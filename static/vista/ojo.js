/* ojo.js — Cosas de la luz que casi nunca están, y mientras no están no cuestan nada (solo la cámara en tierra): el lente que se acomoda al
   mirar al sol, el arcoíris, el estrobo que prende la nube por dentro y las luces PAPI de la pista. */
(function (raiz) {
'use strict';
const RAD = Math.PI / 180, lim = (v, a, b) => Math.max(a, Math.min(b, v)), suave = (a, b, x) => { x = lim((x - a) / (b - a), 0, 1); return x * x * (3 - 2 * x); };
/* Cuánto le pega el sol al lente, de 0 a 1. `ang`: grados entre el centro de la imagen y el sol; `el`: lo alto que va */
const encandila = (ang, el, tapado, noche) => suave(44, 11, ang) * suave(-1, 2, el) * (1 - .45 * suave(20, 60, el)) * (1 - lim(tapado * 1.25, 0, 1)) * (1 - lim(noche * 2, 0, 1));
/* El arcoíris: lluvia fina o recién pasada, sol por debajo de 42 grados y cielo sin cerrar. `mojado`: la pista sigue mojada un rato después */
const arco = (agua, mojado, el, cubre, noche) => Math.max(suave(.02, .1, agua) * (1 - suave(.45, .75, agua)), agua < .02 ? .6 * suave(.15, .6, mojado) : 0) * suave(.5, 3, el) * suave(41, 30, el) * (1 - suave(.7, .85, cubre)) * (1 - lim(noche * 2, 0, 1));
/* Las cuatro luces PAPI de una cabecera, de la más pegada a la pista a la de más afuera. Cada una es blanca si la miras por encima de su ángulo y
   roja por debajo. A ras de piso se ven las cuatro rojas: así es. Alumbran hacia el que llega; por los lados se apagan. {c, cd} */
const ANG = [3.5, 3.17, 2.83, 2.5];
function papi(i, d, alto, frente) { const g = Math.atan2(alto, Math.max(1, d)) / RAD, k = suave(-.05, .05, g - ANG[i]); return { c: [1, .16 + .8 * k, .1 + .78 * k], cd: 15000 * (suave(.9, .985, frente) + .012 * suave(.2, .8, frente)) }; }
// Dónde van, en metros del aeropuerto: a la izquierda de la pista, 300 m adentro. De pistas con luz y de más de 1.200 m
function dondePapi(pistas) { const r = []; for (const p of pistas || []) { const [a, b] = p.cab, L = Math.hypot(b.p[0] - a.p[0], b.p[1] - a.p[1]); if (!p.luz || L < 1200) continue; for (const [c, o] of [[a, b], [b, a]]) { const ux = (o.p[0] - c.p[0]) / L, uz = (o.p[1] - c.p[1]) / L, k = (c.corr || 0) + 300; r.push({ u: [ux, uz], l: [0, 1, 2, 3].map(i => { const m = p.w / 2 + 15 + i * 9; return [c.p[0] + ux * k + uz * m, c.p[1] + uz * k - ux * m]; }) }); } } return r; }

function crear({ T, U, mundo }) {
  /* El lente no se acomoda de una: primero todo se quema un instante y después oscurece. Un velo encima multiplica la imagen; alrededor del sol no
     oscurece, o el disco quedaba gris. Va debajo de las luces del avión */
  const uv = { k: { value: 1 }, so: { value: new T.Vector3() }, ta: { value: new T.Vector2() } }, velo = new T.Mesh(new T.PlaneGeometry(2, 2), new T.ShaderMaterial({ transparent: true, depthTest: false, depthWrite: false, blending: T.CustomBlending, blendSrc: T.DstColorFactor, blendDst: T.SrcColorFactor, uniforms: uv, vertexShader: 'uniform vec2 ta;varying vec3 d;void main(){d=vec3(position.xy*ta,-1.);gl_Position=vec4(position.xy,0.,1.);}', fragmentShader: 'uniform float k;uniform vec3 so;varying vec3 d;void main(){float a=1.-dot(normalize(d),so);gl_FragColor=vec4(vec3(.5*mix(k,max(1.,k),exp(-a*150.))),1.);}' }));
  velo.frustumCulled = false; velo.renderOrder = 28; velo.visible = false; mundo.add(velo); let va = null, lento = 0;
  // El arco es una faja de 30 a 55 grados alrededor del punto contrario al sol, a kilómetro y medio: el avión y el morro cercanos lo tapan
  const P = [], I = [], n = 72; for (let i = 0; i <= n; i++) for (const g of [30, 55]) { const k = P.length / 3; P.push(Math.cos(i / n * 6.28319) * Math.sin(g * RAD), Math.sin(i / n * 6.28319) * Math.sin(g * RAD), Math.cos(g * RAD)); if (i < n && g === 30) I.push(k, k + 1, k + 3, k, k + 3, k + 2); }
  const ga = new T.BufferGeometry(); ga.setAttribute('position', new T.Float32BufferAttribute(P, 3)); ga.setIndex(I); const ua = { eje: { value: new T.Vector3() }, f: { value: 0 }, cSol: U.cSol, ruido: U.ruido };
  const iris = new T.Mesh(ga, new T.ShaderMaterial({ transparent: true, depthWrite: false, side: T.DoubleSide, blending: T.CustomBlending, blendSrc: T.OneFactor, blendDst: T.OneMinusSrcColorFactor, uniforms: ua, vertexShader: 'varying vec3 d;void main(){vec4 w=modelMatrix*vec4(position,1.);d=w.xyz-cameraPosition;gl_Position=projectionMatrix*viewMatrix*w;}',
    fragmentShader: `uniform vec3 eje,cSol;uniform float f;uniform sampler2D ruido;varying vec3 d;vec3 tono(float x){vec3 q=(vec3(x)-vec3(.84,.53,.14))/vec3(.3,.23,.22);return exp(-q*q);}
void main(){vec3 e=normalize(d);float g=degrees(acos(clamp(dot(e,eje),-1.,1.)));vec3 c=tono((g-40.4)/2.1)*.25+tono((53.6-g)/3.2)*.065+vec3(.045)*smoothstep(30.,40.,g)*smoothstep(41.5,40.,g);
 c*=f*min(vec3(1.),cSol*1.15+.15)*smoothstep(-.06,.03,e.y)*(.65+.7*texture2D(ruido,vec2(atan(e.x,-e.z)*.11,e.y*.3)).r);gl_FragColor=vec4(c,1.);}` }));
  iris.frustumCulled = false; iris.renderOrder = 27; iris.visible = false; mundo.add(iris); const Z = new T.Vector3(0, 0, 1);
  // El estrobo y la baliza adentro de una nube: no se ve la lámpara, se prende la nube entera
  const ub = { c: { value: new T.Vector3() }, px: U.ruido }, bola = new T.Mesh(new T.PlaneGeometry(1, 1), new T.ShaderMaterial({ transparent: true, depthWrite: false, blending: T.CustomBlending, blendSrc: T.OneFactor, blendDst: T.OneMinusSrcColorFactor, uniforms: ub, vertexShader: 'varying vec2 p;void main(){p=position.xy*2.;gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.);}', fragmentShader: 'uniform vec3 c;uniform sampler2D px;varying vec2 p;void main(){float r=length(p);if(r>1.)discard;float a=(exp(-r*4.5)*.8+.2*(1.-r)*(1.-r))*smoothstep(1.,.6,r)*(.55+.9*texture2D(px,p*.23).r);gl_FragColor=vec4(c*a,1.);}' })); bola.frustumCulled = false; bola.renderOrder = 28; bola.visible = false; mundo.add(bola);
  const v = new T.Vector3();
  return { velo, iris, bola,
    lente(o) { const c = v.copy(o.sol).transformDirection(o.cam.matrixWorldInverse), s = o.real ? encandila(Math.acos(lim(-c.z, -1, 1)) / RAD, Math.asin(lim(o.sol.y, -1, 1)) / RAD, o.tapado, o.noche) : 0; if (va === null || !o.dt) lento = s; va = s; lento += (s - lento) * (1 - Math.exp(-o.dt / (s > lento ? .7 : 1.5))); const ta = o.tapa || 0, k = (1 - .36 * lento + .3 * Math.max(0, s - lento)) * (1 - .45 * ta); velo.visible = Math.abs(k - 1) > .006; if (velo.visible) { uv.k.value = k; uv.so.value.copy(c); if (ta > .2) uv.so.value.set(0, 0, 1);          /* tapado no hay sol que dejar claro */ const t = Math.tan(o.cam.fov * RAD / 2); uv.ta.value.set(t * o.cam.aspect, t); } return k; },
    arco(f, sol, cam) { iris.visible = f > .01; if (!iris.visible) return; ua.f.value = f; ua.eje.value.copy(sol).negate(); iris.quaternion.setFromUnitVectors(Z, ua.eje.value); iris.position.copy(cam.position); iris.scale.setScalar(1.6); },
    // `nube`: qué tanta nube tiene encima (0 a 1); `destello` y `rojo`: cuánto están prendidos en este instante
    nube(AV, cam, nube, destello, rojo, oscuro) { const a = nube * destello * oscuro, b = nube * rojo * oscuro * .55; bola.visible = a + b > .01; if (!bola.visible) return; ub.c.value.set(a * .8 + b, a * .87 + b * .12, a + b * .06); bola.position.copy(AV.position); bola.quaternion.copy(cam.quaternion); bola.scale.setScalar(.42); } };
}
const API = { encandila, arco, papi, dondePapi, crear };
raiz.Ojo = API; if (typeof module !== 'undefined') module.exports = API;
})(typeof window !== 'undefined' ? window : globalThis);
