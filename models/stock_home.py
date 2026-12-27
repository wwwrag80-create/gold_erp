# -*- coding: utf-8 -*-
"""حساب المخزن الذي يقيم فيه الطقم — «بيته» في الدفتر.

**القاعدة المحاسبية**: الطقم أصلٌ في حسابٍ بعينه. دفعةٌ وُرّدت إلى
«الذهب المشغول» تبقى أطقمها فيه، ودفعةٌ وُرّدت إلى حسابٍ أنشأه المصنع
لبضاعةٍ خاصة تبقى أطقمها في ذلك الحساب. فإذا بِيع الطقم **خرج من
حسابه هو** لا من حسابٍ يُختار في الفاتورة؛ وإذا رُجّع **عاد إلى حسابه**.
وبهذا يطابق رصيد كل حسابٍ مخزني ما فيه من أطقم فعلاً — وهو ما تقوم
عليه المطابقة والجرد.

كان «من حساب» في الفاتورة يقرّر للفاتورة كلها، فطقمٌ وُرّد إلى حسابٍ
خاص ثم بِيع في فاتورةٍ «من الذهب المشغول» يُنقص المشغول ويبقى رصيده
في حسابه الخاص — رصيدان خاطئان من عمليةٍ واحدة.

  • `work_orders.stock_account_id` — بيت الطقم. يُكتب عند التوريد
    (حساب الوجهة)، وعند البضاعة الافتتاحية (الذهب المشغول)، وعند مرتجع
    طقمٍ جديد لم يُعرف من قبل (الحساب المختار في المرتجع).
  • فارغ ⇒ يتبع «من حساب» في الفاتورة (الرقم التجميعي، وما لم يُعرف
    بيته).
  • `invoice_items.stock_account_id` — الحساب الذي خرج منه السطر أو
    عاد إليه فعلاً. فارغ ⇒ حساب الفاتورة. يُحفظ مع السطر فلا يتغيّر
    تاريخ فاتورةٍ إن انتقل الطقم إلى بيتٍ آخر بعدها.

**سطر الأجر فقط**: أجرٌ يُحمَّل على العميل بلا طقم ولا ذهب (تلميع،
تعديل مقاس، أجرةٌ فاتت). بنود الفاتورة تُشير إلى طقمٍ دائماً، فيُشار
إلى طقمٍ خدميٍّ واحد «أجر» لا وزن له ولا حالة تتغيّر — يحرسه مُطلِق
في القاعدة فلا يصير «بالمخزون» من أي مسار.
"""
from services.audit import log_action

SERVICE_WO_NO = "أجر"


