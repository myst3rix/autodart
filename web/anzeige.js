/* Ersetzt fuer die Live-Ansicht den Webserver auf dem PC. gast.html ist dieselbe Seite fuer den eingeladenen Freund:
   Er wertet seine eigene Kamera aus, der Spielstand liegt beim Gastgeber.
   fern.html und ferngast.html sind dieselben Seiten auf dem Handy, das den QR-Code gescannt hat: Kamera und Fernbedienung.
   Dort rechnet nichts, alles geht an die Anzeige */
function ladeseite(){
 /* Ladescreen: Die Scheibe fuellt sich Feld fuer Feld mit dem Fortschritt. Ohne Fortschritt laeuft ein Licht herum */
 const box=document.createElement('div');box.id='laden';
 const ecke=(g,r)=>{const w=g*Math.PI/180;return`${(r*Math.sin(w)).toFixed(1)} ${(-r*Math.cos(w)).toFixed(1)}`};
 const feld=(i,a,b,f)=>`<path d="M${ecke(i*18-9,a)}A${a} ${a} 0 0 1 ${ecke(i*18+9,a)}L${ecke(i*18+9,b)}A${b} ${b} 0 0 0 ${ecke(i*18-9,b)}Z" fill="${f}"/>`;
 box.innerHTML='<p class="marke" aria-hidden="true">easy<i>darts</i></p><svg viewBox="-175 -175 350 350" aria-hidden="true">'
  +Array.from({length:20},(_,i)=>{const d=i%2==0,f=d?'#ff2e88':'#10b981',g=d?'#2a2e40':'#dedbc9';return`<g style="--i:${i}">${feld(i,18,98,g)+feld(i,99,107,f)+feld(i,108,161,g)+feld(i,162,170,f)}</g>`}).join('')
  +'<circle r="16" fill="#10b981"/><circle r="6.5" fill="#ff2e88"/></svg><b class="zahl" aria-hidden="true"></b><p role="status"></p>';
 const zeigeBox=art=>{box.className=art;if(!box.isConnected)document.body.append(box)};
 const sage=(t,art='meldung')=>{zeigeBox(art);const p=box.querySelector('[role=status]');if(p.textContent!=t)p.textContent=t};
 let geladen=0,zeiger=0;
 function fortschritt(){const f=box.querySelectorAll('g');f.forEach((g,i)=>g.classList.toggle('an',i<Math.round(zeiger*20)));box.querySelector('b').textContent=Math.floor(zeiger*100)+' %'}
 /* Das Laden zaehlt bis 85 %. Wie lange das Starten danach dauert, weiss niemand genau: der Rest wird immer langsamer */
 function ladescreen(){sage('Wird geladen','balken');fortschritt();const uhr=setInterval(()=>{if(box.className!='balken'){clearInterval(uhr);return}
  if(geladen<1)zeiger=Math.max(zeiger,geladen*.85);else{zeiger=Math.max(zeiger,.85)+(.99-Math.max(zeiger,.85))*.04;sage('Gleich geht’s los','balken')}fortschritt()},100)}
 function fertigGeladen(){if(!box.isConnected||box.className=='weg')return;if(box.className=='balken'){zeiger=1;fortschritt()}box.className='weg';setTimeout(()=>{if(box.className=='weg')box.remove()},450)}
 return{sage,ladescreen,fertigGeladen,laden:f=>{geladen=f}}}
/* Handy am QR-Code: Der Schluessel aus der Adresse wird gemerkt, denn die Startseite braucht das # fuer ihre Ansichten */
function fernbedienung(){const{sage,fertigGeladen}=ladeseite();let id=location.hash.slice(1);
 try{if(/^easydarts-/.test(id))sessionStorage.easydartsFernId=localStorage.easydartsFernId=id;else id=sessionStorage.easydartsFernId||localStorage.easydartsFernId||''}catch(e){}
 if(location.hash.startsWith('#easydarts-'))history.replaceState(null,'',location.pathname+location.search+'#kamera');
 if(!id){addEventListener('DOMContentLoaded',()=>sage('Scanne den QR-Code auf der Anzeige.'));return{}}
 const leitung=Leitung(id),echt=window.fetch.bind(window);let da=false;
 const antwort=(b,status=200,typ='application/json')=>new Response(b,{status,headers:{'Content-Type':typ}});
 async function stand(nr){const r=await leitung('eigenes/stand?nr='+nr);if(r.status!=200)throw new Error('kein Stand');
  /* Ein alter QR-Code verraet nicht, ob die Anzeige dem Gastgeber oder dem Freund gehoert, ihr Stand schon */
  const j=JSON.parse(new TextDecoder().decode(r.bytes)),seite=j.stand.online?'fern':'ferngast';
  if(!location.pathname.replace('.html','').endsWith('/'+seite)){location.replace(seite+'.html'+location.search+'#'+id);return new Promise(()=>{})}
  if(!da){da=true;fertigGeladen()}return j}
 window.fetch=async(a,o={})=>{if(typeof a!='string'||!/^(api\/|stand\?)/.test(a))return echt(a,o);
  if(a.startsWith('stand?')){const j=await stand(a.split('=')[1]);return antwort(JSON.stringify({...j.stand,nr:j.nr}))}
  const r=await leitung(a,await alsBytes(o.body));return antwort(r.bytes,r.status,r.typ||undefined)};
 window.EventSource=class{constructor(){(async()=>{let nr=-1;for(;;){try{const j=await stand(nr);if(j.nr!=nr){nr=j.nr;this.onmessage({data:JSON.stringify(j.stand)})}}
  catch(e){if(da&&this.onerror)this.onerror(e);await new Promise(r=>setTimeout(r,1000))}}})()}};
 async function bild(img,weg,koerper){if(img.laedt)return;img.laedt=true;
  try{const r=await leitung(weg,koerper);if(r.status==200){const alt=img.src;img.src=URL.createObjectURL(new Blob([r.bytes],{type:r.typ}));if(alt.startsWith('blob:'))setTimeout(()=>URL.revokeObjectURL(alt),1000)}}catch(e){}
  finally{img.laedt=false}}
 addEventListener('DOMContentLoaded',()=>{if(!da)sage('Verbinde mit der Anzeige','kreist');
  setTimeout(()=>{if(!da)sage('Noch keine Verbindung. Ist EasyDarts auf dem anderen Gerät offen? Es wird weiter versucht.')},20000)});
 return{kamera:leitung,bild,qr:(img,ziel)=>bild(img,'qr.svg',new TextEncoder().encode(ziel))}}
