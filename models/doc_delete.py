# -*- coding: utf-8 -*-
"""حذف المستند وعكس قيده — ورقمه يتحرّر للمستند التالي (5.7.0).

بطلب صاحب النظام: فاتورة المبيعات والمرتجع وسند القبض والصرف والقيد
اليومي والتسكير **تُحذف** إذا أُدخلت خطأً — لا تبقى برقمها مع مستندٍ
يعكسها — ولا يبقى رقمها فجوةً في الدفتر: أول مستندٍ جديد من نوعها يأخذه
(`models.numbering.release`).

والحذف **محاسبيٌّ لا مادّي**، في معاملةٍ واحدة لا تتجزأ:

  1. يُعكس أثر المستند كاملاً بمحرّك الإلغاء المركزي نفسه
     (`services.audit.reverse_entry`): قيده، وحالة أطقمه ورصيد الرقم
     التجميعي، وحركات صندوق الكسر بعيارها.
  2. حركة الطقم تُفحص قبل الحفظ: حذفٌ يجعل سلسلة طقمٍ غير منتظمة (مرتجعٌ
     بلا بيع، أو بيعٌ مرتين) يُرفض كله بأسماء الأطقم ولا يُحفظ منه شيء.
  3. يُعاد تسمية المحذوف (`S-00005·محذوف·12`) فيتحرّر رقمه، ويبقى أثره
     في سجل التتبع وحده — لا في الكشوف ولا الأرصدة.

**ما لا يُحذف — نظاماً**:

  · الفاتورة الضريبية (عليها ضريبة القيمة المضافة أو صدرت لها فاتورة
    إلكترونية): هيئة الزكاة والضريبة والجمارك تمنع حذف الفاتورة بعد
    إصدارها أو إعادة استعمال رقمها — تُعكس بمرتجعٍ (إشعار دائن) يشير
    إليها (`reverse_vat`).
  · مستندٌ عُكس بمستندٍ آخر: يُحذف مستند العكس أولاً.
  · مستندٌ في فترةٍ مقفلة.
"""
from services.audit import log_action, reverse_entry

KINDS = {"sale": "فاتورة المبيعات", "sale_return": "فاتورة المرتجع",
         "receipt": "سند القبض", "payment": "سند الصرف",
         "manual": "القيد اليومي", "fixing": "التسكير",
         # 5.12.83: فاتورة المشتريات العادية من شاشة المشتريات الضريبية
         "set_purchase": "فاتورة المشتريات العادية"}
INVOICE_KINDS = ("sale", "sale_return")
# 5.12.74: فاتورة المشتريات ومرتجعها (`invoices.trade='purchase'`) — اسمها
PURCHASE_LABELS = {"sale_return": "فاتورة المشتريات",
                   "sale": "مرتجع المشتريات"}
MANUAL_SOURCES = (None, "", "manual")

VAT_MSG = ("فاتورةٌ ضريبية (عليها ضريبة القيمة المضافة) — لا تُحذف نظاماً"
           " ولا يُعاد استعمال رقمها: هيئة الزكاة والضريبة والجمارك تمنع"
           " حذف الفاتورة بعد إصدارها.\nتُلغى بـ«عكس»: مرتجعٌ يعكسها كاملةً"
           " ويشير إليها، وتبقى هي برقمها.")


