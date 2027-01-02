/* paisaje2.js — El terreno de la vista con el vuelo real (y de prueba-terreno.html). Copia de paisaje.js con otra forma de dibujar:
   1. montañas con el doble de triángulos donde hay relieve, y la luz calculada punto por punto (`normales`), no por esquina;
   2. la foto del cuadro que se está viendo se cambia por sus cuatro hijas (`afinar`): el doble de nítida, los mismos cuadros;
   3. el color es el de la foto, tal cual (`alReves`), y a lo lejos el aire la vuelve azul antes de blanquearla;
   4. se ve a 150 km y no a 58.
   Mismo contrato que paisaje.js, que se queda para quien apague «Nubes y terreno nuevos».

   Lo de siempre:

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
const RADIO = 150, ZR = 8, N = 64, TOPE = 400, NIT = 128, FINOS = 70;        // km a la redonda, zoom más grande, celdas por cuadro (la mitad donde es plano), cuadros guardados, puntos de luz por lado, fotos dobles a la vez (1,4 MB cada una)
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
// Con zoom (`a.zoom`, la cámara en tierra) lo que entra en la pantalla se pide más fino y lo demás no: un cerro a 15 km se ve como a 4
const enMira = (l, x, y, a) => { const dx = (x + .5) * l - a.mx, dy = (y + .5) * l - a.mz, L = Math.hypot(dx, dy), R = .75 * l; if (L < R) return true; const c = (dx * a.dir[0] + dy * a.dir[1]) / L; return Math.acos(lim(c, -1, 1)) - Math.asin(R / L) < a.medio; };
const partir = (z, x, y, a) => { if (z >= a.zmax || (a.tapado && a.tapado(z, x, y))) return false; const l = lado14(z), d = distancia(z, x, y, a); if (a.zoom > 1 && d >= l * a.esc * 1.9 && d < l * a.esc * 1.9 * a.zoom && z < 16 && enMira(l, x, y, a)) return true; const atras = a.dir && ((x + .5) * l - a.mx) * a.dir[0] + ((y + .5) * l - a.mz) * a.dir[1] < -.7 * l; return d < l * a.esc * (atras ? 1 : 1.9); };
/* El perfil del horizonte visto desde un punto quieto: para cada lado, qué tan alto tapa el terreno hasta cada distancia. Con él se sabe
   qué cuadros quedan detrás de un cerro: ni se dibujan ni se pide su detalle. Desde Rionegro eran dos de cada tres. Lo usa la cámara en
   tierra; desde un avión no sirve, porque casi nada tapa nada. `alturaDe(x, z)`: km, o null si todavía no llega ese suelo */
const LADOS = 180, TRAMOS = 52, lejosDe = k => .03 * Math.pow(1.18, k), tramoDe = d => Math.floor(Math.log(d / .03) / Math.log(1.18));
function horizonte() {
  const t = new Float32Array(LADOS * TRAMOS).fill(-9), yo = { t, va: 0, listo: false, x: 0, z: 0, ojo: 0,
    desde(x, z, ojo) { if (Math.hypot(x - yo.x, z - yo.z) > .0005 || Math.abs(ojo - yo.ojo) > .0003) { Object.assign(yo, { x, z, ojo, va: 0, listo: false }); t.fill(-9); } },
    medir(n, alturaDe) { for (; n-- > 0; yo.va++) { if (yo.va >= LADOS) { yo.va = 0; yo.listo = true; } const a = (yo.va + .5) / LADOS * 2 * Math.PI, sx = Math.sin(a), sz = -Math.cos(a); let m = -9; for (let k = 0; k < TRAMOS; k++) { const d = lejosDe(k), h = alturaDe(yo.x + sx * d, yo.z + sz * d); if (h !== null) m = Math.max(m, (h - yo.ojo) / d - d / 12742); t[yo.va * TRAMOS + k] = m; } } },
    // ¿Queda tapado un cuadro cuyo punto más alto es `ma`? (x0, z0: su esquina; l: su lado, todo en km). Ante la duda, no
    tapa(x0, z0, l, ma) { const dx = Math.max(x0 - yo.x, 0, yo.x - x0 - l), dz = Math.max(z0 - yo.z, 0, yo.z - z0 - l), d = Math.hypot(dx, dz); if (d < .25) return false; const lejos = d + l * 1.42, k = Math.min(TRAMOS - 1, tramoDe(d) - 1); if (k < 0) return false; const alto = (ma - yo.ojo) / (ma > yo.ojo ? d : lejos) - d / 12742 + .0012;
      const cx = x0 + l / 2 - yo.x, cz = z0 + l / 2 - yo.z, L = Math.hypot(cx, cz), an = Math.atan2(cx, -cz), me = Math.asin(Math.min(1, .71 * l / L)), i0 = Math.floor((an - me) / (2 * Math.PI) * LADOS - .5) - 1, i1 = Math.ceil((an + me) / (2 * Math.PI) * LADOS - .5) + 1;
      for (let i = i0; i <= i1; i++) if (t[(((i % LADOS) + LADOS) % LADOS) * TRAMOS + k] < alto) return false; return true; } }; return yo;
}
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

