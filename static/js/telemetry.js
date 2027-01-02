/* telemetry.js — Telemetria en vivo: odometro, poll(), buffer de interpolacion, y la camara que sigue
   al avion cada frame (planeFrame vive aca porque corren en el mismo bucle).

   Extraido tal cual del unico bloque <script> que vivia dentro de templates/index.html.
   Se carga como <script src> clasico (NO type=module): todos estos archivos comparten el
   mismo scope global y DEPENDEN de cargarse en el orden en que aparecen en el HTML, que es
   el mismo orden en que este codigo estaba escrito. No reordenar. */

// ---- Odómetro ----
// Cada cifra es una tira 0-9 que se desliza, como el altímetro de la cabina. Solo
// reconstruimos el HTML si cambia la FORMA del número (999 -> 1,000); si no, movemos
// las tiras y el navegador anima la transición solo.
const ODO_DIGITOS='<span class="od"><span class="od-r">'
  +[0,1,2,3,4,5,6,7,8,9].map(d=>'<span>'+d+'</span>').join('')+'</span></span>';
function odoForma(s){ return [...s].map(c=>/[0-9]/.test(c)?'#':c).join(''); }
function setOdo(id,valor){
  const el=document.getElementById(id); if(!el) return;
  const s=String(valor);
  if(!el.classList.contains('odo')) el.classList.add('odo');
  const forma=odoForma(s);
  if(el.dataset.forma!==forma){
    el.innerHTML=[...s].map(c=>/[0-9]/.test(c)?ODO_DIGITOS:'<span class="od-f">'+c+'</span>').join('');
    el.dataset.forma=forma;
    // Sin este reflow el navegador junta el "nacer" con el "moverse" y no se ve rodar
    void el.offsetHeight;
  }
  const tiras=el.querySelectorAll('.od-r'); let k=0;
  for(const c of s){
    if(!/[0-9]/.test(c)) continue;
    const t=tiras[k++]; if(t) t.style.transform='translateY(-'+c+'em)';
  }
}
// Escribe una de las dos líneas chicas bajo el dato grande (altitud / velocidad)
function setSub(id,v,cls){ const e=document.getElementById(id); if(!e) return; e.textContent=v; e.className='hero-sub'+(cls?' '+cls:''); }

function updatePanel(s){
  // Altitud: el número grande en pies; abajo la vertical (color según suba o baje) y los metros
  if(s.alt!=null) setOdo('v-alt',nf(Math.round(s.alt)));
  if(s.vs!=null){
    const up=s.vs>=0, flecha=Math.abs(s.vs)<50?'→':(up?'↑':'↓');
    const m=(s.alt!=null)?('  ·  '+nf(Math.round(s.alt*0.3048))+' m'):'';
    setSub('v-vs',flecha+' '+nf(Math.abs(Math.round(s.vs)))+' ft/min'+m, Math.abs(s.vs)<50?'':(up?'green':'orange'));
  }
  // Velocidad: nudos grande; abajo mach (si tiene sentido) y km/h
  if(s.gs!=null){ lastGs=s.gs;
    setOdo('v-gs',Math.round(s.gs));
    // El mach va siempre, aunque el número sea chico: si no, en tierra desaparecía la línea
    const m=(s.mach!=null) ? ('M '+s.mach.toFixed(2)+'  ·  ') : '';
    setSub('s-gs',m+Math.round(s.gs*1.852)+' km/h'); }
  // El rumbo también en magnético, para que coincida con la brújula de la cabina
  if(s.heading!=null) setOdo('v-hdg',String(Math.round(toMag(s.heading))).padStart(3,'0')+'°');
  pintarRosa();                  // el avión de la rosa queda fijo; gira la flecha al destino
  if(s.sim_rate!=null){ const r=s.sim_rate, v=(r%1===0?r:r.toFixed(2))+'×';
    const e=document.getElementById('v-simrate');
    if(e){ setOdo('v-simrate',v); e.classList.toggle('orange',r>1); }
    // El botón del engranaje también lo muestra (naranja si va acelerado)
    const b=document.getElementById('aj-sr-val');
    if(b){ b.textContent=v; b.classList.toggle('orange',r>1); } }
  { const d=s.distance_nm||0;
    setOdo('v-dist',d.toFixed(1));
    txt('s-dist',nf(km(d))+' km'); }
  setOdo('v-time',fmtDur(s.elapsed_min||0));
  pintarDespegue(s);
  if(s.fuel_gal!=null){
    setOdo('v-fuel',nf(Math.round(s.fuel_gal))+' gal');
    txt('s-fuel',nf(Math.round(s.fuel_gal*3.78541))+' L');
    txt('s-endur',s.endurance_min!=null?fmtEnd(s.endurance_min)+' restantes':'');
    const bar=document.getElementById('fuel-bar'), fill=document.getElementById('fuel-fill');
    if(s.fuel_capacity){ const pct=Math.max(0,Math.min(100,s.fuel_gal/s.fuel_capacity*100)); bar.style.display='block'; fill.style.width=pct+'%'; fill.style.background=pct<15?'#ef4444':pct<30?'#fb923c':'#4ade80'; }
    else bar.style.display='none'; }
  // Una repetición de antes no trae el combustible: sin esto quedaba el del avión de ahora
  else if(s.repeticion){ setOdo('v-fuel','—'); txt('s-fuel',''); txt('s-endur',''); document.getElementById('fuel-bar').style.display='none'; }
  // El botón de luces se prende solo si hay alguna encendida
  if(s.lights){ const L=s.lights, b=document.getElementById('btn-status');
    if(b) b.classList.toggle('on',!!(L.landing||L.taxi||L.beacon||L.strobe||L.nav)); }
}

// Banda de altitud: agrupamos en escalones para poder unir puntos consecutivos del mismo
// color en UNA sola línea.
function altBanda(ft){ return Math.round(Math.max(0,ft||0)/1500); }

