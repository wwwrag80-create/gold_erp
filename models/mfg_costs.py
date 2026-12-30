# -*- coding: utf-8 -*-
"""رواتب العمال والإدارة — وتكاليف قسم التصنيع.

**المنطق المحاسبي**: العمال جهات من نوع `employee` تماماً كالموظفين،
فلكلٍّ حسابه الشخصي في شجرة الحسابات. ولكل عامل قيدُ راتبه المستقل
بسطرين (4.78 — كان قيداً واحداً للشهر):

    مدين  حـ/ مصروف رواتب عمال التصنيع (5710)   بصافي راتبه
    دائن  حـ/ حساب العامل الشخصي                 بصافي راتبه

فيظهر في كشف المصروف سطرٌ باسم كل عامل، وفي كشف حساب العامل راتبه
دائناً مع سُلفه مدينةً والصافي آلياً.

**عمود «الرصيد»** رصيدُ العامل في كشف حسابه **آخرَ الشهر المعروض**:
راتبُه المُرحَّل دائن وسنداتُ صرفه مدينة — بالسالب ما عليه وبالموجب ما
له. وهو أصدق من «مسحوبات الشهر» وحدها، لأنه يحمل باقي الشهور السابقة.

**كل شهرٍ بأرقامه (5.12.145)** — لا يغيّر شهراً مضى ما يُسجَّل بعده:

  · الرصيد والمستحق إلى آخر الشهر المعروض (كانا «إلى هذه اللحظة» فيتغيّر
    الشهر الماضي مع كل سند صرفٍ جديد).
  · الراتب المرحّل يُعرض كما رُحّل بكل أعمدته (`snap`) — لا يُحسب من جديد
    من التارجت وإنتاج العمال، فلا يخالف قيدَه.
  · الأساسي راتبُ ذلك الشهر (`salary_rates`): التغيير من شهره وما بعده.
  · الأسماء أهلُ ذلك الشهر: من أُضيف أو تُرك بعده لا يغيّره.

ولا يُطرح شيء من الصافي عند الترحيل: السحب قُيّد يوم وقوعه بسند
صرف، فطرحُه من الصافي المُرحَّل يخصمه مرتين. الصافي استحقاقُه
كاملاً، ورصيدُ حسابه يطرح السحب من نفسه. وعمود «المستحق» = الصافي
− ما عليه، للعرض والطباعة لا للترحيل.
"""
import calendar
import sqlite3

from models import salary_rates
from models.accounts import acc_id
from services.accounting_engine import post_entry
from services.audit import log_action
from services import numfmt as _nf
from core import safefile

WORKER_EXPENSE = "5710"      # مصروف رواتب عمال التصنيع
CASH_BOX = "1400"            # صندوق النقدي
BANK = "1500"                # البنك

# القيمة الافتراضية لأجر الساعة الإضافية
DEFAULT_OVERTIME_RATE = 10.0

# أيام الشهر المعتمدة في احتساب الأجر اليومي لخصم الغياب
DAYS_PER_MONTH = 30.0


# ══════════════════════════════════════════════════════════════════
# الجداول
# ══════════════════════════════════════════════════════════════════

SCHEMA = """
CREATE TABLE IF NOT EXISTS mfg_targets(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  period TEXT NOT NULL,                 -- YYYY-MM
  employee_id INTEGER NOT NULL REFERENCES employees(id),
  month_days REAL DEFAULT 0,
  hours REAL DEFAULT 0,
  overtime_hours REAL DEFAULT 0,
  absence REAL DEFAULT 0,
  overtime_month REAL DEFAULT 0,
  target_per_hour REAL DEFAULT 0,
  actual_output REAL DEFAULT 0,
  target_amount REAL DEFAULT 0,
  notes TEXT DEFAULT '',
  updated_at TEXT DEFAULT (datetime('now','localtime')),
  UNIQUE(period, employee_id)
);

CREATE TABLE IF NOT EXISTS mfg_salaries(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  period TEXT NOT NULL,
  employee_id INTEGER NOT NULL REFERENCES employees(id),
  basic_salary REAL DEFAULT 0,
  overtime_rate REAL DEFAULT 10,
  gold_loss REAL DEFAULT 0,
  gold_deduction REAL DEFAULT 0,
  deduction_manual REAL DEFAULT 0,
  target_amount REAL DEFAULT 0,
  bonus REAL DEFAULT 0,
  net_salary REAL DEFAULT 0,
  is_posted INTEGER DEFAULT 0,
  entry_id INTEGER,
  hours REAL,
  overtime_hours REAL,
  absence REAL,
  deduction REAL,
  staff_kind TEXT,
  target_manual INTEGER,
  snap INTEGER DEFAULT 0,
  updated_at TEXT DEFAULT (datetime('now','localtime')),
  UNIQUE(period, employee_id)
);
"""


def ensure_schema(conn):
    """ينشئ الجداول **ويُرقّيها** — يضيف أي عمود جديد للجداول القائمة.

    `CREATE TABLE IF NOT EXISTS` لا يضيف أعمدة لجدول موجود مسبقاً،
    فيظهر خطأ «has no column named …» عند كل إضافة حقل. لذلك نستنتج
    الأعمدة من تعريف المخطط ونضيف الناقص تلقائياً — فلا يتكرر هذا
    النوع من الأخطاء أبداً.
    """
    import re
    for stmt in SCHEMA.split(";"):
        stmt = stmt.strip()
        if stmt:
            conn.execute(stmt)

    salary_rates.ensure_schema(conn)
    # ترقية ذاتية: أضف الأعمدة الناقصة لكل جدول في المخطط
    for m in re.finditer(r"CREATE TABLE IF NOT EXISTS (\w+)\((.*?)\n\)",
                         SCHEMA, re.S):
        table, body = m.group(1), m.group(2)
        have = {r["name"] for r in conn.execute(
            f"PRAGMA table_info({table})")}
        if not have:
            continue
        for line in body.split("\n"):
            line = line.strip().rstrip(",")
            if (not line or line.upper().startswith(
                    ("UNIQUE", "PRIMARY", "FOREIGN", "CHECK", "CONSTRAINT"))):
                continue
            col = line.split()[0]
            if col in have or not col.isidentifier():
                continue
            # نوع العمود وقيمته الافتراضية كما في المخطط
            decl = line[len(col):].strip()
            try:
                conn.execute(f"ALTER TABLE {table} ADD COLUMN {col} {decl}")
            except Exception:
                pass


# ══════════════════════════════════════════════════════════════════
# التبويب الأول: التارجت
# ══════════════════════════════════════════════════════════════════

def compute_target_row(r):
    """الأعمدة المحسوبة في شاشة التارجت.

    * الخصم                = الغياب (أيام) × عدد الساعات
    * الساعات الإضافية/شهر = (أيام الشهر × الساعات) + الساعات الإضافية − الخصم
                             (أي ساعات عمله الفعلية في الشهر)
    * التارجت/ساعة         = التارجت ÷ (أيام الشهر × الساعات)
                             مقرَّباً إلى منزلتين (نصفياً للأعلى) كما يُعرض
    * المفترض إنتاجه       = التارجت/ساعة (كما يُعرض) × الساعات الإضافية/شهر
    * الحوافز              = إنتاجه الفعلي − المفترض إنتاجه
                             (موجبةٌ يستحقها زيادةً، وسالبةٌ تُخصم منه)

    5.1.5 — طلب صاحب النظام: المفترض يُضرب من «التارجت/ساعة» **كما هو
    مطبوع** لا من قيمته الكاملة؛ فمن يضرب العمودين بالآلة يجد الرقم نفسه.
    مثال: 750 ÷ (26 × 10) = 2.8846… ← 2.88، و2.88 × 360 = 1,036.80
    (كان يظهر 1,038.46 من القيمة الكاملة فيخالف ضرب الورقة).

    كل التحويلات محمية: القيم الفارغة أو غير الرقمية تُعامل صفراً،
    والقسمة على صفر تُعيد صفراً — فلا يمكن لخلية فارغة أن تُسقط النظام.
    """
    def _f(k):
        try:
            v = r.get(k)
            if v is None or v == "":
                return 0.0
            return float(str(v).replace(",", ""))
        except (TypeError, ValueError):
            return 0.0

    days = _f("month_days")
    hours = _f("hours")
    absence = _f("absence")
    ot = _f("overtime_hours")
    target = _f("target_amount")
    actual = _f("actual_output")

    base_hours = days * hours                 # ساعات الشهر الأساسية
    deduction = round(absence * hours, 2)
    # الساعات الإضافية/شهر = (أيام × ساعات) + الإضافية − ساعات الغياب
    ot_month = round(base_hours + ot - deduction, 2)
    tph = _nf.r2(target / base_hours) if base_hours else 0.0
    expected = _nf.r2(tph * ot_month)
    return {"deduction": deduction,
            "overtime_month": ot_month,
            "target_per_hour": tph,
            "expected_output": expected,
            "difference": _nf.r2(actual - expected)}


def _production(conn, period):
    """{الاسم الموحّد: الإنتاج والخياس} من «إنتاج العمال» (5.12.15)."""
    try:
        from models import worker_production as _wp
        return _wp.by_name(conn, period)
    except Exception:
        return {}


