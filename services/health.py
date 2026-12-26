# -*- coding: utf-8 -*-
"""مراقب سلامة النظام — طبقة أمان بمعايير أنظمة ERP.

**الغرض**: لا يكفي أن يعمل النظام؛ يجب أن **يُثبت** أنه يعمل، وأن
يُنذر قبل وقوع الخلل لا بعده. هذه الوحدة تراقب ثلاثة أمور:

1. **سلامة القيد المزدوج** — أي اختلال في ميزان الذهب أو النقد
   يُكتشف فوراً بدل أن يظهر في تقرير بعد شهر.
2. **سلامة قاعدة البيانات** — فحص دوري خفيف يكشف التلف مبكراً.
3. **سجل الأخطاء** — كل استثناء يُسجَّل بمكانه وزمنه، فيُشخَّص
   الخلل بدل التخمين.
"""
import datetime as _dt
import json
import threading
import traceback
from pathlib import Path

import config

ERROR_LOG = "system_errors.log"
MAX_LOG_KB = 512


# ══════════════════════════════════════════════════════════════════
# 1) سجل الأخطاء
# ══════════════════════════════════════════════════════════════════

_MADE = set()


def _log_path():
    # 5.11.2: المجلد يُنشأ مرةً في الجلسة — كان يُطلب إنشاؤه مع كل سطر
    # بطء، وعلى قرصٍ مشغولٍ بالحماية جمّد ذلك الواجهة 3.6 ثانية
    d = Path(config.BASE_DIR) / "data"
    if str(d) not in _MADE:
        d.mkdir(parents=True, exist_ok=True)
        _MADE.add(str(d))
    return d / ERROR_LOG


def log_slow(stage, seconds, extra=""):
    """يسجّل عمليةً استغرقت أطول مما ينبغي.

    التجمّد اللحظي («لا يستجيب») أصعب ما يُشخَّص، لأنه يزول قبل أن
    يصل الخبر. تسجيل مرحلته وزمنها يحوّل الشكوى إلى دليل: نعرف أي
    خطوة تحديداً أبطأت، على جهاز المستخدم لا على جهاز التطوير.
    """
    try:
        p = _log_path()
        stamp = _dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        with open(p, "a", encoding="utf-8") as f:
            f.write(f"[{stamp}] بطء: {stage} — {seconds:.1f} ثانية"
                    + (f" | {extra}" if extra else "") + "\n")
        return True
    except Exception:
        return False


def log_error(where, exc, extra=""):
    """يسجّل استثناءً بمكانه وأثره الكامل.

    الأخطاء الصامتة تُفقد الثقة بالنظام؛ تسجيلها يجعل التشخيص
    دقيقاً بدل التخمين، ولا يزعج المستخدم أثناء عمله.
    """
    try:
        p = _log_path()
        # تدوير السجل فلا يكبر بلا حد
        if p.exists() and p.stat().st_size > MAX_LOG_KB * 1024:
            p.write_text("", encoding="utf-8")
        stamp = _dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        tb = "".join(traceback.format_exception(
            type(exc), exc, exc.__traceback__))[-2000:]
        with open(p, "a", encoding="utf-8") as f:
            f.write(f"\n{'=' * 60}\n[{stamp}] {where}\n")
            if extra:
                f.write(f"سياق: {extra}\n")
            f.write(tb)
        return True
    except Exception:
        return False


def recent_errors(n=20):
    """آخر الأخطاء المسجّلة — لعرضها في شاشة الصيانة."""
    try:
        p = _log_path()
        if not p.exists():
            return []
        blocks = p.read_text(encoding="utf-8").split("=" * 60)
        return [b.strip() for b in blocks if b.strip()][-n:]
    except Exception:
        return []


def clear_errors():
    try:
        _log_path().write_text("", encoding="utf-8")
        return True
    except Exception:
        return False


# ══════════════════════════════════════════════════════════════════
# 2) فحص سلامة القيد المزدوج
# ══════════════════════════════════════════════════════════════════

