/* flightplan.js — Plan de vuelo: menu al mantener pulsado, plan de MSFS, generador por VOR, sim rate.

   Extraido tal cual del unico bloque <script> que vivia dentro de templates/index.html.
   Se carga como <script src> clasico (NO type=module): todos estos archivos comparten el
   mismo scope global y DEPENDEN de cargarse en el orden en que aparecen en el HTML, que es
   el mismo orden en que este codigo estaba escrito. No reordenar. */

// ---- Mantener pulsado en el mapa => menú para trazar ruta a ese punto ----
const LONG_PRESS_MS=800;
let lpTimer=null, lpMarker=null;
function cancelLongPress(){ if(lpTimer){ clearTimeout(lpTimer); lpTimer=null; } }
function closePointMenu(){ if(lpMarker){ lpMarker.remove(); lpMarker=null; } }
function showPointMenu(lngLat){
  closePointMenu();
  const el=document.createElement('div'); el.className='lp-menu glass';
  // Solo Teletransportarme (pedido del usuario, 2026-12-02). Se sacaron:
  //  - "Ir hacia aquí" y "＋ Punto": eran lo mismo que Añadir puntos del engranaje;
  //  - "Torre aquí": giraba el MAPA hacia el avión, y lo que tendría sentido es mover la
  //    cámara del SIM. Eso no hay forma confiable de hacerlo: CameraSetRelative6DOF está
  //    obsoleta y deja la cámara trabada (el experimento camera_jump_to se borró de app.py).
  // Tarjetita con dónde tocaste y a cuánto/qué rumbo queda del avión (2026-12-21): sirve
  // también para medir sin trazar ruta.
  el.classList.add('lp-card');
  el.innerHTML='<div class="ap-t">Punto tocado</div><div class="lp-coord">'+fmtCoord(lngLat.lat,lngLat.lng)+'</div>'
    +htmlDesdeAvion(lngLat.lat,lngLat.lng)
    +'<button class="lp-btn lp-cam">Poner cámara aquí</button>'
    +'<div class="lp-acc"><button class="lp-btn lp-tp">✈ Teletransportarme</button><button class="lp-btn lp-x">✕</button></div>';
  el.querySelector('.lp-tp').onclick=()=>showTeleportForm(el, lngLat);
  // Tu vuelo visto desde ese punto, al lado de este mapa (suelo.js). Con una cámara ya puesta, la cambia de sitio
  if(typeof suelo!=='undefined' && suelo) el.querySelector('.lp-cam').textContent='Mover la cámara aquí';
  el.querySelector('.lp-cam').onclick=()=>{ closePointMenu(); sueloAbrir(lngLat.lat,lngLat.lng); };
  el.querySelector('.lp-x').onclick=closePointMenu;
  lpMarker=new mapboxgl.Marker({element:el, anchor:'bottom', offset:[0,-12]}).setLngLat(lngLat).addTo(map);
}
// Cámara de torre en el mapa: centro FIJO en el punto tocado (a lo sumo 5 km del avión) y
// el mapa rota solo para seguir mirando hacia el avión (ver planeFrame en telemetry.js).
const TOWER2D_MAX_M=5000;
function placeTower2D(lat,lng){
  if(!cur) return;
  let tLat=lat, tLng=lng;
  const distM=haversineNM(cur.lat,cur.lng,lat,lng)*1852;
  if(distM>TOWER2D_MAX_M){
    const brg=bearingTo(cur.lat,cur.lng,lat,lng);
    const p=dest(cur.lat,cur.lng,brg,TOWER2D_MAX_M);   // [lng,lat]
    tLng=p[0]; tLat=p[1];
  }
  unfollow();
  towerMode2D=true;
  towerPoint2D=[tLng,tLat];
  map.easeTo({center:towerPoint2D, zoom:14, duration:400});
}
// Pide altitud y rumbo antes de teletransportar a un punto cualquiera del mapa (no solo
// pistas de aeropuerto). Precarga los valores actuales del avión como punto de partida.
function showTeleportForm(el, lngLat){
  const curAlt = (lastState && lastState.alt!=null) ? Math.round(lastState.alt) : 5000;
  const curHdg = (lastState && lastState.heading!=null) ? Math.round(lastState.heading) : 0;
  el.innerHTML =
    '<div class="lp-form">'
    +'<label class="lp-lbl">Alt (ft)<input type="number" class="lp-input" id="lp-tp-alt" value="'+curAlt+'" step="100"></label>'
    +'<label class="lp-lbl">Rumbo (°)<input type="number" class="lp-input" id="lp-tp-hdg" value="'+curHdg+'" min="0" max="359" step="1"></label>'
    +'<button class="lp-btn lp-tp-go">Ir</button>'
    +'<button class="lp-btn lp-x">✕</button>'
    +'</div>';
  el.querySelector('.lp-tp-go').onclick=()=>{
    const alt=parseFloat(document.getElementById('lp-tp-alt').value);
    const hdg=parseFloat(document.getElementById('lp-tp-hdg').value);
    doTeleport(lngLat.lat, lngLat.lng, isNaN(alt)?null:alt, isNaN(hdg)?null:hdg, null, null, false, false);
    closePointMenu();
  };
  el.querySelector('.lp-x').onclick=closePointMenu;
}
function armLongPress(e){
  cancelLongPress();
  const at=e.lngLat;
  lpTimer=setTimeout(()=>{ lpTimer=null; showPointMenu(at); }, LONG_PRESS_MS);
}
map.on('mousedown', armLongPress);
map.on('touchstart', armLongPress);
// Solo cancelamos con acciones del usuario: el mapa se mueve solo al seguir al avión,
// así que NO podemos cancelar con 'move' o el menú nunca aparecería en vuelo.
map.on('mouseup', cancelLongPress);
map.on('touchend', cancelLongPress);
map.on('touchmove', cancelLongPress);
map.on('dragstart', cancelLongPress);
map.on('zoomstart', cancelLongPress);

// ---- Plan de vuelo armado en el mapa del mundo de MSFS (pre-partida) ----
// El backend lee CustomFlight.PLN. Si el juego trae un destino y vos todavía no
// pusiste una ruta propia, la app la adopta sola.
let msfsPlanKey=null, msfsPlanAuto=false;