window.EasyDarts=(()=>{
 const FERN=/\/fern(gast)?(\.html)?$/.test(location.pathname),GAST=/\/(fern)?gast(\.html)?$/.test(location.pathname);
 if(FERN)return fernbedienung();
 const gastgeber=GAST?Leitung(location.hash.slice(1)):null;
 const offen=new Map(),echt=window.fetch.bind(window),$=i=>document.getElementById(i),text=b=>new TextDecoder().decode(b),bytes=j=>new TextEncoder().encode(JSON.stringify(j));
 let nr=0,arbeiter=null,letzter=null,strom=null,link='';
 const{sage,ladescreen,fertigGeladen,laden}=ladeseite();
 const anfrage=(weg,koerper,vomFreund)=>new Promise((ok,nein)=>{if(!arbeiter)return nein(new Error('nicht gestartet'));offen.set(++nr,ok);arbeiter.postMessage({nr,weg,koerper,vomFreund})});
 const antwort=r=>new Response(r.bytes,{status:r.status,headers:{'Content-Type':r.typ||'application/json'}});

 /* Freund: Spielstand und Aktionen gehen zum Gastgeber, der Zustand der Kamera kommt von hier */
 let lokal=null,ersterStand=false;
 async function vomGastgeber(a,b){const r=await gastgeber(a,b);if(!a.startsWith('stand')||r.status!=200)return antwort(r);
  const s=JSON.parse(text(r.bytes));if(lokal)s.kamera=lokal.kamera;if(!ersterStand){ersterStand=true;fertigGeladen()}return antwort({status:200,bytes:bytes(s)})}
 window.fetch=async(a,o={})=>{if(typeof a!='string'||!/^(api\/|stand\?)/.test(a))return echt(a,o);
  const b=await alsBytes(o.body);return GAST?vomGastgeber(a,b):antwort(await anfrage(a,b))};
 const ereignisse=[];let befehl=0,zuletzt=0;
 async function bildVomFreund(jpg){const e=JSON.parse(text((await anfrage('eigenes/bild',jpg)).bytes));
  if(e.ereignis){zuletzt=Math.max(zuletzt+1,Date.now());ereignisse.push({nr:zuletzt,...e.ereignis})}
  let r;try{r=await gastgeber('api/bild',bytes({...e,ereignis:ereignisse[0]||null}));if(r.status!=200)throw 0}
  catch(x){return{status:200,bytes:bytes({status:e.status,text:'Keine Verbindung zu deinem Freund. Neuer Versuch läuft ...',name:'',darts:[]})}}
  ereignisse.shift();const j=JSON.parse(text(r.bytes));
  if(j.befehl[0]!=befehl){befehl=j.befehl[0];await anfrage('eigenes/ziehen',bytes(j.befehl[1]))}
  return r}
 const kamera=(weg,b)=>GAST&&weg=='api/bild'?bildVomFreund(b):anfrage(weg,b);

 function liefern(){if(!letzter)return;const s=JSON.parse(letzter);if(GAST){lokal=s;if(typeof S!='undefined'&&S){S.kamera=s.kamera;kameraZeigen()}return}
  einladen(s.online);if(!strom||!strom.onmessage)return;s.kamera.adresse=link;fertigGeladen();strom.onmessage({data:JSON.stringify(s)})}
 window.EventSource=class{constructor(){strom=this;setTimeout(liefern)}};
 async function bild(img,weg,koerper){if(img.laedt)return;img.laedt=true;
  try{const r=await anfrage(weg,koerper);if(r.status==200){const alt=img.src;img.src=URL.createObjectURL(new Blob([r.bytes],{type:r.typ}));if(alt.startsWith('blob:'))setTimeout(()=>URL.revokeObjectURL(alt),1000)}}
  finally{img.laedt=false}}
 const qr=(img,ziel)=>bild(img,'qr.svg',new TextEncoder().encode(ziel));

 /* Gastgeber: Solange die Einladung laeuft, ist dieser Browser unter ihrem Schluessel erreichbar */
 let runde=null,rundeCode='';
 function einladen(o){if(o.code==rundeCode)return;if(runde)runde.schliessen();runde=null;rundeCode=o.code;if(!o.code)return;
  runde=Gegenstelle(o.code,(weg,b)=>anfrage(weg,b,true),()=>anfrage('online/bereit',new TextEncoder().encode(new URL('gast.html'+location.search+'#'+o.code,location.href).href)),()=>{})}

 function starten(){if(GAST)sage('Verbinde mit deinem Freund','kreist');else ladescreen();
  if(GAST)setTimeout(()=>{if(!ersterStand)sage('Noch keine Verbindung zu deinem Freund. Ist EasyDarts bei ihm offen und der Link noch aktuell? Es wird weiter versucht.')},20000);
  arbeiter=new Worker('arbeiter.js?v='+WEBVERSION,{type:'module',name:GAST?'gast':'anzeige'});
  arbeiter.onerror=()=>sage('EasyDarts ließ sich nicht starten. Bitte einen aktuellen Browser verwenden (Chrome, Edge, Firefox oder Safari).');
  arbeiter.onmessage=({data:d})=>{if(d.geladen!=null)laden(d.geladen);else if(d.stand){letzter=d.stand;liefern()}else if(d.fehler)sage('EasyDarts ließ sich nicht starten. Bitte die Seite neu laden. ('+d.fehler.slice(-200)+')');
   else{const f=offen.get(d.nr);offen.delete(d.nr);f&&f(d)}};
  koppeln()}
 /* Das gekoppelte Handy bedient das Spiel mit. Es bekommt genau den Stand, den diese Seite zeigt */
 let fernStand='',fernNr=Date.now();
 async function vomHandy(weg,b){
  if(weg.startsWith('eigenes/stand?nr=')){const nr=+weg.split('=')[1];
   for(let i=0;i<50;i++){if(typeof S!='undefined'&&S){const s=JSON.stringify(S);if(s!=fernStand){fernStand=s;fernNr++}if(fernNr!=nr)break}await new Promise(r=>setTimeout(r,200))}
   return fernStand?{status:200,bytes:bytes({nr:fernNr,stand:JSON.parse(fernStand)})}:{status:503,bytes:bytes(null)}}
  if(weg=='qr.svg'||weg=='bild.jpg')return anfrage(weg,b);
  if(/^api\/(spiel|aktion|online|menue|beitreten)$/.test(weg)){const r=await window.fetch(weg,{method:'POST',body:b});return{status:r.status,typ:'application/json',bytes:await alsBytes(await r.blob())}}
  return{status:404,bytes:bytes(null)}}
 /* Handy als Kamera: Der Schluessel im QR-Code bleibt gleich, damit das Handy nach dem Neuladen wieder findet */
 function koppeln(){const fach=GAST?'easydartsGastSchluessel':'easydartsSchluessel';let id;try{id=localStorage[fach]}catch(e){}
  if(!id){id='easydarts-'+[...crypto.getRandomValues(new Uint8Array(16))].map(x=>x.toString(16).padStart(2,'0')).join('');try{localStorage[fach]=id}catch(e){}}
  const ziel=new URL((GAST?'ferngast':'fern')+'.html'+location.search+'#'+id,location.href).href,hinweis=t=>{$('scan').textContent=t};
  Gegenstelle(id,(weg,b)=>/^api\/(bild|erkennen|kalibrieren|leer)(\?|$)/.test(weg)?kamera(weg,b):vomHandy(weg,b),
   ()=>{link=ziel;hinweis('Mit dem Handy scannen, am besten im gleichen WLAN.');liefern();qr($('kqr'),ziel)},
   ()=>hinweis('Das Handy lässt sich gerade nicht verbinden, neuer Versuch läuft. Die Kamera auf diesem Gerät geht trotzdem.'))}
 addEventListener('DOMContentLoaded',()=>{
  /* Zwei offene Fenster wuerden sich gegenseitig die Spielstaende ueberschreiben */
  if(GAST||!navigator.locks)return starten();
  navigator.locks.request('easydarts',{ifAvailable:true},s=>{if(s){starten();return new Promise(()=>{})}
   sage('EasyDarts ist schon in einem anderen Fenster offen. Sobald du es schließt, geht es hier weiter.');
   navigator.locks.request('easydarts',()=>location.reload())})});
 return{kamera,bild,qr}})();