def list_targets(conn, period):
    """صفوف التارجت لكل العمال النشطين — تُنشأ فارغة إن لم توجد.

    5.12.15: «الفعلي» لمن له سطرٌ باسمه في «إنتاج العمال» = مجموع شغله
    (مفنش ١ + مفنش ٢) — يُقرأ من هناك ولا يُكتب هنا."""
    from models.entities import normalize_name
    prod = _production(conn, period)
    rows = []
    for e in section_people(conn, "target", period):
        r = conn.execute(
            "SELECT * FROM mfg_targets WHERE period=? AND employee_id=?",
            (period, e["id"])).fetchone()
        base = {"employee_id": e["id"], "name": e["name"],
                "month_days": 0, "hours": 0, "overtime_hours": 0,
                "absence": 0, "overtime_month": 0, "target_per_hour": 0,
                "actual_output": 0, "target_amount": 0}
        if r:
            base.update({k: r[k] for k in base if k in r.keys()})
            base["name"] = e["name"]
            base["employee_id"] = e["id"]
        p = prod.get(normalize_name(e["name"] or ""))
        if p is not None:
            base["actual_output"] = p["production"]
            base["from_prod"] = True
        base.update(compute_target_row(base))
        rows.append(base)
    return rows


def save_targets(conn, period, rows, username):
    """يحفظ صفوف التارجت (upsert لكل عامل)."""
    ensure_schema(conn)
    n = 0
    for r in rows:
        eid = r.get("employee_id")
        if not eid:
            continue
        conn.execute(
            "INSERT INTO mfg_targets(period,employee_id,month_days,hours,"
            "overtime_hours,absence,overtime_month,target_per_hour,"
            "actual_output,target_amount,updated_at)"
            " VALUES(?,?,?,?,?,?,?,?,?,?,datetime('now','localtime'))"
            " ON CONFLICT(period,employee_id) DO UPDATE SET"
            " month_days=excluded.month_days, hours=excluded.hours,"
            " overtime_hours=excluded.overtime_hours,"
            " absence=excluded.absence,"
            " overtime_month=excluded.overtime_month,"
            " target_per_hour=excluded.target_per_hour,"
            " actual_output=excluded.actual_output,"
            " target_amount=excluded.target_amount,"
            " updated_at=datetime('now','localtime')",
            (period, eid, r.get("month_days") or 0, r.get("hours") or 0,
             r.get("overtime_hours") or 0, r.get("absence") or 0,
             r.get("overtime_month") or 0, r.get("target_per_hour") or 0,
             r.get("actual_output") or 0, r.get("target_amount") or 0))
        n += 1
    log_action(conn, username, "update", "mfg_targets", None,
               f"تارجت {period}: {n} عامل")
    return n


# ══════════════════════════════════════════════════════════════════
# السحوبات من سندات الصرف
# ══════════════════════════════════════════════════════════════════

def _period_range(period):
    yy, mm = (int(x) for x in period.split("-")[:2])
    last = calendar.monthrange(yy, mm)[1]
    return f"{yy:04d}-{mm:02d}-01", f"{yy:04d}-{mm:02d}-{last:02d}"


def owed_now(conn, employee_id):
    """ما على العامل الآن من كشف حسابه — المدين وحده.

    **الفرق عن «المسحوبات»**: المسحوبات سحبُ هذا الشهر وحده، وقد
    يكون العامل مديناً بباقٍ من شهرٍ سابق أو دائناً برصيدٍ له. وحسابُه
    في الدفتر يقول الحقيقة كاملةً إلى هذه اللحظة: راتبُه المُرحَّل
    دائن، وسندات صرفه مدينة.

    فإن كان الرصيد **مديناً** فقد أخذ أكثر مما استحقّ، والفرق باقٍ
    عليه — وهو ما يُعرض. وإن كان **دائناً** فلا شيء عليه، فيُترك
    فارغاً: صفرٌ يُكتب في خانةٍ معناها «عليه» يُقرأ خطأً على أنه
    رقمٌ محسوب، والفراغ أصدق.
    """
    ent = conn.execute(
        "SELECT account_id FROM entities"
        " WHERE employee_id=? AND is_deleted=0", (employee_id,)).fetchone()
    if not ent or not ent["account_id"]:
        return 0.0
    from services.accounting_engine import account_balance
    _g, cash = account_balance(conn, ent["account_id"])
    return round(cash, 2) if cash > 0.004 else 0.0


def balance_now(conn, employee_id):
    """رصيد العامل في كشف حسابه الآن — بإشارته: موجبٌ مدين (عليه)،
    سالبٌ دائن (له). عمود «الرصيد» يعرضه كما هو بطرفه (4.48)."""
    ent = conn.execute(
        "SELECT account_id FROM entities"
        " WHERE employee_id=? AND is_deleted=0", (employee_id,)).fetchone()
    if not ent or not ent["account_id"]:
        return 0.0
    from services.accounting_engine import account_balance
    _g, cash = account_balance(conn, ent["account_id"])
    return round(cash, 2) if abs(cash) > 0.004 else 0.0


def month_end(period):
    return _period_range(period)[1]


# قيد راتب شهرٍ يُحسب لشهره لا بتاريخه: راتب ديسمبر يُنزَل في 2 يناير وهو
# من ديسمبر. وإقفال السنة وافتتاحها يصفّران الرصيد ويعيدانه — فلا يُحسبان
_SAL_PERIOD = ("COALESCE((SELECT s.period FROM mfg_salaries s"
               " WHERE s.entry_id=e.id LIMIT 1),"
               " (SELECT p.period FROM payroll_ledger p WHERE"
               " p.entry_id=e.id AND p.kind='accrual' LIMIT 1))")


def account_of(conn, employee_id):
    """حساب الموظف الشخصي — القائمُ أولاً ثم من حُذفت بطاقته."""
    r = conn.execute(
        "SELECT account_id FROM entities WHERE employee_id=?"
        " AND account_id IS NOT NULL ORDER BY is_deleted, id DESC LIMIT 1",
        (employee_id,)).fetchone()
    return r["account_id"] if r else None


def balance_at(conn, employee_id, period):
    """رصيده في كشف حسابه آخرَ الشهر `period` — موجبٌ عليه، سالبٌ له.

    5.12.145: كان الرصيد «الآن» لأي شهرٍ يُعرض، فيتغيّر الشهر الماضي مع كل
    سند صرفٍ أو راتبٍ بعده. وفي الشهر الجاري هو الرصيد الآن نفسه."""
    acc = account_of(conn, employee_id)
    if not acc:
        return 0.0
    r = conn.execute(
        "SELECT COALESCE(SUM(l.cash_debit-l.cash_credit),0) c"
        " FROM journal_lines l JOIN journal_entries e ON e.id=l.entry_id"
        " WHERE e.is_deleted=0 AND l.account_id=?"
        " AND COALESCE(e.source_table,'') NOT IN ('year_close','year_open')"
        f" AND COALESCE({_SAL_PERIOD}, substr(e.entry_date,1,7))<=?",
        (acc, period)).fetchone()
    v = round(float(r["c"] or 0), 2)
    return v if abs(v) > 0.004 else 0.0


def month_statement(conn, employee_id, period):
    """أسطر كشف حسابه إلى آخر الشهر — ختامُها `balance_at` نفسه."""
    from models import journal
    acc = account_of(conn, employee_id)
    if not acc:
        raise ValueError("لا حساب لهذا العامل في الدليل")
    own = {r["id"]: r["p"] for r in conn.execute(
        f"SELECT e.id, {_SAL_PERIOD} p FROM journal_entries e JOIN"
        " journal_lines l ON l.entry_id=e.id WHERE l.account_id=?"
        " AND e.is_deleted=0", (acc,)) if r["p"]}
    out, bal = [], 0.0
    for x in journal.statement(conn, acc, "1900-01-01", "9999-12-31"):
        if x.get("src") in ("year_close", "year_open") or \
                x.get("op") == "رصيد سابق":
            continue
        if (own.get(x.get("eid")) or str(x.get("date"))[:7]) > period:
            continue
        x = dict(x)
        bal = round(bal + float(x.get("cd") or 0) - float(x.get("cc") or 0),
                    2)
        x["cbal"] = bal
        out.append(x)
    return out


def bal_text(v):
    """الرصيد رقماً بإشارته (4.50): عليه ← سالب «-1,200.00» · له ← موجب
    «500.00» · والصفر فراغ.

    `v` رصيد الدفتر (موجبٌ مدين = عليه)، فيُعرض بعكس إشارته. وعلامة
    اتجاهٍ (LRM) قبل الرقم تُبقي السالب أمامه في السطر العربي — فلا يُقرأ
    «1,200.00-».
    """
    v = round(float(v or 0), 2)
    if abs(v) < 0.005:
        return ""
    shown = -v
    return f"\u200e-{_nf.f2(abs(shown))}" if shown < 0 else _nf.f2(shown)


def withdrawals(conn, employee_id, period):
    """سحوبات العامل خلال الشهر مفصولة: نقدي وبنكي.

    تُجمع من سندات الصرف المسجّلة على حسابه، ويُميَّز النقدي عن البنكي
    بحساب الصرف المستخدم في السند.
    """
    d1, d2 = _period_range(period)
    ent = conn.execute(
        "SELECT id FROM entities WHERE employee_id=? AND is_deleted=0",
        (employee_id,)).fetchone()
    if not ent:
        return {"cash": 0.0, "bank": 0.0}
    # المبلغ يُجمع من أسطر السند إن وُجدت، وإلا من حقل السند نفسه —
    # فلا تضيع سحوبات مسجّلة بأي من الطريقتين.
    rows = conn.execute(
        "SELECT COALESCE(v.cash_account_code,'1400') acc,"
        " COALESCE((SELECT SUM(l.cash_amount) FROM voucher_lines l"
        "           WHERE l.voucher_id=v.id), v.cash_amount, 0) amt"
        " FROM vouchers v WHERE v.is_deleted=0 AND v.kind='payment'"
        " AND v.customer_id=? AND v.voucher_date BETWEEN ? AND ?",
        (ent["id"], d1, d2)).fetchall()
    cash = bank = 0.0
    for r in rows:
        amt = float(r["amt"] or 0)
        if not amt:
            continue
        if str(r["acc"]) == BANK:
            bank += amt
        else:
            cash += amt
    return {"cash": round(cash, 2), "bank": round(bank, 2)}


