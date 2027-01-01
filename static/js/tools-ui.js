/* tools-ui.js — Paneles y utilidades sueltas: luces y hora (engranaje), buscador, estado del avion,
   historial, resumen de fin de vuelo, wake lock, dock de abajo y barra movible.

   Extraido tal cual del unico bloque <script> que vivia dentro de templates/index.html.
   Se carga como <script src> clasico (NO type=module): todos estos archivos comparten el
   mismo scope global y DEPENDEN de cargarse en el orden en que aparecen en el HTML, que es
   el mismo orden en que este codigo estaba escrito. No reordenar. */

// ---- Engranaje de la barra: luces y hora del simulador ----
// Abre un menú con el sim rate (su botón despliega la fila − / +), luces y hora (sus
// modales de siempre) y, con ruta, añadir puntos y eliminar la ruta. Se cierra al
// abrir luces u hora, al empezar a añadir puntos o al tocar afuera.
// Eliminar ruta pide dos toques: el primero lo pone rojo ("¿Seguro? Tocá de nuevo") y el
// segundo la borra. Si no confirmás en 4 s vuelve a la normalidad.
(function(){
  const btn=document.getElementById('btn-ajustes'), menu=document.getElementById('ajustes');
  if(!btn||!menu) return;
  const borrar=document.getElementById('btn-borrar-ruta');
  let tBorrar=null;
  function borrarNormal(){ clearTimeout(tBorrar); tBorrar=null; if(!borrar) return;
    borrar.classList.remove('confirmar'); borrar.querySelector('span').textContent='Eliminar ruta'; }
  const srBtn=document.getElementById('btn-simrate'), srFila=document.getElementById('aj-sr');
  function simRate(on){ if(!srFila) return; srFila.classList.toggle('hidden',!on); srBtn.classList.toggle('on',on); }
  if(srBtn) srBtn.addEventListener('click',()=>simRate(srFila.classList.contains('hidden')));
  function abrir(on){
    menu.classList.toggle('hidden',!on); btn.classList.toggle('active',on);
    if(!on){ borrarNormal(); simRate(false); return; }
    const viejo=rastroViejo();
    menu.querySelectorAll('.aj-ruta').forEach(b=>b.disabled=!routeTarget && !(viejo && b===borrar));
    // Sin ruta, el grupo Ruta ni se muestra (antes quedaban dos botones apagados)
    const g=menu.querySelector('.aj-ruta-g'); if(g) g.classList.toggle('hidden',!routeTarget && !viejo);
  }
  if(borrar) borrar.addEventListener('click',()=>{
    if(!routeTarget && !rastroViejo()) return;
    if(borrar.classList.contains('confirmar')){ borrarNormal(); clearRoute(); ocultarRastro(); abrir(false); showToast('Ruta eliminada'); return; }
    borrar.classList.add('confirmar'); borrar.querySelector('span').textContent='¿Seguro? Tocá de nuevo';
    tBorrar=setTimeout(borrarNormal, 4000);
  });
  btn.addEventListener('click',()=>{
    const on=menu.classList.contains('hidden');
    abrir(on);
  });
  // En captura: el botón de luces corta la propagación del click
  menu.addEventListener('click',e=>{ const b=e.target.closest('.aj-btn');
    if(b && !b.disabled && !['btn-autocentro','btn-zoomauto','btn-noche','btn-borrar-ruta','btn-simrate'].includes(b.id)) abrir(false); }, true);
  document.addEventListener('pointerdown',e=>{
    if(!menu.classList.contains('hidden') && !menu.contains(e.target) && !btn.contains(e.target)) abrir(false);
  }, true);
})();

// Noche real (la lógica vive en map-setup.js, junto al estilo del mapa)
(function(){
  const b=document.getElementById('btn-noche'); if(!b) return;
  b.classList.toggle('on',nocheReal);
  b.addEventListener('click',()=>{
    b.classList.toggle('on',alternarNocheReal());
    showToast('Noche real '+(nocheReal?'prendida':'apagada'));
  });
})();

// ---- Buscador de aeropuertos del mundo ----
let searchTimer=null;
// Resultados con ciudad, país y distancia; vacío, los últimos buscados (2026-12-21)
const SP_RECIENTES='busq-recientes';
function spRecientes(){ try{ return JSON.parse(localStorage.getItem(SP_RECIENTES)||'[]').slice(0,6); }catch(e){ return []; } }
function spGuardarReciente(icao){ try{ localStorage.setItem(SP_RECIENTES, JSON.stringify([icao].concat(spRecientes().filter(x=>x!==icao)).slice(0,6))); }catch(e){} }
function spPintarRecientes(){
  const r=spRecientes(), box=document.getElementById('sp-results');
  box.innerHTML=r.length ? '<div class="sp-t">Los últimos que buscaste</div><div class="sp-chips">'+r.map(i=>'<button type="button" class="sp-chip" data-sp-icao="'+aptEsc(i)+'">'+aptEsc(i)+'</button>').join('')+'</div>' : '';
}
function spItemHTML(a){
  const lugar=[a.city, aptPais(a.pais)].filter(Boolean).map(aptEsc).join(' · ');
  const dist=cur ? Math.round(haversineNM(cur.lat,cur.lng,a.lat,a.lon))+' NM' : '';
  return '<span class="sp-icao">'+aptEsc(a.icao)+'</span><span class="sp-txt"><span class="sp-name">'+aptEsc(a.name||'')+'</span>'
    +(lugar?'<small>'+lugar+'</small>':'')+'</span><span class="sp-dist">'+dist+'</span>';
}
function openSearch(){ const p=document.getElementById('search-panel'); p.classList.remove('hidden'); const i=document.getElementById('sp-input'); i.value=''; spPintarRecientes(); setTimeout(()=>i.focus(),50); }
function closeSearch(){ document.getElementById('search-panel').classList.add('hidden'); }
document.getElementById('btn-search').onclick=()=>{ document.getElementById('search-panel').classList.contains('hidden')?openSearch():closeSearch(); };
document.getElementById('sp-close').onclick=closeSearch;
document.getElementById('sp-input').addEventListener('input',function(){
  const q=this.value.trim(); clearTimeout(searchTimer);
  const box=document.getElementById('sp-results');
  if(q.length<2){ spPintarRecientes(); return; }
  searchTimer=setTimeout(()=>{
    fetch('/api/search?q='+encodeURIComponent(q)).then(r=>r.json()).then(list=>{
      if(!list.length){ box.innerHTML='<div class="sp-item" style="cursor:default;color:var(--text-dim)">Sin resultados</div>'; return; }
      box.innerHTML='';
      list.forEach(a=>{ const el=document.createElement('div'); el.className='sp-item';
        el.innerHTML=spItemHTML(a);
        el.onclick=()=>selectSearchResult(a); box.appendChild(el); });
    }).catch(()=>{});
  }, 250);
});
document.getElementById('sp-results').addEventListener('click',e=>{
  const c=e.target.closest && e.target.closest('[data-sp-icao]'); if(!c) return;
  const icao=c.dataset.spIcao;
  fetch('/api/search?q='+encodeURIComponent(icao)).then(r=>r.json()).then(list=>{
    const a=(list||[]).find(x=>x.icao===icao)||(list||[])[0]; if(a) selectSearchResult(a);
  }).catch(()=>{});
});
function selectSearchResult(a){
  spGuardarReciente(a.icao);
  searchAirport=a;                          // queda "encontrado" para que ruta/teleporte lo ubiquen
  if(searchMarker) searchMarker.remove();
  searchMarker=aptMarker(a);                // mismo pin y acciones que un aeropuerto normal
  map.flyTo({center:[a.lon,a.lat], zoom:12, essential:true});
  setTimeout(()=>{ try{ searchMarker.togglePopup(); }catch(e){} }, 400);
  closeSearch();
}

