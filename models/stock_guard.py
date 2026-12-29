# -*- coding: utf-8 -*-
"""حارس المخزون الصارم (5.3.2) — الذهب المشغول · ايطالي/نواعم · حركة الأطقم.

**الوعد**: لا تُحفظ عمليةٌ تجعل الدفاتر تختلف عن الواقع. يعمل عند كل حفظ
في النظام — من أي شاشةٍ أو طريق (فاتورة، سند، قيد يدوي، تعديل، حذف،
تحويل…) — لحظةَ ما قبل التثبيت النهائي، فإن وجد خللاً أُلغيت العملية كلها
(لا يُحفظ نصفها) وظهرت للمستخدم رسالةٌ بالسبب وما يفعله.

يفحص ثلاثة أشياء، **ما مسّته العملية فقط**:

1. **الذهب المشغول (1200)** = أوزان الأطقم الموجودة فعلاً في الخزنة (بيتها
   الذهب المشغول). قيدٌ يدوي أو سندٌ على الحساب، أو حذفُ طقمٍ في الخزنة، أو
   أي طريقٍ يغيّر أحدهما دون الآخر ⇒ مرفوض.
2. **ايطالي / نواعم (1210)** = رصيد بطاقتي 0010 و00010.
3. **حركة كل طقمٍ مسّته العملية** منتظمة: لا بيعَ وهو خارج الخزنة، ولا
   مرتجعَ وهو فيها، ولا جزءَ أكبر مما بقي، ولا حركةَ بتاريخٍ يسبق توريده.

**والقديم لا يُعطّل العمل**: فرقٌ قائم قبل الحارس (من بياناتٍ قديمة) يُحفظ
«خطَّ أساس» — العملية تُرفض إن **غيّرته**، لا لأنه موجود. وكذلك سلسلةُ طقمٍ
مكسورةٌ من قبل: تُرفض العملية إن **أضافت** كسراً جديداً. والقائم يُعرض
في «سلامة المخزون» ليُصلَح بمستندٍ صحيح.

**كيف يعرف ما مسّته العملية**: مشغّلاتٌ مؤقتة (TEMP TRIGGER) على الاتصال
تسجّل في جدولٍ مؤقت كل سطر قيدٍ وطقمٍ وفاتورةٍ تغيّر — بلا كلفةٍ تُذكر،
وتُمحى مع التراجع تلقائياً لأن الجدول جزءٌ من المعاملة.
"""
import contextlib
import json
import threading

from services import numfmt as _nf

TOL = 0.011                       # فرق ميزان لا يُعدّ خللاً
STATE_TABLE = "stock_guard_state"
_LOCAL = threading.local()

_TRIGGERS = (
    # أسطر القيود: الحساب الذي تغيّر رصيده
    # و5.12.63: قيدُ السطر ('jl') — لفحص «قيد دفعة التوريد = سطورها»
    ("sg_jl_i", "AFTER INSERT ON main.journal_lines",
     "INSERT INTO sg_touch VALUES('acc', NEW.account_id);"
     "INSERT INTO sg_touch VALUES('jl', NEW.entry_id);"),
    ("sg_jl_d", "AFTER DELETE ON main.journal_lines",
     "INSERT INTO sg_touch VALUES('acc', OLD.account_id);"
     "INSERT INTO sg_touch VALUES('jl', OLD.entry_id);"),
    ("sg_jl_u", "AFTER UPDATE ON main.journal_lines",
     "INSERT INTO sg_touch VALUES('acc', NEW.account_id);"
     "INSERT INTO sg_touch VALUES('acc', OLD.account_id);"
     "INSERT INTO sg_touch VALUES('jl', NEW.entry_id);"),
    # حذف قيدٍ أو تغيير تاريخه
    ("sg_je_u", "AFTER UPDATE ON main.journal_entries",
     "INSERT INTO sg_touch VALUES('je', NEW.id);"),
    # الأطقم
    ("sg_wo_i", "AFTER INSERT ON main.work_orders",
     "INSERT INTO sg_touch VALUES('wo', NEW.id);"),
    ("sg_wo_u", "AFTER UPDATE ON main.work_orders",
     "INSERT INTO sg_touch VALUES('wo', NEW.id);"),
    ("sg_wo_d", "AFTER DELETE ON main.work_orders",
     "INSERT INTO sg_touch VALUES('wo', OLD.id);"),
    # أسطر الفواتير: الطقم وفاتورته
    ("sg_it_i", "AFTER INSERT ON main.invoice_items",
     "INSERT INTO sg_touch VALUES('wo', NEW.work_order_id);"
     "INSERT INTO sg_touch VALUES('inv', NEW.invoice_id);"),
    ("sg_it_d", "AFTER DELETE ON main.invoice_items",
     "INSERT INTO sg_touch VALUES('wo', OLD.work_order_id);"
     "INSERT INTO sg_touch VALUES('inv', OLD.invoice_id);"),
    ("sg_it_u", "AFTER UPDATE ON main.invoice_items",
     "INSERT INTO sg_touch VALUES('wo', NEW.work_order_id);"
     "INSERT INTO sg_touch VALUES('wo', OLD.work_order_id);"
     "INSERT INTO sg_touch VALUES('inv', NEW.invoice_id);"),
    # الفاتورة نفسها: تاريخها أو حذفها يغيّر سلسلة أطقمها
    ("sg_inv_u", "AFTER UPDATE ON main.invoices",
     "INSERT INTO sg_touch VALUES('inv', NEW.id);"),
)


# 5.12.63: سطور دفعات التوريد (ما يطبعه القالب) — تغيّرها يُفحص قيدُ دفعتها
_TRIGGERS_BL = (
    ("sg_bl_i", "AFTER INSERT ON main.wo_batch_lines",
     "INSERT INTO sg_touch VALUES('jl', NEW.entry_id);"),
    ("sg_bl_u", "AFTER UPDATE ON main.wo_batch_lines",
     "INSERT INTO sg_touch VALUES('jl', NEW.entry_id);"
     "INSERT INTO sg_touch VALUES('jl', OLD.entry_id);"),
    ("sg_bl_d", "AFTER DELETE ON main.wo_batch_lines",
     "INSERT INTO sg_touch VALUES('jl', OLD.entry_id);"),
)


