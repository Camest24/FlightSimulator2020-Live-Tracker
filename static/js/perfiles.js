// ---- Selector de perfiles a la entrada (Etapa F, empezada) ----
// Cada vez que se abre la app sale primero esta pantalla, estilo login de macOS: los
// pilotos en fila con su foto redonda y el nombre debajo, y un "+" para agregar otro.
// Tocar uno lo deja activo en el servidor (/api/perfiles/elegir: cambia también el
// despacho) y deja ver el mapa. Lo pidió el usuario el 2026-12-17 (Camilo y Esteban).
//
// Va último. perfHtml es pura (tests_js/perfiles.test.js).

function perfEsc(s) {
  return String(s == null ? '' : s).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c]);
}

function perfHtml(d, creando) {
  let h = '<div class="pf-fila">';
  (d && d.perfiles || []).forEach(p => {
    const cara = p.con_foto
      ? '<img src="/api/perfiles/avatar/' + encodeURIComponent(p.id) + '" alt="">'
      : '<span>' + perfEsc((p.nombre || '?').trim().charAt(0).toUpperCase()) + '</span>';
    h += '<button type="button" class="pf-perfil" data-pf="' + perfEsc(p.id) + '"><div class="pf-cara">' + cara + '</div>'
      + '<div class="pf-nombre">' + perfEsc(p.nombre) + '</div>'
      + (p.aerolinea_nombre ? '<div class="pf-sub">' + aeroLogo(p.aerolinea, p.aerolinea_nombre) + '</div>' : '')
      + '</button>';
  });
  h += '<button type="button" class="pf-perfil pf-mas" data-pf="+"><div class="pf-cara"><span>+</span></div>'
    + '<div class="pf-nombre">Agregar</div></button></div>';
  if (creando) {
    h += '<div class="pf-nuevo"><input id="pf-input" maxlength="30" placeholder="Nombre del piloto" autocomplete="off">'
      + '<button type="button" data-pf="crear">Crear</button></div>';
  }
  return h;
}

(function perfEnganchar() {
  const pant = document.getElementById('perfil-picker');
  const cuerpo = document.getElementById('pf-cuerpo');
  if (!pant || !cuerpo) return;
  let datos = null, creando = false;
  const msg = t => { document.getElementById('pf-msg').textContent = t || ''; };
  const pintar = () => { cuerpo.innerHTML = perfHtml(datos, creando); };
  const parseResp = r => {
    if (!r) return Promise.resolve({ ok: false, motivo: 'Sin respuesta del servidor.' });
    const st = typeof r.status === 'number' ? r.status : (r.ok ? 200 : 500);
    return (typeof r.json === 'function' ? r.json().catch(() => ({ ok: false, motivo: 'Error del servidor (HTTP ' + st + ').' })) : Promise.resolve({ ok: false }))
      .then(d => (typeof r.ok === 'boolean' && !r.ok) ? Object.assign({ ok: false, motivo: (d && d.motivo) || ('Error del servidor (HTTP ' + st + ').') }, d || {}, { ok: false }) : d);
  };
  const post = (url, cuerpoJson) => fetch(url, { method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(cuerpoJson) }).then(parseResp);

  fetch('/api/perfiles').then(parseResp).then(d => { if (d && d.perfiles) { datos = d; pintar(); } else pant.classList.add('hidden'); })
    .catch(() => { pant.classList.add('hidden'); });   // sin servidor: no trabar la app
  // Si la lista no llega (el servidor se estaba reiniciando y el pedido quedó colgado),
  // el selector quedaba vacío tapando toda la app: solo el fondo oscuro, sin nada que tocar.
  setTimeout(() => { if (!datos) pant.classList.add('hidden'); }, 6000);

  cuerpo.addEventListener('click', e => {
    const b = e.target.closest && e.target.closest('[data-pf]');
    if (!b) return;
    const id = b.dataset.pf;
    msg('');
    if (id === '+') {
      creando = true; pintar();
      const inp = document.getElementById('pf-input');
      if (inp) inp.focus();
    } else if (id === 'crear') {
      const nombre = (document.getElementById('pf-input').value || '').trim();
      post('/api/perfiles/crear', { nombre }).then(d => {
        if (!d.ok) { msg(d.motivo); return; }
        datos = d; creando = false; pintar();
      }).catch(() => msg('Sin conexión con la app'));
    } else {
      post('/api/perfiles/elegir', { id }).then(d => {
        if (!d.ok) { msg(d.motivo); return; }
        pant.classList.add('saliendo');
        setTimeout(() => pant.classList.add('hidden'), 350);
        // El despacho cambió con el perfil: limpiar cachés locales y recargar todo
        if (typeof dspAlCambiarPiloto === 'function') dspAlCambiarPiloto();
        else if (typeof dspPedir === 'function') dspPedir('/api/despacho');
      }).catch(() => msg('Sin conexión con la app'));
    }
  });
  cuerpo.addEventListener('keydown', e => {
    if (e.key === 'Enter' && e.target.id === 'pf-input') cuerpo.querySelector('[data-pf="crear"]').click();
  });
})();

