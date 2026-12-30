# -*- coding: utf-8 -*-
"""خطة الحساب (3.1.0): نوع النظام · الشاشات · مدة الاشتراك · الأجهزة.

يحددها المدير العام لكل حساب من «الحسابات وإيقاف المصانع»، وتُحفظ على
الخادم مع المصنع (`cloud/admin_rpc.sql` ← `auth_plan`). وعند الدخول:

* **انتهى الاشتراك** ← لا دخول حتى يُمدَّد.
* **جهازٌ زائد عن العدد المسموح** ← لا دخول من هذا الجهاز.
* **الشاشات**: لا يظهر في القائمة ولا يُفتح إلا ما حدده المدير.
* **نوعا «عميل» و«محلات»** (5.12.52 للمحلات): يبيعان ويرتجعان أي طقم
  بوزنه وباركوده (كلاماً أو رقماً) مباشرةً من شاشة المبيعات — بلا
  حاجةٍ إلى شاشة الوارد — **أو بالوزن وحده بلا باركود** (`free_sets`).

والخطة تُحفظ على الجهاز مع الحساب فتنطبق بلا إنترنت أيضاً. والمدير
العام والحساب المحلي بلا خطة: يرون كل شيء.
"""
import datetime as _dt
import hashlib
import json

import config
from core import safefile

FACTORY, SHOP, CUSTOMER = "factory", "shop", "customer"
TYPES = ((FACTORY, "شامل"), (SHOP, "محلات"), (CUSTOMER, "عميل"))
TYPE_LABEL = dict(TYPES)

# الشاشات بأسمائها الافتراضية في القائمة (المفتاح الثابت لكل شاشة)
MAIN_SCREENS = (
    "لوحة التحكم", "دليل الموديلات", "حركة الطقم", "كشف حساب",
    "الحركة اليومية",
    "الوارد من التصنيع", "مبيعات/مرتجعات", "المشتريات/مرتجع المشتريات",
    "المبيعات",
    "المبيعات الضريبية", "المشتريات الضريبية",
    "سندات قبض/صرف", "العملاء — المبيعات والسداد", "مجموعات العملاء",
    # 5.8.2: «المشتريات» العامة صارت قسماً داخل «المشتريات الضريبية»
    "التسكيرات", "القيود اليومية",
    "تقارير المبيعات والإنتاج", "التحليل والدراسات",
)
ADMIN_SCREENS = (
    "الإغلاق اليومي", "دليل الحسابات (شجرة الحسابات)",
    "التكويد الموحّد لجهات التعامل", "أرصدة الأستاذ المساعد",
    "الأرصدة الافتتاحية المخزنية", "تسوية فواقد الورشة", "حسابات الورشة",
    "الجرد الفعلي", "إدارة وتحويل العمليات", "سجل العمليات",
    "سلامة السجل (بصمة القيود)", "صحة النظام", "مطابقة كشف البنك",
    "أرشيف المستندات والطباعة", "من عدّل ماذا بعد الترحيل",
    "المستندات المحذوفة",
    "رواتب العمال والإدارة", "الإقرار الضريبي (VAT)", "القوائم المالية",
    "تحليل مبيعات العملاء", "إنتاج خزينة التصنيع (مطابقة)",
    "تهيئة أرصدة أول المدة (تاريخ القطع)", "الإقفال السنوي",
)
ALL_SCREENS = MAIN_SCREENS + ADMIN_SCREENS
# 5.12.102: شاشةٌ تغيّر اسمها — الخطط المحفوظة على الخادم بالاسم القديم تبقى
# نافذة، وما يُحفظ الآن يحمل الاسمين فيفهمه جهازٌ لم يتحدّث بعد
RENAMED = {"تقارير مبيعات وإنتاج المصنع": "تقارير المبيعات والإنتاج"}
# شاشاتٌ أُضيفت بعد أن حُفظت خطط — تتبع شاشتها الأم في الخطط الأقدم
FOLLOWS = {"المبيعات": "مبيعات/مرتجعات",
           # 5.12.74: المشتريات/مرتجعها تتبع «مبيعات/مرتجعات» في الخطط الأقدم
           "المشتريات/مرتجع المشتريات": "مبيعات/مرتجعات",
           # 5.5: الشراء الضريبي يتبع البيع الضريبي في الخطط الأقدم
           "المشتريات الضريبية": "المبيعات الضريبية",
           # 5.6.0: الحركة اليومية تتبع كشف الحساب في الخطط الأقدم
           "الحركة اليومية": "كشف حساب",
           # 5.12.73: المستندات المحذوفة تتبع «من عدّل ماذا» في الخطط الأقدم
           "المستندات المحذوفة": "من عدّل ماذا بعد الترحيل"}

