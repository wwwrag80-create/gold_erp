# -*- coding: utf-8 -*-
"""إدارة وتعديل وتحويل العمليات (Invoices & Vouchers Management).

تصحيح أخطاء الإدخال **مع الحفاظ على سلامة الدفاتر**: لا يُعدَّل أي قيد
سابق في مكانه، بل تُعكس العملية القديمة بقيد صريح ثم تُنشأ الجديدة —
فيبقى الأثر التاريخي كاملاً وقابلاً للتدقيق، وتنعكس النتيجة فوراً في
كشوفات الحساب ولوحات حركة الأطقم.

كل دالة هنا تُستدعى داخل `with db() as conn` فتُغلَّف بمعاملة ذرّية
(BEGIN IMMEDIATE … COMMIT/ROLLBACK) — فإن فشلت أي خطوة تراجعت العملية
بكاملها ولم تُحفظ نصفها.
"""
import contextlib
import re

from models import inventory, invoices, vouchers
from services.audit import log_action


# ══════════════════════════════════════════════════════════════════
# أدوات مشتركة
# ══════════════════════════════════════════════════════════════════

def _invoice_cart(conn, invoice_id):
    """يعيد بنود الفاتورة بصيغة سلة قابلة لإعادة الترحيل."""
    rows = conn.execute(
        "SELECT it.work_order_id, it.registered_weight, it.wage_per_gram,"
        " COALESCE(it.karat,0) karat, it.wages,"
        " COALESCE(it.line_note,'') line_note,"
        " COALESCE(it.diamond,0) diamond,"
        " it.part_gold, it.part_small, it.part_big, it.part_after,"
        " COALESCE(w.is_service,0) is_service"
        " FROM invoice_items it JOIN work_orders w ON w.id=it.work_order_id"
        " WHERE it.invoice_id=? ORDER BY it.id",
        (invoice_id,)).fetchall()
    return [{"wage_only": True, "amount": r["wages"],
             "note": r["line_note"], "work_order_id": r["work_order_id"]}
            if r["is_service"] else
            {"work_order_id": r["work_order_id"],
             "weight": r["registered_weight"],
             "karat": r["karat"],
             "diamond": r["diamond"],
             # 5.12.116: مكوّنات السطر كما كُتبت فيه — تنتقل معه
             "parts": (None if r["part_gold"] is None else
                       {k: r["part_" + k] for k in invoices.PART_KEYS}),
             "wage_override": r["wage_per_gram"]} for r in rows]


def _cart_now(conn, invoice_id):
    """بنود الفاتورة لعمليةٍ **جديدة** (إعادة بيع مرتجع · عكس نوع): الطقم
    الذي صُحِّح وزنه بعدها يُؤخذ بوزنه اليوم (5.12.115) — وإلا خرج من
    الخزنة بوزنٍ ليس فيها فرُفضت العملية."""
    from models import wo_moves
    cart = _invoice_cart(conn, invoice_id)
    for c in cart:
        if not c.get("wage_only") and wo_moves.whole_piece(
                conn, c["work_order_id"], invoice_id):
            c["weight"] = c["parts"] = None
    return cart


def _invoice_source(conn, inv):
    """حساب مصدر الذهب وعياره — ليُعاد ترحيل الفاتورة من حيث خرجت.

    إعادةُ الترحيل من الحساب الافتراضي كانت ستُخرج الذهب من الذهب
    المشغول وقد خرج أصلاً من صندوق الكسر، فيختلّ المخزنان معاً بلا
    أن يظهر شيء في الميزان.
    """
    try:
        return {"source_account_id": inv["source_account_id"],
                "scrap_karat": inv["scrap_karat"] or 0}
    except (KeyError, IndexError):
        return {"source_account_id": None, "scrap_karat": 0}


def _entity_name(conn, entity_id):
    r = conn.execute("SELECT name FROM entities WHERE id=?",
                     (entity_id,)).fetchone()
    return r["name"] if r else f"#{entity_id}"


@contextlib.contextmanager
def _one_move(conn, wo_ids, username):
    """مستند العكس والمستند الجديد **حركةٌ واحدة** للطقم (5.2.4): يُرحَّلان
    معاً بلا فحص سلسلةٍ بينهما، ثم تُفحص السلسلة كاملةً في آخرهما — فإن
    صار فيها ما لم يكن (طقمٌ يخرج مرتين) رُفضت العملية كلها بأسماء
    الأطقم ولم يُحفظ منها شيء. ثم تُضبط حالة كل طقمٍ من سلسلته."""
    from models import wo_moves
    ids = sorted({int(i) for i in wo_ids if i})
    before = {w: wo_moves.bad_ids(conn, [w]) for w in ids}
    with invoices.chain_checked_at_end(ids):
        yield
    broken = [w for w in ids if wo_moves.bad_ids(conn, [w]) - before[w]]
    if broken:
        # أسماء الأطقم للرسالة — بما فيه المحذوف من القوائم (طقمٌ حُذف من
        # الدليل يبقى سطراً في فواتيره، 5.1.8)
        names = [r[0] for r in conn.execute(
            "SELECT work_order_no FROM work_orders WHERE id IN"
            f" ({','.join('?' * len(broken))})", broken)]
        # 5.12.133: وبأي مستندٍ — كي يُعرف ما يُحذف أو يُصحَّح أولاً
        why = wo_moves.broken_by(conn, broken, set().union(
            *(before[w] for w in broken)))
        raise ValueError(
            "العملية تجعل حركة هذه الأطقم غير منتظمة (تخرج مرتين أو تعود"
            " مرتين): " + "، ".join(names)
            + ("\nلأن لها حركةً أخرى قائمة لا تصحّ معها:\n" + "\n".join(
                f"   - {t}" for _i, t in why[:8])
               + "\nاحذف تلك الحركة أولاً." if why else "")
            + "\nلم يُحفظ شيء.")
    wo_moves.resync(conn, ids, username)


def _reverse_doc(conn, inv, username, note):
    """5.2.4: لا حذف — الفاتورة تبقى برقمها ويُعكس أثرها بفاتورةٍ مقابلة
    جديدة (بيع ⇄ مرتجع) بتاريخها نفسه، فيصفو أثرها في يومها ولا تتغيّر
    أرصدة ما قبله ولا ما بعده. يعيد رقم مستند العكس."""
    from models import reversal
    if not inv["entry_id"]:
        raise ValueError(f"الفاتورة {inv['invoice_no']} بلا قيد — لا تُعكس")
    reversal.reverse(conn, inv["entry_id"], username,
                     day=inv["invoice_date"])
    r = reversal.reversal_of(conn, inv["entry_id"])
    log_action(conn, username, "void", "journal_entries", inv["entry_id"],
               note + (f" | العكس {r['rev_no']}" if r else ""))
    return r["rev_no"] if r else ""


def _replaced(conn, inv, res):
    """الجديدة تجلس في السلسلة مكان القديمة — إن بقيت بتاريخها."""
    d = conn.execute("SELECT invoice_date d FROM invoices WHERE id=?",
                     (res["id"],)).fetchone()
    if d and d["d"] == inv["invoice_date"]:
        from models import reversal
        reversal.set_replacement(conn, inv["entry_id"], res["id"])


def _void(conn, entry_id, username, note):
    """يعكس قيداً سابقاً بقيد مضاد صريح (بلا حذف مادي)."""
    from services.audit import reverse_entry
    if entry_id:
        reverse_entry(conn, entry_id, username)
    log_action(conn, username, "void", "journal_entries", entry_id, note)


