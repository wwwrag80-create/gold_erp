# -*- coding: utf-8 -*-
"""مطابقة المستند بقيده (5.12.64) — ما يُطبع = ما في الحسابات.

كما في دفعات التوريد (5.12.63): كل مستندٍ له **ورقة** (القالب يُطبع من
جداوله) و**قيد** (الحسابات تُقرأ منه). إن افترقا رأى العميل في ورقته رقماً
وفي كشفه آخر، أو دخل الصندوقَ وزنٌ غير الذي في السند. هنا تُفحص:

فاتورة البيع والمرتجع
  · إجمالي الفاتورة = مجموع بنودها (الوزن والأجور)
  · سطر الطرف في القيد = إجمالي الفاتورة (ذهباً ونقداً)
  · كل مخزن (الذهب المشغول · ايطالي/نواعم · الكسر …) يخرج منه — أو يعود
    إليه — وزن بنوده هو بالضبط
  · صندوق الكسر بالعيار (`scrap_moves`) = وزن ما خرج منه أو عاد إليه

سند القبض والصرف
  · رأس السند = مجموع أسطره (الوزن الفعلي والنقد)
  · صندوق الكسر في القيد = مكافئ أسطر الذهب
  · صندوق كل عيار (`scrap_moves`) = وزن أسطر عياره الفعلي
  · الصندوق النقدي في القيد = أسطر النقد

كلٌّ يعيد قائمة مشكلاتٍ نصّية — فارغةٌ إن طابق المستند قيده.
"""
TOL_W = 0.011
TOL_C = 0.011


def _net(conn, entry_id, account_id):
    """(صافي الذهب، صافي النقد) على حسابٍ في قيد — المدين موجب."""
    r = conn.execute(
        "SELECT COALESCE(SUM(gold_debit-gold_credit),0) g,"
        " COALESCE(SUM(cash_debit-cash_credit),0) c FROM journal_lines"
        " WHERE entry_id=? AND account_id=?", (entry_id, account_id)).fetchone()
    return round(float(r["g"] or 0), 3), round(float(r["c"] or 0), 2)


def _f(v):
    return f"{float(v or 0):,.2f}"


# ══════════════════════════════════════════════════════════════════
#  الفواتير
# ══════════════════════════════════════════════════════════════════