// ---- Panel de estado del avión ----
// Devuelve la promesa para que quien llama pueda saber si el sim aceptó el evento.
// El backend ahora responde {ok, error} de verdad, no un "ok" de mentira.
window.cmd=function(ev){
  return fetch('/api/cmd?ev='+encodeURIComponent(ev),{method:'POST'})
    .then(r=>r.json())
    .catch(()=>({ok:false, error:'no pude hablar con el servidor'}));
};
// De todo el "estado del avión" lo único que se usa en vuelo son las luces, así que el
// panel quedó reducido a eso. El resto (tren, flaps, spoilers, freno) se maneja mejor
// desde la cabina.
function renderStatus(s){
  s=s||{};
  const L=s.lights||{};
  // Filas con interruptor, como el engranaje (2026-12-21). Cada fila manda el evento de
  // alternar; "Todas" alterna solo las que hacen falta.
  const LUCES=[['landing','Aterrizaje','LANDING_LIGHTS_TOGGLE','Para despegar y aterrizar'],
    ['taxi','Taxi','TOGGLE_TAXI_LIGHTS','Al rodar por la plataforma'],
    ['beacon','Beacon','TOGGLE_BEACON_LIGHTS','Roja giratoria: motores en marcha'],
    ['strobe','Strobe','STROBES_TOGGLE','Destellos blancos en la pista y en vuelo'],
    ['nav','Navegación','TOGGLE_NAV_LIGHTS','Verde, roja y blanca, siempre']];
  const h='<div class="sw-lista">'+LUCES.map(l=>'<button type="button" class="sw-fila'+(L[l[0]]?' on':'')+'" data-st-cmd="'+l[2]+'">'
      +'<span><b>'+l[1]+'</b><small>'+l[3]+'</small></span><i></i></button>').join('')+'</div>'
    +'<div class="vb-fila2"><button type="button" class="vb" data-st-todas="1">Prender todas</button><button type="button" class="vb" data-st-todas="0">Apagar todas</button></div>';
  const body=document.getElementById('st-body');
  body.innerHTML=h;
  body.dataset.luces=JSON.stringify(LUCES.map(l=>[l[2],!!L[l[0]]]));
  // El botón del panel se prende cuando hay alguna luz encendida
  const on=!!(L.landing||L.taxi||L.beacon||L.strobe||L.nav);
  const b=document.getElementById('btn-status'); if(b) b.classList.toggle('on',on);
}
document.getElementById('st-body').addEventListener('click',e=>{
  const chip=e.target.closest && e.target.closest('[data-st-cmd]');
  if(chip){ chip.classList.toggle('on'); cmd(chip.dataset.stCmd); return; }   // se ve al toque; el estado real llega en el próximo refresco
  const todas=e.target.closest && e.target.closest('[data-st-todas]');
  if(todas){
    const prender=todas.dataset.stTodas==='1';
    let est=[]; try{ est=JSON.parse(e.currentTarget.dataset.luces||'[]'); }catch(err){}
    est.forEach(([ev,on])=>{ if(on!==prender) cmd(ev); });
    e.currentTarget.querySelectorAll('.sw-fila').forEach(f=>f.classList.toggle('on',prender));
  }
});
document.getElementById('btn-status').onclick=(e)=>{ e.stopPropagation(); renderStatus(lastState);
  document.getElementById('status-modal').classList.remove('hidden'); };
document.getElementById('st-close').onclick=()=>document.getElementById('status-modal').classList.add('hidden');
document.getElementById('status-modal').addEventListener('click',(e)=>{ if(e.target.id==='status-modal') e.currentTarget.classList.add('hidden'); });

// ---- Historial de vuelos ----
// Tres partes: la lista (Vuelos), las estadísticas (Números) y el mapa con todos los vuelos
// juntos. Los cortos (de ida y vuelta al mismo aeropuerto, de pocos km) se muestran como
// cualquier otro: son vuelos de verdad. Lo que se oculta son las COPIAS de un mismo vuelo
// que el backend marca como "duplicado" (ver marcar_duplicados en server/flight_store.py).
function fmtFecha(ts){
  if(!ts) return '';
  const d=new Date(ts*1000);
  return d.toLocaleDateString([], {day:'2-digit', month:'short'})+' · '+
         d.toLocaleTimeString([], {hour:'2-digit', minute:'2-digit'});
}
let histLista=[], histPorId=new Map(), histPestana='vuelos';
const borrandoIds=new Set();          // borrados que todavía se pueden deshacer
function histVisibles(){ return histLista.filter(f=>!f.duplicado && !borrandoIds.has(f.id)); }
function rutaTxt(f){ return (f.from_icao||'----')+' → '+(f.to_icao||'----'); }
// Minutos de vuelo. Los nuevos traen flight_min (reloj del sim). Los viejos solo tienen
// salida y llegada reales, que a veces incluyen horas con el avión quieto (hay uno de 3 NM
// que "duró" 14 h): si da menos de 30 kt de promedio en más de una hora, no se cuenta.
function duracionMin(f){
  if(f.flight_min) return f.flight_min;
  if(!(f.start_time&&f.end_time)) return null;
  const m=(f.end_time-f.start_time)/60;
  if(m>60 && (f.distance_nm||0)/(m/60)<30) return null;
  return m;
}
function claveMes(f){ const d=new Date((f.start_time||0)*1000); return d.getFullYear()*12+d.getMonth(); }
function nombreMes(f){
  const t=new Date((f.start_time||0)*1000).toLocaleDateString([], {month:'long', year:'numeric'});
  return t.charAt(0).toUpperCase()+t.slice(1);
}
const ICONO_MAPA='<svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M9 4L3 6v14l6-2 6 2 6-2V4l-6 2-6-2z"/><path d="M9 4v14M15 6v14"/></svg>';
// Fila rehecha el 2026-12-21: sin la ✕ roja siempre a la vista (se tocaba sin querer en el
// iPad); para borrar se mantiene pulsada la fila y aparece "Borrar" en su lugar. El
// aterrizaje va en un chip con su color, y la línea gris ya no se parte en dos.
function filaHist(f){
  const min=duracionMin(f);
  const extra=f.avion ? String(f.avion).slice(0,34) : (f.max_alt_ft ? 'máx '+fmtFL(f.max_alt_ft) : '');
  let toque='';
  if(f.landing_fpm!=null){ const c=calificarAterrizaje(f.landing_fpm);
    toque='<span class="hist-toque" style="color:'+c.color+'">'+nf(f.landing_fpm)+' '+c.txt+'</span>'; }
  // Toda la fila se toca: con traza la muestra en el mapa, sin traza abre el resumen
  return '<div class="hist-item" data-hist-id="'+f.id+'">'
    +(f.traza?'<span class="hist-ver" title="Ver en el mapa">'+ICONO_MAPA+'</span>':'')
    +'<span class="hist-main"><span class="hist-route">'+rutaTxt(f)+'</span>'
    +'<span class="hist-sub">'+fmtFecha(f.start_time)+(extra?' · '+aptEsc(extra):'')+'</span></span>'
    +toque
    +'<span class="hist-nums">'+nf(km(f.distance_nm))+' km<span>'+(min!=null?fmtHm(min):Math.round(f.distance_nm||0)+' NM')+'</span></span>'
    +'<button type="button" class="hist-del" title="Borrar" data-hist-del="'+f.id+'">Borrar</button></div>';
}
function renderHist(){
  const box=document.getElementById('hist-body');
  const v=histVisibles();
  if(!v.length){ box.innerHTML='<div class="hist-empty">Todavía no hay vuelos guardados.<br>Se guardan solos al aterrizar y quedar quieto en tierra.</div>'; return; }
  // Agrupados por mes (la lista viene del más nuevo al más viejo)
  const porMes=new Map();
  v.forEach(f=>{ const k=claveMes(f); porMes.set(k,(porMes.get(k)||0)+1); });
  let html='', mesPrev=null;
  v.forEach(f=>{
    const k=claveMes(f);
    if(k!==mesPrev){
      const n=porMes.get(k);
      html+='<div class="hist-mes"><span>'+nombreMes(f)+'</span><span>'+n+(n===1?' vuelo':' vuelos')+'</span></div>';
      mesPrev=k;
    }
    html+=filaHist(f);
  });
  const dups=histLista.filter(f=>f.duplicado).length;
  if(dups) html+='<div class="hist-nota">'+dups+(dups===1?' copia repetida':' copias repetidas')+' de un mismo vuelo, ocultas</div>';
  box.innerHTML=html;
}
function pintarHist(){
  document.querySelectorAll('#hist-modal .hist-tab').forEach(b=>b.classList.toggle('on',b.dataset.tab===histPestana));
  document.getElementById('hist-body').classList.toggle('hidden',histPestana!=='vuelos');
  document.getElementById('hist-numeros').classList.toggle('hidden',histPestana!=='numeros');
  const rep=document.getElementById('hist-rep'); if(rep) rep.classList.toggle('hidden',histPestana!=='rep');
  if(histPestana==='vuelos') renderHist(); else if(histPestana==='numeros') renderNumeros(); else if(typeof repPintarLista==='function') repPintarLista();
}
function loadHist(){
  fetch('/api/history').then(r=>r.json()).then(list=>{
    histLista=list||[]; histPorId=new Map(histLista.map(f=>[f.id,f])); pintarHist();
  }).catch(()=>{ document.getElementById('hist-body').innerHTML='<div class="hist-empty">No pude leer el historial.</div>'; });
}
window.abrirVuelo=function(id){
  const f=histPorId.get(id); if(!f) return;
  if(f.traza) verTraza(id);
  else mostrarResumen(f, fmtFecha(f.start_time));
};

