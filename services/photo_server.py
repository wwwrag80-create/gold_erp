# -*- coding: utf-8 -*-
"""خادم صور الموديلات المحلي — لفتح صور الفاتورة من الجوال بـ QR.

**المشكلة**: صور الموديلات ملفات على جهاز المصنع. ورمز QR يحمل نصاً
لا ملفاً، والجوال لا يفتح مساراً على جهاز آخر. فلا سبيل لأن يرى من
بيده الفاتورة الورقية شكل الأطقم التي فيها.

**الحل**: خادم صغير داخل النظام نفسه يعرض صفحة صور الفاتورة على شبكة
المصنع المحلية، ورمز QR يحمل عنوانها. يصوّر الموظف الرمز بجواله
المتصل بشبكة المصنع فتفتح الصور فوراً.

**الحدود المقصودة**:
* لا يخرج شيء إلى الإنترنت إطلاقاً — الصفحة على الشبكة المحلية وحدها.
* الرابط يحمل رمزاً عشوائياً لكل فاتورة لا يمكن تخمينه، ولا يعرض إلا
  صور تلك الفاتورة. وينتهي بانتهاء تشغيل النظام.
* الخادم **لا يكتب شيئاً**: قراءة صور فقط، بلا أي مسار يقبل بيانات.
* فشل تشغيله لأي سبب (منفذ مشغول · جدار حماية) لا يعطّل الطباعة —
  تُطبع الفاتورة بلا رمز، وهذا ما تفعله `qr_for_invoice` عند العجز.
"""
import html
import mimetypes
import os
import secrets
import socket
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

DEFAULT_PORT = 8733
TTL_SECONDS = 12 * 3600          # الرابط يعيش يوم عمل واحد

_lock = threading.Lock()
_state = {"server": None, "port": None, "host": None}
_others = []                     # خادمٌ سبق على منفذٍ غير المعتاد (يُغلق مع الأصل)
# آخر خطأٍ وقع أثناء عرض صفحة (4.58) — كان يُبتلع فيرى الجوال «تعذّر
# عرض الصفحة» ولا أثر لسببه في أي مكان؛ الآن يُحفظ ويُكتب في السجل
# ويعرضه «فحص الرابط».
_last_error = {"at": "", "path": "", "error": ""}


def last_error():
    with _lock:
        return dict(_last_error) if _last_error["error"] else None


class _Server(ThreadingHTTPServer):
    # ويندوز يسمح مع SO_REUSEADDR لبرنامجين بالمنفذ نفسه معاً، فتذهب
    # طلبات الجوال إلى نسخةٍ تُغلق — المنفذ هنا حصريٌّ لنسخةٍ واحدة
    allow_reuse_address = not __import__("sys").platform.startswith("win")
    daemon_threads = True
    # 4.66: صفحة الدليل تطلب عشرات الصور معاً — وطابور الاتصالات الافتراضي
    # (5) يمتلئ تحت الضغط فيرفض ويندوز الزائد فوراً: صورٌ مكسورة «أحياناً»
    request_queue_size = 128
    # 5.12.139: عنوان الرابط على الإنترنت معروفٌ لمن يمسح العناوين — واتصالٌ
    # يُفتح ولا يُكمل طلبه كان يحجز خيطاً بلا نهاية (مئاتٌ منها تُثقل البرنامج)
    MAX_BUSY = 240

    def __init__(self, *a, **k):
        self._room = threading.BoundedSemaphore(self.MAX_BUSY)
        super().__init__(*a, **k)

    def process_request(self, request, client_address):
        if not self._room.acquire(blocking=False):
            return self.shutdown_request(request)
        try:
            super().process_request(request, client_address)
        except BaseException:
            self._room.release()
            raise

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            self._room.release()

    def handle_error(self, request, client_address):
        pass                    # جوالٌ أغلق الصفحة قبل أن تصل: ليس عطلاً


_docs = {}                       # token → {"no":…, "items":[…], "at":…}
# 4.52: مساراتٌ إضافية تسجّلها خدماتٌ أخرى على الخادم نفسه والمنفذ نفسه
# (رابط دليل الموديلات للمدير — `services.models_web`). المفتاح أول جزء
# من المسار، والدالة تعيد {code, body, ctype, headers}.
_routes = {}
MAX_POST = 128 * 1024           # أكبر جسم طلبٍ يُقبل (نموذج طلب العميل 4.65)
_post_limits = {}               # 5.12.68: حدٌّ أكبر لمسارٍ بعينه (صورة الجوال)