# ══════════════════════════════════════════════════════════════════
# التبويب الثاني: الرواتب
# ══════════════════════════════════════════════════════════════════

def compute_salary_row(r):
    """راتب العامل: الصافي المستحقّ له، ثم ما سحبه، ثم ما بقي.

        الصافي   = الأساسي + الإضافي + التارجت + المكافأة
                   − الخصم − خصم الذهب
        المسحوبات = ما أخذه بسندات صرفٍ خلال الشهر
        المستحق  = الصافي − المسحوبات

    **ولماذا خرجت المسحوبات من الصافي**: السحب قُيّد يوم وقوعه بسند
    صرف (مدين حساب العامل / دائن الصندوق). فلو طُرح من الصافي
    المُرحَّل لخُصم مرتين: مرةً في السند ومرةً في قيد الراتب —
    فيظهر حساب العامل مديناً بما لم يأخذه. الصافي هو استحقاقُه
    كاملاً، ورصيدُ حسابه يطرح السحب من نفسه.

    والمسحوبات والمستحق للعرض والطباعة وحدهما: **الصافي** هو ما
    يُنزَل في حساب كل عامل عند الترحيل.

    **والإضافي من الساعات الإضافية لا من كل الساعات**: كان يُضرب
    معاملُ الإضافي في ساعات الدوام كلها، فيصير «الإضافي» راتباً
    ثانياً. الصواب ساعاتُ الإضافي وحدها — وهي عمود «إضافية» في
    شاشة التارجت.

    محمي بالكامل ضد القيم الفارغة وغير الرقمية.
    """
    def _f(k, d=0.0):
        try:
            v = r.get(k)
            if v is None or v == "":
                return d
            return float(str(v).replace(",", ""))
        except (TypeError, ValueError):
            return d

    if r.get("rec") and r.get("is_posted"):
        # راتبٌ مرحّل لم يُعدَّل: أرقامه المسجَّلة كما هي — لا تُحسب من جديد
        owed = round(_f("owed"), 2)
        return dict(r["rec"], draws=round(_f("draw_cash") + _f("draw_bank"),
                                          2), owed=owed, due=round(-owed, 2))
    basic = _f("basic_salary")
    ot_hours = _f("overtime_hours")
    rate = _f("overtime_rate", DEFAULT_OVERTIME_RATE)
    absence = _f("absence")
    overtime = round(ot_hours * rate, 2)

    # **خصم الغياب**: (الراتب الأساسي ÷ 30) × أيام الغياب.
    # يُحسب من الراتب نفسه لا يُجلب من التارجت — فالخصم المالي يخصّ
    # الأجر اليومي، وخصم التارجت يخصّ الإنتاج وهما مختلفان.
    # وإن أدخل المستخدم قيمة يدوية صريحة تُعتمد كما هي.
    manual = r.get("deduction_manual")
    if manual not in (None, "", 0, 0.0):
        deduction = _f("deduction_manual")
    else:
        deduction = round((basic / DAYS_PER_MONTH) * absence, 2) \
            if basic and absence else 0.0

    earn = basic + overtime + _f("target_amount") + _f("bonus")
    net = round(earn - deduction - _f("gold_deduction"), 2)
    draws = round(_f("draw_cash") + _f("draw_bank"), 2)
    # **المستحق = الصافي − ما عليه في الدفتر** لا − مسحوبات الشهر:
    # العامل قد يدخل الشهر وعليه باقٍ من شهرٍ سابق، أو له رصيد.
    # وكشفُ حسابه يجمع ذلك كلَّه إلى آخر الشهر (`balance_at`).
    # و«owed» رصيدُه بإشارته (4.48): موجبٌ عليه، سالبٌ له. فإن رُحِّل
    # راتبُ الشهر فقد دخل الرصيدَ نفسه — والمستحق حينها ما له فيه
    # وحده، لا الصافي مرةً ثانية.
    owed = round(_f("owed"), 2)
    base = 0.0 if r.get("is_posted") else net
    return {"overtime": overtime, "deduction": deduction,
            "net_salary": net, "draws": draws, "owed": owed,
            "due": round(base - owed, 2)}


def _extra_cfg_path():

    from services.tenant_db import shared_dir
    d = shared_dir()
    d.mkdir(parents=True, exist_ok=True)
    return d / "mfg_extra_staff.json"


def load_extra_staff():
    """معرّفات من أُضيف يدوياً لجدول رواتب التصنيع من غير عماله."""
    import json
    try:
        p = _extra_cfg_path()
        if p.exists():
            d = json.loads(safefile.read_text(p))
            return [int(x) for x in (d or []) if str(x).isdigit()
                    or isinstance(x, int)]
    except Exception:
        pass
    return []


def save_extra_staff(ids):
    try:
        safefile.write_json(_extra_cfg_path(),
                            sorted({int(x) for x in (ids or [])}), keep=True)
        return True
    except Exception:
        return False


def _order_cfg_path():

    from services.tenant_db import shared_dir
    d = shared_dir()
    d.mkdir(parents=True, exist_ok=True)
    return d / "mfg_staff_order.json"


def load_staff_order():
    """ترتيب أسماء العمال كما رتّبه صاحب النظام.

    **لماذا يُحفظ**: الترتيب الأبجدي ترتيبُ الحاسوب لا ترتيبُ الورشة.
    صاحب المصنع يقرأ الكشف بترتيب الخطوط أو الأقدمية، فإن أعاد
    ترتيبه كل شهر لم ينتفع به. والترتيب عرضٌ محض — لا يمسّ راتباً
    ولا قيداً.
    """
    import json
    try:
        p = _order_cfg_path()
        if p.exists():
            d = json.loads(safefile.read_text(p))
            out, seen = [], set()
            for x in (d or []):
                try:
                    i = int(x)
                except (TypeError, ValueError):
                    continue
                if i not in seen:
                    seen.add(i)
                    out.append(i)
            return out
    except Exception:
        pass
    return []


def save_staff_order(ids):
    try:
        out, seen = [], set()
        for x in (ids or []):
            i = int(x)
            if i not in seen:
                seen.add(i)
                out.append(i)
        safefile.write_json(_order_cfg_path(), out, keep=True)
        return True
    except Exception:
        return False


def sort_people(people):
    """يرتّب الأشخاص بالترتيب المحفوظ، ومن لا ترتيب له فبالاسم آخراً."""
    order = {}
    for i, e in enumerate(load_staff_order()):
        order[int(e)] = i
    big = len(order) + 10 ** 6

    def _key(p):
        try:
            pid = int(p["id"])
        except Exception:
            pid = -1
        try:
            admin = 0 if (p["staff_kind"] or "employee") == "worker" else 1
        except (KeyError, IndexError, TypeError):
            admin = 0
        return (order.get(pid, big), admin, str(p["name"] or ""))

    return sorted(people, key=_key)


# ══════════════════════════════════════════════════════════════════
# من يظهر في كل جدول — رواتب العمال والإدارة (4.54)
# ══════════════════════════════════════════════════════════════════
# شاشة «إنزال رواتب الموظفين» أُلغيت: كل موظفٍ — عاملاً كان أو
# إدارياً — يظهر هنا وتُنزَل رواتبه من مكانٍ واحد. والتارجت لعمال
# التصنيع أصلاً.
#
# **والإزالة ليست حذفاً**: موظفٌ في إجازة يُزال من جدول الرواتب فلا
# ينزل له راتب، وحسابُه وقيودُه وكشفُه باقيةٌ كما هي. فإذا عاد أُضيف
# بزرّ «إضافة» فعاد صفُّه. والإزالة لكل جدولٍ وحده: من أُزيل من
# الرواتب قد يبقى في التارجت، والعكس.
SECTIONS = {"target": "التارجت", "salary": "الرواتب"}
_SECT_KEY = "mfg_staff_sections"


def load_sections(conn):
    """{"target": {"add": [...], "hide": [...], "off": {...}}, …}

    `off` (5.12.145): أشهرُ من أُزيل — {المعرّف: [[من، إلى]…]} و`إلى` الشهر
    الذي أُعيد فيه (None: ما زال مُزالاً). فالإزالة من شهرٍ لا تُنقص ما قبله،
    والإعادة لا تزيد أشهرَ غيابه. و`hide` بلا مدّةٍ مُزالٌ من كل الأشهر."""
    import json
    out = {k: {"add": [], "hide": [], "off": {}} for k in SECTIONS}
    try:
        from models import fiscal
        raw = fiscal.get_setting(conn, _SECT_KEY, "")
        d = json.loads(raw) if raw else {}
        for k in SECTIONS:
            for part in ("add", "hide"):
                out[k][part] = sorted({int(x) for x in
                                       (d.get(k, {}).get(part) or [])
                                       if str(x).lstrip("-").isdigit()})
            out[k]["off"] = {
                int(x): [[str(a or ""), (str(b) if b else None)]
                         for a, b in v]
                for x, v in (d.get(k, {}).get("off") or {}).items()}
    except Exception:
        pass
    return out


def save_sections(conn, d, username=None):
    import json
    from models import fiscal
    clean = {k: {"add": sorted({int(x) for x in d.get(k, {}).get("add", [])}),
                 "hide": sorted({int(x) for x in
                                 d.get(k, {}).get("hide", [])}),
                 "off": {str(int(x)): v for x, v in
                         (d.get(k, {}).get("off") or {}).items() if v}}
             for k in SECTIONS}
    fiscal.set_setting(conn, _SECT_KEY, json.dumps(clean), username)
    return clean


def _off_in(sec, employee_id, period):
    """أهو مُزالٌ من الجدول في هذا الشهر؟ — وبلا شهرٍ: أهو مُزالٌ الآن؟"""
    if employee_id in sec["hide"]:
        return True
    spans = sec["off"].get(employee_id) or []
    if not period:
        return any(b is None for _a, b in spans)
    return any(a <= period and (b is None or period < b) for a, b in spans)