// ---- Borrar con "Deshacer" ----
// La ✕ borraba en el acto: un toque sin querer en el iPad y el vuelo se perdía. Ahora la
// fila desaparece y abajo queda "Deshacer" unos segundos; recién ahí se borra de verdad.
// Cerrar el historial (o la página) confirma el borrado pendiente.
let borrado=null;                     // {id, timer}
window.delHist=function(id){
  confirmarBorrado();                 // si había otro pendiente, ese ya va
  const f=histPorId.get(id); if(!f) return;
  borrandoIds.add(id);
  pintarHist();
  document.getElementById('hist-deshacer-txt').textContent='Borraste '+rutaTxt(f);
  document.getElementById('hist-deshacer').classList.remove('hidden');
  borrado={id, timer:setTimeout(confirmarBorrado,6000)};
};
function confirmarBorrado(){
  if(!borrado) return;
  const id=borrado.id; clearTimeout(borrado.timer); borrado=null;
  document.getElementById('hist-deshacer').classList.add('hidden');
  // keepalive: si se cierra la página justo ahora, el pedido sale igual
  fetch('/api/history/delete?id='+id,{method:'POST',keepalive:true}).then(r=>r.json()).then(d=>{
    if(!d || !d.ok) throw 0;
    histLista=histLista.filter(f=>f.id!==id); histPorId.delete(id); borrandoIds.delete(id);
  }).catch(()=>{ borrandoIds.delete(id); pintarHist(); showToast('No pude borrar el vuelo'); });
}
document.getElementById('hist-deshacer-btn').onclick=()=>{
  if(!borrado) return;
  clearTimeout(borrado.timer); borrandoIds.delete(borrado.id); borrado=null;
  document.getElementById('hist-deshacer').classList.add('hidden');
  pintarHist();
};
window.addEventListener('pagehide',confirmarBorrado);

// ---- Números (estadísticas) ----
function renderNumeros(){
  const box=document.getElementById('hist-numeros');
  const v=histVisibles();
  if(!v.length){ box.innerHTML='<div class="hist-empty">Todavía no hay vuelos guardados.</div>'; return; }
  const totalNm=v.reduce((a,f)=>a+(f.distance_nm||0),0);
  const mins=v.map(duracionMin).filter(m=>m!=null), totalMin=mins.reduce((a,m)=>a+m,0);
  const mayor=(arr,fn)=>arr.reduce((a,b)=>(!a||fn(b)>fn(a))?b:a,null);
  const largo=mayor(v,f=>f.distance_nm||0), alto=mayor(v,f=>f.max_alt_ft||0);
  const conToque=v.filter(f=>f.landing_fpm!=null);
  const suave=mayor(conToque,f=>-Math.abs(f.landing_fpm));
  const contar=(arr)=>{ const m=new Map(); arr.forEach(x=>{ if(x) m.set(x,(m.get(x)||0)+1); }); return [...m.entries()].sort((a,b)=>b[1]-a[1]); };
  // Cada aeropuerto una vez por vuelo (un SKRG -> SKRG cuenta una visita, no dos)
  const aptos=contar(v.flatMap(f=>[...new Set([f.from_icao,f.to_icao].filter(Boolean))]));
  const rutas=contar(v.filter(f=>f.from_icao&&f.to_icao&&f.from_icao!==f.to_icao).map(rutaTxt));
  const aviones=contar(v.map(f=>f.avion));
  const celda=(t,b,s)=>'<div><span>'+t+'</span><b>'+b+'</b><small>'+(s||'')+'</small></div>';
  let html='<div class="rs-grid hn-grid">'
    +celda('Vuelos',nf(v.length),mins.length<v.length?(mins.length+' con tiempo conocido'):'')
    +celda('Horas de vuelo',fmtHm(totalMin),'')
    +celda('Distancia',nf(km(totalNm))+' km',nf(Math.round(totalNm))+' NM')
    +celda('Aeropuertos',nf(aptos.length),'distintos')
    +celda('El más largo',largo?nf(km(largo.distance_nm))+' km':'--',largo?rutaTxt(largo):'')
    +celda('El más alto',alto&&alto.max_alt_ft?fmtFL(alto.max_alt_ft):'--',alto?rutaTxt(alto):'');
  if(suave){
    const c=calificarAterrizaje(suave.landing_fpm);
    html+='<div><span>Aterrizaje más suave</span><b style="color:'+c.color+'">'+nf(suave.landing_fpm)+' ft/min</b><small>'+rutaTxt(suave)+'</small></div>';
  }
  if(rutas.length) html+=celda('Ruta más volada',rutas[0][0],rutas[0][1]+(rutas[0][1]===1?' vez':' veces'));
  if(aviones.length) html+='<div class="hn-ancho"><span>Avión más usado</span><b class="hn-avion">'+aviones[0][0]+'</b><small>'
    +aviones[0][1]+(aviones[0][1]===1?' vuelo':' vuelos')+'</small></div>';
  html+='</div>';
  // Barras: aeropuertos más visitados y vuelos por mes (los últimos 6 con vuelos)
  const barras=(titulo,filas)=>{
    const max=Math.max(...filas.map(f=>f[1]),1);
    return '<div class="hn-titulo">'+titulo+'</div>'+filas.map(f=>'<div class="hn-barra"><span>'+f[0]+'</span>'
      +'<i><em style="width:'+Math.max(4,f[1]/max*100)+'%"></em></i><b>'+f[1]+'</b></div>').join('');
  };
  html+=barras('Aeropuertos más visitados',aptos.slice(0,5));
  const meses=new Map();
  v.forEach(f=>{ const k=claveMes(f); const m=meses.get(k)||{n:0,f}; m.n++; meses.set(k,m); });
  const ult=[...meses.entries()].sort((a,b)=>a[0]-b[0]).slice(-6)
    .map(([,m])=>[new Date(m.f.start_time*1000).toLocaleDateString([], {month:'short', year:'2-digit'}),m.n]);
  html+=barras('Vuelos por mes',ult);
  box.innerHTML=html;
}