def check_double_entry(conn):
    """يتحقق أن كل قيد متوازن في الذهب والنقد معاً.

    اختلال قيد واحد يُفسد كل التقارير بعده، فاكتشافه فوراً أهم من
    أي ميزة. يعيد قائمة القيود المختلّة (فارغة = سليم).
    """
    from services.accounting_engine import CASH_TOL, GOLD_TOL
    # الترشيح داخل SQL عبر HAVING: الصيغة السابقة كانت تجلب **كل**
    # قيود الدفتر إلى بايثون ثم تتجاهل 99.99% منها. على دفتر فيه عشرات
    # الآلاف من القيود يعني ذلك ميجابايتات تُنقل كل نصف ساعة بلا فائدة.
    rows = conn.execute(
        "SELECT e.id, e.doc_no, e.entry_date, e.description,"
        " ROUND(SUM(l.gold_debit),3) gd, ROUND(SUM(l.gold_credit),3) gc,"
        " ROUND(SUM(l.cash_debit),2) cd, ROUND(SUM(l.cash_credit),2) cc"
        " FROM journal_entries e JOIN journal_lines l ON l.entry_id=e.id"
        " WHERE e.is_deleted=0 GROUP BY e.id"
        " HAVING ABS(SUM(l.gold_debit)-SUM(l.gold_credit)) > ?"
        "     OR ABS(SUM(l.cash_debit)-SUM(l.cash_credit)) > ?"
        " LIMIT 500", (GOLD_TOL, CASH_TOL)).fetchall()
    bad = []
    for r in rows:
        dg = abs((r["gd"] or 0) - (r["gc"] or 0))
        dc = abs((r["cd"] or 0) - (r["cc"] or 0))
        if dg > GOLD_TOL or dc > CASH_TOL:
            bad.append({
                "id": r["id"], "doc_no": r["doc_no"] or f"#{r['id']}",
                "date": r["entry_date"],
                "description": (r["description"] or "")[:50],
                "gold_diff": round(dg, 3), "cash_diff": round(dc, 2)})
    return bad


def check_orphans(conn):
    """يكشف السجلات اليتيمة: مستند بلا قيد أو قيد بلا أسطر."""
    out = []
    r = conn.execute(
        "SELECT COUNT(*) c FROM journal_entries e"
        " WHERE e.is_deleted=0 AND NOT EXISTS"
        " (SELECT 1 FROM journal_lines l WHERE l.entry_id=e.id)").fetchone()
    if r["c"]:
        out.append(f"{r['c']} قيد بلا أسطر")
    for tbl, label in (("invoices", "فاتورة"), ("vouchers", "سند")):
        try:
            r = conn.execute(
                f"SELECT COUNT(*) c FROM {tbl} t WHERE t.is_deleted=0"
                f" AND (t.entry_id IS NULL OR NOT EXISTS"
                f" (SELECT 1 FROM journal_entries e"
                f"  WHERE e.id=t.entry_id AND e.is_deleted=0))").fetchone()
            if r["c"]:
                out.append(f"{r['c']} {label} بلا قيد محاسبي")
        except Exception:
            pass
    return out


def check_db_integrity(conn):
    """فحص سلامة ملف قاعدة البيانات (كشف التلف مبكراً)."""
    try:
        r = conn.execute("PRAGMA quick_check(1)").fetchone()
        v = list(r)[0] if r else "unknown"
        return [] if str(v).lower() == "ok" else [f"تلف محتمل: {v}"]
    except Exception as e:
        return [f"تعذّر الفحص: {type(e).__name__}"]


