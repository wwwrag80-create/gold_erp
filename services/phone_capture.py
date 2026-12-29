# -*- coding: utf-8 -*-
"""تصوير صورةٍ بالجوال لخانة الصورة في البرنامج (5.12.68).

في شاشة المبيعات والمرتجعات (وكل مكانٍ تُضاف فيه صورة): «📱 تصوير بالجوال»
يُظهر رمز QR. يمسحه المستخدم بجواله فتُفتح صفحةٌ صغيرة على خادم الجهاز
نفسه (خادم رابط المدير) — زرّ «افتح الكاميرا» يفتح كاميرا الجوال، فيصوّر
ويرى الصورة ثم «✔ موافق»، فتُصغَّر في الجوال وتُرسل، وتظهر في الخانة فوراً.

الأمان:
  · لكل صورةٍ رمزٌ عشوائي طويل (لا يُخمَّن) صالحٌ عشر دقائق ولصورةٍ واحدة
  · لا يُقبل إلا ملفّ صورة حقيقي (JPEG · PNG · WebP) وبحدٍّ أقصى للحجم
  · لا يقرأ شيئاً من بيانات البرنامج ولا يكتب فيها — يحفظ الصورة في مجلدٍ
    مؤقت، والشاشة تنسخها إلى مكانها كما تنسخ الصورة المختارة من الملفات
"""
import json
import secrets
import threading
import time
from pathlib import Path

import config
from core import safefile

PREFIX = "cap"
TTL = 10 * 60                      # صلاحية الرمز: عشر دقائق
MAX_BYTES = 15 * 1024 * 1024       # أكبر صورةٍ تُقبل (بعد تصغيرها في الجوال)
KEEP_DAYS = 2                      # الصور المؤقتة تُمحى بعد يومين

_lock = threading.Lock()
_sessions = {}                     # رمز ← {created, status, path, ext}


# ══════════════════════════════════════════════════════════════════
#  الجلسات
# ══════════════════════════════════════════════════════════════════

def _dir():
    d = Path(str(config.BASE_DIR)) / "data" / "phone_capture"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _cleanup():
    """صورٌ مؤقتة قديمة ورموزٌ انتهت — تُمحى."""
    now = time.time()
    with _lock:
        for tok in [t for t, s in _sessions.items()
                    if now - s["created"] > TTL * 3]:
            _sessions.pop(tok, None)
    try:
        for f in _dir().glob("cap_*"):
            if now - f.stat().st_mtime > KEEP_DAYS * 86400:
                f.unlink()
    except OSError:
        pass


def register():
    from services import photo_server
    photo_server.add_route(PREFIX, handle, max_post=MAX_BYTES)


def new_session():
    """رمزٌ جديد لصورةٍ واحدة — ويُشغَّل الخادم ويُسجَّل المسار إن لزم."""
    _cleanup()
    register()
    from services import photo_server
    photo_server.ensure_running()
    tok = secrets.token_urlsafe(24)
    with _lock:
        _sessions[tok] = {"created": time.time(), "status": "waiting",
                          "path": None}
    return tok


def status(tok):
    """(الحالة، مسار الصورة): waiting · done · expired · cancelled."""
    with _lock:
        s = _sessions.get(tok)
        if not s:
            return "expired", None
        if s["status"] == "waiting" and time.time() - s["created"] > TTL:
            s["status"] = "expired"
        return s["status"], s["path"]


def opened(tok):
    """هل فتح الجوال صفحة هذا الرمز؟ — فإن لم يفتحها فالمانع في الشبكة."""
    with _lock:
        return bool((_sessions.get(tok) or {}).get("opened"))


def cancel(tok):
    with _lock:
        s = _sessions.get(tok)
        if s and s["status"] == "waiting":
            s["status"] = "cancelled"


def _hosts(fallback):
    """[(الوصف، العنوان)] — كل شبكةٍ يبلغ منها الجوالُ هذا الجهاز الآن،
    **ولو كانت بلا إنترنت** (5.12.97): ما يبثّه الجهاز نفسه، ثم الواي فاي أو
    نقطة اتصال الجوال، ثم السلك."""
    from services import lan
    names = {"direct": "الشبكة التي يبثّها هذا الجهاز",
             "wifi": "الواي فاي نفسه أو نقطة اتصال الجوال",
             "cable": "شبكة الراوتر نفسها", "other": "شبكة أخرى"}
    out = [(names[a["kind"]], a["ip"]) for a in lan.addresses()]
    return out or ([("الشبكة نفسها", fallback)] if lan.usable(fallback)
                   else [])