// ---- Traza de un vuelo del historial en el mapa ----
// Se dibuja debajo del rastro del vuelo actual, con los mismos colores por altitud. Mientras
// está a la vista el mapa no vuelve solo al avión (sería imposible mirarla); el ✕ del aviso
// de arriba la saca y vuelve a seguir al avión (o al mapa de todos, si se abrió desde ahí).
let trazaVista=null;               // vuelo del historial que se está mirando
let todosVista=null;               // {d, b}: el mapa con todos los vuelos
let trazaDesdeTodos=false;
function capaTraza(){
  if(map.getSource('hist-traza')) return;
  map.addSource('hist-traza',{type:'geojson',data:{type:'FeatureCollection',features:[]}});
  const antes=map.getLayer('flown')?'flown':undefined;
  // Borde oscuro abajo: sobre las fotos claras (desierto, nieve) el amarillo se perdía
  map.addLayer({id:'hist-traza-borde',type:'line',source:'hist-traza',filter:['==',['geometry-type'],'LineString'],
    layout:{'line-cap':'round','line-join':'round'},paint:{'line-color':'rgba(10,12,20,0.75)','line-width':7}},antes);
  map.addLayer({id:'hist-traza',type:'line',source:'hist-traza',filter:['==',['geometry-type'],'LineString'],
    layout:{'line-cap':'round','line-join':'round'},paint:{'line-color':['get','color'],'line-width':4}},antes);
  map.addLayer({id:'hist-traza-pt',type:'circle',source:'hist-traza',filter:['==',['geometry-type'],'Point'],
    paint:{'circle-radius':6,'circle-color':['get','color'],'circle-stroke-color':'#fff','circle-stroke-width':2}},antes);
  map.addLayer({id:'hist-traza-lbl',type:'symbol',source:'hist-traza',filter:['==',['geometry-type'],'Point'],
    layout:{'text-field':['get','label'],'text-font':FUENTE_NEGRITA,'text-size':13,'text-anchor':'bottom','text-offset':[0,-0.9],
      'text-allow-overlap':true,'text-ignore-placement':true},
    paint:{'text-color':'#fff','text-halo-color':'rgba(10,10,20,0.92)','text-halo-width':2.4}});
  // ↑ Los ICAO van arriba de todo (sin `antes`): debajo, el nombre de la ciudad ("Bogotá")
  // tapaba el "SKBO" de la llegada.
}
// [lat, lon, ...] -> [lon, lat, ...], con las longitudes corridas de a ±360 para que un vuelo
// que cruza el antimeridiano (Fiyi, Alaska) no dé la vuelta al mundo por el otro lado.
function desenrollar(tramos){
  let lonPrev=null;
  return tramos.map(t=>t.map(p=>{
    let lon=p[1];
    if(lonPrev!==null){ while(lon-lonPrev>180) lon-=360; while(lon-lonPrev<-180) lon+=360; }
    lonPrev=lon; return [lon,p[0],p[2]||0];
  }));
}
function featuresTraza(tramos,f){
  const fc={type:'FeatureCollection',features:[]};
  const tr=desenrollar(tramos);
  // Igual que updateRoute (telemetry.js): puntos seguidos de la misma banda de altitud van
  // en una sola línea, y cada línea arranca donde terminó la anterior.
  tr.forEach(t=>{
    let ini=0;
    for(let i=1;i<t.length;i++){
      const fin=(i===t.length-1) || altBanda(t[i][2])!==altBanda(t[i+1][2]);
      if(!fin) continue;
      fc.features.push({type:'Feature',properties:{color:altColor(t[i][2])},
        geometry:{type:'LineString',coordinates:t.slice(ini,i+1).map(p=>[p[0],p[1]])}});
      ini=i;
    }
  });
  const pri=tr[0][0], tramoUlt=tr[tr.length-1], ult=tramoUlt[tramoUlt.length-1];
  fc.features.push({type:'Feature',properties:{color:'#4ade80',label:(f&&f.from_icao)||'Salida'},geometry:{type:'Point',coordinates:[pri[0],pri[1]]}});
  fc.features.push({type:'Feature',properties:{color:'#f87171',label:(f&&f.to_icao)||'Llegada'},geometry:{type:'Point',coordinates:[ult[0],ult[1]]}});
  return {fc, tr};
}
function encuadrar(b){
  const pila=document.getElementById('dock-pila');
  const abajo=(pila && pila.offsetHeight ? pila.offsetHeight : 120)+50;
  map.fitBounds(b,{padding:{top:190,bottom:abajo,left:50,right:50},maxZoom:13,duration:900});
}
function encuadrarTraza(){
  if(!trazaVista) return;
  const b=new mapboxgl.LngLatBounds();
  trazaVista.tr.forEach(t=>t.forEach(p=>b.extend([p[0],p[1]])));
  encuadrar(b);
}
function mostrarChip(html){
  document.getElementById('traza-txt').innerHTML=html;
  document.getElementById('traza-chip').classList.remove('hidden');
}
function soltarAvion(){
  document.getElementById('hist-modal').classList.add('hidden');
  confirmarBorrado();
  // Soltar el seguimiento y que no vuelva solo a los 5 s (como apagarlo con el botón)
  unfollow(); autoRecentrar=false;
}
window.verTraza=function(id){
  const f=histPorId.get(id);
  fetch('/api/history/'+id+'/traza').then(r=>{ if(!r.ok) throw 0; return r.json(); }).then(d=>{
    if(!d || !d.tramos || !d.tramos.length) throw 0;
    trazaDesdeTodos=!!todosVista;
    ocultarTodos();
    capaTraza();
    const {fc,tr}=featuresTraza(d.tramos,f);
    map.getSource('hist-traza').setData(fc);
    trazaVista={id, f, tr};
    soltarAvion();
    encuadrarTraza();
    mostrarChip('<b>'+(f?rutaTxt(f):'Vuelo')+'</b>'
      +(f?'<span>'+fmtFecha(f.start_time)+' · '+nf(km(f.distance_nm))+' km · ver datos</span>':''));
  }).catch(()=>showToast('Este vuelo no tiene la traza guardada'));
};