# 5.12.64: السندات — أسطرها ورأسها وحركة صندوق الكسر بالعيار
_TRIGGERS_VCH = (
    ("sg_vl_i", "AFTER INSERT ON main.voucher_lines",
     "INSERT INTO sg_touch VALUES('vch', NEW.voucher_id);"),
    ("sg_vl_u", "AFTER UPDATE ON main.voucher_lines",
     "INSERT INTO sg_touch VALUES('vch', NEW.voucher_id);"
     "INSERT INTO sg_touch VALUES('vch', OLD.voucher_id);"),
    ("sg_vl_d", "AFTER DELETE ON main.voucher_lines",
     "INSERT INTO sg_touch VALUES('vch', OLD.voucher_id);"),
    ("sg_v_u", "AFTER UPDATE ON main.vouchers",
     "INSERT INTO sg_touch VALUES('vch', NEW.id);"),
)

# 5.12.65: التسكير (رأسه) وحركات صندوق الكسر بالعيار لأي مستند — تغيّرها
# وحده يُفحص مستندُه: السند · الفاتورة · القيد اليدوي بعياره
_SM_KIND = ("CASE {r}.ref_table WHEN 'vouchers' THEN 'vch'"
            " WHEN 'invoices' THEN 'inv' WHEN 'journal_entries' THEN 'jl'"
            " END")
_TRIGGERS_FX = (
    ("sg_fx_u", "AFTER UPDATE ON main.fixing_ops",
     "INSERT INTO sg_touch VALUES('fx', NEW.id);"),
)
_TRIGGERS_SM = (
    ("sg_sm_i", "AFTER INSERT ON main.scrap_moves",
     f"INSERT INTO sg_touch SELECT {_SM_KIND.format(r='NEW')}, NEW.ref_id"
     " WHERE NEW.ref_table IN ('vouchers','invoices','journal_entries');"),
    ("sg_sm_u", "AFTER UPDATE ON main.scrap_moves",
     f"INSERT INTO sg_touch SELECT {_SM_KIND.format(r='NEW')}, NEW.ref_id"
     " WHERE NEW.ref_table IN ('vouchers','invoices','journal_entries');"
     f"INSERT INTO sg_touch SELECT {_SM_KIND.format(r='OLD')}, OLD.ref_id"
     " WHERE OLD.ref_table IN ('vouchers','invoices','journal_entries');"),
    ("sg_sm_d", "AFTER DELETE ON main.scrap_moves",
     f"INSERT INTO sg_touch SELECT {_SM_KIND.format(r='OLD')}, OLD.ref_id"
     " WHERE OLD.ref_table IN ('vouchers','invoices','journal_entries');"),
)


class StockGuardError(ValueError):
    """عمليةٌ رُفضت لأنها تُحدث فرقاً بين الدفاتر والواقع."""