def add_route(prefix, fn, max_post=None):
    """يسجّل معالجاً لمسارٍ يبدأ بـ `/prefix/…`.

    `fn(method, parts, query, headers, body)` — `parts` بقية أجزاء المسار
    بعد البادئة، و`query` قاموس معاملات الرابط. ويعيد قاموساً فيه
    `code` و`body` واختيارياً `ctype` و`headers`.
    """
    with _lock:
        _routes[str(prefix)] = fn
        if max_post:
            _post_limits[str(prefix)] = int(max_post)


# ══════════════════════════════════════════════════════════════════
#  عنوان الجهاز على الشبكة المحلية
# ══════════════════════════════════════════════════════════════════

def lan_ip():
    """عنوان الجهاز على شبكة المصنع (لا 127.0.0.1 فالجوال لا يبلغه)."""
    s = None
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        # لا يُرسل شيئاً فعلياً — يكشف البطاقة التي تخرج منها الشبكة
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        from services import lan
        if lan.usable(ip):
            return ip
        # الطريق يمرّ ببطاقةٍ وهمية (VPN): الجوال لا يبلغ عنوانها
        return next((a["ip"] for a in lan.addresses()), ip)
    except Exception:
        # 5.12.97: شبكةٌ بلا إنترنت لا «طريق» لها — العنوان من البطاقة نفسها
        try:
            from services import lan
            for a in lan.addresses():
                return a["ip"]
        except Exception:
            pass
        try:
            return socket.gethostbyname(socket.gethostname())
        except Exception:
            return "127.0.0.1"
    finally:
        if s is not None:
            try:
                s.close()
            except Exception:
                pass


# ══════════════════════════════════════════════════════════════════
#  السجل المؤقت للفواتير المنشورة
# ══════════════════════════════════════════════════════════════════

def _prune():
    now = time.time()
    for tok in [t for t, d in _docs.items() if now - d["at"] > TTL_SECONDS]:
        _docs.pop(tok, None)


def register(invoice_no, items, page=None):
    """يسجّل صفحة فاتورة ويعيد رمزها.

    `items`: [(الموديل, المسار)] — الصور تُقدَّم من `/img/<رمز>/<فهرس>`.
    `page(src_fn)`: دالةٌ تبني صفحة HTML كاملة، تتلقّى دالةً تعيد عنوان
    صورة كل موديل. بلا `page` تُعرض الصور وحدها كما كان.
    """
    with _lock:
        _prune()
        tok = secrets.token_urlsafe(12)
        _docs[tok] = {"no": str(invoice_no), "items": list(items),
                      "page": page, "at": time.time()}
        return tok


def _doc(tok):
    with _lock:
        d = _docs.get(tok)
        if d and time.time() - d["at"] > TTL_SECONDS:
            _docs.pop(tok, None)
            return None
        return d


# ══════════════════════════════════════════════════════════════════
#  الخادم
# ══════════════════════════════════════════════════════════════════

_PAGE = """<!DOCTYPE html>
<html dir="rtl" lang="ar"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>صور فاتورة {no}</title>
<style>
 body {{ font-family: system-ui, "Segoe UI", Tahoma, sans-serif;
        margin: 0; padding: 14px; background: #F5F2EA; color: #2b2723; }}
 h1 {{ font-size: 18px; margin: 0 0 12px; }}
 .g {{ display: grid; gap: 12px;
      grid-template-columns: repeat(auto-fill, minmax(150px, 1fr)); }}
 .c {{ background: #fff; border: 1px solid #ddd; border-radius: 10px;
      overflow: hidden; }}
 .c img {{ width: 100%; height: 170px; object-fit: cover; display: block; }}
 .t {{ padding: 7px; font-size: 13px; text-align: center;
      border-top: 1px solid #eee; }}
 .e {{ padding: 24px; text-align: center; color: #777; }}
</style></head><body>
<h1>صور موديلات الفاتورة {no}</h1>
<div class="g">{cards}</div>
</body></html>"""


_ZIP_TYPES = {"text/html", "text/plain", "text/css", "text/javascript", "font/ttf",
              "application/javascript", "application/json",
              "application/manifest+json", "image/svg+xml"}


