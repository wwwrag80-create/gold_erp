# -*- coding: utf-8 -*-
"""مطابقة المستند بقيده (5.12.64) — ما يُطبع = ما في الحسابات.

كما في دفعات التوريد (5.12.63): كل مستندٍ له **ورقة** (القالب يُطبع من
جداوله) و**قيد** (الحسابات تُقرأ منه). إن افترقا رأى العميل في ورقته رقماً
وفي كشفه آخر، أو دخل الصندوقَ وزنٌ غير الذي في السند. هنا تُفحص:

فاتورة البيع والمرتجع
  · إجمالي الفاتورة = مجموع بنودها (الوزن والأجور)
  · سطر الطرف في القيد = إجمالي الفاتورة (ذهباً ونقداً) ناقص خصمها
  · كل مخزن (الذهب المشغول · ايطالي/نواعم · الكسر …) يخرج منه — أو يعود
    إليه — وزن بنوده هو بالضبط
  · صندوق الكسر بالعيار (`scrap_moves`) = وزن ما خرج منه أو عاد إليه

سند القبض والصرف
  · رأس السند = مجموع أسطره (الوزن الفعلي والنقد)
  · صندوق الكسر في القيد = مكافئ أسطر الذهب
  · صندوق كل عيار (`scrap_moves`) = وزن أسطر عياره الفعلي
  · الصندوق النقدي في القيد = أسطر النقد

التسكير (5.12.65)
  · المكافئ = الوزن المُدخل × عياره ÷ 18، والمبلغ = الوزن × السعر
  · الطرف في القيد = ما يوجبه النوع (ذهب · نقد · بسعر · مشتريات · مبيعات)
    ومركز التسكير (6100) عكسه، ولا حساب ثالث

القيد اليومي بعيارٍ على صندوق الكسر (5.12.65)
  · صافي الصندوق في القيد = حركة صندوق عياره (`scrap_moves`)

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
        # 5.12.66: خصم الفاتورة (نقداً · وزناً) يُنقص ما على الطرف
        _dc = float(inv["disc_cash"] or 0) if "disc_cash" in keys else 0.0
        _dg = float(inv["disc_gold"] or 0) if "disc_gold" in keys else 0.0
        want_g = 0.0 if riyal else float(inv["total_weight"] or 0) - _dg
        want_c = 0.0 if internal else float(inv["grand_total"] or 0) - _dc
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
    from models.accounts import acc_id
    # 5.12.81: ذهب السند في حسابه المختار — صندوق الكسر افتراضاً
    from models.vouchers import voucher_gold_account
    box, on_scrap = voucher_gold_account(conn, v)
    if int(v["target_account_id"] or 0) != int(box):
        g, _c = _net(conn, e["id"], box)
        if abs(g - sg * eq) > TOL_W:
            out.append(f"{'صندوق الكسر' if on_scrap else 'حساب الذهب'} في"
                       f" القيد {_f(abs(g))} ومكافئ أسطر الذهب {_f(eq)}")
    # صندوق كل عيار: الوزن الفعلي — وسندٌ على حسابٍ آخر لا يمسّ الصناديق
    want = {}
    for x in ls:
        if x["k"] == "gold" and on_scrap:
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
#  التسكير (5.12.65)
# ══════════════════════════════════════════════════════════════════

def fixing_expected(kind, weight, amount, wages):
    """(ذهب، نقد) المتوقَّعان على حساب الطرف — المدين موجب، ومركز
    التسكير (6100) عكسهما تماماً.

    gold: يُخفَّض ذهب الطرف · cash: يُحمَّل بالمبلغ · both: الاثنان ·
    buy (نشتري منه ذهباً): يُدان بالذهب ويُدان له بالقيمة والأجور ·
    sell (نبيعه ذهباً): العكس."""
    w, a, g = float(weight or 0), float(amount or 0), float(wages or 0)
    return {"gold": (-w, 0.0), "cash": (0.0, a), "both": (-w, a),
            "buy": (w, -(a + g)), "sell": (-w, a + g)}.get(kind, (0.0, 0.0))


def fixing_problems(conn, op_id):
    """مشكلات عملية تسكير مع قيدها — [] إن طابقت.

    · وزن المكافئ = الوزن المُدخل × عياره ÷ 18
    · المبلغ = الوزن × السعر، والأجور = الوزن × أجر الجرام
    · الطرف في القيد = ما يوجبه نوع العملية، ومركز التسكير عكسه
    · ولا حساب ثالث في القيد"""
    f = conn.execute("SELECT * FROM fixing_ops WHERE id=? AND is_deleted=0",
                     (op_id,)).fetchone()
    if not f:
        return []
    no = f["op_no"] or f"#{op_id}"
    e = conn.execute("SELECT id FROM journal_entries WHERE id=? AND"
                     " is_deleted=0", (f["entry_id"],)).fetchone() \
        if f["entry_id"] else None
    if not e:
        return [f"التسكير {no} بلا قيدٍ قائم"]
    from models import fixing as _fx
    keys = f.keys()
    kind = _fx.kind_of(f)
    k = int(f["karat"] or 18) if "karat" in keys and f["karat"] else 18
    ow = f["orig_weight"] if "orig_weight" in keys else None
    w = float(f["weight"] or 0)
    wages = float(f["wages"] or 0) if "wages" in keys else 0.0
    out = []
    if ow is not None and abs(round(float(ow) * k / 18.0, 3) - w) > TOL_W:
        out.append(f"المكافئ {_f(w)} ولا يساوي {_f(ow)} جم عيار {k}")
    exact = float(ow) * k / 18.0 if ow is not None else w
    price = float(f["price"] or 0)
    # الوزن المُدخل محفوظٌ بثلاث منازل: فرق تقريبه × السعر مسموح
    if price and abs(round(exact * price, 2) - float(f["amount"] or 0)) \
            > TOL_C + price * 0.0006 * k / 18.0:
        out.append(f"المبلغ {_f(f['amount'])} ولا يساوي الوزن × السعر")
    if kind not in _fx.TRADE_KINDS:
        wages = 0.0
    want_g, want_c = fixing_expected(kind, w, f["amount"], wages)
    ent = conn.execute("SELECT account_id FROM entities WHERE id=?",
                       (f["customer_id"],)).fetchone()
    party = int(ent["account_id"]) if ent and ent["account_id"] else None
    from models.accounts import acc_id
    try:
        bridge = int(acc_id(conn, "6100"))
    except Exception:
        bridge = None
    nets = {}
    for r in conn.execute(
            "SELECT account_id a, SUM(gold_debit-gold_credit) g,"
            " SUM(cash_debit-cash_credit) c FROM journal_lines"
            " WHERE entry_id=? GROUP BY account_id", (e["id"],)):
        nets[int(r["a"])] = (round(float(r["g"] or 0), 3),
                             round(float(r["c"] or 0), 2))
    pg, pc = nets.pop(party, (0.0, 0.0)) if party else (0.0, 0.0)
    bg, bc = nets.pop(bridge, (0.0, 0.0)) if bridge else (0.0, 0.0)
    if abs(pg - want_g) > TOL_W:
        out.append(f"ذهب الطرف في القيد {_f(pg)} والعملية {_f(want_g)}")
    if abs(pc - want_c) > TOL_C:
        out.append(f"نقد الطرف في القيد {_f(pc)} والعملية {_f(want_c)}")
    if abs(bg + want_g) > TOL_W or abs(bc + want_c) > TOL_C:
        out.append(f"مركز التسكير في القيد {_f(bg)} جم و{_f(bc)} ريال"
                   " ولا يقابل الطرف")
    extra = [a for a, (g, c) in nets.items()
             if abs(g) > TOL_W or abs(c) > TOL_C]
    if extra:
        nm = conn.execute("SELECT name FROM accounts WHERE id=?",
                          (extra[0],)).fetchone()
        out.append(f"حسابٌ غريب في قيد التسكير: «{nm['name'] if nm else extra[0]}»")
    return out


# ══════════════════════════════════════════════════════════════════
#  القيد اليومي (5.12.65)
# ══════════════════════════════════════════════════════════════════

MANUAL_SOURCES = (None, "", "manual")


def manual_problems(conn, entry_id):
    """قيدٌ يدوي بعيارٍ يمسّ صندوق الكسر: صافي الصندوق = حركته بعياره.

    (القيد اليدوي بلا عيار — قبل 5.12.59 — يُنسب للعيار 18 كما كان، فلا
    يُعدّ خللاً.)"""
    e = conn.execute("SELECT id, source_table, is_deleted FROM"
                     " journal_entries WHERE id=?", (entry_id,)).fetchone()
    if not e or e["is_deleted"] or e["source_table"] not in MANUAL_SOURCES:
        return []
    from models import journal as _jr
    if not _jr.entry_karat(conn, entry_id):
        return []
    return _scrap_problems(conn, _jr.SCRAP_REF, entry_id, entry_id)


# ══════════════════════════════════════════════════════════════════
#  الجميع — للمراقب الدوري وشاشة «سلامة البيانات»
# ══════════════════════════════════════════════════════════════════

def all_fixing_ids(conn):
    try:
        return [r[0] for r in conn.execute(
            "SELECT id FROM fixing_ops WHERE is_deleted=0 ORDER BY id")]
    except Exception:
        return []


def manual_scrap_ids(conn):
    """القيود اليدوية بعيارٍ على صندوق الكسر — وحدها ما يُفحص من القيود."""
    try:
        from models.accounts import SCRAP_BOX
        return [r[0] for r in conn.execute(
            "SELECT DISTINCT e.id FROM journal_entries e"
            " JOIN entry_karats k ON k.entry_id=e.id"
            " JOIN journal_lines l ON l.entry_id=e.id"
            " JOIN accounts a ON a.id=l.account_id AND a.code=?"
            " WHERE e.is_deleted=0 AND COALESCE(e.source_table,'')"
            " IN ('','manual') ORDER BY e.id", (SCRAP_BOX,))]
    except Exception:
        return []


KEY = {"invoices": "inv", "vouchers": "vch", "fixing_ops": "fx",
       "journal_entries": "mj"}


def key_of(m):
    """مفتاح المستند في خطّ أساس الحارس: «inv:12» · «vch:3» · «fx:7» · «mj:40»."""
    return f"{KEY.get(m['table'], m['table'])}:{m['id']}"


def mismatches(conn, invoice_ids=None, voucher_ids=None, limit=200,
               fixing_ids=None, manual_ids=None):
    """[{kind, id, doc, date, problems}] — المستندات التي يخالف قيدُها
    ورقتها. بلا معرّفات: كلها (حتى `limit`). ومع معرّفاتٍ لنوعٍ واحد على
    الأقل: تلك وحدها (وما لم يُمرَّر من الأنواع الأخرى لا يُفحص)."""
    out = []
    if any(x is not None for x in (invoice_ids, voucher_ids, fixing_ids,
                                   manual_ids)):
        invoice_ids = invoice_ids if invoice_ids is not None else []
        voucher_ids = voucher_ids if voucher_ids is not None else []
        fixing_ids = fixing_ids if fixing_ids is not None else []
        manual_ids = manual_ids if manual_ids is not None else []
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
    if fixing_ids is None:
        fixing_ids = all_fixing_ids(conn)
    for i in fixing_ids:
        p = fixing_problems(conn, i)
        if p:
            r = conn.execute("SELECT op_no, op_date FROM fixing_ops"
                             " WHERE id=?", (i,)).fetchone()
            out.append({"kind": "تسكير", "table": "fixing_ops", "id": int(i),
                        "doc": r["op_no"] or f"#{i}", "date": r["op_date"],
                        "problems": p})
            if len(out) >= limit:
                return out
    if manual_ids is None:
        manual_ids = manual_scrap_ids(conn)
    for i in manual_ids:
        p = manual_problems(conn, i)
        if p:
            r = conn.execute("SELECT doc_no, entry_date FROM journal_entries"
                             " WHERE id=?", (i,)).fetchone()
            out.append({"kind": "قيد يومية", "table": "journal_entries",
                        "id": int(i), "doc": r["doc_no"] or f"#{i}",
                        "date": r["entry_date"], "problems": p})
            if len(out) >= limit:
                return out
    return out