def check_invoice_totals(conn):
    """يطابق إجماليات الفاتورة مع مجموع بنودها.

    التعديل في المكان يغيّر البنود والإجماليات معاً؛ لو انفصلا لسبب
    ما لظهرت الفاتورة بمبلغ لا يطابق تفصيلها — وهو خلل يمرّ صامتاً
    في الطباعة والكشوف. هذا الفحص يلتقطه فوراً.
    """
    bad = []
    for r in conn.execute(
            "SELECT i.id, i.invoice_no,"
            " ROUND(i.total_weight,3) tw, ROUND(i.total_wages,2) tg,"
            " ROUND(COALESCE(SUM(it.registered_weight),0),3) sw,"
            " ROUND(COALESCE(SUM(it.wages),0),2) sg"
            " FROM invoices i"
            " LEFT JOIN invoice_items it ON it.invoice_id=i.id"
            " WHERE i.is_deleted=0 GROUP BY i.id"
            " HAVING ABS(i.total_weight"
            "   - COALESCE(SUM(it.registered_weight),0)) > 0.011"
            "     OR ABS(i.total_wages"
            "   - COALESCE(SUM(it.wages),0)) > 0.011"
            " LIMIT 500"):
        dw = abs((r["tw"] or 0) - (r["sw"] or 0))
        dg = abs((r["tg"] or 0) - (r["sg"] or 0))
        if dw > 0.011 or dg > 0.011:
            bad.append({"invoice": r["invoice_no"], "id": r["id"],
                        "weight_diff": round(dw, 3),
                        "wages_diff": round(dg, 2)})
    # ══ والفاتورة وقيدها ══
    # سطر الجهة في القيد هو ما يقرؤه كشف الحساب ولوحة العملاء؛ فإن
    # خالف إجمالي الفاتورة رأى العميل في ورقته رقماً وفي كشفه آخر.
    # (تعديلٌ قديم كان يضرب القيد في نسبةٍ خاطئة إن سبقه انحراف.)
    seen = {b["id"] for b in bad}
    try:
        for r in conn.execute(
                "SELECT i.id, i.invoice_no,"
                " ROUND(i.total_weight,3) tw, ROUND(i.grand_total,2) gt,"
                " ROUND(COALESCE(SUM(l.gold_debit+l.gold_credit),0),3) jw,"
                " ROUND(COALESCE(SUM(l.cash_debit+l.cash_credit),0),2) jc"
                " FROM invoices i"
                " JOIN entities en ON en.id=i.customer_id"
                " JOIN journal_entries e ON e.id=i.entry_id"
                "  AND e.is_deleted=0"
                " LEFT JOIN journal_lines l ON l.entry_id=i.entry_id"
                "  AND l.account_id=en.account_id"
                " WHERE i.is_deleted=0 GROUP BY i.id"
                " HAVING ABS(i.total_weight - jw) > 0.011"
                "     OR ABS(i.grand_total - jc) > 0.011"
                " LIMIT 500"):
            if r["id"] in seen:
                continue
            bad.append({"invoice": r["invoice_no"], "id": r["id"],
                        "weight_diff": round(abs(r["tw"] - r["jw"]), 3),
                        "wages_diff": round(abs(r["gt"] - r["jc"]), 2),
                        "journal": True})
    except Exception:
        pass
    return bad


# الحسابات المادية: ما فيها موجودٌ فعلاً في الخزنة أو الدرج
NEGATIVE_WATCH = {
    "1100": "خزينة التصنيع",
    "1200": "الذهب المشغول",
    "1310": "صندوق الكسر",
    "1400": "الصندوق النقدي",
    "1500": "البنك",
}


def check_negative_stock(conn):
    """أرصدةٌ مادية صارت سالبة — قراءةٌ لا مَنع.

    **لماذا هنا لا عند الترحيل**: كان في النظام حارسٌ يفحص كل قيدٍ
    لحظةَ ترحيله وينبّه. وأُلغي لأن الرصيد السالب في مصنعٍ يعمل حالةٌ
    واقعية — بضاعةٌ تخرج قبل أن يُسجَّل توريدها — فكان التنبيه يتكرّر
    على عملياتٍ سليمة حتى صار يُتجاهَل، وهذا أسوأ من غيابه.

    لكنّ السالب **الباقي** آخرَ الشهر خللٌ حقيقي: توريدٌ لم يُسجَّل،
    أو وزنٌ خرج مرتين، أو عيارٌ أُدخل خطأ. فمكانه تقريرٌ يُقرأ عند
    المراجعة لا نافذةٌ تقاطع البيع. تُقرأ الأرصدة كما هي، ولا يُمنع
    شيء ولا يُكتب شيء.
    """
    bad = []
    for code, name in NEGATIVE_WATCH.items():
        r = conn.execute(
            "SELECT COALESCE(SUM(l.gold_debit-l.gold_credit),0) g,"
            "       COALESCE(SUM(l.cash_debit-l.cash_credit),0) c"
            " FROM journal_lines l"
            " JOIN journal_entries e ON e.id=l.entry_id"
            " JOIN accounts a ON a.id=l.account_id"
            " WHERE a.code=? AND e.is_deleted=0", (code,)).fetchone()
        g = round(float(r["g"] or 0), 3)
        c = round(float(r["c"] or 0), 2)
        # هامشٌ يتجاوز خطأ التقريب وحده — لا يُقلق على مليغرام
        if g < -0.011 or c < -0.011:
            bad.append({"code": code, "name": name,
                        "gold": g if g < -0.011 else 0.0,
                        "cash": c if c < -0.011 else 0.0})
    return bad


