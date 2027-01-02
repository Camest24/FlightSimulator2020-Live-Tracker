// ---- Repetición del vuelo (Fase 5 / IDEA 1) ----
// Graba y reproduce vuelos desde archivos .rep.json.gz en la PC sin tocar el simulador,
// la carrera ni la IA. El avión grabado puede no ser el de ahora: la silla la da el servidor (`repEstado.silla`)
// y la cabina que estaba abierta se cierra al entrar y al salir. La cabina 3D y el mapa consumen exactamente el mismo flujo de datos.

function repFmt(seg) {
  const n = Math.max(0, Math.round(Number(seg) || 0));
  const h = Math.floor(n / 3600), m = Math.floor((n % 3600) / 60), s = n % 60;
  const p = x => String(x).padStart(2, '0');
  return h ? `${h}:${p(m)}:${p(s)}` : `${m}:${p(s)}`;
}

let repEstado = null;
let repArrastrando = false;

function repEsc(s) {
  return String(s == null ? '' : s).replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
}

function repActualizarBarra(info) {
  const b = document.getElementById('rep-barra');
  if (!b) return;
  repEstado = info && info.activo ? info : null;
  b.classList.toggle('hidden', !repEstado);
  document.body.classList.toggle('en-repeticion', !!repEstado);
  if (!repEstado) { const z = document.getElementById('btn-rebobinar'); if (z) z.classList.remove('active'); return; }
  const tit = document.getElementById('rep-tit');
  if (tit) tit.textContent = repEstado.titulo || 'Repetición';
  const pp = document.getElementById('rep-pp');
  if (pp) {
    pp.textContent = repEstado.pausado ? '▶' : '⏸';
    pp.setAttribute('aria-label', repEstado.pausado ? 'Reanudar' : 'Pausar');
  }
  const rng = document.getElementById('rep-rng');
  if (rng && !repArrastrando) {
    rng.max = Math.max(1, Math.round(repEstado.duracion || 1));
    rng.value = Math.round(repEstado.t || 0);
  }
  const tm = document.getElementById('rep-tm');
  if (tm) tm.textContent = repFmt(repEstado.t) + ' / ' + repFmt(repEstado.duracion);
  document.querySelectorAll('#rep-barra [data-vel]').forEach(x => {
    x.classList.toggle('on', Number(x.dataset.vel) === Number(repEstado.vel || 1));
  });
  const bc = document.getElementById('rep-cab');
  if (bc) bc.hidden = !repEstado.silla || (!!ven && !ven.suelo && par.modo === 'partida');
  const bs = document.getElementById('rep-sue');
  if (bs) {
    bs.hidden = !repEstado.sitio_aterrizaje && !repEstado.sitio_despegue;
    bs.textContent = ven && ven.suelo && repSuelo >= 0 ? REP_SITIOS[repSuelo][0] + ' ›' : 'Desde el suelo';
  }
  const bz = document.getElementById('btn-rebobinar');
  if (bz) bz.classList.add('active');
  const bd = document.getElementById('rep-des');
  if (bd) bd.hidden = repEstado.t_despegue == null;
}

function repControl(accion, valor) {
  return fetch('/api/repeticion/control', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ accion, valor }),
  }).then(r => r.json()).then(d => {
    if (accion === 'salir') {
      repSalir();
      if (typeof showToast === 'function') showToast('Saliste de la repetición.');
      return d;
    }
    if (d && d.info) repActualizarBarra(d.info);
    return d;
  }).catch(() => null);
}