function updateRoute(route){
  const fc={type:'FeatureCollection',features:[]};
  const n=route.length;
  // El avión va ~1.2s atrás del último dato real (buffer): no dibujamos los 2 puntos más
  // nuevos (van "adelante" del avión) y cerramos el trazo en 'cur', así van pegados.
  const drawTo=(n>2 && cur)?n-2:n;

  // Antes se creaba UNA línea por cada par de puntos: en un vuelo largo eran miles de
  // trocitos sueltos, y al alejar el zoom el mapa los recortaba y el rastro aparecía
  // partido. Ahora unimos los puntos seguidos que comparten banda de altitud en una sola
  // línea continua, así pasamos de miles de piezas a unas pocas decenas.
  let ini=0;
  for(let i=1;i<drawTo;i++){
    const fin = (i===drawTo-1) || (altBanda(route[i][2])!==altBanda(route[i+1] ? route[i+1][2] : route[i][2]));
    if(!fin) continue;
    const coords=[];
    for(let j=ini;j<=i;j++) coords.push([route[j][1],route[j][0]]);
    if(coords.length>1)
      fc.features.push({type:'Feature',properties:{color:altColor(route[i][2]||0)},
                        geometry:{type:'LineString',coordinates:coords}});
    ini=i;                     // el tramo siguiente arranca donde terminó este: sin huecos
  }
  if(drawTo>=1 && cur){ const last=route[drawTo-1];
    fc.features.push({type:'Feature',properties:{color:altColor(last[2]||0)},
                      geometry:{type:'LineString',coordinates:[[last[1],last[0]],[cur.lng,cur.lat]]}}); }
  const src=map.getSource('flown'); ponerDatos(src,fc);
}

// Interpolación con buffer de retardo (~1.2s): reproducimos el avión caminando sobre la
// ruta REAL entre los últimos puntos conocidos. Movimiento SIEMPRE hacia adelante, fluido
// y sin retrocesos (rubber-banding). Único costo: ~1.2s de atraso, imperceptible.
const buf=[];            // {lng,lat,hdg,t}
const DELAY=700;         // colchón: ~7 muestras a 10 Hz. Absorbe el jitter del wifi sin colgarse
// Cuánto puede pasar entre dos muestras del buffer antes de asumir que no es jitter de red
// sino que el tab estuvo oculto/tapado (Chrome PAUSA por completo requestAnimationFrame en
// tabs no visibles u ocluidos — algo normal acá: esta app suele vivir en una pestaña/monitor
// aparte mientras MSFS tiene el foco). planeFrame() vive de rAF, así que mientras el tab está
// oculto 'cur' (el rumbo que pintan TANTO el ícono 2D como el modelo 3D) queda congelado, pero
// poll() sigue via setInterval y el buffer sigue creciendo con rumbos reales y frescos. Al
// volver a primer plano, si no cortamos acá, planeFrame podría interpolar entre esa muestra
// vieja (de antes de ocultarse) y la nueva (de recién) como si el vuelo hubiera girado
// derechito de una al otro — un barrido por un rumbo intermedio que el avión nunca tuvo. Eso
// es justo el bug: errático, sin offset fijo, y tanto peor cuanto más cambió el rumbo real
// mientras el tab estuvo oculto.
const GAP_MS=2000;
let cur=null;            // posición renderizada (para seguir la cámara y para el trazo)
let lastUi=0;            // separa el dibujado pesado (~1 Hz) de la lectura de posición (~10 Hz)
function lerpAngle(a,b,t){ const d=((b-a+540)%360)-180; return a+d*t; }

function updatePlane(s){
  if(s.lat==null||s.lon==null) return;
  // finiteNum en vez de "||0": un heading que llegue NaN o Infinity (dato corrupto del
  // sim) no debe colarse en la rotación del ícono.
  const hdg=finiteNum(s.heading,0);
  const now=performance.now();
  // Ver comentario de GAP_MS: si pasó demasiado desde la última muestra, el tab estuvo
  // oculto y 'cur' quedó congelado. Vaciamos el buffer viejo así el próximo planeFrame()
  // arranca directo en la muestra fresca (buf con un solo punto = sin interpolación posible),
  // en vez de barrer desde la posición congelada hasta acá.
  if(buf.length && now-buf[buf.length-1].t>GAP_MS) buf.length=0;
  buf.push({lng:s.lon,lat:s.lat,hdg,t:now});
  if(buf.length>14) buf.shift();
  if(!meMarker){ const el=document.createElement('div'); el.className='plane-me'; el.innerHTML=mePlaneSVG();
    // rotationAlignment/pitchAlignment 'map' => el ícono se apoya en el plano del mapa y
    // apunta al rumbo real tanto en 2D como en 3D (arregla el desvío visual al inclinar).
    meMarker=new mapboxgl.Marker({element:el,anchor:'center',rotationAlignment:'map',pitchAlignment:'map'})
      .setLngLat([s.lon,s.lat]).setRotation(hdg).addTo(map);
    cur={lng:s.lon,lat:s.lat,hdg};
    map.jumpTo({center:[s.lon,s.lat],zoom:14}); }  // primer contacto: encuadra la pista
}