def _default_ids(conn, section):
    """أهل الجدول افتراضاً: التارجت لعمال التصنيع، والرواتب للجميع."""
    from models import payroll
    people = (payroll.list_workers(conn) if section == "target"
              else payroll.list_employees(conn, active_only=True))
    return {e["id"] for e in people}


def _people_by_ids(conn, ids, gone=False):
    """`gone`: ومن حُذفت بطاقته أيضاً (راتبٌ مسجَّل لشهرٍ مضى)."""
    ids = [int(i) for i in ids]
    if not ids:
        return []
    ph = ",".join("?" * len(ids))
    try:
        return list(conn.execute(
            "SELECT e.*, en.job_title job_title, en.id entity_id,"
            " en.account_id account_id FROM employees e"
            " LEFT JOIN entities en ON en.employee_id=e.id"
            "   AND en.is_deleted=0"
            f" WHERE e.id IN ({ph})" + ("" if gone else
                                        " AND e.is_deleted=0"), ids))
    except Exception:
        return []


def _posted_in(conn, period, employee_id):
    """هل نزل راتبُه لهذا الشهر بقيدٍ قائم؟ (فيبقى صفُّه ولو أُزيل)"""
    if not period:
        return False
    try:
        r = conn.execute(
            "SELECT is_posted, entry_id FROM mfg_salaries"
            " WHERE period=? AND employee_id=?",
            (period, employee_id)).fetchone()
    except Exception:
        return False
    return _posted(conn, r) or _payroll_accrued(conn, employee_id, period)


def _recorded(conn, section, period):
    """({من له صفٌّ محفوظ لهذا الشهر}، {من صفُّه فيه أرقام}، {من نزل راتبه})."""
    table, amount = (
        ("mfg_targets", "COALESCE(month_days,0)<>0 OR COALESCE(hours,0)<>0 OR"
         " COALESCE(overtime_hours,0)<>0 OR COALESCE(absence,0)<>0 OR"
         " COALESCE(actual_output,0)<>0 OR COALESCE(target_amount,0)<>0")
        if section == "target" else
        ("mfg_salaries", "COALESCE(net_salary,0)<>0"))
    rows, paid = [], set()
    for sql in (f"SELECT employee_id, ({amount}) has, 0 paid FROM {table}"
                " WHERE period=?",
                "SELECT employee_id, 0 has, 1 paid FROM mfg_salaries"
                " WHERE period=? AND is_posted=1",
                "SELECT employee_id, 0 has, 1 paid FROM payroll_ledger"
                " WHERE period=? AND kind='accrual' AND is_deleted=0"):
        try:
            got = conn.execute(sql, (period,)).fetchall()
        except sqlite3.OperationalError:      # جدولٌ لم يُنشأ بعد
            continue
        rows += [r for r in got if not r["paid"]]
        paid |= {r["employee_id"] for r in got if r["paid"]}
    return ({r["employee_id"] for r in rows},
            {r["employee_id"] for r in rows if r["has"]},
            {i for i in paid if _posted_in(conn, period, i)})


def _joined(conn):
    """{المعرّف: شهرُ انضمامه} — تاريخ التعيين إن كُتب، وإلا إنشاء البطاقة."""
    cols = {r["name"] for r in conn.execute("PRAGMA table_info(employees)")}
    hire = "NULLIF(hire_date,'')" if "hire_date" in cols else "NULL"
    return {r["id"]: str(r["d"] or "")[:7] for r in conn.execute(
        f"SELECT id, COALESCE({hire}, created_at) d FROM employees")}


def section_people(conn, section, period=None):
    """من يظهر في الجدول: أهلُه افتراضاً + المضاف − المُزال.

    5.12.145 — **أهلُ ذلك الشهر** لا أهلُ اليوم: من نزل راتبه في شهرٍ أو له
    أرقامٌ محفوظة فيه يبقى فيه ولو أُزيل أو تُرك العمل بعده؛ ومن انضمّ
    بعد شهرٍ مسجَّل لا يُضاف إليه؛ والمُزال من شهرٍ باقٍ في ما قبله."""
    sec = load_sections(conn).get(section) or {"add": [], "hide": [],
                                               "off": {}}
    ids = _default_ids(conn, section) | set(sec["add"])
    ids = {i for i in ids if not _off_in(sec, i, period)}
    keep = paid = set()
    if period:
        saved, full, paid = _recorded(conn, section, period)
        late = ids - saved - paid
        if saved and late:
            joined = _joined(conn)
            ids -= {i for i in late if joined.get(i, "") > period}
        paid = paid if section == "salary" else full & paid
        # ومن تُرك عمله وله أرقامٌ محفوظة لم تُرحَّل: يبقى في الشهر الماضي،
        # ولا يعود إلى الشهر الجاري فيُعرض للإنزال
        if period < salary_rates.this_period():
            keep = {i for i in full if not _off_in(sec, i, period)}
    return sort_people(_people_by_ids(conn, (ids | keep) - paid)
                       + _people_by_ids(conn, paid, gone=True))


def available_people(conn, section, period=None):
    """من يمكن إضافته للجدول: المُزالون أولاً ثم بقية الموظفين."""
    from models import payroll
    sec = load_sections(conn).get(section, {"add": [], "hide": [], "off": {}})
    shown = {e["id"] for e in section_people(conn, section, period)}
    out = []
    for e in payroll.list_employees(conn, active_only=True):
        if e["id"] in shown:
            continue
        out.append({"id": e["id"], "name": e["name"],
                    "hidden": _off_in(sec, e["id"], period),
                    "kind": (e["staff_kind"] or "employee")})
    out.sort(key=lambda x: (not x["hidden"], x["kind"] != "worker",
                            x["name"]))
    return out


def remove_person(conn, section, employee_id, username, period=None):
    """يُزيل الشخص من جدولٍ — لا يمسّ حسابه ولا قيوده. ومع `period` يُزال
    من ذلك الشهر وما بعده، وما قبله كما سُجّل."""
    d = load_sections(conn)
    sec = d[section]
    eid = int(employee_id)
    if period:
        if not _off_in(sec, eid, period):
            spans = [x for x in sec["off"].get(eid, [])
                     if x[1] is not None and x[1] <= period]
            sec["off"][eid] = spans + [[period, None]]
    else:
        sec["off"].pop(eid, None)
        sec["add"] = [i for i in sec["add"] if i != eid]
        if eid in _default_ids(conn, section) and eid not in sec["hide"]:
            sec["hide"].append(eid)
    save_sections(conn, d, username)
    log_action(conn, username, "update", "mfg_staff", eid,
               f"إزالة من جدول {SECTIONS[section]}"
               + (f" من {period}" if period else "") + " (الحساب باقٍ)")


def add_person(conn, section, employee_id, username, period=None):
    """يعيد المُزال أو يضيف موظفاً للجدول — ومع `period` من ذلك الشهر:
    أشهرُ غيابه تبقى بلا صفٍّ له."""
    d = load_sections(conn)
    sec = d[section]
    eid = int(employee_id)
    if period:
        if eid in sec["hide"]:           # مُزالٌ من كل الأشهر قبل 5.12.145
            sec["hide"] = [i for i in sec["hide"] if i != eid]
            sec["off"][eid] = [["", period]]
        spans = []
        for a, b in sec["off"].get(eid, []):
            if a <= period and (b is None or period < b):
                if a < period:
                    spans.append([a, period])
            elif a > period:
                continue                 # إزالةٌ لأشهرٍ بعده: عاد قبلها
            else:
                spans.append([a, b])
        sec["off"][eid] = spans
    else:
        sec["off"].pop(eid, None)
        sec["hide"] = [i for i in sec["hide"] if i != eid]
    if eid not in _default_ids(conn, section) and eid not in sec["add"]:
        sec["add"].append(eid)
        table = "mfg_targets" if section == "target" else "mfg_salaries"
        if period and eid not in sec["off"] and not conn.execute(
                f"SELECT 1 FROM {table} WHERE employee_id=? AND period<?"
                " LIMIT 1", (eid, period)).fetchone():
            sec["off"][eid] = [["", period]]     # لا يُضاف لما قبله
    save_sections(conn, d, username)
    if period and eid not in {e["id"] for e in
                              section_people(conn, section, period)}:
        # انضمّ بعد هذا الشهر وأضافه المستخدم إليه صراحةً: صفٌّ باسمه
        ensure_schema(conn)
        table = "mfg_targets" if section == "target" else "mfg_salaries"
        conn.execute(f"INSERT INTO {table}(period,employee_id) VALUES(?,?)"
                     " ON CONFLICT(period,employee_id) DO NOTHING",
                     (period, eid))
    log_action(conn, username, "update", "mfg_staff", eid,
               f"إضافة إلى جدول {SECTIONS[section]}"
               + (f" من {period}" if period else ""))


def _salary_people(conn, period=None):
    """أهل جدول الرواتب (توافقٌ مع ما قبل 4.54)."""
    return section_people(conn, "salary", period)


def _payroll_accrued(conn, employee_id, period):
    """راتبٌ نزل لهذا الشهر من شاشة «إنزال رواتب الموظفين» الملغاة —
    فلا يُنزَل مرةً ثانية من هنا."""
    try:
        return bool(conn.execute(
            "SELECT 1 FROM payroll_ledger WHERE employee_id=? AND period=?"
            " AND kind='accrual' AND is_deleted=0",
            (employee_id, period)).fetchone())
    except Exception:
        return False