def ensure_schema(conn):
    wcols = {r["name"] for r in conn.execute("PRAGMA table_info(work_orders)")}
    if wcols and "stock_account_id" not in wcols:
        conn.execute("ALTER TABLE work_orders ADD COLUMN stock_account_id"
                     " INTEGER REFERENCES accounts(id)")
    if wcols and "is_service" not in wcols:
        conn.execute("ALTER TABLE work_orders ADD COLUMN is_service"
                     " INTEGER NOT NULL DEFAULT 0")
    # 4.82: الوزن الباقي في الخزنة للطقم المفرد (بيعُ جزءٍ منه) — يُشتقّ
    # من سلسلة حركته (`wo_moves.resync`)؛ NULL = وزن بطاقته كاملاً
    if wcols and "remaining_weight" not in wcols:
        conn.execute("ALTER TABLE work_orders ADD COLUMN remaining_weight"
                     " REAL")
    icols = {r["name"] for r in conn.execute(
        "PRAGMA table_info(invoice_items)")}
    if icols and "stock_account_id" not in icols:
        conn.execute("ALTER TABLE invoice_items ADD COLUMN stock_account_id"
                     " INTEGER REFERENCES accounts(id)")
    if icols and "line_note" not in icols:
        conn.execute("ALTER TABLE invoice_items ADD COLUMN line_note"
                     " TEXT NOT NULL DEFAULT ''")
    ecols = {r["name"] for r in conn.execute("PRAGMA table_info(entities)")}
    if ecols and "direct_pay" not in ecols:
        # عاملٌ/موظفٌ يُصرف له مباشرةً بلا مسير رواتب: ما يُصرف له مصروف
        conn.execute("ALTER TABLE entities ADD COLUMN direct_pay"
                     " INTEGER NOT NULL DEFAULT 0")
    vcols = {r["name"] for r in conn.execute("PRAGMA table_info(vouchers)")}
    if vcols and "staff_expense" not in vcols:
        # سند صرفٍ لعاملٍ/موظف حُمِّل مصروفاً (models.vouchers)
        conn.execute("ALTER TABLE vouchers ADD COLUMN staff_expense"
                     " INTEGER NOT NULL DEFAULT 0")
    if vcols and "expense_account_id" not in vcols:
        # 4.46: الحساب الذي حُمِّل عليه سند الصرف (لأي جهة)
        conn.execute("ALTER TABLE vouchers ADD COLUMN expense_account_id"
                     " INTEGER REFERENCES accounts(id)")
    if vcols and "gold_account_id" not in vcols:
        # 5.12.81: حساب ذهب السند — فارغاً = صندوق الكسر (models.vouchers)
        conn.execute("ALTER TABLE vouchers ADD COLUMN gold_account_id"
                     " INTEGER REFERENCES accounts(id)")
    # الطقم الخدمي لا تتغيّر حالته من أي مسار (حذف فاتورة، تعديلها،
    # إلغاء عملية): تُتجاهل الكتابة بصمت فيبقى «مباعاً» بلا وزن.
    conn.execute(
        "CREATE TRIGGER IF NOT EXISTS trg_service_wo_status"
        " BEFORE UPDATE OF status ON work_orders"
        " WHEN OLD.is_service=1 AND NEW.status<>OLD.status"
        " BEGIN SELECT RAISE(IGNORE); END")
    if wcols:
        backfill(conn)
        backfill_items(conn)


def _gold_ids(conn):
    from models import accounts as _a
    try:
        return {int(r["id"]) for r in _a.gold_accounts(conn)}
    except Exception:
        return set()


def backfill(conn):
    """يعيّن بيتاً لكل طقمٍ قائم لم يُعيَّن له — مرةً واحدة لكل طقم.

    آخر ما أدخله المخزن هو بيته: مرتجعٌ أعاده إلى حسابٍ (حساب ذلك
    المرتجع)، وإلا فالقيد الذي ورّده (سطره المدين). وما لا يُعرف له
    واحدٌ منهما يبقى فارغاً فيتبع حساب الفاتورة كما كان.
    """
    gold = _gold_ids(conn)
    rows = conn.execute(
        "SELECT id, entry_id FROM work_orders WHERE stock_account_id IS NULL"
        " AND is_bulk=0 AND COALESCE(is_service,0)=0").fetchall()
    n = 0
    for w in rows:
        acc = None
        r = conn.execute(
            "SELECT COALESCE(it.stock_account_id, i.source_account_id) a"
            "  FROM invoice_items it JOIN invoices i ON i.id=it.invoice_id"
            " WHERE it.work_order_id=? AND i.kind='sale_return'"
            "   AND i.is_deleted=0 ORDER BY i.invoice_date DESC, i.id DESC"
            " LIMIT 1", (w["id"],)).fetchone()
        if r and r["a"]:
            acc = int(r["a"])
        if acc is None and w["entry_id"]:
            for ln in conn.execute(
                    "SELECT account_id FROM journal_lines WHERE entry_id=?"
                    " AND COALESCE(gold_debit,0)>0 ORDER BY id",
                    (w["entry_id"],)):
                if not gold or int(ln["account_id"]) in gold:
                    acc = int(ln["account_id"])
                    break
        if acc is not None:
            conn.execute("UPDATE work_orders SET stock_account_id=?"
                         " WHERE id=?", (acc, w["id"]))
            n += 1
    return n


