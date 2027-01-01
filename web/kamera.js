/* Kameraseite: schickt ihre Anfragen an die Anzeige, im selben Fenster oder vom Handy aus */
/* Alter QR-Code oder Lesezeichen: weiter zur Seite, die nach dem Ausrichten das Menue zeigt */
if(parent===window&&location.hash.length>1)location.replace('fern.html'+location.search+location.hash);
else(()=>{const echt=window.fetch.bind(window),hier=parent!==window&&parent.location.origin==location.origin;
 if(!hier){addEventListener('DOMContentLoaded',()=>{document.getElementById('text').textContent='Öffne diese Seite über den QR-Code auf der Anzeige.';document.querySelector('.k').hidden=true});return}
 const senden=(a,b)=>parent.EasyDarts.kamera(a,b);
 window.fetch=async(a,o={})=>{if(typeof a!='string'||!a.startsWith('api/'))return echt(a,o);
  const r=await senden(a,await alsBytes(o.body));return new Response(r.bytes,{status:r.status})}})();
