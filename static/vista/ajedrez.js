/* ajedrez.js — El ajedrez de la pantalla del asiento: las reglas completas y un rival tranquilo. Lógica pura.

   El tablero es una lista de 64: '' vacío, mayúsculas las blancas (tú) y minúsculas las negras; la casilla 0 es a8.
   El rival mira dos jugadas y sigue los cambios de piezas: juega con sentido y contesta en milésimas, que es lo que
   importa aquí (más hondo se sentiría un tirón en la vista). */
(function (raiz) {
'use strict';
const INI = 'rnbqkbnrpppppppp' + '.'.repeat(32) + 'PPPPPPPPRNBQKBNR', VALE = { p: 100, n: 320, b: 330, r: 500, q: 900, k: 20000 };
const PASOS = { n: [[1, 2], [2, 1], [-1, 2], [-2, 1], [1, -2], [2, -1], [-1, -2], [-2, -1]], b: [[1, 1], [1, -1], [-1, 1], [-1, -1]], r: [[1, 0], [-1, 0], [0, 1], [0, -1]] }; PASOS.q = PASOS.k = PASOS.b.concat(PASOS.r);
const blanca = p => p !== '' && p < 'a', nuevo = () => ({ b: [...INI].map(c => (c === '.' ? '' : c)), t: 1, en: 'KQkq', al: -1 });      // t: 1 blancas; en: enroques; al: casilla de comer al paso
function ataca(b, i, blancas) {                                 // ¿alguna pieza de ese color llega a la casilla i?
  const x = i % 8, y = i >> 3, es = (p, c) => p && blanca(p) === blancas && c.includes(p.toLowerCase());
  for (const [dx, dy] of PASOS.n) { const a = x + dx, c = y + dy; if (a >= 0 && a < 8 && c >= 0 && c < 8 && es(b[c * 8 + a], 'n')) return true; }
  for (const [l, c] of [[PASOS.b, 'bq'], [PASOS.r, 'rq']]) for (const [dx, dy] of l) for (let k = 1; k < 8; k++) { const a = x + dx * k, d = y + dy * k; if (a < 0 || a > 7 || d < 0 || d > 7) break; const p = b[d * 8 + a]; if (!p) continue; if (es(p, c) || k === 1 && es(p, 'k')) return true; break; }
  const d = y + (blancas ? 1 : -1); for (const a of [x - 1, x + 1]) if (a >= 0 && a < 8 && d >= 0 && d < 8 && es(b[d * 8 + a], 'p')) return true; return false;
}
const jaque = (e, blancas) => ataca(e.b, e.b.indexOf(blancas ? 'K' : 'k'), !blancas);
function mover(e, [de, a, corona]) {
  const b = e.b.slice(), p = b[de], q = p.toLowerCase(); let en = e.en, al = -1; b[a] = p; b[de] = '';
  if (q === 'p') { if (a === e.al) b[a + (e.t ? 8 : -8)] = ''; if (Math.abs(a - de) === 16) al = (a + de) / 2; if (a < 8 || a > 55) b[a] = e.t ? (corona || 'q').toUpperCase() : corona || 'q'; }
  if (q === 'k') { if (a - de === 2) { b[a - 1] = b[a + 1]; b[a + 1] = ''; } if (de - a === 2) { b[a + 1] = b[a - 2]; b[a - 2] = ''; } en = en.replace(e.t ? /[KQ]/g : /[kq]/g, ''); }
  for (const [c, l] of [[63, 'K'], [56, 'Q'], [7, 'k'], [0, 'q']]) if (de === c || a === c) en = en.replace(l, '');
  return { b, t: 1 - e.t, en, al };
}
function jugadas(e, solo) {                                     // las legales; `solo`: nada más las que comen
  const r = [], b = e.b, w = !!e.t; for (let i = 0; i < 64; i++) { const p = b[i]; if (!p || blanca(p) !== w) continue; const q = p.toLowerCase(), x = i % 8, y = i >> 3;
    if (q === 'p') { const d = w ? -8 : 8, pon = a => { if (a < 8 || a > 55) for (const c of 'qrbn') r.push([i, a, c]); else r.push([i, a]); }; if (!solo && !b[i + d]) { pon(i + d); if (y === (w ? 6 : 1) && !b[i + 2 * d]) r.push([i, i + 2 * d]); } for (const dx of [-1, 1]) if (x + dx >= 0 && x + dx < 8) { const a = i + d + dx; if (b[a] ? blanca(b[a]) !== w : a === e.al) pon(a); } continue; }
    for (const [dx, dy] of PASOS[q]) for (let k = 1; k < 8; k++) { const a = x + dx * k, c = y + dy * k; if (a < 0 || a > 7 || c < 0 || c > 7) break; const o = b[c * 8 + a]; if (o && blanca(o) === w) break; if (o || !solo) r.push([i, c * 8 + a]); if (o || q === 'n' || q === 'k') break; }
    if (q === 'k' && !solo && !ataca(b, i, !w)) { if (e.en.includes(w ? 'K' : 'k') && !b[i + 1] && !b[i + 2] && !ataca(b, i + 1, !w)) r.push([i, i + 2]); if (e.en.includes(w ? 'Q' : 'q') && !b[i - 1] && !b[i - 2] && !b[i - 3] && !ataca(b, i - 1, !w)) r.push([i, i - 2]); } }
  return r.filter(m => !jaque(mover(e, m), w));
}
function vale(e) { let s = 0; for (let i = 0; i < 64; i++) { const p = e.b[i]; if (!p) continue; const q = p.toLowerCase(), w = blanca(p), x = i % 8, y = w ? 7 - (i >> 3) : i >> 3, c = 3.5 - Math.max(Math.abs(x - 3.5), Math.abs((i >> 3) - 3.5)); s += (w ? 1 : -1) * (VALE[q] + (q === 'p' ? y * 6 + c * 4 : q === 'k' ? -c * 12 : q === 'q' ? c * 2 : c * 9 + (y ? 6 : 0))); } return e.t ? s : -s; }
const orden = (e, l) => l.sort((a, c) => (VALE[(e.b[c[1]] || '').toLowerCase()] || 0) - (VALE[(e.b[a[1]] || '').toLowerCase()] || 0));
function busca(e, n, alfa, beta) {
  if (n <= 0) { const v = vale(e); if (n < -3 || v >= beta) return v; alfa = Math.max(alfa, v); for (const m of orden(e, jugadas(e, true))) { const s = -busca(mover(e, m), n - 1, -beta, -alfa); if (s >= beta) return s; alfa = Math.max(alfa, s); } return alfa; }
  const l = jugadas(e); if (!l.length) return jaque(e, !!e.t) ? -90000 - n : 0; for (const m of orden(e, l)) { const s = -busca(mover(e, m), n - 1, -beta, -alfa); if (s >= beta) return s; alfa = Math.max(alfa, s); } return alfa;
}
// Entre las que valen casi lo mismo escoge al azar: si no, siempre sería la misma partida
function piensa(e, azar = Math.random) { const l = orden(e, jugadas(e)).map(m => [m, -busca(mover(e, m), 1, -1e6, 1e6)]); if (!l.length) return null; const M = Math.max(...l.map(q => q[1])), b = l.filter(q => q[1] > M - 18); return b[Math.min(b.length - 1, Math.floor(azar() * b.length))][0]; }
// La partida como la usa la pantalla: se toca una pieza y luego a dónde va
function partida(azar) {
  let e = nuevo(); const yo = { sel: -1, ultima: null, quietas: 0, get b() { return e.b; }, get turno() { return e.t; }, get jaque() { return jaque(e, !!e.t); }, van: () => (yo.sel < 0 ? [] : jugadas(e).filter(m => m[0] === yo.sel).map(m => m[1])),
    hace(m) { yo.quietas = e.b[m[1]] || e.b[m[0]].toLowerCase() === 'p' ? 0 : yo.quietas + 1; e = mover(e, m); yo.ultima = m; yo.sel = -1; yo.fin_ = null; },
    tocar(i) { if (yo.fin || !e.t) return false; if (yo.sel >= 0) { const m = jugadas(e).find(q => q[0] === yo.sel && q[1] === i); if (m) { yo.hace(m); return true; } } yo.sel = e.b[i] && blanca(e.b[i]) && yo.sel !== i ? i : -1; return true; },
    responder() { if (yo.fin || e.t) return; const m = piensa(e, azar); if (m) yo.hace(m); },
    // '' sigue; 1 ganaste; 2 perdiste; 0 tablas
    get fin() { if (yo.fin_ == null) { const solos = e.b.filter(Boolean).length < 3; yo.fin_ = jugadas(e).length && yo.quietas < 100 && !solos ? 'no' : 'si'; } return yo.fin_ === 'si'; }, get gano() { return !yo.fin || !jaque(e, !!e.t) || jugadas(e).length ? 0 : e.t ? 2 : 1; } };
  return yo;
}
const API = { nuevo, jugadas, mover, jaque, piensa, partida };
raiz.Ajedrez = API; if (typeof module !== 'undefined') module.exports = API;
})(typeof window !== 'undefined' ? window : globalThis);