def home_of(wo):
    """بيت الطقم من صفّه — أو None (يتبع حساب العملية)."""
    try:
        if wo["is_bulk"]:
            return None
        v = wo["stock_account_id"]
    except (IndexError, KeyError):
        return None
    return int(v) if v else None


# ══ 5.12.110: «باركود 00010/0010» — فصل أو عام (من قائمة «عرض») ══
# «فصل» (الافتراضي منذ 5.2.0): للرقمين حسابهما «ايطالي / نواعم» (1210)
# وفاتورتهما المستقلة إن اجتمعا مع الأطقم. و«عام» كما كان قبل: يدخلان
# الذهب المشغول (1200) مع الأطقم ويُباعان في الفاتورة نفسها — بلا حسابٍ
# مخصّص ولا فاتورةٍ مفصولة. التبديل من `models.italian.set_mode`.
BULK_MODE_KEY = "bulk_barcode_mode"
SPLIT, GENERAL = "split", "general"


def bulk_mode(conn):
    try:
        from models import fiscal
        v = fiscal.get_setting(conn, BULK_MODE_KEY, "") or ""
    except Exception:                                # noqa: BLE001
        v = ""
    return GENERAL if v == GENERAL else SPLIT


def bulk_general(conn):
    return bulk_mode(conn) == GENERAL


def italian_account(conn):
    """حساب الرقمين التجميعيين (0010 · 00010): «ايطالي / نواعم» (1210) في
    وضع «فصل» — أو None.

    5.12.112 — وضع «عام»: لا حساب ثابتاً لهما (None) — يتبعان **الحساب
    المختار** في كل عملية (بيعٌ ومرتجعٌ ومشترياتٌ وتوريدٌ ورصيدٌ افتتاحي)
    كالأطقم تماماً، ولا بأس أن يصير رصيدهما بالسالب. وكل مسارٍ يعرف هذا:
    «بلا حساب إيطالي تبقى الحصة في الوجهة»."""
    if bulk_general(conn):
        return None
    from models.accounts import ITALIAN_GOLD
    r = conn.execute("SELECT id FROM accounts WHERE code=? AND is_active=1",
                     (ITALIAN_GOLD,)).fetchone()
    return int(r["id"]) if r else None


def line_account(conn, wo):
    """حساب سطر الفاتورة (5.2.0): الرقم التجميعي (0010 · 00010) من حساب
    الإيطالي («فصل»)، والطقم من بيته — وإلا None (يتبع حساب الفاتورة؛
    ومنه الرقمان في «عام» — 5.12.112)."""
    try:
        bulk = bool(wo["is_bulk"])
    except (IndexError, KeyError):
        bulk = False
    if bulk:
        return italian_account(conn)
    return home_account(conn, wo) if home_of(wo) else None


def home_account(conn, wo, fallback_id=None):
    """الحساب الذي يخرج منه الطقم أو يعود إليه."""
    try:
        if wo["is_bulk"]:
            ita = italian_account(conn)
            if ita:
                return ita
    except (IndexError, KeyError):
        pass
    h = home_of(wo)
    if h:
        ok = conn.execute("SELECT 1 FROM accounts WHERE id=? AND"
                          " is_active=1 AND is_postable=1",
                          (h,)).fetchone()
        if ok:
            return h
    if fallback_id:
        return int(fallback_id)
    from models.accounts import acc_id, FINISHED_GOLD
    return acc_id(conn, FINISHED_GOLD)


# حساباتٌ لها نظامها الخاص: طقمٌ مفرد فيها يُفسد مطابقتها
_NO_WO = {
    "1100": "خزينة التصنيع لتشغيل الورش — الأطقم تخرج منها بالتوريد",
    "1210": "الايطالي للرقمين 0010 و00010 وحدهما",
    "1250": "حساب تسويات الأوزان لا تقيم فيه أطقم",
    "1310": "صندوق الكسر يُمسك بالعيار — استعمل طريقة «عيارات»",
    "3900": "هذا هو الطرف الموازن للأرصدة الافتتاحية نفسه",
}


