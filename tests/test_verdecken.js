// Vorführ-Modus: Was web/verdecken.js verdeckt und was lesbar bleiben muss. Aufruf: node tests/test_verdecken.js
const fs=require('fs');const q=fs.readFileSync(__dirname+'/../web/verdecken.js','utf8');
const m=q.match(/const MUSTER = \[[\s\S]*?\];/)[0];
const T=new Function("const PUNKTE='•••';"+m+"return t=>{let s=t;for(const m of MUSTER)s=s.replace(m,(_,v)=>(typeof v==='string'?v:'')+PUNKTE);return s}")();
let f=0;const soll=(a,b)=>{const r=T(a);if(r!==b){f++;console.log('FEHLT',a,'→',r)}};
soll('WLAN 192.168.1.20 · Tailscale 100.64.0.10','WLAN ••• · Tailscale •••');soll('192.168.1.20.','•••.');soll('10.0.0.1:8080','•••:8080');
soll('08:34:12','08:34:12');soll('12.12.2026 08:34:12','12.12.2026 08:34:12');soll('Rückenmark 1.3.6 verbunden','Rückenmark 1.3.6 verbunden');
soll('fe80::1a2b:3c4d','•••');soll('2001:db8:85a3:0:0:8a2e:370:7334','•••');soll('AA:BB:CC:11:22:33','•••');soll('http://trainingsrechner:11434/v1','http://•••/v1');
soll('https://momo.tail1234.ts.net','https://•••');soll('a.b@example.de','•••');soll('1:10','1:10');soll('So: gut','So: gut');soll('std::cout','std::cout');soll('Netze: A, B','Netze: •••');
console.log(f?f+' FEHLT':'ALLES GRÜN');process.exit(f?1:0);