# ══ شاشاتٌ داخل الشاشات (5.12.102) ══
# الشاشة التي بجانبها سهمٌ وأقسامها — تُختار في الخطة واحداً واحداً: «ما
# أبغاه يظهر أي شاشة إلا أختاره أنا، حتى الشاشات التي تضمن شاشات بجانبها»
SUB_SCREENS = {
    "العملاء — المبيعات والسداد": ("المبيعات والسداد", "ملف الجهة",
                                    "أعمار الديون"),
    "التحليل والدراسات": ("حركة الرصيد", "أعمار الموديلات",
                          "ربحية الموديل"),
    # 5.2.7: بصمة القيود · وما رُحّل بتاريخٍ مغاير لتاريخ النظام
    "سلامة السجل (بصمة القيود)": ("بصمة القيود",
                                   "بتاريخٍ مغاير لتاريخ النظام",
                                   "سلامة المخزون"),
    "القوائم المالية": ("ميزان المراجعة", "قائمة المركز المالي",
                        "قائمة الدخل", "التغيرات في حقوق الملكية",
                        "التدفقات النقدية",
                        "تسويات نهاية الفترة والقوائم الختامية"),
    # 5.12.21: ملخص قسم التصنيع وحده — شاشةٌ مستقلة
    "الوارد من التصنيع": ("ملخص قسم التصنيع",),
}
# ما يفتح شاشةً مستقلة من السهم (لا تبويباً في شاشته الأم): القسم ← أمّه
SUB_ALONE = {"ملخص قسم التصنيع": "الوارد من التصنيع"}
# علامةٌ في قائمة الشاشات: حُفظت الخطة والأقسام معروضةٌ للاختيار — فلا
# يظهر إلا المختار بالضبط. وبلاها (خطةٌ أقدم) تبقى الأقسام كما كانت.
STRICT = "::strict"
# 5.12.110: علامةٌ في قائمة الشاشات: زرّ «🗑 حذف» في كشف الحساب مخفيٌّ لهذا
# الحساب. تُحفظ مع الشاشات — فلا يتغيّر شيءٌ في الخادم — ونسخةٌ أقدم تتجاهلها
NO_DELETE = "::no_delete"
# 5.12.141: علامةٌ: رابط المدير لهذا الحساب «مباشر» وحده — بلا نسخةٍ سحابية
NO_CLOUD = "::no_cloud"
# وعلامةٌ: «كل الشاشات» مع علاماتٍ أخرى — القائمة صريحةٌ لنسخةٍ أقدم، وهذه
# النسخة تقرؤها «الكل» فتظهر له الشاشة التي تُضاف في أي تحديث
ALL_MARK = "::all"


def sub_key(parent, label):
    """مفتاح القسم في قائمة شاشات الخطة: «القوائم المالية ‹ قائمة الدخل»."""
    return f"{parent} ‹ {label}"


ALL_SUBS = tuple(sub_key(p, s) for p, subs in SUB_SCREENS.items()
                 for s in subs)

# شاشات التصنيع — لا تلزم المحل ولا العميل
_WORKSHOP = {"تسوية فواقد الورشة", "حسابات الورشة",
             "رواتب العمال والإدارة", "إنتاج خزينة التصنيع (مطابقة)",
             "تقارير المبيعات والإنتاج"}