# ══════════════════════════════════════════════════════════════════
# 1) تحويل فاتورة من جهة إلى أخرى
# ══════════════════════════════════════════════════════════════════

def transfer_invoice(conn, invoice_id, new_entity_id, username, notes=""):
    """يحوّل فاتورة من العميل (أ) إلى العميل (ب) كعملية مركّبة:

    1. **قيد عكسي** للعميل (أ): يُخصم من ذمته ويظهر في كشف الذهب
       المشغول كحركة عكسية.
    2. **فاتورة جديدة** للعميل (ب) بنفس البنود: تُضاف لذمته وتظهر
       كمبيعات.
    3. أرقام الباركود تُسجَّل حركتها فتبقى لوحات دوران المخزون دقيقة.
    """
    from services.fatoora import ledger as _fatoora
    _fatoora.guard_change(conn, "invoices", invoice_id, "نقل")
    from models import tax_invoices as _txg
    _txg.guard(conn, invoice_id, "نقل")
    inv = conn.execute("SELECT * FROM invoices WHERE id=? AND is_deleted=0",
                       (invoice_id,)).fetchone()
    if not inv:
        raise ValueError("الفاتورة غير موجودة أو محذوفة")
    if inv["customer_id"] == new_entity_id:
        raise ValueError("الفاتورة مسجّلة على هذه الجهة أصلاً")
    cart = _invoice_cart(conn, invoice_id)
    if not cart:
        raise ValueError("الفاتورة بلا بنود")

    old_name = _entity_name(conn, inv["customer_id"])
    new_name = _entity_name(conn, new_entity_id)
    kind = inv["kind"]

    # (1) الفاتورة تبقى برقمها على (أ) ويُعكس أثرها بمستندٍ مقابل بتاريخها
    #     (5.2.4) — والأطقم تعود بحركة العكس نفسها لا بتعديل حالتها يدوياً
    with _one_move(conn, [c.get("work_order_id") for c in cart], username):
        rev_no = _reverse_doc(
            conn, inv, username,
            f"تحويل الفاتورة {inv['invoice_no']} من {old_name} إلى {new_name}")

        # (2) إنشاء العملية نفسها على الجهة (ب)
        fn = (invoices.create_sale if kind == "sale"
              else invoices.create_sale_return)
        res = fn(conn, new_entity_id, cart, inv["invoice_date"], username,
                 bool(inv["vat_applied"]),
                 (inv["description"] or "")
                 + f" [محوَّلة من {old_name} — {inv['invoice_no']}]",
                 discount=invoices.discount_of(inv),
                 trade=invoices.trade_of(inv),
                 **_invoice_source(conn, inv))
        _replaced(conn, inv, res)

    log_action(conn, username, "transfer", "invoices", invoice_id,
               f"{inv['invoice_no']} : {old_name} → {new_name}"
               f" | العكس {rev_no} | الجديدة {res['invoice_no']}"
               + (f" | {notes}" if notes else ""))
    return {"old_no": inv["invoice_no"], "new_no": res["invoice_no"],
            "new_id": res["id"], "from": old_name, "to": new_name,
            "items": len(cart), "rev_no": rev_no}


def resale_marker(inv, party_name):
    """بيان الفاتورة المُصدَرة من مرتجع — يُكتب فيها ويُبحث به."""
    return f"مرتجع من {party_name} — فاتورة المرتجع رقم {inv['invoice_no']}"


def resell_return(conn, return_id, new_entity_id, username,
                  invoice_date=None, notes=""):
    """يُصدر **فاتورة مبيعات جديدة** بنفس بنود فاتورة مرتجع لجهةٍ أخرى.

    مثال: علي أرجع البضاعة بالمرتجع R-1، ثم بيعت نفس القطع لمحمد ⇒
    فاتورة مبيعات جديدة لمحمد بنفس أرقام الباركود وأوزانها وأجورها،
    وبيانها «مرتجع من علي — فاتورة المرتجع رقم R-1».

    **المرتجع يبقى كما هو** (علي دائنٌ بما أرجع) — فهذه عمليتان حقيقيتان
    لا تصحيح خطأ: مرتجعٌ من جهة ثم بيعٌ لجهة أخرى. والبيع الجديد يمرّ
    بكل ضوابط البيع: لا تُباع قطعة ليست في المخزون (أي بيعت بعد
    المرتجع)، ولا يُصدر المرتجع نفسه مرتين.
    """
    inv = conn.execute("SELECT * FROM invoices WHERE id=? AND is_deleted=0",
                       (return_id,)).fetchone()
    if not inv:
        raise ValueError("الفاتورة غير موجودة أو محذوفة")
    if inv["kind"] != "sale_return":
        raise ValueError("هذا الخيار لفواتير المرتجع فقط — اختر فاتورة مرتجع")
    if invoices.trade_of(inv) != invoices.SALE:
        raise ValueError("هذا الخيار لمرتجع المبيعات وحده — فاتورة المشتريات"
                         " ليست مرتجعاً يُعاد بيعه")
    if not new_entity_id:
        raise ValueError("اختر الجهة التي تُصدَر لها الفاتورة الجديدة")
    cart = _cart_now(conn, return_id)
    if not cart:
        raise ValueError("فاتورة المرتجع بلا بنود")
    old_name = _entity_name(conn, inv["customer_id"])
    new_name = _entity_name(conn, new_entity_id)
    marker = resale_marker(inv, old_name)
    dup = conn.execute(
        "SELECT invoice_no FROM invoices WHERE kind='sale' AND is_deleted=0"
        " AND description LIKE ?", (f"%{marker}%",)).fetchone()
    if dup:
        raise ValueError(f"صدرت من هذا المرتجع فاتورة مبيعات من قبل: "
                         f"{dup['invoice_no']}")
    desc = marker + (f" — {notes}" if notes else "")
    res = invoices.create_sale(
        conn, new_entity_id, cart, invoice_date or inv["invoice_date"],
        username, bool(inv["vat_applied"]), desc,
        **_invoice_source(conn, inv))
    log_action(conn, username, "resell", "invoices", return_id,
               f"{inv['invoice_no']} ({old_name}) ⇒ مبيعات "
               f"{res['invoice_no']} ({new_name})"
               + (f" | {notes}" if notes else ""))
    return {"return_no": inv["invoice_no"], "new_no": res["invoice_no"],
            "new_id": res["id"], "from": old_name, "to": new_name,
            "items": len(cart), "description": desc}


KIND_LABEL = {"sale": "مبيعات", "sale_return": "مرتجع"}
OPPOSITE = {"sale": "sale_return", "sale_return": "sale"}


def flip_marker(inv, party_name):
    """بيان الفاتورة المعاكسة — يُكتب فيها ويُبحث به (فلا تُعكس مرتين)."""
    if invoices.trade_of(inv) == invoices.PURCHASE:
        return (f"عكس {invoices.inv_label(inv)} {party_name} — رقم"
                f" {inv['invoice_no']}")
    if inv["kind"] == "sale_return":
        return resale_marker(inv, party_name)          # كما كانت (4.96)
    return f"عكس مبيعات {party_name} — فاتورة المبيعات رقم {inv['invoice_no']}"


