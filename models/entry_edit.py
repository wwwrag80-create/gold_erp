# -*- coding: utf-8 -*-
"""تعديل أي عمليةٍ من كشف الحساب: أين تُفتح، وكيف تُحفظ (5.12.144).

**الخلل الذي أصلحه**: ما لا شاشة تعديلٍ له (رصيدٌ افتتاحي · تصفير كسور ·
جرد · استحقاق · مصروف مقدّم · إهلاك …) كان الكشف يفتح قيده في «القيود
اليومية» ثم يُرفض حفظه: «ليس قيداً يدوياً — يُعدَّل من شاشته» — ولا شاشة.
وفواقد الورشة ورواتب العمال وفاتورة المشتريات العادية كانت تنتهي بمثلها
مع أن لها شاشات.

الآن سؤالٌ واحد يجيب عنه موضعٌ واحد (`resolve`):

  · **له شاشته** ← تُفتح بالمستند معبّأً (الفواتير · السندات · الوارد ·
    التسكير · المشتريات · الفواقد · الرواتب · الصب …).
  · **قيدٌ أنشأه النظام بلا شاشة إدخال** ← يُفتح القيد نفسه ويُحفظ **في
    مكانه** (`save`): برقمه ووقته ومصدره، ويتبعه مستنده المرتبط (عكس
    الاستحقاق · مبلغ المصروف المقدّم · فرق الجرد · سطر الراتب …) فلا
    يفترق الدفتر عن الشاشة التي صدر منها.
  · **ما لا يُعدَّل نظاماً أو يحسبه النظام** (الفاتورة الضريبية · إقفال
    السنة) ← يُقال ذلك قبل فتحه، ومعه طريق تصحيحه.
"""
from services.audit import log_action

# ما له شاشةٌ تعدّله — والباقي يُعدَّل قيده نفسه (المفتاح `ENTRY`)
SCREENS = ("invoices", "vouchers", "work_orders", "fixing_ops", "purchases",
           "set_purchases", "mfg_salaries", "workshop_losses", "melting_ops")
ENTRY = "entry"
GOLD_EPS, CASH_EPS = 0.0005, 0.005

TAX_MSG = ("هذه {what} — لا تُعدَّل بعد إصدارها، كما تشترط هيئة الزكاة"
           " والضريبة والجمارك.\n\nلتصحيحها أصدر {how}: يعكس مبالغها"
           " وضريبتها ويشير إليها، وتبقى هي برقمها.")
YEAR_MSG = ("هذا قيد {what} — يحسبه النظام من أرصدة السنة كلها، فتعديل مبلغٍ"
            " فيه وحده يُفسد الأرصدة.\n\nللتصحيح: احذفه، صحّح العملية"
            " الأصلية، ثم أعد الإقفال من شاشة «الإقفال السنوي».")


def _row(conn, table, rid):
    try:
        r = conn.execute(f"SELECT * FROM {table} WHERE id=?",
                         (rid,)).fetchone() if rid else None
    except Exception:                                # noqa: BLE001
        return None
    return dict(r) if r else None


def label_of(conn, e):
    """اسم العملية كما يظهر في الكشف: «رصيد افتتاحي OB-00001»."""
    from models import journal
    no, name = journal._doc_info(conn, e["source_table"], e["source_id"], {})
    return f"{name} {no or e['doc_no'] or '#%s' % e['id']}".strip()