def urls(tok):
    """[(الوصف، الرابط)] — الشبكة نفسها أولاً، ثم رابط المدير الثابت إن وُجد
    (يصل من أي مكان: Tailscale)."""
    from urllib.parse import urlsplit
    from services import photo_server
    out = []
    addr = photo_server.current()
    if addr:
        # 5.12.69: عنوان الجهاز يُقرأ **الآن** لا عند تشغيل الخادم — فإن
        # انتقل الجهاز إلى شبكةٍ أخرى (نقطة اتصال الجوال مثلاً) بعد فتح
        # البرنامج حمل الرمز عنوانه الجديد. والخادم يستمع على كل الشبكات
        try:
            hosts = _hosts(photo_server.lan_ip() or addr[0])
        except Exception:
            hosts = [("الشبكة نفسها", addr[0])]
        out += [(label, f"http://{ip}:{addr[1]}/{PREFIX}/{tok}")
                for label, ip in hosts if not ip.startswith("127.")]
    try:
        from services import models_web
        fx = models_web.fixed_url()
        host = urlsplit(fx).netloc if fx else ""
        if host:
            out.append(("الرابط الثابت — يلزمه إنترنت",
                        f"https://{host}/{PREFIX}/{tok}"))
    except Exception:
        pass
    return out


# ══════════════════════════════════════════════════════════════════
#  الخادم: صفحة الجوال · استلام الصورة
# ══════════════════════════════════════════════════════════════════

def _kind(raw):
    """امتداد الصورة من بايتاتها — أو "" إن لم تكن صورةً مقبولة."""
    if raw[:3] == b"\xff\xd8\xff":
        return ".jpg"
    if raw[:8] == b"\x89PNG\r\n\x1a\n":
        return ".png"
    if raw[:4] == b"RIFF" and raw[8:12] == b"WEBP":
        return ".webp"
    return ""


def _json(code, obj):
    return {"code": code, "body": json.dumps(obj, ensure_ascii=False),
            "ctype": "application/json; charset=utf-8",
            "headers": {"Cache-Control": "no-store"}}


def _page(code, html):
    return {"code": code, "body": html, "ctype": "text/html; charset=utf-8",
            "headers": {"Cache-Control": "no-store",
                        "X-Robots-Tag": "noindex"}}


def handle(method, parts, query, headers, body):
    tok = parts[0] if parts else ""
    st, _path = status(tok) if tok else ("expired", None)
    if method == "GET":
        if st != "waiting":
            return _page(410, _GONE_PAGE)
        with _lock:
            if tok in _sessions:
                _sessions[tok]["opened"] = True
        return _page(200, _CAM_PAGE)
    if method != "POST":
        return _json(405, {"ok": False, "msg": "طلبٌ غير مقبول"})
    if st != "waiting":
        return _json(410, {"ok": False, "msg": "انتهت صلاحية الرمز — أعد فتح"
                                               " نافذة التصوير في البرنامج"})
    raw = body or b""
    if not raw:
        return _json(400, {"ok": False, "msg": "لم تصل صورة"})
    if len(raw) > MAX_BYTES:
        return _json(413, {"ok": False, "msg": "الصورة أكبر من المسموح"})
    ext = _kind(raw)
    if not ext:
        return _json(415, {"ok": False, "msg": "هذا الملف ليس صورة مقبولة"
                                               " (JPG · PNG · WebP)"})
    path = _dir() / f"cap_{int(time.time())}_{tok[:8]}{ext}"
    try:
        safefile.write_bytes(path, raw)
    except OSError:
        return _json(500, {"ok": False, "msg": "تعذّر حفظ الصورة على الجهاز"})
    with _lock:
        s = _sessions.get(tok)
        if not s or s["status"] != "waiting":
            try:
                path.unlink()
            except OSError:
                pass
            return _json(410, {"ok": False, "msg": "انتهت صلاحية الرمز"})
        s["status"], s["path"] = "done", str(path)
    return _json(200, {"ok": True})


_GONE_PAGE = (
    "<!DOCTYPE html><html dir='rtl' lang='ar'><meta charset='utf-8'>"
    "<meta name='viewport' content='width=device-width,initial-scale=1'>"
    "<title>تصوير</title><body style='font-family:system-ui,Tahoma;"
    "padding:34px 20px;text-align:center;color:#555;background:#faf7f0'>"
    "<div style='font-size:46px'>⌛</div><h3>انتهت صلاحية هذا الرمز</h3>"
    "<p>افتح «📱 تصوير بالجوال» من جديد في البرنامج وامسح الرمز الجديد."
    "</p></body></html>")