def flip_preview(conn, invoice_id):
    """ما يُعرض قبل العكس: نوع الفاتورة وجهتها وبنودها والنوع المعاكس."""
    inv = conn.execute(
        "SELECT i.*, e.name party, (SELECT COUNT(*) FROM invoice_items it"
        " WHERE it.invoice_id=i.id) n, (SELECT COALESCE(SUM(it.registered_weight),0)"
        " FROM invoice_items it WHERE it.invoice_id=i.id) w FROM invoices i"
        " JOIN entities e ON e.id=i.customer_id WHERE i.id=? AND i.is_deleted=0",
        (invoice_id,)).fetchone()
    if inv is None:
        raise ValueError("الفاتورة غير موجودة أو محذوفة")
    if inv["kind"] not in OPPOSITE:
        raise ValueError("عكس النوع لفواتير المبيعات والمرتجع")
    _t = invoices.trade_of(inv)
    _lbl = (KIND_LABEL if _t == invoices.SALE else
            {k: invoices.kind_label(k, _t) for k in OPPOSITE})
    return {"id": inv["id"], "no": inv["invoice_no"], "date": inv["invoice_date"],
            "kind": inv["kind"], "label": _lbl[inv["kind"]],
            "to_kind": OPPOSITE[inv["kind"]], "trade": _t,
            "to_label": _lbl[OPPOSITE[inv["kind"]]],
            "party_id": inv["customer_id"], "party": inv["party"],
            "items": inv["n"], "weight": round(float(inv["w"] or 0), 3),
            "wages": round(float(inv["total_wages"] or 0), 2)}


def flip_invoice(conn, invoice_id, entity_id, username, invoice_date=None,
                 notes=""):
    """5.11.20: **عكس نوع الفاتورة** — مبيعاتٌ تصدر لها فاتورة مرتجع، ومرتجعٌ
    تصدر له فاتورة مبيعات: بالأطقم نفسها وأوزانها وأجورها، للجهة نفسها أو
    لجهةٍ أخرى. عمليةٌ حقيقية كأي فاتورة: حركة كل طقمٍ تتبعها (المرتجع يعيده
    إلى الخزنة، والمبيعات تُخرجه)، وتمرّ بكل ضوابطها (لا يُرتجع إلا ما عند
    الجهة، ولا يُباع إلا ما في الخزنة). والفاتورة الأصلية تبقى كما هي.
    ولا تُعكس الفاتورة نفسها مرتين."""
    pv = flip_preview(conn, invoice_id)
    inv = conn.execute("SELECT * FROM invoices WHERE id=?",
                       (invoice_id,)).fetchone()
    try:
        from models import tax_invoices as _txg
        _txg.guard(conn, invoice_id, "عكس النوع")
    except ValueError:
        raise ValueError("الفاتورة الضريبية تُعكس بمستندها الضريبي (إشعارٌ دائن"
                         " أو مرتجعٌ ضريبي) — لا بعكس النوع")
    if not entity_id:
        raise ValueError("اختر الجهة")
    cart = _cart_now(conn, invoice_id)
    if not cart:
        raise ValueError("الفاتورة بلا بنود")
    old_name = pv["party"]
    new_name = _entity_name(conn, entity_id)
    marker = flip_marker(inv, old_name)
    dup = conn.execute(
        "SELECT invoice_no FROM invoices WHERE kind=? AND is_deleted=0"
        " AND COALESCE(trade,'sale')=? AND description LIKE ?",
        (pv["to_kind"], pv["trade"], f"%{marker}%")).fetchone()
    if dup:
        raise ValueError(f"عُكست هذه الفاتورة من قبل: {pv['to_label']} "
                         f"{dup['invoice_no']}")
    if pv["to_kind"] == "sale_return":
        # لا يُرتجع طقمٌ إلا ممّن هو عنده الآن: آخر حركته بيعٌ لهذه الجهة
        for it in cart:
            if it.get("wage_only"):
                continue
            # 0010 و00010 (النواعم والإيطالي) رقمان تجميعيان يتكرّران لكل
            # عميل — لا «صاحب» لهما، فيُرتجعان من أي جهةٍ كأي مرتجع
            wo = conn.execute("SELECT is_bulk, work_order_no FROM work_orders"
                              " WHERE id=?", (it["work_order_id"],)).fetchone()
            if wo is None or wo["is_bulk"] or inventory.is_bulk_no(
                    wo["work_order_no"]):
                continue
            last = conn.execute(
                "SELECT i.kind, i.customer_id, e.name, w.work_order_no"
                " FROM invoice_items x JOIN invoices i ON i.id=x.invoice_id"
                " JOIN entities e ON e.id=i.customer_id JOIN work_orders w"
                " ON w.id=x.work_order_id WHERE x.work_order_id=? AND"
                " i.is_deleted=0 AND i.kind IN ('sale','sale_return')"
                " AND COALESCE(i.trade,'sale')=?"
                " ORDER BY i.invoice_date DESC, i.id DESC LIMIT 1",
                (it["work_order_id"], pv["trade"])).fetchone()
            if last is None or last["kind"] != "sale" \
                    or int(last["customer_id"]) != int(entity_id):
                where = ("في الخزنة" if last is None or last["kind"] != "sale"
                         else f"عند «{last['name']}»")
                no = last["work_order_no"] if last else it["work_order_id"]
                raise ValueError(f"الطقم {no} ليس عند «{new_name}» الآن ({where})"
                                 " — لا يُرتجع منه")
    desc = marker + (f" — {notes}" if notes else "")
    make = (invoices.create_sale if pv["to_kind"] == "sale"
            else invoices.create_sale_return)
    res = make(conn, entity_id, cart, invoice_date or inv["invoice_date"],
               username, bool(inv["vat_applied"]), desc,
               discount=invoices.discount_of(inv), trade=pv["trade"],
               **_invoice_source(conn, inv))
    log_action(conn, username, "flip", "invoices", invoice_id,
               f"{pv['label']} {inv['invoice_no']} ({old_name}) ⇒ "
               f"{pv['to_label']} {res['invoice_no']} ({new_name})"
               + (f" | {notes}" if notes else ""))
    return {"from_no": inv["invoice_no"], "new_no": res["invoice_no"],
            "new_id": res["id"], "from": old_name, "to": new_name,
            "kind": pv["to_kind"], "label": pv["to_label"],
            "items": len(cart), "description": desc}


# ── 5.11.21: عكس نوع السند: قبضٌ ← صرف، وصرفٌ ← قبض ──
V_LABEL = {"receipt": "سند قبض", "payment": "سند صرف"}
V_OPP = {"receipt": "payment", "payment": "receipt"}


def flip_voucher_marker(v, party_name):
    return f"عكس {V_LABEL[v['kind']]} {party_name} — رقم {v['voucher_no']}"


