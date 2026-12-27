# -*- coding: utf-8 -*-
"""محرك التعديل الشامل (Universal Edit).

أي عملية في النظام تُعدَّل بنفس الآلية المحاسبية الآمنة، داخل **معاملة
واحدة** لا تتجزأ:

  1. عكس أثر المستند القديم بالكامل — القيود اليومية وحركات المخازن
     وصناديق الكسر وحالات الأطقم — عبر نفس محرك العكس المركزي المستخدم
     في الحذف (`services.audit.reverse_entry`)، فلا يوجد منطق عكس
     مزدوج يمكن أن يتعارض.
  2. تحويل المستند القديم إلى «ملغى» مع بقاء أثره صفراً، حفاظاً على
     سلامة التتابع الرقمي وإمكانية التتبع الرقابي.
  3. ترحيل المستند الجديد بقيده المحاسبي الجديد.
  4. تسجيل التعديل في سجل التتبع (Audit Trail) رابطاً القديم بالجديد.

النتيجة: دفتر الأستاذ العام والأستاذ المساعد يتحدثان فوراً ويبقى
الميزانان (الوزني والنقدي) متوازنين، لأن القيد الجديد يمر من نفس
`post_entry` الذي يرفض أي قيد غير متوازن.
"""
from models import integrity
from services.audit import log_action, reverse_entry

# المستندات القابلة للتعديل ومسمياتها والشاشة التي تُفتح لتعديلها
EDITABLE = {
    "invoices": ("فاتورة مبيعات/مرتجع", "sales"),
    "vouchers": ("سند قبض/صرف", "vouchers"),
    "work_orders": ("توريد/إنتاج", "wo_supply"),
    "wo_adjust": ("تسوية وزن طقم", "wo_adjust"),
    "melting_ops": ("عملية صهر", "melting"),
    "fixing_ops": ("عملية تسكير", "fixing"),
    "shrinkage_ops": ("تسوية فاقد", "shrinkage"),
    "purchases": ("فاتورة مشتريات", "purchases"),
    "manual": ("قيد يومية يدوي", "journal"),
    "mfg_salaries": ("رواتب العمال والإدارة", "mfg_costs"),
    "payroll": ("رواتب الموظفين", "payroll"),
}


def entry_of(conn, source_table, source_id):
    """رقم القيد المرتبط بمستند معيّن (غير المحذوف)."""
    row = conn.execute(
        "SELECT id FROM journal_entries WHERE source_table=? AND source_id=?"
        " AND is_deleted=0 ORDER BY id DESC LIMIT 1",
        (source_table, source_id)).fetchone()
    return row["id"] if row else None


def void_for_edit(conn, entry_id, username, note=""):
    """يعكس أثر المستند القديم ويلغيه تمهيداً لترحيل نسخته المعدَّلة.

    يُستدعى **داخل** نفس معاملة الحفظ الجديدة، فإن فشل الترحيل الجديد
    لأي سبب (قيد غير متوازن، رصيد غير كافٍ...) تُلغى المعاملة كلها
    ويعود المستند القديم كما كان دون أي أثر جانبي."""
    # 5.9: رمز المدير — التعديل والحذف في البرنامج مقفلان به
    from services import desk_guard
    desk_guard.require(conn, "تعديل المستندات")
    e = conn.execute("SELECT * FROM journal_entries WHERE id=?",
                     (entry_id,)).fetchone()
    if not e:
        raise ValueError("القيد الأصلي غير موجود")
    if e["is_deleted"]:
        raise ValueError("القيد الأصلي محذوف — لا يمكن تعديله")
    from models import reversal
    reversal.assert_editable(conn, entry_id)
    # قيمةُ المستند تُلتقط **قبل** العكس — بعده لا يبقى منها شيء
    from models import doc_edits
    _manual = (e["source_table"] or "manual") == "manual"
    # 5.12.96: القيد اليدوي لا مستند له غير قيده — فيُعرَّف به، وإلا لم
    # يجده `finish` وبقيت قيمتُه «بعد التعديل» صفراً في «من عدّل ماذا»
    doc_edits.begin(conn, e["source_table"] or "manual",
                    e["source_id"] or (e["id"] if _manual else None),
                    username, entry_id, doc_no=e["doc_no"] or "",
                    kind="repost",
                    note=note)
    reverse_entry(conn, entry_id, username)
    log_action(conn, username, "edit_void", e["source_table"], e["source_id"],
              f"إلغاء تمهيداً للتعديل — قيد {entry_id} {note}")
    return {"old_entry_id": entry_id, "source_table": e["source_table"],
            "source_id": e["source_id"]}


def log_edit(conn, username, source_table, old_id, new_id, new_entry_id):
    """يسجّل اكتمال التعديل في سجل التتبع رابطاً القديم بالجديد."""
    log_action(conn, username, "edit", source_table, new_id,
              f"تعديل: حلّ محل السجل رقم {old_id} — القيد الجديد "
              f"{new_entry_id}")
    # ويُقفل سطر «من عدّل ماذا» بقيمة المستند بعد التعديل، فيصير
    # الفرقُ رقماً محفوظاً لا نصّاً يُحلَّل
    from models import doc_edits
    doc_edits.finish(conn, source_table, old_id, new_entry_id, new_id)