def _doc(conn, entry_id):
    """(صفّ القيد، وصف مستنده)."""
    e = conn.execute("SELECT * FROM journal_entries WHERE id=?",
                     (int(entry_id),)).fetchone()
    if not e:
        raise ValueError("المستند غير موجود")
    src, sid = e["source_table"], e["source_id"]
    d = {"eid": e["id"], "src": src, "sid": sid, "date": e["entry_date"],
         "deleted": bool(e["is_deleted"]), "no": e["doc_no"] or "",
         "kind": None, "table": None, "col": None, "rec_id": None,
         "vat": False, "party_id": None, "purchase": False}
    if src == "invoices" and sid:
        r = conn.execute("SELECT * FROM invoices WHERE id=?",
                         (sid,)).fetchone()
        if r:
            _buy = ("trade" in r.keys() and (r["trade"] or "") == "purchase")
            # فاتورة المورد ليست فاتورتنا: حذفُ قيدنا لها لا يمسّ ما أصدرته
            # الهيئة — فضريبتها لا تمنع الحذف (5.12.74)
            d.update(kind=r["kind"], no=r["invoice_no"] or d["no"],
                     table="invoices", col="invoice_no", rec_id=r["id"],
                     vat=bool(r["vat_applied"]) and not _buy,
                     party_id=r["customer_id"], purchase=_buy)
    elif src == "vouchers" and sid:
        r = conn.execute("SELECT id, kind, voucher_no, customer_id"
                         " FROM vouchers WHERE id=?", (sid,)).fetchone()
        if r:
            d.update(kind=r["kind"], no=r["voucher_no"] or d["no"],
                     table="vouchers", col="voucher_no", rec_id=r["id"],
                     party_id=r["customer_id"])
    elif src == "set_purchases" and sid:
        r = conn.execute("SELECT * FROM set_purchases WHERE id=?",
                         (sid,)).fetchone()
        if r and dict(r).get("plain"):
            d.update(kind="set_purchase", no=r["doc_no"] or d["no"],
                     plain_ret=r["kind"] == "purchase_return",
                     table="set_purchases", col="doc_no", rec_id=r["id"],
                     party_id=r["supplier_id"], purchase=True)
    elif src == "fixing_ops" and sid:
        r = conn.execute("SELECT id, op_no, customer_id FROM fixing_ops"
                         " WHERE id=?", (sid,)).fetchone()
        if r:
            d.update(kind="fixing", no=r["op_no"] or d["no"],
                     table="fixing_ops", col="op_no", rec_id=r["id"],
                     party_id=r["customer_id"])
    elif src in MANUAL_SOURCES:
        d["kind"] = "manual"
    return e, d


def label_of(d):
    if d.get("kind") == "set_purchase":
        return ("مرتجع المشتريات العادي" if d.get("plain_ret")
                else KINDS["set_purchase"])
    if d.get("purchase"):
        return PURCHASE_LABELS.get(d["kind"], "")
    return KINDS.get(d["kind"], "")


def describe(conn, entry_id):
    """وصف المستند للواجهات: نوعه ورقمه وهل يُحذف (أو يُعكس) ولماذا."""
    try:
        e, d = _doc(conn, entry_id)
    except ValueError as ex:
        return {"eid": entry_id, "kind": None, "can_delete": False,
                "can_reverse": False, "why": str(ex)}
    d["label"] = label_of(d)
    try:
        check(conn, entry_id)
        d["can_delete"], d["why"] = True, ""
        if d["kind"] in INVOICE_KINDS:
            from models import reversal
            back = reversal.reverses(conn, d["eid"])
            if back and _stuck_pair(conn, d, back):
                d["with"] = back["src_no"]
    except ValueError as ex:
        d["can_delete"], d["why"] = False, str(ex)
    # الفاتورة الضريبية تُعكس بمرتجع بدل الحذف
    d["can_reverse"] = False
    if not d["can_delete"] and d["kind"] in INVOICE_KINDS and d["vat"]:
        try:
            _check_reverse(conn, e, d)
            d["can_reverse"] = True
        except ValueError:
            pass
    return d


def check(conn, entry_id):
    """يرفع ValueError بسببٍ مفهوم إن كان المستند لا يُحذف — وإلا يعيد
    وصفه. يُسأل قبل التأكيد وفي الحذف نفسه."""
    e, d = _doc(conn, entry_id)
    if d["deleted"]:
        raise ValueError("المستند محذوف مسبقاً")
    if d["kind"] not in KINDS:
        raise ValueError("هذا النوع من العمليات يُلغى من شاشته في البرنامج")
    if d["kind"] in INVOICE_KINDS:
        if d["vat"]:
            raise ValueError(VAT_MSG)
        from models import tax_invoices as _txg
        _txg.guard(conn, d["rec_id"], "حذف")
        from services.fatoora import ledger as _fatoora
        _fatoora.guard_change(conn, "invoices", d["rec_id"], "حذف")
        dep = conn.execute(
            "SELECT note_no FROM tax_debit_notes WHERE invoice_id=?"
            " AND COALESCE(is_deleted,0)=0", (d["rec_id"],)).fetchone()
        if dep:
            raise ValueError(f"على الفاتورة إشعار مدين ({dep['note_no']}) —"
                             " احذفه أولاً")
    from models import reversal
    r = reversal.reversal_of(conn, e["id"])
    if r:
        raise ValueError(f"هذا المستند عُكس بالمستند {r['rev_no']} — احذف"
                         " مستند العكس أولاً ثم احذفه إن شئت")
    from models import fiscal
    fiscal.assert_open(conn, e["entry_date"])
    return d


