/* Kameraseite: schickt ihre Anfragen an die Anzeige, im selben Fenster, aus einem zweiten Tab oder vom Handy aus */
(()=>{const echt=window.fetch.bind(window),id=location.hash.slice(1),
  nah=w=>{try{return w&&w!==window&&w.location.origin==location.origin}catch(e){return false}},hier=nah(parent)?parent:!id&&nah(opener)?opener:null;
 if(!hier&&!id){addEventListener('DOMContentLoaded',()=>{document.getElementById('text').textContent='Öffne diese Seite über die Anzeige: per QR-Code oder über „Webcam in neuem Tab öffnen“.';document.querySelector('.k').hidden=true});return}
 /* Wird die Anzeige neu geladen oder geschlossen, kommt auf offene Anfragen keine Antwort mehr */
 const direkt=(a,b)=>new Promise((ok,nein)=>{const ziel=hier.EasyDarts,weg=()=>{clearInterval(t);nein(new Error('keine Anzeige'))};
  const t=setInterval(()=>{let da=false;try{da=!hier.closed&&hier.EasyDarts===ziel}catch(e){}if(!da)weg()},500);
  if(!ziel)return weg();ziel.kamera(a,b).then(r=>{clearInterval(t);ok(r)},weg)});
 const senden=hier?direkt:Leitung(id);
 window.fetch=async(a,o={})=>{if(typeof a!='string'||!a.startsWith('api/'))return echt(a,o);
  const r=await senden(a,await alsBytes(o.body));return new Response(r.bytes,{status:r.status})}})();