// `manual` = lo pediste vos con el botón: entonces no se aplican los filtros de seguridad
// (querés ESE plan, aunque sea viejo) y se avisa si no hay nada que traer.
function checkMsfsPlan(manual){
  return fetch('/api/msfs_plan').then(r=>r.json()).then(p=>{
    if(!p.ok || p.dest_lat==null){
      if(manual) showToast('No encontré ningún plan de vuelo en MSFS');
      return false;
    }
    const key=p.departure+'>'+p.destination+'@'+p.mtime;
    if(!manual){
      if(key===msfsPlanKey) return false;             // este plan ya lo procesamos
      try{ if(localStorage.getItem('planMsfsNo')===key) return false; }catch(e){}   // lo quitaste: recargar no lo trae de vuelta
      if(routeTarget && !msfsPlanAuto) return false;  // pusiste la tuya a mano: no la pisamos

      // MSFS deja este archivo intacto si arrancás un vuelo sin ruta, así que puede ser
      // de una partida vieja. Automáticamente solo lo tomamos si es reciente Y estás
      // parado en su aeropuerto de salida. Si no, es un fantasma y lo ignoramos.
      //
      // Ojo con esta condición: antes decía `if(p.dep_lat!=null && cur)`, así que cuando
      // todavía no había posición del avión (`cur` null, que es justo lo que pasa al
      // abrir la app) la comprobación se salteaba entera y adoptaba planes viejos. Por
      // eso se había terminado desactivando toda esta función. Ahora, sin posición,
      // esperamos: ya volverá a intentar en el próximo ciclo.
      if(!cur) return false;
      if(p.age_h!=null && p.age_h>6) return false;
      if(p.dep_lat!=null && haversineNM(cur.lat, cur.lng, p.dep_lat, p.dep_lon) > 30) return false;
    }
    msfsPlanKey=key;
    routeWaypoints.forEach(w=>w.marker.remove()); routeWaypoints=[];
    routeTarget={lat:p.dest_lat, lon:p.dest_lon, icao:p.destination, pista:null};
    msfsPlanAuto=!manual;
    cruceroPlan=p.cruise_alt||null;     // altura de crucero del plan: base del T/C y T/D

    // El plan trae los puntos intermedios: los metemos como puntos de ruta propios.
    // El backend los devuelve en `waypoints`, con el nombre en `id`.
    let metidos=0;
    (p.waypoints||[]).forEach(function(f){
      if(f.lat==null || f.lon==null) return;
      if(f.id===p.departure || f.id===p.destination) return;   // los extremos ya están
      if(addNamedWp(f.lat, f.lon, f.id||'PUNTO', true)){
        metidos++;
        // La altura que trae el juego para ese punto: la usa el plan de vuelo (plan.js)
        const w=f.alt_ft && routeWaypoints.find(x=>x.lat===f.lat && x.lon===f.lon);
        if(w) w.alt=f.alt_ft;
      }
    });

    drawRoute();
    syncProgressButton();
    showToast('Plan de MSFS: '+p.departure+' → '+p.destination
      +(metidos?(' · '+metidos+' puntos'):' · sin puntos intermedios'));
    return true;
  }).catch(function(){
    if(manual) showToast('No pude leer el plan de MSFS');
    return false;
  });
}
// Se reintenta cada 20 s. Solo adopta el plan si estás parado en su aeropuerto de salida
// y el archivo es reciente (ver los filtros de arriba); si no, no toca nada.
setTimeout(()=>checkMsfsPlan(false),1500);
setInterval(()=>checkMsfsPlan(false),20000);

// Botón para traerlo a mano, sin esperar ni depender de los filtros de arriba
(function(){
  const b=document.getElementById('btn-msfsplan');
  if(!b) return;
  b.onclick=function(){
    b.classList.add('active');
    checkMsfsPlan(true).then(function(){ setTimeout(()=>b.classList.remove('active'),400); });
  };
})();

// ---- Plan de simBrief (server/simbrief.py) ----
// Los mismos puntos que se cargan en el FMC. Reemplaza la ruta del mapa; si algo falla, la deja igual.
let sbTrayendo=false;
function traerSimbrief(usuario){
  if(sbTrayendo) return Promise.resolve(false);
  if(!cur){ showToast('Entra primero al vuelo en el simulador y después trae la ruta'); return Promise.resolve(false); }
  sbTrayendo=true;
  const b=document.getElementById('sb-traer');
  if(b){ b.disabled=true; b.textContent='Trayendo…'; }
  return fetch('/api/simbrief',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({usuario:usuario||''})})
    .then(r=>r.json().catch(()=>null)).then(d=>{
      if(!d || !d.ok){ showToast((d && d.motivo) || 'Cierra y vuelve a abrir la app para usar simBrief'); return false; }
      const p=d.plan;
      aplicarRuta(p.destino, p.dest_lat, p.dest_lon, p.waypoints);
      cruceroPlan=p.crucero_ft||null;
      drawRoute();
      syncProgressButton();
      showToast('simBrief: '+p.origen+' → '+p.destino+' · '+p.waypoints.length+' puntos'
        +(p.crucero_ft?' · '+fmtFL(p.crucero_ft):'')+(p.airac?' · datos '+p.airac:''));
      return true;
    }).catch(()=>{ showToast('Sin conexión con el servidor'); return false; })
    .then(ok=>{ sbTrayendo=false; if(b){ b.disabled=false; b.textContent='Traer ruta'; } return ok; });
}
(function(){
  const f=document.getElementById('sb-form'), i=document.getElementById('sb-usuario');
  if(!f || !i) return;
  fetch('/api/simbrief').then(r=>r.ok?r.json():null).then(d=>{ if(d && d.usuario && !i.value) i.value=d.usuario; }).catch(()=>{});
  f.addEventListener('submit',e=>{ e.preventDefault(); i.blur(); traerSimbrief(i.value.trim()); });
})();

// Aviso de hora de llegada: aparece 10s al crear o modificar la ruta
let etaTimer=null;
function showToast(msg){
  const el=document.getElementById('eta-toast');
  document.getElementById('eta-text').textContent=msg;
  el.classList.remove('hidden');
  clearTimeout(etaTimer); etaTimer=setTimeout(()=>el.classList.add('hidden'),10000);
}

// Plan de vuelo del sim: dibuja el tramo activo y se va completando al secuenciar waypoints
let fplanPts=[];
function updateFPlan(s){
  const src=map.getSource('fplan'); if(!src) return;
  const fp=s.fplan;
  if(!fp || !fp.next){ ponerDatos(src,{type:'FeatureCollection',features:[]}); fplanPts=[]; return; }
  const key=fp.next[0].toFixed(4)+','+fp.next[1].toFixed(4);
  if(!fplanPts.length || fplanPts[fplanPts.length-1].k!==key) fplanPts.push({k:key,lat:fp.next[0],lon:fp.next[1]});
  if(fplanPts.length>60) fplanPts.shift();
  const coords=[];
  if(fp.prev) coords.push([fp.prev[1],fp.prev[0]]);
  fplanPts.forEach(p=>coords.push([p.lon,p.lat]));
  const feats=[];
  if(coords.length>1) feats.push({type:'Feature',geometry:{type:'LineString',coordinates:coords}});
  feats.push({type:'Feature',geometry:{type:'Point',coordinates:[fp.next[1],fp.next[0]]}});
  ponerDatos(src,{type:'FeatureCollection',features:feats});
}

