/* Browser heben die Seite bis zu zehn Minuten auf. Liegt auf der Website schon eine neuere Fassung, wird sie geladen.
   Das v in der Adresse umgeht den Zwischenspeicher und verschwindet gleich wieder */
(()=>{const ziel=new URL(location.href),schon=ziel.searchParams.get('v');
 if(schon){ziel.searchParams.delete('v');history.replaceState(null,'',ziel.href)}
 const pruefen=async frei=>{try{const r=await fetch('version.txt?'+Date.now(),{cache:'no-store'}),v=r.ok?(await r.text()).trim():'';
  if(!v||v==WEBVERSION||v==schon||!frei())return;ziel.hash=frei==immer?ziel.hash:location.hash;ziel.searchParams.set('v',v);location.replace(ziel.href)}catch(e){}};
 const immer=()=>true,ruhe=()=>ansicht==''&&!GAST&&!kam&&!S.kamera.an&&S.online.status=='aus';
 pruefen(immer);
 /* Ein lange offener Tab holt die neue Fassung, sobald man zurueckkommt und gerade nichts laeuft */
 document.addEventListener('visibilitychange',()=>{if(!document.hidden)pruefen(ruhe)})})()
