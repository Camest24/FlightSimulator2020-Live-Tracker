/* aeropuerto.js — El aeropuerto de cerca, para la vista de pasajero (solo con el vuelo real).

   La foto satelital sirve desde el aire, pero parado en la plataforma es una mancha. Aquí se dibuja encima
   lo que el juego sabe de ese aeropuerto (server/planos.py, `planta`): pavimento, pistas con sus marcas y
   números, líneas de rodaje, puntos de espera, luces de noche y aviones parqueados en los puestos.
   Los aviones parqueados son de adorno: el juego no dice cuáles hay. Los edificios sí son los reales, con su contorno de
   OpenStreetMap (server/edificios.py); la altura que el mapa no trae se calcula por el tipo.

   Para que no cueste: todo el piso es UNA malla y las marcas las pinta la tarjeta; de lejos se desvanece y
   queda la foto; solo existen los dos aeropuertos más cercanos y nada a más de 7 km. */
(function (raiz) {
'use strict';
const CERCA = 7, SUELTA = 13;                        // km al contorno: se arma y se borra
// Tipos de piso (atributo `tp`). `q` lleva medidas en metros; qué es cada una depende del tipo
const HORMIGON = 0, ASFALTO = 1, CALLE = 2, PISTA = 3, LINEA = 4, NUMERO = 5, PUESTO = 6;

// Todo el piso en listas planas, en el orden en que se pinta: lo último queda encima
function armarPiso(d, triangular) {
  const P = [], Q = [], K = [], I = [];
  const v = (x, z, q, t) => { P.push(x / 1000, 0, z / 1000); Q.push(...q); K.push(t); return K.length - 1; };
  const cinta = (a, b, h, q, t) => {                 // cinta de a hasta b con medio ancho h; `q(largo, lado)` da las medidas. En tramos, por la curva de la Tierra
    const dx = b[0] - a[0], dz = b[1] - a[1], L = Math.hypot(dx, dz); if (L < .05) return; const ux = dx / L, uz = dz / L, n = Math.max(1, Math.ceil(L / 150)); let p = null;
    for (let i = 0; i <= n; i++) { const s = L * i / n, x = a[0] + ux * s, z = a[1] + uz * s, c = [v(x + uz * h, z - ux * h, q(s, -h), t), v(x - uz * h, z + ux * h, q(s, h), t)]; if (p) I.push(p[0], p[1], c[0], c[0], p[1], c[1]); p = c; } };
  const disco = (x, z, r, q, t, n = 10) => { const c = v(x, z, q(0, 0), t); for (let i = 0; i < n; i++) { const a = i / n * 6.28319; v(x + Math.cos(a) * r, z + Math.sin(a) * r, q(Math.cos(a), Math.sin(a)), t); I.push(c, c + 1 + (i + 1) % n, c + 1 + i); } };
  for (const [as, c] of d.losas) { const o = K.length, pts = []; for (let i = 0; i < c.length; i += 2) pts.push([c[i], c[i + 1]]); if (pts.length > 3 && pts[0][0] === pts[pts.length - 1][0] && pts[0][1] === pts[pts.length - 1][1]) pts.pop(); if (pts.length < 3) continue;
    pts.forEach(p => v(p[0], p[1], [0, 0, 0, 0], as ? ASFALTO : HORMIGON)); for (const f of triangular(pts)) I.push(o + f[0], o + f[1], o + f[2]); }
  for (const [x, z, , r] of d.puestos) disco(x, z, r * 1.25, (a, b) => [a, b, 0, 0], PUESTO, 14);
  const calles = d.calles.filter(c => c[4] > 0), nudos = new Set();
  for (const c of calles) { const h = c[4] / 2 + 1.5; cinta([c[0], c[1]], [c[2], c[3]], h, (s, l) => [s, l, h, 0], CALLE); for (const [x, z] of [[c[0], c[1]], [c[2], c[3]]]) { const k = Math.round(x) + ',' + Math.round(z); if (!nudos.has(k)) { nudos.add(k); disco(x, z, h, (a, b) => [0, Math.hypot(a, b) * h, h, 0], CALLE); } } }
  nudos.clear();
  for (const c of d.calles) { cinta([c[0], c[1]], [c[2], c[3]], .9, (s, l) => [s, l, .16, 0], LINEA); { const k = Math.round(c[2]) + ',' + Math.round(c[3]); if (!nudos.has(k)) { nudos.add(k); disco(c[2], c[3], .165, () => [0, 0, .16, 0], LINEA, 6); } }      // el disco tapa la muesca de los dobleces
   
    if (c[5]) { const a = c[5] === 1, x = a ? c[0] : c[2], z = a ? c[1] : c[3], L = Math.hypot(c[2] - c[0], c[3] - c[1]) || 1, ux = (c[2] - c[0]) / L, uz = (c[3] - c[1]) / L;      // espera antes de la pista: dos rayas de lado a lado
      for (const o of [-.7, .7]) cinta([x + ux * o + uz * 11, z + uz * o - ux * 11], [x + ux * o - uz * 11, z + uz * o + ux * 11], .8, (s, l) => [s, l, .2, 0], LINEA); } }
  d.pistas.forEach((r, i) => { const [a, b] = r.cab, L = Math.hypot(b.p[0] - a.p[0], b.p[1] - a.p[1]); if (L < 60) return; const h = r.w / 2 + 3, util = L - a.corr - b.corr;
    cinta(a.p, b.p, h, (s, l) => [s - a.corr, l, util, r.w], PISTA);
    const ux = (b.p[0] - a.p[0]) / L, uz = (b.p[1] - a.p[1]) / L, t = Math.min(9, r.w * .28);
    [[a, ux, uz], [b, -ux, -uz]].forEach(([c, x, z], k) => { const n = i * 2 + k; if (n > 15) return; const ox = c.p[0] + x * (c.corr + 54), oz = c.p[1] + z * (c.corr + 54), u0 = (n % 4) / 4, v0 = (n >> 2) / 4;
      const e = [[-1, 1], [1, 1], [1, -1], [-1, -1]].map(([l, f]) => v(ox + x * f * t - z * l * t, oz + z * f * t + x * l * t, [u0 + (l + 1) / 8, v0 + (1 - f) / 8, 0, 0], NUMERO)); I.push(e[0], e[2], e[1], e[0], e[3], e[2]); }); });
  return { P, Q, K, I };
}

// Luces de noche: [x, z, color] en metros. Borde de pista cada 60 m (ámbar al final), umbrales, aproximación y rodaje azul
function luces(d, tope = 9000) {
  const l = [], BL = [1, .93, .8], AM = [1, .7, .25], VE = [.2, 1, .45], RO = [1, .15, .1], AZ = [.15, .35, 1];
  for (const r of d.pistas) { const [a, b] = r.cab, L = Math.hypot(b.p[0] - a.p[0], b.p[1] - a.p[1]); if (!r.luz || L < 60) continue; const ux = (b.p[0] - a.p[0]) / L, uz = (b.p[1] - a.p[1]) / L, h = r.w / 2 + 1.5, n = Math.round(L / 60);
    for (let i = 0; i <= n; i++) for (const s of [-1, 1]) { const k = L * i / n; l.push([a.p[0] + ux * k + uz * h * s, a.p[1] + uz * k - ux * h * s, L > 1500 && Math.min(k, L - k) < 600 && i % 2 ? AM : BL]); }
    for (const [c, x, z] of [[a, ux, uz], [b, -ux, -uz]]) { for (let i = -5; i <= 5; i++) { const o = i / 5 * r.w / 2; l.push([c.p[0] + x * c.corr + z * o, c.p[1] + z * c.corr - x * o, VE], [c.p[0] - x * 2 + z * o, c.p[1] - z * 2 - x * o, RO]); }
      if (c.als) for (let k = 30; k <= 900; k += 30) for (const o of k === 300 ? [-12, -9, -6, -3, 0, 3, 6, 9, 12] : [-1.5, 0, 1.5]) l.push([c.p[0] - x * (k - c.corr) + z * o, c.p[1] - z * (k - c.corr) - x * o, BL]); } }
  for (const c of d.calles) { if (!c[4] || c[4] > 24) continue; const L = Math.hypot(c[2] - c[0], c[3] - c[1]), h = c[4] / 2 + 1; if (L < 12) continue; const ux = (c[2] - c[0]) / L, uz = (c[3] - c[1]) / L, n = Math.max(1, Math.round(L / 45));
    for (let i = 0; i < n && l.length < tope; i++) for (const s of [-1, 1]) { const k = L * (i + .5) / n; l.push([c[0] + ux * k + uz * h * s, c[1] + uz * k - ux * h * s, AZ]); } }
  return l;
}
// Los edificios, en una sola malla: `l` es [[tipo, alto, [x, z, ...]], ...] en metros. Cada punto lleva `q`: en las paredes,
// metros a lo largo y hacia arriba; en los techos, dónde está. Después el alto, y el tipo con la semilla de su color (+100: techo)
const GENERAL = 0, TERMINAL = 1, HANGAR = 2, TORRE = 3, VIVERO = 4, HUNDE = 9;
function armarEdificios(l, triangular) {
  const P = [], N = [], Q = [], I = [], v = (x, y, z, n, q) => { P.push(x / 1000, y / 1000, z / 1000); N.push(...n); Q.push(...q); return P.length / 3 - 1; };
  for (const [tipo, H, c] of l) {
    let pts = []; for (let i = 0; i < c.length; i += 2) pts.push([c[i], c[i + 1]]); if (pts.length < 3) continue;
    let ar = 0; pts.forEach((p, i) => { const s = pts[(i + 1) % pts.length]; ar += p[0] * s[1] - s[0] * p[1]; }); if (ar < 0) pts.reverse();
    const id = tipo * 2 + Math.abs(Math.sin(pts[0][0] * 1.37 + pts[0][1] * 2.11) * 4375.85) % 1 * .98; let u = 0;
    pts.forEach((p, i) => { const s = pts[(i + 1) % pts.length], dx = s[0] - p[0], dz = s[1] - p[1], L = Math.hypot(dx, dz); if (L < .05) return; const n = [dz / L, 0, -dx / L];
      // Las paredes siguen bajo tierra: donde el piso no es del todo plano no pueden quedar en el aire
      const a = v(p[0], -HUNDE, p[1], n, [u, -HUNDE, H, id]), b = v(s[0], -HUNDE, s[1], n, [u + L, -HUNDE, H, id]), d = v(s[0], H, s[1], n, [u + L, H, H, id]), e = v(p[0], H, p[1], n, [u, H, H, id]); I.push(a, d, b, a, e, d); u += L; });
    const o = P.length / 3; for (const p of pts) v(p[0], H, p[1], [0, 1, 0], [p[0], p[1], H, id + 100]); for (const f of triangular(pts)) I.push(o + f[0], o + f[1], o + f[2]);
  }
  return { P, N, Q, I };
}
// Qué puestos salen ocupados: siempre los mismos por aeropuerto, y nunca los de avioneta
const ocupados = d => d.puestos.filter((p, i) => p[3] >= 14 && (Math.abs(Math.sin(p[0] * 12.99 + p[1] * 78.23 + i) * 43758.5) % 1) < (p[4] ? .6 : .3));

function crear({ T, U, CIELO, afuera, mundo }) {
  const hechos = new Map(), yo = { hay: 0 };
  const NIEBLA = 'float h=max(1.-exp(-pow(L/bruma,1.35)),smoothstep(40.,56.,L));';
  const PISO = afuera(new T.ShaderMaterial({ transparent: true, depthWrite: false, side: T.DoubleSide, extensions: { derivatives: true }, uniforms: Object.assign({ letras: { value: null } }, U),
    // Se levanta un poco más cuanto más lejos: de lejos la tarjeta no distingue 4 cm y el piso parpadeaba con la foto
    vertexShader: 'attribute vec4 q;attribute float tp;varying vec3 w;varying vec2 m;varying vec4 Q;varying float t0;void main(){vec3 p=position;m=p.xz*1000.;Q=q;t0=tp;w=(modelMatrix*vec4(p,1.)).xyz;vec2 k=w.xz-cameraPosition.xz;float d2=dot(k,k),a=.00004+.0007*sqrt(d2)-d2/12742.;w.y+=a;p.y+=a;gl_Position=projectionMatrix*modelViewMatrix*vec4(p,1.);}',
    fragmentShader: CIELO + `uniform sampler2D letras;varying vec3 w;varying vec2 m;varying vec4 Q;varying float t0;
float cj(float x,float a,float b,float f){return clamp((x-a)/f+.5,0.,1.)*clamp((b-x)/f+.5,0.,1.);}
float marcas(float a,float v,float W,float f,float g){float y=abs(v),c=cj(a,6.,36.,f)*cj(y,1.2,W*.5-2.,g)*mix(.5,cj(fract(y/3.6),.25,.75,g/3.6),step(g,2.4));
 c=max(c,cj(a,150.,172.5,f)*(cj(y,9.,10.8,g)+cj(y,12.3,14.1,g)+cj(y,15.6,17.4,g)));c=max(c,cj(a,300.,345.,f)*cj(y,9.,17.,g));c=max(c,cj(a,450.,472.5,f)*(cj(y,9.,10.8,g)+cj(y,12.3,14.1,g)));c=max(c,cj(a,600.,622.5,f)*cj(y,9.,10.8,g));return c;}
void main(){vec3 v=w-cameraPosition;float L=length(v);vec3 d=v/L;float cerca=1.-smoothstep(.2,1.5,L),lejos=1.-smoothstep(1.5,6.,L);if(lejos<.004)discard;
 float g1=fb(m*.85),g2=fb(m*.045+3.),fx=max(length(vec2(dFdx(m.x),dFdy(m.x))),length(vec2(dFdx(m.y),dFdy(m.y))));
 vec3 asf=vec3(.41,.41,.415)*(.72+.34*g2+.3*(g1-.5)*exp(-L*7.)),hor=vec3(.6,.59,.555)*(.76+.3*g2+.16*(g1-.5)*exp(-L*7.));
 vec2 j=abs(fract(m/7.5)-.5)*7.5;hor*=1.-.3*(1.-smoothstep(.02,.02+fx,3.75-max(j.x,j.y)))*(1.-smoothstep(.1,1.2,fx));
 vec3 b=asf;float a=0.;
 if(t0<.5){b=hor;a=mix(.12,.94,cerca);}else if(t0<1.5)a=mix(.12,.94,cerca);
 else if(t0<2.5){float y=abs(Q.y);a=mix(.1,.95,cerca)*smoothstep(Q.z,Q.z-2.2,y);b*=1.-.12*smoothstep(5.,2.,abs(y-4.));}
 else if(t0<3.5){float f=max(fwidth(Q.x),.02),g=max(fwidth(Q.y),.02),y=abs(Q.y),e=min(Q.x,Q.z-Q.x);b*=.82;b*=1.-.42*smoothstep(9.,2.,y)*smoothstep(90.,260.,e)*smoothstep(800.,420.,e);
  float c=cj(y,Q.w*.5-1.5,Q.w*.5-.6,g)*step(0.,e+60.);c=max(c,cj(y,-.5,.45,g)*step(84.,e)*cj(fract((Q.x-84.)/50.),0.,.6,f/50.));if(Q.z>1500.)c=max(c,marcas(e,Q.y,Q.w,f,g));else c=max(c,cj(e,6.,30.,f)*cj(y,1.2,Q.w*.5-2.,g)*mix(.5,cj(fract(y/3.6),.25,.75,g/3.6),step(g,2.4)));
  c*=.72+.28*smoothstep(.32,.5,g1);b=mix(b,vec3(.86,.86,.84),min(c,1.)*.92);a=max(mix(.12,.97,cerca)*smoothstep(Q.w*.5+3.,Q.w*.5+.6,y),min(c,1.)*lejos*.8);}
 else if(t0<4.5){float f=max(fwidth(Q.y),.004);a=clamp((Q.z-abs(Q.y))/f+.5,0.,1.)*min(1.,2.*Q.z/f*1.6)*(1.-smoothstep(.5,1.6,L))*.95;b=vec3(.88,.66,.09)*(.78+.3*g1);}
 else if(t0<5.5){a=texture2D(letras,Q.xy).r*lejos*.9;b=vec3(.86,.86,.84);}
 else{float r=length(Q.xy);b=mix(hor,asf,.35);b*=1.-.3*smoothstep(.35,.05,r)*g2;a=.8*cerca*smoothstep(1.,.72,r);}
 if(a<.01)discard;float nub=smoothstep(.5,.72,fb(w.xz*.23+sol.xz*2.))*.42*(1.-noche);
 vec3 c=b*(cAmb+cSol*max(sol.y,0.)*1.05*(1.-nub))*(1.-.25*noche);if(t0<1.5||t0>5.5)c+=noche*b*vec3(1.,.8,.55)*.3;else c+=noche*b*vec3(1.,.87,.68)*.16;if(noche>.02)c+=noche*b*faros(w);
  gl_FragColor=vec4(niebla(c,d,L,w.y),a*lejos);}` }));
  const LUZ = afuera(new T.ShaderMaterial({ transparent: true, depthWrite: false, blending: T.AdditiveBlending, uniforms: Object.assign({ alto: { value: 800 } }, U),
    vertexShader: 'uniform float alto,noche;attribute vec3 cl;varying vec3 c;varying float a;void main(){vec3 p=position;vec3 w=(modelMatrix*vec4(p,1.)).xyz;vec2 k=w.xz-cameraPosition.xz;float d2=dot(k,k);p.y+=.0004+.0007*sqrt(d2)-d2/12742.;gl_Position=projectionMatrix*modelViewMatrix*vec4(p,1.);float L=max(gl_Position.w,.001);c=cl;a=noche*exp(-L/9.)*1.25*mix(1.,exp(-L/1.1),step(cl.r*2.,cl.b));float le=smoothstep(.4,2.2,L);gl_PointSize=clamp(alto*.0022/L,alto*mix(.0085,.0046,le),alto*.03);}',
    fragmentShader: 'varying vec3 c;varying float a;void main(){float r=length(gl_PointCoord-.5)*2.;float k=exp(-r*r*7.)*1.5+exp(-r*r*30.);gl_FragColor=vec4(c*k*a,1.);}' }));
  const AVION = afuera(new T.ShaderMaterial({ side: T.DoubleSide, uniforms: U,
    vertexShader: 'attribute vec3 cl;varying vec3 w,n,c;void main(){vec4 q=instanceMatrix*vec4(position,1.);w=(modelMatrix*q).xyz;n=normalize(mat3(instanceMatrix)*normal);c=cl.r<0.?instanceColor:cl;vec2 k=w.xz-cameraPosition.xz;q.y-=dot(k,k)/12742.;gl_Position=projectionMatrix*modelViewMatrix*q;}',
    fragmentShader: CIELO + `varying vec3 w,n,c;void main(){vec3 v=w-cameraPosition;float L=length(v);vec3 d=v/L,N=normalize(n);if(dot(N,d)>0.)N=-N;vec3 o=c*(cAmb*(1.15+.4*N.y)+cSol*max(dot(N,sol),0.)*.95)*(1.-.1*noche)+noche*c*vec3(1.,.8,.55)*.22;  gl_FragColor=vec4(niebla(o,d,L,w.y),1.);}` }));
  AVION.defines = { USE_INSTANCING_COLOR: '' };
  // La sombra es el mismo avión aplastado contra el piso en la dirección del sol: exacta a cualquier hora y casi
  // gratis (nada de mapas de sombra). Las piezas se enciman; el esténcil deja pasar solo la primera, o saldría a parches
  const SOMBRA = afuera(new T.ShaderMaterial({ transparent: true, depthWrite: false, side: T.DoubleSide, uniforms: Object.assign({ fuerza: { value: 1 } }, U),
    vertexShader: 'uniform vec3 sol;varying vec3 w;void main(){vec4 q=instanceMatrix*vec4(position,1.);q.xz-=sol.xz/max(sol.y,.09)*max(q.y,0.);w=(modelMatrix*vec4(q.x,0.,q.z,1.)).xyz;vec2 k=w.xz-cameraPosition.xz;float d2=dot(k,k);q.y=.0001+.0008*sqrt(d2)-d2/12742.;gl_Position=projectionMatrix*modelViewMatrix*q;}',
    fragmentShader: CIELO + `uniform float fuerza;varying vec3 w;void main(){float L=length(w-cameraPosition),s=cSol.g*max(sol.y,0.)*1.05;${NIEBLA}gl_FragColor=vec4(cAmb*.12,s/(s+cAmb.g)*.86*fuerza*(1.-noche)*(1.-clamp(h,0.,1.)));}` }));
  SOMBRA.stencilRef = 0; SOMBRA.stencilFunc = T.EqualStencilFunc; SOMBRA.stencilZPass = T.InvertStencilOp;      // 0 → 255: distinto de la cabina (1), así lo que sigue se pinta encima

  // Los edificios. La terminal es de vidrio y refleja el cielo; de noche se prenden las ventanas
  const EDIF = afuera(new T.ShaderMaterial({ side: T.DoubleSide, extensions: { derivatives: true }, uniforms: U,
    vertexShader: 'attribute vec4 q;varying vec3 w,n;varying vec4 Q;void main(){vec4 p=vec4(position,1.);Q=q;n=normal;w=(modelMatrix*p).xyz;vec2 k=w.xz-cameraPosition.xz;p.y-=dot(k,k)/12742.;gl_Position=projectionMatrix*modelViewMatrix*p;}',
    fragmentShader: CIELO + `varying vec3 w,n;varying vec4 Q;
float ra(float x,float a,float b,float f){return clamp((x-a)/f+.5,0.,1.)*clamp((b-x)/f+.5,0.,1.);}
void main(){vec3 v=w-cameraPosition;float L=length(v);vec3 d=v/L,N=normalize(n);if(dot(N,d)>0.)N=-N;float te=step(100.,Q.w),k=Q.w-100.*te,ti=floor(k*.5),se=k-2.*ti,H=Q.z;vec3 b;float vi=0.,lu=0.;
 if(te>.5){float g=fb(Q.xy*.12+se*9.),r=1.-smoothstep(.2,2.,max(fwidth(Q.x),fwidth(Q.y)));b=ti>3.5?vec3(.74,.76,.74):ti>.5?vec3(.68,.7,.72):se>.72?vec3(.5,.33,.25):mix(vec3(.5,.5,.49),vec3(.72,.71,.68),fract(se*7.3));b*=(.8+.36*g)*(1.-.13*r*ra(fract(Q.x/7.)*7.,0.,.3,max(fwidth(Q.x),.02)));}
 else{float x=Q.x,y=Q.y,f=max(fwidth(x),.02),g=max(fwidth(y),.02),de=1.-smoothstep(.8,2.6,max(f,g));b=se<.4?vec3(.74,.72,.67):se<.75?vec3(.66,.63,.58):vec3(.8,.8,.79);
  if(ti<.5){float pi=floor(y/3.4),c=ra(fract(x/3.2)*3.2,.7,2.5,f)*ra(y-pi*3.4,1.,2.4,g);vi=mix(.23,c,de)*step(0.,y)*step(y,H-.9)*step(5.5,H);lu=mix(.35,step(.62,az(vec2(floor(x/3.2),pi)+se*40.)),de);}
  else if(ti<1.5){b=vec3(.78,.79,.8);float m=1.-ra(fract(x/2.6)*2.6,0.,.16,f),s=1.-ra(fract(y/4.6)*4.6,0.,.5,g);vi=ra(y,.5,H-1.7,g)*mix(.82,m*s,de);lu=(.22+.4*az(vec2(floor(x/7.8),floor(y/4.6)))+.12*az(vec2(floor(x/2.6),2.)))*(.75+.5*fract(y/4.6));}
  else if(ti<2.5){b=vec3(.64,.67,.7)*(1.-.12*de*(1.-smoothstep(.1,.5,f))*step(.5,fract(x/.9)));float p=ra(fract(x/16.+se)*16.,1.,15.,f)*ra(y,-9.,H*.72,g);b=mix(b,vec3(.47,.5,.54)*(1.-.18*de*ra(fract(x/3.5)*3.5,0.,.18,f)),p);b=mix(b,mix(vec3(.13,.27,.47),vec3(.5,.13,.12),step(.6,se)),ra(y,H-1.5,H-.5,g)*step(.35,se));}
  else if(ti<3.5){b=vec3(.75,.75,.73);vi=ra(y,H-5.5,H-1.2,g);lu=.25;}
  else{b=vec3(.76,.79,.77);}
  b*=.72+.28*smoothstep(-.5,3.5,y);}
 vec3 c=b*(cAmb*(1.1+.35*N.y)+cSol*max(dot(N,sol),0.)*.95)*(1.-.35*noche)+noche*b*vec3(1.,.78,.5)*(te>.5?.03:.2*exp(-max(Q.y,0.)/7.));
 if(vi>.01){vec3 r=reflect(d,N);r.y=abs(r.y)+.02;vec3 gl=mix(vec3(.05,.07,.085)*(.3+.7*cAmb),cielo(normalize(r)),.24+.6*pow(1.-abs(dot(N,d)),3.));gl+=vec3(1.,.82,.55)*lu*noche*.8;c=mix(c,gl,vi*.94);}
 gl_FragColor=vec4(niebla(c,d,L,w.y),1.);}` }));
  const SOMBRA_ED = SOMBRA.clone(); SOMBRA_ED.uniforms = SOMBRA.uniforms; SOMBRA_ED.vertexShader = SOMBRA.vertexShader.replace('instanceMatrix*vec4(position,1.)', 'vec4(position,1.)');

  // Un avión de pasajeros sencillo (metros; nariz hacia -z), de unos 500 triángulos
  const avion = (() => {
    const P = [], N = [], C = [], pon = (g, col, m) => { if (m) g.applyMatrix4(m); const q = g.index ? g.toNonIndexed() : g; P.push(...q.attributes.position.array); N.push(...q.attributes.normal.array); for (let i = 0; i < q.attributes.position.count; i++) C.push(...col); };
    const bl = [.86, .87, .88], gr = [.5, .53, .57], os = [.09, .1, .12], cola = [-1, 0, 0], tr = (x, y, z) => new T.Matrix4().makeTranslation(x, y, z);
    const cu = new T.LatheGeometry([[0, -18.4], [.75, -17.9], [1.4, -16.8], [1.85, -15.2], [1.98, -13], [1.98, 9], [1.6, 13], [.85, 17], [.25, 19]].map(p => new T.Vector2(...p)), 14); cu.rotateX(Math.PI / 2); pon(cu, bl, tr(0, 3.6, 0));
    const placa = (l, col) => { const g = new T.BufferGeometry(); g.setAttribute('position', new T.Float32BufferAttribute([...l[0], ...l[1], ...l[2], ...l[0], ...l[2], ...l[3]], 3)); g.computeVertexNormals(); pon(g, col); };
    for (const s of [-1, 1]) { placa([[s * 1.6, 2.7, -4.6], [s * 16.6, 4.3, 3.6], [s * 16.6, 4.3, 5.1], [s * 1.6, 2.7, 3]], gr); placa([[s * 16.6, 4.3, 3.6], [s * 17.3, 6.5, 5.1], [s * 17.3, 6.5, 5.9], [s * 16.6, 4.3, 5.1]], cola); placa([[s * .7, 4.6, 14], [s * 6.2, 5, 17], [s * 6.2, 5, 18.3], [s * .7, 4.6, 17.4]], gr);
      const mo = new T.CylinderGeometry(1.05, .8, 4, 12); mo.rotateX(-Math.PI / 2); pon(mo, gr, tr(s * 5.7, 1.75, -4.2)); const bo = new T.CircleGeometry(.9, 12); bo.rotateY(Math.PI); pon(bo, os, tr(s * 5.7, 1.75, -6.23)); pon(new T.BoxGeometry(.5, 2.2, 1.1), os, tr(s * 3.6, 1.1, 1.8));
      pon(new T.PlaneGeometry(25, .34).rotateY(s * Math.PI / 2), os, tr(s * 1.975, 4.2, -1.5)); }
    placa([[0, 5.3, 11.6], [0, 11.4, 16.7], [0, 11.4, 18.9], [0, 5, 17.8]], cola); pon(new T.BoxGeometry(.3, 1.8, .7), os, tr(0, .9, -13)); pon(new T.BoxGeometry(1.9, .55, .7), os, tr(0, 4.35, -17));
    const g = new T.BufferGeometry(); g.setAttribute('position', new T.Float32BufferAttribute(P, 3)); g.setAttribute('normal', new T.Float32BufferAttribute(N, 3)); g.setAttribute('cl', new T.Float32BufferAttribute(C, 3)); return g; })();
  yo.avion = { geometria: avion, material: AVION };
  const COLAS = ['#c4182a', '#1b0088', '#12305c', '#d2323c', '#0a5fa8', '#e8b10e', '#17406b', '#1f7a4d', '#e9edf0', '#5a2a82'].map(c => new T.Color(c).convertSRGBToLinear());

  const numeros = d => { const c = document.createElement('canvas'); c.width = c.height = 512; const x = c.getContext('2d'); x.fillStyle = '#000'; x.fillRect(0, 0, 512, 512); x.fillStyle = '#fff'; x.textAlign = 'center'; x.textBaseline = 'middle';
    d.pistas.flatMap(r => r.cab).slice(0, 16).forEach((q, i) => { const m = /^(\d+)([A-Z]?)/.exec(q.n || ''); if (!m) return; const X = (i % 4) * 128 + 64, Y = (i >> 2) * 128 + 64; x.font = 'bold ' + (m[2] ? 62 : 104) + 'px Arial,sans-serif'; x.fillText(m[1], X, Y + (m[2] ? 30 : 4), 118); if (m[2]) x.fillText(m[2], X, Y - 28, 118); });
    const t = new T.CanvasTexture(c); t.flipY = false; t.anisotropy = 8; return t; };

  // La sombra de tu propio avión: se ve al rodar, y crece y se acerca justo antes de tocar la pista
  const mia = new T.InstancedMesh(avion, SOMBRA.clone(), 1), mm = new T.Matrix4(), mq = new T.Quaternion(), mv = new T.Vector3(), me = new T.Vector3(), ARRIBA = new T.Vector3(0, 1, 0); mia.material.uniforms = Object.assign({ fuerza: { value: 0 } }, U);
  mia.frustumCulled = false; mia.renderOrder = 1.5; mia.visible = false; mundo.add(mia);
  yo.propia = (x, z, piso, agl, rum, talla, ojo) => {      // `ojo`: dónde va la cabeza dentro del avión [x, z] en metros; el centro queda detrás o delante
    const f = piso === null || agl > .35 || U.noche.value > .95 ? 0 : 1 - agl / .35; mia.visible = f > 0; if (!f) return; mia.material.uniforms.fuerza.value = f;
    const c = Math.cos(rum), s = Math.sin(rum), a = -ojo[0], b = .8 - ojo[1]; mia.position.set(x + (a * c - b * s) / 1000, piso, z + (a * s + b * c) / 1000);
    mia.setMatrixAt(0, mm.compose(mv.set(0, Math.max(0, agl - .0035), 0), mq.setFromAxisAngle(ARRIBA, -rum), me.setScalar(talla / 1000))); mia.instanceMatrix.needsUpdate = true;
  };

  function armar(a, d) {
    const g = new T.Group(), s = armarPiso(d, pts => T.ShapeUtils.triangulateShape(pts.map(p => new T.Vector2(...p)), [])), geo = new T.BufferGeometry();
    geo.setAttribute('position', new T.Float32BufferAttribute(s.P, 3)); geo.setAttribute('q', new T.Float32BufferAttribute(s.Q, 4)); geo.setAttribute('tp', new T.Float32BufferAttribute(s.K, 1)); geo.setIndex(s.I);
    const mat = PISO.clone(); mat.uniforms = Object.assign({ letras: { value: numeros(d) } }, U); const piso = new T.Mesh(geo, mat); piso.renderOrder = 1; piso.frustumCulled = false; g.add(piso);
    const l = luces(d), gl = new T.BufferGeometry(); gl.setAttribute('position', new T.Float32BufferAttribute(l.flatMap(p => [p[0] / 1000, 0, p[1] / 1000]), 3)); gl.setAttribute('cl', new T.Float32BufferAttribute(l.flatMap(p => p[2]), 3)); const lz = new T.Points(gl, LUZ); lz.renderOrder = 2; lz.frustumCulled = false; g.add(lz);
    a.puestos = ocupados(d); a.av = new T.InstancedMesh(avion, AVION, Math.max(1, a.puestos.length)); a.av.frustumCulled = false; a.av.setColorAt(0, COLAS[0]);      // aunque no haya ninguno parqueado (Cali): sin colores, Three falla y la vista se congelaba
    const m = new T.Matrix4(), q = new T.Quaternion(), Y = new T.Vector3(0, 1, 0);
    a.puestos.forEach((p, i) => { const e = Math.max(.6, Math.min(1.75, p[3] / 21)) / 1000; m.compose(new T.Vector3(p[0] / 1000, 0, p[1] / 1000), q.setFromAxisAngle(Y, -p[2] * Math.PI / 180), new T.Vector3(e, e, e)); p.m = m.clone(); a.av.setMatrixAt(i, m); a.av.setColorAt(i, COLAS[Math.abs(Math.round(p[0] * 7 + p[1] * 3)) % COLAS.length]); });
    a.av.count = a.puestos.length; g.add(a.av); a.so = new T.InstancedMesh(avion, SOMBRA, 1); a.so.instanceMatrix = a.av.instanceMatrix; a.so.count = a.av.count; a.so.frustumCulled = false; a.so.renderOrder = 1.5; g.add(a.so); a.piso = piso; a.lz = lz; a.g = g; a.mx = (d.lon + 180) / 360 * 16384; a.mz = (raiz.Paisaje2 || raiz.Paisaje).mercY(d.lat); mundo.add(g);
  }
  // Llegan aparte: la primera vez que se va a un aeropuerto el servidor los baja y puede demorarse. Si no se pudo, prueba otra vez
  const pedirEdificios = (a, veces = 3) => fetch('/api/edificios/' + encodeURIComponent(a.id)).then(r => (r.ok ? r.json() : null)).catch(() => null).then(l => { if (hechos.get(a.id) !== a) return; if (!l) { if (veces > 1) setTimeout(() => hechos.get(a.id) === a && pedirEdificios(a, veces - 1), 95000); return; } if (!l.length) return;
    const s = armarEdificios(l, pts => T.ShapeUtils.triangulateShape(pts.map(p => new T.Vector2(...p)), [])), e = new T.BufferGeometry(); e.setAttribute('position', new T.Float32BufferAttribute(s.P, 3)); e.setAttribute('normal', new T.Float32BufferAttribute(s.N, 3)); e.setAttribute('q', new T.Float32BufferAttribute(s.Q, 4)); e.setIndex(s.I);
    a.ed = new T.Mesh(e, EDIF); a.ed.frustumCulled = false; a.es = new T.Mesh(e, SOMBRA_ED); a.es.frustumCulled = false; a.es.renderOrder = 1.5; a.es.visible = false; a.g.add(a.ed, a.es); yo.edificios = l.length; });
  const soltar = a => { hechos.delete(a.id); if (!a.g) return; if (a.ed) a.ed.geometry.dispose(); mundo.remove(a.g); a.piso.geometry.dispose(); a.piso.material.uniforms.letras.value.dispose(); a.piso.material.dispose(); a.lz.geometry.dispose(); a.av.dispose(); };
  const CERO = new T.Matrix4().makeScale(0, 0, 0); let prox = 0;

  // `lista`: aeropuertos con su distancia (paisaje.aeropuertos). `O`: el origen de ahora
  yo.paso = (lista, O, x, y, z, agl, ahora) => {
    for (const a of hechos.values()) if (a.g) a.g.position.set((a.mx - O.x) * O.esc, a.alt, (a.mz - O.z) * O.esc);
    if (ahora < prox) return; prox = ahora + 400; LUZ.uniforms.alto.value = raiz.innerHeight * Math.min(raiz.devicePixelRatio || 1, 2);
    for (const q of lista.filter(q => q.d < CERCA && q.id && agl < 3).slice(0, 2)) if (!hechos.has(q.id)) { const a = { id: q.id, alt: q.alt, d: q.d }; hechos.set(q.id, a);
      fetch('/api/planta/' + encodeURIComponent(q.id)).then(r => (r.ok ? r.json() : null)).then(d => { if (d && hechos.get(q.id) === a) { armar(a, d); pedirEdificios(a); } }).catch(() => hechos.delete(q.id)); }
    yo.hay = 0;
    for (const a of [...hechos.values()]) { const q = lista.find(l => l.id === a.id); if (!q || q.d > SUELTA) { soltar(a); continue; } if (!a.g) continue; yo.hay++;
      a.g.visible = q.d < CERCA && agl < 4; a.av.visible = q.d < 4; a.so.visible = q.d < 2.5 && U.noche.value < .95; a.lz.visible = U.noche.value > .03; if (a.es) a.es.visible = q.d < 4 && U.noche.value < .95;
      // El puesto donde te metes queda libre
      const px = x - a.g.position.x, pz = z - a.g.position.z; a.puestos.forEach((p, i) => { if (!p.fuera && agl < .1 && Math.hypot(p.m.elements[12] - px, p.m.elements[14] - pz) < .034) { p.fuera = true; a.av.setMatrixAt(i, CERO); a.av.instanceMatrix.needsUpdate = true; } }); }
  };
  return yo;
}
const API = { crear, armarPiso, armarEdificios, luces, ocupados };
raiz.Aeropuerto = API; if (typeof module !== 'undefined') module.exports = API;
})(typeof window !== 'undefined' ? window : globalThis);