def check_double_sold(conn):
    """أطقمٌ مفردة حركتها غير منتظمة — بيعٌ ولا شيء منها في الخزنة (بِيعت
    مرتين بلا مرتجعٍ بينهما)، أو مرتجعٌ ولا شيء منها خارجها.

    الطقم المفرد قطعةٌ واحدة: تخرج مرة، فإن عادت فبمرتجع. فظهورُه في
    فاتورتَي بيعٍ ساريتين يعني أن الذهب خرج مرة وحُوسب عليه عميلان —
    كلاهما مدينٌ بأجرته، ومخزونُ المصنع يعارض الواقع.

    **بالوزن (4.85)**: كان الفحص يعدّ فواتير البيع والمرتجع، فطقمٌ بِيع
    منه جزءٌ ثم باقيه (4.82) يُعدّ «مباعاً مرتين» وهو سليم. والحكم الآن
    لسلسلة حركته بأوزانها (`models.wo_moves`) — كما في الحفظ نفسه.

    الرقم التجميعي مستثنى: هو رصيدٌ وزني يُباع منه مراراً بطبيعته.
    """
    from models import wo_moves
    bad = []
    for w, ids in wo_moves.irregular(conn):
        mv = wo_moves.moves_of(conn, w["id"])
        q = ",".join("?" * len(ids))
        invs = " · ".join(r[0] for r in conn.execute(
            f"SELECT invoice_no FROM invoices WHERE id IN ({q})"
            " ORDER BY invoice_date, id", ids))
        bad.append({"wo": w["work_order_no"],
                    "times": sum(1 for m in mv if m["kind"] == "sale"),
                    "returns": sum(1 for m in mv
                                   if m["kind"] == "sale_return"),
                    "invoices": invs})
    return bad


def check_trial_balance(conn):
    """ميزان المراجعة كله متوازن؟ مجموع المدين = مجموع الدائن ذهباً ونقداً
    في كل الأسطر الحيّة (5.12.22) — حارسٌ فوق توازن كل قيدٍ وحده."""
    r = conn.execute(
        "SELECT COALESCE(SUM(l.gold_debit),0) gd, COALESCE(SUM(l.gold_credit),0)"
        " gc, COALESCE(SUM(l.cash_debit),0) cd, COALESCE(SUM(l.cash_credit),0)"
        " cc FROM journal_lines l JOIN journal_entries e ON e.id=l.entry_id"
        " WHERE e.is_deleted=0").fetchone()
    from services import karat_view as kv
    from services import numfmt as _nf
    out = []
    dg = (r["gd"] or 0) - (r["gc"] or 0)
    if abs(dg) >= 0.0005:
        shown = _nf.f2(kv.g(dg))
        out.append(f"الذهب: المدين ≠ الدائن — الفرق {shown} {kv.unit()}"
                   if shown.strip("-0.,") else
                   "الذهب: المدين ≠ الدائن — فرقٌ أقل من 0.01")
    if abs((r["cd"] or 0) - (r["cc"] or 0)) >= 0.005:
        out.append(f"النقد: المدين {r['cd']:.2f} ≠ الدائن {r['cc']:.2f}")
    return out


def check_chart(conn):
    """سلامة دليل الحسابات (5.12.22): رقمٌ مكرّر · حسابٌ أبوه غير موجود."""
    out = []
    for r in conn.execute("SELECT code, COUNT(*) n FROM accounts GROUP BY"
                          " code HAVING n>1 LIMIT 5"):
        out.append(f"الرقم {r['code']} مكرّر ({r['n']} حسابات)")
    for r in conn.execute(
            "SELECT a.code, a.name FROM accounts a WHERE a.parent_id IS NOT"
            " NULL AND NOT EXISTS (SELECT 1 FROM accounts p WHERE"
            " p.id=a.parent_id) LIMIT 5"):
        out.append(f"{r['code']} {r['name']}: أبوه غير موجود في الدليل")
    return out


def check_group_postings(conn):
    """مجموعةٌ (غير قابلة للترحيل) عليها أسطر قيودٍ مباشرة — تُراجَع: تحدث
    حين يُضاف حسابٌ فرعي تحت حسابٍ كانت عليه حركة (5.12.22)."""
    out = []
    for r in conn.execute(
            "SELECT a.code, a.name, COUNT(*) n FROM journal_lines l"
            " JOIN journal_entries e ON e.id=l.entry_id AND e.is_deleted=0"
            " JOIN accounts a ON a.id=l.account_id WHERE a.is_postable=0"
            " GROUP BY a.id LIMIT 5"):
        out.append(f"{r['code']} {r['name']}: مجموعةٌ عليها {r['n']} سطر"
                   " قيدٍ مباشرة")
    return out


