/* map-setup.js — Creación del mapa: Mapbox GL JS en modo globo, con un estilo propio liviano.

   Se carga como <script src> clasico (NO type=module): todos estos archivos comparten el
   mismo scope global y DEPENDEN de cargarse en el orden en que aparecen en el HTML, que es
   el mismo orden en que este codigo estaba escrito. No reordenar.

   Hasta el 2026-11-22 el mapa era MapLibre 4.7 con un estilo armado a mano (fotos de Esri,
   nombres de OpenFreeMap, relieve de Mapterhorn). Se pasó a Mapbox por el globo con
   atmósfera y sus nombres de países, océanos y ciudades: el look de las pantallas de los
   aviones. La API es casi igual (MapLibre salió de Mapbox).
   Primero se probó su estilo "Standard Satellite" y en el iPad iba trabado: trae relieve
   3D, luces y edificios 3D, y sus fotos satelitales la cuenta las devuelve con 429 (límite
   -1) y las reintenta. Por eso el estilo es nuestro: solo fotos de Esri + nombres y
   límites de Mapbox + globo con atmósfera. Sin relieve: el suelo es plano a propósito. */

// Línea magenta del plan de vuelo del propio MSFS. La dejamos oculta porque se superpone
// con la ruta de la app; el código queda intacto por si algún día la querés de vuelta.
const FPLAN_LINE_VISIBLE=false;

// Fuentes de las etiquetas. Tienen que existir en el servidor de fuentes de Mapbox: las
// "Noto Sans" de antes eran de OpenFreeMap y acá no cargan.
const FUENTE_NEGRITA=['DIN Pro Bold','Arial Unicode MS Bold'];
const FUENTE_MEDIA=['DIN Pro Medium','Arial Unicode MS Regular'];
const FUENTE_ITALICA=['DIN Pro Italic','Arial Unicode MS Regular'];

// Token público de Mapbox (pk.): lo lee app.py de data/mapbox_token.txt (fuera de git,
// el repo es público) y lo deja en window.MAPBOX_TOKEN. Sin token el mapa no carga.
mapboxgl.accessToken=window.MAPBOX_TOKEN||'';
if(!mapboxgl.accessToken) console.error('[mapa] Falta el token de Mapbox: poné tu token pk. en data/mapbox_token.txt');

// ---- Estilo ----
// ---- Hora del sol para la noche real ----
// La del SIMULADOR si hay telemetría (lastState vive en geo-utils.js, que carga después:
// por eso el typeof), si no la del reloj en UTC.
function diaDelAnio(n){ return Math.round((Date.UTC(n.getUTCFullYear(),n.getUTCMonth(),n.getUTCDate())-Date.UTC(n.getUTCFullYear(),0,0))/864e5); }
function horaSol(){
  const s=(typeof lastState!=='undefined' && lastState) || null;
  if(s && s.zulu_time!=null) return {t:s.zulu_time, d:s.zulu_dia||diaDelAnio(new Date())};
  const n=new Date();
  return {t:n.getUTCHours()*3600+n.getUTCMinutes()*60+n.getUTCSeconds(), d:diaDelAnio(n)};
}
// La sombra se redibuja cada 6 min de hora del sim (el sol se corre 1,5°): más seguido
// sería bajar mosaicos de nuevo sin que se note la diferencia.
const NOCHE_PASO_S=360;
function nocheClaveDe(h){ return Math.floor(h.t/NOCHE_PASO_S)*NOCHE_PASO_S+'&d='+h.d; }
// v= sube cada vez que cambia cómo se dibujan: el navegador guarda los mosaicos un día y,
// con la misma URL, seguiría mostrando los viejos.
const NOCHE_VERSION=4;
function nocheUrl(capa,clave){ return location.origin+'/api/noche/'+capa+'/{z}/{x}/{y}.png?v='+NOCHE_VERSION+'&t='+clave; }
// Sombra: un degradé, con zoom 6 alcanza (más cerca Mapbox lo estira). Luces: solo se
// ven de lejos (ver OPAC_LUCES); la NASA llega hasta zoom 8.
const NOCHE_MAXZOOM={sombra:6, luces:8};
let nocheClave=nocheClaveDe(horaSol());
// Las luces de la NASA son de baja resolución: de cerca se ven como manchas (a zoom 11,
// encima de Miami, eran una mancha blanca que tapaba la ciudad). Solo se ven de lejos, a
// pleno hasta zoom 7,5 y se desvanecen hasta zoom 9 (la NASA llega a 8: en el último
// tramo se estiran, pero ya van casi apagadas). Se probó cortar en 4,5 ("desde Colombia
// se ve Venezuela"), 5,5 y 6,5: se apagaban demasiado pronto. Más cerca queda solo la
// sombra de la noche.
// (Se probaron también calles brillando en ámbar de cerca, como alumbrado: quedaban feas
// y se sacaron.)
const OPAC_LUCES=['interpolate',['linear'],['zoom'],7.5,1,9,0];
const LUCES_HASTA_ZOOM=9;

