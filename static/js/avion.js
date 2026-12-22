// El avión con historia: ficha del avión cargado en Antes de salir (matrícula, horas, último
// vuelo y reporte de mantenimiento). Los datos vienen en /api/despacho (ficha_avion) y los
// arma server/aviones.py del historial. El reporte es solo texto: no impide volar.
const AVION_REPORTE = { revision: 'Revisión pendiente', inspeccion: 'Inspección pendiente' };

function avionHoras(min) {
  if (!min) return '0 h';
  return min < 60 ? min + ' min' : Math.round(min / 60).toLocaleString('es-CO') + ' h';
}
function avionFaltan(n) {
  return n === 1 ? 'Un aterrizaje suave más y se cierra.' : 'Se cierra con ' + n + ' aterrizajes suaves.';
}

function avionHtml(f) {
  if (!f) return '';
  const u = f.ultimo, r = f.reporte;
  let h = '<div class="aero-sec avion-ficha"><div class="aero-sec-t">Tu avión' + (f.matricula ? '<em class="avion-mat">' + dspEsc(f.matricula) + '</em>' : '')
    + '</div><b class="avion-nom">' + dspEsc(f.avion) + '</b>';
  if (!f.vuelos) h += '<p class="avion-nota">Primera vez que lo vuelas.</p>';
  else {
    h += '<div class="avion-num"><div><b>' + avionHoras(f.minutos) + '</b><span>voladas</span></div><div><b>' + f.vuelos + '</b><span>'
      + (f.vuelos === 1 ? 'vuelo' : 'vuelos') + '</span></div>'
      + (u ? '<div><b>' + (u.de && u.a ? dspEsc(u.de) + ' → ' + dspEsc(u.a) : dspEsc(u.a || u.de || '—')) + '</b><span>último vuelo'
        + (u.fpm != null ? ' · ' + u.fpm + ' ft/min' : '') + '</span></div>' : '') + '</div>';
  }
  if (r) {
    h += '<div class="avion-rep ' + (r.nivel === 'inspeccion' ? 'grave' : '') + '" role="status"><b>' + AVION_REPORTE[r.nivel] + '</b><span>'
      + dspEsc(r.texto) + ' Tocó a ' + r.fpm + ' ft/min' + (r.donde ? ' en ' + dspEsc(r.donde) : '') + '. ' + avionFaltan(r.faltan) + '</span></div>';
  } else if (f.vuelos) h += '<p class="avion-nota avion-ok">Sin reportes' + (f.cerrados ? ' pendientes' : '') + '.</p>';
  return h + '</div>';
}

// Al archivar un vuelo (avisarGuardado en tools-ui.js): si ese aterrizaje abrió un reporte, avisar
function avionRevisar() {
  return fetch('/api/avion').then(r => (r.ok ? r.json() : null)).then(d => {
    const f = d && d.ficha, r = f && f.reporte;
    if (r && f.ultimo && r.vuelo === f.ultimo.id) {
      aeroAviso('Mantenimiento', (f.matricula || f.avion) + ' queda con reporte. ' + r.texto, 9000);
    }
  }).catch(() => {});
}
