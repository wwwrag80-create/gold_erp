# -*- coding: utf-8 -*-
"""عزل بيانات المصانع — قاعدة بيانات مستقلة لكل مصنع.

**الثغرة التي يعالجها**: كانت قاعدة البيانات ملفاً واحداً ثابتاً
(`data/gold_erp.db`) لا يعتمد على هوية المصنع. فأي حساب يدخل على نفس
الجهاز يرى بيانات كل المصانع: شجرة الحسابات نفسها والفواتير نفسها —
وهو خرق كامل لعزل مساحات العمل.

**الحل**: لكل مصنع (tenant) ملف قاعدة بيانات مستقل تماماً:

    <مجلد البيانات>/tenants/<tenant_id>/gold_erp.db

فالعميل «أ» لا يستطيع رؤية بيانات العميل «ب» ولو على الجهاز نفسه،
لأنهما لا يتشاركان ملفاً واحداً أصلاً — وهو أقوى من الترشيح بالاستعلام
لأنه عزل فيزيائي لا يمكن تجاوزه بخطأ برمجي.
"""
import os
import threading
from pathlib import Path
from core import safefile

# هوية المصنع النشطة في هذه الجلسة (تُضبط بعد تسجيل الدخول).
#
# **على مستوى البرنامج لا الخيط.** كانت محفوظة في `threading.local()`،
# وتسجيل الدخول يضبطها على خيط الواجهة وحده. فكل خيط خلفي — النسخ
# الاحتياطي والمزامنة ومراقب السلامة والنسخ السحابي — كان يراها فارغة
# فيسقط إلى الملف القديم المشترك `data/gold_erp.db` بدل قاعدة المصنع.
#
# أثر ذلك أخطر ما يكون: **النسخ الاحتياطي التلقائي كان ينسخ ملفاً غير
# الذي يعمل عليه المستخدم** — فيظن بياناته محفوظة وهي ليست كذلك، وهو
# نفس الخطأ الصامت الذي تحذّر منه `services/storage.py` في توثيقها.
#
# الجلسة الواحدة فيها مستخدم واحد، فالهوية خاصية للبرنامج كله. القفل
# يضمن أن كل خيط يرى القيمة فور ضبطها.
_lock = threading.Lock()
_active_tenant_id = None
# 5.11: سنةٌ مستقلة (لها قاعدتها) — None = قاعدة المصنع الرئيسية
_active_year = None

LEGACY_NAME = "gold_erp.db"


def set_active_tenant(tenant_id):
    """يضبط هوية المصنع للجلسة الحالية — تُستدعى بعد تسجيل الدخول."""
    global _active_tenant_id
    with _lock:
        _active_tenant_id = (tenant_id or "").strip() or None
    if _active_tenant_id:
        remember_link_tenant(_active_tenant_id)
    # عيار العرض يخصّ قاعدة المصنع نفسه، وهو محفوظ في الذاكرة تسريعاً.
    # تبديل المصنع يوجب نسيانه، وإلا قرأ مصنعٌ أرقامه بعيار غيره.
    try:
        from services import karat_view
        karat_view.reset_cache()
    except Exception:
        pass
    with _lock:
        return _active_tenant_id


def active_tenant():
    if getattr(_tl, "tpinned", False):          # خيطٌ من خيوط خادم الرابط
        return getattr(_tl, "tenant", None)
    with _lock:
        return _active_tenant_id


# ══ 5.11.10: رابط المدير يعمل والبرنامج على شاشة الدخول ══
# كان خادم الرابط يبدأ قبل الدخول وقاعدته الافتراضية (لا قاعدة المصنع)،
# فيجد الرابط «غير موجود» ويقول للجوال «أُلغي» — فيمسح الجوال نسخته كلها،
# ثم إن أُطفئ الجهاز لم يبقَ ما يُعرض. الآن يُحفظ آخر مصنعٍ دخل على هذا
# الجهاز، وخيوط الرابط تقرأ قاعدته مباشرةً ولو لم يدخل أحدٌ بعد.
LINK_TENANT_FILE = ".link_tenant"


def _link_tenant_path():
    import config
    return Path(str(config.BASE_DIR)) / LINK_TENANT_FILE


def remember_link_tenant(tid):
    try:
        p = _link_tenant_path()
        if p.exists() and safefile.read_text(p, None).strip() == tid:
            return
        safefile.write_text(p, tid, keep=True)
    except Exception:
        pass


def link_tenant():
    """آخر مصنعٍ دخل على هذا الجهاز — أو None."""
    try:
        t = safefile.read_text(_link_tenant_path(), None).strip()
        return t or None
    except Exception:
        return None


def pin_thread_tenant(tid):
    _tl.tpinned = True
    _tl.tenant = (tid or "").strip() or None


def unpin_thread_tenant():
    _tl.tpinned = False
    _tl.tenant = None


def clear_active_tenant():
    global _active_tenant_id, _active_year
    with _lock:
        _active_tenant_id = None
        _active_year = None


def set_active_year(year):
    """5.11: يوجّه البرنامج إلى قاعدة سنةٍ مستقلة (`services.year_db`) —
    أو إلى قاعدة المصنع الرئيسية بـNone."""
    global _active_year
    with _lock:
        _active_year = int(year) if year else None
    try:
        from services import karat_view
        karat_view.reset_cache()
    except Exception:
        pass
    return _active_year


def active_year():
    with _lock:
        return _active_year


