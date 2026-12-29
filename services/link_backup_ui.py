# -*- coding: utf-8 -*-
"""لوحة «نسخة احتياطية» في رابط المدير، ومكتبتها على الجوال (5.12.121).

`LIB_JS` تعمل في مكانين بالكود نفسه: عامل الخدمة (`models_web._SW_JS`) —
فتُحفظ النسخة والرابط مغلق حيث يسمح المتصفح — وصفحة اللوحة نفسها (رابط
الشبكة المحلية بلا عامل). والحفظ في IndexedDB باسم `mw-bak`، منفصلاً عن صفحات
الرابط المحفوظة: فلا يمسحه الخروج ولا تغيير الرابط ولا إيقافه.

**لا تحلّ نسخةٌ محل أخرى قبل أن تكتمل وتُفحص** (الحجم وCRC)، وتبقى معها نسخ
الأيام السابقة: خطأٌ أو حذفٌ على جهاز المصنع لا يمحو ما قبله من الجوال.
"""
from services import link_backup as lb

LIB_JS = r"""
var MWB=(function(){
 var NAME='mw-bak',RUN=null,Q=null,DAYS=7,LAST=3,T=null;
 function db(){return new Promise(function(ok,no){
  var ix=typeof indexedDB!=='undefined'&&indexedDB;if(!ix){no(new Error('idb'));return;}
  var q=ix.open(NAME,1);
  q.onupgradeneeded=function(){var d=q.result;
   d.createObjectStore('cp',{keyPath:'id'});   // بطاقة كل نسخة
   d.createObjectStore('bl',{keyPath:'id'});   // محتواها
   d.createObjectStore('pt',{keyPath:'k'});    // أجزاء نسخةٍ لم تكتمل
   d.createObjectStore('ph',{keyPath:'k'});    // الصور
   d.createObjectStore('mt',{keyPath:'k'});};  // الحال
  q.onsuccess=function(){q.result.onversionchange=function(){q.result.close();};ok(q.result);};
  q.onerror=function(){no(q.error);};q.onblocked=function(){no(new Error('blocked'));};});}
 function tx(names,mode,fn){return db().then(function(d){return new Promise(function(ok,no){
  var t,r;try{t=d.transaction(names,mode);r=fn(t);}catch(e){d.close();no(e);return;}
  t.oncomplete=function(){d.close();ok(r&&r.result!==undefined?r.result:undefined);};
  t.onerror=function(){d.close();no(t.error||new Error('tx'));};
  t.onabort=function(){d.close();no(t.error||new Error('QuotaExceededError'));};});});}
 function get(s,k){return tx([s],'readonly',function(t){return t.objectStore(s).get(k);});}
 function put(s,x){return tx([s],'readwrite',function(t){t.objectStore(s).put(x);});}
 function del(s,k){return tx([s],'readwrite',function(t){t.objectStore(s)['delete'](k);});}
 function all(s){return tx([s],'readonly',function(t){return t.objectStore(s).getAll();}).then(function(x){return x||[];});}
 function keys(s){return tx([s],'readonly',function(t){return t.objectStore(s).getAllKeys();}).then(function(x){return x||[];});}
 function crc(u,c){if(!T){T=[];for(var n=0;n<256;n++){var x=n;for(var k=0;k<8;k++)x=x&1?(x>>>1)^0xEDB88320:x>>>1;T[n]=x>>>0;}}
  c=(c===undefined?0:c)^-1;for(var i=0;i<u.length;i++)c=(c>>>8)^T[(c^u[i])&255];return (c^-1)>>>0;}
 function timed(p,ms){return new Promise(function(ok,no){var t=setTimeout(function(){no(new Error('timeout'));},ms);
  p.then(function(x){clearTimeout(t);ok(x);},function(e){clearTimeout(t);no(e);});});}
 function why(w){var e=new Error(w);e.why=w;return e;}
 function ask(u,ms){return timed(fetch(u,{cache:'no-store',credentials:'same-origin'}),ms||30000).then(function(r){
  if(r.headers.get('X-MW')!=='1')throw why('off');
  if((r.headers.get('Content-Type')||'').indexOf('json')<0)throw why(r.status===200?'auth':'off');
  return r.json();}).then(function(j){if(!j.ok){var e=why(j.why||'err');e.text=j.error||'';throw e;}return j;});}
 function raw(u,ms){return timed(fetch(u,{cache:'no-store',credentials:'same-origin'}).then(function(r){
  if(r.headers.get('X-MW')!=='1'||!r.ok||(r.headers.get('Content-Type')||'').indexOf('octet')<0)throw why(r.status===410?'gone':'off');
  var nm=r.headers.get('X-BK-Name')||'';return r.arrayBuffer().then(function(b){return {b:new Uint8Array(b),n:nm?decodeURIComponent(nm):''};});}),ms||120000);}
 function full(e){return !!e&&/quota|full|space/i.test(String(e.name)+' '+String(e.message));}
 function list(t){return all('cp').then(function(L){if(t)L=L.filter(function(x){return x.t===t;});
  // الأحدثُ وصولاً أولاً: ساعة الجهاز قد تُضبط إلى الوراء، ونسختان في ثانيةٍ واحدة
  return L.sort(function(a,b){return (b.rc||0)-(a.rc||0)||b.at-a.at;});});}
 function drop(id){return tx(['cp','bl'],'readwrite',function(t){t.objectStore('cp')['delete'](id);t.objectStore('bl')['delete'](id);});}
 // آخر ثلاث نسخ، ونسخةٌ لكل يومٍ من آخر سبعة أيام عملٍ، وما عُلّم «محفوظ»
 function prune(t){return list(t).then(function(L){var seen={},d=0,k=0,go=[];
  L.forEach(function(x,i){var day=String(x.ats).slice(0,10),keep=i<LAST;
   if(!seen[day]&&d<DAYS){seen[day]=1;d++;keep=true;}
   if(x.keep&&k<3){k++;keep=true;}if(!keep)go.push(x.id);});
  return go.reduce(function(p,id){return p.then(function(){return drop(id);});},Promise.resolve());});}
 // امتلأت مساحة المتصفح: تُزال الأقدم ثم الصور — وتبقى آخر نسخةٍ سليمة دائماً
 function room(t){return list(t).then(function(L){
  if(L.length>1)return drop(L[L.length-1].id).then(function(){return true;});
  return keys('ph').then(function(k){if(!k.length)return false;
   return tx(['ph'],'readwrite',function(x){x.objectStore('ph').clear();}).then(tight).then(function(){return true;});});});}
 // لا متّسع للصور: لا يُعاد تنزيلها كل مرة — تُجرَّب بعد أسبوع
 function tight(){return put('mt',{k:'nopics',at:Date.now()});}
 function fit(fn,t,n){return fn().catch(function(e){if(!full(e)||n<=0)throw e;
  return room(t).then(function(ok){if(!ok)throw why('full');return fit(fn,t,n-1);});});}
 function mark(m,x){Object.keys(x).forEach(function(k){m[k]=x[k];});return put('mt',m);}
 // ── نسخة الحسابات: أجزاءٌ تُحفظ أولاً بأول، فانقطاعٌ في منتصفها يُكمَل ──
 function pull(base,m,f){return ask(base+'/backup/new'+(f?'?f=1':''),180000).then(function(p){return list(p.t).then(function(L){
  var top=L[0];
  if(top&&top.h===p.h){top.seen=p.at;top.sats=p.ats;return put('cp',top).then(function(){return p;});}
  var N=Math.ceil(p.size/p.ps),buf=new Uint8Array(p.size),i=0;
  function old(){return keys('pt').then(function(K){K=K.filter(function(k){return k.indexOf(p.id+':')!==0;});if(!K.length)return;
   return tx(['pt'],'readwrite',function(t){K.forEach(function(k){t.objectStore('pt')['delete'](k);});});});}
  function next(){if(i>=N)return Promise.resolve();var k=p.id+':'+i,at=i*p.ps;
   return get('pt',k).then(function(x){if(x)return x.b;
    var n=0;function one(){return raw(base+'/backup/part?id='+p.id+'&i='+i).then(function(r){return r.b;},function(e){
     if(e.why==='gone'||++n>2)throw e;return new Promise(function(r){setTimeout(r,1500*n);}).then(one);});}
    return one().then(function(b){return fit(function(){return put('pt',{k:k,b:b});},p.t,20).then(function(){return b;});});})
   .then(function(b){if(at+b.length>p.size)throw why('bad');buf.set(b,at);i++;
    return mark(m,{pg:{d:i,n:N,w:'cp',ts:Date.now()}});}).then(next);}
  return old().then(next).then(function(){if(crc(buf)!==p.crc)throw why('bad');
   var c={};Object.keys(p).forEach(function(k){if(k!=='ok')c[k]=p[k];});c.seen=p.at;c.sats=p.ats;
   c.rc=Math.max(Date.now(),((top&&top.rc)||0)+1);
   return fit(function(){return tx(['cp','bl'],'readwrite',function(t){t.objectStore('bl').put({id:p.id,b:buf});t.objectStore('cp').put(c);});},p.t,20);})
  .then(function(){   // نسخةٌ أصغر كثيراً مما قبلها (تهيئةٌ أو حذف): تُبقى السابقة
   if(top&&top.n>20&&p.n<top.n*0.6){top.keep=1;return put('cp',top);}})
  .then(function(){return tx(['pt'],'readwrite',function(t){t.objectStore('pt').clear();});},function(e){
   return tx(['pt'],'readwrite',function(t){if(e.why==='bad'||e.why==='gone')t.objectStore('pt').clear();}).then(function(){throw e;});})
  .then(function(){return prune(p.t);}).then(function(){return p;});});});}
 // ── الصور: الجديد والمتغيّر وحده، واحدةً واحدة ──
 function pics(base,m,s){if(m.nophoto)return Promise.resolve();
  // 5.12.124: كلها وصلت من قبل — وما زالت هنا؟ وما ضاع من ذاكرة الجوال يُطلب ثانيةً
  if(m.phs===s&&m.phok)return keys('ph').then(function(K){var n=0;K.forEach(function(k){if(k.indexOf(m.t+'|')===0)n++;});
   if(n<(+m.phn||0)){m.phs='';return pics(base,m,s);}});
  return get('mt','nopics').then(function(x){if(x&&Date.now()-x.at<604800000)return;
  return ask(base+'/backup/photos',60000).then(function(j){var t=j.t,L=j.l||[],pre=t+'|';
   return get('mt','pm:'+t).then(function(o){var M=(o&&o.m)||{};return keys('ph').then(function(K){
    var have={},want={},q=[],bad=0,done=0,left=0;K.forEach(function(k){have[k]=1;});
    L.forEach(function(x){want[x[0]]=1;var h=M[x[0]];if(!h||h.s!==x[1]||!have[pre+x[0]])q.push(x);});left=q.length;
    var gone=Object.keys(M).filter(function(k){return !want[k];});
    // صورٌ حُذفت من الجهاز تُحذف هنا — إلا إن اختفى أكثرها (تلفٌ أو تهيئة)
    if(L.length>=Object.keys(M).length/2)gone.forEach(function(k){delete M[k];});else gone=[];
    function note(){return put('mt',{k:'pm:'+t,m:M,p:j.p}).then(function(){
     return mark(m,{phn:Object.keys(M).length,pht:L.length,pg:{d:done,n:q.length,w:'ph',ts:Date.now()}});});}
    // طُلبت نسخةٌ الآن: تتقدّم الحسابات، ثم تُكمَل الصور من حيث وقفت
    function step(i){if(i>=q.length||bad>=3||Q)return Promise.resolve();var x=q[i];
     return raw(base+'/backup/photo?n='+encodeURIComponent(x[0])).then(function(r){
      var c=crc(r.b);return put('ph',{k:pre+x[0],b:new Blob([r.b])}).then(function(){bad=0;done++;left--;
       M[x[0]]={s:x[1],c:c,z:r.b.length,n:r.n||x[0]};if(done%8===0||i===q.length-1)return note();});})
     .catch(function(e){if(full(e)){bad=9;return tight();}bad++;}).then(function(){return step(i+1);});}
    return tx(['ph'],'readwrite',function(tr){gone.forEach(function(k){tr.objectStore('ph')['delete'](pre+k);});}).then(note)
     .then(function(){return step(0);}).then(note).then(function(){
      return mark(m,{phs:s,phok:!left});});});});});});}
 // 5.12.123: `force` = خذ نسخة هذه اللحظة (زرّ التنزيل و«خذ نسخة الآن») · `now` =
 // انظر الآن وخذها إن تغيّر شيء (فُتحت اللوحة) · وإلا فحين يهدأ العمل على
 // الجهاز (`v` بصمة بياناته الآن): آخر ما سُجّل يصل بدقيقةٍ لا بعد دقائق
 function go(base,o){return get('mt','on:'+base).then(function(m){if(!m)return;var now=Date.now(),f=o.force||o.now,nv=!!o.v&&o.v!==m.lv;
  if(nv){m.lv=o.v;m.lt=now;}
  var calm=m.lv&&m.dv&&m.lv!==m.dv&&now-m.lt>=20000&&now-(m.ok||0)>=(m.soon||60)*1000;
  if(!f&&((m.next&&now<m.next&&!calm&&!(o.soon&&now-(m.ok||0)>15000))||(m.wait&&now<m.wait)))return nv?put('mt',m):undefined;
  return mark(m,{st:now}).then(function(){return ask(base+'/backup/info'+(o.force?'?f=1':''));}).then(function(i){
   return mark(m,{inf:Date.now()}).then(function(){return list(i.t);}).then(function(L){
    function had(x){return mark(m,{dv:String(x.v).replace(/\.[^.]*$/,''),soon:i.soon,ok:Date.now(),t:x.t,err:'',msg:'',pg:null,n:0,wait:0});}
    var p=(!L.length||i.v!==m.v||o.force)?pull(base,m,o.force).then(function(p){m.v=p.v;m.next=Date.now()+i.every*1000;return had(p);})
     :(L[0].sats=i.ats||L[0].sats,put('cp',L[0]).then(function(){return had(i);}));
    return p.then(function(){return keep(base);}).then(function(){return pics(base,m,i.ph.s);}).then(function(){return mark(m,{pg:null,fin:Date.now()});});});})
  .catch(function(e){
   // 5.12.127: أوقفه رمزٌ واللوحة اليوم بلا رمز ← يعود الحفظ وحده
   if(e.why==='lock'&&!o.again)return keep(base).then(function(k){return k?go(base,{again:1,now:1,force:o.force,v:o.v}):bad(e);});
   return bad(e);
  });
  function bad(e){var n=(m.n||0)+1;
   // جهازٌ مطفأ ليس خطأً — والباقي يُعاد بعد مهلةٍ تطول ولا يُلحّ على الجهاز
   return mark(m,{err:e.why||(full(e)?'full':'off'),msg:e.text||'',pg:null,n:n,fin:Date.now(),wait:Date.now()+Math.min(900000,30000*n)});}
  });}
 // صفحة اللوحة نفسها تُحفظ مع النسخة: تُفتح والجهاز مطفأ ولو لم تُفتح من قبل
 function keep(base){if(typeof caches==='undefined')return Promise.resolve();
  return timed(fetch(base+'/backup',{cache:'no-store',credentials:'same-origin'}),30000).then(function(r){
   if(r.ok&&r.headers.get('X-BK')==='1')return caches.open('mw-bak-v1').then(function(c){return c.put(base+'/backup',r);}).then(function(){return true;});}).catch(function(){});}
 // «خذ نسخة الآن» أثناء جولةٍ صامتة: جولةٌ بعدها — لا تضيع ضغطته
 function sync(base,o){o=o||{};var l=o.force?2:o.now?1:0;
  if(RUN){if(!l||(l===1&&RUN.l))return RUN;if(Q){if(l===2)Q.o.force=1;return Q.p;}
   Q={o:o};Q.p=RUN.then(function(){var x=Q.o;Q=null;return sync(base,x);});return Q.p;}
  RUN=go(base,o).catch(function(){}).then(function(){RUN=null;});RUN.l=l;return RUN;}
 // ── ملفٌّ واحد كامل: نسخة الحسابات ومعها الصور (بلا فكّ ضغطٍ ولا جهاز) ──
 function file(id,withPics,on){return Promise.all([get('cp',id),get('bl',id)]).then(function(r){var c=r[0],b=r[1]&&r[1].b;
  if(!c||!b)throw why('none');if(crc(b)!==c.crc)throw why('bad');
  var nm='"""+lb.FILE_PREFIX+r"""'+String(c.ats).replace(' ','_').replace(':','')+'.zip';
  function out(parts){return {name:nm,blob:new Blob(parts,{type:'application/zip'}),c:c};}
  if(!withPics)return out([b]);
  return get('mt','pm:'+c.t).then(function(o){var M=(o&&o.m)||{},K=Object.keys(M).sort();if(!K.length)return out([b]);
   var v=new DataView(b.buffer,b.byteOffset+b.length-22,22);
   if(v.getUint32(0,true)!==0x06054b50)return out([b]);
   var cnt=v.getUint16(10,true),cs=v.getUint32(12,true),co=v.getUint32(16,true),
    parts=[b.subarray(0,co)],cd=[b.subarray(co,co+cs)],off=co,csz=cs,n=0,miss=[],enc=new TextEncoder(),used={};
   var d=new Date(c.at*1000),tm=(d.getHours()<<11)|(d.getMinutes()<<5)|(d.getSeconds()>>1),
    dt=((d.getFullYear()-1980)<<9)|((d.getMonth()+1)<<5)|d.getDate();
   function head(sig,x,name){var cen=sig===0x02014b50,h=new DataView(new ArrayBuffer(cen?46:30)),p=0;
    function w2(a){h.setUint16(p,a,true);p+=2;}function w4(a){h.setUint32(p,a>>>0,true);p+=4;}
    w4(sig);if(cen)w2(20);w2(20);w2(0x0800);w2(0);w2(tm);w2(dt);w4(x.c);w4(x.z);w4(x.z);w2(name.length);w2(0);
    if(cen){w2(0);w2(0);w2(0);w4(0);w4(off);}return new Uint8Array(h.buffer);}
   function step(i){if(i>=K.length||cnt+n>=65000||off>3.5e9)return Promise.resolve();var x=M[K[i]];
    if(on)on(i+1,K.length);
    return get('ph',c.t+'|'+K[i]).then(function(r){if(!r||!r.b||r.b.size!==x.z){miss.push(K[i]);return;}if(used[x.n])return;used[x.n]=1;
     var name=enc.encode(o.p+x.n);
     cd.push(head(0x02014b50,x,name),name);csz+=46+name.length;
     parts.push(head(0x04034b50,x,name),name,r.b);off+=30+name.length+x.z;n++;}).then(function(){return step(i+1);});}
   return step(0).then(function(){var e=new DataView(new ArrayBuffer(22));e.setUint32(0,0x06054b50,true);
    e.setUint16(8,cnt+n,true);e.setUint16(10,cnt+n,true);e.setUint32(12,csz,true);e.setUint32(16,off,true);
    var f=out(parts.concat(cd,[e.buffer]));f.pics=n;if(!miss.length)return f;
    miss.forEach(function(k){delete o.m[k];});return put('mt',o).then(function(){return f;});});});});}
 function on(base){return get('mt','on:'+base).then(function(m){if(m){m.wait=0;return put('mt',m);}
  return put('mt',{k:'on:'+base,at:Date.now()});});}
 function clear(){return tx(['cp','bl','pt','ph','mt'],'readwrite',function(t){['cp','bl','pt','ph','mt'].forEach(function(s){t.objectStore(s).clear();});});}
 return {sync:sync,list:list,file:file,on:on,get:get,mark:mark,clear:clear,
  any:function(){return list().then(function(L){return L.length>0;}).catch(function(){return false;});}};
})();
"""