def resolve(conn, src=None, sid=None, eid=None):
    """أين تُعدَّل هذه العملية؟ يعيد (المفتاح، معرّف المستند، رقم القيد).

    المفتاح جدولُ مستندٍ له شاشته، أو «manual» للقيد اليومي، أو «entry»
    لقيدٍ يُعدَّل نفسه. ويرفع ValueError بسببٍ وطريقِ تصحيحٍ لما لا
    يُعدَّل — قبل أن يُفتح ويكتب المستخدم فيه."""
    from models import fiscal, journal, reversal
    from models.editing import entry_of
    src = src or "manual"
    if not eid and src in ("work_orders", "wo_supply"):
        # الطقم قيدُه قيد دفعته — لا آخر تسويةٍ لوزنه
        src = "work_orders"
        eid = (_row(conn, src, sid) or {}).get("entry_id")
    elif not eid:
        eid = sid if src in ("manual", ENTRY) else entry_of(conn, src, sid)
    e = conn.execute("SELECT * FROM journal_entries WHERE id=?",
                     (int(eid or 0),)).fetchone()
    if not e:
        # بطاقة طقمٍ بلا قيد (وزنه من بطاقته) — شاشتها كما كانت
        if src in ("wo_adjust",) + SCREENS and _row(
                conn, "work_orders" if src == "wo_adjust" else src, sid):
            return src, sid, None
        raise ValueError("العملية غير موجودة أو حُذفت — حدّث الكشف")
    if e["is_deleted"]:
        raise ValueError("هذه العملية محذوفة — حدّث الكشف")
    eid = e["id"]
    # القيد هو الفيصل لا ما مرّره السطر (قيد التسوية يحمل مصدر التوريد)
    src, sid = e["source_table"] or "manual", e["source_id"]
    reversal.assert_editable(conn, eid)
    fiscal.assert_open(conn, e["entry_date"])
    if src == "manual":
        return "manual", eid, eid
    if journal.is_wo_adjust(src, e["description"]) or \
            journal.is_wo_adjust(src, e["user_note"]):
        wo = _row(conn, "work_orders", sid)
        if wo and wo["is_deleted"]:
            raise ValueError(
                f"الطقم {wo['work_order_no']} محذوف — احذف عملية حذفه فيعود"
                " إلى الخزنة، ثم عدّل وزنه.")
        if wo:
            return "wo_adjust", sid, eid
        return ENTRY, eid, eid
    if src in ("tax_sales", "tax_debit_notes"):
        r = _row(conn, src, sid) or {}
        kind = r.get("kind")
        raise ValueError(TAX_MSG.format(
            what=("إشعارٌ ضريبي" if src == "tax_debit_notes"
                  or kind in ("credit", "debit") else "فاتورةٌ ضريبية"),
            how="«إشعاراً دائناً» (مرتجع) من شاشة المبيعات الضريبية"))
    if src == "set_purchases":
        r = _row(conn, src, sid)
        if r and not r.get("plain"):
            raise ValueError(TAX_MSG.format(
                what=("فاتورةُ مشترياتٍ ضريبية" if r["kind"] == "purchase"
                      else "مرتجعُ مشترياتٍ ضريبي"),
                how="«مرتجع مشتريات» من شاشة المشتريات الضريبية"))
    if src in ("year_close", "year_open"):
        raise ValueError(YEAR_MSG.format(
            what="إقفال السنة" if src == "year_close" else "افتتاح السنة"))
    if src == "accrual_rev":
        # عكسُ الاستحقاق يتبع استحقاقه — فيُفتح الأصل وكلاهما يتغيّر
        a = _row(conn, "journal_entries", sid)
        if a and not a["is_deleted"]:
            fiscal.assert_open(conn, a["entry_date"])
            return ENTRY, a["id"], a["id"]
        return ENTRY, eid, eid
    if src in SCREENS:
        r = _row(conn, src, sid)
        # إقفال دورة الصب والعملية القديمة: لا سند لهما في شاشة الصب
        if r and not (src == "melting_ops" and r["kind"] not in
                      ("disbursement", "receipt")):
            return src, sid, eid
    return ENTRY, eid, eid


# ══════════════════════════════════════════════════════════════════
#  حفظ القيد في مكانه
# ══════════════════════════════════════════════════════════════════

def _lines(conn, eid):
    return [dict(r) for r in conn.execute(
        "SELECT * FROM journal_lines WHERE entry_id=? ORDER BY id", (eid,))]


