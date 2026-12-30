/* Kameraseite: schickt ihre Anfragen an die Anzeige, im selben Fenster oder vom Handy aus */
(()=>{const echt=window.fetch.bind(window),offen=new Map();let nr=0,peer=null,leitung=null;
 const hier=parent!==window&&parent.location.origin==location.origin,id=location.hash.slice(1);
 function verbinden(){if(!peer||peer.destroyed){peer=new Peer(VERMITTLER);peer.on('open',verbinden);peer.on('error',()=>{leitung=null});peer.on('disconnected',()=>{if(!peer.destroyed)peer.destroy()});return}
  if(!peer.open||leitung)return;const c=leitung=peer.connect(id,{reliable:true});
  const weg=()=>{if(leitung==c)leitung=null};c.on('close',weg);c.on('error',weg);setTimeout(()=>{if(!c.open){c.close();weg()}},10000);
  c.on('data',d=>{const f=offen.get(d.nr);offen.delete(d.nr);f&&f(d)})}
 function senden(weg,koerper){return new Promise((ok,nein)=>{if(!leitung||!leitung.open){verbinden();return nein(new Error('keine Verbindung'))}
  const n=++nr,c=leitung;offen.set(n,ok);c.send({nr:n,weg,koerper});
  setTimeout(()=>{if(offen.delete(n)){c.close();if(leitung==c)leitung=null;nein(new Error('keine Antwort'))}},20000)})}
 window.fetch=async(a,o={})=>{if(typeof a!='string'||!a.startsWith('api/'))return echt(a,o);
  const b=o.body==null?null:new Uint8Array(await new Response(o.body).arrayBuffer());
  const r=await(hier?parent.EasyDartsAnfrage(a,b):senden(a,b));return new Response(r.bytes,{status:r.status})};
 if(hier)return;
 if(!id){addEventListener('DOMContentLoaded',()=>{document.getElementById('text').textContent='Öffne diese Seite über den QR-Code auf der Anzeige.';document.querySelector('.k').hidden=true});return}
 verbinden();setInterval(verbinden,3000)})();