// Nombres en español si Mapbox lo tiene (name_es), si no el local
const nombreEs=['coalesce',['get','name_es'],['get','name']];
const halo={'text-color':'#fff','text-halo-color':'rgba(0,0,0,0.65)','text-halo-width':1.4,'text-halo-blur':0.4};
const style={version:8,
  glyphs:'mapbox://fonts/mapbox/{fontstack}/{range}.pbf',
  sources:{
    sat:{type:'raster',tileSize:256,maxzoom:19,
      tiles:['https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}'],
      attribution:'Imágenes © Esri, Maxar, Earthstar Geographics'},
    mb:{type:'vector',url:'mapbox://mapbox.mapbox-streets-v8'},
    'noche-sombra-a':{type:'raster',tileSize:256,maxzoom:NOCHE_MAXZOOM.sombra,tiles:[nocheUrl('sombra',nocheClave)]},
    'noche-sombra-b':{type:'raster',tileSize:256,maxzoom:NOCHE_MAXZOOM.sombra,tiles:[nocheUrl('sombra',nocheClave)]},
    'noche-luces-a':{type:'raster',tileSize:256,maxzoom:NOCHE_MAXZOOM.luces,tiles:[nocheUrl('luces',nocheClave)],
      attribution:'Luces de ciudades: NASA Black Marble'},
    'noche-luces-b':{type:'raster',tileSize:256,maxzoom:NOCHE_MAXZOOM.luces,tiles:[nocheUrl('luces',nocheClave)]},
  },
  layers:[
    {id:'sat',type:'raster',source:'sat'},
    // Noche real (ver más abajo): sombra y luces de ciudades que arma el servidor
    // (server/noche.py), en dos juegos (a/b) para cruzarlos sin parpadeo al correrse la
    // línea del día.
    {id:'noche-sombra-a',type:'raster',source:'noche-sombra-a',paint:{'raster-opacity':1}},
    {id:'noche-sombra-b',type:'raster',source:'noche-sombra-b',paint:{'raster-opacity':0}},
    // maxzoom en la capa: más cerca no se dibuja ni se piden sus mosaicos
    {id:'noche-luces-a',type:'raster',source:'noche-luces-a',maxzoom:LUCES_HASTA_ZOOM,paint:{'raster-opacity':OPAC_LUCES,'raster-resampling':'linear'}},
    {id:'noche-luces-b',type:'raster',source:'noche-luces-b',maxzoom:LUCES_HASTA_ZOOM,paint:{'raster-opacity':0,'raster-resampling':'linear'}},
    // Límites entre países (no los marítimos): finos y tenues, que no compitan con la ruta
    {id:'limites',type:'line',source:'mb','source-layer':'admin',
      filter:['all',['==',['get','admin_level'],0],['!=',['to-string',['get','maritime']],'true']],
      paint:{'line-color':'rgba(255,255,255,0.45)','line-width':['interpolate',['linear'],['zoom'],2,0.6,8,1.4]}},
    // Océanos y mares, en itálica celeste como en los mapas de cabina
    {id:'lbl-agua',type:'symbol',source:'mb','source-layer':'natural_label',
      filter:['match',['get','class'],['ocean','sea','bay'],true,false],
      layout:{'text-field':nombreEs,'text-font':FUENTE_ITALICA,'text-letter-spacing':0.25,'text-max-width':7,
        'text-size':['interpolate',['linear'],['zoom'],1,11,6,15]},
      paint:{'text-color':'#9fd3ff','text-halo-color':'rgba(0,20,40,0.55)','text-halo-width':1}},
    {id:'lbl-pais',type:'symbol',source:'mb','source-layer':'place_label',maxzoom:7,
      filter:['==',['get','class'],'country'],
      layout:{'text-field':nombreEs,'text-font':FUENTE_NEGRITA,'text-transform':'uppercase','text-letter-spacing':0.12,
        'text-max-width':8,'text-size':['interpolate',['linear'],['zoom'],1,10,6,15],'symbol-sort-key':['get','symbolrank']},
      paint:halo},
    // Departamentos / estados: solo en el rango donde ayudan a ubicarse
    {id:'lbl-estado',type:'symbol',source:'mb','source-layer':'place_label',minzoom:5,maxzoom:8,
      filter:['==',['get','class'],'state'],
      layout:{'text-field':nombreEs,'text-font':FUENTE_MEDIA,'text-transform':'uppercase','text-letter-spacing':0.2,
        'text-size':['interpolate',['linear'],['zoom'],5,9,8,12],'symbol-sort-key':['get','symbolrank'],'text-padding':12},
      paint:Object.assign({},halo,{'text-color':'rgba(255,255,255,0.7)'})},
    // Ciudades: pocas y las importantes. Al principio salían todas (51 a zoom 6) y de cerca
    // casi solo veredas (28 de 33 a zoom 12): mareaba. Ahora nunca veredas (hamlet), pueblos
    // (village) solo muy de cerca, y un tope de importancia que se afloja con el zoom.
    // symbolrank de Mapbox: más bajo = más importante (Medellín 7, Panamá 8, pueblos 12-16).
    {id:'lbl-ciudad',type:'symbol',source:'mb','source-layer':'place_label',minzoom:3,
      filter:['all',['==',['get','class'],'settlement'],
        ['match',['get','type'],['city','town'],true,'village',['>=',['zoom'],12],false],
        ['<=',['get','symbolrank'],['step',['zoom'],7,5,8,7,10,9,12,11,14,13,16]]],
      layout:{'text-field':nombreEs,'text-font':FUENTE_NEGRITA,'text-max-width':8,'symbol-sort-key':['get','symbolrank'],
        'text-padding':10,'text-size':['interpolate',['linear'],['zoom'],3,11,8,14,12,16]},
      paint:halo},
  ],
  // Globo con atmósfera: celeste en el horizonte, espacio oscuro con estrellas
  fog:{'color':'rgb(186,210,235)','high-color':'rgb(36,92,223)','horizon-blend':0.02,
    'space-color':'rgb(11,11,25)','star-intensity':0.6},
};