def _net(lines, account_id=None, ids=None):
    """(صافي الذهب، صافي النقد) لحسابٍ في أسطر القيد — المدين موجب."""
    pick = {account_id} if ids is None else set(ids)
    g = c = 0.0
    for ln in lines:
        if ln["account_id"] in pick:
            g += float(ln.get("gold_debit") or 0) - float(
                ln.get("gold_credit") or 0)
            c += float(ln.get("cash_debit") or 0) - float(
                ln.get("cash_credit") or 0)
    return round(g, 3), round(c, 2)


def replace_lines(conn, entry_id, entry_date, lines, username, note=None,
                  description=None):
    """يستبدل أسطر قيدٍ قائم — ومعرّفه ورقمه ووقته ومصدره كما هي.

    تُرحَّل الأسطر الجديدة بـ`post_entry` نفسها (التوازن · قفل الفترة ·
    الحساب المجمَّد والرئيسي · حدّ الائتمان) في قيدٍ مؤقّت ثم تُنقل إلى
    القيد القائم — فلا يُحفظ إلا ما يقبله أي قيدٍ جديد."""
    from models import fiscal, integrity
    from services.accounting_engine import post_entry
    from services.dates import normalize_date
    e = conn.execute("SELECT * FROM journal_entries WHERE id=?",
                     (int(entry_id),)).fetchone()
    if not e or e["is_deleted"]:
        raise ValueError("القيد غير موجود أو محذوف")
    day = normalize_date(entry_date, "تاريخ القيد")
    fiscal.assert_open(conn, e["entry_date"])
    fiscal.assert_open(conn, day)
    note = (e["user_note"] if note is None else str(note).strip()) or ""
    desc = e["description"] if description is None else description
    old_day = str(e["entry_date"] or "")[:10]
    if description is None and day != old_day:
        # وصفٌ داخلي يذكر يومه (قيد افتتاحي — … (2026-01-01))
        desc = (desc or "").replace(old_day, day)
    conn.execute("DELETE FROM journal_lines WHERE entry_id=?", (e["id"],))
    tmp = post_entry(conn, day, desc, lines, username=username, note=note,
                     doc_no=f"~TMP-{e['id']}")
    conn.execute("UPDATE journal_lines SET entry_id=? WHERE entry_id=?",
                 (e["id"], tmp))
    conn.execute("DELETE FROM journal_entries WHERE id=?", (tmp,))
    conn.execute("UPDATE journal_entries SET entry_date=?, user_note=?,"
                 " description=? WHERE id=?", (day, note, desc, e["id"]))
    integrity.mark(conn, e["id"])
    return day


def _same_lines(old, new):
    """أبقيت المبالغ على كل حسابٍ كما هي؟"""
    ids = {x["account_id"] for x in list(old) + list(new)}
    for a in ids:
        (g1, c1), (g2, c2) = _net(old, a), _net(new, a)
        if abs(g1 - g2) > GOLD_EPS or abs(c1 - c2) > CASH_EPS:
            return False
    return True


def _scrap(conn, eid, old, new, karat):
    """حركة صندوق الكسر بعيارها تتبع وزنه في القيد (إن كانت له حركة)."""
    from models.accounts import SCRAP_BOX
    from models.inventory import add_scrap_move
    from models.journal import SCRAP_REF
    from services import gold_math
    moves = {int(r["karat"]): float(r["w"] or 0) for r in conn.execute(
        "SELECT karat, SUM(actual_delta) w FROM scrap_moves WHERE"
        " ref_table=? AND ref_id=? AND is_deleted=0 GROUP BY karat",
        (SCRAP_REF, eid))}
    if not moves:
        return
    ids = [r["id"] for r in conn.execute(
        "SELECT id FROM accounts WHERE code=?", (SCRAP_BOX,))]
    was, now = _net(old, ids=ids)[0], _net(new, ids=ids)[0]
    if abs(was - now) < GOLD_EPS:
        return
    if abs(now) < GOLD_EPS:
        moves = {}
    elif len(moves) == 1:
        k = next(iter(moves))
        moves = {k: gold_math.from_base_karat(now, k)}
    else:
        # رصيدٌ بعدة أعيرة: الفرق على العيار المختار إن كان منها
        k = int(karat or 0)
        k = k if k in moves else max(moves, key=lambda x: abs(moves[x]))
        moves[k] += gold_math.from_base_karat(round(now - was, 3), k)
    conn.execute("DELETE FROM scrap_moves WHERE ref_table=? AND ref_id=?",
                 (SCRAP_REF, eid))
    for k, w in moves.items():
        if abs(w) >= GOLD_EPS:
            add_scrap_move(conn, k, round(w, 3), SCRAP_REF, eid)


