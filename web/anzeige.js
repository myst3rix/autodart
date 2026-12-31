/* Ersetzt fuer die Live-Ansicht den Webserver auf dem PC. gast.html ist dieselbe Seite fuer den eingeladenen Freund:
   Er wertet seine eigene Kamera aus, der Spielstand liegt beim Gastgeber */
window.EasyDarts=(()=>{
 const GAST=/\/gast(\.html)?$/.test(location.pathname),gastgeber=GAST?Leitung(location.hash.slice(1)):null;
 const offen=new Map(),echt=window.fetch.bind(window),$=i=>document.getElementById(i),text=b=>new TextDecoder().decode(b),bytes=j=>new TextEncoder().encode(JSON.stringify(j));
 let nr=0,arbeiter=null,letzter=null,strom=null,link='';
 /* Ladescreen: Die Scheibe fuellt sich Feld fuer Feld mit dem Fortschritt. Ohne Fortschritt laeuft ein Licht herum */
 const box=document.createElement('div');box.id='laden';
 const ecke=(g,r)=>{const w=g*Math.PI/180;return`${(r*Math.sin(w)).toFixed(1)} ${(-r*Math.cos(w)).toFixed(1)}`};
 const feld=(i,a,b,f)=>`<path d="M${ecke(i*18-9,a)}A${a} ${a} 0 0 1 ${ecke(i*18+9,a)}L${ecke(i*18+9,b)}A${b} ${b} 0 0 0 ${ecke(i*18-9,b)}Z" fill="${f}"/>`;
 box.innerHTML='<p class="marke" aria-hidden="true">easy<i>darts</i></p><svg viewBox="-175 -175 350 350" aria-hidden="true">'
  +Array.from({length:20},(_,i)=>{const d=i%2==0,f=d?'#cf3a32':'#23834f',g=d?'#2a2e40':'#ecdfc0';return`<g style="--i:${i}">${feld(i,18,98,g)+feld(i,99,107,f)+feld(i,108,161,g)+feld(i,162,170,f)}</g>`}).join('')
  +'<circle r="16" fill="#23834f"/><circle r="6.5" fill="#cf3a32"/></svg><b class="zahl" aria-hidden="true"></b><p role="status"></p>';
 const zeigeBox=art=>{box.className=art;if(!box.isConnected)document.body.append(box)};
 const sage=(t,art='meldung')=>{zeigeBox(art);const p=box.querySelector('[role=status]');if(p.textContent!=t)p.textContent=t};
 let geladen=0,zeiger=0;
 function fortschritt(){const f=box.querySelectorAll('g');f.forEach((g,i)=>g.classList.toggle('an',i<Math.round(zeiger*20)));box.querySelector('b').textContent=Math.floor(zeiger*100)+' %'}
 /* Das Laden zaehlt bis 85 %. Wie lange das Starten danach dauert, weiss niemand genau: der Rest wird immer langsamer */
 function ladescreen(){sage('Wird geladen','balken');fortschritt();const uhr=setInterval(()=>{if(box.className!='balken'){clearInterval(uhr);return}
  if(geladen<1)zeiger=Math.max(zeiger,geladen*.85);else{zeiger=Math.max(zeiger,.85)+(.99-Math.max(zeiger,.85))*.04;sage('Gleich geht’s los','balken')}fortschritt()},100)}
 function fertigGeladen(){if(!box.isConnected||box.className=='weg')return;if(box.className=='balken'){zeiger=1;fortschritt()}box.className='weg';setTimeout(()=>{if(box.className=='weg')box.remove()},450)}
 const anfrage=(weg,koerper,vomFreund)=>new Promise((ok,nein)=>{if(!arbeiter)return nein(new Error('nicht gestartet'));offen.set(++nr,ok);arbeiter.postMessage({nr,weg,koerper,vomFreund})});
 const antwort=r=>new Response(r.bytes,{status:r.status,headers:{'Content-Type':r.typ||'application/json'}});

 /* Freund: Spielstand und Aktionen gehen zum Gastgeber, der Zustand der Kamera kommt von hier */
 let lokal=null,ersterStand=false;
 /* Die eigene Kamera kennt nur dieser Browser, die Meldungen zum Korrigieren mit dem Finger kommen vom Gastgeber */
 const mitMeldung=(k,g)=>({...k,meldung:g.meldung,pruefen:g.pruefen,feld:g.feld});
 async function vomGastgeber(a,b){const r=await gastgeber(a,b);if(!a.startsWith('stand')||r.status!=200)return antwort(r);
  const s=JSON.parse(text(r.bytes));if(lokal)s.kamera=mitMeldung(lokal.kamera,s.kamera);if(!ersterStand){ersterStand=true;fertigGeladen()}return antwort({status:200,bytes:bytes(s)})}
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

 function liefern(){if(!letzter)return;const s=JSON.parse(letzter);if(GAST){lokal=s;if(typeof S!='undefined'&&S){S.kamera=mitMeldung(s.kamera,S.kamera);kameraZeigen()}return}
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
  arbeiter=new Worker('arbeiter.js',{type:'module',name:GAST?'gast':'anzeige'});
  arbeiter.onerror=()=>sage('EasyDarts ließ sich nicht starten. Bitte einen aktuellen Browser verwenden (Chrome, Edge, Firefox oder Safari).');
  arbeiter.onmessage=({data:d})=>{if(d.geladen!=null)geladen=d.geladen;else if(d.stand){letzter=d.stand;liefern()}else if(d.fehler)sage('EasyDarts ließ sich nicht starten. Bitte die Seite neu laden. ('+d.fehler.slice(-200)+')');
   else{const f=offen.get(d.nr);offen.delete(d.nr);f&&f(d)}};
  koppeln()}
 /* Handy als Kamera: Der Schluessel im QR-Code bleibt gleich, damit das Handy nach dem Neuladen wieder findet */
 function koppeln(){const fach=GAST?'easydartsGastSchluessel':'easydartsSchluessel';let id;try{id=localStorage[fach]}catch(e){}
  if(!id){id='easydarts-'+[...crypto.getRandomValues(new Uint8Array(16))].map(x=>x.toString(16).padStart(2,'0')).join('');try{localStorage[fach]=id}catch(e){}}
  const ziel=new URL('kamera.html'+location.search+'#'+id,location.href).href,hinweis=t=>{$('scan').textContent=t};
  Gegenstelle(id,(weg,b)=>/^api\/(bild|erkennen|kalibrieren|leer)(\?|$)/.test(weg)?kamera(weg,b):null,
   ()=>{link=ziel;hinweis('Mit dem Handy scannen, am besten im gleichen WLAN.');liefern();qr($('kqr'),ziel)},
   ()=>hinweis('Das Handy lässt sich gerade nicht verbinden, neuer Versuch läuft. Die Kamera auf diesem Gerät geht trotzdem.'))}
 /* Kamera auf demselben Geraet: gross zum Ausrichten, danach klein in der Ecke */
 function kameraHier(){let k=$('hier');if(k){k.className='';return}
  k=document.createElement('div');k.id='hier';const f=document.createElement('iframe');f.src='kamera.html';f.allow='camera; screen-wake-lock';f.title='Kamera';
  const l=document.createElement('div'),klein=document.createElement('button'),zu=document.createElement('button');klein.textContent='Zum Spielstand';zu.textContent='Kamera ausschalten';
  klein.className='haupt';klein.onclick=()=>k.className='klein';zu.onclick=()=>k.remove();l.append(klein,zu);
  const gross=document.createElement('button');gross.className='gross';gross.setAttribute('aria-label','Kamera groß zeigen');gross.onclick=()=>k.className='';
  k.append(l,f,gross);document.body.append(k)}
 addEventListener('DOMContentLoaded',()=>{const h=$('hierkamera');h.hidden=false;h.onclick=e=>{e.preventDefault();kameraHier()};
  /* Zwei offene Fenster wuerden sich gegenseitig die Spielstaende ueberschreiben */
  if(GAST||!navigator.locks)return starten();
  navigator.locks.request('easydarts',{ifAvailable:true},s=>{if(s){starten();return new Promise(()=>{})}
   sage('EasyDarts ist schon in einem anderen Fenster offen. Sobald du es schließt, geht es hier weiter.');
   navigator.locks.request('easydarts',()=>location.reload())})});
 return{kamera,bild,qr}})();
