# -*- coding: utf-8 -*-
"""الجوال الذي فتح الرابط من قبل وجهاز البرنامج مطفأ (5.12.135): يعرض النسخة
السحابية إن كانت أحدث مما حُفظ عليه (`services/link_cloud`).

`MC_JS` هي `mobile/site/link/mc.js` نفسها حرفاً بحرف (فموقع الفتح يقرأ النسخة بها
كذلك) — يطابقهما `tools/check_link_cloud.py`."""

MC_JS = r"""// قراءة النسخة السحابية (5.12.135) — واحدةٌ في موضعين: موقع الفتح (mobile/site/link) وعامل الرابط على
// جهاز البرنامج (services/link_cloud_ui.py يحملها نصّاً، والفحص tools/check_link_cloud.py يطابقهما).
// المفتاح من الرابط ورمز الدخول ونصفٍ تعطيه السحابة لمن أثبتهما؛ وما لم يصحّ ختمُه يُرفض.
var MC=(function(){
 var te=new TextEncoder(),td=new TextDecoder();
 function hex(u){var s='';for(var i=0;i<u.length;i++)s+=(u[i]<16?'0':'')+u[i].toString(16);return s;}
 function unhex(h){var u=new Uint8Array(h.length/2);for(var i=0;i<u.length;i++)u[i]=parseInt(h.substr(i*2,2),16);return u;}
 function dig(u){return crypto.subtle.digest('SHA-256',u).then(function(b){return new Uint8Array(b);});}
 function sha(s){return dig(te.encode(s)).then(hex);}
 function cat(a,b){var u=new Uint8Array(a.length+b.length);u.set(a);u.set(b,a.length);return u;}
 // ── SHAKE-256 (كما في بايثون hashlib) ──
 var RC=[1,0,32898,0,32906,2147483648,2147516416,2147483648,32907,0,2147483649,0,2147516545,2147483648,32777,2147483648,138,0,136,0,
  2147516425,0,2147483658,0,2147516555,0,139,2147483648,32905,2147483648,32771,2147483648,32770,2147483648,128,2147483648,32778,0,
  2147483658,2147483648,2147516545,2147483648,32896,2147483648,2147483649,0,2147516424,2147483648],
  RO=[1,3,6,10,15,21,28,36,45,55,2,14,27,41,56,8,25,43,62,18,39,61,20,44],PI=[10,7,11,17,18,3,5,16,8,21,24,4,15,23,19,13,12,2,20,14,22,9,6,1];
 function f1600(s,c){var r,x,y,i,h,l,j,t0,t1;for(r=0;r<48;r+=2){
   for(x=0;x<10;x++)c[x]=s[x]^s[x+10]^s[x+20]^s[x+30]^s[x+40];
   for(x=0;x<10;x+=2){i=(x+2)%10;j=(x+8)%10;l=c[j]^(c[i]<<1|c[i+1]>>>31);h=c[j+1]^(c[i+1]<<1|c[i]>>>31);
    for(y=x;y<50;y+=10){s[y]^=l;s[y+1]^=h;}}
   l=s[2];h=s[3];for(i=0;i<24;i++){j=PI[i]*2;t0=s[j];t1=s[j+1];x=RO[i];
    if(x<32){s[j]=l<<x|h>>>(32-x);s[j+1]=h<<x|l>>>(32-x);}else if(x===32){s[j]=h;s[j+1]=l;}else{x-=32;s[j]=h<<x|l>>>(32-x);s[j+1]=l<<x|h>>>(32-x);}
    l=t0;h=t1;}
   for(y=0;y<50;y+=10){for(x=0;x<10;x++)c[x]=s[y+x];for(x=0;x<10;x+=2){s[y+x]=c[x]^(~c[(x+2)%10]&c[(x+4)%10]);s[y+x+1]=c[x+1]^(~c[(x+3)%10]&c[(x+5)%10]);}}
   s[0]^=RC[r];s[1]^=RC[r+1];}}
 function shake(seed,n){var s=new Int32Array(50),c=new Int32Array(10),b=new Uint8Array(s.buffer),out=new Uint8Array(n),i=0,p=0;
  // البذرة 48 بايتاً (مفتاحٌ ورقم) — أقلّ من مقطعٍ واحد (136)
  for(;i<seed.length;i++)b[i]^=seed[i];b[seed.length]^=0x1f;b[135]^=0x80;
  while(p<n){f1600(s,c);i=Math.min(136,n-p);out.set(b.subarray(0,i),p);p+=i;}return out;}
 // ── فكّ الضغط: المتصفح نفسه، وإلا هذا (آيفون قبل 16.4) ──
 function huff(L){var cnt=new Uint16Array(16),of=new Uint16Array(16),sy=new Uint16Array(L.length),i;for(i=0;i<L.length;i++)cnt[L[i]]++;cnt[0]=0;
  for(i=1;i<16;i++)of[i]=of[i-1]+cnt[i-1];for(i=0;i<L.length;i++)if(L[i])sy[of[L[i]]++]=i;return {c:cnt,s:sy};}
 function inflJS(d){var out=new Uint8Array(d.length*8+1024),o=0,p=2,bb=0,bn=0,fin,ty,i,n;
  function need(k){if(o+k>out.length){var q=new Uint8Array(Math.max(out.length*2,o+k));q.set(out);out=q;}}
  function bits(k){while(bn<k){bb|=d[p++]<<bn;bn+=8;}var v=bb&((1<<k)-1);bb>>>=k;bn-=k;return v;}
  function sym(t){var code=0,first=0,ix=0,l,c;for(l=1;l<16;l++){code|=bits(1);c=t.c[l];if(code-c<first)return t.s[ix+(code-first)];ix+=c;first=(first+c)<<1;code<<=1;}throw new Error('zip');}
  var LB=[3,4,5,6,7,8,9,10,11,13,15,17,19,23,27,31,35,43,51,59,67,83,99,115,131,163,195,227,258],LX=[0,0,0,0,0,0,0,0,1,1,1,1,2,2,2,2,3,3,3,3,4,4,4,4,5,5,5,5,0],
   DB=[1,2,3,4,5,7,9,13,17,25,33,49,65,97,129,193,257,385,513,769,1025,1537,2049,3073,4097,6145,8193,12289,16385,24577],DX=[0,0,0,0,1,1,2,2,3,3,4,4,5,5,6,6,7,7,8,8,9,9,10,10,11,11,12,12,13,13],
   OR=[16,17,18,0,8,7,9,6,10,5,11,4,12,3,13,2,14,1,15],fl=new Uint8Array(288),fd=new Uint8Array(30);
  for(i=0;i<288;i++)fl[i]=i<144?8:i<256?9:i<280?7:8;for(i=0;i<30;i++)fd[i]=5;
  do{fin=bits(1);ty=bits(2);
   if(ty===0){bb=0;bn=0;n=d[p]|d[p+1]<<8;p+=4;need(n);out.set(d.subarray(p,p+n),o);o+=n;p+=n;continue;}
   var tl,tdd;if(ty===1){tl=huff(fl);tdd=huff(fd);}else{var nl=bits(5)+257,nd=bits(5)+1,nc=bits(4)+4,cl=new Uint8Array(19);
    for(i=0;i<nc;i++)cl[OR[i]]=bits(3);var tc=huff(cl),L=new Uint8Array(nl+nd),k=0,s,pr,rp;
    while(k<nl+nd){s=sym(tc);if(s<16){L[k++]=s;continue;}pr=0;if(s===16){pr=L[k-1];rp=3+bits(2);}else if(s===17)rp=3+bits(3);else rp=11+bits(7);while(rp--)L[k++]=pr;}
    tl=huff(L.subarray(0,nl));tdd=huff(L.subarray(nl));}
   for(;;){var y=sym(tl);if(y===256)break;if(y<256){need(1);out[o++]=y;continue;}y-=257;var len=LB[y]+bits(LX[y]),ds=sym(tdd),dist=DB[ds]+bits(DX[ds]);
    need(len);for(i=0;i<len;i++,o++)out[o]=out[o-dist];}
  }while(!fin);return out.subarray(0,o);}
 function inflate(d){if(typeof DecompressionStream!=='undefined'){try{
   return new Response(new Blob([d]).stream().pipeThrough(new DecompressionStream('deflate'))).arrayBuffer().then(function(b){return new Uint8Array(b);},function(){return inflJS(d);});}catch(_){}}
  return Promise.resolve().then(function(){return inflJS(d);});}
 // ── الرمز: كما يحفظه البرنامج (PBKDF2) ──
 function pinHash(pin,salt){if(!salt)return Promise.resolve('');
  return crypto.subtle.importKey('raw',te.encode(pin),'PBKDF2',false,['deriveBits']).then(function(k){
   return crypto.subtle.deriveBits({name:'PBKDF2',hash:'SHA-256',salt:te.encode(salt),iterations:120000},k,256);}).then(function(b){return salt+'$'+hex(new Uint8Array(b));});}
 function id(tok){return sha('mwc1|id|'+tok).then(function(h){return h.slice(0,32);});}
 function proof(tok,ph){return sha('mwc1|proof|'+tok+'|'+(ph||''));}
 function key(tok,ph,share){return sha('mwc1|key|'+tok+'|'+(ph||'')+'|'+share);}
 // ── السحابة ──
 function call(api,a,b,ms){var ac=window_AC(),t=setTimeout(function(){if(ac)ac.abort();},ms||30000);
  return fetch(api+'?a='+a,{method:'POST',headers:{'Content-Type':'text/plain'},body:JSON.stringify(b),cache:'no-store',credentials:'omit',signal:ac?ac.signal:undefined})
   .then(function(r){var raw=a==='part'&&r.headers.get('Content-Type').indexOf('text/plain')===0;
    return (raw?r.text():r.json()).then(function(x){clearTimeout(t);if(!raw&&!x.ok){var e=new Error(x.e||'?');e.mc=x.e||'?';e.salt=x.salt;throw e;}return x;});},
   function(e){clearTimeout(t);throw e;});}
 function window_AC(){try{return new AbortController();}catch(_){return null;}}
 function un64(s){var b=atob(s),u=new Uint8Array(b.length);for(var i=0;i<b.length;i++)u[i]=b.charCodeAt(i);return u;}
 function open(api,i,p){return call(api,'open',{id:i,p:p},15000);}
 function pull(api,i,p,h,on){var L=[],n=0;function one(k){return call(api,'part',{id:i,p:p,gen:h.gen,i:k},90000).then(function(t){L[k]=un64(t);n++;if(on)on(n,h.n);});}
  var next=0;function run(){if(next>=h.n)return Promise.resolve();return one(next++).then(run);}
  return Promise.all([run(),run(),run()]).then(function(){var z=0;L.forEach(function(x){z+=x.length;});var u=new Uint8Array(z);z=0;L.forEach(function(x){u.set(x,z);z+=x.length;});return u;});}
 function unseal(u,mk){var raw=unhex(mk);return Promise.all([dig(cat(raw,te.encode('enc'))),dig(cat(raw,te.encode('mac')))]).then(function(K){
  return crypto.subtle.importKey('raw',K[1],{name:'HMAC',hash:'SHA-256'},false,['verify']).then(function(k){
   if(u.length<52||td.decode(u.subarray(0,4))!=='MWC1')return false;return crypto.subtle.verify('HMAC',k,u.subarray(u.length-32),u.subarray(0,u.length-32));})
  .then(function(ok){if(!ok){var e=new Error('seal');e.mc='seal';throw e;}
   var ct=u.slice(20,u.length-32),ks=shake(cat(K[0],u.subarray(4,20)),ct.length);for(var i=0;i<ct.length;i++)ct[i]^=ks[i];return ct;});});}
 // ── النسخة المفتوحة: فهرسها حاضر، وكل مقطعٍ يُفتح حين تُطلب صفحةٌ منه ──
 function load(u){var S=[],i=0;while(i+4<=u.length){var n=(u[i]<<24|u[i+1]<<16|u[i+2]<<8|u[i+3])>>>0;S.push(u.subarray(i+4,i+4+n));i+=4+n;}
  function js(k){return inflate(S[k]).then(function(b){return JSON.parse(td.decode(b));});}
  return Promise.all([js(0),js(1)]).then(function(x){var hd=x[0],T=x[1],last=null,by={};
   function norm(rel){var v=new URL('https://x/m'+rel);return v.pathname.slice(2)+v.search;}
   hd.u.forEach(function(e,k){by[norm(e[0])]=k;});
   return {hd:hd,has:function(rel){return norm(rel) in by;},
    find:function(rel){var k=by[norm(rel)];return k===undefined?null:hd.u[k];},
    page:function(rel,base){var k=by[norm(rel)];if(k===undefined)return Promise.resolve(null);var e=hd.u[k],q=2+e[1];
     if(!last||last.q!==q)last={q:q,p:js(q)};
     return last.p.then(function(P){return {b:P[e[2]].map(function(p){return typeof p==='number'?T[p]:p;}).join('').split('@@MWB@@').join(base),
      c:hd.c[e[3]],s:hd.s[e[4]],h:e[5],f:e[6]};});}};});}
 // أقرب صفحةٍ في النسخة (فترةٌ أو فرزٌ لم يُحفظ) — ولا يُعرض حسابٌ مكان حساب
 var IDP=['acc','code','c','who','q','l','k','b','tab','edit','party','cat'];
 function near(pk,rel){if(pk.has(rel))return rel;var w=new URL('https://x/m'+rel),best=null,bs=-1e9;
  pk.hd.u.forEach(function(e){var v=new URL('https://x/m'+e[0]);if(v.pathname!==w.pathname)return;
   if(IDP.some(function(q){var a=v.searchParams.get(q),b=w.searchParams.get(q);return a!==b&&(a!==null||(b!==null&&b!==''));}))return;
   var sc=0;v.searchParams.forEach(function(val,k){sc+=w.searchParams.get(k)===val?2:-1;});if(sc>bs||(sc===bs&&best&&e[0].length<best.length)){bs=sc;best=e[0];}});return best;}
 function z(n){return (n<10?'0':'')+n;}
 function when(ms){var d=new Date(+ms);return d.getFullYear()+'-'+z(d.getMonth()+1)+'-'+z(d.getDate())+' '+z(d.getHours())+':'+z(d.getMinutes());}
 return {id:id,proof:proof,key:key,pinHash:pinHash,call:call,open:open,pull:pull,unseal:unseal,load:load,near:near,when:when,shake:shake,inflJS:inflJS,hex:hex};
})();
"""