# بطاقة «آخر نسخة» على لوحة الرئيسية — وعلى رابط الشبكة المحلية (بلا عامل)
# تُحفظ النسخة من الصفحة نفسها
HOME_JS = LIB_JS + r"""
(function(){var b=document.documentElement.getAttribute('data-base'),el=document.querySelector('.tile[data-k="backup"] small');
 if(!b||!el)return;function z(n){return (n<10?'0':'')+n;}
 function show(){MWB.get('mt','on:'+b).then(function(m){return MWB.list(m&&m.t).then(function(L){
  if(!m)return;if(m.err==='lock'){el.textContent='توقّف الحفظ على هذا الجهاز — افتحها مرةً ليعود';return;}
  if(!L.length){el.textContent='جارٍ حفظ أول نسخةٍ على هذا الجهاز…';return;}
  el.textContent='آخر نسخةٍ على هذا الجهاز: '+(L[0].sats||L[0].ats);});}).catch(function(){});}
 show();setInterval(function(){if(!document.hidden)show();},15000);
 if(!window.isSecureContext||!('serviceWorker' in navigator)){var run=function(){if(!document.hidden)MWB.sync(b,{v:document.documentElement.getAttribute('data-ver')||''});};
  setTimeout(run,1500);setInterval(run,20000);}
})();
"""