def flip_voucher_preview(conn, voucher_id):
    v = conn.execute("SELECT * FROM vouchers WHERE id=? AND is_deleted=0",
                     (voucher_id,)).fetchone()
    if v is None:
        raise ValueError("السند غير موجود أو محذوف")
    if v["kind"] not in V_OPP:
        raise ValueError("عكس النوع لسندات القبض والصرف")
    if v["customer_id"]:
        party = _entity_name(conn, v["customer_id"])
    else:
        a = conn.execute("SELECT code, name FROM accounts WHERE id=?",
                         (v["target_account_id"],)).fetchone()
        party = f"{a['code']} — {a['name']}" if a else "—"
    lines = [dict(r) for r in conn.execute(
        "SELECT * FROM voucher_lines WHERE voucher_id=? ORDER BY id",
        (voucher_id,))]
    gold = [(float(r["gold_weight"] or 0), int(r["gold_karat"] or 18))
            for r in lines if r["line_kind"] == "gold"]
    cash = round(sum(float(r["cash_amount"] or 0) for r in lines
                     if r["line_kind"] == "cash"), 2)
    return {"id": v["id"], "no": v["voucher_no"], "date": v["voucher_date"],
            "kind": v["kind"], "label": V_LABEL[v["kind"]],
            "to_kind": V_OPP[v["kind"]], "to_label": V_LABEL[V_OPP[v["kind"]]],
            "party_id": v["customer_id"], "account_id": v["target_account_id"],
            "party": party, "gold": gold, "cash": cash, "lines": lines,
            "disc_cash": float(v["disc_cash"] or 0),
            "disc_gold": float(v["disc_gold"] or 0)}


def flip_voucher(conn, voucher_id, entity_id, username, voucher_date=None,
                 notes=""):
    """5.11.21: **عكس نوع السند** — سند قبضٍ يصدر له سند صرفٍ بأسطره نفسها
    (الأعيرة والأوزان والنقد والصندوق والخصم)، وسند صرفٍ يصدر له سند قبض —
    للجهة نفسها (أو لجهةٍ أخرى إن اختيرت). عمليةٌ حقيقية: يتحرّك الصندوق
    وصندوق الكسر بعياره ورصيد الجهة كأي سند. والأصل يبقى، ولا يُعكس مرتين."""
    pv = flip_voucher_preview(conn, voucher_id)
    v = conn.execute("SELECT * FROM vouchers WHERE id=?",
                     (voucher_id,)).fetchone()
    marker = flip_voucher_marker(v, pv["party"])
    dup = conn.execute(
        "SELECT voucher_no FROM vouchers WHERE kind=? AND is_deleted=0 AND"
        " notes LIKE ?", (pv["to_kind"], f"%{marker}%")).fetchone()
    if dup:
        raise ValueError(f"عُكس هذا السند من قبل: {pv['to_label']} "
                         f"{dup['voucher_no']}")
    rows = []
    for r in pv["lines"]:
        if r["line_kind"] == "gold" and float(r["gold_weight"] or 0) > 0:
            rows.append({"kind": "gold", "weight": float(r["gold_weight"]),
                         "karat": int(r["gold_karat"] or 18),
                         "notes": r.get("line_notes") or ""})
        elif r["line_kind"] == "cash" and float(r["cash_amount"] or 0) > 0:
            rows.append({"kind": "cash", "amount": float(r["cash_amount"]),
                         "notes": r.get("line_notes") or ""})
    if not rows and not (pv["disc_cash"] or pv["disc_gold"]):
        raise ValueError("السند بلا أسطر")
    same_party = entity_id in (None, pv["party_id"])
    kw = {"entity_id": entity_id or pv["party_id"]}
    if same_party and not pv["party_id"]:
        kw = {"account_id": pv["account_id"]}
    desc = marker + (f" — {notes}" if notes else "")
    res = vouchers.create_voucher(
        conn, pv["to_kind"], voucher_date or v["voucher_date"], username,
        rows=rows, cash_account_code=v["cash_account_code"] or "1400",
        net_diff=float(v["net_diff"] or 0), disc_cash=pv["disc_cash"],
        disc_gold=pv["disc_gold"], notes=desc, expense_account_id=0, **kw)
    to_name = (_entity_name(conn, kw["entity_id"]) if kw.get("entity_id")
               else pv["party"])
    log_action(conn, username, "flip", "vouchers", voucher_id,
               f"{pv['label']} {v['voucher_no']} ({pv['party']}) ⇒ "
               f"{pv['to_label']} {res.get('voucher_no', '')} ({to_name})"
               + (f" | {notes}" if notes else ""))
    return {"from_no": v["voucher_no"], "new_no": res.get("voucher_no", ""),
            "new_id": res.get("id"), "from": pv["party"], "to": to_name,
            "label": pv["to_label"], "kind": pv["to_kind"],
            "items": len(rows)}


# ══════════════════════════════════════════════════════════════════
# 2) تعديل بنود فاتورة (إضافة/حذف أرقام باركود)
# ══════════════════════════════════════════════════════════════════

def edit_invoice_items(conn, invoice_id, new_cart, username,
                       entity_id=None, invoice_date=None, apply_vat=None,
                       notes=""):
    """يعيد ترحيل الفاتورة ببنودها الجديدة بعد عكس القديمة.

    * **حذف باركود**: تنقص المديونية وتعود حالته إلى «متاح».
    * **إضافة باركود**: تزيد المديونية وتصير حالته «مباع».

    كل ذلك داخل معاملة واحدة — فإن فشلت خطوة تراجع كل شيء.
    """
    # 5.9: رمز المدير — التعديل والحذف في البرنامج مقفلان به
    from services import desk_guard
    desk_guard.require(conn, "تعديل الفواتير")
    from services.fatoora import ledger as _fatoora
    _fatoora.guard_change(conn, "invoices", invoice_id, "تعديل بنود")
    from models import tax_invoices as _txg
    _txg.guard(conn, invoice_id, "تعديل بنود")
    inv = conn.execute("SELECT * FROM invoices WHERE id=? AND is_deleted=0",
                       (invoice_id,)).fetchone()
    if not inv:
        raise ValueError("الفاتورة غير موجودة أو محذوفة")
    if not new_cart:
        raise ValueError("لا يمكن ترك الفاتورة بلا بنود — احذفها بدل ذلك")

    old_cart = _invoice_cart(conn, invoice_id)
    old_ids = {c["work_order_id"] for c in old_cart if not c.get("wage_only")}
    new_ids = {c["work_order_id"] for c in new_cart if not c.get("wage_only")}
    removed, added = old_ids - new_ids, new_ids - old_ids
    kind = inv["kind"]

    # 5.2.4: القديمة تبقى برقمها وتُعكس بمستندٍ مقابل بتاريخها، ثم تُرحَّل
    # الجديدة ببنودها — فلا رقم يختفي من التسلسل
    with _one_move(conn, old_ids | new_ids, username):
        rev_no = _reverse_doc(conn, inv, username,
                              f"تعديل بنود الفاتورة {inv['invoice_no']}")

        fn = (invoices.create_sale if kind == "sale"
              else invoices.create_sale_return)
        res = fn(conn, entity_id or inv["customer_id"], new_cart,
                 invoice_date or inv["invoice_date"], username,
                 bool(inv["vat_applied"] if apply_vat is None else apply_vat),
                 inv["description"] or "",
                 discount=invoices.discount_of(inv),
                 trade=invoices.trade_of(inv),
                 **_invoice_source(conn, inv))
        _replaced(conn, inv, res)
    # الأطقم المزالة من الفاتورة: حالتها من سلسلة حركتها لا «قبلها» (4.75)
    # — يضبطها `_one_move` في آخره
    log_action(conn, username, "edit_items", "invoices", invoice_id,
               f"{inv['invoice_no']} → {res['invoice_no']}"
               f" | العكس {rev_no}"
               f" | حُذف {len(removed)} | أُضيف {len(added)}"
               + (f" | {notes}" if notes else ""))
    return {"old_no": inv["invoice_no"], "new_no": res["invoice_no"],
            "new_id": res["id"], "removed": len(removed), "added": len(added),
            "rev_no": rev_no}


