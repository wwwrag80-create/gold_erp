# -*- coding: utf-8 -*-
"""واجهات بوابة «فاتورة» — التسجيل والامتثال والإبلاغ والاعتماد.

  POST /compliance                 رمز OTP + طلب الشهادة ← شهادة امتثال
  POST /compliance/invoices        مستندات تجريبية ← نتيجة فحص الامتثال
  POST /production/csids           معرّف طلب الامتثال ← الشهادة الإنتاجية
  POST /invoices/reporting/single  فاتورة مبسطة ← «أُبلغت» (خلال 24 ساعة)
  POST /invoices/clearance/single  فاتورة ضريبية ← «اعتُمدت» + نسخة مختومة

بمكتبة بايثون القياسية وحدها (urllib) — لا اعتماد على حزمٍ إضافية.
ويُسجَّل فرق ساعة الجهاز عن ساعة البوابة مع كل ردّ: الهيئة تشترط أن
تكون ساعة جهاز الفوترة مضبوطة، وهذا يكشف انحرافها بلا أداةٍ أخرى.
"""
import base64
import json
import socket
import time
import urllib.error
import urllib.request
from email.utils import parsedate_to_datetime

from services import tls
from services.fatoora import profile as pf

LAST = {"server_skew": None, "checked_at": None, "reachable": None,
        "clock": None}


class ApiError(Exception):
    def __init__(self, msg, status=0, body=None):
        super().__init__(msg)
        self.status = status
        self.body = body or {}


def _auth(token, secret):
    raw = f"{token}:{secret}".encode("utf-8")
    return "Basic " + base64.b64encode(raw).decode("ascii")


