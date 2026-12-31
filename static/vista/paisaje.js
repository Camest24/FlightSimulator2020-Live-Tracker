/* paisaje.js — El paisaje real de cualquier ruta para la vista de pasajero (solo con el vuelo real).

   Fotos de Esri (las mismas del mapa de la app), relieve mundial «terrarium» y luces de ciudades de la
   NASA (por /api/noche/ciudad). El suelo se arma con cuadros de distinto tamaño: finos cerca del avión y
   grandes a lo lejos, para que en el iPad cueste lo mismo mirar Bogotá que el Amazonas. Un cuadro grande
   se queda puesto hasta que llegan los cuatro que lo reemplazan: nunca se ve un hueco.

   Las posiciones llegan en «cuadros de zoom 14» (Mercator, con decimales) y adentro se trabaja en
   kilómetros desde un origen que acompaña al avión: con números grandes la tarjeta tiembla. La escala es
   la de esa latitud (en Mercator, un kilómetro en Madrid mide más que en Medellín). */
(function (raiz) {
'use strict';
// En latitudes altas (Europa, ~47-55° N) los mosaicos Mercator cubren menos km² y a baja altura se ven >320 a la vez:
// con TOPE = 260 se expulsaban y volvían a bajar todo el tiempo, dejando el suelo borroso
const RADIO = 58, ZR = 9, N = 32, TOPE = 450;        // km a la redonda (después todo es neblina), zoom más grande, celdas por cuadro, cuadros guardados
const FOTO = 'https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/', ALTO = 'https://s3.amazonaws.com/elevation-tiles-prod/terrarium/';
const lim = (v, a, b) => Math.max(a, Math.min(b, v));
const clave = (z, x, y) => z + '/' + x + '/' + y;
const lado14 = z => Math.pow(2, 14 - z);
const latDe = mz => Math.atan(Math.sinh(Math.PI * (1 - 2 * mz / 16384)));
const mercY = lat => (1 - Math.asinh(Math.tan(lat * Math.PI / 180)) / Math.PI) / 2 * 16384;
const escala = mz => 40075.017 / 16384 * Math.cos(latDe(mz));

// Distancia en km del avión a un cuadro (0,0 a ras del suelo si está encima)
function distancia(z, x, y, a) { const l = lado14(z), dx = Math.max(x * l - a.mx, 0, a.mx - (x + 1) * l) * a.esc, dz = Math.max(y * l - a.mz, 0, a.mz - (y + 1) * l) * a.esc; return Math.hypot(dx, dz, a.agl); }
// ¿Este cuadro se ve borroso desde el avión? Entonces hacen falta sus cuatro partes. A espaldas de la
// mirada (`a.dir`) se exige la mitad: por esa ventana, al otro lado del pasillo, casi no se ve.
const partir = (z, x, y, a) => { if (z >= a.zmax) return false; const l = lado14(z), atras = a.dir && ((x + .5) * l - a.mx) * a.dir[0] + ((y + .5) * l - a.mz) * a.dir[1] < -.7 * l; return distancia(z, x, y, a) < l * a.esc * (atras ? 1 : 1.9); };
function raices(a) { const l = lado14(ZR), r = RADIO / a.esc, n = Math.pow(2, ZR), s = []; for (let y = Math.max(0, Math.floor((a.mz - r) / l)); y <= Math.min(n - 1, Math.floor((a.mz + r) / l)); y++) for (let x = Math.floor((a.mx - r) / l); x <= Math.floor((a.mx + r) / l); x++) if (distancia(ZR, x, y, a) < RADIO) s.push([ZR, x, y]); return s; }
const hijos = (z, x, y, a) => [[z + 1, 2 * x, 2 * y], [z + 1, 2 * x + 1, 2 * y], [z + 1, 2 * x, 2 * y + 1], [z + 1, 2 * x + 1, 2 * y + 1]].filter(h => distancia(...h, a) < RADIO);

// Qué se dibuja y qué hay que pedir. `estado(k)`: 'listo', 'no' (esa foto no existe) o nada.
function elegir(a, estado) {
  const pedir = [], ver = [];
  const baja = (z, x, y) => {
    const k = clave(z, x, y), e = estado(k); if (e === 'no') return null; if (!e) pedir.push({ z, x, y, k, d: distancia(z, x, y, a) / lado14(z) });
    if (partir(z, x, y, a)) { const hs = hijos(z, x, y, a), l = hs.map(h => baja(...h)); if (l.length && l.every(Boolean)) return l.flat(); if (e !== 'listo') return null; }
    return e === 'listo' ? [k] : null; };
  const rs = raices(a).map(r => baja(...r)); rs.forEach(r => r && ver.push(...r));
  pedir.sort((p, q) => p.z <= ZR + 1 || q.z <= ZR + 1 ? p.z - q.z || p.d - q.d : p.d - q.d);
  return { pedir, ver, entero: rs.length > 0 && rs.every(Boolean) };
}

// Alturas de un mosaico (km). En la costa trae puntos dañados: un «cerro» pegado a un hueco bajo el mar
// (igual que en plan.js y server/relieve.py). El fondo del mar queda negativo: así se sabe qué es agua.
function leerAlturas(d) {
  const h = new Float32Array(65536); for (let i = 0; i < 65536; i++) h[i] = d[i * 4] * 256 + d[i * 4 + 1] + d[i * 4 + 2] / 256 - 32768;
  for (let y = 0; y < 256; y++) for (let x = 0; x < 256; x++) { const v = h[y * 256 + x]; if (v < 400) continue; let b = v; for (let j = -3; j <= 3; j += 3) for (let i = -3; i <= 3; i += 3) b = Math.min(b, h[lim(y + j, 0, 255) * 256 + lim(x + i, 0, 255)]); if (b < -45) h[y * 256 + x] = 0; }
  for (let i = 0; i < 65536; i++) h[i] /= 1000; return h;
}
function rejilla(h, u0, v0, t) {                       // (N+1)² alturas del pedazo [u0, u0+t] × [v0, v0+t] del mosaico
  const n = N + 1, r = new Float32Array(n * n);
  for (let j = 0; j < n; j++) for (let i = 0; i < n; i++) { const a = (u0 + t * i / N) * 256 - .5, b = (v0 + t * j / N) * 256 - .5, x = Math.floor(a), y = Math.floor(b), s = a - x, q = b - y, en = (p, o) => h[lim(o, 0, 255) * 256 + lim(p, 0, 255)];
    r[j * n + i] = (en(x, y) * (1 - s) + en(x + 1, y) * s) * (1 - q) + (en(x, y + 1) * (1 - s) + en(x + 1, y + 1) * s) * q; }
  return r;
}
// Los aeropuertos van planos, como en el juego: el relieve satelital trae lomas donde hay pistas y edificios.
// `planos`: [{ alt, p: contorno en cuadros z14 }]. Plano hasta CASI km del contorno y de ahí a LEJOS se une al terreno.
const CASI = .15, LEJOS = .95;
function alContorno(p, x, y) {                         // distancia a un polígono convexo; 0 adentro
  let d = 1e9, mas = 0, menos = 0; const n = p.length;
  for (let i = 0; i < n; i++) { const a = p[i], b = p[(i + 1) % n], ux = b[0] - a[0], uy = b[1] - a[1], vx = x - a[0], vy = y - a[1], t = lim((vx * ux + vy * uy) / (ux * ux + uy * uy || 1), 0, 1); d = Math.min(d, Math.hypot(vx - ux * t, vy - uy * t)); ux * vy - uy * vx > 0 ? mas++ : menos++; }
  return n > 2 && !(mas && menos) ? 0 : d;
}
function aplanar(r, z, x, y, planos) {
  const l = lado14(z), n = N + 1;
  for (const q of planos) {
    const e = escala(q.p[0][1]), m = LEJOS / e; if (!q.caja) q.caja = [0, 1].flatMap(k => [Math.min(...q.p.map(v => v[k])) - m, Math.max(...q.p.map(v => v[k])) + m]);
    if (q.caja[1] < x * l || q.caja[0] > (x + 1) * l || q.caja[3] < y * l || q.caja[2] > (y + 1) * l) continue;
    for (let j = 0; j < n; j++) for (let i = 0; i < n; i++) { const X = (x + i / N) * l, Y = (y + j / N) * l; if (X < q.caja[0] || X > q.caja[1] || Y < q.caja[2] || Y > q.caja[3]) continue;
      const d = alContorno(q.p, X, Y) * e, k = j * n + i; if (d >= LEJOS || (d > CASI && r[k] <= 0)) continue;      // el mar de al lado sigue siendo mar
      const t = lim((LEJOS - d) / (LEJOS - CASI), 0, 1), s = t * t * (3 - 2 * t); r[k] = Math.max(.0005, r[k] + (q.alt - r[k]) * s); }
  }
  return r;
}
// La altura del suelo tal como quedó dibujado (los mismos dos triángulos por celda): así el avión pisa la pista
function alturaEn(r, u, v) {
  const n = N + 1, a = lim(u, 0, 1) * N, b = lim(v, 0, 1) * N, i = Math.min(N - 1, Math.floor(a)), j = Math.min(N - 1, Math.floor(b)), s = a - i, t = b - j, H = (p, q) => Math.max(0, r[q * n + p]);
  return s + t <= 1 ? H(i, j) + (H(i + 1, j) - H(i, j)) * s + (H(i, j + 1) - H(i, j)) * t : H(i + 1, j + 1) + (H(i, j + 1) - H(i + 1, j + 1)) * (1 - s) + (H(i + 1, j) - H(i + 1, j + 1)) * (1 - t);
}

function crear({ T, U, CIELO, afuera, mundo, anis }) {
  const guardado = new Map(), alturas = new Map(), luces = new Map(), planos = new Map(), listos = [], grupo = new T.Group(); mundo.add(grupo);
  const n1 = N + 1, uv = [], ix = [], borde = [];
  for (let j = 0; j < n1; j++) for (let i = 0; i < n1; i++) { uv.push(i / N, j / N); if (i < N && j < N) { const k = j * n1 + i; ix.push(k, k + n1, k + 1, k + 1, k + n1, k + n1 + 1); } }
  // Una falda alrededor tapa la rendija entre un cuadro fino y su vecino grande
  for (let i = 0; i < N; i++) borde.push(i); for (let i = 0; i < N; i++) borde.push(i * n1 + N); for (let i = N; i > 0; i--) borde.push(N * n1 + i); for (let i = N; i > 0; i--) borde.push(i * n1);
  borde.forEach((k, i) => { uv.push(uv[k * 2], uv[k * 2 + 1]); const q = n1 * n1, s = (i + 1) % borde.length; ix.push(k, borde[s], q + i, borde[s], q + s, q + i); });
  const UV = new T.Float32BufferAttribute(uv, 2), IX = new T.Uint16BufferAttribute(ix, 1);
  const negro = new T.DataTexture(new Uint8Array([0, 0, 0, 255]), 1, 1); negro.needsUpdate = true;
  const VS = 'attribute vec4 nm;varying vec3 w,n;varying vec2 u;varying float ag;void main(){vec3 p=position;w=(modelMatrix*vec4(p,1.)).xyz;n=nm.xyz;ag=nm.w;u=uv;vec2 q=w.xz-cameraPosition.xz;float c=dot(q,q)/12742.;w.y-=c;p.y-=c;gl_Position=projectionMatrix*modelViewMatrix*vec4(p,1.);}';
  const FS = CIELO + `uniform sampler2D foto,vias,ciudad;uniform float gris,kv;uniform vec3 cb,vb;varying vec3 w,n;varying vec2 u;varying float ag;void main(){vec3 v=w-cameraPosition;float L=length(v);vec3 d=v/L,nn=normalize(n);
   vec3 raw=texture2D(foto,u).rgb;vec3 b=mSuelo>.5?pow(max(raw,.0001),vec3(1.06))*1.06:pow(max(raw,.0001),vec3(.8))*1.16+vec3(.012,.008,0.);
   if(mSuelo>.5){float lum=dot(b,vec3(.3,.55,.15));b=mix(vec3(lum),b,.7);}   // la foto trae el verde más vivo de lo que se ve desde un avión (medido con fotos reales, 2026-12-31)
  
   float ver=smoothstep(-.03,.045,b.r-b.g);
   b=mix(b,vec3(dot(b,vec3(.3,.55,.15)))*vec3(1.02,1.02,1.04),gris*(.25+.45*ver));
   float det=mSuelo>.5?(fb(w.xz*46.)-.5)*.085*exp(-L/4.5)+(fb(w.xz*340.)-.5)*.14*exp(-L*3.5):(fb(w.xz*42.)-.5)*.07*exp(-L/9.)+(fb(w.xz*700.)-.5)*.13*exp(-L*9.);b+=det;
   float dif=max(dot(nn,sol),0.);if(mSuelo>.5)dif=pow(dif,.92);
   float nub=mSombras>.5?smoothstep(.48,.74,fb(w.xz*.21+sol.xz*1.8+vec2(t*.016,t*.008)))*.46*nubCov*(1.-noche):0.;
   float mar=smoothstep(.6,.98,ag);
   // Lagos y ríos tierra adentro (p. ej. lago de Zúrich): planos y azul-verdosos oscuros, reflejan el cielo y el sol
   float lago=mSuelo>.5?(1.-mar)*smoothstep(.99,0.998,nn.y)*smoothstep(.008,.06,raw.b-raw.r)*smoothstep(.36,.16,max(raw.r,raw.g))*.72:0.;
   float agua=max(mar,lago);
   b=mix(b,mix(b,vec3(.03,.13,.2),.6)*(.88+.24*fb(w.xz*21.3)),mar);
   vec3 amb=mSuelo>.5?cAmb*mix(.76,1.16,clamp(nn.y*.5+.5,0.,1.))*mix(vec3(.82,.88,1.05),vec3(1.),dif):cAmb;
   vec3 c=b*(amb+cSol*mix(dif,max(sol.y,0.),agua)*mix(1.05,1.15,mSuelo)*(1.-nub));
   c+=cSol*pow(max(dot(reflect(d,vec3(0.,1.,0.)),sol),0.),40.)*agua*.55*(.6+fb(w.xz*42.))*(1.-noche*.6);c=marea(c,d,agua,fb(w.xz*42.)*exp(-L/6.)+.5*(1.-exp(-L/6.)));
   if(noche>.02){float lu=texture2D(ciudad,cb.xy+u*cb.z).r*(1.-mar);c*=1.-.25*noche;float den=smoothstep(.03,.75,lu);vec2 g=w.xz*26.,i=floor(g),f=fract(g)-.5-(vec2(az(i),az(i+9.))-.5)*.6;float k=az(i+4.);
    float r=mix(.16,.5,smoothstep(3.,16.,L));float p=exp(-dot(f,f)/(r*r*.28))*step(k,den*.95);vec3 lz=mix(vec3(1.,.66,.3),vec3(1.,.93,.82),step(.72,az(i+2.)));vec3 bl=pow(texture2D(foto,u,4.).rgb,vec3(.8))*1.16;float ca=smoothstep(.0,.2,dot(b-bl,vec3(.4,.45,.15)));      // las calles salen más claras que su alrededor: ahí van las luces
    c+=noche*(lz*p*mix(.25,1.5,ca)+vec3(1.,.64,.3)*den*(ca*.62+.07))*exp(-L/36.)+noche*b*faros(w);
    if(kv>.5){vec2 q=vb.xy+u*vb.z;float vi=texture2D(vias,vec2(q.x,1.-q.y)).r*step(0.,min(q.x,q.y))*step(max(q.x,q.y),1.);c+=noche*mix(vec3(1.,.62,.27),vec3(1.,.86,.62),vi)*vi*(.75+.65*step(.45,az(floor(w.xz*42.))))*1.25*exp(-L/42.);}}
   gl_FragColor=vec4(niebla(c,d,L,w.y),1.);}`;
  const yo = { listo: false, medellin: false, avion: null, O: null, cuadros: 0, bajados: 0 };
  let ver = [], enVuelo = 0, proximo = 0, turno = 0;

  const bajar = async url => { const r = await fetch(url, { mode: 'cors' }); if (r.status === 404) return null; if (!r.ok) throw new Error(r.status); const b = await r.blob(); yo.bajados += b.size;
    if (raiz.createImageBitmap) return createImageBitmap(b); return new Promise((si, no) => { const i = new Image(), q = URL.createObjectURL(b); i.onload = () => { URL.revokeObjectURL(q); si(i); }; i.onerror = no; i.src = q; }); };
  const lienzo = document.createElement('canvas'); lienzo.width = lienzo.height = 256; const lx = lienzo.getContext('2d', { willReadFrequently: true });
  const reciente = (m, k, tope) => { const v = m.get(k); if (v) { m.delete(k); m.set(k, v); } else while (m.size > tope) m.delete(m.keys().next().value); return v; };
  const pedirAltura = k => { let p = reciente(alturas, k, 90); if (!p) { p = bajar(ALTO + k + '.png').then(im => { if (!im) return new Float32Array(65536); lx.drawImage(im, 0, 0); return leerAlturas(lx.getImageData(0, 0, 256, 256).data); }); p.catch(() => alturas.delete(k)); alturas.set(k, p); } return p; };
  // Los aeropuertos llegan por cuadros de zoom 8. Si el servidor no contesta, se pregunta de nuevo con el siguiente
  const planosDe = (x, y) => { const k = x + '/' + y; let p = planos.get(k); if (!p) { p = fetch('/api/planos/' + k).then(r => (r.ok ? r.json() : Promise.reject(new Error(r.status)))).then(l => l.map(([ft, c, id]) => ({ id, alt: ft * .0003048, p: c.map(([la, lo]) => [(lo + 180) / 360 * 16384, mercY(la)]) }))).catch(() => { planos.delete(k); return []; }); p.then(l => { p.lista = l; }); planos.set(k, p); } return p; };
  const luzDe = k => { let t = luces.get(k); if (!t) { t = { value: negro }; luces.set(k, t); bajar('/api/noche/ciudad/' + k + '.png').then(im => { if (!im) { luces.delete(k); return; } const x = new T.Texture(im); x.flipY = false; x.generateMipmaps = false; x.minFilter = T.LinearFilter; x.needsUpdate = true; t.value = x; }).catch(() => luces.delete(k)); } return t; };

  function pedir(q) {
    const c = { ...q, estado: '', uso: turno }; guardado.set(q.k, c); enVuelo++;
    const ez = lim(q.z - 2, 0, 13), dif = q.z - ez, y = q.y, x = ((q.x % (1 << q.z)) + (1 << q.z)) % (1 << q.z), t = 1 / (1 << dif), ex = x >> dif, ey = y >> dif;      // pasando los 180° el mundo da la vuelta
    Promise.all([bajar(FOTO + q.z + '/' + y + '/' + x + '?blankTile=false'), pedirAltura(clave(ez, ex, ey)), planosDe(x >> (q.z - 8), y >> (q.z - 8))]).then(([im, h, pl]) => { if (!im) { c.estado = 'no'; return; } c.im = im; c.r = aplanar(rejilla(h, (x - ex * (1 << dif)) * t, (y - ey * (1 << dif)) * t, t), q.z, x, y, pl); c.x0 = x; listos.push(c); })
      .catch(() => { c.reintento = performance.now() + 9000; }).then(() => { enVuelo--; });
  }
  function armar(c) {
    const km = lado14(c.z) * escala((c.y + .5) * lado14(c.z)), cel = km / N, P = [], M = []; let mi = 1e9, ma = -1e9; const H = (i, j) => Math.max(0, c.r[j * n1 + i]);
    for (let j = 0; j < n1; j++) for (let i = 0; i < n1; i++) { const a = Math.max(0, i - 1), b = Math.min(N, i + 1), e = Math.max(0, j - 1), f = Math.min(N, j + 1), nx = (H(a, j) - H(b, j)) / ((b - a) * cel), nz = (H(i, e) - H(i, f)) / ((f - e) * cel), l = Math.hypot(nx, 1, nz), y = H(i, j); mi = Math.min(mi, y); ma = Math.max(ma, y);
      P.push(i / N, y, j / N); M.push(nx / l, 1 / l, nz / l, c.r[j * n1 + i] <= 0 ? 1 : 0); }
    for (const k of borde) { P.push(P[k * 3], P[k * 3 + 1] - km * .07, P[k * 3 + 2]); M.push(M[k * 4], M[k * 4 + 1], M[k * 4 + 2], M[k * 4 + 3]); }
    const g = new T.BufferGeometry(); g.setAttribute('position', new T.Float32BufferAttribute(P, 3)); g.setAttribute('nm', new T.Float32BufferAttribute(M, 4)); g.setAttribute('uv', UV); g.setIndex(IX); g.boundingSphere = new T.Sphere(new T.Vector3(.5, (mi + ma) / 2, .5), .75 + ((ma - mi) / 2 + .35 + km * .07) / Math.min(1, km));
    const tx = new T.Texture(c.im); tx.flipY = false; tx.anisotropy = anis; tx.needsUpdate = true; if (c.z > 11 && c.im.close) tx.onUpdate = () => { c.im.close(); c.im = null; tx.onUpdate = null; };
    const s = c.z - 8, f = 1 / (1 << s), px = c.x0 >> s, py = c.y >> s, l = lado14(c.z), kv = (c.x0 + 1) * l > 4744 && c.x0 * l < 4760 && (c.y + 1) * l > 7900 && c.y * l < 7916;       // las vías reales de Medellín, de noche
    const m = afuera(new T.ShaderMaterial({ uniforms: Object.assign({ foto: { value: tx }, ciudad: luzDe(clave(8, px, py)), cb: { value: new T.Vector3((c.x0 - px * (1 << s)) * f, (c.y - py * (1 << s)) * f, f) }, kv: { value: kv ? 1 : 0 }, vb: { value: new T.Vector3((c.x0 * l - 4744) / 16, (c.y * l - 7900) / 16, l / 16) } }, U), vertexShader: VS, fragmentShader: FS }));
    c.tx = tx; c.malla = new T.Mesh(g, m); c.malla.visible = false; c.kv = kv; situar(c); grupo.add(c.malla); c.estado = 'listo';
  }
  const situar = c => { const l = lado14(c.z); c.malla.position.set((c.x * l - yo.O.x) * yo.O.esc, 0, (c.y * l - yo.O.z) * yo.O.esc); c.malla.scale.set(l * yo.O.esc, 1, l * yo.O.esc); };
  // Lo compartido (uv e índice) se suelta antes: si no, Three borra el de todos los cuadros
  const soltar = c => { if (c.malla) { const g = c.malla.geometry; g.index = null; delete g.attributes.uv; g.dispose(); c.malla.material.dispose(); c.tx.dispose(); grupo.remove(c.malla); if (c.im && c.im.close) c.im.close(); } guardado.delete(c.k); };

  // De Mercator a kilómetros alrededor del avión. Si el origen se corre, avisa cuánto para mover las nubes.
  yo.poner = (mx, mz) => { let salto = null; const O = yo.O;
    if (!O || Math.hypot(mx - O.x, mz - O.z) * O.esc > 90) { const v = O && [(mx - O.x) * O.esc, (mz - O.z) * O.esc]; yo.O = { x: Math.round(mx), z: Math.round(mz), esc: escala(mz) }; for (const c of guardado.values()) if (c.malla) situar(c);
      if (v) { salto = [(mx - yo.O.x) * yo.O.esc - v[0], (mz - yo.O.z) * yo.O.esc - v[1]]; if (Math.hypot(...v) > 400) yo.listo = false; } }
    yo.mx = mx; yo.mz = mz; return { x: (mx - yo.O.x) * yo.O.esc, z: (mz - yo.O.z) * yo.O.esc, salto }; };
  yo.altura = () => { for (const k of ver) { const c = guardado.get(k); if (!c || !c.r) continue; const l = lado14(c.z), u = yo.mx / l - c.x, v = yo.mz / l - c.y; if (u >= 0 && u < 1 && v >= 0 && v < 1) return alturaEn(c.r, u, v); } return null; };
  yo.paso = (agl, ahora, dir) => {
    for (let i = yo.listo ? (listos.length > 6 ? 2 : 1) : 5; i > 0 && listos.length; i--) { armar(listos.shift()); proximo = 0; }      // de a uno o dos por cuadro: subir varias fotos juntas da un tirón
    if (ahora < proximo || yo.mx === undefined) return; proximo = ahora + 250; turno++;
    const a = yo.avion = { mx: yo.mx, mz: yo.mz, esc: escala(yo.mz), dir, agl: Math.max(0, agl || 0), zmax: agl != null && agl < .15 ? 18 : 17 };
    const s = elegir(a, k => { const c = guardado.get(k); if (!c) return ''; c.uso = turno; if (c.reintento && performance.now() > c.reintento) { guardado.delete(k); return ''; } return c.estado; });
    for (const q of s.pedir) { if (enVuelo >= 12) break; if (!guardado.has(q.k)) pedir(q); }
    if (s.entero) yo.listo = true; const v = new Set(s.ver); yo.medellin = false;
    for (const c of guardado.values()) if (c.malla) { c.malla.visible = v.has(c.k); if (c.malla.visible && c.kv) yo.medellin = true; }
    ver = s.ver.sort((p, q) => parseInt(q, 10) - parseInt(p, 10)); yo.cuadros = ver.length; yo.faltan = s.pedir.length;
    if (guardado.size > TOPE) [...guardado.values()].filter(c => c.uso < turno - 8 && (c.malla || c.estado === 'no' || c.reintento)).sort((p, q) => p.uso - q.uso).slice(0, 24).forEach(soltar);
  };
  // Los aeropuertos de alrededor, el más cercano primero (`d`: km a su contorno), para aeropuerto.js
  yo.aeropuertos = () => { const s = new Map(); for (const p of planos.values()) for (const q of p.lista || []) { const e = yo.O.esc; if (Math.hypot(q.p[0][0] - yo.mx, q.p[0][1] - yo.mz) * e < 25) s.set(q.id, { id: q.id, alt: q.alt, d: alContorno(q.p, yo.mx, yo.mz) * e }); } return [...s.values()].sort((a, b) => a.d - b.d); };
  // El mapa de la pantalla del asiento, con las mismas fotos: unos 70 km de lado a lado
  yo.mapa = (px, w, h) => { const e = w / (70 / escala(yo.mz)); for (const c of [...guardado.values()].filter(c => c.malla && c.im && c.z <= 11).sort((p, q) => p.z - q.z)) { const l = lado14(c.z); px.drawImage(c.im, w / 2 + (c.x * l - yo.mx) * e, h / 2 + (c.y * l - yo.mz) * e, l * e + .5, l * e + .5); } };
  return yo;
}
const API = { crear, elegir, raices, distancia, leerAlturas, rejilla, alturaEn, alContorno, aplanar, mercY, escala, RADIO, ZR, N };
raiz.Paisaje = API; if (typeof module !== 'undefined') module.exports = API;
})(typeof window !== 'undefined' ? window : globalThis);