_CAM_PAGE = r"""<!DOCTYPE html>
<html dir="rtl" lang="ar"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,maximum-scale=1">
<meta name="robots" content="noindex">
<title>تصوير صورة للبرنامج</title>
<style>
*{box-sizing:border-box}
body{margin:0;font-family:system-ui,-apple-system,Tahoma,sans-serif;
 background:#faf7f0;color:#3b3326;text-align:center}
.top{background:#2b2418;color:#f3e3b5;padding:14px 12px;font-weight:bold;
 font-size:17px}
.box{padding:18px 16px}
.btn{display:block;width:100%;border:0;border-radius:14px;padding:16px;
 font-size:18px;font-weight:bold;margin:10px 0;cursor:pointer}
.gold{background:#a8832b;color:#fff}
.ok{background:#2e7d32;color:#fff}
.ghost{background:#efe7d6;color:#3b3326}
.hint{color:#7a6e58;font-size:14px;line-height:1.7}
#prev{max-width:100%;max-height:58vh;border-radius:12px;
 box-shadow:0 2px 10px rgba(0,0,0,.18);background:#fff}
.hide{display:none}
#msg{margin-top:10px;font-size:15px}
.err{color:#b3261e}
.big{font-size:56px;margin:18px 0 6px}
</style></head><body>
<div class="top">📷 تصوير صورة للبرنامج</div>
<div class="box">
 <div id="s-pick">
  <p class="hint">صوّر ما تريد ثم راجع الصورة واضغط «موافق»<br>
   فتظهر في الخانة على جهاز الكمبيوتر.</p>
  <label class="btn gold" for="cam">📷 افتح الكاميرا</label>
  <label class="btn ghost" for="gal">🖼 اختر من صور الجوال</label>
  <input id="cam" class="hide" type="file" accept="image/*" capture="environment">
  <input id="gal" class="hide" type="file" accept="image/*">
 </div>
 <div id="s-rev" class="hide">
  <img id="prev" alt="">
  <button id="send" class="btn ok">✔ موافق — أرسل إلى البرنامج</button>
  <label class="btn ghost" for="cam">↺ إعادة التصوير</label>
 </div>
 <div id="s-done" class="hide">
  <div class="big">✅</div>
  <h3>وصلت الصورة إلى البرنامج</h3>
  <p class="hint">يمكنك إغلاق هذه الصفحة.</p>
 </div>
 <div id="msg"></div>
</div>
<script>
(function(){
 var blob=null, busy=false;
 function $(i){return document.getElementById(i);}
 function show(s){['s-pick','s-rev','s-done'].forEach(function(k){
   $(k).className=(k===s?'':'hide');});}
 function say(t,bad){$('msg').textContent=t||'';$('msg').className=bad?'err':'';}
 function took(e){
  var f=e.target.files&&e.target.files[0]; e.target.value='';
  if(!f)return; say('جارٍ تجهيز الصورة…');
  var url=URL.createObjectURL(f), img=new Image();
  img.onload=function(){
   var max=1600,w=img.naturalWidth,h=img.naturalHeight,
       k=Math.min(1,max/Math.max(w,h)),c=document.createElement('canvas');
   c.width=Math.max(1,Math.round(w*k)); c.height=Math.max(1,Math.round(h*k));
   c.getContext('2d').drawImage(img,0,0,c.width,c.height);
   URL.revokeObjectURL(url);
   c.toBlob(function(b){
    if(!b){blob=f;$('prev').src=URL.createObjectURL(f);}
    else{blob=b;$('prev').src=URL.createObjectURL(b);}
    say('');show('s-rev');},'image/jpeg',0.88);
  };
  img.onerror=function(){blob=f;$('prev').src=url;say('');show('s-rev');};
  img.src=url;
 }
 $('cam').addEventListener('change',took);
 $('gal').addEventListener('change',took);
 $('send').addEventListener('click',function(){
  if(!blob||busy)return; busy=true; $('send').disabled=true;
  say('جارٍ الإرسال…');
  fetch(location.pathname,{method:'POST',
   headers:{'Content-Type':blob.type||'image/jpeg'},body:blob})
  .then(function(r){return r.json().catch(function(){return {ok:false,
     msg:'تعذّر الإرسال ('+r.status+')'};});})
  .then(function(j){
   busy=false; $('send').disabled=false;
   if(j&&j.ok){say('');show('s-done');}
   else{say((j&&j.msg)||'تعذّر الإرسال',true);}
  })
  .catch(function(){busy=false;$('send').disabled=false;
   say('تعذّر الإرسال — تأكد أن الجوال والكمبيوتر على الشبكة نفسها ثم أعد المحاولة',
       true);});
 });
})();
</script></body></html>"""
