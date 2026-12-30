# -*- coding: utf-8 -*-
"""المستندات المحذوفة واستعادتها (5.12.73).

ما حُذف بزرّ «حذف» (`models.doc_delete`): فاتورة المبيعات والمرتجع وسند
القبض والصرف والقيد اليومي والتسكير — وسندات «تسوية فواقد الورشة» — يظهر
هنا بنوعه ورقمه وطرفه ووزنه ونقده ومن حذفه ومتى، ويُستعاد كما كان:

  · قيده يعود سارياً، ومستنده يعود ظاهراً في الكشوف والأرصدة.
  · أطقم الفاتورة تعود لحالتها (مباعة أو في الخزنة) من سلسلة حركتها،
    ورصيد الرقم التجميعي وحركات صندوق الكسر بعيارها.
  · رقمه الأصلي يعود إن بقي فارغاً؛ وإن أخذه مستندٌ جديد بعد الحذف أخذ
    المستعاد الرقم التالي من نوعه — فلا رقمان متشابهان.

**يُرفض بسببٍ واضح** ولا يُحفظ منه شيء:
  · طقمٌ في الفاتورة صار في مستندٍ آخر (بِيع ثانيةً أو رُدّ) — استعادتها
    تجعله يخرج مرتين.
  · طقمٌ حُذف هو نفسه من الخزنة بعد حذف فاتورته، أو أُدخل رقمه من جديد.
  · تاريخه في فترةٍ مقفلة.

والدمج ليس حذفاً: الفاتورة المدموجة صار وزنها في الباقية، فلا تظهر هنا.
"""
from services.audit import log_action

KINDS = {"sale": "فاتورة المبيعات", "sale_return": "فاتورة المرتجع",
         "purchase": "فاتورة المشتريات",
         "purchase_return": "مرتجع المشتريات",
         "receipt": "سند القبض", "payment": "سند الصرف",
         "manual": "القيد اليومي", "fixing": "التسكير",
         "workshop": "فواقد الورشة",
         "set_purchase": "فاتورة المشتريات العادية",
         "set_purchase_return": "مرتجع المشتريات العادي"}
# نوع المستند ← جدوله وعمود رقمه
_TABLES = {"invoices": "invoice_no", "vouchers": "voucher_no",
           "fixing_ops": "op_no", "set_purchases": "doc_no"}


def _has(conn, table):
    return bool(conn.execute("SELECT 1 FROM sqlite_master WHERE type='table'"
                             " AND name=?", (table,)).fetchone())


def _orig_no(no):
    """الرقم الأصلي من اسم المحذوف («S-00005·محذوف·12» ← «S-00005»)."""
    from models.numbering import RETIRED
    no = str(no or "")
    return no.split(RETIRED, 1)[0] if RETIRED in no else no


def _party_name(conn, entity_id):
    if not entity_id:
        return ""
    r = conn.execute("SELECT name FROM entities WHERE id=?",
                     (entity_id,)).fetchone()
    return r["name"] if r else ""


def _sides_text(conn, eid):
    """«مدين: … ← دائن: …» لقيدٍ بلا طرف."""
    dr, cr = [], []
    for r in conn.execute(
            "SELECT a.name, l.gold_debit gd, l.cash_debit cd,"
            " l.gold_credit gc, l.cash_credit cc FROM journal_lines l"
            " JOIN accounts a ON a.id=l.account_id WHERE l.entry_id=?"
            " ORDER BY l.id", (eid,)):
        if (r["gd"] or r["cd"]) and r["name"] not in dr:
            dr.append(r["name"])
        if (r["gc"] or r["cc"]) and r["name"] not in cr:
            cr.append(r["name"])
    out = []
    if dr:
        out.append("مدين: " + "، ".join(dr[:2]) + ("…" if len(dr) > 2 else ""))
    if cr:
        out.append("دائن: " + "، ".join(cr[:2]) + ("…" if len(cr) > 2 else ""))
    return " ← ".join(out)


def _amounts(conn, e):
    """(الذهب، النقد) للمستند: وزن الفاتورة وإجماليها من جدولها — فقيدها
    يحمل الوزن مرتين (الطرف ومقابل المبيعات أو المشتريات) — وإلا سطر
    الطرف، وإلا مجموع المدين."""
    if e["source_table"] == "invoices" and e["source_id"]:
        r = conn.execute("SELECT total_weight, grand_total FROM invoices"
                         " WHERE id=?", (e["source_id"],)).fetchone()
        if r:
            return (round(float(r["total_weight"] or 0), 3),
                    round(float(r["grand_total"] or 0), 2))
    # 5.12.131: والمشتريات قيدها كقيد الفاتورة — وزنها كان يظهر ضعفه هنا
    from models import journal
    return journal.doc_amounts(conn, e["id"])


