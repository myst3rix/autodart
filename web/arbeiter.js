/* Laeuft im Hintergrund der Anzeige: startet Python und beantwortet, was sonst der Webserver beantwortet */
import {loadPyodide} from './pyodide/pyodide.mjs';
const ORDNER='/easydarts';
let py,sichernd=false,nochmal=false;
self.melden=stand=>postMessage({stand});
self.sichern=()=>{if(sichernd){nochmal=true;return}sichernd=true;
 py.FS.syncfs(false,e=>{sichernd=false;if(e)console.error(e);if(nochmal){nochmal=false;self.sichern()}})};
const laden=async p=>{const r=await fetch(p,{cache:'no-cache'});if(!r.ok)throw new Error(p+' fehlt');return new Uint8Array(await r.arrayBuffer())};
const bereit=(async()=>{
 const dateien=Promise.all(['autodart.py','programm.py','qrcode.zip'].map(laden)),version=fetch('version.txt',{cache:'no-cache'}).then(r=>r.text());
 py=await loadPyodide({indexURL:new URL('pyodide/',self.location).href});
 await py.loadPackage(['numpy','opencv-python']);
 const[programm,bruecke,qr]=await dateien;
 py.FS.mkdir(ORDNER);py.FS.mount(py.FS.filesystems.IDBFS,{},ORDNER);
 await new Promise((ok,nein)=>py.FS.syncfs(true,e=>e?nein(e):ok()));
 py.FS.writeFile(ORDNER+'/autodart.py',programm);py.FS.writeFile(ORDNER+'/programm.py',bruecke);py.unpackArchive(qr,'zip',{extractDir:'/lib/qr'});
 py.runPython(`import sys; sys.path[:0] = ["${ORDNER}", "/lib/qr"]; sys.dont_write_bytecode = True`);
 const m=py.pyimport('programm');m.starten(await version,self.name=='gast');return m})();
bereit.catch(e=>postMessage({fehler:String(e.message||e)}));
onmessage=async({data:{nr,weg,koerper,vomFreund}})=>{
 try{const m=await bereit,a=await m.anfrage(weg,koerper||undefined,!!vomFreund),[status,typ,bytes]=a.toJs();a.destroy();postMessage({nr,status,typ,bytes})}
 catch(e){console.error(e);postMessage({nr,status:500,typ:'text/plain',bytes:new Uint8Array()})}};
