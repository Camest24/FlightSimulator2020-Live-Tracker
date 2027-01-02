/* ala.js — El ala que se dobla y el vapor que le sale (solo la cámara en tierra).
   Nada se mueve pieza por pieza: cada punto del avión sube según qué tan lejos del cuerpo está. Así el motor, los flaps, los frenos y las luces
   van siempre pegados al ala, en cualquier avión, sin tener que saber cómo se llaman sus piezas. */
(function (raiz) {
'use strict';
const lim = (v, a, b) => Math.max(a, Math.min(b, v)), suave = (a, b, x) => { x = lim((x - a) / (b - a), 0, 1); return x * x * (3 - 2 * x); };
/* Metros que sube la punta entre parado y volando, y cuántas veces por segundo se mece. Aproximados: el ala de carbono del 787 es la que más
   dobla, y la del ATR, corta y derecha, casi nada */
const FLEX = { a320: [1.5, 1.9], a330: [2.9, 1.15], b738: [1.5, 1.9], b788: [3.6, 1.1], b748: [3, 1.05], b77w: [3.3, 1.05], at76: [.6, 2.7], e170: [.9, 2.3] };
const ala = id => { const [sube, ritmo] = FLEX[String(id).slice(0, 4)] || FLEX.a320; return { sube, ritmo }; };
// Dónde empieza a doblar, hasta dónde llega y desde dónde es cola (esa no se toca), en metros. Del json del avión
const medidas = caja => { const m = Math.max(Math.abs(caja[0][0]), caja[1][0]); return { x0: m * .18, x1: m, cola: caja[0][2] * .62 }; };
const sube = (m, x, z) => { if (z < m.cola && Math.abs(x) < m.x1 * .45) return 0; const k = lim((Math.abs(x) - m.x0) / (m.x1 - m.x0), 0, 1.1); return k * k; };
/* Cuánto carga el ala: 0 parado, 1 volando parejo. En la carrera crece con la velocidad, y los frenos de aire se la quitan al tocar.
   `dvz`: lo que cambia la subida, en m/s²: ahí vienen las ráfagas, el planchazo y el golpe de llegada */
const carga = (a, vr, dvz) => (a.suelo ? Math.min(1, Math.pow(a.v / vr, 2)) * (1 - .75 * (a.frenos || 0)) : lim(1 / Math.max(.5, Math.cos((a.banqueo || 0) * Math.PI / 180)) + dvz / 9.81, .35, 1.8));
// Un resorte: se pasa un poco, se devuelve y se calma. Va a pasos cortos para que se mueva igual a 40 cuadros que a 180
function resorte(ritmo) {
  const w = ritmo * 6.28318; let f = null, vf = 0, vz = null, dv = 0, n = 0;
  return { get n() { return n; }, get f() { return f || 0; }, quieto(a, vr) { n = f = carga(a, vr, 0); vf = 0; return f; },
    paso(a, vr, dt, t) { dt = lim(dt, 0, .1); if (f === null) this.quieto(a, vr); if (!dt) return f;
      const d = vz === null ? 0 : lim(((a.vz || 0) - vz) / dt, -12, 12); vz = a.vz || 0; dv += (d - dv) * (1 - Math.exp(-dt / .12)); n = carga(a, vr, dv);
      const mece = a.v > 5 ? .035 * Math.min(1, a.v / 60) * (Math.sin(t * 5.3) * Math.sin(t * .71) + .6 * Math.sin(t * 8.9 + 2) * Math.sin(t * 1.13)) : 0;
      for (let q = dt; q > 1e-5;) { const h = Math.min(q, 1 / 120); q -= h; vf += ((n + mece - f) * w * w - vf * 2 * .2 * w) * h; f += vf * h; } return f; } };
}
// De la carga a metros en la punta. El modelo viene a medio doblar: parado cuelga un poco y volando se arquea
const punta = (f, sube) => sube * (.72 * f - .25);

const GLSL = 'uniform mat4 avI;uniform vec3 avU;uniform vec4 alaM;uniform float alaF;float dobla_(vec3 o){vec4 q=avI*(modelMatrix*vec4(o,1.));float x=abs(q.x),k=clamp((x-alaM.x)/(alaM.y-alaM.x),0.,1.1);return q.z<alaM.z&&x<alaM.y*.45?0.:k*k*alaF;}\n';
/* Le pone la curva a un material de three. La sombra usa otro material y lleva la misma: si no, el ala se hacía sombra a sí misma corrida */
const enShader = (s, u) => { Object.assign(s.uniforms, u); s.vertexShader = s.vertexShader.replace('#include <common>', GLSL + '#include <common>').replace('#include <project_vertex>', '#include <project_vertex>\nvec3 sb_=avU*dobla_(transformed);mvPosition.xyz+=mat3(viewMatrix)*sb_;gl_Position=projectionMatrix*mvPosition;').replace('#include <worldpos_vertex>', '#include <worldpos_vertex>\n#if defined(USE_ENVMAP)||defined(DISTANCE)||defined(USE_SHADOWMAP)\nworldPosition.xyz+=sb_;\n#endif'); return s; };

/* Qué tan húmedo está el aire para que se vea el vapor, de 0 a 1: lloviendo, dentro de una nube o con el rocío pegado a la temperatura */
const humedo = (agua, seco, nube) => Math.max(agua > .02 ? .95 : 0, nube ? 1 : 0, seco === null ? 0 : .9 * suave(3, 1, seco));
// {hilo: de la punta de los flaps, manto: la nube que se pega encima del ala cuando carga más de la cuenta}
const vapor = (a, n, h) => { if (a.suelo || a.v < 45 || h < .05) return { hilo: 0, manto: 0 }; return { hilo: h * suave(.08, .5, a.flaps) * suave(.7, 1.05, n), manto: h * suave(1.06, 1.35, n) }; };

function crearVapor({ T, U, mundo }) {
  const N = 18, p = [], ix = []; for (let s = 0; s < 2; s++) for (let i = 0; i <= N; i++) for (const l of [-1, 1]) { const k = p.length / 3; p.push(s, i / N, l); if (i < N && l < 0) ix.push(k, k + 1, k + 3, k, k + 3, k + 2); }
  const g = new T.BufferGeometry(); g.setAttribute('position', new T.Float32BufferAttribute(p, 3)); g.setIndex(ix); const u = { ruido: U.ruido, cAmb: U.cAmb, cSol: U.cSol, P: { value: [new T.Vector3(), new T.Vector3()] }, D: { value: new T.Vector3() }, px: { value: 0 }, f: { value: 0 }, t: { value: 0 } };
  const m = new T.ShaderMaterial({ transparent: true, depthWrite: false, side: T.DoubleSide, uniforms: u, vertexShader: 'uniform vec3 P[2];uniform vec3 D;uniform float px,t;varying vec2 k;varying float s,fi;void main(){s=position.x;k=position.yz;vec3 c=(s<.5?P[0]:P[1])+D*k.x*.085;c.y+=.0006*k.x*sin(k.x*9.-t*7.+s*2.);vec3 v=c-cameraPosition;float an=.00016+.0007*k.x,mi=length(v)*px;fi=min(1.,an/mi);c+=normalize(cross(D,v))*k.y*max(an,mi);gl_Position=projectionMatrix*viewMatrix*vec4(c,1.);}',
    fragmentShader: 'uniform sampler2D ruido;uniform vec3 cAmb,cSol;uniform float f,t;varying vec2 k;varying float s,fi;void main(){float n=texture2D(ruido,vec2(k.x*1.3-t*1.9,s*.37+k.y*.03)).r,a=f*fi*(1.-k.y*k.y)*pow(1.-k.x,1.5)*smoothstep(0.,.03,k.x)*smoothstep(.3,.6,n+.12);if(a<.004)discard;gl_FragColor=vec4(min(vec3(.97),cAmb+cSol*.55),a*.85);}' });
  const M = new T.Mesh(g, m); M.frustumCulled = false; M.renderOrder = 12; M.visible = false; mundo.add(M);
  // El manto: copos pegados encima del ala que aparecen y se van en un parpadeo
  const C = 13, gp = new T.BufferGeometry(), po = new Float32Array(C * 6), da = new Float32Array(C * 4); gp.setAttribute('position', new T.BufferAttribute(po, 3)); gp.setAttribute('da', new T.BufferAttribute(da, 2)); const um = { ruido: U.ruido, cAmb: U.cAmb, cSol: U.cSol, alto: { value: 1 } };
  const mp = new T.ShaderMaterial({ transparent: true, depthWrite: false, uniforms: um, vertexShader: 'attribute vec2 da;uniform float alto;varying vec2 k;void main(){k=da;vec4 p=viewMatrix*vec4(position,1.);gl_Position=projectionMatrix*p;gl_PointSize=min(500.,da.x*projectionMatrix[1][1]*alto/max(.01,-p.z));}', fragmentShader: 'uniform sampler2D ruido;uniform vec3 cAmb,cSol;varying vec2 k;void main(){vec2 q=gl_PointCoord-.5;float n=texture2D(ruido,q*.3+fract(k.y*17.)).r,a=smoothstep(.5,.05,length(q*vec2(1.,1.7))+(n-.5)*.4)*k.y;if(a<.004)discard;gl_FragColor=vec4(min(vec3(.97),cAmb+cSol*.6),a);}' });
  const MP = new T.Points(gp, mp); MP.frustumCulled = false; MP.renderOrder = 12; MP.visible = false; mundo.add(MP);
  const a = new T.Vector3();
  /* `o`: {hilo, manto, AV, atras (hacia dónde queda el camino, unitario), puntas: [[x,y,z],…] de los flaps, raiz: [x,y,z], lado: [x,y,z] de la punta del ala, sube(x,z) metros, fov, alto, t} */
  return { M, MP, paso(o) { M.visible = o.hilo > .01; MP.visible = o.manto > .01; if (!M.visible && !MP.visible) return;
    const pon = (x, y, z) => a.set(x, y + o.sube(x, z), z).applyMatrix4(o.AV.matrixWorld);
    if (M.visible) { o.puntas.forEach((q, i) => u.P.value[i].copy(pon(...q))); u.D.value.copy(o.atras); u.f.value = o.hilo; u.t.value = o.t % 500; u.px.value = Math.tan(o.fov * Math.PI / 360) / o.alto * 1.4; }
    if (MP.visible) { um.alto.value = o.alto / 2; for (let s = 0; s < 2; s++) for (let i = 0; i < C; i++) { const n = s * C + i, k = .06 + .6 * i / C, la = s ? 1 : -1, q = pon(la * (o.raiz[0] + (o.lado[0] - o.raiz[0]) * k), o.raiz[1] + (o.lado[1] - o.raiz[1]) * k + .5, o.raiz[2] + (o.lado[2] - o.raiz[2]) * k); po.set([q.x, q.y, q.z], n * 3); const b = .5 + .5 * Math.sin(o.t * (9 + i % 5) + i * 2.3 + s); da[n * 2] = .0032 + .0022 * ((i * 7) % 5) / 5; da[n * 2 + 1] = o.manto * .5 * (1 - k * .8) * (.35 + .65 * b); } gp.attributes.position.needsUpdate = gp.attributes.da.needsUpdate = true; } } };
}
const API = { FLEX, ala, medidas, sube, carga, resorte, punta, enShader, humedo, vapor, crearVapor };
raiz.Ala = API; if (typeof module !== 'undefined') module.exports = API;
})(typeof window !== 'undefined' ? window : globalThis);