PRESETS = {
    FACTORY: ALL_SCREENS,
    SHOP: tuple(s for s in ALL_SCREENS if s not in _WORKSHOP),
    # العميل: يبيع ويرتجع ويقبض ويرى كشوفه — بلا وارد ولا تصنيع
    CUSTOMER: (
        "لوحة التحكم", "دليل الموديلات", "حركة الطقم", "كشف حساب",
        "الحركة اليومية",
        "مبيعات/مرتجعات", "المشتريات/مرتجع المشتريات", "المبيعات",
        "سندات قبض/صرف", "العملاء — المبيعات والسداد",
        "مجموعات العملاء", "التسكيرات", "القيود اليومية",
        "الإغلاق اليومي", "دليل الحسابات (شجرة الحسابات)",
        "التكويد الموحّد لجهات التعامل", "الأرصدة الافتتاحية المخزنية",
        "أرشيف المستندات والطباعة", "القوائم المالية",
    ),
}

# الخطة النافذة في هذه الجلسة — None = بلا قيود (مدير/محلي/خادم قديم)
_current = None


# ══════════════════════════════════════════════════════════════════
#  الجلسة
# ══════════════════════════════════════════════════════════════════

def set_current(p):
    global _current
    _current = normalize(p) if p else None


def current():
    return _current


def kind():
    return (_current or {}).get("type") or ""


def free_sets():
    """هل يُباع الطقم غير المسجّل بإدخال وزنه مباشرةً — وبالوزن وحده بلا
    باركود؟ (نوعا «عميل» و«محلات» — 5.12.52)"""
    return kind() in (CUSTOMER, SHOP)


def allowed(screen_key):
    """هل تظهر هذه الشاشة في القائمة وتُفتح؟"""
    return allows(_current, screen_key)


def allows(p, screen_key):
    """هل تُظهر الخطة `p` هذه الشاشة؟ (`allowed` للخطة النافذة)"""
    if not p:
        return True
    scr = p.get("screens")
    if not scr:
        return True
    if screen_key in SUB_ALONE:          # شاشةٌ في سهم شاشةٍ أخرى
        return screen_key in chosen_subs(p, SUB_ALONE[screen_key])
    # شاشةٌ لا يعرفها الكتالوج (أُضيفت بعد إعداد الخطة) لا تُحجب
    if screen_key not in ALL_SCREENS:
        return True
    if STRICT in scr:                    # ما اختاره المدير بالضبط
        return screen_key in scr
    # شاشةٌ أُضيفت للكتالوج بعد حفظ خطط (5.2.4) تتبع شاشتها الأم:
    # «المبيعات» (تقريرٌ للقراءة) تظهر لمن له «مبيعات/مرتجعات»
    if screen_key not in scr and screen_key in FOLLOWS:
        return FOLLOWS[screen_key] in scr
    return screen_key in scr


def chosen_subs(p, parent):
    """أقسام الشاشة التي اختارها المدير — وهي التي تظهر في سهمها."""
    subs = SUB_SCREENS.get(parent, ())
    scr = (p or {}).get("screens")
    if not p or not scr:
        return tuple(subs)
    if not allows(p, parent):
        return ()
    if STRICT in scr:
        return tuple(s for s in subs if sub_key(parent, s) in scr)
    # خطةٌ أقدم: الأقسام كما كانت — إلا قسم التصنيع فلمن عنده التصنيع
    return tuple(s for s in subs if s not in SUB_ALONE
                 or p.get("type") == FACTORY
                 or "رواتب العمال والإدارة" in scr)


def sections(parent, p=None):
    """التبويبات التي تظهر **داخل** الشاشة. وإن لم يُختر منها شيء بقي أولها
    وحده — وهو الشاشة نفسها."""
    p = _current if p is None else p
    inner = tuple(s for s in SUB_SCREENS.get(parent, ())
                  if s not in SUB_ALONE)
    got = tuple(s for s in chosen_subs(p, parent) if s in inner)
    return got or inner[:1]


def delete_ok(p=None):
    """هل يظهر زرّ «🗑 حذف» في كشف الحساب؟ (الخطة النافذة إن لم تُعطَ)
    بلا خطة (المدير العام · حسابٌ محلي) ⇒ ظاهر."""
    p = _current if p is None else p
    return not (p or {}).get("no_delete")