# ══════════════════════════════════════════════════════════════════
#  5.12.96 — هويّة المستند تبقى بعد التعديل
# ------------------------------------------------------------------
#  الوقت واليوم ورقم السند هي هويّة العملية: التعديل يصحّح بياناتها ولا
#  يجعلها عمليةً جديدة. فما يُعاد ترحيله (المشتريات النقدية · القيد اليومي
#  · التسكير · الفاقد · الصب · الرواتب · الفواتير العادية) يرث من سلفه:
#  رقمه، ووقت تسجيله ومن سجّله، وموضعه في الكشوف. ويومُه يتغيّر إن غيّره
#  المستخدم وحده. ومن عدّل ومتى محفوظٌ في «من عدّل ماذا».
# ══════════════════════════════════════════════════════════════════

# جدول المستند ← عمود رقمه (ما ليس هنا رقمُه رقمُ قيده)
NUMBERED = {"invoices": "invoice_no", "vouchers": "voucher_no",
            "purchases": "purchase_no", "fixing_ops": "op_no",
            "melting_ops": "op_no", "shrinkage_ops": "op_no",
            "set_purchases": "doc_no"}


def _free_number(conn, table, rec_id, entry_id):
    """يُحرِّر رقم المستند الملغى ليأخذه بديله — ويعيده (أو "" إن لم يكن
    من أرقام الدفاتر أو سبق تحريره)."""
    from models import numbering
    col = NUMBERED.get(table or "")
    no = ""
    if col and rec_id:
        r = conn.execute(f"SELECT {col} v FROM {table} WHERE id=?",
                         (rec_id,)).fetchone()
        no = (r["v"] if r else "") or ""
    if not no:
        no = conn.execute("SELECT doc_no FROM journal_entries WHERE id=?",
                          (entry_id,)).fetchone()["doc_no"] or ""
    if not numbering.split_no(no):
        return ""
    if col and rec_id:
        conn.execute(f"UPDATE {table} SET {col}=? WHERE id=?",
                     (numbering.retire_name(no, rec_id), rec_id))
    conn.execute("UPDATE journal_entries SET doc_no=? WHERE id=?",
                 (numbering.retire_name(no, rec_id or entry_id), entry_id))
    integrity.mark(conn, entry_id)
    return no


def inherit(conn, old_entry, new_entry, table=None, old_id=None, new_id=None):
    """البديل يرث وقت تسجيل سلفه ومن سجّله وموضعه في كشوف يومه."""
    if not (old_entry and new_entry):
        return
    o = conn.execute("SELECT COALESCE(sort_key, id) k, created_at c,"
                     " created_by u FROM journal_entries WHERE id=?",
                     (old_entry,)).fetchone()
    if not o:
        return
    conn.execute(
        "UPDATE journal_entries SET sort_key=?,"
        " created_at=COALESCE(NULLIF(?,''), created_at),"
        " created_by=COALESCE(NULLIF(?,''), created_by) WHERE id=?",
        (o["k"], o["c"], o["u"], new_entry))
    if table in NUMBERED and old_id and new_id:
        d = conn.execute(f"SELECT created_at c, created_by u FROM {table}"
                         " WHERE id=?", (old_id,)).fetchone()
        if d:
            conn.execute(
                f"UPDATE {table} SET"
                " created_at=COALESCE(NULLIF(?,''), created_at),"
                " created_by=COALESCE(NULLIF(?,''), created_by) WHERE id=?",
                (d["c"], d["u"], new_id))


def repost(conn, entry_id, username, create_fn, *args, **kwargs):
    """الغلاف العام: عكس القديم ثم ترحيل الجديد بدالة الإنشاء الأصلية —
    برقمه ووقته وموضعه (5.12.96).

    مثال:
        repost(conn, eid, user, vouchers.create_voucher, "receipt", ...)
    """
    from models import numbering
    info = void_for_edit(conn, entry_id, username)
    table, old_id = info["source_table"], info["source_id"]
    no = _free_number(conn, table, old_id, entry_id)
    with numbering.keeping(no) as kept:
        res = create_fn(conn, *args, **kwargs)
    if no and not kept["used"]:
        # تغيّر نوع المستند فأخذ رقمه من دفتر نوعه (مشتريات ← مرتجع):
        # رقمه السابق للمستند التالي من نوعه، فلا تبقى فجوة
        numbering.release(conn, no, username)
    new_id = res.get("id") if isinstance(res, dict) else None
    new_entry = res.get("entry_id") if isinstance(res, dict) else None
    inherit(conn, entry_id, new_entry, table, old_id, new_id)
    log_edit(conn, username, table, old_id, new_id, new_entry)
    if isinstance(res, dict):
        res["replaced_id"] = info["source_id"]
        res["replaced_entry_id"] = info["old_entry_id"]
    return res