// El PNG de alturas se abre a mano y no con un lienzo: Brave (y Safari en privado) cambian al azar algunos puntos de lo que
// una página lee de un lienzo, y aquí un solo punto cambiado son 256 m: el suelo salía lleno de cráteres. Devuelve RGBA, o
// null si no es el PNG de siempre (256×256, 8 bits, sin entrelazar)
async function leerPNG(b) {
  const v = new DataView(b), partes = []; let canales = 0;
  if (b.byteLength < 57 || v.getUint32(0) !== 0x89504e47) return null;
  for (let p = 8; p + 12 <= b.byteLength;) { const n = v.getUint32(p), t = v.getUint32(p + 4); if (t === 0x49484452) { canales = { 2: 3, 6: 4 }[v.getUint8(p + 17)]; if (!canales || v.getUint32(p + 8) !== 256 || v.getUint32(p + 12) !== 256 || v.getUint8(p + 16) !== 8 || v.getUint8(p + 20)) return null; } else if (t === 0x49444154) partes.push(new Uint8Array(b, p + 8, n)); else if (t === 0x49454e44) break; p += n + 12; }
  const e = new Uint8Array(await new Response(new Blob(partes).stream().pipeThrough(new DecompressionStream('deflate'))).arrayBuffer()), w = 256 * canales, d = new Uint8Array(w * 256), s = new Uint8ClampedArray(262144); if (e.length < (w + 1) * 256) return null;
  for (let y = 0; y < 256; y++) { const f = e[y * (w + 1)], o = y * (w + 1) + 1, k = y * w;
    for (let x = 0; x < w; x++) { const a = x >= canales ? d[k + x - canales] : 0, u = y ? d[k + x - w] : 0, c = y && x >= canales ? d[k + x - w - canales] : 0; let m = 0;
      if (f === 1) m = a; else if (f === 2) m = u; else if (f === 3) m = (a + u) >> 1; else if (f === 4) { const pa = Math.abs(u - c), pb = Math.abs(a - c), pc = Math.abs(a + u - 2 * c); m = pa <= pb && pa <= pc ? a : pb <= pc ? u : c; }
      d[k + x] = e[o + x] + m; } }
  for (let i = 0; i < 65536; i++) { s[i * 4] = d[i * canales]; s[i * 4 + 1] = d[i * canales + 1]; s[i * 4 + 2] = d[i * canales + 2]; s[i * 4 + 3] = 255; } return s;
}
// Un punto suelto muy distinto de los ocho que lo rodean no es un cerro, es un dato malo: toma la altura de los vecinos
function sinSueltos(h, c) {
  const o = h.slice(), q = new Float32Array(8), tope = Math.max(.06, 4 * c);
  for (let y = 0; y < 256; y++) for (let x = 0; x < 256; x++) { const k = y * 256 + x, v = o[k]; if (Math.abs(v - o[y * 256 + (x ? x - 1 : 1)]) < tope && Math.abs(v - o[(y ? y - 1 : 1) * 256 + x]) < tope) continue; let n = 0; for (let j = -1; j < 2; j++) for (let i = -1; i < 2; i++) if ((i || j) && x + i >= 0 && x + i < 256 && y + j >= 0 && y + j < 256) q[n++] = o[(y + j) * 256 + x + i]; const l = q.subarray(0, n).sort(), m = l[n >> 1]; if (v > l[n - 1] + tope || v < l[0] - tope || Math.abs(v - m) > tope && (v >= l[n - 2] || v <= l[1])) h[k] = m; }
  return h;
}
// Donde se unen dos mapas (los paralelos enteros) vienen a veces una o dos filas de puntos a miles de metros bajo el mar. Llegando a
// Rionegro, en 6° norte, `suavizar` regaba esa zanja por el cuadro entero y en la ventana quedaba un hueco por el que se veía el cielo
// (2026-12-31). Una zanja o un muro así de angosto no existe: toma la altura de los dos lados. `tope`: metros
function sinRayas(h, tope) {
  const o = h.slice();
  for (const [paso, otro] of [[256, 1], [1, 256]]) for (let i = 0; i < 256; i++) {
    const k = i * paso, a1 = i ? k - paso : -1, a2 = i > 1 ? k - 2 * paso : a1, b1 = i < 255 ? k + paso : -1, b2 = i < 254 ? k + 2 * paso : b1, A1 = a1 < 0 ? b1 : a1, A2 = a1 < 0 ? b2 : a2, B1 = b1 < 0 ? a1 : b1, B2 = b1 < 0 ? a2 : b2;
    for (let j = 0; j < 256; j++) { const q = j * otro, v = o[k + q]; if (Math.abs(v - o[A1 + q]) < tope && Math.abs(v - o[B1 + q]) < tope) continue;
      let x = Math.max(o[A1 + q], o[A2 + q]), y = Math.max(o[B1 + q], o[B2 + q]); if (v > x - tope || v > y - tope) { x = Math.min(o[A1 + q], o[A2 + q]); y = Math.min(o[B1 + q], o[B2 + q]); if (v < x + tope || v < y + tope) continue; }
      if (h[k + q] === v) h[k + q] = (x + y) / 2; }
  }
  return h;
}
// Alturas de un mosaico (km). En la costa trae puntos dañados: un «cerro» pegado a un hueco bajo el mar
// (igual que en plan.js y server/relieve.py). El fondo del mar queda negativo: así se sabe qué es agua.
function leerAlturas(d, c) {
  const h = new Float32Array(65536); for (let i = 0; i < 65536; i++) h[i] = d[i * 4] * 256 + d[i * 4 + 1] + d[i * 4 + 2] / 256 - 32768;
  sinRayas(h, Math.max(60, 4000 * (c || 0)));
  for (let y = 0; y < 256; y++) for (let x = 0; x < 256; x++) { const v = h[y * 256 + x]; if (v < 400) continue; let b = v; for (let j = -3; j <= 3; j += 3) for (let i = -3; i <= 3; i += 3) b = Math.min(b, h[lim(y + j, 0, 255) * 256 + lim(x + i, 0, 255)]); if (b < -45) h[y * 256 + x] = 0; }
  for (let i = 0; i < 65536; i++) h[i] /= 1000; return h;
}
// Escalones falsos: en Medellín un cerro trae 100 m de golpe entre dos puntos y la foto salía estirada en una pared.
// Ninguna ladera pasa de TALUD (62°): lo que sobra se reparte cuesta abajo. `c`: km entre dos puntos
const TALUD = 1.9;
function suavizar(h, c) {
  const a = TALUD * c, b = a * Math.SQRT2;
  for (let y = 0; y < 256; y++) for (let x = 0; x < 256; x++) { const k = y * 256 + x; let v = h[k]; if (x) v = Math.min(v, h[k - 1] + a); if (y) { v = Math.min(v, h[k - 256] + a); if (x) v = Math.min(v, h[k - 257] + b); if (x < 255) v = Math.min(v, h[k - 255] + b); } h[k] = v; }
  for (let y = 255; y >= 0; y--) for (let x = 255; x >= 0; x--) { const k = y * 256 + x; let v = h[k]; if (x < 255) v = Math.min(v, h[k + 1] + a); if (y < 255) { v = Math.min(v, h[k + 256] + a); if (x < 255) v = Math.min(v, h[k + 257] + b); if (x) v = Math.min(v, h[k + 255] + b); } h[k] = v; }
  return h;
}
/* El relieve fino (2027-01-01): el de Esri, del mismo sitio de las fotos. El de siempre es de un radar del 2000 y en Rionegro es puro
   ruido; en este se reconocen las quebradas y hasta la pista. Viene en LERC, un formato suyo que se abre aquí a mano: 257 × 257 alturas
   en metros, y la orilla de un mosaico es la misma del vecino (en el otro el punto va en la mitad de su cuadrito) */