// ---- Desde el suelo: el mismo vuelo grabado, visto por la cámara en tierra (suelo.js). Cada toque cambia de sitio.
// Metros desde donde tocó o despegó: cuánto más adelante en la pista y cuánto a la derecha. Todos pegados a la pista: en
// el Olaya, un sitio a 750 m de la cabecera quedaba dentro de un edificio
const REP_SITIOS = [['Junto a la pista', 130, 130], ['Cabecera', -340, 75], ['Más adelante', 850, -85], ['Casi encima', 40, 42]];
let repSuelo = -1;            // en cuál sitio va; -1: la cámara no la puso la repetición
function repLugar(info, i) {
  const a = info.sitio_aterrizaje, d = info.sitio_despegue;
  const cerca = a && d ? (Math.abs(info.t - info.t_aterrizaje) <= Math.abs(info.t - info.t_despegue) ? a : d) : a || d;
  if (!cerca) return null;
  const [, largo, lado] = REP_SITIOS[i], p = dest(cerca[0], cerca[1], cerca[2], largo);
  return dest(p[1], p[0], cerca[2] + 90, lado);
}
function repDesdeElSuelo() {
  if (!repEstado) return;
  const abierta = ven && ven.suelo && repSuelo >= 0, i = abierta ? (repSuelo + 1) % REP_SITIOS.length : 0, p = repLugar(repEstado, i);
  if (!p) return;
  sueloAbrir(p[1], p[0]);
  repSuelo = i;
  repActualizarBarra(repEstado);
}
// El botón de rebobinar: el vuelo que acabas de hacer, listo un minuto antes de tocar. La barra trae todo el resto
function repRebobinar() {
  if (repEstado) return repControl('salir');
  return repIniciar('ultimo', false).then(() => {
    if (!repEstado) return;
    const t = repEstado.t_aterrizaje;
    return repControl('ir', t == null ? 0 : Math.max(0, t - 60));
  });
}

// La cabina de otro avión no puede quedar abierta: ni la de ahora al entrar, ni la grabada al salir. La cámara que
// pusiste tú en el suelo sí se queda: sirve igual para el vuelo de ahora y para el grabado
let repSillaAntes = null;
function repCerrarCabina() {
  if (!ven || (ven.suelo && repSuelo < 0)) { repSuelo = -1; return; }
  repSuelo = -1;
  if (par.modo === 'cabina') par.modo = 'partida';      // a pantalla completa, venCerrar abriría el panel de pasajeros
  venCerrar();
}
function repSalir() {
  if (!repEstado) return;
  repCerrarCabina();
  repActualizarBarra(null);
  if (repSillaAntes) par.silla = repSillaAntes.silla;   // tu silla del vuelo de ahora
  repSillaAntes = null;
  parGuardar();
}
// Partida: la cabina a un lado y, al otro, el mapa con los controles de la repetición
function repCabina() {
  if (!repEstado || !repEstado.silla) return;
  if (ven && !ven.suelo) return parPoner({ modo: 'partida' });
  parVuelve = 'partida';
  venAbrir(repEstado.silla);
}

function repIniciar(id, enCabina) {
  if (enCabina) venDespertar();       // el toque es este: después de esperar al servidor ya no cuenta para el sonido
  return fetch('/api/repeticion/iniciar', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ id }),
  }).then(r => r.json()).then(d => {
    if (!d || !d.ok) {
      if (typeof showToast === 'function') showToast((d && d.error) || 'No pude abrir la repetición.');
      return;
    }
    repCerrarCabina();
    if (!repSillaAntes) repSillaAntes = { silla: par.silla };
    repActualizarBarra(d.info);
    if (typeof cerrarHist === 'function') cerrarHist();
    if (enCabina) repCabina();
  }).catch(() => {});
}

function repGuardar(soloAterrizaje) {
  return fetch('/api/repeticion/guardar', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ solo_aterrizaje: !!soloAterrizaje }),
  }).then(r => r.json()).then(d => {
    if (!d || !d.ok) {
      if (typeof showToast === 'function') showToast((d && d.error) || 'Todavía no hay vuelo para guardar.');
      return;
    }
    if (typeof showToast === 'function') showToast(`Repetición guardada (${d.tamano_kb} KB)`);
    repPintarLista();
  }).catch(() => {});
}

function repBorrar(id) {
  return fetch('/api/repeticion/borrar', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ id }),
  }).then(r => r.json()).then(() => repPintarLista()).catch(() => {});
}