// ---- Pestaña Carrera del panel del modo aerolínea (Etapa F) ----
// El piloto activo, para quién trabaja (y Renunciar), su historial de empleos y la lista
// de pilotos (usar, renombrar, borrar, crear). Etapa G: ofertas de otras aerolíneas
// (aceptar / rechazar) y lo que pide el siguiente nivel (carHtmlCarrera).
// Lo que borra o renuncia pide un segundo toque (sin confirm(): traba la página).
// carHtml es pura (tests_js/perfiles.test.js).

function carFecha(iso) {
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(iso || '');
  if (!m) return iso || '';
  return +m[3] + ' ' + ['ene', 'feb', 'mar', 'abr', 'may', 'jun', 'jul', 'ago', 'sep', 'oct', 'nov', 'dic'][+m[2] - 1] + ' ' + m[1];
}

// armado: 'renunciar' | 'borrar:<id>' (esperando el segundo toque); editando: id renombrando
function carHtml(d, armado, editando, creando) {
  if (!d) return '<div class="hist-empty">Cargando…</div>';
  const p = (d.perfiles || []).find(x => x.id === d.activo) || (d.perfiles || [])[0];
  if (!p) return '<div class="hist-empty">No hay pilotos.</div>';
  // Arriba, el piloto: foto, nombre, empleador y nivel; Renunciar a un lado
  const cara = p.con_foto ? '<img src="/api/perfiles/avatar/' + encodeURIComponent(p.id) + '" alt="">'
    : perfEsc((p.nombre || '?').trim().charAt(0).toUpperCase());
  let h = '<div class="car-yo"><div class="aero-cara">' + cara + '</div><div class="car-yo-txt"><div class="car-nombre">' + perfEsc(p.nombre) + '</div>';
  if (p.aerolinea) {
    const emp = (p.empleos || []).filter(e => !e.hasta).pop();
    h += '<div class="car-emp">Piloto de ' + aeroLogo(p.aerolinea, p.aerolinea_nombre, true)
      + (emp ? ' desde el ' + perfEsc(carFecha(emp.desde)) : '') + '</div>'
      + (d.carrera && d.carrera.nivel ? '<span class="car-nivel">Nivel ' + perfEsc(d.carrera.nivel) + '</span>' : '') + '</div>'
      + '<button class="dsp-btn car-renunciar" data-car="renunciar">'
      + (armado === 'renunciar' ? 'Toca otra vez para renunciar' : 'Renunciar') + '</button>';
  } else {
    h += '<div class="car-emp">Sin aerolínea. El primer viaje que pidas en <b>Viaje</b> te deja contratado.</div></div>';
  }
  h += '</div>';
  h += carHtmlCarrera(d.carrera, p, armado) + carHtmlReputacion(d.carrera);
  // Se borran con una pulsación larga (aparece "Borrar"); el índice es el de p.empleos
  const viejos = (p.empleos || []).map((e, i) => [e, i]).filter(x => x[0].hasta);
  if (viejos.length) {
    h += '<div class="aero-sec"><div class="aero-sec-t">Empleos anteriores<em>mantén pulsado para borrar</em></div>';
    viejos.slice().reverse().forEach(([e, i]) => {
      h += '<div class="dsp-fila car-empleo" data-empleo="' + i + '"><b>' + aeroLogo(e.aerolinea, e.nombre) + '</b><span>'
        + perfEsc(carFecha(e.desde)) + ' – ' + perfEsc(carFecha(e.hasta)) + '</span>'
        + (armado === 'empleo:' + i ? '<button class="dsp-btn car-renunciar" data-car="borrarEmpleo:' + i + '">Borrar</button>' : '')
        + '</div>';
    });
    h += '</div>';
  }
  h += '<div class="aero-sec"><div class="aero-sec-t">Pilotos</div>';
  (d.perfiles || []).forEach(x => {
    const esActivo = x.id === d.activo;
    if (editando === x.id) {
      h += '<div class="car-piloto"><input id="car-nombre" maxlength="30" value="' + perfEsc(x.nombre) + '" autocomplete="off">'
        + '<button class="dsp-btn" data-car="guardar:' + perfEsc(x.id) + '">Guardar</button></div>';
      return;
    }
    h += '<div class="car-piloto' + (esActivo ? ' on' : '') + '"><span class="car-p-main"><b>' + perfEsc(x.nombre) + '</b>'
      + '<small>' + (esActivo ? 'en uso · ' : '') + (x.aerolinea ? aeroLogo(x.aerolinea, x.aerolinea_nombre) : 'sin aerolínea') + '</small></span>'
      + (esActivo ? '' : '<button class="dsp-btn" data-car="usar:' + perfEsc(x.id) + '">Usar</button>')
      + '<button class="dsp-btn" data-car="editar:' + perfEsc(x.id) + '" title="Cambiar el nombre">✎</button>'
      + (esActivo ? '' : '<button class="dsp-btn car-borrar" data-car="borrar:' + perfEsc(x.id) + '">'
        + (armado === 'borrar:' + x.id ? '¿Borrar?' : 'Borrar') + '</button>')
      + '</div>';
  });
  h += creando
    ? '<div class="car-piloto"><input id="car-nuevo" maxlength="30" placeholder="Nombre del piloto" autocomplete="off">'
      + '<button class="dsp-btn dsp-prim" data-car="crear">Crear</button></div>'
    : '<button class="dsp-btn car-mas" data-car="nuevo">+ Agregar piloto</button>';
  return h + '</div>';
}