let lastCenterAt=0;
// Cada cuánto llamamos a map.setCenter()/setBearing() como máximo, en ms. El ícono se
// sigue actualizando cada frame (barato: mover un marcador), pero mover la CÁMARA del
// mapa 60 veces por segundo — sobre todo con el viejo Terreno 3D, que además recalculaba
// relieve y una capa custom de three.js en cada repintado — resultó ser demasiado
// trabajo seguido: en una prueba real esto llegó a colgar la pestaña entera. La posición
// real tampoco cambia más rápido que el propio telemetry_loop (10 lecturas/seg), así que no
// hace falta re-centrar más seguido que eso para que se vea igual de fluido.
const CENTER_MIN_MS=120;
const PAR_MAPA_MS=48; let parMapaT=0;      // con la pantalla partida (partir.js)
const SEGUIR_MIN_MS=33;      // siguiendo al avión (ver planeFramePaso)
// El próximo cuadro se pide ANTES de hacer nada, y lo de este cuadro va con try: si algo
// tira un error una sola vez (un centro NaN, Mapbox a mitad de un salto lejos...), antes se
// cortaba el bucle para siempre y el ícono quedaba congelado mientras el rastro seguía
// avanzando (pasó en una prueba: el avión "en Tolú" y el rastro en Jamaica). El error se
// anota en la consola una vez por tipo para poder encontrarlo.
// Mapbox redibuja el mapa ENTERO cada vez que se le mueve la cámara o un marcador, aunque sea al mismo sitio: con el avión
// parqueado eran 160 dibujos por segundo y casi un núcleo del procesador (medido 2026-12-31). Solo se mueve lo que de verdad
// cambió: menos de una veinteava de píxel no se puede ver. En grados, porque así viene todo.
const grados=()=>0.05*360/(512*Math.pow(2,map.getZoom()));
const avionPuesto={m:null,lng:0,lat:0,hdg:0};
function ponerAvion(p){
  const a=avionPuesto, g=grados();
  if(a.m===meMarker && Math.abs(p.lng-a.lng)<g && Math.abs(p.lat-a.lat)<g && Math.abs(lerpAngle(a.hdg,p.hdg,1)-a.hdg)<0.05) return;
  Object.assign(a,{m:meMarker,lng:p.lng,lat:p.lat,hdg:p.hdg});
  meMarker.setLngLat([p.lng,p.lat]);
  meMarker.setRotation(p.hdg);
}
function ponerCentro(c){
  const m=map.getCenter(), g=grados();
  if(Math.abs(c[0]-m.lng)<g && Math.abs(c[1]-m.lat)<g) return;
  map.setCenter(c);
}
const erroresPlaneFrame=new Set();
function planeFrame(now){
  requestAnimationFrame(planeFrame);
  contarCuadro(now);
  try{ planeFramePaso(now); }
  catch(e){
    const k=String(e && e.message || e);
    if(!erroresPlaneFrame.has(k)){ erroresPlaneFrame.add(k); console.error('[planeFrame]', e); }
  }
}
function planeFramePaso(now){
  if(meMarker && buf.length){
    const rt=now-DELAY;                       // tiempo de reproducción (atrasado)
    let p;
    if(rt<=buf[0].t){ p=buf[0]; }
    else if(rt>=buf[buf.length-1].t){ p=buf[buf.length-1]; }   // buffer seco: mantener, no retroceder
    else {
      let i=0; while(i<buf.length-1 && buf[i+1].t<rt) i++;
      const a=buf[i], b=buf[i+1], k=(rt-a.t)/Math.max(1,(b.t-a.t));
      p={lng:a.lng+(b.lng-a.lng)*k, lat:a.lat+(b.lat-a.lat)*k, hdg:lerpAngle(a.hdg,b.hdg,k)};
    }
    cur={lng:p.lng,lat:p.lat,hdg:p.hdg};
    if(typeof ven!=='undefined' && ven){
      if(parTapaMapa()) return;                 // tapado por la vista de pasajero: mover el mapa sería gastar por nada
      // Al lado de la cabina va a 20 por segundo, el avión y el mapa a la vez: por separado el avión temblaría
      if(par.modo==='partida' && now-parMapaT<PAR_MAPA_MS) return;
      parMapaT=now;
    }
    // Siguiéndolo, el avión y el mapa se mueven en el mismo cuadro: por separado el avión temblaba una fracción de píxel
    if(!(followMode && !towerMode2D && now-lastCenterAt<SEGUIR_MIN_MS)) ponerAvion(cur);
    if(towerMode2D && towerPoint2D && now-lastCenterAt>=CENTER_MIN_MS && !map.isZooming() && !map.isRotating()){
      // Cámara de torre 2D: el CENTRO nunca se mueve de towerPoint2D (es fijo, como el
      // mástil de una torre real) — lo único que cambia frame a frame es el BEARING, para
      // que la torre siga "mirando" hacia donde está el avión ahora mismo. bearingTo ya
      // existe en flight-progress.js (mismo scope global de siempre).
      lastCenterAt=now;
      ponerCentro(towerPoint2D);
      const mira=bearingTo(towerPoint2D[1], towerPoint2D[0], cur.lat, cur.lng), ya=map.getBearing();
      if(Math.abs(lerpAngle(ya,mira,1)-ya)>0.02) map.setBearing(mira);
    } else if(followMode && now-lastCenterAt>=SEGUIR_MIN_MS && !map.isZooming() && !map.isRotating()){
      // Siguiendo al avión la cámara va a ~30 cuadros/s, siempre al mismo ritmo. Antes iba a
      // 120 ms (8/s) y pasaba a cada cuadro solo mientras el zoom automático se movía: el
      // ícono avanzaba suave y el mapa a saltitos, y el ritmo cambiaba a cada rato ("va a
      // tirones", 2026-12-02). Sin el relieve 3D de antes, mover la cámara así no pesa.
      lastCenterAt=now;
      pasoZoomAuto(now);                      // antes del centro: el corrimiento depende del zoom
      ponerCentro(centroSeguir(cur.lng,cur.lat));
    }
  }
}
requestAnimationFrame(planeFrame);

// ---- Corrimiento del avión al seguirlo ----
// El dock de abajo tapa una franja (más alta con ruta, y más todavía con el estante o el
// gráfico abiertos). Para que el avión quede en el medio de lo que SÍ se ve del mapa, entre
// la barra de arriba y el dock, el centro del mapa se corre hacia abajo:
// centro = proyectar(avión) − corrimiento. Antes el corrimiento era horizontal (120 px a la
// derecha) porque el panel de datos tapaba la franja izquierda.
const AVION_EN_FRANJA=0.58;
function offsetActual(){
  const pila=document.getElementById('dock-pila');
  const alto=map.getContainer().clientHeight;
  if(!pila || !alto) return 0;
  const abajo=pila.getBoundingClientRect().top;
  // La barra solo cuenta si está arriba en su lugar (vertical o movida no tapa el centro)
  const barra=document.getElementById('toolbar');
  const arriba=(barra && barra.dataset.orient!=='v' && !barra.classList.contains('movido'))
    ? barra.getBoundingClientRect().bottom : 0;
  if(!(abajo>arriba+80)) return 0;
  // No exactamente en el medio de la franja: en el vuelo de prueba (2026-11-22) el avión
  // quedaba muy arriba. Va un poco más abajo (58 % de la franja desde arriba).
  return Math.round(arriba + (abajo-arriba)*AVION_EN_FRANJA - alto/2);   // negativo: el avión sube
}
// Centro de cámara para el seguimiento: el punto en el suelo, corrido `dy` píxeles para
// no quedar tapado por el dock.
function centroSeguir(lng,lat){
  const dy=offsetActual();
  if(Math.abs(dy)<2) return [lng,lat];
  const base=map.project([lng,lat]);
  // Con el avión detrás del horizonte (se teletransportó, o el mapa estaba mirando otro
  // continente) Mapbox contesta 1.8e308 píxeles y el centro salía en -22 billones de grados
  // de longitud: setCenter se quedaba dando vueltas al mundo para llegar y la página se
  // trababa entera, sin dejar tocar ni un botón (2026-12-22). Si el avión no está cerca de
  // la pantalla se va directo a él; el corrimiento entra solo en el cuadro siguiente.
  const caja=map.getContainer();
  const lejos=3*Math.max(caja.clientWidth||0, caja.clientHeight||0, 1000);
  if(!(Math.abs(base.x)<lejos && Math.abs(base.y)<lejos)) return [lng,lat];
  const c=map.unproject([base.x, base.y-dy]);
  if(!(Math.abs(c.lng)<=540 && Math.abs(c.lat)<=90)) return [lng,lat];
  return [c.lng,c.lat];
}
function recentrar(){
  if(followMode && cur) map.easeTo({center:centroSeguir(cur.lng,cur.lat),duration:250});
}
// La llama el dock cuando cambia de alto (tools-ui.js). Es una función
// declarada (se puede llamar desde arriba del archivo) y va con try por si alguna vez
// se invoca antes de que este bloque termine de ejecutarse.
function revisarCentrado(){
  try{ recentrar(); }catch(e){}
}

