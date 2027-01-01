/* Geraete verbinden sich direkt (WebRTC). Der Vermittler bringt sie nur zusammen, Bilder sieht er nie */
const VERMITTLER=(()=>{const p=new URLSearchParams(location.search).get('vermittler');
 return p&&/^(localhost|127\.)/.test(location.hostname)?{host:'localhost',port:+p,path:'/',secure:false}:{}})();
const alsBytes=async b=>b==null?null:new Uint8Array(await new Response(b).arrayBuffer());

/* Wartet unter einem festen Schluessel auf Anfragen. antworten(weg, bytes) liefert {status, bytes} oder nichts */
function Gegenstelle(id,antworten,bereit,fehler){let p,zu=false,fertig=false;
 (function neu(){if(zu)return;p=new Peer(id,VERMITTLER);const ich=p;
  p.on('open',()=>{if(!fertig){fertig=true;bereit()}});
  p.on('disconnected',()=>setTimeout(()=>{if(!ich.destroyed)ich.reconnect()},3000));
  p.on('error',e=>{if(e.type=='peer-unavailable'||e.type=='webrtc')return;if(!fertig)fehler();if(ich.destroyed||!ich.open){ich.destroy();setTimeout(neu,4000)}});
  p.on('connection',c=>c.on('data',async d=>{if(!d||typeof d.weg!='string')return;
   const r=await antworten(d.weg,d.koerper?new Uint8Array(d.koerper):null);if(r&&c.open)c.send({nr:d.nr,status:r.status,typ:r.typ,bytes:r.bytes})}))})();
 addEventListener('pagehide',()=>{if(p)p.destroy()});addEventListener('pageshow',e=>{if(e.persisted)location.reload()});
 return{schliessen(){zu=true;p.destroy()}}}

/* Das andere Ende: verbindet sich mit dem Schluessel und versucht es nach jedem Abbruch von selbst wieder */
function Leitung(id){const offen=new Map();let nr=0,peer=null,leitung=null;
 function verbinden(){if(!peer||peer.destroyed){peer=new Peer(VERMITTLER);const ich=peer;peer.on('open',verbinden);peer.on('error',()=>{leitung=null});peer.on('disconnected',()=>{if(!ich.destroyed&&!(leitung&&leitung.open))ich.destroy()});return}
  if(leitung)return;if(peer.disconnected){peer.destroy();return}if(!peer.open)return;const c=leitung=peer.connect(id,{reliable:true});
  /* Offene Anfragen gleich aufgeben, sonst wartet das Handy nach einem Neuladen der Anzeige bis zu 20 Sekunden */
  const weg=()=>{if(leitung==c)leitung=null;for(const[n,f]of offen)if(f.c==c){offen.delete(n);f.nein(new Error('getrennt'))}};c.on('close',weg);c.on('error',weg);setTimeout(()=>{if(!c.open){c.close();weg()}},10000);
  c.on('data',d=>{const f=offen.get(d.nr);offen.delete(d.nr);f&&f.ok(d)})}
 verbinden();setInterval(verbinden,3000);
 return(weg,koerper)=>new Promise((ok,nein)=>{if(!leitung||!leitung.open)return nein(new Error('keine Verbindung'));
  const n=++nr,c=leitung;offen.set(n,{ok,nein,c});c.send({nr:n,weg,koerper});
  setTimeout(()=>{if(offen.delete(n)){c.close();if(leitung==c)leitung=null;nein(new Error('keine Antwort'))}},20000)})}