def invoice_problems(conn, invoice_id):
    """مشكلات فاتورة بيعٍ أو مرتجع مع قيدها — [] إن طابقت."""
    inv = conn.execute("SELECT * FROM invoices WHERE id=? AND is_deleted=0",
                       (invoice_id,)).fetchone()
    if not inv or inv["kind"] not in ("sale", "sale_return"):
        return []
    # الفاتورة الضريبية «بلا أطقم» أسطرها في `tax_free_lines` لا في البنود —
    # لها قالبها ومطابقتها في `tax_free`
    if "free_lines" in inv.keys() and inv["free_lines"]:
        return []
    try:
        if conn.execute("SELECT 1 FROM tax_free_lines WHERE invoice_id=?"
                        " LIMIT 1", (invoice_id,)).fetchone():
            return []
    except Exception:
        pass
    e = conn.execute("SELECT id FROM journal_entries WHERE id=? AND"
                     " is_deleted=0", (inv["entry_id"],)).fetchone() \
        if inv["entry_id"] else None
    out = []
    if not e:
        return [f"الفاتورة {inv['invoice_no']} بلا قيدٍ قائم"]
    it = conn.execute(
        "SELECT COALESCE(SUM(registered_weight),0) w,"
        " COALESCE(SUM(wages),0) g FROM invoice_items WHERE invoice_id=?",
        (invoice_id,)).fetchone()
    tw, tg = round(float(it["w"] or 0), 3), round(float(it["g"] or 0), 2)
    if abs(tw - float(inv["total_weight"] or 0)) > TOL_W:
        out.append(f"وزن الفاتورة {_f(inv['total_weight'])} ومجموع بنودها "
                   f"{_f(tw)}")
    if abs(tg - float(inv["total_wages"] or 0)) > TOL_C:
        out.append(f"أجور الفاتورة {_f(inv['total_wages'])} ومجموع بنودها "
                   f"{_f(tg)}")
    sale = inv["kind"] == "sale"
    # سطر الطرف: الوزن والإجمالي (الفاتورة بالريال: لا ذهب على العميل)
    ent = conn.execute("SELECT account_id, entity_type FROM entities"
                       " WHERE id=?", (inv["customer_id"],)).fetchone()
    keys = inv.keys()
    riyal = False
    try:
        from models import tax_invoices as _tx
        riyal = bool("pricing" in keys and inv["pricing"] in _tx.RIYAL)
    except Exception:
        riyal = False
    internal = bool(ent and ent["entity_type"] == "internal")
    if ent:
        g, c = _net(conn, e["id"], ent["account_id"])
        want_g = 0.0 if riyal else float(inv["total_weight"] or 0)
        want_c = 0.0 if internal else float(inv["grand_total"] or 0)
        sg = 1 if sale else -1
        if abs(g - sg * want_g) > TOL_W:
            out.append(f"ذهب الطرف في القيد {_f(abs(g))} والفاتورة "
                       f"{_f(want_g)}")
        if abs(c - sg * want_c) > TOL_C:
            out.append(f"نقد الطرف في القيد {_f(abs(c))} والفاتورة "
                       f"{_f(want_c)}")
    # المخازن: كل حسابٍ يخرج منه وزن بنوده هو
    src = inv["source_account_id"]
    if not src:
        from models.accounts import acc_id
        try:
            from models.invoices import DEFAULT_SOURCE
            src = acc_id(conn, DEFAULT_SOURCE)
        except Exception:
            src = None
    want = {}
    for r in conn.execute(
            "SELECT COALESCE(it.stock_account_id, ?) a,"
            " SUM(it.registered_weight) w FROM invoice_items it"
            " JOIN work_orders wo ON wo.id=it.work_order_id"
            " WHERE it.invoice_id=? AND COALESCE(wo.is_service,0)=0"
            " GROUP BY 1", (src, invoice_id)):
        if r["a"] is not None:
            want[int(r["a"])] = round(float(r["w"] or 0), 3)
    sg = -1 if sale else 1               # البيع يُخرج (دائن) والمرتجع يُعيد
    for a, w in want.items():
        if ent and int(a) == int(ent["account_id"]):
            continue
        g, _c = _net(conn, e["id"], a)
        if abs(g - sg * w) > TOL_W:
            nm = conn.execute("SELECT name FROM accounts WHERE id=?",
                              (a,)).fetchone()
            out.append(f"«{nm['name'] if nm else a}» في القيد {_f(abs(g))}"
                       f" وبنود الفاتورة منه {_f(w)}")
    out += _scrap_problems(conn, "invoices", invoice_id, e["id"])
    return out


def _scrap_problems(conn, ref_table, ref_id, entry_id):
    """صندوق الكسر في القيد (مكافئ 18) = حركته بالعيار (الوزن الفعلي)."""
    from models.accounts import SCRAP_BOX, acc_id
    try:
        box = acc_id(conn, SCRAP_BOX)
    except Exception:
        return []
    g, _c = _net(conn, entry_id, box)
    eq = 0.0
    for r in conn.execute(
            "SELECT karat, SUM(actual_delta) a FROM scrap_moves WHERE"
            " ref_table=? AND ref_id=? AND COALESCE(is_deleted,0)=0"
            " GROUP BY karat", (ref_table, ref_id)):
        eq += float(r["a"] or 0) * int(r["karat"]) / 18.0
    if abs(round(eq, 3) - g) > TOL_W:
        return [f"صندوق الكسر في القيد {_f(g)} وحركته بالعيار "
                f"{_f(eq)} (مكافئ)"]
    return []


# ══════════════════════════════════════════════════════════════════
#  السندات
# ══════════════════════════════════════════════════════════════════