# ─────────────────────────────── التثبيت على الاتصال
def install(conn):
    """يضع المشغّلات المؤقتة على هذا الاتصال (مرةً واحدة). يعيد True إن
    صار الحارس جاهزاً — وقاعدةٌ لم تُنشأ جداولها بعد تُجرَّب لاحقاً."""
    try:
        have = {r[0] for r in conn.execute(
            "SELECT name FROM sqlite_temp_master WHERE type='trigger'"
            " AND name LIKE 'sg_%'")}
        if len(have) >= (len(_TRIGGERS) + len(_TRIGGERS_BL)
                         + len(_TRIGGERS_VCH) + len(_TRIGGERS_FX)
                         + len(_TRIGGERS_SM)):
            return True
        tables = {r[0] for r in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table'")}
        need = {"journal_lines", "journal_entries", "work_orders",
                "invoice_items", "invoices"}
        if not need <= tables:
            return False
        conn.execute("CREATE TEMP TABLE IF NOT EXISTS sg_touch"
                     "(kind TEXT, ref INTEGER)")
        trig = list(_TRIGGERS) + (list(_TRIGGERS_BL)
                                  if "wo_batch_lines" in tables else [])
        if {"vouchers", "voucher_lines"} <= tables:
            trig += list(_TRIGGERS_VCH)
        if "fixing_ops" in tables:
            trig += list(_TRIGGERS_FX)
        if "scrap_moves" in tables:
            trig += list(_TRIGGERS_SM)
        for name, when, body in trig:
            if name not in have:
                conn.execute(f"CREATE TEMP TRIGGER IF NOT EXISTS {name}"
                             f" {when} BEGIN {body} END")
        return True
    except Exception:
        return False


# ─────────────────────────────── تجاوزٌ صريح للعمليات النظامية
@contextlib.contextmanager
def allow(reason="", conn=None):
    """عمليةٌ نظامية تُصلح الفرق نفسه (ترقية، تسوية جرد…) — بلا فحص.

    مع `conn`: ما كتبته الكتلة يُعتمد خطَّ أساسٍ جديداً عند خروجها، فلا
    يُفحص عند تثبيت المعاملة (المعاملة كلها تُلغى إن فشل شيءٌ بعدها،
    وخطّ الأساس معها لأنه في القاعدة نفسها)."""
    prev = getattr(_LOCAL, "allow", None)
    _LOCAL.allow = reason or "تجاوز"
    try:
        yield
    finally:
        _LOCAL.allow = prev
    if conn is not None:
        rebase(conn)


def rebase(conn, why=""):
    """يعتمد الوضع الحالي خطَّ أساس (بعد عمليةٍ نظامية مقصودة) — وتغيّرُ
    الفرق بها يُسجَّل في السجل ليُرى.

    5.12.64: ما مسّته العملية النظامية من دفعات وفواتير وسندات يخالف قيدَه
    يُضاف إلى «القائم من قبل» — فلا يُعطّل ما بعده، ويُعرض في «سلامة
    البيانات» حتى يُصلَح."""
    try:
        rows = conn.execute("SELECT kind, ref FROM sg_touch").fetchall()
    except Exception:
        rows = []
    try:
        if rows and _get(conn, "ready") == "1":
            jl = {int(r["ref"]) for r in rows
                  if r["kind"] in ("jl", "je") and r["ref"]}
            if jl:
                bb = _batch_bad(conn, jl)
                if bb:
                    _set(conn, "batch_bad",
                         json.dumps(sorted(_batch_legacy(conn) | bb)))
            ids = _doc_ids(conn, rows, ("jl", "je"))
            if any(ids.values()):
                db_ = _doc_bad(conn, ids)
                if db_:
                    _set(conn, "doc_bad",
                         json.dumps(sorted(_doc_legacy(conn) | db_)))
    except Exception:
        pass
    try:
        conn.execute("DELETE FROM sg_touch")
    except Exception:
        pass
    try:
        if _get(conn, "ready") != "1":
            return
        _absorb(conn, worked(conn), italian(conn), why)
    except Exception:
        pass


def _absorb(conn, w, it, why=""):
    for key, cur, label in (("worked_diff", w, "الذهب المشغول"),
                            ("italian_diff", it, "ايطالي/نواعم")):
        if cur is None:
            continue
        old = _get(conn, key)
        if old is not None and abs(float(old) - cur["diff"]) > TOL:
            try:
                from services.audit import log_action
                log_action(conn, "system", "stock_guard_drift", "accounts",
                           None, f"{label}: فرق الدفتر عن الواقع تغيّر من "
                           f"{_g(float(old))} إلى {_g(cur['diff'])} جم"
                           + (f" — {why}" if why else
                              " — خارج العمليات المعتادة"))
            except Exception:
                pass
        if old is None or abs(float(old) - cur["diff"]) > 0.0005:
            _set(conn, key, cur["diff"])


def _bypassed():
    return bool(getattr(_LOCAL, "allow", None))


# ─────────────────────────────── الأرقام
def _acc(conn, code):
    r = conn.execute("SELECT id FROM accounts WHERE code=?",
                     (code,)).fetchone()
    return int(r["id"]) if r else None


def _gl(conn, acc_id):
    if not acc_id:
        return 0.0
    r = conn.execute(
        "SELECT COALESCE(SUM(l.gold_debit-l.gold_credit),0) g"
        " FROM journal_lines l JOIN journal_entries e ON e.id=l.entry_id"
        " WHERE e.is_deleted=0 AND l.account_id=?", (acc_id,)).fetchone()
    return round(float(r["g"] or 0.0), 3)


def worked(conn):
    """{"gl", "stock", "diff", "count"} للذهب المشغول — الدفتر والخزنة."""
    fin = _acc(conn, "1200")
    if not fin:
        return None
    cols = {r[1] for r in conn.execute("PRAGMA table_info(work_orders)")}
    svc = " AND COALESCE(is_service,0)=0" if "is_service" in cols else ""
    home = (" AND COALESCE(stock_account_id, ?)=?"
            if "stock_account_id" in cols else "")
    rem = ("COALESCE(remaining_weight, registered_weight)"
           if "remaining_weight" in cols else "registered_weight")
    p = [fin, fin] if home else []
    r = conn.execute(
        f"SELECT COUNT(*) n, COALESCE(SUM({rem}),0) w FROM work_orders"
        " WHERE is_deleted=0 AND status='in_stock' AND COALESCE(is_bulk,0)=0"
        + svc + home, p).fetchone()
    gl = _gl(conn, fin)
    st = round(float(r["w"] or 0.0), 3)
    # 5.12.110 — «باركود 00010/0010: عام»: الرقمان يُوزنان مع الذهب المشغول،
    # وما بقي على «ايطالي / نواعم» (إن بقي) يُحسب معه كذلك. و5.12.112:
    # الرقمان يتبعان الحساب المختار — فما دخل منهما حساباً آخر (أو خرج
    # منه) ليس في الذهب المشغول: يُطرح من الخزنة كما هو في الدفتر
    if _bulk_general(conn):
        try:
            from models import italian as _it
            ita = _acc(conn, "1210")
            st = round(st + sum(c["balance"] for c in _it.cards(conn))
                       - bulk_outside(conn, fin, ita), 3)
            if ita:
                gl = round(gl + _gl(conn, ita), 3)
        except Exception:                            # noqa: BLE001
            pass
    return {"gl": gl, "stock": st, "diff": round(gl - st, 3),
            "count": int(r["n"] or 0)}


def bulk_outside(conn, fin=None, ita=None):
    """وزن الرقمين التجميعيين في حساباتٍ غير الذهب المشغول و«ايطالي /
    نواعم» — من المستندات نفسها كما رُحِّلت (5.12.112، وضع «عام»):

    * الفواتير بكل أنواعها: حساب السطر (أو حساب الفاتورة) — البيع يُنقص
      والمرتجع والشراء يزيدان.
    * دفعات التوريد والرصيد الافتتاحي: دفعةٌ لا سطر في قيدها على الحسابين.
    * شراء الأطقم ومرتجعه: سطر الرقمين ببيانه «0010 · 00010»."""
    fin = fin or _acc(conn, "1200")
    ita = ita or _acc(conn, "1210")
    inside = [int(x) for x in (fin, ita) if x] or [-1]
    q = ",".join("?" * len(inside))
    out = 0.0
    r = conn.execute(
        "SELECT COALESCE(SUM(CASE WHEN i.kind='sale' THEN -it.registered_weight"
        " ELSE it.registered_weight END),0) w"
        " FROM invoice_items it"
        " JOIN invoices i ON i.id=it.invoice_id AND i.is_deleted=0"
        " JOIN work_orders w ON w.id=it.work_order_id AND w.is_bulk=1"
        f" WHERE COALESCE(it.stock_account_id, i.source_account_id, ?)"
        f" NOT IN ({q})", [inside[0]] + inside).fetchone()
    out += float(r["w"] or 0)
    r = conn.execute(
        "SELECT COALESCE(SUM(l.registered_weight),0) w FROM wo_batch_lines l"
        " JOIN journal_entries e ON e.id=l.entry_id AND e.is_deleted=0"
        " JOIN work_orders w ON w.id=l.work_order_id AND w.is_bulk=1"
        " WHERE NOT EXISTS (SELECT 1 FROM journal_lines j WHERE"
        f" j.entry_id=l.entry_id AND j.account_id IN ({q}))",
        inside).fetchone()
    out += float(r["w"] or 0)
    r = conn.execute(
        "SELECT COALESCE(SUM(COALESCE(j.gold_debit,0)-COALESCE(j.gold_credit,0)),0) w"
        " FROM journal_lines j JOIN journal_entries e ON e.id=j.entry_id"
        " AND e.is_deleted=0 AND e.source_table='set_purchases'"
        " WHERE j.line_desc LIKE '%0010 · 00010%'"
        f" AND j.account_id NOT IN ({q})", inside).fetchone()
    out += float(r["w"] or 0)
    return round(out, 3)


def bulk_by_account(conn):
    """{(الرقم التجميعي، الحساب): وزنه فيه} — لما أقام منهما في غير حساب
    الذهب المشغول و«ايطالي / نواعم» (وضع «عام»). مصادر `bulk_outside` نفسها
    مفصّلةً لكل رقمٍ وحساب — فلوحة التحكم تعرض كل رقمٍ تحت حسابه (5.12.129)."""
    fin = _acc(conn, "1200")
    inside = [int(x) for x in (fin, _acc(conn, "1210")) if x] or [-1]
    q = ",".join("?" * len(inside))
    out = {}

    def add(wo, acc, w):
        if wo and acc and acc not in inside:
            key = (int(wo), int(acc))
            out[key] = round(out.get(key, 0.0) + float(w or 0), 3)
    for r in conn.execute(
            "SELECT it.work_order_id wo,"
            " COALESCE(it.stock_account_id, i.source_account_id, ?) acc,"
            " SUM(CASE WHEN i.kind='sale' THEN -it.registered_weight"
            " ELSE it.registered_weight END) w FROM invoice_items it"
            " JOIN invoices i ON i.id=it.invoice_id AND i.is_deleted=0"
            " JOIN work_orders w ON w.id=it.work_order_id AND w.is_bulk=1"
            " GROUP BY 1, 2", (inside[0],)):
        add(r["wo"], r["acc"], r["w"])
    dest = ("(SELECT j.account_id FROM journal_lines j WHERE j.entry_id={e}"
            " AND COALESCE(j.gold_debit,0){op}COALESCE(j.gold_credit,0){x}"
            " ORDER BY j.id LIMIT 1)")
    for r in conn.execute(
            "SELECT l.work_order_id wo, " + dest.format(
                e="l.entry_id", op=">", x="") + " acc,"
            " SUM(l.registered_weight) w FROM wo_batch_lines l"
            " JOIN journal_entries e ON e.id=l.entry_id AND e.is_deleted=0"
            " JOIN work_orders w ON w.id=l.work_order_id AND w.is_bulk=1"
            " WHERE NOT EXISTS (SELECT 1 FROM journal_lines j WHERE"
            f" j.entry_id=l.entry_id AND j.account_id IN ({q}))"
            " GROUP BY 1, 2", inside):
        add(r["wo"], r["acc"], r["w"])
    try:
        rows = conn.execute(
            "SELECT l.work_order_id wo, " + dest.format(
                e="e.id", op="<>",
                x=" AND j.line_desc LIKE '%0010 · 00010%'") + " acc,"
            " SUM(CASE WHEN p.kind='purchase' THEN l.registered_weight"
            " ELSE -l.registered_weight END) w FROM set_purchase_lines l"
            " JOIN set_purchases p ON p.id=l.doc_id AND p.is_deleted=0"
            " JOIN journal_entries e ON e.id=p.entry_id AND e.is_deleted=0"
            " JOIN work_orders w ON w.id=l.work_order_id AND w.is_bulk=1"
            " GROUP BY 1, 2").fetchall()
    except Exception:                                # noqa: BLE001
        rows = []                     # قاعدةٌ لم تُنشأ فيها مشتريات الأطقم
    for r in rows:
        add(r["wo"], r["acc"], r["w"])
    return {k: w for k, w in out.items() if abs(w) > 0.004}


def _bulk_general(conn):
    try:
        from models import stock_home
        return stock_home.bulk_general(conn)
    except Exception:                                # noqa: BLE001
        return False


def italian(conn):
    """{"gl", "stock", "diff"} لحساب ايطالي/نواعم — الدفتر والبطاقتان.
    (None في وضع «عام» — 5.12.110: الرقمان يُوزنان مع الذهب المشغول.)"""
    if _bulk_general(conn):
        return None
    try:
        from models import italian as _it
        a = _it.account_id(conn)
        if not a:
            return None
        cards = round(sum(c["balance"] for c in _it.cards(conn)), 3)
        gl = _it.account_balance(conn)
    except Exception:
        return None
    return {"gl": gl, "stock": cards, "diff": round(gl - cards, 3),
            "count": None}


# ─────────────────────────────── خطّ الأساس (في القاعدة نفسها)
def _state_table(conn):
    conn.execute(f"CREATE TABLE IF NOT EXISTS {STATE_TABLE}"
                 "(key TEXT PRIMARY KEY, val TEXT)")


def _get(conn, key):
    try:
        r = conn.execute(f"SELECT val FROM {STATE_TABLE} WHERE key=?",
                         (key,)).fetchone()
        return None if r is None else r["val"]
    except Exception:
        return None


def _set(conn, key, val):
    _state_table(conn)
    conn.execute(f"INSERT INTO {STATE_TABLE}(key,val) VALUES(?,?)"
                 " ON CONFLICT(key) DO UPDATE SET val=excluded.val",
                 (key, str(val)))


def _chain_bad(conn, wo_ids):
    """{معرّف فاتورة: رقم الطقم} — الحركات الكاسرة لسلاسل هذه الأطقم:
    بيعٌ وهو خارج الخزنة، مرتجعٌ وهو فيها، جزءٌ أكبر مما بقي، أو حركةٌ
    بتاريخٍ يسبق توريده."""
    from models import wo_moves as wm
    ids = [int(i) for i in wo_ids if i]
    if not ids:
        return {}
    singles = set(wm._singles(conn, ids))
    out = {}
    for wid in singles:
        wo = wm._wo(conn, wid)
        if wo is None:
            continue
        # السلسلة نفسها بلا مفتاح الخزنة الرقمية — `_problems` يقرّر
        for m in wm.replay(wm.moves_of(conn, wid), wm.birth(wo),
                           wm._full(wo))[2]:
            out[int(m["id"])] = wo["work_order_no"]
    if singles:
        q = ",".join("?" * len(singles))
        for r in conn.execute(
                "SELECT i.id, w.work_order_no FROM invoice_items it"
                " JOIN invoices i ON i.id=it.invoice_id AND i.is_deleted=0"
                " JOIN work_orders w ON w.id=it.work_order_id"
                " JOIN journal_entries e ON e.id=w.entry_id"
                f" WHERE it.work_order_id IN ({q})"
                " AND i.kind IN ('sale','sale_return')"
                " AND i.invoice_date < e.entry_date", list(singles)):
            out[int(r["id"])] = r["work_order_no"]
    return out


def init(conn, force=False):
    """يحفظ خطّ الأساس — يُستدعى في تجهيز القاعدة عند كل إقلاع.

    أول مرة: الفروق القائمة والسلاسل المكسورة القديمة تُسجَّل كما هي (فلا
    يتعطّل العمل بسببها). وبعدها: يُحدَّث رقمها إن تغيّر من خارج الحارس.
    """
    _state_table(conn)
    w = worked(conn)
    it = italian(conn)
    _absorb(conn, w, it, "عند الإقلاع")
    if force or _get(conn, "legacy_bad") is None:
        try:
            from models import wo_moves as wm
            bad = {}
            for wo, inv_ids in wm.irregular(conn, limit=100000):
                for i in inv_ids:
                    bad[int(i)] = wo["work_order_no"]
            ids = [r[0] for r in conn.execute(
                "SELECT DISTINCT it.work_order_id FROM invoice_items it"
                " JOIN invoices i ON i.id=it.invoice_id AND i.is_deleted=0"
                " JOIN work_orders w ON w.id=it.work_order_id"
                " JOIN journal_entries e ON e.id=w.entry_id"
                " WHERE i.kind IN ('sale','sale_return')"
                " AND i.invoice_date < e.entry_date")]
            bad.update(_chain_bad(conn, ids))
        except Exception:
            bad = {}
        _set(conn, "legacy_bad", json.dumps(sorted(bad)))
    if _get(conn, "bulk_fix_at") is None:
        # لحظة إصلاح 5.12.63: ما عُدّل قبلها من دفعات النواعم يُراجَع
        import datetime as _dt
        _set(conn, "bulk_fix_at",
             _dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
    if force or _get(conn, "batch_bad") is None:
        _set(conn, "batch_bad", json.dumps(sorted(_batch_bad(conn))))
    if _get(conn, "scrap_backfill_65") is None:
        # 5.12.65: قيود 5.12.59–5.12.64 بعيارٍ على صندوق الكسر — حركتها
        # بعيارها تُكتب مرةً (توزيعٌ على الأعيرة لا يمسّ أي رصيد)
        try:
            from models import journal as _jr
            n = _jr.backfill_scrap_moves(conn)
        except Exception:
            n = 0
        _set(conn, "scrap_backfill_65", str(n))
    if _get(conn, "scrap_backfill_111") is None:
        # 5.12.111: الأرصدة الافتتاحية بالعيارات على صندوق الكسر — بعيارها
        try:
            from models import closing as _cl
            n = _cl.backfill_opening_scrap(conn)
        except Exception:
            n = 0
        _set(conn, "scrap_backfill_111", str(n))
    if force or _get(conn, "doc_bad") is None:
        _set(conn, "doc_bad", json.dumps(sorted(_doc_bad(conn))))
        _set(conn, "doc_bad_65", "1")
    elif _get(conn, "doc_bad_65") is None:
        # 5.12.65: التسكير والقيود اليدوية دخلت الفحص — القائم منها قبل
        # الإصدار يُعتمد «قديماً» (يُعرض للمراجعة ولا يعطّل العمل)
        from models import doc_check as _dc
        old = _doc_bad(conn, {"fx": _dc.all_fixing_ids(conn),
                              "mj": _dc.manual_scrap_ids(conn)})
        _set(conn, "doc_bad", json.dumps(sorted(_doc_legacy(conn) | old)))
        _set(conn, "doc_bad_65", "1")
    _set(conn, "ready", "1")
    try:                     # ما كتبه تجهيز الإقلاع لا يُفحص
        conn.execute("DELETE FROM sg_touch")
    except Exception:
        pass


def _batch_bad(conn, entry_ids=None):
    """دفعات التوريد التي يخالف قيدها سطورها (5.12.63)."""
    try:
        from models import inventory as _inv
        return {int(m["entry_id"])
                for m in _inv.batch_mismatches(conn, entry_ids)}
    except Exception:
        return set()


def _doc_ids(conn, rows, entry_kinds=("jl",)):
    """المستندات التي مسّتها العملية — من سجلّ اللمس ومن قيودها:
    {"inv": فواتير · "vch": سندات · "fx": تسكير · "mj": قيود يدوية}.

    القيود من أسطرها ('jl') وحدها في الفحص: رأس القيد ('je') يتغيّر بالجملة
    في ختم سلسلة البصمات فلا يُجرّ معه فحص كل مستند."""
    pick = lambda k: {int(r["ref"]) for r in rows  # noqa: E731
                      if r["kind"] == k and r["ref"]}
    ids = {"inv": pick("inv"), "vch": pick("vch"), "fx": pick("fx"),
           "mj": set()}
    jl = set()
    for k in entry_kinds:
        jl |= pick(k)
    if jl:
        q = ",".join("?" * len(jl))
        for key, table in (("inv", "invoices"), ("vch", "vouchers"),
                           ("fx", "fixing_ops")):
            try:
                ids[key] |= {int(x[0]) for x in conn.execute(
                    f"SELECT id FROM {table} WHERE is_deleted=0"
                    f" AND entry_id IN ({q})", list(jl))}
            except Exception:
                pass
        ids["mj"] = {int(x[0]) for x in conn.execute(
            f"SELECT id FROM journal_entries WHERE id IN ({q})"
            " AND is_deleted=0 AND COALESCE(source_table,'')"
            " IN ('','manual')", list(jl))}
    return ids


def _doc_bad(conn, ids=None):
    """{"inv:معرّف" · "vch:…" · "fx:…" · "mj:…"} — المستندات التي يخالف
    قيدُها ورقتها (بلا `ids`: كلها)."""
    try:
        from models import doc_check
        if ids is None:
            ms = doc_check.mismatches(conn, limit=100000)
        else:
            ms = doc_check.mismatches(
                conn, sorted(ids.get("inv", ())), sorted(ids.get("vch", ())),
                limit=100000, fixing_ids=sorted(ids.get("fx", ())),
                manual_ids=sorted(ids.get("mj", ())))
        return {doc_check.key_of(m) for m in ms}
    except Exception:
        return set()


def _doc_legacy(conn):
    try:
        return set(json.loads(_get(conn, "doc_bad") or "[]"))
    except Exception:
        return set()


def _batch_legacy(conn):
    try:
        return set(json.loads(_get(conn, "batch_bad") or "[]"))
    except Exception:
        return set()


def ensure_ready(conn):
    """قاعدةٌ لم يُحفظ لها خطّ أساس (أول تشغيلٍ بالإصدار أو قاعدةٌ جديدة):
    يُحفظ الآن — في أول معاملة كتابة، قبل أن تكتب شيئاً."""
    try:
        if _get(conn, "ready") != "1":
            init(conn)
    except Exception:
        pass


def _legacy(conn):
    try:
        return set(json.loads(_get(conn, "legacy_bad") or "[]"))
    except Exception:
        return set()


# ─────────────────────────────── الفحص قبل التثبيت
# الوضع الافتراضي حين لا يُضبط `JADEITE_STOCK_GUARD`:
#   "on"     — يرفض كل عمليةٍ تُحدث فرقاً (الأصل)
#   "report" — حمايةٌ موقوفة مؤقتاً: لا يرفض، ويسجّل كل تغيّرٍ في الفرق في
#              سجل التتبع ويعتمد الوضع الجديد خطَّ أساس — فإذا عادت الحماية
#              لم يعطّل العملَ شيءٌ مما صُحّح أثناء إيقافها
# 5.7.1 كان "report" مؤقتاً بطلب صاحب النظام (لتصحيح قيدين يوميين قديمين على
# الذهب المشغول)، و5.7.2 يعيده "on" — وما صُحّح أثناءه صار خطَّ الأساس.
DEFAULT_MODE = "on"


def mode():
    """"on" (يرفض) · "report" (يسجّل ولا يرفض) · "off" (معطّل).
    من `JADEITE_STOCK_GUARD`، وإلا `DEFAULT_MODE`."""
    import os
    v = (os.environ.get("JADEITE_STOCK_GUARD") or DEFAULT_MODE).strip().lower()
    return {"0": "off", "off": "off", "report": "report"}.get(v, "on")


REPORTED = []          # ما سُجّل في وضع "report" (للاختبارات)


def check(conn):
    """يُستدعى في `db()` قبل COMMIT. يرفع `StockGuardError` إن خالفت
    العملية — فتُلغى كلها. لا يفعل شيئاً إن لم تمسّ العملية مخزوناً.

    عطلٌ داخل الحارس نفسه لا يوقف العمل — يُسجَّل في سجل الأخطاء."""
    try:
        rows = conn.execute("SELECT kind, ref FROM sg_touch").fetchall()
    except Exception:
        return
    if not rows:
        return
    try:
        conn.execute("DELETE FROM sg_touch")
        if _bypassed() or mode() == "off" or _get(conn, "ready") != "1":
            return
        problems = _problems(conn, rows)
    except StockGuardError:
        raise
    except Exception as ex:
        try:
            from services.health import log_error
            log_error("stock_guard.check", ex)
        except Exception:
            pass
        return
    if not problems:
        return
    msg = ("رُفضت العملية ولم يُحفظ منها شيء — حمايةً للحسابات:\n\n"
           + "\n\n".join(problems))
    if mode() == "report":
        import traceback
        REPORTED.append((msg, "".join(traceback.format_stack(limit=14))))
        rebase(conn)
        try:
            from models import wo_moves as wm
            bad = {}
            for wo, ids in wm.irregular(conn, limit=100000):
                bad.update({int(i): wo["work_order_no"] for i in ids})
            _set(conn, "legacy_bad", json.dumps(sorted(set(bad) | _legacy(conn))))
        except Exception:
            pass
        return
    raise StockGuardError(msg)


def _problems(conn, rows):
    accs = {r["ref"] for r in rows if r["kind"] == "acc"}
    wos = {r["ref"] for r in rows if r["kind"] == "wo" and r["ref"]}
    invs = {r["ref"] for r in rows if r["kind"] == "inv" and r["ref"]}
    jes = {r["ref"] for r in rows if r["kind"] == "je" and r["ref"]}
    if invs:
        q = ",".join("?" * len(invs))
        wos |= {r[0] for r in conn.execute(
            f"SELECT work_order_id FROM invoice_items WHERE invoice_id IN ({q})",
            list(invs))}
    if jes:
        # قيد توريدٍ تغيّر تاريخه أو حُذف: أطقمه
        q = ",".join("?" * len(jes))
        wos |= {r[0] for r in conn.execute(
            f"SELECT id FROM work_orders WHERE is_deleted=0 AND entry_id IN ({q})",
            list(jes))}
    wos.discard(None)
    problems = []
    # 5.12.100: «محلات» و«عميل» — الخزنة بالأرقام: لا تُطابَق بالأطقم ولا
    # تُشترط حركة الطقم؛ وخطّ الأساس يتبع الواقع بصمت (فلو صار الحساب
    # مصنعاً يوماً لم يُرفض عمله بما جرى قبله)
    from models import wo_moves as _wmn
    numeric = _wmn.numeric()

    fin, ita = _acc(conn, "1200"), _acc(conn, "1210")
    if jes or wos or (fin and fin in accs) or (
            ita and ita in accs and _bulk_general(conn)):
        w = worked(conn)
        if w is not None:
            base = float(_get(conn, "worked_diff") or 0.0)
            if abs(w["diff"] - base) > TOL and not numeric:
                problems.append(_worked_msg(
                    w, base, _clashes(conn, wos, invs),
                    _later(conn, wos, invs) if invs else ()))
            elif abs(w["diff"] - base) > 0.0005:
                _set(conn, "worked_diff", w["diff"])
    if jes or wos or (ita and ita in accs):
        it = italian(conn)
        if it is not None:
            base = float(_get(conn, "italian_diff") or 0.0)
            if abs(it["diff"] - base) > TOL:
                problems.append(_italian_msg(it, base))
            elif abs(it["diff"] - base) > 0.0005:
                _set(conn, "italian_diff", it["diff"])
    # 4) 5.12.63: قيد دفعة التوريد = سطورها (ما يطبعه القالب هو ما في
    # الحسابات). القيود التي تغيّرت أسطرها أو سطور دفعتها في هذه العملية
    # وحدها تُفحص — فبيعُ 00010 لا يفحص مئات الدفعات
    supply = set(jes) | {int(r["ref"]) for r in rows
                         if r["kind"] == "jl" and r["ref"]}
    if supply:
        if _get(conn, "batch_bad") is None:
            _set(conn, "batch_bad", "[]")
        legacy_b = _batch_legacy(conn)
        bad_b = _batch_bad(conn, supply)
        new_b = bad_b - legacy_b
        if new_b:
            problems.append(_batch_msg(conn, new_b))
        else:
            fixed = (legacy_b & supply) - bad_b
            if fixed:
                _set(conn, "batch_bad", json.dumps(sorted(legacy_b - fixed)))
    # 5) 5.12.64: الفاتورة والسند = قيدهما (ما يُطبع = ما في الحسابات)
    # و5.12.65: التسكير = قيده، والقيد اليدوي بعياره = صندوق كسر عياره
    ids = _doc_ids(conn, rows)
    if any(ids.values()):
        if _get(conn, "doc_bad") is None:
            _set(conn, "doc_bad", "[]")
        legacy_d = _doc_legacy(conn)
        bad_d = _doc_bad(conn, ids)
        new_d = bad_d - legacy_d
        if new_d:
            problems.append(_doc_msg(conn, ids, new_d))
        else:
            mine = {f"{k}:{i}" for k, v in ids.items() for i in v}
            fixed = (legacy_d & mine) - bad_d
            if fixed:
                _set(conn, "doc_bad", json.dumps(sorted(legacy_d - fixed)))
    if wos and numeric:
        bad = _chain_bad(conn, wos)
        legacy = _legacy(conn)
        if set(bad) - legacy:
            _set(conn, "legacy_bad", json.dumps(sorted(legacy | set(bad))))
    elif wos:
        bad = _chain_bad(conn, wos)
        legacy = _legacy(conn)
        new = {i: no for i, no in bad.items() if i not in legacy}
        if new:
            problems.append(_chain_msg(conn, new))
        else:
            # ما أُصلح من القديم يخرج من القائمة
            q = ",".join("?" * len(wos))
            mine = {r[0] for r in conn.execute(
                "SELECT invoice_id FROM invoice_items"
                f" WHERE work_order_id IN ({q})", list(wos))}
            keep = (legacy - mine) | set(bad)
            if keep != legacy:
                _set(conn, "legacy_bad", json.dumps(sorted(keep)))
    return problems


def _g(v):
    return _nf.f2(v)


def _clashes(conn, wos, invs):
    try:
        from models import wo_moves
        return wo_moves.weight_clashes(conn, wos, invs)
    except Exception:                            # noqa: BLE001
        return []


def _later(conn, wos, invs):
    try:
        from models import wo_moves
        return wo_moves.later_clashes(conn, wos, invs)
    except Exception:                            # noqa: BLE001
        return []


def _worked_msg(w, base, clashes=(), later=()):
    delta = round(w["diff"] - base, 3)
    if clashes:
        # 5.12.115: السبب بعينه — وزنٌ مكتوبٌ غير وزن الطقم — لا الحساب
        cut = [c for c in clashes if c[1] == "adj"]
        if cut:
            return ("• وزن الطقم: كانت العملية ستجعل تصحيح وزن توريده أكبر"
                    " مما في الخزنة منه:\n" + "\n".join(
                        f"   - الطقم {no}: في الخزنة {_g(have)} جم، وتصحيح"
                        f" توريده ينقصه {_g(wrote)} جم"
                        for no, _k, _n, have, wrote in cut[:8])
                    + "\n  صحّح وزنه أولاً من «الوارد من التصنيع» ثم أعد"
                      " العملية.")
        rows = "\n".join(
            f"   - الطقم {no}: "
            + ("الموجود منه في الخزنة" if kind == "sale"
               else "الخارج منه عند الجهة")
            + f" {_g(have)} جم، والمكتوب في {inv_no} {_g(wrote)} جم"
            for no, kind, inv_no, have, wrote in list(clashes)[:8])
        return ("• وزن الطقم في الفاتورة غير وزنه الموجود:\n" + rows
                + "\n  اكتب وزنه الموجود — وإن كان وزنه نفسه خطأً فصحّحه"
                  " أولاً في المستند الذي أدخله («الوارد من التصنيع» أو"
                  " فاتورة المشتريات) ثم أعد العملية.")
    if later:
        # 5.12.133: المستند الذي يمنع — لا كلامٌ عن رصيد الحساب
        return ("• للطقم حركةٌ أخرى قائمة لا تصحّ مع هذه العملية:\n"
                + "\n".join(f"   - {t}\n     المكتوب فيها {_g(wrote)} جم،"
                            f" والموجود من الطقم حينها {_g(have)} جم"
                            for t, have, wrote in list(later)[:4])
                + "\n  احذف تلك الحركة أو صحّح وزنها أولاً، ثم أعد العملية.")
    more = "أكثر" if delta > 0 else "أقل"
    return (f"• الذهب المشغول (1200): كانت العملية ستجعل رصيد الحساب "
            f"{more} من أوزان الأطقم الموجودة فعلاً في الخزنة بـ "
            f"{_g(abs(delta))} جم.\n"
            "  الحساب يتحرّك مع الأطقم وحدها: التوريد يُدخل، والبيع يُخرج، "
            "والمرتجع يُعيد. لا يُقبل قيدٌ يدوي أو سندٌ على هذا الحساب، ولا "
            "حذفُ طقمٍ في الخزنة أو تعديلُ وزنه دون مستنده.")


def _italian_msg(it, base):
    delta = round(it["diff"] - base, 3)
    return (f"• ايطالي / نواعم (1210): كانت العملية ستجعل رصيد الحساب "
            f"يختلف عن رصيد بطاقتي 0010 و00010 بـ {_g(abs(delta))} جم.\n"
            "  الحساب يتحرّك مع الرقمين التجميعيين وحدهما (توريد · بيع · "
            "مرتجع) — لا بقيدٍ يدوي ولا بسند.")


def _batch_msg(conn, ids):
    from models import inventory as _inv
    ms = _inv.batch_mismatches(conn, ids)
    rows = "\n".join(
        f"   - {m['doc']} بتاريخ {m['date']}: سطور الدفعة {_g(m['lines'])} جم"
        f" والقيد {_g(m['debit'])} جم" for m in ms[:8])
    return ("• دفعة التوريد: كانت العملية ستجعل قيد الدفعة يخالف أطقمها —"
            " فيطبع القالب وزناً وتعرض الحسابات غيره:\n" + rows
            + "\n  لم يُحفظ شيء. أعد فتح الدفعة واحفظها، أو راجع «سلامة"
              " البيانات».")


def _doc_msg(conn, ids, keys):
    from models import doc_check
    ms = [m for m in doc_check.mismatches(
              conn, sorted(ids.get("inv", ())), sorted(ids.get("vch", ())),
              fixing_ids=sorted(ids.get("fx", ())),
              manual_ids=sorted(ids.get("mj", ())))
          if doc_check.key_of(m) in keys]
    rows = "\n".join(
        f"   - {m['kind']} {m['doc']}: " + " · ".join(m["problems"][:3])
        for m in ms[:6])
    return ("• المستند وقيده: كانت العملية ستجعل ما يُطبع في المستند يخالف ما"
            " في الحسابات:\n" + rows
            + "\n  لم يُحفظ شيء. أعد فتح المستند واحفظه، أو راجع «سلامة"
              " البيانات».")


def _chain_msg(conn, new):
    q = ",".join("?" * len(new))
    rows = conn.execute(
        "SELECT * FROM invoices"
        f" WHERE is_deleted=0 AND id IN ({q})", list(new)).fetchall()
    from models import invoices as _iv
    lines = []
    for r in rows[:12]:
        kind = _iv.move_word(r["kind"], _iv.trade_of(r))
        lines.append(f"   - الطقم {new[r['id']]}: {kind} {r['invoice_no'] or ''}"
                     f" بتاريخ {r['invoice_date']}")
    more = (f"\n   … و{len(rows) - 12} غيرها" if len(rows) > 12 else "")
    return ("• حركة الأطقم: كانت العملية ستجعل حركة طقمٍ غير منتظمة — بيعٌ "
            "وهو ليس في الخزنة، أو مرتجعٌ وهو فيها، أو وزنٌ أكبر مما بقي، أو "
            "حركةٌ بتاريخٍ يسبق توريده أو حركته السابقة:\n"
            + "\n".join(lines) + more
            + "\n  راجع تاريخ المستند أو ترتيب الحركات (بيع ثم مرتجع ثم بيع…).")


# ─────────────────────────────── التقرير (شاشة سلامة المخزون)
def report(conn):
    """الوضع الآن: الحسابان مقابل الواقع، والسلاسل المكسورة القائمة."""
    w = worked(conn)
    it = italian(conn)
    legacy = _legacy(conn)
    rows = []
    if legacy:
        q = ",".join("?" * len(legacy))
        rows = [dict(r) for r in conn.execute(
            "SELECT i.id, i.invoice_no, i.invoice_date, i.kind,"
            " COALESCE(e.name,'—') party FROM invoices i"
            " LEFT JOIN entities e ON e.id=i.customer_id"
            f" WHERE i.id IN ({q}) AND i.is_deleted=0"
            " ORDER BY i.invoice_date, i.id", sorted(legacy))]
    try:
        from models import inventory as _inv
        batches = _inv.batch_mismatches(conn)
        dups = _inv.duplicate_numbers(conn)
        from models import doc_check as _dc
        docs = _dc.mismatches(conn)
        fix_at = _get(conn, "bulk_fix_at")
        suspect = (_inv.bulk_edited_before_fix(conn, fix_at)
                   if fix_at else [])
    except Exception:
        batches, dups, suspect, docs = [], [], [], []
    from models import wo_moves as _wmn
    if _wmn.numeric():
        # 5.12.100: الخزنة بالأرقام — لا مطابقة بالأطقم ولا «حركة غير منتظمة»
        w, rows = None, []
    return {"worked": w, "italian": it, "broken": rows,
            "batches": batches, "duplicates": dups,
            "bulk_suspect": suspect, "docs": docs,
            "ready": _get(conn, "ready") == "1"}
