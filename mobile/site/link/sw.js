/* رابط المدير وجهاز البرنامج مطفأ (5.12.135): يعرض آخر نسخةٍ سحابية بصفحاتها وصورها كما هي — للعرض وحده.
 * النسخة تُنزَّل مشفّرة وتُفكّ على هذا الجهاز وحده؛ والجديدة تحلّ محل السابقة ولا يُنزَّل منها إلا ما تغيّر. */
const VERSION = "dev";
/*MC_JS*/
var C='mc-v1',D='mc-v2',PK={},CK={},ST={};
self.addEventListener('install',function(){self.skipWaiting();});
self.addEventListener('activate',function(e){e.waitUntil(self.clients.claim());});
function db(){return new Promise(function(ok,no){var q=indexedDB.open('mc',1);q.onupgradeneeded=function(){q.result.createObjectStore('l',{keyPath:'id'});};
 q.onsuccess=function(){ok(q.result);};q.onerror=function(){no(q.error);};});}
function rec(id,put){return db().then(function(d){return new Promise(function(ok,no){var t=d.transaction('l',put?'readwrite':'readonly'),s=t.objectStore('l'),
 r=put?s.put(put):s.get(id);t.oncomplete=function(){d.close();ok(put||r.result);};t.onerror=function(){d.close();no(t.error);};});});}
function key(id){return self.location.origin+'/m/c/'+id+'/.copy';}
// النسخة قطعاً (برنامج 5.12.138 فأحدث) — وإلا فالمتصلة كما كانت
function store(id){return ST[id]||(ST[id]=MC.store(D,'/m/c/'+id,function(){return rec(id).then(function(R){
 return R&&{a:R.a,id:id,p:R.p,key:function(share){return MC.key(R.t,R.ph,share);}};});}));}
function copy(id){return store(id).copy().then(function(pk){return pk||copy1(id);});}
function forget(id){delete PK[id];return Promise.all([store(id).drop(),caches.open(C).then(function(c){return c['delete'](key(id));})]);}
// النسخة المحفوظة على هذا الجهاز — تُفتح مرةً وتبقى مفتوحة ما دام العامل حياً
function copy1(id){return caches.open(C).then(function(c){return c.match(key(id));}).then(function(r){
 if(!r)return null;var g=r.headers.get('X-Gen');if(PK[id]&&PK[id].g===g)return PK[id].p;
 var p=r.arrayBuffer().then(function(b){return MC.load(new Uint8Array(b));}).then(function(pk){pk.at=+r.headers.get('X-At')||0;pk.gen=g;return pk;});
 PK[id]={g:g,p:p};p.catch(function(){delete PK[id];});return p;});}
