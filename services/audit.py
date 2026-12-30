# -*- coding: utf-8 -*-
"""سجل التتبع والحذف المنطقي المركزي (لا DELETE فعلي في النظام)."""
from database.database import db


def log_action(conn, username, action, table_name=None, record_id=None, details=""):
    conn.execute(
        "INSERT INTO audit_log(username,action,table_name,record_id,details)"
        " VALUES(?,?,?,?,?)",
        (username, action, table_name, record_id, details))


def _mark(conn, table, rec_id, username):
    conn.execute(f"UPDATE {table} SET is_deleted=1 WHERE id=?", (rec_id,))
    log_action(conn, username, "soft_delete", table, rec_id, "")


def _advance_outstanding(conn, employee_id):
    r = conn.execute(
        "SELECT COALESCE(SUM(CASE WHEN kind='advance' THEN amount ELSE 0 END),0)"
        " - COALESCE(SUM(CASE WHEN kind='payment' THEN advance_deducted"
        " ELSE 0 END),0) v"
        " FROM payroll_ledger WHERE employee_id=? AND is_deleted=0",
        (employee_id,)).fetchone()
    return round(r["v"], 2)


def _undo_wo_adjust(conn, e, username):
    """يعكس قيد «تسوية وزن طقم» (زيادة · نقص · حذف من شاشته): يعود وزن بطاقته
    — أو يعود الطقم نفسه — كما كان قبلها. يعيد False إن لم يكن القيد تسوية.

    5.12.107: قيد التسوية مصدره `work_orders` كقيد التوريد، فكان حذفه يُعامَل
    حذفَ توريد: يختفي الطقم كله وقيدُ توريده باقٍ."""
    import re
    from models import inventory as inv, wo_moves
    from models.accounts import acc_id
    from services import gold_math
    src, sid, eid = e["source_table"], e["source_id"], e["id"]
    wo = conn.execute("SELECT * FROM work_orders WHERE id=?",
                      (sid,)).fetchone() if sid else None
    if not wo or wo["entry_id"] == eid or conn.execute(
            "SELECT 1 FROM wo_batch_lines WHERE entry_id=? UNION ALL"
            " SELECT 1 FROM work_orders WHERE entry_id=? LIMIT 1",
            (eid, eid)).fetchone():
        return False
    adj = acc_id(conn, inv.ADJUST_ACCOUNT)
    rows = conn.execute("SELECT account_id a, gold_debit-gold_credit g FROM"
                        " journal_lines WHERE entry_id=?", (eid,)).fetchall()
    if src == "work_orders" and all(r["a"] != adj for r in rows):
        return False
    if src == "work_orders":
        diff = -round(sum(r["g"] for r in rows if r["a"] == adj), 3)
    else:
        from models import stock_home
        home = stock_home.home_account(conn, wo)
        diff = round(sum(r["g"] for r in rows if r["a"] == home), 3)
    no, desc = wo["work_order_no"], e["description"] or ""
    if desc.startswith("فرق وزن توريد"):
        raise ValueError(f"فرق وزن توريد الطقم {no} تابعٌ لتعديل توريده —"
                         " صحّح الوزن من «الوارد من التصنيع»")
    newer = conn.execute(
        "SELECT j.id FROM journal_entries j WHERE j.is_deleted=0 AND j.id>?"
        " AND j.source_id=? AND j.source_table IN ('work_orders','wo_adjust')"
        " AND NOT EXISTS (SELECT 1 FROM wo_batch_lines b WHERE"
        " b.entry_id=j.id) AND NOT EXISTS (SELECT 1 FROM work_orders w WHERE"
        " w.entry_id=j.id) LIMIT 1", (eid, sid)).fetchone()
    if newer:
        raise ValueError(f"على الطقم {no} تسويةٌ أحدث من هذه — احذفها أولاً")
    if desc.startswith("حذف "):
        if conn.execute("SELECT 1 FROM work_orders WHERE work_order_no=? AND"
                        " is_deleted=0 AND id<>?", (no, sid)).fetchone():
            raise ValueError(f"الباركود {no} صار لطقمٍ آخر — لا يعود الطقم"
                             " المحذوف برقمه")
        conn.execute("UPDATE work_orders SET is_deleted=0 WHERE id=?", (sid,))
        what = f"عاد الطقم {no} إلى الخزنة"
    else:
        if wo["is_deleted"]:
            raise ValueError(f"الطقم {no} محذوف — احذف عملية حذفه أولاً")
        if wo["status"] != "in_stock" and not wo_moves.numeric():
            raise ValueError(f"الطقم {no} خرج بفاتورةٍ بعد هذه التسوية —"
                             " احذف فاتورته أولاً")
        rate = wo["discount_rate"]
        g, s, b = (round(float(wo["gold_weight"] or 0) - diff, 3),
                   float(wo["small_stones"] or 0),
                   float(wo["big_stones"] or 0))
        # أوزانه قبل التسوية كما حُفظت معها — وإلا فالفرق كله من ذهبه
        a = conn.execute(
            "SELECT details FROM audit_log WHERE action='adjust' AND"
            " table_name='work_orders' AND record_id=? AND details LIKE ?"
            " ORDER BY id DESC LIMIT 1", (sid, f"%| قيد {eid} |%")).fetchone()
        m = re.search(r"كان ([\d.]+)/([\d.]+)/([\d.]+)",
                      a["details"] if a else "")
        if m:
            # ما لم يتغيّر وزنه بعدها بطريقٍ آخر (تعديل توريده): فيُنزَع
            # فرقُ هذه التسوية وحده ويبقى ما بعدها
            old = tuple(float(x) for x in m.groups())
            want = float(wo["registered_weight"] or 0) - diff
            if abs(gold_math.registered_weight(*old, rate) - want) < .0015:
                g, s, b = old
        if g < 0 or g + s + b <= 0:
            raise ValueError(f"وزن الطقم {no} تغيّر بعد هذه التسوية — صحّحه"
                             " من بطاقته في لوحة التحكم")
        stand = gold_math.standing_gold(g, s, b)
        # 5.12.115: تسويةٌ صارت «خارج الخزنة» بتغيّر الحركات قبلها — نقلُ
        # فرقها إلى 1250 يُلغى معها
        wo_moves.ensure_edits(conn)
        if conn.execute("SELECT 1 FROM wo_weight_edits WHERE work_order_id=?"
                        " AND entry_id=? AND inside=0", (sid, eid)).fetchone():
            wo_moves.void_outside(conn, wo, diff, e["entry_date"], username)
        conn.execute("DELETE FROM wo_weight_edits WHERE work_order_id=? AND"
                     " entry_id=?", (sid, eid))
        conn.execute(
            "UPDATE work_orders SET gold_weight=?, small_stones=?,"
            " big_stones=?, stones_after_discount=?, standing_gold=?,"
            " gross_weight=?, stones_weight=?, registered_weight=?,"
            " item_type=? WHERE id=?",
            (g, s, b, gold_math.stones_after_discount(b, rate), stand, stand,
             round(s + b, 3), gold_math.registered_weight(g, s, b, rate),
             inv.classify_item(no, g, s, b), sid))
        what = f"عاد وزن الطقم {no} كما كان قبل التسوية"
    wo_moves.resync(conn, [sid], username)
    log_action(conn, username, "adjust_undo", "work_orders", sid,
               f"{what} | حذف القيد {eid}")
    return True