def _row(conn, e, kind, rec_id, party, when, who, reason):
    g, c = _amounts(conn, e)
    t = {"g": g, "c": c}
    return {"eid": e["id"], "kind": kind, "label": KINDS.get(kind, kind),
            "no": _orig_no(e["doc_no"]), "date": e["entry_date"] or "",
            "party": party or _sides_text(conn, e["id"]),
            "desc": (e["user_note"] or e["description"] or "").strip(),
            "gold": float(t["g"] or 0), "cash": float(t["c"] or 0),
            "src": e["source_table"] or "manual", "rec_id": rec_id,
            "deleted_at": when or e["deleted_at"] or "",
            "deleted_by": who or e["deleted_by"] or "", "reason": reason}


def deleted_docs(conn, limit=1000):
    """المستندات المحذوفة — الأحدث حذفاً أولاً."""
    out, seen = [], set()
    for a in conn.execute(
            "SELECT username, table_name t, record_id rid, details,"
            " created_at FROM audit_log WHERE action='delete_doc'"
            " ORDER BY id DESC LIMIT ?", (int(limit),)).fetchall():
        t, rid = a["t"] or "manual", a["rid"]
        if t == "manual":
            e = conn.execute("SELECT * FROM journal_entries WHERE id=?",
                             (rid,)).fetchone()
        else:
            e = conn.execute(
                "SELECT * FROM journal_entries WHERE source_table=? AND"
                " source_id=? ORDER BY id DESC LIMIT 1", (t, rid)).fetchone()
        if not e or not e["is_deleted"] or e["id"] in seen:
            continue
        seen.add(e["id"])
        # 5.12.96: نسخةٌ سابقة لفاتورةٍ عادية عُدّلت قبل هذا الإصدار — ليست
        # محذوفة: بديلتُها قائمةٌ برقمها، واستعادتُها تُكرّرها
        if t in ("invoices", "set_purchases") and \
                str(a["details"] or "").endswith(" | تعديل"):
            continue
        kind, party = "manual", ""
        if t == "invoices":
            r = conn.execute("SELECT * FROM invoices WHERE id=?",
                             (rid,)).fetchone()
            if r:
                from models import invoices as _inv
                kind = _inv.doc_kind(r["kind"], _inv.trade_of(r))
                party = _party_name(conn, r["customer_id"])
        elif t == "vouchers":
            r = conn.execute("SELECT kind, customer_id FROM vouchers"
                             " WHERE id=?", (rid,)).fetchone()
            if r:
                kind, party = r["kind"], _party_name(conn, r["customer_id"])
        elif t == "set_purchases":
            r = conn.execute("SELECT kind, supplier_id FROM set_purchases"
                             " WHERE id=?", (rid,)).fetchone()
            if r:
                kind = ("set_purchase_return"
                        if r["kind"] == "purchase_return" else "set_purchase")
                party = _party_name(conn, r["supplier_id"])
        elif t == "fixing_ops":
            r = conn.execute("SELECT customer_id FROM fixing_ops WHERE id=?",
                             (rid,)).fetchone()
            kind = "fixing"
            party = _party_name(conn, r["customer_id"]) if r else ""
        reason = ""
        if " | " in (a["details"] or ""):
            reason = a["details"].split(" | ", 1)[1].strip()
        out.append(_row(conn, e, kind, None if t == "manual" else rid,
                        party, a["created_at"], a["username"], reason))
    if _has(conn, "workshop_losses"):
        for w in conn.execute(
                "SELECT l.id, l.entry_id, a.name acc FROM workshop_losses l"
                " JOIN accounts a ON a.id=l.account_id"
                " WHERE l.is_deleted=1 AND l.entry_id IS NOT NULL"
                " ORDER BY l.id DESC LIMIT ?", (int(limit),)).fetchall():
            e = conn.execute("SELECT * FROM journal_entries WHERE id=?",
                             (w["entry_id"],)).fetchone()
            if not e or not e["is_deleted"] or e["id"] in seen:
                continue
            seen.add(e["id"])
            a = conn.execute(
                "SELECT username, details, created_at FROM audit_log WHERE"
                " action='delete' AND table_name='workshop_losses' AND"
                " record_id=? ORDER BY id DESC LIMIT 1", (w["id"],)).fetchone()
            reason = ""
            if a and " | " in (a["details"] or ""):
                reason = a["details"].split(" | ", 1)[1].strip()
            out.append(_row(conn, e, "workshop", w["id"],
                            _sides_text(conn, e["id"]),
                            a["created_at"] if a else "",
                            a["username"] if a else "", reason))
    out.sort(key=lambda d: (d["deleted_at"] or "", d["eid"]), reverse=True)
    return out