def _posted(conn, saved):
    """مرحّلٌ فعلاً: موسومٌ بالترحيل **وقيدُه قائم**. صفٌّ رُحّل بقيدٍ
    حُذف لاحقاً (قاعدةٌ سبقت عكسَ الحذف لوسم الترحيل) يعود معلّقاً
    فيُنزَل راتب الشهر من جديد."""
    if not saved or not saved["is_posted"]:
        return False
    if not saved["entry_id"]:
        return True
    return bool(conn.execute(
        "SELECT 1 FROM journal_entries WHERE id=? AND is_deleted=0",
        (saved["entry_id"],)).fetchone())


def refresh_posted(conn, period, rows):
    """يحدّث وسم «مرحّل» في صفوفٍ محمّلة من قبل من القاعدة الآن —
    فقيدٌ حُذف من كشف العامل والشاشة مفتوحة لا يمنع إنزال الشهر."""
    for r in rows:
        if r.get("employee_id"):
            r["is_posted"] = _posted_in(conn, period, r["employee_id"])
    return rows


# بنود الراتب المرحّل التي تُحفظ معه (`snap`) — مع الأعمدة الأصلية
SNAP = ("hours", "overtime_hours", "absence", "deduction", "staff_kind")


def _col(row, key, default=None):
    """قيمة عمودٍ قد لا يوجد في قاعدةٍ لم تُرقَّ بعد."""
    return row[key] if row is not None and key in row.keys() else default


def _entry_net(conn, saved):
    """صافي راتبه في قيده — الحقيقةُ التي في الدفتر (أو None)."""
    acc = account_of(conn, saved["employee_id"])
    r = conn.execute(
        "SELECT ROUND(SUM(l.cash_credit-l.cash_debit),2) v, COUNT(*) n"
        " FROM journal_lines l JOIN journal_entries e ON e.id=l.entry_id"
        " WHERE e.id=? AND e.is_deleted=0 AND l.account_id=?",
        (saved["entry_id"], acc or 0)).fetchone()
    return round(float(r["v"]), 2) if r and r["n"] else None


def _target_saved(conn, period, employee_id):
    r = conn.execute("SELECT * FROM mfg_targets WHERE period=? AND"
                     " employee_id=?", (period, employee_id)).fetchone()
    return dict(r) if r else {}


def recorded_salary(conn, saved, target=None):
    """بنود راتبٍ **مرحّل** كما رُحّل — ومجموعُها صافي قيده.

    ما رُحّل قبل 5.12.145 لم تُحفظ ساعاتُه وغيابه معه: تُقرأ من تارجت شهره،
    فإن وافق صافيها قيدَه فهي هي. وإن خالفه (عُدّل التارجت أو الإنتاج بعد
    الترحيل) فأقربُ بنودٍ تساوي القيد — فالقيد هو المرجع لا الحساب الجديد."""
    v = {k: float(_col(saved, k) or 0) for k in (
        "basic_salary", "gold_loss", "gold_deduction", "deduction_manual",
        "target_amount", "bonus", "hours", "overtime_hours", "absence")}
    v["overtime_rate"] = float(_col(saved, "overtime_rate")
                               or DEFAULT_OVERTIME_RATE)
    v["staff_kind"] = _col(saved, "staff_kind")
    net = _entry_net(conn, saved)
    if net is None:
        net = round(float(saved["net_salary"] or 0), 2)

    def total(x):
        return compute_salary_row(x)["net_salary"]

    if not _col(saved, "snap"):
        t = target or {}
        if not any(v[k] for k in ("basic_salary", "target_amount", "bonus")):
            # رُحّل بصافيه وحده (بلا بنودٍ محفوظة)
            v.update(basic_salary=net, overtime_hours=0.0, absence=0.0,
                     deduction_manual=0.0, gold_deduction=0.0)
        else:
            hrs = float(t.get("overtime_hours") or 0)
            gone = float(t.get("absence") or 0)
            v["hours"] = float(t.get("hours") or 0)
            diff = float(t.get("difference") or 0)
            tries = [(h, a, g) for g in (v["target_amount"], 0.0, diff)
                     for h, a in ((hrs, gone), (0.0, gone), (hrs, 0.0),
                                  (0.0, 0.0))]
            for h, a, g in tries:
                x = dict(v, overtime_hours=h, absence=a, target_amount=g)
                if abs(total(x) - net) < 0.011:
                    v = x
                    break
            else:
                v.update(overtime_hours=hrs, absence=gone)
        gap = round(net - total(v), 2)
        if abs(gap) >= 0.005:
            c = compute_salary_row(v)
            ot = round(c["overtime"] + gap, 2)
            if ot >= 0 and v["overtime_rate"]:
                v["overtime_hours"] = ot / v["overtime_rate"]
            else:
                v["deduction_manual"] = round(c["deduction"] - gap, 2)
    c = compute_salary_row(v)
    return dict(v, rec={"overtime": c["overtime"],
                        "deduction": (round(float(saved["deduction"]), 2)
                                      if _col(saved, "snap") and
                                      _col(saved, "deduction") is not None
                                      else c["deduction"]),
                        "net_salary": net})


def _accrued_amount(conn, employee_id, period):
    """راتبٌ نزل من شاشة «إنزال رواتب الموظفين» الملغاة — مبلغه المسجَّل."""
    try:
        r = conn.execute(
            "SELECT amount FROM payroll_ledger WHERE employee_id=? AND"
            " period=? AND kind='accrual' AND is_deleted=0 ORDER BY id DESC",
            (employee_id, period)).fetchone()
    except Exception:
        return None
    return round(float(r["amount"] or 0), 2) if r else None


def list_salaries(conn, period):
    """صفوف رواتب الشهر.

    المرحّل كما رُحّل (`recorded_salary`)؛ والمعلّق مرتبطٌ بالتارجت وإنتاج
    العمال وسندات الصرف **لذلك الشهر**، وأساسيّه راتبُ ذلك الشهر
    (`salary_rates`)، ورصيدُه إلى آخره (`balance_at`)."""
    try:
        ensure_schema(conn)
    except Exception:            # noqa: BLE001 — قاعدة سنةٍ أخرى للاطلاع
        pass
    targets = {t["employee_id"]: t for t in list_targets(conn, period)}
    # 5.12.15: «الفاقد/ذهب» = خياسه في «إنتاج العمال» لمن له سطرٌ باسمه
    from models.entities import normalize_name
    prod = _production(conn, period)
    rows = []
    for e in _salary_people(conn, period):
        saved = conn.execute(
            "SELECT * FROM mfg_salaries WHERE period=? AND employee_id=?",
            (period, e["id"])).fetchone()
        t = targets.get(e["id"], {})
        w = withdrawals(conn, e["id"], period)
        basic = salary_rates.at(conn, e["id"], period)
        r = {
            "employee_id": e["id"], "name": e["name"],
            "basic_salary": basic, "basic_was": basic,
            "hours": t.get("hours", 0),
            # ساعات **الإضافي** من التارجت — لا ساعات الدوام كلها
            "overtime_hours": t.get("overtime_hours", 0),
            "overtime_rate": (saved["overtime_rate"] if saved
                              else DEFAULT_OVERTIME_RATE),
            "absence": t.get("absence", 0),
            # الخصم يُحسب من الراتب لا يُجلب من التارجت
            "deduction": 0.0,
            "deduction_manual": _col(saved, "deduction_manual") or 0,
            "gold_loss": saved["gold_loss"] if saved else 0,
            "gold_deduction": saved["gold_deduction"] if saved else 0,
            "bonus": saved["bonus"] if saved else 0,
            "draw_cash": w["cash"], "draw_bank": w["bank"],
            # رصيدُه في الدفتر آخرَ الشهر — بإشارته
            "owed": balance_at(conn, e["id"], period),
            "is_posted": False,
            # عاملُ تصنيع أم موظفٌ إداري — ومنه حسابُ مصروف راتبه
            "staff_kind": (e["staff_kind"] or "employee"),
        }
        r.update(_target_cell(saved, t))
        amount = None if _posted(conn, saved) else \
            _accrued_amount(conn, e["id"], period)
        if _posted(conn, saved):
            rec = recorded_salary(conn, saved,
                                  t or _target_saved(conn, period, e["id"]))
            r.update({k: v for k, v in rec.items()
                      if k != "staff_kind" or v}, is_posted=True,
                     basic_was=rec["basic_salary"])
            r["live"] = {"overtime_hours": float(t.get("overtime_hours")
                                                 or 0),
                         "absence": float(t.get("absence") or 0)} \
                if t else None
        elif amount is not None:
            r.update(basic_salary=amount, basic_was=amount, is_posted=True,
                     overtime_hours=0, absence=0, target_amount=0,
                     deduction_manual=0, gold_deduction=0, bonus=0,
                     rec={"overtime": 0.0, "deduction": 0.0,
                          "net_salary": amount})
        else:
            p = prod.get(normalize_name(e["name"] or ""))
            if p is not None:
                r["gold_loss"] = p["loss"]
                r["loss_from_prod"] = True
        r["is_extra"] = r["staff_kind"] != "worker"
        r.update(compute_salary_row(r))
        rows.append(r)
    return rows


def _target_cell(saved, t):
    """عمود «التارجت» = **الحوافز** من شاشة التارجت (الفعلي − المفترض)، إلا
    ما كتبه المستخدم بيده.

    5.12.145: كان المحفوظ مع الشهر يغلب دائماً — فتعديل الإنتاج بعد حفظ
    الجدول لا يصل إليه، ويختلف العمودان في الشهر نفسه. الآن يُعرف المكتوب
    باليد (`target_manual`) من المنقول."""
    auto = t.get("difference", 0) or 0
    if saved is None:
        return {"target_amount": auto, "target_manual": 0}
    v, m = float(saved["target_amount"] or 0), _col(saved, "target_manual")
    if m is None:            # قبل 5.12.145: ما خالف الحوافز كُتب باليد
        m = int(bool(v) and abs(v - float(auto)) >= 0.005)
    return {"target_amount": v if m else auto, "target_manual": int(m)}