// ---- Zoom automático según la fase del vuelo ----
// En tierra de cerca (calles de rodaje), en la carrera de despegue/aterrizaje un poco más
// lejos, y en el aire según la altura sobre el terreno (no la del altímetro: en Rionegro
// el avión está a 7.000 ft parado en la pista). Solo mientras se sigue al avión.
// Si pellizcás para acercar o alejar, se respeta ese ajuste como una diferencia sobre lo
// automático ("un poco más cerca que lo normal") hasta que el avión despega o aterriza;
// ahí vuelve a lo automático.
// Interruptor "Zoom automático" en el engranaje, recordado en el navegador.
let zoomAuto=(()=>{ try{ return localStorage.getItem('zoom.auto')!=='0'; }catch(e){ return true; } })();
let zoomAjuste=0, zoomFasePrev=null, zoomPasoPrev=0, zoomAutoEnCamino=false;
// [altura sobre el terreno en ft, zoom]; entre puntos se interpola
const ZOOM_POR_ALTURA=[[0,14],[500,13.5],[1500,12.5],[3000,11.5],[6000,10.5],[12000,9.5],[25000,8.5],[40000,8]];
function zoomPorAltura(h){
  const t=ZOOM_POR_ALTURA;
  if(h>=t[t.length-1][0]) return t[t.length-1][1];
  for(let i=0;i<t.length-1;i++) if(h<=t[i+1][0]){
    const k=(h-t[i][0])/(t[i+1][0]-t[i][0]);
    return t[i][1]+(t[i+1][1]-t[i][1])*k;
  }
  return t[0][1];
}
function zoomFaseActual(){
  const s=lastState; if(!s) return null;
  if(s.on_ground) return {fase:'tierra', z:(finiteNum(s.gs,0)<35 ? 15.5 : 14.5)};
  // Sin dato de altura sobre el terreno (server viejo, primera vuelta) cae a la del altímetro
  const h=Math.max(0, finiteNum(s.agl, finiteNum(s.alt,0)));
  let z=zoomPorAltura(h);
  // Alto y con ruta: que entre lo que FALTA de ruta (pedido del usuario, 2026-12-02: a
  // FL380 en un KMIA-Moscú el zoom por altura dejaba ver un pedacito; quería ver cómodo
  // cuánto le falta). Nunca más cerca que lo de la altura, así un salto corto queda igual.
  // Entre 10.000 y 18.000 ft se mezcla de a poco para no pegar un salto al bajar.
  if(h>10000){
    const zr=zoomRutaRestante();
    if(zr!=null && zr<z){
      const k=Math.min(1,(h-10000)/8000);
      z=z+(zr-z)*k;
    }
  }
  return {fase:'aire', z:z};
}
// Zoom con el que entra en pantalla todo lo que queda (puntos y destino) teniendo al avión
// donde lo pone el seguimiento (centroSeguir). Cuentas en Mercator: a zoom z el mundo
// mide 512·2^z px. Se recalcula 1 vez por segundo, no en cada cuadro.
let zrCache={t:0, z:null};
function zoomRutaRestante(){
  const ahora=Date.now();
  if(ahora-zrCache.t<1000) return zrCache.z;
  zrCache.t=ahora; zrCache.z=null;
  if(!routeTarget || !cur) return null;
  const cont=map.getContainer(), W=cont.clientWidth, H=cont.clientHeight;
  if(!W || !H) return null;
  const margen=48;
  const yAvion=H/2+offsetActual();                       // donde queda el avión en pantalla
  const barra=document.getElementById('toolbar'), pila=document.getElementById('dock-pila');
  const arriba=(barra && barra.dataset.orient!=='v') ? barra.getBoundingClientRect().bottom : 0;
  const abajo=pila ? pila.getBoundingClientRect().top : H;
  const espX=W/2-margen, espArriba=yAvion-arriba-margen, espAbajo=abajo-yAvion-margen;
  if(espX<50 || espArriba<50 || espAbajo<50) return null;
  const a=mapboxgl.MercatorCoordinate.fromLngLat([cur.lng,cur.lat]);
  let z=20;
  routeWaypoints.concat([{lat:routeTarget.lat, lon:routeTarget.lon}]).forEach(p=>{
    const m=mapboxgl.MercatorCoordinate.fromLngLat([p.lon,p.lat]);
    let dx=Math.abs(m.x-a.x); if(dx>0.5) dx=1-dx;          // por el antimeridiano, el lado corto
    const dy=m.y-a.y;                                       // + = hacia abajo en pantalla
    if(dx>1e-9) z=Math.min(z, Math.log2(espX/(dx*512)));
    if(dy>1e-9) z=Math.min(z, Math.log2(espAbajo/(dy*512)));
    if(dy<-1e-9) z=Math.min(z, Math.log2(espArriba/(-dy*512)));
  });
  zrCache.z=Math.max(2.5, z);
  return zrCache.z;
}
// El objetivo se suaviza (~2 s) antes de perseguirlo: la altura sobre el terreno salta
// con el relieve y el zoom bailaba. Después la cámara se acerca de forma exponencial
// (sin el mínimo de velocidad de antes, que hacía arranques y frenadas bruscas).
let zoomObjSuave=null;
function pasoZoomAuto(now){
  const dt=Math.min(0.25,(now-(zoomPasoPrev||now))/1000); zoomPasoPrev=now;
  zoomAutoEnCamino=false;
  if(!zoomAuto){ zoomObjSuave=null; return; }
  const f=zoomFaseActual(); if(!f) return;
  if(zoomFasePrev && f.fase!==zoomFasePrev) zoomAjuste=0;   // despegó o aterrizó
  zoomFasePrev=f.fase;
  const objetivo=Math.max(2.5,Math.min(17,f.z+zoomAjuste));
  if(zoomObjSuave==null) zoomObjSuave=map.getZoom();
  zoomObjSuave+=(objetivo-zoomObjSuave)*Math.min(1,dt/2);
  const z=map.getZoom(), d=zoomObjSuave-z;
  if(Math.abs(d)<0.003) return;
  zoomAutoEnCamino=true;
  map.setZoom(z+d*Math.min(1,dt/0.6));
}
// Pellizco tuyo mientras se sigue al avión: queda como ajuste. Los zoom que hace la propia
// app no traen originalEvent.
map.on('zoomend',e=>{
  if(!e || !e.originalEvent || !zoomAuto || !followMode) return;
  const f=zoomFaseActual(); if(!f) return;
  zoomAjuste=Math.max(-4,Math.min(4,map.getZoom()-f.z));
  zoomObjSuave=map.getZoom();     // que no se lleve el zoom de vuelta a lo de antes del pellizco
});
(function(){
  const b=document.getElementById('btn-zoomauto'); if(!b) return;
  b.classList.toggle('on',zoomAuto);
  b.addEventListener('click',()=>{
    zoomAuto=!zoomAuto; zoomAjuste=0;
    b.classList.toggle('on',zoomAuto);
    try{ localStorage.setItem('zoom.auto',zoomAuto?'1':'0'); }catch(e){}
    showToast('Zoom automático '+(zoomAuto?'prendido':'apagado'));
  });
})();