// ---- Qué es cada punto ---- (pedido del usuario, 2027-01-01: eran todos la misma bolita)
// Los símbolos son los de las cartas: VOR, hexágono (en un cuadro si da distancia, con tres aletas el VORTAC); NDB, aro de
// puntos; intersección, triángulo; punto de GPS, estrella de cuatro puntas. El tipo lo dice la base del juego (/api/puntos).
const WP_CLASES={
  vor:{n:'VOR',c:'#22d3ee',d:'<path d="M8.500 4.500h11L25 14l-5.500 9.500h-11L3 14z"/><circle class="h" cx="14" cy="14" r="2.800"/>'},
  vordme:{n:'VOR/DME',c:'#22d3ee',d:'<path class="caja" d="M2 3h24v22H2z"/><path class="c" d="M9.500 6.200h9L23 14l-4.500 7.800h-9L5 14z"/><circle class="h" cx="14" cy="14" r="2.700"/>'},
  vortac:{n:'VORTAC',c:'#22d3ee',d:'<path d="M8.500 4.500h11L25 14l-5.500 9.500h-11L3 14z"/><path class="h" d="M10.500 20.500h7v4.500h-7zM3.600 10.800l3.900-2.250 3.500 6.060-3.900 2.250zM24.400 10.800l-3.900-2.250-3.500 6.060 3.900 2.250z"/>'},
  ndb:{n:'NDB',c:'#fb923c',d:'<circle class="aro" cx="14" cy="14" r="10.500"/><circle class="aro" cx="14" cy="14" r="6.800"/><circle cx="14" cy="14" r="3.400"/>'},
  fijo:{n:'Intersección',c:'#a78bfa',d:'<path d="M14 3.500l10.500 18.500h-21z"/>'},
  rnav:{n:'Punto GPS',c:'#34d399',d:'<path d="M14 1.500c1.300 7.200 4 9.900 11.500 12.500-7.500 2.600-10.200 5.300-11.500 12.500-1.300-7.200-4-9.900-11.500-12.500 7.500-2.600 10.200-5.300 11.500-12.500z"/><circle class="h" cx="14" cy="14" r="2.300"/>'},
  aeropuerto:{n:'Aeropuerto',c:'#3b82f6',d:'<circle cx="14" cy="14" r="10"/><path class="h" d="M12.400 6.500h3.200v15h-3.200z"/>'},
  final:{n:'Aproximación',c:'#facc15',d:'<path d="M14 3l11 11-11 11L3 14z"/><path class="h" d="M14 8.500l5.500 5.500-5.500 5.500L8.500 14z"/>'},
  mano:{n:'Puesto a mano',c:'#a855f7',d:'<circle cx="14" cy="14" r="8.500"/>'},
  nose:{n:'Punto de la ruta',c:'#38bdf8',d:'<circle cx="14" cy="14" r="8.500"/>'},
};
function wpClase(wp){ return WP_CLASES[!wp.name?'mano':/^FINAL /.test(wp.name)?'final':(wp.es&&wp.es.tipo)||'nose']||WP_CLASES.nose; }
function wpDibujo(k){ return '<svg viewBox="0 0 28 28" style="--c:'+k.c+'">'+k.d+'</svg>'; }
function wpPintar(wp){ const el=wp.marker&&wp.marker.getElement(); if(el) el.innerHTML=wpDibujo(wpClase(wp)); }
// Se pregunta una vez por punto, venga de donde venga la ruta (generador, plan de MSFS, carta, guardada o a mano)
const wpSon=new Map();
let wpPidiendo=0;
const wpLlave=w=>w.name+','+w.lat.toFixed(4)+','+w.lon.toFixed(4);
function wpAveriguar(){
  const faltan=[];
  routeWaypoints.forEach((w,i)=>{
    const el=w.marker&&w.marker.getElement(); if(el) el.classList.toggle('sigue', i===0);      // al que vas ahora se ve más grande
    if(!w.name || w.es!==undefined || /^FINAL /.test(w.name)) return;
    const k=wpLlave(w);
    if(wpSon.has(k)){ w.es=wpSon.get(k); wpPintar(w); } else faltan.push(k);
  });
  if(!faltan.length || Date.now()<wpPidiendo) return;
  wpPidiendo=Date.now()+15000;            // si el servidor no contesta, se intenta de nuevo más tarde
  const van=faltan.slice(0,60);
  fetch('/api/puntos?p='+encodeURIComponent(van.join(';'))).then(r=>r.json()).then(d=>{
    if(!d.ok) return;
    van.forEach((k,i)=>wpSon.set(k, d.puntos[i]||null));
    wpPidiendo=0; wpAveriguar();
  }).catch(()=>{});
}

// Agregar un punto intermedio tocando el mapa (con una ruta activa).
// name  = etiqueta del VOR cuando el punto viene del generador de rutas
// append= respetar el orden dado en vez de reordenar por menor desvío
function wpPopupHTML(wp){
  const i=routeWaypoints.indexOf(wp);
  const de=wp.app?'aproximación':wp.carta==='s'?'salida publicada':wp.carta?'llegada publicada':'';
  const titulo=wp.name ? aptEsc(wp.name)+'<small>'+[wpClase(wp).n,de].filter(Boolean).join(' · ')+'</small>'
    : 'Punto '+(i>=0?i+1:'')+'<small>de '+routeWaypoints.length+'</small>';
  return '<div class="ap-cuerpo"><div class="ap-icao">'+titulo+'</div>'
    +'<div class="ap-nombre">'+(wp.name?(wp.es&&wp.es.nombre?aptEsc(wp.es.nombre)+(wp.es.freq?' · '+aptEsc(wp.es.freq)+(wp.es.tipo==='ndb'?' kHz':' MHz'):'')+'<br>':''):'Tocado a mano · ')+fmtCoord(wp.lat,wp.lon)+'</div>'
    +htmlDesdeAvion(wp.lat,wp.lon)
    +'<div class="pp-actions una"><button class="pp-btn-remove" onclick="removeWaypoint('+wp.id+')">Quitar punto</button></div></div>';
}
function addWaypoint(lng,lat,name,append){
  if(!cur||!routeTarget) return;
  const id=++wpId; const el=document.createElement('div'); el.className='wp-mk';
  // Sin etiqueta en el DOM: el nombre lo dibuja el motor del mapa (capa planroute-wp),
  // que sí respeta la inclinación en vista 3D.
  // Un punto de la ruta cae EXACTO sobre su VOR. Antes se corría unos px para poder tocar los dos; ahora el de la
  // ruta ya dice qué es y su frecuencia, va en su sitio y el VOR suelto de abajo no se dibuja (renderVors).
  const m=new mapboxgl.Marker({element:el,anchor:'center'}).setLngLat([lng,lat])
    .setPopup(popupChico('')).addTo(map);
  const wp={id:id,lat:lat,lon:lng,marker:m,name:name||null};
  wpPintar(wp);
  // Se arma al abrir: el número del punto, la distancia y el rumbo cambian con el vuelo
  m.getPopup().on('open',()=>m.getPopup().setHTML(wpPopupHTML(wp)));
  if(append){ routeWaypoints.push(wp); return wp; }   // orden ya calculado por el backend
  // Insertar donde MENOS desvía la ruta, para que quede ordenada (sin zigzag), sin importar
  // el orden en que se toquen los puntos. Recorro cada tramo y elijo el de menor detour.
  const path=[{lat:cur.lat,lon:cur.lng}].concat(routeWaypoints, [{lat:routeTarget.lat,lon:routeTarget.lon}]);
  let best=0, bestCost=Infinity;
  for(let i=0;i<path.length-1;i++){ const a=path[i], b=path[i+1];
    const cost=haversineNM(a.lat,a.lon,lat,lng)+haversineNM(lat,lng,b.lat,b.lon)-haversineNM(a.lat,a.lon,b.lat,b.lon);
    if(cost<bestCost){ bestCost=cost; best=i; } }
  routeWaypoints.splice(best,0,wp);
  drawRoute();
  return wp;
}
// ---- Generador de rutas por VOR (backend: A* sobre las radioayudas reales) ----
// Aplica una ruta ya calculada (lista de puntos con nombre) hacia un destino
function aplicarRuta(icao, lat, lon, pts){
  clearRoute();
  routeTarget={lat:lat, lon:lon, icao:icao};
  msfsPlanAuto=false; cruceroPlan=null;
  (pts||[]).forEach(w=>{ const wp=addWaypoint(w.lon, w.lat, w.id, true); if(wp && w.alt_ft) wp.alt=w.alt_ft; });
  drawRoute();
}
function cerrarOpciones(){ document.getElementById('opts-modal').classList.add('hidden'); }
document.getElementById('opts-close').onclick=cerrarOpciones;
document.getElementById('opts-modal').addEventListener('click',e=>{ if(e.target.id==='opts-modal') cerrarOpciones(); });