def _take_number(conn, table, col, rec_id, eid, old):
    """يعيد للمستند رقمه الأصلي إن بقي فارغاً — وإلا التالي من نوعه."""
    from models import numbering
    orig = _orig_no(old)
    if not orig or orig == old:
        return old or ""
    numbering.ensure_schema(conn)
    srcs = numbering._sources(conn)
    p = numbering.split_no(orig)
    if numbering._used(conn, orig, srcs):
        new = numbering.next_no(conn, p[0]) if p else f"{orig}-{eid}"
    else:
        new = orig
    conn.execute("DELETE FROM doc_number_pool WHERE doc_no=?", (new,))
    if table:
        conn.execute(f"UPDATE {table} SET {col}=? WHERE id=?", (new, rec_id))
    conn.execute("UPDATE journal_entries SET doc_no=? WHERE id=?", (new, eid))
    from models import integrity
    integrity.mark(conn, eid)
    return new


def restore(conn, entry_id, username):
    """يستعيد مستنداً محذوفاً كما كان — داخل معاملة conn. يعيد رسالة.
    ومستندُ الإلغاء وأصلُه إن حُذفا معاً يُستعادان معاً (5.12.115)."""
    from models import reversal
    ids = reversal.deleted_pair(conn, entry_id)
    if not ids:
        return _restore(conn, entry_id, username)
    a = _restore(conn, ids[0], username)
    b = _restore(conn, ids[1], username)
    reversal.relink(conn, ids[0])
    a["msg"] += f"\n\nواستُعيد معه {b['label']} {b['no']} — أحدهما يلغي الآخر."
    return a