// projection 'globe': se ve la Tierra al alejarse y se aplana sola al acercarse (a zoom de
// seguimiento es un mapa normal). maxPitch 80: la vista 3D usa 60 y deja margen.
// El logo y el crédito de Mapbox son obligatorios por sus términos: van arriba (abajo
// está el dock), el crédito compacto (una "i" que se despliega).
const map=new mapboxgl.Map({container:'map', style, projection:'globe',
  center:[-75.45,6.28], zoom:12, pitch:60, maxPitch:80, attributionControl:false, logoPosition:'top-left'});
map.addControl(new mapboxgl.AttributionControl({compact:true}),'top-right');

// ---- A qué ritmo se dibuja ----
// Siguiendo al avión la cámara se mueve 30 veces por segundo, pero después de cada movimiento Mapbox sigue dibujando a la
// velocidad de la pantalla (60 o 120) mientras acomoda los letreros: cuadros iguales que solo gastan batería. Si el mapa no lo
// está moviendo un dedo ni una animación, se dibuja a 30. Con el dedo, a toda la velocidad.
// Va en la propia función y no en un `if` aparte porque ventanilla.js la cambia para detener el mapa y después la devuelve.
// La espera se cuenta en cuadros de la pantalla: con setTimeout llegaba siempre uno tarde y el mapa iba a 15, a saltitos. Mapbox
// dibuja un cuadro DESPUÉS de pedírselo, por eso se le pide uno antes (`pasoPantalla` es lo que dura un cuadro aquí; lo
// mide planeFrame, que corre siempre, y va promediado: un solo cuadro lento no puede cambiar el ritmo).
const DIBUJO_MS=32;
let pasoPantalla=16.7, cuadroAntes=0;
function contarCuadro(t){
  if(cuadroAntes && t>cuadroAntes) pasoPantalla+=(Math.min(34,t-cuadroAntes)-pasoPantalla)*0.1;
  cuadroAntes=t;
}
{ const pintar=map.triggerRepaint; let ultimo=-1e9, espera=false;
  const hora=()=>(document.timeline && document.timeline.currentTime) || performance.now();
  map.on('render',()=>{ ultimo=hora(); });
  if(pintar) map.triggerRepaint=function(){
    if(map.isMoving() || hora()-ultimo>=DIBUJO_MS-2) return pintar.call(map);
    if(espera) return;
    espera=true;
    requestAnimationFrame(function mira(t){
      if(map.isMoving() || t-ultimo+pasoPantalla>=DIBUJO_MS-2){ espera=false; pintar.call(map); }
      else requestAnimationFrame(mira);
    });
  }; }
// En cada dibujo, cada marcador (aeropuertos y radioayudas: unas 50) le pregunta al mapa si ya cargó, y el mapa lo averigua
// recorriendo sus 500 fotos. Se averigua una vez y esa respuesta les sirve a todos los de ese dibujo.
{ const poner=map._forceMarkerAndPopupUpdate;
  if(poner) map._forceMarkerAndPopupUpdate=function(...a){
    const ya=map.loaded(); map.loaded=()=>ya;
    try{ return poner.apply(map,a); } finally{ delete map.loaded; }
  }; }

