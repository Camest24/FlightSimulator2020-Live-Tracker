/* maletero.js — Las compuertas de arriba: se abren con un toque y también las abre quien sube con su maleta.

   La cabina es una sola malla y no tiene huecos. Con una compuerta abierta se pinta primero lo de adentro, después un
   recorte invisible que solo escribe la profundidad (`tapa`) y al final la cabina, que en ese pedazo no alcanza a
   pintarse: el hueco sale sin cortar nada ni pelear por el mismo plano. Cerradas no cuestan nada. */
(function (raiz) {
'use strict';
const TOPE = 8, ALCANCE = 2.9, QUEDA_S = 5;
/* Qué lado abre alguien parado en el pasillo `xa` que mira hacia `s` (-1 o 1): {centro, l}. Con un solo pasillo, siempre el
   de la pared; con dos, el de la pared si mira hacia afuera y el del centro si mira hacia adentro */
const cual = (xa, s, centro) => (centro && Math.abs(xa) > .1 && s * xa < 0 ? { centro: true, l: Math.sign(xa) } : { centro: false, l: s });
/* `o`: el taller de index.html, `lados`: [{centro, l, puerta: [[x, y]...] de abajo hacia arriba, fondo: x del fondo, asa: [x, y]}],
   `tramos`: [[z0, z1]...] y `suena()` */
function crear(o) {
  const { T, pieza, unir, tira, cojin, M, mat, lados, tramos } = o, grupo = new T.Group(), abiertos = [], rayo = new T.Raycaster(), toca = [];
  const nada = o.marca(new T.MeshBasicMaterial({ colorWrite: false, side: T.DoubleSide })), azarDe = n => { let s = n * 7919 + 13; return () => (s = s * 16807 % 2147483647) / 2147483647; };
  lados.forEach(l => { l.hacia = l.centro ? l.l : -l.l; const m = new T.Mesh(tira(l.puerta, tramos[0][0], tramos[tramos.length - 1][1]), new T.MeshBasicMaterial({ side: T.DoubleSide })); m.updateMatrixWorld(); m.lado = l; toca.push(m); });
  const armar = (l, i) => {
    const [z0, z1] = tramos[i], a = z0 + .014, b = z1 - .014, P = l.puerta, [bx, by] = P[0], [hx, hy] = P[P.length - 1], af = l.hacia, r = azarDe(i * 4 + (l.centro ? 2 : 0) + (l.l > 0 ? 1 : 0)), G = [], ancho = Math.abs(l.fondo - bx), cx = (l.fondo + bx) / 2, largo = b - a, zc = (a + b) / 2, al = hy - by, en = (g, c, x, y, z, rx = 0, ry = 0, rz = 0) => G.push(pieza(g, c, M(x, y, z, rx, ry, rz), false, 0));
    en(new T.BoxGeometry(ancho, .012, largo), '#c9c6bf', cx, by + .004, zc); en(new T.BoxGeometry(.012, al + .03, largo), '#d2cfc8', l.fondo, by + al / 2, zc); en(new T.BoxGeometry(Math.abs(l.fondo - hx) + .01, .012, largo), '#b5b2ab', (l.fondo + hx) / 2, hy + .004, zc);
    // Un espejito en el techo del maletero, como los de verdad: desde el pasillo se ve si quedó algo atrás
    if (o.espejo) { const xe = bx + (l.fondo - bx) * .55; en(new T.BoxGeometry(Math.min(.24, ancho * .5), .006, .3), '#8f959c', xe, hy - .006, zc); en(new T.BoxGeometry(Math.min(.225, ancho * .47), .004, .285), '#e3edf5', xe, hy - .01, zc); en(new T.BoxGeometry(.03, .003, .27), '#ffffff', xe + .03, hy - .0125, zc, 0, .35); }
    // Las puntas siguen el perfil de la compuerta: con una caja recta quedaba una esquina negra
    const cara = new T.Shape(P.concat([[l.fondo, hy], [l.fondo, by]]).map(q => new T.Vector2(q[0], q[1]))); for (const [z, n] of [[a, 1], [b, -1]]) { const g = new T.ShapeGeometry(cara), N = g.attributes.normal; for (let k = 0; k < N.count; k++) N.setXYZ(k, 0, 0, n); en(g, '#c4c1ba', 0, 0, z); }
    // Lo que la gente guardó: maletas de canto, un morral y alguna chaqueta
    const alto = Math.min(.25, al - .07); let z = a + .06; while (z < b - .2) { const q = r(), w = q < .2 ? .16 : .21 + r() * .06, h = q < .2 ? alto * .5 : alto * (.8 + r() * .2), c = ['#3a3f4a', '#2f5688', '#a8323f', '#5b7a55', '#7a808c', '#b98d55', '#7d5690'][r() * 7 | 0]; if (r() < .8) { const f = Math.min(ancho - .1, .36 + r() * .1), x = bx - af * (.05 + f / 2); en(cojin(f, h, w, .035, .014), c, x, by + .014 + h / 2, z + w / 2, 0, (r() - .5) * .1); if (q >= .2) en(cojin(.012, .022, w * .5, .005, .003), '#c9ccd1', bx - af * .044, by + .014 + h * .62, z + w / 2); } z += w + .02 + r() * .08; }
    const dentro = new T.Mesh(unir(G), mat), corre = (p, d) => p.map((q, k) => { const u = p[Math.max(0, k - 1)], v = p[Math.min(p.length - 1, k + 1)], dx = v[0] - u[0], dy = v[1] - u[1], n = Math.hypot(dx, dy) || 1, s = Math.sign(dy * af) || 1; return [q[0] + dy / n * s * d, q[1] - dx / n * s * d]; });
    const tapa = new T.Mesh(tira(corre(P, .004), a, b), nada), local = d => corre(P, d).map(q => [q[0] - hx, q[1] - hy]), hoja = [pieza(tira(local(.008), a, b), '#ece9e3', null, false, 0), pieza(tira(local(-.008), a, b), '#bdbab3', null, false, 0)], fue = local(.008), den = local(-.008);
    for (const zz of [a, b]) hoja.push(pieza(o.tejido([fue.map(q => [q[0], q[1], zz]), den.map(q => [q[0], q[1], zz])], false), '#cfccc5', null, false, 0)); { const f = fue[0], d = den[0]; hoja.push(pieza(tira([f, d], a, b), '#d8d5ce', null, false, 0)); } hoja.push(pieza(cojin(.16, .035, .02, .012, .006), '#a9a7a2', M(l.asa[0] - hx, l.asa[1] - hy, z0 + .4, 0, -af * Math.PI / 2), false, 0));
    const puerta = new T.Mesh(unir(hoja), mat); puerta.position.set(hx, hy, 0); dentro.renderOrder = -3; tapa.renderOrder = -2; const g = new T.Group();
    // La manija de siempre es parte del maletero fijo y sale un poco de la tapa: con la compuerta arriba quedaba flotando
    const manija = new T.Mesh(new T.BoxGeometry(.05, .06, .19), nada); manija.position.set(l.asa[0], l.asa[1], z0 + .4); manija.renderOrder = -2; manija.visible = false;
    g.add(dentro, tapa, manija, puerta); for (const m of [dentro, tapa, manija, puerta]) { m.receiveShadow = m.material === mat; m.frustumCulled = false; } grupo.add(g);
    return { l, i, g, puerta, manija, u: 0, meta: 0, solo: 0 };
  };
  const quitar = x => { grupo.remove(x.g); x.g.children.forEach(m => m.geometry.dispose()); abiertos.splice(abiertos.indexOf(x), 1); };
  const yo = { grupo, abiertos, asa: lados[0].asa,
    abrir(l, i, solo) { let x = abiertos.find(q => q.l === l && q.i === i); if (!x) { if (abiertos.length >= TOPE) { const v = abiertos.find(q => !q.meta) || (solo ? null : abiertos[0]); if (!v) return null; quitar(v); } x = armar(l, i); abiertos.push(x); } if (!x.meta && o.suena) o.suena(x); x.meta = 1; if (!solo) x.solo = 0; else if (x.solo || !x.u) x.solo = QUEDA_S; return x; },
    // Un toque: abre o cierra la que quede al alcance. true si tocó una
    toque(camara, nx, ny) { rayo.setFromCamera(new T.Vector2(nx, ny), camara); let m = null; for (const t of toca) for (const h of rayo.intersectObject(t)) if (h.distance < ALCANCE && (!m || h.distance < m.distance)) m = h; if (!m) return false; const i = tramos.findIndex(q => m.point.z >= q[0] && m.point.z < q[1]); if (i < 0) return false;
      const l = m.object.lado, x = abiertos.find(q => q.l === l && q.i === i); if (x && x.meta) { x.meta = 0; if (o.suena) o.suena(x); } else yo.abrir(l, i); return true; },
    // Alguien de pie en el pasillo `xa` guarda su maleta en la fila que queda en `z`; se cierra sola un rato después
    guardan(xa, s, z) { const c = cual(xa, s, lados.some(l => l.centro)), l = lados.find(q => q.centro === c.centro && q.l === c.l), i = tramos.findIndex(q => z >= q[0] && z < q[1]); if (l && i >= 0) yo.abrir(l, i, true); },
    // Antes de moverse el avión la tripulación las cierra todas
    cerrar() { for (const x of abiertos) x.meta = 0; },
    paso(dt) { for (const x of abiertos.slice()) { if (x.solo && x.meta && (x.solo -= dt) <= 0) { x.solo = 0; x.meta = 0; } x.u += Math.max(-dt / .7, Math.min(dt / .8, x.meta - x.u)); if (!x.meta && x.u <= .001) { quitar(x); continue; } const u = x.u * x.u * (3 - 2 * x.u); x.puerta.rotation.z = x.l.hacia * 1.3 * u; x.manija.visible = u > .1; } } };
  return yo;
}
const API = { crear, cual };
raiz.Maletero = API; if (typeof module !== 'undefined') module.exports = API;
})(typeof window !== 'undefined' ? window : globalThis);