# ── ما يتبع القيد من مستندات ──
def _follow_stocktake(conn, e, old, new, day, note, username):
    st = _row(conn, "stocktakes", e["source_id"])
    if not st:
        return
    if st["mode"] == "itemized":
        def out(ls):
            return {a: round(sum(float(x.get("gold_credit") or 0) for x in ls
                                 if x["account_id"] == a), 3)
                    for a in {x["account_id"] for x in ls}
                    if any(float(x.get("gold_credit") or 0) for x in ls
                           if x["account_id"] == a)}
        if out(old) != out(new):
            raise ValueError(
                "وزن هذا الجرد هو وزن الأطقم المفقودة نفسها — لا يُكتب باليد."
                "\nاحذف عملية الجرد فتعود الأطقم، ثم أعد الجرد.")
        conn.execute("UPDATE stocktakes SET stocktake_date=?, notes=? WHERE"
                     " id=?", (day, note, st["id"]))
        return
    if not any(x["account_id"] == st["account_id"] for x in new):
        raise ValueError("أبقِ الحساب المجرود في القيد — أو احذف العملية"
                         " وأعد جرد الحساب الآخر.")
    diff = _net(new, st["account_id"])[0]
    book = float(st["ledger_value"] or 0)
    actual = round(book + diff, 3)
    conn.execute(
        "UPDATE stocktakes SET stocktake_date=?, notes=?, diff=?,"
        " actual_value=? WHERE id=?", (day, note, diff, actual, st["id"]))
    # بيان السطر يذكر الوزن الفعلي («عجز جرد — دفتري 80 فعلي 60»)
    from services import numfmt as _nf
    for x in new:
        if " جرد — دفتري " in str(x["line_desc"] or ""):
            conn.execute(
                "UPDATE journal_lines SET line_desc=? WHERE id=?",
                (f"{'عجز' if diff < 0 else 'زيادة'} جرد — دفتري"
                 f" {_nf.f2(book, sep=False)} فعلي"
                 f" {_nf.f2(actual, sep=False)}", x["id"]))


def _follow_accrual(conn, e, old, new, day, note, username):
    """عكس الاستحقاق مرآةُ أصله — ويبقى بعده بيومٍ على الأقل."""
    import datetime as dt
    side = {"gold_debit": "gold_credit", "gold_credit": "gold_debit",
            "cash_debit": "cash_credit", "cash_credit": "cash_debit"}
    for r in conn.execute(
            "SELECT * FROM journal_entries WHERE source_table='accrual_rev'"
            " AND source_id=? AND is_deleted=0", (e["id"],)).fetchall():
        old_next = (dt.date.fromisoformat(str(e["entry_date"])[:10])
                    + dt.timedelta(days=1)).isoformat()
        nxt = (dt.date.fromisoformat(day) + dt.timedelta(days=1)).isoformat()
        rday = str(r["entry_date"])[:10]
        rday = nxt if rday == old_next or rday <= day else rday
        desc = next((x["line_desc"] for x in _lines(conn, r["id"])), "")
        replace_lines(conn, r["id"], rday, [
            {"account_id": x["account_id"], "line_desc": desc,
             **{side[k]: x.get(k) or 0 for k in side}} for x in new],
            username)