// Muestra el menú de rutas alternativas y deja elegir
function mostrarOpciones(icao, lat, lon, opciones){
  const body=document.getElementById('opts-body');
  document.getElementById('opts-title').textContent='Rutas a '+icao;
  body.innerHTML='';
  opciones.forEach((o,i)=>{
    const el=document.createElement('div'); el.className='opt-item';
    const vias=(o.airways&&o.airways.length)?o.airways.join(' · '):'Directo';
    const pts=(o.waypoints||[]).map(w=>w.id).join(' → ')||'sin puntos intermedios';
    el.innerHTML='<span class="opt-main"><span class="opt-awy">'+vias+'</span>'
      +'<span class="opt-pts">'+pts+'</span></span>'
      +'<span class="opt-nums">'+nf(km(o.distance_nm))+' km<span>'+Math.round(o.distance_nm)+' NM</span>'
      +'<span>'+(o.detour_pct>0?('+'+Math.round(o.detour_pct)+'%'):'directo')+'</span></span>';
    el.onclick=()=>{ aplicarRuta(icao, lat, lon, o.waypoints); cerrarOpciones();
      showToast('Ruta por '+vias+' · '+fmtDist(o.distance_nm)); };
    body.appendChild(el);
  });
  document.getElementById('opts-modal').classList.remove('hidden');
}

window.genRoute=function(btn,lat,lon,icao){
  if(!cur){ showToast('Esperando posición del avión'); return; }
  if(btn){ btn.textContent='Buscando…'; btn.disabled=true; }
  const restaurar=()=>{ if(btn){ btn.textContent='Generar'; btn.disabled=false; } };
  const q='lat='+cur.lat+'&lon='+cur.lng+'&dlat='+lat+'&dlon='+lon;
  // Primero probamos por aerovías reales; si no hay red o no encuentra, caemos al
  // encadenado de VOR, que siempre funciona.
  fetch('/api/genroute_awy?'+q).then(r=>r.json()).then(d=>{
    if(d.ok && d.options && d.options.length){
      restaurar();
      if(d.options.length===1){
        const o=d.options[0];
        aplicarRuta(icao, lat, lon, o.waypoints);
        showToast('Ruta por '+(o.airways.join(' · ')||'directo')+' · '+fmtDist(o.distance_nm));
      } else {
        mostrarOpciones(icao, lat, lon, d.options);
      }
      return;
    }
    return fetch('/api/genroute?'+q).then(r=>r.json()).then(v=>{
      restaurar();
      if(!v.ok){ showToast('No encontré ruta hasta '+icao); return; }
      aplicarRuta(icao, lat, lon, v.waypoints);
      const via=(v.waypoints||[]).map(w=>w.id).join(' → ')||'directo';
      showToast('Ruta por radioayudas · '+Math.round(v.distance_nm)+' NM · '+via);
    });
  }).catch(()=>{ restaurar(); showToast('Error al generar la ruta'); });
};
// Agregar un VOR o un aeropuerto a la ruta CON SU NOMBRE. Es la diferencia entre un punto
// suelto (que el MCDU no reconoce) y una referencia real que sí entra al plan de vuelo.
// `callado` evita el aviso: se usa al importar un plan entero, donde un toast por punto
// sería insoportable (se avisa una sola vez, al final, con el total).
window.addNamedWp=function(lat,lon,ident,callado){
  if(!routeTarget){ if(!callado) showToast('Primero elegí un destino con "Ruta directa"'); return false; }
  if(routeWaypoints.some(w=>w.name===ident)){ if(!callado) showToast(ident+' ya está en la ruta'); return false; }
  addWaypoint(lon, lat, ident);
  if(!callado) showToast(ident+' agregado a la ruta');
  return true;
};
window.removeWaypoint=function(id){ const i=routeWaypoints.findIndex(w=>w.id===id); if(i>=0){ routeWaypoints[i].marker.remove(); routeWaypoints.splice(i,1); drawRoute(); } };
// Tocar "Ruta directa" fija la ruta; tocar de nuevo la quita. Actualiza el botón del popup.
// Si el aeropuerto tiene pistas conocidas, primero pregunta a cuál querés ir: apuntar al
// centro del aeropuerto (que suele caer sobre la torre) dejaba la ruta corta y descentrada
// respecto de donde en realidad se toca tierra.
window.planRoute=function(btn,lat,lon,icao){
  // Igual que en rebuildAptActions: si el destino ya está puesto pero SIN pista (por
  // ejemplo, un plan de MSFS que la app adoptó sola), tocar "Ruta directa" tiene que
  // abrir el menú de pistas para poder elegirla — no borrar la ruta que recién llegó.
  const active = routeTarget && routeTarget.icao===icao && routeTarget.pista;
  if(active){
    clearRoute();
    if(btn){ btn.textContent='Directa'; btn.classList.remove('pp-btn-remove'); }
    return;
  }
  // Siempre se abre el menú: si las pistas no están cargadas, pistaMenu() las pide al
  // backend. Antes esto dependía de tener el aeropuerto ya en memoria y por eso muchas
  // veces se saltaba el menú y la ruta iba directo al centro del aeropuerto.
  if(btn){ pistaMenu(btn,icao,lat,lon); return; }
  fijarDestino(lat,lon,icao,null);
};