// Días que le quedan a una oferta (vence es 'AAAA-MM-DD', fecha local como la guarda carrera.py)
function carIsoDentroDe(n) {
  const d = new Date(); d.setDate(d.getDate() + n);
  return d.getFullYear() + '-' + String(d.getMonth() + 1).padStart(2, '0') + '-' + String(d.getDate()).padStart(2, '0');
}
function carDiasPara(iso) {
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(iso || '');
  if (!m) return null;
  const hoy = new Date(); hoy.setHours(0, 0, 0, 0);
  return Math.round((new Date(+m[1], +m[2] - 1, +m[3]) - hoy) / 86400000);
}
function carTextoVence(iso) {
  const n = carDiasPara(iso);
  if (n == null) return 'vence el ' + carFecha(iso);
  return n <= 0 ? 'vence hoy' : n === 1 ? 'vence mañana' : 'vence en ' + n + ' días';
}

// Reputación con cada aerolínea para la que voló (Fase 5): barrita de 0 a 100
function carHtmlReputacion(c) {
  if (!c || !c.reputaciones || !c.reputaciones.length) return '';
  let h = '<div class="aero-sec"><div class="aero-sec-t">Reputación</div>';
  c.reputaciones.forEach(r => {
    const color = r.valor >= 70 ? '#4ade80' : r.valor >= 50 ? '#a3e635' : r.valor >= 35 ? '#fbbf24' : '#ef4444';
    h += '<div class="car-rep"><b>' + aeroLogo(r.slug, r.nombre) + '</b><i><em style="width:' + Math.max(3, r.valor) + '%;background:' + color + '"></em></i>'
      + '<span>' + perfEsc(r.palabra) + ' · ' + r.vuelos + ' vuelo' + (r.vuelos === 1 ? '' : 's') + '</span></div>';
  });
  return h + '</div>';
}