def _check_reverse(conn, e, d):
    from models import reversal
    if d["deleted"]:
        raise ValueError("المستند محذوف مسبقاً")
    if reversal.reversal_of(conn, e["id"]):
        raise ValueError("عُكس مسبقاً")
    if reversal.reverses(conn, e["id"]):
        raise ValueError("مستند عكس — لا يُعكس")


def _invoice_wos(conn, invoice_id):
    return [r[0] for r in conn.execute(
        "SELECT work_order_id FROM invoice_items WHERE invoice_id=?",
        (invoice_id,))]


def retire(conn, d, username, why="حذف"):
    """يُحرِّر رقم المستند: يُعاد تسمية المحذوف ويُعطى رقمه للمستند التالي."""
    from models import numbering
    no = d.get("no") or ""
    if not no or numbering.RETIRED in no:
        return ""
    new = numbering.retire_name(no, d.get("rec_id") or d["eid"])
    if d.get("table"):
        conn.execute(f"UPDATE {d['table']} SET {d['col']}=? WHERE id=?",
                     (new, d["rec_id"]))
    conn.execute("UPDATE journal_entries SET doc_no=? WHERE id=?",
                 (new, d["eid"]))
    # تغيّر رقم القيد من داخل النظام: يُعاد ختمه — لا «عبثاً» في سلامة القيود
    from models import integrity
    integrity.mark(conn, d["eid"])
    numbering.release(conn, no, username)
    return no


def delete(conn, entry_id, username, reason="", for_edit=False):
    """يحذف المستند ويعكس قيده ويُحرِّر رقمه — داخل معاملة conn.

    `for_edit` (5.12.96): خطوةٌ من تعديل الفاتورة العادية
    (`editing.repost_plain`) — تُسجَّل تعديلاً لا حذفاً."""
    # 5.9: رمز المدير — التعديل والحذف في البرنامج مقفلان به
    from services import desk_guard
    desk_guard.require(conn, "تعديل المستندات" if for_edit
                       else "حذف المستندات")
    d = check(conn, entry_id)
    from models import reversal
    back = reversal.reverses(conn, d["eid"])
    wos = _invoice_wos(conn, d["rec_id"]) if d["kind"] in INVOICE_KINDS \
        else []
    pair = back if back and wos and _stuck_pair(conn, d, back) else None

    def unlink():
        # كان مستندَ عكسٍ لغيره: بحذفه يعود الأصل سارياً كما كان — والربط
        # يُحفظ ليعود إن استُعيد المستند (5.12.115). وقبل ضبط السلسلة:
        # موضع البديل فيها يتبع هذا الربط
        if back:
            reversal.remember(conn, back, username, bool(pair))
            conn.execute("DELETE FROM doc_reversals WHERE rev_entry_id=?",
                         (d["eid"],))
    if wos:
        from models.operations import _one_move
        with _one_move(conn, wos, username):
            reverse_entry(conn, d["eid"], username)
            if pair:
                reverse_entry(conn, pair["src_entry_id"], username)
            unlink()
    else:
        reverse_entry(conn, d["eid"], username)
        unlink()
    if wos:
        # 5.12.53: أسطر الذهب بالوزن (بلا باركود) لا يبقى لبطاقاتها
        # المخفية ذهبٌ في الخزنة بعد حذف فاتورتها
        from models import inventory as _inv
        # 5.12.133: وبطاقة الطقم الجديد كذلك — إلا في تعديلٍ يحذف ليُعيد
        # (`editing.repost_plain`): أطقمه تُرحَّل ثانيةً في المعاملة نفسها
        _inv.retire_weight_stubs(conn, wos, username, cards=not for_edit)
    no = retire(conn, d, username)
    label = label_of(d)
    if pair:
        s = _doc(conn, pair["src_entry_id"])[1]
        no2 = retire(conn, s, username)
        log_action(conn, username, "delete_doc", s["table"] or "manual",
                   s["rec_id"] or s["eid"],
                   f"حذف {label_of(s)} {no2 or s['eid']} مع مستند إلغائه {no}")
    if for_edit:
        log_action(conn, username, "edit_void", d["table"] or "manual",
                   d["rec_id"] or d["eid"],
                   f"إلغاء تمهيداً للتعديل — {label} {no or d['eid']}")
        return {"ok": True, "no": no, "kind": d["kind"], "label": label,
                "src": d["src"], "sid": d["rec_id"], "msg": ""}
    log_action(conn, username, "delete_doc", d["table"] or "manual",
               d["rec_id"] or d["eid"],
               f"حذف {label} {no or d['eid']} نهائياً وعكس قيده — الرقم"
               f" حُرِّر للمستند التالي" + (f" | {reason}" if reason else ""))
    msg = (f"حُذف {label} {no} وعُكس قيده — وأول {label} جديد يأخذ رقمه."
           if no else f"حُذف {label} وعُكس قيده.")
    if pair:
        msg += f"\nوحُذف معه {back['src_no']} الذي كان ملغى به."
    elif back:
        msg += f"\nوكان عكساً للمستند {back['src_no']} — فعاد ساريًا."
    return {"ok": True, "no": no, "kind": d["kind"], "label": label,
            "src": d["src"], "sid": d["rec_id"], "msg": msg}