// ---- Noche real ----
// Como el globo de MSFS al elegir aeropuerto: donde es de noche (según la hora del sim)
// el mapa se oscurece y se prenden las luces de las ciudades, con degradé en el atardecer.
// Las imágenes las arma el servidor (server/noche.py). Esto solo:
// - cuando la hora del sim cambia de "paso" (6 min), carga las imágenes nuevas en el
//   juego de capas que no se ve y, cuando terminaron de cargar, cruza las opacidades
//   (300 ms, la transición de Mapbox): así no hay un parpadeo de día cada 6 min;
// - con la altura del sol donde está el avión, oscurece la atmósfera del globo.
// Interruptor "Noche real" del engranaje (tools-ui.js), recordado en el navegador.
let nocheReal=(()=>{ try{ return localStorage.getItem('noche.real')!=='0'; }catch(e){ return true; } })();
let nocheLado='a', nochePendiente=null, nochePendienteT=0, nocheK=-1;

function alturaSolEn(lat,lon,h){
  const decl=23.44*Math.sin(2*Math.PI*(284+h.d)/365), b=2*Math.PI*(h.d-81)/364;
  const ec=9.87*Math.sin(2*b)-7.53*Math.cos(b)-1.5*Math.sin(b);
  const lonSol=-15*(h.t/3600-12+ec/60), r=Math.PI/180;
  const s=Math.sin(lat*r)*Math.sin(decl*r)+Math.cos(lat*r)*Math.cos(decl*r)*Math.cos((lon-lonSol)*r);
  return Math.asin(Math.max(-1,Math.min(1,s)))/r;
}
// 0 de día, 1 de noche cerrada (mismos cortes que las luces en server/noche.py: -5° a -12°)
function cuantaNoche(alt){ const k=Math.max(0,Math.min(1,(-5-alt)/7)); return k*k*(3-2*k); }

const mezclar=(a,b,k)=>'rgb('+a.map((v,i)=>Math.round(v+(b[i]-v)*k)).join(',')+')';
function aplicarCielo(k){
  map.setFog({'color':mezclar([186,210,235],[22,28,44],k), 'high-color':mezclar([36,92,223],[10,16,42],k),
    'horizon-blend':0.02, 'space-color':mezclar([11,11,25],[3,3,10],k), 'star-intensity':0.6+0.3*k});
}

function actualizarNoche(){
  if(!map.getLayer('noche-sombra-a')) return;
  const capas=lado=>['noche-sombra-'+lado,'noche-luces-'+lado];
  const ver=nocheReal?'visible':'none';
  ['a','b'].forEach(l=>capas(l).forEach(id=>{ if(map.getLayoutProperty(id,'visibility')!==ver) map.setLayoutProperty(id,'visibility',ver); }));
  if(!nocheReal){ if(nocheK!==0){ nocheK=0; aplicarCielo(0); } return; }

  const h=horaSol();
  // Lado nuevo ya cargado (o tardando demasiado): se cruzan las opacidades
  if(nochePendiente){
    const listo=capas(nochePendiente).every(id=>map.isSourceLoaded(id));
    if(listo || Date.now()-nochePendienteT>10000){
      capas(nochePendiente).forEach(id=>map.setPaintProperty(id,'raster-opacity',id.indexOf('luces')>=0?OPAC_LUCES:1));
      capas(nocheLado).forEach(id=>map.setPaintProperty(id,'raster-opacity',0));
      nocheLado=nochePendiente; nochePendiente=null;
    }
  } else {
    const clave=nocheClaveDe(h);
    if(clave!==nocheClave){
      nocheClave=clave;
      const otro=nocheLado==='a'?'b':'a';
      map.getSource('noche-sombra-'+otro).setTiles([nocheUrl('sombra',clave)]);
      map.getSource('noche-luces-'+otro).setTiles([nocheUrl('luces',clave)]);
      nochePendiente=otro; nochePendienteT=Date.now();
    }
  }

  // Cielo: según qué tan de noche es donde está el avión (o el centro del mapa)
  const p=(typeof cur!=='undefined' && cur) ? cur : map.getCenter();
  const k=Math.round(cuantaNoche(alturaSolEn(p.lat, p.lng, h))*50)/50;
  if(k!==nocheK){ nocheK=k; aplicarCielo(k); }
}
map.on('style.load',actualizarNoche);
setInterval(actualizarNoche,1500);
function alternarNocheReal(){
  nocheReal=!nocheReal;
  try{ localStorage.setItem('noche.real',nocheReal?'1':'0'); }catch(e){}
  nocheK=-1; actualizarNoche();
  return nocheReal;
}