# ══════════════════════════════════════════════════════════════════
# 2ب) دمج فواتير الجهة الواحدة في فاتورةٍ واحدة (4.95)
# ══════════════════════════════════════════════════════════════════

def merge_check(conn, invoice_ids):
    """يفحص قابلية الدمج ويعيد الفواتير مرتّبةً (الأقدم أولاً) — أو يرفع
    ValueError بالسبب. يُستدعى قبل السؤال وفي الدمج نفسه."""
    ids = sorted({int(i) for i in invoice_ids if i})
    if len(ids) < 2:
        raise ValueError("اختر فاتورتين أو أكثر للدمج")
    from models import tax_invoices as _txg
    for _i in ids:
        _txg.guard(conn, _i, "دمج")
    q = ",".join("?" * len(ids))
    invs = conn.execute(
        f"SELECT * FROM invoices WHERE id IN ({q}) AND is_deleted=0"
        " ORDER BY invoice_date, id", ids).fetchall()
    if len(invs) != len(ids):
        raise ValueError("إحدى الفواتير المختارة محذوفة أو غير موجودة")
    kinds = {i["kind"] for i in invs}
    if len(kinds) != 1 or not kinds <= {"sale", "sale_return"}:
        raise ValueError("الدمج لفواتير من نوعٍ واحد: مبيعات مع مبيعات، أو"
                         " مرتجع مع مرتجع")
    if len({invoices.trade_of(i) for i in invs}) != 1:
        raise ValueError("لا تُدمج فاتورة مبيعات مع فاتورة مشتريات")
    if len({i["customer_id"] for i in invs}) != 1:
        raise ValueError("الفواتير لجهاتٍ مختلفة — الدمج لفواتير الجهة"
                         " الواحدة")
    if len({int(i["vat_applied"] or 0) for i in invs}) != 1:
        raise ValueError("بعض الفواتير ضريبية وبعضها لا — لا تُدمج"
                         " فيتغيّر حساب الضريبة")
    if len({(i["source_account_id"] or 0, int(i["scrap_karat"] or 0))
            for i in invs}) != 1:
        raise ValueError("الفواتير من حسابات مصدرٍ مختلفة (المشغول / صندوق"
                         " الكسر) — لا تُدمج")
    from services.fatoora import ledger as _fatoora
    from models import fiscal, reversal
    for i in invs:
        _fatoora.guard_change(conn, "invoices", i["id"], "دمج")
        # فاتورةٌ عُكست أو هي عكسٌ لغيرها لا تُدمج — فيبقى العكس دالّاً
        if i["entry_id"] and (reversal.reversal_of(conn, i["entry_id"])
                              or reversal.reverses(conn, i["entry_id"])):
            raise ValueError(f"الفاتورة {i['invoice_no']} عُكست أو هي عكسٌ"
                             " لغيرها — لا تُدمج")
        fiscal.assert_open(conn, i["invoice_date"])
        dep = conn.execute(
            "SELECT note_no FROM tax_debit_notes WHERE invoice_id=?"
            " AND COALESCE(is_deleted,0)=0", (i["id"],)).fetchone()
        if dep:
            raise ValueError(f"على الفاتورة {i['invoice_no']} إشعار مدين"
                             f" ({dep['note_no']}) — لا تُدمج")
    # الطقم المفرد سطرٌ واحد في الفاتورة: بيعُ جزءين منه في فاتورتين
    # يصير سطرين له في فاتورةٍ واحدة — فيُرفض بأسمائه
    seen, dup = {}, set()
    for r in conn.execute(
            "SELECT it.invoice_id, w.work_order_no no, w.id wid"
            " FROM invoice_items it JOIN work_orders w"
            " ON w.id=it.work_order_id WHERE it.invoice_id IN"
            f" ({q}) AND COALESCE(w.is_bulk,0)=0"
            " AND COALESCE(w.is_service,0)=0", ids):
        if seen.setdefault(r["wid"], r["invoice_id"]) != r["invoice_id"]:
            dup.add(r["no"])
    if dup:
        raise ValueError("الطقم في أكثر من فاتورة من المختارة: "
                         + "، ".join(sorted(dup))
                         + "\nالطقم المفرد سطرٌ واحد في الفاتورة — فلا تُدمج"
                         " فاتورتان فيهما الطقم نفسه (بيعُ جزءين منه، أو"
                         " بيعٌ ثم مرتجعٌ ثم بيع).")
    return invs


