// بحث الأسماء من الفهرس المحفوظ — نسخةٌ حرفيّة مما في services/models_web._SW_JS (يطابقهما tools/check_link_cloud.py)
function nz(t){return String(t||'').trim().toLowerCase().replace(/[أإآ]/g,'ا').replace(/ة/g,'ه')
 .replace(/ى/g,'ي').replace(/ـ/g,'').split(/\s+/).filter(Boolean).join(' ');}
function look(w,u,ix){var n=nz((u.searchParams.get('q')||'').slice(0,60)),st=[],hs=[];if(!n)return [];
 if(w==='models')return (ix.models||[]).filter(function(m){return nz(m).indexOf(n)>=0;}).slice(0,14)
  .map(function(m){return {label:m};});
 if(w==='acc'){var pp=u.searchParams.get('p')==='1';
  (ix.acc||[]).forEach(function(r){if(pp&&!r.p)return;var nm=nz(r.name),cd=String(r.code),s0=String(r.name),
   i=s0.indexOf(':'),core=nz(i>=0?s0.slice(i+1):s0);
   if(cd.indexOf(n)===0||nm.indexOf(n)===0||core.indexOf(n)===0)st.push(r);
   else if(nm.indexOf(n)>=0||cd.indexOf(n)>=0)hs.push(r);});
  return st.concat(hs).slice(0,30).map(function(r){return {id:r.id,code:r.code,name:r.name,label:r.label,sub:r.sub,group:r.group};});}
 var sb=u.searchParams.get('s')==='buy';                 // جهات قسم المشتريات في التحليل (5.12.142)
 (ix.party||[]).forEach(function(r){if(w==='cust'&&(sb?!r.b:r.type!=='customer'))return;var nm=nz(r.label);
  if(nm.indexOf(n)===0||String(r.code).indexOf(n)===0)st.push(r);else if(nm.indexOf(n)>=0)hs.push(r);});
 var L=st.concat(hs);L=w==='cust'&&!sb?L.slice(0,60).filter(function(r){return r.c;}).slice(0,14):L.slice(0,14);
 return L.map(function(r){return {id:r.id,label:r.label,acc:r.acc,type:r.type,sub:r.sub};});}
