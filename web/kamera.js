/* Kameraseite: schickt ihre Anfragen an die Anzeige, im selben Fenster oder vom Handy aus */
(()=>{const echt=window.fetch.bind(window),hier=parent!==window&&parent.location.origin==location.origin,id=location.hash.slice(1);
 if(!hier&&!id){addEventListener('DOMContentLoaded',()=>{document.getElementById('text').textContent='Öffne diese Seite über den QR-Code auf der Anzeige.';document.querySelector('.k').hidden=true});return}
 const senden=hier?(a,b)=>parent.EasyDarts.kamera(a,b):Leitung(id);
 window.fetch=async(a,o={})=>{if(typeof a!='string'||!a.startsWith('api/'))return echt(a,o);
  const r=await senden(a,await alsBytes(o.body));return new Response(r.bytes,{status:r.status})}})();
