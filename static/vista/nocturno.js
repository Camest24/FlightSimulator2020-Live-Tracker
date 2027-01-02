/* nocturno.js — La noche vista desde el suelo (beta de spotting, 2027-01-01). El usuario: «es muy clara la noche, no hay estrellas,
   debería haber dependiendo de la zona por contaminación lumínica, y la luz del avión no se siente real».

   - Cuánto alumbran las ciudades sale de las luces de la NASA (/api/noche/ciudad) a 95 km a la redonda, y por qué lado.
   - Las estrellas son puntos: con zoom no crecen, aparecen más débiles, como con binoculares. Las 90 que tienen nombre van en su sitio
     de verdad (luz.js); las demás son inventadas pero tantas como hay, y más juntas en la Vía Láctea.
   - Las luces del avión le pegan al propio avión: la baliza pinta la panza de rojo, los focos alumbran la cola y el motor. */
(function (raiz) {
'use strict';
const RAD = Math.PI / 180, lim = (v, a, b) => Math.max(a, Math.min(b, v)), suave = (a, b, x) => { x = lim((x - a) / (b - a), 0, 1); return x * x * (3 - 2 * x); };

/* De las luces de alrededor (`pon(dx, dy)`: luz de 0 a 1 a esos km al este y al norte) al resplandor: cuánto en lo alto (0 selva, 1 centro
   de una ciudad grande) y por qué lado del horizonte. Una ciudad lejana alumbra mucho menos de lo que se aleja: la mitad cada pocos km.
   El lado va en tres ondas, que es lo que cabe en dos uniformes: [a0, a1, b1, a2], [b2, a3, b3, 0] */
function resplandor(puntos) {
  let s = 0; const f = [0, 0, 0, 0, 0, 0, 0];
  for (const [x, y, v] of puntos) { const d = Math.hypot(x, y); if (d > 95 || !v) continue; const w = v / (1 + Math.pow(d / 5, 2.5)); s += w; if (d < 2.5) { f[0] += w * .5; continue; } const c = y / d, e = x / d, c2 = c * c - e * e, e2 = 2 * c * e, l = [1, 2 * c, 2 * e, 2 * c2, 2 * e2, 2 * (c2 * c - e2 * e), 2 * (e2 * c + c2 * e)]; for (let i = 0; i < 7; i++) f[i] += w * l[i] * (i > 4 ? .5 : i > 2 ? .8 : 1); }
  /* 120: medido en aeropuertos de verdad. Así Rionegro queda en .6, Bogotá en .75, Nueva York en .8 y Puerto Inírida en .02; con menos, todo era ciudad */ const k = v => 1 - Math.exp(-v / 120); return { cenit: k(s), lados: f.map(v => v / Math.max(1e-6, s) * k(s * 1.6)), crudo: s };
}
async function medir(lat, lon, trae) {
  const Z = 7, n = 1 << Z, r = lat * RAD, fx = (lon + 180) / 360 * n, fy = (1 - Math.asinh(Math.tan(r)) / Math.PI) / 2 * n, X = Math.floor(fx), Y = Math.floor(fy), km = 40075 * Math.cos(r) / n / 256, l = [], P = [];
  for (let j = -1; j < 2; j++) for (let i = -1; i < 2; i++) { const cx = Math.max(X + i - fx, 0, fx - X - i - 1) * 256 * km, cy = Math.max(Y + j - fy, 0, fy - Y - j - 1) * 256 * km; if (Math.hypot(cx, cy) < 95) l.push([X + i, Y + j]); }
  await Promise.all(l.map(async ([x, y]) => { const d = await trae('/api/noche/ciudad/' + Z + '/' + ((x + n) % n) + '/' + y + '.png').catch(() => null); if (!d) return; for (let j = 0; j < 256; j += 2) for (let i = 0; i < 256; i += 2) { const k = (j * 256 + i) * 4, v = (d[k] + d[k + 4] + d[k + 1024] + d[k + 1028]) / 1020; if (v > .01) P.push([((x - fx) * 256 + i + 1) * km, -((y - fy) * 256 + j + 1) * km, v * km * km * 4]); } }));
  return resplandor(P);
}
const leer = async url => { const b = await fetch(url).then(r => (r.ok ? r.blob() : null)); if (!b) return null; const im = await createImageBitmap(b), c = document.createElement('canvas'); c.width = c.height = 256; const x = c.getContext('2d', { willReadFrequently: true }); x.drawImage(im, 0, 0); return x.getImageData(0, 0, 256, 256).data; };
/* Hasta qué magnitud se ve: 6,6 en la selva, 3,4 en el centro de Bogotá. Con zoom se gana lo que ganan unos binoculares */
const limite = (cenit, zoom, luna) => 6.6 - 3.2 * cenit - 2.1 * (luna || 0) + Math.min(2.6, 1.6 * Math.log10(Math.max(1, zoom)) * 2);

// El resplandor en el cielo: entra en CIELO en lugar del parejo, así también lo ven la neblina y las nubes
const ENTRA = 'if(conta>.01)c+=vec3(.2,.125,.062)*conta*noche*exp(-h*6.5);';
function cielo(c) {
  if (!c.includes(ENTRA)) throw new Error('cambió el resplandor de index.html');
  return c.replace('vec3 cielo(vec3 d){', 'uniform vec4 reA,reB;float porLado(vec2 q){float c=-q.y,s=q.x,c2=c*c-s*s,s2=2.*c*s;return max(0.,reA.x+reA.y*c+reA.z*s+reA.w*c2+reB.x*s2+reB.y*(c2*c-s2*s)+reB.z*(s2*c+c2*s));}\nvec3 cielo(vec3 d){')
    .replace(ENTRA, 'if(noche>.3&&conta>.005){float g_=porLado(normalize(d.xz+1e-4));c+=noche*(vec3(.25,.178,.1)*g_*exp(-h*6.5)+vec3(.05,.045,.034)*conta*(.35+.65*exp(-h*2.6)));}');
}

const azar = s => () => { s = (s + 0x6D2B79F5) | 0; let t = Math.imul(s ^ (s >>> 15), 1 | s); t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t; return ((t ^ (t >>> 14)) >>> 0) / 4294967296; };
const POLO = [-.8676, -.1981, .456], CENTRO = [-.055, -.8734, -.4839];          // el plano y el centro de la Vía Láctea, los mismos de index.html
// El catálogo: [x, y, z, magnitud, color] por estrella. Por cada magnitud hay unas tres veces más
function catalogo(conocidas, n = 20000, tope = 8.2) {
  const az = azar(41), r = []; for (const e of conocidas) { const a = e[0] * 15 * RAD, d = e[1] * RAD; r.push(Math.cos(d) * Math.cos(a), Math.cos(d) * Math.sin(a), Math.sin(d), e[2], e[3]); }
  for (let i = 0; i < n;) { const z = az() * 2 - 1, a = az() * 6.28318, q = Math.sqrt(1 - z * z), v = [q * Math.cos(a), q * Math.sin(a), z], l = v[0] * POLO[0] + v[1] * POLO[1] + v[2] * POLO[2], c = .5 + .5 * (v[0] * CENTRO[0] + v[1] * CENTRO[1] + v[2] * CENTRO[2]), m = tope + Math.log10(1 - az() * (1 - Math.pow(10, -.47 * (tope - 3)))) / .47;
    if (az() > .3 + (.35 + .6 * c) * Math.exp(-l * l * 14) * lim((m - 3) / 3, .3, 1.2)) continue; r.push(...v, m, (az() + az() - 1) * 1.1); i++; }
  return new Float32Array(r);
}
function estrellas({ T, U, mundo, conocidas }) {
  const D = catalogo(conocidas), b = new T.InterleavedBuffer(D, 5), g = new T.BufferGeometry(); g.setAttribute('position', new T.InterleavedBufferAttribute(b, 3, 0)); g.setAttribute('q', new T.InterleavedBufferAttribute(b, 2, 3));
  const u = { ecu: U.ecu, t: U.t, noche: U.noche, conta: U.conta, reA: U.reA, reB: U.reB, tope: { value: 6 }, px: { value: 1 }, turno: { value: 0 } };
  const m = new T.ShaderMaterial({ transparent: true, depthWrite: false, depthTest: false, blending: T.CustomBlending, blendSrc: T.OneFactor, blendDst: T.OneFactor, uniforms: u,
    vertexShader: `uniform mat3 ecu;uniform float t,tope,px,noche;uniform vec4 reA,reB;attribute vec2 q;varying vec3 c;
     float porLado(vec2 q){float c=-q.y,s=q.x,c2=c*c-s*s,s2=2.*c*s;return max(0.,reA.x+reA.y*c+reA.z*s+reA.w*c2+reB.x*s2+reB.y*(c2*c-s2*s)+reB.z*(s2*c+c2*s));}
     void main(){vec3 p=position*ecu;c=vec3(0.);gl_Position=vec4(2.,2.,2.,1.);gl_PointSize=1.;if(p.y<.004)return;
     float aire=.22/max(p.y,.03),ve=tope-q.x-aire-2.6*porLado(normalize(p.xz))*exp(-p.y*6.);if(ve<=0.)return;          // cerca del horizonte hay más aire, y más luz de ciudad
     vec4 k=projectionMatrix*vec4(mat3(viewMatrix)*p*100.,1.);gl_Position=k;float b=(.2+1.1*min(1.,ve/3.4))*noche,f=q.x*91.7+position.x*400.;
     b*=1.-min(.62,.1+.05/max(p.y,.08))*(.5+.5*sin(t*(9.+4.*fract(f))+f)*sin(t*5.3+f*1.7));
     vec3 w=q.y<0.?mix(vec3(1.),vec3(.68,.8,1.),min(1.,-q.y)):mix(vec3(1.),vec3(1.,.76,.52),min(1.,q.y));gl_PointSize=px*(2.3+max(0.,ve-1.6)*.72);c=w*b;}`,
    fragmentShader: 'varying vec3 c;void main(){float r=length(gl_PointCoord-.5)*2.;gl_FragColor=vec4(c*(exp(-r*r*3.6)-.027),1.);}' });
  const P = new T.Points(g, m); P.frustumCulled = false; P.renderOrder = -8.5; P.visible = false; mundo.add(P); return { malla: P, u };
}
// La Vía Láctea y la luna van dentro del domo del cielo: `d` hacia dónde mira, `c` el color ya puesto
const DOMO = `uniform sampler2D carta;uniform vec3 tLuna;uniform mat3 ecu;uniform vec4 luna;uniform vec3 lunaS;uniform float via;
 vec3 nocturno(vec3 c,vec3 D){float pu=length(fwidth(D)),le=clamp(pu/.001,.1,1.);if(noche<.3)return c;          // le: 1 a simple vista; con zoom se expone para la luna, así el halo baja y salen las manchas
if(via>.01&&D.y>0.){vec3 E=ecu*D;float l=dot(E,vec3(-.8676,-.1981,.456)),ce=.5+.5*dot(E,vec3(-.055,-.8734,-.4839));vec3 q=E*3.1;float nu=fb(q.xy*4.+q.z*2.)*.6+fb(q.yz*9.+q.x*5.)*.4,w=exp(-l*l*mix(46.,17.,ce))*(.35+.95*ce*ce);
  c+=vec3(.62,.68,.86)*w*via*noche*(.02+.15*smoothstep(.34,.72,nu))*(1.-.75*smoothstep(.5,.68,fb(q.xz*6.+q.y*3.))*exp(-l*l*150.))*smoothstep(.02,.3,D.y);}
  if(luna.w>.01){float m=dot(D,luna.xyz);if(m>.9){vec3 o=(D-luna.xyz*m)/.00455;float q=dot(o,o),bo=smoothstep(1.,.95,q);vec3 n=o-luna.xyz*sqrt(max(0.,1.-q));float lu=smoothstep(-.04,.16,dot(n,lunaS));
   vec3 po=vec3(0.,0.,1.)*ecu,y=normalize(po-luna.xyz*dot(po,luna.xyz)),x=cross(luna.xyz,y);vec2 s=vec2(dot(o,x),dot(o,y));vec3 mapa=texture2DLodEXT(carta,s*.5+.5,log2(max(1.,pu/.0000178))).rgb;
   c=mix(c,tLuna*pow(mapa,vec3(1.35+.45*(1.-le)))*mix(1.9,2.1,le)*(.012+lu),bo*noche);c+=tLuna*vec3(.5,.56,.7)*(exp(-(1.-m)*900.)*.22+exp(-(1.-m)*12000.)*.2)*luna.w*noche*le;}}return c;}`;

/* Las luces propias sobre la pintura. Cada lámpara: dónde está (`p`, metros del modelo), para dónde alumbra (`d`; sin él, para todos
   lados), qué color y qué tan fuerte. `de`: con qué luz se prende */
const DE = { mas: 12 };
function lamparas(luz, caja) {
  const l = [], en = n => luz[n], ancho = caja[1][0], cola = caja[0][2], pon = (p, c, f, de, d, abre) => { if (p && l.length < DE.mas) l.push({ p, c, f, de, d: d ? norma(d) : null, abre: abre || 0 }); };
  pon(en('BeaconTop'), [1, .06, .03], 9, 'baliza'); pon(en('BeaconBelly'), [1, .06, .03], 15, 'baliza');
  for (const s of [1, -1]) { const n = en(s > 0 ? 'NavigationRedPoint' : 'NavigationGreenPoint') || en(s > 0 ? 'NavigationRed' : 'NavigationGreen'); pon(n && [n[0], n[1] + .25, n[2] + .6], s > 0 ? [1, .05, .03] : [.05, 1, .3], .32, 'nav');
    const e = en(s > 0 ? 'StrobeWingLeftOuterPoint' : 'StrobeWingRightOuterPoint') || n; pon(e && [e[0], e[1] + .5, e[2] + .5], [.9, .95, 1], 26, 'estrobo');
    const w = en(s > 0 ? 'WingLeft' : 'WingRight') || en(s > 0 ? 'EngineLeft' : 'EngineRight'); pon(w && [w[0] + s * .3, w[1] + .15, w[2]], [1, .9, .74], 16, 'ala', [s * .62, -.16, -.75], .72);
    // El foco de la cola sale de la punta del estabilizador, apuntando al logo
    const g = en(s > 0 ? 'LogoLeft' : 'LogoRight') || (w && [s * ancho * .16, caja[1][1] * .22, cola * .9]); pon(g && [g[0], g[1] + .1, g[2]], [1, .93, .8], 34, 'logo', [-s * .42, .86, .05], .5); }
  return l;
}
const norma = v => { const l = Math.hypot(...v); return v.map(x => x / l); };
const LAMPARAS = `uniform vec4 lamP[${DE.mas}],lamD[${DE.mas}];uniform vec3 lamC[${DE.mas}],rebote;uniform float nLam;
 vec3 alumbra(vec3 n,vec3 v,vec3 pin){vec3 s=vec3(0.);for(int i=0;i<${DE.mas};i++){if(float(i)>=nLam)break;if(lamP[i].w<.001)continue;vec3 l=lamP[i].xyz-v;float q=dot(l,l);l/=sqrt(q);float a=max(dot(n,l),0.)+.06;if(lamD[i].w>.01)a*=smoothstep(lamD[i].w,min(1.,lamD[i].w+.3),dot(-l,lamD[i].xyz));s+=lamC[i]*(a*lamP[i].w/(1.5+q));}
  return s*pin;}`;

/* Dónde están esa noche las estrellas, la luna y el sol. `q`: {zulu, dia, anio} del juego, o nada: esta noche a las 8 y media de allá */
function astros(Luz, lat, lon, q) {
  const ya = new Date(), anio = (q && q.anio) || ya.getUTCFullYear(), dia = (q && q.dia) || Math.floor((Date.UTC(ya.getUTCFullYear(), ya.getUTCMonth(), ya.getUTCDate()) - Date.UTC(ya.getUTCFullYear(), 0, 0)) / 864e5), zulu = q && q.zulu != null ? q.zulu : (20.5 - lon / 15) * 3600;
  const n = Luz.dias(zulu, dia, anio), g = Luz.giro(n, lat, lon), luna = Luz.luna(n, lat, lon), m = 357.528 + .9856003 * n, l = (280.46 + .9856474 * n + 1.915 * Math.sin(m * RAD)) * RAD, e = 23.439 * RAD, hacia = o => { const a = o.az * RAD, h = o.el * RAD; return [Math.sin(a) * Math.cos(h), Math.sin(h), -Math.cos(a) * Math.cos(h)]; };
  return { ecu: g, luna, haciaLuna: hacia(luna), haciaSol: hacia(Luz.alCielo(g, Math.cos(l), Math.cos(e) * Math.sin(l), Math.sin(e) * Math.sin(l))), claro: Luz.claroDeLuna(luna) };
}
// Los haces de los focos en el aire húmedo: se ven de lado y a contraluz, nunca desde atrás
function haces({ T, U, mundo }) {
  const g = new T.BufferGeometry(), p = [], f = [], ix = []; for (let k = 0; k < 3; k++) for (let i = 0; i < 9; i++) { p.push(k, i / 8, -1, k, i / 8, 1); if (i < 8) { const a = k * 18 + i * 2; ix.push(a, a + 1, a + 2, a + 2, a + 1, a + 3); } }
  g.setAttribute('position', new T.Float32BufferAttribute(p, 3)); g.setIndex(ix);
  const u = { o: { value: [0, 1, 2].map(() => new T.Vector3()) }, dir: { value: new T.Vector3() }, fu: { value: new T.Vector3() } };
  const m = new T.ShaderMaterial({ transparent: true, depthWrite: false, side: T.DoubleSide, blending: T.AdditiveBlending, uniforms: u, vertexShader: 'uniform vec3 o[3],dir,fu;varying vec3 k;void main(){int i=int(position.x+.5);vec3 q=o[i]+dir*position.y*.13,v=normalize(q-cameraPosition),s=cross(dir,v);float l=length(s);q+=s/max(l,.001)*position.z*(.00045+position.y*.0105);float c=dot(-v,dir);k=vec3(position.y,position.z,(i==0?fu.x:i==1?fu.y:fu.z)*smoothstep(.02,.3,l)*(.3+1.6*pow(max(c,0.),4.)));gl_Position=projectionMatrix*viewMatrix*vec4(q,1.);}', fragmentShader: 'varying vec3 k;void main(){float a=exp(-k.y*k.y*4.2)*pow(1.-k.x,2.2)/(.16+k.x*3.);gl_FragColor=vec4(vec3(1.,.96,.86)*a*k.z*.05,1.);}' });
  const M = new T.Mesh(g, m); M.frustumCulled = false; M.renderOrder = 29; M.visible = false; mundo.add(M); return { malla: M, u };
}
const API = { astros, haces, resplandor, medir, leer, limite, cielo, catalogo, estrellas, DOMO, lamparas, LAMPARAS, DE, suave };
raiz.Nocturno = API; if (typeof module !== 'undefined') module.exports = API;
})(typeof window !== 'undefined' ? window : globalThis);