def _follow_prepaid(conn, e, old, new, day, note, username):
    from models import period_end
    from models.accounts import acc_id
    p = _row(conn, "prepaid_items", e["source_id"])
    if not p:
        return
    amount = _net(new, acc_id(conn, "1980"))[1]
    done = period_end._amortized(conn, p["id"])
    if amount <= 0:
        raise ValueError("أبقِ «مصروفات مدفوعة مقدماً» مديناً بمبلغ المصروف")
    if amount + CASH_EPS < done:
        raise ValueError(f"أُطفئ من هذا المصروف {done:,.2f} ريال — لا يصير"
                         " مبلغه أقل منها. احذف قيود إطفائه أولاً.")
    start = p["start_date"]
    if str(start)[:10] == str(e["entry_date"])[:10]:
        start = day
    exp = p["expense_account_id"]
    if p["mode"] == "reclass":
        # نُقل من مصروفه: الطرف الدائن هو حساب المصروف الذي يُطفأ عليه
        cr = [x["account_id"] for x in new if float(x.get("cash_credit")
                                                    or 0) > 0]
        exp = cr[0] if len(set(cr)) == 1 else exp
    conn.execute("UPDATE prepaid_items SET amount=?, start_date=?,"
                 " expense_account_id=? WHERE id=?",
                 (amount, start, exp, p["id"]))


def _follow_depreciation(conn, e, old, new, day, note, username):
    """مجموع الإهلاك يتوزّع على أصوله بنسبتها — فالدفتر يطابق سجلّها."""
    run = conn.execute("SELECT * FROM depreciation_runs WHERE entry_id=?",
                       (e["id"],)).fetchone()
    if not run:
        return
    total = round(sum(float(x.get("cash_debit") or 0) for x in new), 2)
    was = round(float(run["total"] or 0), 2)
    if abs(total - was) < CASH_EPS:
        return
    rows = conn.execute("SELECT * FROM depreciation_lines WHERE run_id=?"
                        " ORDER BY amount DESC, id", (run["id"],)).fetchall()
    parts = [round(float(r["amount"] or 0) * total / was, 2) for r in rows] \
        if was else []
    if parts:
        parts[0] = round(parts[0] + total - sum(parts), 2)
    for r, a in zip(rows, parts):
        conn.execute("UPDATE depreciation_lines SET amount=? WHERE id=?",
                     (a, r["id"]))
    conn.execute("UPDATE depreciation_runs SET total=? WHERE id=?",
                 (total, run["id"]))


def _follow_payroll(conn, e, old, new, day, note, username):
    from models import payroll
    for r in conn.execute("SELECT * FROM payroll_ledger WHERE entry_id=? AND"
                          " is_deleted=0", (e["id"],)).fetchall():
        acc = payroll.advance_account_id(conn, r["employee_id"])
        was, now = _net(old, acc)[1], _net(new, acc)[1]
        if abs(was) < CASH_EPS and abs(now) < CASH_EPS:
            continue                    # صرفٌ كله سلفٌ مخصومة — لا سطر له
        if not any(x["account_id"] == acc for x in new):
            raise ValueError("أبقِ حساب الموظف في القيد — ولنقله لموظفٍ آخر"
                             " احذف العملية وسجّلها عليه.")
        if (now > 0) != (was > 0):
            raise ValueError("أبقِ حساب الموظف في طرفه (مدين/دائن) كما كان")
        amt = round(float(r["amount"] or 0) + abs(now) - abs(was), 2)
        conn.execute("UPDATE payroll_ledger SET amount=?, notes=? WHERE id=?",
                     (amt, note or r["notes"] or "", r["id"]))
        if r["kind"] == "advance" and \
                payroll.advance_outstanding(conn, r["employee_id"]) < -CASH_EPS:
            raise ValueError("خُصم من هذه السلفة أكثر من مبلغها الجديد ضمن"
                             " صرف الرواتب — احذف قيد الصرف أولاً")