def _undo_linked(conn, e, username):
    """ما يتبع قيوداً لا مستند لها في جداول المستندات (5.12.107) — كان يبقى
    بعد حذف قيده: سند الفاقد، وشهر الإهلاك، والمصروف المقدّم، وعكس
    الاستحقاق، وزوج الإغلاق والافتتاح الدفتري."""
    src, sid, eid = e["source_table"], e["source_id"], e["id"]
    if src == "workshop_losses":
        conn.execute("UPDATE workshop_losses SET is_deleted=1 WHERE"
                     " entry_id=?", (eid,))
    elif src == "depreciation":
        # الشهر يعود كأنه لم يُهلَك فيُحسب من جديد
        conn.execute("DELETE FROM depreciation_lines WHERE run_id IN (SELECT"
                     " id FROM depreciation_runs WHERE entry_id=?)", (eid,))
        conn.execute("DELETE FROM depreciation_runs WHERE entry_id=?", (eid,))
    elif src == "prepaid":
        from models import period_end
        if abs(period_end._amortized(conn, sid)) >= 0.005:
            raise ValueError("أُطفئ من هذا المصروف المقدّم جزءٌ بقيود — احذف"
                             " قيود إطفائه أولاً")
        conn.execute("UPDATE prepaid_items SET is_deleted=1 WHERE id=?",
                     (sid,))
    elif src == "accrual":
        _drop_with(conn, conn.execute(
            "SELECT * FROM journal_entries WHERE is_deleted=0 AND"
            " source_table='accrual_rev' AND source_id=?", (eid,)).fetchall(),
            eid, username)
    elif src == "year_open" or (src == "year_close" and (
            e["description"] or "").startswith("إغلاق دفتري")):
        # الإغلاق والافتتاح الدفتري متعاكسان: حذف أحدهما وحده يضاعف
        # الأرصدة أو يصفّرها
        y = int(str(e["entry_date"])[:4]) - (src == "year_open")
        _drop_with(conn, conn.execute(
            "SELECT * FROM journal_entries WHERE is_deleted=0 AND id<>? AND"
            " ((source_table='year_open' AND entry_date=?) OR"
            " (source_table='year_close' AND entry_date=? AND description"
            " LIKE 'إغلاق دفتري%'))",
            (eid, f"{y + 1}-01-01", f"{y}-12-31")).fetchall(), eid, username)