def voucher_problems(conn, voucher_id):
    """مشكلات سند قبضٍ أو صرف مع قيده — [] إن طابق."""
    v = conn.execute("SELECT * FROM vouchers WHERE id=? AND is_deleted=0",
                     (voucher_id,)).fetchone()
    if not v or not v["entry_id"]:
        return []
    e = conn.execute("SELECT id FROM journal_entries WHERE id=? AND"
                     " is_deleted=0", (v["entry_id"],)).fetchone()
    if not e:
        return [f"السند {v['voucher_no']} بلا قيدٍ قائم"]
    out = []
    ls = conn.execute(
        "SELECT line_kind k, COALESCE(gold_weight,0) w, COALESCE(gold_karat,18)"
        " kt, COALESCE(gold_equiv18,0) q, COALESCE(cash_amount,0) c"
        " FROM voucher_lines WHERE voucher_id=?", (voucher_id,)).fetchall()
    if not ls:
        return out
    gw = round(sum(float(x["w"]) for x in ls if x["k"] == "gold"), 2)
    ca = round(sum(float(x["c"]) for x in ls if x["k"] == "cash"), 2)
    eq = round(sum(float(x["q"]) for x in ls if x["k"] == "gold"), 3)
    if abs(gw - float(v["gold_weight"] or 0)) > TOL_W:
        out.append(f"وزن السند {_f(v['gold_weight'])} ومجموع أسطره {_f(gw)}")
    if abs(ca - float(v["cash_amount"] or 0)) > TOL_C:
        out.append(f"نقد السند {_f(v['cash_amount'])} ومجموع أسطره {_f(ca)}")
    receipt = v["kind"] == "receipt"
    sg = 1 if receipt else -1
    from models.accounts import SCRAP_BOX, acc_id
    box = acc_id(conn, SCRAP_BOX)
    if int(v["target_account_id"] or 0) != int(box):
        g, _c = _net(conn, e["id"], box)
        if abs(g - sg * eq) > TOL_W:
            out.append(f"صندوق الكسر في القيد {_f(abs(g))} ومكافئ أسطر الذهب"
                       f" {_f(eq)}")
    # صندوق كل عيار: الوزن الفعلي
    want = {}
    for x in ls:
        if x["k"] == "gold":
            k = int(x["kt"])
            want[k] = round(want.get(k, 0.0) + float(x["w"]), 3)
    have = {int(r["karat"]): round(float(r["a"] or 0), 3) for r in
            conn.execute("SELECT karat, SUM(actual_delta) a FROM scrap_moves"
                         " WHERE ref_table='vouchers' AND ref_id=? AND"
                         " COALESCE(is_deleted,0)=0 GROUP BY karat",
                         (voucher_id,))}
    for k in set(want) | set(have):
        if abs(have.get(k, 0.0) - sg * want.get(k, 0.0)) > TOL_W:
            out.append(f"صندوق عيار {k}: حركته {_f(abs(have.get(k, 0)))}"
                       f" وأسطر السند {_f(want.get(k, 0))}")
    code = v["cash_account_code"] or "1400"
    try:
        cb = acc_id(conn, code)
    except Exception:
        cb = None
    if cb and int(v["target_account_id"] or 0) != int(cb):
        _g, c = _net(conn, e["id"], cb)
        if abs(c - sg * ca) > TOL_C:
            out.append(f"الصندوق النقدي في القيد {_f(abs(c))} وأسطر النقد"
                       f" {_f(ca)}")
    return out


# ══════════════════════════════════════════════════════════════════
#  الجميع — للمراقب الدوري وشاشة «سلامة البيانات»
# ══════════════════════════════════════════════════════════════════

def mismatches(conn, invoice_ids=None, voucher_ids=None, limit=200):
    """[{kind, id, doc, date, problems}] — المستندات التي يخالف قيدُها
    ورقتها. بلا معرّفات: كلها (حتى `limit`)."""
    out = []
    if invoice_ids is None:
        inv_rows = conn.execute(
            "SELECT id FROM invoices WHERE is_deleted=0 AND kind IN"
            " ('sale','sale_return') ORDER BY id").fetchall()
        invoice_ids = [r[0] for r in inv_rows]
    for i in invoice_ids:
        p = invoice_problems(conn, i)
        if p:
            r = conn.execute("SELECT invoice_no, invoice_date, kind FROM"
                             " invoices WHERE id=?", (i,)).fetchone()
            out.append({"kind": "بيع" if r["kind"] == "sale" else "مرتجع",
                        "table": "invoices", "id": int(i),
                        "doc": r["invoice_no"] or f"#{i}",
                        "date": r["invoice_date"], "problems": p})
            if len(out) >= limit:
                return out
    if voucher_ids is None:
        voucher_ids = [r[0] for r in conn.execute(
            "SELECT id FROM vouchers WHERE is_deleted=0 ORDER BY id")]
    for i in voucher_ids:
        p = voucher_problems(conn, i)
        if p:
            r = conn.execute("SELECT voucher_no, voucher_date, kind FROM"
                             " vouchers WHERE id=?", (i,)).fetchone()
            out.append({"kind": "قبض" if r["kind"] == "receipt" else "صرف",
                        "table": "vouchers", "id": int(i),
                        "doc": r["voucher_no"] or f"#{i}",
                        "date": r["voucher_date"], "problems": p})
            if len(out) >= limit:
                return out
    return out