def _write_row(conn, period, r, posted):
    """يحفظ صفّ الشهر بكل بنوده — ومع الترحيل تُثبَّت كما هي (`snap`)."""
    calc = compute_salary_row(r)
    vals = {
        "basic_salary": r.get("basic_salary") or 0,
        "overtime_rate": r.get("overtime_rate") or DEFAULT_OVERTIME_RATE,
        "gold_loss": r.get("gold_loss") or 0,
        "gold_deduction": r.get("gold_deduction") or 0,
        "deduction_manual": r.get("deduction_manual") or 0,
        "target_amount": r.get("target_amount") or 0,
        "target_manual": int(r.get("target_manual") or 0),
        "bonus": r.get("bonus") or 0, "net_salary": calc["net_salary"],
        "hours": r.get("hours") or 0,
        "overtime_hours": r.get("overtime_hours") or 0,
        "absence": r.get("absence") or 0, "deduction": calc["deduction"],
        "staff_kind": r.get("staff_kind"), "snap": int(bool(posted))}
    cols = list(vals)
    conn.execute(
        f"INSERT INTO mfg_salaries(period,employee_id,{','.join(cols)},"
        "updated_at) VALUES(?,?" + ",?" * len(cols)
        + ",datetime('now','localtime')) ON CONFLICT(period,employee_id) DO"
        " UPDATE SET " + ", ".join(f"{c}=excluded.{c}" for c in cols)
        + ", updated_at=datetime('now','localtime')",
        [period, r["employee_id"]] + [vals[c] for c in cols])


def _own_entry(conn, period, employee_id):
    """راتبُه نزل من هذه الشاشة بقيدٍ يُعدَّل منها."""
    return _posted(conn, conn.execute(
        "SELECT is_posted, entry_id FROM mfg_salaries WHERE period=? AND"
        " employee_id=? AND entry_id IS NOT NULL",
        (period, employee_id)).fetchone())


def _new_basic(conn, period, r, username):
    """أساسيٌّ كُتب في الجدول: راتبُه من هذا الشهر وما بعده (5.12.145)."""
    eid, new = r["employee_id"], round(float(r.get("basic_salary") or 0), 2)
    was = r.get("basic_was")
    if was is None:
        was = salary_rates.at(conn, eid, period)
    r["basic_was"] = new
    if abs(new - float(was or 0)) < 0.005:
        return False
    return salary_rates.set_from(conn, eid, period, new, username)


def save_salaries(conn, period, rows, username, edited=()):
    """يحفظ صفوف الشهر. ومن في `edited` (معرّفات من عُدّل صفُّه) وكان
    راتبه مرحّلاً يتبعه قيدُه بالصافي الجديد (`repost_salary`). أما من
    لم يُلمَس صفُّه فلا يُعاد قيده ولا يُكتب فوق أرقامه — شهرٌ مضى لا
    يتغيّر رقمه لأن صفاً آخر عُدّل بجواره."""
    ensure_schema(conn)
    n = 0
    edited = {int(i) for i in edited or ()}
    for r in rows:
        eid = r.get("employee_id")
        if not eid:
            continue
        posted = _posted_in(conn, period, eid)
        if posted and (int(eid) not in edited
                       or not _own_entry(conn, period, eid)):
            continue
        if posted:
            r.pop("rec", None)       # عُدّل صفُّه: صافيه الجديد لا المسجَّل
        _new_basic(conn, period, r, username)
        _write_row(conn, period, r, posted)
        n += 1
    log_action(conn, username, "update", "mfg_salaries", None,
               f"رواتب عمال {period}: {n} عامل")
    for eid in edited:
        repost_salary(conn, period, eid, username)
    return n


def freeze_posted(conn):
    """مرّةً لكل راتبٍ رُحّل قبل 5.12.145: تُثبَّت بنوده كما في قيده، وتُقرأ
    رواتب الأشهر السابقة سجلّاً (`salary_rates.seed`). يعيد عددها."""
    ensure_schema(conn)
    salary_rates.ready(conn)
    n = 0
    for s in conn.execute("SELECT * FROM mfg_salaries WHERE is_posted=1 AND"
                          " COALESCE(snap,0)=0 AND entry_id IS NOT NULL"
                          ).fetchall():
        if not _posted(conn, s):
            continue
        t = _target_saved(conn, s["period"], s["employee_id"])
        if t:
            t.update(compute_target_row(t))
        v = recorded_salary(conn, s, t)
        rec = v.pop("rec")
        if not v.get("staff_kind"):
            e = conn.execute("SELECT staff_kind FROM employees WHERE id=?",
                             (s["employee_id"],)).fetchone()
            v["staff_kind"] = (e["staff_kind"] if e else None) or "employee"
        v.update(rec)
        v.pop("overtime")
        conn.execute("UPDATE mfg_salaries SET "
                     + ", ".join(f"{k}=?" for k in v) + ", snap=1 WHERE id=?",
                     list(v.values()) + [s["id"]])
        n += 1
    return n


# ══════════════════════════════════════════════════════════════════
# الترحيل المحاسبي
# ══════════════════════════════════════════════════════════════════

def _salary_row_id(conn, period, employee_id, net):
    """معرّف صفّ الشهر — يُنشأ إن لم يُحفظ بعد، فلكل قيدٍ مستندُه."""
    conn.execute(
        "INSERT INTO mfg_salaries(period,employee_id,net_salary)"
        " VALUES(?,?,?) ON CONFLICT(period,employee_id) DO NOTHING",
        (period, employee_id, net))
    return conn.execute(
        "SELECT id FROM mfg_salaries WHERE period=? AND employee_id=?",
        (period, employee_id)).fetchone()["id"]


def _post_one(conn, period, employee_id, net, date, username, note=""):
    """قيدُ راتب شخصٍ واحد — سطران باسمه:

        مدين  مصروف الرواتب (5710 للعامل · مصروف الرواتب للإداري)
        دائن  حسابه الشخصي

    **قيدٌ لكل عامل لا قيدٌ للشهر**: القيد الجامع يجعل المقابل في كشف
    العامل عاملاً آخر من القيد نفسه، ولا يُعدَّل راتب واحدٍ منه إلا
    بإعادة قيد الجميع."""
    from models import payroll as _pr
    net = round(float(net), 2)
    emp = conn.execute(
        "SELECT name, COALESCE(staff_kind,'employee') k FROM employees"
        " WHERE id=?", (employee_id,)).fetchone()
    # حسابه الشخصي في الدليل — وموظفٌ قديم غير مُكوَّد يُقيَّد على
    # الحساب الأب «سلف الموظفين» كما كانت تفعل شاشة الموظفين
    acc = _pr.advance_account_id(conn, employee_id)
    if not emp or not acc:
        raise ValueError(f"الموظف «{emp['name'] if emp else employee_id}»"
                         " بلا حساب في الشجرة")
    worker = emp["k"] == "worker"
    # عامل التصنيع على «مصروف رواتب عمال التصنيع»، والإداري على
    # «مصروف الرواتب والأجور» — فتبقى قائمة الدخل تفصل الصنفين
    exp = acc_id(conn, WORKER_EXPENSE if worker else _pr.SALARY_EXP)
    desc = (f"راتب عمال شهر {period} - {emp['name']}" if worker
            else f"راتب شهر {period} - {emp['name']}")
    rid = _salary_row_id(conn, period, employee_id, net)
    entry_id = post_entry(
        conn, date, f"راتب شهر {period} - {emp['name']}",
        [{"account_id": exp, "cash_debit": net, "line_desc": desc},
         {"account_id": acc, "cash_credit": net, "line_desc": desc}],
        source_table="mfg_salaries", source_id=rid, username=username,
        note=note or "")
    conn.execute("UPDATE mfg_salaries SET is_posted=1, entry_id=?"
                 " WHERE id=?", (entry_id, rid))
    return {"id": rid, "entry_id": entry_id, "net": net}


def post_salaries(conn, period, username, entry_date=None, rows=None,
                  only=None):
    """يرحّل رواتب الشهر **بقيدٍ مستقل لكل عامل** (انظر `_post_one`).

    البيان على الطرفين: «راتب عمال شهر YYYY-MM - اسم العامل» فيظهر
    في كشف المصروف سطرٌ باسم كل عامل، وفي كشف العامل مقابلُه المصروف.

    `only` (5.12.82): معرّفات من يُنزَل راتبه الآن — عاملٌ واحد أو موظفٌ
    أو بعضهم — والباقون يبقون معلّقين يُنزَلون متى شئت. وبلا تمريره الكل.
    """
    import datetime as _dt
    ensure_schema(conn)
    rows = rows if rows is not None else list_salaries(conn, period)
    refresh_posted(conn, period, rows)
    pending = [r for r in rows
               if float(r.get("net_salary") or 0) != 0
               and not r.get("is_posted")]
    if only is not None:
        pick = {int(i) for i in only}
        if not pick:
            raise ValueError("اختر من يُنزَل راتبه")
        pending = [r for r in pending if int(r["employee_id"]) in pick]
    if not pending:
        raise ValueError(
            f"لا توجد رواتب معلّقة لشهر {period} — ربما رُحّلت مسبقاً")

    date = entry_date or _dt.date.today().isoformat()
    ids, total = [], 0.0
    for r in pending:
        res = _post_one(conn, period, r["employee_id"], r["net_salary"],
                        date, username)
        ids.append(res["entry_id"])
        r["is_posted"] = True
        # الشهر يُحفظ كما نزل: بكل بنوده لا بصافيه وحده
        r.pop("rec", None)
        if abs(compute_salary_row(r)["net_salary"]
               - float(r["net_salary"])) < 0.005:
            _new_basic(conn, period, r, username)
            _write_row(conn, period, r, True)
        total += res["net"]
    log_action(conn, username, "create", "mfg_salaries", ids[0],
               f"ترحيل رواتب {period}: {len(pending)} موظف بقيدٍ لكلٍّ"
               f" بإجمالي {_nf.f2(total)}")
    return {"entry_id": ids[0], "entry_ids": ids, "count": len(pending),
            "total": round(total, 2)}