// Centros donde mostramos aeropuertos/VOR: el avión y, si hay ruta, el aeropuerto de llegada
function navCenters(center){
  const out=[];
  if(center) out.push(center);
  if(routeTarget && routeTarget.icao!=='PUNTO') out.push({lng:routeTarget.lon, lat:routeTarget.lat});
  return out;
}
// Fuera del radio, lo que hay en pantalla aparece por zoom: se empieza a insinuar en
// ZOOM_FADE_LO y termina de aparecer en ZOOM_FADE_HI. Al alejarte hace el camino inverso,
// así que se desvanece en vez de desaparecer de golpe.
const ZOOM_FADE_LO=8.6, ZOOM_FADE_HI=10.2;
function zoomedIn(){ return map.getZoom()>=ZOOM_FADE_LO; }
function viewFadeAlpha(){
  return Math.max(0, Math.min(1, (map.getZoom()-ZOOM_FADE_LO)/(ZOOM_FADE_HI-ZOOM_FADE_LO)));
}
// Solo se atenúa lo que aparece por zoom. Lo que está dentro de un radio se ve siempre.
function applyViewFade(){
  const a=viewFadeAlpha();
  document.querySelectorAll('.apt-pin[data-view="1"], .vor-mk[data-view="1"]').forEach(el=>{
    el.style.opacity=a;
    el.style.pointerEvents = a<0.2 ? 'none' : '';
  });
}
map.on('zoom',applyViewFade);
function inView(lat,lon){
  if(!zoomedIn()) return false;
  const b=map.getBounds();
  return lat>=b.getSouth() && lat<=b.getNorth() && lon>=b.getWest() && lon<=b.getEast();
}
function visibleHere(centers,lat,lon){ return nearAnyCenter(centers,lat,lon) || inView(lat,lon); }
function nearAnyCenter(centers,lat,lon){
  return centers.some(c=>haversineNM(c.lat,c.lng,lat,lon)<=aptRadius);
}
// Cuando el destino queda cerca, los dos radios se pisan y se veían los arcos cruzándose
// por dentro, como un diagrama de Venn. Dibujamos solo el CONTORNO de la unión: de cada
// círculo nos quedamos con los tramos que no caen dentro de ningún otro.
function circleUnionLines(centers, radiusNM){
  const N=128, feats=[];
  centers.forEach((c,ci)=>{
    const pts=[], fuera=[];
    for(let i=0;i<N;i++){
      const p=dest(c.lat,c.lng,i/N*360,radiusNM*1852);   // [lng,lat]
      pts.push(p);
      // margen de 0.05 NM para que los dos círculos no dejen un huequito en el cruce
      fuera.push(!centers.some((o,oi)=>oi!==ci && haversineNM(o.lat,o.lng,p[1],p[0])<radiusNM-0.05));
    }
    if(fuera.every(v=>!v)) return;                       // tapado del todo por otro
    if(fuera.every(v=>v)){                               // suelto: anillo completo
      feats.push({type:'Feature',geometry:{type:'LineString',coordinates:pts.concat([pts[0]])}});
      return;
    }
    // Arrancamos justo después de un corte, así el recorrido no parte un tramo al medio
    let ini=0; while(fuera[ini] || !fuera[(ini+1)%N]) ini=(ini+1)%N;
    let tramo=[];
    for(let k=1;k<=N;k++){
      const i=(ini+k)%N;
      if(fuera[i]) tramo.push(pts[i]);
      else if(tramo.length){
        if(tramo.length>1) feats.push({type:'Feature',geometry:{type:'LineString',coordinates:tramo}});
        tramo=[];
      }
    }
    if(tramo.length>1) feats.push({type:'Feature',geometry:{type:'LineString',coordinates:tramo}});
  });
  return feats;
}
function updateCircle(center){ const src=map.getSource('aptcircle'); if(!src) return;
  const cs=(flags.apt||flags.vor)?navCenters(center):[];
  ponerDatos(src,{type:'FeatureCollection',features:circleUnionLines(cs,aptRadius)}); }

