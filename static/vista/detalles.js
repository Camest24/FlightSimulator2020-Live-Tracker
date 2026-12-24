/* detalles.js — Cosas que pasan de vez en cuando en un vuelo de verdad (vista de pasajero, solo con el vuelo real).

   El usuario las pidió como sorpresa: no se anuncian en ningún menú ni en la ayuda. Cada una depende de lo que
   hace el avión y casi todo el tiempo no existe: si no está pasando, no se dibuja y no cuesta. */
(function (raiz) {
'use strict';
const lim = (x, a, b) => Math.max(a, Math.min(b, x)), suave = (a, b, x) => { x = lim((x - a) / (b - a), 0, 1); return x * x * (3 - 2 * x); };

// ---- Cuándo pasa cada cosa. Lógica pura, con las lecturas de /api/ventanilla
// Solo caen cuando el avión se va al suelo de verdad: bajando a más de 6.500 pies por minuto, o a 25 segundos de tocar
// tierra a una velocidad que no es de aterrizar. Un viraje cerrado o un bache no las sueltan. Con una emergencia
// declarada basta con bajar a toda. Si el avión se recupera, a los 25 segundos se guardan
const CAIDA = 6500, CAIDA_EMERGENCIA = 3500, CALMA_S = 25;
function mascaras() {
  let desde = null, bien = null, fuera = false;
  return (d, ahora, emergencia) => {
    if (!d || d.pausado) return fuera; if (d.suelo) { desde = bien = null; return (fuera = false); }
    const vs = d.vs || 0, mal = vs < -(emergencia ? CAIDA_EMERGENCIA : CAIDA) || vs < -3000 && d.agl != null && d.agl / -vs * 60 < 25;
    if (mal) { bien = null; if (desde === null) desde = ahora; if (ahora - desde > 2.5) fuera = true; }
    else { desde = null; if (fuera && vs > -2500) { if (bien === null) bien = ahora; if (ahora - bien > CALMA_S) { fuera = false; bien = null; } } else bien = null; }
    return fuera;
  };
}
// Lo que se oye al llegar. Devuelve qué suena ahora: 'aplauso' si tocaste suave, 'mensajes' cuando los celulares vuelven
// a tener señal y 'hebillas' cuando se apaga la señal de cinturones parado en la puerta
function llegada() {
  let ant = null, aire = 0, vs = 0, toque = null, hecho = {};
  return (d, ahora) => {
    const suena = []; if (!d || d.pausado) return suena; if (ant && Math.abs((ant.lat || 0) - (d.lat || 0)) > .3) { ant = null; aire = 0; toque = null; }      // teletransporte
    if (!d.suelo) { if (ant && !ant.suelo) aire += Math.min(2, Math.max(0, ahora - ant.ahora)); vs = d.vs || 0; if (toque !== null && ahora - toque > 20) toque = null; }
    else { if (ant && !ant.suelo && aire > 120) { toque = ahora; hecho = {}; aire = 0; }
      if (toque !== null) { const t = ahora - toque;
        if (!hecho.aplauso && t > 3.5) { hecho.aplauso = 1; if (vs > -320) suena.push('aplauso'); }
        if (!hecho.mensajes && t > 22 && (d.gs || 0) < 45) { hecho.mensajes = 1; suena.push('mensajes'); } }
      if (ant && ant.cinturones === true && d.cinturones === false && (d.gs || 0) < 1) suena.push('hebillas'); }
    ant = { suelo: d.suelo, cinturones: d.cinturones, lat: d.lat, ahora }; return suena;
  };
}
// Alguien se para al baño: con la señal apagada, arriba y sin el carrito en el pasillo. Devuelve cuánto se demora, o 0
function paseo(azar = Math.random) {
  let prox = null;
  return (d, ahora, ocupado) => { if (!d || d.pausado) return 0; if (d.suelo || d.cinturones || !(d.agl > 12000) || ocupado) { prox = null; return 0; }
    if (prox === null) prox = ahora + 45 + 90 * azar(); if (ahora < prox) return 0; prox = ahora + 100 + 200 * azar(); return 30 + 40 * azar(); };
}
// De noche la tripulación baja las luces para despegar y para aterrizar. De 0 (como siempre) a 1 (en penumbra)
const penumbra = (d, noche) => (d && noche > .5 && (d.suelo ? (d.gs || 0) > 4 : d.agl != null && d.agl < 4000) ? 1 : 0);
// Cuánto falta para lo próximo, en segundos: la primera vez pronto, después de tanto en tanto. `azar` de 0 a 1
const espera = (que, primera, azar) => que === 'cruce' ? (primera ? 100 + 140 * azar : 420 + 480 * azar) : (primera ? 40 + 80 * azar : 110 + 220 * azar);

// ---- Lo que se ve
function crear(o) {
  const { T, U, CIELO, afuera, mundo, cabina, marca, avion, sillas, techo, lado, azar = Math.random } = o, yo = { mascaras: 0, cruce: null, fugaz: 0 };

  // Otro avión en sentido contrario, mil pies más arriba o más abajo, con su estela. De adorno: el juego no dice cuál
  const cru = { q: null, prox: null, v: new T.Vector3(), g: null };
  const armarCruce = () => { const g = new T.Group(), m = new T.InstancedMesh(avion.geometria, avion.material, 1); m.setMatrixAt(0, new T.Matrix4()); m.setColorAt(0, new T.Color('#c4182a').convertSRGBToLinear()); m.frustumCulled = false; m.renderOrder = 6; g.add(m); g.m = m;
    // La estela: dos cintas que siempre dan la cara. `a`: qué tan atrás va (0 a 1) y a qué lado
    const P = [], I = [], N = 60; for (const s of [-1, 1]) { const b = P.length / 3; for (let i = 0; i <= N; i++) for (const l of [-1, 1]) P.push(Math.pow(i / N, 2.2), l, s); for (let i = 0; i < N; i++) { const k = b + i * 2; I.push(k, k + 1, k + 2, k + 1, k + 3, k + 2); } }
    const e = new T.BufferGeometry(); e.setAttribute('position', new T.Float32BufferAttribute(P, 3)); e.setIndex(I);
    const c = new T.Mesh(e, afuera(new T.ShaderMaterial({ transparent: true, depthWrite: false, side: T.DoubleSide, uniforms: Object.assign({ yo: { value: new T.Vector3() }, va: { value: new T.Vector3() }, fu: { value: 1 } }, U),
      vertexShader: 'uniform vec3 yo,va;varying vec3 w;varying vec3 q;void main(){float s=position.x*22.;vec3 la=normalize(vec3(-va.z,0.,va.x));vec3 p=yo-va*(.03+s)+la*position.z*(.006+.004*min(s,2.));p.y-=.02*min(s,3.);vec3 h=normalize(cross(va,p-cameraPosition));p+=h*position.y*(.0035+.02*(1.-exp(-s*.5))+s*.0022);w=p;q=vec3(s,position.y,position.z);gl_Position=projectionMatrix*viewMatrix*vec4(p,1.);}',
      fragmentShader: CIELO + 'uniform float fu;varying vec3 w,q;void main(){vec3 v=w-cameraPosition;float L=length(v);vec3 d=v/L;float n=fb(vec2(w.x+w.z,q.y*.25+q.z)*vec2(3.,1.)),m=fb(vec2(w.x-w.z,q.y*.6)*14.);float a=smoothstep(1.,.25,abs(q.y)+(n-.5)*.9*smoothstep(.3,3.,q.x)+(m-.5)*.5)*smoothstep(0.,.06,q.x)*mix(.95,.5,smoothstep(0.,6.,q.x))*smoothstep(22.,9.,q.x);vec3 c=(cSol*1.02+cAmb*.5)*mix(1.,.5,noche);gl_FragColor=vec4(mix(min(c,1.1),cielo(d),smoothstep(12.,45.,L)*.7),a*fu*(1.-noche*.93));}' })));
    c.frustumCulled = false; c.renderOrder = 6; g.add(c); g.e = c;
    // De noche lo que se ve son sus luces: el destello blanco doble y la roja
    const p = new T.BufferGeometry(); p.setAttribute('position', new T.Float32BufferAttribute([0, 0, 0], 3)); const l = new T.Points(p, afuera(new T.ShaderMaterial({ transparent: true, depthWrite: false, blending: T.AdditiveBlending, uniforms: { t: U.t, k: { value: 1 }, noche: U.noche }, vertexShader: 'uniform float k,noche;void main(){gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.);gl_PointSize=k*mix(5.,11.,noche);}',
      fragmentShader: 'uniform float t,noche;void main(){float r=length(gl_PointCoord-.5)*2.,c=mod(t,1.3),b=step(c,.05)+step(.15,c)*step(c,.2),f=step(.7,c)*step(c,.85);gl_FragColor=vec4((vec3(1.)*b*1.6+vec3(1.,.15,.1)*f*.8+vec3(.9,.95,1.)*.35*noche)*pow(max(0.,1.-r),2.)*mix(.35,1.,noche),1.);}' }))); l.frustumCulled = false; l.renderOrder = 7; g.add(l); g.l = l; mundo.add(g); return g; };
  yo.cruzar = (V, d, l = lado()) => { cru.g = cru.g || armarCruce(); const r = V.rum, s = l || (azar() < .5 ? -1 : 1), ab = 1.0 + azar() * 1.1, le = 26, f = [Math.sin(r), -Math.cos(r)], la = [Math.cos(r) * s, Math.sin(r) * s];
    cru.q = { p: new T.Vector3(V.pos.x + f[0] * le + la[0] * ab, V.alt + (azar() < .6 ? .305 : -.305), V.pos.z + f[1] * le + la[1] * ab), t: 0 }; cru.v.set(-f[0], 0, -f[1]); cru.g.m.setColorAt(0, new T.Color(['#c4182a', '#12305c', '#0a5fa8', '#e8b10e', '#1f7a4d', '#5a2a82'][azar() * 6 | 0]).convertSRGBToLinear()); cru.g.m.instanceColor.needsUpdate = true; };

  // Una estrella fugaz, siempre de tu lado del cielo: menos de un segundo
  const fug = { m: null, prox: null, t: 9 };
  yo.caer = V => { if (!fug.m) { const g = new T.BufferGeometry(); g.setAttribute('position', new T.Float32BufferAttribute([0, -1, 0, 0, 1, 0, 1, 1, 0, 1, -1, 0], 3)); g.setIndex([0, 1, 2, 0, 2, 3]);
      fug.m = new T.Mesh(g, afuera(new T.ShaderMaterial({ transparent: true, depthTest: false, depthWrite: false, side: T.DoubleSide, blending: T.AdditiveBlending, uniforms: { a: { value: new T.Vector3() }, b: { value: new T.Vector3() }, u: { value: 0 } },
        vertexShader: 'uniform vec3 a,b;uniform float u;varying vec2 q;void main(){float c=clamp(u-.38*(1.-position.x),0.,1.);vec3 d=normalize(mix(a,b,c)),h=normalize(cross(d,b-a));d+=h*position.y*.0016*position.x;q=position.xy;gl_Position=projectionMatrix*vec4(mat3(viewMatrix)*d*50.,1.);}',
        fragmentShader: 'uniform float u;varying vec2 q;void main(){float v=smoothstep(0.,.12,u)*smoothstep(1.3,.75,u);gl_FragColor=vec4(vec3(.85,.93,1.)*pow(q.x,2.)*(1.-q.y*q.y)*v*1.3,1.);}' }))); fug.m.frustumCulled = false; fug.m.renderOrder = 0; mundo.add(fug.m); }
    const s = lado() || (azar() < .5 ? -1 : 1), z = V.rum + s * (1.2 + azar() * .7), e = .2 + azar() * .22, p = (az, el) => new T.Vector3(Math.sin(az) * Math.cos(el), Math.sin(el), -Math.cos(az) * Math.cos(el)), u = fug.m.material.uniforms; u.a.value.copy(p(z, e)); u.b.value.copy(p(z + (azar() < .5 ? -1 : 1) * (.16 + azar() * .2), e - .06 - azar() * .1)); fug.t = 0; };

  // Las máscaras: vaso amarillo, bolsa y manguera, una por silla. Caen, rebotan y se quedan meciéndose
  const mas = { t: -1, a: null, sube: 0 };
  const armarMascaras = () => { const P = [], N = [], C = [], I = [], pon = (g, c, m) => { if (m) g.applyMatrix4(m); const n = P.length / 3; P.push(...g.attributes.position.array); N.push(...g.attributes.normal.array); for (let i = 0; i < g.attributes.position.count; i++) C.push(...c); I.push(...[...g.index.array].map(i => i + n)); }, tr = (x, y, z) => new T.Matrix4().makeTranslation(x, y, z);
    pon(new T.LatheGeometry([[.013, .034], [.02, .032], [.029, .012], [.037, -.022], [.0395, -.026], [.037, -.029], [.033, -.024], [.026, .008]].map(p => new T.Vector2(...p)), 18), [.93, .62, .04]);
    pon(new T.CylinderGeometry(.0135, .0135, .012, 12), [.9, .9, .88], tr(0, .038, 0)); pon(new T.SphereGeometry(1, 12, 8), [.8, .84, .86], new T.Matrix4().makeTranslation(.03, -.075, 0).multiply(new T.Matrix4().makeScale(.034, .06, .011))); pon(new T.TorusGeometry(.043, .0016, 5, 18), [.94, .94, .92], tr(0, -.02, .012));
    pon(new T.CylinderGeometry(.0024, .0024, .5, 6), [.86, .88, .88], tr(0, .29, 0));
    const g = new T.BufferGeometry(); g.setAttribute('position', new T.Float32BufferAttribute(P, 3)); g.setAttribute('normal', new T.Float32BufferAttribute(N, 3)); g.setAttribute('color', new T.Float32BufferAttribute(C, 3)); g.setIndex(I);
    const m = new T.InstancedMesh(g, marca(new T.MeshPhongMaterial({ vertexColors: true, shininess: 40, specular: 0x333333, side: T.DoubleSide })), sillas.length); m.frustumCulled = false; m.renderOrder = 5; cabina.add(m); return m; };
  const mm = new T.Matrix4(), mq = new T.Quaternion(), me = new T.Euler(), mp = new T.Vector3(), mu = new T.Vector3(1, 1, 1);
  yo.soltar = si => { if (si && (mas.t < 0 || mas.sube)) { mas.a = mas.a || armarMascaras(); mas.t = mas.sube = 0; mas.a.visible = true; } if (!si && mas.t >= 0 && !mas.sube) mas.sube = .001; yo.mascaras = si ? 1 : 0; };

  yo.correr = (dx, dz) => { if (cru.q) { cru.q.p.x += dx; cru.q.p.z += dz; } };
  // `V`: tu avión (km y radianes); `d`: la lectura; `mueve`: lo que sacude
  yo.paso = (dt, t, V, d, mueve) => {
    const pausa = !!d.pausado, crucero = !d.suelo && V.alt > 8.2;
    if (!crucero && !cru.q) cru.prox = null; else if (cru.prox === null) cru.prox = t + espera('cruce', true, azar());
    if (crucero && !cru.q && t > cru.prox) yo.cruzar(V, d);
    if (cru.q) { const q = cru.q; if (!pausa) { q.t += dt; q.p.addScaledVector(cru.v, .24 * dt); } const g = cru.g, r = Math.atan2(cru.v.x, -cru.v.z), dx = q.p.x - V.pos.x, dz = q.p.z - V.pos.z, atras = dx * cru.v.x + dz * cru.v.z, D = Math.hypot(dx, dz); g.visible = true;
      g.m.position.copy(q.p); g.m.rotation.set(0, -r, 0); g.m.scale.setScalar(.00125); g.m.visible = D < 14; g.l.position.copy(q.p); g.l.material.uniforms.k.value = Math.min(raiz.devicePixelRatio || 1, 2); const u = g.e.material.uniforms; u.yo.value.copy(q.p); u.va.value.copy(cru.v); u.fu.value = suave(0, 6, q.t) * suave(60, 45, atras); yo.cruce = [dx, q.p.y - V.pos.y, dz];
      if (atras > 60 || q.t > 420 || D > 90) { cru.q = null; g.visible = false; yo.cruce = null; cru.prox = t + espera('cruce', false, azar()); } }
    const cielo = U.noche.value > .9 && !d.suelo && !(V.nube > .3); if (!cielo) fug.prox = null; else if (fug.prox === null) fug.prox = t + espera('fugaz', true, azar());
    if (cielo && t > fug.prox) { yo.caer(V); fug.prox = t + espera('fugaz', false, azar()); } if (fug.m) { fug.t += dt; yo.fugaz = fug.t < 1; fug.m.visible = fug.t < 1; fug.m.material.uniforms.u.value = fug.t / .8; }
    if (mas.sube) { mas.sube += dt / 2.2; if (mas.sube > 1.35) { mas.t = -1; mas.sube = 0; mas.a.visible = false; } }      // de vuelta al techo, no todas a la vez
    if (mas.t >= 0) { mas.t += dt; const L = .5; sillas.forEach((s, i) => { const f = (i * .618) % 1, a = Math.max(0, mas.t - f * .35), c = (a < .32 ? (a / .32) ** 2 : 1 - .16 * Math.exp(-(a - .32) * 4) * Math.abs(Math.sin((a - .32) * 11))) * (1 - suave(f * .35, f * .35 + 1, mas.sube)), am = .5 * Math.exp(-a * .55) + .035 + mueve * .16, w = 4.4 + f * .5;
      me.set(Math.sin(a * w + f * 6) * am, f * 6, Math.cos(a * w * .93 + f * 9) * am * .8); mq.setFromEuler(me); mp.set(0, -L, 0).applyQuaternion(mq); mm.compose(new T.Vector3(s.x + mp.x, techo - .02 + mp.y * c + (1 - c) * .06, s.z + mp.z * c), mq, mu); mas.a.setMatrixAt(i, mm); }); mas.a.instanceMatrix.needsUpdate = true; }
  };
  return yo;
}

const API = { paseo, penumbra, mascaras, llegada, espera, crear };
raiz.Detalles = API; if (typeof module !== 'undefined') module.exports = API;
})(typeof window !== 'undefined' ? window : globalThis);