def _entry_amount(conn, entry_id):
    return round(float(conn.execute(
        "SELECT COALESCE(SUM(cash_debit),0) v FROM journal_lines"
        " WHERE entry_id=?", (entry_id,)).fetchone()["v"]), 2)


def _shared(conn, entry_id):
    """قيدٌ جامع من قبل 4.78 يحمل رواتب أكثر من شخص."""
    return conn.execute(
        "SELECT COUNT(*) n FROM mfg_salaries WHERE entry_id=?",
        (entry_id,)).fetchone()["n"] > 1


def repost_salary(conn, period, employee_id, username, entry_date=None):
    """راتبٌ مرحّل عُدّل: يتبعه قيدُه بالصافي الجديد.

    التعديل عندنا إلغاءٌ ثم ترحيل (`editing.repost`) لا تحريرُ أسطر —
    فسلسلة البصمات تبقى سليمة، والقيد الجديد يرث تاريخ القديم وموضعه
    في الكشوف، و«من عدّل ماذا» يحفظ القيمتين. وصافٍ صار صفراً يُلغي
    القيد ويعيد الصف معلّقاً. يعيد None إن لم يتغيّر شيء.

    `entry_date` (4.81): تاريخٌ جديد للقيد من نافذة «تعديل» — يُعاد القيد
    به ولو لم يتغيّر الصافي."""
    saved = conn.execute(
        "SELECT * FROM mfg_salaries WHERE period=? AND employee_id=?",
        (period, employee_id)).fetchone()
    if not saved or not saved["entry_id"] or not _posted(conn, saved):
        return None
    if _shared(conn, saved["entry_id"]):
        split_combined(conn, username, only=saved["entry_id"], strict=True)
        saved = conn.execute("SELECT * FROM mfg_salaries WHERE id=?",
                             (saved["id"],)).fetchone()
    eid = saved["entry_id"]
    net = round(float(saved["net_salary"] or 0), 2)
    e = conn.execute("SELECT entry_date, user_note FROM journal_entries"
                     " WHERE id=?", (eid,)).fetchone()
    date = str(entry_date or e["entry_date"])[:10]
    if abs(_entry_amount(conn, eid) - net) < 0.005 \
            and date == str(e["entry_date"])[:10]:
        return None
    from services.audit import reverse_entry
    if not net:
        reverse_entry(conn, eid, username)
        return {"entry_id": None, "old_entry_id": eid, "net": 0.0}
    from models import editing
    res = editing.repost(conn, eid, username, _post_one, period,
                         employee_id, net, date, username,
                         e["user_note"] or "")
    res["old_entry_id"] = eid
    return res


def entry_date_of(conn, period, employee_id):
    """تاريخ قيد راتب العامل لهذا الشهر — أو None إن لم يُرحَّل."""
    r = conn.execute(
        "SELECT e.entry_date FROM mfg_salaries s JOIN journal_entries e"
        " ON e.id=s.entry_id AND e.is_deleted=0"
        " WHERE s.period=? AND s.employee_id=?",
        (period, employee_id)).fetchone()
    return r["entry_date"] if r else None


def posted_date(conn, period):
    """تاريخ قيود رواتب الشهر المرحّلة (الأكثر تكراراً) — أو None."""
    r = conn.execute(
        "SELECT e.entry_date d, COUNT(*) n FROM mfg_salaries s"
        " JOIN journal_entries e ON e.id=s.entry_id AND e.is_deleted=0"
        " WHERE s.period=? AND s.is_posted=1 GROUP BY e.entry_date"
        " ORDER BY n DESC, d DESC LIMIT 1", (period,)).fetchone()
    return r["d"] if r else None


def redate_salaries(conn, period, entry_date, username):
    """يغيّر تاريخ قيود رواتب الشهر المرحّلة كلها إلى `entry_date` (4.82).

    تاريخٌ أُدخل خطأً عند الإنزال يُصحَّح بنقرةٍ واحدة لا قيداً قيداً.
    المبالغ كما هي في القيود — يتغيّر التاريخ وحده — وكل قيدٍ يُلغى
    ويُرحَّل بديله (`editing.repost`) فيبقى أثره في «من عدّل ماذا».
    يعيد عدد القيود التي تغيّر تاريخها."""
    from services.dates import normalize_date
    from models import editing
    date = normalize_date(entry_date, "تاريخ القيد")
    n = 0
    for s in conn.execute(
            "SELECT * FROM mfg_salaries WHERE period=? AND is_posted=1"
            " AND entry_id IS NOT NULL", (period,)).fetchall():
        if not _posted(conn, s):
            continue
        if _shared(conn, s["entry_id"]):
            split_combined(conn, username, only=s["entry_id"], strict=True)
            s = conn.execute("SELECT * FROM mfg_salaries WHERE id=?",
                             (s["id"],)).fetchone()
        eid = s["entry_id"]
        e = conn.execute("SELECT entry_date, user_note FROM journal_entries"
                         " WHERE id=?", (eid,)).fetchone()
        if str(e["entry_date"])[:10] == date:
            continue
        amt = _entry_amount(conn, eid)
        editing.repost(conn, eid, username, _post_one, period,
                       s["employee_id"], amt, date, username,
                       e["user_note"] or "")
        n += 1
    if n:
        log_action(conn, username, "update", "mfg_salaries", None,
                   f"تاريخ قيود رواتب {period}: {n} قيد ← {date}")
    return n


EDIT_KEYS = ("basic_salary", "overtime_hours", "overtime_rate", "absence",
             "deduction_manual", "gold_loss", "gold_deduction",
             "target_amount", "bonus")


def edit_posted_salary(conn, period, employee_id, values, username,
                       entry_date=None):
    """تعديل راتب عاملٍ مرحّل من نافذته (4.81).

    يُحفظ صفّه بالقيم الجديدة ثم يُعاد قيدُه هو وحده بالصافي الجديد
    وبالتاريخ المختار (إلغاءٌ ثم ترحيل — `repost_salary`). يعيد
    {net, entry_id, old_entry_id} أو None إن لم يتغيّر شيء."""
    # 5.9: رمز المدير — التعديل والحذف في البرنامج مقفلان به
    from services import desk_guard
    desk_guard.require(conn, "تعديل الرواتب المرحّلة")
    eid = int(employee_id)
    rows = [r for r in list_salaries(conn, period)
            if r["employee_id"] == eid]
    if not rows:
        raise ValueError("العامل ليس في جدول رواتب هذا الشهر")
    r = rows[0]
    if not r.get("is_posted"):
        raise ValueError("راتب هذا العامل لم يُرحَّل بعد — عدّله في"
                         " الجدول ثم أنزل الرواتب")
    if not _own_entry(conn, period, eid):
        raise ValueError("راتب هذا الشهر نزل من شاشة «إنزال رواتب الموظفين»"
                         " السابقة — يُعدَّل قيدُه من كشف حسابه")
    r.pop("rec", None)
    for k in EDIT_KEYS:
        if k in values:
            r[k] = float(values[k] or 0)
    # الخصم اليدوي يحلّ محل المحسوب كما في الجدول
    if "deduction_manual" in values:
        r["deduction"] = r["deduction_manual"]
    if "target_amount" in values:
        r["target_manual"] = 1
    r.update(compute_salary_row(r))
    _new_basic(conn, period, r, username)
    _write_row(conn, period, r, True)
    res = repost_salary(conn, period, eid, username, entry_date=entry_date)
    log_action(conn, username, "update", "mfg_salaries", eid,
               f"تعديل راتب مرحّل {period} — {r['name']}: صافي"
               f" {_nf.f2(r['net_salary'])}"
               + (f" بتاريخ {entry_date}" if entry_date else ""))
    out = {"net": round(float(r["net_salary"]), 2)}
    if res:
        out.update(res)
    return out