PAGE_CSS = """
.bkbox{max-width:760px;margin:0 auto}
.bkst{display:flex;gap:14px;align-items:center;flex-wrap:wrap}
.bkst .em{font-size:34px;line-height:1}
.bkst .tx{flex:1 1 220px;min-width:0}
.bkst b{display:block;font-size:19px;color:var(--brown)}
.bkst .s{color:var(--muted);font-size:14px;margin-top:4px;line-height:1.7}
.bkbar{height:8px;border-radius:5px;background:var(--soft);margin-top:12px;
overflow:hidden;border:1px solid var(--line)}
.bkbar i{display:block;height:100%;background:var(--gold);width:0;
transition:width .3s}
.bkact{display:flex;gap:8px;flex-wrap:wrap;margin-top:14px}
.bkact .btn{flex:1 1 170px;justify-content:center;padding:12px 14px}
.bkck{display:flex;gap:8px;align-items:center;margin-top:12px;font-size:14px}
.bkl .it{display:flex;gap:10px;align-items:center;padding:10px 0;
border-bottom:1px solid var(--line)}
.bkl .it:last-child{border-bottom:0}
.bkl .it .tx{flex:1 1 auto;min-width:0;font-size:15px}
.bkl .it small{display:block;color:var(--muted);font-size:12.5px;
margin-top:2px}
.bkhow ol{margin:8px 0 0;padding-inline-start:20px;line-height:1.9}
html[data-base0] .elockb,html[data-base0] .mfoot{display:none}
.bkhow summary{cursor:pointer;font-weight:700;color:var(--brown)}
"""