// Ofertas y requisitos (Etapa G, /api/carrera). armado 'aceptar:<id>': segundo toque.
function carHtmlCarrera(c, p, armado) {
  if (!c) return '';
  let h = '';
  (c.ofertas || []).forEach(o => {
    const col = aeroColor(o.aerolinea, o.nombre);
    h += '<div class="car-oferta' + (col ? ' con-color" style="--of:' + col[1] : '') + '"><div><small>Oferta · ' + perfEsc(carTextoVence(o.vence)) + '</small>'
      + '<b>' + aeroLogo(o.aerolinea, o.nombre, true) + '</b><span>' + perfEsc(o.nivel || '') + ' te ofrece un puesto de piloto'
      + (p.aerolinea ? '. Aceptar deja ' + aeroLogo(p.aerolinea, p.aerolinea_nombre) + ' (y cancela el viaje que tengas con ella).' : '.')
      + '</span></div><div class="car-of-btns">'
      + '<button class="dsp-btn dsp-prim" data-car="aceptar:' + perfEsc(o.id) + '">'
      + (armado === 'aceptar:' + o.id ? 'Toca otra vez' : 'Aceptar') + '</button>'
      + '<button class="dsp-btn" data-car="rechazar:' + perfEsc(o.id) + '">No, gracias</button></div></div>';
  });
  if (!p.aerolinea) return h;
  if (!c.siguiente) {
    return h + '<div class="aero-sec"><div class="aero-sec-t">Próximo nivel</div><div class="dsp-nota">Ya estás en el nivel más alto. '
      + 'Igual pueden llegar ofertas de otras aerolíneas grandes de tu flota.</div></div>';
  }
  h += '<div class="aero-sec"><div class="aero-sec-t">Próximo nivel<em>' + perfEsc(c.siguiente) + '</em></div>'
    + '<div class="car-req-tit">Para que te llame una aerolínea de <b>' + perfEsc(c.siguiente) + '</b>:</div>';
  const filas = (c.requisitos || []).concat([{ texto: 'Vuelos con tu aerolínea actual', pide: String(c.en_empresa_pide),
    tiene: c.en_empresa, ok: c.en_empresa >= c.en_empresa_pide }]);
  if (c.reputacion_pide != null) {
    filas.push({ texto: 'Reputación con tu aerolínea', pide: String(c.reputacion_pide), tiene: c.reputacion, ok: c.reputacion >= c.reputacion_pide });
  }
  // Una barrita por requisito (2026-12-21): cuánto llevas de lo que piden, de 0 a 100
  filas.forEach(r => {
    const tiene = Number(r.tiene), pide = Number(r.pide);
    const pct = r.ok ? 100 : (r.tiene == null || !isFinite(tiene) || !(pide > 0)) ? 0 : Math.max(0, Math.min(100, Math.round(100 * tiene / pide)));
    h += '<div class="car-req' + (r.ok ? ' ok' : '') + '"><div class="dsp-fila"><b>' + (r.ok ? '✓ ' : '· ') + perfEsc(r.texto) + '</b><span>'
      + (r.tiene == null ? '—' : perfEsc(String(r.tiene).replace('.', ','))) + ' / ' + perfEsc(r.pide) + '</span></div>'
      + '<i class="car-barra"><em style="width:' + pct + '%"></em></i></div>';
  });
  h += '<div class="dsp-nota">Las ofertas solo llegan de aerolíneas de tu flota, como mucho una por día, y vencen a los pocos días. Se revisan al abrir esta pestaña.</div></div>';
  return h;
}

// Lo que es del piloto activo (renunciar, sus empleos, sus ofertas) dice con cuál está la pantalla, como dspCabeceras
function carCabeceras(url, activo) {
  const suyo = /^\/api\/(carrera\/|perfiles\/(renunciar|borrar_empleo)$)/.test(url);
  return Object.assign({ 'Content-Type': 'application/json' }, suyo && activo ? { 'X-Piloto': activo } : {});
}