def repost_manual(conn, entry_id, entry_date, description, lines, username,
                  karat=None):
    """تعديل قيد يومية يدوي **برقمه نفسه** (5.7.0).

    يُعكس القديم ويُلغى (`void_for_edit`) ثم يُرحَّل الجديد بالرقم ذاته —
    والقديم يُعاد تسميته (`…·محذوف·<معرّفه>`) فلا يتكرّر الرقم ولا تبقى
    فجوة. ويرث الجديد موضع القديم في الكشوف (مفتاح الترتيب)."""
    from models import numbering
    from services.accounting_engine import post_entry
    if not str(description or "").strip():
        raise ValueError("أدخل بيان القيد")
    old = conn.execute("SELECT * FROM journal_entries WHERE id=?",
                       (int(entry_id),)).fetchone()
    if not old:
        raise ValueError("القيد الأصلي غير موجود")
    if old["source_table"] not in (None, "", "manual"):
        raise ValueError("ليس قيداً يدوياً — يُعدَّل من شاشته")
    no = old["doc_no"] or ""
    void_for_edit(conn, old["id"], username)
    if no and numbering.RETIRED not in no:
        conn.execute("UPDATE journal_entries SET doc_no=? WHERE id=?",
                     (numbering.retire_name(no, old["id"]), old["id"]))
        integrity.mark(conn, old["id"])
    else:
        no = None
    desc = str(description).strip()
    eid = post_entry(conn, entry_date, desc, lines, source_table="manual",
                     username=username, note=desc, doc_no=no)
    inherit(conn, old["id"], eid)
    # 5.12.59: عيار الذهب المُدخل ينتقل مع القيد المعدَّل
    from models import journal as _jr
    _jr.set_entry_karat(conn, eid, karat)
    _jr.sync_entry_scrap(conn, eid, karat)
    log_edit(conn, username, "manual", old["id"], eid, eid)
    return eid


def repost_plain(conn, entry_id, username, create_fn):
    """5.12.96 — تعديل فاتورةٍ عادية من شاشتَي المبيعات والمشتريات الضريبية:
    تُحذف الأصل (تعود أطقمها أو تخرج) وتُرحَّل المعدّلة **برقمها ووقتها**
    وموضعها — في معاملةٍ واحدة. و`create_fn(conn)` يعيد {id, entry_id}.

    والحذف هنا خطوةٌ من التعديل لا حذفٌ من المستخدم: فلا تظهر النسخة
    السابقة في «السندات المحذوفة» (استعادتُها تُكرّر الفاتورة)."""
    from models import doc_delete, doc_edits, numbering
    e = conn.execute("SELECT * FROM journal_entries WHERE id=?",
                     (int(entry_id),)).fetchone()
    if not e:
        raise ValueError("القيد الأصلي غير موجود")
    table, old_id = e["source_table"], e["source_id"]
    doc_edits.begin(conn, table, old_id, username, e["id"],
                    doc_no=e["doc_no"] or "", kind="repost")
    no = doc_delete.delete(conn, e["id"], username, for_edit=True)["no"]
    with numbering.keeping(no):
        res = create_fn(conn)
    inherit(conn, e["id"], res.get("entry_id"), table, old_id, res.get("id"))
    if table == "invoices":
        # وقتُ الفاتورة عاد إلى أصله: موضعها في سلسلة أطقمها كذلك
        from models import wo_moves
        wo_moves.resync(conn, doc_delete._invoice_wos(conn, res["id"]),
                        username)
    log_edit(conn, username, table, old_id, res.get("id"),
             res.get("entry_id"))
    return res


def load_document(conn, source_table, source_id):
    """يجلب بيانات المستند لتعبئة شاشته عند التعديل."""
    # اسم الجدول يُركَّب في نص SQL ولا يمكن تمريره كوسيط، فلا يُقبل
    # إلا من قائمة المستندات القابلة للتعديل. المصدر اليوم هو عمود
    # `source_table` الذي يكتبه النظام بنفسه، لكن حصر القيمة هنا
    # يجعل الأمان خاصيةً في الكود لا افتراضاً عن مُدخلاته.
    if source_table not in EDITABLE:
        raise ValueError(f"نوع مستند غير مدعوم للتعديل: {source_table}")
    table = {"manual": "journal_entries"}.get(source_table, source_table)
    if source_table == "manual":
        e = conn.execute("SELECT * FROM journal_entries WHERE id=?",
                         (source_id,)).fetchone()
        if not e:
            return None
        lines = conn.execute(
            "SELECT l.*, a.code acode, a.name aname FROM journal_lines l"
            " JOIN accounts a ON a.id=l.account_id WHERE l.entry_id=?"
            " ORDER BY l.id", (source_id,)).fetchall()
        return {"entry": e, "lines": lines}
    row = conn.execute(f"SELECT * FROM {table} WHERE id=?",
                       (source_id,)).fetchone()
    return dict(row) if row else None