// ---- Todos los vuelos en el mapa ----
// Una línea por vuelo (con traza: su recorrido; los viejos sin traza, recta y punteada de
// salida a llegada) y un punto por aeropuerto visitado. Tocar una línea abre ese vuelo.
function capaTodos(){
  if(map.getSource('hist-todos')) return;
  map.addSource('hist-todos',{type:'geojson',data:{type:'FeatureCollection',features:[]}});
  const antes=map.getLayer('flown')?'flown':undefined;
  const linea=['==',['geometry-type'],'LineString'];
  map.addLayer({id:'hist-todos-borde',type:'line',source:'hist-todos',filter:['all',linea,['!',['get','aprox']]],
    layout:{'line-cap':'round','line-join':'round'},paint:{'line-color':'rgba(10,12,20,0.6)','line-width':5}},antes);
  map.addLayer({id:'hist-todos-linea',type:'line',source:'hist-todos',filter:['all',linea,['!',['get','aprox']]],
    layout:{'line-cap':'round','line-join':'round'},paint:{'line-color':'#fbbf24','line-width':2.6}},antes);
  map.addLayer({id:'hist-todos-aprox',type:'line',source:'hist-todos',filter:['all',linea,['get','aprox']],
    paint:{'line-color':'rgba(253,230,138,0.75)','line-width':2,'line-dasharray':[2,2]}},antes);
  // Invisible y ancha: con el dedo, una línea de 2,6 px es imposible de acertar
  map.addLayer({id:'hist-todos-toque',type:'line',source:'hist-todos',filter:linea,
    paint:{'line-color':'#000','line-width':22,'line-opacity':0.01}},antes);
  map.addLayer({id:'hist-todos-apto',type:'circle',source:'hist-todos',filter:['==',['geometry-type'],'Point'],
    paint:{'circle-radius':['interpolate',['linear'],['get','n'],1,4,10,8],'circle-color':'#fff',
      'circle-stroke-color':'#b45309','circle-stroke-width':2}});
  map.addLayer({id:'hist-todos-lbl',type:'symbol',source:'hist-todos',filter:['==',['geometry-type'],'Point'],
    layout:{'text-field':['get','icao'],'text-font':FUENTE_NEGRITA,'text-size':12,'text-anchor':'top','text-offset':[0,0.8]},
    paint:{'text-color':'#fff','text-halo-color':'rgba(10,10,20,0.92)','text-halo-width':2.2}});
  map.on('click','hist-todos-toque',e=>{
    if(!todosVista || addWpMode || !e.features || !e.features.length) return;
    const id=e.features[0].properties.id, f=histPorId.get(id);
    if(f && f.traza) verTraza(id);
    else if(f) mostrarResumen(f, fmtFecha(f.start_time));
  });
}
function ocultarTodos(){
  todosVista=null;
  const src=map.getSource('hist-todos'); if(src) src.setData({type:'FeatureCollection',features:[]});
}
function verTodos(){
  fetch('/api/history/mapa').then(r=>r.json()).then(d=>{
    if(!d || !d.vuelos || !d.vuelos.length){ showToast('Todavía no hay vuelos para dibujar'); return; }
    ocultarTraza();
    capaTodos();
    const fc={type:'FeatureCollection',features:[]}, b=new mapboxgl.LngLatBounds();
    d.vuelos.forEach(v=>desenrollar(v.tramos).forEach(t=>{
      if(t.length<2) return;
      t.forEach(p=>b.extend([p[0],p[1]]));
      fc.features.push({type:'Feature',properties:{id:v.id,aprox:!!v.aprox},
        geometry:{type:'LineString',coordinates:t.map(p=>[p[0],p[1]])}});
    }));
    d.aeropuertos.forEach(a=>fc.features.push({type:'Feature',properties:{icao:a.icao,n:a.n},
      geometry:{type:'Point',coordinates:[a.lon,a.lat]}}));
    map.getSource('hist-todos').setData(fc);
    todosVista={d,b};
    soltarAvion();
    encuadrarTodos();
    const n=d.vuelos.length;
    mostrarChip('<b>Todos tus vuelos</b><span>'+n+(n===1?' vuelo':' vuelos')+' · '+d.aeropuertos.length+' aeropuertos</span>');
  }).catch(()=>showToast('No pude leer el historial'));
}
// Con vuelos por medio mundo, fitBounds dejaba el globo mirando al Polo Norte (el centro
// de una caja de -160° a 120° de longitud). Si la caja es así de grande, se centra el globo
// en el aeropuerto más visitado (tu casa) y se muestra entero.
function encuadrarTodos(){
  if(!todosVista) return;
  const b=todosVista.b, ancho=b.getEast()-b.getWest(), alto=b.getNorth()-b.getSouth();
  if(ancho<150 && alto<90){ encuadrar(b); return; }
  const casa=todosVista.d.aeropuertos.reduce((a,x)=>(!a||x.n>a.n)?x:a,null);
  map.easeTo({center:casa?[casa.lon,casa.lat]:b.getCenter(), zoom:1.6, bearing:0, pitch:0, duration:900});
}
function ocultarTraza(){
  trazaVista=null;
  const src=map.getSource('hist-traza'); if(src) src.setData({type:'FeatureCollection',features:[]});
}
function cerrarTraza(){
  // Un vuelo abierto desde el mapa de todos: la ✕ vuelve a todos, no al avión
  if(trazaVista && trazaDesdeTodos){ trazaDesdeTodos=false; verTodos(); return; }
  ocultarTraza(); ocultarTodos();
  document.getElementById('traza-chip').classList.add('hidden');
  autoRecentrar=true; follow();
  if(meMarker){ const g=meMarker.getLngLat(); map.easeTo({center:centroSeguir(g.lng,g.lat),duration:900}); }
}
document.getElementById('traza-cerrar').onclick=e=>{ e.stopPropagation(); cerrarTraza(); };
// Tocar el aviso: con un vuelo, sus datos (combustible, tiempo, aterrizaje); con todos,
// volver a encuadrarlos
document.getElementById('traza-txt').onclick=()=>{
  if(trazaVista && trazaVista.f) mostrarResumen(trazaVista.f, fmtFecha(trazaVista.f.start_time));
  else if(todosVista) encuadrarTodos();
};

// Mantener pulsada una fila ~0,6 s la "arma": aparece Borrar. El toque que sigue a la
// pulsación no abre el vuelo; tocar otra fila (o la misma) desarma.
let histLpTimer=null, histLpHecho=false;
(function(){
  const body=document.getElementById('hist-body');
  const desarmar=()=>body.querySelectorAll('.hist-item.armado').forEach(x=>x.classList.remove('armado'));
  const empezar=e=>{
    const item=e.target.closest && e.target.closest('[data-hist-id]'); if(!item || e.target.closest('[data-hist-del]')) return;
    clearTimeout(histLpTimer); histLpHecho=false;
    histLpTimer=setTimeout(()=>{ desarmar(); item.classList.add('armado'); histLpHecho=true; }, 600);
  };
  const cortar=()=>{ clearTimeout(histLpTimer); histLpTimer=null; };
  body.addEventListener('touchstart',empezar,{passive:true}); body.addEventListener('mousedown',empezar);
  ['touchend','touchmove','touchcancel','mouseup','mouseleave'].forEach(ev=>body.addEventListener(ev,cortar,{passive:true}));
  body.addEventListener('contextmenu',e=>{ if(e.target.closest && e.target.closest('[data-hist-id]')) e.preventDefault(); });
  body.addEventListener('click',e=>{
    const delBtn=e.target.closest && e.target.closest('[data-hist-del]');
    if(delBtn){ e.stopPropagation(); delHist(Number(delBtn.dataset.histDel)); return; }
    if(histLpHecho){ histLpHecho=false; return; }          // el click que cierra la pulsación larga
    const item=e.target.closest && e.target.closest('[data-hist-id]');
    if(body.querySelector('.hist-item.armado')){ desarmar(); return; }
    if(item) abrirVuelo(Number(item.dataset.histId));
  });
})();
document.querySelectorAll('#hist-modal .hist-tab').forEach(b=>b.addEventListener('click',()=>{ histPestana=b.dataset.tab; pintarHist(); }));
document.getElementById('hist-todos').onclick=verTodos;
document.getElementById('btn-hist').onclick=()=>{
  document.getElementById('hist-modal').classList.remove('hidden'); loadHist();
};
function cerrarHist(){ confirmarBorrado(); document.getElementById('hist-modal').classList.add('hidden'); }
document.getElementById('hist-close').onclick=cerrarHist;
document.getElementById('hist-modal').addEventListener('click',e=>{ if(e.target.id==='hist-modal') cerrarHist(); });
// Cierre accesible por teclado (Enter/Space en controles ✕ y Escape para modales del mapa)
['gp-close','sp-close','opts-close','hist-close','rs-close','st-close'].forEach(id=>{
  const el=document.getElementById(id);
  if(el) el.addEventListener('keydown',e=>{ if(e.key==='Enter'||e.key===' '){ e.preventDefault(); el.click(); } });
});
document.addEventListener('keydown',e=>{
  if(e.key!=='Escape') return;
  const cerrarPorId=[
    ['crucero-modal', ()=>document.getElementById('crucero-modal').classList.add('hidden')],
    ['time-modal', ()=>document.getElementById('time-modal').classList.add('hidden')],
    ['tabla-modal', ()=>{ if(typeof cerrarTablaDescenso==='function') cerrarTablaDescenso(); else document.getElementById('tabla-modal').classList.add('hidden'); }],
    ['status-modal', ()=>document.getElementById('status-modal').classList.add('hidden')],
    ['resumen-modal', ()=>document.getElementById('resumen-modal').classList.add('hidden')],
    ['hist-modal', cerrarHist],
    ['opts-modal', ()=>{ if(typeof cerrarOpciones==='function') cerrarOpciones(); else document.getElementById('opts-modal').classList.add('hidden'); }],
    ['search-panel', closeSearch],
  ];
  for(const [id, fn] of cerrarPorId){
    const el=document.getElementById(id);
    if(el && !el.classList.contains('hidden')){ fn(); return; }
  }
});