def merge_invoices(conn, invoice_ids, username, keep_id=None, notes=""):
    """يدمج فاتورتين أو أكثر من نوعٍ واحد (مبيعات أو مرتجع) لجهةٍ واحدة في
    **فاتورةٍ واحدة** تحمل أطقمها كلها — برقم «الباقية» وتاريخها (الأقدم
    افتراضاً، أو `keep_id`).

    البنود **تنتقل** إليها كما هي (أوزانها وأجورها وعيارها وحسابها)
    وقيدها يُعاد بناؤه منها. و5.7.0: المدموجة **تُلغى** — قيدها وحركات
    كسرها — ويتحرّر رقمها فتأخذه أول فاتورةٍ جديدة من نوعها، فلا يبقى في
    الدفتر رقمٌ محذوف (كانت تبقى برقمها مع مستندٍ يعكسها). ولا يتحرّك
    المخزون ولا رصيد الرقم التجميعي: ما خرج خرج، وإنما يتوحّد مستنده.

    **حركة الطقم**: البنود تنتقل إلى تاريخ الباقية — فإن جعل ذلك سلسلة
    طقمٍ غير منتظمة (بيعٌ يسبق مرتجعاً كان قبله) رُفض الدمج كله بأسماء
    الأطقم ولم يُحفظ شيء. وتُضبط حالة كل طقمٍ من سلسلته بعده (`resync`).
    """
    from models import wo_moves
    from services import gold_math, zatca
    import config
    invs = merge_check(conn, invoice_ids)
    keep = next((i for i in invs if keep_id and i["id"] == int(keep_id)),
                invs[0])
    others = [i for i in invs if i["id"] != keep["id"]]
    ids = [i["id"] for i in invs]
    q = ",".join("?" * len(ids))
    wos = sorted({r[0] for r in conn.execute(
        f"SELECT work_order_id FROM invoice_items WHERE invoice_id IN ({q})",
        ids)})
    singles = wo_moves._singles(conn, wos)

    def _broken():
        out = set()
        for wid in singles:
            wo = wo_moves._wo(conn, wid)
            if wo_moves.violations(wo_moves.moves_of(conn, wid),
                                   wo_moves.birth(wo), wo_moves._full(wo)):
                out.add(wid)
        return out
    bad_before = _broken()

    # 5.7.0: تُنسخ بنود كل مدموجةٍ كما هي (أوزانها وأجورها وعيارها) إلى
    # الباقية التي يُعاد بناء قيدها منها، وتُلغى المدموجة ويتحرّر رقمها
    from models import numbering
    icols = [r["name"] for r in conn.execute("PRAGMA table_info(invoice_items)")
             if r["name"] not in ("id", "invoice_id")]
    rev_nos = []
    _relax = invoices.chain_checked_at_end(wos)   # يُفحص كله بعد الدمج
    _relax.__enter__()
    try:
        for o in others:
            rev_nos.append(o["invoice_no"])
            conn.execute(
                f"INSERT INTO invoice_items(invoice_id,{','.join(icols)})"
                f" SELECT ?,{','.join(icols)} FROM invoice_items"
                " WHERE invoice_id=? ORDER BY id", (keep["id"], o["id"]))
            conn.execute(
                "INSERT OR IGNORE INTO invoice_assets(invoice_id, sha)"
                " SELECT ?, sha FROM invoice_assets WHERE invoice_id=?",
                (keep["id"], o["id"]))
            # تُلغى المدموجة: قيدها وحركات كسرها (وزنها صار في قيد
            # الباقية وحركتها) — وبنودها تبقى معها للتتبع وحده
            gone = numbering.retire_name(o["invoice_no"], o["id"])
            conn.execute("UPDATE scrap_moves SET is_deleted=1 WHERE"
                         " ref_table='invoices' AND ref_id=?", (o["id"],))
            conn.execute("UPDATE invoices SET is_deleted=1, invoice_no=?"
                         " WHERE id=?", (gone, o["id"]))
            if o["entry_id"]:
                conn.execute(
                    "UPDATE journal_entries SET is_deleted=1, deleted_by=?,"
                    " deleted_at=datetime('now','localtime'), doc_no=?"
                    " WHERE id=?", (username, gone, o["entry_id"]))
                from models import integrity
                integrity.mark(conn, o["entry_id"])
            numbering.release(conn, o["invoice_no"], username)
            log_action(conn, username, "merge", "invoices", o["id"],
                       f"{o['invoice_no']} دُمجت في {keep['invoice_no']}"
                       " — أُلغيت وحُرِّر رقمها للفاتورة التالية")
    finally:
        _relax.__exit__(None, None, None)

    # إجماليات الباقية من بنودها كلها — كما يحسبها الترحيل نفسه
    from models.entities import get_entity
    internal = get_entity(conn, keep["customer_id"])["entity_type"] \
        == "internal"
    t = conn.execute(
        "SELECT COALESCE(SUM(CASE WHEN COALESCE(w.is_service,0)=0"
        " THEN it.registered_weight END),0) tw,"
        " COALESCE(SUM(it.wages),0) tg FROM invoice_items it"
        " JOIN work_orders w ON w.id=it.work_order_id"
        " WHERE it.invoice_id=?", (keep["id"],)).fetchone()
    tw = round(float(t["tw"] or 0), 3)
    tg = 0.0 if internal else round(float(t["tg"] or 0), 2)
    vat_on = bool(keep["vat_applied"]) and not internal
    vat = gold_math.wages_vat(tg) if vat_on else 0.0
    grand = round(tg + vat, 2)
    qr = keep["qr_base64"] or ""
    if vat_on and invoices.trade_of(keep) == invoices.SALE:
        ts = f"{keep['invoice_date']}T{(keep['created_at'] or '')[11:19] or '00:00:00'}"
        qr = zatca.build_tlv_base64(config.COMPANY_NAME,
                                    config.COMPANY_VAT_NUMBER, ts, grand, vat)
    nos = "، ".join(o["invoice_no"] for o in others)
    desc = ((keep["description"] or "").strip()
            + f" [دُمجت فيها: {nos}]").strip()
    conn.execute(
        "UPDATE invoices SET total_weight=?, total_wages=?, vat_amount=?,"
        " grand_total=?, qr_base64=?, description=? WHERE id=?",
        (tw, tg, vat, grand, qr, desc, keep["id"]))
    # 5.12.66: خصومات المدموجة تُجمع على الباقية — فلا يضيع خصمٌ بالدمج
    _dcs = [invoices.invoice_discount(i) for i in invs]
    _sdc = round(sum(d[0] for d in _dcs), 2)
    _sdg = round(sum(d[1] for d in _dcs), 3)
    if _sdc or _sdg:
        invoices.ensure_discount_columns(conn)
        conn.execute("UPDATE invoices SET disc_cash=?, disc_gold=? WHERE id=?",
                     (_sdc, _sdg, keep["id"]))
    _aw = invoices._rebuild_invoice_entry(conn, keep["id"])
    _src = keep["source_account_id"]
    invoices._sync_scrap_moves(
        conn, keep["id"], invoices._scrap_acc(conn, _aw, _src),
        int(keep["scrap_karat"] or 0), invoices._scrap_weight(conn, _aw),
        keep["kind"])

    # حركة الطقم: لا دمج يكسر سلسلةً كانت منتظمة
    newly = _broken() - bad_before
    if newly:
        names = [r[0] for r in conn.execute(
            "SELECT work_order_no FROM work_orders WHERE id IN"
            f" ({','.join('?' * len(newly))})", sorted(newly))]
        raise ValueError(
            "الدمج ينقل الأطقم إلى تاريخ الفاتورة "
            f"{keep['invoice_no']} ({keep['invoice_date']}) فتصير حركتها"
            " غير منتظمة: " + "، ".join(names)
            + "\nاختر فاتورةً أحدث تبقى، أو ادمج غيرها.")
    wo_moves.resync(conn, wos, username)
    n = conn.execute("SELECT COUNT(*) FROM invoice_items WHERE invoice_id=?",
                     (keep["id"],)).fetchone()[0]
    log_action(conn, username, "merge", "invoices", keep["id"],
               f"{keep['invoice_no']} ← {nos} | {n} بنداً"
               + (f" | {notes}" if notes else ""))
    return {"id": keep["id"], "invoice_no": keep["invoice_no"],
            "invoice_date": keep["invoice_date"],
            "merged": [o["invoice_no"] for o in others], "items": n,
            "freed": rev_nos, "reversals": [],
            "total_weight": tw, "total_wages": tg, "vat": vat,
            "grand_total": grand}


# ══════════════════════════════════════════════════════════════════
# 3) تحويل سند قبض/صرف من حساب إلى آخر
# ══════════════════════════════════════════════════════════════════

def transfer_voucher(conn, voucher_id, new_entity_id, username, notes=""):
    """يعكس السند على الجهة القديمة وينشئه على الجهة الجديدة بكل أسطره
    (أعيرة الذهب المتعددة والنقد معاً)."""
    v = conn.execute("SELECT * FROM vouchers WHERE id=? AND is_deleted=0",
                     (voucher_id,)).fetchone()
    if not v:
        raise ValueError("السند غير موجود أو محذوف")
    if v["customer_id"] == new_entity_id:
        raise ValueError("السند مسجّل على هذه الجهة أصلاً")

    rows = [{"kind": r["line_kind"], "weight": r["gold_weight"],
             "karat": r["gold_karat"], "amount": r["cash_amount"],
             "notes": r["line_notes"] or ""}
            for r in vouchers.voucher_lines(conn, voucher_id)]
    if not rows:
        rows = []
        if v["gold_weight"]:
            rows.append({"kind": "gold", "weight": v["gold_weight"],
                         "karat": v["gold_karat"], "notes": ""})
        if v["cash_amount"]:
            rows.append({"kind": "cash", "amount": v["cash_amount"],
                         "notes": ""})
    if not rows:
        raise ValueError("السند بلا أسطر")

    old_name = _entity_name(conn, v["customer_id"]) if v["customer_id"] else "—"
    new_name = _entity_name(conn, new_entity_id)

    # 5.2.1: لا حذف — السند القديم يبقى برقمه ويُعكس بسندٍ مقابل (قبض ⇄
    # صرف) بتاريخه، ثم يُنشأ الجديد على الجهة الأخرى
    from models import reversal
    if v["entry_id"]:
        reversal.reverse(conn, v["entry_id"], username,
                         day=v["voucher_date"])
    log_action(conn, username, "void", "journal_entries", v["entry_id"],
               f"تحويل السند {v['voucher_no']} من {old_name} إلى {new_name}")

    res = vouchers.create_voucher(
        conn, v["kind"], v["voucher_date"], username,
        entity_id=new_entity_id, rows=rows,
        cash_account_code=v["cash_account_code"] or "1400",
        net_diff=v["net_diff"] or 0, disc_cash=v["disc_cash"] or 0,
        disc_gold=v["disc_gold"] or 0,
        notes=(v["notes"] or "") + f" [محوَّل من {old_name}]")

    log_action(conn, username, "transfer", "vouchers", voucher_id,
               f"{v['voucher_no']} : {old_name} → {new_name}"
               f" | الجديد {res['voucher_no']}"
               + (f" | {notes}" if notes else ""))
    return {"old_no": v["voucher_no"], "new_no": res["voucher_no"],
            "new_id": res["id"], "from": old_name, "to": new_name,
            "lines": len(rows)}


