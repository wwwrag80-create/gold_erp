# -*- coding: utf-8 -*-
"""الاتصال المشفّر (HTTPS) — سياقٌ واحد يتحقق من شهادات المواقع (5.12.86).

**الخلل الذي عولج**: «CERTIFICATE_VERIFY_FAILED: unable to get local issuer
certificate» عند الاتصال ببوابة فاتورة. جدّدت الهيئة شهادتها بجذرٍ حديث
(GlobalSign Root R46)، وبايثون على ويندوز لا يرى إلا الجذور المثبَّتة في الجهاز
— وهذا الجذر لا يكون مثبَّتاً على أجهزةٍ كثيرة، مع أن المتصفّح يفتح الموقع.

**القاعدة**: نثق بما يثق به ويندوز (ومنه جذر برنامج الحماية أو شبكة الشركة إن
كانا يفحصان الاتصال) **و** بقائمة موزيلا العالمية التي يحملها البرنامج.
والتحقق لا يُعطَّل أبداً: موقعٌ بشهادةٍ غير موثوقة يُرفض كما كان.
"""
import socket
import ssl
import threading
import urllib.request
from urllib.parse import urlsplit

_lock = threading.Lock()
_ctx = {}                      # full: ويندوز + موزيلا · bundle: موزيلا وحدها

VERIFY_ERRORS = (ssl.SSLCertVerificationError,)


def _base():
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)   # تحققٌ واسم موقعٍ إلزاميان
    ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    return ctx


def _load_system(ctx):
    """جذور الجهاز. شهادةٌ تالفة واحدة في مخزن ويندوز تُسقط القراءة كلها في
    بايثون — فتُقرأ حينها واحدةً واحدة ويُتجاوز التالف."""
    try:
        ctx.load_default_certs(ssl.Purpose.SERVER_AUTH)
        return
    except Exception:                                # noqa: BLE001
        pass
    for store in ("ROOT", "CA"):
        try:
            certs = ssl.enum_certificates(store)
        except Exception:                            # noqa: BLE001
            continue
        for der, enc, trust in certs:
            if enc != "x509_asn" or not (
                    trust is True or ssl.Purpose.SERVER_AUTH.oid in trust):
                continue
            try:
                ctx.load_verify_locations(cadata=der)
            except Exception:                        # noqa: BLE001
                continue


def context(system=True):
    """السياق المشترك (يُبنى مرةً واحدة). `system=False`: قائمة موزيلا وحدها —
    لجهازٍ في مخزنه شهادةٌ قديمة تُضلّل التحقق."""
    kind = "full" if system else "bundle"
    ctx = _ctx.get(kind)
    if ctx is not None:
        return ctx
    with _lock:
        ctx = _ctx.get(kind)
        if ctx is None:
            from services import ca_roots
            ctx = _base()
            if system:
                _load_system(ctx)
            ctx.load_verify_locations(cadata=ca_roots.PEM)
            _ctx[kind] = ctx
    return ctx


def install():
    """كل اتصالات البرنامج (السحابة · التحديث · الهيئة · سعر الذهب) تستعمل
    السياق نفسه بلا تعديل كل نداء. يُنادى مرةً عند الإقلاع."""
    ssl._create_default_https_context = lambda *a, **k: context()


def is_verify_error(e):
    """خطأ التحقق من الشهادة — مباشراً أو ملفوفاً في URLError."""
    return isinstance(e, VERIFY_ERRORS) or isinstance(
        getattr(e, "reason", None), VERIFY_ERRORS)


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):             # noqa: D102
        return None                                  # يصل الرد كما هو


def _open(req, timeout, ctx, redirect):
    if redirect:
        return urllib.request.urlopen(req, timeout=timeout, context=ctx)
    return urllib.request.build_opener(
        urllib.request.HTTPSHandler(context=ctx), _NoRedirect()
    ).open(req, timeout=timeout)


def urlopen(req, timeout=40, redirect=True):
    """`urllib.request.urlopen` بالسياق المشترك؛ وإن فشل التحقق من الشهادة
    يُعاد **بقائمة موزيلا وحدها** (تحققٌ كاملٌ أيضاً). الفشل في المصافحة يعني
    أن الطلب لم يُرسل، فالإعادة لا تكرّر شيئاً.

    `redirect=False`: لا يُتبع تحويلٌ إلى عنوانٍ آخر — لطلبٍ يحمل بيانات
    اعتماد، ولأن الهيئة تجيب 303 «الاعتماد موقوف» جواباً لا تحويلاً."""
    try:
        return _open(req, timeout, context(), redirect)
    except Exception as e:                           # noqa: BLE001
        if not is_verify_error(e):
            raise
    return _open(req, timeout, context(system=False), redirect)


# ══════════════════════ تشخيص الفشل بالعربية ══════════════════════
def seen_issuer(host, port=443, timeout=8):
    """مُصدِر الشهادة التي **وصلت لهذا الجهاز** — للتشخيص وحده.

    مصافحةٌ تُغلق فوراً ولا يُرسَل فيها أي طلبٍ ولا بيانات؛ تكشف برنامج حماية
    أو شبكةً تعترض الاتصال وتضع شهادتها مكان شهادة الموقع."""
    try:
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
        with socket.create_connection((host, port), timeout=timeout) as s:
            with ctx.wrap_socket(s, server_hostname=host) as t:
                der = t.getpeercert(binary_form=True)
        from services.fatoora import ec
        tbs = ec.parse(der)[0].children[0].children
        i = 1 if tbs[0].tag == 0xA0 else 0
        names = dict(ec.name_pairs(tbs[i + 2]))
        return " — ".join(x for x in (names.get("O"), names.get("CN")) if x)
    except Exception:                                # noqa: BLE001
        return ""


def explain(e, url=""):
    """رسالةٌ عربية تقول السبب والحل — أو "" إن لم يكن خطأ شهادة."""
    if not is_verify_error(e):
        return ""
    r = e if isinstance(e, VERIFY_ERRORS) else e.reason
    code = getattr(r, "verify_code", 0)
    if code in (9, 10):              # لم تبدأ صلاحيتها · انتهت
        return ("شهادة الموقع تبدو خارج مدة صلاحيتها — والسبب الغالب أن "
                "تاريخ هذا الجهاز أو ساعته غير صحيح. اضبط التاريخ والوقت "
                "تلقائياً من إعدادات ويندوز ثم أعد المحاولة")
    u = urlsplit(url)
    who = seen_issuer(u.hostname, u.port or 443) if u.hostname else ""
    return ("لم يستطع الجهاز التحقق من شهادة الموقع، فأُوقف الاتصال حمايةً "
            "لبياناتك. السبب الغالب برنامج حماية أو شبكة تفحص الاتصال وتضع "
            "شهادتها مكان شهادة الموقع"
            + (f" (الشهادة التي وصلت صادرة من: {who})" if who else "")
            + ". أوقف «فحص HTTPS/SSL» في برنامج الحماية أو جرّب شبكةً أخرى")