// ---- Wake Lock: mantener la pantalla encendida durante el vuelo ----
let wakeLock=null;
async function reqWakeLock(){ try{ if('wakeLock' in navigator){ wakeLock=await navigator.wakeLock.request('screen'); } }catch(e){} }
reqWakeLock();
document.addEventListener('visibilitychange',()=>{ if(document.visibilityState==='visible') reqWakeLock(); });

function showWaiting(show, connected, paused){
  const pill = document.getElementById('sim-estado-pill');
  if (pill) {
    const txt = !show
      ? (paused ? 'Pausa en simulador' : 'En vuelo')
      : (connected ? 'En menú / Permanencia' : 'Sin enlace SimConnect');
    if (pill.textContent !== txt) pill.textContent = txt;      // llega 4 veces por segundo
    pill.classList.toggle('en-vuelo', !show && !paused);
    pill.classList.toggle('en-pausa', !show && !!paused);
  }
  if (typeof bentoActualizarEstado === 'function') {
    bentoActualizarEstado(show, connected, paused);
  }
}
// La ruta volada (hasta 6000 puntos) viaja aparte del estado liviano — de a ~1 vez por
// segundo, sea por WS (mensaje {type:'route'}) o por HTTP (/api/route) — es la única parte
// que de verdad la necesita. `lastRoute` guarda la última copia conocida para que el resto
// del código (findOriginAirport/updateProgress en flight-progress.js, que leen
// lastState.route) siga funcionando igual, con un desfasaje de a lo sumo ~1s, imperceptible.
let lastRoute=[];

// Procesa un estado nuevo, venga de donde venga (WS push o fetch de respaldo). Separado de
// poll() para que ambos caminos compartan exactamente la misma lógica de dibujado.
function handleState(s){
  lastState=s;
  lastState.route=lastRoute;
  const dbg=document.getElementById('debug-badge'); if(dbg) dbg.classList.toggle('hidden', !s.debug);
  if (s && s.despacho_rev != null && typeof dspSincronizarRev === 'function') {
    dspSincronizarRev(s.despacho_rev);
  }
  // "null island" (lat 0, lon 0) = estás en el menú del sim, no en un vuelo real
  const nullIsland = (s.lat!=null && Math.abs(s.lat)<0.5 && Math.abs(s.lon)<0.5);
  const ready = s.connected && s.lat!=null && s.lon!=null && !nullIsland;
  showWaiting(!ready, s.connected, !!s.pausado);
  if(!ready) return;        // no dibujamos el avión hasta tener una posición real
  try{
    updatePlane(s);         // RÁPIDO (~10 Hz): solo alimenta el buffer de interpolación (barato)
    // PESADO (~1 Hz): panel, ruta, aeropuertos, gráfico. Así 10 lecturas/s NO ahogan el hilo principal.
    if(performance.now()-lastUi>900){
      lastUi=performance.now();
      updatePanel(s);
      updatePlaneIcon(s);   // cambia el ícono si el tipo de avión cambió
      updateFPlan(s);       // plan de vuelo del sim (línea magenta)
      if(!document.getElementById('status-modal').classList.contains('hidden')) renderStatus(s);
      sampleGraph(s);
      pedirRuta();
      maybeFetchNav(s.lat,s.lon);
      maybeFetchDestNav();          // aeropuertos y VOR alrededor del destino
      if(routeTarget) drawRoute();
      if(cur && (flags.apt||flags.vor)){ updateCircle(cur);
        if(!lastAptCenter || haversineNM(cur.lat,cur.lng,lastAptCenter.lat,lastAptCenter.lng)>5) renderNav(cur); }
      avisarGuardado(s);
    }
  }catch(e){ console.error('render:', e); }   // un hipo de dibujado no debe marcar "desconectado"
}
// Solo los puntos nuevos (ver api_route en app.py) y nunca dos pedidos a la vez: la ruta
// entera cada segundo apilaba pedidos y dejaba los botones sin conexión libre.
let rutaEnCurso = false;
function pedirRuta(){
  if(rutaEnCurso) return;
  rutaEnCurso = true;
  const ult = lastRoute.length ? lastRoute[lastRoute.length-1] : null;
  const url = ult ? '/api/route?n='+lastRoute.length+'&lat='+ult[0]+'&lon='+ult[1] : '/api/route';
  fetch(url).then(r=>r.json()).then(d=>{
    const nuevos = d.route||[];
    if(d.desde>0 && d.desde===lastRoute.length){
      if(nuevos.length) handleRoute(lastRoute.concat(nuevos));   // sin puntos nuevos no se redibuja
    } else handleRoute(nuevos);
  }).catch(()=>{}).finally(()=>{ rutaEnCurso = false; });
}
function handleRoute(r){
  lastRoute=r||[];
  if(lastState) lastState.route=lastRoute;
  updateRoute(rastroVisible());
}
// La línea del vuelo que ya se guardó sigue en el mapa para mirarla, pero «Eliminar ruta» solo quitaba la planeada: la línea
// se quedaba y parecía que el botón no servía (2026-12-31). Se esconde en la página; el vuelo sigue en el historial.
// `rastroQuitado`: hasta qué punto se escondió. Otro vuelo empieza con otro rastro y se ve normal.
let rastroQuitado=null; try{ rastroQuitado=JSON.parse(localStorage.getItem('rastro.quitado')||'null'); }catch(e){}
function rastroVisible(){
  const q=rastroQuitado, p=lastRoute[0];
  if(!q || !p) return lastRoute;
  if(lastRoute.length<q.n || p[0]!==q.lat || p[1]!==q.lon){ rastroQuitado=null; try{ localStorage.removeItem('rastro.quitado'); }catch(e){} return lastRoute; }
  return lastRoute.slice(q.n-1);
}
function rastroViejo(){ const s=lastState; return !!(s && s.on_ground && s.rastro_guardado && rastroVisible().length>1); }
function ocultarRastro(){
  if(!rastroViejo()) return;
  rastroQuitado={n:lastRoute.length, lat:lastRoute[0][0], lon:lastRoute[0][1]};
  try{ localStorage.setItem('rastro.quitado',JSON.stringify(rastroQuitado)); }catch(e){}
  updateRoute(rastroVisible());
}

// ---- Transporte: polling HTTP ----
// Se probó reemplazar esto por WebSocket (push desde el server) y en la práctica salió
// PEOR: el servidor de desarrollo de Flask manda-y-duerme de forma secuencial, así que
// cualquier bache de la red atrasaba directamente el siguiente envío — algo que el
// polling no sufre, porque cada fetch sale independiente de los demás. Confirmado en
// el iPad real: se sintió más brusco y más espaciado. Se revirtió a propósito.
let pollEnCurso = false;
function poll(){
  if(pollEnCurso) return;
  pollEnCurso = true;
  fetch('/api/state').then(r=>r.json()).then(handleState)
    .catch(()=>{ showWaiting(true,false); })    // solo si falla la consulta al backend
    .finally(()=>{ pollEnCurso = false; });
}
function startTelemetry(){
  poll();
  setInterval(poll,250);   // 4 Hz (igual que SimConnect; sin apilar requests en Wi-Fi)
}