def check_rounding_entries(conn):
    """قيود «تصفير الكسور» طرفها الآخر «فروقات التقريب» وحدها (5.12.22)."""
    from services.accounting_engine import ROUNDING_CODE
    rid = conn.execute("SELECT id FROM accounts WHERE code=?",
                       (ROUNDING_CODE,)).fetchone()
    if not rid:
        return []
    bad = conn.execute(
        "SELECT COUNT(DISTINCT e.id) FROM journal_entries e WHERE"
        " e.is_deleted=0 AND e.source_table='rounding' AND (SELECT COUNT(*)"
        " FROM journal_lines l WHERE l.entry_id=e.id AND l.account_id=?)=0",
        (rid["id"],)).fetchone()[0]
    return [f"{bad} قيد تصفيرٍ بلا «فروقات التقريب»"] if bad else []


def check_fraction_residues(conn, limit=200):
    """حساباتٌ بقي في رصيدها كسرٌ يظهر (أقل من عُشر جرام · أقل من ريال) —
    تُراجَع وتُصفَّر من «تصفير الكسور» (لا خلل في الدفتر)."""
    from services.accounting_engine import ROUNDING_CODE
    out = []
    for r in conn.execute(
            "SELECT a.code, a.name, SUM(l.gold_debit-l.gold_credit) g,"
            " SUM(l.cash_debit-l.cash_credit) c FROM journal_lines l"
            " JOIN journal_entries e ON e.id=l.entry_id AND e.is_deleted=0"
            " JOIN accounts a ON a.id=l.account_id WHERE a.is_postable=1"
            " AND a.code<>? GROUP BY a.id", (ROUNDING_CODE,)):
        g, c = abs(r["g"] or 0), abs(r["c"] or 0)
        if (0.0005 <= g < 0.1) or (0.005 <= c < 1.0):
            out.append({"code": r["code"], "name": r["name"],
                        "gold": round(r["g"] or 0, 3),
                        "cash": round(r["c"] or 0, 2)})
            if len(out) >= limit:
                break
    return out


def check_stock_docs(conn):
    """5.12.63 — المخزون مقابل مستنداته: [نصّ مشكلة]، فارغٌ إن سلم.

    · دفعة توريد يخالف قيدُها أطقمَها (القالب غير الحسابات)
    · رقم تشغيلٍ لطقمٍ مفرد مكرّر
    · ايطالي / نواعم (1210) ≠ رصيد بطاقتي 0010 و00010
    · الذهب المشغول (1200) ≠ أوزان الأطقم في الخزنة"""
    out = []
    from models import inventory as _inv
    bm = _inv.batch_mismatches(conn)
    if bm:
        out.append(f"{len(bm)} دفعة توريد يخالف قيدُها أطقمَها — "
                   + "، ".join(m["doc"] for m in bm[:5]))
    dups = _inv.duplicate_numbers(conn)
    # 5.12.64: الفواتير والسندات — المستند = قيده (و5.12.65: التسكير
    # والقيد اليدوي بعياره على صندوق الكسر)
    try:
        from models import doc_check as _dc
        dm = _dc.mismatches(conn, limit=50)
    except Exception:
        dm = []
    if dm:
        out.append(f"{len(dm)} مستنداً (فاتورة/سند/تسكير/قيد) يخالف قيدُه"
                   " ورقته — "
                   + "، ".join(f"{m['kind']} {m['doc']}" for m in dm[:5]))
    if dups:
        out.append("أرقام تشغيل مكرّرة: "
                   + "، ".join(f"{d['no']} ×{d['n']}" for d in dups[:8]))
    try:
        from models import stock_guard as _sg
        base_i = float(_sg._get(conn, "italian_diff") or 0.0)
        base_w = float(_sg._get(conn, "worked_diff") or 0.0)
        it = _sg.italian(conn)
        if it and abs(it["diff"] - base_i) > 0.011:
            out.append(f"ايطالي / نواعم (1210) يخالف بطاقتي 0010 و00010 بـ "
                       f"{it['diff']:.2f} جم")
        from models import wo_moves as _wmn
        w = None if _wmn.numeric() else _sg.worked(conn)   # 5.12.100
        if w and abs(w["diff"] - base_w) > 0.011:
            out.append(f"الذهب المشغول (1200) يخالف أطقم الخزنة بـ "
                       f"{w['diff']:.2f} جم")
    except Exception:
        pass
    return out