function esc(s){return String(s==null?'':s).replace(/[&<>"]/g,function(c){return {'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c];});}
var CSP="default-src 'none'; img-src 'self' data:; style-src 'unsafe-inline'; script-src 'unsafe-inline'; connect-src 'self'; form-action 'self'; base-uri 'none'";
// سياسة الصفحة من النسخة نفسها — ما لم تفتح باباً إلى موقعٍ آخر
function safe(s){return s&&/^[a-z0-9':; -]+$/i.test(s)&&!/https?:|wss?:|blob:|filesystem:/i.test(s)?s:CSP;}
function html(t,csp){return new Response(t,{status:200,headers:{'Content-Type':'text/html; charset=utf-8','Content-Security-Policy':csp||CSP,
 'Referrer-Policy':'no-referrer','X-Frame-Options':'DENY','X-MC':'1'}});}
function note(id,title,text){return html('<!DOCTYPE html><html dir="rtl" lang="ar"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'+
 '<title>رابط المدير</title></head><body style="font-family:system-ui,Tahoma,sans-serif;text-align:center;padding:48px 20px;color:#5a4a36;background:#FBF8F1">'+
 '<div style="font-size:34px">☁️</div><h3 style="margin:12px 0 6px">'+title+'</h3><p style="color:#8a7a66;max-width:420px;margin:8px auto;line-height:1.8">'+text+'</p>'+
 '<p style="margin-top:18px"><a href="javascript:history.back()" style="display:inline-block;padding:10px 18px;border-radius:10px;background:#c9a24a;color:#2b2010;font-weight:700;text-decoration:none">رجوع</a> '+
 '<a href="/m/c/'+id+'" style="display:inline-block;padding:10px 18px;border-radius:10px;border:1px solid #c9a24a;color:#8a5a2a;text-decoration:none">الرئيسية</a></p></body></html>');}
// يعمل داخل الصفحة: يسأل العامل «عاد الجهاز؟ جاءت نسخةٌ أحدث؟» — ولا يقطع قراءةً ولا كتابة
var PAGE_JS='(function(){var id="@ID@",last=Date.now(),go=null,up=0;["scroll","touchstart","keydown","mousedown","input"].forEach(function(e){addEventListener(e,function(){last=Date.now();},{passive:true,capture:true});});'+
 'var s=navigator.serviceWorker;if(!s)return;function ask(){if(!document.hidden&&s.controller)s.controller.postMessage({t:"mc",id:id});}'+
 's.addEventListener("message",function(e){var d=e.data||{};if(d.id!==id)return;if(d.mc==="new"&&!up)go=function(){location.reload();};'+
 'if(d.mc==="live"){var u=d.u+location.pathname.slice(("/m/c/"+id).length)+location.search,b=document.getElementById("mcup");if(b){b.href=u;b.hidden=false;}'+
 'var k="mc_try_"+id,t=+(localStorage.getItem(k)||0);if(d.go&&Date.now()-t>60000)up=1,go=function(){localStorage.setItem(k,Date.now());location.replace(u);};}});'+
 'setInterval(function(){if(go&&!document.hidden&&Date.now()-last>3000){var f=go;go=null;f();}},700);'+
 'setTimeout(ask,800);setInterval(ask,15000);document.addEventListener("visibilitychange",ask);})();';
// قطعةٌ استُبدلت في السحابة قبل أن تصل: تُؤخذ الجديدة وتُعاد
function show(id,r,rel){return show1(id,r,rel).catch(function(e){if(!e||e.mc!=='gen')throw e;return pull(id).then(function(){return show1(id,r,rel);});})
 .catch(function(e){return copy(id).then(function(pk){if(!pk)throw e;return note(id,'لا يوجد اتصال','هذه الصفحة لم تصل هذا الجوال بعد — تأكد من الإنترنت ثم أعد فتحها.');});});}
function show1(id,r,rel){return copy(id).then(function(pk){
 if(!pk)return fetch(r);                               // لا نسخة هنا بعد: صفحة الفتح تُنزّلها
 var hit=MC.near(pk,rel);
 if(hit===null){if(/^\/ops|^\/tax|[?&]edit=/.test(rel))return note(id,'التسجيل والتعديل يحتاجان جهاز البرنامج','هذه نسخةٌ للعرض من آخر ما في الدفاتر. حين يُشغَّل جهاز البرنامج يفتح الرابط منه وحده وتُسجَّل العمليات كالمعتاد.');
  if(/^\/sec/.test(rel))return note(id,'الرموز والأقفال تُضبط من جهاز البرنامج','هذه نسخةٌ للعرض — تُفتح هذه الصفحة حين يعمل جهاز البرنامج.');
  if(/^\/backup/.test(rel))return note(id,'النسخ الاحتياطية على الجوال نفسه','تُفتح من الجوال الذي يحفظها، أو حين يعمل جهاز البرنامج.');
  return note(id,'هذه الصفحة ليست في النسخة السحابية','إما أنها لوحةٌ مقفلةٌ برمز (لا تخرج من جهاز البرنامج)، أو فترةٌ لم تُحفظ. تُفتح حين يعمل جهاز البرنامج.');}
 return pk.page(hit,'/m/c/'+id).then(function(x){var T=MC.when(pk.at),t=x.b,
   // لا شريط ولا شرح — إلا بابٌ يظهر حين يعود الجهاز ولم ينتقل إليه الجوال وحده
   bar='<a id="mcup" hidden href="#" style="display:block;background:#2b2723;color:#ffd98a;font:700 14px/1.6 system-ui,Tahoma,sans-serif;padding:8px 12px;text-align:center">جهاز البرنامج يعمل الآن — افتح منه</a>';
  t=t.replace(/<link rel="manifest"[^>]*>/,'').replace(/● مباشر( · \d{4}-\d\d-\d\d \d\d:\d\d)?/g,'☁ آخر نسخة · '+T)
   .replace(/مباشرةً من الجهاز الرئيسي( · \d{4}-\d\d-\d\d \d\d:\d\d)?/g,function(m,w){return 'جهاز البرنامج مطفأ'+(w?' — آخر نسخة '+T:'');})
   .replace('كل الأرقام من الجهاز الرئيسي لحظة الفتح','كل الأرقام كما كانت وقت هذه النسخة')
   .replace(/<head>/i,function(m){return m+'<script>window.__mcv=1</script><style>.elockb,.mfoot,#inst,#instmsg,#mcup[hidden]{display:none!important}</style>';})
   .replace(/<body([^>]*)>/i,function(m){return m+bar;});
  var j='<script>'+PAGE_JS.replace('@ID@',id)+'</script>',i=t.lastIndexOf('</body>');t=i>=0?t.slice(0,i)+j+t.slice(i):t+j;
  return html(t,safe(x.s));});});}
// ── بحث الأسماء (بقواعد البرنامج نفسها — كما في models_web._SW_JS) ──
/*LOOK_JS*/
function json(x){return new Response(JSON.stringify(x),{status:200,headers:{'Content-Type':'application/json; charset=utf-8','X-MC':'1'}});}
var GIF=Uint8Array.from(atob('R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7'),function(c){return c.charCodeAt(0);});
self.addEventListener('fetch',function(e){var r=e.request,u=new URL(r.url);if(u.origin!==self.location.origin)return;
 var m=u.pathname.match(/^\/m\/c\/([0-9a-f]{32})(\/.*)?$/);if(!m)return;var id=m[1],p=m[2]||'';if(p==='/')p='';
 if(r.method!=='GET'&&r.mode==='navigate'){e.respondWith(note(id,'يحتاج جهاز البرنامج','هذه نسخةٌ للعرض — تعمل اللوحات المقفلة والتسجيل حين يُشغَّل جهاز البرنامج.'));return;}
 if(r.method!=='GET'){e.respondWith(json({ok:false,error:'هذه نسخةٌ للعرض — التسجيل والتعديل يعملان حين يُشغَّل جهاز البرنامج'}));return;}
 // «خروج»: تُمسح النسخة ورمزها من هذا الجوال — ويُطلب الرمز من جديد
 if(p==='/logout'){e.respondWith(rec(id).then(function(R){if(R){delete R.p;delete R.ph;return rec(id,R);}}).then(function(){return forget(id);}).then(function(){return Response.redirect('/m/c/'+id,302);}));return;}
 // الصور والخطّ من النسخة نفسها (وما لم يصل بعد: فراغٌ لا علامة عطل)
 if(/^\/(img|font|\.p)\//.test(p)){var nav=r.mode==='navigate';e.respondWith(copy(id).then(function(pk){return pk&&pk.asset?pk.asset(p):null;}).catch(function(){return null;}).then(function(a){
   if(a)return new Response(a.b,{status:200,headers:{'Content-Type':a.c,'Cache-Control':'no-cache','X-MC':'1'}});
   return nav?note(id,'الصورة ليست في النسخة السحابية بعد','تصل مع النسخة القادمة خلال دقائق، أو تُفتح حين يعمل جهاز البرنامج.'):
    /^\/font/.test(p)?new Response('',{status:404}):new Response(GIF,{status:200,headers:{'Content-Type':'image/gif'}});}));return;}
 if(r.mode==='navigate'){e.respondWith(show(id,r,p+u.search).catch(function(){return fetch(r);}));return;}
 var a=p.match(/^\/api\/(acc|party|cust|models)$/);
 if(a){e.respondWith(copy(id).then(function(pk){return pk&&pk.has('/offline/index')?pk.page('/offline/index',''):null;}).then(function(x){
   return json(x?look(a[1],u,JSON.parse(x.b)):[]);}).catch(function(){return json([]);}));return;}
 if(/^\/api\//.test(p)){e.respondWith(json({ok:false,error:'يحتاج جهاز البرنامج'}));return;}
 e.respondWith(new Response('',{status:404,headers:{'X-MC':'1'}}));});
// ── نسخةٌ أحدث؟ عاد الجهاز؟ ──
function pull(id,on){return store(id).pull(on).then(function(h){if(h===null||h===false)return h;
 if(h===true)return Promise.all([store(id).meta(),store(id).copy()]).then(function(x){return rec(id).then(function(R){
   if(R&&R.name!==(x[1].hd.name||'')){R.name=x[1].hd.name||'';return rec(id,R);}});}).then(function(){delete PK[id];
   return caches.open(C).then(function(c){return c['delete'](key(id));});}).then(function(){return true;});
 return pull1(id,h,on);});}
function pull1(id,h,on){return rec(id).then(function(R){
 return Promise.resolve().then(function(){return caches.open(C).then(function(c){return c.match(key(id)).then(function(o){
   var seen=Math.max(+h.at||0,+h.seen||0)+(Date.now()-(+h.now||Date.now()));
   if(o&&o.headers.get('X-Gen')===h.gen){if(Math.abs(seen-(+o.headers.get('X-At')))<60000)return false;   // هي نفسها: وقتُها وحده
    return o.arrayBuffer().then(function(b){return put(c,id,b,h.gen,seen);}).then(function(){return false;});}
   return MC.key(R.t,R.ph,h.share).then(function(k){return MC.pull(R.a,id,R.p,h,on).then(function(b){return MC.unseal(b,k);});})
    .then(function(b){return MC.load(b).then(function(pk){R.name=pk.hd.name||'';return put(c,id,b,h.gen,seen);});})
    .then(function(){return rec(id,R);}).then(function(){return true;});});});});});}
function put(c,id,b,gen,at){return c.put(key(id),new Response(b,{headers:{'X-Gen':gen,'X-At':String(at),'Content-Type':'application/octet-stream'}}));}
// هل يعمل جهاز البرنامج؟ يسأله الجوال نفسه (2: يصل إليه) والسحابةُ معه (1: يعمل، ولم يصل إليه هذا الجوال)
function up(R){var api=fetch(R.a+'?a=up&h='+encodeURIComponent(R.h),{cache:'no-store'}).then(function(r){return r.json();}).then(function(j){return j.up?1:0;},function(){return 0;}),
  me=fetch('https://'+R.h+'/m/up',{cache:'no-store',credentials:'omit'}).then(function(r){return r.ok?2:0;},function(){return 0;});
 return new Promise(function(ok){me.then(function(x){if(x)ok(x);else api.then(ok);});
  // السحابة تراه والجوال لم يجب بعد: مهلةٌ قصيرة ثم يُؤخذ بقولها
  api.then(function(x){if(x)setTimeout(function(){ok(x);},2500);});});}
self.addEventListener('message',function(e){var d=e.data||{},src=e.source;
 function say(m){m.id=d.id;if(d.q)m.q=d.q;if(src)src.postMessage(m);}
 if(d.t==='pull'){e.waitUntil(pull(d.id,function(n,all){say({mc:'part',n:n,all:all});}).then(function(x){if(x===null)throw 0;say({mc:'ok',fresh:x});}).catch(
  function(x){say({mc:'no',e:x&&x.mc||'net',salt:x&&x.salt,left:x&&x.left});}));return;}
 if(d.t==='up'){e.waitUntil(rec(d.id).then(function(R){return R?up(R):0;}).then(function(x){say({mc:'up',up:x});},function(){say({mc:'up',up:0});}));return;}
 if(d.t==='drop'){e.waitUntil(forget(d.id));return;}
 if(d.t!=='mc'||!d.id||Date.now()-(CK[d.id]||0)<(d.now?0:12000))return;CK[d.id]=Date.now();
 e.waitUntil(rec(d.id).then(function(R){if(!R)return;return Promise.all([
  up(R).then(function(x){if(x)say({mc:'live',go:x===2,u:'https://'+R.h+'/m/'+R.t});}),
  pull(d.id).then(function(x){if(x)say({mc:'new'});return store(d.id).fill();},function(x){
   // أُوقف الرابط أو تغيّر من البرنامج: تُمسح نسخته من هنا كذلك
   if(x&&x.mc==='none')return forget(d.id).then(function(){say({mc:'new'});});})]);}));});