// ---- Aterrizaje y fin del vuelo ----
// Qué tal estuvo el toque, en ft/min (negativo = bajando). Los cortes son los habituales
// entre simmers: menos de 60 es "mantequilla", más de 600 ya es para revisar el tren.
function calificarAterrizaje(fpm){
  const v=Math.abs(fpm);
  if(v<60)  return {txt:'muy suave', color:'#4ade80'};
  if(v<240) return {txt:'suave', color:'#4ade80'};
  if(v<400) return {txt:'firme', color:'#fbbf24'};
  if(v<600) return {txt:'duro', color:'#fb923c'};
  return {txt:'muy duro', color:'#ef4444'};
}
// El backend marca cada toque de pista en `aterrizaje` (ver _registrar_aterrizaje): se
// avisa al toque, sin esperar a que el vuelo se cierre.
let ultimoToquePista=null;
function avisarAterrizaje(s){
  const a=s && s.aterrizaje;
  if(!a || a.fpm==null || a.t===ultimoToquePista) return;    // el régimen llega un momento después del toque
  const primera=ultimoToquePista===null && (Date.now()/1000 - a.t) > 20;   // viejo: al abrir la app
  ultimoToquePista=a.t;
  if(primera) return;
  const c=calificarAterrizaje(a.fpm);
  showToast('Aterrizaje: '+nf(a.fpm)+' ft/min · '+c.txt);
}

// El backend cierra el vuelo solo al aterrizar y quedar quieto. Cuando eso pasa manda
// un timestamp nuevo en `guardado_en`: se muestra el resumen una sola vez.
let ultimoGuardado=null;
function avisarGuardado(s){
  avisarAterrizaje(s);
  const t=s && s.guardado_en;
  if(!t){ ultimoGuardado=null; return; }
  if(t===ultimoGuardado) return;
  const primera=ultimoGuardado===null && (Date.now()/1000 - t) > 120;      // ya estaba guardado al abrir
  ultimoGuardado=t;
  if(primera) return;
  // ¿Ganó un sello? ¿Dejó el avión con reporte? (pasaporte.js, avion.js) Uno después del otro:
  // los dos salen en el mismo globito
  if(typeof pasRevisar==='function') pasRevisar().then(()=>setTimeout(avionRevisar, pasNuevo ? 8500 : 0));
  fetch('/api/history').then(r=>r.json()).then(list=>{
    const f=(list||[]).reduce((a,b)=>(!a||b.id>a.id)?b:a, null);
    // Un vuelo del modo aerolínea ya tiene su reseña en la Llegada del panel: el resumen
    // encima taparía eso y repetiría lo mismo.
    if(f && f.despacho) return;
    if(f) mostrarResumen(f); else showToast('Vuelo guardado en el historial ✓');
  }).catch(()=>showToast('Vuelo guardado en el historial ✓'));
}
// `titulo`: desde el historial va la fecha del vuelo; al aterrizar, "Vuelo terminado"
function mostrarResumen(f, titulo){
  const min = f.flight_min || ((f.start_time&&f.end_time)?(f.end_time-f.start_time)/60:0);
  const celdas=[
    ['Distancia', nf(km(f.distance_nm))+' km', Math.round(f.distance_nm||0)+' NM'],
    // Debajo, lo que duró en la vida real (con sim rate x4 es mucho menos)
    ['Tiempo de vuelo', fmtHm(min), (f.takeoff_real&&f.end_time)?('real '+fmtHm((f.end_time-f.takeoff_real)/60)):'reloj del simulador'],
    ['Altura máxima', f.max_alt_ft?fmtFL(f.max_alt_ft):'--', f.max_alt_ft?nf(Math.round(f.max_alt_ft))+' ft':''],
    ['Combustible usado', f.fuel_used_gal!=null?nf(Math.round(f.fuel_used_gal))+' gal':'--',
      f.fuel_used_gal!=null?nf(Math.round(f.fuel_used_gal*3.78541))+' L':'sin dato'],
  ];
  let html='<div class="rs-ruta">'+(f.from_icao||'----')+'<i>→</i>'+(f.to_icao||'----')+'</div>'
    +'<div class="rs-nombres">'+(f.from_name||'')+(f.to_name?' → '+f.to_name:'')
    +(f.avion?'<br>'+f.avion:'')+'</div>';
  // El aterrizaje arriba y grande: es lo primero que uno quiere saber al parar
  if(f.landing_fpm!=null){
    const c=calificarAterrizaje(f.landing_fpm);
    html+='<div class="rs-toque" style="--rs-c:'+c.color+'"><div><span>Aterrizaje</span><small>'+c.txt+'</small></div>'
      +'<b>'+nf(Math.abs(Math.round(f.landing_fpm)))+'<i>ft/min</i></b></div>';
  }
  html+='<div class="rs-grid">';
  celdas.forEach(c=>{ html+='<div><span>'+c[0]+'</span><b>'+c[1]+'</b><small>'+c[2]+'</small></div>'; });
  html+='</div><div class="rs-acc">'
    +(f.traza&&f.id!=null?'<button class="vb vb-prim" data-rs="traza">Ver la traza en el mapa</button>':'')
    +'<button class="vb" data-rs="hist">Historial</button></div>';
  const body=document.getElementById('rs-body');
  body.innerHTML=html;
  body.querySelectorAll('[data-rs]').forEach(b=>b.addEventListener('click',()=>{
    document.getElementById('resumen-modal').classList.add('hidden');
    if(b.dataset.rs==='traza') verTraza(f.id);
    else document.getElementById('btn-hist').click();
  }));
  document.getElementById('rs-titulo').textContent=titulo||'Vuelo terminado';
  document.getElementById('resumen-modal').classList.remove('hidden');
}
document.getElementById('rs-close').onclick=()=>document.getElementById('resumen-modal').classList.add('hidden');
document.getElementById('resumen-modal').addEventListener('click',e=>{ if(e.target.id==='resumen-modal') e.currentTarget.classList.add('hidden'); });


// ---- Dock de abajo: estante (•••) y su alto ----
(function(){
  const pila=document.getElementById('dock-pila'), dock=document.getElementById('dock');
  const est=document.getElementById('dock-estante'), mas=document.getElementById('dk-mas');
  if(!pila||!dock||!est||!mas) return;
  // Antes los paneles de datos y de progreso se movían y giraban: lo guardado ya no sirve
  try{ ['movible.left-stack','movible.progress-panel','movible.bottom-center'].forEach(k=>localStorage.removeItem(k)); }catch(e){}
  // El estante se recuerda abierto o cerrado. La primera vez arranca abierto (como en el
  // diseño), así se ve que existe.
  // Con el mapa angosto (pantalla partida) es al revés: cerrado, porque abierto tapaba más mapa
  // del que dejaba ver. Cada forma recuerda lo suyo.
  const angosto=()=>{ const c=panelCaja(); return c.width<=700 && c.height>500; };
  const leerAbierto=a=>{ try{ return a ? localStorage.getItem('dock.estante.angosto')==='1' : localStorage.getItem('dock.estante')!=='0'; }catch(e){ return !a; } };
  let forma=angosto(), abierto=leerAbierto(forma);
  function pintar(){ est.classList.toggle('hidden',!abierto); mas.classList.toggle('on',abierto); }
  mas.addEventListener('click',()=>{
    abierto=!abierto; pintar();
    try{ localStorage.setItem(forma?'dock.estante.angosto':'dock.estante',abierto?'1':'0'); }catch(e){}
  });
  pintar();
  window.addEventListener('resize',()=>{ if(angosto()===forma) return; forma=!forma; abierto=leerAbierto(forma); pintar(); });
  // La barra de arriba, angosta, deja a la vista lo de siempre; el resto sale con ⋯ y se guarda al escoger
  const barra=document.getElementById('toolbar'), bm=document.getElementById('btn-barra-mas');
  if(barra&&bm){
    const ver=si=>{ barra.classList.toggle('abierta',si); bm.setAttribute('aria-expanded',si); };
    bm.addEventListener('click',()=>ver(!barra.classList.contains('abierta')));
    barra.querySelectorAll('.barra-extra,#btn-ajustes').forEach(b=>b.addEventListener('click',()=>ver(false)));
  }
  // La brújula, la "P", el zoom y el chip de la ruta se apoyan encima del dock (main.css).
  // Y cada vez que cambia de alto (ruta, estante, gráfico) el avión se recentra en lo que
  // queda de mapa.
  const raiz=document.documentElement;
  let tC=null;
  function medir(){
    raiz.style.setProperty('--dock-alto', dock.offsetHeight+'px');
    raiz.style.setProperty('--pila-alto', pila.offsetHeight+'px');
    clearTimeout(tC); tC=setTimeout(()=>{ try{ revisarCentrado(); }catch(e){} }, 150);
  }
  try{ const ro=new ResizeObserver(medir); ro.observe(pila); ro.observe(dock); }
  catch(e){ window.addEventListener('resize',medir); }
  medir();
})();