def _follow_melting(conn, e, old, new, day, note, username):
    op = _row(conn, "melting_ops", e["source_id"])
    if not op:
        return
    if op["kind"] != "close":
        if not _same_lines(old, new):
            raise ValueError("عملية صهرٍ بالنسخة السابقة: يُعدَّل تاريخها"
                             " وبيانها وحدهما.\nولتصحيح الوزن احذفها وأعد"
                             " إدخالها.")
        w = op["equiv18"]
    else:
        from models.accounts import acc_id
        from models.melting import REFINING
        w = -_net(new, acc_id(conn, REFINING))[0]
    conn.execute("UPDATE melting_ops SET op_date=?, notes=?, equiv18=? WHERE"
                 " id=?", (day, note, w, op["id"]))


def _follow_shrinkage(conn, e, old, new, day, note, username):
    """تسوية الفاقد الشهرية: شاشتها تقيّد على «فواقد قسم التصنيع» وقد صار
    رئيسياً لا يُرحَّل عليه — فقيدُها يُفتح ويُختار له حسابٌ فرعي."""
    w = round(sum(float(x.get("gold_debit") or 0) for x in new), 3)
    if w <= 0:
        raise ValueError("أدخل وزن الفاقد بالجرام")
    conn.execute("UPDATE shrinkage_ops SET op_date=?, notes=?, weight=? WHERE"
                 " id=?", (day, note, w, e["source_id"]))


_FOLLOW = {"stocktakes": _follow_stocktake, "accrual": _follow_accrual,
           "prepaid": _follow_prepaid, "depreciation": _follow_depreciation,
           "payroll_ledger": _follow_payroll, "melting_ops": _follow_melting,
           "shrinkage_ops": _follow_shrinkage}


def _fresh_desc(old, new):
    """بيان سطرٍ يذكر وزنه بعياراته لا يبقى بعد تغيّر الوزن."""
    from models.closing import OPENING_KARATS_PREFIX as PRE
    kept = {(x["account_id"], x["line_desc"], _net([x], x["account_id"])[0])
            for x in old}
    for ln in new:
        d = str(ln.get("line_desc") or "")
        if d.startswith(PRE) and (ln["account_id"], d, _net(
                [ln], ln["account_id"])[0]) not in kept:
            ln["line_desc"] = "رصيد افتتاحي"


def save(conn, entry_id, entry_date, lines, note, username, karat=None):
    """يحفظ تعديل قيدٍ أنشأه النظام — في مكانه، ومعه ما يتبعه."""
    from services import desk_guard
    desk_guard.require(conn, "تعديل المستندات")
    key, _id, eid = resolve(conn, ENTRY, entry_id, entry_id)
    if key != ENTRY or eid != int(entry_id):
        raise ValueError("هذه العملية لها شاشتها — افتحها من «تعديل»")
    from models import doc_edits
    e = conn.execute("SELECT * FROM journal_entries WHERE id=?",
                     (eid,)).fetchone()
    src, sid = e["source_table"], e["source_id"]
    before = doc_edits.totals(conn, eid)
    html = doc_edits.capture(conn, src, sid, eid)
    old = _lines(conn, eid)
    lines = [dict(x) for x in lines]
    _fresh_desc(old, lines)
    day = replace_lines(conn, eid, entry_date, lines, username, note=note)
    new = _lines(conn, eid)
    note = str(note or "").strip()
    if src in _FOLLOW:
        _FOLLOW[src](conn, e, old, new, day, note, username)
    _scrap(conn, eid, old, new, karat)
    name = label_of(conn, e)
    moved = (f" · التاريخ {str(e['entry_date'])[:10]} ← {day}"
             if day != str(e["entry_date"])[:10] else "")
    log_action(conn, username, "update", src, sid or eid,
               f"تعديل {name} في مكانه{moved}")
    doc_edits.record(conn, src, sid or eid, username, before,
                     doc_no=e["doc_no"] or "", entry_id=eid, kind="inplace",
                     before_html=html, note=moved.strip(" ·"))
    return {"entry_id": eid, "doc_no": e["doc_no"], "label": name,
            "date": day, "in_place": True}
