// Pantalla partida (2026-12-28, lo pidió el usuario: vivía saltando de la cabina al mapa): la cabina en su marco a un
// lado y el mapa al otro. El mapa y todo lo suyo viven en <body>, así que partir es achicar el body: con `contain` lo
// que va fijo se acomoda a él y no a la pantalla, y sus estilos responden a su ancho (@container en main.css). El marco
// cuelga de <html>, por fuera del body, y nunca se mueve de ahí: si se cambia de lugar, el navegador lo recarga y se
// pierde la silla. Tres estados: 'mapa' (la cabina queda viva, pero pintando un cuadro por segundo), 'cabina' y 'partida'.
const PAR_TOPES = [.3, .5, .7], PAR_BORDE = .15, PAR_BASE = .65, PAR_LLAVE = 'pantalla.partida';
let par = (() => {
  const p = { modo: 'cabina', parte: PAR_BASE, lado: 'izq', silla: null };
  try { const g = JSON.parse(localStorage.getItem(PAR_LLAVE)) || {}; if (g.modo === 'partida') p.modo = 'partida'; if (g.parte >= .3 && g.parte <= .7) p.parte = g.parte; if (g.lado === 'der') p.lado = 'der'; p.silla = g.silla || null; } catch (e) { /* sin memoria: como la primera vez */ }
  return p;
})();
let parVuelve = par.modo;         // cómo abrir la próxima silla: 'mapa' no sirve para eso
let parArrastra = null, parTocado = 0, parReloj = null;

function parGuardar() { try { localStorage.setItem(PAR_LLAVE, JSON.stringify({ modo: parVuelve, parte: par.parte, lado: par.lado, silla: par.silla })); } catch (e) { /* sin memoria */ } }
// A dónde va el divisor al soltarlo. `parte` es lo que ocupa la cabina
function parSoltar(parte) {
  if (parte < PAR_BORDE) return { modo: 'mapa' };
  if (parte > 1 - PAR_BORDE) return { modo: 'cabina' };
  return { modo: 'partida', parte: PAR_TOPES.reduce((a, b) => (Math.abs(b - parte) < Math.abs(a - parte) ? b : a)) };
}
const parVertical = () => window.innerHeight > window.innerWidth;
function parTapaMapa() { return !!ven && par.modo === 'cabina'; }

function parPoner(cambios) {
  Object.assign(par, cambios);
  if (par.modo !== 'mapa') parVuelve = par.modo;
  parGuardar();
  parAplicar();
}
function parMedidas() { document.documentElement.style.setProperty('--par', par.parte); }
function parAplicar() {
  const raiz = document.documentElement, hay = !!ven, modo = hay ? par.modo : 'mapa';
  parMedidas();
  raiz.classList.toggle('partida', modo === 'partida');
  raiz.classList.toggle('solo-cabina', modo === 'cabina');
  raiz.classList.toggle('cabina-der', par.lado === 'der');
  document.body.classList.toggle('ventanilla-on', modo === 'cabina');
  if (hay) {
    ven.marco.classList.toggle('guardado', modo === 'mapa');
    venPintarMapa(modo !== 'cabina');
    venContar();
  }
  const b = document.getElementById('btn-partir');
  if (b) { b.classList.toggle('active', modo === 'partida'); b.title = modo === 'partida' ? 'Dejar solo el mapa' : 'Partir la pantalla: cabina y mapa'; }
  parAcomodar();
}
// El mapa no se entera solo de que cambió de tamaño; el gráfico, la barra y el plan escuchan 'resize'
function parAcomodar() {
  if (parTapaMapa()) return;
  try { map.resize(); } catch (e) { /* el mapa todavía no está */ }
  clearTimeout(parReloj);
  parReloj = setTimeout(() => { try { window.dispatchEvent(new Event('resize')); revisarCentrado(); } catch (e) { /* nada que acomodar */ } }, 60);
}