// Igual que los aeropuertos: se reutilizan en vez de recrearlos (ver aptPorIcao)
const vorPorId=new Map();
function renderVors(center){
  const centers=navCenters(center), quedan=new Map();
  if(flags.vor && (centers.length || zoomedIn())) allVors().forEach(v=>{ if(!visibleHere(centers,v.lat,v.lon)) return;
    if(routeWaypoints.some(w=>w.name===v.id && Math.abs(w.lat-v.lat)<.02)) return;      // ya va dibujado en la ruta
    const clave=v.id+v.lat, porVista=!nearAnyCenter(centers,v.lat,v.lon);
    const ya=vorPorId.get(clave);
    if(ya){ marcarPorVista(ya.getElement(),porVista); quedan.set(clave,ya); return; }
    const el=document.createElement('div'); el.className='vor-mk';
    if(porVista){ el.dataset.view='1'; el.style.opacity=viewFadeAlpha(); }
    el.innerHTML='<svg width="26" height="26" viewBox="0 0 32 32"><circle cx="16" cy="16" r="10.5" fill="rgba(34,211,238,0.12)" stroke="#22d3ee" stroke-width="1.6"/><g stroke="#22d3ee" stroke-width="1.6" stroke-linecap="round"><path d="M16 3v3.5M16 25.5v3.5M3 16h3.5M25.5 16h3.5"/></g><circle cx="16" cy="16" r="2.3" fill="#22d3ee"/></svg>';
    quedan.set(clave, new mapboxgl.Marker({element:el,anchor:'center'}).setLngLat([v.lon,v.lat])
      .setPopup(popupChico('<div class="ap-cuerpo"><div class="ap-icao">'+aptEsc(v.id)+'<small>VOR</small></div>'
        +'<div class="ap-nombre">'+aptEsc(v.name)+'</div>'
        +'<div class="ap-datos ap-datos-1"><div><div class="ap-t">Frecuencia</div><div class="ap-num">'+aptEsc(v.freq)+'<small>MHz</small></div></div></div>'
        +'<div class="pp-actions una"><button class="pp-btn-wp" onclick="addNamedWp('+v.lat+','+v.lon+",'"+v.id+"')\">＋ Agregar a la ruta</button></div></div>")).addTo(map)); });
  vorPorId.forEach((m,k)=>{ if(!quedan.has(k)) m.remove(); });
  vorPorId.clear(); quedan.forEach((m,k)=>vorPorId.set(k,m));
  vorMarkers=[...quedan.values()];
}
function renderNav(center){ renderAirports(center); renderVors(center); updateCircle(center);
  applyViewFade();                       // los recién creados ya nacen con su opacidad
  if(center) lastAptCenter=center; }