function repPintarLista() {
  const box = document.getElementById('hist-rep');
  if (!box) return;
  box.innerHTML = '<div class="hist-empty">Cargando repeticiones…</div>';
  fetch('/api/repeticion').then(r => r.json()).then(d => {
    if (!d || !d.ok) { box.innerHTML = '<div class="hist-empty">No pude leer las repeticiones.</div>'; return; }
    if (d.activo && d.info) repActualizarBarra(d.info);
    const g = d.grabacion || {};
    let html = '<div class="rep-acc">';
    html += '<button type="button" class="rep-b on" data-rep-g="todo"' + (g.cuadros >= 2 ? '' : ' disabled') + '>Guardar vuelo</button>';
    html += '<button type="button" class="rep-b" data-rep-g="aterrizaje"' + (g.cuadros >= 2 ? '' : ' disabled') + '>Guardar aterrizaje</button>';
    html += '<button type="button" class="rep-b" data-rep-ver="muestra" data-cab="1">Probar aterrizaje muestra</button>';
    html += '</div>';
    html += '<div class="rep-est">' + (g.grabando
      ? `Grabando vuelo actual: <b>${repFmt(g.duracion)}</b> · ${g.cuadros} cuadros`
      : 'Cada vuelo se graba y se guarda solo al terminar. Quedan los 5 últimos; los que guardes tú no se borran.') + '</div>';
    const lista = d.lista || [];
    if (!lista.length) {
      html += '<div class="hist-empty">Todavía no hay repeticiones. Puedes probar el aterrizaje de muestra arriba.</div>';
    } else {
      lista.forEach(r => {
        const meta = [repFmt(r.duracion), r.tamano_kb + ' KB', r.aircraft || '', r.auto ? 'se guardó solo' : ''].filter(Boolean).join(' · ');
        html += `<div class="rep-item">
          <div class="rep-info"><b>${repEsc(r.titulo)}</b><span>${repEsc(meta)}</span></div>
          <div class="rep-btns">
            <button type="button" class="rep-b on" data-rep-ver="${repEsc(r.id)}" data-cab="1"${r.cabina ? '' : ' disabled'}>Cabina</button>
            <button type="button" class="rep-b" data-rep-ver="${repEsc(r.id)}" data-cab="0">Mapa</button>
            <button type="button" class="rep-x" data-rep-del="${repEsc(r.id)}" aria-label="Borrar repetición">✕</button>
          </div>
        </div>`;
      });
    }
    box.innerHTML = html;
  }).catch(() => { box.innerHTML = '<div class="hist-empty">No pude conectar con el servidor.</div>'; });
}

(function repEnganchar() {
  const box = document.getElementById('hist-rep');
  if (box) {
    box.addEventListener('click', e => {
      const b = e.target.closest('button');
      if (!b) return;
      if (b.dataset.repG) repGuardar(b.dataset.repG === 'aterrizaje');
      else if (b.dataset.repVer) repIniciar(b.dataset.repVer, b.dataset.cab === '1');
      else if (b.dataset.repDel) repBorrar(b.dataset.repDel);
    });
  }
  const bz = document.getElementById('btn-rebobinar');
  if (bz) bz.addEventListener('click', repRebobinar);
  const bar = document.getElementById('rep-barra');
  if (bar) {
    bar.addEventListener('click', e => {
      const b = e.target.closest('button');
      if (!b) return;
      if (b.id === 'rep-pp') repControl('alternar');
      else if (b.dataset.vel) repControl('vel', Number(b.dataset.vel));
      else if (b.id === 'rep-des') repControl('despegue');
      else if (b.id === 'rep-ate') repControl('aterrizaje');
      else if (b.id === 'rep-cab') repCabina();
      else if (b.id === 'rep-sue') repDesdeElSuelo();
      else if (b.id === 'rep-sal') repControl('salir');
    });
    const rng = document.getElementById('rep-rng');
    if (rng) {
      rng.addEventListener('pointerdown', () => { repArrastrando = true; });
      rng.addEventListener('pointercancel', () => { repArrastrando = false; });
      rng.addEventListener('change', () => { repArrastrando = false; repControl('ir', Number(rng.value)); });
      rng.addEventListener('input', () => {
        const tm = document.getElementById('rep-tm');
        if (tm && repEstado) tm.textContent = repFmt(rng.value) + ' / ' + repFmt(repEstado.duracion);
      });
    }
  }
  // Sincroniza la barra con /api/state (lastState.repeticion_info) sin abrir un segundo reloj de red
  setInterval(() => {
    if (typeof lastState !== 'undefined' && lastState) {
      if (lastState.repeticion_info) repActualizarBarra(lastState.repeticion_info);
      else repSalir();                  // la cerró otra pantalla, o el avión despegó
    }
  }, 400);
})();