// ---- Los botones ----
// El del mapa: parte la pantalla, y partida deja solo el mapa. El de la cabina hace lo mismo del otro lado
function parDesdeMapa() {
  if (ven) return parPoner({ modo: par.modo === 'partida' ? 'mapa' : 'partida' });
  venDespertar();                 // el toque es este: después de esperar los datos ya no cuenta para el sonido
  parAbrir(12);
}
function parAbrir(veces) {
  if (ven) return;
  if (!paxDatos && !repEstado && veces > 0) { if (veces === 12) paxPedir(); setTimeout(() => parAbrir(veces - 1), 250); return; }
  const id = parSilla();
  if (!id) { venDormir(); aeroAviso('Pantalla partida', 'Todavía no hay cabina que mostrar. Con pasajeros a bordo, toca otra vez.', 6000); return; }
  parVuelve = 'partida';
  venAbrir(id);
}
// La última silla que usaste; si ya no va nadie ahí, una de ventana hacia la mitad del avión
function parSilla() {
  if (repEstado) return repEstado.silla;
  if (par.silla && venSePuede(par.silla)) return par.silla;
  const ids = Object.keys((paxDatos && paxDatos.asientos) || {}).filter(venSePuede), v = ids.filter(i => /A$/.test(i)), l = v.length ? v : ids;
  return l.sort((a, b) => parseInt(a, 10) - parseInt(b, 10))[Math.floor(l.length / 2)] || null;
}
function parDesdeCabina() { parPoner({ modo: par.modo === 'partida' ? 'cabina' : 'partida' }); }

// ---- El divisor ----
function parParteEn(x, y) {
  const p = parVertical() ? y / window.innerHeight : x / window.innerWidth;
  return Math.max(0, Math.min(1, par.lado === 'der' ? 1 - p : p));
}
(function () {
  const d = document.getElementById('divisor'), b = document.getElementById('btn-partir'), c = document.getElementById('btn-lados');
  if (b) b.addEventListener('click', parDesdeMapa);
  if (!d || !document.documentElement.appendChild) return;
  document.documentElement.appendChild(d);          // por fuera del body, igual que el marco
  if (c) { c.addEventListener('pointerdown', e => e.stopPropagation()); c.addEventListener('click', () => parPoner({ lado: par.lado === 'der' ? 'izq' : 'der' })); }
  d.addEventListener('pointerdown', e => {
    if (parArrastra) return;
    parArrastra = { id: e.pointerId, x: e.clientX, y: e.clientY, movio: false, t: 0, antes: par.parte };
    try { d.setPointerCapture(e.pointerId); } catch (err) { /* sin captura igual sirve */ }
    e.preventDefault();
  });
  d.addEventListener('pointermove', e => {
    const a = parArrastra;
    if (!a || e.pointerId !== a.id) return;
    if (!a.movio && Math.hypot(e.clientX - a.x, e.clientY - a.y) < 6) return;
    a.movio = true;
    a.parte = parParteEn(e.clientX, e.clientY);
    document.documentElement.classList.add('arrastrando');
    d.style.setProperty('--par', a.parte);          // la raya va con el dedo; los paneles, cada tanto: rehacer su tamaño cuesta
    const ya = performance.now();
    if (ya - a.t < 140) return;
    a.t = ya;
    par.parte = Math.max(.12, Math.min(.88, a.parte));
    parMedidas();
    try { map.resize(); } catch (err) { /* el mapa todavía no está */ }
  });
  const fin = e => {
    const a = parArrastra;
    if (!a || e.pointerId !== a.id) return;
    parArrastra = null;
    document.documentElement.classList.remove('arrastrando');
    d.style.removeProperty('--par');
    if (a.movio) {
      const r = parSoltar(a.parte);
      if (r.parte == null) r.parte = a.antes || PAR_BASE;
      return parPoner(r);
    }
    const ya = performance.now();
    if (ya - parTocado < 350) { parTocado = 0; parPoner({ parte: PAR_BASE }); } else parTocado = ya;
  };
  d.addEventListener('pointerup', fin);
  d.addEventListener('pointercancel', fin);
})();