// Deja el destino puesto. `pista` es opcional y solo sirve para mostrarlo en pantalla.
// `hdg` es el rumbo de esa pista (solo cuando `pista` viene de irAPista).
function fijarDestino(lat,lon,icao,pista,hdg){
  routeTarget={lat:lat, lon:lon, icao:icao, pista:pista||null, hdg:(hdg==null?null:hdg)};
  msfsPlanAuto=false; cruceroPlan=null;
  drawRoute();
}

// Aeropuertos cuyas pistas tuvimos que pedirle al backend, para no repetir el pedido
let pistasCache={};

// Menú de pistas: cada pista da dos opciones (una por cabecera), porque no es lo mismo
// aterrizar por 09 que por 27 — son extremos opuestos del asfalto.
window.pistaMenu=function(btn,icao,lat,lon){
  const caja=btn.parentNode;
  const pintar=function(pistas){
    let html='';
    (pistas||[]).forEach(function(r,ri){
      const nm=(r.name||'/').split('/');
      html+="<button class=\"pp-btn-route\" onclick=\"irAPista('"+icao+"',"+ri+",0)\">Pista "+(nm[0]||'?')+"</button>";
      html+="<button class=\"pp-btn-route\" onclick=\"irAPista('"+icao+"',"+ri+",1)\">Pista "+(nm[1]||'?')+"</button>";
    });
    html+="<button class=\"pp-btn-wp\" onclick=\"irAlCentro('"+icao+"',"+lat+","+lon+")\">Centro del aeropuerto</button>";
    caja.innerHTML=html;
  };
  const local=pistasDe(icao);
  if(local.length){ pintar(local); return; }
  // Sin datos cargados: se los pedimos al backend, que tiene la base completa
  caja.innerHTML='<span class="pp-sub">Buscando pistas…</span>';
  fetch('/api/airport?icao='+encodeURIComponent(icao)).then(r=>r.json())
    .then(function(a){
      if(a && a.runways && a.runways.length){ pistasCache[icao]=a.runways; pintar(a.runways); }
      else pintar([]);            // sin datos de pista: queda solo "centro del aeropuerto"
    })
    .catch(function(){ pintar([]); });
};

// Las pistas de un aeropuerto, vengan de donde vengan
function pistasDe(icao){
  if(pistasCache[icao]) return pistasCache[icao];
  const a=findApt(icao);
  return (a && a.runways) ? a.runways : [];
}

window.irAlCentro=function(icao,lat,lon){
  fijarDestino(lat,lon,icao,null);
  showToast('Ruta a '+icao+' · centro del aeropuerto');
};

// El destino queda en la CABECERA por la que vas a entrar (el umbral), que es donde se
// toca tierra, y centrado a lo ancho de la pista.
window.irAPista=function(icao,ri,end){
  const pistas=pistasDe(icao);
  if(!pistas[ri]){ showToast('No tengo los datos de esa pista'); return; }
  const r=pistas[ri];
  const nm=(r.name||'/').split('/');
  const etiqueta=(end===0?nm[0]:nm[1])||'?';
  const hdg = end===0 ? r.hdg : (r.hdg+180)%360;
  // dest() devuelve [lng,lat]; retrocediendo media pista desde el centro se llega al umbral
  const thr = dest(r.center[0], r.center[1], (hdg+180)%360, r.len_m/2);
  fijarDestino(thr[1], thr[0], icao, etiqueta, hdg);
  showToast('Ruta a '+icao+' · pista '+etiqueta+' · rumbo '+Math.round(hdg)+'°');
};
// ---- Aproximación: línea recta sobre el eje de la pista, a los km que digas ----
// Alinear la ruta con la pista a ojo cuesta mucho (pedido del usuario, 2026-12-02). Se toca
// el puntito blanco de la cabecera por la que vas a entrar, "Aproximar", y los km: la
// ruta pasa a terminar en un punto sobre el eje extendido a esa distancia y de ahí derecho
// al umbral. Los puntos que ya tenía la ruta se quedan; una aproximación nueva reemplaza
// la anterior (los puntos de aproximación llevan `app`).
let aproxPop=null;
function cerrarAproxPop(){ if(aproxPop){ aproxPop.remove(); aproxPop=null; } }
function aproxPopup(props, coords){
  cerrarAproxPop();
  const icao=props.icao, ri=+props.ri, end=+props.end;
  const r=pistasDe(icao)[ri];
  const hdg=r ? (end===0 ? r.hdg : (r.hdg+180)%360) : null;
  // Las distancias de aproximación a la vista, sin el paso de tocar "Aproximar" (2026-12-21)
  const args="'"+icao+"',"+ri+","+end;
  aproxPop=new mapboxgl.Popup({offset:12,closeButton:false,maxWidth:'260px',className:'ap-pop ap-chica'}).setLngLat(coords)
    .setHTML('<div class="ap-cuerpo"><div class="ap-icao">Pista '+aptEsc(props.label)+'<small>'+aptEsc(icao)+'</small></div>'
      +'<div class="ap-datos">'
      +(hdg!=null?'<div><div class="ap-t">Rumbo</div><div class="ap-num">'+String(Math.round(hdg)%360).padStart(3,'0')+'°</div></div>':'')
      +(r&&r.len_m?'<div><div class="ap-t">Largo</div><div class="ap-num">'+aptMiles(r.len_m)+'<small>m</small></div></div>':'')+'</div>'
      +'<div class="ap-t ap-t-sep">Aproximar desde</div>'
      +'<div class="pp-actions cuatro">'+[10,15,20,30].map(k=>'<button class="pp-btn-route" onclick="aproximar('+args+','+k+')">'+k+' km</button>').join('')
      +'<div class="ap-otro"><input type="number" class="lp-input" id="ap-km" min="3" max="100" step="1" placeholder="otra">'
      +'<button class="pp-btn-route" onclick="aproximar('+args+',parseFloat(document.getElementById(\'ap-km\').value))">Crear</button></div></div></div>')
    .addTo(map);
  aproxPop.on('close',()=>{ aproxPop=null; });
}
window.aproxKms=function(btn,icao,ri,end){
  const args="'"+icao+"',"+ri+","+end;
  btn.parentNode.innerHTML='<span class="pp-sub">¿A cuántos km de la pista?</span>'
    +'<div class="ap-kms">'+[10,15,20,30].map(k=>'<button class="pp-btn-route" onclick="aproximar('+args+','+k+')">'+k+' km</button>').join('')+'</div>'
    +'<div class="ap-otro"><input type="number" class="lp-input" id="ap-km" min="3" max="100" step="1" placeholder="km">'
    +'<button class="pp-btn-route" onclick="aproximar('+args+',parseFloat(document.getElementById(\'ap-km\').value))">Crear</button></div>';
};
window.aproximar=function(icao,ri,end,kmFinal){
  if(!(kmFinal>=3 && kmFinal<=100)){ showToast('Poné entre 3 y 100 km'); return; }
  if(!cur){ showToast('Esperando posición del avión'); return; }
  const r=pistasDe(icao)[ri];
  if(!r){ showToast('No tengo los datos de esa pista'); return; }
  const nm=(r.name||'/').split('/');
  const etiqueta=(end===0?nm[0]:nm[1])||'?';
  const hdg=end===0 ? r.hdg : (r.hdg+180)%360;
  const thr=dest(r.center[0], r.center[1], (hdg+180)%360, r.len_m/2);     // umbral [lng,lat]
  const p=dest(thr[1], thr[0], (hdg+180)%360, kmFinal*1000);              // inicio de la final
  // Fuera la aproximación anterior (si la había). El resto de la ruta no se toca.
  routeWaypoints.filter(w=>w.app).forEach(w=>w.marker.remove());
  routeWaypoints=routeWaypoints.filter(w=>!w.app);
  // Destino = el umbral, como irAPista. Sin pasar por fijarDestino: ese borra el crucero
  // del plan de MSFS, y acá seguís en el mismo vuelo.
  routeTarget={lat:thr[1], lon:thr[0], icao:icao, pista:etiqueta, hdg:hdg};
  msfsPlanAuto=false;                       // puesta a mano: el plan de MSFS no la pisa
  const wp=addWaypoint(p[0], p[1], 'FINAL '+etiqueta+' · '+nf(kmFinal)+' km', true);
  if(wp) wp.app=true;
  drawRoute(); cerrarAproxPop();
  // A qué altura cruzar ese punto: la misma senda 3:1 que el resto de la app
  const a=findApt(icao)||{}, elev=parseFloat(a.elev_ft)||0;
  const altFt=Math.round((elev+kmFinal/KM_POR_NM*300)/100)*100;
  showToast('Aproximación '+icao+' '+etiqueta+' · final de '+nf(kmFinal)+' km · cruzala a ~'+nf(altFt)+' ft');
};
window.clearRoute=function(){
  if(msfsPlanAuto && msfsPlanKey){ try{ localStorage.setItem('planMsfsNo',msfsPlanKey); }catch(e){} }
  routeTarget=null; routeWaypoints.forEach(w=>w.marker.remove()); routeWaypoints=[];
  ponerDatos(map.getSource('planroute'),{type:'FeatureCollection',features:[]});
  originApt=null; originRefKey=null; msfsPlanAuto=false; cruceroPlan=null; cruceroManual=null;
  // Bloquea el botón y esconde lo del progreso; la próxima ruta se vuelve a ver sola
  progressUserOn=true; syncProgressButton();
  if(typeof closePointMenu==='function') closePointMenu();
  setAddWp(false); };