def cloud_ok(p=None):
    """هل لرابط المدير في هذا الحساب نسخةٌ سحابية؟ يختاره المدير العام لكل
    حساب (5.12.141). بلا خطة ⇒ نعم، كما كان."""
    p = _current if p is None else p
    return not (p or {}).get("no_cloud")


def nav_subs(parent):
    """ما يظهر تحت سهم الشاشة في القائمة للخطة النافذة."""
    return chosen_subs(_current, parent)


def effective(p):
    """(الشاشات، الأقسام) كما تظهر الآن بالخطة `p` — لنافذة تعديلها."""
    p = normalize(p) if p else None
    return (tuple(s for s in ALL_SCREENS if allows(p, s)),
            tuple(sub_key(par, s) for par in SUB_SCREENS
                  for s in chosen_subs(p, par)))


def preset_subs(kind_):
    """أقسام الشاشات في حسابٍ جديد: «مصنع» كلها، والمحل والعميل لا شيء حتى
    يختارها المدير بنفسه."""
    return ALL_SUBS if kind_ == FACTORY else ()


def pack_screens(names, subs, no_delete=False, no_cloud=False):
    """قائمة الشاشات كما تُحفظ: فارغةٌ = كل شيء (فتظهر الشاشة الجديدة بعد أي
    تحديث)، وإلا المختار بالضبط وعلامته. و`no_delete` (5.12.110) يُخفي زرّ
    الحذف في كشف الحساب، و`no_cloud` (5.12.141) يُلغي النسخة السحابية للرابط —
    والقائمة معهما صريحةٌ دائماً، فلا تقرأ نسخةٌ أقدم العلامةَ وحدها على أنها
    «شاشةٌ واحدة» فتُخفي الباقي."""
    names = [s for s in ALL_SCREENS if s in set(names)]
    subs = [k for k in ALL_SUBS if k in set(subs)
            and k.split(" ‹ ", 1)[0] in names]
    full = len(names) == len(ALL_SCREENS) and len(subs) == len(ALL_SUBS)
    marks = ([NO_DELETE] if no_delete else []) \
        + ([NO_CLOUD] if no_cloud else [])
    if full and not marks:
        return []
    return names + subs + [STRICT] + [o for o, n in RENAMED.items()
                                      if n in names] \
        + marks + ([ALL_MARK] if full else [])


def with_cloud(p, on):
    """قائمة شاشات الخطة `p` كما تُحفظ، ومعها اختيار النسخة السحابية وحده."""
    p = normalize(p)
    off, scr = p["no_delete"], p["screens"]
    if not scr:
        return pack_screens(ALL_SCREENS, ALL_SUBS, off, not on)
    if STRICT in scr:
        return pack_screens(scr, scr, off, not on)
    # خطةٌ أقدم بلا علامة «بالضبط»: تبقى قائمتها كما هي
    return list(scr) + ([NO_DELETE] if off else []) \
        + ([] if on else [NO_CLOUD])


def count_screens(screens):
    """عدد الشاشات المختارة (بلا الأقسام ولا العلامة)."""
    n = sum(1 for s in _new_names(screens or ()) if s in ALL_SCREENS)
    return n or len(ALL_SCREENS)


# ══════════════════════════════════════════════════════════════════
#  شكل الخطة
# ══════════════════════════════════════════════════════════════════

def _new_names(names):
    """الأسماء كما هي الآن — بلا تكرار وبترتيبها."""
    return list(dict.fromkeys(RENAMED.get(str(s), str(s))
                              for s in names if s))


def parse_screens(raw):
    if not raw:
        return []
    if isinstance(raw, (list, tuple)):
        return _new_names(raw)
    try:
        v = json.loads(raw)
        return _new_names(v) if isinstance(v, list) else []
    except Exception:
        return []


