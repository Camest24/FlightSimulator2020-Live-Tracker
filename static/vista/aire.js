/* aire.js — Lo que se dibuja del clima en la vista de pasajero: la capa pareja de nubes, el gotero del vidrio y el vapor
   de los flaps. Cuánto hay de cada cosa lo dicen clima.js y lo que manda el juego.

   Todo es barato a propósito: la capa es un solo plano que corre con la cámara (y si estás encima y tapa todo, se pinta
   primero y el suelo de abajo ya ni se calcula), las gotas son cuentas en el vidrio que ya existía, y el vapor ni
   aparece mientras no haya. */
(function (raiz) {
'use strict';
const lim = (x, a, b) => Math.max(a, Math.min(b, x)), suave = (a, b, x) => { x = lim((x - a) / (b - a), 0, 1); return x * x * (3 - 2 * x); };

// Lo que se ve cambia de a poco. Si las nubes tienen que irse a otra altura, primero se borran y aparecen allá: subiendo
// o bajando a la vista parecían ascensores
function pausado() {
  const y = { racimos: null, sube: null, capa: 0, nivel: 0, sombra: 0, lluvia: 0, arriba: false };
  return (dt, c, alt) => {
    const k = 1 - Math.exp(-dt / 1.6), ini = y.racimos === null;
    const lejos = c.sube !== null && (y.sube === null || Math.abs(y.sube - c.sube) > .25);
    if (ini) { y.racimos = c.racimos; if (c.sube !== null) y.sube = c.sube; }
    else if (lejos) { y.racimos = Math.max(0, y.racimos - dt / 2.5); if (y.racimos < .01) y.sube = c.sube; } else { y.racimos += lim(c.racimos - y.racimos, -dt / 2.5, dt / 2.5); if (c.sube !== null) y.sube = c.sube; }
    // Entre la base y el techo no se dibuja la capa: ahí uno va adentro
    if (ini && c.capa) { y.nivel = c.nivel; y.arriba = c.arriba; }      // al entrar ya está nublado: no aparece de a poco
    const otra = c.capa > 0 && Math.abs(y.nivel - c.nivel) > .25, adentro = c.capa > 0 && c.base !== undefined && alt > c.base + .12 && alt < c.techo - .12, meta = otra || adentro ? 0 : c.capa;
    if (ini) y.capa = meta; else y.capa += lim(meta - y.capa, -dt / 1.5, dt / 2.5);
    if (c.capa > 0 && (y.capa < .02 || !otra)) { y.nivel = c.nivel; y.arriba = c.arriba; }
    y.sombra += (c.sombra - y.sombra) * (ini ? 1 : k); y.lluvia += (c.lluvia - y.lluvia) * (ini ? 1 : k);
    return y;
  };
}

// Las gotas, para meter en el shader del vidrio. `u`: dónde del vidrio (-1 a 1, x hacia la cola); `rio`: lo que ya
// corrieron, para dónde (coseno y seno) y qué tan pegadas están
const GOTAS = `
vec4 carril(vec2 p,float ancho,float largo,float corre,float cola){float c=floor(p.y/ancho),h=az(vec2(c,ancho*913.)),y=p.x/largo-corre*(.55+.9*h)+h*7.,i=floor(y),f=fract(y),r=az(vec2(i,c+ancho*77.));if(r>.62)return vec4(0.);
 vec2 q=vec2((f-.8)*largo,(fract(p.y/ancho)-.5-(r-.31)*.7+.12*sin(f*9.+r*20.)*smoothstep(.7,.45,f))*ancho);float g=ancho*(.15+.42*r)*mix(1.,.8,cola);
 float cab=smoothstep(g,g*.55,length(q*vec2(mix(1.,q.x<0.?.2:.42,cola),1.))),es=step(f,.8)*smoothstep(.8-cola*.75,.8,f)*smoothstep(g*.8,g*.2,abs(q.y))*mix(.45,.8,cola);return vec4(q/g*vec2(mix(1.,q.x<0.?.2:.42,cola),1.)*cab,cab,es);}
vec4 quieta(vec2 k,float cuantas){vec2 i=floor(k),f=fract(k)-.5-(vec2(az(i+3.),az(i+9.))-.5)*.42;float r=az(i),g=.1+.24*r/cuantas;f.x*=1.+.5*az(i+5.)*smoothstep(-g,g,f.y);float l=length(f)/g;return vec4(f/g,step(r,cuantas)*smoothstep(1.,.72,l),0.);}
void gotear(vec2 u,float z,inout vec3 c,inout float a){vec2 m=u*vec2(.152,.215)+vec2(floor(z*2.)*.37,0.),p=vec2(m.x*rio.y-m.y*rio.z,m.x*rio.z+m.y*rio.y);
 vec4 g=carril(p,.017,.13,rio.x,1.-rio.w),e=carril(p+vec2(.03,.0085),.011,.09,rio.x*.8,1.-rio.w);
 // Las que ni se mueven, pegadas cuando el avión está parado: muchas, de todos los tamaños y un poco alargadas hacia abajo,
 // como en las fotos (antes eran puntitos iguales)
 vec4 k=quieta(m*190.,.55),k2=quieta(m*vec2(98.,78.)+3.7,.42);k=mix(k,k2,step(.05,k2.z));float s=k.z*rio.w;          // en vuelo el viento se las lleva todas: quietas parecían burbujas pintadas
 vec2 n=g.xy+e.xy*(1.-g.z);float h=clamp(max(max(g.z,e.z),s),0.,1.),es=max(g.w,e.w)*(1.-h);h*=lluvia;es*=lluvia;
 // Una gota es una lentica: muestra el cielo abajo y el suelo arriba, con el borde oscuro
 float ab=mix(n.x*rio.z-n.y*rio.y,-k.y,s),bo=length(mix(n,k.xy,s));vec3 co=mix(cAlto*.2+cAmb*.42,cOp*.8+cHor*.3,smoothstep(-.45,.6,ab))*(1.-noche*.4)*(1.-.42*smoothstep(.5,.95,bo))+cSol*.18*smoothstep(.55,.95,ab);
 c=mix(c,co,h*.72);a=mix(a,1.,h*.72);c+=cOp*es*.13;a+=es*.1;}
`;

function crear({ T, U, CIELO, afuera, mundo }) {
  // ---- La capa: un disco que acompaña a la cámara
  const P = [], I = [], A = 64, F = [0, .03, .1, .25, .5, 1, 2, 3.5, 6, 9, 13, 19, 27, 38, 52, 72]; F.forEach((r, j) => { for (let i = 0; i < A; i++) { const a = i / A * 6.28319; P.push(Math.cos(a) * r, 0, Math.sin(a) * r); if (j) { const k = (i + 1) % A, q = j * A; I.push(q - A + i, q - A + k, q + i, q - A + k, q + k, q + i); } } });
  const g = new T.BufferGeometry(); g.setAttribute('position', new T.Float32BufferAttribute(P, 3)); g.setIndex(I);
  const u = Object.assign({ nivel: { value: 0 }, capa: { value: 0 }, enc: { value: 0 }, corre: { value: new T.Vector2() } }, U);
  const m = afuera(new T.ShaderMaterial({ side: T.DoubleSide, transparent: true, uniforms: u,
    vertexShader: 'uniform float nivel;varying vec3 w;void main(){w=vec3(position.x+cameraPosition.x,nivel-dot(position.xz,position.xz)/12742.,position.z+cameraPosition.z);gl_Position=projectionMatrix*viewMatrix*vec4(w,1.);}',
    fragmentShader: CIELO + `uniform float capa,enc,nivel;uniform vec2 corre;varying vec3 w;void main(){vec3 v=w-cameraPosition;float L=length(v);vec3 d=v/L;vec2 p=w.xz-corre;
     float k=1.-exp(-pow(L/(bruma*1.1),1.5));if(k>.995&&capa>.97){gl_FragColor=vec4(cielo(d),1.);return;}
     float n1=fb(p*.55),n2=fb(p*2.3+n1*2.),n3=fb(p*9.),n=n1*.6+n2*.3+n3*.1;vec2 s=normalize(sol.xz+1e-4)*(.5-.35*sol.y);
     // De arriba, un algodón con sus lomas y la luz de lado; de abajo, un techo gris con parches
     float lo=(fb((p-s*.45)*.55)-n1)*1.8+(n2-.5)*.6+(n3-.5)*.25*exp(-L*.25);vec3 ar=mix(mix(cAlto,cOp,.65)*.88+cAmb*.14,cSol*.92+cAmb*.14,clamp(.62+lo,0.,1.)),ba=mix(cOp,cHor,.4)*(.6+.62*n)*mix(1.,.8,smoothstep(.45,.7,n2));
     if(mNubes>.5){float sa=max(dot(d,astro),0.);ar+=cHalo*pow(sa,5.)*.22*(1.-noche);ba+=cHalo*pow(sa,6.)*.16*(1.-noche)*smoothstep(.35,.75,1.-n);}
     vec3 c=mix(mix(ba,ar,enc),vec3(.06,.07,.105)*(.7+.7*n),noche);c=mBruma>.5?niebla(c,d,L,w.y):mix(c,cielo(d),k);
     float a=capa>.97?1.:smoothstep(1.02-capa,1.16-capa,n+.12);a*=smoothstep(.0,.1,capa)*smoothstep(.02,.35,L);gl_FragColor=vec4(c,a*mix(1.,.55,k*step(capa,.97)));}` }));
  const q = new T.Mesh(g, m); q.frustumCulled = false; q.visible = false; mundo.add(q); const ver = pausado();
  return { ver: null, capa: q, u,
    // `c`: lo que dice Clima.cielo, con la base y el techo en km; `alt`: a qué altura vas
    paso(dt, c, alt) { const y = this.ver = ver(dt, c, alt); q.visible = y.capa > .01; if (!q.visible) return y; u.capa.value = y.capa; u.nivel.value = y.nivel; u.enc.value = alt > y.nivel ? 1 : 0;
      // Cerrada y vista desde arriba: se pinta antes que el suelo y lo tapa de verdad
      const cierra = y.capa > .97 && Math.abs(alt - y.nivel) > .4; m.transparent = !cierra; m.depthWrite = cierra; q.renderOrder = cierra ? -.5 : 4; return y; },
    correr(dx, dz) { u.corre.value.x += dx; u.corre.value.y += dz; } };
}

/* El vapor de los flaps: una estela que nace en la punta de cada flap y un velo sobre el ala. `ala`: las secciones del
   modelo; `borde`: hasta dónde llega el flap; `vuelta` y `aleteo`: con qué se dobla el ala. Va con el vidrio (se ve
   contra el paisaje) y otra vez en la cabina, solo encima del ala */
function vapor({ T, afuera, U, ala, borde, vuelta, aleteo, encima, vidrio, cabina }) {
  const P = [], V = [], I = [], en = x => { let i = 0; while (i < 3 && ala[i + 1][0] < x) i++; const a = ala[i], b = ala[i + 1], t = (x - a[0]) / (b[0] - a[0]); return a.map((k, n) => k + (b[n] - k) * t); };
  const malla = (n, m, f) => { const o = P.length / 3; for (let i = 0; i <= n; i++) for (let j = 0; j <= m; j++) { const [p, v] = f(i / n, j / m); P.push(...p); V.push(...v); if (i < n && j < m) { const k = o + i * (m + 1) + j; I.push(k, k + 1, k + m + 1, k + 1, k + m + 2, k + m + 1); } } };
  for (const L of [-1, 1]) { const [, y, z, c] = en(borde), z0 = z + c * 1.02;
    // Dos cintas cruzadas: se ve gruesa desde cualquier silla
    for (const q of [0, 1]) malla(30, 2, (k, b) => { const a = k * k, s = (b - .5) * (.1 + 1.7 * Math.pow(a, .6)); return [[L * borde + (q ? s : 0) - L * a * 1.4, y - .12 - a * 1.3 + (q ? 0 : s), z0], [a, b, 0]]; });          // `a` es la edad: 0 recién soltado, 1 a los 1,6 s (ahí ya no queda nada)
    if (encima) malla(14, 6, (a, b) => { const x = ala[0][0] + (borde - ala[0][0]) * a, [, y1, z1, c1] = en(x); return [[L * x, y1 + (.075 + .05 * Math.sin(b * 3.14)) * c1 * .8, z1 + (.04 + .9 * b) * c1], [a, b, 1]]; }); }
  const g = new T.BufferGeometry(); g.setAttribute('position', new T.Float32BufferAttribute(P, 3)); g.setAttribute('v', new T.Float32BufferAttribute(V, 3)); g.setIndex(I);
  const cu = { cuanto: { value: 0 }, ruido: U.ruido, t: U.t, cSol: U.cSol, cAmb: U.cAmb, noche: U.noche, aleteo, va: { value: 70 }, dobla: { value: new T.Vector3() }, anda: { value: 0 } }; let rum0 = null, ban0 = 0;
  const hacer = () => new T.ShaderMaterial({ uniforms: cu, transparent: true, depthWrite: false, side: T.DoubleSide, vertexShader: `attribute vec3 v;uniform float aleteo,va;uniform vec3 dobla;varying vec3 q;varying float x;void main(){q=v;x=position.x;vec3 p=position;float ax=max(abs(p.x)-2.,0.)/${vuelta.toFixed(1)};p.y+=aleteo*ax*ax;if(v.z<.5){float e=v.x*1.6;p.z+=va*e;p.xy+=dobla.xy*.5*e*e;p.y+=dobla.z*e*x;}gl_Position=projectionMatrix*viewMatrix*vec4(p,1.);}`,
    fragmentShader: `uniform sampler2D ruido;uniform float cuanto,t,noche,va,anda;uniform vec3 cSol,cAmb;varying vec3 q;varying float x;void main(){float a;
     if(q.z<.5){float n=texture2D(ruido,vec2(q.x*1.6*va*.03-anda,q.y*.09)).r,e=1.-abs(q.y-.5)*2.;a=smoothstep(0.,.75,e+(n-.5)*.7)*exp(-q.x*3.2)*smoothstep(1.,.55,q.x)*smoothstep(0.,.004,q.x)*.85*cuanto;}
     else{float n=texture2D(ruido,vec2(x*.045,q.y*.13-t*.9)).r,m=texture2D(ruido,vec2(x*.11+3.,q.y*.05-t*1.7)).r;a=smoothstep(.62-.3*cuanto,.95-.2*cuanto,n*.65+m*.35+.18)*smoothstep(0.,.18,q.y)*smoothstep(1.,.6,q.y)*smoothstep(1.,.85,q.x)*.6*cuanto;}
     vec3 c=cSol*.75+cAmb*.6;c=mix(c,vec3(dot(c,vec3(.33))),.65);gl_FragColor=vec4(c*mix(1.,.5,noche),a);}` });
  const fuera = new T.Mesh(g, afuera(hacer())), dentro = new T.Mesh(g, hacer()); dentro.material.stencilWrite = true; dentro.material.stencilRef = 3; dentro.material.stencilFunc = T.EqualStencilFunc; fuera.material.depthTest = false;
  for (const m of [fuera, dentro]) { m.frustumCulled = m.visible = false; m.renderOrder = -2; } vidrio.add(fuera); if (encima) cabina.add(dentro);
  // Cada pedacito se queda en el aire donde salió: con la velocidad se sabe qué tan atrás quedó según su edad, y con el viraje y
  // el alabeo, hacia qué lado. El dibujo también va pegado al aire (`anda`). Antes era una cinta tiesa, amarrada al avión
  return (dt, meta, m) => { if (m && dt > 0) { const dj = dt * m.ritmo, k = 1 - Math.exp(-dt * 4), g = rum0 === null ? 0 : Math.atan2(Math.sin(m.rum - rum0), Math.cos(m.rum - rum0)) / dj, p = rum0 === null ? 0 : (ban0 - m.ban) / dj, a = Math.max(-6, Math.min(6, g * m.v)), d = cu.dobla.value; rum0 = m.rum; ban0 = m.ban;
      cu.va.value += (Math.max(m.v, 40) - cu.va.value) * k; d.x += (a * Math.cos(m.ban) - d.x) * k; d.y += (-a * Math.sin(m.ban) - d.y) * k; d.z += (Math.max(-.4, Math.min(.4, p)) - d.z) * k; cu.anda.value = (cu.anda.value + m.v * dj * .03) % 1; }
    const c = cu.cuanto; c.value += (meta - c.value) * (1 - Math.exp(-dt * 1.4)); fuera.visible = c.value > .015; dentro.visible = fuera.visible && encima; };
}
// La misma luz, debajo de un cielo tapado: sin sol directo, todo gris y parejo. `s`: cuánto (0 a 1)
function nublar(h, s) {
  if (!(s > .01)) return h; const r = Object.assign({}, h), L = c => c[0] * .3 + c[1] * .55 + c[2] * .15, me = (a, b) => a.map((v, i) => v + (b[i] - v) * s), g = L(h.hor) * .5 + L(h.op) * .4, gris = [g * .96, g, g * 1.05];
  r.hor = me(h.hor, gris); r.op = me(h.op, gris); r.alto = me(h.alto, gris.map(v => v * .8)); r.cSol = h.cSol.map(v => v * (1 - .93 * s)); const a = L(h.cAmb) + L(h.cSol) * .16; r.cAmb = me(h.cAmb, [a * .97, a, a * 1.04]);
  r.halo = h.halo.map(v => v * (1 - s)); r.di = [h.di[0], h.di[1] * (1 - .98 * suave(.3, .7, s))]; if (h.oro) r.oro = h.oro.map(v => v * (1 - suave(.2, .7, s)));      // debajo de una capa cerrada no entra sol por la ventana, aunque la capa deje pasar algo de luz al suelo
  r.franja = (h.franja || 0) * (1 - s); r.est = (h.est || 0) * (1 - s); r.umbra = (h.umbra || 0) * (1 - s); r.gris = h.gris * (1 - s); r.claro = h.claro * (1 - .3 * s); r.ala = h.ala * (1 - .12 * s); r.he = [...h.he.slice(0, 2), h.he[2] * (1 - .1 * s)]; return r;
}
// El mal tiempo la baja más todavía: con una tormenta encima el cielo queda azul pizarra y solo el horizonte aclara. `som`:
// cuánto tapan las capas; `osc`: cuánto se come la tormenta (Nubes2.penumbra)
function tormentoso(h, som, osc) {
  if (!(osc > .01) && !(som > .01)) return h; const baja = (v, r) => v.map((x, i) => x * (1 + (r[i] - 1) * osc));
  return Object.assign({}, h, { cAmb: baja(h.cAmb.map(v => v * (1 + .45 * som)), [.62, .66, .72]), hor: baja(h.hor, [.86, .89, .9]), alto: baja(h.alto, [.5, .56, .62]), op: baja(h.op, [.74, .79, .84]), claro: h.claro * (1 - .4 * osc) });
}
const API = { crear, vapor, nublar, tormentoso, pausado, GOTAS };
raiz.Aire = API; if (typeof module !== 'undefined') module.exports = API;
})(typeof window !== 'undefined' ? window : globalThis);