def _stuck_pair(conn, d, back):
    """5.12.115: أهذا مستندُ إلغاءٍ لا يعود أصلُه سارياً إن حُذف وحده؟

    مرتجعٌ أُلغي بمستندٍ يعكسه ثم حُذفت فاتورة بيعه: حذفُ مستند الإلغاء
    يُعيد مرتجعاً لطقمٍ لم يُبَع فيُرفض، والمرتجع لا يُحذف لأنه ملغى —
    فيبقى الاثنان عالقَين للأبد. وأحدهما يمحو الآخر: يُحذفان معاً."""
    if back["src_table"] != "invoices" or not back["src_id"]:
        return False
    from models import wo_moves as wm
    src = int(back["src_id"])
    r = conn.execute("SELECT kind FROM invoices WHERE id=? AND is_deleted=0",
                     (src,)).fetchone()
    if wm.numeric() or r is None or r["kind"] != wm.RETURN:
        return False                 # البيع يعود وحده متى حُذف ما بعده
    for wid in wm._singles(conn, _invoice_wos(conn, src)):
        wo = wm._wo(conn, wid)
        # مع كل مبيعات الطقم القائمة وبلا أي مرتجعٍ غيره: ألا يزال كاسراً؟
        mv = [m for m in wm.moves_of(conn, wid)
              if m["id"] == src or (m["kind"] != wm.RETURN
                                    and m["id"] != int(d["rec_id"]))]
        if src in {m["id"] for m in wm.violations(mv, wm.birth(wo),
                                                  wm._full(wo))}:
            return True
    return False


def reverse_vat(conn, entry_id, username):
    """الفاتورة الضريبية تُعكس بمرتجعٍ يشير إليها (لا تُحذف)."""
    e, d = _doc(conn, entry_id)
    if d["kind"] not in INVOICE_KINDS:
        raise ValueError("العكس هنا لفواتير المبيعات والمرتجع")
    _check_reverse(conn, e, d)
    from models import reversal
    msg = reversal.reverse(conn, d["eid"], username, day=d["date"])
    return {"ok": True, "no": d["no"], "kind": d["kind"],
            "label": label_of(d), "msg": msg}


# ══════════════════════════════════════════════════════════════════
#  للبرنامج المكتبي — بمعاملةٍ مستقلة
# ══════════════════════════════════════════════════════════════════

def _op_name(conn, entry_id):
    """«توريد 00012» — اسم العملية ورقمها لما ليس من `KINDS`."""
    from models import journal
    e = conn.execute("SELECT * FROM journal_entries WHERE id=?",
                     (int(entry_id),)).fetchone()
    if not e:
        return "العملية"
    if journal.is_wo_adjust(e["source_table"], e["description"]):
        return f"تسوية «{e['description']}»"
    no, label = journal._doc_info(conn, e["source_table"], e["source_id"], {})
    return f"{label or 'العملية'} {no or e['doc_no'] or ''}".strip()


def _depreciated(conn, purchase_id):
    """هل أُهلك شيءٌ من أصلٍ أنشأته فاتورة الشراء؟ (حذفها يتركه بلا أصل)"""
    try:
        return bool(conn.execute(
            "SELECT 1 FROM depreciation_lines d WHERE d.asset_id IN (SELECT"
            " asset_id FROM purchases WHERE id=? UNION SELECT asset_id FROM"
            " purchase_lines WHERE purchase_id=?) LIMIT 1",
            (purchase_id, purchase_id)).fetchone())
    except Exception:                            # noqa: BLE001 — قاعدةٌ أقدم
        return False