const FINO = 'https://elevation3d.arcgis.com/arcgis/rest/services/WorldElevation3D/Terrain3D/ImageServer/tile/';
function leerLerc(b) {
  const v = new DataView(b), B = new Uint8Array(b); if (b.byteLength < 66 || String.fromCharCode(...B.subarray(0, 9)) !== 'CntZImage') return null;
  const alto = v.getInt32(18, true), ancho = v.getInt32(22, true), paso = 2 * v.getFloat64(26, true), n = alto * ancho, r = new Float32Array(n); let p = 34, hay = null;
  if (alto !== 257 || ancho !== 257) return null;
  { const by = v.getInt32(p, true), largo = v.getInt32(p + 8, true), mas = v.getFloat32(p + 12, true); p += 16;          // qué puntos traen dato: una fila de bits comprimida
    if (largo > 0) { const m = new Uint8Array((n + 7) >> 3); let o = 0, q = p; for (;;) { let k = v.getInt16(q, true); q += 2; if (k === -32768) break; if (k > 0) while (k--) m[o++] = B[q++]; else { const x = B[q++]; while (k++) m[o++] = x; } } hay = m; } else if (!by && !mas) return r;
    p += largo; }
  const ny = v.getInt32(p, true), nx = v.getInt32(p + 4, true), mas = v.getFloat32(p + 12, true), by = alto / ny | 0, bx = ancho / nx | 0; p += 16; const val = new Float32Array(Math.max(n, 1));
  for (let j = 0; j <= ny; j++) { const H = j < ny ? by : alto % by; if (!H) continue;
    for (let i = 0; i <= nx; i++) { const W = i < nx ? bx : ancho % bx; if (!W) continue; const k = B[p++], tipo = k & 63; if (tipo > 3) return null; if (tipo === 2) continue;
      let base = 0, c = 0; if (tipo) { const q = k >> 6; if (q === 2) base = v.getInt8(p++); else if (q === 1) { base = v.getInt16(p, true); p += 2; } else { base = v.getFloat32(p, true); p += 4; } }
      if (tipo === 1) { const g = B[p++], bits = g & 63, q = g >> 6; if (q === 2) c = B[p++]; else if (q === 1) { c = v.getUint16(p, true); p += 2; } else { c = v.getUint32(p, true); p += 4; }
        const bytes = Math.ceil(c * bits / 8), pal = new Uint32Array(Math.ceil(bytes / 4)); for (let o = 0; o < bytes; o++) pal[o >> 2] |= B[p + o] << (8 * (o & 3)); p += bytes; if (pal.length) pal[pal.length - 1] <<= 8 * (pal.length * 4 - bytes);
        const tope = Math.ceil((mas - base) / paso), mm = Math.pow(2, bits) - 1; let w = 0, a = 0, q0 = 0;
        for (let o = 0; o < c; o++) { let x = 0; if (bits) { if (!q0) { a = pal[w++]; q0 = 32; } if (q0 >= bits) { x = (a >>> (q0 - bits)) & mm; q0 -= bits; } else { const f = bits - q0; x = ((a & mm) << f) & mm; a = pal[w++]; q0 = 32 - f; x += a >>> q0; } } val[o] = x < tope ? base + x * paso : mas; } }
      let o = 0; for (let y = 0; y < H; y++) for (let x = 0; x < W; x++) { const q = (j * by + y) * ancho + i * bx + x; if (hay && !(hay[q >> 3] & (128 >> (q & 7)))) continue; if (tipo === 0) { r[q] = v.getFloat32(p, true); p += 4; } else r[q] = tipo === 1 ? val[o++] : base; } } }
  return r;
}
// Cómo se lee un mosaico de alturas, sea el de 256 o el de 257
const forma = h => (h.length === 66049 ? [257, 0] : [256, .5]);
function rejilla(h, u0, v0, t, N_ = N) {                       // (N+1)² alturas del pedazo [u0, u0+t] × [v0, v0+t] del mosaico
  const N = N_, n = N + 1, [W, of] = forma(h), r = new Float32Array(n * n);
  for (let j = 0; j < n; j++) for (let i = 0; i < n; i++) { const a = (u0 + t * i / N) * 256 - of, b = (v0 + t * j / N) * 256 - of, x = Math.floor(a), y = Math.floor(b), s = a - x, q = b - y, en = (p, o) => h[lim(o, 0, W - 1) * W + lim(p, 0, W - 1)];
    r[j * n + i] = (en(x, y) * (1 - s) + en(x + 1, y) * s) * (1 - q) + (en(x, y + 1) * (1 - s) + en(x + 1, y + 1) * s) * q; }
  return r;
}
// Hacia dónde mira cada punto del suelo, en una imagen (`normales`): con la luz por esquina las laderas eran facetas
function normales(h, u0, v0, t, km) {
  const d = new Uint8Array(NIT * NIT * 4), [W, of] = forma(h), U = W - 1, en = (p, o) => { const x = lim(p, 0, U), y = lim(o, 0, U), a = Math.floor(x), b = Math.floor(y), s = x - a, q = y - b, c = Math.min(U, a + 1), e = Math.min(U, b + 1); return (h[b * W + a] * (1 - s) + h[b * W + c] * s) * (1 - q) + (h[e * W + a] * (1 - s) + h[e * W + c] * s) * q; };
  const paso = Math.max(.75, t * 256 / NIT), k = 2 * paso * km / (t * 256);
  for (let j = 0; j < NIT; j++) for (let i = 0; i < NIT; i++) { const x = (u0 + t * (i + .5) / NIT) * 256 - of, y = (v0 + t * (j + .5) / NIT) * 256 - of, nx = (Math.max(0, en(x - paso, y)) - Math.max(0, en(x + paso, y))) / k, nz = (Math.max(0, en(x, y - paso)) - Math.max(0, en(x, y + paso))) / k, l = Math.hypot(nx, 1, nz), q = (j * NIT + i) * 4;
    d[q] = 127.5 + 127.5 * nx / l; d[q + 1] = 127.5 + 127.5 * nz / l; d[q + 2] = en(x, y) <= 0 ? 255 : 0; d[q + 3] = 255; }
  return d;
}
// De cada cuántos puntos va un triángulo: 1 en un valle suizo, 4 en la sabana de Bogotá, según lo que se notaría quitarlos
function salto(r, km, falla = .018, pasos = [4, 2]) { const n = Math.round(Math.sqrt(r.length)), N = n - 1; for (const e of pasos) { const h = e / 2; let m = 0; for (let j = h; j < N; j += e) for (let i = h; i < N; i += e) { const k = j * n + i, q = h * n; m = Math.max(m, Math.abs(r[k] - (r[k - q - h] + r[k + q + h] + r[k - q + h] + r[k + q - h]) / 4)); } if (m < km * falla) return e; } return 1; }
// Los aeropuertos van planos, como en el juego: el relieve satelital trae lomas donde hay pistas y edificios.
// `planos`: [{ alt, p: contorno en cuadros z14 }]. Plano hasta CASI km del contorno y de ahí a LEJOS se une al terreno.
// Era .15 y .95, y tapaba el morro donde está cada aeropuerto: 224 m en Bucaramanga (idea del usuario, 2027-01-01)
const CASI = .03, LEJOS = .22;
function alContorno(p, x, y) {                         // distancia a un polígono convexo; 0 adentro
  let d = 1e9, mas = 0, menos = 0; const n = p.length;
  for (let i = 0; i < n; i++) { const a = p[i], b = p[(i + 1) % n], ux = b[0] - a[0], uy = b[1] - a[1], vx = x - a[0], vy = y - a[1], t = lim((vx * ux + vy * uy) / (ux * ux + uy * uy || 1), 0, 1); d = Math.min(d, Math.hypot(vx - ux * t, vy - uy * t)); ux * vy - uy * vx > 0 ? mas++ : menos++; }
  return n > 2 && !(mas && menos) ? 0 : d;
}
function aplanar(r, z, x, y, planos) {
  const l = lado14(z), n = Math.round(Math.sqrt(r.length)), N = n - 1;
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
  const n = Math.round(Math.sqrt(r.length)), N = n - 1, a = lim(u, 0, 1) * N, b = lim(v, 0, 1) * N, i = Math.min(N - 1, Math.floor(a)), j = Math.min(N - 1, Math.floor(b)), s = a - i, t = b - j, H = (p, q) => Math.max(0, r[q * n + p]);
  return s + t <= 1 ? H(i, j) + (H(i + 1, j) - H(i, j)) * s + (H(i, j + 1) - H(i, j)) * t : H(i + 1, j + 1) + (H(i, j + 1) - H(i + 1, j + 1)) * (1 - s) + (H(i + 1, j) - H(i + 1, j + 1)) * (1 - t);
}

/* Todo lo de un cuadro que son puras cuentas (abrir las alturas, la malla, las normales). Con el relieve fino lo hace un trabajador
   aparte: en el hilo de la pantalla, cuando llegaban doce cuadros juntos, eran 60 ms de tirón */