# سنةٌ مثبّتة لخيطٍ بعينه (خيوط خادم الرابط): الطلب كله على سنةٍ واحدة ولو
# بُدّلت سنة البرنامج أثناءه، وصفحةُ سنةٍ سابقة تُقرأ من قاعدتها
_tl = threading.local()


def pin_thread_year(year):
    """يثبّت لهذا الخيط قاعدة سنةٍ (None = الرئيسية) بدل السنة المفتوحة."""
    _tl.pinned = True
    _tl.year = int(year) if year else None


def unpin_thread_year():
    _tl.pinned = False
    _tl.year = None


def effective_year():
    """سنة قاعدة هذا الخيط: المثبّتة له إن وُجدت، وإلا المفتوحة."""
    if getattr(_tl, "pinned", False):
        return getattr(_tl, "year", None)
    return active_year()


def shared_dir():
    """مجلّد ما يخصّ المصنع لا السنة (صور الموديلات · فهرس البحث بالصورة ·
    الصور المصغّرة · ملفّات الفوترة · ترتيب القوائم) — مشتركٌ بين سنواته.

    يُشتقّ من مسار القاعدة المفتوحة نفسها: في سنةٍ مستقلة (years/<السنة>)
    مجلّدُ المصنع فوقها، وإلا مجلّدها هي."""
    import config
    p = Path(str(config.DB_PATH)).parent
    if effective_year() and p.parent.name == "years":
        return p.parent.parent
    return p


def factory_file(name):
    """5.12.66: ملف إعدادٍ يخصّ المصنع (لوحة التحكم · حسابات الورشة…) —
    في مجلّده لا في مجلّد الجهاز، فلا يرى مصنعٌ إعدادات مصنعٍ آخر على
    الجهاز نفسه. ويعيد (المسار، مسار الجهاز القديم إن صحّ الرجوع إليه):
    القديم يُقرأ مرةً لجهازٍ عليه مصنعٌ واحد فقط (لا يُفقد ما رتّبه)."""
    import config
    new = shared_dir() / name
    old = Path(str(config.BASE_DIR)) / "data" / name
    legacy = None
    try:
        if not new.exists() and old.exists() and old != new \
                and len(list_tenant_dbs(config.BASE_DIR)) <= 1:
            legacy = old
    except Exception:
        legacy = None
    return new, legacy


def _safe_id(tid):
    """اسم مجلد آمن من هوية المصنع."""
    keep = "-_"
    return "".join(c for c in str(tid) if c.isalnum() or c in keep)[:64]


_MADE = set()


def tenant_db_path(base_dir, tenant_id=None, year=None):
    """مسار قاعدة بيانات المصنع.

    بلا هوية (أول تشغيل قبل الدخول) يُستخدم الملف الافتراضي، فيعمل
    النظام كما كان ولا تنكسر التهيئة الأولى.
    """
    base = Path(base_dir)
    tid = tenant_id if tenant_id is not None else active_tenant()
    # 5.11: سنةٌ مستقلة ← قاعدتها في years/<السنة> (و year=False: الرئيسية)
    y = effective_year() if year is None else (year or None)
    if not tid:
        if not y:
            return base / "data" / LEGACY_NAME
        d = base / "data"
    else:
        d = base / "data" / "tenants" / _safe_id(tid)
    if y:
        d = d / "years" / str(int(y))
    # 5.3.6: يُنشأ المجلد مرةً واحدة — كان يُطلب إنشاؤه مع كل قراءةٍ
    # للمسار (أكثر من ألف مرة في جولةٍ على الشاشات) وكلٌّ عمليةٌ على القرص
    key = str(d)
    if key not in _MADE:
        try:
            d.mkdir(parents=True, exist_ok=True)
            _MADE.add(key)
        except Exception:
            pass
    return d / LEGACY_NAME


def migrate_legacy_into(base_dir, tenant_id):
    """ينقل قاعدة البيانات القديمة المشتركة إلى مصنع محدد — مرة واحدة.

    يُستدعى عند أول دخول للمالك بعد الترقية، فلا تضيع بياناته السابقة
    ولا تُرى من بقية المصانع.
    """
    base = Path(base_dir)
    legacy = base / "data" / LEGACY_NAME
    target = tenant_db_path(base, tenant_id)
    if not legacy.exists() or target.exists():
        return False
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        # 5.12.119: لقطةٌ كاملة مفحوصة بجوار مكانها ثم توضع فيه دفعةً واحدة —
        # كان امتلاء القرص في منتصف النسخ يترك للحساب قاعدةً ناقصة
        from services import usb_mirror
        tmp = target.with_name(target.name + ".moving")
        try:
            usb_mirror.read_db(legacy, tmp)
            os.replace(tmp, target)
        finally:
            tmp.unlink(missing_ok=True)
        # نُبقي الأصل كنسخة احتياطية بدل حذفه
        legacy.rename(legacy.with_name("gold_erp_legacy_backup.db"))
        return True
    except Exception:
        return False


def list_tenant_dbs(base_dir):
    """قواعد بيانات المصانع الموجودة على هذا الجهاز — للمدير."""
    root = Path(base_dir) / "data" / "tenants"
    out = []
    if not root.exists():
        return out
    for d in sorted(root.iterdir()):
        f = d / LEGACY_NAME
        if f.exists():
            try:
                size = round(f.stat().st_size / 1024, 1)
            except Exception:
                size = 0
            out.append({"tenant_id": d.name, "path": str(f),
                        "size_kb": size})
    return out