def normalize(row):
    """صفّ الخادم أو المحفوظ ← قاموس موحّد."""
    row = dict(row or {})
    t = row.get("type") or row.get("plan_type") or FACTORY
    if t not in TYPE_LABEL:
        t = FACTORY
    exp = row.get("expires_at") or row.get("expires") or ""
    scr = parse_screens(row.get("screens"))
    # المحفوظ على الجهاز مقروءٌ من قبل: العلامة صارت مفتاحاً
    no_del = bool(row.get("no_delete")) or NO_DELETE in scr
    no_cloud = bool(row.get("no_cloud")) or NO_CLOUD in scr
    return {"type": t,
            "screens": [] if ALL_MARK in scr else [
                s for s in scr if s not in (NO_DELETE, NO_CLOUD)],
            "no_delete": no_del, "no_cloud": no_cloud,
            "expires_at": str(exp)[:10] if exp else "",
            "max_devices": int(row.get("max_devices") or 0),
            "devices_used": int(row.get("devices_used") or 0),
            "device_ok": bool(row.get("device_ok", True)),
            "server_today": str(row.get("server_today") or "")[:10]}


def days_left(p, today=None):
    """الأيام الباقية في الاشتراك — None إن كان بلا نهاية."""
    exp = (p or {}).get("expires_at") or ""
    if not exp:
        return None
    try:
        end = _dt.date.fromisoformat(exp)
    except ValueError:
        return None
    if today is None:
        srv = (p or {}).get("server_today") or ""
        try:
            today = max(_dt.date.fromisoformat(srv), _dt.date.today()) \
                if srv else _dt.date.today()
        except ValueError:
            today = _dt.date.today()
    return (end - today).days


def check(p, today=None):
    """يرفع ValueError برسالةٍ واضحة إن كانت الخطة تمنع الدخول."""
    if not p:
        return
    left = days_left(p, today)
    if left is not None and left < 0:
        raise ValueError(
            f"انتهى الاشتراك في {p['expires_at']}.\n\n"
            "يرجى مراجعة الإدارة لتجديده.")
    if not p.get("device_ok", True):
        raise ValueError(
            f"هذا الجهاز غير مسجّل في الاشتراك — اكتمل عدد الأجهزة "
            f"المسموح ({p.get('max_devices')}).\n\n"
            "يرجى مراجعة الإدارة لإضافة الجهاز أو تفريغ قائمة الأجهزة.")


def notice(p):
    """تنبيهٌ قبل انتهاء الاشتراك بأسبوع — أو نصٌّ فارغ."""
    left = days_left(p)
    if left is None or left > 7:
        return ""
    if left == 0:
        return "ينتهي الاشتراك اليوم — راجع الإدارة لتجديده"
    return f"يبقى على انتهاء الاشتراك {left} يوماً"


# ══════════════════════════════════════════════════════════════════
#  هوية الجهاز
# ══════════════════════════════════════════════════════════════════

def _windows_guid():
    try:
        import winreg
        k = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,
                           r"SOFTWARE\Microsoft\Cryptography", 0,
                           winreg.KEY_READ | getattr(winreg,
                                                     "KEY_WOW64_64KEY", 0))
        v, _ = winreg.QueryValueEx(k, "MachineGuid")
        return str(v or "")
    except Exception:
        return ""


def device_id():
    """معرّف ثابت للجهاز — بصمةٌ منه لا قيمته الخام.

    على ويندوز: MachineGuid (ثابتٌ مع إعادة تثبيت البرنامج). وإلا رقمٌ
    عشوائي يُحفظ مرةً في مجلد البيانات."""
    raw = _windows_guid()
    if not raw:
        f = config.BASE_DIR / "data" / "device_id.txt"
        try:
            raw = safefile.read_text(f, None).strip()
        except Exception:
            raw = ""
        if not raw:
            import uuid
            raw = uuid.uuid4().hex
            try:
                f.parent.mkdir(parents=True, exist_ok=True)
                safefile.write_text(f, raw, keep=True)
            except Exception:
                pass
    return hashlib.sha256(f"jadeite-device:{raw}".encode()).hexdigest()[:32]


def device_name():
    try:
        import platform
        return (platform.node() or "")[:60]
    except Exception:
        return ""