def confirm_text(entry_id):
    """نصّ التأكيد قبل الحذف بحسب نوع المستند — وما لا يُحذف يُقال سببه
    (ValueError) بدل سؤالٍ جوابه الرفض."""
    from database.database import db
    with db(readonly=True) as conn:
        d = describe(conn, entry_id)
        name = _op_name(conn, entry_id)
    if d.get("deleted"):
        raise ValueError(d.get("why") or "المستند محذوف مسبقاً")
    if d.get("can_delete"):
        if d.get("with"):
            return (f"حذف {d['label']} {d.get('no') or ''} ومعه {d['with']}"
                    " نهائياً؟\n\nأحدهما يلغي الآخر، ولا يعود"
                    f" {d['with']} وحده لأن أطقمه لم تعد تسمح به — فيُحذفان"
                    " معاً، ولا يتغيّر رصيد.")
        return (f"حذف {d['label']} {d.get('no') or ''} نهائياً؟\n\n"
                "يُعكس قيده كاملاً (الأرصدة والأطقم وصندوق الكسر)، ويختفي من"
                " الكشوف، وأول مستندٍ جديد من نوعه يأخذ رقمه — فلا فجوة في"
                " الأرقام.")
    if d.get("can_reverse"):
        return (f"{d['label']} {d.get('no') or ''} ضريبية — لا تُحذف نظاماً."
                "\n\nعكسها بمرتجعٍ يشير إليها؟ (تبقى برقمها ويُلغى أثرها)")
    if d.get("kind") in KINDS:
        raise ValueError(d.get("why") or "لا يُحذف هذا المستند")
    return (f"حذف {name} نهائياً؟\n\nيُعكس قيدها كاملاً بأثرها في الأرصدة"
            " والمخزون، وتختفي من الكشوف.")


def delete_document(entry_id, username, reason=""):
    """حذف من شاشات البرنامج: النوع المدعوم يُحذف ويتحرّر رقمه، والفاتورة
    الضريبية تُعكس بمرتجع، وما سواهما يُلغى كما كان (`soft_delete_entry`)."""
    from database.database import db
    from services import desk_guard
    from services.audit import soft_delete_entry
    with db(readonly=True) as conn:
        d = describe(conn, entry_id)
        name = _op_name(conn, entry_id)
        if d.get("src") == "purchases" and _depreciated(conn, d.get("sid")):
            raise ValueError("أصل هذه الفاتورة سُجّل عليه إهلاك — احذف قيود"
                             " إهلاكه أولاً ثم احذفها")
        # 5.12.107: رمز المدير لكل حذفٍ من هنا — كان يُسأل للفواتير والسندات
        # والقيود وحدها، ويمرّ التوريد والصب والرواتب وغيرها بلا سؤال
        desk_guard.require(conn, "حذف المستندات")
    if d.get("kind") in KINDS and not d.get("can_delete") \
            and not d.get("can_reverse"):
        raise ValueError(d.get("why") or "لا يُحذف هذا المستند")
    if d.get("can_reverse"):
        with db() as conn:
            return reverse_vat(conn, entry_id, username)["msg"]
    if d.get("src") == "workshop_losses" and d.get("sid"):
        # بدالّتها: يُكتب من حذفها ومتى فتظهر في «المحذوفة» وتُستعاد
        from models import workshop_losses
        with db() as conn:
            workshop_losses.delete_loss(conn, d["sid"], username, reason)
        return f"حُذف {name} وعُكس أثره كاملاً."
    if not d.get("can_delete"):
        soft_delete_entry(int(entry_id), username)
        return f"حُذف {name} وعُكس أثره كاملاً."
    with db() as conn:
        res = delete(conn, entry_id, username, reason)
    if res["src"] == "invoices" and res["sid"]:
        _announce_cancel(res["sid"])
    return res["msg"]


def _announce_cancel(invoice_id):
    """صفحة الفاتورة المنشورة (إن نُشرت) تُعلن إلغاءها — في خيطٍ جانبي."""
    try:
        import threading
        import config
        from services import invoice_share
        threading.Thread(target=invoice_share.mark_cancelled,
                         args=(invoice_id, config.COMPANY_NAME),
                         daemon=True, name="InvoiceCancelNotice").start()
    except Exception:
        pass
