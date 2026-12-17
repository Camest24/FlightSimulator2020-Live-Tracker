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
    h += '<button class="pf-perfil" data-pf="' + perfEsc(p.id) + '"><div class="pf-cara">' + cara + '</div>'
      + '<div class="pf-nombre">' + perfEsc(p.nombre) + '</div>'
      + (p.aerolinea_nombre ? '<div class="pf-sub">' + perfEsc(p.aerolinea_nombre) + '</div>' : '')
      + '</button>';
  });
  h += '<button class="pf-perfil pf-mas" data-pf="+"><div class="pf-cara"><span>+</span></div>'
    + '<div class="pf-nombre">Agregar</div></button></div>';
  if (creando) {
    h += '<div class="pf-nuevo"><input id="pf-input" maxlength="30" placeholder="Nombre del piloto" autocomplete="off">'
      + '<button data-pf="crear">Crear</button></div>';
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
  const post = (url, cuerpoJson) => fetch(url, { method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(cuerpoJson) }).then(r => r.json());

  fetch('/api/perfiles').then(r => r.json()).then(d => { datos = d; pintar(); })
    .catch(() => { pant.classList.add('hidden'); });   // sin servidor: no trabar la app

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
        // El despacho cambió con el perfil: que el botón del modo lo vuelva a pedir
        if (typeof dspPedir === 'function') dspPedir('/api/despacho');
      }).catch(() => msg('Sin conexión con la app'));
    }
  });
  cuerpo.addEventListener('keydown', e => {
    if (e.key === 'Enter' && e.target.id === 'pf-input') cuerpo.querySelector('[data-pf="crear"]').click();
  });
})();
