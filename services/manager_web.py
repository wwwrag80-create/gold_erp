# -*- coding: utf-8 -*-
"""رابط المدير — الهيكل الجديد (5.6.0).

أول ما يُفتح الرابط **شاشةٌ رئيسية بلوحات** — هادئةٌ مرتّبة كشاشة البرنامج:

  ① **الدليل** (أول لوحة) — صور الموديلات، وكم بالخزنة وعند من، والمتاح للبيع.
  ② **الصناديق** — أقسامٌ يسمّيها المدير ويضع فيها ما يشاء من الحسابات،
     ولكلّ قسمٍ جدول حساباته بأرصدتها (ذهب · نقد). إضافة الحساب باسمه:
     يكتب أول حرف فتظهر الأسماء المتقاربة.
  ③ **فواتير / حركة المصنع** — لوحاتٌ بالأنواع: الوارد · المبيعات · المرتجعات · القبض
     · الصرف · المشتريات ومرتجعها · القيود اليومية · أخرى. يُختار نوعٌ وفترةٌ فيظهر سجلّه: كل
     عمليةٍ بطرفها ووزن ما أخذ، ولها «عرض الصور» و«عرض الفاتورة».
  ④ **كشف حساب** — يُكتب الاسم فيظهر كشفه، ولكل حركةٍ الصور والفاتورة.
  ⑤ **تسجيل عمليات** — بيع · مرتجع · قبض · صرف · قيد يومي · توريد، بخانات
     شاشات البرنامج نفسها، تُرحَّل في قاعدة جهاز المصنع **بدوالّ البرنامج
     نفسها** (`invoices` · `vouchers` · `journal` · `inventory`) — فكل تحقّقٍ
     في البرنامج يسري هنا كما هو، والعملية كأنها أُدخلت من الجهاز.

**الحماية في الكتابة** — ولا كتابة بغيرها:
  * التسجيل لا يعمل إلا ورمز الدخول (PIN) مضبوط للرابط، ومع تفعيله من
    البرنامج («السماح بتسجيل العمليات من الرابط»).
  * كل طلب كتابة يحمل رمز التحقق من الصفحة نفسها (CSRF) — صفحةٌ من موقعٍ
    آخر لا تعرفه فلا تكتب.
  * ولكل ترحيلٍ رقمٌ فريد من المتصفح (nonce): الضغط مرتين أو إعادة الإرسال
    بعد انقطاعٍ يعيد نتيجة الترحيل الأول ولا يرحّل ثانيةً.
  * الترحيل واحدٌ بعد واحد (قفل)، وفي معاملةٍ ذرّية: يُحفظ كله أو لا شيء.
  * المستخدم في كل مستندٍ وسجل التتبع «رابط المدير».
"""
import hmac
import json
import re
import sqlite3
import threading
from collections import OrderedDict
from urllib.parse import parse_qs, quote

from services import numfmt as _nf

WEB_USER = "رابط المدير"
K_BOXES = "mw_boxes"
K_SCRAP_OFF = "mw_boxes_scrap_off"  # "1" = حذف المدير «صندوق الكسر» من الصناديق
K_OPS = "mw_ops_enabled"          # "0" = موقوف من البرنامج
_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_post_lock = threading.Lock()
_nonces = OrderedDict()            # nonce → ردّ الترحيل الأول
_NONCE_CAP = 600


# ══════════════════════════════════════════════════════════════════
#  أدوات
# ══════════════════════════════════════════════════════════════════


def _inv_shown(no):
    """الباركود كما يُعرض — سطر الذهب بالوزن «بالوزن» لا مفتاحه."""
    from models.inventory import shown_no
    return shown_no(no)

def _mw():
    from services import models_web
    return models_web


def _e(v):
    return _mw()._e(v)


def _w(v):
    """وزنٌ مخزَّن (مكافئ 18) بعيار العرض."""
    return _mw()._w(v)


def _m(v):
    return _nf.f2(float(v or 0))


def _unit():
    from services import karat_view as kv
    return kv.unit()


def _resp(code, body, ctype="text/html; charset=utf-8", headers=None):
    return _mw()._resp(code, body, ctype, headers)


def _json(obj, code=200):
    return _resp(code, json.dumps(obj, ensure_ascii=False),
                 "application/json; charset=utf-8",
                 {"Cache-Control": "no-store"})


def _link(base, path="", **kw):
    q = "&".join(f"{k}={quote(str(v))}" for k, v in kw.items()
                 if v not in (None, ""))
    return base + path + ("?" + q if q else "")


def _today():
    """«اليوم» داخل سنة الصفحة — كما تفتح شاشات البرنامج (5.12.95)."""
    from services import year_db
    return year_db.ref_today()


def _real_today():
    """يوم التقويم: للمستند الضريبي وحده (الهيئة تمنع غيره)."""
    import datetime as _dt
    return _dt.date.today()


def _date(v, default=""):
    v = str(v or "").strip()
    return v if _DATE.match(v) else default


# ══ السنوات المستقلة في الرابط (5.12.54) ══
# الرابط على سنة البرنامج نفسه، ينتقل معه (5.12.95). وصفحةٌ بتاريخٍ في
# سنةٍ أخرى تُقرأ من قاعدة تلك السنة **للاطلاع فقط** — بلا تسجيلٍ ولا تعديل.
_YV = threading.local()


def _pick_year(query):
    """سنة الصفحة من تاريخيها — وتثبيت قاعدتها لهذا الطلب وحده."""
    yv = None
    try:
        from services import tenant_db, year_db
        yv = year_db.view_for(_date((query or {}).get("from")),
                              _date((query or {}).get("to")))
        # والبرنامج قد يبدّل سنته أثناء الطلب: ما يُقرأ هو ما كُتب على الصفحة
        if yv["past"] or (getattr(tenant_db._tl, "pinned", False)
                          and tenant_db.effective_year() != yv["db"]):
            tenant_db.pin_thread_year(yv["db"])
    except Exception:                            # noqa: BLE001
        yv = None
    _YV.v = yv
    return yv


def _db_tag(page=True):
    """هوية القاعدة: «main» أو رقم السنة المستقلة (5.12.80).

    `page`: قاعدة الصفحة الجارية (سنةٌ أخرى للاطلاع أو سنة البرنامج)؛ وبدونها
    القاعدة التي يُسجَّل فيها هذا الطلب."""
    try:
        yv = getattr(_YV, "v", None) if page else None
        if yv:
            return str(yv.get("db") or "main")
        from services import tenant_db
        return str(tenant_db.effective_year() or "main")
    except Exception:                            # noqa: BLE001
        return ""


# 5.12.80: عملياتٌ تشير إلى مستندٍ بمعرّفه في القاعدة — والمعرّفات تبدأ من 1
# في كل سنةٍ مستقلة؛ فصفحةٌ فُتحت قبل بدء السنة الجديدة لا تُنفَّذ بعده
_ID_OPS_API = ("edit", "delete", "merge")
_ID_OPS_TAX = ("tax_sale_ret", "tax_pur_ret")


def _tag_path(tag):
    """ملف قاعدة هوية `_db_tag` — أو None إن لم يعد موجوداً."""
    from services import year_db
    tag = str(tag or "")
    p = (year_db.main_db_path() if tag == "main" else
         year_db.year_db_path(int(tag)) if tag.isdigit() else None)
    return p if p is not None and p.exists() else None


def _stale_year(data, head, rest):
    """رسالة الرفض إن كانت الصفحة من قاعدة سنةٍ غير قاعدة التسجيل الآن."""
    got = str((data or {}).get("db") or "").strip()
    now = _db_tag(page=False)
    if not got or not now or got == now:
        return None
    if (head == "api" and rest[1:2] and rest[1] in _ID_OPS_API) or (
            head == "tax" and len(rest) == 3 and rest[1] == "post"
            and rest[2] in _ID_OPS_TAX):
        return ("تغيّرت سنة البرنامج منذ فُتحت هذه الصفحة — والمستندات فيها "
                "غير مستندات السنة الأخرى. حدّث الصفحة ثم أعد المحاولة.")
    if head in ("api", "tax") and rest[1:2] == ["post"]:
        who = _moved_refs(data, got, now)
        if who:
            return (f"تغيّرت سنة البرنامج منذ فُتحت هذه الصفحة، و«{who}» الذي "
                    "اخترته فيها ليس الحساب نفسه في السنة المفتوحة الآن. "
                    "حدّث الصفحة واختره من جديد.")
    return None


# 5.12.95: خانات النموذج التي تحمل معرّف جهةٍ أو حساب. المعرّفات واحدةٌ في
# السنتين لما نُقل يوم بدء السنة، وما أُضيف بعده في إحداهما قد يحمل رقماً
# أخذه غيره في الأخرى — فتُرحَّل العملية المكتوبة قبل الانتقال على حسابٍ آخر
_ENT_REFS = ("party",)
_ACC_REFS = ("account", "gacc", "src", "stock", "pay")


def _moved_refs(data, got, now):
    """اسم أول جهةٍ أو حسابٍ في النموذج ليس هو نفسه في القاعدتين — أو ""."""
    rows = [data] + [x for v in data.values() if isinstance(v, list)
                     for x in v if isinstance(x, dict)]

    def ids(keys):
        return sorted({int(str(r[k])) for r in rows for k in keys
                       if str(r.get(k) or "").isdigit()})
    refs = [("SELECT id, name FROM entities WHERE id IN (%s)", ids(_ENT_REFS)),
            ("SELECT id, code || ' — ' || name AS name FROM accounts"
             " WHERE id IN (%s)", ids(_ACC_REFS)),
            ("SELECT code AS id, name FROM accounts WHERE code IN (%s)",
             sorted({str(r[k]) for r in rows for k in ("box", "acc")
                     if r.get(k)}))]
    from services import year_db
    try:
        a, b = _tag_path(got), _tag_path(now)
        if a is None or b is None:
            return ""
        for sql, want in refs:
            if not want:
                continue
            q = sql % ",".join("?" * len(want))
            x, y = ({r["id"]: r["name"] for r in year_db.read_other(
                p, q, want, strict=True)} for p in (a, b))
            for i in want:
                if i in x and x[i] != y.get(i):
                    return x[i]
    except Exception:                            # noqa: BLE001
        return ""
    return ""


def _nonce_other(data):
    """ردّ عمليةٍ رُحّلت في السنة التي فُتحت منها صفحتها وانقطع ردّها قبل
    تبديل السنة — فلا يُقال للمدير إنها رُفضت وهي مسجّلة. أو None."""
    got = str((data or {}).get("db") or "").strip()
    nonce = _txt((data or {}).get("nonce"), 40)
    if len(nonce) < 8 or not got or got == _db_tag(page=False):
        return None
    from services import year_db
    p = _tag_path(got)
    r = p and year_db.read_other(
        p, "SELECT result FROM web_nonces WHERE nonce=?", (nonce,),
        table="web_nonces")
    if not r:
        return None
    try:
        return dict(json.loads(r[0]["result"]), again=True)
    except ValueError:
        return {"ok": True, "msg": "سُجّلت من قبل", "again": True}


def _year_view():
    """سنة الصفحة الجارية — None لسنة البرنامج أو لطلبٍ بلا صفحة."""
    yv = getattr(_YV, "v", None)
    return yv if yv and yv.get("past") else None


def _years_list():
    """سنوات المصنع إن كانت له سنةٌ مستقلة — وإلا [] (لا شريط سنوات)."""
    try:
        from services import year_db
        if not year_db.fresh_years():
            return []
        return [int(r["year"]) for r in year_db.all_years()]
    except Exception:                            # noqa: BLE001
        return []


def year_now():
    """سنة هذه الصفحة كما تُكتب في رأسها — أو None (لا سنة مستقلة)."""
    ys = _years_list()
    if not ys:
        return None
    try:
        from services import tenant_db, year_db
        return year_db.db_label(tenant_db.effective_year())
    except Exception:                            # noqa: BLE001
        return max([y for y in ys if y <= _today().year] or ys)


def _year_chips(base, path, keep, d1=None, d2=None):
    """«السنوات:» سنة كاملة بنقرة — من بدايتها حتى يومٍ قبل بداية التالية
    (5.12.55: السنة قد تبدأ بعد 1 يناير) — والسابقة تُفتح للاطلاع."""
    ys = _years_list()
    if len(ys) < 2:
        return ""
    try:
        from services import year_db
        rng = {y: year_db.year_range(y) for y in ys}
    except Exception:                            # noqa: BLE001
        rng = {y: (f"{y}-01-01", f"{y}-12-31") for y in ys}
    chips = "".join(
        f'<a class="chip{" on" if (d1, d2) == rng[y] else ""}" title="'
        f'{_e(rng[y][0])} ← {_e(rng[y][1])}" href="'
        f'{_e(_link(base, path, **dict(keep, **{"from": rng[y][0], "to": rng[y][1]})))}">'
        f'سنة {y}</a>' for y in ys)
    return f'<div class="chips yrchips"><span class="lbl">السنوات:</span>{chips}</div>'


def _year_banner(base):
    yv = _year_view()
    if not yv:
        return ""
    y, cur = yv["year"], yv["cur"]
    msg = (f"سنة {y} — للاطلاع فقط: كل سنةٍ مستقلة بحساباتها، والبرنامج الآن"
           f" على سنة {cur} وفيها التسجيل والتعديل.")
    if yv.get("cross"):
        msg += (f" الفترة تعبر سنتين: يُعرض ما في سنة {y} وحدها، وسنة"
                f" {yv['to_year']} مستقلة تبدأ بأرصدتها الافتتاحية.")
    # «العودة»: الصفحة نفسها بلا تاريخيها (يضبطها سطر JS في الصفحة)
    return (f'<div class="yrban">📅 {_e(msg)} <a href="{_e(base)}" '
            f'data-yrback="1">العودة إلى سنة {cur}</a></div>')


def _get(conn, key, default=""):
    return _mw()._get(conn, key, default)


def _set(conn, key, value, username=WEB_USER):
    return _mw()._set(conn, key, value, username)


def ops_enabled(conn):
    """التسجيل من الرابط مسموحٌ؟ (يُوقف من نافذة الرابط في البرنامج)"""
    return _get(conn, K_OPS, "1") != "0"


def set_ops_enabled(conn, on, username=None):
    _set(conn, K_OPS, "1" if on else "0", username or WEB_USER)


# 5.7.0: رمزٌ خاص بلوحة «تسجيل العمليات» — يُطلب قبل التسجيل والتعديل
# والحذف والدمج من الرابط (ولو فُتح الرابط نفسه). يُضبط من نافذة «🔗 رابط
# المدير» في البرنامج، ويبقى مفتوحاً على الجهاز 12 ساعة بملف تعريفٍ موقَّع.
K_OPS_PIN = "mw_ops_pin"
OPS_COOKIE = "mwop"
OPS_HOURS = 12


def has_ops_pin(conn):
    return bool(_get(conn, K_OPS_PIN, "").strip())


def set_ops_pin(conn, pin, username=None):
    """رمز لوحة تسجيل العمليات: 4 إلى 12 خانة — وفارغٌ يلغيه."""
    pin = str(pin or "").strip()
    if pin and not (4 <= len(pin) <= 12):
        raise ValueError("رمز اللوحة من 4 إلى 12 خانة")
    _set(conn, K_OPS_PIN, _mw()._hash_pin(pin) if pin else "",
         username or WEB_USER)
    _mw()._audit(conn, username, "تعيين رمز لوحة تسجيل العمليات" if pin
                 else "إلغاء رمز لوحة تسجيل العمليات")


def _ops_cookie_value(csrf, h, ts=None):
    """قيمة ملف فتح اللوحات. 5.12.4: تحمل وقت الفتح (`<ثانية>.<توقيع>`) —
    فيعرف الجهاز (والجوال والجهاز مطفأ) متى ينتهي الفتح بلا تخمين.
    بلا `ts`: الصيغة القديمة (تُقبل حتى تنتهي في متصفحها)."""
    import hashlib
    if ts is None:
        return hmac.new(str(csrf).encode("utf-8"), f"ops|{h}".encode("utf-8"),
                        hashlib.sha256).hexdigest()[:40]
    ts = int(ts)
    mac = hmac.new(str(csrf).encode("utf-8"), f"ops|{h}|{ts}".encode("utf-8"),
                   hashlib.sha256).hexdigest()[:40]
    return f"{ts}.{mac}"


def ops_unlock_until(conn, headers, csrf):
    """متى ينتهي فتح اللوحات المقفلة على هذا الجهاز (ثوانٍ منذ 1970) —
    0 إن لم تُفتح (أو لا رمز للوحات أصلاً)."""
    import time as _t
    h = _get(conn, K_OPS_PIN, "").strip()
    if not h:
        return 0
    got = _mw()._cookies(headers).get(OPS_COOKIE, "")
    if not got:
        return 0
    now = int(_t.time())
    if "." in got:
        ts_s = got.split(".", 1)[0]
        if not ts_s.isdigit():
            return 0
        ts = int(ts_s)
        if hmac.compare_digest(got, _ops_cookie_value(csrf, h, ts)) and \
                -300 <= now - ts <= OPS_HOURS * 3600:
            return ts + OPS_HOURS * 3600
        return 0
    if hmac.compare_digest(got, _ops_cookie_value(csrf, h)):
        return now + 3600                # الصيغة القديمة: ساعةٌ احتياطاً
    return 0


def ops_unlocked(conn, headers, csrf):
    """اللوحة مفتوحة: لا رمز لها، أو معه ملف تعريفها الموقَّع (لم تنتهِ مدّته)."""
    h = _get(conn, K_OPS_PIN, "").strip()
    if not h:
        return True
    return ops_unlock_until(conn, headers, csrf) > 0


# 5.7.6: «قفل التعديل والحذف» — زرٌّ في أعلى كل صفحة من الرابط يقفل
# التعديل والحذف والعكس والدمج (في الكشوف وحركة المصنع ولوحة التسجيل
# وأقسام الصناديق) أو يفتحها، برمزٍ يُضبط من نافذة «🔗 رابط المدير» في
# البرنامج. القفل حالٌ واحدة في دفاتر المصنع تسري على كل من يفتح الرابط،
# والتحقّق منه عند الحفظ نفسه لا في الصفحة وحدها.
K_EDIT_PIN = "mw_edit_pin"
K_EDIT_LOCK = "mw_edit_locked"
EDIT_LOCKED_MSG = ("التعديل والحذف مقفلان في الرابط — افتح القفل من زر "
                   "«🔒» في أعلى الصفحة برمزه")


def has_edit_pin(conn):
    return bool(_get(conn, K_EDIT_PIN, "").strip())


def edits_locked(conn):
    """القفل يسري ما دام له رمز وحاله «مقفل»."""
    return has_edit_pin(conn) and _get(conn, K_EDIT_LOCK, "0") == "1"


def set_edits_locked(conn, on, username=None):
    _set(conn, K_EDIT_LOCK, "1" if on else "0", username or WEB_USER)
    _mw()._audit(conn, username or WEB_USER,
                 "قفل التعديل والحذف في رابط المدير" if on
                 else "فتح التعديل والحذف في رابط المدير")


def set_edit_pin(conn, pin, username=None):
    """رمز قفل التعديل والحذف: 4 إلى 12 خانة — وفارغٌ يلغيه ويفتح القفل
    (فلا يبقى الرابط مقفلاً بلا رمزٍ يفتحه)."""
    pin = str(pin or "").strip()
    if pin and not (4 <= len(pin) <= 12):
        raise ValueError("رمز القفل من 4 إلى 12 خانة")
    _set(conn, K_EDIT_PIN, _mw()._hash_pin(pin) if pin else "",
         username or WEB_USER)
    if not pin:
        _set(conn, K_EDIT_LOCK, "0", username or WEB_USER)
    _mw()._audit(conn, username, "تعيين رمز قفل التعديل والحذف في الرابط"
                 if pin else "إلغاء رمز قفل التعديل والحذف في الرابط")


# 5.9: «رمز المدير» — رمزٌ واحد يضبطه المدير من الرابط فيقفل التعديل والحذف في
# البرنامج نفسه (كل جهاز): أي مستندٍ أو حسابٍ أو جهةٍ أو موديل (`services/desk_guard`)،
# ونافذة «🔗 رابط المدير» في دليل الموديلات لا تُفتح إلا به. ويفتح صفحة الرموز
# في الرابط كذلك. وقفل التعديل يُفعَّل ويُوقف من الرابط بالرمز نفسه.
K_DESK_PIN = "mw_desk_pin"
K_DESK_LOCK = "mw_desk_locked"
# 5.10.2: ما يقفله الرمز — التعديل · الحذف · كلاهما (علامتا صحّ في لوحته)
K_DESK_EDIT = "mw_desk_lock_edit"
K_DESK_DEL = "mw_desk_lock_del"


def has_desk_pin(conn):
    return bool(_get(conn, K_DESK_PIN, "").strip())


def desk_kinds(conn):
    """(التعديل مقفل؟، الحذف مقفل؟) كما اختارهما المدير — كلاهما افتراضاً."""
    return (_get(conn, K_DESK_EDIT, "1") != "0",
            _get(conn, K_DESK_DEL, "1") != "0")


def desk_locked(conn, kind=None):
    """قفل البرنامج يسري: للمدير رمزٌ ولم يوقفه — و`kind` («edit» · «delete»)
    من بين ما اختار قفله (بلا `kind`: أيّهما)."""
    if not (has_desk_pin(conn) and _get(conn, K_DESK_LOCK, "1") != "0"):
        return False
    ed, de = desk_kinds(conn)
    if kind == "edit":
        return ed
    if kind == "delete":
        return de
    return ed or de


def desk_label(conn):
    ed, de = desk_kinds(conn)
    if not desk_locked(conn):
        return "🔓 التعديل والحذف مفتوحان في البرنامج"
    return ("🔒 التعديل والحذف مقفلان في البرنامج" if ed and de else
            "🔒 التعديل وحده مقفلٌ في البرنامج (الحذف مفتوح)" if ed else
            "🔒 الحذف وحده مقفلٌ في البرنامج (التعديل مفتوح)")


def set_desk_kinds(conn, edit, delete, username=None):
    _set(conn, K_DESK_EDIT, "1" if edit else "0", username or WEB_USER)
    _set(conn, K_DESK_DEL, "1" if delete else "0", username or WEB_USER)
    _set(conn, K_DESK_LOCK, "1" if (edit or delete) else "0",
         username or WEB_USER)
    _mw()._audit(conn, username or WEB_USER, "رمز المدير يقفل في البرنامج: "
                 + ("التعديل والحذف" if edit and delete else "التعديل وحده"
                    if edit else "الحذف وحده" if delete else "لا شيء"))


def check_desk_pin(conn, pin):
    h = _get(conn, K_DESK_PIN, "").strip()
    return bool(h) and _mw()._pin_ok(h, str(pin or "").strip())


def set_desk_locked(conn, on, username=None):
    _set(conn, K_DESK_LOCK, "1" if on else "0", username or WEB_USER)
    _mw()._audit(conn, username or WEB_USER,
                 "قفل التعديل والحذف في البرنامج برمز المدير" if on
                 else "فتح التعديل والحذف في البرنامج (رمز المدير)")


def set_desk_pin(conn, pin, username=None):
    """رمز المدير: 4 إلى 12 خانة. ضبطه يُفعّل القفل، وإلغاؤه يفتحه."""
    pin = str(pin or "").strip()
    if pin and not (4 <= len(pin) <= 12):
        raise ValueError("رمز المدير من 4 إلى 12 خانة")
    _set(conn, K_DESK_PIN, _mw()._hash_pin(pin) if pin else "",
         username or WEB_USER)
    _set(conn, K_DESK_LOCK, "1" if pin else "0", username or WEB_USER)
    _mw()._audit(conn, username, "تعيين رمز المدير (قفل التعديل والحذف في "
                 "البرنامج)" if pin else "إلغاء رمز المدير")


# 5.9: صفحة الرموز تُقفل عند الخروج منها — فتحُها برمزٍ لهذه الزيارة وحدها
# (ملف تعريفٍ قصير)، وأي صفحةٍ أخرى تُفتح بعدها تمحوه، فتطلب الرمز من جديد.
SEC_COOKIE = "mwsec"
SEC_MINUTES = 30


def _sec_hashes(conn):
    """الرموز التي تفتح صفحة الرموز: رمز اللوحات، ورمز المدير."""
    return [h for h in (_get(conn, K_OPS_PIN, "").strip(),
                        _get(conn, K_DESK_PIN, "").strip()) if h]


def _sec_cookie_value(csrf, hashes):
    import hashlib
    return hmac.new(str(csrf).encode("utf-8"),
                    ("sec|" + "|".join(hashes)).encode("utf-8"),
                    hashlib.sha256).hexdigest()[:40]


def sec_unlocked(conn, headers, csrf):
    hs = _sec_hashes(conn)
    if not hs:
        return True
    got = _mw()._cookies(headers).get(SEC_COOKIE, "")
    return bool(got) and hmac.compare_digest(got, _sec_cookie_value(csrf, hs))


def sec_exit(r, method, rest, headers, base):
    """الخروج من صفحة الرموز يقفلها: أي صفحةٍ أخرى تمحو ملف تعريفها."""
    head = rest[0] if rest else "home"
    if method != "GET" or head in ("sec", "api", "doc", "tax", "img",
                                   "imgver"):
        return r
    if not _mw()._cookies(headers).get(SEC_COOKIE):
        return r
    h = r.setdefault("headers", {})
    if "Set-Cookie" not in h:
        h["Set-Cookie"] = (f"{SEC_COOKIE}=; Path={base}; Max-Age=0; HttpOnly;"
                           " SameSite=Strict")
    return r


def _edit_lock_state():
    """(له رمز؟، مقفل؟) — لرأس كل صفحة."""
    try:
        from database.database import db
        with db(readonly=True) as conn:
            return has_edit_pin(conn), edits_locked(conn)
    except Exception:
        return False, False


def edit_lock_action(data):
    """زرّ القفل في الرابط: يقفل أو يفتح بالرمز — والمحاولات الخاطئة
    تُحصى كرمز الدخول (ربع ساعة بعد تكرارها)."""
    from database.database import db
    m = _mw()
    want = bool(data.get("lock"))
    with _post_lock:
        with db(readonly=True) as conn:
            h = _get(conn, K_EDIT_PIN, "").strip()
        if not h:
            return {"ok": False, "error": "لا رمز للقفل بعد — اضبطه من "
                    "«🔐 الرموز والأقفال» في الرابط"}
        if m._locked():
            return {"ok": False, "error": m._lock_text()}
        if not m._pin_ok(h, str(data.get("pin") or "").strip()):
            m._fail()
            return {"ok": False, "error": "الرمز غير صحيح"}
        with db() as conn:
            set_edits_locked(conn, want)
    return {"ok": True, "locked": want,
            "msg": "قُفل التعديل والحذف في الرابط" if want
            else "فُتح التعديل والحذف في الرابط"}


# ══════════════════════════════════════════════════════════════════
#  5.8.6: الرموز والأقفال من الرابط نفسه — المدير يتحكّم بها لا جهاز المصنع
# ------------------------------------------------------------------
#  صفحة «🔐 الرموز والأقفال» في الرابط: رمز اللوحات المقفلة (كان رمز لوحة
#  تسجيل العمليات) واختيار اللوحات التي يقفلها، ورمز قفل التعديل والحذف،
#  ورمز دخول الرابط، والسماح بالتسجيل من الرابط. وتغيير أي رمزٍ يطلب الرمز
#  الحالي أولاً. ونافذة الرابط في البرنامج لا تُظهر الرموز (إعادة ضبطها عند
#  نسيانها للمدير العام وحده — ويظهر ذلك في الرابط).
# ══════════════════════════════════════════════════════════════════
K_LOCKED = "mw_locked_panels"
K_SEC_RESET = "mw_sec_reset_at"
DEFAULT_LOCKED = ("ops", "tax")


def lockable():
    """[(مفتاح اللوحة، اسمها)] — ما يقفله المدير برمز اللوحات."""
    return (("ops", "تسجيل عمليات — ومعه التعديل والحذف والدمج"),
            ("tax", "عمليات المبيعات والمشتريات الضريبية (سجلّاهما مفتوحان)"),
            ("boxes", "الصناديق"), ("stmt", "كشف حساب"),
            ("moves", MOVES_TITLE), ("ages", AGES_TITLE),
            ("sets", "حركة الطقم"),
            ("guide", "دليل الموديلات"), ("received", "الوارد بتاريخ"),
            ("customers", "العملاء — المبيعات والسداد"),
            ("analytics", AN_TITLE), ("pnl", "الأرباح والخسائر"),
            # 5.12.127: تفتح بلا رمز ما لم يخترها المدير هنا
            ("backup", "نسخة احتياطية"))


def locked_panels(conn):
    raw = str(_get(conn, K_LOCKED, "") or "")
    if not raw:
        return set(DEFAULT_LOCKED)
    try:
        keys = dict(lockable())
        return {x for x in json.loads(raw) if x in keys}
    except (ValueError, TypeError):
        return set(DEFAULT_LOCKED)


def panel_locked(conn, key):
    """اللوحة مقفلة الآن: لها رمزٌ واختارها المدير."""
    return has_ops_pin(conn) and key in locked_panels(conn)


# ══════════════════════════════════════════════════════════════════
#  5.11.5: النسخة على جوال المدير — بلا سحابة
# ------------------------------------------------------------------
#  جهاز المصنع لا يرسل إلى أي خادم: جوال المدير نفسه يحفظ صفحات الرابط
#  كلما فتحها (عامل الخدمة `models_web._SW_JS`)، ويسأل الجهاز كل دقيقة
#  «هل تغيّر شيء؟» (`/ver` — بصمةٌ صغيرة) فيتحدّث وحده. وإن انطفأ الجهاز
#  عرض الجوال آخر ما حفظه بشريطٍ يقول ذلك.
#  لا يُحفظ على الجوال: لوحةٌ قفلها المدير برمز، ولا صفحات التسجيل والرموز.
# ══════════════════════════════════════════════════════════════════

# 5.12.4: المبيعات والمشتريات الضريبية تُحفظ كذلك (يُسجَّل منها والجهاز مطفأ)
# 5.12.121: «backup» له خزانته المستقلة على الجوال (`link_backup_ui`)
NO_OFFLINE = ("sec", "tax", "api", "vis", "login", "logout", "backup")
OFFLINE_MAX = 12000                  # أقصى ما يُحفظ على الجوال
# 5.12.5: حركة الطقم لآخر الأطقم وحدها (كانت لكل طقمٍ منذ البداية — آلاف
# الصفحات)
SETS_OFFLINE = 600
EDIT_OFFLINE = 150                   # آخر المستندات: تعديلها من الجوال بلا جهاز
# 5.11.13: مستندات آخر العمليات (فاتورة · سند · قيد) تُفتح والجهاز مطفأ
DOC_OFFLINE = 400
_DOC_NO_OFFLINE = ("customer_analytics", "panel_photos")


def offline_ok(conn, rest, query=None):
    """هل تُحفظ هذه الصفحة على جوال المدير (لجوالٍ لم يفتح اللوحات)؟"""
    return offline_rule(conn, rest, query)[0]


def offline_rule(conn, rest, query=None, unlocked=False):
    """(تُحفظ؟، مفتاح قفلها) — المفتاح لوحةٌ مقفلة فُتحت على هذا الجوال.

    5.12.4: اللوحة المقفلة **تُحفظ** على جوالٍ فتحها برمزها (`unlocked`) —
    فتُفتح والجهاز مطفأ ما دام فتحها سارياً (12 ساعة) ثم تُقفل على الجوال
    نفسه؛ وجوالٌ لم يفتحها لا يُحفظ عليه منها شيء."""
    query = query or {}
    rest = [p for p in (rest or []) if p]
    head = rest[0] if rest else ""
    if head in NO_OFFLINE:
        return False, ""
    if head == "doc" and (rest[1:2] and rest[1] in _DOC_NO_OFFLINE):
        return False, ""             # خلف قفل التحليل إن قُفل
    # 5.11.8: صفحات التسجيل تُحفظ (يُسجَّل منها والجهاز مطفأ فتُرسل حين
    # يعود) — إلا صفحة فتحها برمز، وإلا إن أُوقف التسجيل من البرنامج
    if head == "ops" and (rest[1:2] in (["unlock"], ["lock"])
                          or not ops_enabled(conn)):
        return False, ""
    key = head
    if head == "doc" and rest[1:2] and rest[1] in AGES_DOCS:
        key = "ages"                 # ورقتاها بقفل لوحتها (5.12.90)
    if head == "doc" and rest[1:2] == ["balances"]:
        # 5.12.96: ورقة أرصدة الحسابات بقفل «الصناديق» — والعملاء بقفل لوحتهم
        from services import ledger_web
        key = "boxes"
        if not panel_locked(conn, key):
            key = ledger_web.doc_lock(conn, "".join(rest[2:3])) or key
    if head == "boxes" and query.get("l") and not panel_locked(conn, key):
        from services import ledger_web
        key = ledger_web.lock(conn, query.get("l")) or key
    if head in ("taxs", "taxp"):
        if str(query.get("tab") or "") == "reg":
            return True, ""          # السجلّ مفتوحٌ دائماً
        if not ops_enabled(conn):
            return False, ""
        key = "tax"
    if not head:
        tab = str(query.get("tab") or "")
        key = tab if tab else ("home" if handles([], query) else "guide")
    if key in dict(lockable()) and panel_locked(conn, key):
        return (True, key) if unlocked else (False, "")
    return True, ""


def offline_list(conn, base, unlocked=False, v=None, docs=None, sets=None):
    """صفحات الرابط التي يحفظها جوال المدير وحده في الخلفية (5.11.6) —
    [{"u": الرابط، "f": بصمتها، "r": أقلّ مدّةٍ بين تحديثين بالثواني،
    "s": تُحدَّث كلها بعد هدوء الحركة بثلث دقيقة}].

    * كشف الحساب والمستند والطقم: بصمتها من **كل ما يظهر فيها** (5.12.122 —
      `link_fp`): القيد وأسطره وأسماؤه ومستنده وبنوده. كانت من عدد الحركات
      ومجموعها فلا يصل الجوال تعديلُ تاريخٍ أو بيانٍ أو اسم.
    * تحليل العميل: بصمة حسابه، ومرةً كل عشر دقائق إن تغيّر غيرُه (مكان
      أرقام المرتجع الآن يتبع بيع جهاتٍ أخرى).
    * اللوحات المجمّعة (الرئيسية · الصناديق · الحركة · الدليل …): كلما
      تغيّرت البيانات، وبحدٍّ أدنى بين تحديثين أثناء العمل، وكلها معاً حين
      تهدأ الحركة ثلث دقيقة — فيبقى على الجوال آخرُ ما في الجهاز إن انطفأ.
    المقفل برمزٍ لا يُدرج."""
    from services import link_fp
    px = link_fp.prints(conn, v)
    def ok(key):
        # 5.12.4: جوالٌ فتح اللوحات برمزها يحفظ المقفلة كذلك
        return unlocked or not (key in dict(lockable())
                                and panel_locked(conn, key))
    # 5.11.13: أقلّ مدةٍ بين تحديثين صارت ثوانيَ للوحات الأساسية — الجديد
    # يصل الجوال فور حدوثه (والباقة غير محدودة عند المدير)
    out = [{"u": base, "f": "", "r": 10, "s": 1}]

    def agg(url, every):
        out.append({"u": url, "f": "", "r": every, "s": 1})
    if ok("guide"):
        agg(_link(base, tab="guide"), 120)
        # 5.11.7: كل عرضٍ للدليل (الكل · المتاح للبيع · المباع) بكل فرز — كما
        # تطلبه أزراره تماماً؛ والفرز الأقلّ استعمالاً أقلّ تحديثاً رفقاً بالباقة
        # 5.11.17: نسخةٌ واحدة لكل عرض — الفرز يُعاد على الجوال نفسه (أخفّ
        # بأربعة أضعاف على الجهاز والباقة)، وأي فرزٍ يفتح منها
        for v in ("all", "in_stock", "sold"):
            agg(_link(base, tab="guide", view=v, sort="az"), 300)
    for key, url, every in (("boxes", _link(base, "/boxes"), 20),
                            ("moves", _link(base, "/moves"), 30),
                            ("received", _link(base, tab="received"), 120),
                            ("customers", _link(base, tab="customers"), 60),
                            ("pnl", _link(base, tab="pnl"), 60),
                            # 5.12.61: «تفصيلي» لوحة الأرباح على الجوال أيضاً
                            ("pnl", _link(base, tab="pnl", pv="det"), 120),
                            # 5.12.90: الأعمار · الربحية · وورقة الأعمار
                            ("ages", _link(base, "/ages"), 600),
                            ("ages", _link(base, "/ages", s="profit"), 600),
                            ("ages", _link(base, "/doc/stock_aging/0"), 900),
                            ("ages", _link(base, "/doc/model_profit/0"), 900),
                            ("sets", _link(base, "/sets"), 300),
                            ("analytics", _link(base, "/analytics"), 300),
                            ("analytics", _link(base, AN_BUY), 300),
                            ("stmt", _link(base, "/stmt"), 300)):
        if ok(key):
            agg(url, every)
    if ok("boxes"):
        for b in load_boxes(conn):
            agg(_link(base, "/boxes", b=b.get("id")), 20)
            # 5.12.61: العرض الآخر للقسم (تفصيلي للأقسام · تقرير للكسر)
            agg(_link(base, "/boxes", b=b.get("id"),
                      v="rep" if b.get("kind") == "scrap" else "det"), 20)
            if b.get("kind") == "scrap":        # كشف كل عيارٍ في صندوق الكسر
                try:
                    from models import dash_panels as _dp
                    for r in _dp.scrap_rows(conn):
                        agg(_link(base, "/boxes", b=b.get("id"),
                                  k=r["karat"]), 20)
                except Exception:                # noqa: BLE001
                    pass
    if ok("customers"):
        # 5.12.106: كل جهةٍ بأقسامها محفوظةٌ على الجوال، وصفحة كل اسم بحركته
        try:
            for u, every in _mw().board_offline_urls(conn, base):
                agg(u, every)
        except Exception:                        # noqa: BLE001
            pass
    if ok("moves"):
        for k, _t in MOVE_KINDS:
            agg(_link(base, "/moves", g=k), 60)
            # 5.12.72: اللوحة تُفتح على اليوم — و«كل الحركة» بزرّها محفوظةٌ أيضاً
            agg(_link(base, "/moves", per="all", g=k), 120)
    fp = {a: f"{h:x}" for a, h in px.acc.items()}
    # 5.12.106: المشتريات النقدية لا تمرّ بحساب المورد — بصمتها لصفحته
    buys = {}
    if ok("customers"):
        try:
            for r in conn.execute(
                    "SELECT n.account_id a, e.id x FROM purchases p"
                    " JOIN entities n ON n.id=p.supplier_id"
                    " JOIN journal_entries e ON"
                    " e.source_table='purchases' AND e.source_id=p.id AND"
                    " e.is_deleted=0 ORDER BY e.id"):
                buys[r["a"]] = "b" + link_fp.body_hash(
                    buys.get(r["a"], "") + px.one("ent", r["x"]))
        except Exception:                        # noqa: BLE001
            pass
    if ok("boxes"):
        # 5.12.96: جدول حسابات كل حسابٍ رئيسي في الأقسام (العملاء · الشركاء…)
        try:
            from services import ledger_web
            out += ledger_web.offline_urls(conn, base, load_boxes(conn), fp, ok)
        except Exception:                        # noqa: BLE001
            pass
    if ok("customers"):
        try:
            for u, ids in _mw().who_offline_urls(conn, base):
                f_ = "-".join(d[a] for d in (fp, buys) for a in ids if a in d)
                if f_:
                    out.append({"u": u, "f": f_, "r": 86400})
        except Exception:                        # noqa: BLE001
            pass
    if ok("stmt"):
        # 5.12.122: كل حسابٍ يُفتح كشفه من الرابط — وما لم يتحرّك بعد، وحساب
        # رئيسي في «الصناديق» (كشفه حركةُ كل ما تحته)
        kids, rows_ = {}, conn.execute(
            "SELECT id, code, parent_id p, is_postable k, is_active v"
            " FROM accounts ORDER BY id").fetchall()
        for r in rows_:
            kids.setdefault(r["p"], []).append(r["id"])
        shown = {str(c) for b in load_boxes(conn)
                 for c in b.get("codes") or []}

        def deep(i):
            h, todo = 0, [i]
            while todo:
                x = todo.pop()
                h += px.acc.get(x, px.names_of.get(x, 0))
                todo += kids.get(x, ())
            return f"{h:x}"
        mine = [r for r in rows_ if r["id"] in fp or r["code"] in shown
                or (r["v"] and r["k"])]
        for r in sorted(mine, key=lambda r: r["id"] not in fp):
            out.append({"u": _link(base, "/stmt", acc=r["id"]), "r": 86400,
                        "f": fp[r["id"]] if r["k"] and r["id"] in fp
                        else deep(r["id"])})
    if ok("analytics"):
        for r in conn.execute(
                "SELECT DISTINCT i.customer_id c, n.account_id a FROM invoices"
                " i JOIN entities n ON n.id=i.customer_id AND"
                " n.entity_type='customer' AND COALESCE(n.is_internal,0)=0"
                " WHERE i.is_deleted=0 ORDER BY c"):
            out.append({"u": _link(base, "/analytics", c=r["c"]),
                        "f": fp.get(r["a"], "0"), "r": 600})
        # 5.12.142: وتحليل المشتريات لكل من اشترينا منه
        from models import sales_analytics as _sa
        bought = _sa.bought_from(conn)
        for r in _sa.parties(conn, _sa.BUY) if bought else ():
            if r["id"] in bought:
                out.append({"u": _link(base, AN_BUY, c=r["id"]),
                            "f": fp.get(r["account_id"], "0"), "r": 600})
    # 5.11.7: فهرس البحث (أسماء الحسابات والجهات) — يعمل البحث بلا جهاز
    out.append({"u": base + "/offline/index", "f": "", "r": 60})
    # 5.11.8: التسجيل والجهاز مطفأ — صفحاته، وبيانات كل طقمٍ للبيع والمرتجع،
    # وصفحات تعديل آخر المستندات
    if ok("ops") and ops_enabled(conn):
        agg(base + "/ops", 3600)
        # 5.12.94: بصمتها حسابات الشجرة — صندوقٌ أو بنكٌ أو حساب ذهبٍ جديد
        # يظهر في نموذج الجوال فور إضافته، لا بعد ساعة. وفيها أرصدة
        # الصناديق: تُحدَّث مع هدوء الحركة كاللوحات (5.12.122)
        for k, _t, _s in OPS:
            out.append({"u": base + "/ops/" + k, "r": 300, "s": 1,
                        "f": f"a{px.plain:x}"})
        out.append({"u": base + "/offline/wo", "f": "", "r": 30})
        try:
            recent = [dict(r) for r in conn.execute(
                "SELECT e.id eid, e.source_table src, e.source_id sid"
                " FROM journal_entries e"
                " WHERE e.is_deleted=0 AND (e.source_table IN"
                " ('invoices','vouchers','manual') OR e.source_table IS NULL)"
                " ORDER BY e.id DESC LIMIT ?", (EDIT_OFFLINE,))]
            ctx = _acts_ctx(conn, recent) or {}
            for r in recent:
                info = ctx.get(int(r["eid"]))
                if info and info["kind"] in EDIT_KINDS \
                        and not info["reversed"]:
                    out.append({"u": _link(base, "/ops/" + info["kind"],
                                           edit=r["eid"]),
                                "f": px.one("ent", r["eid"]), "r": 3600})
        except Exception:                        # noqa: BLE001
            pass
    # 5.12.4: المبيعات والمشتريات الضريبية — سجلّاهما (مفتوحان دائماً)، وكل
    # أقسام التسجيل فيهما وبياناتها للبحث والمرتجع (الحسابات · أرصدة المخزون
    # · الفواتير المفتوحة) — فيُسجَّل منهما والجهاز مطفأ كتسجيل العمليات
    try:
        from services import tax_web as _tw
        tax_ops = ok("tax") and ops_enabled(conn)
        for hd in ("taxs", "taxp"):
            agg(_link(base, "/" + hd, tab="reg"), 120)
            if tax_ops:
                agg(base + "/" + hd, 900)
                for k, _t, _i in _tw.TABS[hd]:
                    if k != "reg":
                        agg(_link(base, "/" + hd, tab=k), 900)
        if tax_ops:
            out.append({"u": base + "/offline/tax", "f": "", "r": 60})
            if not any(x["u"] == base + "/offline/wo" for x in out):
                out.append({"u": base + "/offline/wo", "f": "", "r": 30})
    except Exception:                            # noqa: BLE001
        pass
    # 5.11.13: مستند كل عمليةٍ من آخر DOC_OFFLINE (زرّ «الفاتورة/عرض» في
    # الكشوف) — بالرابط نفسه، وبصمته قيده ومستنده ورصيد طرفه (5.12.122)
    try:
        for r in conn.execute(
                "SELECT e.id eid, e.source_table src, e.source_id sid"
                " FROM journal_entries e"
                " WHERE e.is_deleted=0 ORDER BY e.id DESC LIMIT ?",
                (docs or DOC_OFFLINE,)):
            u = _doc_href(base, r["src"], r["sid"], r["eid"])
            out.append({"u": u, "f": px.doc(r["eid"]), "r": 86400})
    except Exception:                            # noqa: BLE001
        pass
    # وصفحة كل طقمٍ (حركة الطقم برقمه) — بصمته من سطره وصورته وكل مستندٍ
    # مرّ به (5.12.122)
    if ok("sets"):
        try:
            for r in conn.execute(
                    "SELECT w.id, w.work_order_no no FROM work_orders w"
                    " WHERE w.is_deleted=0 AND COALESCE(w.is_service,0)=0"
                    " ORDER BY w.id DESC LIMIT ?", (sets or SETS_OFFLINE,)):
                out.append({"u": _link(base, "/sets", by="no", q=r["no"]),
                            "f": px.one("wo", r["id"]), "r": 86400})
        except Exception:                        # noqa: BLE001
            pass
    # 5.12.5: خطّ المستندات — يُحفظ مرةً (ملفّان ثابتان)
    try:
        from services import print_fonts as _pf
        for n in _pf.font_names():
            out.append({"u": base + "/font/" + n, "f": "1", "r": 0,
                        "img": 1})
    except Exception:                            # noqa: BLE001
        pass
    # وصور الدليل (المصغّرة) — بصمتها إصدار الصورة نفسه
    if ok("guide"):
        try:
            from models import models_catalog as _mc
            m = _mw()
            vers = m._img_versions()
            for name in _mc.model_names(conn):
                ver = vers.get(m._vkey(name))
                if ver:            # الرابط نفسه الذي تطلبه صفحة الدليل
                    out.append({"u": m._img_url(base, name, ver),
                                "f": ver, "r": 0, "img": 1})
        except Exception:                        # noqa: BLE001
            pass
    seen, uniq = set(), []
    # 5.12.122: قبل «|» شكلُ الصفحة: إصدار البرنامج وإعداداته وشعاره — كان
    # رقماً ثابتاً منذ 5.12.5، فكشفُ حسابٍ لم يتحرّك بقي على الجوال بشكله
    # القديم بعد كل تحديث. وما اختلف شكلُه وحده يُجدَّد **بعد** ما تغيّرت
    # أرقامه، بلا أن يُحسب في نسبة الحفظ (`doSync`) — والنسخة السابقة تُعرض
    # حتى تصل الجديدة
    av = f"{_mw()._version()}.{px.cfg:x}"
    # 5.12.95: وسنةُ القاعدة إن كانت سنةً مستقلة — كشفٌ أو طقمٌ من سنةٍ أخرى
    # قد يحمل البصمة نفسها، فلا يُعرض مكان كشف هذه السنة
    yr = _db_tag(page=False)
    if yr not in ("", "main"):
        av = f"{av}@{yr}"
    for it in out:
        if it["u"] not in seen:
            seen.add(it["u"])
            if it.get("f") and not it.get("img"):
                it["f"] = f"{av}|{it['f']}"
            uniq.append(it)
    return uniq[:OFFLINE_MAX]


_WO_KEEP = {}                    # القاعدة ← (مفتاحها، {الباركود: (بصمته، ردّه)})


def offline_wo(conn, v=None):
    """ردّ «بيانات الباركود» لكل طقم — للبيع وللمرتجع — كما يردّه الجهاز
    (`wo_info`)، فيُكمل الجوال سطر الطقم والجهاز مطفأ. والحكم الأخير
    للجهاز عند الإرسال (5.11.8).

    5.12.122: يُعاد حساب الأطقم التي تغيّر فيها شيءٌ وحدها — كان يُحسب كل طقمٍ
    في الخزنة (ثوانٍ كاملة) مع كل حركة، فيتأخّر وصول غيره إلى الجوال."""
    import config
    from models import inventory
    from services import link_fp
    px = link_fp.prints(conn, v)
    key = (_today().isoformat(), px.cfg, px.plain)
    db_ = str(config.DB_PATH)
    kept = _WO_KEEP.get(db_)
    old = kept[1] if kept and kept[0] == key else {}
    out, new = {}, {}
    for r in conn.execute("SELECT id, work_order_no n FROM work_orders"
                          " WHERE is_deleted=0"):
        n, h = str(r["n"] or "").strip(), px.wo.get(r["id"])
        if not n:
            continue
        hit = old.get(n)
        if hit is None or hit[0] != h:
            hit = (h, [wo_info(conn, n, "sale"),
                       wo_info(conn, n, "sale_return")])
        new[n], out[n] = hit, hit[1]
    _WO_KEEP.clear()                          # قاعدةٌ واحدة تكفي
    _WO_KEEP[db_] = (key, new)
    bulk = [n for n in ("0010", "00010") if inventory.is_bulk_no(n)]
    return {"wo": out, "bulk": bulk, "model": inventory.ITALIAN_MODEL}


def offline_index(conn):
    """كل أسماء الحسابات والجهات — يبحث فيها الجوال بلا جهاز المصنع (5.11.7)
    بالصيغة نفسها التي تردّ بها `/api/acc` و`/api/party` و`/api/cust`."""
    accs = [{"id": r["id"], "code": r["code"], "name": r["name"],
             "label": r["name"], "sub": r["code"],
             "group": not r["is_postable"], "p": 1 if r["is_postable"] else 0}
            for r in conn.execute(
                "SELECT id, code, name, is_postable FROM accounts"
                " WHERE is_active=1 ORDER BY code")]
    internal = {r[0] for r in conn.execute(
        "SELECT id FROM entities WHERE COALESCE(is_internal,0)=1")}
    from models import sales_analytics as _sa
    buy = {r["id"] for r in _sa.parties(conn, _sa.BUY)}
    parties = [{"id": r["id"], "label": r["name"], "acc": r["account_id"],
                "type": r["entity_type"], "code": r["code"],
                "sub": f"{_type_label(r['entity_type'])} · {r['code']}",
                "c": 1 if (r["entity_type"] == "customer"
                           and r["id"] not in internal) else 0,
                "b": 1 if r["id"] in buy else 0}
               for r in conn.execute(
                   "SELECT e.id, e.name, e.entity_type, e.account_id, a.code"
                   " FROM entities e JOIN accounts a ON a.id=e.account_id"
                   " WHERE e.is_deleted=0 ORDER BY e.name")]
    from models.models_catalog import model_names
    return {"acc": accs, "party": parties, "models": model_names(conn)}


def panel_open(conn, key, headers, csrf):
    return not panel_locked(conn, key) or ops_unlocked(conn, headers, csrf)


def _safe_next(base, nxt):
    nxt = str(nxt or "")
    if nxt.startswith(base + "/") and "//" not in nxt[len(base):] \
            and "\\" not in nxt and "\n" not in nxt and "\r" not in nxt:
        return nxt
    return base + "/ops"


def _norm(t):
    t = str(t or "").strip().lower()
    for a, b in (("أ", "ا"), ("إ", "ا"), ("آ", "ا"), ("ة", "ه"), ("ى", "ي"),
                 ("ـ", "")):
        t = t.replace(a, b)
    return " ".join(t.split())


# ══════════════════════════════════════════════════════════════════
#  الأيقونات (خطوطٌ بسيطة — تُرسم داخل الصفحة بلا ملفات)
# ══════════════════════════════════════════════════════════════════

_ICON = {
    "home": '<path d="m3 9 9-7 9 7v11a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/>'
            '<path d="M9 22V12h6v10"/>',
    "guide": '<path d="M2 3h6a4 4 0 0 1 4 4v14a3 3 0 0 0-3-3H2z"/>'
             '<path d="M22 3h-6a4 4 0 0 0-4 4v14a3 3 0 0 1 3-3h7z"/>',
    "boxes": '<rect x="2" y="3" width="20" height="5" rx="1"/>'
             '<path d="M4 8v11a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8"/>'
             '<path d="M10 12h4"/>',
    "moves": '<path d="M2 20a2 2 0 0 0 2 2h16a2 2 0 0 0 2-2V8l-7 5V8l-7 5V4a2'
             ' 2 0 0 0-2-2H4a2 2 0 0 0-2 2Z"/><path d="M17 18h1"/>'
             '<path d="M12 18h1"/><path d="M7 18h1"/>',
    "stmt": '<path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0'
            ' 2-2V8z"/><path d="M14 2v6h6"/><path d="M16 13H8"/>'
            '<path d="M16 17H8"/><path d="M10 9H8"/>',
    "ops": '<path d="M12 20h9"/><path d="M16.5 3.5a2.12 2.12 0 0 1 3 3L7 19l-4'
           ' 1 1-4Z"/>',
    "received": '<path d="m7.5 4.27 9 5.15"/><path d="M21 8a2 2 0 0 0-1-1.73l'
                '-7-4a2 2 0 0 0-2 0l-7 4A2 2 0 0 0 3 8v8a2 2 0 0 0 1 1.73l7'
                ' 4a2 2 0 0 0 2 0l7-4A2 2 0 0 0 21 16Z"/><path d="m3.3 7 8.7'
                ' 5 8.7-5"/><path d="M12 22V12"/>',
    "sets": '<path d="M6 3h12l4 6-10 13L2 9Z"/><path d="M11 3 8 9l4 13 4-13'
            '-3-6"/><path d="M2 9h20"/>',
    "search": '<circle cx="11" cy="11" r="8"/><path d="m21 21-4.3-4.3"/>',
    "ages": '<path d="M5 22h14"/><path d="M5 2h14"/><path d="M17 22v-4.172a2 2'
            ' 0 0 0-.586-1.414L12 12l-4.414 4.414A2 2 0 0 0 7 17.828V22"/>'
            '<path d="M7 2v4.172a2 2 0 0 0 .586 1.414L12 12l4.414-4.414A2 2 0'
            ' 0 0 17 6.172V2"/>',
    "day": '<rect x="3" y="4" width="18" height="18" rx="2"/>'
           '<path d="M16 2v4"/><path d="M8 2v4"/><path d="M3 10h18"/>',
    "orders": '<rect x="8" y="2" width="8" height="4" rx="1"/><path d="M16 4h2'
              'a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V6a2 2 0 0 1 2-'
              '2h2"/><path d="M12 11h4"/><path d="M12 16h4"/>'
              '<path d="M8 11h.01"/><path d="M8 16h.01"/>',
    "customers": '<path d="M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2"/>'
                 '<circle cx="9" cy="7" r="4"/><path d="M22 21v-2a4 4 0 0 0-3'
                 '-3.87"/><path d="M16 3.13a4 4 0 0 1 0 7.75"/>',
    "pnl": '<path d="m22 7-8.5 8.5-5-5L2 17"/><path d="M16 7h6v6"/>',
    "analytics": '<path d="M21 12c.552 0 1.005-.449.95-.998a10 10 0 0 0-'
                 '8.953-8.951c-.55-.055-.998.398-.998.95v8a1 1 0 0 0 1 1z"/>'
                 '<path d="M21.21 15.89A10 10 0 1 1 8 2.83"/>',
    "sale": '<path d="M6 2 3 6v14a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2V6l-3-4Z"/>'
            '<path d="M3 6h18"/><path d="M16 10a4 4 0 0 1-8 0"/>',
    "sale_return": '<path d="M9 14 4 9l5-5"/><path d="M4 9h10.5a5.5 5.5 0 0 1'
                   ' 5.5 5.5v0a5.5 5.5 0 0 1-5.5 5.5H11"/>',
    "receipt": '<path d="M12 5v14"/><path d="m19 12-7 7-7-7"/>',
    "payment": '<path d="M12 19V5"/><path d="m5 12 7-7 7 7"/>',
    "supply": '<path d="m7.5 4.27 9 5.15"/><path d="M21 8a2 2 0 0 0-1-1.73l-7'
              '-4a2 2 0 0 0-2 0l-7 4A2 2 0 0 0 3 8v8a2 2 0 0 0 1 1.73l7 4a2 2'
              ' 0 0 0 2 0l7-4A2 2 0 0 0 21 16Z"/><path d="M12 22V12"/>',
    "manual": '<path d="M4 19.5v-15A2.5 2.5 0 0 1 6.5 2H20v20H6.5a2.5 2.5 0 0'
              ' 1 0-5H20"/><path d="M8 7h8"/><path d="M8 11h6"/>',
    "fixing": '<circle cx="12" cy="12" r="10"/><path d="M12 6v6l4 2"/>',
    "workshop": '<path d="M14.7 6.3a1 1 0 0 0 0 1.4l1.6 1.6a1 1 0 0 0 1.4 0l'
                '3.77-3.77a6 6 0 0 1-7.94 7.94l-6.91 6.91a2.12 2.12 0 0 1-3-3'
                'l6.91-6.91a6 6 0 0 1 7.94-7.94l-3.76 3.76z"/>',
    "purchase": '<circle cx="8" cy="21" r="1"/><circle cx="19" cy="21" r="1"/>'
                '<path d="M2.05 2.05h2l2.66 12.42a2 2 0 0 0 2 1.58h9.78a2 2 0'
                ' 0 0 1.95-1.57l1.65-7.43H5.12"/>',
    "purchase_return": '<circle cx="8" cy="21" r="1"/><circle cx="19" cy="21"'
                       ' r="1"/><path d="M2.05 2.05h2l2.66 12.42a2 2 0 0 0 2 '
                       '1.58h9.78a2 2 0 0 0 1.95-1.57l1.65-7.43"/><path d="m13'
                       ' 3-3 3 3 3"/><path d="M10 6h6"/>',
    "other": '<circle cx="12" cy="12" r="1"/><circle cx="19" cy="12" r="1"/>'
             '<circle cx="5" cy="12" r="1"/>',
    "all": '<path d="M3 3h7v7H3z"/><path d="M14 3h7v7h-7z"/>'
           '<path d="M14 14h7v7h-7z"/><path d="M3 14h7v7H3z"/>',
    "photo": '<rect x="3" y="3" width="18" height="18" rx="2"/><circle cx="9"'
             ' cy="9" r="2"/><path d="m21 15-3.1-3.1a2 2 0 0 0-2.8 0L6 21"/>',
    "doc": '<path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8'
           'z"/><path d="M14 2v6h6"/>',
    "plus": '<path d="M12 5v14"/><path d="M5 12h14"/>',
    "trash": '<path d="M3 6h18"/><path d="M19 6v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2'
             '-2V6"/><path d="M8 6V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2"/>',
    "edit": '<path d="M17 3a2.85 2.83 0 1 1 4 4L7.5 20.5 2 22l1.5-5.5Z"/>',
    "backup": '<path d="M12 2 4 5v6c0 5 3.4 9.3 8 11 4.6-1.7 8-6 8-11V5Z"/>'
              '<path d="M12 8v7"/><path d="m9 12 3 3 3-3"/>',
    "lock": '<rect x="3" y="11" width="18" height="11" rx="2"/>'
            '<path d="M7 11V7a5 5 0 0 1 10 0v4"/>',
}


def icon(name, size=24):
    p = _ICON.get(name, _ICON["other"])
    return (f'<svg class="ic" width="{size}" height="{size}" viewBox="0 0 24 '
            f'24" fill="none" stroke="currentColor" stroke-width="1.8" '
            f'stroke-linecap="round" stroke-linejoin="round" '
            f'aria-hidden="true">{p}</svg>')


# ══════════════════════════════════════════════════════════════════
#  الإطار: الرأس وشريط التنقل
# ══════════════════════════════════════════════════════════════════

def nav_items(base):
    """[(مفتاح، اسم، رابط، أيقونة)] — شريط الرابط كله بترتيبه."""
    try:
        pnl = _mw()._pnl_title()
    except Exception:
        pnl = "الأرباح والخسائر"
    return [
        ("home", "الرئيسية", base, "home"),
        ("guide", "دليل الموديلات", _link(base, tab="guide"), "guide"),
        ("boxes", "الصناديق", _link(base, "/boxes"), "boxes"),
        ("moves", MOVES_TITLE, _link(base, "/moves"), "moves"),
        ("stmt", "كشف حساب", _link(base, "/stmt"), "stmt"),
        ("ops", "تسجيل عمليات", _link(base, "/ops"), "ops"),
        ("ages", AGES_TITLE, _link(base, "/ages"), "ages"),
        ("sets", "حركة الطقم", _link(base, "/sets"), "sets"),
        ("received", "الوارد بتاريخ", _link(base, tab="received"),
         "received"),
        ("customers", "العملاء", _link(base, tab="customers"),
         "customers"),
        ("analytics", "تحليل المبيعات", _link(base, "/analytics"),
         "analytics"),
        ("pnl", pnl, _link(base, tab="pnl"), "pnl"),
        # 5.8.5: الشاشتان الضريبيتان كما في البرنامج
        ("taxs", "المبيعات الضريبية", _link(base, "/taxs"), "sale"),
        ("taxp", "المشتريات الضريبية", _link(base, "/taxp"), "purchase"),
        # 5.8.6: الرموز والأقفال يضبطها المدير من الرابط نفسه
        ("sec", "الرموز والأقفال", _link(base, "/sec"), "lock"),
    ]


def nav_html(base, active):
    return ('<nav class="mnav">' + "".join(
        f'<a class="{"on" if k == active else ""}" href="{_e(u)}">'
        f'{icon(ic, 17)}<span>{_e(t)}</span></a>'
        for k, t, u, ic in nav_items(base)) + '</nav>' + NAV_BAR)


# 5.12.7: شريط تمريرٍ خفيف تحت أقسام الرابط — على الجوال لا تتسع الأقسام
# كلها في عرض الشاشة، وشريط المتصفح الأصلي مخفيٌّ أو لا يظهر إلا لحظة
# السحب فلا يُعرف أن وراءها أقساماً. شريطٌ ظاهرٌ دائماً (حين تزيد الأقسام
# عن العرض) بمقبضٍ يُسحب أو يُنقر موضعه، ويتبع سحب الأقسام بالإصبع.
# والقسم المفتوح يُجلب إلى الشاشة إن كان خارجها.
NAV_BAR = r"""<div class="mnavbar" hidden><b><i></i></b></div><script>
(function(){var bar=document.currentScript.previousElementSibling,
 nav=bar&&bar.previousElementSibling,tr=bar&&bar.firstChild,
 th=tr&&tr.firstChild;if(!nav||!th)return;var neg=null,raf=0,drag=null;
 function rtl(){return getComputedStyle(nav).direction==='rtl';}
 function mx(){return nav.scrollWidth-nav.clientWidth;}
 function conv(){if(neg!==null||!rtl()||mx()<=0)return;var s0=nav.scrollLeft;
  if(s0<0){neg=true;return;}nav.scrollLeft=-1;neg=nav.scrollLeft<0;
  nav.scrollLeft=s0;}
 function getP(){var m=mx();if(m<=0)return 0;var s=nav.scrollLeft;conv();
  var p=!rtl()?s/m:(neg?-s/m:(m-s)/m);return Math.max(0,Math.min(1,p));}
 function setP(p){var m=mx();p=Math.max(0,Math.min(1,p));conv();
  nav.scrollLeft=!rtl()?p*m:(neg?-p*m:m-p*m);}
 function geo(){var tw=tr.clientWidth,w=Math.max(28,
  tw*nav.clientWidth/Math.max(1,nav.scrollWidth));return {tw:tw,w:w};}
 function upd(){raf=0;if(mx()<=2){bar.hidden=true;return;}bar.hidden=false;
  var g=geo(),o=getP()*(g.tw-g.w);th.style.width=g.w+'px';
  if(rtl()){th.style.right='0';th.style.left='auto';
   th.style.transform='translateX('+(-o)+'px)';}
  else{th.style.left='0';th.style.right='auto';
   th.style.transform='translateX('+o+'px)';}}
 function q(){if(!raf)raf=requestAnimationFrame(upd);}
 nav.addEventListener('scroll',q,{passive:true});
 window.addEventListener('resize',q);window.addEventListener('load',q);
 bar.addEventListener('pointerdown',function(e){var g=geo(),r=tr
  .getBoundingClientRect();if(g.tw<=g.w)return;e.preventDefault();
  if(e.target!==th){var f=rtl()?(r.right-e.clientX-g.w/2)/(g.tw-g.w)
   :(e.clientX-r.left-g.w/2)/(g.tw-g.w);setP(f);}
  drag={x:e.clientX,p:getP(),k:g.tw-g.w};bar.classList.add('on');
  try{bar.setPointerCapture(e.pointerId);}catch(_){}});
 bar.addEventListener('pointermove',function(e){if(!drag)return;
  var dx=e.clientX-drag.x;setP(drag.p+(rtl()?-dx:dx)/drag.k);});
 function end(){drag=null;bar.classList.remove('on');}
 bar.addEventListener('pointerup',end);bar.addEventListener('pointercancel',end);
 var on=nav.querySelector('a.on');if(on&&on.scrollIntoView){try{
  on.scrollIntoView({block:'nearest',inline:'nearest'});}catch(_){}}
 upd();})();
</script>"""


NAV_CSS = """
.mnav{max-width:1500px;margin:auto;display:flex;gap:4px;overflow-x:auto;
padding:0 16px 10px;scrollbar-width:none}
.mnav::-webkit-scrollbar{display:none}
.mnavbar{max-width:1500px;margin:-4px auto 0;padding:4px 16px 9px;
touch-action:none;cursor:pointer;-webkit-user-select:none;user-select:none}
.mnavbar[hidden]{display:none}
.mnavbar b{display:block;position:relative;height:5px;border-radius:3px;
background:rgba(255,255,255,.18)}
.mnavbar i{position:absolute;top:-1px;right:0;height:7px;border-radius:4px;
background:#E2BE6A;box-shadow:0 0 0 1px rgba(0,0,0,.08)}
.mnavbar.on i{background:#F5D78E}
.mnav a{display:flex;align-items:center;gap:6px;padding:8px 9px;
border-radius:11px;color:#f3e7cf;text-decoration:none;font-size:14px;
white-space:nowrap}
.mnav a:hover{background:rgba(255,255,255,.10)}
.mnav a.on{background:#F5F2EB;color:#4E3618;font-weight:700}
.mnav .ic{width:17px;height:17px}
"""

MCSS = """
:root{--bg:#F5F2EB;--card:#fff;--ink:#2b2723;--muted:#7a6f62;--line:#e8e0d2;
--brown:#4E3618;--gold:#A8822E;--gold2:#C9A24A;--soft:#FBF8F2;--in:#1E6B33;
--out:#9A3B1E;--ok:#1E6B33;--bad:#A4262C}
*{box-sizing:border-box}
body.mw{margin:0;background:var(--bg);color:var(--ink);
font-family:system-ui,"Segoe UI",Tahoma,sans-serif;font-size:15px;
-webkit-text-size-adjust:100%}
.mw a{color:inherit}
/* 5.12.90: زرٌّ بنيّ هو رابط — نصّه أبيض (كان يرث لون الصفحة فلا يُقرأ) */
.mw a.btn:not(.gh):not(.gold):not(.red){color:#fff}
.mhead{background:linear-gradient(180deg,#523a1c,#43301a);color:#fff}
.mhead .in{max-width:1400px;margin:auto;padding:14px 20px 10px;display:flex;
align-items:center;gap:14px;flex-wrap:wrap}
.mhead h1{margin:0;font-size:21px;font-weight:700;letter-spacing:.2px}
.mhead .sub{font-size:12.5px;opacity:.82;margin-top:3px}
.mhead .sp{flex:1 1 auto}
.mhead .live{font-size:12.5px;background:rgba(255,255,255,.12);
border-radius:20px;padding:5px 12px;white-space:nowrap}
.elockb{font:inherit;font-size:12.5px;font-weight:700;border-radius:20px;
padding:5px 13px;white-space:nowrap;cursor:pointer;color:#f7ecd3;
background:rgba(255,255,255,.06);border:1px solid rgba(255,255,255,.35)}
.elockb:hover{background:rgba(255,255,255,.16)}
a.elockb{text-decoration:none;display:inline-flex;align-items:center;margin-inline-start:6px}
.elockb.on{background:#F5E3B3;color:#4E3618;border-color:#F5E3B3}
#lkdlg input{width:100%;padding:11px;font-size:18px;text-align:center;
letter-spacing:5px;border:1px solid var(--line);border-radius:10px;
margin:6px 0 10px;box-sizing:border-box}
#lkdlg .note{margin:0 0 6px;white-space:normal}
/* 5.12.57: «عرض: صور · تقرير» في لوحة رصيد الذهب بكشف الحساب */
.kacts{display:flex;flex-wrap:wrap;gap:6px;align-items:center;margin-top:8px;
font-size:12px;font-weight:700}
.kacts .btn{padding:3px 10px}
/* 5.12.54: سنةٌ أخرى للاطلاع فقط — شريطها وشارتها، وأدوات التعديل تختفي */
.yrban{background:#FFF4DA;border:1px solid #E9C979;color:#5A4210;
border-radius:12px;padding:10px 14px;margin:0 0 12px;font-weight:700;
line-height:1.7}
.yrban a{color:#8A5A00;margin-inline-start:6px;white-space:nowrap}
.yrpill{display:inline-flex;align-items:center;gap:4px;padding:3px 10px;
border-radius:999px;font-size:13px;font-weight:800;margin-inline-end:8px;
background:rgba(255,255,255,.12);border:1px solid rgba(255,255,255,.35)}
.yrpill.old{background:#F5E3B3;color:#4E3618;border-color:#F5E3B3}
.yrchips .lbl{font-weight:800;margin-inline-end:4px;align-self:center}
.pastyr .newbox,.pastyr .addacc,.pastyr [data-del],.pastyr .ren,
.pastyr .delbox,.pastyr [data-delx],.pastyr .bx .up,.pastyr .bx .down,
.pastyr h3 .up,.pastyr h3 .down{display:none!important}
/* القفل مفعّل: أدوات تعديل أقسام الصناديق تختفي (والحفظ يرفضها أيضاً) */
.elock .newbox,.elock .addacc,.elock [data-del],.elock .ren,.elock .delbox,
.elock .bx .up,.elock .bx .down,.elock h3 .up,.elock h3 .down{display:none!important}
.mnav{max-width:1400px;margin:auto;display:flex;gap:4px;overflow-x:auto;
padding:0 16px 10px;scrollbar-width:none}
.mnav::-webkit-scrollbar{display:none}
.mnavbar{max-width:1400px;margin:-4px auto 0;padding:4px 16px 9px;
touch-action:none;cursor:pointer;-webkit-user-select:none;user-select:none}
.mnavbar[hidden]{display:none}
.mnavbar b{display:block;position:relative;height:5px;border-radius:3px;
background:rgba(255,255,255,.18)}
.mnavbar i{position:absolute;top:-1px;right:0;height:7px;border-radius:4px;
background:#E2BE6A;box-shadow:0 0 0 1px rgba(0,0,0,.08)}
.mnavbar.on i{background:#F5D78E}
.mnav a{display:flex;align-items:center;gap:6px;padding:8px 9px;
border-radius:11px;color:#f3e7cf;text-decoration:none;font-size:14px;
white-space:nowrap;transition:background .15s}
.mnav a:hover{background:rgba(255,255,255,.10)}
.mnav a.on{background:#F5F2EB;color:var(--brown);font-weight:700}
.mmain{max-width:1400px;margin:auto;padding:18px 20px 30px}
.ptitle{display:flex;align-items:center;gap:12px;margin:2px 0 14px;
flex-wrap:wrap}
.ptitle h2{margin:0;font-size:20px;color:var(--brown);display:flex;
align-items:center;gap:9px}
.ptitle .hint{color:var(--muted);font-size:13px}
.ptitle .sp{flex:1 1 auto}
#gkts{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:4px;
 margin-top:4px}
#gkts span{border:1px solid var(--line,#ddd);border-radius:8px;padding:4px 2px;
 text-align:center;font-size:11px;font-weight:400;color:var(--muted)}
#lines .lnote{width:100%;min-width:96px;padding:4px 6px;font-size:13px}
#gkts b{display:block;font-size:13px;font-weight:400}
#gkts .on{border-color:#C9A227}#gkts .on b{font-weight:700;color:var(--ink,#222)}
.kpis{display:grid;grid-template-columns:repeat(auto-fit,minmax(210px,1fr));
gap:12px;margin:0 0 18px}
.kpi{background:var(--card);border:1px solid var(--line);border-radius:16px;
padding:14px 16px;box-shadow:0 1px 2px rgba(60,40,10,.04)}
.kpi .k{font-size:13px;color:var(--muted);display:flex;gap:7px;
align-items:center}
.kpi .v{font-size:23px;font-weight:700;margin-top:6px;color:var(--ink);
font-variant-numeric:tabular-nums;direction:ltr;text-align:right}
.kpi .s{font-size:12.5px;color:var(--muted);margin-top:3px}
.kpi.gold{background:#FFF8E8;border-color:#EBD8A8}
.tiles{display:grid;grid-template-columns:repeat(auto-fill,minmax(230px,1fr));
gap:14px}
.tile{display:flex;flex-direction:column;align-items:center;
justify-content:center;gap:10px;min-height:150px;padding:20px 14px;
background:var(--card);border:1px solid var(--line);border-radius:18px;
text-decoration:none;color:var(--ink);text-align:center;
box-shadow:0 1px 2px rgba(60,40,10,.04);transition:transform .12s,
box-shadow .12s,border-color .12s}
.tile:hover{transform:translateY(-2px);border-color:#dcc58c;
box-shadow:0 8px 22px rgba(70,45,10,.08)}
.tile .ic{color:var(--gold);width:38px;height:38px}
.tile b{font-size:17px;color:var(--brown)}
.tile small{color:var(--muted);font-size:12.5px;line-height:1.55}
.tile.main{background:linear-gradient(180deg,#FFFDF7,#FFF6E2);
border-color:#E9D59F}
.tile .n{font-size:12px;background:#F3ECDD;color:var(--brown);
border-radius:10px;padding:2px 9px}
.sect{font-size:14px;color:var(--muted);margin:22px 4px 10px;font-weight:600}
.panel{background:var(--card);border:1px solid var(--line);border-radius:16px;
padding:14px 16px;margin:0 0 14px;box-shadow:0 1px 2px rgba(60,40,10,.04)}
.panel h3{margin:0 0 10px;font-size:17px;color:var(--brown);display:flex;
align-items:center;gap:8px;flex-wrap:wrap}
.panel h3 .sp{flex:1 1 auto}
.tbl{width:100%;border-collapse:collapse;font-size:14px}
.tbl th{background:#F4EEE2;color:#4a3f33;font-weight:600;padding:9px 8px;
text-align:right;border-bottom:1px solid var(--line);white-space:nowrap}
.tbl td{padding:9px 8px;border-bottom:1px solid #F0EADF;vertical-align:middle}
.tbl tr:nth-child(even) td{background:var(--soft)}
.tbl td.n,.tbl th.n{text-align:left;direction:ltr;
font-variant-numeric:tabular-nums;white-space:nowrap}
.tbl tr.tot td{background:#2f2519;color:#fff;font-weight:700}
.tbl .neg{color:var(--bad)}
.tbl .acts{white-space:nowrap;text-align:left}
.tbl th.bal{background:#EDE2C6;color:#4a3519}
.tbl td.bal,.tbl tr:nth-child(even) td.bal{background:#FAF3E1;color:#3f2f18;
font-weight:600}
.tbl tr:nth-child(even) td.bal{background:#F6EDD6}
.tbl input.lwg{width:96px;padding:5px 8px;border:1px solid #E2D3AE;
border-radius:8px;background:#FFFDF6;font:inherit;font-size:14px;
text-align:left;direction:ltr;color:var(--ink)}
.tbl input.lwg:focus{outline:2px solid #E7CF8E;border-color:#C9A24A;
background:#fff}
.scroll{overflow-x:auto}
.btn{display:inline-flex;align-items:center;gap:6px;padding:8px 14px;
border-radius:10px;border:1px solid var(--brown);background:var(--brown);
color:#fff;text-decoration:none;font-weight:600;font-size:14px;
cursor:pointer;white-space:nowrap;font-family:inherit}
.btn:hover{filter:brightness(1.08)}
.btn.gold{background:var(--gold);border-color:var(--gold)}
.btn.gh{background:#fff;color:var(--brown);border-color:var(--line)}
.btn.sm{padding:5px 10px;font-size:13px;border-radius:9px}
.btn.big{padding:12px 26px;font-size:16px;border-radius:12px}
.btn.red{background:#fff;color:var(--bad);border-color:#efc9c9}
.btn[disabled]{opacity:.55;cursor:wait}
.btn .ic{width:16px;height:16px}
.chips{display:flex;gap:8px;flex-wrap:wrap;margin:0 0 14px}
.chip{display:inline-flex;align-items:center;gap:6px;padding:8px 14px;
border-radius:12px;background:#fff;border:1px solid var(--line);
text-decoration:none;color:var(--ink);font-size:14px}
.chip .ic{width:17px;height:17px;color:var(--gold)}
.chip.on{background:var(--brown);border-color:var(--brown);color:#fff}
.chip.on .ic{color:#f0d78f}
.chip .c{font-size:12px;background:#F3ECDD;color:var(--brown);
border-radius:9px;padding:1px 8px}
.chip.on .c{background:rgba(255,255,255,.18);color:#fff}
.fl{display:flex;gap:10px;flex-wrap:wrap;align-items:flex-end;margin:0 0 14px}
.fl label,.fg label{display:flex;flex-direction:column;gap:5px;
font-size:12.5px;color:var(--muted)}
.mw input,.mw select,.mw textarea{font:inherit;font-size:15px;padding:9px 11px;
border:1px solid #ddd2bf;border-radius:10px;background:#fff;color:var(--ink);
min-width:0}
.mw input:focus,.mw select:focus,.mw textarea:focus{outline:2px solid #e3cb8c;
border-color:#c9a24a}
.mw input.num{direction:ltr;text-align:right;font-variant-numeric:tabular-nums}
.erow{display:flex;gap:14px;align-items:flex-start}
.erow .eflds{flex:1 1 auto;min-width:0}
.eph{flex:0 0 168px;height:168px;border:1px dashed #E2D3AE;border-radius:14px;
background:#FFFDF7;display:flex;align-items:center;justify-content:center;
overflow:hidden;text-align:center}
.eph img{width:100%;height:100%;object-fit:contain;background:#fff;display:block}
.eph a{display:block;width:100%;height:100%}
.eph .none{color:var(--muted);font-size:12.5px;padding:10px;line-height:1.6}
.eph.has{border-style:solid;border-color:#E9D59F}
@media (max-width:640px){.erow{flex-direction:column-reverse}
.eph{flex-basis:auto;width:100%;height:190px}}
.fg input.hot{outline:2px solid #E7CF8E;background:#FFFBEF;
transition:background .3s}
.fg{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));
gap:10px 12px}
.fg .w2{grid-column:span 2}
.note{color:var(--muted);font-size:13px;line-height:1.7}
.msg{border-radius:12px;padding:11px 14px;margin:0 0 14px;font-weight:600}
.msg.ok{background:#E8F3EA;color:var(--ok)}
.msg.bad{background:#FBEAEA;color:var(--bad)}
.msg.info{background:#FFF7E2;color:#6b5020}
.empty{padding:34px;text-align:center;color:var(--muted)}
.ac{position:relative}
.ac .list{position:absolute;inset-inline:0;top:100%;z-index:30;background:#fff;
border:1px solid var(--line);border-radius:12px;margin-top:4px;
box-shadow:0 10px 28px rgba(50,30,5,.14);max-height:300px;overflow:auto;
display:none}
.ac .list div{padding:9px 12px;cursor:pointer;border-bottom:1px solid #f4efe5;
display:flex;gap:8px;align-items:baseline}
.ac .list div:hover,.ac .list div.hi{background:#FFF6E0}
.ac .list small{color:var(--muted);font-size:12px;direction:ltr}
.ac .list .none{color:var(--muted);cursor:default}
.toast{position:fixed;inset-inline:16px;bottom:18px;max-width:560px;
margin:auto;z-index:60;border-radius:14px;padding:14px 18px;font-weight:600;
box-shadow:0 12px 30px rgba(0,0,0,.18);display:none}
.toast.ok{background:#1E6B33;color:#fff}
.toast.bad{background:#A4262C;color:#fff}
.dlg{position:fixed;inset:0;background:rgba(30,20,8,.42);z-index:70;
display:none;align-items:center;justify-content:center;padding:16px}
.dlg .box{background:#fff;border-radius:18px;max-width:520px;width:100%;
padding:20px 22px;box-shadow:0 20px 50px rgba(0,0,0,.25)}
.dlg h4{margin:0 0 10px;font-size:18px;color:var(--brown)}
.dlg pre{white-space:pre-wrap;font-family:inherit;margin:0 0 16px;
line-height:1.8;font-size:14.5px}
.dlg .row{display:flex;gap:10px;justify-content:flex-start}
.mfoot{text-align:center;color:var(--muted);font-size:12px;padding:6px 0 22px}
.mfoot a{color:var(--muted)}
.pill{display:inline-block;font-size:12px;border-radius:9px;padding:2px 9px;
background:#F3ECDD;color:var(--brown)}
.pill.sale{background:#E6F2EA;color:#1E7B45}
.pill.sale_return{background:#F8E5E4;color:#B4232A}
.pill.receipt{background:#E3EFF5;color:#1E6B8F}
.pill.payment{background:#F5EADB;color:#8B5E1E}
.pill.supply{background:#F7EFD9;color:#8a6a1e}
.pill.manual{background:#ECECEC;color:#444}
.pill.fixing{background:#E2F0EF;color:#2F6F6F}
.pill.workshop{background:#F4E6DD;color:#8A4B2A}
.pill.purchase{background:#ECE6F5;color:#6B4FA0}
.pill.purchase_return{background:#F6E4EF;color:#9A3F78}
.pill.cash_purchase{background:#E8EBEF;color:#46505E}
.pill.cash_purchase_return{background:#F0E6EA;color:#7A4A5E}
@media (max-width:640px){.mmain{padding:12px}.kpi .v{font-size:19px}
.kpis{grid-template-columns:repeat(2,minmax(0,1fr));gap:8px}
.kpi{padding:10px 12px}.tiles{grid-template-columns:repeat(2,minmax(0,1fr));
gap:10px}.tile{padding:14px 8px}.tile small{font-size:11.5px}
.tile{min-height:120px}.fg .w2{grid-column:span 1}
.tbl{font-size:13px}.tbl td,.tbl th{padding:7px 5px}}
"""

_BASE_JS = r"""
(function(){
 window.MW={base:document.documentElement.getAttribute('data-base'),
  csrf:document.documentElement.getAttribute('data-csrf')};
 MW.esc=function(s){return String(s==null?'':s).replace(/[&<>"']/g,
  function(c){return {'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',
  "'":'&#39;'}[c];});};
 MW.fmt=function(x){x=+x||0;return x.toLocaleString('en-US',
  {minimumFractionDigits:2,maximumFractionDigits:2});};
 MW.dig=function(v){return String(v||'').replace(/[٠-٩۰-۹]/g,function(d){
  var c=d.charCodeAt(0);return c-(c>1770?1776:1632);});};
 MW.num=function(el){var v=MW.dig(el.value).replace(/[,،٬\s]/g,'').replace('٫','.');
  var n=parseFloat(v);return isNaN(n)?0:n;};
 MW.toast=function(t,ok){var b=document.getElementById('toast');if(!b)return;
  b.className='toast '+(ok?'ok':'bad');b.textContent=t;b.style.display='block';
  clearTimeout(MW._tt);MW._tt=setTimeout(function(){b.style.display='none';},
  ok?4200:7000);};
 MW.get=function(path,q){var u=MW.base+path+(q?('?'+Object.keys(q).map(
  function(k){return k+'='+encodeURIComponent(q[k]);}).join('&')):'');
  return fetch(u,{credentials:'same-origin',cache:'no-store'}).then(
  function(r){return r.json();});};
 // 5.12.54: «العودة إلى سنة البرنامج» = الصفحة نفسها بلا تاريخيها
 [].forEach.call(document.querySelectorAll('[data-yrback]'),function(a){
  try{var u=new URL(location.href);['from','to','per'].forEach(function(k){
   u.searchParams.delete(k);});a.href=u.pathname+u.search;}catch(_){}});
 MW.post=function(path,data){data=data||{};data.csrf=MW.csrf;
  var yr=document.documentElement.getAttribute('data-yr');if(yr)data.yr=yr;
  var dbt=document.documentElement.getAttribute('data-db');if(dbt)data.db=dbt;
  return fetch(MW.base+path,{method:'POST',credentials:'same-origin',
  headers:{'Content-Type':'application/json'},body:JSON.stringify(data)})
  .then(function(r){return r.json().catch(function(){return {ok:false,
  error:'تعذّر قراءة الرد ('+r.status+')'};});})
  .catch(function(){return {ok:false,error:'تعذّر الاتصال بالجهاز الرئيسي — '+
  'تحقّق من الإنترنت ثم أعد المحاولة'};});};
 MW.confirm=function(title,text){return new Promise(function(res){
  var d=document.getElementById('dlg');d.querySelector('h4').textContent=title;
  d.querySelector('pre').textContent=text;d.style.display='flex';
  var y=d.querySelector('.yes'),n=d.querySelector('.no');
  function done(v){d.style.display='none';y.onclick=n.onclick=null;res(v);}
  y.onclick=function(){done(true);};n.onclick=function(){done(false);};});};
 // حقل اقتراحٍ من أول حرف: data-ac="مسار" ← قائمةٌ تحته، والاختيار
 // يملأ الحقل المخفي data-for
 MW.ac=function(inp,path,onpick,extra){
  var wrap=inp.parentNode,list=document.createElement('div');list.className='list';
  wrap.appendChild(list);var t=null,hi=-1,items=[];
  function hide(){list.style.display='none';hi=-1;}
  function show(rows){items=rows||[];if(!items.length){list.innerHTML=
   '<div class="none">لا أسماء مطابقة</div>';list.style.display='block';
   return;}list.innerHTML=items.map(function(r,i){return '<div data-i="'+i+
   '">'+MW.esc(r.label)+(r.sub?' <small>'+MW.esc(r.sub)+'</small>':'')+
   '</div>';}).join('');list.style.display='block';}
  function pick(i){var r=items[i];if(!r)return;inp.value=r.label;hide();
   if(onpick)onpick(r);}
  list.addEventListener('mousedown',function(e){var d=e.target.closest('[data-i]');
   if(d){e.preventDefault();pick(+d.getAttribute('data-i'));}});
  inp.addEventListener('input',function(){if(onpick)onpick(null,true);
   var v=inp.value.trim();clearTimeout(t);if(!v){hide();return;}
   t=setTimeout(function(){var q={q:v};if(extra)Object.assign(q,extra());
   MW.get(path,q).then(show).catch(hide);},120);});
  inp.addEventListener('keydown',function(e){var ds=list.querySelectorAll('[data-i]');
   if(list.style.display!=='block'||!ds.length)return;
   if(e.key==='ArrowDown'||e.key==='ArrowUp'){e.preventDefault();
    hi=(hi+(e.key==='ArrowDown'?1:-1)+ds.length)%ds.length;
    ds.forEach(function(d,i){d.classList.toggle('hi',i===hi);});}
   else if(e.key==='Enter'){e.preventDefault();pick(hi<0?0:hi);}
   else if(e.key==='Escape'){hide();}});
  inp.addEventListener('blur',function(){setTimeout(hide,150);});};
})();
"""


def _real_day():
    """يوم الصفحة إن كان يوم التقويم نفسه — وإلا "": صفحةُ سنةٍ لم يأتِ يومها
    (أو مضى) لا يبدّل الجوالُ تاريخَها إلى يومه."""
    t = _today()
    return t.isoformat() if t == _real_today() else ""


def frame(base, active, title, inner, csrf="", css="", js="", sub="",
          live=""):
    """صفحةٌ كاملة بالرأس وشريط التنقل — كل صفحات الهيكل الجديد."""
    from datetime import datetime
    co = _mw()._company().strip()
    now = datetime.now().strftime("%Y-%m-%d %H:%M")
    _has_pin, _locked_now = _edit_lock_state()
    _yv = _year_view()
    _ys = _years_list()
    _yr_pill = ""
    if _ys:
        _y_now = (_yv or {}).get("year") or year_now()
        _yr_pill = (f'<span class="yrpill{" old" if _yv else ""}" title="كل'
                    f' سنةٍ مستقلة بحساباتها">📅 سنة {_y_now}</span>')

    def _lock_btn():
        """زرّ قفل التعديل والحذف بجانب «مباشر» (5.7.6)."""
        if not csrf:
            return ""
        if _locked_now:
            return ('<button type="button" id="elockb" class="elockb on" '
                    'data-locked="1" data-pin="1" title="التعديل والحذف '
                    'مقفلان في الرابط — اضغط لفتحهما بالرمز">🔒 التعديل '
                    'والحذف مقفل</button>')
        return (f'<button type="button" id="elockb" class="elockb" '
                f'data-locked="0" data-pin="{"1" if _has_pin else "0"}" '
                f'title="اضغط لقفل التعديل والحذف في الرابط كله بالرمز">'
                f'🔓 قفل التعديل والحذف</button>')
    return f"""<!DOCTYPE html>
<html dir="rtl" lang="ar" data-base="{_e(base)}" data-csrf="{_e(csrf)}" data-ver="{_e(_mw().page_version())}" data-app="{_e(_mw()._version())}" data-today="{_e(_real_day())}"{(' data-yr="' + _e(str(_yv["year"])) + '"') if _yv else ""} data-db="{_e(_db_tag())}"><head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="robots" content="noindex,nofollow">{_mw()._install_head(base)}
<title>{_e(title)}{(" — " + _e(co)) if co else ""}</title>
<style>{MCSS}{LIVE_CSS}{css}</style></head><body class="mw{" elock" if _locked_now else ""}{" pastyr" if _yv else ""}" data-live="{live or _live_mode(active)}">
<header class="mhead"><div class="in"><div><h1>{_e(co or "رابط المدير")}</h1>
<div class="sub">{_e(sub or "مباشرةً من الجهاز الرئيسي")}</div></div>
<span class="sp"></span>{_yr_pill}<span class="live">● مباشر · {now} · الأوزان
 {_e(_unit())}</span>{_lock_btn()}{('<a class="elockb" href="' + _e(base + "/sec")
 + '" title="الرموز والأقفال">🔐 الرموز</a>')
 if csrf else ""}</div>{nav_html(base, active)}</header>
<main class="mmain">{_year_banner(base)}{inner}</main>
<div class="mfoot"><a href="{_e(base)}">الرئيسية</a> · إصدار
 {_e(_mw()._version())} · <a href="{_e(base)}/logout">خروج</a></div>
<div id="toast" class="toast"></div>
<div id="dlg" class="dlg"><div class="box"><h4></h4><pre></pre>
<div class="row"><button class="btn yes">✔ تأكيد</button>
<button class="btn gh no">إلغاء</button></div></div></div>
<div id="lkdlg" class="dlg"><div class="box"><h4></h4><p class="note"></p>
<input id="lkpin" type="password" inputmode="numeric" maxlength="12"
 autocomplete="off" placeholder="رمز القفل">
<div id="lkerr" class="msg bad" style="display:none"></div>
<div class="row"><button class="btn yes">✔ تأكيد</button>
<button class="btn gh no">إلغاء</button></div></div></div>
<script>{_BASE_JS}{_LOCK_JS}{js}{LIVE_JS}</script></body></html>"""


# صفحاتٌ لا تُعاد وحدها أبداً (رموزٌ وأقفال · نسخةٌ تُحمَّل)
NO_LIVE = ("sec", "tax", "sale", "purchase", "backup")
# 5.12.122: ونماذج التسجيل تتجدّد (أرصدتها وقوائمها) ما لم يلمسها المستخدم —
# فلا يضيع شيءٌ مما يكتبه. وسجلّ الفواتير الضريبية قائمةٌ لا نموذج: يتجدّد ككل
# لوحة (كان يبقى كما فُتح)
FORMS = ("ops", "taxs", "taxp")


def _live_mode(active):
    return "0" if active in NO_LIVE else "2" if active in FORMS else "1"


LIVE_CSS = ""

# الصفحة نفسها: تسجّل عامل الخدمة، وتسأل جهاز المصنع (سؤالاً معلّقاً) «هل تغيّر
# شيء؟» فتتحدّث وحدها حين يسكن المستخدم (لا تقطع قراءته ولا كتابته)،
# وتحدّث في الخلفية ما حُفظ على الجوال ليبقى آخرَ ما يكون إن انطفأ الجهاز
# 5.12.122: المتصفح يفتح ستّ وصلاتٍ لا أكثر مع الجهاز الواحد — وكل صفحةٍ مفتوحة
# (لوحة · فاتورة في تبويبٍ آخر) كانت تُبقي واحدةً معلّقة تنتظر الجديد: فمع سبع
# صفحاتٍ يقف الرابط كله، وتبقى إحداها قديمة. الآن **واحدةٌ تنتظر وتُخبر الباقي**
BUS_JS = r"""
function mwBus(base){var id=Math.random().toString(36).slice(2),ch=null,L={id:'',t:0,h:false},B={on:null,go:null};
 try{ch=new BroadcastChannel('mw'+base);}catch(_){}
 B.say=function(k,j){try{if(ch)ch.postMessage({k:k,id:id,h:document.hidden,j:j});}catch(_){}};
 // هل تنتظر صفحةٌ أخرى عنّا الآن؟ (والظاهرة لا تعتمد على مخفيّة — قد يجمّدها الجوال)
 B.busy=function(){return !!L.t&&Date.now()-L.t<45000&&(!L.h||document.hidden);};
 if(ch)ch.onmessage=function(e){var d=e.data||{};
  if(d.k==='p')L={id:d.id,t:Date.now(),h:d.h};
  else if(d.k==='v'){if(B.on)B.on(d.j);}
  else if(d.k==='bye'&&d.id===L.id){L.t=0;setTimeout(function(){if(B.go&&!B.busy())B.go();},Math.random()*600);}};
 function bye(){B.say('bye');}
 window.addEventListener('pagehide',bye);
 document.addEventListener('visibilitychange',function(){if(document.hidden)bye();});
 return B;}
"""

LIVE_JS = BUS_JS + r"""
(function(){var de=document.documentElement,base=de.getAttribute('data-base');
 if(!base||window.__mcv)return;      // __mcv: نسخةٌ سحابية على موقع الفتح — لا جهاز تسأله
 // 5.12.2: إصدار البرنامج الذي بُنيت به الصفحة — إن تحدّث الجهاز يُثبَّت الجديد
 // على الجوال فوراً (عامله وصفحاته) وتتجدّد الصفحة وحدها
 var app=de.getAttribute('data-app')||'',appDone='';
 // 5.12.4: صفحة تسجيلٍ من نسخة الجوال حُفظت في يومٍ سابق (والجهاز مطفأ): تاريخها
 // الافتراضي اليوم على الجوال — لا يوم حفظها (فلا تُرحَّل العملية بتاريخٍ قديم)
 (function(){var t0=de.getAttribute('data-today');
  if(!t0||!(document.getElementById('mwoff')||document.getElementById('mwslow')))return;
  var d=new Date(),z=function(n){return (n<10?'0':'')+n;},
   t=d.getFullYear()+'-'+z(d.getMonth()+1)+'-'+z(d.getDate());if(t<=t0)return;
  [].forEach.call(document.querySelectorAll('input[type=date]'),function(i){if(i.value===t0)i.value=t;});})();
 function newApp(a){if(appDone===a)return;appDone=a;
  var go=function(){pend=true;tryReload();};
  try{navigator.serviceWorker.getRegistration(base).then(function(r){return r&&r.update();})
   .then(go,go);}catch(_){go();}}
 var ok=('serviceWorker' in navigator)&&window.isSecureContext&&!!window.caches;
 if(ok){try{navigator.serviceWorker.register(base+'/sw.js',{scope:base}).catch(function(){});}catch(_){}
  // 5.11.12: النسخة على الجوال لا يمسحها المتصفح حين تضيق مساحته، ويحدّثها
  // في الخلفية والرابط مغلق (حيث يسمح المتصفح: الرابط المثبّت على أندرويد)
  try{if(navigator.storage&&navigator.storage.persist&&!/Firefox\//.test(navigator.userAgent))
   navigator.storage.persisted().then(function(p){if(!p)return navigator.storage.persist();}).catch(function(){});}catch(_){}
  try{navigator.serviceWorker.ready.then(function(g){if(!g.periodicSync||!navigator.permissions)return;
   return navigator.permissions.query({name:'periodic-background-sync'}).then(function(st){
    if(st.state==='granted')return g.periodicSync.register('mw-pages',{minInterval:15*60*1000});});}).catch(function(){});}catch(_){}}
 var ver=de.getAttribute('data-ver')||'',lm=document.body.getAttribute('data-live'),live=lm!=='0',form=lm==='2';
 // 5.12.122: بصمة ما تعرضه الصفحة — تسأل بها الجهاز فلا تُعيد نفسها إلا لجديدٍ فيها هي
 var H=de.getAttribute('data-h')||'',chkp=!!document.getElementById('mwchk');
 var off=!!document.getElementById('mwoff'),last=Date.now(),key='mw_y:'+location.pathname+location.search;
 if(!off){try{sessionStorage.removeItem('mw_wait_n');}catch(_){}}   // 5.11.22: وصلت صفحةٌ حقيقية
 // 5.11.10: صفحةٌ عُرضت من الجوال لبطء الاتصال — تتحدّث فور ردّ الجهاز
 var slowp=!!document.getElementById('mwslow');
 ['scroll','touchstart','keydown','mousedown','wheel','input'].forEach(function(ev){
  window.addEventListener(ev,function(){last=Date.now();},{passive:true,capture:true});});
 // 5.12.122: «كُتب فيه» = المستخدم كتب أو اختار بيده — لا تمريرٌ ولا ما تضبطه الصفحة
 var tch=false;['input','change','click'].forEach(function(ev){window.addEventListener(ev,function(e){
  if(e.isTrusted&&e.target&&e.target.closest&&e.target.closest('input,select,textarea,button,form,.dlg,[data-pick]'))tch=true;},{passive:true,capture:true});});
 try{var y=sessionStorage.getItem(key);if(y!==null){sessionStorage.removeItem(key);
  setTimeout(function(){loadF();if(!document.getElementById('stmtbox'))window.scrollTo(0,+y);},0);}}catch(_){}
 function fields(){return [].slice.call(document.querySelectorAll('input,textarea,select'));}
 function dirty(el){if(el.type==='hidden'||el.disabled)return false;
  if(el.type==='checkbox'||el.type==='radio')return el.checked!==el.defaultChecked;
  if(el.tagName==='SELECT'){return [].some.call(el.options,function(o){return o.selected!==o.defaultSelected;})&&el.selectedIndex>0;}
  return el.value!==el.defaultValue;}
 // 5.12.122: بحثٌ أو فرزٌ في الصفحة لا يوقف تجدّدها — كان الكشف المفروز يبقى
 // قديماً ما دام مفروزاً: يُعاد كما كتبه بعد التجدّد
 var FLT='#q,#mq,#mpq,#mop,#lgq,#lgd,#lgs';
 function kept(el){return el.matches(FLT)||el.matches('[data-auto]')||!!(el.form&&el.name&&el.form.method==='get'&&!/checkbox|radio/.test(el.type));}
 function typing(){var a=document.activeElement;
  if(a&&/^(INPUT|TEXTAREA)$/.test(a.tagName)&&Date.now()-last<15000&&dirty(a))return true;
  return fields().some(function(el){return dirty(el)&&!kept(el);});}
 function kid(el){return el.id?'#'+el.id:'f'+[].indexOf.call(document.forms,el.form)+':'+el.name;}
 function saveF(){try{var o={};fields().forEach(function(el){if(dirty(el)&&kept(el)&&!el.matches('[data-auto]'))o[kid(el)]=el.value;});
  var d=[];[].forEach.call(document.querySelectorAll('details[open]'),function(x){d.push(dk(x));});
  sessionStorage.setItem(key+'#f',JSON.stringify({f:o,d:d}));}catch(_){}}
 function dk(x){var c=x.closest('[data-m],[id]');return (c?(c.getAttribute('data-m')||c.id):'')+'|'+[].indexOf.call((c||document).querySelectorAll('details'),x);}
 function loadF(){try{var s=sessionStorage.getItem(key+'#f');if(!s)return;sessionStorage.removeItem(key+'#f');s=JSON.parse(s);
  [].forEach.call(document.querySelectorAll('details'),function(x){if(s.d.indexOf(dk(x))>=0)x.open=true;});
  fields().forEach(function(el){var v=s.f[kid(el)];if(v===undefined||el.value===v)return;el.value=v;
   if(el.matches(FLT))el.dispatchEvent(new Event(el.tagName==='SELECT'?'change':'input',{bubbles:true}));});}catch(_){}}
 function dlg(){return !!document.querySelector('.dlg.show,.dlg.on,.dlg.open,dialog[open]');}
 function reload(){saveF();try{sessionStorage.setItem(key,String(window.scrollY));}catch(_){}location.reload();}
 function sw(m){try{var c=ok&&navigator.serviceWorker.controller;if(c)c.postMessage(m);}catch(_){}}
 // 5.11.13: الرابط المثبّت على الشاشة: المستندات تُفتح داخله (لا في متصفحٍ
 // آخر بلا النسخة المحفوظة)
 if((window.matchMedia&&matchMedia('(display-mode: standalone)').matches)||navigator.standalone){
  document.addEventListener('click',function(e){var a=e.target&&e.target.closest&&e.target.closest('a[target]');
   if(!a)return;var h=a.getAttribute('href')||'';if(h.indexOf(base)===0||h.indexOf(location.origin+base)===0)a.removeAttribute('target');},true);}
 // 5.11.13: نسبة الحفظ على الجوال بجوار «● مباشر» أثناء الحفظ فقط
 var lv=document.querySelector('.live'),lv0=lv?lv.textContent:'';
 // 5.12.5: نسبة الحفظ من كل ما يُحفظ (ومعها ما حُفظ من قبل). وإن توقّف العامل
 // في منتصفه (يُغلقه المتصفح أحياناً) — يُستأنف وحده من حيث وقف، ولا تبقى
 // النسبة معلّقةً على الشاشة
 var pAt=0,pKick=0;
 function prog(d){if(!lv||off)return;if(d.end||!d.total){pAt=0;pKick=0;lv.textContent=lv0;
   if(d.end){try{localStorage.setItem('mw_synced',String(Date.now()));}catch(_){}}return;}
  pAt=Date.now();
  var p=Math.min(99,Math.floor(d.done*100/d.total));lv.textContent=lv0.replace('● مباشر','● مباشر · يحفظ... '+p+'%');}
 setInterval(function(){if(!pAt||off||document.hidden)return;if(Date.now()-pAt<20000)return;
  if(pKick>=3){pAt=0;pKick=0;if(lv)lv.textContent=lv0;return;}   // يُكمل في الجولة التالية
  pKick++;pAt=Date.now();sw('mw-bg');},5000);
 // 5.11.8: ما سُجّل على الجوال والجهاز مطفأ — شريطٌ صغير لا يظهر إلا إن
 // بقي شيءٌ لم يُرسل، ويُرسل وحده حين يعود الجهاز
 function outbox(){return new Promise(function(ok){if(!window.indexedDB){ok([]);return;}
  var q=indexedDB.open('mw-out',1);q.onupgradeneeded=function(){var d=q.result;
   if(!d.objectStoreNames.contains('q'))d.createObjectStore('q',{keyPath:'k'});};
  q.onerror=function(){ok([]);};q.onsuccess=function(){try{var t=q.result.transaction('q','readonly'),
   g=t.objectStore('q').getAll();g.onsuccess=function(){ok(g.result||[]);};g.onerror=function(){ok([]);};}catch(_){ok([]);}};});}
 function drop(k){var q=indexedDB.open('mw-out',1);q.onsuccess=function(){var t=q.result.transaction('q','readwrite');
  t.objectStore('q')['delete'](k);t.oncomplete=bar;};}
 // 5.12.94: عمليةٌ رفضها الجهاز لا تضيع — «أعد الإرسال» بعد زوال السبب
 // (برمز الصفحة الجديد وبالرقم الفريد نفسه، فلا تُسجَّل مرتين)
 function again(k){var q=indexedDB.open('mw-out',1);q.onsuccess=function(){
  var t=q.result.transaction('q','readwrite'),s=t.objectStore('q'),g=s.get(k);
  g.onsuccess=function(){var x=g.result;if(!x)return;try{var j=JSON.parse(x.b);
    j.csrf=de.getAttribute('data-csrf')||j.csrf;x.b=JSON.stringify(j);}catch(_){}
   x.st='wait';x.e='';s.put(x);};
  t.oncomplete=function(){bar();kick();};};}
 function bar(){outbox().then(function(L){var b=document.getElementById('mwq');
  var w=L.filter(function(x){return x.st==='wait';}),bad=L.filter(function(x){return x.st==='bad';});
  if(!w.length&&!bad.length){if(b)b.remove();return;}
  if(!b){b=document.createElement('div');b.id='mwq';b.style.cssText='position:fixed;left:8px;right:8px;bottom:8px;z-index:99;'+
   'background:#2b2723;color:#fff;border-radius:12px;padding:9px 12px;font:13px/1.6 system-ui,Tahoma,sans-serif;'+
   'box-shadow:0 4px 14px rgba(0,0,0,.25);direction:rtl';document.body.appendChild(b);}
  var h='';if(w.length)h+='<div>⏳ '+w.length+' عملية محفوظة على الجوال — تُسجَّل وحدها حين يعود الجهاز الرئيسي'+
   (w[0].e?' · '+esc(w[0].e):'')+'</div>';
  bad.forEach(function(x){h+='<div style="color:#ffd7d2">⚠ لم تُسجَّل «'+esc(x.lb)+'»: '+esc(x.e||'')+
   ' <button data-r="'+esc(x.k)+'" style="margin-inline-start:6px;border:0;border-radius:7px;padding:2px 8px">أعد الإرسال</button>'+
   ' <button data-k="'+esc(x.k)+'" style="margin-inline-start:6px;border:0;border-radius:7px;padding:2px 8px">إزالة</button></div>';});
  b.innerHTML=h;[].forEach.call(b.querySelectorAll('button[data-k]'),function(x){
   x.onclick=function(){drop(x.getAttribute('data-k'));};});
  [].forEach.call(b.querySelectorAll('button[data-r]'),function(x){
   x.onclick=function(){again(x.getAttribute('data-r'));};});});}
 function esc(t){return String(t).replace(/[&<>"]/g,function(c){return {'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c];});}
 function kick(){try{var c=navigator.serviceWorker&&navigator.serviceWorker.controller;if(c)c.postMessage('mw-flush');}catch(_){}}
 if(ok){navigator.serviceWorker.addEventListener('message',function(e){var d=e.data||{};
  if(d.mw==='sync'){prog(d);return;}
  // 5.12.135: وصلت من السحابة نسخةٌ أحدث مما يُعرض والجهاز مطفأ
  if(d.mw==='cloud'){if(off&&live)pend=true;return;}
  // 5.11.22: تحديثٌ للبرنامج — 5.12.4: إلا إن كانت الصفحة بالإصدار الجديد أصلاً
  // (تجدّدت له) فلا تُعاد ثانيةً فتقطع ما ضغطه المستخدم
  if(d.mw==='sw-new'){if(live&&!(d.v&&d.v===app)){pend=true;}return;}
  if(d.mw!=='out')return;bar();
  if(d.flushed&&live&&!form&&!typing()&&!dlg())setTimeout(reload,1500);});
  // 5.11.22: عاملٌ جديد تسلّم الصفحة (بعد تحديث البرنامج أو إعادة التثبيت) — يُكمل
  // الإرسال والحفظ فوراً بلا انتظار
  navigator.serviceWorker.addEventListener('controllerchange',function(){
   setTimeout(function(){kick();if(!off)sw({t:'bg',v:cur});},300);});}
 setTimeout(bar,600);
 // 5.11.13: «حدث جديد؟» — سؤالٌ يبقى معلّقاً عند الجهاز الرئيسي حتى يتغيّر شيء
 // فيصل الجديد خلال ثانية: تُحدَّث النسخة على الجوال، وتتحدّث الصفحة المفتوحة
 // وحدها بعد 3 ثوانٍ من آخر لمسة — ولا تُعاد صفحةٌ فيها ما كتبه بيده
 var cur=ver,fails=0,gen=0,pend=false;
 function tryReload(){if(!pend||document.hidden)return;if(form?tch||dlg():(typing()||dlg()))return;
  if(Date.now()-last<(((slowp||chkp)&&last===t0)?0:3000))return;pend=false;reload();}
 // 5.12.122: «أأنا كما أنا؟» — يردّ الجهاز «نعم» بلا نصّ، أو بالصفحة الجديدة
 // فتُحفظ وتُفتح في لحظتها. فلا تومض صفحةٌ لحركةٍ لا تخصّها، ولا يبقى فيها قديم
 var ck=false,ckAt=0;
 function stamp(T){if(!T)return;var m=/(● مباشر|مباشرةً من الجهاز الرئيسي) · \d{4}-\d\d-\d\d \d\d:\d\d/;
  if(lv){lv0=lv0.replace(m,'$1 · '+T);if(!pAt)lv.textContent=lv0;}
  var s=document.querySelector('header .sub');if(s&&!s.children.length&&m.test(s.textContent))s.textContent=s.textContent.replace(m,'$1 · '+T);}
 function check(first){if(ck||off||!live||document.hidden||(form&&tch))return;
  if(!H){pend=true;tryReload();return;}
  ck=true;ckAt=Date.now();var v=cur;
  fetch(location.href.split('#')[0],{cache:'no-store',credentials:'same-origin',headers:{'X-MW-Save':'1','X-MW-H':H,'Accept':'text/html'}})
  .then(function(r){ck=false;if(r.headers.get('X-MW')!=='1'||r.headers.get('X-MW-From')==='phone'||r.status>=500)return;
   if(r.headers.get('X-MW-Same')==='1'){ver=r.headers.get('X-MW-V')||v;chkp=slowp=false;stamp(r.headers.get('X-MW-T'));return;}
   pend=true;tryReload();},function(){ck=false;});}
 var t0=last;setInterval(function(){tryReload();
  if(!pend&&live&&cur!==ver&&Date.now()-ckAt>2000)check();},1000);
 if(chkp&&!off)check();
 function got(v){if(!v)return;cur=v;sw({t:'bg',v:v});if(live&&v!==ver&&!pend)check();}
 // الجهاز لا يردّ: «● مباشر» يصير «● آخر تحديث» فوراً، وتعود الصفحة حيّةً وحدها حين يعود
 function goOff(){if(off)return;off=true;pend=false;sw({t:'down'});
  try{var i=document.createElement('i');i.id='mwoff';i.hidden=true;document.body.insertBefore(i,document.body.firstChild);}catch(_){}
  if(lv){lv0=lv0.replace('● مباشر','● آخر تحديث');lv.textContent=lv0;}}
 // مغادرة الصفحة تقطع سؤالها المعلّق — ليس انقطاعاً عن الجهاز
 var leaving=false;window.addEventListener('pagehide',function(){leaving=true;});
 window.addEventListener('beforeunload',function(){leaving=true;});
 // 5.12.31: والرابط مخفيّ (اللابتوب: نافذةٌ مصغّرة أو تبويبٌ آخر) يبقى يسأل —
 // بمهلةٍ أطول — فتُحفظ كل حركةٍ لحظتها ولو لم يكن الرابط أمامه، والصفحة نفسها
 // تتجدّد حين يعود إليها. (الجوال يجمّد المتصفح المخفيّ وحده — لا كلفة عليه)
 var bus=mwBus(base),asked=0;
 function loop(g){if(g!==gen)return;var hid=document.hidden;leaving=false;var to=false,led=bus.busy();
  // صفحةٌ أخرى مفتوحة تنتظر الجديد وتُخبرنا: نسأل مرةً عن حالنا ثم نكتفي بها
  if(led&&asked===g){setTimeout(function(){loop(g);},4000);return;}
  asked=g;if(!led)bus.say('p');
  var ac=window.AbortController?new AbortController():null,tm=setTimeout(function(){to=true;if(ac)ac.abort();},40000);
  var ts=Date.now(),w=cur;
  fetch(base+'/ver'+(led?'':'?w='+encodeURIComponent(cur)),{cache:'no-store',credentials:'same-origin',signal:ac?ac.signal:undefined})
  .then(function(r){var ct=r.headers.get('Content-Type')||'';
   // الجهاز يطلب رمز الدخول، أو أُوقف الرابط/تغيّر: تُفتح الصفحة منه لا من الجوال
   if(r.headers.get('X-MW')==='1'&&(r.headers.get('X-MW-Gone')==='1'||ct.indexOf('text/html')===0)){sw({t:'auth'});throw 'auth';}
   if(!r.ok||r.headers.get('X-MW')!=='1')throw 0;return r.json();}).then(function(j){
   clearTimeout(tm);if(!led)bus.say('v',j);if(g!==gen)return;kick();
   if(take(j))return;var quick=j.v===w&&Date.now()-ts<2000;
   if(quick)setTimeout(function(){loop(g);},hid?30000:4000);else if(hid)loop(g);
   else setTimeout(function(){loop(g);},150);
  }).catch(function(x){clearTimeout(tm);if(g!==gen||leaving)return;
   if(x&&x.name==='AbortError'&&!to)return;
   if(x==='auth'){reload();return;}
   if(!led)bus.say('bye');
   fails++;goOff();setTimeout(function(){loop(g);},hid?30000:Math.min(5000,800*fails));});}
 bus.on=function(j){take(j);};bus.go=function(){if(!off&&!fails)wake();};
 // ما وصل من الجهاز (سؤالنا أو سؤال صفحةٍ أخرى): true = الصفحة تُعاد الآن
 function take(j){fails=0;
   if(j.a&&app&&j.a!==app)newApp(j.a);      // 5.12.2: البرنامج تحدّث على الجهاز
   // نموذجٌ يُكتب فيه والجهاز عاد: يبقى كما هو (ولا يضيع ما كُتب) ويصير مباشراً
   if(off&&form&&tch){off=false;sw({t:'v',v:j.v});var oi=document.getElementById('mwoff');if(oi)oi.remove();
    if(lv){lv0=lv0.replace('● آخر تحديث','● مباشر');lv.textContent=lv0;}}
   if(off){sw({t:'v',v:j.v});location.reload();return true;}
   // ردٌّ سريعٌ بلا جديد (الجهاز مشغولٌ بمنتظرين كثيرين): مهلةٌ قبل السؤال التالي
   // 5.12.32: والرابط مخفيّ (الشاشة مطفأة · نافذةٌ مصغّرة) يُعاد السؤال المعلّق فوراً
   // بلا مؤقّت — المتصفح يؤخّر المؤقّتات في الخلفية حتى دقيقة، ولا يؤخّر ما يأتي من
   // الشبكة. فتصل الحركة خلال ثوانٍ لا نصف دقيقة. والردّ السريع بلا جديد (الجهاز
   // مشغول) أو الخطأ: مهلةٌ قبل السؤال التالي
   got(j.v);return false;}
 function wake(){gen++;loop(gen);}
 document.addEventListener('visibilitychange',function(){if(!document.hidden)wake();});
 window.addEventListener('online',function(){setTimeout(wake,500);});
 window.addEventListener('pageshow',function(e){if(e.persisted)wake();});
 // كل دقيقتين: تذكير العامل بإكمال الحفظ (لا يعيد ما هو محدَّث)
 // (5.12.122: كل عشر ثوانٍ — سؤالٌ داخل الجوال وحده، لا يصل الجهاز إلا لحاجة)
 setInterval(function(){if(!off)sw({t:'bg',v:cur});},10000);
 setInterval(function(){if(off&&!document.hidden)sw({t:'cloud'});},60000);
 wake();setTimeout(function(){kick();if(!off)sw({t:'bg',v:ver});},300);
 // 5.12.30: يتفعّل وحده بمجرد فتح الرابط (جوالٌ أو كمبيوتر) — بلا سؤالٍ ولا
 // إشعارٍ أبداً: كلما أُغلق الرابط أو انطفأت الشاشة يطلب من المتصفح إكمال الحفظ
 // في الخلفية (مزامنة الخلفية: صامتة لا تحتاج إذناً)، ويعيد المتصفح المحاولة وحده
 // حتى يعود الإنترنت. واشتراك الطرقات القديم (5.12.28–29) يُلغى بصمت
 (function(){if(!ok)return;
  try{navigator.serviceWorker.ready.then(function(g){if(!g.pushManager)return;
   return g.pushManager.getSubscription().then(function(x){if(!x)return;var e=x.endpoint;
    return x.unsubscribe().then(function(){return fetch(base+'/push/unsub',{method:'POST',credentials:'same-origin',
     headers:{'Content-Type':'application/json'},body:JSON.stringify({endpoint:e})});});});}).catch(function(){});}catch(_){}
  try{['mw_push_id','mw_push_n','mw_push_ask','mw_push_later'].forEach(function(k){localStorage.removeItem(k);});}catch(_){}
  // الحفظ نفسه يجري داخل «مزامنة الخلفية» لا داخل الصفحة: يُطلب مع فتح الرابط
  // (فيستمرّ ولو أُغلق الرابط في منتصفه — والمتصفح يعيده وحده إن انقطع)، ومع كل
  // جديدٍ من الجهاز، وحين تنطفئ الشاشة. (طلبه لحظة الإغلاق وحده لا يكفي: الصفحة
  // تُغلق قبل أن يصل الطلب)
  var lastL=0;
  function later(){var n=Date.now();if(n-lastL<4000)return;lastL=n;
   try{navigator.serviceWorker.ready.then(function(g){if(g.sync)return g.sync.register('mw-pages');})
   .catch(function(){});}catch(_){}}
  if(!off)setTimeout(later,1200);
  document.addEventListener('visibilitychange',function(){if(document.hidden)later();});
  window.addEventListener('pagehide',later);
  if(ok)navigator.serviceWorker.addEventListener('message',function(e){var d=e.data||{};
   if(d.mw==='sync'&&!d.end&&d.total&&!off)later();});
 })();
})();
// 5.11.14: صفٌّ أخير بالإجمالي في كل كشفٍ وصندوقٍ وجدول — كالبرنامج المكتبي:
// مجموع كل عمودٍ رقمي (للصفوف الظاهرة وحدها، فيتبع الفترة والفرز)، والرصيد
// الجاري آخرُ رصيدٍ ظاهر. الجداول التي فيها صف إجماليٍّ من الجهاز تبقى كما هي
(function(){
 function num(t){t=String(t||'').replace(/[٠-٩]/g,function(d){return '٠١٢٣٤٥٦٧٨٩'.indexOf(d);})
  .replace(/[٬,\s]/g,'').replace(/٫/g,'.').replace(/−/g,'-');
  var m=t.match(/^\(?([-+]?\d*\.?\d+)\)?[^\d]*$/);if(!m)return null;var v=parseFloat(m[1]);
  if(/^\(.*\)/.test(t))v=-Math.abs(v);return isNaN(v)?null:v;}
 function build(tb){var rows=[].slice.call(tb.rows),head=rows[0];if(!head||!head.querySelector('th'))return;
  var hs=[].slice.call(head.cells),n=hs.length,old=tb.querySelector('tr.mwtot');
  var data=rows.filter(function(r){return r!==head&&!r.classList.contains('tot')&&r.cells.length===n&&!r.querySelector('th');});
  var ds=data.filter(function(r){return r.hasAttribute('data-s');});if(ds.length)data=ds;
  data=data.filter(function(r){return getComputedStyle(r).display!=='none';});
  var useN=hs.some(function(h){return h.classList.contains('n');}),sums=[];
  hs.forEach(function(h,i){var bal=h.classList.contains('bal'),tx=h.textContent;
   var dv=data.some(function(r){return r.cells[i].hasAttribute('data-v');});
   if(!bal&&!dv&&!(useN?h.classList.contains('n'):!/رقم|#|التاريخ|تاريخ|كود|العيار|نسبة|%|سعر|الرصيد/.test(tx)))return;
   if(bal){for(var k=data.length-1;k>=0;k--){if(data[k].cells[i].textContent.trim()){sums[i]={html:data[k].cells[i].innerHTML};break;}}return;}
   var s=0,c=0,d=0,bad=false;
   data.forEach(function(r){var td=r.cells[i],t=td.textContent.trim();
    if(td.hasAttribute('data-v')){var x=parseFloat(td.getAttribute('data-v'));if(isNaN(x))return;s+=x;c++;
     var m0=t.replace(/[\u066C,]/g,'').match(/\d+\.(\d+)/);d=Math.max(d,m0?m0[1].length:2);return;}
    if(!t||t==='—'||t==='-')return;var v=num(t);
    if(v===null){bad=true;return;}s+=v;c++;var f=(t.replace(/[^\d.]/g,'').split('.')[1]||'');d=Math.max(d,f.length);});
   if(!bad&&c)sums[i]={v:s,d:d};});
  if(!data.length||!sums.some(Boolean)){if(old)old.remove();return;}
  var h='';for(var i=0;i<n;i++){var x=sums[i],cls=(hs[i].className||'').replace(/"/g,'');
   if(!x){h+='<td>'+(i===0?'الإجمالي':'')+'</td>';continue;}
   if('html' in x){h+='<td class="'+cls+'">'+x.html+'</td>';continue;}
   h+='<td class="'+cls+'">'+x.v.toLocaleString('en-US',{minimumFractionDigits:x.d,maximumFractionDigits:x.d})+'</td>';}
  var tr=old||document.createElement('tr');tr.className='tot mwtot';if(tr.innerHTML!==h)tr.innerHTML=h;
  if(tr.parentNode!==(tb.tBodies[0]||tb)||tr.nextSibling)(tb.tBodies[0]||tb).appendChild(tr);}
 function all(){[].forEach.call(document.querySelectorAll('table.tbl'),function(tb){
  if(tb.id==='lines'||tb.closest('form')||tb.querySelector('tr.tot:not(.mwtot)'))return;
  try{ob.disconnect();}catch(_){}try{build(tb);}catch(_){}});
  [].forEach.call(document.querySelectorAll('table.tbl'),function(tb){
   try{ob.observe(tb,{subtree:true,childList:true,attributes:true,attributeFilter:['style','class','hidden']});}catch(_){}});}
 var tmr=0,ob=window.MutationObserver?new MutationObserver(function(){clearTimeout(tmr);tmr=setTimeout(all,120);}):{observe:function(){},disconnect:function(){}};
 if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',all);else all();
})();
"""


_LOCK_JS = r"""
(function(){var b=document.getElementById('elockb'),d=document.getElementById('lkdlg');
 if(!b||!d)return;var inp=document.getElementById('lkpin'),
  er=document.getElementById('lkerr');
 function close(){d.classList.remove('on');d.style.display='none';}
 b.addEventListener('click',function(){var lk=b.getAttribute('data-locked')==='1';
  if(b.getAttribute('data-pin')!=='1'){MW.toast('اضبط رمز القفل أولاً من '+
   '«🔐 الرموز والأقفال» في الرابط',false);return;}
  d.querySelector('h4').textContent=lk?'🔓 فتح التعديل والحذف':
   '🔒 قفل التعديل والحذف';
  d.querySelector('.note').textContent=lk?'يعود التعديل والحذف والدمج في '+
   'الرابط كله بعد إدخال الرمز.':'تختفي أزرار التعديل والحذف والعكس والدمج '+
   'من الرابط كله، ويُرفض أي تعديل أو حذف حتى يُفتح القفل بالرمز.';
  inp.value='';er.style.display='none';d.style.display='flex';
  d.classList.add('on');setTimeout(function(){inp.focus();},30);});
 function go(){var lk=b.getAttribute('data-locked')==='1',p=inp.value.trim();
  if(!p){inp.focus();return;}
  MW.post('/api/editlock',{pin:p,lock:!lk}).then(function(r){
   if(r&&r.ok){close();MW.toast(r.msg,true);setTimeout(function(){
    location.reload();},400);}
   else{er.textContent=(r&&r.error)||'تعذّر';er.style.display='block';
    inp.select();}});}
 d.querySelector('.yes').addEventListener('click',go);
 d.querySelector('.no').addEventListener('click',close);
 inp.addEventListener('keydown',function(e){if(e.key==='Enter'){
  e.preventDefault();go();}else if(e.key==='Escape')close();});
})();
"""


# ══════════════════════════════════════════════════════════════════
#  التوجيه
# ══════════════════════════════════════════════════════════════════

ROUTES = ("home", "ages", "sets", "boxes", "moves", "stmt", "analytics", "ops",
          "doc", "api", "taxs", "taxp", "tax", "sec", "backup")


def handles(rest, query):
    """هل هذا الطلب من الهيكل الجديد؟ — والرابط المجرّد يفتح الرئيسية،
    وروابط الدليل المحفوظة قبل 5.6.0 (بفرزٍ أو عرض) تبقى تفتح الدليل."""
    if not rest:
        if query.get("tab"):
            # 5.6.1: «حركة اليوم» و«طلبات العملاء» حُذفتا — روابطهما
            # المحفوظة تفتح الرئيسية
            return query.get("tab") in ("home", "day", "orders")
        return not any(query.get(k) for k in ("view", "sort", "day", "st",
                                              "d", "from", "to"))
    return rest[0] in ROUTES


def _here(base, rest, query):
    """عنوان الصفحة الحالية — للعودة إليها بعد إدخال رمز اللوحة."""
    from urllib.parse import urlencode
    q = {k: v for k, v in (query or {}).items()
         if isinstance(v, str) and len(v) < 200}
    return (base + "/" + "/".join(rest) + (f"?{urlencode(q)}" if q else ""))


def _locked_json(base):
    return _json({"ok": False, "locked": True, "unlock": base + "/ops/unlock",
                  "error": "هذه اللوحة مقفلة، يرجى إدخال الرمز"})


def route(method, rest, query, headers, body, base, csrf, pin_set=False):
    from database.database import db
    head = rest[0] if rest else "home"
    _YV.v = None
    if method == "POST":
        try:
            data = _clean(json.loads((body or b"{}").decode(
                "utf-8", "replace") or "{}"))
        except RecursionError:
            data = None
        except ValueError:
            form = parse_qs((body or b"").decode("utf-8", "replace"),
                            keep_blank_values=True)
            data = {k: v[-1] for k, v in form.items()}
        if not isinstance(data, dict) or not hmac.compare_digest(
                str(data.get("csrf") or ""), csrf):
            return _json({"ok": False, "error": "انتهت صلاحية الصفحة — "
                          "حدّثها ثم أعد المحاولة"}, 403)
        if head == "api" and rest[1:2] == ["editlock"]:
            return _json(edit_lock_action(data))
        if str(data.get("yr") or "").strip() and head in ("api", "boxes",
                                                          "tax"):
            # 5.12.54: صفحة سنةٍ أخرى للاطلاع فقط — لا يُسجَّل منها ولا يُعدَّل
            # (أرقام مستنداتها من قاعدةٍ غير قاعدة التسجيل)
            return _json({"ok": False, "error": (
                f"هذه صفحة سنة {_e(str(data.get('yr'))[:4])} للاطلاع فقط — "
                "التسجيل والتعديل في سنة البرنامج: افتح الصفحة بلا تاريخٍ من "
                "تلك السنة.")})
        _done = _nonce_other(data) if head in ("api", "tax") else None
        if _done:
            return _json(_done)
        _stale = _stale_year(data, head, rest)
        if _stale:
            return _json({"ok": False, "error": _stale})
        if head == "sec":
            # الرموز والأقفال — خلف رمزها لهذه الزيارة (5.9: تُقفل عند الخروج)
            with db(readonly=True) as conn:
                if not sec_unlocked(conn, headers, csrf):
                    return _json({"ok": False, "locked": True,
                                  "unlock": base + "/ops/unlock",
                                  "error": "صفحة الرموز مقفلة — افتحها برمزها"})
            return sec_action(data, base, csrf)
        if head == "boxes":
            with db(readonly=True) as conn:
                if not panel_open(conn, "boxes", headers, csrf):
                    return _locked_json(base)
                if edits_locked(conn):
                    return _json({"ok": False, "error": EDIT_LOCKED_MSG})
            return _json(boxes_action(data))
        if head == "ops" and rest[1:2] == ["unlock"]:
            return _unlock(data, base, csrf)
        if head == "ops" and rest[1:2] == ["lock"]:
            ck = (f"{OPS_COOKIE}=; Path={base}; Max-Age=0; HttpOnly;"
                  " SameSite=Strict")
            return _resp(303, "", headers={"Location": base + "/ops",
                                           "Set-Cookie": ck})
        if head == "tax" and len(rest) == 3 and rest[1] == "post":
            # المستندات الضريبية خلف رمز اللوحات — إن قفلها المدير
            with db(readonly=True) as conn:
                if not panel_open(conn, "tax", headers, csrf):
                    return _locked_json(base)
            from services import tax_web
            return _json(tax_web.post(rest[2], data))
        if head == "api" and len(rest) >= 2 and rest[1] in (
                "post", "edit", "delete", "merge"):
            # التسجيل والتعديل والحذف والدمج — خلف رمز اللوحات إن قُفل
            with db(readonly=True) as conn:
                if not panel_open(conn, "ops", headers, csrf):
                    return _locked_json(base)
            if rest[1] == "post" and len(rest) == 3:
                return _json(post_op(rest[2], data))
            if rest[1] == "edit" and len(rest) == 4 and rest[3].isdigit():
                return _json(edit_op(rest[2], int(rest[3]), data))
            if rest[1] == "delete" and len(rest) == 2:
                return _json(delete_op(data))
            if rest[1] == "merge" and len(rest) == 2:
                return _json(merge_op(data))
        return _json({"ok": False, "error": "غير موجود"}, 404)
    if method != "GET":
        return _resp(405, "")
    if head == "backup":
        return _backup_page(base, headers, csrf)
    _pick_year(query)
    if head == "api":
        with db(readonly=True) as conn:
            return _json(api(conn, rest[1:], query))
    if head == "doc":
        # 5.11.3: تقرير العميل وصور لوحاته خلف قفل لوحة التحليل إن قُفلت
        if rest[1:2] and rest[1] in ("customer_analytics", "panel_photos"):
            with db(readonly=True) as conn:
                if "analytics" in dict(lockable()) and not panel_open(
                        conn, "analytics", headers, csrf):
                    return _resp(200, unlock_page(base, csrf, _safe_next(
                        base, _link(base, "/analytics"))))
        # 5.12.90: وورقتا الأعمار والربحية خلف قفل لوحتهما
        if rest[1:2] and rest[1] in AGES_DOCS:
            with db(readonly=True) as conn:
                if not panel_open(conn, "ages", headers, csrf):
                    return _resp(200, unlock_page(base, csrf, _safe_next(
                        base, _link(base, "/ages"))))
        # 5.12.96: وورقة أرصدة الحسابات خلف قفل «الصناديق» (ولوحة العملاء)
        if rest[1:2] == ["balances"]:
            from services import ledger_web
            with db(readonly=True) as conn:
                more = ledger_web.doc_lock(conn, "".join(rest[2:3]))
                if not panel_open(conn, "boxes", headers, csrf) or (
                        more and not panel_open(conn, more, headers, csrf)):
                    return _resp(200, unlock_page(base, csrf, _safe_next(
                        base, _link(base, "/boxes"))))
        return doc_page(rest[1:], base, query)
    if head == "tax":
        from services import tax_web
        with db(readonly=True) as conn:
            if rest[1:2] == ["api"]:
                return _json(tax_web.api(conn, rest[2:], query))
        return _resp(404, _mw()._GONE)
    with db(readonly=True) as conn:
        if head == "ops" and rest[1:2] == ["unlock"]:
            return _resp(200, unlock_page(
                base, csrf, _safe_next(base, query.get("next"))))
        # 5.8.6: اللوحة التي قفلها المدير تطلب رمز اللوحات أولاً — وسجلّا
        # المبيعات والمشتريات الضريبية مفتوحان دائماً (عملياتهما وحدها مقفلة)
        key = {"taxs": "tax", "taxp": "tax", "sec": "ops"}.get(head, head)
        tax_locked = False
        if head in ("taxs", "taxp"):
            tax_locked = not panel_open(conn, "tax", headers, csrf)
            if tax_locked and not query.get("tab"):
                query = dict(query, tab="reg")   # المقفل يفتح على سجلّه
            if query.get("tab") == "reg":
                key = ""
        if head == "sec":
            gate = not sec_unlocked(conn, headers, csrf)
        elif head == "ops":
            gate = not panel_open(conn, key, headers, csrf) \
                and ops_enabled(conn)
        else:
            gate = key in dict(lockable()) and not panel_open(
                conn, key, headers, csrf)
            if head == "boxes" and query.get("l") and not gate:
                # 5.12.96: جدول حسابات العملاء خلف قفل لوحتهم كذلك
                from services import ledger_web
                more = ledger_web.lock(conn, query.get("l"))
                gate = bool(more) and not panel_open(conn, more, headers,
                                                     csrf)
        if gate:
            return _resp(200, unlock_page(base, csrf, _safe_next(
                base, _here(base, rest, query))))
        if head in ("taxs", "taxp"):
            from services import tax_web
            return _resp(200, tax_web.page(conn, base, csrf, head, query,
                                           has_ops_pin(conn), tax_locked))
        if head == "sec":
            return _resp(200, sec_page(conn, base, csrf, pin_set))
        if head == "home":
            return _resp(200, home(conn, base, csrf))
        if head == "ages":
            from services import ages_web
            return _resp(200, ages_web.page(conn, base, csrf, query))
        if head == "sets":
            return _resp(200, sets_page(conn, base, csrf, query))
        if head == "boxes":
            return _resp(200, boxes_page(conn, base, csrf, query))
        if head == "moves":
            return _resp(200, moves_page(conn, base, csrf, query))
        if head == "stmt":
            return _resp(200, stmt_page(conn, base, csrf, query))
        if head == "analytics":
            return _resp(200, analytics_page(
                conn, base, csrf, query,
                "purchase" if rest[1:2] == ["buy"] else "sale"))
        if head == "ops":
            return _resp(200, ops_page(conn, base, csrf, rest[1:], query,
                                       has_ops_pin(conn)))
    return _resp(404, _mw()._GONE)


# ══════════════════════════ صفحة الرموز والأقفال ══════════════════════════
_SEC_CSS = """
.secg{display:grid;gap:12px;grid-template-columns:repeat(auto-fit,minmax(300px,1fr))}
.secg .panel{margin:0}.secg h3{margin:0 0 8px}.secg .st{font-weight:800}
.secg .st.on{color:#1F8A4C}.secg .st.off{color:#8a7a66}
.plist{display:grid;gap:6px;margin:8px 0}.plist label{flex-direction:row;
align-items:center;gap:8px;margin:0;font-weight:600}
"""


def _pin_box(kind, title, has, note, extra=""):
    cur = ('<label>الرمز الحالي<input type="password" inputmode="numeric" '
           f'maxlength="12" autocomplete="off" data-f="cur" data-k="{kind}">'
           '</label>' if has else "")
    return (f'<section class="panel" data-pin="{kind}"><h3>{_e(title)}</h3>'
            f'<div class="st {"on" if has else "off"}">'
            f'{"🔒 مضبوط" if has else "بلا رمز"}</div>'
            f'<p class="note">{_e(note)}</p><div class="fg">{cur}'
            '<label>الرمز الجديد (4 إلى 12)<input type="password" inputmode="'
            'numeric" maxlength="12" autocomplete="off" data-f="new"></label>'
            '<label>تأكيده<input type="password" inputmode="numeric" '
            'maxlength="12" autocomplete="off" data-f="new2"></label></div>'
            '<div style="display:flex;gap:8px;flex-wrap:wrap;margin-top:8px">'
            f'<button class="btn gold" data-act="set">{"تغيير الرمز" if has else "حفظ الرمز"}'
            '</button>' + (f'<button class="btn gh" data-act="clear">إلغاء الرمز'
                           '</button>' if has else "") + f'</div>{extra}</section>')


def sec_page(conn, base, csrf, login_set=False):
    has_p, has_e = has_ops_pin(conn), has_edit_pin(conn)
    has_d, d_on = has_desk_pin(conn), desk_locked(conn)
    d_ed, d_de = desk_kinds(conn)
    locked = locked_panels(conn)
    rows = "".join(
        f'<label><input type="checkbox" value="{k}"'
        f'{" checked" if k in locked else ""}{"" if has_p else " disabled"}>'
        f' {_e(t)}</label>' for k, t in lockable())
    reset = _get(conn, K_SEC_RESET, "")
    ops_on = ops_enabled(conn)
    inner = (
        f'<div class="ptitle"><h2>{icon("lock", 22)}الرموز والأقفال</h2>'
        '<span class="hint">يضبطها المدير من هنا وحده — لا تظهر في البرنامج على'
        ' الجهاز الرئيسي. وتغيير أي رمزٍ يطلب رمزه الحالي. وتُقفل هذه الصفحة عند'
        ' الخروج منها.</span>'
        f'<a class="btn gh sm" href="{_e(_link(base, "/"))}">🔒 قفل وخروج</a>'
        '</div>'
        + (f'<div class="msg info">أُعيد ضبط الرموز من البرنامج (المدير العام) في'
           f' {_e(reset)} — اضبطها من جديد.</div>' if reset else "")
        + '<div class="secg">'
        + _pin_box("desk", "🛡 رمز المدير — قفل التعديل والحذف في البرنامج",
                   has_d,
                   "رمزٌ واحد: لا يُعدَّل ولا يُحذف في البرنامج (أي جهاز) مستندٌ ولا"
                   " حسابٌ ولا جهةٌ ولا موديلٌ ولا باركود إلا به — ونافذة «رابط"
                   " المدير» في دليل الموديلات لا تُفتح إلا به.",
                   (f'<div class="st {"on" if d_on else "off"}" style="margin-top:'
                    f'12px">{_e(desk_label(conn))}</div>'
                    '<h3 style="margin-top:12px">ما يُقفل في البرنامج</h3>'
                    '<div class="plist dk">'
                    f'<label><input type="checkbox" data-dk="edit"'
                    f'{" checked" if d_on and d_ed else ""}> قفل التعديل</label>'
                    f'<label><input type="checkbox" data-dk="del"'
                    f'{" checked" if d_on and d_de else ""}> قفل الحذف</label>'
                    '</div><p class="note">اختر ما يُقفل ثم اكتب الرمز الحالي '
                    'أعلاه واضغط «حفظ». بلا علامةٍ: يُفتح الاثنان.</p>'
                    '<div style="display:flex;gap:8px;flex-wrap:wrap">'
                    '<button class="btn gold" data-act="dkinds">حفظ ما يُقفل'
                    '</button><button class="btn gh" data-act="'
                    f'{"dopen" if d_on else "dlock"}">'
                    f'{"فتح الكل" if d_on else "قفل التعديل والحذف"}'
                    '</button></div>') if has_d else "")
        + _pin_box("panel", "رمز اللوحات المقفلة", has_p,
                   "يفتح اللوحات التي تختارها أدناه على هذا الجهاز 12 ساعة.",
                   f'<h3 style="margin-top:14px">اللوحات المقفلة</h3>'
                   f'<div class="plist">{rows}</div>'
                   + ('' if has_p else '<p class="note">اضبط رمز اللوحات أولاً'
                      ' ثم اختر ما يُقفل.</p>')
                   + ('<button class="btn gold" data-act="panels">حفظ '
                      'اللوحات المقفلة</button>' if has_p else ""))
        + _pin_box("edit", "رمز قفل التعديل والحذف", has_e,
                   "يقفل التعديل والحذف والعكس والدمج في الرابط كله أو يفتحها "
                   "من زرّ «🔒» في أعلى الصفحات.")
        + _pin_box("login", "رمز دخول الرابط", login_set,
                   "يُطلب عند فتح الرابط على أي جهاز. تغييره يُخرج الأجهزة "
                   "الأخرى حتى تُدخله.")
        + '<section class="panel" data-pin="ops"><h3>تسجيل العمليات من الرابط'
          f'</h3><div class="st {"on" if ops_on else "off"}">'
          f'{"✔ مسموح" if ops_on else "⏹ موقوف"}</div><p class="note">بيع · '
          'مرتجع · قبض · صرف · قيد · توريد، والمبيعات والمشتريات الضريبية — '
          'تُرحَّل في الدفاتر باسم «رابط المدير». والسجلّات والكشوف تبقى '
          'تُقرأ.</p><button class="btn gold" data-act="ops">'
          f'{"إيقاف التسجيل" if ops_on else "السماح بالتسجيل"}</button>'
          '</section></div>')
    js = r"""
(function(){document.querySelectorAll('section[data-pin]').forEach(function(sec){
 var kind=sec.getAttribute('data-pin');
 function val(f){var i=sec.querySelector('[data-f="'+f+'"]');return i?i.value.trim():'';}
 sec.querySelectorAll('[data-act]').forEach(function(b){b.onclick=function(){
  var act=b.getAttribute('data-act'),d={kind:kind,act:act,cur:val('cur'),pin:val('new'),pin2:val('new2')};
  if(act==='set'&&(d.pin.length<4||d.pin!==d.pin2)){MW.toast(d.pin.length<4?
   'الرمز من 4 إلى 12 خانة':'الرمز وتأكيده غير متطابقين',false);return;}
  if((act==='dlock'||act==='dopen'||act==='dkinds')&&!d.cur){MW.toast('اكتب الرمز الحالي أولاً',false);return;}
  if(act==='dkinds'){var e=sec.querySelector('[data-dk="edit"]'),x=sec.querySelector('[data-dk="del"]');d.edit=!!(e&&e.checked);d.del=!!(x&&x.checked);}
  if(act==='panels')d.panels=[].slice.call(sec.querySelectorAll('.plist input:checked')).map(function(x){return x.value;});
  b.disabled=true;MW.post('/sec',d).then(function(r){b.disabled=false;
   if(!r.ok){if(r.locked&&r.unlock){location.href=r.unlock+'?next='+encodeURIComponent(location.pathname);return;}
    MW.toast(r.error||'تعذّر',false);return;}
   MW.toast(r.msg,true);setTimeout(function(){location.reload();},700);});};});});})();
"""
    return frame(base, "sec", "الرموز والأقفال", inner, csrf, css=_SEC_CSS,
                 js=js)


def sec_action(data, base, csrf):
    """تغيير رمزٍ أو إلغاؤه (بالرمز الحالي) · اللوحات المقفلة · السماح
    بالتسجيل — من صفحة «الرموز والأقفال». والمحاولات الخاطئة تُحصى."""
    from database.database import db
    m = _mw()
    kind, act = str(data.get("kind") or ""), str(data.get("act") or "")
    cur = str(data.get("cur") or "").strip()
    pin = str(data.get("pin") or "").strip()
    keys = {"panel": K_OPS_PIN, "edit": K_EDIT_PIN, "login": m.K_PIN,
            "desk": K_DESK_PIN}
    headers = {}
    with _post_lock:
        with db(readonly=True) as conn:
            if kind in keys:
                h = _get(conn, keys[kind], "").strip()
                if kind == "desk" and act in ("dlock", "dopen", "dkinds") \
                        and not h:
                    return _json({"ok": False, "error": "اضبط رمز المدير أولاً"})
                if h and act in ("set", "clear", "dlock", "dopen", "dkinds"):
                    if m._locked():
                        return _json({"ok": False,
                                      "error": m._lock_text()})
                    if not m._pin_ok(h, cur):
                        m._fail()
                        return _json({"ok": False,
                                      "error": "الرمز الحالي غير صحيح"})
        try:
            with db() as conn:
                if kind in keys and act == "set":
                    if pin != str(data.get("pin2") or "").strip():
                        raise ValueError("الرمز وتأكيده غير متطابقين")
                    {"panel": set_ops_pin, "edit": set_edit_pin,
                     "login": m.set_pin, "desk": set_desk_pin}[kind](
                        conn, pin, WEB_USER)
                    msg = "حُفظ الرمز الجديد"
                elif kind in keys and act == "clear":
                    {"panel": set_ops_pin, "edit": set_edit_pin,
                     "login": m.set_pin, "desk": set_desk_pin}[kind](
                        conn, "", WEB_USER)
                    msg = "أُلغي الرمز"
                elif kind == "desk" and act == "dkinds":
                    ed, de = bool(data.get("edit")), bool(data.get("del"))
                    set_desk_kinds(conn, ed, de, WEB_USER)
                    msg = ("قُفل في البرنامج: " + ("التعديل والحذف" if ed and de
                           else "التعديل وحده" if ed else "الحذف وحده")
                           if ed or de else "فُتح التعديل والحذف في البرنامج")
                elif kind == "desk" and act in ("dlock", "dopen"):
                    if act == "dlock":
                        set_desk_kinds(conn, True, True, WEB_USER)
                    set_desk_locked(conn, act == "dlock", WEB_USER)
                    msg = ("قُفل التعديل والحذف في البرنامج" if act == "dlock"
                           else "فُتح التعديل والحذف في البرنامج")
                elif kind == "panel" and act == "panels":
                    allowed = dict(lockable())
                    want = [x for x in (data.get("panels") or [])
                            if x in allowed]
                    _set(conn, K_LOCKED, json.dumps(want))
                    m._audit(conn, WEB_USER, "اللوحات المقفلة في الرابط: "
                             + ("، ".join(allowed[x] for x in want)
                                or "لا شيء"))
                    msg = "حُفظت اللوحات المقفلة"
                elif kind == "ops" and act == "ops":
                    on = not ops_enabled(conn)
                    set_ops_enabled(conn, on, WEB_USER)
                    m._audit(conn, WEB_USER, "السماح بتسجيل العمليات من الرابط"
                             if on else "إيقاف تسجيل العمليات من الرابط")
                    msg = ("سُمح بالتسجيل من الرابط" if on
                           else "أُوقف التسجيل من الرابط")
                else:
                    raise ValueError("طلبٌ غير معروف")
                if kind in keys:
                    _set(conn, K_SEC_RESET, "")
                # الجهاز الذي غيّر الرمز يبقى داخلاً بالرمز الجديد
                if kind == "panel":
                    nh = _get(conn, K_OPS_PIN, "").strip()
                    headers["Set-Cookie"] = (
                        f"{OPS_COOKIE}={_ops_cookie_value(csrf, nh)}; Path="
                        f"{base}; Max-Age={OPS_HOURS * 3600}; HttpOnly; "
                        "SameSite=Strict" if nh else
                        f"{OPS_COOKIE}=; Path={base}; Max-Age=0; HttpOnly;"
                        " SameSite=Strict")
                elif kind == "login":
                    nh = _get(conn, m.K_PIN, "").strip()
                    tok, sec = _get(conn, m.K_TOKEN), _get(conn, m.K_SECRET)
                    headers["Set-Cookie"] = (
                        f"{m.COOKIE}={m._cookie_value(tok, sec, nh)}; Path="
                        f"{base}; Max-Age={m.COOKIE_DAYS * 86400}; HttpOnly;"
                        " SameSite=Lax" if nh else
                        f"{m.COOKIE}=; Path={base}; Max-Age=0; HttpOnly;"
                        " SameSite=Lax")
        except ValueError as e:
            return _json({"ok": False, "error": str(e)})
    return _resp(200, json.dumps({"ok": True, "msg": msg},
                                 ensure_ascii=False),
                 "application/json; charset=utf-8",
                 dict({"Cache-Control": "no-store"}, **headers))


def reset_codes(username):
    """من البرنامج (المدير العام وحده): إعادة ضبط رموز الرابط كلها عند
    نسيانها — ويظهر ذلك في صفحة «الرموز والأقفال» حتى تُضبط من جديد."""
    from database.database import db
    from datetime import datetime
    m = _mw()
    with db() as conn:
        set_ops_pin(conn, "", username)
        set_edit_pin(conn, "", username)
        set_desk_pin(conn, "", username)
        m.set_pin(conn, "", username)
        _set(conn, K_SEC_RESET, datetime.now().strftime("%Y-%m-%d %H:%M"),
             username)
        m._audit(conn, username, "إعادة ضبط رموز رابط المدير من البرنامج")
    m._fails.clear()                         # ويُفتح القفل بعد المحاولات معها
    return True


def tab_gate(conn, tab, headers, csrf, base):
    """5.8.6: لوحات «tab» (الدليل · الوارد · العملاء · الأرباح) في صفحة
    الموديلات — صفحة الرمز إن قفلها المدير، وإلا None."""
    key = tab if tab in dict(lockable()) else ""
    if key and not panel_open(conn, key, headers, csrf):
        return _resp(200, unlock_page(base, csrf, _safe_next(
            base, f"{base}/?tab={key}")))
    return None


# ══════════════════════════════════════════════════════════════════
#  البحث والاقتراح (JSON)
# ══════════════════════════════════════════════════════════════════

_TYPE_LABEL = {"customer": "عميل", "supplier": "مورد", "partner": "شريك",
               "employee": "موظف", "worker": "عامل", "other": "جهة",
               "internal": "داخلي"}


def _type_label(t):
    """اسم النوع — والأنواع التي أنشأها المستخدم (5.8.4) باسمها هي."""
    if t in _TYPE_LABEL:
        return _TYPE_LABEL[t]
    try:
        from models.entities import TYPE_LABELS
        return TYPE_LABELS.get(t, "")
    except Exception:                         # noqa: BLE001
        return ""


def search_accounts(conn, q, postable=False, limit=14):
    """حسابات الدليل باسمها أو رقمها — من أول حرف (همزةٌ وتاءٌ مربوطة
    لا تُفرّقان)."""
    n = _norm(q)
    if not n:
        return []
    rows = conn.execute(
        "SELECT id, code, name, is_postable FROM accounts WHERE is_active=1"
        + (" AND is_postable=1" if postable else "")
        + " ORDER BY code").fetchall()
    # 5.8.5: حساب الجهة باسمٍ مسبوقٍ بنوعها («عميل: محمد») — فيُطابَق
    # اسمها من أوله كذلك، وكانت تُدفع خلف أربعة عشر اسماً فلا تظهر
    starts, has = [], []
    for r in rows:
        name, code = _norm(r["name"]), str(r["code"])
        core = _norm(str(r["name"]).split(":", 1)[-1])
        if code.startswith(n) or name.startswith(n) or core.startswith(n):
            starts.append(r)
        elif n in name or n in code:
            has.append(r)
    limit = max(limit, 30)
    out = []
    for r in (starts + has)[:limit]:
        out.append({"id": r["id"], "code": r["code"], "name": r["name"],
                    "label": f"{r['name']}", "sub": r["code"],
                    "group": not r["is_postable"]})
    return out


def search_parties(conn, q, limit=14, types=None):
    """جهات التعامل باسمها — كل الأنواع كما في شاشات البرنامج."""
    n = _norm(q)
    if not n:
        return []
    sql = ("SELECT e.id, e.name, e.entity_type, e.account_id, a.code"
           " FROM entities e JOIN accounts a ON a.id=e.account_id"
           " WHERE e.is_deleted=0")
    p = []
    if types:
        sql += " AND e.entity_type IN (%s)" % ",".join("?" * len(types))
        p += list(types)
    starts, has = [], []
    for r in conn.execute(sql + " ORDER BY e.name", p):
        nm = _norm(r["name"])
        if nm.startswith(n) or str(r["code"]).startswith(n):
            starts.append(r)
        elif n in nm:
            has.append(r)
    return [{"id": r["id"], "label": r["name"], "acc": r["account_id"],
             "type": r["entity_type"],
             "sub": f"{_type_label(r['entity_type'])} · {r['code']}"}
            for r in (starts + has)[:limit]]


def wo_info(conn, no, mode, date=None, edit_inv=None):
    """بيانات الباركود لسطر الإدخال — كما يستدعيها البرنامج."""
    from models import inventory
    from models import invoices as inv
    from models import stock_home
    from models import wo_moves as wm
    from services import karat_view as kv
    no = str(no or "").strip()
    if not no:
        return {"ok": False, "error": "اكتب الباركود"}
    if mode == "supply":
        if inventory.is_bulk_no(no):
            return {"ok": True, "bulk": True, "no": no,
                    "model": inventory.ITALIAN_MODEL}
        if inventory.get_wo_by_no(conn, no) is not None:
            return {"ok": False, "error": f"الباركود {no} موجود من قبل —"
                                          " لكل طقمٍ رقمه"}
        return {"ok": True, "bulk": False, "no": no, "new": True}
    wo = inventory.get_wo_by_no(conn, no)
    if wo is None:
        return {"ok": False, "error": f"الباركود {no} غير موجود"}
    kind = wm.SALE if mode == "sale" else wm.RETURN
    bulk = bool(wo["is_bulk"])
    avail = 0.0 if bulk else float(wm.default_weight(conn, wo, kind))
    # 5.7.0: في تعديل فاتورة — الطقم الذي فيها متاحٌ بوزنه فيها (سطرُه
    # حُذف من النموذج ثم أُعيد)
    mine = 0.0
    if edit_inv and not bulk:
        r = conn.execute("SELECT COALESCE(SUM(it.registered_weight),0) w"
                         " FROM invoice_items it JOIN invoices i"
                         " ON i.id=it.invoice_id AND i.is_deleted=0"
                         " WHERE it.invoice_id=? AND it.work_order_id=?",
                         (int(edit_inv), wo["id"])).fetchone()
        mine = float(r["w"] or 0)
    if mine > 0:
        # حصّته في هذه الفاتورة + ما بقي متاحاً منه (في الخزنة للبيع، أو
        # عند الجهات للمرتجع) — لا الوزن الافتراضي الكامل
        st = wm.state(conn, wo)
        free = float(st["rem"] if kind == wm.SALE else st["out"])
        avail = round(mine + max(0.0, free), 3)
    elif not bulk:
        why = wm.refusal(conn, wo, kind, date or _today().isoformat(), avail)
        if why == "none-left":
            need = "في الخزنة" if kind == wm.SALE else "مباعاً"
            return {"ok": False, "error": f"الطقم {no} ليس {need}"
                                          + inv._where_is(conn, wo["id"])}
        if why:
            return {"ok": False, "error": why}
    last = inv.last_wage(conn, wo["id"]) if not bulk else None
    wage18 = float((last or {}).get("wage") or wo["wage_per_gram"] or 0)
    acc = None
    try:
        aid = stock_home.line_account(conn, wo)
        if aid:
            r = conn.execute("SELECT code, name FROM accounts WHERE id=?",
                             (aid,)).fetchone()
            acc = f"{r['code']} — {r['name']}" if r else None
    except Exception:
        acc = None
    model = (wo["model_no"] or "").strip()
    k = int(kv.active())
    ver = ""
    if model:
        try:
            ver = _mw()._img_versions().get(_mw()._vkey(model)) or ""
        except Exception:
            ver = ""
    return {"ok": True, "id": wo["id"], "no": wo["work_order_no"],
            "bulk": bulk, "model": model or ("ايطالي" if bulk else ""),
            "avail18": round(avail, 3), "karat": k,
            "avail": round(kv.g(avail, k), 2) if avail else 0.0,
            "wage18": round(wage18, 4),
            "wage": round(kv.rate(wage18, k), 2),
            "diamond": float(wo["diamond_weight"] or 0)
            if "diamond_weight" in wo.keys() else 0.0,
            "acc": acc, "img": bool(ver), "ver": ver}


def api(conn, rest, query):
    what = rest[0] if rest else ""
    q = str(query.get("q") or "")[:60]
    if what == "acc":
        return search_accounts(conn, q, postable=query.get("p") == "1")
    if what == "party":
        return search_parties(conn, q)
    if what == "cust":
        return search_customers(conn, q, side="purchase"
                                if query.get("s") == "buy" else "sale")
    if what == "wo":
        inv = str(query.get("inv") or "")
        return wo_info(conn, query.get("no"), query.get("mode") or "sale",
                       _date(query.get("d")), int(inv) if inv.isdigit()
                       else None)
    if what == "models":
        from models.models_catalog import model_names
        n = _norm(q)
        names = [m for m in model_names(conn) if n and n in _norm(m)]
        return [{"label": m} for m in names[:14]]
    return {"ok": False, "error": "غير موجود"}


# ══════════════════════════════════════════════════════════════════
#  الرئيسية
# ══════════════════════════════════════════════════════════════════

def home(conn, base, csrf):
    # 5.6.3: بلا بطاقات الأرقام أعلى الرئيسية (الذهب المشغول · المتاح للبيع ·
    # الصندوق النقدي · عمليات اليوم) — اللوحات وحدها

    # 5.8.6: اللوحة التي قفلها المدير يظهر عليها 🔒
    locked_now = locked_panels(conn) if has_ops_pin(conn) else set()

    def lk(key):
        return " 🔒" if key in locked_now else ""

    def tile(key, title, sub, href, main=False, badge=""):
        title = title + (lk(key) if key in dict(lockable()) else "")
        return (f'<a class="tile{" main" if main else ""}" data-k="{key}" '
                f'href="{_e(href)}">'
                f'{icon(key, 38)}<b>{_e(title)}</b>'
                + (f'<small>{_e(sub)}</small>' if sub else "")
                + (f'<span class="n">{_e(badge)}</span>' if badge else "")
                + '</a>')
    main = "".join((
        tile("guide", "دليل الموديلات", "صور الموديلات · كم بالخزنة وعند من",
             _link(base, tab="guide"), True),
        tile("boxes", "الصناديق", "أقسامك وحساباتها وأرصدتها — ذهباً "
             "ونقداً", _link(base, "/boxes"), True),
        tile("moves", MOVES_TITLE, "الوارد · المبيعات · المرتجعات · القبض"
             " · الصرف · المشتريات · القيود · أخرى", _link(base, "/moves"), True),
        tile("stmt", "كشف حساب", "اكتب الاسم يظهر كشفه — مع الصور والفواتير",
             _link(base, "/stmt"), True),
        tile("ops", "تسجيل عمليات", "بيع · مرتجع · قبض · صرف · قيد · توريد",
             _link(base, "/ops"), True)))
    try:
        pnl = _mw()._pnl_title()
    except Exception:
        pnl = "الأرباح والخسائر"
    # 5.6.4: «حركة الطقم» في «المزيد» — وقبلها 5.12.90 «أعمار وربحية الموديل»
    more = "".join((
        tile("ages", AGES_TITLE, "أعمار الموديلات في الخزنة والخارج · العدد"
             " والمباع والمخزون", _link(base, "/ages")),
        tile("sets", "حركة الطقم", "ابحث بالباركود أو بالوزن — تفصيل "
             "وزنه ودفعته وحركاته", _link(base, "/sets")),
        tile("received", "الوارد بتاريخ", "البضاعة الواردة بموديلاتها",
             _link(base, tab="received")),
        tile("customers", "العملاء — المبيعات والسداد",
             "اختر الجهة ونشاطهم: عملاء · موردون · غيرهم",
             _link(base, tab="customers")),
        tile("analytics", AN_TITLE, "قسمان: المبيعات لكل عميل · المشتريات لكل"
             " مورد — كشاشة البرنامج", _link(base, "/analytics")),
        tile("pnl", pnl, "لوحة الأرباح كما في البرنامج",
             _link(base, tab="pnl")),
        # 5.8.5: الشاشتان الضريبيتان — خلف رمز لوحة تسجيل العمليات
        tile("sale", "المبيعات الضريبية" + lk("tax"), "فاتورة ضريبية · "
             "مرتجع (إشعار دائن) · السجل — كشاشة البرنامج",
             _link(base, "/taxs")),
        tile("purchase", "المشتريات الضريبية" + lk("tax"), "مشتريات ذهب · "
             "مرتجع · المشتريات النقدية · السجل", _link(base, "/taxp")),
        # 5.12.121: محفوظةٌ على الجوال نفسه — تُنزَّل والجهاز مطفأ أو تالف
        tile("backup", "نسخة احتياطية", "تُحفظ وحدها على هذا الجهاز — افتحها "
             "مرةً لتبدأ", _link(base, "/backup")),
        # 5.12.52: بلا نصٍّ تحتها — اسمها يكفي
        tile("lock", "الرموز والأقفال", "", _link(base, "/sec"))))
    # 5.11.3: لوحات «المزيد» مفتوحةٌ دائماً عند الفتح — وتُطوى بالنقر عليها
    inner = (f'<div class="ptitle"><h2>{icon("home", 22)}الرئيسية</h2>'
             f'<span class="hint">اختر لوحةً — كل الأرقام من الجهاز الرئيسي '
             f'لحظة الفتح</span></div>'
             f'<div class="tiles">{main}</div>'
             f'<details class="more" id="more" open><summary class="sect">'
             f'المزيد <span class="mhint">— اضغط لإظهار اللوحات</span>'
             f'</summary><div class="tiles">{more}</div></details>')
    css = (".more>summary{cursor:pointer;list-style:none;user-select:none;"
           "display:flex;align-items:center;gap:8px}"
           ".more>summary::-webkit-details-marker{display:none}"
           ".more>summary::before{content:'◀';font-size:12px;transition:"
           "transform .15s}.more[open]>summary::before{transform:"
           "rotate(-90deg)}.more .mhint{font-weight:500;font-size:13px;"
           "opacity:.7}.more[open] .mhint{display:none}")
    from services import link_backup_ui
    return frame(base, "home", "الرئيسية", inner, csrf, css=css,
                 js=link_backup_ui.HOME_JS)


# ══════════════════════════════════════════════════════════════════
#  حركة الطقم (5.6.1) — كشاشة البرنامج: بالباركود أو بالوزن
# ------------------------------------------------------------------
#  بالباركود: بطاقة تفاصيله (الأوزان والذهب والفصوص والأحجار، ودفعة
#  توريده، ومكانه الآن) وصورة موديله، ثم سجل حركاته زمنياً بأزرار الصور
#  والفاتورة. وبالوزن المقيد أو القائم: الأطقم الأقرب إليه، الأقرب أولاً.
#  المصدر `inventory.item_history` و`set_lookup` — قراءةٌ محضة.
# ══════════════════════════════════════════════════════════════════

SET_MODES = (("no", "الباركود"), ("reg", "الوزن المقيد"),
             ("standing", "الوزن القائم"))

_SETS_CSS = """
.sform{display:flex;gap:10px;flex-wrap:wrap;align-items:flex-end;margin:0}
.sform .q{flex:1 1 240px}
.sform .q input{width:100%;font-size:17px}
.shead{display:flex;gap:16px;flex-wrap:wrap;align-items:stretch}
.shead .ph{flex:0 0 220px;max-width:100%;border:1px solid var(--line);
border-radius:14px;overflow:hidden;background:#fff;display:flex;
align-items:center;justify-content:center;min-height:160px}
.shead .ph img{width:100%;height:auto;display:block}
.shead .ph .none{color:var(--muted);font-size:13px;padding:20px}
.shead .info{flex:1 1 380px;display:flex;flex-direction:column;gap:10px;
min-width:0}
.shead .wo{font-size:26px;font-weight:800;color:var(--brown);display:flex;
gap:10px;align-items:center;flex-wrap:wrap}
.shead .where{font-size:15px;font-weight:600}
.shead .where.in{color:var(--ok)}
.shead .where.out{color:var(--out)}
.wgrid{display:grid;grid-template-columns:repeat(auto-fill,minmax(130px,1fr));
gap:8px}
.wgrid div{background:var(--soft);border:1px solid var(--line);
border-radius:12px;padding:8px 11px;font-size:12px;color:var(--muted)}
.wgrid div.main{background:#FFF8E8;border-color:#EBD8A8}
.wgrid b{display:block;font-size:18px;color:var(--ink);direction:ltr;
text-align:right;font-variant-numeric:tabular-nums;margin-top:2px}
.batch{display:flex;gap:10px;align-items:center;flex-wrap:wrap;
background:#F7F2E7;border:1px dashed #DCCDAE;border-radius:12px;
padding:9px 12px;font-size:14px}
.batch > .ic{color:var(--gold)}
.batch .sp{flex:1 1 auto}
.tbl tr.bad td{background:#FBEAEA}
@media (max-width:640px){.shead .ph{flex-basis:100%;min-height:0}
.shead .ph .none{padding:12px}
.wgrid{grid-template-columns:repeat(2,minmax(0,1fr))}.shead .wo{font-size:22px}}
"""


def _num_in(txt):
    """وزنٌ مكتوب (بأرقامٍ عربية أو بفاصلة) ← رقم، أو None."""
    t = str(txt or "").strip().translate(str.maketrans(
        "٠١٢٣٤٥٦٧٨٩٫،", "0123456789.,")).replace(",", ".")
    try:
        v = float(t)
    except ValueError:
        return None
    return v if 0 < v < 1e6 else None


def _wv(v):
    """وزنٌ لعمود الجدول — «—» للفارغ."""
    if v in ("", None):
        return "—"
    try:
        return _w(float(v))
    except (TypeError, ValueError):
        return _e(v)


def _set_photo(base, model):
    m = _mw()
    try:
        ver = m._img_versions().get(m._vkey(model), "") if model else ""
    except Exception:
        ver = ""
    if not model or not ver:
        return (f'<div class="ph"><span class="none">'
                f'{"لا توجد صورة للموديل" if model else "بلا موديل"}</span>'
                '</div>')
    return (f'<a class="ph" target="_blank" rel="noopener" href="'
            f'{_e(m._img_url(base, model, ver, True))}"><img alt="'
            f'{_e(model)}" src="{_e(m._img_url(base, model, ver))}"></a>')


def _prev_sets(no):
    """5.11.18: الطقم في السنوات السابقة — جدولٌ لكل سنة (قراءةٌ فقط)."""
    try:
        from services import year_db
        prev = year_db.prev_years_history(no)
    except Exception:
        prev = []
    out = ""
    for h in prev:
        trs = "".join(
            f'<tr><td>{_e(r["kind"])}</td><td class="n">{_e(r["date"] or "")}'
            f'</td><td>{_e(r["party"])}'
            + (f' <span class="pill">{_e(r["inv"])}</span>' if r.get("inv") else "")
            + f'</td><td class="n">{_wv(r["gold"])}</td>'
            f'<td class="n">{_wv(r["small"])}</td><td class="n">{_wv(r["big"])}</td>'
            f'<td class="n">{_wv(r["reg"])}</td></tr>'
            for r in reversed(h["rows"]))
        out += (f'<div class="panel"><h3>{icon("moves", 19)}حركة الطقم في '
                f'{_e(h["label"])}<span class="pill">{len(h["rows"])} حركة'
                f'</span></h3><div class="scroll"><table class="tbl"><tr>'
                f'<th>نوع الحركة</th><th class="n">التاريخ</th><th>الجهة'
                f'</th><th class="n">الذهب</th><th class="n">الفصوص</th>'
                f'<th class="n">الأحجار</th><th class="n">الوزن المقيد</th>'
                f'</tr>{trs}</table></div></div>')
    return out


def _set_detail(conn, base, no):
    from models import inventory, set_lookup, wo_moves
    try:
        wo, rows = inventory.item_history(conn, no)
    except ValueError:
        prev = _prev_sets(no)
        if not prev:
            raise
        return (f'<div class="msg info">الطقم {_e(no)} ليس في سنة العمل '
                f'هذه — حركته في السنوات السابقة:</div>' + prev)
    det = set_lookup.details(conn, wo)
    keys = wo.keys()
    u = _e(_unit())
    w = det["where"]
    bulk = bool(wo["is_bulk"])
    where_cls = "in" if w["place"] == "treasury" else "out"
    where_txt = w["label"] + (f" · فاتورة {w['invoice_no']}"
                              if w.get("invoice_no") else "")
    if not bulk:
        st = wo_moves.state(conn, wo)
        split = (f'<div>في الخزنة<b>{_w(st["rem"])}</b></div>'
                 f'<div>عند الجهات<b>{_w(st["out"])}</b></div>')
    else:
        split = ""
    dia = (float(wo["diamond_weight"] or 0)
           if "diamond_weight" in keys else 0.0)
    cells = (f'<div class="main">الوزن المقيد ({u})<b>{_w(det["reg"])}</b>'
             f'</div><div class="main">الوزن القائم<b>{_w(det["standing"])}'
             f'</b></div><div>الذهب<b>{_w(det["gold"])}</b></div>'
             f'<div>الفصوص<b>{_w(det["small"])}</b></div>'
             f'<div>الأحجار<b>{_w(det["big"])}</b></div>'
             + (f'<div>الألماس (قيراط)<b>{_m(dia)}</b></div>' if dia else "")
             + split)
    b = rows[0].get("batch") if rows else None
    if b:
        # 5.12.138: رابط الدفعة واحدٌ من كل أطقمها (رقمها في قيدها) — فورقتها
        # وصورها تُحفظ مرةً لا مرةً لكل طقم
        src = conn.execute("SELECT source_id FROM journal_entries WHERE id=?"
                           " AND source_table='work_orders'",
                           (wo["entry_id"],)).fetchone()
        sid = (src and src["source_id"]) or wo["id"]
        batch = (f'<div class="batch">{icon("supply", 18)}<span>دفعة التوريد:'
                 f' <b>{_e(b["label"])}</b></span><span class="sp"></span>'
                 f'{_doc_links(base, "work_orders", sid, wo["entry_id"])}'
                 '</div>')
    else:
        batch = (f'<div class="batch">{icon("supply", 18)}<span>'
                 f'{_e(rows[0]["party"] if rows else "—")}</span></div>')
    status = ('<span class="pill sale">بالخزنة</span>'
              if wo["status"] == "in_stock" else
              '<span class="pill sale_return">خارج / مباع</span>')
    head = (f'<div class="panel"><div class="shead">'
            f'{_set_photo(base, det["model_no"])}<div class="info">'
            f'<div class="wo">{icon("sets", 26)}الطقم {_e(wo["work_order_no"])}'
            f'{status}<span class="pill">الموديل {_e(det["model_no"] or "—")}'
            f'</span>'
            + (f'<span class="pill">{_e(det["item_type"])}</span>'
               if det["item_type"] else "")
            + f'</div><div class="where {where_cls}">📍 {_e(where_txt)}</div>'
            f'<div class="wgrid">{cells}</div>{batch}</div></div></div>')
    trs = []
    for r in reversed(rows):        # الأحدث أولاً (5.7.3)
        acts = (_doc_links(base, "invoices", r["inv_id"], None)
                if r.get("inv_id") else "")
        party = _e(r["party"]) + (f' <span class="pill">{_e(r["inv"])}</span>'
                                  if r.get("inv") else "")
        kind = _e(r["kind"]) + (' <span class="pill sale_return">⚠ غير '
                                'منتظمة</span>' if r.get("bad") else "")
        trs.append(
            f'<tr class="{"bad" if r.get("bad") else ""}"><td>{kind}</td>'
            f'<td class="n">{_e(r["date"] or "")}</td><td>{party}</td>'
            f'<td class="n">{_wv(r["gold"])}</td>'
            f'<td class="n">{_wv(r["small"])}</td>'
            f'<td class="n">{_wv(r["big"])}</td>'
            f'<td class="n">{_wv(r["reg"])}</td>'
            f'<td class="n">{_wv(r.get("left"))}</td>'
            f'<td class="acts">{acts}</td></tr>')
    table = (f'<div class="panel"><h3>{icon("moves", 19)}سجل حركة الطقم'
             f'<span class="pill">{len(rows)} حركة</span><span class="pill">'
             f'الأحدث أولاً</span></h3>'
             f'<div class="scroll"><table class="tbl"><tr><th>نوع الحركة</th>'
             f'<th class="n">التاريخ</th><th>الجهة المقابلة</th>'
             f'<th class="n">الذهب</th><th class="n">الفصوص</th>'
             f'<th class="n">الأحجار</th><th class="n">الوزن المقيد</th>'
             f'<th class="n">في الخزنة بعدها</th><th></th></tr>'
             f'{"".join(trs)}</table></div></div>')
    return head + table + _prev_sets(no)


def _set_near(conn, base, by, v):
    from models import set_lookup
    from services import karat_view as kv
    rows = set_lookup.near_weight(conn, kv.store(v), by, limit=40)
    u = _e(_unit())
    label = dict(SET_MODES)[by]
    trs = "".join(
        f'<tr><td><a class="btn sm gh" href="'
        f'{_e(_link(base, "/sets", by="no", q=r["work_order_no"]))}">'
        f'{_e(r["work_order_no"])}</a></td><td>{_e(r["model_no"] or "—")}'
        f'</td><td class="n">{_w(r["reg"])}</td>'
        f'<td class="n">{_w(r["standing"])}</td><td class="n">'
        f'{_w(r["gold"])}</td><td class="n">{_w(r["small"])}</td>'
        f'<td class="n">{_w(r["big"])}</td><td class="n">{_w(r["diff"])}</td>'
        f'<td>{_e(r["where"]["label"])}</td></tr>' for r in rows)
    if not rows:
        return '<div class="panel"><div class="empty">لا أطقم مفردة</div></div>'
    return (f'<div class="panel"><h3>{icon("search", 19)}أقرب {len(rows)} طقماً'
            f' إلى {_e(label)} {_m(v)} {u}<span class="hint" style="font-'
            f'weight:400;font-size:13px;color:var(--muted)">— الأقرب أولاً · '
            f'انقر الباركود يفتح حركته</span></h3><div class="scroll">'
            f'<table class="tbl"><tr><th>الباركود</th><th>الموديل</th>'
            f'<th class="n">الوزن المقيد</th><th class="n">الوزن القائم</th>'
            f'<th class="n">الذهب</th><th class="n">الفصوص</th>'
            f'<th class="n">الأحجار</th><th class="n">الفرق</th>'
            f'<th>مكانه الآن</th></tr>{trs}</table></div></div>')


def sets_page(conn, base, csrf, query):
    by = query.get("by") if query.get("by") in dict(SET_MODES) else "no"
    q = str(query.get("q") or "").strip()[:40]
    opts = "".join(f'<option value="{k}"{" selected" if k == by else ""}>'
                   f'{t}</option>' for k, t in SET_MODES)
    ph = ("اكتب الباركود…" if by == "no" else
          f"اكتب الوزن ({_unit()}) — تظهر الأطقم الأقرب إليه…")
    form = (f'<div class="panel"><form class="sform" method="get" action="'
            f'{_e(base + "/sets")}"><label>البحث بـ<select name="by" '
            f'onchange="this.form.q.placeholder=this.value===\'no\'?'
            f'\'اكتب الباركود…\':\'اكتب الوزن — تظهر الأطقم الأقرب '
            f'إليه…\';this.form.q.focus()">{opts}</select></label>'
            f'<label class="q">الباركود أو الوزن<input name="q" value="'
            f'{_e(q)}" placeholder="{_e(ph)}" autocomplete="off" autofocus '
            f'inputmode="{"text" if by == "no" else "decimal"}"></label>'
            f'<button class="btn">{icon("search", 16)}بحث</button></form>'
            '</div>')
    body = ""
    if q:
        try:
            if by == "no":
                body = _set_detail(conn, base, q)
            else:
                v = _num_in(q)
                if v is None:
                    raise ValueError("اكتب الوزن رقماً (مثال: 12.5)")
                body = _set_near(conn, base, by, v)
        except ValueError as e:
            body = f'<div class="msg bad">{_e(str(e))}</div>'
    else:
        body = ('<div class="panel"><div class="empty">اكتب الباركود ثم '
                '«بحث» — تظهر تفاصيل الطقم ودفعته وحركاته كاملةً. أو اختر '
                '«الوزن المقيد» أو «الوزن القائم» واكتب الوزن.</div></div>')
    inner = (f'<div class="ptitle"><h2>{icon("sets", 22)}حركة الطقم</h2>'
             f'<span class="hint">كشاشة البرنامج — الأوزان والدفعة ومكانه'
             f' الآن وكل حركاته</span></div>{form}{body}')
    return frame(base, "sets", "حركة الطقم", inner, csrf, css=_SETS_CSS)


# ══════════════════════════════════════════════════════════════════
#  الصناديق — أقسامٌ يسمّيها المدير وحساباتٌ يضعها فيها
# ══════════════════════════════════════════════════════════════════

MAX_BOXES, MAX_ACCS = 40, 120


def load_boxes(conn):
    """[{id,name,codes}] — وأول مرةٍ تُزرع من لوحات «لوحة التحكم» (لوحات
    الحسابات: الصناديق · الذهب الفاقد · المبيعات…) فيجد المدير ما يعرفه."""
    raw = _get(conn, K_BOXES, "")
    if raw:
        try:
            data = json.loads(raw)
            if isinstance(data, list):
                return _with_scrap(conn, [
                    b for b in data if isinstance(b, dict)
                    and b.get("id") and b.get("name")])
        except ValueError:
            pass
    out = []
    try:
        from models import dash_panels as dp
        for i, p in enumerate(dp.load_panels(), 1):
            if (p.get("kind") or "accounts") != "accounts" or dp.is_pnl(p):
                continue
            codes = [dp.ITALIAN_ACC if c == dp.ITALIAN else str(c)
                     for c in p.get("accounts") or []]
            if codes:
                out.append({"id": f"b{i}", "name": p["title"],
                            "codes": codes})
    except Exception:
        out = []
    if not out:
        out = [{"id": "b1", "name": "الصناديق",
                "codes": ["1400", "1500", "1200", "1210"]}]
    return _with_scrap(conn, out)


# 5.6.5: «صندوق الكسر» قسمٌ في الصناديق كلوحته في لوحة التحكم — عيار 18
# برصيده وكشفه أولاً ثم بقية الأعيرة. قسمٌ خاص (kind=scrap): أعيرته من سجل
# الكسر فلا تُضاف إليه حسابات. ويُضاف مرةً لمن له أقسامٌ محفوظة من قبل،
# فإن حذفه المدير لم يعد (ويعود بإضافة قسمٍ اسمه «صندوق الكسر»).
SCRAP_ID = "scrap"
SCRAP_NAME = "صندوق الكسر"


def _scrap_box(name=SCRAP_NAME):
    return {"id": SCRAP_ID, "name": name, "codes": [], "kind": "scrap"}


def _with_scrap(conn, boxes):
    if any(b.get("kind") == "scrap" for b in boxes) or \
            _get(conn, K_SCRAP_OFF, "") == "1":
        return boxes
    return boxes + [_scrap_box()]


def _save_boxes(boxes, flags=None):
    from database.database import db
    with db() as conn:
        _set(conn, K_BOXES, json.dumps(boxes, ensure_ascii=False))
        for k, v in (flags or {}).items():
            _set(conn, k, v)


def boxes_action(data):
    """تعديل الأقسام (عرضٌ لا محاسبة: لا يُنشئ حساباً ولا قيداً)."""
    import time as _t
    from database.database import db
    act = str(data.get("act") or "")
    bid = str(data.get("id") or "")
    name = " ".join(str(data.get("name") or "").split())[:60]
    code = str(data.get("code") or "").strip()[:20]
    with _post_lock:
        with db(readonly=True) as conn:
            boxes = load_boxes(conn)
            if code and not conn.execute(
                    "SELECT 1 FROM accounts WHERE code=? AND is_active=1",
                    (code,)).fetchone():
                return {"ok": False, "error": "الحساب غير موجود في الدليل"}
        box = next((b for b in boxes if b["id"] == bid), None)
        flags = {}
        scrap = box is not None and box.get("kind") == "scrap"
        if act == "add_box":
            if not name:
                return {"ok": False, "error": "اكتب اسم القسم"}
            if len(boxes) >= MAX_BOXES:
                return {"ok": False, "error": "بلغت الأقسام حدّها"}
            if name == SCRAP_NAME and not any(b.get("kind") == "scrap"
                                              for b in boxes):
                # يعود «صندوق الكسر» بأعيرته إن حُذف من قبل
                new_id = SCRAP_ID
                boxes.append(_scrap_box())
                flags[K_SCRAP_OFF] = "0"
            else:
                new_id = f"b{int(_t.time() * 1000)}"
                boxes.append({"id": new_id, "name": name, "codes": []})
        elif box is None:
            return {"ok": False, "error": "القسم غير موجود — حدّث الصفحة"}
        elif scrap and act in ("add_acc", "del_acc"):
            return {"ok": False, "error": "صندوق الكسر يعرض أعيرته من سجل "
                                          "الكسر — لا تُضاف إليه حسابات"}
        elif act == "ren_box":
            if not name:
                return {"ok": False, "error": "اكتب الاسم الجديد"}
            box["name"] = name
        elif act == "del_box":
            boxes.remove(box)
            if scrap:
                flags[K_SCRAP_OFF] = "1"
        elif act in ("up", "down"):
            i = boxes.index(box)
            j = i - 1 if act == "up" else i + 1
            if 0 <= j < len(boxes):
                boxes[i], boxes[j] = boxes[j], boxes[i]
        elif act == "add_acc":
            if not code:
                return {"ok": False, "error": "اختر الحساب من الاقتراحات"}
            if code in box["codes"]:
                return {"ok": False, "error": "الحساب في القسم من قبل"}
            if len(box["codes"]) >= MAX_ACCS:
                return {"ok": False, "error": "بلغ القسم حدّه"}
            box["codes"].append(code)
        elif act == "del_acc":
            box["codes"] = [c for c in box["codes"] if c != code]
        else:
            return {"ok": False, "error": "أمرٌ غير معروف"}
        _save_boxes(boxes, flags)
    return {"ok": True, "id": new_id if act == "add_box" else bid}


_BOX_JS = r"""
(function(){
 function act(d,go){return MW.post('/boxes',d).then(function(r){
  if(r.ok){if(go)location.href=go(r);else location.reload();}
  else{MW.toast(r.error||'تعذّر الحفظ',false);}});}
 var nb=document.getElementById('nbname');
 document.getElementById('nbadd').onclick=function(){
  if(!nb.value.trim()){nb.focus();return;}
  act({act:'add_box',name:nb.value},function(r){
   return MW.base+'/boxes?b='+encodeURIComponent(r.id);});};
 nb.addEventListener('keydown',function(e){if(e.key==='Enter'){e.preventDefault();
  document.getElementById('nbadd').click();}});
 var p=document.querySelector('[data-box]');if(!p)return;
 p.addEventListener('click',function(e){
  if(e.target.closest('a,button,input,label'))return;
  var r=e.target.closest('tr'),a=r&&r.querySelector('a.acn');if(a)a.click();});
 var id=p.getAttribute('data-box'),inp=p.querySelector('.accin'),
  add=p.querySelector('.accadd'),picked=null;
 if(inp&&add){MW.ac(inp,'/api/acc',function(r){picked=r;add.disabled=!r;});
  add.disabled=true;
  add.onclick=function(){if(picked)act({act:'add_acc',id:id,code:picked.code});};}
 p.querySelectorAll('[data-del]').forEach(function(b){b.onclick=function(){
  act({act:'del_acc',id:id,code:b.getAttribute('data-del')});};});
 p.querySelector('.ren').onclick=function(){var n=prompt('الاسم الجديد للقسم:',
  p.getAttribute('data-name'));if(n&&n.trim())act({act:'ren_box',id:id,name:n});};
 p.querySelector('.up').onclick=function(){act({act:'up',id:id});};
 p.querySelector('.down').onclick=function(){act({act:'down',id:id});};
 p.querySelector('.delbox').onclick=function(){MW.confirm('حذف القسم',
  'حذف القسم «'+p.getAttribute('data-name')+'» من الرابط؟\nالحسابات نفسها لا '+
  'تتأثر — يُحذف العرض وحده.').then(function(y){if(y)act({act:'del_box',id:id},
  function(){return MW.base+'/boxes';});});};
})();
"""

# 5.6.1: كـ«حركة المصنع» — الأقسام لوحاتٌ في الأعلى، واختيار قسمٍ يُظهر تحته
# جدول حساباته بأرصدتها
_BOX_CSS = """
.newbox{display:flex;gap:8px;align-items:center;flex-wrap:wrap}
.newbox input{min-width:220px}
.btiles{display:grid;grid-template-columns:repeat(auto-fill,minmax(160px,1fr));
gap:12px;margin:0 0 16px}
.btiles .tile{min-height:118px}
.btiles .tile .g{font-size:12.5px;color:var(--muted);direction:ltr;
font-variant-numeric:tabular-nums}
.addacc{display:flex;gap:8px;align-items:flex-end;flex-wrap:wrap;
margin:14px 0 0}
.addacc label{flex:1 1 280px}
.bx tr.on td{background:#FFF6E0}
.vtog{display:flex;gap:8px;align-items:center;flex-wrap:wrap;margin:0 0 12px}
.vtog>span{color:var(--muted);font-size:13px}
.vtog .chip.on{background:#B8891F;color:#fff;border-color:#B8891F}
.bx td.bal{background:#FFF4D6;font-weight:700}
.bx td.bal small{font-weight:400;color:#8a7a66}
.bx td.lbl small{color:#8a7a66;font-weight:400}
.bx a.acn{color:inherit;text-decoration:none}
.bx tr.go,.bx tr.crow{cursor:pointer}.bx tr.go:hover td{background:#FFF6E0}
.bx .cdm{display:none;color:var(--muted);font-size:12px;font-weight:400;
direction:ltr;text-align:right}
@media (max-width:640px){.newbox input{min-width:0;flex:1 1 auto}
.btiles{grid-template-columns:repeat(2,minmax(0,1fr));gap:10px}
.btiles .tile{min-height:96px;padding:12px 6px}
.btiles .tile .ic{width:28px;height:28px}
.bx .cd{display:none}.bx .cdm{display:block}.bx .acts .lbl{display:none}
.bx .acts .led{display:none}
.bx .acts .btn{padding:5px 7px}.bx .acts{width:1%}
.bx{font-size:12.5px}.bx th{white-space:normal}
.bx td,.bx th{padding:7px 4px}}
"""


def _box_head(sel, n_label):
    """رأس القسم المختار: اسمه وأزرار الترتيب والتسمية والحذف."""
    return (f'<h3>{icon("boxes", 20)}{_e(sel["name"])}'
            f'<span class="pill">{_e(n_label)}</span><span class="sp">'
            f'</span><button class="btn sm gh up" title="نقل القسم قبل '
            f'(يميناً)">▶</button><button class="btn sm gh down" title="نقل '
            f'القسم بعد (يساراً)">◀</button><button class="btn sm gh ren">'
            f'{icon("edit", 15)}تسمية</button><button class="btn sm red '
            f'delbox">{icon("trash", 15)}حذف القسم</button></h3>')


def _box_view(sel, query):
    """عرض جدول القسم (5.12.61): «rep» تقرير · «det» تفصيلي (كشفٌ بمدين
    ودائن ورصيد). الافتراض كما كان: الأقسام تقرير، وصندوق الكسر تفصيلي."""
    v = str((query or {}).get("v") or "").strip()
    if v in ("rep", "det"):
        return v
    if sel.get("kind") == "scrap":
        return "det"
    return "rep"


def _box_vtog(base, sel, v, **keep):
    """«عرض الجدول: 📋 تقرير · 📑 تفصيلي» أعلى جدول القسم — والرابط الافتراضي
    لكل قسم بلا `v` (فتبقى روابط الجوال المحفوظة كما هي)."""
    dflt = "det" if sel.get("kind") == "scrap" else "rep"

    def url(x):
        return _link(base, "/boxes", b=sel["id"],
                     v=None if x == dflt else x, **keep)
    return (f'<div class="vtog"><span>عرض الجدول:</span>'
            f'<a class="chip{" on" if v == "rep" else ""}" href="'
            f'{_e(url("rep"))}">📋 تقرير</a><a class="chip'
            f'{" on" if v == "det" else ""}" href="{_e(url("det"))}">'
            f'📑 تفصيلي</a></div>')


def _acc_detail(rows, gfmt, cfmt, unit, cls="tbl bx", debit_red=False,
                name=None):
    """«تفصيلي» (5.12.62): **حسابٌ في كل سطر** — لا عملياته. رصيد الحساب
    في عمود المدين أو الدائن، وبعده الرصيد الجاري للجدول: محمد مدين 100
    ← الرصيد 100 مدين، ثم سالم دائن 50 ← الرصيد 50 مدين. ذهباً ونقداً.

    `name` (5.12.96): دالّةٌ تكتب اسم الحساب رابطاً (الصناديق) — وإلا نصّه."""
    def side(v, tol):
        return "مدين" if v > tol else "دائن" if v < -tol else ""

    def bal(v, fmt, tol):
        sd = side(v, tol)
        red = " neg" if debit_red and v > tol else ""
        return (f'<td class="n bal{red}">{fmt(abs(v))}'
                + (f' <small>{sd}</small>' if sd else "") + "</td>")

    def amt(v, fmt, tol):
        return f'<td class="n">{fmt(v) if v > tol else ""}</td>'
    gb = cb = tgd = tgc = tcd = tcc = 0.0
    trs = []
    for r in rows:
        g = float(r.get("gold_balance") or 0)
        c = float(r.get("cash_balance") or 0)
        gd, gc = (g, 0.0) if g > 0 else (0.0, -g)
        cd, cc = (c, 0.0) if c > 0 else (0.0, -c)
        gb, cb = gb + g, cb + c
        tgd, tgc, tcd, tcc = tgd + gd, tgc + gc, tcd + cd, tcc + cc
        s_ = _e(f'{r.get("code") or ""} {r.get("name") or ""}'.lower())
        trs.append(
            f'<tr class="crow" data-s="{s_}"><td class="r lbl">'
            f'{name(r) if name else "<b>" + _e(r.get("name") or "") + "</b>"}'
            f' <small>{_e(r.get("code") or "")}'
            f'</small></td>' + amt(gd, gfmt, 0.0005) + amt(gc, gfmt, 0.0005)
            + bal(gb, gfmt, 0.0005) + amt(cd, cfmt, 0.005)
            + amt(cc, cfmt, 0.005) + bal(cb, cfmt, 0.005) + "</tr>")
    if not trs:
        return '<div class="empty">لا حسابات بعد</div>'
    tot = (f'<tr class="tot"><td>الإجمالي</td><td class="n">{gfmt(tgd)}</td>'
           f'<td class="n">{gfmt(tgc)}</td>' + bal(gb, gfmt, 0.0005)
           + f'<td class="n">{cfmt(tcd)}</td><td class="n">{cfmt(tcc)}</td>'
           + bal(cb, cfmt, 0.005) + "</tr>")
    head = (f'<tr><th>الحساب</th><th class="n">مدين ذهب</th><th class="n">'
            f'دائن ذهب</th><th class="n bal">رصيد ذهب ({_e(unit)})</th>'
            f'<th class="n">مدين نقد</th><th class="n">دائن نقد</th>'
            f'<th class="n bal">رصيد نقد</th></tr>')
    return (f'<div class="scroll"><table class="{cls}">{head}{"".join(trs)}'
            f'{tot}</table></div>')


def _scrap_section(conn, base, sel, query):
    """صندوق الكسر كلوحته في البرنامج: كل عيارٍ بوزنه الفعلي ومكافئه —
    عيار 18 أولاً — والمختار منها كشفُه تحته (`scrap_karat_statement`)."""
    import config
    from models import dash_panels as dp
    from models.inventory import scrap_karat_statement
    from models.accounts import SCRAP_BOX
    u = _e(_unit())
    base_k = config.BASE_KARAT
    rows = sorted(dp.scrap_rows(conn),
                  key=lambda r: (r["karat"] != base_k, r["karat"]))
    kq = str(query.get("k") or "").strip()
    k = int(kq) if kq.isdigit() and int(kq) in config.KARATS else base_k

    def f2(v):
        return _m(v) if abs(v) >= 0.0005 else "—"
    trs = "".join(
        f'<tr class="{"on" if r["karat"] == k else ""}"><td><b>عيار '
        f'{r["karat"]}</b></td><td class="n">{f2(r["actual"])}</td>'
        f'<td class="n">{_w(r["eq18"]) if abs(r["eq18"]) >= 0.0005 else "—"}'
        f'</td><td class="acts"><a class="btn sm {"gold" if r["karat"] == k else "gh"}"'
        f' href="{_e(_link(base, "/boxes", b=sel["id"], k=r["karat"]))}">'
        f'{icon("stmt", 15)}<span class="lbl">كشف</span></a></td></tr>'
        for r in rows)
    ta = round(sum(r["actual"] for r in rows), 3)
    te = round(sum(r["eq18"] for r in rows), 3)
    table = (f'<div class="scroll"><table class="tbl bx"><tr><th>العيار</th>'
             f'<th class="n">الوزن الفعلي (جم)</th><th class="n">المكافئ '
             f'({u})</th><th></th></tr>{trs}<tr class="tot"><td>الإجمالي</td>'
             f'<td class="n">{_m(ta)}</td><td class="n">{_w(te)}</td><td '
             f'class="acts"><a class="btn sm gh" href="'
             f'{_e(_stmt_link(conn, base, SCRAP_BOX))}" title="كشف الحساب '
             f'{_e(SCRAP_BOX)} كاملاً">{icon("stmt", 15)}<span class="lbl">'
             f'كشف الحساب </span>{_e(SCRAP_BOX)}</a></td></tr></table></div>')
    v = _box_view(sel, query)
    box = (f'<section class="panel" data-box="{_e(sel["id"])}" data-name="'
           f'{_e(sel["name"])}">{_box_head(sel, "الأعيرة")}'
           f'{_box_vtog(base, sel, v, k=kq if kq.isdigit() else None)}'
           f'{table}'
           f'<p class="note" style="margin:10px 0 0">الوزن الفعلي بعيار كل '
           f'صندوق، والمكافئ هو الرصيد المحاسبي — انقر «كشف» أمام العيار '
           f'يظهر كشفه تحته.</p></section>')
    if v == "rep":                   # 5.12.61: «تقرير» — الأعيرة وحدها
        return box
    # كشف العيار المختار — كل الحركة افتراضاً (5.7.3)؛ والأقدم أعلى والأحدث
    # أسفل، ويُفتح على آخرها (5.11.3)
    d1, d2, key = _period(query, "all")
    try:
        st = scrap_karat_statement(conn, k, d1, d2)
    except ValueError as e:
        return box + f'<div class="msg bad">{_e(str(e))}</div>'
    srows = []
    shown, hidden = _chrono(st["rows"])
    full = list(st["rows"])
    for i, r in enumerate(shown):
        pv = full[hidden + i - 1] if hidden + i > 0 else None
        pa, pe = (pv["bal"], pv["bal18"]) if pv else (0.0, 0.0)
        bd = ("" if r.get("op") == "رصيد سابق" else
              _bal_attr(r["date"], r["bal"], _gv(r["bal18"]), pa, _gv(pe),
                        _m(pa), _w(pe)))
        s = " ".join(str(x) for x in (r.get("doc_no"), r.get("op"),
                                      r.get("name"), r.get("desc")) if x)
        acts = ("" if r.get("op") in ("رصيد سابق", "تسوية") else
                _doc_links(base, r.get("src"), r.get("sid"), r.get("eid")))
        srows.append(
            f'<tr data-s="{_e(s.lower())}" data-op="{_e(r.get("op") or "")}"'
            + bd
            + _sum_attr({"مدين (جم)": r["inw"], "دائن (جم)": r["outw"]})
            + f'><td class="n">{_e(r["date"])}'
            f'</td><td>{_e(r.get("op") or "")}</td><td class="n">'
            f'{_e(r.get("doc_no") or "")}</td><td>{_e(r.get("name") or "")}'
            + (f'<br><small class="note">{_e(r["desc"])}</small>'
               if r.get("desc") else "") + '</td>'
            f'<td class="n">{f2(r["inw"])}</td><td class="n">{f2(r["outw"])}'
            f'</td><td class="n bal">{_m(r["bal"])}</td><td class="n bal">'
            f'{_w(r["bal18"])}</td><td class="acts">{acts}</td></tr>')
    stmt = (f'<div class="panel"><h3>{icon("stmt", 20)}كشف صندوق الكسر — '
            f'عيار {k}<span class="pill">الأحدث في الأسفل</span>'
            f'<span class="pill" data-pk="bal">الرصيد {_m(st["closing"])} جم'
            f'</span><span class="pill" data-pk="in">مدين '
            f'{_m(st["total_in"])}</span><span class="pill" data-pk="out">'
            f'دائن {_m(st["total_out"])}</span><span class="sp">'
            f'</span>{_op_filter()}<input id="mq" placeholder="ابحث في الكشف…"'
            f' style="min-width:200px"></h3>{_OPSUM}'
            + (f'{_older_note(hidden)}<div class="scroll stmtbox" '
               f'id="stmtbox" data-per="{_e(key)}" data-z="{_e(_m(0))}|'
               f'{_e(_w(0))}"><table class="tbl"><tr><th>التاريخ</th>'
               f'<th>العملية</th><th>المستند</th><th>الجهة / البيان</th>'
               f'<th class="n">مدين (جم)</th><th class="n">دائن (جم)</th>'
               f'<th class="n bal">الرصيد (عيار {k})</th><th class="n bal">بمكافئ '
               f'{u}</th><th></th></tr>{"".join(srows)}</table></div>'
               '<div id="mnone" class="empty" style="display:none">لا نتائج'
               '</div>' if srows else
               f'<div class="empty">لا حركة لعيار {k} في {_e(_span(d1, d2))}'
               '</div>') + '</div>')
    return (box + _period_bar(base, "/boxes", key, d1, d2,
                              {"b": sel["id"], "k": k}) + stmt)


def boxes_page(conn, base, csrf, query=None):
    from models import dash_panels as dp
    query = query or {}
    u = _e(_unit())
    boxes = load_boxes(conn)
    sel = next((b for b in boxes if b["id"] == query.get("b")),
               boxes[0] if boxes else None)
    tiles = []
    for b in boxes:
        tiles.append(
            f'<a class="tile{" main" if sel is b else ""}" href="'
            f'{_e(_link(base, "/boxes", b=b["id"]))}">{icon("boxes", 32)}'
            f'<b>{_e(b["name"])}</b><span class="n">'
            + ("الأعيرة" if b.get("kind") == "scrap"
               else f'{len(b["codes"])} حساب') + '</span></a>')
    if query.get("l"):
        # 5.12.96: حسابٌ رئيسي نُقر في قسمه — جدول أرصدة كل ما تحته
        from services import ledger_web
        return ledger_web.page(conn, base, csrf, query, sel)
    head = (f'<div class="ptitle"><h2>{icon("boxes", 22)}الصناديق</h2>'
            f'<span class="hint">اختر قسماً يظهر تحته جدول حساباته</span>'
            f'<span class="sp"></span><span class="newbox"><input id="nbname"'
            f' maxlength="60" placeholder="اسم القسم الجديد…"><button '
            f'class="btn" id="nbadd">{icon("plus", 16)}إضافة قسم</button>'
            f'</span></div>'
            + (f'<div class="btiles">{"".join(tiles)}</div>' if tiles else
               '<div class="panel"><div class="empty">لا أقسام بعد — اكتب '
               'اسم القسم في الأعلى ثم «إضافة قسم»</div></div>'))
    if sel is None:
        return frame(base, "boxes", "الصناديق", head, csrf, css=_BOX_CSS,
                     js=_BOX_JS)
    if sel.get("kind") == "scrap":
        return frame(base, "boxes", f"الصناديق — {sel['name']}",
                     head + _scrap_section(conn, base, sel, query), csrf,
                     css=_BOX_CSS + _STMT_BOX_CSS,
                     js=_STMT_OFF_JS + _BOX_JS + _SEARCH_JS + _STMT_BOX_JS)
    rows = dp.account_rows(conn, sel["codes"]) if sel["codes"] else []
    tg = round(sum(r["gold_balance"] for r in rows), 3)
    tc = round(sum(r["cash_balance"] for r in rows), 2)

    def num(v, money=False):
        if not v:
            return "—"
        return (f'<span class="{"neg" if v < 0 else ""}">'
                f'{_m(v) if money else _w(v)}</span>')
    from services import ledger_web
    opens = {r["code"]: ledger_web.opens(conn, r["code"]) for r in rows}
    stm = {r["code"]: _stmt_link(conn, base, r["code"]) for r in rows}

    def go(r):
        """5.12.96: حسابٌ تحته حسابات (العملاء · الموردون · الشركاء · جهاتٌ
        أخرى…) يفتح جدولها — وحساب الحركة كشفَه."""
        return (_link(base, "/boxes", b=sel["id"], l=r["code"])
                if opens.get(r["code"]) else stm[r["code"]])

    def nm(r):
        return (f'<a class="acn" href="{_e(go(r))}"><b>'
                f'{"📂 " if opens.get(r["code"]) else ""}{_e(r["name"])}</b>'
                f'</a>')

    def led(r):
        return (f'<a class="btn sm gold led" href="{_e(go(r))}" title="أرصدة كل '
                f'الحسابات التي تحته">{icon("customers", 15)}<span '
                f'class="lbl">الحسابات</span></a> ' if opens.get(r["code"])
                else "")
    trs = "".join(
        f'<tr class="go"><td>{nm(r)}<small class="cdm">{_e(r["code"])}'
        f'</small></td><td class="n cd">{_e(r["code"])}'
        f'</td><td class="n">{num(r["gold_balance"])}</td><td class="n">'
        f'{num(r["cash_balance"], True)}</td><td class="acts">{led(r)}'
        f'<a class="btn sm'
        f' gh" href="{_e(stm[r["code"]])}" title="كشف '
        f'الحساب">{icon("stmt", 15)}<span class="lbl">كشف</span></a> '
        f'<button class="btn sm red" data-del="'
        f'{_e(r["code"])}" title="إزالة من القسم">✕</button></td></tr>'
        for r in rows)
    table = (f'<div class="scroll"><table class="tbl bx"><tr><th>الحساب</th>'
             f'<th class="n cd">الرقم</th><th class="n">الذهب ({u})</th>'
             f'<th class="n">النقد (ريال)</th><th></th></tr>{trs}'
             f'<tr class="tot"><td>الإجمالي</td><td class="cd"></td><td class="n">'
             f'{_w(tg)}</td><td class="n">{_m(tc)}</td><td></td></tr>'
             f'</table></div>' if rows else
             '<div class="empty">لا حسابات في هذا القسم بعد — أضفها من '
             'الخانة أدناه</div>')
    v = _box_view(sel, query)
    if v == "det":
        # 5.12.62: «تفصيلي» — حسابٌ في كل سطر بمدينه أو دائنه ثم الرصيد
        # الجاري (لا عمليات الحسابات)
        body = (f'<section class="panel" data-box="{_e(sel["id"])}" '
                f'data-name="{_e(sel["name"])}">'
                f'{_box_head(sel, f"{len(rows)} حساب")}'
                f'{_box_vtog(base, sel, v)}'
                + _acc_detail(rows, _w, _m, _unit(), name=nm) + '</section>')
        return frame(base, "boxes", f"الصناديق — {sel['name']}", head + body,
                     csrf, css=_BOX_CSS, js=_BOX_JS)
    body = (f'<section class="panel" data-box="{_e(sel["id"])}" data-name="'
            f'{_e(sel["name"])}">{_box_head(sel, f"{len(rows)} حساب")}'
            f'{_box_vtog(base, sel, v)}{table}'
            f'<div class="addacc"><label class="ac">إضافة حساب للقسم — اكتب '
            f'أول الحروف<input class="accin" placeholder="اسم الحساب أو '
            f'رقمه…" autocomplete="off"></label><button class="btn gold '
            f'accadd">{icon("plus", 16)}إضافة الحساب</button></div>'
            f'</section>')
    return frame(base, "boxes", f"الصناديق — {sel['name']}", head + body,
                 csrf, css=_BOX_CSS, js=_BOX_JS)


# ══════════════════════════════════════════════════════════════════
#  الفترة (اليوم · أمس · الأسبوع · الشهر · …) — مشتركة
# ══════════════════════════════════════════════════════════════════

PERIODS = (("today", "اليوم"), ("yesterday", "أمس"), ("week", "هذا الأسبوع"),
           ("month", "هذا الشهر"), ("prev_month", "الشهر الماضي"),
           ("year", "هذه السنة"), ("all", "كل الحركة"))


def _period(query, default="month"):
    """(من، إلى، مفتاح الفترة) — من الرابط، أو تاريخين مكتوبين."""
    from models import dash_panels as dp
    d1, d2 = _date(query.get("from")), _date(query.get("to"))
    if d1 or d2:
        return d1 or None, d2 or None, "custom"
    key = query.get("per") if query.get("per") in dict(PERIODS) else default
    # 5.12.95: «هذا الشهر» و«هذه السنة» من سنة البرنامج — كشاشاته
    from services import year_db
    a, b = dp.period_range(key, _today())
    if a and b and b >= year_db.floor_day(a):
        a = year_db.floor_day(a)
    return a, b, key


def _period_bar(base, path, key, d1, d2, keep):
    links = "".join(
        f'<a class="chip{" on" if k == key else ""}" href="'
        f'{_e(_link(base, path, per=k, **keep))}">{_e(t)}</a>'
        for k, t in PERIODS)
    hidden = "".join(f'<input type="hidden" name="{_e(k)}" value="{_e(v)}">'
                     for k, v in keep.items() if v not in (None, ""))
    return (f'<div class="chips">{links}</div>'
            + _year_chips(base, path, keep, d1, d2) +
            f'<form class="fl" method="get" action="{_e(base + path)}">'
            f'{hidden}<label>من<input type="date" name="from" value="'
            f'{_e(d1 or "")}"></label><label>إلى<input type="date" name="to"'
            f' value="{_e(d2 or "")}"></label><button class="btn gh">عرض '
            f'الفترة</button></form>')


def _span(d1, d2):
    if not d1 and not d2:
        return "كل الحركة"
    if d1 == d2:
        return d1
    return f"{d1 or 'البداية'} ← {d2 or 'اليوم'}"


def _doc_href(base, src, sid, eid):
    """رابط مستند الحركة بقالبه — أو قيدها — أو None.

    5.12.90: الرصيد الافتتاحي بقالبه، ودفعة الأطقم بقيد حركتها (`e`): الرقم
    التجميعي بطاقةٌ واحدة لكل دفعاته فلا تُعرف دفعته من بطاقته."""
    from services import print_manager as pm
    if src == "opening_entry" and eid:
        return _link(base, f"/doc/opening_entry/{eid}")
    # 5.12.115: ما ليس له ورقةٌ في الرابط يُعرض بقيده — كان يفتح «غير موجودة»
    if src and sid and src in pm.BUILDERS and src in DOC_TYPES \
            and src != "manual":
        if src == "work_orders" and eid:
            return _link(base, f"/doc/{src}/{sid}", e=eid)
        return _link(base, f"/doc/{src}/{sid}")
    return _link(base, f"/doc/manual/{eid}") if eid else None


def _doc_links(base, src, sid, eid):
    """أزرار «الصور» و«الفاتورة/عرض» لمستند — بقوالب البرنامج نفسها."""
    from services import print_manager as pm
    out = ""
    t = pm.models_target(src, sid)
    if t:
        out += (f'<a class="btn sm gold" target="_blank" rel="noopener" '
                f'href="{_e(_link(base, f"/doc/{t[0]}/{t[1]}"))}">'
                f'{icon("photo", 15)}الصور</a> ')
    href = _doc_href(base, src, sid, eid)
    if not href:
        return out
    label = ("الفاتورة" if sid and src in ("invoices", "set_purchases",
                                           "purchases") else "عرض")
    return out + (f'<a class="btn sm gh" target="_blank" rel="noopener" '
                  f'href="{_e(href)}">{icon("doc", 15)}{label}</a>')


# 5.7.3: الكشوف كلها تُفتح على **آخر الحركات** — الأحدث أعلاها — وعلى «كل
# الحركة» افتراضاً (فيظهر آخر ما للحساب ولو قبل سنة)؛ والعرض يقف عند آخر
# LATEST_ROWS سطراً، وما قبلها باختيار فترة.
LATEST_ROWS = 1000


def _latest_first(rows, limit=LATEST_ROWS):
    """(الأسطر الأحدث أولاً، كم سطراً حُجب) — والأرصدة كما حُسبت تصاعدياً."""
    out = list(reversed(rows))
    return out[:limit], max(0, len(out) - limit)


def _chrono(rows, limit=LATEST_ROWS):
    """(آخر `limit` سطراً **بترتيبها الزمني** — الأقدم أعلى والأحدث أسفل،
    كم سطراً أقدم حُجب) — 5.11.3، ككشوف البرنامج."""
    rows = list(rows)
    hidden = max(0, len(rows) - limit)
    return rows[hidden:], hidden


def _more_note(hidden):
    return (f'<div class="note" style="margin-top:8px">تظهر آخر {LATEST_ROWS}'
            f' حركة — وقبلها {hidden} حركة: اختر فترةً من الأعلى لعرضها.'
            '</div>' if hidden else "")


def _older_note(hidden):
    """فوق الكشف الزمني: ما حُجب أقدم من أول سطرٍ ظاهر."""
    return (f'<div class="note" style="margin:0 0 8px">↑ قبل أول سطرٍ هنا '
            f'{hidden} حركة أقدم — اختر فترةً من الأعلى لعرضها (تظهر آخر '
            f'{LATEST_ROWS} حركة).</div>' if hidden else "")


# 5.11.3: الكشف في صندوقٍ له شريط سحبٍ ظاهر، يُفتح على آخر العمليات ويحدّد
# آخر سطر — والصفحة كلها تُمرَّر إن قصرت الشاشة
_STMT_BOX_CSS = """
.stmtbox{max-height:calc(100vh - 190px);min-height:320px;overflow:auto;
border:1px solid var(--line);border-radius:12px;scrollbar-width:auto;
scrollbar-color:#B8891F #F3EBDA;-webkit-overflow-scrolling:touch}
.stmtbox::-webkit-scrollbar{width:13px;height:13px}
.stmtbox::-webkit-scrollbar-track{background:#F3EBDA;border-radius:8px}
.stmtbox::-webkit-scrollbar-thumb{background:#B8891F;border-radius:8px;
border:3px solid #F3EBDA}
.stmtbox::-webkit-scrollbar-thumb:hover{background:#946b12}
.stmtbox .tbl{margin:0}
.stmtbox .tbl th{position:sticky;top:0;z-index:2}
.tbl tr.last td,.tbl tr.last:nth-child(even) td{background:#FFE9A8!important;
font-weight:700}
.tbl tr.last td:first-child{box-shadow:inset -4px 0 0 #B8891F}
"""

def _who(name):
    """عمود الطرف: صاحب السطر، وتحته الحساب المقابل بخطٍّ أهدأ (5.11.8)."""
    parts = [p for p in str(name or "").split("\n") if p.strip()]
    if not parts:
        return ""
    return _e(parts[0]) + "".join(
        f'<br><small style="color:#8a7a66">{_e(p)}</small>' for p in parts[1:])


def _bal_attr(date, n1, n2, b1, b2, t1, t2):
    """تاريخ السطر ورصيداه بعده وقبله (5.11.7) — بها يُعرض الكشف لأي فترةٍ
    على الجوال والجهاز مطفأ، برصيدٍ سابقٍ صحيح (`_STMT_OFF_JS`)."""
    return (f' data-d="{_e(date)}" data-b="'
            + _e(json.dumps([round(float(n1 or 0), 3), round(float(n2 or 0), 3),
                             round(float(b1 or 0), 3), round(float(b2 or 0), 3),
                             t1, t2], ensure_ascii=False)) + '"')


# 5.11.7: الجوال والجهاز مطفأ — اختيار فترةٍ (اليوم · الأسبوع · الشهر … أو من/
# إلى) يعرض الكشف المحفوظ لتلك الفترة بعينها: بالرصيد السابق وأرصدة آخرها
# وعدد حركاتها — كما يعرضه الجهاز تماماً، لا «أقرب صفحة».
_STMT_OFF_JS = r"""
(function(){if(!document.getElementById('mwoff'))return;var box=document.getElementById('stmtbox');if(!box)return;
 var sp=new URLSearchParams(location.search),f=sp.get('from')||'',t=sp.get('to')||'';
 var k=(f||t)?'custom':(sp.get('per')||'all');if(k!=='custom'&&k===(box.getAttribute('data-per')||'all'))return;
 function z(n){return (n<10?'0':'')+n;}function ds(d){return d.getFullYear()+'-'+z(d.getMonth()+1)+'-'+z(d.getDate());}
 var n=new Date(),T=new Date(n.getFullYear(),n.getMonth(),n.getDate()),a=null,b=null,y=T.getFullYear(),m=T.getMonth();
 if(k==='custom'){a=f||null;b=t||null;if(a&&b&&b<a){var x=a;a=b;b=x;}}
 else if(k==='today'){a=b=ds(T);}
 else if(k==='yesterday'){a=b=ds(new Date(y,m,T.getDate()-1));}
 else if(k==='week'){a=ds(new Date(y,m,T.getDate()-((((T.getDay()+6)%7)-5)%7+7)%7));b=ds(T);}
 else if(k==='month'){a=ds(new Date(y,m,1));b=ds(T);}
 else if(k==='prev_month'){a=ds(new Date(y,m-1,1));b=ds(new Date(y,m,0));}
 else if(k==='year'){a=ds(new Date(y,0,1));b=ds(T);}
 var tb=box.querySelector('table');if(!tb)return;
 [].forEach.call(tb.querySelectorAll('tr[data-s]:not([data-d])'),function(r){r.remove();});
 var shown=[],before=null;
 [].slice.call(tb.querySelectorAll('tr[data-d]')).forEach(function(r){var d=r.getAttribute('data-d');
  if(a&&d<a){before=r;r.remove();}else if(b&&d>b){r.remove();}else shown.push(r);});
 function B(r){try{return JSON.parse(r.getAttribute('data-b'))||[];}catch(_){return [];}}
 function bt(r){var c=r.querySelectorAll('td.bal');return [c[0]?c[0].textContent:'',c[1]?c[1].textContent:''];}
 var zz=(box.getAttribute('data-z')||'0|0').split('|'),op,fin;
 if(shown.length){var q=B(shown[0]);op=[q[2],q[3],q[4],q[5]];}
 else if(before){var q2=B(before),c2=bt(before);op=[q2[0],q2[1],c2[0],c2[1]];}
 else op=[0,0,zz[0],zz[1]];
 if(shown.length){var l=shown[shown.length-1],q3=B(l),c3=bt(l);fin=[q3[0],q3[1],c3[0],c3[1]];}else fin=op;
 var hd=tb.querySelector('tr'),ths=hd?hd.children:[];
 if(a&&hd){var pr=document.createElement('tr'),j=0;
  pr.setAttribute('data-s','رصيد سابق');pr.setAttribute('data-op','');
  for(var i=0;i<ths.length;i++){var td=document.createElement('td'),cl=ths[i].className||'';td.className=cl;
   if(i===0){td.className='n';td.textContent=a;}else if(i===1)td.textContent='رصيد سابق';else if(i===3)td.textContent='—';
   else if(/\bbal\b/.test(cl)){td.textContent=op[2+j];j++;}
   pr.appendChild(td);}
  hd.parentNode.insertBefore(pr,hd.nextSibling);}
 function side(v){return v>0?'مدين':v<0?'دائن':'—';}
 function nf(v){return (+v||0).toLocaleString('en-US',{minimumFractionDigits:2,maximumFractionDigits:2});}
 var span=(!a&&!b)?'كل الحركة':(a===b?a:(a||'البداية')+' ← '+(b||'اليوم'));
 var kp=document.querySelectorAll('.kpis .kpi');
 if(kp.length>=3){var v0=kp[0].querySelector('.v');if(v0&&v0.firstChild)v0.firstChild.nodeValue=fin[2]+' ';
  kp[0].querySelector('.s').textContent=side(fin[0]);
  kp[1].querySelector('.v').textContent=fin[3];kp[1].querySelector('.s').textContent='ريال · '+side(fin[1]);
  kp[2].querySelector('.v').textContent=String(shown.length);kp[2].querySelector('.s').textContent=span;}
 var pb=document.querySelector('[data-pk="bal"]');
 if(pb){var si=0,so=0;shown.forEach(function(r){try{var s=JSON.parse(r.getAttribute('data-sum')||'{}');
   si+=+s['مدين (جم)']||0;so+=+s['دائن (جم)']||0;}catch(_){}});
  pb.textContent='الرصيد '+fin[2]+' جم';
  var pi=document.querySelector('[data-pk="in"]'),po=document.querySelector('[data-pk="out"]');
  if(pi)pi.textContent='مدين '+nf(si);if(po)po.textContent='دائن '+nf(so);}
 [].forEach.call(document.querySelectorAll('.chips a.chip'),function(c){
  var h=new URL(c.href,location.href).searchParams.get('per');c.classList.toggle('on',k!=='custom'&&h===k);});
 [['from',a],['to',b]].forEach(function(p){var el=document.querySelector('input[name="'+p[0]+'"]');
  if(el){el.defaultValue=p[1]||'';el.value=p[1]||'';}});
 if(!shown.length){var e=document.getElementById('mnone');if(e){e.textContent='لا حركة في الفترة';e.style.display='';}}
})();
"""


_STMT_BOX_JS = r"""
(function(){var b=document.getElementById('stmtbox');if(!b)return;
 function mark(){var rs=b.querySelectorAll('tr[data-s]'),l=null,i;
  for(i=rs.length-1;i>=0;i--){if(rs[i].style.display!=='none'){l=rs[i];break;}}
  [].forEach.call(b.querySelectorAll('tr.last'),function(x){x.classList.remove('last');});
  if(l)l.classList.add('last');return l;}
 function go(page){b.scrollTop=b.scrollHeight;mark();
  if(page){var r=b.getBoundingClientRect();
   if(r.bottom>window.innerHeight||r.top<0){b.scrollIntoView({block:'end'});}}}
 go(false);
 window.addEventListener('load',function(){go(true);setTimeout(function(){go(false);},150);});
 var q=document.getElementById('mq'),op=document.getElementById('mop');
 function re(){setTimeout(function(){go(false);},0);}
 if(q)q.addEventListener('input',re);if(op)op.addEventListener('change',re);
})();
"""


# ══════════════════════════════════════════════════════════════════
#  أزرار التعديل والحذف لكل سطر (5.7.0) — في كشف الحساب وحركة المصنع
# ══════════════════════════════════════════════════════════════════

def _acts_ctx(conn, rows):
    """{رقم القيد: {kind, vat, rec}} لأسطر الصفحة — باستعلاماتٍ مجمّعة،
    فلا يُسأل عن كل سطرٍ وحده. الحكم النهائي عند الحفظ (`doc_delete`)."""
    if not ops_enabled(conn) or edits_locked(conn):
        return None
    inv_ids = {int(r["sid"]) for r in rows if r.get("src") == "invoices"
               and r.get("sid")}
    v_ids = {int(r["sid"]) for r in rows if r.get("src") == "vouchers"
             and r.get("sid")}
    eids = {int(r["eid"]) for r in rows if str(r.get("eid") or "").isdigit()}

    def grab(sql, ids):
        if not ids:
            return []
        ids = sorted(ids)
        return conn.execute(sql.format(",".join("?" * len(ids))),
                            ids).fetchall()
    invs = {r["id"]: r for r in grab(
        "SELECT id, kind, COALESCE(vat_applied,0) vat,"
        " COALESCE(trade,'sale') trade FROM invoices"
        " WHERE id IN ({})", inv_ids)}
    vs = {r["id"]: r["kind"] for r in grab(
        "SELECT id, kind FROM vouchers WHERE id IN ({})", v_ids)}
    try:
        reversed_ = {r[0] for r in grab(
            "SELECT src_entry_id FROM doc_reversals WHERE src_entry_id"
            " IN ({})", eids)}
    except Exception:
        reversed_ = set()
    out = {}
    for r in rows:
        eid = r.get("eid")
        if not str(eid or "").isdigit():
            continue
        eid = int(eid)
        src, sid = r.get("src"), r.get("sid")
        info = None
        if src == "invoices" and sid in invs and invs[sid]["kind"] in (
                "sale", "sale_return") and invs[sid]["trade"] == "purchase":
            # 5.12.74: فاتورة المشتريات — تُحذف من الرابط ولا تُعدَّل منه
            # (نموذج الرابط للمبيعات)، والحذف مسموحٌ ولو بضريبة: ليست فاتورتنا
            info = {"kind": ("purchase" if invs[sid]["kind"] == "sale_return"
                             else "purchase_return"), "vat": False,
                    "rec": sid}
        elif src == "invoices" and sid in invs and invs[sid]["kind"] in (
                "sale", "sale_return"):
            info = {"kind": invs[sid]["kind"], "vat": bool(invs[sid]["vat"]),
                    "rec": sid}
        elif src == "vouchers" and sid in vs:
            info = {"kind": vs[sid], "vat": False, "rec": sid}
        elif src in (None, "", "manual"):
            info = {"kind": "journal", "vat": False, "rec": eid}
        elif src == "fixing_ops":
            info = {"kind": "fixing", "vat": False, "rec": sid}
        if info:
            info["reversed"] = eid in reversed_
            out[eid] = info
    return out


def _row_acts(base, ctx, eid, no=""):
    """✎ تعديل و🗑 حذف (أو ↺ عكس للضريبية) لسطر مستند."""
    if not ctx or not str(eid or "").isdigit() or _year_view():
        return ""
    info = ctx.get(int(eid))
    if not info or info["reversed"]:
        return ""
    out = ""
    if info["kind"] in EDIT_KINDS:
        out += (f'<a class="btn sm gh" href="'
                f'{_e(_link(base, "/ops/" + info["kind"], edit=eid))}" '
                f'title="تعديل في مكانه برقمه">{icon("edit", 14)}'
                f'<span class="lbl">تعديل</span></a> ')
    if info["vat"]:
        out += (f'<button class="btn sm red" data-delx="{_e(eid)}" '
                f'data-rev="1" data-no="{_e(no)}" title="فاتورة ضريبية — '
                f'تُعكس بمرتجع">↺<span class="lbl"> عكس</span></button>')
    else:
        out += (f'<button class="btn sm red" data-delx="{_e(eid)}" '
                f'data-no="{_e(no)}" title="حذف وعكس القيد — ورقمه للمستند '
                f'التالي">{icon("trash", 14)}<span class="lbl">حذف</span>'
                f'</button>')
    return out


_ACTS_CSS = """
.tbl input.mg{width:18px;height:18px;margin:0 0 0 6px;vertical-align:middle;
accent-color:#A8822E}
.tbl .acts .btn{margin:1px 0}
@media (max-width:640px){.tbl .acts .lbl{display:none}
.tbl .acts .btn{padding:5px 7px}}
"""


_ACTS_JS = r"""
(function(){
 function nn(){return Date.now().toString(36)+Math.random().toString(36).slice(2,10);}
 function locked(r){if(r&&r.locked&&r.unlock){location.href=r.unlock+'?next='+
  encodeURIComponent(location.pathname+location.search);return true;}return false;}
 document.addEventListener('click',function(e){
  var b=e.target.closest?e.target.closest('[data-delx]'):null;if(!b)return;
  e.preventDefault();var rev=b.getAttribute('data-rev')==='1',
   no=b.getAttribute('data-no')||'';
  MW.confirm(rev?'عكس الفاتورة الضريبية':'حذف وعكس القيد',rev?
   ('الفاتورة '+no+' ضريبية — لا تُحذف نظاماً.\nتُعكس بمرتجعٍ يشير إليها،'+
    ' وتبقى هي برقمها.'):
   ('حذف '+no+' نهائياً؟\nيُعكس قيده كاملاً (الأرصدة والأطقم وصندوق الكسر)'+
    '، ويختفي من الكشوف، وأول مستندٍ جديد من نوعه يأخذ رقمه.'))
  .then(function(y){if(!y)return;b.disabled=true;
   MW.post('/api/delete',{eid:+b.getAttribute('data-delx'),reverse:rev,
    nonce:nn()}).then(function(r){if(locked(r))return;
    if(!r.ok){b.disabled=false;MW.toast(r.error||'تعذّر',false);return;}
    if(r.queued){MW.toast(r.msg,true);var tr=b.closest('tr');if(tr)tr.style.opacity='.4';return;}
    MW.toast(r.msg,true);setTimeout(function(){location.reload();},1100);});});});
 var mg=document.getElementById('mgbtn');if(!mg)return;
 function sel(){return Array.prototype.slice.call(
  document.querySelectorAll('input.mg:checked'));}
 document.addEventListener('change',function(e){var t=e.target;
  if(!t.classList||!t.classList.contains('mg'))return;var n=sel().length;
  mg.style.display=n>=2?'':'none';mg.textContent='⧉ دمج المحدد ('+n+')';});
 mg.onclick=function(){var s=sel(),ks={};
  s.forEach(function(x){ks[x.getAttribute('data-k')]=1;});
  if(Object.keys(ks).length>1){MW.toast('الدمج لفواتير من نوعٍ واحد: مبيعات '+
   'مع مبيعات أو مرتجع مع مرتجع',false);return;}
  var nos=s.map(function(x){return x.getAttribute('data-no');});
  MW.confirm('دمج الفواتير','دمج '+nos.join('، ')+' في أقدمها؟\nتنتقل إليها '+
   'الأطقم كلها بأوزانها وأجورها، وتُلغى الأخرى ويأخذ رقمَها أولُ فاتورةٍ'+
   ' جديدة من نوعها.').then(function(y){if(!y)return;mg.disabled=true;
   MW.post('/api/merge',{ids:s.map(function(x){return +x.getAttribute('data-id');}),
    nonce:nn()}).then(function(r){if(locked(r))return;mg.disabled=false;
    if(!r.ok){MW.toast(r.error||'تعذّر الدمج',false);return;}
    MW.toast(r.msg,true);if(r.queued)return;
    setTimeout(function(){location.reload();},1300);});});};
})();
"""


# ══════════════════════════════════════════════════════════════════
#  حركة المصنع — لوحاتٌ بالأنواع، ثم سجلّ النوع المختار
# ══════════════════════════════════════════════════════════════════

MOVES_TITLE = "الفواتير والحركة"    # 5.7.4: كان «حركة المصنع»

MOVE_KINDS = (("supply", "الوارد"), ("sale", "المبيعات"),
              ("sale_return", "المرتجعات"), ("purchase", "المشتريات"),
              ("purchase_return", "مرتجع المشتريات"), ("receipt", "القبض"),
              ("payment", "الصرف"), ("manual", "القيود اليومية"),
              ("other", "أخرى"), ("all", "الكل"))
# 5.12.106: التسكيرات وفواقد الورشة وما سواهما لوحةٌ واحدة «أخرى» — كل
# عمليةٍ فيها باسمها (مبيعات تسكير · فواقد الورشة …) وتُفرز به
# 5.12.108: و«المشتريات» ومرتجعها للذهب وحده — فالنقدية (شاشة «المشتريات»
# بالريال) هنا باسمها «مشتريات نقدية» و«مرتجع مشتريات نقدية»
MOVE_MERGED = {"other": ("cash_purchase", "cash_purchase_return", "fixing",
                         "workshop", "other")}
_MOVE_OLD = {"fixing": "other", "workshop": "other"}   # روابط محفوظة قديمة

# البحث في الكشف — و5.8.6: «فرز» بالعملية (مبيعات · مرتجع · قبض · صرف · …):
# قائمةٌ تُبنى من عمليات الكشف نفسه (`data-op`) بعددها، والمعروض يُجمع تحتها
# (`data-sum` لكل صف) — والبحث والفرز معاً
_SEARCH_JS = r"""
(function(){var q=document.getElementById('mq'),op=document.getElementById('mop');
 if(!q&&!op)return;var rows=[].slice.call(document.querySelectorAll('tr[data-s]'));
 if(op){var cnt={},order=[];rows.forEach(function(r){var o=r.getAttribute('data-op');
   if(!o)return;if(!(o in cnt)){cnt[o]=0;order.push(o);}cnt[o]++;});
  order.sort(function(a,b){return cnt[b]-cnt[a];});
  op.innerHTML='<option value="">فرز: كل العمليات</option>'+order.map(function(o){
   return '<option value="'+MW.esc(o)+'">'+MW.esc(o)+' ('+cnt[o]+')</option>';}).join('');
  if(!order.length)op.style.display='none';}
 function fmt(k,v){return MW.fmt(v);}
 function apply(){var v=q?q.value.trim().toLowerCase():'',o=op?op.value:'',n=0,sum={},keys=[];
  rows.forEach(function(r){var ro=r.getAttribute('data-op')||'';
   var hit=(!v||(r.getAttribute('data-s')||'').indexOf(v)>=0)&&(!o||ro===o);
   r.style.display=hit?'':'none';if(!hit)return;n++;
   var js=r.getAttribute('data-sum');if(!js||!o)return;
   try{var d=JSON.parse(js);Object.keys(d).forEach(function(k){if(!(k in sum)){sum[k]=0;keys.push(k);}
    sum[k]+=+d[k]||0;});}catch(_){}});
  var e=document.getElementById('mnone');if(e)e.style.display=n?'none':'';
  var b=document.getElementById('mopsum');if(b){if(!o){b.style.display='none';return;}
   b.style.display='';b.innerHTML='<b>'+MW.esc(o)+'</b>: '+n+' حركة'+keys.map(function(k){
    return ' · '+MW.esc(k)+' <b class="n">'+fmt(k,sum[k])+'</b>';}).join('')+
    '<br><small>الرصيد في الجدول رصيد الكشف كاملاً — والمجموع هنا للعمليات المعروضة وحدها</small>';}}
 if(q)q.addEventListener('input',apply);if(op)op.addEventListener('change',apply);
})();
"""


def _op_filter():
    """قائمة «فرز» بالعملية وسطر مجموعها — بجانب البحث في الكشف (5.8.6)."""
    return ('<select id="mop" title="فرز الكشف بالعملية" style="max-width:'
            '220px"><option value="">فرز: كل العمليات</option></select>')


_OPSUM = ('<div id="mopsum" class="msg info" style="display:none;margin:0 0 '
          '8px"></div>')


def _gv(v18):
    """وزنٌ مخزَّن (مكافئ 18) رقماً بعيار العرض — لمجموع «فرز»."""
    from services import karat_view as kv
    return kv.g(float(v18 or 0))


def _sum_attr(d):
    """`data-sum` لصفٍّ: {اسم العمود: قيمته} للمجموع تحت «فرز»."""
    d = {k: round(float(v or 0), 3) for k, v in d.items() if v}
    return (f' data-sum="{_e(json.dumps(d, ensure_ascii=False))}"'
            if d else "")


def _inv_group(d):
    """مستند فاتورة: مبيعات أو مرتجع — أو مشتريات من شاشتها (5.12.74)."""
    return d["group"] in ("sale", "sale_return") or (
        d["group"] in ("purchase", "purchase_return")
        and d.get("src") == "invoices")


def _amount_txt(d):
    det = d.get("detail") or {}
    g = d["group"]
    if _inv_group(d) and det:
        return f'أجور {_m(det.get("wages"))}'
    if g in ("receipt", "payment") and det:
        ks = " · ".join(f'عيار {k["karat"]}: {_m(k["weight"])}'
                        for k in det.get("karats") or [])
        cash = f'{_m(det["cash"])} ريال' if det.get("cash") else ""
        return " · ".join(x for x in (ks, cash) + _voucher_extras(det)
                          if x) or "—"
    return f'{_m(d["cash"])} ريال' if d.get("cash") else "—"


def _voucher_extras(det):
    """5.12.82: فرق الصافي والخصم المسموح في سطر السند — كما في قالبه."""
    out = []
    nd = float(det.get("net_diff") or 0)
    if abs(nd) > 0.004:
        out.append(f'فرق الصافي {_m(abs(nd))} ريال'
                   f' ({"زيادة" if nd > 0 else "تخفيض"})')
    if float(det.get("disc_cash") or 0) > 0.004:
        out.append(f'خصم مسموح {_m(det["disc_cash"])} ريال')
    if float(det.get("disc_gold") or 0) > 0.0004:
        out.append(f'خصم مسموح وزناً {_w(det["disc_gold"])} {_unit()}')
    return tuple(out)


def _amount_val(d):
    """5.11.15: رقم عمود «الأجور / النقد» وحده — لصفّ الإجمالي في كل قسم."""
    det = d.get("detail") or {}
    g = d["group"]
    if _inv_group(d) and det:
        v = det.get("wages")
    elif g in ("receipt", "payment") and det:
        v = det.get("cash")
    else:
        v = d.get("cash")
    return round(float(v or 0), 2)


# 5.12.72: قيدٌ بلا فاتورةٍ ولا سند (يومي · فواقد الورشة · أخرى) يُعرض
# بطرفيه: المدين والدائن — لا بحسابٍ واحدٍ منه
_SIDES_GROUPS = ("manual", "workshop", "other")
# وعمود «البيان»: بيان المستخدم، وإلا وصف القيد لما وصفه بيانٌ بطبيعته
_DESC_GROUPS = ("supply", "manual", "workshop", "other", "cash_purchase",
                "cash_purchase_return")
MOVES_DEFAULT = "today"

_MOVES_CSS = """
.tbl td.bn{min-width:150px;max-width:300px;white-space:normal;
color:var(--muted);font-size:13px;line-height:1.6}
.sides{display:grid;gap:2px;min-width:160px}.sides small{display:inline-block;min-width:34px;
color:var(--muted);font-weight:400}
"""


def _sides_html(sides, cap=3):
    """«مدين: …» و«دائن: …» — أسماء الحسابات في كل طرف."""
    out = []
    for key, label in (("debit", "مدين"), ("credit", "دائن")):
        names = list(sides.get(key) or [])
        if not names:
            continue
        txt = "، ".join(names[:cap])
        if len(names) > cap:
            txt += f" (+{len(names) - cap})"
        out.append(f'<span><small>{label}</small> <b>{_e(txt)}</b></span>')
    return f'<div class="sides">{"".join(out)}</div>' if out else ""


def _move_note(d):
    """نص عمود «البيان» لسطر في حركة المصنع."""
    note = (d.get("note") or "").strip()
    if note:
        return note
    if d.get("group") in _DESC_GROUPS:
        return (d.get("desc") or "").strip()
    return ""


def moves_page(conn, base, csrf, query):
    from models import day_feed
    g = _MOVE_OLD.get(query.get("g"), query.get("g"))
    g = g if g in dict(MOVE_KINDS) else ""
    # 5.12.72: تُفتح على **اليوم** (كانت «كل الحركة» منذ 5.7.3) — وبقية
    # الفترات بأزرارها؛ الأحدث أولاً، وآخر LATEST_ROWS مستنداً
    d1, d2, key = _period(query, MOVES_DEFAULT)
    data = day_feed.period(conn, d1, d2, MOVE_MERGED.get(g, g or "all"),
                           limit=(LATEST_ROWS if key == "all" else 1500)
                           if g else 1)
    counts = dict(data["counts"])
    total = sum(counts.values())
    for k, parts in MOVE_MERGED.items():
        counts[k] = sum(counts.get(p, 0) for p in parts)
    tiles = "".join(
        f'<a class="tile{" main" if k == g else ""}" style="min-height:118px"'
        f' href="{_e(_link(base, "/moves", g=k, per=key if key not in ("custom", MOVES_DEFAULT) else None, **({"from": d1, "to": d2} if key == "custom" else {})))}">'
        f'{icon(k, 32)}<b>{_e(t)}</b><span class="n">'
        f'{total if k == "all" else counts.get(k, 0)}</span></a>'
        for k, t in MOVE_KINDS)
    keep = {"g": g}
    head = (f'<div class="ptitle"><h2>{icon("moves", 22)}{MOVES_TITLE}</h2>'
            f'<span class="hint">{_e(_span(d1, d2))} — اختر نوعاً يظهر '
            f'سجلّه</span></div>'
            + _period_bar(base, "/moves", key, d1, d2, keep)
            + f'<div class="tiles" style="grid-template-columns:repeat('
              f'auto-fill,minmax(150px,1fr));margin-bottom:16px">{tiles}</div>')
    if not g:
        return frame(base, "moves", MOVES_TITLE, head, csrf)
    u = _e(_unit())
    docs = data["docs"]
    actx = _acts_ctx(conn, docs)
    title = dict(MOVE_KINDS)[g]
    tw = round(sum(float(d.get("weight") or 0) for d in docs), 3)
    rows = []
    for d in docs:
        det = d.get("detail") or {}
        keys = [d["no"], d.get("party"), d.get("op"), d.get("desc"),
                d.get("note")]
        sides = d.get("sides") if d["group"] in _SIDES_GROUPS else None
        for side in (sides or {}).values():
            keys += side
        for m in det.get("models") or []:
            keys.append(m["model"])
            keys += [i["wo"] for i in m["items"]]
        s = " ".join(str(x) for x in keys if x).lower()
        sets = (f'<span class="pill">{det["n_sets"]} طقم</span>'
                if det.get("n_sets") else "")
        rev = (f' <span class="pill sale_return">عُكس بـ '
               f'{_e(d["reversed_by"])}</span>' if d.get("reversed_by")
               else "")
        w = float(d.get("weight") or 0)
        rows.append(
            f'<tr data-s="{_e(s)}" data-op="{_e(d.get("op") or "")}"'
            + _sum_attr({"الوزن": _gv(w)}) + f'><td class="n">{_e(d.get("date"))}'
            f'<br><small>{_e(d.get("time") or "")}</small></td>'
            f'<td><span class="pill {_e(d["group"])}">{_e(d.get("op") or "")}'
            f'</span></td><td class="n">{_e(d["no"])}</td>'
            f'<td>{_sides_html(sides) if sides else ""}'
            + ("" if sides and (sides.get("debit") or sides.get("credit"))
               else f'<b>{_e(d.get("party") or d.get("desc") or "—")}</b>')
            + f'{rev}</td><td class="bn">{_e(_move_note(d)) or "—"}</td>'
            f'<td class="n" data-v="{_gv(w)}">{_w(w) + " " + u if w else "—"} {sets}</td>'
            + (f'<td data-v="{_amount_val(d)}">' if g != "all" else '<td>')
            + f'{_e(_amount_txt(d))}</td>'
            f'<td class="acts">{_doc_links(base, d.get("src"), d.get("sid"), d.get("eid"))}'
            f' {_row_acts(base, actx, d.get("eid"), d.get("no"))}'
            f'</td></tr>')
    body = (f'<div class="panel"><h3>{icon(g, 20)}{_e(title)} — '
            f'{_e(_span(d1, d2))}<span class="pill">{len(docs)} عملية</span>'
            f'<span class="pill">{_w(tw)} {u}</span><span class="sp"></span>'
            f'{_op_filter()}'
            f'<input id="mq" placeholder="ابحث بالطرف أو الرقم أو الباركود'
            f'…" style="min-width:240px"></h3>' + _OPSUM
            + ('<div class="scroll"><table class="tbl"><tr><th>التاريخ</th>'
               '<th>العملية</th><th>المستند</th><th>الطرف</th>'
               '<th>البيان</th>'
               '<th class="n">الوزن</th><th>الأجور / النقد</th><th></th></tr>'
               + "".join(rows) + '</table></div>'
               '<div id="mnone" class="empty" style="display:none">لا نتائج'
               '</div>' + _more_note(max(0, int(
                   (data.get("count") if g == "all"
                    else counts.get(g)) or 0)
                   - len(docs))) if rows else
               f'<div class="empty">لا {_e(title)} في {_e(_span(d1, d2))}'
               '</div>') + '</div>')
    return frame(base, "moves", f"{MOVES_TITLE} — {title}", head + body, csrf,
                 css=_ACTS_CSS + _MOVES_CSS, js=_SEARCH_JS + _ACTS_JS)


# ══════════════════════════════════════════════════════════════════
#  كشف حساب — يُكتب الاسم فيظهر كشفه
# ══════════════════════════════════════════════════════════════════

_STMT_JS = r"""
(function(){var i=document.getElementById('sacc');if(!i)return;
 MW.ac(i,'/api/acc',function(r){if(r){var u=new URL(location.href);
  u.searchParams.delete('code');u.searchParams.set('acc',r.id);
  location.href=u.toString();}});i.focus();})();
"""


def _stmt_trs(conn, base, rows, shown, hidden, merge=True):
    """صفوف الكشف بأعمدته: مدين/دائن/رصيد ذهباً ونقداً — مشتركة بين كشف
    الحساب و«تفصيلي» الصناديق ولوحة الأرباح (5.12.61). يعيد (الصفوف، عدد
    فواتير الدمج)."""
    actx = _acts_ctx(conn, [r for r in shown if r.get("op") != "رصيد سابق"])
    n_mg = 0
    trs = []
    for i, r in enumerate(shown):
        pv = rows[hidden + i - 1] if hidden + i > 0 else None
        pg, pc = (pv["gbal"], pv["cbal"]) if pv else (0.0, 0.0)
        bd = _bal_attr(r["date"], _gv(r["gbal"]), r["cbal"], _gv(pg), pc,
                       _w(pg), _m(pc))
        s = " ".join(str(x) for x in (r.get("doc_no"), r.get("op"),
                                      r.get("name"), r.get("desc")) if x)
        acts = ("" if r.get("op") == "رصيد سابق" else
                _doc_links(base, r.get("src"), r.get("sid"), r.get("eid"))
                + " " + _row_acts(base, actx, r.get("eid"), r.get("doc_no")))
        # 5.7.0: فواتير البيع (أو المرتجع) غير الضريبية تُختار للدمج
        info = (actx or {}).get(int(r["eid"])) if str(
            r.get("eid") or "").isdigit() else None
        mg = ""
        if merge and info and info["kind"] in ("sale", "sale_return") \
                and not info["vat"] and not info["reversed"]:
            n_mg += 1
            mg = (f'<input type="checkbox" class="mg" data-id="'
                  f'{_e(info["rec"])}" data-k="{_e(info["kind"])}" data-no="'
                  f'{_e(r.get("doc_no") or "")}" title="اختر للدمج">')
        prev = r.get("op") == "رصيد سابق"
        trs.append(
            f'<tr data-s="{_e(s.lower())}" data-op="'
            f'{"" if prev else _e(r.get("op") or "")}"'
            + ("" if prev else bd)
            + ("" if prev else _sum_attr({
                "مدين ذهب": _gv(r["gd"]), "دائن ذهب": _gv(r["gc"]),
                "مدين نقد": r["cd"], "دائن نقد": r["cc"]}))
            + f'><td class="n">{mg}{_e(r["date"])}</td>'
            f'<td>{_e(r.get("op") or "")}</td><td class="n">'
            f'{_e(r.get("doc_no") or "")}</td><td>{_who(r.get("name"))}'
            + (f'<br><small class="note">{_e(r["desc"])}</small>'
               if r.get("desc") else "") + '</td>'
            # 5.7.5: عمودا الرصيد مظلّلان تظليلاً هادئاً — يُعرف بهما الرصيد
            + "".join(
                f'<td class="n{c}">{v}</td>' for v, c in (
                    (_w(r["gd"]) if r["gd"] else "", ""),
                    (_w(r["gc"]) if r["gc"] else "", ""),
                    (_w(r["gbal"]), " bal"),
                    (_m(r["cd"]) if r["cd"] else "", ""),
                    (_m(r["cc"]) if r["cc"] else "", ""),
                    (_m(r["cbal"]), " bal")))
            + f'<td class="acts">{acts}</td></tr>')
    return trs, n_mg


def _stmt_kpis(rows, d1, d2, gacts=""):
    """لوحات رصيد الذهب والنقد وعدد الحركات — `_STMT_OFF_JS` يحدّثها
    على الجوال والجهاز مطفأ، فبنيتها واحدة في كل كشف."""
    u = _e(_unit())
    gb = rows[-1]["gbal"] if rows else 0.0
    cb = rows[-1]["cbal"] if rows else 0.0
    return (f'<div class="kpis"><div class="kpi gold"><div class="k">رصيد '
            f'الذهب</div><div class="v">{_w(gb)} <small>{u}</small></div>'
            f'<div class="s">{"مدين" if gb > 0 else "دائن" if gb < 0 else "—"}'
            f'</div>{gacts}</div><div class="kpi"><div class="k">رصيد النقد'
            f'</div><div class="v">{_m(cb)}</div><div class="s">ريال · '
            f'{"مدين" if cb > 0 else "دائن" if cb < 0 else "—"}</div></div>'
            f'<div class="kpi"><div class="k">الحركات</div><div class="v">'
            f'{max(0, len(rows) - (1 if rows and rows[0].get("op") == "رصيد سابق" else 0))}'
            f'</div><div class="s">{_e(_span(d1, d2))}</div></div></div>')


def _stmt_table(title, key, trs, hidden, mg_btn="", who="الطرف / البيان"):
    """جدول الكشف: التاريخ · العملية · المستند · الطرف · مدين/دائن/رصيد
    الذهب · مدين/دائن/رصيد النقد — في صندوقٍ يُفتح على آخر الحركات."""
    u = _e(_unit())
    if not trs:
        return '<div class="empty">لا حركة في الفترة</div>'
    return (f'<div class="panel"><h3>{title}<span class="pill">'
            f'الأحدث في الأسفل</span><span class="sp">'
            f'</span>{mg_btn}{_op_filter()}<input id="mq" placeholder="ابحث'
            f' في الكشف…" style="min-width:220px"></h3>{_OPSUM}'
            f'{_older_note(hidden)}<div class="scroll stmtbox" id="stmtbox"'
            f' data-per="{_e(key)}" data-z="{_e(_w(0))}|{_e(_m(0))}">'
            f'<table '
            f'class="tbl"><tr><th>التاريخ</th><th>العملية</th><th>المستند'
            f'</th><th>{_e(who)}</th><th class="n">مدين ذهب</th>'
            f'<th class="n">دائن ذهب</th><th class="n bal">رصيد ذهب ({u})</th>'
            f'<th class="n">مدين نقد</th><th class="n">دائن نقد</th>'
            f'<th class="n bal">رصيد نقد</th><th></th></tr>' + "".join(trs)
            + '</table></div><div id="mnone" class="empty" style="display:'
              'none">لا نتائج</div></div>')


def _stmt_link(conn, base, code):
    """رابط كشف الحساب برقمه الداخلي — **رابطٌ واحد** من كل موضع.

    5.12.122: «الصناديق» كانت تفتح الكشف برقم الحساب (`code=`) وغيرُها برقمه
    الداخلي (`acc=`): رابطان لكشفٍ واحد، والمحفوظ المحدَّث على الجوال هو الثاني
    — فيُفتح من الصناديق والجهاز مطفأ كشفٌ قديم من آخر زيارة، أو صفحة البحث."""
    r = conn.execute("SELECT id FROM accounts WHERE code=?",
                     (code,)).fetchone()
    return (_link(base, "/stmt", acc=r["id"]) if r else
            _link(base, "/stmt", code=code))


def stmt_page(conn, base, csrf, query):
    from models import journal
    from models.accounts import subtree_ids
    acc = None
    a = str(query.get("acc") or "").strip()
    c = str(query.get("code") or "").strip()[:20]
    if a.isdigit():
        acc = conn.execute("SELECT * FROM accounts WHERE id=?",
                           (int(a),)).fetchone()
    elif c:
        acc = conn.execute("SELECT * FROM accounts WHERE code=?",
                           (c,)).fetchone()
    d1, d2, key = _period(query, "all")
    keep = {"acc": acc["id"]} if acc else {}
    head = (f'<div class="ptitle"><h2>{icon("stmt", 22)}كشف حساب</h2>'
            f'<span class="hint">اكتب أول حروف الاسم واختره من القائمة</span>'
            f'</div><div class="panel"><div class="fl" style="margin:0">'
            f'<label class="ac" style="flex:1 1 340px">الحساب أو الجهة<input '
            f'id="sacc" autocomplete="off" placeholder="اسم العميل أو المورد '
            f'أو رقم الحساب…" value="{_e(acc["name"] if acc else "")}">'
            f'</label></div></div>')
    if acc is None:
        return frame(base, "stmt", "كشف حساب", head + (
            '<div class="empty">اكتب اسم الحساب أعلاه — تظهر الأسماء '
            'المتقاربة من أول حرف</div>'), csrf, js=_STMT_JS)
    ids = subtree_ids(conn, acc["id"]) if not acc["is_postable"] \
        else [acc["id"]]
    rows = journal.statement(conn, ids if len(ids) > 1 else acc["id"],
                             d1, d2)
    u = _e(_unit())
    shown, hidden = _chrono(rows)          # 5.11.3: الأقدم أعلى · الأحدث أسفل
    trs, n_mg = _stmt_trs(conn, base, rows, shown, hidden)
    gb = rows[-1]["gbal"] if rows else 0.0
    cb = rows[-1]["cbal"] if rows else 0.0
    # 5.12.57: «عرض» في لوحة رصيد الذهب — ما بقي عند الجهة من أطقم: صورها
    # (قالب «الصافي» في تحليل المبيعات) أو تقريرٌ بأرقام باركودها وأوزانها
    gacts = ""
    ent = conn.execute("SELECT id, name FROM entities WHERE account_id=?"
                       " AND is_deleted=0"
                       " AND COALESCE(entity_type,'')<>'internal'"
                       " ORDER BY id LIMIT 1",
                       (acc["id"],)).fetchone()
    if ent:
        _to = d2 or ""
        ph = _link(base, f"/doc/panel_photos/{ent['id']}", p="net_sold",
                   m="1", to=_to, t=f"{_w(gb)} {u}",
                   ti=f"المتبقي عند {ent['name']}")
        rp = _link(base, f"/doc/customer_analytics/{ent['id']}",
                   vis="net_sold", exp="net_sold", m="net_sold", to=_to,
                   mode="detail")
        gacts = (f'<div class="kacts"><span>عرض:</span>'
                 f'<a class="btn sm gh" target="_blank" rel="noopener" href="'
                 f'{_e(ph)}" title="صور ما بقي عند {_e(ent["name"])}">🖼 صور</a>'
                 f'<a class="btn sm gh" target="_blank" rel="noopener" href="'
                 f'{_e(rp)}" title="تقرير بأرقام الباركود المتبقية عنده">'
                 f'📋 تقرير</a></div>')
    kp = _stmt_kpis(rows, d1, d2, gacts)
    mg_btn = ('<button class="btn sm gold" id="mgbtn" style="display:none">'
              '⧉ دمج المحدد</button>' if n_mg >= 2 else "")
    table = _stmt_table(
        f'{icon("stmt", 20)}{_e(acc["name"])}<span class="pill">'
        f'{_e(acc["code"])}</span>', key, trs, hidden, mg_btn)
    inner = (head + _period_bar(base, "/stmt", key, d1, d2, keep) + kp
             + table)
    return frame(base, "stmt", f"كشف حساب — {acc['name']}", inner, csrf,
                 css=_ACTS_CSS + _STMT_BOX_CSS,
                 js=_STMT_OFF_JS + _STMT_JS + _SEARCH_JS + _ACTS_JS
                 + _STMT_BOX_JS)


# ══════════════════════════════════════════════════════════════════
#  تحليل مبيعات العملاء (5.7.5) — شاشة البرنامج نفسها بكل ما فيها:
#  العميل · من/إلى · العيار · «تحديث اللوحات» تفصيلي/تقرير · «فرز» ·
#  أربع لوحات تحت كلٍّ جدولها (إخفاء/إظهار) · الرصيد المتبقي · الطباعة
# ══════════════════════════════════════════════════════════════════

AN_TITLE = "تحليل مبيعات العملاء"
AGES_TITLE = "أعمار وربحية الموديل"          # 5.12.90 (services/ages_web.py)
AN_BUY = "/analytics/buy"       # 5.12.142: قسم المشتريات — مسارٌ وحده
AN_KEYS = ("sales", "returns", "net_sold", "collection")
_NC = ' class="n"'

_AN_CSS = """
.anf{display:flex;gap:10px;flex-wrap:wrap;align-items:flex-end}
.anf label{display:flex;flex-direction:column;gap:5px;font-size:13px;
color:var(--muted)}
.anf input,.anf select{padding:9px 10px;border:1px solid var(--line);
border-radius:10px;font:inherit;font-size:14px;background:#fff;color:var(--ink)}
.anf .cust{flex:1 1 260px}
.anf .cust input{width:100%}
.anf .msort{display:flex;gap:6px;flex-wrap:wrap;align-items:center;
font-size:13px;color:var(--ink)}
.anf .msort span{color:var(--muted)}
.anf .msort label{flex-direction:row;align-items:center;gap:5px;
background:#F8F3E8;border:1px solid var(--line);border-radius:9px;
padding:6px 9px;color:var(--ink);cursor:pointer}
.anseg{display:grid;grid-template-columns:1fr 1fr;gap:10px;margin:0 0 14px}
.anseg a{display:flex;align-items:center;justify-content:center;gap:9px;
padding:12px 10px;border-radius:16px;background:#fff;border:1px solid
var(--line);text-decoration:none;color:var(--brown);font-size:16px}
.anseg a .ic{color:var(--gold)}
.anseg a.on{background:var(--brown);border-color:var(--brown);color:#fff}
.anseg a.on .ic{color:#f0d78f}
.ancols{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:12px;
align-items:start}
.ancols.rep{grid-template-columns:repeat(3,minmax(0,1fr))}
.ancol{background:var(--card);border:1px solid var(--line);border-radius:16px;
padding:12px;box-shadow:0 1px 2px rgba(60,40,10,.04);min-width:0}
.anbox{background:linear-gradient(180deg,#FFFDF7,#FFF6E2);
border:1px solid #E9D59F;border-radius:13px;padding:12px 10px;text-align:center;
min-height:84px;display:flex;flex-direction:column;justify-content:center;gap:6px}
.anbox .t{font-size:14px;color:var(--brown);font-weight:700}
.anbox .v{font-size:19px;font-weight:700;color:var(--ink);direction:ltr;
font-variant-numeric:tabular-nums}
.anbox .s{font-size:12px;color:var(--muted)}
.antog{width:100%;justify-content:center;margin:8px 0}
.anph{width:100%;justify-content:center;margin:8px 0 0}
.ancol td.at{font-weight:700;font-size:12.5px}
.ancol td.at.in{color:#1e7b45}
.ancol td.at.out{color:#a33131}
.ancol .tbl{font-size:13.5px}
.ancol .tbl td,.ancol .tbl th{padding:7px 6px}
.ancol tr.it td{font-weight:700}
.ancol tr.op td{color:#8a6a1e;font-weight:600}
.anrem{margin-top:14px;background:#2f2519;color:#fff;border-radius:14px;
padding:14px 16px;font-size:16px;font-weight:700;text-align:center;
line-height:1.7}
.anrem small{color:#EAD9AE;font-weight:600}
@media (max-width:1100px){.ancols,.ancols.rep{grid-template-columns:
repeat(2,minmax(0,1fr))}}
@media (max-width:640px){.ancols,.ancols.rep{grid-template-columns:1fr}
.anf .cust{flex-basis:100%}}
"""

_AN_JS = r"""
(function(){var i=document.getElementById('ancust');if(!i)return;
 var h=document.getElementById('anc');
 MW.ac(i,'/api/cust',function(r,typing){if(r){h.value=r.id;i.form.submit();}
  else if(typing){h.value='';}},function(){return i.getAttribute('data-s')?{s:'buy'}:{};});
 document.querySelectorAll('.antog').forEach(function(b){
  b.addEventListener('click',function(){var c=b.closest('.ancol'),
   t=c.querySelector('.anbody'),vis=t.style.display==='none';
   t.style.display=vis?'':'none';b.textContent=vis?'إخفاء الجدول':'إظهار الجدول';
   c.setAttribute('data-exp',vis?'1':'0');});});
 var pr=document.getElementById('anprint');
 if(pr)pr.addEventListener('click',function(e){e.preventDefault();
  var u=new URL(pr.href,location.href),exp=[];
  document.querySelectorAll('.ancol[data-exp="1"]').forEach(function(c){
   exp.push(c.getAttribute('data-k'));});
  u.searchParams.set('exp',exp.join(','));location.href=u.toString();});
})();
"""


def _an_default_from():
    """من: قبل ستة أشهر — كما تفتح شاشة البرنامج."""
    import calendar
    from datetime import date
    from services import year_db
    t = _today()
    y, m = t.year, t.month - 6
    if m < 1:
        y, m = y - 1, m + 12
    # 5.12.95: ولا يسبق بداية السنة المستقلة — كان النموذج يُرسل تاريخاً من
    # السنة السابقة فيُفتح تحليلُها هي بدل السنة الجارية
    return year_db.floor_day(
        date(y, m, min(t.day, calendar.monthrange(y, m)[1])).isoformat())


def search_customers(conn, q, limit=14, side="sale"):
    """جهات التحليل كقائمة البرنامج: العملاء الخارجيون وحدهم — وفي قسم
    المشتريات الموردون ومن سُجّلت له فاتورة مشتريات (5.12.142)."""
    if side == "purchase":
        from models import sales_analytics as sa
        ids = {r["id"] for r in sa.parties(conn, side)}
        return [r for r in search_parties(conn, q, limit=100000)
                if r["id"] in ids][:limit]
    out = search_parties(conn, q, limit=60, types=("customer",))
    if not out:
        return []
    ids = [r["id"] for r in out]
    internal = {r[0] for r in conn.execute(
        "SELECT id FROM entities WHERE COALESCE(is_internal,0)=1 AND id IN"
        f" ({','.join('?' * len(ids))})", ids)}
    return [r for r in out if r["id"] not in internal][:limit]


def analytics_page(conn, base, csrf, query, side="sale"):
    """5.12.142: القسمان كالبرنامج — `side`: المبيعات أو المشتريات."""
    from models import fiscal
    from models import sales_analytics as sa
    from services import gold_math
    from services import karat_view as kv
    cid = str(query.get("c") or "")
    buy = side == sa.BUY
    words = sa.SIDES[side]
    path = AN_BUY if buy else "/analytics"
    cust = conn.execute(
        "SELECT id, name, account_id FROM entities WHERE id=? AND"
        " is_deleted=0" + ("" if buy else " AND entity_type='customer'"),
        (int(cid),)).fetchone() if cid.isdigit() else None
    if buy and cust and cust["id"] not in {
            r["id"] for r in sa.parties(conn, side)}:
        cust = None
    d1 = _date(query.get("from")) or _an_default_from()
    d2 = _date(query.get("to")) or _today().isoformat()
    if d2 < d1:
        d1, d2 = d2, d1
    try:
        k = int(query.get("k") or 0)
    except (TypeError, ValueError):
        k = 0
    if k not in KARATS:
        k = int(kv.active() or 18)
    mode = "report" if query.get("mode") == "report" else "detail"
    report = mode == "report"
    # «فرز»: من النموذج إن أُرسل، وإلا آخر اختيارٍ حُفظ في البرنامج
    if query.get("mf"):
        merged = {x for x in sa.MERGEABLE if query.get("m_" + x)}
    else:
        saved = str(fiscal.get_setting(conn, sa.MERGE_PREF[side], "") or "")
        merged = {x for x in saved.split(",") if x in sa.MERGEABLE}
    panels = words["panels"]
    titles = dict(panels)
    sort = "".join(
        f'<label><input type="checkbox" name="m_{x}" value="1"'
        f'{" checked" if x in merged else ""}>{_e(titles[x])}</label>'
        for x in sa.MERGEABLE)
    kopts = "".join(f'<option value="{x}"{" selected" if x == k else ""}>'
                    f'عيار {x}</option>' for x in KARATS)
    form = (
        f'<form class="panel anf" method="get" action="{_e(base)}{path}">'
        f'<input type="hidden" name="c" id="anc" value="'
        f'{_e(cust["id"] if cust else "")}"><input type="hidden" name="mf"'
        f' value="1"><label class="ac cust">{words["party"]}<input id="ancust" '
        f'{"data-s=buy " if buy else ""}'
        f'autocomplete="off" placeholder="{words["pick"]}" value="'
        f'{_e(cust["name"] if cust else "")}"></label>'
        f'<label>من<input type="date" name="from" value="{_e(d1)}"></label>'
        f'<label>إلى<input type="date" name="to" value="{_e(d2)}"></label>'
        f'<label>العيارات<select name="k">{kopts}</select></label>'
        f'<label>العرض<select name="mode"><option value="detail"'
        f'{"" if report else " selected"}>تفصيلي — اللوحات وأرقام الباركود '
        f'والأوزان</option><option value="report"'
        f'{" selected" if report else ""}>{words["report_menu"]}'
        f'</option></select></label>'
        f'<div class="msort"><span>فرز (بلا تكرار):</span>{sort}</div>'
        f'<button class="btn">{icon("moves", 16)}تحديث اللوحات</button>'
        f'</form>')
    head = (f'<div class="ptitle"><h2>{icon("analytics", 22)}{AN_TITLE}'
            f'</h2><span class="hint">رقابة إدارية — كشاشة البرنامج '
            'تماماً</span></div><div class="anseg">' + "".join(
                f'<a class="{"on" if s == side else ""}" href="'
                f'{_e(_link(base, u))}">{icon(ic, 22)}'
                f'<b>{sa.SIDES[s]["tab"]}</b></a>'
                for s, u, ic in ((sa.SALE, "/analytics", "sale"),
                                 (sa.BUY, AN_BUY, "purchase"))) + '</div>')
    if cust is None:
        return frame(base, "analytics", AN_TITLE, head + form + (
            f'<div class="empty">اكتب اسم {words["party"]} أعلاه واختره — '
            'تظهر لوحاته الأربع وجداولها</div>'), csrf, css=_AN_CSS,
            js=_AN_JS)

    def g(v):
        return gold_math.from_base_karat(float(v or 0), k)
    p = sa.all_panels(conn, cust["id"], d1, d2, side)
    details = {key: sa.panel_details(conn, key, cust["id"], d1, d2,
                                     merged=key in merged, side=side)
               for key, _t in panels}
    # 5.11.3: المرتجعات — أين كل رقمٍ الآن: في الخزنة أم عند جهة
    places = ({} if report else
              sa.wo_places(conn, [d["wo"] for d in details["returns"]]))
    if report:
        p["net_sold"] = sa.report_net(p)
    coll = p["collection"]
    vals = {"sales": f"{_m(g(p['sales']['weight']))} جم {k}",
            "returns": f"{_m(g(p['returns']['weight']))} جم {k}",
            "net_sold": f"{_m(g(p['net_sold']['weight']))} جم {k}",
            "collection": f"ذهب {_m(g(coll['gold']))} · نقد "
                          f"{_m(coll['cash'])}"}
    subs = {"sales": f"{p['sales']['count']} فاتورة · أجور "
                     f"{_m(p['sales']['wages'])}",
            "returns": f"{p['returns']['count']} فاتورة · أجور "
                       f"{_m(p['returns']['wages'])}",
            "net_sold": (words["net_note"] if report else
                         f"{p['net_sold']['count']} باركود"),
            "collection": f"{coll['count']} {words['voucher']}"}
    if report:
        titles.update(words["report"])
    cols = []
    for key, _t in panels:
        if report and key == "collection":
            continue
        if key == "collection":
            heads = ["رقم السند", f"الذهب (جم {k})", "المبلغ (ريال)"]
            rows = [(d["wo"], _m(g(d["weight"])), _m(d.get("cash", 0)))
                    for d in details[key]]
        else:
            if key in merged:
                heads = ["الباركود (بلا تكرار)",
                         f"الوزن (جم {k})" if key == "net_sold"
                         else f"الوزن المقيد (جم {k})"]
            elif key == "net_sold":
                heads = ["الباركود", f"الوزن (جم {k})"]
            else:
                heads = ["الباركود", f"الوزن المقيد (جم {k})"]
            rows = [(d["wo"], _m(g(d["weight"]))) for d in details[key]]
            if key == "returns":
                heads = heads + ["الآن"]
                rows = [r + (places.get(str(r[0]), "—"),) for r in rows]
        trs = "".join(
            f'<tr class="{"it" if r[0] == sa.ITALIAN_LABEL else "op" if r[0] == sa.OPENING_LABEL else ""}"'
            + (f' title="{words["bulk_tip"]}"'
               if r[0] == sa.ITALIAN_LABEL else "")
            + '>' + "".join(
                f'<td class="{"at in" if v == "في الخزنة" else "at out"}">'
                f'{_e(v)}</td>' if (key == "returns" and j == 2 and v != "—")
                else f'<td{_NC if j else ""}>{_e(v)}</td>'
                for j, v in enumerate(r)) + '</tr>'
            for r in rows)
        table = (f'<div class="scroll"><table class="tbl"><tr>'
                 + "".join(f'<th{_NC if j and h != "الآن" else ""}>{_e(h)}'
                           '</th>' for j, h in enumerate(heads))
                 + f'</tr>{trs}'
                 '</table></div>' if trs else
                 '<div class="empty" style="padding:14px">لا شيء في الفترة'
                 '</div>')
        photos = ""
        if not report and key != "collection":
            # 5.11.3: «عرض الصور» — صور موديلات أرقام جدول هذه اللوحة وحده
            purl = _link(base, f"/doc/panel_photos/{cust['id']}", **{
                "p": key, "from": d1, "to": d2, "k": k,
                "m": "1" if key in merged else "", "t": vals[key],
                "s": "buy" if buy else ""})
            photos = (f'<a class="btn sm gold anph" href="{_e(purl)}">'
                      f'🖼 عرض الصور</a>')
        body = ("" if report else
                f'{photos}<button type="button" class="btn sm gh antog">'
                f'إخفاء الجدول</button><div class="anbody">{table}</div>')
        cols.append(
            f'<section class="ancol" data-k="{key}" data-exp="'
            f'{"0" if report else "1"}"><div class="anbox"><div class="t">'
            f'{_e(titles[key])}</div><div class="v">{_e(vals[key])}</div>'
            f'<div class="s">{_e(subs[key])}</div></div>{body}</section>')
    # الرصيد المتبقي = رصيد حساب العميل في الدليل (كالبرنامج)
    gb, cb = sa.balance(conn, cust["id"])
    text, state = sa.balance_text(g(gb), cb, k, side, fmt=_m)
    rem = (f'<div class="anrem">{_e(text)}'
           + (f' <small>({state})</small>' if state else "") + '</div>')
    visible = [key for key, _t in panels
               if not (report and key == "collection")]
    plink = _link(base, f"/doc/customer_analytics/{cust['id']}", **{
        "from": d1, "to": d2, "k": k, "mode": mode,
        "m": ",".join(x for x in sa.MERGEABLE if x in merged),
        "vis": ",".join(visible),
        "exp": "" if report else ",".join(visible),
        "s": "buy" if buy else ""})
    bar = (f'<div class="ptitle" style="margin-top:4px"><h2 style="font-size:'
           f'17px">{icon("customers", 20)}{_e(cust["name"])}</h2><span '
           f'class="hint">{_e(d1)} ← {_e(d2)} · عيار {k} · '
           f'{"تقرير" if report else "تفصيلي"}</span><span class="sp"></span>'
           f'<a class="btn gold" id="anprint" href="{_e(plink)}">🖨 طباعة '
           f'تقرير {words["party"]}</a><a class="btn gh" href="'
           f'{_e(_link(base, "/stmt", acc=cust["account_id"]))}">'
           f'{icon("stmt", 16)}كشف حسابه</a></div>')
    inner = (head + form + bar
             + f'<div class="ancols{" rep" if report else ""}">'
             + "".join(cols) + '</div>' + rem)
    return frame(base, "analytics", f"{AN_TITLE} — {cust['name']}", inner,
                 csrf, css=_AN_CSS, js=_AN_JS)


# ══════════════════════════════════════════════════════════════════
#  المستند وصوره — بقوالب الطباعة نفسها
# ══════════════════════════════════════════════════════════════════

DOC_TYPES = ("invoices", "vouchers", "manual", "work_orders", "set_purchases",
             "purchases", "fixing_ops", "melting_ops", "invoice_models",
             "set_purchase_models", "supply_models", "customer_analytics",
             "panel_photos", "opening_entry", "stock_aging", "model_profit",
             "balances", "workshop_losses", "wo_adjust")
# ورقتا لوحة «أعمار وربحية الموديل»
AGES_DOCS = ("stock_aging", "model_profit")
_DOC_CSP = ("default-src 'none'; img-src 'self' data:; style-src "
            "'unsafe-inline'; font-src 'self' data:; script-src "
            "'unsafe-inline'; connect-src 'self'; base-uri 'none';"
            " form-action 'none'")
# 5.12.122: والورقة المفتوحة (فاتورة · سند) تتجدّد كذلك: عُدّل مستندها أو تحرّك
# رصيد عميلها فتظهر الورقة الجديدة وحدها
DOC_JS = BUS_JS + r"""
(function(){var de=document.documentElement,B=de.getAttribute('data-base'),H=de.getAttribute('data-h'),
  ver=de.getAttribute('data-ver')||'',cur=ver,last=0,pend=false,ck=false,at=0,f=0,run=false;
 if(!B||!H||!window.fetch||window.__mcv)return;
 ['scroll','touchstart','mousedown','wheel','keydown'].forEach(function(e){
  window.addEventListener(e,function(){last=Date.now();},{passive:true,capture:true});});
 function go(){if(pend&&!document.hidden&&Date.now()-last>3000){pend=false;location.reload();}}
 function check(){if(ck||document.hidden)return;ck=true;at=Date.now();var v=cur;
  fetch(location.href.split('#')[0],{cache:'no-store',credentials:'same-origin',headers:{'X-MW-Save':'1','X-MW-H':H,'Accept':'text/html'}})
  .then(function(r){ck=false;if(r.headers.get('X-MW')!=='1'||r.headers.get('X-MW-From')==='phone'||r.status>=500)return;
   if(r.headers.get('X-MW-Same')==='1'){ver=r.headers.get('X-MW-V')||v;return;}pend=true;go();},function(){ck=false;});}
 var bus=mwBus(B),tm=0,asked=false;
 function next(ms){clearTimeout(tm);tm=setTimeout(loop,ms);}
 function take(j){f=0;cur=j.v;if(cur!==ver&&!pend)check();}
 function loop(){if(document.hidden){run=false;return;}run=true;var led=bus.busy();
  if(led&&asked){next(4000);return;}
  asked=true;if(!led)bus.say('p');var w=cur;
  fetch(B+'/ver'+(led?'':'?w='+encodeURIComponent(cur)),{cache:'no-store',credentials:'same-origin'}).then(function(r){
   if(!r.ok||r.headers.get('X-MW')!=='1')throw 0;return r.json();}).then(function(j){
    if(!led)bus.say('v',j);take(j);next(j.v===w?1500:200);},
   function(){if(!led)bus.say('bye');f++;next(Math.min(30000,2000*f));});}
 bus.on=take;bus.go=function(){if(run&&!f)next(0);};
 document.addEventListener('visibilitychange',function(){if(!document.hidden){asked=false;if(!run)loop();}});
 setInterval(function(){go();if(!pend&&cur!==ver&&Date.now()-at>2000)check();},1000);
 if(document.getElementById('mwchk'))check();loop();})();
"""


def _an_print_kw(query):
    """خيارات طباعة تقرير العميل من الرابط — كما تمرّرها شاشة البرنامج."""
    from models import sales_analytics as sa
    keys = list(AN_KEYS)

    def lst(name, allowed):
        return [x for x in str(query.get(name) or "").split(",")
                if x in allowed]
    try:
        k = int(query.get("k") or 0)
    except (TypeError, ValueError):
        k = 0
    return {"date_from": _date(query.get("from")) or None,
            "date_to": _date(query.get("to")) or None,
            "visible": lst("vis", keys) or keys,
            "expanded": lst("exp", keys),
            "merged": lst("m", sa.MERGEABLE),
            "karat": k if k in KARATS else None,
            "mode": "report" if query.get("mode") == "report" else "detail",
            "side": sa.side_of(query.get("s"))}


def _an_photo_kw(query):
    """«عرض الصور» للوحةٍ من التحليل (5.11.3) — كزرّ البرنامج تماماً."""
    from models import sales_analytics as sa
    q = query or {}
    side = sa.side_of(q.get("s"))
    panel = str(q.get("p") or "")
    if panel not in ("sales", "returns", "net_sold"):
        panel = "sales"
    try:
        k = int(q.get("k") or 0)
    except (TypeError, ValueError):
        k = 0
    return {"panel": panel, "date_from": _date(q.get("from")) or None,
            "date_to": _date(q.get("to")) or None,
            "merged": str(q.get("m") or "") == "1",
            "karat": k if k in KARATS else 18,
            # 5.12.57: «المتبقي عند فلان» من كشف الحساب — وإلا اسم اللوحة
            "title": str(q.get("ti") or "").strip()[:80]
            or dict(sa.SIDES[side]["panels"]).get(panel, ""),
            "total": str(q.get("t") or "")[:60], "side": side}


# الورقة ← جدول مستندها (وما ليس فيها قيدٌ برقمه الداخلي: يومية · افتتاحي)
_DOC_SRC = {"invoice_models": "invoices",
            "set_purchase_models": "set_purchases"}


def _doc_now(kind, doc_id, e=0):
    """أين ورقة هذا المستند الآن؟ None = كما هي · "" = حُذف · وإلا رابطه الجديد.

    5.12.122: مستندٌ حُذف في البرنامج (أو عُدّل فصار بقيدٍ آخر) كانت ورقته
    تُفتح من رابطها القديم كأنه قائم — والمفتوحة منها تبقى كما هي."""
    from database.database import db
    with db(readonly=True) as conn:
        if e or kind in ("manual", "opening_entry"):
            rows = conn.execute("SELECT id, is_deleted d FROM journal_entries"
                                " WHERE id=?", (e or doc_id,)).fetchall()
        else:
            rows = conn.execute(
                "SELECT id, is_deleted d FROM journal_entries WHERE"
                " source_table=? AND source_id=?",
                (_DOC_SRC.get(kind, kind), doc_id)).fetchall()
        if not rows or not all(r["d"] for r in rows):
            return None
        eid, seen = rows[-1]["id"], set()
        while eid and eid not in seen:           # تعديلٌ بعد تعديل
            seen.add(eid)
            r = conn.execute(
                "SELECT e.id, e.source_table s, e.source_id i, e.is_deleted d"
                " FROM doc_edits x JOIN journal_entries e ON"
                " e.id=x.new_entry_id WHERE x.entry_id=? AND"
                " x.new_entry_id<>x.entry_id ORDER BY x.id DESC LIMIT 1",
                (eid,)).fetchone()
            if r is None:
                return ""
            if not r["d"]:
                return _doc_href("", r["s"], r["i"], r["id"]) or ""
            eid = r["id"]
    return ""


def doc_page(rest, base, query=None):
    if len(rest) != 2 or rest[0] not in DOC_TYPES or not rest[1].isdigit():
        return _resp(404, _mw()._GONE)
    _e0 = str((query or {}).get("e") or "")
    now = _doc_now(rest[0], int(rest[1]), int(_e0) if _e0.isdigit() else 0)
    if now:
        return _resp(302, "", headers={"Location": base + now})
    if now == "":
        return _resp(404, frame(base, "", "المستند", '<div class="empty">'
                                'حُذف هذا المستند من البرنامج</div>'))
    from services import browser_print
    from services.print_manager import MODEL_PROFIT_PER
    kw = (_an_print_kw(query or {}) if rest[0] == "customer_analytics"
          else _an_photo_kw(query) if rest[0] == "panel_photos" else {})
    e = str((query or {}).get("e") or "")
    if rest[0] == "stock_aging":
        from services import ages_web
        kw = ages_web.print_kw(query)
    if rest[0] == "model_profit":
        from services import ages_web
        kw = ages_web.profit_kw(query, base)
    if rest[0] == "work_orders" and e.isdigit():
        kw = {"entry_id": int(e)}
    doc_id = int(rest[1])
    if rest[0] == "balances":
        from database.database import db
        from services import ledger_web
        with db(readonly=True) as conn:
            if not conn.execute("SELECT 1 FROM accounts WHERE id=?",
                                (doc_id,)).fetchone():
                return _resp(404, _mw()._GONE)
            doc_id, kw = ledger_web.print_kw(conn, doc_id, query)
    try:
        html = browser_print.build_page(rest[0], doc_id,
                                        auto_print=False, viewer=False, **kw)
    except Exception as e:                       # noqa: BLE001
        return _resp(404, frame(base, "", "المستند", f'<div class="msg bad">'
                                f'تعذّر عرض المستند: {_e(e)}</div>'))
    bar = ('<div class="noprint" style="position:sticky;top:0;z-index:9;'
           'display:flex;flex-wrap:wrap;gap:8px;justify-content:center;padding:10px;'
           'background:#43301a;font-family:system-ui,Tahoma">'
           '<button onclick="window.print()" style="padding:8px 18px;border:0;'
           'border-radius:9px;background:#c9a24a;font-weight:700;cursor:'
           'pointer">🖨 طباعة / PDF</button>'
           + (browser_print.mp_bar(MODEL_PROFIT_PER, keep=True)
              if rest[0] == "model_profit" else "")
           + browser_print.inv_layout_bar(
               html, own=True, style="padding:8px 14px;border:0;border-radius"
               ":9px;background:#fff;cursor:pointer") +
           '<button onclick="history.length>1'
           '?history.back():window.close()" style="padding:8px 18px;border:0;'
           'border-radius:9px;background:#fff;cursor:pointer">رجوع</button>'
           '</div>')
    html = html.replace("<body dir='rtl'>", "<body dir='rtl'>" + bar, 1)
    html = html.replace("<head>", "<head><meta name='viewport' content="
                                  "'width=device-width,initial-scale=1'>", 1)
    # 5.12.5: الخطّ برابطٍ واحد يُحفظ على الجوال — لا مضمَّناً في كل مستند
    # (كان نحو 600 ك.ب لكل فاتورة: مئات المستندات تُبطئ حفظ الجوال حتى لا يكتمل)
    try:
        from services import print_fonts as _pf
        full = _pf.face_css()
        if full and full in html:
            html = html.replace(full, _pf.face_css_urls(base + "/font/"))
    except Exception:                            # noqa: BLE001
        pass
    html = re.sub(r"<html\b", f'<html data-base="{_e(base)}" data-ver="'
                  f'{_e(_mw().page_version())}"', html, count=1)
    i = html.rfind("</body>")
    js = f"<script>{DOC_JS}</script>"
    html = html[:i] + js + html[i:] if i >= 0 else html + js
    return _resp(200, html, headers={"Content-Security-Policy": _DOC_CSP})


# ══════════════════════════════════════════════════════════════════
#  تسجيل العمليات — بخانات شاشات البرنامج، وبدوالّه في الترحيل
# ══════════════════════════════════════════════════════════════════

OPS = (("sale", "مبيعات", "فاتورة بيع أطقم من الخزنة"),
       ("sale_return", "مرتجع", "مرتجع أطقم إلى الخزنة"),
       ("receipt", "قبض", "سند قبض ذهب ونقد"),
       ("payment", "صرف", "سند صرف ذهب ونقد"),
       ("journal", "قيد يومي", "قيد يومية يدوي متوازن"),
       ("supply", "توريد", "دفعة أطقم واردة من التصنيع"))
OP_ICON = {"journal": "manual"}
KARATS = (18, 21, 22, 24)
MAX_LINES = 300


def _gold_accounts(conn):
    from models.accounts import SCRAP_BOX, gold_accounts
    return [{"id": r["id"], "label": f"{r['code']} — {r['name']}",
             "code": r["code"], "scrap": r["code"] == SCRAP_BOX}
            for r in gold_accounts(conn)]


def _voucher_gold(conn, keep=None):
    """حسابات ذهب السند (5.12.94) — قائمة شاشة السندات في البرنامج نفسها:
    صندوق الكسر أولاً (الافتراضي) ثم كل مخزن ذهبٍ في الشجرة (الأمانات…)،
    ومع كلٍّ رصيده بعياراته كما تعرضه الشاشة.
    `keep`: حساب السند الذي يُعدَّل — يبقى في القائمة ولو أُوقف."""
    from models import vouchers
    from services import karat_view as kv
    from services.accounting_engine import account_balance
    rows = [(int(r["id"]), r["name"], r["code"])
            for r in vouchers.gold_accounts(conn)]
    if keep and int(keep) not in {r[0] for r in rows}:
        r = conn.execute("SELECT id, name, code FROM accounts WHERE id=?",
                         (keep,)).fetchone()
        if r:
            rows.append((int(r["id"]), r["name"], r["code"]))
    out = []
    for aid, name, code in rows:
        bal, ks = "", []
        try:
            g, _c = account_balance(conn, aid)
            # أوزان العيارات فعليةٌ بعيارها — لا تُحوَّل. والأربعة كلها
            # ظاهرة ولو كان بعضها صفراً (5.12.114)
            ks = [[int(k), _nf.f2(w)] for k, w in sorted(
                vouchers.karat_balances(conn, aid).items())]
            bal = f"رصيده: {_nf.f2(kv.g(g))} {_unit()}"
        except Exception:                        # noqa: BLE001
            pass
        out.append({"id": aid, "label": f"{name} ({code})", "bal": bal,
                    "ks": ks})
    return out


def _box_balances(conn, codes):
    """{الكود: رصيده النقدي} — يُعرض تحت الصندوق أو البنك المختار بإشارته
    كما في شاشة السندات (5.12.114)."""
    from models.accounts import acc_id
    from services.accounting_engine import account_balance
    out = {}
    for code in codes:
        try:
            out[str(code)] = round(account_balance(
                conn, acc_id(conn, str(code)))[1], 2) + 0.0
        except Exception:                        # noqa: BLE001
            continue
    return out


def _voucher_boxes(conn, keep=None):
    """[(الكود، الاسم)] — كل الصناديق والبنوك كخانة شاشة السندات (آخرها
    إضافةً أولاً)، لا الصندوق الرئيسي والبنك وحدهما (5.12.94)."""
    from models.accounts import pay_accounts, pay_kind
    rows = [(r["code"], r["name"]) for r in sorted(
        pay_accounts(conn), key=lambda r: -int(r["id"]))]
    if keep and str(keep) not in {c for c, _n in rows}:
        r = conn.execute("SELECT code, name FROM accounts WHERE code=?",
                         (str(keep),)).fetchone()
        if r:
            rows.append((r["code"], r["name"]))
    return [(c, f"{n} ({'صندوق' if pay_kind(c) == 'cash' else 'بنك'})")
            for c, n in rows]


def _lock_page(base, csrf, why):
    return frame(base, "ops", "تسجيل عمليات", (
        f'<div class="ptitle"><h2>{icon("lock", 22)}تسجيل العمليات</h2></div>'
        f'<div class="panel"><div class="msg info">{_e(why)}</div>'
        '<p class="note">التسجيل من الرابط يكتب في الدفاتر مباشرةً. '
        f'لتفعيله: <a href="{_e(base + "/sec")}">🔐 الرموز والأقفال</a> ← '
        '«السماح بالتسجيل».</p></div>'), csrf)


def _backup_page(base, headers, csrf):
    """5.12.121: لوحة «نسخة احتياطية» — أول فتحٍ لها يعلّم هذا الجوال،
    فتُحفظ عليه النسخة وحدها بعد ذلك. 5.12.127: بلا رمز، إلا إن اختارها
    المدير في «اللوحات المقفلة»."""
    from database.database import db
    from services import link_backup, link_backup_ui
    with db(readonly=True) as conn:
        if not link_backup.may_open(conn, headers, csrf):
            return _resp(200, unlock_page(base, csrf, base + "/backup"))
        new = not link_backup.enrolled(conn, headers, csrf)
        val = link_backup._cookie_value(conn, csrf)
    if new:
        with db() as conn:
            _mw()._audit(conn, WEB_USER, "رابط المدير: جوالٌ (أو كمبيوتر) "
                         "بدأ حفظ النسخة الاحتياطية عليه")
    ck = (f"{link_backup.COOKIE}={val}; Path={base}; Max-Age="
          f"{link_backup.COOKIE_DAYS * 86400}; HttpOnly; SameSite=Lax")
    return _resp(200, link_backup_ui.page(base, csrf),
                 headers={"X-BK": "1", "Set-Cookie": ck})


def unlock_page(base, csrf, nxt, error=""):
    """رمز اللوحات المقفلة — يُطلب مرةً ويبقى 12 ساعة على الجهاز (5.8.6:
    لكل لوحةٍ قفلها المدير من «الرموز والأقفال»). وصفحة الرموز نفسها (5.9)
    تُفتح برمز اللوحات أو رمز المدير لهذه الزيارة وحدها."""
    if str(nxt or "").split("?")[0] == base + "/sec":
        if error == "الرمز غير صحيح":
            error = "كلمة المرور غير صحيحة"
        return frame(base, "sec", "الرموز والأقفال", (
            f'<div class="ptitle"><h2>{icon("lock", 22)}الرموز والأقفال'
            # 5.12.52: «أدخل كلمة المرور» — بلا ذكر المدير ولا نوع الرمز
            '</h2></div><div class="panel" style="max-width:460px;margin:20px '
            'auto"><p style="margin-top:0;font-size:17px;font-weight:700">'
            'أدخل كلمة المرور</p>'
            + (f'<div class="msg bad">{_e(error)}</div>' if error else "")
            + f'<form method="post" action="{_e(base + "/ops/unlock")}" '
            f'class="fl" style="margin:0"><input type="hidden" name="csrf" '
            f'value="{_e(csrf)}"><input type="hidden" name="next" value="'
            f'{_e(nxt)}"><label style="flex:1 1 200px">كلمة المرور<input '
            'name="pin" type="password" inputmode="numeric" maxlength="12" '
            'autocomplete="off" autofocus required></label><button class="btn">'
            f'{icon("lock", 16)}فتح</button></form></div>'), csrf)
    # 5.12: نصٌّ محايد — «هذه اللوحة مقفلة، يرجى إدخال الرمز» (لا «قفلها المدير»)
    return frame(base, "sec", "لوحة مقفلة", (
        f'<div class="ptitle"><h2>{icon("lock", 22)}هذه اللوحة مقفلة'
        f'</h2></div><div class="panel" style="max-width:460px;margin:20px '
        f'auto"><p style="margin-top:0;font-size:17px;font-weight:700">'
        f'هذه اللوحة مقفلة، يرجى إدخال الرمز</p><p class="note">تبقى '
        f'اللوحات مفتوحة على هذا الجهاز {OPS_HOURS} ساعة.</p>'
        + (f'<div class="msg bad">{_e(error)}</div>' if error else "")
        + f'<form method="post" action="{_e(base + "/ops/unlock")}" '
        f'class="fl" style="margin:0"><input type="hidden" name="csrf" '
        f'value="{_e(csrf)}"><input type="hidden" name="next" value="'
        f'{_e(nxt)}"><label style="flex:1 1 200px">الرمز<input '
        f'name="pin" type="password" inputmode="numeric" maxlength="12" '
        f'autocomplete="off" autofocus required></label><button class="btn">'
        f'{icon("lock", 16)}فتح اللوحة</button></form></div>'), csrf)


def _unlock(data, base, csrf):
    from database.database import db
    m = _mw()
    nxt = _safe_next(base, data.get("next"))
    if nxt.split("?")[0] == base + "/sec":
        with db(readonly=True) as conn:
            hs = _sec_hashes(conn)
        if not hs:
            return _resp(303, "", headers={"Location": nxt})
        if m._locked():
            return _resp(429, unlock_page(base, csrf, nxt,
                                          m._lock_text()))
        pin = str(data.get("pin") or "").strip()
        if not any(m._pin_ok(h, pin) for h in hs):
            m._fail()
            return _resp(401, unlock_page(base, csrf, nxt, "الرمز غير صحيح"))
        ck = (f"{SEC_COOKIE}={_sec_cookie_value(csrf, hs)}; Path={base}; "
              f"Max-Age={SEC_MINUTES * 60}; HttpOnly; SameSite=Strict")
        return _resp(303, "", headers={"Location": nxt, "Set-Cookie": ck})
    with db(readonly=True) as conn:
        h = _get(conn, K_OPS_PIN, "").strip()
    if not h:
        return _resp(303, "", headers={"Location": nxt})
    if m._locked():
        return _resp(429, unlock_page(base, csrf, nxt, m._lock_text()))
    if not m._pin_ok(h, str(data.get("pin") or "").strip()):
        m._fail()
        return _resp(401, unlock_page(base, csrf, nxt, "الرمز غير صحيح"))
    import time as _t
    ck = (f"{OPS_COOKIE}={_ops_cookie_value(csrf, h, int(_t.time()))}; "
          f"Path={base}; Max-Age={OPS_HOURS * 3600}; HttpOnly; "
          "SameSite=Strict")
    return _resp(303, "", headers={"Location": nxt, "Set-Cookie": ck})


def ops_page(conn, base, csrf, rest, query=None, has_pin=False):
    # 5.6.1: خيارٌ واحد يقرّره المدير — «يُسمح» أو «لا يُسمح» — بلا اشتراط
    # رمز دخول (الرمز يبقى حمايةً اختيارية للرابط كله). 5.7.0: ورمزٌ خاص
    # باللوحة (`has_ops_pin`) يُطلب قبلها في `route`
    query = query or {}
    if not ops_enabled(conn):
        return _lock_page(base, csrf, "تسجيل العمليات من الرابط موقوفٌ من "
                                      "البرنامج.")
    kind = rest[0] if rest else ""
    lock_btn = (f'<form method="post" action="{_e(base + "/ops/lock")}" '
                f'style="margin:0"><input type="hidden" name="csrf" value="'
                f'{_e(csrf)}"><button class="btn sm gh">{icon("lock", 15)}'
                f'قفل اللوحة</button></form>' if has_pin else "")
    if kind not in dict((k, t) for k, t, _s in OPS):
        tiles = "".join(
            f'<a class="tile main" href="{_e(_link(base, f"/ops/{k}"))}">'
            f'{icon(OP_ICON.get(k, k), 38)}<b>{_e(t)}</b><small>{_e(s)}'
            f'</small></a>' for k, t, s in OPS)
        recent = _recent_web(conn, base)
        return frame(base, "ops", "تسجيل عمليات", (
            f'<div class="ptitle"><h2>{icon("ops", 22)}تسجيل عمليات</h2>'
            f'<span class="hint">تُرحَّل في الجهاز الرئيسي كأنها أُدخلت منه — '
            f'باسم «{WEB_USER}»</span><span class="sp"></span>{lock_btn}'
            f'</div><div class="tiles">{tiles}</div>'
            + recent), csrf)
    edit = None
    eq = str(query.get("edit") or "")
    if eq.isdigit() and edits_locked(conn):
        return frame(base, "ops", "تعديل", (
            f'<div class="ptitle"><h2>{icon("lock", 22)}تعديل</h2></div>'
            f'<div class="msg info">{_e(EDIT_LOCKED_MSG)}</div>'), csrf)
    if eq.isdigit():
        try:
            edit = edit_payload(conn, kind, int(eq))
        except ValueError as e:
            return frame(base, "ops", "تعديل", (
                f'<div class="ptitle"><h2>{icon("edit", 22)}تعديل</h2></div>'
                f'<div class="msg bad">{_e(str(e))}</div>'), csrf)
    title = dict((k, t) for k, t, _s in OPS)[kind]
    return frame(base, "ops", (f"تعديل {edit['no']}" if edit else title),
                 _op_form(conn, base, kind, edit), csrf, js=_OPS_JS)


def _recent_web(conn, base):
    rows = conn.execute(
        "SELECT id, entry_date, doc_no, description, source_table,"
        " source_id, created_at FROM journal_entries WHERE is_deleted=0"
        " AND created_by=? ORDER BY id DESC LIMIT 12",
        (WEB_USER,)).fetchall()
    if not rows:
        return ""
    trs = "".join(
        f'<tr><td class="n">{_e(r["entry_date"])}</td><td class="n">'
        f'{_e(r["doc_no"] or "")}</td><td>{_e(r["description"] or "")}</td>'
        f'<td class="acts">{_doc_links(base, r["source_table"], r["source_id"], r["id"])}'
        f'</td></tr>' for r in rows)
    return (f'<div class="sect">آخر ما سُجِّل من الرابط</div><div class="panel">'
            f'<div class="scroll"><table class="tbl"><tr><th>التاريخ</th>'
            f'<th>المستند</th><th>البيان</th><th></th></tr>{trs}</table></div>'
            f'</div>')


def _sel(name, opts, val=None, cls=""):
    return (f'<select id="{name}" class="{cls}">' + "".join(
        f'<option value="{_e(k)}"{" selected" if str(k) == str(val) else ""}>'
        f'{_e(t)}</option>' for k, t in opts) + '</select>')


def _op_form(conn, base, kind, edit=None):
    from services import karat_view as kv
    import config
    k = int(kv.active())
    today = _today().isoformat()
    title = dict((x, t) for x, t, _s in OPS)[kind]
    karats = [(x, f"عيار {x}") for x in KARATS]
    data = {"kind": kind, "k": k, "today": today, "unit": _unit(),
            "vat": float(getattr(config, "VAT_RATE", 0.15) or 0)}
    gaccs = _gold_accounts(conn)
    data["gaccs"] = gaccs
    default_acc = next((a["id"] for a in gaccs if a["code"] == "1200"),
                       gaccs[0]["id"] if gaccs else "")
    if edit:
        # 5.7.0: التعديل في مكانه — برقم المستند نفسه
        data["edit"] = edit
        title = f"تعديل {edit['label']} {edit['no']}"
    head = (f'<div class="ptitle"><h2>{icon("edit" if edit else OP_ICON.get(kind, kind), 22)}'
            f'{_e(title)}</h2><a class="btn gh sm" href="'
            f'{_e(_link(base, "/ops"))}">← كل العمليات</a><span class="sp">'
            f'</span><span class="hint">'
            + (f'يُحفظ في مكانه برقمه {_e(edit["no"])} — وينعكس في البرنامج'
               f' فوراً' if edit else
               f'تُرحَّل باسم «{WEB_USER}» — وتظهر في البرنامج فوراً')
            + '</span></div>'
            '<div id="okbox" class="msg ok" style="display:none"></div>')
    date_f = (f'<label>التاريخ<input id="date" type="date" value="{today}" '
              f'max="{today}"></label>')
    notes_f = ('<label class="w2">البيان (اختياري)<input id="notes" '
               'maxlength="300"></label>')
    party_f = ('<label class="ac w2">الطرف — اكتب أول الحروف<input id="party"'
               ' autocomplete="off" placeholder="اسم العميل أو الجهة…">'
               '</label>')
    acc_opts = [(a["id"], a["label"]) for a in gaccs]
    karat_sel = _sel("scrapk", karats, k)
    if kind in ("sale", "sale_return"):
        sale = kind == "sale"
        h1 = (f'<section class="panel"><h3>① الفاتورة</h3><div class="fg">'
              f'{party_f}<label>{"من حساب" if sale else "إلى حساب"}'
              f'{_sel("src", acc_opts, default_acc)}</label>'
              f'<label id="scrapw" style="display:none">عيار الكسر{karat_sel}'
              f'</label>{date_f}<label style="flex-direction:row;align-items:'
              f'center;gap:8px;margin-top:22px"><input id="vat" type="checkbox"'
              f'> ضريبة {data["vat"] * 100:g}%</label>{notes_f}</div>'
              f'<div class="note" id="pinfo"></div></section>')
        # 5.7.7: خانة صورة الطقم (صورة موديله إن وُجدت) بجانب الإدخال
        h2 = (f'<section class="panel"><h3>② إدخال الطقم</h3>'
              f'<div class="erow"><div class="eflds"><div class="fg">'
              f'<label>الباركود<input id="eno" autocomplete="off" '
              f'placeholder="اكتب الرقم ثم Enter"></label>'
              f'<label>الموديل<input id="emodel" readonly placeholder="تلقائي">'
              f'</label><label>الوزن<input id="ew" class="num" '
              f'inputmode="decimal"></label><label>العيار'
              f'{_sel("ek", karats, k)}</label><label>الأجر/جم<input id="ewage"'
              f' class="num" inputmode="decimal"></label><label>الماس (للعرض)'
              f'<input id="edia" class="num" inputmode="decimal"></label>'
              f'<label style="justify-content:flex-end"><button class="btn gold"'
              f' id="eadd">{icon("plus", 16)}إضافة سطر</button></label></div>'
              f'<div class="note" id="einfo"></div></div>'
              f'<div class="eph" id="eph"><span class="none">صورة الطقم تظهر '
              f'هنا بعد الباركود</span></div></div>'
              f'<details style="margin-top:8px"><summary class="note">سطر «أجر '
              f'فقط» (بلا ذهب)</summary><div class="fg" style="margin-top:8px">'
              f'<label>المبلغ<input id="woamt" class="num" inputmode="decimal">'
              f'</label><label class="w2">الوصف<input id="wonote" maxlength="120">'
              f'</label><label style="justify-content:flex-end"><button '
              f'class="btn gh" id="woadd">إضافة الأجر</button></label></div>'
              f'</details></section>')
        h3 = ('<section class="panel"><h3>③ البنود</h3><div class="scroll">'
              '<table class="tbl" id="lines"><tr><th>#</th><th>الباركود</th>'
              '<th>الموديل</th><th class="n">الوزن</th><th>العيار</th>'
              '<th class="n">الأجر/جم</th><th class="n">الأجور</th>'
              '<th class="n">الماس</th><th></th></tr></table></div>'
              '<div class="kpis" id="tot" style="margin:12px 0 0"></div>'
              '</section>')
        btn = f'✔ ترحيل {"فاتورة المبيعات" if sale else "فاتورة المرتجع"}'
    elif kind in ("receipt", "payment"):
        # 5.12.94: «إلى حساب / من حساب» للذهب — كخانة «حساب الذهب» في البرنامج
        rec = kind == "receipt"
        vg = _voucher_gold(conn, (edit or {}).get("gacc"))
        data["vgold"] = vg
        vb = _voucher_boxes(conn, (edit or {}).get("box"))
        data["vcash"] = _box_balances(conn, [c for c, _n in vb])
        h1 = (f'<section class="panel"><h3>① السند</h3><div class="fg">'
              f'<label>نوع الطرف{_sel("tmode", [("party", "جهة"), ("account", "حساب من الدليل")], "party")}'
              f'</label>{party_f}<label class="ac w2" id="accw" style="display:'
              f'none">الحساب — اكتب أول الحروف<input id="acc" autocomplete='
              f'"off" placeholder="اسم الحساب أو رقمه…"></label>'
              f'<label>{"إلى" if rec else "من"} الصندوق / البنك'
              f'{_sel("box", vb, "1400")}'
              f'<small id="cbal" style="font-weight:700"></small></label>{date_f}{notes_f}</div></section>')
        h2 = (f'<section class="panel"><h3>② السطر</h3><div class="fg">'
              f'<label>النوع{_sel("lk", [("gold", "ذهب"), ("cash", "نقد")], "gold")}'
              f'</label><label class="gw">الوزن الفعلي (جم)<input id="lw" '
              f'class="num" inputmode="decimal"></label><label class="gw">'
              f'العيار{_sel("lkar", karats, k)}</label><label class="gw w2">'
              f'{"إلى" if rec else "من"} حساب (الذهب)'
              f'{_sel("gacc", [(a["id"], a["label"]) for a in vg], vg[0]["id"] if vg else "")}'
              f'<span id="gkts"></span><small id="gbal" style="color:var(--muted)"></small></label><label class="cw" '
              f'style="display:none">المبلغ (ريال)<input id="la" class="num" '
              f'inputmode="decimal"></label><label class="w2">ملاحظة<input '
              f'id="ln" maxlength="120"></label><label style="justify-content:'
              f'flex-end"><button class="btn gold" id="ladd">{icon("plus", 16)}'
              f'إضافة سطر</button></label></div></section>')
        h3 = ('<section class="panel"><h3>③ أسطر السند</h3><div class="scroll">'
              '<table class="tbl" id="lines"><tr><th>#</th><th>النوع</th>'
              '<th>العيار</th><th class="n">الوزن الفعلي</th><th class="n">'
              'المكافئ</th><th class="n">المبلغ</th><th>ملاحظة</th><th></th>'
              '</tr></table></div><div class="kpis" id="tot" style="margin:'
              '12px 0 0"></div></section>')
        btn = f'✔ ترحيل {"سند القبض" if kind == "receipt" else "سند الصرف"}'
    elif kind == "journal":
        # 5.12.61: «عيار الذهب المُدخل» كخانة شاشة القيد في البرنامج — تُكتب
        # الأوزان بعياره وتُرحَّل بمكافئ عيار المصنع، ويُحفظ العيار مع القيد
        h1 = (f'<section class="panel"><h3>① القيد</h3><div class="fg">'
              f'{date_f}<label>عيار الذهب المُدخل{_sel("jk", karats, k)}'
              f'</label><label class="w2">بيان القيد (إلزامي)<input id="notes"'
              f' maxlength="300"></label></div><div class="note" id="jkn">'
              f'</div></section>')
        h2 = (f'<section class="panel"><h3>② السطر — الذهب بعيار <span '
              f'class="jkv">{k}</span></h3>'
              f'<div class="fg"><label class="ac w2">الحساب — اكتب أول الحروف'
              f'<input id="jacc" autocomplete="off" placeholder="اسم الحساب أو'
              f' رقمه…"></label><label><span>مدين ذهب <span class="jkv">{k}'
              f'</span></span><input id="jgd" class="num" '
              f'inputmode="decimal"></label><label><span>دائن ذهب <span '
              f'class="jkv">{k}</span></span><input id="jgc" '
              f'class="num" inputmode="decimal"></label><label>مدين نقد<input '
              f'id="jcd" class="num" inputmode="decimal"></label><label>دائن '
              f'نقد<input id="jcc" class="num" inputmode="decimal"></label>'
              f'<label class="w2">بيان السطر<input id="jn" maxlength="120">'
              f'</label><label style="justify-content:flex-end"><button '
              f'class="btn gold" id="jadd">{icon("plus", 16)}إضافة سطر'
              f'</button></label></div></section>')
        h3 = (f'<section class="panel"><h3>③ أسطر القيد</h3><div class="scroll">'
              f'<table class="tbl" id="lines"><tr><th>#</th><th>الحساب</th>'
              f'<th class="n">مدين ذهب <span class="jkv">{k}</span></th>'
              f'<th class="n">دائن ذهب <span class="jkv">{k}</span></th>'
              f'<th class="n">مدين نقد</th><th class="n">دائن نقد</th>'
              f'<th>البيان</th><th></th></tr></table></div><div class="kpis" '
              f'id="tot" style="margin:12px 0 0"></div></section>')
        btn = "✔ ترحيل القيد"
    else:  # supply
        h1 = (f'<section class="panel"><h3>① الدفعة</h3><div class="fg">'
              f'<label>إلى حساب{_sel("src", acc_opts, default_acc)}</label>'
              f'<label id="scrapw" style="display:none">عيار الكسر{karat_sel}'
              f'</label>{date_f}<label class="w2">المرجع (اختياري)<input '
              f'id="notes" maxlength="80" placeholder="رقم فاتورة الورشة أو '
              f'اسم الدفعة"></label></div></section>')
        h2 = (f'<section class="panel"><h3>② إدخال الطقم</h3><div class="fg">'
              f'<label>الباركود<input id="sno" autocomplete="off"></label>'
              f'<label class="ac">الموديل<input id="smodel" autocomplete="off">'
              f'</label><label>الذهب<input id="sg" class="num" inputmode='
              f'"decimal"></label><label>الفصوص<input id="ss" class="num" '
              f'inputmode="decimal"></label><label>الأحجار<input id="sb" '
              f'class="num" inputmode="decimal"></label><label>العيار'
              f'{_sel("sk", karats, k)}</label><label>الماس (للعرض)<input '
              f'id="sd" class="num" inputmode="decimal"></label><label '
              f'class="w2">ملاحظة<input id="sn" maxlength="120"></label>'
              f'<label style="justify-content:flex-end"><button class="btn gold"'
              f' id="sadd">{icon("plus", 16)}إضافة سطر</button></label></div>'
              f'<div class="note">الوزن المقيد = الذهب + الفصوص + الأحجار بعد '
              f'خصمها ({int(config.STONE_DISCOUNT_RATE * 100)}%) — كما في شاشة '
              f'التوريد.</div></section>')
        h3 = ('<section class="panel"><h3>③ أطقم الدفعة</h3><div class="scroll">'
              '<table class="tbl" id="lines"><tr><th>#</th><th>الباركود</th>'
              '<th>الموديل</th><th class="n">الذهب</th><th class="n">الفصوص'
              '</th><th class="n">الأحجار</th><th>العيار</th><th class="n">'
              'الماس</th><th></th></tr></table></div><div class="kpis" id="tot"'
              ' style="margin:12px 0 0"></div></section>')
        data["disc"] = float(config.STONE_DISCOUNT_RATE)
        btn = "✔ ترحيل دفعة التوريد"
    if edit:
        btn = "✔ حفظ التعديل"
    return (head + h1 + h2 + h3
            + f'<div style="display:flex;gap:10px;align-items:center;'
              f'flex-wrap:wrap"><button class="btn big" id="post">{_e(btn)}'
              f'</button><button class="btn gh" id="clear">تفريغ</button></div>'
            + '<script id="opdata" type="application/json">'
            + json.dumps(data, ensure_ascii=False).replace("</", "<\\/")
            + '</script>')


_OPS_JS = r"""
(function(){
 var D=JSON.parse(document.getElementById('opdata').textContent),K=D.kind;
 function $(i){return document.getElementById(i);}
 function nn(){return Date.now().toString(36)+Math.random().toString(36).slice(2,10);}
 var NONCE=nn(),lines=[],party=null,acc=null;
 var w18=function(w,k){return w*k/18;},wk=function(v18,k){return v18*18/k;};
 var U=D.unit;
 if($('party'))MW.ac($('party'),'/api/party',function(r){party=r;
  if($('pinfo'))$('pinfo').textContent=r?(r.sub||''):'';});
 if($('acc'))MW.ac($('acc'),'/api/acc',function(r){acc=r;},function(){return {p:1};});
 function scrapToggle(){var s=$('src');if(!s||!$('scrapw'))return;
  var a=D.gaccs.filter(function(x){return String(x.id)===s.value;})[0];
  $('scrapw').style.display=(a&&a.scrap)?'':'none';}
 if($('src')){$('src').onchange=scrapToggle;scrapToggle();}
 function scrapK(){var s=$('src');if(!s)return null;
  var a=D.gaccs.filter(function(x){return String(x.id)===s.value;})[0];
  return (a&&a.scrap)?+$('scrapk').value:null;}
 function del(i){lines.splice(i,1);render();}
 function tbl(rows){var t=$('lines');while(t.rows.length>1)t.deleteRow(1);
  rows.forEach(function(h,i){var r=t.insertRow(-1);r.innerHTML=h;
   var b=r.querySelector('[data-x]');if(b)b.onclick=function(){del(i);};});}
 function kpis(a){$('tot').innerHTML=a.map(function(x){return '<div class="kpi'+
  (x[2]?' gold':'')+'"><div class="k">'+MW.esc(x[0])+'</div><div class="v">'+
  x[1]+'</div></div>';}).join('');}
 var X='<button class="btn sm red" data-x="1">✕</button>';
 var render=function(){};var build=function(){return null;};
 var summary=function(){return '';};var reset=function(){};
 // 5.12.94: ما كُتب في خانات السطر ولم يُضَف — كان يُهمَل بصمتٍ عند الترحيل
 // فيُسجَّل المستند ناقصاً. الآن يُضاف سطراً أولاً (كزرّ «إضافة سطر»)، وإن
 // نقصه شيءٌ يقف الترحيل عنده
 var pend=function(){return false;},take=function(){};
 // ═══ مبيعات · مرتجع ═══
 if(K==='sale'||K==='sale_return'){
  var cur=null,curK=D.k;
  function look(){var no=MW.dig($('eno').value).trim();if(!no)return;
   if(cur&&cur.no===no){goNext();return;}cur=null;photo(null);$('einfo').textContent='…';
   MW.get('/api/wo',{no:no,mode:K==='sale'?'sale':'return',d:$('date').value,
    inv:(D.edit&&D.edit.inv)||''})
   .then(function(r){if(!r.ok){$('einfo').textContent='';MW.toast(r.error,false);
     $('eno').select();return;}
    cur=r;photo(r);$('emodel').value=r.model||'—';$('ek').value=r.karat;curK=r.karat;
    $('ew').value=r.bulk?'':r.avail.toFixed(2);$('ewage').value=
     (r.wage||0).toFixed(2);$('edia').value=r.diamond?r.diamond:'';
    $('einfo').textContent=(r.bulk?'رقمٌ تجميعي — اكتب الوزن':
     (K==='sale'?'الباقي في الخزنة ':'الخارج عند الجهات ')+r.avail.toFixed(2)+
     ' عيار '+r.karat)+(r.acc?' · من '+r.acc:'');
    goNext();});}
  // 5.7.6: بعد الباركود يظهر وزنه وينتقل المؤشر إلى خانة الأجر وقيمتها
  // محدّدة — يُكتب أجرٌ جديد فوقها مباشرةً أو تُترك، ثم Enter يضيف السطر.
  // (الرقم التجميعي: إلى الوزن أولاً، ثم Enter إلى الأجر)
  // 5.7.7: صورة الطقم (موديله) — تُكبَّر بالنقر في صفحةٍ جديدة
  function photo(r){var b=$('eph');if(!b)return;
   if(!r){b.className='eph';b.innerHTML='<span class="none">صورة الطقم تظهر '+
    'هنا بعد الباركود</span>';return;}
   if(r.img&&r.model){var u=MW.base+'/img/'+encodeURIComponent(r.model),
     v=r.ver?('v='+encodeURIComponent(r.ver)):'';
    b.className='eph has';b.innerHTML='<a target="_blank" rel="noopener" href="'+
     MW.esc(u+'?full=1'+(v?'&'+v:''))+'" title="تكبير الصورة"><img alt="'+
     MW.esc(r.model)+'" src="'+MW.esc(u+(v?'?'+v:''))+'"></a>';}
   else{b.className='eph';b.innerHTML='<span class="none">'+(r.model?
    'لا توجد صورة للموديل '+MW.esc(r.model):'بلا موديل')+'</span>';}}
  function hot(el){el.focus();try{el.select();}catch(_){}
   el.classList.add('hot');setTimeout(function(){el.classList.remove('hot');},1400);}
  function goNext(){if(!cur)return;hot(cur.bulk&&!MW.num($('ew'))?$('ew'):$('ewage'));}
  $('eno').addEventListener('keydown',function(e){if(e.key==='Enter'){
   e.preventDefault();look();}});
  $('eno').addEventListener('change',look);
  $('ek').onchange=function(){var nk=+$('ek').value,w=MW.num($('ew')),
   g=MW.num($('ewage'));if(w)$('ew').value=wk(w18(w,curK),nk).toFixed(2);
   if(g)$('ewage').value=(g*18/curK*nk/18).toFixed(2);curK=nk;};
  function add(){if(!cur){look();return;}
   var w=MW.num($('ew')),k=+$('ek').value,g=MW.num($('ewage'));
   if(w<=0){MW.toast('اكتب الوزن',false);$('ew').focus();return;}
   if(!cur.bulk&&w18(w,k)>cur.avail18+0.006){MW.toast(
    'الوزن أكبر من الباقي ('+cur.avail.toFixed(2)+')',false);return;}
   if(!cur.bulk&&lines.some(function(l){return l.id===cur.id;})){
    MW.toast('الطقم مضافٌ من قبل',false);return;}
   lines.push({no:cur.no,id:cur.id,model:cur.model,weight:w,karat:k,wage:g,
    diamond:MW.num($('edia')),bulk:cur.bulk});
   cur=null;photo(null);['eno','emodel','ew','ewage','edia'].forEach(function(i){$(i).value='';});
   $('einfo').textContent='';render();$('eno').focus();}
  $('eadd').onclick=add;
  $('ew').addEventListener('keydown',function(e){if(e.key==='Enter'){
   e.preventDefault();if(MW.num($('ew'))>0)hot($('ewage'));else add();}});
  ['ewage','edia'].forEach(function(i){$(i).addEventListener('keydown',
   function(e){if(e.key==='Enter'){e.preventDefault();add();}});});
  $('ewage').addEventListener('focus',function(){try{$('ewage').select();}catch(_){}});
  pend=function(){return !!($('eno').value.trim()||MW.num($('woamt'))>0);};
  take=function(){if(MW.num($('woamt'))>0)$('woadd').onclick();if(cur)add();
   else if($('eno').value.trim()){look();
    MW.toast('رقمٌ في خانة الإدخال لم يُضَف — أضِفه أو امسحه ثم رحّل',false);}};
  $('woadd').onclick=function(){var a=MW.num($('woamt'));if(a<=0){
   MW.toast('اكتب مبلغ الأجر',false);return;}lines.push({wage_only:true,
   amount:a,note:$('wonote').value.trim()});$('woamt').value='';
   $('wonote').value='';render();};
  // 5.7.5: أجر كل سطرٍ مضاف يُعدَّل في مكانه — خانةٌ في الجدول تحدّث
  // الإجمالي فوراً دون إعادة رسمه (فلا يضيع المؤشر من الخانة)
  function wgIn(i,v,t){return '<input class="lwg num" inputmode="decimal" '+
   'data-i="'+i+'" value="'+(+v||0).toFixed(2)+'" title="'+t+'">';}
  function totals(){var tw=0,tg=0;lines.forEach(function(l){
    if(l.wage_only){tg+=l.amount;return;}
    tw+=w18(l.weight,l.karat);tg+=l.weight*l.wage;});
   var vat=$('vat').checked?tg*D.vat:0;
   kpis([['الأطقم',lines.filter(function(l){return !l.wage_only;}).length],
    ['الوزن ('+U+')',MW.fmt(wk(tw,D.k))],['الأجور',MW.fmt(tg)],
    ['الضريبة',MW.fmt(vat)],['الإجمالي',MW.fmt(tg+vat),1]]);}
  render=function(){tbl(lines.map(function(l,i){
    if(l.wage_only)return '<td>'+(i+1)+'</td><td colspan="5">'+
     'أجر فقط'+(l.note?' — '+MW.esc(l.note):'')+'</td><td class="n">'+
     wgIn(i,l.amount,'عدّل مبلغ الأجر')+'</td><td></td><td class="acts">'+X+'</td>';
    return '<td>'+(i+1)+'</td><td class="n">'+MW.esc(l.shown||l.no)+'</td><td>'+
     MW.esc(l.model||'—')+'</td><td class="n">'+MW.fmt(l.weight)+'</td><td>'+
     l.karat+'</td><td class="n">'+wgIn(i,l.wage,'عدّل أجر الجرام')+
     '</td><td class="n lwt">'+MW.fmt(l.weight*l.wage)+'</td><td class="n">'+
     (l.diamond?MW.fmt(l.diamond):'')+'</td><td class="acts">'+X+'</td>';}));
   document.querySelectorAll('#lines input.lwg').forEach(function(inp){
    inp.addEventListener('input',function(){var l=lines[+inp.getAttribute('data-i')];
     if(!l)return;var v=Math.max(0,MW.num(inp));
     if(l.wage_only)l.amount=v;else{l.wage=v;var c=inp.closest('tr')
      .querySelector('.lwt');if(c)c.textContent=MW.fmt(l.weight*v);}
     totals();});
    inp.addEventListener('focus',function(){inp.select();});
    inp.addEventListener('keydown',function(e){if(e.key==='Enter'){
     e.preventDefault();inp.blur();}});
    inp.addEventListener('blur',function(){inp.value=(MW.num(inp)||0).toFixed(2);});});
   totals();};
  $('vat').onchange=function(){totals();};
  build=function(){if(!party){MW.toast('اختر الطرف من الاقتراحات',false);
    $('party').focus();return null;}
   if(!lines.length){MW.toast('أضف طقماً واحداً على الأقل',false);return null;}
   if(lines.some(function(l){return l.wage_only&&!(l.amount>0);})){
    MW.toast('سطر «أجر فقط» بلا مبلغ — اكتب المبلغ أو احذف السطر',false);
    return null;}
   return {party:party.id,src:+$('src').value,scrap_karat:scrapK(),
    date:$('date').value,vat:$('vat').checked,notes:$('notes').value,
    lines:lines};};
  summary=function(){var n=lines.filter(function(l){return !l.wage_only;}).length;
   return 'الطرف: '+party.label+'\n'+($('src').selectedOptions[0]||{}).text+
    '\nعدد الأطقم: '+n+'\nالتاريخ: '+$('date').value+
    ($('vat').checked?'\nفاتورة ضريبية':'');};
  reset=function(){lines=[];render();$('notes').value='';};
  if(D.edit){var E=D.edit;party=E.party;if(party){$('party').value=party.label;
    $('pinfo').textContent=party.sub||'';}
   if(E.src)$('src').value=E.src;scrapToggle();
   if(E.scrap_karat)$('scrapk').value=E.scrap_karat;
   $('date').value=E.date;$('vat').checked=!!E.vat;$('notes').value=E.notes||'';
   lines=E.lines.slice();}
  render();}
 // ═══ قبض · صرف ═══
 else if(K==='receipt'||K==='payment'){
  function mode(){var a=$('tmode').value==='account';
   $('party').parentNode.style.display=a?'none':'';$('accw').style.display=a?'':'none';}
  $('tmode').onchange=mode;mode();
  function lk(){var g=$('lk').value==='gold';
   document.querySelectorAll('.gw').forEach(function(e){e.style.display=g?'':'none';});
   document.querySelectorAll('.cw').forEach(function(e){e.style.display=g?'none':'';});}
  $('lk').onchange=lk;lk();
  // 5.12.94: حساب الذهب — رصيده بعياراته تحته، واسمه في الإجمالي والتأكيد
  function ga(){return D.vgold.filter(function(a){return String(a.id)===$('gacc').value;})[0]||
   {label:'',bal:''};}
  function gname(){return ga().label.replace(/ \([^)]*\)$/,'');}
  // 5.12.114: كم في الحساب من كل عيار — الأربعة تحته دائماً
  function gshow(){var a=ga();$('gkts').innerHTML=(a.ks||[]).map(function(x){
    return '<span'+(/[1-9]/.test(x[1])?' class="on"':'')+'>عيار '+x[0]+
     '<b dir="ltr">'+MW.esc(x[1])+'</b></span>';}).join('');
   $('gbal').textContent=a.bal;}
  $('gacc').onchange=function(){gshow();render();};
  // ورصيد الصندوق أو البنك تحته: + موجودٌ فيه · − مكشوف
  function cshow(){var v=(D.vcash||{})[$('box').value],b=$('cbal');
   if(v===undefined){b.textContent='';return;}
   b.textContent='رصيده: \u200e'+(v>0?'+':v<0?'-':'')+MW.fmt(Math.abs(v))+' ريال';
   b.style.color=v<0?'#c0392b':v>0?'#1e7d46':'var(--muted)';}
  $('box').onchange=cshow;
  function add(){var g=$('lk').value==='gold';
   if(g){var w=MW.num($('lw'));if(w<=0){MW.toast('اكتب الوزن',false);return;}
    lines.push({kind:'gold',weight:w,karat:+$('lkar').value,notes:$('ln').value.trim()});}
   else{var a=MW.num($('la'));if(a<=0){MW.toast('اكتب المبلغ',false);return;}
    lines.push({kind:'cash',amount:a,notes:$('ln').value.trim()});}
   // خانة النوع المضاف وحدها — ما كُتب في الأخرى (وهي مخفية) لا يُمسح
   [g?'lw':'la','ln'].forEach(function(i){$(i).value='';});render();
   (g?$('lw'):$('la')).focus();}
  $('ladd').onclick=add;
  ['lw','la','ln'].forEach(function(i){$(i).addEventListener('keydown',
   function(e){if(e.key==='Enter'){e.preventDefault();add();}});});
  // 5.12.114: بيان السطر يُصحَّح في مكانه — وما كُتب في خانة الملاحظة بلا
  // وزنٍ أو مبلغ يذهب إلى سطر نوعه بدل أن يبقى معلَّقاً ويُهمَل بصمت
  function nin(l){return '<input class="lnote" maxlength="120" value="'+
   MW.esc(l.notes||'')+'">';}
  function settle(){var t=$('ln').value.trim(),n0=D.edit&&(D.edit.notes||'').trim(),
    n=$('notes').value.trim();
   if(n0&&n!==n0){lines.forEach(function(l){
     if((l.notes||'').trim()===n0)l.notes=n;});D.edit.notes=n;}
   if(t){var m=lines.filter(function(l){return l.kind===$('lk').value;});
    if(!m.length)m=lines;
    var l=m.filter(function(x){return !x.notes;})[0]||m[m.length-1];
    l.notes=t;$('ln').value='';}render();}
  render=function(){var eq=0,c=0;tbl(lines.map(function(l,i){
    if(l.kind==='gold'){var e=w18(l.weight,l.karat);eq+=e;
     return '<td>'+(i+1)+'</td><td>ذهب</td><td>'+l.karat+'</td><td class="n">'+
      MW.fmt(l.weight)+'</td><td class="n">'+MW.fmt(wk(e,D.k))+'</td><td></td><td>'+
      nin(l)+'</td><td class="acts">'+X+'</td>';}
    c+=l.amount;return '<td>'+(i+1)+'</td><td>نقد</td><td></td><td></td><td></td>'+
     '<td class="n">'+MW.fmt(l.amount)+'</td><td>'+nin(l)+
     '</td><td class="acts">'+X+'</td>';}));
   document.querySelectorAll('#lines .lnote').forEach(function(e,i){
    e.oninput=function(){lines[i].notes=e.value;};});
   kpis([['الذهب (مكافئ '+U+')'+(eq?(K==='receipt'?' ← إلى ':' ← من ')+gname():''),
    MW.fmt(wk(eq,D.k)),1],['النقد (ريال)',MW.fmt(c),1]]);};
  pend=function(){return MW.num($('lw'))>0||MW.num($('la'))>0;};
  take=function(){var on=$('lk').value,go=function(t){$('lk').value=t;lk();add();};
   if(MW.num($('lw'))>0)go('gold');if(MW.num($('la'))>0)go('cash');$('lk').value=on;lk();};
  build=function(){var a=$('tmode').value==='account';
   if(a?!acc:!party){MW.toast(a?'اختر الحساب من الاقتراحات':
    'اختر الجهة من الاقتراحات',false);return null;}
   if(!lines.length){MW.toast('أضف سطراً واحداً على الأقل',false);return null;}
   settle();
   return {party:a?null:party.id,account:a?acc.id:null,box:$('box').value,
    gacc:+$('gacc').value||null,date:$('date').value,notes:$('notes').value,
    rows:lines};};
  summary=function(){var a=$('tmode').value==='account',way=K==='receipt'?'إلى ':'من ',g='',c=0;
   lines.forEach(function(l){if(l.kind==='gold')g+=(g?' + ':'')+MW.fmt(l.weight)+' عيار '+l.karat;
    else c+=l.amount;});
   return 'الطرف: '+(a?acc.label+' ('+acc.sub+')':party.label)+
    (g?'\nالذهب: '+g+' — '+way+'«'+gname()+'»':'')+
    (c?'\nالنقد: '+MW.fmt(c)+' ريال — '+way+'«'+($('box').selectedOptions[0]||{}).text+'»':'')+
    '\nالتاريخ: '+$('date').value+
    ($('notes').value.trim()?'\nالبيان: '+$('notes').value.trim():'');};
  reset=function(){lines=[];render();$('notes').value='';$('ln').value='';};
  if(D.edit){var E=D.edit;
   if(E.party){party=E.party;$('party').value=party.label;$('tmode').value='party';}
   else if(E.acc){acc=E.acc;$('acc').value=acc.label;$('tmode').value='account';}
   mode();$('box').value=E.box||'1400';$('date').value=E.date;
   if(E.gacc)$('gacc').value=E.gacc;
   $('notes').value=E.notes||'';lines=E.rows.slice();}
  gshow();cshow();render();}
 // ═══ قيد يومي ═══
 else if(K==='journal'){
  var jac=null;MW.ac($('jacc'),'/api/acc',function(r){jac=r;},function(){return {p:1};});
  function add(){if(!jac){MW.toast('اختر الحساب من الاقتراحات',false);
    $('jacc').focus();return;}
   var v=['jgd','jgc','jcd','jcc'].map(function(i){return MW.num($(i));});
   if(!v.some(function(x){return x>0;})){MW.toast('اكتب قيمةً في السطر',false);return;}
   lines.push({account:jac.id,label:jac.label+' ('+jac.sub+')',gd:v[0],gc:v[1],
    cd:v[2],cc:v[3],note:$('jn').value.trim()});jac=null;
   ['jacc','jgd','jgc','jcd','jcc','jn'].forEach(function(i){$(i).value='';});
   render();$('jacc').focus();}
  $('jadd').onclick=add;take=add;
  pend=function(){return !!jac||['jgd','jgc','jcd','jcc'].some(function(i){
   return MW.num($(i))>0;});};
  ['jgd','jgc','jcd','jcc','jn'].forEach(function(i){$(i).addEventListener('keydown',
   function(e){if(e.key==='Enter'){e.preventDefault();add();}});});
  // 5.12.61: عيار الذهب المُدخل — العناوين والإجمالي بعياره، ومكافئه بالعيار المعتمد
  function jk(){return +$('jk').value||D.k;}
  function jkShow(){var k=jk();[].forEach.call(document.querySelectorAll('.jkv'),
    function(e){e.textContent=k;});
   $('jkn').textContent=k===D.k?'':'اكتب الأوزان بعيار '+k+' كما هي — تُرحَّل '+
    'للحسابات بمكافئ عيار '+D.k+' (الوزن × '+k+' ÷ '+D.k+')، ويُحفظ العيار مع القيد.';
   render();}
  $('jk').onchange=jkShow;
  render=function(){var s=[0,0,0,0];tbl(lines.map(function(l,i){
    s[0]+=l.gd;s[1]+=l.gc;s[2]+=l.cd;s[3]+=l.cc;
    return '<td>'+(i+1)+'</td><td>'+MW.esc(l.label)+'</td>'+[l.gd,l.gc,l.cd,l.cc]
     .map(function(x){return '<td class="n">'+(x?MW.fmt(x):'')+'</td>';}).join('')+
     '<td>'+MW.esc(l.note)+'</td><td class="acts">'+X+'</td>';}));
   var ok=Math.abs(s[0]-s[1])<0.011&&Math.abs(s[2]-s[3])<0.011&&lines.length;
   var k=jk(),a=[['ذهب '+k+': مدين / دائن',MW.fmt(s[0])+' / '+MW.fmt(s[1])]];
   if(k!==D.k)a.push(['المكافئ بعيار '+D.k,MW.fmt(wk(w18(s[0],k),D.k))+' / '+
    MW.fmt(wk(w18(s[1],k),D.k))]);
   kpis(a.concat([['نقد: مدين / دائن',MW.fmt(s[2])+' / '+MW.fmt(s[3])],
    ['التوازن',ok?'متوازن ✔':'غير متوازن ✘',ok]]));};
  build=function(){if(!$('notes').value.trim()){MW.toast('اكتب بيان القيد',false);
    $('notes').focus();return null;}
   if(lines.length<2){MW.toast('القيد سطران على الأقل',false);return null;}
   return {date:$('date').value,notes:$('notes').value,karat:jk(),lines:lines};};
  summary=function(){return 'البيان: '+$('notes').value+'\nعيار الذهب: '+jk()+
   '\nالأسطر: '+lines.length+'\nالتاريخ: '+$('date').value;};
  reset=function(){lines=[];$('notes').value='';$('jk').value=D.k;jkShow();};
  if(D.edit){$('date').value=D.edit.date;$('notes').value=D.edit.notes||'';
   if(D.edit.karat)$('jk').value=D.edit.karat;lines=D.edit.lines.slice();}
  jkShow();}
 // ═══ توريد ═══
 else if(K==='supply'){
  MW.ac($('smodel'),'/api/models',null);
  function chk(){var no=MW.dig($('sno').value).trim();if(!no)return Promise.resolve(false);
   if(lines.some(function(l){return l.no===no&&!l.bulk;})){
    MW.toast('الباركود مكرّر في الدفعة',false);return Promise.resolve(false);}
   return MW.get('/api/wo',{no:no,mode:'supply'}).then(function(r){
    if(!r.ok){MW.toast(r.error,false);$('sno').select();return false;}
    if(r.bulk&&!$('smodel').value)$('smodel').value=r.model||'';
    return r;});}
  $('sno').addEventListener('keydown',function(e){if(e.key==='Enter'){
   e.preventDefault();chk().then(function(r){if(r)$('smodel').focus();});}});
  function add(){chk().then(function(r){if(!r)return;
   var g=MW.num($('sg')),s=MW.num($('ss')),b=MW.num($('sb'));
   if(g+s+b<=0){MW.toast('اكتب وزن الذهب',false);$('sg').focus();return;}
   lines.push({no:r.no||MW.dig($('sno').value).trim(),bulk:!!r.bulk,model:$('smodel').value.trim(),
    gold:g,small:s,big:b,karat:+$('sk').value,diamond:MW.num($('sd')),
    note:$('sn').value.trim()});
   ['sno','smodel','sg','ss','sb','sd','sn'].forEach(function(i){$(i).value='';});
   render();$('sno').focus();});}
  $('sadd').onclick=add;
  pend=function(){return !!($('sno').value.trim()||MW.num($('sg'))>0);};
  take=function(){MW.toast('طقمٌ في خانات الإدخال لم يُضَف — اضغط «إضافة سطر» '+
   'أو امسحه ثم رحّل',false);};
  ['sg','ss','sb','sd','sn'].forEach(function(i){$(i).addEventListener('keydown',
   function(e){if(e.key==='Enter'){e.preventDefault();add();}});});
  render=function(){var reg=0;tbl(lines.map(function(l,i){
    reg+=w18(l.gold+l.small+l.big*(1-D.disc),l.karat);
    return '<td>'+(i+1)+'</td><td class="n">'+MW.esc(l.no)+'</td><td>'+
     MW.esc(l.model||'—')+'</td>'+[l.gold,l.small,l.big].map(function(x){
     return '<td class="n">'+(x?MW.fmt(x):'')+'</td>';}).join('')+'<td>'+l.karat+
     '</td><td class="n">'+(l.diamond?MW.fmt(l.diamond):'')+'</td><td class="acts">'+
     X+'</td>';}));
   kpis([['الأطقم',lines.length],['الوزن المقيد التقريبي ('+U+')',
    MW.fmt(wk(reg,D.k)),1]]);};
  build=function(){if(!lines.length){MW.toast('أضف طقماً واحداً على الأقل',false);
    return null;}return {src:+$('src').value,scrap_karat:scrapK(),
    date:$('date').value,notes:$('notes').value,lines:lines};};
  summary=function(){return ($('src').selectedOptions[0]||{}).text+'\nعدد الأطقم: '+
   lines.length+'\nالتاريخ: '+$('date').value;};
  reset=function(){lines=[];render();$('notes').value='';};
  render();}
 $('clear').onclick=function(){if(lines.length&&!confirm('تفريغ الأسطر؟'))return;
  reset();};
 var busy=false,EDIT=D.edit||null,
  PURL=EDIT?('/api/edit/'+K+'/'+EDIT.eid):('/api/post/'+K);
 $('post').onclick=function(){if(busy)return;if(pend()){take();if(pend())return;}
  var p=build();if(!p)return;
  MW.confirm(EDIT?'تأكيد التعديل':'تأكيد الترحيل',summary()+(EDIT?
   '\n\nيُحفظ في مكانه برقمه '+EDIT.no+' — وينعكس في الدفاتر الآن.':
   '\n\nتُرحَّل في الدفاتر الآن.'))
  .then(function(y){if(!y)return;busy=true;var b=$('post');b.disabled=true;
   var t=b.textContent;b.textContent=EDIT?'… جارٍ الحفظ':'… جارٍ الترحيل';
   p.nonce=NONCE;
   MW.post(PURL,p).then(function(r){busy=false;b.disabled=false;
    b.textContent=t;if(!r.ok){if(r.locked&&r.unlock){location.href=r.unlock+
     '?next='+encodeURIComponent(location.pathname+location.search);return;}
     MW.toast(r.error||'تعذّر الترحيل',false);return;}
    // بعد حفظ التعديل تُفرَّغ الصفحة أيضاً — كان بيان السند يبقى معروضاً
    reset();lines=[];if(EDIT){b.style.display='none';
     $('clear').style.display='none';}
    NONCE=nn();var ok=$('okbox');ok.style.display='block';
    if(r.queued){ok.innerHTML='⏳ '+MW.esc(r.msg);MW.toast(r.msg,true);
     ok.scrollIntoView({behavior:'smooth',block:'center'});return;}
    ok.innerHTML='✔ '+MW.esc(r.msg)+(r.links||[]).map(function(l){
     return ' <a class="btn sm gh" target="_blank" rel="noopener" href="'+
     MW.esc(MW.base+l[1])+'">'+MW.esc(l[0])+'</a>';}).join('');
    ok.scrollIntoView({behavior:'smooth',block:'center'});
    MW.toast((EDIT?'تم حفظ التعديل: ':'تم الترحيل: ')+(r.no||''),true);});});};
 window.addEventListener('beforeunload',function(e){if(lines.length){
  e.preventDefault();e.returnValue='';}});
})();
"""


# ══════════════════════════════════════════════════════════════════
#  الترحيل — بدوالّ البرنامج نفسها، بعد تحقّقٍ صارم من كل خانة
# ══════════════════════════════════════════════════════════════════

def _clean(v, deep=0):
    """ما أرسله الجوال (5.12.139): رقمٌ لا نهاية له أو أكبر مما تحفظه القاعدة،
    وحرفٌ لا يُكتب ← فارغ، فيُردّ برسالة خانته لا بصفحة خطأ."""
    if isinstance(v, float):
        return v if -1e15 < v < 1e15 else None
    if isinstance(v, int):
        return v if -2 ** 53 <= v <= 2 ** 53 else None
    if isinstance(v, str):
        return v.encode("utf-8", "ignore").decode("utf-8").replace("\0", "")
    if deep > 8:
        return None
    if isinstance(v, list):
        return [_clean(x, deep + 1) for x in v]
    if isinstance(v, dict):
        return {_clean(k): _clean(x, deep + 1) for k, x in v.items()}
    return v


def _f(v, name, lo=0.0, hi=1e9):
    """رقمٌ آمن: لا نصّ ولا سالب ولا ما لا نهاية."""
    try:
        x = float(v or 0)
    except (TypeError, ValueError):
        raise ValueError(f"قيمةٌ غير صحيحة في «{name}»")
    if x != x or x < lo or x > hi:
        raise ValueError(f"قيمةٌ خارج الحدود في «{name}»")
    return x


def _txt(v, n=200):
    return " ".join(str(v or "").split())[:n]


def _id(v, name):
    try:
        i = int(v)
    except (TypeError, ValueError):
        raise ValueError(f"اختر {name}")
    if not 0 < i < 2 ** 53:
        raise ValueError(f"اختر {name}")
    return i


def _post_date(v):
    d = _date(v)
    if not d:
        raise ValueError("اكتب التاريخ")
    if d > _today().isoformat():
        from models import fiscal
        fiscal._assert_in_year(d)        # بدأت بعدها سنة ⇐ رسالةٌ تدلّ عليها
        raise ValueError("لا يُرحَّل من الرابط بتاريخٍ بعد اليوم")
    return d


def _entity(conn, eid):
    r = conn.execute("SELECT * FROM entities WHERE id=? AND is_deleted=0",
                     (eid,)).fetchone()
    if not r:
        raise ValueError("الطرف غير موجود — اختره من الاقتراحات")
    return r


def _karat(v):
    k = int(_f(v, "العيار", 0, 99))
    if k not in KARATS:
        raise ValueError("عيارٌ غير معروف")
    return k


def _gold_src(conn, v, karat_v):
    """(حساب الذهب، عيار الكسر) — حسابٌ من مخازن الذهب وحدها."""
    from models.accounts import SCRAP_BOX
    aid = _id(v, "الحساب")
    row = next((a for a in _gold_accounts(conn) if a["id"] == aid), None)
    if row is None:
        raise ValueError("الحساب ليس من مخازن الذهب")
    karat = None
    if row["code"] == SCRAP_BOX:
        karat = _karat(karat_v)
    return aid, karat


def _lines_of(data, key="lines"):
    rows = data.get(key) or []
    if not isinstance(rows, list) or not rows:
        raise ValueError("أضف سطراً واحداً على الأقل")
    if len(rows) > MAX_LINES:
        raise ValueError("الأسطر أكثر من المسموح في مستندٍ واحد")
    return [r for r in rows if isinstance(r, dict)]


def _invoice_input(conn, kind, data, orig=None, items=()):
    """(الطرف، الحساب، العيار، التاريخ، الضريبة، البيان، السلة) من خانات
    النموذج — مُتحقَّقاً. `orig` في التعديل: {طقم: (الوزن المخزَّن، الأجر
    المخزَّن)} فيبقى ما لم يُغيَّر كما هو بلا تقريبٍ ذهاباً وإياباً."""
    from models import inventory
    from models import wo_moves as wm
    from services import karat_view as kv
    orig = orig or {}
    pid = _id(data.get("party"), "الطرف")
    ent = _entity(conn, pid)
    internal = ent["entity_type"] == "internal"
    src, karat = _gold_src(conn, data.get("src"), data.get("scrap_karat"))
    date = _post_date(data.get("date"))
    vat = bool(data.get("vat")) and not internal
    desc = _txt(data.get("notes"), 300)
    wk = wm.SALE if kind == "sale" else wm.RETURN

    def _item(li):
        # 5.12.94: سطرٌ من الفاتورة المعدَّلة يحمل رقمه (كما في الشاشة) —
        # فسطرا رقمٍ تجميعي واحد لا يختلطان؛ والمُضاف حديثاً بلا رقم
        v = str(li.get("item") or "")
        return int(v) if v.isdigit() and int(v) in items else None
    cart = []
    for li in _lines_of(data):
        if li.get("wage_only"):
            cart.append({"wage_only": True, "weight": 0.0,
                         "item_id": _item(li),
                         "amount": _f(li.get("amount"), "مبلغ الأجر", 0.01),
                         "note": _txt(li.get("note"), 120)})
            continue
        wo = inventory.get_wo_by_no(conn, _txt(li.get("no"), 40))
        if wo is None:
            raise ValueError(f"الباركود {li.get('no')} غير موجود")
        k = _karat(li.get("karat"))
        wv = _f(li.get("weight"), "الوزن", 0.0, 1e6)
        if wv <= 0:
            raise ValueError(f"اكتب وزن الطقم {wo['work_order_no']}")
        w18 = kv.store(wv, k)
        o = orig.get(wo["id"])
        if o and abs(kv.g(o[0], k) - wv) <= 0.0051:
            w18 = o[0]          # سطر الفاتورة المعدَّلة كما كان
        elif not wo["is_bulk"]:
            # الوزن كما هو مخزَّن إن لم يُغيَّر — بلا تقريبٍ ذهاباً وإياباً
            avail = float(wm.default_weight(conn, wo, wk))
            if avail and abs(kv.g(avail, k) - wv) <= 0.0051:
                w18 = avail
        rate = _f(li.get("wage"), "الأجر", 0.0, 1e6)
        r18 = kv.rate_store(rate, k)
        if o and o[1] is not None and abs(kv.rate(o[1], k) - rate) <= 0.0051:
            r18 = o[1]
        cart.append({"work_order_id": wo["id"], "weight": w18, "karat": k,
                     "item_id": _item(li),
                     "diamond": _f(li.get("diamond"), "الماس", 0.0, 1e5),
                     "wage_override": None if internal else r18})
    return pid, ent, src, karat, date, vat, desc, cart


def _inv_links(docs):
    links = []
    for d in docs:
        links.append((f"🖼 صور {d['invoice_no']}",
                      f"/doc/invoice_models/{d['id']}"))
        links.append((f"📄 الفاتورة {d['invoice_no']}",
                      f"/doc/invoices/{d['id']}"))
    return links


def _post_invoice(conn, kind, data):
    from models import invoices
    pid, ent, src, karat, date, vat, desc, cart = _invoice_input(conn, kind,
                                                                 data)
    fn = invoices.create_sale if kind == "sale" else invoices.create_sale_return
    res = fn(conn, pid, cart, date, WEB_USER, vat, desc,
             source_account_id=src, scrap_karat=karat)
    docs = [res] + ([res["split"]] if res.get("split") else [])
    links = _inv_links(docs)
    nos = " · ".join(d["invoice_no"] for d in docs)
    label = "فاتورة المبيعات" if kind == "sale" else "فاتورة المرتجع"
    return {"ok": True, "no": nos, "id": res["id"], "links": links,
            "msg": f"رُحّلت {label} {nos} — «{ent['name']}»"}


def _voucher_input(conn, data, old=None):
    """خانات السند من النموذج مُتحقَّقةً ← معاملات `create_voucher` كما
    ترسلها شاشة السندات. `old`: السند الذي يُعدَّل."""
    pid = data.get("party")
    aid = data.get("account")
    if not pid and aid:
        # 5.12.94: حساب جهةٍ اختير من الدليل ← سندُ الجهة نفسها، كما في شاشة
        # السندات (رصيدها وتحليلها ومصروف العامل) — كان يُسجَّل بلا جهة
        r = conn.execute("SELECT id FROM entities WHERE is_deleted=0 AND"
                         " account_id=? ORDER BY id DESC LIMIT 1",
                         (_id(aid, "الحساب"),)).fetchone()
        if r:
            pid = r["id"]
    if pid:
        pid = _id(pid, "الجهة")
        ent = _entity(conn, pid)
        target = ent["name"]
        aid = None
    else:
        aid = _id(aid, "الحساب")
        a = conn.execute("SELECT code, name FROM accounts WHERE id=? AND"
                         " is_active=1 AND is_postable=1", (aid,)).fetchone()
        if not a:
            raise ValueError("الحساب غير صالح — اختر حساباً قابلاً للترحيل")
        target = f"{a['code']} — {a['name']}"
        pid = None
    was = str((old["cash_account_code"] if old else "") or "")
    # 5.12.94: كل صناديق البرنامج وبنوكه. وتعديلٌ بلا صندوقٍ مُرسَل (صفحةٌ
    # قديمة على الجوال) يُبقي صندوق السند — كان ينقله إلى الرئيسي بصمت
    box = str(data.get("box") or was or "1400")
    if box != was and box not in {c for c, _n in _voucher_boxes(conn)}:
        raise ValueError("الصندوق أو البنك غير معروف — اختره من القائمة")
    rows = []
    for r in _lines_of(data, "rows"):
        if r.get("kind") == "gold":
            rows.append({"kind": "gold",
                         "weight": _f(r.get("weight"), "الوزن", 0.01, 1e6),
                         "karat": _karat(r.get("karat")),
                         "notes": _txt(r.get("notes"), 120)})
        elif r.get("kind") == "cash":
            rows.append({"kind": "cash",
                         "amount": _f(r.get("amount"), "المبلغ", 0.01, 1e10),
                         "notes": _txt(r.get("notes"), 120)})
    if not rows:
        raise ValueError("أضف سطراً واحداً على الأقل")
    kw = {"entity_id": pid, "account_id": aid, "rows": rows,
          "cash_account_code": box, "notes": _txt(data.get("notes"), 300)}
    # 5.12.94: حساب الذهب «إلى/من حساب» — والتحقق منه في `create_voucher`
    # نفسها. وما لم يُرسَل: صندوق الكسر، وفي التعديل حسابُ السند كما هو
    if data.get("gacc"):
        kw["gold_account_id"] = _id(data["gacc"], "حساب الذهب")
    return target, kw


def _post_voucher(conn, kind, data):
    from models import vouchers
    target, kw = _voucher_input(conn, data)
    res = vouchers.create_voucher(
        conn, kind, _post_date(data.get("date")), WEB_USER, **kw)
    label = "سند القبض" if kind == "receipt" else "سند الصرف"
    return {"ok": True, "no": res["voucher_no"], "id": res["id"],
            "links": [(f"📄 {label} {res['voucher_no']}",
                       f"/doc/vouchers/{res['id']}")],
            "msg": f"رُحّل {label} {res['voucher_no']} — {target}"}


def _journal_karat(data):
    """5.12.61: عيار الذهب المُدخل في قيد الرابط — كخانة شاشة القيد في
    البرنامج. ما لم يُرسَل (نسخة جوالٍ قديمة) فعيار المصنع."""
    from services import karat_view as kv
    try:
        k = int(data.get("karat") or 0)
    except (TypeError, ValueError):
        k = 0
    if not k:
        return kv.active()
    if k not in KARATS:
        raise ValueError(f"عيار غير مدعوم: {k}")
    return k


def _journal_input(conn, data):
    """(البيان، الأسطر، العيار) — الأوزان تُكتب بعيار القيد وتُرحَّل بمكافئ
    عيار 18 (وحدة الدفتر)، وفرق التقريب يُسوّى كما في البرنامج."""
    from models import journal
    from services import karat_view as kv
    desc = _txt(data.get("notes"), 300)
    if not desc:
        raise ValueError("اكتب بيان القيد")
    k = _journal_karat(data)
    lines, entered = [], []
    for li in _lines_of(data):
        aid = _id(li.get("account"), "الحساب")
        if not conn.execute("SELECT 1 FROM accounts WHERE id=? AND"
                            " is_active=1 AND is_postable=1",
                            (aid,)).fetchone():
            raise ValueError("حسابٌ غير قابل للترحيل في القيد")
        gd = _f(li.get("gd"), "مدين ذهب", 0, 1e7)
        gc = _f(li.get("gc"), "دائن ذهب", 0, 1e7)
        lines.append({
            "account_id": aid,
            "gold_debit": kv.store(gd, k),
            "gold_credit": kv.store(gc, k),
            "cash_debit": round(_f(li.get("cd"), "مدين نقد", 0, 1e11), 2),
            "cash_credit": round(_f(li.get("cc"), "دائن نقد", 0, 1e11), 2),
            "line_desc": _txt(li.get("note"), 120)})
        entered.append((round(gd, 3), round(gc, 3)))
    return desc, journal.settle_karat_residual(lines, entered), k


def _post_journal(conn, data):
    from models import journal
    desc, lines, k = _journal_input(conn, data)
    eid = journal.manual_entry(conn, _post_date(data.get("date")), desc,
                               lines, WEB_USER, karat=k)
    no = conn.execute("SELECT doc_no FROM journal_entries WHERE id=?",
                      (eid,)).fetchone()
    no = (no["doc_no"] if no and no["doc_no"] else f"#{eid}")
    return {"ok": True, "no": no, "id": eid,
            "links": [(f"📄 القيد {no}", f"/doc/manual/{eid}")],
            "msg": f"رُحّل القيد {no} — {desc}"}


def _post_supply(conn, data):
    import config
    from models import inventory
    from services import karat_view as kv
    dest, karat = _gold_src(conn, data.get("src"), data.get("scrap_karat"))
    rows = []
    for li in _lines_of(data):
        k = _karat(li.get("karat"))
        rows.append({
            "wo_no": _txt(li.get("no"), 40),
            "model_no": _txt(li.get("model"), 60),
            "gold": kv.store(_f(li.get("gold"), "الذهب", 0, 1e6), k),
            "small_stones": kv.store(_f(li.get("small"), "الفصوص", 0, 1e6), k),
            "big_stones": kv.store(_f(li.get("big"), "الأحجار", 0, 1e6), k),
            "discount_rate": float(config.STONE_DISCOUNT_RATE),
            "wage_per_gram": float(config.DEFAULT_WAGE_PER_GRAM),
            "diamond": _f(li.get("diamond"), "الماس", 0, 1e5),
            "karat": k, "notes": _txt(li.get("note"), 120)})
    res = inventory.create_work_orders_batch(
        conn, rows, _post_date(data.get("date")), WEB_USER,
        dest_account_id=dest, scrap_karat=karat,
        reference=_txt(data.get("notes"), 80))
    eid = res.get("entry_id")
    wo = conn.execute("SELECT id FROM work_orders WHERE entry_id=? AND"
                      " is_deleted=0 ORDER BY id LIMIT 1", (eid,)).fetchone()
    no = conn.execute("SELECT doc_no FROM journal_entries WHERE id=?",
                      (eid,)).fetchone()
    no = (no["doc_no"] if no and no["doc_no"] else f"#{eid}")
    links = []
    if wo:
        links = [("🖼 صور الدفعة", f"/doc/supply_models/{wo['id']}"),
                 ("📄 فاتورة الوارد", f"/doc/work_orders/{wo['id']}")]
    return {"ok": True, "no": no, "id": eid, "links": links,
            "msg": f"رُحّلت دفعة التوريد {no} — {len(rows)} طقم"}


_NONCE_SQL = ("CREATE TABLE IF NOT EXISTS web_nonces(nonce TEXT PRIMARY KEY,"
              " result TEXT NOT NULL, created_at TEXT DEFAULT"
              " (datetime('now','localtime')))")


def _nonce_get(conn, nonce):
    conn.execute(_NONCE_SQL)
    r = conn.execute("SELECT result FROM web_nonces WHERE nonce=?",
                     (nonce,)).fetchone()
    if r is None:
        return None
    try:
        return json.loads(r["result"])
    except ValueError:
        return {"ok": True, "msg": "سُجّلت من قبل"}


def _nonce_put(conn, nonce, res):
    conn.execute(_NONCE_SQL)
    keep = {k: v for k, v in (res or {}).items()
            if k in ("ok", "no", "id", "msg", "links")}
    conn.execute("INSERT INTO web_nonces(nonce, result) VALUES(?,?)",
                 (nonce, json.dumps(keep, ensure_ascii=False)))
    # يكفي حفظها سنة: لا يبقى على جوالٍ ما لم يُرسل أكثر منها
    conn.execute("DELETE FROM web_nonces WHERE created_at <"
                 " datetime('now','localtime','-365 days')")


def _failed(where, e):
    """عطلٌ غير متوقّع في الحفظ: يُسجَّل، ويُقال للمستخدم إن شيئاً لم يُحفظ."""
    try:
        from services.health import log_error
        log_error(f"manager_web/{where}", e)
    except Exception:
        pass
    return {"ok": False, "error": "تعذّر الحفظ — خطأٌ في البرنامج "
                                  f"على الجهاز الرئيسي ({type(e).__name__})"}


def _guarded(data, fn, kind, action="web_post", where="post_op"):
    """كل كتابةٍ من الرابط: nonce واحد = ترحيلٌ واحد، وقفلٌ يُرتّبها،
    ومعاملةٌ ذرّية، والتسجيل مسموحٌ من البرنامج — وإلا سببٌ مفهوم."""
    from database.database import db, is_busy
    nonce = _txt(data.get("nonce"), 40)
    if len(nonce) < 8:
        return {"ok": False, "error": "حدّث الصفحة ثم أعد المحاولة"}
    with _post_lock:
        if nonce in _nonces:
            # الضغط مرتين أو إعادة الإرسال: الأول نفسه — لا ثانٍ
            return dict(_nonces[nonce], again=True)
        try:
            with db(readonly=True) as conn:
                if not ops_enabled(conn):
                    return {"ok": False, "error": "تسجيل العمليات من الرابط "
                                                  "موقوفٌ من البرنامج"}
            with db() as conn:
                # 5.11.8: الرقم الفريد محفوظٌ في القاعدة مع العملية نفسها
                # (في المعاملة ذاتها): عمليةٌ سُجّلت على الجوال والجهاز مطفأ
                # تُرسل حين يعود — ولو أُعيد إرسالها بعد إعادة تشغيل الجهاز
                # أو انقطع الردّ، لا تُرحَّل مرتين أبداً
                old = _nonce_get(conn, nonce)
                if old is not None:
                    _nonces[nonce] = old
                    return dict(old, again=True)
                if action != "web_post" and edits_locked(conn):
                    raise ValueError(EDIT_LOCKED_MSG)
                res = fn(conn)
                _audit(conn, kind, res, action)
                _nonce_put(conn, nonce, res)
        except ValueError as e:
            return {"ok": False, "error": str(e)}
        except sqlite3.OperationalError as e:
            if not is_busy(e):
                return _failed(where, e)
            # 5.12.94: القاعدة مشغولةٌ لحظة (نسخٌ أو حفظٌ طويل): لم يُحفظ شيء.
            # «retry» يُبقي العملية على الجوال فتُرسل وحدها، ولا تُعدّ مرفوضة
            return {"ok": False, "retry": True, "error":
                    "الجهاز الرئيسي مشغولٌ الآن — لم يُحفظ شيء، أعد المحاولة"
                    " بعد لحظات"}
        except Exception as e:                   # noqa: BLE001
            return _failed(where, e)
        _nonces[nonce] = res
        while len(_nonces) > _NONCE_CAP:
            _nonces.popitem(last=False)
    if res.get("cancel_invoice"):
        try:
            from models import doc_delete
            doc_delete._announce_cancel(res["cancel_invoice"])
        except Exception:
            pass
    return res


def post_op(kind, data):
    """يرحّل عمليةً من الرابط — أو {"ok": False, "error"} بسببٍ مفهوم."""
    if kind not in dict((k, t) for k, t, _s in OPS):
        return {"ok": False, "error": "عمليةٌ غير معروفة"}

    def run(conn):
        if kind in ("sale", "sale_return"):
            return _post_invoice(conn, kind, data)
        if kind in ("receipt", "payment"):
            return _post_voucher(conn, kind, data)
        if kind == "journal":
            return _post_journal(conn, data)
        return _post_supply(conn, data)
    return _guarded(data, run, kind)


# ══════════════════════════════════════════════════════════════════
#  التعديل والحذف والدمج من الرابط (5.7.0)
# ------------------------------------------------------------------
#  بدوالّ البرنامج نفسها: الفاتورة والسند يُعدَّلان **في مكانهما** برقمهما
#  (`update_invoice` · `update_voucher`)، والقيد اليومي برقمه
#  (`editing.repost_manual`). والحذف `models.doc_delete` (يعكس القيد
#  ويُحرِّر الرقم للمستند التالي)، والدمج `operations.merge_invoices`.
# ══════════════════════════════════════════════════════════════════

EDIT_KINDS = ("sale", "sale_return", "receipt", "payment", "journal")


def _doc_for_edit(conn, kind, eid):
    from models import doc_delete
    e, d = doc_delete._doc(conn, eid)
    want = "manual" if kind == "journal" else kind
    if d["deleted"] or d["kind"] != want:
        raise ValueError("المستند غير موجود أو تغيّر — حدّث الصفحة")
    if d.get("purchase"):
        raise ValueError("فاتورة المشتريات ومرتجعها تُعدَّل من البرنامج —"
                         " شاشة «المشتريات/مرتجع المشتريات»")
    from models import fiscal
    fiscal.assert_open(conn, e["entry_date"])
    return e, d


def edit_payload(conn, kind, eid):
    """خانات المستند لتعبئة نموذجه عند التعديل — كما هي في دفاتره."""
    from services import karat_view as kv
    if kind not in EDIT_KINDS:
        raise ValueError("هذه العملية لا تُعدَّل من الرابط — عدّلها من البرنامج")
    e, d = _doc_for_edit(conn, kind, eid)
    k = int(kv.active())
    out = {"eid": e["id"], "no": d["no"], "label": _KIND_LABEL.get(
        d["kind"], ""), "date": e["entry_date"]}

    def party(pid):
        r = conn.execute("SELECT id, name, entity_type FROM entities WHERE"
                         " id=?", (pid,)).fetchone()
        return ({"id": r["id"], "label": r["name"],
                 "sub": _type_label(r["entity_type"])} if r else None)
    if kind in ("sale", "sale_return"):
        inv = conn.execute("SELECT * FROM invoices WHERE id=?",
                           (d["rec_id"],)).fetchone()
        lines = []
        for it in conn.execute(
                "SELECT it.*, w.work_order_no no, w.model_no model,"
                " COALESCE(w.is_bulk,0) bulk, COALESCE(w.is_service,0) svc"
                " FROM invoice_items it JOIN work_orders w"
                " ON w.id=it.work_order_id WHERE it.invoice_id=?"
                " ORDER BY it.id", (inv["id"],)):
            if it["svc"]:
                lines.append({"wage_only": True, "item": it["id"],
                              "amount": float(it["wages"] or 0),
                              "note": it["line_note"] or ""})
                continue
            lk = int(it["karat"] or k) or k
            r18 = float(it["wage_per_gram"] or 0)
            lines.append({"no": it["no"], "id": it["work_order_id"],
                          "item": it["id"],
                          # 5.12.53: سطر الذهب بالوزن يُعرض «بالوزن»
                          "shown": _inv_shown(it["no"]),
                          "model": (it["model"] or "").strip()
                          or ("ايطالي" if it["bulk"] else ""),
                          "weight": kv.g(float(it["registered_weight"] or 0),
                                         lk),
                          "karat": lk, "wage": kv.rate(r18, lk),
                          "diamond": float(it["diamond"] or 0),
                          "bulk": bool(it["bulk"])})
        out.update(party=party(inv["customer_id"]),
                   src=inv["source_account_id"],
                   scrap_karat=int(inv["scrap_karat"] or 0) or None,
                   date=inv["invoice_date"], vat=bool(inv["vat_applied"]),
                   notes=inv["description"] or "", lines=lines,
                   inv=inv["id"])
    elif kind in ("receipt", "payment"):
        v = conn.execute("SELECT * FROM vouchers WHERE id=?",
                         (d["rec_id"],)).fetchone()
        if abs(float(v["net_diff"] or 0)) > 1e-9 or abs(
                float(v["disc_cash"] or 0)) > 1e-9 or abs(
                float(v["disc_gold"] or 0)) > 1e-9:
            raise ValueError("في هذا السند خصمٌ أو فرق — عدّله من البرنامج")
        from models import vouchers
        rows = []
        for r in vouchers.voucher_lines(conn, v["id"]):
            if r["line_kind"] == "gold":
                rows.append({"kind": "gold", "weight": float(r["gold_weight"]),
                             "karat": int(r["gold_karat"] or 18),
                             "notes": r["line_notes"] or ""})
            else:
                rows.append({"kind": "cash",
                             "amount": float(r["cash_amount"] or 0),
                             "notes": r["line_notes"] or ""})
        acc = None
        if not v["customer_id"]:
            a = conn.execute("SELECT id, code, name FROM accounts WHERE id=?",
                             (v["target_account_id"],)).fetchone()
            acc = ({"id": a["id"], "label": a["name"], "sub": a["code"]}
                   if a else None)
        out.update(party=party(v["customer_id"]) if v["customer_id"]
                   else None, acc=acc,
                   box=v["cash_account_code"] or "1400",
                   gacc=vouchers.voucher_gold_account(conn, v)[0],
                   date=v["voucher_date"], notes=v["notes"] or "", rows=rows)
    else:
        from models import journal as _jr
        # 5.12.61: القيد يُفتح بعياره كما أُدخل (24 مثلاً)
        jk = _jr.entry_karat(conn, e["id"]) or kv.active()
        out["karat"] = jk
        lines = []
        for r in conn.execute(
                "SELECT l.*, a.code, a.name FROM journal_lines l JOIN"
                " accounts a ON a.id=l.account_id WHERE l.entry_id=?"
                " ORDER BY l.id", (e["id"],)):
            lines.append({"account": r["account_id"],
                          "label": f"{r['name']} ({r['code']})",
                          "gd": kv.g(float(r["gold_debit"] or 0), jk),
                          "gc": kv.g(float(r["gold_credit"] or 0), jk),
                          "cd": float(r["cash_debit"] or 0),
                          "cc": float(r["cash_credit"] or 0),
                          "note": r["line_desc"] or ""})
        out.update(notes=(e["user_note"] or e["description"] or ""),
                   lines=lines)
    return out


_KIND_LABEL = {"sale": "فاتورة المبيعات", "sale_return": "فاتورة المرتجع",
               "receipt": "سند القبض", "payment": "سند الصرف",
               "manual": "القيد اليومي", "fixing": "التسكير"}


def _edit_invoice(conn, kind, eid, data):
    from models import invoices
    _e0, d = _doc_for_edit(conn, kind, eid)
    orig = {r["work_order_id"]: (float(r["registered_weight"] or 0),
                                 float(r["wage_per_gram"])
                                 if r["wage_per_gram"] is not None else None)
            for r in conn.execute(
                "SELECT work_order_id, registered_weight, wage_per_gram"
                " FROM invoice_items WHERE invoice_id=?", (d["rec_id"],))}
    items = {r[0] for r in conn.execute(
        "SELECT id FROM invoice_items WHERE invoice_id=?", (d["rec_id"],))}
    pid, ent, src, karat, date, vat, desc, cart = _invoice_input(
        conn, kind, data, orig, items)
    res = invoices.update_invoice(
        conn, d["rec_id"], cart, WEB_USER, apply_vat=vat, description=desc,
        invoice_date=date, source_account_id=src, scrap_karat=karat,
        entity_id=pid)
    # 5.12.94: سطرٌ بالوزن حُذف من الفاتورة — بطاقته الداخلية تُطوى كما في
    # شاشة المبيعات، فلا يبقى في المخزون ذهبٌ مخفيٌّ بلا رقم
    from models import inventory
    inventory.retire_weight_stubs(conn, list(orig), WEB_USER)
    label = _KIND_LABEL[kind]
    return {"ok": True, "no": res["invoice_no"], "id": res["id"],
            "links": _inv_links([res]), "edited": True,
            "msg": f"عُدّلت {label} {res['invoice_no']} في مكانها — "
                   f"«{ent['name']}»"}


def _edit_voucher(conn, kind, eid, data):
    from models import vouchers
    _e0, d = _doc_for_edit(conn, kind, eid)
    v = conn.execute("SELECT * FROM vouchers WHERE id=?",
                     (d["rec_id"],)).fetchone()
    if abs(float(v["net_diff"] or 0)) > 1e-9 or abs(
            float(v["disc_cash"] or 0)) > 1e-9 or abs(
            float(v["disc_gold"] or 0)) > 1e-9:
        raise ValueError("في هذا السند خصمٌ أو فرق — عدّله من البرنامج")
    target, kw = _voucher_input(conn, data, v)
    res = vouchers.update_voucher(
        conn, d["rec_id"], WEB_USER, kind=kind,
        voucher_date=_post_date(data.get("date")), **kw)
    label = _KIND_LABEL[kind]
    return {"ok": True, "no": res["voucher_no"], "id": res["id"],
            "edited": True,
            "links": [(f"📄 {label} {res['voucher_no']}",
                       f"/doc/vouchers/{res['id']}")],
            "msg": f"عُدّل {label} {res['voucher_no']} في مكانه — {target}"}


def _edit_journal(conn, eid, data):
    from models import editing
    e0, d = _doc_for_edit(conn, "journal", eid)
    desc, lines, k = _journal_input(conn, data)
    new = editing.repost_manual(conn, e0["id"], _post_date(data.get("date")),
                                desc, lines, WEB_USER, karat=k)
    no = conn.execute("SELECT doc_no FROM journal_entries WHERE id=?",
                      (new,)).fetchone()["doc_no"] or f"#{new}"
    return {"ok": True, "no": no, "id": new, "edited": True,
            "links": [(f"📄 القيد {no}", f"/doc/manual/{new}")],
            "msg": f"عُدّل القيد {no} برقمه — {desc}"}


def edit_op(kind, eid, data):
    """يحفظ تعديل مستندٍ من الرابط — في مكانه وبرقمه."""
    if kind not in EDIT_KINDS:
        return {"ok": False, "error": "هذه العملية لا تُعدَّل من الرابط"}

    def run(conn):
        if kind in ("sale", "sale_return"):
            return _edit_invoice(conn, kind, eid, data)
        if kind in ("receipt", "payment"):
            return _edit_voucher(conn, kind, eid, data)
        return _edit_journal(conn, eid, data)
    return _guarded(data, run, kind, "web_edit", "edit_op")


def delete_op(data):
    """حذف مستندٍ وعكس قيده من الرابط (وتحرير رقمه) — والفاتورة الضريبية
    تُعكس بمرتجع بدل الحذف."""
    from models import doc_delete
    try:
        eid = int(data.get("eid"))
    except (TypeError, ValueError):
        return {"ok": False, "error": "مستندٌ غير معروف"}

    def run(conn):
        d = doc_delete.describe(conn, eid)
        if d.get("can_delete"):
            res = doc_delete.delete(conn, eid, WEB_USER, "من رابط المدير")
            if res["src"] == "invoices":
                res["cancel_invoice"] = res["sid"]
            res["id"] = eid
            return res
        if d.get("can_reverse") and data.get("reverse"):
            res = doc_delete.reverse_vat(conn, eid, WEB_USER)
            res["id"] = eid
            return res
        raise ValueError(d.get("why") or "لا يُحذف هذا المستند")
    return _guarded(data, run, "delete", "web_delete", "delete_op")


def merge_op(data):
    """دمج فواتير الجهة في الأولى منها — والأخرى تُلغى ويتحرّر رقمها."""
    from models import operations
    ids = data.get("ids")
    if not isinstance(ids, list) or not 2 <= len(ids) <= 40:
        return {"ok": False, "error": "اختر فاتورتين أو أكثر للدمج"}
    try:
        ids = [int(i) for i in ids]
    except (TypeError, ValueError):
        return {"ok": False, "error": "فاتورةٌ غير معروفة"}

    def run(conn):
        r = operations.merge_invoices(conn, ids, WEB_USER,
                                      notes="من رابط المدير")
        return {"ok": True, "no": r["invoice_no"], "id": r["id"],
                "links": _inv_links([{"id": r["id"],
                                      "invoice_no": r["invoice_no"]}]),
                "msg": f"دُمجت {'، '.join(r['merged'])} في الفاتورة "
                       f"{r['invoice_no']} ({r['items']} بنداً) — وأرقام "
                       "المدموجة حُرِّرت للفواتير التالية"}
    return _guarded(data, run, "merge", "web_merge", "merge_op")


def _audit(conn, kind, res, action="web_post"):
    from services.audit import log_action
    try:
        log_action(conn, WEB_USER, action, kind, res.get("id"),
                   f"من رابط المدير: {res.get('msg', '')}")
    except Exception:
        pass