def split_combined(conn, username="system", only=None, strict=False):
    """يقسم قيود الرواتب الجامعة (قبل 4.78) قيداً لكل عامل.

    كل زوج أسطر ببيانٍ واحد (مدين مصروف · دائن حساب العامل) يصير
    قيداً مستقلاً بتاريخ الأصل وموضعه، ويُحذف الجامع حذفاً منطقياً.
    فيصحّ المقابل في كشف كل عامل: المصروف لا العامل الذي تحته.
    وأي شكٍّ في المطابقة (سطرٌ بلا زوج · صفٌّ بلا سطر · فترةٌ مقفلة)
    يترك القيد كما هو — التقسيم إصلاحُ عرضٍ لا يجوز أن يغيّر رقماً.
    كل قيدٍ داخل نقطة حفظ: يُقسم كاملاً أو لا يُمسّ."""
    from models import payroll as _pr
    from services.audit import reverse_entry
    ensure_schema(conn)
    q = ("SELECT e.* FROM journal_entries e WHERE e.is_deleted=0"
         " AND e.source_table='mfg_salaries'"
         " AND (SELECT COUNT(*) FROM mfg_salaries s"
         "      WHERE s.entry_id=e.id) > 1")
    args = ()
    if only:
        q += " AND e.id=?"
        args = (only,)
    done = 0
    for e in conn.execute(q, args).fetchall():
        conn.execute("SAVEPOINT sal_split")
        try:
            rows = conn.execute(
                "SELECT s.*, m.name FROM mfg_salaries s"
                " JOIN employees m ON m.id=s.employee_id"
                " WHERE s.entry_id=?", (e["id"],)).fetchall()
            groups = {}
            for l in conn.execute("SELECT * FROM journal_lines"
                                  " WHERE entry_id=? ORDER BY id",
                                  (e["id"],)):
                groups.setdefault(l["line_desc"] or "", []).append(l)
            pairs = []
            for desc, ls in groups.items():
                dr = [l for l in ls if (l["cash_debit"] or 0) > 0]
                cr = [l for l in ls if (l["cash_credit"] or 0) > 0]
                if (len(ls) != 2 or len(dr) != 1 or len(cr) != 1
                        or abs(dr[0]["cash_debit"]
                               - cr[0]["cash_credit"]) > 0.005
                        or any((l["gold_debit"] or 0)
                               or (l["gold_credit"] or 0) for l in ls)):
                    raise ValueError(f"أسطر غير مزدوجة: {desc}")
                pairs.append((desc, dr[0], cr[0]))
            if len(pairs) != len(rows):
                raise ValueError("عدد الأسطر لا يطابق عدد الرواتب")
            matched, used = [], set()
            for r in rows:
                acc = _pr.advance_account_id(conn, r["employee_id"])
                cand = [p for p in pairs if p[2]["account_id"] == acc
                        and id(p) not in used]
                if len(cand) > 1:
                    cand = [p for p in cand
                            if p[0].endswith(f"- {r['name']}")]
                if len(cand) != 1:
                    raise ValueError(f"تعذّرت مطابقة «{r['name']}»")
                used.add(id(cand[0]))
                matched.append((r, cand[0]))
            key = e["sort_key"] if "sort_key" in e.keys() else None
            reverse_entry(conn, e["id"], username)
            new_ids = []
            for r, (desc, dr, cr) in matched:
                amt = round(float(cr["cash_credit"]), 2)
                nid = post_entry(
                    conn, e["entry_date"],
                    f"راتب شهر {r['period']} - {r['name']}",
                    [{"account_id": dr["account_id"], "cash_debit": amt,
                      "line_desc": desc},
                     {"account_id": cr["account_id"], "cash_credit": amt,
                      "line_desc": desc}],
                    source_table="mfg_salaries", source_id=r["id"],
                    username=e["created_by"] or username,
                    note=e["user_note"] or "")
                conn.execute("UPDATE journal_entries SET sort_key=?,"
                             " created_at=COALESCE(?, created_at)"
                             " WHERE id=?",
                             (key or e["id"], e["created_at"], nid))
                conn.execute("UPDATE mfg_salaries SET is_posted=1,"
                             " entry_id=? WHERE id=?", (nid, r["id"]))
                new_ids.append(nid)
            log_action(conn, username, "update", "mfg_salaries", e["id"],
                       f"تقسيم قيد الرواتب الجامع {e['doc_no'] or e['id']}"
                       f" إلى {len(new_ids)} قيد — قيدٌ لكل عامل")
            conn.execute("RELEASE sal_split")
            done += 1
        except Exception:
            conn.execute("ROLLBACK TO sal_split")
            conn.execute("RELEASE sal_split")
            if strict:
                raise
    return done


# ══════════════════════════════════════════════════════════════════
# ملخص تكاليف قسم التصنيع
# ══════════════════════════════════════════════════════════════════

# حسابات الفاقد التشغيلي لقسم التصنيع (وزناً)
MFG_LOSS_CODES = ("5110", "5130")
# حسابات المصروف التشغيلي التي تُرحَّل إليها المشتريات والمصاريف
MFG_EXPENSE_CODES = ("5500", "5510", "5800", "5900")


def summary(conn, period):
    """ملخص القسم بثلاثة أعمدة: الاسم · المبلغ · الذهب.

    * **رواتب العمال**   = صافي الرواتب − إجمالي التارجت
      (لأن التارجت جزء من الصافي، ففصله يبيّن الأجر الأساسي وحده)
    * **فاقد تشغيلي**    = حركة حساب الفاقد خلال الشهر (وزناً وقيمةً)
    * **التارجت**        = إجمالي تارجت العمال
    * **مصروف تشغيلي**   = مصروفات المشتريات التشغيلية خلال الشهر
    """
    from models.accounts import acc_id
    d1, d2 = _period_range(period)
    # ملخص **قسم التصنيع**: رواتب الإدارة ظاهرةٌ في جدول الرواتب لكنها
    # ليست من تكلفة القسم
    sal = [r for r in list_salaries(conn, period)
           if r.get("staff_kind", "worker") == "worker"]
    net = round(sum(float(r.get("net_salary") or 0) for r in sal), 2)
    target = round(sum(float(r.get("target_amount") or 0) for r in sal), 2)
    gold_loss_w = round(sum(float(r.get("gold_loss") or 0) for r in sal), 2)

    def _acc_move(code):
        """حركة حساب خلال الفترة: (نقد، ذهب)."""
        try:
            aid = acc_id(conn, code)
        except Exception:
            return 0.0, 0.0
        r = conn.execute(
            "SELECT COALESCE(SUM(l.cash_debit-l.cash_credit),0) c,"
            " COALESCE(SUM(l.gold_debit-l.gold_credit),0) g"
            " FROM journal_lines l JOIN journal_entries e ON e.id=l.entry_id"
            " WHERE e.is_deleted=0 AND l.account_id=?"
            " AND e.entry_date BETWEEN ? AND ?", (aid, d1, d2)).fetchone()
        return round(r["c"] or 0, 2), round(r["g"] or 0, 2)

    loss_c = loss_g = 0.0
    for code in MFG_LOSS_CODES:
        c, g = _acc_move(code)
        loss_c += c
        loss_g += g
    # + الفاقد المُدخل يدوياً في جدول الرواتب
    loss_g = round(loss_g + gold_loss_w, 2)
    loss_c = round(loss_c, 2)

    # المصروف التشغيلي: حركة حسابات المصروف وأبنائها خلال الشهر
    # (المشتريات التشغيلية تُرحَّل إلى 5500 وما يتفرّع عنه)
    exp_c = 0.0
    try:
        from models.reports import _subtree_ids
        ids = set()
        for code in MFG_EXPENSE_CODES:
            try:
                ids |= set(_subtree_ids(conn, code))
            except Exception:
                pass
        if ids:
            qs = ",".join("?" * len(ids))
            row = conn.execute(
                "SELECT COALESCE(SUM(l.cash_debit-l.cash_credit),0) c"
                " FROM journal_lines l"
                " JOIN journal_entries e ON e.id=l.entry_id"
                f" WHERE e.is_deleted=0 AND l.account_id IN ({qs})"
                " AND e.entry_date BETWEEN ? AND ?",
                list(ids) + [d1, d2]).fetchone()
            exp_c = round(row["c"] or 0, 2)
    except Exception:
        exp_c = 0.0

    # ══ صفوف الملخص القابلة للتخصيص ══
    # الصفوف الأساسية ثابتة، والمخفية منها والمضافة يحدّدها المستخدم
    # في `summary_config` — فكل مصنع يرى ما يعنيه.
    cfg = load_summary_config()
    hidden = set(cfg.get("hidden") or [])

    base = [
        ("salaries", "رواتب العمال", round(net - target, 2), 0.0),
        ("loss", "فاقد تشغيلي — قسم التصنيع", loss_c, loss_g),
        ("target", "التارجت", target, 0.0),
        ("expense", "مصروف تشغيلي", exp_c, 0.0),
    ]
    rows = [(t, c, g) for k, t, c, g in base if k not in hidden]

    # صفوف حسابات أضافها المستخدم من دليل الحسابات
    for extra in (cfg.get("accounts") or []):
        code = str(extra.get("code") or "").strip()
        if not code:
            continue
        try:
            from models.reports import _subtree_ids
            ids = list(_subtree_ids(conn, code))
        except Exception:
            ids = []
        c = g = 0.0
        if ids:
            qs = ",".join("?" * len(ids))
            r = conn.execute(
                "SELECT COALESCE(SUM(l.cash_debit-l.cash_credit),0) c,"
                " COALESCE(SUM(l.gold_debit-l.gold_credit),0) g"
                " FROM journal_lines l"
                " JOIN journal_entries e ON e.id=l.entry_id"
                f" WHERE e.is_deleted=0 AND l.account_id IN ({qs})"
                " AND e.entry_date BETWEEN ? AND ?",
                ids + [d1, d2]).fetchone()
            c = round(r["c"] or 0, 2)
            g = round(r["g"] or 0, 2)
        rows.append((extra.get("name") or code, c, g))

    tot_c = round(sum(r[1] for r in rows), 2)
    tot_g = round(sum(r[2] for r in rows), 2)
    rows.append(("الإجمالي", tot_c, tot_g))
    return rows


# ══════════════════════════════════════════════════════════════════
# تخصيص صفوف الملخص
# ══════════════════════════════════════════════════════════════════

SUMMARY_KEYS = [("salaries", "رواتب العمال"),
                ("loss", "فاقد تشغيلي — قسم التصنيع"),
                ("target", "التارجت"),
                ("expense", "مصروف تشغيلي")]


def _summary_cfg_path():

    from services.tenant_db import shared_dir
    d = shared_dir()
    d.mkdir(parents=True, exist_ok=True)
    return d / "mfg_summary.json"


def load_summary_config():
    """إعدادات الملخص: الصفوف المخفية والحسابات المضافة."""
    import json
    try:
        p = _summary_cfg_path()
        if p.exists():
            d = json.loads(safefile.read_text(p))
            if isinstance(d, dict):
                return {"hidden": list(d.get("hidden") or []),
                        "accounts": list(d.get("accounts") or [])}
    except Exception:
        pass
    return {"hidden": [], "accounts": []}


def save_summary_config(cfg):
    try:
        safefile.write_json(_summary_cfg_path(),
                            {"hidden": list(cfg.get("hidden") or []),
                             "accounts": list(cfg.get("accounts") or [])},
                            indent=1, keep=True)
        return True
    except Exception:
        return False