class _Handler(BaseHTTPRequestHandler):
    server_version = "JadeitePhotos/1.0"
    sys_version = ""
    timeout = 20                 # ثوانٍ لوصول الطلب — ثم يُغلق (5.12.139)
    BODY_MAX = 300               # ولجسمه كاملاً (صورةٌ من جوالٍ بطيء)
    SEND_MAX = 900               # ولإرسال الردّ إليه

    def log_message(self, *_a):
        pass                    # لا نلوّث سجل النظام بكل طلب صورة

    def handle_one_request(self):
        # 5.12.95: الرابط على سنة البرنامج نفسه — ينتقل معه (`link_year`)
        try:
            from services import tenant_db, year_db
            tenant_db.unpin_thread_year()
            tenant_db.unpin_thread_tenant()
            # 5.11.10: لم يدخل أحدٌ بعد (شاشة الدخول · بعد إعادة التشغيل)
            # ⇒ الرابط على قاعدة آخر مصنعٍ دخل على هذا الجهاز — لا الافتراضية
            if not tenant_db.active_tenant():
                t = tenant_db.link_tenant()
                if t:
                    tenant_db.pin_thread_tenant(t)
                    tenant_db.pin_thread_year(None)
            tenant_db.pin_thread_year(year_db.link_year())
        except Exception:
            pass
        return super().handle_one_request()

    def _send(self, code, body, ctype="text/html; charset=utf-8",
              headers=None):
        data = body if isinstance(body, bytes) else str(body).encode("utf-8")
        extra = dict(headers or {})
        # 5.11.7: الصفحات والبيانات مضغوطة (gzip) لمن يقبلها — صفحة الرابط
        # نصفها تنسيقٌ متكرّر يُضغط عشرة أضعاف، فيقلّ ما يُنزَّل على الجوال
        # (والنسخة المحفوظة عليه) كثيراً. الصور مضغوطةٌ أصلاً فلا تُمسّ.
        try:
            ae = str(self.headers.get("Accept-Encoding") or "")
        except Exception:
            ae = ""
        if (len(data) > 1400 and "gzip" in ae.lower()
                and "Content-Encoding" not in extra
                and str(ctype).split(";")[0].strip() in _ZIP_TYPES):
            import gzip
            data = gzip.compress(data, compresslevel=6)
            extra["Content-Encoding"] = "gzip"
            extra["Vary"] = "Accept-Encoding"
        self._slow()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        if "Cache-Control" not in extra:
            self.send_header("Cache-Control", "no-store")
        for k, v in extra.items():
            if isinstance(v, (list, tuple)):
                for x in v:
                    self.send_header(k, x)
            else:
                self.send_header(k, v)
        self.end_headers()
        try:
            self.wfile.write(data)
        except Exception:
            pass

    def _slow(self):
        """مهلةُ وصول الطلب قصيرة — أما الردّ فقد يكون الجوال بطيئاً."""
        try:
            self.connection.settimeout(self.SEND_MAX)
        except OSError:
            pass

    def _body(self, n):
        """جسم الطلب كاملاً — أو None: انقطع أو تجاوز مهلته."""
        out, got, end = [], 0, time.monotonic() + self.BODY_MAX
        while got < n:
            try:
                b = self.rfile.read1(min(n - got, 65536))
            except OSError:
                return None
            if not b or time.monotonic() > end:
                return None
            out.append(b)
            got += len(b)
        return b"".join(out)

    def _route(self, method, body=None):
        """يمرّر الطلب لمعالجٍ مسجَّل — True إن وُجد له معالج."""
        from urllib.parse import parse_qs, unquote, urlsplit
        sp = urlsplit(self.path)
        parts = [unquote(p) for p in sp.path.split("/") if p]
        fn = _routes.get(parts[0]) if parts else None
        if fn is None and parts and parts[0] == "m":
            # 5.12.1: الخادم بدأ قبل تفعيل الرابط (فاتورةٌ نُشرت مثلاً) —
            # كان الجوال يُجاب «غير موجود» بلا علامة البرنامج فيظنّه الوسيط
            try:
                from services import models_web
                models_web.register()
                fn = _routes.get(parts[0])
            except Exception:
                fn = None
        if fn is None:
            return False
        query = {k: v[-1] for k, v in parse_qs(sp.query).items()}
        try:
            res = fn(method, parts[1:], query, self.headers, body) or {}
        except Exception as e:                          # noqa: BLE001
            import traceback
            tb = traceback.format_exc(limit=6)
            with _lock:
                _last_error.update(
                    at=time.strftime("%Y-%m-%d %H:%M:%S"),
                    path="/" + "/".join(parts[:1]) + "/…",
                    error=f"{type(e).__name__}: {e}\n{tb}")
            try:
                from services.health import log_error
                log_error("photo_server/route", e)
            except Exception:
                pass
            res = {"code": 500,
                   "body": "<meta name='viewport' content='width=device-"
                           "width,initial-scale=1'><div style='font-family:"
                           "system-ui,Tahoma;padding:30px;text-align:center;"
                           "color:#555'><h3>تعذّر عرض الصفحة</h3><p>حدث خطأ"
                           " في البرنامج على الجهاز الرئيسي — افتح «رابط المدير"
                           "» ثم «🔎 فحص الرابط» لمعرفة السبب.</p></div>"}
        finally:
            # كل طلبٍ في خيطٍ مستقل — يُغلق اتصاله بالقاعدة بانتهائه فلا
            # تتراكم الاتصالات مع كثرة فتح الصفحة
            try:
                from database.database import _drop_thread_conn
                _drop_thread_conn()
            except Exception:
                pass
        if res.get("file"):
            self._send_file(res.get("code", 200), res["file"],
                            res.get("ctype", "application/octet-stream"),
                            res.get("headers"))
            return True
        self._send(res.get("code", 200), res.get("body", b""),
                   res.get("ctype", "text/html; charset=utf-8"),
                   res.get("headers"))
        return True

    def _send_file(self, code, path, ctype, headers=None):
        """ملفٌّ كبير (نموذج البحث بالصورة 5.10) يُرسل قطعاً من القرص —
        لا يُحمَّل كاملاً في الذاكرة لكل طلب."""
        try:
            fh = open(path, "rb")
            size = os.fstat(fh.fileno()).st_size
        except OSError:
            return self._send(404, "غير موجود", "text/plain")
        with fh:
            self._slow()
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(size))
            extra = dict(headers or {})
            if "Cache-Control" not in extra:
                self.send_header("Cache-Control", "no-store")
            for k, v in extra.items():
                self.send_header(k, v)
            self.end_headers()
            try:
                while True:
                    b = fh.read(256 * 1024)
                    if not b:
                        break
                    self.wfile.write(b)
            except Exception:
                pass

    def do_POST(self):                                 # noqa: N802
        try:
            n = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            n = 0
        # 5.12.68: صورة الجوال أكبر من نموذجٍ نصّي — حدُّ مسارها هو
        first = ([x for x in self.path.split("?")[0].split("/") if x]
                 or [""])[0]
        with _lock:
            limit = _post_limits.get(first, MAX_POST)
        if n < 0 or n > limit:
            return self._send(413, "<h3>الطلب أكبر من المسموح</h3>")
        body = self._body(n)
        if body is None:
            self.close_connection = True
            return
        if not self._route("POST", body):
            self._send(404, "<h3>غير موجود</h3>")

    def do_GET(self):                                  # noqa: N802
        if self._route("GET"):
            return
        parts = [p for p in self.path.split("?")[0].split("/") if p]
        if len(parts) == 2 and parts[0] == "inv":
            return self._page(parts[1])
        if len(parts) == 3 and parts[0] == "img":
            return self._image(parts[1], parts[2])
        self._send(404, "<h3>غير موجود</h3>")

    def _page(self, tok):
        d = _doc(tok)
        if not d:
            return self._send(404, "<h3>انتهت صلاحية الرابط</h3>")
        # صفحةٌ جاهزة من `invoice_share` (الفاتورة ثم موديلاتها).
        # الصور تبقى تُقدَّم من هنا: الملفات على هذا الجهاز وحده.
        builder = d.get("page")
        if callable(builder):
            try:
                return self._send(200, builder(
                    lambda i: f"/img/{tok}/{i}"))
            except Exception:
                pass          # تعذّر بناء الصفحة ⇒ العرض المبسّط أدناه
        cards = []
        for i, (model, _path) in enumerate(d["items"]):
            m = html.escape(str(model))
            cards.append(
                f'<div class="c"><img src="/img/{tok}/{i}" alt="{m}">'
                f'<div class="t">{m}</div></div>')
        body = ("".join(cards) if cards
                else '<div class="e">لا توجد صور محفوظة لموديلات '
                     'هذه الفاتورة.</div>')
        self._send(200, _PAGE.format(no=html.escape(d["no"]), cards=body))

    def _image(self, tok, idx):
        d = _doc(tok)
        if not d:
            return self._send(404, "انتهت صلاحية الرابط", "text/plain")
        try:
            # الفهرس وحده يُقبل — فلا يمكن طلب أي مسار آخر على الجهاز
            _model, path = d["items"][int(idx)]
            raw = Path(path).read_bytes()
        except Exception:
            return self._send(404, "لا توجد صورة", "text/plain")
        ctype = mimetypes.guess_type(str(path))[0] or "image/jpeg"
        self._send(200, raw, ctype)