PAGE_JS = LIB_JS + r"""
(function(){var de=document.documentElement,b=de.getAttribute('data-base')||de.getAttribute('data-base0'),
  dead=!de.getAttribute('data-base'),$=function(i){return document.getElementById(i);},busy=false,ready=null,fr=false;
 function off(){return dead||!!$('mwoff');}
 function say(t,ok){if(window.MW&&MW.toast)MW.toast(t,ok);}
 function mb(n){return n>=1048576?(n/1048576).toFixed(1)+' م.ب':Math.max(1,Math.round(n/1024))+' ك.ب';}
 function num(n){return (+n||0).toLocaleString('en-US');}
 function z(n){return (n<10?'0':'')+n;}
 function when(s){s=String(s||'');var d=new Date(),y=new Date(d-86400000),f=function(x){return x.getFullYear()+'-'+z(x.getMonth()+1)+'-'+z(x.getDate());};
  var day=s.slice(0,10),h=s.slice(11,16);return (day===f(d)?'اليوم':day===f(y)?'أمس':day.split('-').reverse().join('/'))+' الساعة '+h;}
 // force: نسخة هذه اللحظة · وإلا: انظر هل تغيّر شيء
 function kick(force){var m={t:'bak',force:!!force,now:1};
  if('serviceWorker' in navigator&&window.isSecureContext){var c=navigator.serviceWorker.controller;
   if(c){c.postMessage(m);return;}navigator.serviceWorker.ready.then(function(g){if(g.active)g.active.postMessage(m);});return;}
  MWB.sync(b,{force:!!force,now:1});}
 // 5.12.123: ما يُنزَّل هو ما على الجهاز هذه اللحظة — كان الزرّ ينزّل المحفوظ
 // كما هو، وقد سبقته عملياتٌ سُجّلت بعده بدقائق. يعيد: أُخذ الآن؟
 function fresh(){if(off())return Promise.resolve(false);var t0=Date.now(),t1=0,own=false;fr=true;kick(true);draw();
  $('bkm').textContent='يأخذ آخر ما على الجهاز الرئيسي…';
  return new Promise(function(ok){(function look(){MWB.get('mt','on:'+b).then(function(m){m=m||{};var n=Date.now(),st=m.st>=t0;
    if(st&&m.fin>=m.st){ok(m.ok>=t0);return;}
    // الحسابات وصلت وبقيت صور: ينتظرها ما دامت تصل — فالملف كاملٌ من أول مرة
    if(st&&m.ok>=t0){t1=t1||n;var mv=m.pg&&m.pg.w==='ph'&&n-m.pg.ts<45000;
     if(mv)$('bkm').textContent='يأخذ الصور… '+num(m.pg.d)+' من '+num(m.pg.n);
     if(!$('bkph').checked||n-t1>(mv?1200000:60000)){ok(true);return;}}
    else if(n-t0>(st&&m.inf>=m.st?180000:12000)){ok(false);return;}                 // لا يردّ
    if(!st&&!own&&n-t0>4000){own=true;MWB.sync(b,{force:true});}   // عاملٌ قديم في المتصفح
    setTimeout(look,250);},function(){ok(false);});})();}).then(function(y){fr=false;$('bkm').textContent='';draw();return y;});}
 // 5.12.124: ما ليس في الملف يُقال ساعة تنزيله: صورٌ لم تصل الجوال بعد،
 // وعملياتٌ سُجّلت عليه والجهاز مطفأ ولم تُرسل
 function held(){return new Promise(function(ok){try{var q=indexedDB.open('mw-out',1);
   q.onupgradeneeded=function(){if(!q.result.objectStoreNames.contains('q'))q.result.createObjectStore('q',{keyPath:'k'});};
   q.onerror=function(){ok(0);};q.onsuccess=function(){var d=q.result,g=d.transaction('q','readonly').objectStore('q').count();
    g.onsuccess=function(){d.close();ok(g.result||0);};g.onerror=function(){d.close();ok(0);};};}catch(_){ok(0);}});}
 function lacks(f,id){return Promise.all([held(),MWB.get('mt','on:'+b)]).then(function(r){var m=r[1]||{},s='',
   p=id||m.t!==f.c.t||!$('bkph').checked?0:Math.max(0,(+m.pht||0)-(f.pics||0));
  if(p&&m.phok)MWB.mark(m,{phs:'',phok:false});   // يُراجعها كلها في الجولة التالية
  if(p)s+='\n⚠ بقيت '+num(p)+' صورة لم تصل هذا الجهاز بعد: اترك الصفحة مفتوحة والجهاز الرئيسي يعمل، ثم نزّل الملف مرةً أخرى.';
  if(r[0])s+='\n⚠ '+num(r[0])+' عملية سجّلتها هنا والجهاز الرئيسي مطفأ ليست في الملف: تدخله بعد أن يعمل، وإن تعطّل فسجّلها على الجهاز الجديد.';
  $('bkm').style.whiteSpace='pre-line';if(s)setTimeout(function(){$('bkm').textContent=s.slice(1);},0);}).catch(function(){});}
 function load(){return Promise.all([MWB.get('mt','on:'+b),MWB.list(),MWB.get('mt','nopics')]);}
 function draw(){return load().then(function(r){var m=r[0]||{},L=r[1],np=r[2],mine=m.t?L.filter(function(x){return x.t===m.t;}):L,
   top=mine[0]||L[0],pg=m.pg&&Date.now()-m.pg.ts<60000?m.pg:null,on=!off();
  $('bkem').textContent=top?'🛡️':(on?'⏳':'—');
  $('bkh').textContent=top?'آخر نسخة: '+when(top.sats||top.ats):(on?'تُحفظ الآن أول نسخةٍ على هذا الجهاز…':'لا نسخة على هذا الجهاز');
  var s='';if(top){var ph=m.t===top.t&&!m.nophoto?+m.phn||0:0;
   s=num(top.n)+' قيداً · '+mb(top.size)+(ph?' · '+num(ph)+(m.pht>ph?' من '+num(m.pht):'')+' صورة':'');
   if(top.last)s+='\nآخر عملٍ فيها: '+when(top.last);}
  if(!on)s+=(s?'\n':'')+(top?'الجهاز الرئيسي غير متصل — النسخة محفوظةٌ هنا وتُنزَّل الآن.':'تُحفظ حين يتصل الجهاز الرئيسي.');
  $('bks').textContent=s;$('bks').style.whiteSpace='pre-line';
  var w='';
  if(np&&!m.nophoto)w='مساحة هذا الجهاز لا تكفي للصور — الحسابات وحدها محفوظة.';
  if(on&&m.err==='db')w='قاعدة البيانات على الجهاز الرئيسي لم تجتز الفحص، فلم تُؤخذ منها نسخة — النسخة السابقة هنا سليمة. '+(m.msg||'');
  else if(on&&m.err==='disk')w='تعذّر تجهيز النسخة على الجهاز الرئيسي (قرصه ممتلئ؟) — النسخة السابقة هنا سليمة.';
  else if(m.err==='full')w='مساحة هذا الجهاز لا تكفي لنسخةٍ جديدة — أفرغ مساحة ثم اضغط «خذ نسخة الآن».';
  else if(on&&m.err==='bad')w='وصلت النسخة ناقصةً فلم تُعتمد — تُعاد وحدها.';
  else if(on&&m.err==='lock')w='تغيّر رمز اللوحات — حدّث الصفحة وأدخل الرمز الجديد ليعود الحفظ.';
  $('bkw').textContent=w;$('bkw').style.display=w?'':'none';
  var p=$('bkp');p.style.display=pg&&pg.n?'':'none';if(pg&&pg.n){p.firstChild.style.width=Math.round(pg.d*100/pg.n)+'%';
   if(pg.w==='ph')$('bks').textContent+='\nيحفظ الصور… '+num(pg.d)+' من '+num(pg.n);}
  $('bkdl').disabled=!top||busy||fr;$('bksh').disabled=!top||busy||fr;$('bknow').style.display=on?'':'none';
  $('bkph').checked=!m.nophoto;
  var o=L.filter(function(x){return x!==top;}),many=L.some(function(x){return x.t!==(top||{}).t;});
  $('bkold').style.display=o.length?'':'none';
  $('bkol').innerHTML=o.map(function(x){return '<div class="it"><div class="tx">'+MW.esc(when(x.ats))+(many?' — '+MW.esc(x.co||''):'')+
   '<small>'+num(x.n)+' قيداً · '+mb(x.size)+(x.keep?' · محفوظة لأنها أكبر مما بعدها':'')+'</small></div><button class="btn sm gh" data-id="'+
   MW.esc(x.id)+'">⬇ تنزيل</button></div>';}).join('');
  [].forEach.call($('bkol').querySelectorAll('button'),function(q){q.disabled=busy||fr;q.onclick=function(){save(q.getAttribute('data-id'));};});
  return top;}).catch(function(e){$('bkh').textContent='هذا المتصفح لا يسمح بالحفظ';
   $('bks').textContent='افتح الرابط من متصفحٍ عادي (لا نافذةٍ خفيّة) أو ثبّته على الشاشة.';$('bkem').textContent='⚠️';});}
 function make(id){busy=true;draw();return Promise.resolve(id||draw().then(function(t){return t&&t.id;})).then(function(i){
   return MWB.file(i,$('bkph').checked,function(d,n){if(d%10===0||d===n)$('bkm').textContent='يجهّز الملف… '+num(d)+' من '+num(n)+' صورة';});})
  .then(function(f){busy=false;$('bkm').textContent='';draw();return f;},function(e){busy=false;$('bkm').textContent='';draw();
   say(e&&e.why==='bad'?'هذه النسخة تالفة على الجهاز — نزّل نسخةً غيرها من القائمة':'تعذّر تجهيز الملف — أعد المحاولة',false);throw e;});}
 function save(id){var on=!off();(id?Promise.resolve(null):fresh()).then(function(y){return make(id).then(function(f){var a=document.createElement('a'),u=URL.createObjectURL(f.blob);a.href=u;a.download=f.name;
   document.body.appendChild(a);a.click();a.remove();setTimeout(function(){URL.revokeObjectURL(u);},120000);
   say(y?'نُزّل «'+f.name+'» في «التنزيلات» — وفيه آخر ما على الجهاز الرئيسي الآن':
    (y===false&&on?'الجهاز الرئيسي لا يردّ الآن — ':'')+'نُزّل «'+f.name+'» في «التنزيلات» — نسخة '+when(y===null?f.c.ats:f.c.sats||f.c.ats),true);return lacks(f,id);});}).catch(function(){});}
 function send(){var go=function(f){var x=new File([f.blob],f.name,{type:'application/zip'});
   lacks(f);return navigator.share({files:[x],title:f.name}).then(function(){ready=null;},function(e){
    if(e&&e.name==='NotAllowedError'){ready=f;setTimeout(function(){ready=null;},120000);say('الملف جاهز — اضغط «إرسال» مرةً أخرى',true);}});};
  if(ready){go(ready);return;}fresh().then(function(){return make();}).then(go,function(){});}
 var can=false;try{can=!!(navigator.canShare&&navigator.canShare({files:[new File(['x'],'a.zip',{type:'application/zip'})]}));}catch(_){}
 $('bksh').style.display=can?'':'none';
 $('bkdl').onclick=function(){save();};$('bksh').onclick=send;
 $('bknow').onclick=function(){kick(true);say('يأخذ نسخةً جديدة من الجهاز الرئيسي…',true);setTimeout(draw,800);};
 $('bkph').onchange=function(){var v=!$('bkph').checked;MWB.get('mt','on:'+b).then(function(m){if(!m)return;
  return MWB.mark(m,{nophoto:v,phs:''});}).then(function(){if(!v)kick(true);draw();});};
 $('bkrm').onclick=function(){MW.confirm('حذف النسخ من هذا الجهاز','تُحذف كل النسخ المحفوظة على هذا الجوال أو الكمبيوتر، ويتوقف الحفظ عليه حتى تفتح هذه اللوحة من جديد.\n\nلا يتغيّر شيءٌ على الجهاز الرئيسي.')
  .then(function(y){if(!y)return;MWB.clear().then(function(){location.href=b;});});};
 $('bklan').style.display=window.isSecureContext?'none':'';
 // سفاري يمسح محفوظات موقعٍ لم يُفتح سبعة أيام — إلا أيقونة الشاشة الرئيسية
 var ios=/iP(hone|ad|od)/.test(navigator.userAgent)||(/Macintosh/.test(navigator.userAgent)&&navigator.maxTouchPoints>1),
  app=navigator.standalone===true||(window.matchMedia&&matchMedia('(display-mode: standalone)').matches);
 $('bkios').style.display=ios&&!app?'':'none';
 (off()?Promise.resolve():MWB.on(b)).then(function(){draw();if(!off())kick(false);},draw);
 setInterval(function(){if(!document.hidden&&!busy)draw();},1500);
 try{if(navigator.storage&&navigator.storage.persist)navigator.storage.persist().catch(function(){});}catch(_){}
})();
"""


