/* Ersetzt fuer die Live-Ansicht den Webserver auf dem PC */
const EasyDarts=(()=>{
 const offen=new Map(),echt=window.fetch.bind(window),VOM_HANDY=/^api\/(bild|erkennen|kalibrieren|leer)(\?|$)/;
 let nr=0,arbeiter=null,letzter=null,strom=null,link='';
 const box=document.createElement('div');box.id='laden';box.setAttribute('role','status');
 const sage=t=>{box.textContent=t;if(!box.isConnected)document.body.append(box)};
 const anfrage=(weg,koerper)=>new Promise((ok,nein)=>{if(!arbeiter)return nein(new Error('nicht gestartet'));offen.set(++nr,ok);arbeiter.postMessage({nr,weg,koerper})});
 const alsBytes=async b=>b==null?null:new Uint8Array(await new Response(b).arrayBuffer());
 window.fetch=async(a,o={})=>{if(typeof a!='string'||!a.startsWith('api/'))return echt(a,o);
  const r=await anfrage(a,await alsBytes(o.body));return new Response(r.bytes,{status:r.status,headers:{'Content-Type':r.typ}})};
 const liefern=()=>{if(!letzter||!strom||!strom.onmessage)return;const s=JSON.parse(letzter);s.kamera.adresse=link;box.remove();strom.onmessage({data:JSON.stringify(s)})};
 window.EventSource=class{constructor(){strom=this;setTimeout(liefern)}};
 async function bild(img,weg,koerper){if(img.laedt)return;img.laedt=true;
  try{const r=await anfrage(weg,koerper);if(r.status==200){const alt=img.src;img.src=URL.createObjectURL(new Blob([r.bytes],{type:r.typ}));if(alt.startsWith('blob:'))setTimeout(()=>URL.revokeObjectURL(alt),1000)}}
  finally{img.laedt=false}}
 function starten(){sage('EasyDarts wird geladen. Beim ersten Mal sind das etwa 25 MB, danach geht es schneller.');
  arbeiter=new Worker('arbeiter.js',{type:'module'});
  arbeiter.onerror=()=>sage('EasyDarts ließ sich nicht starten. Bitte einen aktuellen Browser verwenden (Chrome, Edge, Firefox oder Safari).');
  arbeiter.onmessage=({data:d})=>{if(d.stand){letzter=d.stand;liefern()}else if(d.fehler)sage('EasyDarts ließ sich nicht starten. Bitte die Seite neu laden. ('+d.fehler.slice(-200)+')');
   else{const f=offen.get(d.nr);offen.delete(d.nr);f&&f(d)}};
  koppeln()}
 /* Handy als Kamera: Der Schluessel im QR-Code bleibt gleich, damit das Handy nach dem Neuladen wieder findet */
 function koppeln(){let id;try{id=localStorage.easydartsSchluessel}catch(e){}
  if(!id){id='easydarts-'+[...crypto.getRandomValues(new Uint8Array(16))].map(x=>x.toString(16).padStart(2,'0')).join('');try{localStorage.easydartsSchluessel=id}catch(e){}}
  const ziel=new URL('kamera.html'+location.search+'#'+id,location.href).href;
  const hinweis=t=>{document.getElementById('scan').textContent=t};
  let fertig=false;(function neu(){const p=new Peer(id,VERMITTLER);
   p.on('open',()=>{link=ziel;hinweis('Mit dem Handy scannen, am besten im gleichen WLAN.');liefern();if(!fertig){fertig=true;bild(document.getElementById('kqr'),'qr.svg',new TextEncoder().encode(ziel))}});
   p.on('disconnected',()=>setTimeout(()=>{if(!p.destroyed)p.reconnect()},3000));
   p.on('error',e=>{if(e.type=='peer-unavailable'||e.type=='webrtc')return;if(!fertig)hinweis('Das Handy lässt sich gerade nicht verbinden, neuer Versuch läuft. Die Kamera auf diesem Gerät geht trotzdem.');
    if(p.destroyed||!p.open){p.destroy();setTimeout(neu,4000)}});
   p.on('connection',c=>c.on('data',async d=>{if(!d||typeof d.weg!='string'||!VOM_HANDY.test(d.weg))return;
    const r=await anfrage(d.weg,d.koerper?new Uint8Array(d.koerper):null);if(c.open)c.send({nr:d.nr,status:r.status,bytes:r.bytes})}))})()}
 /* Kamera auf demselben Geraet: gross zum Ausrichten, danach klein in der Ecke */
 function kameraHier(){let k=document.getElementById('hier');if(k){k.className='';return}
  k=document.createElement('div');k.id='hier';const f=document.createElement('iframe');f.src='kamera.html';f.allow='camera; screen-wake-lock';f.title='Kamera';
  const l=document.createElement('div'),klein=document.createElement('button'),zu=document.createElement('button');klein.textContent='Zum Spielstand';zu.textContent='Kamera ausschalten';
  klein.className='haupt';klein.onclick=()=>k.className='klein';zu.onclick=()=>k.remove();l.append(klein,zu);
  const gross=document.createElement('button');gross.className='gross';gross.setAttribute('aria-label','Kamera groß zeigen');gross.onclick=()=>k.className='';
  k.append(l,f,gross);document.body.append(k)}
 addEventListener('DOMContentLoaded',()=>{const h=document.getElementById('hierkamera');h.hidden=false;h.onclick=e=>{e.preventDefault();kameraHier()};
  /* Zwei offene Fenster wuerden sich gegenseitig die Spielstaende ueberschreiben */
  if(!navigator.locks)return starten();
  navigator.locks.request('easydarts',{ifAvailable:true},s=>{if(s){starten();return new Promise(()=>{})}
   sage('EasyDarts ist schon in einem anderen Fenster offen. Sobald du es schließt, geht es hier weiter.');
   navigator.locks.request('easydarts',()=>location.reload())})});
 window.EasyDartsAnfrage=anfrage;return{bild}})();
