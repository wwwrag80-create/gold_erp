# -*- coding: utf-8 -*-
"""قائمة الانطلاق لشركةٍ جديدة (5.12).

البرنامج يُباع لأكثر من شركة، وكل شركةٍ جديدة تبدأ فارغة: بلا اسمٍ ولا
أرصدةٍ ولا نسخةٍ احتياطية. هذه خطواتٌ قليلة بترتيبها تظهر في شاشة الترحيب
لمن يملك الإدارة — كلٌّ بعلامة ✔ حين تتمّ وزرٍّ يفتح مكانها — وتختفي وحدها
حين تكتمل كلها (أو يخفيها المدير). المصنع العامل منذ مدة لا يراها أصلاً.

القراءة وحدها هنا (لا تكتب شيئاً في الدفاتر)؛ والإخفاء إعدادٌ واحد.
"""
HIDE_KEY = "onboarding_hidden"

# (المفتاح، العنوان، الشرح)
STEPS = (
    ("identity", "هوية الشركة",
     "اسمها وعنوانها وسجلّها (والشعار إن وُجد) — تُطبع على كل ورقة"),
    ("opening", "أرصدة أول المدة",
     "أرصدة الحسابات والصناديق يوم البدء — تبدأ الدفاتر صحيحة"),
    ("first_doc", "أول عملية",
     "فاتورة بيعٍ أو سندٌ — والبرنامج يرحّل قيدها وحده"),
    ("backup", "نسخة احتياطية",
     "نسخةٌ من بيانات الشركة — ويُفضَّل مكانٌ خارجي (فلاشة)"),
    ("link", "رابط المدير",
     "يتابع المدير الحسابات من جواله لحظةً بلحظة"),
)


def _one(conn, sql, args=()):
    try:
        return conn.execute(sql, args).fetchone()
    except Exception:
        return None


def _done(conn, key):
    if key == "identity":
        try:
            from services import branding
            return branding.is_custom(conn) and \
                not branding.is_blank(branding.load(conn))
        except Exception:
            return False
    if key == "opening":
        # قيدٌ افتتاحي (شاشة أرصدة أول المدة · بطاقة الجهة · فتح السنة ·
        # حساب 3900) — أو شركةٌ عاملة منذ مدة (قيودٌ كثيرة): لا تُطالَب به
        try:
            from models.opening import OPENING_SOURCES, opening_account_ids
            q = ",".join("?" * len(OPENING_SOURCES))
            if _one(conn, f"SELECT 1 FROM journal_entries WHERE is_deleted=0 "
                          f"AND (source_table IN ({q}) OR description LIKE "
                          f"'%افتتاح%') LIMIT 1", OPENING_SOURCES):
                return True
            ids = list(opening_account_ids(conn))
            if ids and _one(conn, "SELECT 1 FROM journal_lines WHERE "
                            f"account_id IN ({','.join('?' * len(ids))}) "
                            "LIMIT 1", ids):
                return True
        except Exception:
            pass
        r = _one(conn, "SELECT COUNT(*) FROM journal_entries WHERE is_deleted=0")
        return bool(r and r[0] >= 50)
    if key == "first_doc":
        return bool(_one(conn, "SELECT 1 FROM invoices LIMIT 1")
                    or _one(conn, "SELECT 1 FROM vouchers LIMIT 1"))
    if key == "backup":
        try:
            from services import storage
            return bool(storage.list_backups())
        except Exception:
            return False
    if key == "link":
        try:
            from models.fiscal import get_setting
            return bool(get_setting(conn, "models_web_token", ""))
        except Exception:
            return False
    return False


def status(conn):
    """[{key, title, hint, done}] بترتيب الخطوات."""
    return [{"key": k, "title": t, "hint": h, "done": bool(_done(conn, k))}
            for k, t, h in STEPS]


def hidden(conn):
    try:
        from models.fiscal import get_setting
        return get_setting(conn, HIDE_KEY, "") == "1"
    except Exception:
        return False


def hide(conn, username=None):
    from models.fiscal import set_setting
    set_setting(conn, HIDE_KEY, "1", username)


def should_show(conn):
    """تظهر ما دامت خطوةٌ لم تتمّ ولم يخفها المدير."""
    if hidden(conn):
        return False
    return not all(s["done"] for s in status(conn))