def _drop_with(conn, entries, eid, username):
    """يحذف قيوداً لا تقوم وحدها مع القيد `eid`."""
    from models import fiscal
    for r in entries:
        fiscal.assert_open(conn, r["entry_date"])
        conn.execute(
            "UPDATE journal_entries SET is_deleted=1, deleted_by=?,"
            " deleted_at=datetime('now','localtime') WHERE id=?",
            (username, r["id"]))
        log_action(conn, username, "soft_delete", "journal_entries", r["id"],
                   f"source={r['source_table']}/{r['source_id']} مع القيد"
                   f" {eid}")


def reverse_entry(conn, entry_id: int, username: str) -> str:
    """
    حذف منطقي لقيد ومستنده المصدر مع عكس الآثار الجانبية:
    - فاتورة بيع: تعود الأطقم للمخزون. مرتجع: تعود الأطقم مباعة.
    - سند/صهر: تُلغى حركات صناديق الكسر الفعلية المرتبطة.
    - إنتاج: يُحذف الطقم (يُمنع إن كان مباعاً).
    - رواتب: تُلغى حركات الاستحقاق/السلفة/الصرف المرتبطة بالقيد بضوابط سلامة.
    يعيد وصفاً عربياً لما حدث.
    """
    if True:
        e = conn.execute("SELECT * FROM journal_entries WHERE id=?",
                         (entry_id,)).fetchone()
        if not e:
            raise ValueError("القيد غير موجود")
        if e["is_deleted"]:
            raise ValueError("القيد محذوف مسبقاً")
        # حذف قيد داخل فترة مقفلة يغيّر ميزانيةً سبق اعتمادها تماماً
        # كإضافة قيد جديد فيها — فيخضع للقفل نفسه.
        from models import fiscal
        fiscal.assert_open(conn, e["entry_date"])
        src, sid = e["source_table"], e["source_id"]
        _undo_linked(conn, e, username)

        if src in ("work_orders", "wo_adjust") and _undo_wo_adjust(
                conn, e, username):
            pass
        elif src == "work_orders":
            # القيد قد يكون فردياً (source_id) أو مجمّعاً لدفعة (entry_id
            # مشترك على أكثر من طقم) — نجمع الطرفين لضمان التوافق الرجعي.
            wos = conn.execute(
                "SELECT * FROM work_orders WHERE entry_id=?", (entry_id,)).fetchall()
            if not wos and sid:
                wo = conn.execute("SELECT * FROM work_orders WHERE id=?",
                                  (sid,)).fetchone()
                wos = [wo] if wo else []
            # ══ الرقم التجميعي (4.81) ══ رصيدٌ تراكمي لا قطعة: حذف توريدٍ
            # منه يُنقص رصيده بحصة ذلك التوريد وحدها — لا يحذف السجل كله
            # (فتضيع معه توريداتٌ أخرى ومبيعاته). وكان يُحذف كاملاً إن كان
            # هذا آخر توريدٍ له، ولا يُنقص شيئاً إن كان أقدم.
            bulk = [w for w in wos if w["is_bulk"]]
            wos = [w for w in wos if not w["is_bulk"]]
            shares = {r["wid"]: r["reg"] for r in conn.execute(
                "SELECT l.work_order_id wid, SUM(l.registered_weight) reg"
                " FROM wo_batch_lines l JOIN work_orders w"
                " ON w.id=l.work_order_id AND w.is_bulk=1"
                " WHERE l.entry_id=? GROUP BY l.work_order_id", (entry_id,))}
            for b in bulk:
                if b["id"] not in shares:
                    # توريدٌ قديم بلا سطور: حصته = وزن القيد − أطقمه المفردة
                    tot = conn.execute(
                        "SELECT COALESCE(SUM(gold_debit),0) g FROM journal_lines"
                        " WHERE entry_id=?", (entry_id,)).fetchone()["g"]
                    singles = sum(float(w["registered_weight"] or 0)
                                  for w in wos)
                    shares[b["id"]] = max(0.0, round(tot - singles, 3))
            sold = [w for w in wos if w["status"] == "sold"]
            if sold:
                names = "، ".join(w["work_order_no"] for w in sold)
                raise ValueError(
                    "لا يمكن حذف قيد الإنتاج — الأطقم التالية تم بيعها أو "
                    f"تحويلها: {names} — احذف الفاتورة المرتبطة أولاً")
            # ولا ما بِيع ثم رُدّ: فواتيره قائمة عليه (4.75)
            from models import wo_moves
            wo_moves.assert_deletable(conn, [w["id"] for w in wos])
            wo_moves.assert_no_adjust(conn, [w["id"] for w in wos])
            for w in wos:
                _mark(conn, "work_orders", w["id"], username)
            from models.inventory import adjust_bulk_wo
            for wid, reg in shares.items():
                adjust_bulk_wo(conn, -float(reg or 0), username, wo_id=wid)
                # مرجعُه آخرُ توريدٍ باقٍ له، لا القيد المحذوف
                conn.execute(
                    "UPDATE work_orders SET entry_id=(SELECT MAX(l.entry_id)"
                    " FROM wo_batch_lines l JOIN journal_entries e"
                    " ON e.id=l.entry_id AND e.is_deleted=0"
                    " WHERE l.work_order_id=? AND l.entry_id<>?)"
                    " WHERE id=? AND entry_id=?",
                    (wid, entry_id, wid, entry_id))
                log_action(conn, username, "update", "work_orders", wid,
                           f"حذف توريد تجميعي: −{float(reg or 0):.3f} جم")
            # دفعةٌ ورَدت إلى صندوق الكسر: حذفها يُخرج وزنها من عياره،
            # وإلا بقي الصندوق زائداً بعيارٍ بلا مستندٍ يفسّره.
            conn.execute("UPDATE scrap_moves SET is_deleted=1"
                         " WHERE ref_table='work_orders' AND ref_id=?",
                         (entry_id,))
        elif src == "invoices":
            from models.inventory import adjust_bulk_wo
            from services.fatoora import ledger as _fatoora
            _fatoora.guard_change(conn, "invoices", sid, "حذف")
            inv = conn.execute("SELECT * FROM invoices WHERE id=?", (sid,)).fetchone()
            if inv:
                new_status = "in_stock" if inv["kind"] == "sale" else "sold"
                for it in conn.execute(
                        "SELECT it.*, w.is_bulk FROM invoice_items it"
                        " JOIN work_orders w ON w.id=it.work_order_id"
                        " WHERE invoice_id=?", (sid,)):
                    if it["is_bulk"]:
                        delta = -it["registered_weight"] if inv["kind"] == "sale_return" \
                            else it["registered_weight"]
                        adjust_bulk_wo(conn, delta, username,
                                       wo_id=it["work_order_id"])
                    else:
                        conn.execute("UPDATE work_orders SET status=? WHERE id=?",
                                     (new_status, it["work_order_id"]))
                # فاتورةٌ بيعت من صندوق الكسر: حذفها يُعيد وزنها لعياره،
                # وإلا بقي الصندوق ناقصاً بعيارٍ بلا مستندٍ يفسّره.
                conn.execute("UPDATE scrap_moves SET is_deleted=1"
                             " WHERE ref_table='invoices' AND ref_id=?",
                             (sid,))
                _mark(conn, "invoices", sid, username)
                # 5.12.145: وشراءٌ حُذف: طقمُه إلى الحساب الذي كان فيه
                from models import stock_home
                stock_home.leave_purchase(conn, sid)
                # الحالة من سلسلة الحركة لا من نوع الفاتورة المحذوفة: حذف
                # بيعٍ قديم لطقمٍ رُدّ ثم بِيع ثانيةً لا يعيده للخزنة (4.75)
                from models import wo_moves
                wo_moves.resync(conn, [r[0] for r in conn.execute(
                    "SELECT work_order_id FROM invoice_items"
                    " WHERE invoice_id=?", (sid,))], username)
        elif src == "tax_debit_notes":
            _mark(conn, "tax_debit_notes", sid, username)
        elif src == "set_purchases":
            # 5.5: فاتورة الشراء أدخلت أطقماً الخزنة (وقد تُباع)، ومرتجعها
            # أخرجها — فلا حذف: «مرتجع مشتريات» طريق تصحيح الشراء.
            # 5.12.83: إلا الفاتورة العادية (بلا ضريبة) — تُحذف ما دامت
            # أطقمها في الخزنة بوزنها كله (`set_purchases.undo_plain`)
            sp = conn.execute("SELECT * FROM set_purchases WHERE id=?",
                              (sid,)).fetchone() if sid else None
            if not sp or not dict(sp).get("plain"):
                raise ValueError("مستند المشتريات الضريبية لا يُحذف — لتصحيح"
                                 " الشراء أصدر «مرتجع مشتريات» من شاشة"
                                 " المشتريات الضريبية")
            from models import set_purchases as _spm
            _spm.undo_plain(conn, sp, username)
        elif src == "tax_sales":
            # الفاتورة الضريبية لا تُحذف بعد إصدار مستندها الإلكتروني،
            # ولا فاتورةٌ عليها إشعارٌ دائنٌ قائم قبل حذف إشعارها
            from services.fatoora import ledger as _fatoora
            _fatoora.guard_change(conn, "tax_sales", sid, "حذف")
            dep = conn.execute(
                "SELECT doc_no FROM tax_sales WHERE ref_id=? AND"
                " is_deleted=0", (sid,)).fetchone()
            if dep:
                raise ValueError(f"على الفاتورة إشعارٌ دائن قائم "
                                 f"({dep['doc_no']}) — احذفه أولاً")
            _mark(conn, "tax_sales", sid, username)
        elif src == "vouchers":
            conn.execute("UPDATE scrap_moves SET is_deleted=1"
                         " WHERE ref_table='vouchers' AND ref_id=?", (sid,))
            _mark(conn, "vouchers", sid, username)
        elif src == "melting_ops":
            conn.execute("UPDATE scrap_moves SET is_deleted=1"
                         " WHERE ref_table='melting_ops' AND ref_id=?", (sid,))
            _mark(conn, "melting_ops", sid, username)
        elif src == "fixing_ops":
            _mark(conn, "fixing_ops", sid, username)
        elif src == "shrinkage_ops":
            _mark(conn, "shrinkage_ops", sid, username)
        elif src == "stocktakes":
            st = conn.execute("SELECT * FROM stocktakes WHERE id=?", (sid,)).fetchone()
            if st and st["mode"] == "itemized":
                for ln in conn.execute(
                        "SELECT * FROM stocktake_lines WHERE stocktake_id=?"
                        " AND status='missing'", (sid,)):
                    if ln["work_order_id"]:
                        conn.execute(
                            "UPDATE work_orders SET is_deleted=0 WHERE id=?",
                            (ln["work_order_id"],))
            if st:
                _mark(conn, "stocktakes", sid, username)
        elif src == "purchases":
            p = conn.execute("SELECT * FROM purchases WHERE id=?", (sid,)).fetchone()
            if p and p["asset_id"]:
                _mark(conn, "fixed_assets", p["asset_id"], username)
            # فاتورةٌ بأكثر من أصل (4.48): كل أصلٍ أنشأته أسطرها يُلغى معها
            try:
                for ln in conn.execute(
                        "SELECT DISTINCT asset_id FROM purchase_lines"
                        " WHERE purchase_id=? AND asset_id IS NOT NULL"
                        " AND asset_id<>?", (sid, p["asset_id"] if p
                                              else 0)):
                    _mark(conn, "fixed_assets", ln["asset_id"], username)
            except Exception:       # قاعدةٌ قبل جدول الأسطر
                pass
            if p:
                _mark(conn, "purchases", sid, username)
        elif src == "mfg_salaries":
            # قيد رواتب عمال التصنيع: حذفه يعيد صفوف الشهر «غير مرحّلة»
            # فيمكن إنزال رواتب الشهر نفسه من جديد.
            n = conn.execute(
                "UPDATE mfg_salaries SET is_posted=0, entry_id=NULL"
                " WHERE entry_id=?", (entry_id,)).rowcount
            log_action(conn, username, "unpost", "mfg_salaries", entry_id,
                       f"إلغاء ترحيل رواتب {n} عامل بحذف القيد")
        elif src == "payroll_ledger":
            rows = conn.execute(
                "SELECT * FROM payroll_ledger WHERE entry_id=? AND is_deleted=0",
                (entry_id,)).fetchall()
            for r in rows:
                if r["kind"] == "accrual":
                    paid = conn.execute(
                        "SELECT 1 FROM payroll_ledger WHERE employee_id=?"
                        " AND period=? AND kind='payment' AND is_deleted=0",
                        (r["employee_id"], r["period"])).fetchone()
                    if paid:
                        raise ValueError(
                            "لا يمكن حذف قيد استحقاق فترة تم صرف رواتبها — "
                            "احذف قيد الصرف أولاً")
                elif r["kind"] == "advance":
                    if _advance_outstanding(conn, r["employee_id"]) \
                            - r["amount"] < -0.005:
                        raise ValueError(
                            "لا يمكن حذف سلفة سبق خصمها ضمن صرف رواتب — "
                            "احذف قيد الصرف أولاً")
            conn.execute("UPDATE payroll_ledger SET is_deleted=1"
                         " WHERE entry_id=?", (entry_id,))

        # 5.12.65: القيد اليدوي بعيارٍ على صندوق الكسر حركتُه بعياره مرتبطة
        # بالقيد نفسه — يُحذف القيد فتخرج معه
        conn.execute("UPDATE scrap_moves SET is_deleted=1"
                     " WHERE ref_table='journal_entries' AND ref_id=?",
                     (entry_id,))
        conn.execute(
            "UPDATE journal_entries SET is_deleted=1, deleted_by=?,"
            " deleted_at=datetime('now','localtime') WHERE id=?",
            (username, entry_id))
        log_action(conn, username, "soft_delete", "journal_entries", entry_id,
                   f"source={src}/{sid}")
        return f"تم الحذف المنطقي للقيد رقم {entry_id} وعكس آثاره"