RESCUE_JS = LIB_JS + r"""
MWB.list().then(function(L){if(!L.length||document.querySelector('a[href$="/backup"]'))return;
 var b=document.createElement('button'),p=document.createElement('p');p.id='bkres';b.id='bkresb';
 b.style.cssText='margin:20px auto;padding:12px 18px;border:0;border-radius:12px;background:#c9a24a;color:#2b2010;font:700 16px system-ui,Tahoma';
 b.textContent='🛡️ تنزيل نسختك الاحتياطية المحفوظة هنا — '+(L[0].sats||L[0].ats);
 b.onclick=function(){b.disabled=true;p.textContent='يجهّز الملف…';var i=0;
  // نسخةٌ تلفت على الجوال: تُنزَّل التي قبلها
  function one(){return MWB.file(L[i].id,true).catch(function(e){if(++i<L.length)return one();throw e;});}
  one().then(function(f){var a=document.createElement('a'),u=URL.createObjectURL(f.blob);a.href=u;a.download=f.name;
   document.body.appendChild(a);a.click();a.remove();setTimeout(function(){URL.revokeObjectURL(u);},120000);
   p.textContent='نُزّل الملف «'+f.name+'» — تجده في «التنزيلات».';b.disabled=false;},
   function(){p.textContent='تعذّر تجهيز الملف — أعد المحاولة';b.disabled=false;});};
 document.body.appendChild(b);document.body.appendChild(p);}).catch(function(){});
"""