def wo_refusal(code, balance_type="both"):
    """لماذا لا تدخل أرقام الباركود هذا الحساب؟ — "" إن كانت تدخله.
    (`balance_type` لا أثر له: كل حسابٍ يقبل الذهب والنقد — 5.12.106.)

    5.12.86: أي حسابٍ في الدليل يقبل الذهب يصلح بيتاً للأطقم، ومنها ما
    يُنشئه صاحب النظام لبضاعةٍ خاصة أو أمانةٍ لدى جهة."""
    if str(code) in _NO_WO:
        return _NO_WO[str(code)]
    return ""


def check_wo_account(conn, account_id):
    """الحساب الذي تدخله أرقام الباركود متحقَّقاً منه."""
    a = conn.execute("SELECT * FROM accounts WHERE id=?",
                     (int(account_id),)).fetchone()
    if not a or not a["is_active"] or not a["is_postable"]:
        raise ValueError("الحساب غير موجود أو لا يقبل الحركة")
    why = wo_refusal(a["code"], a["balance_type"])
    if why:
        raise ValueError(f"لا تدخل أرقام الباركود «{a['name']}»: {why}")
    return int(a["id"])


def bind(conn, wo_id, account_id):
    conn.execute("UPDATE work_orders SET stock_account_id=? WHERE id=?"
                 " AND is_bulk=0 AND COALESCE(is_service,0)=0",
                 (account_id, wo_id))


def service_wo(conn, username="system"):
    """الطقم الخدمي «أجر» — يُنشأ مرةً عند أول سطر أجر."""
    r = conn.execute("SELECT * FROM work_orders WHERE is_service=1"
                     " AND is_deleted=0 ORDER BY id LIMIT 1").fetchone()
    if r:
        return r
    cur = conn.execute(
        "INSERT INTO work_orders(work_order_no, gross_weight, gold_weight,"
        " registered_weight, wage_per_gram, is_bulk, status, notes,"
        " is_service, created_by) VALUES(?,0,0,0,0,0,'sold',?,1,?)",
        (SERVICE_WO_NO, "سطر أجرٍ فقط في الفواتير — بلا ذهب ولا مخزون",
         username))
    log_action(conn, username, "create", "work_orders", cur.lastrowid,
               "الطقم الخدمي لأسطر الأجر فقط")
    return conn.execute("SELECT * FROM work_orders WHERE id=?",
                        (cur.lastrowid,)).fetchone()


def is_service(wo):
    try:
        return bool(wo["is_service"])
    except (IndexError, KeyError):
        return False


def backfill_items(conn):
    """أسطر فواتير ما قبل 4.45 بلا حسابٍ محفوظ: ما خرج منها من بيت طقمه
    نفسه يُثبَّت عليه — فلا يجرّه تبديلُ «من حساب» في تعديلٍ لاحق إلى
    حسابٍ آخر. وما خرج من غير بيته يبقى تابعاً لحساب فاتورته كما كان."""
    return conn.execute(
        "UPDATE invoice_items SET stock_account_id=("
        " SELECT w.stock_account_id FROM work_orders w"
        "  WHERE w.id=invoice_items.work_order_id AND w.is_deleted=0)"
        " WHERE stock_account_id IS NULL AND EXISTS ("
        " SELECT 1 FROM work_orders w JOIN invoices i"
        "  ON i.id=invoice_items.invoice_id"
        "  WHERE w.id=invoice_items.work_order_id AND w.is_deleted=0"
        "  AND w.is_bulk=0"
        "  AND COALESCE(w.is_service,0)=0"
        "  AND w.stock_account_id IS NOT NULL"
        "  AND w.stock_account_id=i.source_account_id)").rowcount