def soft_delete_entry(entry_id: int, username: str) -> str:
    """إلغاء مستند من الشاشات (بمعاملة مستقلة).

    5.2.1: الفواتير والسندات والقيود اليدوية **لا تُحذف**: تُعكس بمستندٍ
    جديد برقمٍ جديد (فاتورة مرتجع لفاتورة بيع، وسند صرف لسند قبض، وقيدٌ
    عكسي لقيد) ويبقى الأول برقمه — فلا فجوة في تسلسل الأرقام
    (`models.reversal`). وما سواها من عمليات داخلية يُلغى بأثره كما كان.
    """
    from models import reversal
    with db() as conn:
        if reversal.supported(conn, entry_id):
            return reversal.reverse(conn, entry_id, username)
    with db() as conn:
        src = conn.execute(
            "SELECT source_table, source_id FROM journal_entries"
            " WHERE id=?", (entry_id,)).fetchone()
        msg = reverse_entry(conn, entry_id, username)
    # ══ صفحة الفاتورة المحذوفة تُعلن إلغاءها ══
    # **بعد إغلاق المعاملة**: الإعلان رفعٌ عبر الإنترنت، وإجراؤه داخل
    # المعاملة يحبس قفل الكتابة. ومن بيده الورقة سيصوّر رمزها يوماً،
    # فصفحةٌ باقية بمضمونها القديم تُوهمه أن فاتورةً ملغاة ما زالت
    # سارية — وهو أخطر من صفحةٍ مفقودة.
    # 5.0: وفي خيطٍ جانبي — الرفع على خيط الواجهة كان يُجمّدها حتى
    # ينتهي (ثماني ثوانٍ لكل محاولة على اتصالٍ بطيء)
    try:
        if src and src["source_table"] == "invoices" and src["source_id"]:
            import threading
            import config
            from services import invoice_share
            threading.Thread(
                target=invoice_share.mark_cancelled,
                args=(src["source_id"], config.COMPANY_NAME),
                daemon=True, name="InvoiceCancelNotice").start()
    except Exception:
        pass          # إعلان الإلغاء لا يُبطل حذفاً تمّ
    return msg
