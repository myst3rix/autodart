/* Handy und Anzeige verbinden sich direkt (WebRTC). Der Vermittler bringt sie nur zusammen, Bilder sieht er nie */
const VERMITTLER=(()=>{const p=new URLSearchParams(location.search).get('vermittler');
 return p&&/^(localhost|127\.)/.test(location.hostname)?{host:'localhost',port:+p,path:'/',secure:false}:{}})();