// ---- Barra de arriba movible ----
// Se arrastra desde su tirador, tocarlo la gira (horizontal / vertical) y mantenerlo
// pulsado la devuelve arriba al centro. Todo se recuerda entre sesiones. En celular no
// aplica: ahí va fija (main.css).
// Los paneles de datos y de progreso también se movían y giraban; desde el dock
// (2026-11-21) son solo horizontales y fijos abajo, así que quedó solo la barra.
// Se usan pointer events (mouse y dedo con el mismo código; Safari de iPad los tiene).
(function(){
  const PANELES=[
    { id:'toolbar',        asa:'#btn-asa-barra', giro:null,                 def:'h', nombre:'Barra', tocarGira:true },
  ];
  const clave=c=>'movible.'+c.id;
  function leer(c){ try{ return JSON.parse(localStorage.getItem(clave(c)))||{}; }catch(e){ return {}; } }
  function escribir(c,d){ try{ localStorage.setItem(clave(c),JSON.stringify(d)); }catch(e){} }

  // Lo saca de su lugar y lo deja en x,y de pantalla
  function soltar(c, el){ el.classList.add('movido'); }
  function ubicar(c, el, x, y){
    const r=el.getBoundingClientRect(), p=panelCaja();
    x-=p.left; y-=p.top;                           // de la pantalla a su panel
    if(r.width){                                   // oculto no se puede medir: se deja tal cual
      x=Math.max(4, Math.min(p.width-r.width-4, x));
      y=Math.max(4, Math.min(p.height-Math.min(r.height,120)-4, y));
    }
    el.style.left=Math.round(x)+'px'; el.style.top=Math.round(y)+'px';
  }
  // Se recuerda el centro y no el borde izquierdo: al quitarle el botón de Capas la barra se
  // achicó y quedó corrida (2026-12-22). Cerca del medio de la pantalla, se pega al medio.
  // Y se guarda como parte del ancho (`fx`), no en píxeles: en una ventana más grande quedaba a un lado (2026-12-24)
  const IMAN=40;
  function ubicarCentro(c, el, cx, y){
    const p=panelCaja(), medio=p.left+p.width/2;
    if(el.dataset.orient==='h' && Math.abs(cx-medio)<IMAN) cx=medio;
    ubicar(c, el, cx-el.getBoundingClientRect().width/2, y);
  }
  function recordar(c, el, d){
    const r=el.getBoundingClientRect(), p=panelCaja();
    delete d.x; delete d.cx; d.fx=(r.left+r.width/2-p.left)/p.width; d.y=r.top-p.top; escribir(c,d);
  }
  // Vuelve a su lugar de siempre
  function limpiar(c, el){
    el.classList.remove('movido');
    el.style.left=''; el.style.top='';
  }
  function orientar(c, el, o){ el.dataset.orient=o; }
  function aplicar(c){
    const el=document.getElementById(c.id); if(!el) return;
    if(pantallaChica()){ limpiar(c,el); el.dataset.orient=c.def; return; }
    const d=leer(c);
    orientar(c, el, d.o||c.def);
    // Las guardadas en píxeles no dicen de qué ancho eran: acostada, vuelve al centro
    if(d.fx==null && (d.cx!=null || d.x!=null)){ delete d.cx; delete d.x; delete d.y; escribir(c,d); }
    if(d.fx!=null && d.y!=null){
      soltar(c,el);
      requestAnimationFrame(()=>{ const p=panelCaja(); ubicarCentro(c,el,p.left+d.fx*p.width,p.top+d.y); });
    }
    else limpiar(c,el);
  }
  function girar(c){
    const el=document.getElementById(c.id), d=leer(c);
    d.o=(el.dataset.orient==='h')?'v':'h';
    orientar(c, el, d.o); escribir(c,d);
    if(el.classList.contains('movido')){ const r=el.getBoundingClientRect(); requestAnimationFrame(()=>{ ubicar(c,el,r.left,r.top); recordar(c,el,d); }); }
    showToast(c.nombre+': '+(d.o==='h'?'horizontal':'vertical'));
  }
  function resetear(c){
    const el=document.getElementById(c.id);
    try{ localStorage.removeItem(clave(c)); }catch(e){}
    limpiar(c,el); orientar(c, el, c.def);
    try{ revisarCentrado(); }catch(e){}
    showToast(c.nombre+' en su lugar');
  }

  PANELES.forEach(c=>{
    const el=document.getElementById(c.id), asa=document.querySelector(c.asa);
    if(!el || !asa) return;
    asa.style.touchAction='none';
    let p=null;                                     // arrastre en curso
    asa.addEventListener('pointerdown',e=>{
      if(pantallaChica() || e.button>0) return;
      p={x0:e.clientX, y0:e.clientY, movio:false, id:e.pointerId};
      p.t=setTimeout(()=>{ if(p && !p.movio){ asa.classList.remove('agarrado'); p=null; resetear(c); } }, 700);
      asa.classList.add('agarrado');
      try{ asa.setPointerCapture(e.pointerId); }catch(err){}
      e.preventDefault();
    });
    asa.addEventListener('pointermove',e=>{
      if(!p || e.pointerId!==p.id) return;
      if(!p.movio){
        if(Math.hypot(e.clientX-p.x0, e.clientY-p.y0)<6) return;   // umbral: toque vs arrastre
        p.movio=true; clearTimeout(p.t);
        const r=el.getBoundingClientRect();
        p.dx=p.x0-r.left; p.dy=p.y0-r.top;
        soltar(c,el); ubicar(c,el,r.left,r.top);
      }
      ubicar(c, el, e.clientX-p.dx, e.clientY-p.dy);
    });
    const fin=e=>{
      if(!p || (e && e.pointerId!==p.id)) return;
      clearTimeout(p.t); asa.classList.remove('agarrado');
      const movio=p.movio; p=null;
      if(movio){
        const r=el.getBoundingClientRect();
        ubicarCentro(c, el, r.left+r.width/2, r.top);
        recordar(c, el, leer(c));
        try{ revisarCentrado(); }catch(err){}
      } else if(c.tocarGira) girar(c);
    };
    asa.addEventListener('pointerup',fin);
    asa.addEventListener('pointercancel',fin);
    // El tirador de la barra es un botón: que su click no haga nada más
    if(c.tocarGira) asa.addEventListener('click',e=>e.preventDefault());
    const g=c.giro && document.querySelector(c.giro);
    if(g) g.addEventListener('click',e=>{ e.stopPropagation(); if(!pantallaChica()) girar(c); });
    aplicar(c);
  });

  // Al rotar el iPad o cambiar el tamaño: que nada quede fuera de la pantalla, y al pasar a
  // celular (o volver) se aplica o se quita todo.
  let tRes=null;
  window.addEventListener('resize',()=>{ clearTimeout(tRes); tRes=setTimeout(()=>PANELES.forEach(aplicar),200); });
  try{ MQ_CHICA.addEventListener('change',()=>PANELES.forEach(aplicar)); }catch(e){}
})();
