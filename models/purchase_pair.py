# -*- coding: utf-8 -*-
"""تنظيف أوزان المشتريات من حسابات مبيعات الذهب (5.12.125) — بموافقة المالك.

حتى 5.12.122 كان فتح البرنامج يضيف إلى قيد كل فاتورة مشترياتٍ ومرتجعها زوجَ
«مبيعات الذهب وزناً» (`seed.restore_gold_sale_pair`): وزنُ الشراء في «مردودات
مبيعات ذهب» ووزنُ مرتجعه في «إيرادات مبيعات ذهب»، ومقابلُهما «الذهب المسلَّم من
المخزون». أُوقفت الإضافة في 5.12.123، وهنا يُحذف ما أُضيف قبلها.

لا يُحذف إلا الزوج نفسه: سطران بالوصفين اللذين يكتبهما البرنامج، متساويان في
الوزن متعاكسان، بلا نقد، على فاتورة مشتريات. ما عدا ذلك يُترك كما هو. والزوج
متوازن، فالقيد يبقى متوازناً ولا يتغيّر رصيد عميلٍ ولا مورّدٍ ولا مخزن.

  * **نسخة احتياطية مفحوصة أولاً** — وإن تعذّرت فلا حذف (يُعاد عند الفتح التالي).
  * **السنة المقفلة لا تُمسّ**: قيد إقفالها صفّر هذه الحسابات بما فيها، وحذفُ
    السطرين بعده يُخلّ بما أُقفل.
  * المحذوف منطقياً يُنظَّف أيضاً — وإلا عاد الخطأ باستعادته.
  * يعمل في كل فتحٍ ولا يجد شيئاً بعد المرة الأولى؛ ونسخةٌ قديمة تُستعاد لاحقاً
    تُنظَّف عند فتحها.
"""
import logging

REASON = "before_purchase_clean"

# (مدين، دائن) بالوصف كما يكتبه `restore_gold_sale_pair` لكل نوع فاتورة
_PAIR = {
    "sale": ("الذهب المسلَّم من المخزون", "إيراد مبيعات ذهب (وزناً)"),
    "sale_return": ("مردودات مبيعات ذهب (وزناً)", "عودة الذهب إلى المخزون"),
}


def _closed(conn):
    """دالةٌ: هل هذا التاريخ في سنةٍ مقفلة (أو أُقفلت ثم أُعيد فتحها)؟"""
    from models import fiscal
    lock = (fiscal.lock_date(conn) or "")[:10]
    years = {str(r[0])[:4] for r in conn.execute(
        "SELECT entry_date FROM journal_entries WHERE"
        " source_table='year_close' AND is_deleted=0")}
    return lambda d: bool(lock and str(d)[:10] <= lock) or str(d)[:4] in years


def find(conn):
    """[{entry_id, doc_no, weight, lines: (معرّفا السطرين)}] — ما يُحذف."""
    if not any(r[1] == "trade"
               for r in conn.execute("PRAGMA table_info(invoices)")):
        return []
    words = [w for p in _PAIR.values() for w in p]
    by = {}
    # بما فيه المحذوف منطقياً: لو تُرك عاد الخطأ باستعادة الفاتورة
    for r in conn.execute(
            "SELECT e.id eid, COALESCE(e.doc_no,i.invoice_no,'') no,"
            " e.entry_date d, i.kind, l.id lid, l.gold_debit gd,"
            " l.gold_credit gc, l.cash_debit cd, l.cash_credit cc,"
            " l.line_desc ds FROM invoices i"
            " JOIN journal_entries e ON e.source_table='invoices'"
            "  AND e.source_id=i.id"
            " JOIN journal_lines l ON l.entry_id=e.id"
            " JOIN accounts a ON a.id=l.account_id AND a.type='revenue'"
            " WHERE i.trade='purchase' AND l.line_desc IN (?,?,?,?)"
            " ORDER BY e.id, l.id", words):
        by.setdefault(r["eid"], []).append(r)
    if not by:
        return []
    closed, out = _closed(conn), []
    for eid, ls in by.items():
        want = _PAIR.get(ls[0]["kind"])
        if len(ls) != 2 or not want or closed(ls[0]["d"]):
            continue
        dr = [x for x in ls if x["ds"] == want[0]]
        cr = [x for x in ls if x["ds"] == want[1]]
        if len(dr) != 1 or len(cr) != 1:
            continue
        dr, cr = dr[0], cr[0]
        w = float(dr["gd"] or 0)
        if w <= 0 or abs(w - float(cr["gc"] or 0)) > 0.0005 \
                or dr["gc"] or cr["gd"] \
                or any(x["cd"] or x["cc"] for x in ls):
            continue
        out.append({"entry_id": eid, "doc_no": ls[0]["no"], "weight": w,
                    "lines": (dr["lid"], cr["lid"])})
    return out


def clean():
    """يحذف الزوج من قيود المشتريات — يعيد عدد القيود التي نُظّفت."""
    from database.database import db
    from services import storage
    with db(readonly=True) as conn:
        if not find(conn):
            return 0
        path = [r[2] for r in conn.execute("PRAGMA database_list")
                if r[1] == "main"][0]
    bak = storage.make_backup(REASON, src=path)
    if not bak or not storage.verify_backup(bak)[0]:
        return 0
    from models import integrity
    from services.audit import log_action
    with db() as conn:
        rows = find(conn)
        for r in rows:
            conn.execute("DELETE FROM journal_lines WHERE id IN (?,?)",
                         r["lines"])
            integrity.mark(conn, r["entry_id"])
            log_action(conn, "system", "purchase_pair_clean",
                       "journal_entries", r["entry_id"],
                       f"{r['doc_no']}: حُذف وزن {r['weight']:.2f} جم أُضيف"
                       " خطأً إلى حسابات مبيعات الذهب")
        if rows:
            log_action(conn, "system", "purchase_pair_clean", "backup", None,
                       f"تنظيف {len(rows)} قيد مشتريات — النسخة قبله: {bak}")
    return len(rows)


def clean_quietly():
    """عند بدء التشغيل: خطؤها لا يمنع فتح البرنامج."""
    try:
        return clean()
    except Exception as e:                       # noqa: BLE001
        logging.getLogger(__name__).warning("تنظيف أوزان المشتريات: %s", e)
        return 0