const GRANO = 128, PASOS = [8, 4, 2];
function cuadro(h, q) {
  const r = aplanar(rejilla(h, q.u0, q.v0, q.t, GRANO), q.z, q.x, q.y, q.pl), nor = normales(h, q.u0, q.v0, q.t, q.km), e = salto(r, q.km, q.falla, PASOS), M = GRANO / e, n1 = GRANO + 1, m1 = M + 1, falda = Math.max(q.km * .05, .012), P = new Float32Array((m1 * m1 + 4 * M) * 3); let mi = 1e9, ma = -1e9, o = 0;
  for (let j = 0; j <= M; j++) for (let i = 0; i <= M; i++) { const y = Math.max(0, r[j * e * n1 + i * e]); if (y < mi) mi = y; if (y > ma) ma = y; P[o++] = i / M; P[o++] = y; P[o++] = j / M; }
  for (const k of orilla(M)) { P[o++] = P[k * 3]; P[o++] = P[k * 3 + 1] - falda; P[o++] = P[k * 3 + 2]; }
  return { r, nor, e, P, mi, ma, falda };
}
const orilla = M => { const n1 = M + 1, b = []; for (let i = 0; i < M; i++) b.push(i); for (let i = 0; i < M; i++) b.push(i * n1 + M); for (let i = M; i > 0; i--) b.push(M * n1 + i); for (let i = M; i > 0; i--) b.push(i * n1); return b; };
// El del trabajador: pide las alturas (las finas y, si no hay, las de siempre), las guarda y contesta con el cuadro hecho
function trabajar(yo) {
  const mapas = new Map(), trae = k => { let p = mapas.get(k); if (p) { mapas.delete(k); mapas.set(k, p); return p; } const [z, x, y] = k.split('/').map(Number), l = lado14(z), c = l * escala((y + .5) * l) / 256;
    p = fetch(FINO + z + '/' + y + '/' + x + '?blankTile=false').then(async r => { const h = r.ok ? leerLerc(await r.arrayBuffer()) : null; if (!h) throw new Error('sin'); for (let i = 0; i < h.length; i++) h[i] /= 1000; return h; })
      .catch(async () => { const r = await fetch(ALTO + k + '.png', { mode: 'cors' }); if (r.status === 404) return new Float32Array(65536); if (!r.ok) throw new Error(r.status); const d = await leerPNG(await r.arrayBuffer()); if (!d) throw new Error('png'); return suavizar(sinSueltos(leerAlturas(d, c), c), c); });
    p.catch(() => mapas.delete(k)); mapas.set(k, p); while (mapas.size > 90) mapas.delete(mapas.keys().next().value); return p; };
  yo.onmessage = ({ data: q }) => { (q.fotos ? Promise.all(q.fotos.map(u => fetch(u, { mode: 'cors' }).then(r => (r.ok ? r.blob() : null)).then(b => b && createImageBitmap(b)))).then(l => { if (l.some(i => !i)) return { id: q.id, nada: 1 }; const n = Math.sqrt(l.length), m = 512 / n, k = new OffscreenCanvas(512, 512), x = k.getContext('2d'); l.forEach((im, i) => { x.drawImage(im, (i % n) * m, (i / n | 0) * m, m, m); im.close(); }); return { id: q.id, im: k.transferToImageBitmap() }; })
    : trae(q.k).then(h => ({ id: q.id, ...cuadro(h, q) }))).then(r => yo.postMessage(r, r.im ? [r.im] : r.P ? [r.P.buffer, r.r.buffer, r.nor.buffer] : []), e => yo.postMessage({ id: q.id, mal: String(e) })); };
}
// `fino`: relieve de Esri, mallas del doble y lo que pide el zoom. Lo usa la cámara en tierra (?relieve=0 lo apaga)
function crear({ T, U, CIELO, afuera, mundo, anis, fino }) {
  let obreros = null, turnoO = 0, numero = 0; const esperan = new Map(); if (fino) try { const src = URL.createObjectURL(new Blob(['importScripts(' + JSON.stringify(new URL(fino.archivo || 'paisaje2.js', location.href).href) + ');Paisaje2.trabajar(self);'], { type: 'text/javascript' })); obreros = [0, 1].map(() => { const w = new Worker(src); w.onmessage = ({ data }) => { const q = esperan.get(data.id); esperan.delete(data.id); if (q) data.mal ? q[1](new Error(data.mal)) : q[0](data); }; return w; }); } catch (e) { obreros = null; }
  const encargar = (q, n) => new Promise((si, no) => { q.id = ++numero; esperan.set(q.id, [si, no]); obreros[n === undefined ? turnoO++ % 2 : n % 2].postMessage(q); });
  const guardado = new Map(), alturas = new Map(), luces = new Map(), planos = new Map(), listos = [], grupo = new T.Group(); mundo.add(grupo);
  // Tres mallas compartidas, de más a menos triángulos. Una falda alrededor tapa la rendija entre un cuadro fino y su vecino grande
  const hacer = M => { const n1 = M + 1, uv = [], ix = [], borde = [];
    for (let j = 0; j < n1; j++) for (let i = 0; i < n1; i++) { uv.push(i / M, j / M); if (i < M && j < M) { const k = j * n1 + i; ix.push(k, k + n1, k + 1, k + 1, k + n1, k + n1 + 1); } }
    for (let i = 0; i < M; i++) borde.push(i); for (let i = 0; i < M; i++) borde.push(i * n1 + M); for (let i = M; i > 0; i--) borde.push(M * n1 + i); for (let i = M; i > 0; i--) borde.push(i * n1);
    borde.forEach((k, i) => { uv.push(uv[k * 2], uv[k * 2 + 1]); const q = n1 * n1, s = (i + 1) % borde.length; ix.push(k, borde[s], q + i, borde[s], q + s, q + i); });
    return { M, borde, UV: new T.Float32BufferAttribute(uv, 2), IX: new T.Uint16BufferAttribute(ix, 1) }; }, MALLAS = obreros ? Object.fromEntries([1, 2, 4, 8].map(e => [e, hacer(GRANO / e)])) : { 1: hacer(N), 2: hacer(N / 2), 4: hacer(N / 4) };
  const negro = new T.DataTexture(new Uint8Array([0, 0, 0, 255]), 1, 1); negro.needsUpdate = true;
  const VS = 'varying vec3 w;varying vec2 u;void main(){vec3 p=position;w=(modelMatrix*vec4(p,1.)).xyz;u=uv;vec2 q=w.xz-cameraPosition.xz;float c=dot(q,q)/12742.;w.y-=c;p.y-=c;gl_Position=projectionMatrix*modelViewMatrix*vec4(p,1.);}';
  // La foto ya trae la luz de un día claro sobre suelo plano: aquí solo se corrige lo que cambia por la ladera y por la hora
  const FS = CIELO + `uniform sampler2D foto,vias,ciudad,nor;uniform float gris,kv,vieja,selva;uniform sampler2D sombras;uniform vec4 zona;uniform float media,hasta;uniform vec3 hora;uniform vec3 cb,vb,tono;varying vec3 w;varying vec2 u;
   // La foto al natural, como la muestra Cesium (el usuario las comparó el 2026-12-30 y le gustó así): se le aplica al revés
   // la curva de color que afuera() pone al final, para que de día salga en pantalla el mismo color de la foto
   vec3 alReves(vec3 p){if(mTono<.5)return p;vec3 y=pow(min(p,vec3(.97)),vec3(2.2)),A=2.51-2.43*y,B=.59*y-.03;return pow(max((B+sqrt(B*B+.56*y*A))/(2.*A),0.)/1.08,vec3(1./2.2));}
   void main(){vec3 v=w-cameraPosition;float L=length(v);vec3 d=v/L;
   // Cuánta nube hay entre este punto y el sol (nubes2.js dibuja el mapa); más allá del mapa, el promedio
   float tapa=0.;if(zona.w>.01){vec2 zo=(w.xz-zona.xy)*zona.z;tapa=mix(texture2D(sombras,zo+.5).r,media,smoothstep(.24,.48,length(zo)))*(1.-noche)*mix(.45,1.,smoothstep(0.,.2,sol.y));vec2 le=w.xz-cameraPosition.xz;tapa*=smoothstep(hasta+.15,hasta-.15,w.y+dot(le,le)/12742.);}
   vec4 q=texture2D(nor,u);vec3 nn=vec3(q.r*2.-1.,0.,q.g*2.-1.);nn.y=sqrt(max(.02,1.-dot(nn.xz,nn.xz)));nn=normalize(nn);
   vec3 b=texture2D(foto,u).rgb;b=alReves(mix(b,mix(tono+vec3(.224,.246,.211)+b*vec3(.43,.43,.44),vec3(.16,.23,.27),.9*smoothstep(.02,.09,b.b-b.r)),vieja));          // vieja: hasta el nivel 11 es otra fuente, oscura y anaranjada (medido en 16 sitios); lo que cambia de una región a otra lo aprende tono (abajo). Sus lagos vienen turquesa: van del color de los de la foto buena
   b*=1.+(fb(w.xz*300.)-.5)*.14*exp(-L*2.2);                                                          // grano de pasto solo a menos de un kilómetro
   float dif=max(dot(nn,sol),0.),pl=max(sol.y,.12),nub=zona.w>.01?tapa*.9:mSombras>.5?smoothstep(.5,.74,fb(w.xz*.21+sol.xz*1.8+vec2(t*.016,t*.008)))*.4*nubCov*(1.-noche):0.;
   float mar=smoothstep(.6,.98,q.b),lago=(1.-mar)*smoothstep(.9975,.9998,nn.y)*smoothstep(.0,.05,b.b-b.r)*smoothstep(.34,.14,max(b.r,b.g))*.8,agua=max(mar,lago);
   b=mix(b,mix(b,vec3(.02,.09,.16),.62),mar);b*=1.-.3*mar*smoothstep(.25,.95,-d.y);
   float cla=dot(b,vec3(.3,.56,.14)),gri=1.-smoothstep(.06,.16,max(max(b.r,b.g),b.b)-min(min(b.r,b.g),b.b));
   b+=vec3(.115,.125,.085)*smoothstep(.3,.06,cla)*exp(-L*.9)*(1.-agua)*(1.-noche);b+=vec3(.062,.06,.036)*smoothstep(.42,.1,cla)*(1.-exp(-L*.9))*exp(-L/9.)*(1.-agua)*(1.-noche);          // de cerca y de día el pasto no es negro: muchas fotos vienen subexpuestas (Cartagena)
   // La selva plana es tan oscura que desde crucero el azul del aire la tapaba y parecía mar. Al final se le baja el azul (aclararle el verde la volvía mar turquesa)
   // Solo donde todo alrededor es selva: lo mide esSelva y es un valor parejo. Por punto o por cuadro, la sabana de Bogotá y el Magdalena salían a parches
   float verde=selva*smoothstep(0.,.05,b.g-b.r)*smoothstep(4.,13.,L)*smoothstep(95.,30.,L)*(1.-agua)*(1.-noche);
   vec3 plano=cAmb+cSol*pl,luzA=cAmb*mix(.95,1.05,nn.y)+cSol*mix(dif,pl,agua)*(1.-nub);
   vec3 c=b*pow(luzA/plano,vec3(mix(.62,.2,smoothstep(.2,.55,sol.y))))*(zona.w>.01?hora:min(vec3(1.),plano*vec3(1.04,1.,1.)));          // con el sol alto la foto ya trae sus sombras; con el sol bajo manda la ladera
   // La foto se tomó con sol. A la sombra de una nube solo llega la luz del cielo, menos y más fría: se multiplica. Antes se
   // mezclaba con un gris fijo y en vez de sombra parecía un vidrio ahumado encima del suelo (vuelo MPTO-SKRG del 2026-12-31)
   c*=mix(vec3(1.),vec3(.56,.62,.72),tapa);
   c*=mix(vec3(1.),vec3(.42,.45,.52),smoothstep(.5,.78,cla)*gri*smoothstep(.3,.06,sol.y)*(1.-noche)*smoothstep(4.3,3.5,w.y));          // las nubes que ya venían en la foto: con el sol bajo se quedaban blancas entre las rosadas. La nieve de los picos no se toca
   c+=cSol*(1.-tapa)*pow(max(dot(reflect(d,vec3(0.,1.,0.)),sol),0.),60.)*agua*.5*(.6+fb(w.xz*42.))*(1.-noche*.6);c=marea(c,d,max(mar*.8,lago*.4),fb(w.xz*42.)*exp(-L/6.)+.5*(1.-exp(-L/6.)));
   if(noche>.02){float lu=texture2D(ciudad,cb.xy+u*cb.z).r*(1.-mar);c*=1.-.25*noche;float den=smoothstep(.03,.75,lu);vec2 g=w.xz*26.,i=floor(g),f=fract(g)-.5-(vec2(az(i),az(i+9.))-.5)*.6;float k=az(i+4.);
    float r=mix(.16,.5,smoothstep(3.,16.,L));float p=exp(-dot(f,f)/(r*r*.28))*step(k,den*.95);vec3 lz=mix(vec3(1.,.66,.3),vec3(1.,.93,.82),step(.72,az(i+2.)));vec3 bl=texture2D(foto,u,4.).rgb;float ca=smoothstep(.0,.2,dot(b-bl,vec3(.4,.45,.15)));vec3 b2=texture2D(foto,u,2.5).rgb;ca*=mix(1.,.16,smoothstep(.42,.62,dot(b2,vec3(.4,.45,.15))));          // un techo blanco grande también es claro en la foto, pero no alumbra: las calles son delgadas y con la foto borrosa se pierden
   
    c+=noche*(lz*p*mix(.25,1.5,ca)+vec3(1.,.64,.3)*den*(ca*.62+.07))*exp(-L/36.)+noche*b*faros(w);}
   c=niebla(c,d,L,w.y);          // con manchas grandes y suaves parecía olas: van chicas y encima el grano de las copas
   if(verde>.01){float gc=fb(w.xz*1.9)*.55+fb(w.xz*7.3)*.45*exp(-L/45.)+.2*(1.-exp(-L/45.));c=mix(c,mix(vec3(dot(c,vec3(.3,.56,.14))),c,.62)*vec3(.62,.72,.52)*(.62+.76*gc),verde);}
   gl_FragColor=vec4(c,1.);}`;
  const yo = { listo: false, medellin: false, avion: null, O: null, cuadros: 0, bajados: 0, finos: 0 };
  let ver = [], enVuelo = 0, proximo = 0, turno = 0;

  const traer = async url => { const r = await fetch(url, { mode: 'cors' }); if (r.status === 404) return null; if (!r.ok) throw new Error(r.status); const b = await r.blob(); yo.bajados += b.size; return b; };
  const imagen = b => raiz.createImageBitmap ? createImageBitmap(b) : new Promise((si, no) => { const i = new Image(), q = URL.createObjectURL(b); i.onload = () => { URL.revokeObjectURL(q); si(i); }; i.onerror = no; i.src = q; });
  const bajar = async url => { const b = await traer(url); return b && imagen(b); };
  const lienzo = document.createElement('canvas'); lienzo.width = lienzo.height = 256; const lx = lienzo.getContext('2d', { willReadFrequently: true });
  const reciente = (m, k, tope) => { const v = m.get(k); if (v) { m.delete(k); m.set(k, v); } else while (m.size > tope) m.delete(m.keys().next().value); return v; };
  const puntos = async b => { try { const d = await leerPNG(await b.arrayBuffer()); if (d) return d; } catch (e) { /* un navegador viejo: por el lienzo */ }
    const im = await imagen(b); lx.drawImage(im, 0, 0); if (im.close) im.close(); return lx.getImageData(0, 0, 256, 256).data; };
  const pedirAltura = k => { let p = reciente(alturas, k, 90); if (!p) { p = traer(ALTO + k + '.png').then(async b => { if (!b) return new Float32Array(65536); const [z, , y] = k.split('/').map(Number), l = lado14(z), c = l * escala((y + .5) * l) / 256; return suavizar(sinSueltos(leerAlturas(await puntos(b), c), c), c); }); p.catch(() => alturas.delete(k)); alturas.set(k, p); } return p; };
  // Los aeropuertos llegan por cuadros de zoom 8. Si el servidor no contesta, se pregunta de nuevo con el siguiente
  const planosDe = (x, y) => { const k = x + '/' + y; let p = planos.get(k); if (!p) { p = fetch('/api/planos/' + k).then(r => (r.ok ? r.json() : Promise.reject(new Error(r.status)))).then(l => l.map(([ft, c, id]) => ({ id, alt: ft * .0003048, p: c.map(([la, lo]) => [(lo + 180) / 360 * 16384, mercY(la)]) }))).catch(() => { planos.delete(k); return []; }); p.then(l => { p.lista = l; }); planos.set(k, p); } return p; };
  const luzDe = k => { let t = luces.get(k); if (!t) { t = { value: negro }; luces.set(k, t); bajar('/api/noche/ciudad/' + k + '.png').then(im => { if (!im) { luces.delete(k); return; } const x = new T.Texture(im); x.flipY = false; x.generateMipmaps = false; x.minFilter = T.LinearFilter; x.needsUpdate = true; t.value = x; }).catch(() => luces.delete(k)); } return t; };

  function pedir(q) {
    const c = { ...q, estado: '', uso: turno }; guardado.set(q.k, c); enVuelo++;
    const ez = lim(q.z - 1, 0, 15), dif = q.z - ez, y = q.y, x = ((q.x % (1 << q.z)) + (1 << q.z)) % (1 << q.z), t = 1 / (1 << dif), ex = x >> dif, ey = y >> dif;      // pasando los 180° el mundo da la vuelta
    if (obreros) { const km = lado14(q.z) * escala((q.y + .5) * lado14(q.z)); Promise.all([bajar(FOTO + q.z + '/' + y + '/' + x + '?blankTile=false'), planosDe(x >> (q.z - 8), y >> (q.z - 8)).then(pl => encargar({ k: clave(ez, ex, ey), u0: (x - ex * (1 << dif)) * t, v0: (y - ey * (1 << dif)) * t, t, z: q.z, x, y, km, falla: fino.falla || .004, pl: pl.map(p => ({ alt: p.alt, p: p.p })) }, ex + ey))]).then(([im, d]) => { if (!im) { c.estado = 'no'; return; } c.im = im; c.x0 = x; Object.assign(c, { r: d.r, nor: d.nor, e: d.e, hecho: d }); listos.push(c); })
      .catch(() => { c.reintento = performance.now() + 9000; }).then(() => { enVuelo--; }); return; }
    Promise.all([bajar(FOTO + q.z + '/' + y + '/' + x + '?blankTile=false'), pedirAltura(clave(ez, ex, ey)), planosDe(x >> (q.z - 8), y >> (q.z - 8))]).then(([im, h, pl]) => { if (!im) { c.estado = 'no'; return; } c.im = im; c.r = aplanar(rejilla(h, (x - ex * (1 << dif)) * t, (y - ey * (1 << dif)) * t, t), q.z, x, y, pl); c.x0 = x; const km = lado14(q.z) * escala((q.y + .5) * lado14(q.z)); c.nor = normales(h, (x - ex * (1 << dif)) * t, (y - ey * (1 << dif)) * t, t, km); c.e = salto(c.r, km); listos.push(c); })
      .catch(() => { c.reintento = performance.now() + 9000; }).then(() => { enVuelo--; });
  }
  function armar(c) {
    const km = lado14(c.z) * escala((c.y + .5) * lado14(c.z)), G = MALLAS[c.e], M = G.M, e = N / M, n1 = N + 1, P = [], falda = Math.max(km * .05, .06); let mi = 1e9, ma = -1e9;
    const H = c.hecho; c.hecho = null; if (H) { mi = H.mi; ma = H.ma; c.techo = ma + Math.min(.03, km * .004); } else {
    for (let j = 0; j <= M; j++) for (let i = 0; i <= M; i++) { const y = Math.max(0, c.r[j * e * n1 + i * e]); mi = Math.min(mi, y); ma = Math.max(ma, y); P.push(i / M, y, j / M); }
    for (const k of G.borde) P.push(P[k * 3], P[k * 3 + 1] - falda, P[k * 3 + 2]); }
    const g = new T.BufferGeometry(); g.setAttribute('position', H ? new T.BufferAttribute(H.P, 3) : new T.Float32BufferAttribute(P, 3)); g.setAttribute('uv', G.UV); g.setIndex(G.IX); g.boundingSphere = new T.Sphere(new T.Vector3(.5, (mi + ma) / 2, .5), .75 + ((ma - mi) / 2 + .35 + falda) / Math.min(1, km));
    const nt = new T.DataTexture(c.nor, NIT, NIT, T.RGBAFormat); nt.minFilter = T.LinearMipmapLinearFilter; nt.magFilter = T.LinearFilter; nt.generateMipmaps = true; nt.needsUpdate = true; c.nt = nt; c.nor = null;
    const tx = new T.Texture(c.im); tx.flipY = false; tx.anisotropy = anis; tx.needsUpdate = true; if (c.z > 11 && c.im.close) tx.onUpdate = () => { c.im.close(); c.im = null; tx.onUpdate = null; };
    const s = c.z - 8, f = 1 / (1 << s), px = c.x0 >> s, py = c.y >> s, l = lado14(c.z), kv = (c.x0 + 1) * l > 4744 && c.x0 * l < 4760 && (c.y + 1) * l > 7900 && c.y * l < 7916;       // las vías reales de Medellín, de noche
    const m = afuera(new T.ShaderMaterial({ uniforms: Object.assign({ foto: { value: tx }, nor: { value: nt }, vieja: { value: c.z <= 11 ? 1 : 0 }, tono, selva, ciudad: luzDe(clave(8, px, py)), cb: { value: new T.Vector3((c.x0 - px * (1 << s)) * f, (c.y - py * (1 << s)) * f, f) }, kv: { value: kv ? 1 : 0 }, vb: { value: new T.Vector3((c.x0 * l - 4744) / 16, (c.y * l - 7900) / 16, l / 16) } }, U), vertexShader: VS, fragmentShader: FS }));
    c.tx = tx; c.malla = new T.Mesh(g, m); c.malla.visible = false; c.kv = kv; situar(c); if (obreros) { c.malla.updateMatrix(); c.malla.matrixAutoUpdate = false; } grupo.add(c.malla); c.estado = 'listo';
  }
  // La foto fina de los cuadros a la vista: sus hijas pegadas en una de 512. El nivel 10 se arma con el 12, que ya es de la
  // fuente buena; 8 y 9 quedan con el color corregido, porque serían cientos de fotos
  let afinando = 0;
  // Cuánto se aleja aquí la corrección general de la foto buena: Suiza quedaba oscura y Santo Domingo clara, en parches cuadrados
  const selva = { value: 0 }, tono = { value: new T.Vector3() }, meta = new T.Vector3(), chico = document.createElement('canvas'); chico.width = chico.height = 8; const cx = chico.getContext('2d', { willReadFrequently: true }); let sabe = 0, monte = 0;
  const media = im => { cx.drawImage(im, 0, 0, 8, 8); const d = cx.getImageData(0, 0, 8, 8).data, m = [0, 0, 0]; for (let i = 0; i < 256; i++) if (i % 4 < 3) m[i % 4] += d[i] / 16320; return m; };
  const aprender = (vieja, buena) => { const a = media(vieja), b = media(buena); if (a[2] > a[0] * 1.15 && a[2] > a[1] * .95) return;          // el agua no cuenta
    const f = new T.Vector3(b[0] - .224 - a[0] * .43, b[1] - .246 - a[1] * .43, b[2] - .211 - a[2] * .44).clampScalar(-.2, .2); meta.lerp(f, sabe ? .2 : 1); if (!sabe) tono.value.copy(f); sabe = 1; };
  // Qué tanto de lo que se ve es selva cerrada y baja: verde oscuro en casi todos los puntos de la foto y a menos de 700 m
  const esSelva = (im, r) => { cx.drawImage(im, 0, 0, 8, 8); const d = cx.getImageData(0, 0, 8, 8).data; let n = 0; for (let i = 0; i < 256; i += 4) if (d[i + 1] - d[i + 2] > 18 && d[i + 1] - d[i] > 10 && d[i + 1] < 92) n++; monte += ((r[r.length >> 1] < .7 && n > 50 ? 1 : 0) - monte) * .12; };
  const afinar = c => { c.afino = 1; const b = c.z === 10 ? 2 : 1, n = 1 << b, z = c.z + b, m = 512 / n; afinando += n * n; const urls = Array.from({ length: n * n }, (_, i) => FOTO + z + '/' + (c.y * n + (i / n | 0)) + '/' + (c.x0 * n + i % n) + '?blankTile=false');
    if (obreros) { encargar({ fotos: urls }).then(d => { if (!c.malla || !d.im) { if (d.im) d.im.close(); return; } finos.push([c, d.im]); }).catch(() => { c.afino = 0; }).then(() => { afinando -= n * n; }); return; }
    Promise.all(urls.map(bajar)).then(l => {
    if (!c.malla || l.some(i => !i)) return; const k = document.createElement('canvas'); k.width = k.height = 512; const x = k.getContext('2d'); l.forEach((im, i) => { x.drawImage(im, (i % n) * m, (i / n | 0) * m, m, m); if (im.close) im.close(); });
    if (c.z <= 11 && c.im) aprender(c.im, k); if (c.r) esSelva(k, c.r);
    const tx = new T.Texture(k); tx.flipY = false; tx.anisotropy = anis; tx.needsUpdate = true; tx.onUpdate = () => { k.width = k.height = 0; tx.onUpdate = null; }; const v = c.tx, q = c.malla.material.uniforms; q.foto.value = tx; q.vieja.value = 0; c.tx = tx; v.dispose(); c.afino = 2; yo.finos++;
  }).catch(() => { c.afino = 0; }).then(() => { afinando -= n * n; }); };
  // Las fotos dobles que ya pegó el trabajador: se suben de a una por cuadro, que cada una pesa 1,4 MB
  const finos = [], ponerFina = ([c, im]) => { if (!c.malla) { im.close(); return; } if (c.z <= 11 && c.im) aprender(c.im, im); if (c.r) esSelva(im, c.r); const tx = new T.Texture(im); tx.flipY = false; tx.anisotropy = anis; tx.needsUpdate = true; tx.onUpdate = () => { im.close(); tx.onUpdate = null; }; const v = c.tx, q = c.malla.material.uniforms; q.foto.value = tx; q.vieja.value = 0; c.tx = tx; v.dispose(); c.afino = 2; yo.finos++; };
  const situar = c => { const l = lado14(c.z); c.malla.position.set((c.x * l - yo.O.x) * yo.O.esc, 0, (c.y * l - yo.O.z) * yo.O.esc); c.malla.scale.set(l * yo.O.esc, 1, l * yo.O.esc); c.malla.updateMatrix(); };
  // Lo compartido (uv e índice) se suelta antes: si no, Three borra el de todos los cuadros
  const soltar = c => { if (c.malla) { const g = c.malla.geometry; g.index = null; delete g.attributes.uv; g.dispose(); c.malla.material.dispose(); c.tx.dispose(); c.nt.dispose(); grupo.remove(c.malla); c.malla = null; if (c.im && c.im.close) c.im.close(); } guardado.delete(c.k); };

  // De Mercator a kilómetros alrededor del avión. Si el origen se corre, avisa cuánto para mover las nubes.
  yo.muestra = () => afuera(new T.ShaderMaterial({ uniforms: Object.assign({}, U), vertexShader: VS, fragmentShader: FS }));          // un material igual a los del suelo, para compilarlo antes de que llegue la primera foto
  yo.poner = (mx, mz) => { let salto = null; const O = yo.O;
    if (!O || Math.hypot(mx - O.x, mz - O.z) * O.esc > 90) { const v = O && [(mx - O.x) * O.esc, (mz - O.z) * O.esc]; yo.O = { x: Math.round(mx), z: Math.round(mz), esc: escala(mz) }; for (const c of guardado.values()) if (c.malla) situar(c);
      if (v) { salto = [(mx - yo.O.x) * yo.O.esc - v[0], (mz - yo.O.z) * yo.O.esc - v[1]]; if (Math.hypot(...v) > 400) yo.listo = false; } }
    yo.mx = mx; yo.mz = mz; return { x: (mx - yo.O.x) * yo.O.esc, z: (mz - yo.O.z) * yo.O.esc, salto }; };
  yo.altura = () => { for (const k of ver) { const c = guardado.get(k); if (!c || !c.r) continue; const l = lado14(c.z), u = yo.mx / l - c.x, v = yo.mz / l - c.y; if (u >= 0 && u < 1 && v >= 0 && v < 1) { yo.zAltura = c.z; return alturaEn(c.r, u, v); } } return null; };
  // La altura del suelo en otro punto (en los mismos kilómetros del mundo), del cuadro más fino a la vista
  yo.alturaDe = (x, z) => { const mx = x / yo.O.esc + yo.O.x, mz = z / yo.O.esc + yo.O.z; if (verDe !== ver) { verDe = ver; verSi = new Map(ver.map(k => [k, guardado.get(k)])); nivs = [...new Set(ver.map(k => parseInt(k, 10)))].sort((a, b) => b - a); } for (const n of nivs) { const l = lado14(n), i = Math.floor(mx / l), j = Math.floor(mz / l), c = verSi.get(clave(n, i, j)); if (c && c.r) return alturaEn(c.r, mx / l - i, mz / l - j); } return null; }; let verDe = null, verSi = null, nivs = [];
  const HO = obreros && fino.quieto ? horizonte() : null; yo.HO = HO; let medido = -1, falto = 0, quieta = '', despierta = 0;
  const tapado = (z, x, y) => { const c = guardado.get(clave(z, x, y)); if (!c || c.techo === undefined) return false; const l = lado14(z); return HO.tapa((x * l - yo.O.x) * yo.O.esc, (y * l - yo.O.z) * yo.O.esc, l * yo.O.esc, c.techo); };
  yo.armados = 0; yo.paso = (agl, ahora, dir, mira) => {
    tono.value.lerp(meta, .04); selva.value += (Math.max(0, Math.min(1, (monte - .45) / .3)) - selva.value) * .04; yo.monte = monte;
    if (finos.length && !(listos.length && yo.listo)) { ponerFina(finos.shift()); yo.armados++; } for (let i = yo.listo ? (listos.length > 6 ? 2 : 1) : 5; i > 0 && listos.length; i--) { armar(listos.shift()); yo.armados++; proximo = 0; }      // de a uno o dos por cuadro: subir varias fotos juntas da un tirón
    // Seis lados por cuadro; da otra vuelta cada vez que llega suelo nuevo
    if (HO && mira && yo.O && yo.mx !== undefined) { HO.desde((yo.mx - yo.O.x) * yo.O.esc, (yo.mz - yo.O.z) * yo.O.esc, mira.ojo); if (yo.listo && (falto > 0 || medido !== yo.armados)) { if (falto <= 0) { medido = yo.armados; falto = LADOS; } HO.medir(6, yo.alturaDe); falto -= 6; } }
    if (ahora < proximo || yo.mx === undefined) return;
    /* La cámara de tierra no se mueve: cuando la zona ya está completa no hay nada que escoger otra vez. Solo se despierta si gira, cambia
       el zoom o llega algo (y cada cinco segundos, por si acaso) */
    if (HO && mira && dir) { const q = [yo.mx.toFixed(4), yo.mz.toFixed(4), Math.round((mira.zoom || 1) * 4), Math.round(Math.atan2(dir[0], dir[1]) * (mira.zoom > 1.2 ? 14 : 4)), Math.round((mira.medio || 0) * 10)].join(); if (q === quieta && yo.listo && !yo.faltan && !enVuelo && !afinando && !listos.length && !finos.length && falto <= 0 && ahora < despierta) { yo.duerme = true; return; } if (q !== quieta || ahora >= despierta || !yo.listo || yo.faltan || enVuelo || afinando) despierta = ahora + 5000; quieta = q; yo.duerme = false; }
    proximo = ahora + 250; turno++;
    const a = yo.avion = { mx: yo.mx, mz: yo.mz, esc: escala(yo.mz), dir, agl: Math.max(0, agl || 0), zmax: agl != null && agl < .15 ? 18 : 17, zoom: 1, tapado: HO && HO.listo ? tapado : null, ...mira };
    const s = elegir(a, k => { const c = guardado.get(k); if (!c) return ''; c.uso = turno; if (c.reintento && performance.now() > c.reintento) { guardado.delete(k); return ''; } return c.estado; });
    for (const q of s.pedir) { if (enVuelo >= 12) break; if (!guardado.has(q.k)) pedir(q); }
    if (s.entero) yo.listo = true; const v = new Set(s.ver); yo.medellin = false;
    for (const c of guardado.values()) if (c.malla) { c.malla.visible = v.has(c.k) && !(a.tapado && tapado(c.z, c.x, c.y)); if (c.malla.visible && c.kv) yo.medellin = true; }
    let dobles = 0; for (const c of guardado.values()) if (c.afino) dobles++;
    // Las finas que ya no se ven sueltan el cupo: si no, al girar no quedaba para lo de adelante
    if (dobles > FINOS - 12) for (const c of [...guardado.values()].filter(c => c.afino === 2 && !v.has(c.k)).sort((p, q) => p.uso - q.uso).slice(0, 6)) { soltar(c); dobles--; }
    yo.dobles = dobles; yo.viejas = () => ver.map(k => guardado.get(k)).filter(c => c && c.malla && c.malla.material.uniforms.vieja.value).map(c => c.k + (c.afino ? '*' : ''));
    const delante = c => { const l = lado14(c.z); return ((c.x + .5) * l - a.mx) * dir[0] + ((c.y + .5) * l - a.mz) * dir[1] > -.7 * l; };
    if (s.pedir.length < 6 && dobles < FINOS) for (const c of s.ver.map(k => guardado.get(k)).filter(c => c.malla && c.malla.visible && !c.afino && c.z > 9 && c.z < 18 && (c.z < 12 || dobles < FINOS - 22) && delante(c)).sort((p, q) => (p.z > 11) - (q.z > 11) || distancia(p.z, p.x, p.y, a) / lado14(p.z) - distancia(q.z, q.x, q.y, a) / lado14(q.z))) { if (afinando >= 16) break; afinar(c); }
    ver = s.ver.sort((p, q) => parseInt(q, 10) - parseInt(p, 10)); yo.cuadros = ver.length; if (HO) { yo.vistos = 0; for (const k of ver) if (guardado.get(k).malla.visible) yo.vistos++; } yo.faltan = s.pedir.length;
    if (guardado.size > (HO ? 750 : TOPE)) [...guardado.values()].filter(c => c.uso < turno - 8 && (c.malla || c.estado === 'no' || c.reintento)).sort((p, q) => p.uso - q.uso).slice(0, 24).forEach(soltar);
  };
  // Los aeropuertos de alrededor, el más cercano primero (`d`: km a su contorno), para aeropuerto.js
  yo.aeropuertos = (mx = yo.mx, mz = yo.mz) => { const s = new Map(); for (const p of planos.values()) for (const q of p.lista || []) { const e = yo.O.esc; if (Math.hypot(q.p[0][0] - mx, q.p[0][1] - mz) * e < 25) s.set(q.id, { id: q.id, alt: q.alt, d: alContorno(q.p, mx, mz) * e, cerco: q.p }); } return [...s.values()].sort((a, b) => a.d - b.d); };
  // El mapa de la pantalla del asiento, con las mismas fotos: unos 70 km de lado a lado
  yo.mapa = (px, w, h) => { const e = w / (70 / escala(yo.mz)); for (const c of [...guardado.values()].filter(c => c.malla && c.im && c.z <= 11).sort((p, q) => p.z - q.z)) { const l = lado14(c.z); px.drawImage(c.im, w / 2 + (c.x * l - yo.mx) * e, h / 2 + (c.y * l - yo.mz) * e, l * e + .5, l * e + .5); } };
  return yo;
}
// La neblina de index.html (`CIELO`), llevada a lo que se ve aquí: el borde del mundo no es un muro a 50 km sino que queda al
// final de lo que se dibuja (desde crucero empieza antes: si no, el mar se cortaba contra el cielo como con regla); lo que está a media distancia se pone azul y solo al final se blanquea, y de cerca no pinta
function neblina(c) {
  const cambia = (a, b) => { if (!c.includes(a)) throw new Error('cambió la neblina de index.html'); c = c.replace(a, b); };
  cambia('smoothstep(38.,56.,L)', 'smoothstep(mix(112.,38.,altu),mix(148.,126.,altu),L)');
  cambia('outC=mix(c,fc,clamp(h,0.,1.));', 'fc=mix(mix(cAlto,cOp,.22)*.62,fc,smoothstep(.25,1.,h));outC=mix(c,fc,clamp(h,0.,1.));');
  cambia('1.-exp(-L*avgD/max(bruma,.6))', '(1.-exp(-L*avgD/max(bruma,.6)))*smoothstep(0.,min(42.,max(bruma,.6)*1.1),L)');      // con lluvia o poca visibilidad la bruma empieza cerca
  return c;
}
const API = { neblina, crear, elegir, raices, distancia, leerAlturas, leerPNG, sinSueltos, sinRayas, suavizar, rejilla, alturaEn, leerLerc, normales, salto, horizonte, cuadro, trabajar, alContorno, aplanar, mercY, escala, RADIO, ZR, N };
raiz.Paisaje2 = API; if (typeof module !== 'undefined') module.exports = API;
})(typeof window !== 'undefined' ? window : globalThis);
