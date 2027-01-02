/* Passwort vor jeder Seite der Website. Die Seite hat keinen Server: Das haelt Besucher ab, ist aber kein Schutz fuer Geheimes.
   Hier steht nur der Hash, das Passwort selbst gehoert nicht ins Repository. Neues Passwort: SALZ und HASH ersetzen, beides liefert
   python -c "import hashlib,os,getpass;s=os.urandom(16);print(s.hex(),hashlib.pbkdf2_hmac('sha256',getpass.getpass().encode(),s,600000).hex())"
   Danach fragt die Seite auf jedem Geraet neu */
(()=>{const SALZ='036a04cbd191806e1403a9a85f29e240',HASH='1e4dd7f8ee3e31a1d1682530e993b69bdab9661563b55841231bce718fff971a',FACH='easydartsPasswort';
 const gemerkt=()=>{try{return localStorage[FACH]==HASH}catch(e){return false}};
 if(gemerkt())return;
 /* Alles, was in der Datei noch folgt, landet in einem <template>: nichts davon wird gezeigt oder gestartet. Die Adresse bleibt, samt Schluessel vom QR-Code */
 document.write('<template>');
 const pruefen=async wort=>{const k=await crypto.subtle.importKey('raw',new TextEncoder().encode(wort),'PBKDF2',false,['deriveBits']);
  const b=await crypto.subtle.deriveBits({name:'PBKDF2',hash:'SHA-256',salt:Uint8Array.from(SALZ.match(/../g),x=>parseInt(x,16)),iterations:600000},k,256);
  return[...new Uint8Array(b)].map(x=>x.toString(16).padStart(2,'0')).join('')==HASH};
 addEventListener('DOMContentLoaded',()=>{
  document.head.insertAdjacentHTML('beforeend',`<style>body{margin:0;min-height:100vh;min-height:100dvh;display:flex;align-items:center;justify-content:center;background:radial-gradient(60% 70% at 0 12%,#0b3a52,#0000),radial-gradient(60% 90% at 100% 50%,#3a1145,#0000),#0d1028;color:#f2f3f8;font:18px/1.4 system-ui,sans-serif}
form{width:min(100%,360px);padding:24px;box-sizing:border-box}h1{margin:0 0 28px;text-align:center;font-size:44px;line-height:1}h1 i{display:inline-block;background:linear-gradient(100deg,#00d2ff,#ff2e88 52%,#f9d423);color:#0c1030;padding:.05em .28em .1em;margin-left:.14em;border-radius:.24em;transform:skewX(-7deg)}
label{display:block;margin-bottom:6px}input,button{box-sizing:border-box;width:100%;min-height:50px;border-radius:25px;font:inherit;padding:8px 18px}input{background:#171926;color:inherit;border:1px solid #7c819c}
button{margin-top:12px;background:#f2f3f8;color:#14161f;border:0;font-weight:700;cursor:pointer}button:disabled{opacity:.6}:focus-visible{outline:3px solid #4fd8eb;outline-offset:2px}p{min-height:2.8em;margin:10px 0 0;color:#ff9b93}</style>`);
  document.body.innerHTML='<form><h1 aria-label="EasyDarts">easy<i>darts</i></h1><label for="passwort">Passwort</label><input id="passwort" type="password" autocomplete="current-password" aria-describedby="passwortfehler" required autofocus><button>Öffnen</button><p id="passwortfehler" role="alert"></p></form>';
  const f=document.querySelector('form'),feld=f.querySelector('input'),knopf=f.querySelector('button'),sage=t=>{f.querySelector('p').textContent=t};feld.focus();
  f.addEventListener('submit',async e=>{e.preventDefault();sage('');knopf.disabled=true;
   try{if(!await pruefen(feld.value.trim())){sage('Das Passwort stimmt nicht.');feld.select();feld.focus();return}
    try{localStorage[FACH]=HASH}catch(e){}
    if(gemerkt())location.reload();else sage('Dein Browser darf hier nichts speichern. Bitte Cookies und Websitedaten erlauben.')}
   catch(e){sage('Das Passwort lässt sich in diesem Browser nicht prüfen. Bitte einen aktuellen Browser verwenden.')}
   finally{knopf.disabled=false}})})})()