def current():
    """(العنوان, المنفذ) إن كان الخادم يعمل، وإلا None."""
    with _lock:
        if _state["server"] is None:
            return None
        return _state["host"], _state["port"]


def _bind(p):
    try:
        return _Server(("0.0.0.0", p), _Handler)
    except Exception:            # مشغول · ممنوع · عنوانٌ غير متاح
        return None


def ensure_running(port=DEFAULT_PORT, wait=0.0):
    """يشغّل الخادم مرة واحدة ويعيد (العنوان, المنفذ) أو None عند العجز.

    `wait`: ثوانٍ يُنتظر فيها المنفذ المعتاد إن كان مشغولاً — بعد «إعادة
    التشغيل الآن» تكون النسخة السابقة ما زالت تُغلق وتمسكه لحظات. ولو
    انتقل الخادم فوراً إلى منفذٍ آخر لتغيّر رابط شبكة المصنع الذي حفظه
    المدير (المنفذ جزءٌ منه).
    """
    with _lock:
        if _state["server"] is not None:
            return _state["host"], _state["port"]
    srv = _bind(port)
    deadline = time.time() + max(0.0, float(wait or 0))
    while srv is None and time.time() < deadline:
        time.sleep(0.5)
        srv = _bind(port)
    for p in ([port] if srv is not None else range(port + 1, port + 10)):
        if srv is None:
            with _lock:
                if _state["server"] is not None:
                    return _state["host"], _state["port"]
            srv = _bind(p)
            if srv is None:
                continue             # المنفذ مشغول — جرّب التالي
        got = _adopt(srv, p, port)
        if got[1] != p:
            return got
        threading.Thread(target=srv.serve_forever, daemon=True,
                         name="photo-server").start()
        return got
    return None