// Modo "agregar punto de ruta": se prende desde el engranaje. Mientras dura, el engranaje
// y su botón quedan morados, y el botón dice "Terminar puntos".
// Mientras se agregan puntos aparece una barrita arriba con Deshacer y Listo: antes había
// que volver al engranaje para terminar, y un punto mal puesto había que tocarlo y
// quitarlo (pedido del usuario, 2026-12-02).
let wpDeshacer=[];          // ids de los puntos puestos a mano en esta tanda, en orden
function anotarPuntoNuevo(wp){ if(wp) wpDeshacer.push(wp.id); pintarBarraPuntos(); }
function pintarBarraPuntos(){
  const bar=document.getElementById('wp-barra'); if(!bar) return;
  bar.classList.toggle('hidden',!addWpMode);
  wpDeshacer=wpDeshacer.filter(id=>routeWaypoints.some(w=>w.id===id));
  const d=document.getElementById('wp-deshacer'); if(d) d.disabled=!wpDeshacer.length;
  const n=document.getElementById('wp-n');
  if(n) n.textContent = wpDeshacer.length ? (wpDeshacer.length+(wpDeshacer.length===1?' punto':' puntos')) : 'Tocá el mapa para poner puntos';
}
(function(){
  const d=document.getElementById('wp-deshacer'), l=document.getElementById('wp-listo');
  if(d) d.addEventListener('click',()=>{ const id=wpDeshacer.pop(); if(id!=null) removeWaypoint(id); pintarBarraPuntos(); });
  if(l) l.addEventListener('click',()=>setAddWp(false));
})();
function setAddWp(on){ addWpMode=on;
  if(on) wpDeshacer=[];
  const b=document.getElementById('btn-agregar-puntos'), g=document.getElementById('btn-ajustes');
  if(b){ b.classList.toggle('morado',on); b.querySelector('span').textContent=on?'Terminar puntos':'Añadir puntos'; }
  if(g) g.classList.toggle('agregando',on);
  pintarBarraPuntos(); }