def rescue():
    """بابٌ إلى النسخ المحفوظة على الجوال من صفحة «الرابط موقوف» نفسها."""
    return "<script>" + RESCUE_JS + "</script>"


def page(base, csrf):
    """صفحة اللوحة — تعمل كاملةً مما على الجوال، والجهاز مطفأ."""
    from services import manager_web as mweb
    ic = mweb.icon
    inner = (
        f'<div class="bkbox"><div class="ptitle"><h2>{ic("backup", 22)}نسخة '
        'احتياطية</h2></div><div class="panel"><div class="bkst"><span '
        'class="em" id="bkem">⏳</span><div class="tx"><b id="bkh">…</b><div '
        'class="s" id="bks"></div></div></div><div class="bkbar" id="bkp" '
        'style="display:none"><i></i></div><div class="msg bad" id="bkw" '
        'style="display:none;margin-top:12px"></div><div class="bkact"><button'
        ' class="btn gold" id="bkdl" disabled>⬇ تنزيل النسخة</button><button '
        'class="btn" id="bksh" disabled style="display:none">📤 إرسال</button>'
        '<button class="btn gh" id="bknow">↻ خذ نسخة الآن</button></div><div '
        'class="note" id="bkm"></div><label class="bkck"><input '
        'type="checkbox" id="bkph" checked> مع صور الموديلات والفواتير</label>'
        '<p class="note" style="margin-bottom:0">تُحفظ النسخة وحدها على هذا '
        'الجهاز كلما فتحت الرابط وتغيّر شيء، وتُنزَّل من هنا ولو تعطّل الجهاز '
        'الرئيسي أو تغيّر الرابط. فيها حساباتك كلها: لا ترسلها إلى أحد.</p>'
        '<p class="msg info" id="bklan" style="display:none;margin:12px 0 0">'
        'هذا رابط الشبكة الداخلية: لا تُفتح صفحته والجهاز مطفأ — نزّل النسخة '
        'واحفظ الملف، أو استعمل الرابط الذي يبدأ بـ https.</p>'
        '<p class="msg info" id="bkios" style="display:none;margin:12px 0 0">'
        'على الآيفون: يمسح سفاري المحفوظ إن لم يُفتح الرابط سبعة أيام. اضغط '
        '«مشاركة» ← «إضافة إلى الشاشة الرئيسية»، ثم افتح «نسخة احتياطية» من '
        'الأيقونة مرةً واحدة — فتبقى النسخة محفوظة.</p></div>'
        '<div class="panel" id="bkold" style="display:none"><h3>نسخٌ أقدم</h3>'
        '<div class="bkl" id="bkol"></div></div>'
        '<details class="panel bkhow"><summary>كيف أستعيدها على جهازٍ جديد؟'
        '</summary><ol><li>ثبّت البرنامج على الجهاز الجديد.</li><li>نزّل '
        'النسخة من هنا وانقل الملف إليه كما هو.</li><li>في شاشة الدخول اضغط '
        '«♻ استعادة»، ثم «📄 ملف من الرابط…» واختر الملف.</li><li>اضغط «استعد'
        ' الآن»، ثم ادخل باسمك وكلمة مرورك كالمعتاد.</li></ol></details>'
        '<p style="text-align:center"><button class="btn sm gh" id="bkrm">حذف '
        'النسخ من هذا الجهاز</button></p></div>')
    return mweb.frame(base, "backup", "نسخة احتياطية", inner, csrf,
                      css=PAGE_CSS, js=PAGE_JS)