def call(env, path, body=None, *, otp=None, token=None, secret=None,
         clearance=None, method="POST", timeout=40):
    """ينادي البوابة ويعيد (رمز الحالة, الجسم dict)."""
    # تجاوزٌ للاختبار الآلي وحده (خادم محاكٍ محلي) — لا يُضبط في التشغيل
    import os
    base = os.environ.get("GOLD_ERP_FATOORA_URL") or pf.BASE_URLS[env]
    url = base.rstrip("/") + path
    # 5.12.84: بوابة الهيئة خلف Cloudflare تحجب توقيع العميل الافتراضي
    # «Python-urllib» (خطأ 1010 · رمز 403) قبل أن يُقرأ الطلب — فيُعرَّف
    # الطلب باسم النظام كما في طلب الشهادة (1-GoldERP)
    import config as _cfg
    headers = {"Accept": "application/json", "Accept-Language": "ar",
               "Accept-Version": "V2", "Content-Type": "application/json",
               "User-Agent": "GoldERP-EGS/"
                             + str(getattr(_cfg, "APP_VERSION", "1"))}
    if otp:
        headers["OTP"] = str(otp).strip()
    if token:
        headers["Authorization"] = _auth(token, secret or "")
    if clearance is not None:
        headers["Clearance-Status"] = "1" if clearance else "0"
    data = json.dumps(body or {}, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(url, data=data, method=method,
                                 headers=headers)
    status, raw, hdrs = 0, b"", {}
    try:
        # 5.12.86: بجذور ويندوز **و** قائمة موزيلا — شهادة الهيئة الجديدة
        # (GlobalSign Root R46) جذرُها غير مثبَّتٍ على أجهزةٍ كثيرة
        with tls.urlopen(req, timeout=timeout, redirect=False) as r:
            status, raw, hdrs = r.status, r.read(), dict(r.headers)
    except urllib.error.HTTPError as e:
        status, raw, hdrs = e.code, e.read() or b"", dict(e.headers or {})
    except Exception as e:                         # شبكة · شهادة · مهلة
        LAST["reachable"] = False
        raise ApiError("تعذّر الاتصال ببوابة فاتورة: "
                       + network_reason(e, url), 0)
    LAST["reachable"] = True
    _note_clock(hdrs)
    try:
        payload = json.loads(raw.decode("utf-8")) if raw.strip() else {}
    except Exception:
        payload = {"raw": raw.decode("utf-8", "replace")[:2000]}
    return status, payload


def network_reason(e, url=""):
    """سبب فشل الاتصال بالعربية وما يُفعل — ومعه نص الخطأ الأصلي للدعم."""
    cert = tls.explain(e, url)
    if cert:
        return cert
    r = getattr(e, "reason", None) or e
    if isinstance(r, socket.gaierror):
        why = "لا يوجد إنترنت على هذا الجهاز، أو الشبكة تحجب عنوان الهيئة"
    elif isinstance(r, (socket.timeout, TimeoutError)):
        why = "لم يصل ردٌّ خلال المهلة — الإنترنت بطيء أو خادم الهيئة مشغول"
    elif isinstance(r, ConnectionError):
        why = ("قُطع الاتصال أو رُفض — جدار حمايةٍ أو شبكةٌ تمنع الوصول "
               "لعنوان الهيئة")
    else:
        return str(e)
    return f"{why} ({e})"


def _note_clock(hdrs):
    try:
        d = hdrs.get("Date") or hdrs.get("date")
        if d:
            server = parsedate_to_datetime(d).timestamp()
            LAST["server_skew"] = round(time.time() - server, 1)
            LAST["checked_at"] = time.time()
            LAST["clock"] = (server, time.monotonic())
    except Exception:
        pass


def clock_skew():
    """فرق ساعة الجهاز **الآن** عن ساعة الهيئة بالثواني — None إن لم يصل ردٌّ
    منها بعد. يُحسب من آخر ردٍّ وما مضى بعده، فيعود صفراً فور ضبط الساعة."""
    c = LAST.get("clock")
    if not c:
        return None
    return time.time() - (c[0] + time.monotonic() - c[1])


def messages(payload):
    """رسائل الأخطاء والتنبيهات من ردّ الهيئة — نصوصٌ مقروءة."""
    vr = (payload or {}).get("validationResults") or {}
    errs = [f"{m.get('code', '')}: {m.get('message', '')}"
            for m in vr.get("errorMessages") or []]
    warns = [f"{m.get('code', '')}: {m.get('message', '')}"
             for m in vr.get("warningMessages") or []]
    for m in (payload or {}).get("errors") or []:
        if isinstance(m, dict):
            errs.append(f"{m.get('code', '')}: {m.get('message', '')}")
        else:
            errs.append(str(m))
    if not errs and (payload or {}).get("message") and \
            not (payload or {}).get("validationResults"):
        errs.append(str(payload.get("message")))
    return errs, warns


# أكواد رفض التسجيل ← ما يعنيه كلٌّ وما يُفعل (دليل الربط)
_REFUSALS = (
    ("Invalid-OTP", "رمز OTP غير صحيح أو انتهت ساعته أو استُعمل من قبل — "
     "ولّد رمزاً جديداً من البوابة نفسها (رمز المحاكاة من بوابة المحاكاة، "
     "والرسمي من البوابة الرسمية)"),
    ("Missing-OTP", "لم يصل رمز OTP — انسخه من بوابة فاتورة كاملاً (6 أرقام)"),
    ("Expired-OTP", "انتهت صلاحية رمز OTP (ساعة واحدة) — ولّد رمزاً جديداً"),
    ("Invalid-CSR", "بيانات المنشأة في طلب الشهادة لا تطابق المسجّل لدى "
     "الهيئة — راجع الرقم الضريبي ثم ولّد طلباً جديداً (الخطوة ①)"),
    ("Missing-CSR", "طلب الشهادة لم يصل — أعد الخطوة ①"),
    ("Missing-ComplianceSteps", "لم تُكمل فحوص الامتثال الستة — شغّلها "
     "(الخطوة ③) ثم أعد الطلب"),
    ("Invalid-Compliance", "معرّف طلب الامتثال غير صالح — أعد الخطوتين ② و③"),
)


def refusal(status, payload):
    """سبب رفض التسجيل بالعربية ومعه نص الهيئة كما ورد."""
    errs, _w = messages(payload)
    raw = "؛ ".join(errs)
    blob = json.dumps(payload or {}, ensure_ascii=False).lower()
    if status == 403 and "cloudflare" in blob:
        return ("حجب جدار الحماية لدى بوابة الهيئة هذا الجهاز أو شبكته قبل "
                "قراءة الطلب — جرّب شبكةً داخل المملكة بلا VPN")
    for code, txt in _REFUSALS:
        if code.lower() in blob or code.lower().replace("-", " ") in blob:
            return txt + (f"\n(نص الهيئة: {raw})" if raw else "")
    if status in (500, 502, 503, 504):
        return (f"خادم الهيئة متوقفٌ أو مشغول الآن (رمز {status}) — أعد "
                "المحاولة بعد دقائق" + (f"\n(نص الهيئة: {raw})" if raw else ""))
    if status == 429:
        return "طلباتٌ كثيرة في وقتٍ قصير — انتظر دقيقة ثم أعد المحاولة"
    return raw or f"رمز {status}"


# ══════════════════════════ التسجيل ══════════════════════════
def compliance_csid(env, csr_pem, otp):
    body = {"csr": base64.b64encode(csr_pem.encode("ascii")).decode("ascii")}
    st, p = call(env, "/compliance", body, otp=otp)
    if st != 200 or not p.get("binarySecurityToken"):
        raise ApiError("رفضت الهيئة طلب شهادة الامتثال: "
                       + refusal(st, p), st, p)
    return p


def compliance_check(env, token, secret, signed):
    body = {"invoiceHash": signed["hash"], "uuid": signed["uuid"],
            "invoice": base64.b64encode(signed["xml"].encode("utf-8"))
            .decode("ascii")}
    return call(env, "/compliance/invoices", body, token=token,
                secret=secret)


def production_csid(env, token, secret, request_id):
    st, p = call(env, "/production/csids",
                 {"compliance_request_id": str(request_id)},
                 token=token, secret=secret)
    if st != 200 or not p.get("binarySecurityToken"):
        raise ApiError("تعذّر إصدار الشهادة الإنتاجية: "
                       + refusal(st, p), st, p)
    return p


def renew_csid(env, token, secret, csr_pem, otp):
    """PATCH /production/csids — تجديد الشهادة بالشهادة السارية ورمز OTP."""
    body = {"csr": base64.b64encode(csr_pem.encode("ascii")).decode("ascii")}
    return call(env, "/production/csids", body, otp=otp, token=token,
                secret=secret, method="PATCH")


# ══════════════════════════ الإرسال ══════════════════════════
def submit(env, token, secret, doc_hash, doc_uuid, xml, standard):
    body = {"invoiceHash": doc_hash, "uuid": doc_uuid,
            "invoice": base64.b64encode(xml.encode("utf-8")).decode("ascii")}
    path = ("/invoices/clearance/single" if standard
            else "/invoices/reporting/single")
    return call(env, path, body, token=token, secret=secret,
                clearance=bool(standard))


def token_certificate(token):
    """binarySecurityToken ← نص الشهادة (DER base64) الذي يُختم به."""
    return base64.b64decode(token).decode("ascii").strip()


def ping(env):
    """اختبار الوصول للبوابة: أي ردٍّ منها (ولو رفض) يعني أنها مُتاحة."""
    try:
        st, p = call(env, "/compliance", {"csr": ""}, timeout=15)
        if st == 403 and "cloudflare" in json.dumps(p).lower():
            return False, refusal(st, p)
        return True, st
    except ApiError as e:
        return False, str(e)