# داخل عامل الرابط (`models_web._SW_JS`): P خزانة الصفحات · near · bare · tell
CLOUD_JS = r"""
// ══ 5.12.135: النسخة السحابية — والجهاز مطفأ، إن كانت أحدث مما على الجوال ══
var CP={g:'',p:null},CLt=0,CLr=null;
function cu(x){return HB()+'/offline/'+x;}
function cloudSet(c){if(!c||!c.id)return caches.open(P).then(function(x){return Promise.all([x['delete'](cu('cloud')),x['delete'](cu('copy'))]);});
 return put(P,cu('cloud'),function(){return new Response(JSON.stringify(c),{headers:{'Content-Type':'application/json'}});}).catch(function(){});}
// المحفوظة هنا منها — مفتوحةٌ في الذاكرة ما دام العامل حياً
function cloudCopy(){return caches.open(P).then(function(c){return c.match(cu('copy'));}).then(function(r){if(!r){CP={g:'',p:null};return null;}
 var g=r.headers.get('X-Gen');if(CP.g!==g||!CP.p)CP={g:g,p:r.arrayBuffer().then(function(b){return MC.load(new Uint8Array(b));})};
 return CP.p.then(function(pk){pk.at=+r.headers.get('X-At')||0;return pk;},function(){CP={g:'',p:null};return null;});}).catch(function(){return null;});}
// أحدث نسخةٍ من السحابة: يُسأل عنها كل دقيقةٍ على الأكثر، ولا تُنزَّل إلا الجديدة
function cloudPull(force){if(CLr)return CLr;if(!force&&Date.now()-CLt<60000)return Promise.resolve(false);CLt=Date.now();var g0=WG;
 CLr=caches.open(P).then(function(c){return c.match(cu('cloud')).then(function(x){return x&&x.json();}).then(function(R){if(!R)return false;
  return MC.open(R.a,R.id,R.p).then(function(h){var at=Math.max(+h.at||0,+h.seen||0)+(Date.now()-(+h.now||Date.now()));
   return c.match(cu('copy')).then(function(o){function save(b){if(WG!==g0)return false;
     return put(P,cu('copy'),function(){return new Response(b,{headers:{'X-Gen':h.gen,'X-At':String(at)}});});}
    if(o&&o.headers.get('X-Gen')===h.gen)return Math.abs(at-(+o.headers.get('X-At')))<60000?false:o.arrayBuffer().then(save).then(function(){return false;});
    return MC.pull(R.a,R.id,R.p,h).then(function(b){return MC.unseal(b,R.k);}).then(save).then(function(){tell({mw:'cloud'});return true;});});},
  function(e){if(e&&(e.mc==='none'||e.mc==='pin'))return c['delete'](cu('copy')).then(function(){return false;});throw e;});});})
 .catch(function(){return false;}).then(function(x){CLr=null;return x;});return CLr;}
// `c`: ما على الجوال من الصفحة نفسها — تُعرض السحابية إن كانت بعده، أو إن لم يكن عليه شيء
function cloudPage(u,c){return cloudCopy().then(function(pk){if(!pk)return null;
 var b=HB(),rel=u.pathname.slice(b.length)+u.search;if(rel==='/')rel='';
 var hit=pk.has(rel)?rel:MC.near(pk,rel);if(hit===null)return null;
 var T=c&&c.headers.get('X-MW-T');                     // ما على الجوال بعدها: يبقى
 if(c&&(T?T>=(pk.hd.T||''):+(c.headers.get('X-MW-Saved')||0)>=(+pk.hd.at||0)))return null;
 return pk.page(hit,b).then(function(x){if(!x)return null;
  return new Response(x.b.replace(MS,'$1 · '+MC.when(pk.at)),{status:200,headers:{'Content-Type':x.c,'Content-Security-Policy':x.s,
   'Referrer-Policy':'no-referrer','X-MW-T':pk.hd.T||'','X-MW':'1'}});});}).catch(function(){return null;});}
"""