function doTeleport(lat,lon,alt,hdg,spd,gear,waitGear,eng0){
  let q='/api/teleport?lat='+lat+'&lon='+lon;
  if(alt!=null && !isNaN(alt)) q+='&alt='+alt;
  const h=parseFloat(hdg); if(!isNaN(h)) q+='&hdg='+h;
  if(spd!=null && !isNaN(spd)) q+='&spd='+spd;
  if(gear!=null) q+='&gear='+(gear?1:0);
  if(waitGear) q+='&wg=1';
  if(eng0) q+='&eng0=1';
  fetch(q,{method:'POST'}).then(r=>r.json()).then(d=>{ if(!d.ok) alert('No se pudo teletransportar (beta). ¿MSFS está conectado?'); }).catch(()=>alert('Error al teletransportar.'));
}
// Espera visual a que baje el tren (contador %), luego dispara el teleporte
function startGearWait(go){
  const ov=document.getElementById('gear-wait'), pctEl=document.getElementById('gw-pct');
  ov.classList.remove('hidden'); pctEl.textContent='0%'; const t0=Date.now();
  const iv=setInterval(()=>{
    const p=(lastState&&lastState.gear_pct!=null)?lastState.gear_pct:0;
    pctEl.textContent=Math.round(p*100)+'%';
    if(p>=0.99 || Date.now()-t0>18000){    // tren abajo (o tope de 18s)
      clearInterval(iv);
      setTimeout(()=>{ ov.classList.add('hidden'); go(); }, 1000);   // 1s extra de margen
    }
  }, 300);
}
// Control de hora del sim (beta) — el clima real por ahora se sigue ajustando desde MSFS.
// Se trabaja en la HORA LOCAL de donde está el avión (en Colombia, UTC−5), que es la que
// importa para saber si es de día o de noche. El sim solo deja cambiar la hora Zulu, así
// que se convierte. Antes el cuadro mostraba la hora local pero la mandaba como Zulu: en
// Colombia quedaba corrida 5 horas.
// El huso sale del propio sim (hora local − hora Zulu), así que respeta los husos reales
// (España va en UTC+1 aunque esté al oeste de Greenwich) sin que la app tenga que saberlos.
function husoSimSeg(){
  const s=lastState||{};
  if(s.local_time==null || s.zulu_time==null) return null;
  let d=Math.round((s.local_time-s.zulu_time)/900)*900;      // los husos van de a 15 min
  if(d>14*3600) d-=86400;
  if(d<-12*3600) d+=86400;
  return d;
}
function fmtHuso(seg){
  if(!seg) return 'UTC';
  const h=Math.floor(Math.abs(seg)/3600), m=Math.round(Math.abs(seg)%3600/60);
  return 'UTC'+(seg<0?'−':'+')+h+(m?':'+String(m).padStart(2,'0'):'');
}
(function(){
  const modal=document.getElementById('time-modal');
  const btn=document.getElementById('btn-time');
  if(!modal||!btn) return;
  btn.onclick=()=>{
    const huso=husoSimSeg();
    const s=lastState||{};
    const base = huso!=null ? s.local_time : s.zulu_time;     // sin huso conocido, en Zulu
    if(base!=null){
      const secs=Math.round(base);
      document.getElementById('tm-h').value=Math.floor(secs/3600)%24;
      document.getElementById('tm-m').value=String(Math.floor((secs%3600)/60)).padStart(2,'0');
    }
    txt('tm-title', huso!=null ? 'Hora local del avión ('+fmtHuso(huso)+')' : 'Hora del simulador (Zulu/UTC)');
    modal.classList.remove('hidden');
  };
  document.getElementById('tm-cancel').onclick=()=>modal.classList.add('hidden');
  // − / + y horas típicas (2026-12-21): minutos de 5 en 5, dando la vuelta en 0 y 23/59
  modal.addEventListener('click',e=>{
    const b=e.target.closest && e.target.closest('[data-tm],[data-tm-preset]'); if(!b) return;
    const hEl=document.getElementById('tm-h'), mEl=document.getElementById('tm-m');
    let h=parseInt(hEl.value,10)||0, m=parseInt(mEl.value,10)||0;
    if(b.dataset.tmPreset){ const p=b.dataset.tmPreset.split(':'); h=+p[0]; m=+p[1]; }
    else { const d=b.dataset.tm, n=parseInt(d.slice(1),10);
      if(d[0]==='h') h=(h+n+24)%24; else { m=Math.round(m/5)*5+n; if(m>=60) m-=60; if(m<0) m+=60; } }
    hEl.value=h; mEl.value=String(m).padStart(2,'0');
  });
  modal.addEventListener('click',e=>{ if(e.target.id==='time-modal') modal.classList.add('hidden'); });
  document.getElementById('tm-apply').onclick=()=>{
    let h=parseInt(document.getElementById('tm-h').value,10);
    let m=parseInt(document.getElementById('tm-m').value,10);
    if(isNaN(h)||isNaN(m)) return;
    const huso=husoSimSeg();
    if(huso!=null){                                   // local → Zulu
      const z=(((h*3600+m*60-huso)%86400)+86400)%86400;
      h=Math.floor(z/3600); m=Math.floor((z%3600)/60);
    }
    fetch('/api/set_time?h='+h+'&m='+m,{method:'POST'}).then(r=>{
      if(!r||(typeof r.ok==='boolean'&&!r.ok)) throw new Error('HTTP');
      return r.json();
    }).then(d=>{
      if(!d||!d.ok) showToast('No se pudo cambiar la hora. ¿MSFS está conectado?');
      else modal.classList.add('hidden');
    }).catch(()=>showToast('Error al cambiar la hora.'));
  };
})();
// Busca un aeropuerto por ICAO en TODAS las listas cargadas, no solo en las de alrededor
// del avión: el destino de una ruta casi siempre viene de `destAirports` o `viewAirports`,
// y al mirar solo `navAirports` esta función devolvía null justo cuando más se la necesita
// (por eso el menú de pistas no aparecía al poner ruta directa a un aeropuerto lejano).
// El try es por precaución: allAirports() se define más abajo en el archivo.
function findApt(icao){
  try{ const a=allAirports().find(x=>x.icao===icao); if(a) return a; }catch(e){}
  try{ const a=navAirports.find(x=>x.icao===icao); if(a) return a; }catch(e){}
  return (searchAirport&&searchAirport.icao===icao)?searchAirport:null;
}
// Teletransportarme => elegir Aproximación / Despegue
window.tpMenu=function(btn,icao){
  btn.parentNode.innerHTML="<button class=\"pp-btn-tp\" onclick=\"tpRunwayMenu(this,'"+icao+"','approach')\">Aproximación</button>"
    +"<button class=\"pp-btn-tp\" onclick=\"tpRunwayMenu(this,'"+icao+"','takeoff')\">Despegue</button>";
};
// Elegir la dirección/pista (las 2 cabeceras de cada pista)
window.tpRunwayMenu=function(btn,icao,mode){
  const a=findApt(icao); let html='';
  if(a&&a.runways&&a.runways.length){
    a.runways.forEach((r,ri)=>{ const nm=(r.name||'/').split('/');
      html+="<button class=\"pp-btn-tp\" onclick=\"tpGo('"+icao+"','"+mode+"',"+ri+",0)\">Pista "+(nm[0]||'?')+"</button>";
      html+="<button class=\"pp-btn-tp\" onclick=\"tpGo('"+icao+"','"+mode+"',"+ri+",1)\">Pista "+(nm[1]||'?')+"</button>"; });
  } else { html='<span class="pp-sub">Sin datos de pista</span>'; }
  btn.parentNode.innerHTML=html;
};
window.tpGo=function(icao,mode,ri,end){
  const a=findApt(icao); if(!a||!a.runways||!a.runways[ri]) return;
  const r=a.runways[ri], elev=parseFloat(a.elev_ft);
  const hdg = end===0 ? r.hdg : (r.hdg+180)%360;
  const thr = dest(r.center[0], r.center[1], (hdg+180)%360, r.len_m/2);   // cabecera de salida [lng,lat]
  if(mode==='takeoff'){
    const alt=isNaN(elev)?null:elev+20;
    const go=()=>doTeleport(thr[1],thr[0],alt,hdg,0,true,false,true);   // vel 0, tren abajo, motores a 0
    const gearDown = lastState && lastState.gear_pct!=null && lastState.gear_pct>=0.99;
    if(gearDown){ go(); }                                 // tren ya abajo => instantáneo
    else { fetch('/api/gear',{method:'POST'}); startGearWait(go); }   // bajar tren, contador, luego tp
  } else {
    const alt=isNaN(elev)?null:elev+1800;
    const p=dest(thr[1],thr[0],(hdg+180)%360,5*1852);    // 5 NM en final (aterrizaje instantáneo)
    doTeleport(p[1],p[0],alt,hdg,140,true);
  }
};