def _restore(conn, entry_id, username):
    from services import desk_guard
    desk_guard.require(conn, "استعادة المستندات")
    e = conn.execute("SELECT * FROM journal_entries WHERE id=?",
                     (int(entry_id),)).fetchone()
    if not e:
        raise ValueError("المستند غير موجود")
    if not e["is_deleted"]:
        raise ValueError("المستند غير محذوف — لا شيء يُستعاد")
    from models import fiscal
    fiscal.assert_open(conn, e["entry_date"])
    src, sid, eid = e["source_table"], e["source_id"], e["id"]
    table, rec_id, kind = None, None, "manual"
    from models import reversal
    relinked = False

    if src == "invoices":
        inv = conn.execute("SELECT * FROM invoices WHERE id=?",
                           (sid,)).fetchone()
        if not inv:
            raise ValueError("الفاتورة غير موجودة")
        from models import invoices as _inv
        _buy = _inv.trade_of(inv) == _inv.PURCHASE
        if inv["vat_applied"] and not _buy:
            raise ValueError("الفاتورة الضريبية لا تُستعاد من هنا")
        table, rec_id = "invoices", inv["id"]
        kind = _inv.doc_kind(inv["kind"], _inv.trade_of(inv))
        items = conn.execute(
            "SELECT it.work_order_id wid, it.registered_weight reg,"
            " w.is_bulk, w.is_deleted, w.work_order_no, w.notes"
            " FROM invoice_items it"
            " JOIN work_orders w ON w.id=it.work_order_id"
            " WHERE it.invoice_id=?", (sid,)).fetchall()
        from models.inventory import (adjust_bulk_wo, is_retired,
                                      is_weight_no, revive_weight_stubs)
        gone = [r["work_order_no"] for r in items if r["is_deleted"]
                and not is_weight_no(r["work_order_no"])
                and not is_retired(r)]
        if gone:
            raise ValueError(
                "حُذف من الخزنة بعد حذف الفاتورة: " + "، ".join(gone[:5])
                + "\nلا تُستعاد بلا أطقمها — أدخلها من جديد من "
                + ("شاشة المشتريات." if _buy else "شاشة المبيعات."))
        wos = [r["wid"] for r in items]
        # 5.12.119: أسطر الذهب بالوزن (بلا باركود) تعود بطاقاتها معها
        revive_weight_stubs(conn, wos, username)
        from models.operations import _one_move
        with _one_move(conn, wos, username):
            conn.execute("UPDATE invoices SET is_deleted=0 WHERE id=?",
                         (sid,))
            conn.execute("UPDATE journal_entries SET is_deleted=0,"
                         " deleted_by=NULL, deleted_at=NULL WHERE id=?",
                         (eid,))
            for r in items:
                if r["is_bulk"]:
                    reg = float(r["reg"] or 0)
                    adjust_bulk_wo(conn, -reg if inv["kind"] == "sale"
                                   else reg, username, wo_id=r["wid"])
            conn.execute("UPDATE scrap_moves SET is_deleted=0"
                         " WHERE ref_table='invoices' AND ref_id=?", (sid,))
            if _buy and inv["kind"] == "sale_return":
                from models import stock_home
                stock_home.back_to_purchase(conn, inv)
            # الربط قبل ضبط السلسلة: موضع مستند الإلغاء فيها بموضع أصله
            relinked = reversal.relink(conn, eid)
    elif src == "vouchers":
        v = conn.execute("SELECT * FROM vouchers WHERE id=?",
                         (sid,)).fetchone()
        if not v:
            raise ValueError("السند غير موجود")
        table, rec_id, kind = "vouchers", v["id"], v["kind"]
        conn.execute("UPDATE vouchers SET is_deleted=0 WHERE id=?", (sid,))
        conn.execute("UPDATE scrap_moves SET is_deleted=0"
                     " WHERE ref_table='vouchers' AND ref_id=?", (sid,))
    elif src == "fixing_ops":
        table, rec_id, kind = "fixing_ops", sid, "fixing"
        conn.execute("UPDATE fixing_ops SET is_deleted=0 WHERE id=?", (sid,))
    elif src == "workshop_losses":
        kind, rec_id = "workshop", sid
        conn.execute("UPDATE workshop_losses SET is_deleted=0 WHERE id=?"
                     " OR entry_id=?", (sid or 0, eid))
    elif src == "set_purchases":
        # 5.12.119: تعود أطقمها إلى الخزنة معها — كانت تُرفض
        from models import set_purchases as _sp
        o = conn.execute("SELECT * FROM set_purchases WHERE id=?",
                         (sid,)).fetchone()
        if not o:
            raise ValueError("الفاتورة غير موجودة")
        table, rec_id = "set_purchases", o["id"]
        kind = ("set_purchase_return" if o["kind"] == "purchase_return"
                else "set_purchase")
        from models.operations import _one_move
        with _one_move(conn, [r[0] for r in conn.execute(
                "SELECT work_order_id FROM set_purchase_lines WHERE doc_id=?"
                " AND work_order_id IS NOT NULL", (sid,))], username):
            _sp.redo_plain(conn, o, username)
            conn.execute("UPDATE journal_entries SET is_deleted=0,"
                         " deleted_by=NULL, deleted_at=NULL WHERE id=?",
                         (eid,))
    elif src not in (None, "", "manual"):
        raise ValueError("هذا النوع من العمليات لا يُستعاد من هنا")

    conn.execute("UPDATE journal_entries SET is_deleted=0, deleted_by=NULL,"
                 " deleted_at=NULL WHERE id=?", (eid,))
    conn.execute("UPDATE scrap_moves SET is_deleted=0"
                 " WHERE ref_table='journal_entries' AND ref_id=?", (eid,))
    # 5.12.128: وصاحبُه إن حُذف بعده يعود معه بحسابه — لا رصيدٌ بلا صاحب
    from models.entities import revive_for_entry
    revive_for_entry(conn, eid)
    no = _take_number(conn, table, _TABLES.get(table), rec_id, eid,
                      e["doc_no"])
    label = KINDS.get(kind, "المستند")
    if reversal.relink(conn, eid) or relinked:
        conn.execute("UPDATE doc_reversals SET rev_no=? WHERE rev_entry_id=?",
                     (no, eid))
    log_action(conn, username, "restore_doc", table or src or "manual",
               rec_id or eid, f"استعادة {label} {no} بعد حذفه")
    if table == "invoices":
        try:
            from services import invoice_share
            invoice_share.invalidate(conn, rec_id)
        except Exception:
            pass
    orig = _orig_no(e["doc_no"])
    msg = f"استُعيد {label} {no} كما كان — قيده وأثره ساريان من جديد."
    if orig and orig != no:
        msg += (f"\n\nرقمه الأصلي {orig} أخذه مستندٌ جديد بعد الحذف، "
                f"فأخذ المستعاد الرقم {no}.")
    return {"ok": True, "no": no, "kind": kind, "label": label, "msg": msg}


def restore_document(entry_id, username):
    """للبرنامج المكتبي — بمعاملةٍ مستقلة."""
    from database.database import db
    with db() as conn:
        return restore(conn, entry_id, username)["msg"]