(function carEnganchar() {
  const cuerpo = document.getElementById('aero-p-carrera');
  if (!cuerpo) return;
  let datos = null, armado = null, editando = null, creando = false, error = '';
  const pintar = () => {
    cuerpo.innerHTML = (error ? '<div class="dsp-error">' + perfEsc(error) + '</div>' : '')
      + carHtml(datos, armado, editando, creando);
  };
  const tomar = d => {
    if (!d.ok) { error = d.motivo || 'No se pudo'; pintar(); if (dspOtroPiloto(d)) pedir('/api/carrera'); return false; }
    // Las rutas de /api/perfiles/* no traen la carrera: se conserva la de antes y se vuelve a pedir
    const conCarrera = !!d.carrera;
    if (!conCarrera && datos) d.carrera = datos.carrera;
    datos = d; error = ''; armado = null; editando = null; creando = false; pintar();
    if (!conCarrera) pedir('/api/carrera');
    if (d.nueva && typeof aeroAviso === 'function') aeroAviso('Carrera', d.nueva.nombre + ' te ofrece un puesto');
    return true;
  };
  const pedir = (url, json) => (json === undefined ? fetch(url)
    : fetch(url, { method: 'POST', headers: carCabeceras(url, datos && datos.activo), body: JSON.stringify(json) }))
    .then(r => {
      if (!r) return { ok: false, motivo: 'Sin respuesta del servidor.' };
      const st = typeof r.status === 'number' ? r.status : (r.ok ? 200 : 500);
      return (typeof r.json === 'function' ? r.json().catch(() => ({ ok: false, motivo: 'Error del servidor (HTTP ' + st + ').' })) : Promise.resolve({ ok: false }))
        .then(d => (typeof r.ok === 'boolean' && !r.ok) ? Object.assign({ ok: false, motivo: (d && d.motivo) || ('Error del servidor (HTTP ' + st + ').') }, d || {}, { ok: false }) : d);
    }).then(tomar)
    .catch(() => { error = 'Sin conexión con la app'; pintar(); return false; });

  document.addEventListener('aero-pestana', e => {
    if (e.detail !== 'carrera') return;
    armado = null; editando = null; creando = false; error = '';
    pintar(); pedir('/api/carrera');
  });
  cuerpo.addEventListener('click', e => {
    const b = e.target.closest && e.target.closest('[data-car]');
    if (!b) return;
    const [acc, id] = b.dataset.car.split(':');
    error = '';
    if (acc === 'renunciar') {
      if (armado !== 'renunciar') { armado = 'renunciar'; pintar(); return; }
      pedir('/api/perfiles/renunciar', {}).then(ok => { if (ok && typeof dspPedir === 'function') dspPedir('/api/despacho'); });
    } else if (acc === 'aceptar') {
      if (armado !== 'aceptar:' + id) { armado = 'aceptar:' + id; pintar(); return; }
      pedir('/api/carrera/aceptar', { id }).then(ok => { if (ok && typeof dspPedir === 'function') dspPedir('/api/despacho'); });
    } else if (acc === 'borrarEmpleo') {
      pedir('/api/perfiles/borrar_empleo', { indice: +id });
    } else if (acc === 'rechazar') {
      pedir('/api/carrera/rechazar', { id });
    } else if (acc === 'borrar') {
      if (armado !== 'borrar:' + id) { armado = 'borrar:' + id; pintar(); return; }
      pedir('/api/perfiles/borrar', { id });
    } else if (acc === 'usar') {
      // Cambia también el despacho (cada piloto tiene el suyo): limpiar cachés y recargar
      pedir('/api/perfiles/elegir', { id }).then(ok => {
        if (!ok) return;
        if (typeof dspAlCambiarPiloto === 'function') dspAlCambiarPiloto();
        else if (typeof dspPedir === 'function') dspPedir('/api/despacho');
      });
    } else if (acc === 'editar') {
      editando = id; armado = null; pintar();
      const inp = document.getElementById('car-nombre');
      if (inp) inp.focus();
    } else if (acc === 'guardar') {
      pedir('/api/perfiles/renombrar', { id, nombre: (document.getElementById('car-nombre').value || '').trim() });
    } else if (acc === 'nuevo') {
      creando = true; armado = null; pintar();
      const inp = document.getElementById('car-nuevo');
      if (inp) inp.focus();
    } else if (acc === 'crear') {
      pedir('/api/perfiles/crear', { nombre: (document.getElementById('car-nuevo').value || '').trim() });
    }
  });
  // Pulsación larga sobre un empleo anterior: muestra su botón Borrar
  let largo = null;
  const soltar = () => { clearTimeout(largo); largo = null; };
  cuerpo.addEventListener('pointerdown', e => {
    const f = e.target.closest && e.target.closest('[data-empleo]');
    if (!f || e.target.closest('[data-car]')) return;
    soltar();
    largo = setTimeout(() => { largo = null; armado = 'empleo:' + f.dataset.empleo; pintar(); }, 550);
  });
  ['pointerup', 'pointercancel', 'pointerleave', 'pointermove'].forEach(ev => cuerpo.addEventListener(ev, e => {
    if (ev !== 'pointermove' || (e.movementX * e.movementX + e.movementY * e.movementY) > 25) soltar();
  }));
  cuerpo.addEventListener('contextmenu', e => { if (e.target.closest && e.target.closest('[data-empleo]')) e.preventDefault(); });
  cuerpo.addEventListener('keydown', e => {
    if (e.key !== 'Enter') return;
    const btn = e.target.id === 'car-nuevo' ? cuerpo.querySelector('[data-car="crear"]')
      : e.target.id === 'car-nombre' ? cuerpo.querySelector('[data-car^="guardar:"]') : null;
    if (btn) btn.click();
  });
})();