def full_health(conn):
    """تقرير صحة شامل — يُعرض في شاشة الصيانة."""
    unbalanced = check_double_entry(conn)
    orphans = check_orphans(conn)
    integrity = check_db_integrity(conn)
    errors = recent_errors(5)
    inv_bad = check_invoice_totals(conn)
    try:
        negatives = check_negative_stock(conn)
    except Exception:
        negatives = []
    try:
        dbl = check_double_sold(conn)
    except Exception:
        dbl = []
    # 5.12.22: ميزان المراجعة · دليل الحسابات · قيود التصفير · الكسور
    try:
        tb = check_trial_balance(conn)
    except Exception:
        tb = []
    try:
        chart = check_chart(conn)
    except Exception:
        chart = []
    try:
        grp = check_group_postings(conn)
    except Exception:
        grp = []
    try:
        rnd = check_rounding_entries(conn)
    except Exception:
        rnd = []
    try:
        fracs = check_fraction_residues(conn)
    except Exception:
        fracs = []
    try:
        stock_docs = check_stock_docs(conn)
    except Exception:
        stock_docs = []
    # السالب **لا يُفشل** التقرير: حالةٌ تُراجَع لا خللٌ في الدفتر،
    # والدفتر قد يكون متوازناً تماماً ورصيدُه سالب.
    # أما البيع المكرّر فخللٌ صريح: عميلان مدينان بطقمٍ خرج مرة.
    ok = not (unbalanced or orphans or integrity or inv_bad or dbl or tb
              or chart or rnd or stock_docs)
    return {
        "stock_docs": stock_docs,
        "trial_balance": tb,
        "chart": chart,
        "group_postings": grp,
        "rounding": rnd,
        "fractions": fracs,
        "invoice_totals": inv_bad,
        "negatives": negatives,
        "double_sold": dbl,
        "ok": ok,
        "unbalanced": unbalanced,
        "orphans": orphans,
        "integrity": integrity,
        "recent_errors": len(recent_errors(100)),
        "last_errors": errors,
    }


# ══════════════════════════════════════════════════════════════════
# 3) مراقب دوري خفيف
# ══════════════════════════════════════════════════════════════════

class HealthWorker(threading.Thread):
    """فحص دوري صامت — ينذر عند أول اختلال بدل انتظار التقارير."""

    def __init__(self, interval=1800, on_alert=None):
        super().__init__(daemon=True, name="JadeiteHealth")
        self.interval = interval
        self.on_alert = on_alert
        self._stop = threading.Event()
        self.last = {"when": "", "ok": True, "issues": []}

    def stop(self):
        self._stop.set()

    def run(self):
        if self._stop.wait(timeout=120):
            return
        while True:
            try:
                from database.database import db
                # فحص قراءة خالص: `BEGIN IMMEDIATE` كان يحجز قفل
                # الكتابة طوال مسح جدول القيود كاملاً — فيتجمّد حفظ
                # أي مستند في تلك اللحظة بلا سبب ظاهر للمستخدم.
                with db(readonly=True) as conn:
                    unbalanced = check_double_entry(conn)
                    orphans = check_orphans(conn)
                    try:
                        stock_docs = check_stock_docs(conn)
                    except Exception:
                        stock_docs = []
                issues = list(stock_docs)
                if unbalanced:
                    issues.append(f"{len(unbalanced)} قيد غير متوازن")
                issues += orphans
                self.last = {
                    "when": _dt.datetime.now().strftime("%Y-%m-%d %H:%M"),
                    "ok": not issues, "issues": issues}
                if issues and callable(self.on_alert):
                    self.on_alert(issues)
            except Exception as e:
                log_error("HealthWorker", e)
            if self._stop.wait(timeout=self.interval):
                return


_worker = None


def start_health_worker(interval=1800, on_alert=None):
    global _worker
    if _worker is None or not _worker.is_alive():
        _worker = HealthWorker(interval, on_alert)
        _worker.start()
    return _worker


def status():
    return dict(_worker.last) if _worker else {
        "when": "", "ok": True, "issues": []}