// Marca (o desmarca) un marcador ya creado como "aparece por zoom" y le pone la opacidad
// que toca. Se usa al reutilizar marcadores en vez de recrearlos (ver renderAirports).
function marcarPorVista(el,porVista){
  if(porVista){ el.dataset.view='1'; const a=viewFadeAlpha(); el.style.opacity=a; el.style.pointerEvents=a<0.2?'none':''; }
  else { delete el.dataset.view; el.style.opacity=''; el.style.pointerEvents=''; }
}
function aptPinHTML(){ return '<svg width="20" height="25" viewBox="0 0 24 30"><path d="M12 0C6.5 0 2 4.4 2 9.9 2 17 12 30 12 30S22 17 22 9.9C22 4.4 17.5 0 12 0z" fill="#2f6df6" stroke="#fff" stroke-width="1.8"/><circle cx="12" cy="10" r="4" fill="#fff"/></svg>'; }
// Ventanita del aeropuerto (rehecha el 2026-12-21, boceto aprobado por el usuario): lo que
// se mira casi siempre es la elevación y las pistas, así que van como números grandes; los
// botones de ruta quedan discretos y Teletransportarme como texto chico (casi no se usa).
function aptMiles(n){ return String(n).replace(/\B(?=(\d{3})+(?!\d))/g,'.'); }
function aptEsc(s){ return String(s==null?'':s).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c])); }
function aptPais(cod){
  if(!cod) return '';
  const iso=String(cod).toLowerCase();
  if(typeof PAX_BANDERAS!=='undefined' && PAX_BANDERAS[iso]) return PAX_BANDERAS[iso];
  try{ return new Intl.DisplayNames(['es'],{type:'region'}).of(String(cod).toUpperCase())||cod; }catch(e){ return cod; }
}
function aptPopupHTML(a){
  // Foto aérea ancha (satélite Esri, sin API key): 600×240 px, con el alto en grados
  // corregido por la latitud para que no salga estirada lejos del ecuador.
  const d=0.03, dLat=d/2.5*Math.cos(a.lat*Math.PI/180);
  const img='https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/export?bbox='+(a.lon-d)+','+(a.lat-dLat)+','+(a.lon+d)+','+(a.lat+dLat)+'&bboxSR=4326&size=600,240&format=jpg&f=image';
  const lugar=[a.city, aptPais(a.pais)].filter(Boolean).map(aptEsc).join(' · ');
  const elev=parseFloat(a.elev_ft);
  const elevHtml=isFinite(elev)
    ? '<div class="ap-num">'+aptMiles(Math.round(elev))+'<small>ft</small></div><div class="ap-sec">'+aptMiles(Math.round(elev*0.3048))+' m</div>'
    : '<div class="ap-num">—</div>';
  const pistas=a.runways||[];
  const pistasHtml=pistas.length
    ? pistas.map(r=>'<div class="ap-pista"><b>'+aptEsc(r.name)+'</b><span>'+(r.len_m?aptMiles(r.len_m)+' m':'')+'</span></div>').join('')
    : '<div class="ap-sec">Sin datos</div>';
  // Parado en el aeropuerto, "0 km · 0 NM" no aporta: la distancia solo desde 1 NM
  let dist='';
  if(cur){ const nm=haversineNM(cur.lat,cur.lng,a.lat,a.lon); if(nm>=1) dist='<div class="ap-dist">A '+fmtDist(nm)+'</div>'; }
  return '<img class="ap-foto" src="'+img+'" onerror="this.style.display=\'none\'" alt="">'
    +'<div class="ap-cuerpo"><div class="ap-icao">'+aptEsc(a.icao)+(lugar?'<small>'+lugar+'</small>':'')+'</div>'
    +'<div class="ap-nombre">'+aptEsc(a.name)+'</div>'
    +'<div class="ap-datos"><div><div class="ap-t">Elevación</div>'+elevHtml+'</div>'
    +'<div><div class="ap-t">'+(pistas.length>1?'Pistas':'Pista')+'</div><div class="ap-pistas">'+pistasHtml+'</div></div></div>'
    +dist+'<div class="pp-actions"></div></div>';
}
function rebuildAptActions(a,raiz){   // rellena los botones al abrir el popup (evita estados pegados)
  // Dentro de SU ventanita: buscando en todo el documento, con otra abierta (la cabecera de
  // una pista) los botones caían en esa y la del aeropuerto quedaba sin ellos.
  const box=(raiz||document).querySelector('.mapboxgl-popup-content .pp-actions'); if(!box) return;
  // Solo cuenta como "ruta activa" si ya tiene pista elegida. Un destino que llegó solo
  // (plan de MSFS detectado automáticamente) queda con pista:null, centrado en la torre;
  // si contara como activo acá, el botón pasaría a "Quitar ruta" y ya no se podría abrir
  // el menú de pistas para corregirlo — quedaría pegado en el centro del aeropuerto.
  const act=routeTarget&&routeTarget.icao===a.icao&&routeTarget.pista;
  box.innerHTML='<button class="pp-btn-route'+(act?' pp-btn-remove':'')+'" onclick="planRoute(this,'+a.lat+','+a.lon+",'"+a.icao+"')\">"+(act?'Quitar ruta':'Directa')+"</button>"
    +"<button class=\"pp-btn-gen\" onclick=\"genRoute(this,"+a.lat+","+a.lon+",'"+a.icao+"')\">Generar</button>"
    +"<button class=\"pp-btn-wp\" onclick=\"addNamedWp("+a.lat+","+a.lon+",'"+a.icao+"')\">＋ Ruta</button>"
    +"<button class=\"pp-btn-tp ap-tp\" onclick=\"tpMenu(this,'"+a.icao+"')\">✈ Teletransportarme</button>";
}
function aptMarker(a,byView){
  const el=document.createElement('div'); el.className='apt-pin'; el.innerHTML=aptPinHTML();
  // La opacidad se fija AL CREARLO. Si se dejaba para después, el marcador nacía opaco
  // y recién en el siguiente cuadro se atenuaba: eso era el parpadeo.
  if(byView){ el.dataset.view='1'; el.style.opacity=viewFadeAlpha(); }
  const m=new mapboxgl.Marker({element:el,anchor:'bottom'}).setLngLat([a.lon,a.lat]).setPopup(new mapboxgl.Popup({offset:16,closeButton:false,maxWidth:'300px',className:'ap-pop'}).setHTML(aptPopupHTML(a))).addTo(map);
  // Al abrir se rearma el contenido: el marcador ahora vive mucho (se reutiliza) y la
  // distancia al avión que tenía de cuando se creó ya no sirve.
  m.getPopup().on('open',()=>{ m.getPopup().setHTML(aptPopupHTML(a)); rebuildAptActions(a, m.getPopup().getElement()); });
  return m;
}
// Marcadores de aeropuerto ya puestos, por ICAO. Redibujar antes los borraba TODOS y los
// creaba de nuevo, aunque fueran los mismos: con el zoom automático (y al moverse el avión
// cada 5 NM, que en la demo acelerada es menos de un segundo) eso se veía como un
// parpadeo de todos los pines. Ahora se reutilizan y solo se agregan o quitan los que
// cambian (de paso, un popup abierto ya no se cierra solo).
const aptPorIcao=new Map();
function renderAirports(center){
  const rwFill={type:'FeatureCollection',features:[]}, rwCenter={type:'FeatureCollection',features:[]};
  const rwEnds={type:'FeatureCollection',features:[]};
  const centers=navCenters(center), quedan=new Map();
  if(flags.apt && (centers.length || zoomedIn())){
    allAirports().forEach(a=>{
      if(!visibleHere(centers,a.lat,a.lon)) return;
      if(quedan.size>=120) return;                    // tope para no ahogar el navegador
      (a.runways||[]).forEach(r=>{ if(!r.len_m) return; const rw=runwayShape(r.center[0],r.center[1],r.hdg,r.len_m,r.wid_m||45);
        rwFill.features.push({type:'Feature',geometry:{type:'Polygon',coordinates:[[...rw.poly,rw.poly[0]]]}});
        rwCenter.features.push({type:'Feature',geometry:{type:'LineString',coordinates:rw.center}});
        // Las dos cabeceras: end 0 = la que se aterriza con rumbo r.hdg (misma cuenta que irAPista)
        const nm=(r.name||'/').split('/');
        [0,1].forEach(end=>{
          const hdg=end===0 ? r.hdg : (r.hdg+180)%360;
          rwEnds.features.push({type:'Feature',geometry:{type:'Point',coordinates:dest(r.center[0],r.center[1],(hdg+180)%360,r.len_m/2)},
            properties:{icao:a.icao, ri:a.runways.indexOf(r), end:end, label:nm[end]||'?'}});
        }); });
      const porVista=!nearAnyCenter(centers,a.lat,a.lon);
      let m=aptPorIcao.get(a.icao);
      if(m) marcarPorVista(m.getElement(),porVista);
      else m=aptMarker(a,porVista);
      quedan.set(a.icao,m);
    });
  }
  aptPorIcao.forEach((m,icao)=>{ if(!quedan.has(icao)) m.remove(); });
  aptPorIcao.clear(); quedan.forEach((m,k)=>aptPorIcao.set(k,m));
  aptMarkers=[...quedan.values()];
  if(map.getSource('rw-fill')) map.getSource('rw-fill').setData(rwFill);
  if(map.getSource('rw-center')) map.getSource('rw-center').setData(rwCenter);
  if(map.getSource('rw-ends')) map.getSource('rw-ends').setData(rwEnds);
  const vis=flags.apt?'visible':'none';
  if(map.getLayer('rw-fill')){ map.setLayoutProperty('rw-fill','visibility',vis); map.setLayoutProperty('rw-center','visibility',vis);
    map.setLayoutProperty('rw-ends-pt','visibility',vis); map.setLayoutProperty('rw-ends-halo','visibility',vis); map.setLayoutProperty('rw-ends-lbl','visibility',vis); }
}