# ══════════════════════════════════════════════════════════════════
# 4) سجل التدقيق
# ══════════════════════════════════════════════════════════════════

AUDIT_ACTIONS = {
    "transfer": "تحويل", "edit_items": "تعديل بنود", "void": "عكس قيد",
    "create": "إنشاء", "update": "تعديل", "soft_delete": "حذف",
    "edit": "تعديل شامل", "resell": "فاتورة من مرتجع",
}
# 5.12.131: ما عداها كان يظهر في الجدول بأسماء برمجية (invoices · reg=…)
_ACTIONS_AR = {
    "activate": "تفعيل", "adjust_undo": "تراجع عن تسوية",
    "auto_recover": "استرجاع تلقائي", "backup": "نسخ احتياطي",
    "delete": "حذف", "delete_doc": "حذف مستند", "edit_void": "إلغاء للتعديل",
    "flip": "عكس نوع", "flip_kind": "عكس نوع", "freeze": "تجميد",
    "login_failed": "دخول مرفوض", "login_ok": "دخول", "logout": "خروج",
    "merge": "دمج", "pair": "إقران", "purchase_pair_clean": "تصحيح قيد",
    "purge": "تنظيف", "rename": "تسمية", "restore": "استعادة",
    "restore_doc": "استعادة مستند", "resync": "إعادة مزامنة",
    "reverse": "عكس", "stock_guard_drift": "فرق مخزون", "sync": "مزامنة",
    "unlink_reversal": "فك ارتباط", "unpost": "إلغاء ترحيل",
    "web_post": "تسجيل من الرابط",
}
_TABLES_AR = {
    "invoices": "فواتير البيع والمرتجع", "vouchers": "سندات القبض والصرف",
    "work_orders": "الأطقم والتوريد", "journal_entries": "القيود",
    "manual": "القيود اليومية", "accounts": "دليل الحسابات",
    "entities": "جهات التعامل", "entity_types": "أنواع الجهات",
    "users": "المستخدمون", "app_settings": "الإعدادات",
    "settings": "الإعدادات", "database": "قاعدة البيانات",
    "system": "النظام", "fixing_ops": "التسكيرات",
    "melting_ops": "الصب والتصفية", "shrinkage_ops": "الفواقد",
    "workshop_losses": "فواقد الورشة", "stocktakes": "الجرد",
    "worker_production": "إنتاج العمال", "purchases": "المشتريات النقدية",
    "set_purchases": "المشتريات الضريبية", "tax_sales": "فواتير المندوب",
    "tax_debit_notes": "الإشعارات المدينة", "fixed_assets": "الأصول الثابتة",
    "depreciation": "الإهلاك", "employees": "الموظفون",
    "payroll_ledger": "الرواتب", "mfg_salaries": "رواتب العمال",
    "mfg_staff": "العمال", "mfg_targets": "التارجت",
    "mfg_dept_manual": "ملخص قسم التصنيع", "prepaid_items": "المقدمات",
    "opening_entry": "الأرصدة الافتتاحية", "year_close": "الإقفال السنوي",
    "year_open": "افتتاح السنة", "fiscal_year": "السنة المالية",
    "fiscal_year_start": "بداية السنة", "party_groups": "مجموعات العملاء",
    "model_orders": "طلبات الموديلات", "held_invoices": "الفواتير المعلّقة",
    "doc_reversals": "عكس المستندات", "cloud_assets": "صور الفواتير",
}
_KEYS_AR = {
    "vat=0": "بلا ضريبة", "vat=1": "بضريبة", "reg=": "الوزن ",
    "total=": "الإجمالي ", "diff=": "الفرق ", "disc=": "الخصم ",
    "vat=": "الضريبة ", "ref=": "الأصل ", "matched=": "مطابق ",
    "missing=": "ناقص ", "excess=": "زائد ", "cash=": "نقد ",
    "gold=": "ذهب ", "net_cash=": "صافي النقد ", "closing ": "إقفال ",
    "opening ": "افتتاح ", "weight adj ": "تسوية وزن ", "free ": "",
    "fiscal_lock=cleared": "رُفع قفل الفترات", "fiscal_lock=": "قفل حتى ",
    "company=": "الشركة ", "rep=": "المندوب ", "source=": "المصدر ",
    "factory_karat=": "عيار النظام ", "credit_guard=": "حارس الائتمان ",
    "system_tag=": "الوسم ", "{'invoices': ": "فواتير ",
    "'entries': ": "قيود ", "'transfer': ": "وزن منقول ", "}": "",
}
_KEYS_RE = re.compile("|".join(
    r"(?<![A-Za-z_])" + re.escape(k) + (r"(?![\d.])" if k[-1].isdigit() else "")
    for k in sorted(_KEYS_AR, key=len, reverse=True)))


def table_ar(name):
    """اسم السجل بالعربية بدل اسمه البرمجي (سجل التدقيق · سجل القيود)."""
    return _TABLES_AR.get(name, name) or "—"


def audit_text(details):
    """تفاصيل سجل التدقيق بالعربية (المحفوظ كما هو — العرض وحده)."""
    return _KEYS_RE.sub(lambda m: _KEYS_AR[m[0]], str(details or ""))


def audit_trail(conn, date_from=None, date_to=None, action=None, limit=500):
    """سجل التدقيق: من عدّل ماذا ومتى وبأي نوع تعديل."""
    q = "SELECT * FROM audit_log WHERE 1=1"
    p = []
    if date_from:
        q += " AND substr(created_at,1,10)>=?"
        p.append(date_from)
    if date_to:
        q += " AND substr(created_at,1,10)<=?"
        p.append(date_to)
    if action:
        q += " AND action=?"
        p.append(action)
    q += " ORDER BY id DESC LIMIT ?"
    p.append(limit)
    return [{"id": r["id"], "when": r["created_at"],
             "user": r["username"] or "—",
             "action": AUDIT_ACTIONS.get(
                 r["action"], _ACTIONS_AR.get(r["action"], r["action"])),
             "table": table_ar(r["table_name"]),
             "record": r["record_id"], "details": audit_text(r["details"])}
            for r in conn.execute(q, p).fetchall()]