def _adopt(srv, p, usual):
    """يجعل `srv` خادمَ البرنامج — إلا إن سبقه غيره إلى ذلك.

    حارس الرابط والتحميل المسبق والطباعة تبدأ معاً: ومن وجد المنفذ المعتاد
    مشغولاً كان يفتح خادماً ثانياً على منفذٍ آخر، فيتغيّر منفذ الرابط بعد أن
    وُجِّه إليه Tailscale. الآن يُؤخذ الموجود — إلا المنفذ المعتاد نفسه، فهو
    ما حُفظ في جوال المدير (والسابق يبقى يردّ على ما طُبع برابطه)."""
    host, extra = lan_ip(), None
    with _lock:
        old = _state["server"]
        if old is not None and p != usual:
            extra, got = srv, (_state["host"], _state["port"])
        else:
            if old is not None:
                _others.append(old)
            _state.update({"server": srv, "port": p, "host": host})
            got = host, p
    if extra is not None:
        extra.server_close()
    return got


def publish_invoice(invoice_no, items, port=DEFAULT_PORT):
    """ينشر صور فاتورة ويعيد رابطها، أو None إن تعذّر تشغيل الخادم."""
    return publish_page(invoice_no, items, None, port)


def publish_page(invoice_no, items, page=None, port=DEFAULT_PORT):
    """ينشر صفحة فاتورة (وصورها) على شبكة المصنع ويعيد رابطها.

    **حدٌّ لا مفرّ منه**: العنوان المعاد عنوانٌ خاص (`192.168.x.x`)، لا
    يبلغه إلا جهازٌ على شبكة المصنع نفسها وما دام النظام يعمل. فهذا
    الرابط للموظف لا للعميل الذي يخرج بالورقة — ولذلك يُجرَّب النشر
    السحابي أولاً في `services.invoice_share`.
    """
    if not items and page is None:
        return None
    addr = ensure_running(port)
    if not addr:
        return None
    host, p = addr
    return f"http://{host}:{p}/inv/{register(invoice_no, items, page)}"


def stop():
    """يوقف الخادم — عند إغلاق النظام."""
    with _lock:
        srvs = [_state.get("server")] + _others
        _others.clear()
        _state.update({"server": None, "port": None, "host": None})
        _docs.clear()
    for srv in srvs:
        if srv is None:
            continue
        try:
            srv.shutdown()
            srv.server_close()
        except Exception:
            pass
    return True