function rebuildNav(data){ navAirports=data.airports||[]; navVors=data.vors||[]; renderNav(cur||(navRef?{lng:navRef[1],lat:navRef[0]}:null)); }
function maybeFetchNav(lat,lon){
  if(navRef){ const d=Math.hypot(lat-navRef[0],lon-navRef[1]); if(d<0.3) return; }
  navRef=[lat,lon];
  fetch('/api/navdata?lat='+lat+'&lon='+lon+'&radius=250').then(r=>r.json()).then(d=>{ if(d.ready) rebuildNav(d); }).catch(()=>{});
}

// Datos de navegación alrededor del aeropuerto de llegada (se piden una sola vez por destino)
let destAirports=[], destVors=[], destNavKey=null;
// Datos de la zona que estás mirando, para cuando te vas lejos del avión y hacés zoom
let viewAirports=[], viewVors=[], viewNavKey=null;
function allAirports(){ const m=new Map();
  navAirports.forEach(a=>m.set(a.icao,a)); destAirports.forEach(a=>m.set(a.icao,a));
  viewAirports.forEach(a=>m.set(a.icao,a)); return [...m.values()]; }
function allVors(){ const m=new Map();
  navVors.forEach(v=>m.set(v.id+v.lat,v)); destVors.forEach(v=>m.set(v.id+v.lat,v));
  viewVors.forEach(v=>m.set(v.id+v.lat,v)); return [...m.values()]; }

// Al alejarse del avión y hacer zoom, pedimos los datos de esa zona. Solo cuando NO
// estás siguiendo al avión: si lo seguís, los 250 NM que ya se descargan alcanzan.
function maybeFetchViewNav(){
  if(!zoomedIn() || followMode){
    if(viewNavKey){ viewNavKey=null; viewAirports=[]; viewVors=[]; renderNav(aptCenter()); }
    return;
  }
  const c=map.getCenter(), key=c.lat.toFixed(1)+','+c.lng.toFixed(1);
  if(viewNavKey===key) return;
  viewNavKey=key;
  const b=map.getBounds();
  const r=Math.min(250, Math.max(60, haversineNM(c.lat,c.lng,b.getNorth(),b.getEast())+20));
  fetch('/api/navdata?lat='+c.lat+'&lon='+c.lng+'&radius='+Math.round(r))
    .then(x=>x.json()).then(d=>{ if(!d.ready) return;
      viewAirports=d.airports||[]; viewVors=d.vors||[]; renderNav(aptCenter()); })
    .catch(()=>{});
}
// Redibujar al terminar de mover o hacer zoom: lo visible depende de dónde estás mirando
let viewRenderTimer=null, lastViewKey=null;
function onViewChanged(){
  maybeFetchViewNav();
  // Redibujar destruye y recrea todos los marcadores. Al hacer zoom eso pasaba en cada
  // gesto y producía el parpadeo, aunque los aeropuertos visibles fueran los mismos.
  // Ahora solo redibujamos si de verdad cambió lo que hay que mostrar.
  const c=map.getCenter();
  const key=c.lat.toFixed(2)+','+c.lng.toFixed(2)+','+(zoomedIn()?1:0);
  if(key===lastViewKey) return;
  lastViewKey=key;
  clearTimeout(viewRenderTimer);
  viewRenderTimer=setTimeout(()=>{ if(!followMode || zoomedIn()) renderNav(aptCenter()); },250);
}
map.on('moveend',onViewChanged);
map.on('zoomend',onViewChanged);
function maybeFetchDestNav(){
  if(!routeTarget || routeTarget.icao==='PUNTO'){
    if(destNavKey){ destNavKey=null; destAirports=[]; destVors=[]; renderNav(aptCenter()); }
    return;
  }
  const key=routeTarget.lat.toFixed(2)+','+routeTarget.lon.toFixed(2);
  if(destNavKey===key) return;
  destNavKey=key;
  fetch('/api/navdata?lat='+routeTarget.lat+'&lon='+routeTarget.lon+'&radius=250')
    .then(r=>r.json()).then(d=>{ if(!d.ready) return;
      destAirports=d.airports||[]; destVors=d.vors||[]; renderNav(aptCenter()); })
    .catch(()=>{});
}

// ---- Hora de despegue (debajo del tiempo de vuelo) ----
// Por defecto la hora local del SIMULADOR a la que despegaste ("despegaste 8:24 pm"): con
// el tiempo de vuelo al lado se ve a qué hora llegás en el sim. Un toque cambia a la hora
// REAL (la del iPad) y cuánto va durando en la vida real: con sim rate x4 son muy distintas.
let tiempoReal=false;
try{ tiempoReal=localStorage.getItem('tiempo.real')==='1'; }catch(e){}
function fmtHora12(h,m){
  return ((h%12)||12)+':'+String(m).padStart(2,'0')+(h<12?' am':' pm');
}
function pintarDespegue(s){
  const row=document.getElementById('time-row'), sub=document.getElementById('time-sub');
  const d=s && s.despegue;
  row.classList.toggle('con-despegue',!!d);
  row.classList.toggle('real',!!d && tiempoReal);
  if(!d){ sub.style.display='none'; return; }
  sub.style.display='';
  if(tiempoReal){
    const t=new Date(d.real*1000);
    // Mientras volás cuenta hasta ahora; ya en tierra, hasta el toque de pista
    const a=s.aterrizaje, fin=(a && a.t>d.real) ? a.t : Date.now()/1000;
    txt('s-despegue','despegue real '+fmtHora12(t.getHours(),t.getMinutes()));
    txt('s-real',fmtHm(Math.max(0,(fin-d.real)/60))+' reales');
  } else {
    if(d.sim_local==null){ txt('s-despegue','despegue: hora del sim desconocida'); }
    else { const x=Math.round(d.sim_local);
      txt('s-despegue','despegaste '+fmtHora12(Math.floor(x/3600)%24, Math.floor(x%3600/60))+' (sim)'); }
    txt('s-real','tocá: hora real');
  }
}
document.getElementById('time-row').addEventListener('click',()=>{
  if(!(lastState && lastState.despegue)) return;
  tiempoReal=!tiempoReal;
  try{ localStorage.setItem('tiempo.real',tiempoReal?'1':'0'); }catch(e){}
  pintarDespegue(lastState);
});