// ---- Sim Rate (velocidad de simulación) ----
document.getElementById('sr-minus').onclick=(e)=>{ e.stopPropagation(); cmd('SIM_RATE_DECR'); };
document.getElementById('sr-plus').onclick=(e)=>{ e.stopPropagation(); cmd('SIM_RATE_INCR'); };

function aptCenter(){ return cur || (navRef?{lng:navRef[1],lat:navRef[0]}:null); }
// Aeropuertos y VOR están siempre visibles (flags.apt/vor nacen en true y nada los apaga).
// (Acá estaba el interruptor "Terreno 3D" (Cesium): se sacó con la migración a Mapbox,
// 2026-11-22. Nunca se usaba.)
function setRadius(n){ aptRadius=Math.max(20,Math.min(200,n)); document.getElementById('rad-val').textContent=aptRadius+' NM · '+km(aptRadius)+' km';
  document.querySelectorAll('[data-rad]').forEach(b=>b.classList.toggle('on', +b.dataset.rad===aptRadius)); renderNav(aptCenter()); }
document.querySelectorAll('[data-rad]').forEach(b=>{ b.onclick=()=>setRadius(+b.dataset.rad); });

function txt(id,v){ const e=document.getElementById(id); if(e) e.textContent=v; }

// ---- La ruta sobrevive a una recarga de la página ----
// Safari del iPad descarta las pestañas que quedan en segundo plano y al volver recarga
// la página: la ruta que habías armado (destino, pista, puntos) se perdía, aunque el rastro
// volado sí volvía (ese lo guarda el backend). Ahora se guarda en el navegador cada vez que
// cambia y se recupera al volver a tener posición del avión. Vence a las 14 h para no
// resucitar la ruta de ayer.
const RUTA_KEY='rutaActiva', RUTA_VIGENCIA_MS=14*3600e3;
let rutaFirma=null, rutaQuieta=0;
// ¿La ruta es de un vuelo que ya se acabó? Volaste con ella y estás parado en su destino, o empezaste otro vuelo (el rastro
// arranca en otra parte). Sin esto, la ruta Panamá-Medellín de la mañana seguía puesta al salir de Medellín para Bogotá
// (2026-12-31). Un circuito en el mismo aeropuerto no cuenta: hay que haberse alejado. Una escala a medio camino tampoco.
function rutaVieja(){
  const s=lastState, t=routeTarget;
  if(!t || !s || !s.connected || s.sin_posicion || s.repeticion_info || !cur || s.lat==null) return false;
  const nm=haversineNM(s.lat, s.lon, t.lat, t.lon), p=lastRoute&&lastRoute[0];
  if(s.on_ground===false){ if(nm>10 && !t.volo){ t.volo=true; if(p) t.ini=[p[0],p[1]]; } return false; }
  if(!s.on_ground || (s.gs||0)>5 || !t.volo) return false;
  return nm<5 || !!(p && t.ini && haversineNM(p[0], p[1], t.ini[0], t.ini[1])>3);
}
function guardarRuta(){
  // Un minuto de gracia: recién llegado todavía se mira por dónde se vino
  if(!rutaVieja()) rutaQuieta=0;
  else if(!rutaQuieta) rutaQuieta=Date.now();
  else if(Date.now()-rutaQuieta>60000){ rutaQuieta=0; clearRoute(); }
  try{
    if(!routeTarget){
      if(rutaFirma!==''){ localStorage.removeItem(RUTA_KEY); rutaFirma=''; }
      return;
    }
    const wps=routeWaypoints.map(w=>({lat:w.lat, lon:w.lon, name:w.name||null, app:!!w.app, carta:w.carta, alt:w.alt||undefined}));
    const firma=JSON.stringify([routeTarget, wps, cruceroPlan, cruceroManual, msfsPlanAuto, progressUserOn]);
    if(firma===rutaFirma) return;
    rutaFirma=firma;
    localStorage.setItem(RUTA_KEY, JSON.stringify({t:Date.now(), target:routeTarget, wps:wps,
      crucero:cruceroPlan, cruceroManual:cruceroManual, auto:msfsPlanAuto, planKey:msfsPlanKey, progreso2:progressUserOn}));
  }catch(e){}
}
function restaurarRuta(){
  let d=null;
  try{ d=JSON.parse(localStorage.getItem(RUTA_KEY)||'null'); }catch(e){}
  if(!d || !d.target) return;
  if(routeTarget) return;                    // ya hay otra (por ejemplo, el plan de MSFS)
  if(!(Date.now()-d.t < RUTA_VIGENCIA_MS)){ try{ localStorage.removeItem(RUTA_KEY); }catch(e){} return; }
  // Parado en el destino con una ruta de hace rato: ese vuelo ya se hizo (las guardadas antes no traen `volo`)
  const s=lastState;
  if(s && s.on_ground && (s.gs||0)<=5 && s.lat!=null && haversineNM(s.lat, s.lon, d.target.lat, d.target.lon)<5
     && (d.target.volo || Date.now()-d.t>20*60e3)){ try{ localStorage.removeItem(RUTA_KEY); }catch(e){} return; }
  routeTarget=d.target;
  cruceroPlan=d.crucero||null; cruceroManual=d.cruceroManual||null; msfsPlanAuto=!!d.auto; msfsPlanKey=d.planKey||null;
  (d.wps||[]).forEach(w=>{ const wp=addWaypoint(w.lon, w.lat, w.name||null, true); if(wp && w.app) wp.app=true; if(wp && w.carta) wp.carta=w.carta; if(wp && w.alt) wp.alt=w.alt; });
  // "progreso2": con el dock el progreso arranca visible. Lo guardado antes con la clave
  // vieja ("progreso") casi siempre era false porque el panel arrancaba cerrado: se ignora.
  progressUserOn = d.progreso2!==undefined ? !!d.progreso2 : true;
  drawRoute();
  const n=(d.wps||[]).length;
  showToast('Ruta recuperada: '+routeTarget.icao+(n?(' · '+n+' puntos'):''));
}
// addWaypoint necesita la posición del avión, así que se espera a tenerla.
const esperaRutaGuardada=setInterval(()=>{
  if(!cur) return;
  clearInterval(esperaRutaGuardada);
  restaurarRuta();
  setInterval(guardarRuta, 2000);            // recién ahora: antes borraría la guardada
}, 500);