# ══════════════════════════════════════════════════════════════════
# 5) ضوابط حالة المخزون عند تعديل بنود الفاتورة
# ══════════════════════════════════════════════════════════════════

def check_item_addable(conn, wo_no, invoice_kind, current_ids=()):
    """رقابة صارمة قبل إضافة باركود لفاتورة معدَّلة.

    * **فاتورة مبيعات**: لا يُضاف طقم غير موجود في الخزنة — لا يُباع
      ما ليس لدينا.
    * **فاتورة مرتجع**: لا يُضاف طقم موجود أصلاً في الخزنة — لا يُرجَع
      ما هو عندنا.

    تُعيد سجل الطقم عند القبول، وترفع خطأ مفصّلاً عند الرفض.
    """
    wo = inventory.get_wo_by_no(conn, str(wo_no or ""))
    if not wo:
        raise ValueError(f"لا يوجد طقم بالباركود {wo_no}")
    if wo["id"] in set(current_ids):
        raise ValueError(f"الباركود {wo_no} مضاف مسبقاً في هذه الفاتورة")
    in_stock = wo["status"] == "in_stock"
    if invoice_kind == "sale" and not in_stock:
        raise ValueError(
            f"الباركود {wo_no} غير متاح في الخزنة (مباع حالياً) — "
            f"لا يمكن إضافته لفاتورة مبيعات")
    if invoice_kind == "sale_return" and in_stock:
        raise ValueError(
            f"الباركود {wo_no} موجود بالفعل في الخزنة — "
            f"لا يمكن إرجاع طقم لم يخرج")
    return wo


def find_document(conn, number):
    """بحث مباشر برقم الفاتورة أو رقم السند."""
    num = str(number).strip()
    if not num:
        raise ValueError("أدخل رقم الفاتورة أو السند")
    inv = conn.execute(
        "SELECT i.id, i.invoice_no no, i.kind k, i.invoice_date d,"
        " COALESCE(i.trade,'sale') t,"
        " i.customer_id ent, e.name party FROM invoices i"
        " LEFT JOIN entities e ON e.id=i.customer_id"
        " WHERE i.is_deleted=0 AND i.invoice_no=?", (num,)).fetchone()
    if inv:
        return {"src": "invoices", "id": inv["id"], "no": inv["no"],
                "kind": inv["k"], "date": inv["d"], "trade": inv["t"],
                "entity_id": inv["ent"], "party": inv["party"] or "—"}
    v = conn.execute(
        "SELECT v.id, v.voucher_no no, v.kind k, v.voucher_date d,"
        " v.customer_id ent, e.name party FROM vouchers v"
        " LEFT JOIN entities e ON e.id=v.customer_id"
        " WHERE v.is_deleted=0 AND v.voucher_no=?", (num,)).fetchone()
    if v:
        return {"src": "vouchers", "id": v["id"], "no": v["no"],
                "kind": v["k"], "date": v["d"],
                "entity_id": v["ent"], "party": v["party"] or "—"}
    raise ValueError(f"لا توجد عملية بالرقم {num}")


# ══════════════════════════════════════════════════════════════════
# 6) عكس نوع الفاتورة (مبيعات ⇄ مرتجع)
# ══════════════════════════════════════════════════════════════════

def flip_invoice_kind(conn, invoice_id, username, notes=""):
    """يحوّل الفاتورة من مبيعات إلى مرتجع أو العكس لنفس الجهة.

    يُعكس القيد المالي بالكامل (فيصبح العميل دائناً والذهب المشغول
    مديناً في حالة التحويل إلى مرتجع)، وتُحدَّث حالة **جميع** أرقام الباركود المرتبطة لتعود للخزنة أو تخرج منها بحسب النوع الجديد.
    """
    from services.fatoora import ledger as _fatoora
    _fatoora.guard_change(conn, "invoices", invoice_id, "عكس نوع")
    from models import tax_invoices as _txg
    _txg.guard(conn, invoice_id, "عكس نوع")
    inv = conn.execute("SELECT * FROM invoices WHERE id=? AND is_deleted=0",
                       (invoice_id,)).fetchone()
    if not inv:
        raise ValueError("الفاتورة غير موجودة أو محذوفة")
    cart = _invoice_cart(conn, invoice_id)
    if not cart:
        raise ValueError("الفاتورة بلا بنود")

    old_kind = inv["kind"]
    new_kind = "sale_return" if old_kind == "sale" else "sale"
    _t = invoices.trade_of(inv)
    lbl = ({"sale": "مبيعات", "sale_return": "مرتجع"} if _t == invoices.SALE
           else {k: invoices.kind_label(k, _t)
                 for k in ("sale", "sale_return")})

    # 5.2.4: الأصل يبقى برقمه ويُلغى أثره بمستندٍ مقابل، ثم يُرحَّل النوع
    # الصحيح — وحركة كل طقمٍ تُفحص كما في أي فاتورة (فما يُخرج طقماً
    # مفرداً مرتين يُرفض بسببه)
    with _one_move(conn, [c.get("work_order_id") for c in cart], username):
        rev_no = _reverse_doc(conn, inv, username,
                              f"عكس نوع الفاتورة {inv['invoice_no']}:"
                              f" {lbl[old_kind]} → {lbl[new_kind]}")

        fn = (invoices.create_sale if new_kind == "sale"
              else invoices.create_sale_return)
        res = fn(conn, inv["customer_id"], cart, inv["invoice_date"],
                 username, bool(inv["vat_applied"]),
                 (inv["description"] or "")
                 + f" [عُكس نوعها من {lbl[old_kind]}]",
                 discount=invoices.discount_of(inv), trade=_t,
                 **_invoice_source(conn, inv))
        _replaced(conn, inv, res)

    log_action(conn, username, "flip_kind", "invoices", invoice_id,
               f"{inv['invoice_no']} : {lbl[old_kind]} → {lbl[new_kind]}"
               f" | العكس {rev_no} | الجديدة {res['invoice_no']}"
               + (f" | {notes}" if notes else ""))
    return {"old_no": inv["invoice_no"], "new_no": res["invoice_no"],
            "new_id": res["id"], "from": lbl[old_kind], "to": lbl[new_kind],
            "items": len(cart), "rev_no": rev_no}


# ══════════════════════════════════════════════════════════════════
# 7) تعديل عملية توريد (خزينة التصنيع ⇄ الذهب المشغول)
# ══════════════════════════════════════════════════════════════════

def edit_supply(conn, wo_id, gold, small_stones, big_stones, username,
                wage_per_gram=None, notes="", model_no=None):
    """يعدّل أوزان عملية توريد فيتحدّث الرصيد **في الخزنتين معاً**.

    التوريد يُنقص خزينة التصنيع ويزيد الذهب المشغول بنفس الوزن المقيد،
    فتعديله يُعكس القيد القديم كاملاً ويُرحَّل الجديد داخل معاملة واحدة
    — فلا يختلّ ميزان الذهب بين الخزنتين إطلاقاً.
    """
    # 5.9: رمز المدير — التعديل والحذف في البرنامج مقفلان به
    from services import desk_guard
    desk_guard.require(conn, "تعديل التوريد")
    # في مكانه داخل دفعته (4.75): لا يُحذف إخوته ولا تنقطع فواتيره عنه
    from models import inventory
    return inventory.edit_supply_item(
        conn, wo_id, gold, small_stones, big_stones, username,
        wage_per_gram=wage_per_gram, notes=notes, model_no=model_no)
