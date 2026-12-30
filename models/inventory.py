# -*- coding: utf-8 -*-
"""المخازن: خزينة التصنيع، الذهب المشغول (الأطقم)، صناديق الكسر."""
import config
from models.accounts import acc_id
from services import gold_math
from services.accounting_engine import account_balance, post_entry
from services.audit import log_action
from services.barcode_service import generate_work_order_barcode
from services import numfmt as _nf

# ══ صناديق الكسر ══
# الأعيرة 18/21/22 تُرحَّل كلها إلى **حساب واحد** (1310 صندوق الكسر)
# بمكافئ 18 — فكشف حساب واحد يعرض كل العمليات. وعيار 24 (الصافي)
# يبقى منفصلاً لأنه ذهب خام مختلف الطبيعة والتسعير.
SCRAP_ACCOUNT = "1310"           # صندوق الكسر الموحّد (18·21·22·24)
# الصافي 24 دُمج في صندوق الكسر: كلاهما ذهب خام يُوزن ويُصفّى، وفصلهما
# كان يفرض متابعة رصيدين لبضاعة واحدة. الحساب واحد الآن، والتفصيل
# بالعيار يبقى كاملاً في `scrap_moves` — فلا تُفقد أي معلومة.
PURE_ACCOUNT = SCRAP_ACCOUNT

BOX_CODE = {18: SCRAP_ACCOUNT, 21: SCRAP_ACCOUNT, 22: SCRAP_ACCOUNT,
            24: SCRAP_ACCOUNT}
# ══ الأرقام التجميعية ══
# رقمان محجوزان، كلٌّ منهما **رصيدٌ وزنيٌّ مستقل** بلا قطعٍ فردية —
# بالمواصفات نفسها: يُورَّد إليه ويُباع منه بالوزن، ويقبل التكرار في
# الدفعة الواحدة، ولا يُسوّى إلا بالتوريد. كان رقماً واحداً «0001»
# فصار «00010» (والسجلّ القائم نُقل إليه برصيده وحركته كما هي —
# الترحيل 22 في `database.migrate_schema`)، وأُضيف معه «0010».
BULK_WO_NO = "00010"            # الأول — وهو 0001 سابقاً
BULK_WO_NO_2 = "0010"           # الثاني — بالمواصفات نفسها
BULK_WO_NOS = (BULK_WO_NO, BULK_WO_NO_2)
LEGACY_BULK_WO_NO = "0001"      # الرقم القديم: محجوزٌ كي لا يُنشأ طقمٌ به
BULK_LABEL = f"{BULK_WO_NO} أو {BULK_WO_NO_2}"


def clean_no(no):
    """الباركود كما يُحفظ: بلا مسافاتٍ حوله وبأرقامٍ إنجليزية.

    5.12.91: «١٠٠١» المكتوبة بلوحةٍ عربية كانت تُعدّ طقماً جديداً غير 1001 —
    فيدخل الطقم نفسه مرتين، وتُطبعان رقماً واحداً."""
    from services.dates import ascii_digits
    return ascii_digits(no).strip()


def is_bulk_no(no):
    """هل الرقم أحد الأرقام التجميعية؟"""
    return clean_no(no) in BULK_WO_NOS


# موديل الرقمين التجميعيين (5.1.8): «ايطاليات» لهما وحدهما ولا يقبلان
# غيره — في التوريد والبيع والمرتجع والدليل. ولا يُعطى لطقمٍ مفرد.
ITALIAN_MODEL = "ايطاليات"


def model_for(no, model_no):
    """الموديل الذي يُحفظ للباركود: «ايطاليات» للتجميعي دائماً، وما
    كُتب لغيره — ويُرفض «ايطاليات» لطقمٍ مفرد."""
    m = str(model_no or "").strip() or None
    if is_bulk_no(no):
        return ITALIAN_MODEL
    if m == ITALIAN_MODEL:
        raise ValueError(
            f"موديل «{ITALIAN_MODEL}» خاصٌّ بالرقمين التجميعيين"
            f" {BULK_LABEL} — اختر للباركود {no} موديلاً آخر")
    return m


def assert_not_legacy(no):
    """الرقم التجميعي القديم لا يُستعمل لطقمٍ مفرد.

    من اعتاد كتابة 0001 سنواتٍ سيكتبها مرةً أخرى؛ فلو قُبلت لنشأ طقمٌ
    مفردٌ اسمه 0001 بوزنٍ كان يجب أن يذهب إلى الرصيد التجميعي — خطأٌ
    صامتٌ لا يظهر إلا في الجرد. فيُردّ برسالةٍ تدلّه على الرقم الجديد.
    """
    if clean_no(no) == LEGACY_BULK_WO_NO:
        raise ValueError(
            f"الرقم التجميعي {LEGACY_BULK_WO_NO} صار {BULK_WO_NO}.\n"
            f"اكتب {BULK_WO_NO} أو {BULK_WO_NO_2} للرصيد التجميعي.")


def classify_item(wo_no, gold, small_stones, big_stones):
    """التصنيف الآلي لنوع الطقم بحسب مكوّناته:

    * الرقم التجميعي (00010 · 0010) → إيطالي (مباشرة).
    * يحتوي على أحجار (كبيرة)     → أحجار.
    * ذهب وفصوص (صغيرة) فقط       → زركون.
    * ذهب فقط                     → ألماس.
    """
    if is_bulk_no(wo_no):
        return "إيطالي"
    if (big_stones or 0) > 0:
        return "أحجار"
    if (small_stones or 0) > 0:
        return "زركون"
    return "ألماس"


def get_or_create_bulk_wo(conn, username, wo_no=BULK_WO_NO):
    """يضمن وجود الرقم التجميعي `wo_no` كسجلٍّ واحدٍ ثابت — لا يُنشأ من
    جديد أبداً، بل يزيد وينقص رصيده الوزني عبر التوريد/البيع/المرتجع."""
    wo_no = clean_no(wo_no or BULK_WO_NO)    # «٠٠١٠» هو 0010 لا رصيدٌ ثالث
    if not is_bulk_no(wo_no):
        raise ValueError(f"{wo_no} ليس رقماً تجميعياً")
    wo = get_wo_by_no(conn, wo_no)
    if wo:
        # رقمٌ تجميعيٌّ مشغولٌ بطقمٍ مفرد (أُدخل قبل حجزه): لا يُمسّ
        # وزنه على أنه رصيد — فيُفسد القطعة والرصيد معاً.
        if not wo["is_bulk"]:
            raise ValueError(
                f"الرقم {wo_no} مستعملٌ لطقمٍ مفرد لا لرصيدٍ تجميعي —\n"
                "صحّح رقم ذلك الطقم أولاً من «حركة الطقم».")
        if (wo["model_no"] or "").strip() != ITALIAN_MODEL:
            conn.execute("UPDATE work_orders SET model_no=? WHERE id=?",
                         (ITALIAN_MODEL, wo["id"]))
            wo = get_wo_by_no(conn, wo_no)
        return wo
    # المواصفات من الرقم الأول إن وُجد: الثاني «بمواصفاته نفسها»
    twin = next((get_wo_by_no(conn, n) for n in BULK_WO_NOS
                 if n != wo_no and get_wo_by_no(conn, n)), None)
    wage = (twin["wage_per_gram"] if twin and twin["is_bulk"]
            else config.DEFAULT_WAGE_PER_GRAM)
    conn.execute(
        "INSERT INTO work_orders(work_order_no,gross_weight,stones_weight,"
        "gold_weight,small_stones,big_stones,stones_after_discount,"
        "standing_gold,discount_rate,registered_weight,wage_per_gram,is_bulk,"
        "item_type,notes,created_by,model_no)"
        " VALUES(?,0,0,0,0,0,0,0,0,0,?,1,'إيطالي',?,?,?)",
        (wo_no, wage, "رصيد تجميعي بالوزن — لا يمثل قطعة مفردة", username,
         ITALIAN_MODEL))
    return get_wo_by_no(conn, wo_no)


def adjust_bulk_wo(conn, delta_weight, username, wo_no=None, wo_id=None):
    """يزيد/ينقص رصيد رقمٍ تجميعي (موجب = توريد أو مرتجع، سالب = بيع) —
    يبقى الرقم «بالمخزون» دوماً بغض النظر عن رصيده.

    **أيّ رقم**: `wo_id` حين يكون السجل معروفاً (بند فاتورة، حذف
    مستند)، أو `wo_no` حين يُكتب الرقم (سطر توريد). ولا يُفترض الأول
    أبداً إلا بلا أيٍّ منهما — فالرقمان رصيدان مستقلّان، وبيعٌ من الثاني
    يُخصم من الأول لو افتُرض.
    """
    if wo_id is not None:
        wo = conn.execute("SELECT * FROM work_orders WHERE id=?",
                          (wo_id,)).fetchone()
        if not wo or not wo["is_bulk"]:
            raise ValueError("السجل ليس رقماً تجميعياً")
    else:
        wo = get_or_create_bulk_wo(conn, username, wo_no or BULK_WO_NO)
    # الرصيد السالب مسموح: الرقم التجميعي **رصيد وزني** لا قطعة
    # مفردة، وخروج بضاعة قبل تسجيل توريدها حالة واقعية. الرصيد
    # السالب يظهر في الكشف فيُصحَّح لاحقاً، والقيد المزدوج يبقى
    # متوازناً على أي حال — فالمنع كان يدفع لتسجيل وهمي أسوأ.
    new_reg = round(wo["registered_weight"] + delta_weight, 3)
    conn.execute(
        "UPDATE work_orders SET registered_weight=?, gold_weight=?,"
        " standing_gold=?, status='in_stock' WHERE id=?",
        (new_reg, new_reg, new_reg, wo["id"]))
    return conn.execute("SELECT * FROM work_orders WHERE id=?",
                        (wo["id"],)).fetchone()


def next_wo_no(conn) -> str:
    row = conn.execute("SELECT COALESCE(MAX(id),0) m FROM work_orders").fetchone()
    return str(1000 + row["m"] + 1)


def get_wo_by_no(conn, no: str):
    """بالرقم كما كُتب، وإلا بأرقامه الإنجليزية (`clean_no`)."""
    for n in dict.fromkeys((no.strip(), clean_no(no))):
        r = conn.execute(
            "SELECT * FROM work_orders WHERE work_order_no=? AND is_deleted=0",
            (n,)).fetchone()
        if r:
            return r
    return None


def create_work_order(conn, wo_no, gold, small_stones, big_stones,
                      discount_rate, notes, username, entry_date):
    """توريد طقم: من حـ/الذهب المشغول إلى حـ/خزينة التصنيع بالوزن المقيد.
    الوزن المقيد = الذهب + الفصوص + الأحجار بعد الخصم (هو وحده صاحب
    الأثر المالي والمخزني). الذهب القائم للإحصاء فقط."""
    res = create_work_orders_batch(
        conn, [{"wo_no": wo_no, "gold": gold, "small_stones": small_stones,
                "big_stones": big_stones, "discount_rate": discount_rate,
                "notes": notes}], entry_date, username)
    item = res["items"][0]
    item["entry_id"] = res["entry_id"]
    return item


def dest_accounts(conn):
    """المخازن التي يجوز أن تدخلها بضاعة التوريد — ومعها كل حسابٍ فيه
    أرقام باركود فعلاً (5.12.86: الأرصدة الافتتاحية تُدخلها أي حساب)."""
    from models import accounts as _a
    rows = list(_a.gold_accounts(conn))
    ids = {int(r["id"]) for r in rows}
    return rows + [r for r in _wo_homes(conn) if int(r["id"]) not in ids]


def _wo_homes(conn):
    """الحسابات التي تقيم فيها أطقمٌ الآن."""
    return conn.execute(
        "SELECT id, code, name, balance_type FROM accounts WHERE"
        " is_postable=1 AND is_active=1 AND id IN (SELECT DISTINCT"
        " stock_account_id FROM work_orders WHERE is_deleted=0 AND"
        " stock_account_id IS NOT NULL) ORDER BY code").fetchall()


def resolve_dest(conn, account_id=None):
    """يتحقق من حساب الوجهة — وبلا اختيارٍ فالذهب المشغول كما كان."""
    from models import accounts as _a
    if account_id and int(account_id) in {
            int(r["id"]) for r in _wo_homes(conn)}:
        return int(account_id)
    return _a.resolve_gold_account(conn, account_id, _a.FINISHED_GOLD,
                                   verb="تدخل إليه")


def is_scrap_account(conn, account_id):
    from models import accounts as _a
    return _a.is_scrap_account(conn, account_id)


def sync_scrap_moves(conn, ref_table, ref_id, account_id, karat, weight18,
                     sign=1):
    """يكتب حركة صندوق الكسر بعيارها لمستندٍ ما — أو يمحوها.

    **لماذا**: صندوق الكسر حسابٌ واحد يضمّ الأعيرة الأربعة، والتفصيل
    بالعيار كلّه في `scrap_moves`. فبضاعةٌ تدخله أو تخرج منه بلا أن
    تُسجَّل فيه تُغيّر رصيد الحساب ولا تُغيّر أي صندوق — فيظهر في
    لوحة التحكم وزنٌ بعيارٍ لا وجود له في الواقع.

    والكتابة **استبدالٌ لا إضافة**: تُمحى حركة هذا المستند أولاً ثم
    تُكتب من جديد، فتعديلُه مرتين لا يُضاعف الخصم.
    """
    conn.execute("DELETE FROM scrap_moves WHERE ref_table=? AND ref_id=?",
                 (ref_table, ref_id))
    if not karat or not is_scrap_account(conn, account_id):
        return False
    k = int(karat)
    if k not in config.KARATS:
        raise ValueError(f"عيارٌ غير مدعوم لصندوق الكسر: {karat}")
    # الوزن المقيد مكافئ 18، وصندوق الكسر يُمسك بالوزن **الفعلي**
    # بعياره — فيُحوَّل إليه قبل الكتابة.
    actual = gold_math.from_base_karat(round(float(weight18 or 0), 3), k)
    add_scrap_move(conn, k, actual * (1 if sign >= 0 else -1),
                   ref_table, ref_id)
    return True


def batch_note(reference, rows):
    """بيانُ قيد الدفعة كما يُقرأ في كشف الحساب.

    **ما يظهر هو ما كتبه المستخدم**: مرجعُ العملية أولاً — وحده
    ومُسمّى فلا يلتبس برقم السند — ثم ملاحظات الأسطر بلا تكرار.
    وخلوُّ الاثنين يعني بياناً فارغاً لا جملةً يكتبها النظام عن نفسه.
    """
    parts = []
    ref = str(reference or "").strip()
    if ref:
        parts.append(f"مرجع: {ref}")
    seen = []
    for r in (rows or []):
        n = str(r.get("notes") or "").strip()
        if n and n not in seen:
            seen.append(n)
    if seen:
        txt = " · ".join(seen[:3])
        if len(seen) > 3:
            txt += f" … (+{len(seen) - 3})"
        parts.append(txt)
    return "  —  ".join(parts)


def diamond_of(r):
    """وزن الماس في سطر — للعرض وحده (5.0). السالب خطأ إدخال."""
    try:
        d = float(r.get("diamond") or 0)
    except (TypeError, ValueError):
        d = 0.0
    if d < 0:
        raise ValueError(f"وزن الماس لا يكون سالباً — الطقم "
                         f"{r.get('wo_no') or ''}")
    return round(d, 3)


def sync_diamonds(conn, entry_id, rows):
    """الماس على بطاقات أطقم الدفعة وأسطرها — بلا أي أثرٍ في الوزن
    المقيد أو القائم أو القيد (5.0: «الماس للعرض والمعرفة»).

    يُكتب بعد إنشاء الدفعة أو تعديلها، ولو لم يتغيّر غيرُه: تصحيح
    الماس وحده لا يمسّ حساباً، فيُحدَّث حتى على طقمٍ بيع."""
    for r in rows:
        no = str(r.get("wo_no") or "").strip()
        if not no or is_bulk_no(no):
            continue
        d = diamond_of(r)
        if not conn.execute("SELECT 1 FROM wo_batch_lines WHERE entry_id=?"
                            " AND wo_no=?", (entry_id, no)).fetchone():
            no = clean_no(no)
        conn.execute("UPDATE wo_batch_lines SET diamond=?"
                     " WHERE entry_id=? AND wo_no=?", (d, entry_id, no))
        conn.execute(
            "UPDATE work_orders SET diamond_weight=? WHERE is_deleted=0"
            " AND work_order_no=? AND id IN (SELECT work_order_id FROM"
            " wo_batch_lines WHERE entry_id=?)", (d, no, entry_id))


def _italian_share(conn, prepared, dest_id=None):
    """(حساب الإيطالي، وزن الرقمين التجميعيين في الدفعة) — 5.2.0.
    بلا حساب إيطالي (قاعدةٌ لم تُرقَّ بعد) تبقى الحصة في الوجهة كما كانت.
    و5.12.110 في وضع «عام»: حسابهما الذهب المشغول — فإن كان هو الوجهة
    بقيت الدفعة سطراً واحداً كما كانت قبل."""
    from models import stock_home
    ita = stock_home.italian_account(conn)
    if ita and dest_id and int(ita) == int(dest_id):
        return None, 0.0
    bulk = round(sum(p["reg"] for p in prepared if is_bulk_no(p["wo_no"])), 3)
    return (ita, bulk) if ita and bulk > 0 else (None, 0.0)


def split_italian_line(conn, entry_id, only_from=None):
    """يضع حصة الرقمين التجميعيين من دفعة توريد في سطرٍ مدين على حساب
    «ايطالي / نواعم» — منقولةً من سطر الوجهة (5.2.0).

    الحصة من `wo_batch_lines` (ما ورد فعلاً من 0010 و00010)؛ والإجمالي
    المدين لا يتغيّر، فالقيد يبقى متوازناً. `only_from`: لا يُنقل إلا من
    سطرٍ على هذا الحساب (الترقية: من الذهب المشغول وحده).
    يعيد الوزن المنقول (موجباً أو سالباً)."""
    from models import stock_home
    ita = stock_home.italian_account(conn)
    if not ita or stock_home.bulk_general(conn):
        return 0.0
    bulk = round(float(conn.execute(
        "SELECT COALESCE(SUM(l.registered_weight),0) t FROM wo_batch_lines l"
        " JOIN work_orders w ON w.id=l.work_order_id AND w.is_bulk=1"
        " WHERE l.entry_id=?", (entry_id,)).fetchone()["t"] or 0), 3)
    il = conn.execute(
        "SELECT id, gold_debit FROM journal_lines WHERE entry_id=?"
        " AND account_id=? AND COALESCE(gold_debit,0)>0 ORDER BY id LIMIT 1",
        (entry_id, ita)).fetchone()
    have = round(float(il["gold_debit"]) if il else 0.0, 3)
    need = round(bulk - have, 3)
    if abs(need) < 0.0005:
        return 0.0
    dls = conn.execute(
        "SELECT id, account_id, gold_debit FROM journal_lines WHERE entry_id=?"
        " AND account_id<>? AND COALESCE(gold_debit,0)>0 ORDER BY id",
        (entry_id, ita)).fetchall()
    if only_from:
        dls = [d for d in dls if int(d["account_id"]) == int(only_from)]
    dl = dls[0] if dls else None
    if need > 0:
        # من سطور الوجهة بالترتيب حتى تكتمل الحصة — وإلا لا نقل
        if sum(float(d["gold_debit"]) for d in dls) < need - 0.0005:
            return 0.0
        rest = need
        for d in dls:
            if rest <= 0.0005:
                break
            take = min(rest, float(d["gold_debit"]))
            left = round(float(d["gold_debit"]) - take, 3)
            if left > 0.0005:
                conn.execute("UPDATE journal_lines SET gold_debit=?"
                             " WHERE id=?", (left, d["id"]))
            else:
                conn.execute("DELETE FROM journal_lines WHERE id=?",
                             (d["id"],))
            rest = round(rest - take, 3)
    else:
        # نقصت حصة الإيطالي (سطرٌ حُذف أو أُنقص): يعود الفرق إلى الوجهة
        if only_from:
            return 0.0
        if dl:
            conn.execute("UPDATE journal_lines SET gold_debit=? WHERE id=?",
                         (round(float(dl["gold_debit"]) - need, 3), dl["id"]))
        else:
            conn.execute(
                "INSERT INTO journal_lines(entry_id,account_id,gold_debit,"
                "gold_credit,cash_debit,cash_credit,line_desc)"
                " VALUES(?,?,?,0,0,0,?)",
                (entry_id, acc_id(conn, "1200"), -need, "توريد أطقم"))
    new_it = round(have + need, 3)
    if il:
        if new_it > 0.0005:
            conn.execute("UPDATE journal_lines SET gold_debit=? WHERE id=?",
                         (new_it, il["id"]))
        else:
            conn.execute("DELETE FROM journal_lines WHERE id=?", (il["id"],))
    elif new_it > 0.0005:
        conn.execute(
            "INSERT INTO journal_lines(entry_id,account_id,gold_debit,"
            "gold_credit,cash_debit,cash_credit,line_desc)"
            " VALUES(?,?,?,0,0,0,?)",
            (entry_id, ita, new_it, "توريد ايطالي / نواعم (0010 · 00010)"))
    try:
        from models import integrity
        integrity.mark(conn, entry_id)
    except Exception:
        pass
    return need


def batch_totals(conn, entry_id):
    """(إجمالي الوزن المقيد لسطور الدفعة، حصة الرقمين التجميعيين منه)."""
    r = conn.execute(
        "SELECT COALESCE(SUM(l.registered_weight),0) t,"
        " COALESCE(SUM(CASE WHEN w.is_bulk=1 THEN l.registered_weight"
        " ELSE 0 END),0) b FROM wo_batch_lines l"
        " LEFT JOIN work_orders w ON w.id=l.work_order_id"
        " WHERE l.entry_id=?", (entry_id,)).fetchone()
    return round(float(r["t"] or 0), 3), round(float(r["b"] or 0), 3)


def batch_mismatches(conn, entry_ids=None):
    """دفعات التوريد التي يختلف قيدها عن سطورها (5.12.63) — ما يطبعه
    القالب غير ما في الحسابات. [{entry_id, doc, date, lines, bulk,
    debit, credit, italian}] — الوزن بمكافئ 18.
    و5.12.110 في وضع «عام»: الإجمالي وحده (الرقمان مع الأطقم، وحارس الذهب
    المشغول يزن موضعهما)."""
    from models import stock_home
    ita = (None if stock_home.bulk_general(conn)
           else stock_home.italian_account(conn))
    q = ("SELECT DISTINCT l.entry_id eid FROM wo_batch_lines l"
         " JOIN journal_entries e ON e.id=l.entry_id AND e.is_deleted=0")
    p = []
    if entry_ids is not None:
        ids = [int(i) for i in entry_ids if i]
        if not ids:
            return []
        q += f" WHERE l.entry_id IN ({','.join('?' * len(ids))})"
        p = ids
    out = []
    for r in conn.execute(q, p).fetchall():
        eid = int(r["eid"])
        total, bulk = batch_totals(conn, eid)
        j = conn.execute(
            "SELECT COALESCE(SUM(gold_debit),0) d, COALESCE(SUM(gold_credit),0)"
            " c, COALESCE(SUM(CASE WHEN account_id=? THEN gold_debit ELSE 0"
            " END),0) i FROM journal_lines WHERE entry_id=?",
            (ita or -1, eid)).fetchone()
        d, c, i = (round(float(j["d"] or 0), 3), round(float(j["c"] or 0), 3),
                   round(float(j["i"] or 0), 3))
        if not ita:
            bulk = i
        if (abs(d - total) > 0.0015 or abs(c - total) > 0.0015
                or abs(i - bulk) > 0.0015):
            e = conn.execute("SELECT entry_date, doc_no FROM journal_entries"
                             " WHERE id=?", (eid,)).fetchone()
            try:
                from models import supply_docs as _sd
                no = (_sd.batch_info(conn, eid) or {}).get("no")
            except Exception:
                no = None
            out.append({"entry_id": eid, "doc": no or e["doc_no"] or f"#{eid}",
                        "date": e["entry_date"], "lines": total,
                        "bulk": bulk, "debit": d, "credit": c, "italian": i})
    return out


def bulk_edited_before_fix(conn, fix_at=None):
    """دفعات توريد فيها 00010 أو 0010 **عُدّلت قبل إصلاح 5.12.63** —
    التعديل قبله قد يكون أسقط سطراً منهما (100 ثم +40 = 40). تُراجَع كلٌّ
    منها بورقتها: «سجل التعديلات» يحفظ صورة قالبها قبل التعديل وبعده.
    [{entry_id, doc, date, edited_at, user, old, new}] — الأحدث أولاً."""
    try:
        q = ("SELECT d.entry_id eid, d.edited_at t, d.username u,"
             " d.old_gold o, d.new_gold n FROM doc_edits d"
             " WHERE d.source_table='work_orders' AND d.entry_id IN ("
             "  SELECT l.entry_id FROM wo_batch_lines l JOIN work_orders w"
             "  ON w.id=l.work_order_id AND w.is_bulk=1)")
        p = []
        if fix_at:
            q += " AND d.edited_at < ?"
            p.append(fix_at)
        rows = conn.execute(q + " ORDER BY d.edited_at DESC", p).fetchall()
    except Exception:
        return []
    out = []
    for r in rows:
        e = conn.execute("SELECT entry_date, doc_no, is_deleted FROM"
                         " journal_entries WHERE id=?",
                         (r["eid"],)).fetchone()
        if not e or e["is_deleted"]:
            continue
        try:
            from models import supply_docs as _sd
            no = (_sd.batch_info(conn, r["eid"]) or {}).get("no")
        except Exception:
            no = None
        out.append({"entry_id": int(r["eid"]),
                    "doc": no or e["doc_no"] or f"#{r['eid']}",
                    "date": e["entry_date"], "edited_at": r["t"] or "",
                    "user": r["u"] or "", "old": float(r["o"] or 0),
                    "new": float(r["n"] or 0)})
    return out


def duplicate_numbers(conn):
    """أرقام باركود لأطقمٍ مفردة قائمة مكرّرة (5.12.63) — كل رقمٍ طقمٌ
    واحد؛ تكراره يعني أن وزن أحدهما يُحسب مرتين أو يضيع."""
    return [dict(r) for r in conn.execute(
        "SELECT work_order_no no, COUNT(*) n FROM work_orders"
        " WHERE is_deleted=0 AND COALESCE(is_bulk,0)=0"
        " GROUP BY work_order_no HAVING COUNT(*)>1 ORDER BY work_order_no")]


def sync_batch_entry(conn, entry_id):
    """يجعل قيد دفعة التوريد مطابقاً لسطورها **تماماً** (5.12.63):

      مدين الوجهة        = وزن الأطقم المفردة
      مدين ايطالي/نواعم = وزن سطور 00010 و0010
      دائن خزينة التصنيع = الإجمالي

    القالب يُطبع من سطور الدفعة، والحسابات من القيد — فإن اختلفا (تعديلٌ
    قديم أو خللٌ سابق) ظهر في الشاشة وزنٌ غير الذي في الورقة. يُصحَّح
    القيد في مكانه بلا قيدٍ جديد. يعيد True إن غيّر شيئاً."""
    if not conn.execute("SELECT 1 FROM wo_batch_lines WHERE entry_id=?"
                        " LIMIT 1", (entry_id,)).fetchone():
        return False
    from models import stock_home
    total, bulk = batch_totals(conn, entry_id)
    ita = stock_home.italian_account(conn)
    jl = conn.execute(
        "SELECT id, account_id, COALESCE(gold_debit,0) gd,"
        " COALESCE(gold_credit,0) gc FROM journal_lines WHERE entry_id=?"
        " ORDER BY id", (entry_id,)).fetchall()
    # 5.12.110 — وضع «عام»: حساب الرقمين هو الذهب المشغول؛ فإن كان هو
    # الوجهة (لا سطر مدين على غيره) فالدفعة سطرٌ واحد بإجماليها
    if ita and stock_home.bulk_general(conn) and not any(
            x["gd"] > 0 and int(x["account_id"]) != int(ita) for x in jl):
        ita = None
    if not ita:
        bulk = 0.0
    single = round(total - bulk, 3)
    # الطرف الدائن: خزينة التصنيع للتوريد، والأرصدة الافتتاحية (3900)
    # للرصيد الافتتاحي المخزني — حسابٌ واحد في الحالتين
    tz_l = [x for x in jl if x["gc"] > 0]
    if len({int(x["account_id"]) for x in tz_l}) > 1:
        raise ValueError("قيد الدفعة له أكثر من حسابٍ دائن — راجعه من "
                         "«سلامة البيانات» قبل تعديله")
    tz = (int(tz_l[0]["account_id"]) if tz_l else acc_id(conn, "1100"))
    ita_l = [x for x in jl if ita and int(x["account_id"]) == int(ita)
             and x["gd"] > 0]
    dst_l = [x for x in jl if x["gd"] > 0 and x not in ita_l]
    cur = (round(sum(x["gc"] for x in tz_l), 3),
           round(sum(x["gd"] for x in ita_l), 3),
           round(sum(x["gd"] for x in dst_l), 3))
    if (abs(cur[0] - total) < 0.0005 and abs(cur[1] - bulk) < 0.0005
            and abs(cur[2] - single) < 0.0005):
        return False

    def put(rows_, amount, col, account_id, desc):
        if rows_:
            conn.execute(f"UPDATE journal_lines SET {col}=? WHERE id=?",
                         (amount, rows_[0]["id"]))
            for x in rows_[1:]:
                conn.execute("DELETE FROM journal_lines WHERE id=?",
                             (x["id"],))
            if amount <= 0.0005:
                conn.execute("DELETE FROM journal_lines WHERE id=?",
                             (rows_[0]["id"],))
        elif amount > 0.0005:
            conn.execute(
                "INSERT INTO journal_lines(entry_id,account_id,gold_debit,"
                "gold_credit,cash_debit,cash_credit,line_desc)"
                " VALUES(?,?,?,?,0,0,?)",
                (entry_id, account_id,
                 amount if col == "gold_debit" else 0,
                 amount if col == "gold_credit" else 0, desc))
    # وجهة الأطقم المفردة: سطرها القائم، وإلا بيت أطقمها، وإلا الذهب المشغول
    dest = (int(dst_l[0]["account_id"]) if dst_l else None)
    if dest is None:
        h = conn.execute(
            "SELECT w.stock_account_id a FROM wo_batch_lines l JOIN"
            " work_orders w ON w.id=l.work_order_id AND w.is_bulk=0"
            " WHERE l.entry_id=? AND w.stock_account_id IS NOT NULL"
            " LIMIT 1", (entry_id,)).fetchone()
        dest = int(h["a"]) if h else acc_id(conn, "1200")
    put(dst_l, single, "gold_debit", dest, "توريد أطقم")
    if ita:
        put(ita_l, bulk, "gold_debit", ita,
            "توريد ايطالي / نواعم (0010 · 00010)")
    put(tz_l, total, "gold_credit", tz, "صرف لدفعة إنتاج")
    try:
        from models import integrity
        integrity.mark(conn, entry_id)
    except Exception:
        pass
    return True


def create_work_orders_batch(conn, rows, entry_date, username,
                             dest_account_id=None, scrap_karat=None,
                             reference=""):
    """توريد دفعة أطقم (إدخال مجمّع من الشاشة Master-Detail) بقيد محاسبي
    مجمّع واحد: سطر مدين واحد بإجمالي الوزن المقيد للدفعة كلها على
    **حساب الوجهة** (الذهب المشغول افتراضاً) / سطر دائن 1100 واحد بنفس
    الإجمالي — ليظهر الأثر في كشف كل حساب كرقم إجمالي واحد للعملية بدل
    سطر منفصل لكل طقم.
    الرقم التجميعي حالة خاصة: لا يُنشأ من جديد، بل يزيد رصيده
    الوزني القائم فقط (رصيد تراكمي وليس قطعة مفردة).
    rows: [{"wo_no","gold","small_stones","big_stones","discount_rate",
            "wage_per_gram","notes","karat"}, ...]
    `karat` في السطر وحدةُ كتابةٍ لا أكثر — الأوزان تصل هنا بمكافئ 18
    على أي حال، ويُحفظ ليُعاد عرض السطر كما كُتب.
    """
    if not rows:
        raise ValueError("أضف طقماً واحداً على الأقل قبل الترحيل")
    prepared = []
    for r in rows:
        wo_no = clean_no(r.get("wo_no"))
        gold = float(r.get("gold", 0) or 0)
        small = float(r.get("small_stones", 0) or 0)
        big = float(r.get("big_stones", 0) or 0)
        rate = r.get("discount_rate", config.STONE_DISCOUNT_RATE)
        # ملاحظة: الأجر صفر قيمة **صحيحة** (تشغيل بلا أجر). استخدام `or`
        # يعامله كغياب فيستبدله بالافتراضي — لذلك نفحص None صراحةً.
        _wg = r.get("wage_per_gram")
        wage = float(config.DEFAULT_WAGE_PER_GRAM if _wg is None or _wg == ""
                     else _wg)
        if not wo_no:
            raise ValueError("باركود فارغ في أحد أسطر الدفعة")
        model_no = model_for(wo_no, r.get("model_no"))
        if gold < 0 or small < 0 or big < 0:
            raise ValueError(f"الأوزان لا تقبل السالب للطقم {wo_no}")
        if gold + small + big <= 0:
            raise ValueError(f"أدخل وزناً صحيحاً للطقم {wo_no}")
        diamond_of(r)             # الماس لا يدخل المقيد — والسالب خطأ
        if not 0 <= rate <= 1:
            raise ValueError(f"نسبة الخصم غير منطقية للطقم {wo_no}")
        # الأجر صفر مقبول محاسبياً (تشغيل بلا أجر أو أجر يُحدَّد لاحقاً)،
        # لكن السالب خطأ إدخال.
        if wage < 0:
            raise ValueError(f"أجر الجرام لا يكون سالباً — الطقم {wo_no}")
        is_bulk = is_bulk_no(wo_no)
        if not is_bulk:
            assert_not_legacy(wo_no)
        if any(p["wo_no"] == wo_no for p in prepared):
            # الرقم التجميعي يقبل التكرار: رصيد وزني مجمّع لا
            # قطعة مفردة، فتعدد سطوره في الدفعة الواحدة طبيعي.
            if not is_bulk:
                raise ValueError(
                    f"الباركود {wo_no} مكرر داخل نفس الدفعة")
        if not is_bulk and conn.execute(
                "SELECT 1 FROM work_orders WHERE work_order_no=?"
                " AND is_deleted=0",
                (wo_no,)).fetchone():
            raise ValueError(f"الباركود {wo_no} مستخدم مسبقاً")
        after = gold_math.stones_after_discount(big, rate)
        reg = gold_math.registered_weight(gold, small, big, rate)
        standing = gold_math.standing_gold(gold, small, big)
        item_type = (r.get("item_type") or "").strip() or classify_item(
            wo_no, gold, small, big)
        prepared.append({"model_no": model_no,
                         "wo_no": wo_no, "gold": gold, "small": small,
                         "big": big, "after": after, "reg": reg,
                         "standing": standing, "rate": rate, "wage": wage,
                         "is_bulk": is_bulk, "item_type": item_type,
                         "karat": int(r.get("karat") or 0),
                         "notes": r.get("notes", "")})

    total_reg = round(sum(p["reg"] for p in prepared), 3)
    n = len(prepared)
    # حساب الوجهة: يُتحقَّق منه قبل أي كتابة، وهو وحده ما تغيّر في
    # القيد — الطرف الدائن خزينة التصنيع كما كان دائماً.
    dest_id = resolve_dest(conn, dest_account_id)
    dest = conn.execute("SELECT code, name FROM accounts WHERE id=?",
                        (dest_id,)).fetchone()
    # 5.2.0: حصة الرقمين التجميعيين تدخل حساب «ايطالي / نواعم» وحده،
    # والأطقم حساب الوجهة — سطران مدينان، ودائن خزينة التصنيع بالإجمالي
    ita_id, bulk_reg = _italian_share(conn, prepared, dest_id)
    lines = []
    if round(total_reg - bulk_reg, 3) > 0:
        lines.append({"account_id": dest_id,
                      "gold_debit": round(total_reg - bulk_reg, 3),
                      "line_desc": f"توريد دفعة ({n} طقم) إلى {dest['name']}"})
    if bulk_reg > 0:
        lines.append({"account_id": ita_id, "gold_debit": bulk_reg,
                      "line_desc": "توريد ايطالي / نواعم (0010 · 00010)"})
    lines.append({"account_id": acc_id(conn, "1100"), "gold_credit": total_reg,
                  "line_desc": f"صرف لدفعة إنتاج ({n} طقم)"})
    _note = batch_note(reference, rows)
    # 5.3.2: اسمٌ ورقمٌ خاص لفاتورة الوارد — كفواتير البيع
    from models import supply_docs as _sd
    supply_no = _sd.new_no(conn)
    entry_id = post_entry(
        conn, entry_date,
        f"{_sd.NAME} {supply_no} — توريد دفعة أطقم مجمّعة ({n} طقم)", lines,
        source_table="work_orders", username=username, note=_note)
    _sd.bind(conn, entry_id, supply_no)
    # المرجع يُحفظ في عمود المستند كذلك: نصُّ البيان قد يُعاد بناؤه،
    # أما هذا فمخزنٌ ثابت يعود منه المرجع عند فتح الدفعة للتعديل.
    _ref = str(reference or "").strip()
    if _ref:
        conn.execute("UPDATE journal_entries SET doc_no=? WHERE id=?",
                     (_ref, entry_id))

    created = []
    for p in prepared:
        if p["is_bulk"]:
            wo = adjust_bulk_wo(conn, p["reg"], username, wo_no=p["wo_no"])
            conn.execute("UPDATE work_orders SET wage_per_gram=?,"
                         " entry_id=? WHERE id=?",
                         (p["wage"], entry_id, wo["id"]))
            log_action(conn, username, "update", "work_orders", wo["id"],
                      f"bulk {p['wo_no']} +{p['reg']}")
            created.append({"id": wo["id"], "work_order_no": p["wo_no"],
                            "registered_weight": p["reg"],
                            "standing_gold": p["reg"],
                            "barcode_path": None, "is_bulk": True})
            continue
        barcode_path = generate_work_order_barcode(p["wo_no"])
        cur = conn.execute(
            "INSERT INTO work_orders(model_no,work_order_no,gross_weight,"
            "stones_weight,"
            "gold_weight,small_stones,big_stones,item_type,"
            "stones_after_discount,"
            "standing_gold,discount_rate,registered_weight,wage_per_gram,"
            "barcode_path,notes,entry_id,created_by)"
            " VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (p.get("model_no"),
             p["wo_no"], p["standing"], round(p["small"] + p["big"], 3),
             p["gold"], p["small"], p["big"], p["item_type"], p["after"],
             p["standing"], p["rate"], p["reg"], p["wage"], barcode_path,
             p["notes"], entry_id, username))
        wo_id = cur.lastrowid
        # بيت الطقم حساب وجهة دفعته: منه يخرج عند البيع وإليه يعود
        conn.execute("UPDATE work_orders SET stock_account_id=? WHERE id=?",
                     (dest_id, wo_id))
        log_action(conn, username, "create", "work_orders", wo_id,
                   f"reg={p['reg']}")
        created.append({"id": wo_id, "work_order_no": p["wo_no"],
                        "registered_weight": p["reg"],
                        "standing_gold": p["standing"],
                        "barcode_path": barcode_path, "is_bulk": False})
    # ربط القيد بأول طقم في الدفعة: بدونه يبقى `source_id` فارغاً
    # فلا يعرف كشف الحساب أي مستند يفتح عند التعديل أو المعاينة.
    if created:
        conn.execute(
            "UPDATE journal_entries SET source_id=? WHERE id=?",
            (created[0]["id"], entry_id))

    # حفظ حصة كل سطر كما أُدخلت — تُقرأ عند التعديل بدل رصيد
    # الطقم التراكمي (يهمّ خصوصاً الرقم التجميعي).
    for i, (p_, c_) in enumerate(zip(prepared, created)):
        conn.execute(
            "INSERT INTO wo_batch_lines(entry_id,work_order_id,model_no,"
            "wo_no,gold,small_stones,big_stones,discount_rate,"
            "registered_weight,wage_per_gram,notes,karat,seq)"
            " VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (entry_id, c_["id"], p_.get("model_no"), p_["wo_no"],
             p_["gold"], p_["small"], p_["big"], p_["rate"],
             p_["reg"], p_.get("wage", 0), p_.get("notes", ""),
             p_.get("karat", 0), i))

    sync_diamonds(conn, entry_id, rows)

    # توريدٌ إلى صندوق الكسر: يزيد الصندوق بعياره لا الحساب وحده
    _k = int(scrap_karat or 0)
    sync_scrap_moves(conn, "work_orders", entry_id, dest_id, _k,
                     total_reg, sign=1)

    return {"entry_id": entry_id, "total_registered": total_reg,
            "items": created, "dest_account_id": dest_id,
            "dest_name": f"{dest['code']} — {dest['name']}",
            "scrap_karat": _k, "supply_no": supply_no}


def list_in_stock(conn):
    """الأطقم في الخزنة — و`avail_weight` وزنها الباقي فيها (4.82)."""
    return conn.execute(
        "SELECT *, COALESCE(remaining_weight, registered_weight) avail_weight"
        " FROM work_orders WHERE is_deleted=0 AND status='in_stock'"
        " ORDER BY id DESC").fetchall()


def search_work_orders(conn, q="", date_from=None, date_to=None, limit=200):
    sql = ("SELECT * FROM work_orders WHERE is_deleted=0"
           " AND COALESCE(is_service,0)=0")      # لا الطقم الخدمي «أجر»
    params = []
    if q:
        sql += " AND work_order_no LIKE ?"; params.append(f"%{q}%")
    if date_from:
        sql += " AND date(created_at)>=?"; params.append(date_from)
    if date_to:
        sql += " AND date(created_at)<=?"; params.append(date_to)
    sql += " ORDER BY id DESC LIMIT ?"; params.append(limit)
    return conn.execute(sql, params).fetchall()


def add_scrap_move(conn, karat, actual_delta, ref_table, ref_id):
    conn.execute(
        "INSERT INTO scrap_moves(karat,actual_delta,ref_table,ref_id) VALUES(?,?,?,?)",
        (karat, actual_delta, ref_table, ref_id))


def scrap_actuals(conn):
    """الأوزان الفعلية الحالية بكل عيار في صناديق الكسر.

    المصدر الأساسي جدول `scrap_moves` (يغذّيه السندات والصب والجرد).
    لكن **القيود اليدوية** تُحرّك حساب الصندوق مباشرةً بلا مرور به،
    فيظهر المكافئ 18 في لوحة التحكم بلا وزن فعلي بعياره — وهو نقص في
    العرض لا في المحاسبة.

    لذلك نكمل النقص من الحساب نفسه: الفرق بين رصيد الحساب (مكافئ 18)
    وما يفسّره `scrap_moves` يُحوَّل لعياره الأصلي ويُضاف. فيظهر
    للمستخدم الوزن بعياره والمكافئ معاً كما يتوقّع.
    """
    out = {k: 0.0 for k in config.KARATS}
    for r in conn.execute(
            "SELECT karat, COALESCE(SUM(actual_delta),0) w FROM scrap_moves"
            " WHERE is_deleted=0 GROUP BY karat"):
        if r["karat"] in out:
            out[r["karat"]] = round(r["w"], config.WEIGHT_DECIMALS)

    # إكمال ما لم يُسجَّل في scrap_moves (القيود اليدوية).
    # الحسابات موحّدة (18/21/22 في حساب واحد)، فنقارن رصيد **الحساب**
    # بمجموع ما تفسّره حركات أعيرته مجتمعةً — لا كل عيار على حدة،
    # وإلا نُسب الرصيد الكامل لكل عيار فتضاعف الجرد.
    by_account = {}
    for k in config.KARATS:
        code = BOX_CODE.get(k)
        if code:
            by_account.setdefault(code, []).append(k)
    for code, karats in by_account.items():
        try:
            ledger18, _ = account_balance(conn, acc_id(conn, code))
        except Exception:
            continue
        explained18 = round(sum(gold_math.to_base_karat(out[k], k)
                                for k in karats if out[k]), 3)
        gap18 = round(ledger18 - explained18, 3)
        # الفجوة = حركة لم تمرّ بجدول الكسر (قيد يدوي). تُنسب لعيار
        # الأساس 18 لأن عيارها الأصلي غير معروف.
        if abs(gap18) > 0.01:
            base = (config.BASE_KARAT if config.BASE_KARAT in karats
                    else karats[0])
            out[base] = round(out[base] + gap18 * config.BASE_KARAT / base,
                              config.WEIGHT_DECIMALS)
    return out


def _move_entry(conn, ref_table, ref_id, cache):
    """قيد حركة صندوق الكسر: التوريد يحفظ رقم قيده، والبقية مستندها."""
    key = (ref_table, ref_id)
    if key not in cache:
        cols = ("SELECT id, entry_date, doc_no, source_table, source_id,"
                " user_note FROM journal_entries")
        # التوريد يحفظ رقم قيده، والقيد اليدوي بعياره (5.12.65) هو القيد
        if ref_table in ("work_orders", "journal_entries"):
            r = conn.execute(cols + " WHERE id=? AND is_deleted=0",
                             (ref_id,)).fetchone()
        else:
            r = conn.execute(cols + " WHERE source_table=? AND source_id=?"
                             " AND is_deleted=0 ORDER BY id DESC LIMIT 1",
                             (ref_table, ref_id)).fetchone()
        cache[key] = r
    return cache[key]


def scrap_karat_statement(conn, karat, date_from=None, date_to=None):
    """كشف صندوق الكسر **لعيارٍ واحد** بوزنه الفعلي.

    الصندوق حسابٌ واحد (1310) للأعيرة كلها وكشفه يخلطها؛ وتفصيل كل
    عيار في `scrap_moves` (فواتير · سندات · صب · توريد). فيُبنى كشف
    العيار منها ويُربط كل سطر بقيده: التاريخ ورقم السند ونوع العملية
    والجهة. والقيود اليدوية على الصندوق لا عيار لها — تُنسب للعيار
    الأساسي 18 كما تنسبها لوحة التحكم، فيطابق آخرُ رصيدٍ رقمَ اللوحة.

    يعيد: rows (date · eid · src · sid · doc_no · op · name · desc ·
    inw · outw · bal · bal18) و opening و closing و total_in و total_out.
    """
    from models import journal as _jr
    k = int(karat)
    if k not in config.KARATS:
        raise ValueError(f"عيارٌ غير مدعوم لصندوق الكسر: {karat}")
    code = BOX_CODE.get(k)
    box = conn.execute("SELECT id, code, name FROM accounts WHERE code=?",
                       (code,)).fetchone()
    ecache, dcache, ccache = {}, {}, {}
    self_names = {_jr.short_name(box["code"], box["name"])} if box else set()
    items = []
    linked = set()
    for m in conn.execute(
            "SELECT id, karat, actual_delta, ref_table, ref_id,"
            " substr(created_at,1,10) d FROM scrap_moves WHERE is_deleted=0"
            " ORDER BY id"):
        e = _move_entry(conn, m["ref_table"], m["ref_id"], ecache)
        if e is not None:
            linked.add(e["id"])
        if m["karat"] != k:
            continue
        items.append({"date": e["entry_date"] if e else (m["d"] or ""),
                      "e": e, "src": m["ref_table"], "sid": m["ref_id"],
                      "delta": float(m["actual_delta"] or 0), "_o": m["id"]})
    # قيودٌ يدوية على الصندوق بلا حركة عيار: للعيار الأساسي وحده
    base = (config.BASE_KARAT if config.BASE_KARAT in BOX_CODE
            else config.KARATS[0])
    if k == base and box:
        from models.accounts import subtree_ids
        ids = subtree_ids(conn, box["id"]) or [box["id"]]
        qs = ",".join("?" * len(ids))
        for r in conn.execute(
                "SELECT e.id, e.entry_date, e.doc_no, e.source_table,"
                " e.source_id, e.user_note,"
                " SUM(l.gold_debit-l.gold_credit) g"
                " FROM journal_lines l JOIN journal_entries e"
                " ON e.id=l.entry_id AND e.is_deleted=0"
                f" WHERE l.account_id IN ({qs}) GROUP BY e.id", ids):
            if r["id"] in linked or abs(r["g"] or 0) < 0.0005:
                continue
            items.append({"date": r["entry_date"], "e": r,
                          "src": r["source_table"], "sid": r["source_id"],
                          "delta": gold_math.from_base_karat(r["g"], base),
                          "_o": 10 ** 9 + r["id"]})
    items.sort(key=lambda x: (x["date"] or "", x["e"]["id"] if x["e"]
                              else 0, x["_o"]))
    # ما يبقى بين الدفتر والحركات (تقريبٌ أو حركةٌ قديمة): سطر تسوية
    # ظاهر — فرصيد الكشف رصيد اللوحة نفسه، ولا يُخفى الفرق في الإجمالي
    panel = scrap_actuals(conn).get(k, 0.0)
    gap = round(panel - sum(x["delta"] for x in items),
                config.WEIGHT_DECIMALS)
    if abs(gap) >= 0.001:
        items.append({"date": items[-1]["date"] if items else "",
                      "e": None, "src": None, "sid": None, "delta": gap,
                      "_o": 0, "adjust": True})

    opening = 0.0
    rows = []
    for x in items:
        if date_to and x["date"] and x["date"] > date_to:
            continue
        if date_from and x["date"] and x["date"] < date_from:
            opening = round(opening + x["delta"], 3)
            continue
        rows.append(x)
    out, bal = [], opening
    if date_from:
        out.append({"date": date_from, "eid": "", "src": None, "sid": None,
                    "doc_no": "", "op": "رصيد سابق", "name": "—",
                    "desc": "", "inw": 0.0, "outw": 0.0, "bal": opening,
                    "bal18": gold_math.to_base_karat(opening, k)})
    tin = tout = 0.0
    for x in rows:
        e = x["e"]
        bal = round(bal + x["delta"], 3)
        if x.get("adjust"):
            doc_no, op, name, desc, eid = "", "تسوية", "—", \
                "فرقٌ بين رصيد الدفتر وحركات العيار", ""
        elif e is None:
            doc_no, op, name, desc, eid = "", "مستند محذوف", "—", "", ""
        else:
            doc_no, op = _jr._doc_info(conn, e["source_table"],
                                       e["source_id"], dcache)
            doc_no = doc_no or e["doc_no"] or f"#{e['id']}"
            name = _jr._counterparty(conn, e["id"], self_names, ccache,
                                     "gold")
            desc = (e["user_note"] or "").strip()
            eid = e["id"]
        d = x["delta"]
        tin += max(d, 0.0)
        tout += max(-d, 0.0)
        out.append({"date": x["date"], "eid": eid,
                    "src": e["source_table"] if e else None,
                    "sid": e["source_id"] if e else None,
                    "doc_no": doc_no, "op": op, "name": name or "—",
                    "desc": desc, "inw": round(max(d, 0.0), 3),
                    "outw": round(max(-d, 0.0), 3), "bal": bal,
                    "bal18": round(gold_math.to_base_karat(bal, k), 3)})
    return {"karat": k, "rows": out, "opening": round(opening, 3),
            "closing": round(bal, 3), "total_in": round(tin, 3),
            "total_out": round(tout, 3)}


def stock_snapshot(conn):
    """الجرد اللحظي لكل المخازن (دفتري + فعلي)."""
    actual = scrap_actuals(conn)
    # رصيد الحساب يُقرأ **مرة واحدة لكل حساب** لا لكل عيار، وإلا
    # ظهر الرصيد الموحّد مكرراً أمام كل عيار فبدا الجرد مضاعفاً.
    acc_bal = {}
    for code in set(BOX_CODE.values()):
        try:
            acc_bal[code], _ = account_balance(conn, acc_id(conn, code))
        except Exception:
            acc_bal[code] = 0.0
    boxes = []
    for k in config.KARATS:
        # المكافئ 18 لهذا العيار من وزنه الفعلي (لا رصيد الحساب كله)
        boxes.append((k, actual[k], gold_math.to_base_karat(actual[k], k)))
    scrap_total = round(acc_bal.get(SCRAP_ACCOUNT, 0.0), 3)
    pure_total = round(acc_bal.get(PURE_ACCOUNT, 0.0), 3)
    wo = conn.execute(
        "SELECT COUNT(*) c,"
        " COALESCE(SUM(COALESCE(remaining_weight, registered_weight)),0) w"
        " FROM work_orders"
        " WHERE is_deleted=0 AND status='in_stock'").fetchone()
    return {
        "scrap_total18": scrap_total,      # صندوق الكسر الموحّد
        "pure_total18": pure_total,        # صندوق الصافي 24
        "tazeena_gold": account_balance(conn, acc_id(conn, "1100"))[0],
        "mashghool_gold": account_balance(conn, acc_id(conn, "1200"))[0],
        "wo_count": wo["c"], "wo_weight": round(wo["w"], 3),
        "boxes": boxes,
        "cash_box": account_balance(conn, acc_id(conn, "1400"))[1],
        "bank": account_balance(conn, acc_id(conn, "1500"))[1],
    }


def opening_stock_batch(conn, rows, entry_date, username,
                        dest_account_id=None):
    """رصيد افتتاحي مخزني: يُدخل أرقام باركود قديمة مباشرة إلى الذهب
    المشغول (متاحة للبيع فوراً) دون المرور بدورة تصنيع كاملة — القيد:
    مدين الذهب المشغول (1200) / دائن الأرصدة الافتتاحية للتسوية (3900)
    بإجمالي الوزن المقيد، بقيد واحد مجمّع مطابقاً لنفس منطق دفعة الإنتاج.

    `dest_account_id` (5.12.86): أي حسابٍ يقبل الذهب بدل الذهب المشغول —
    فيه تقيم الأطقم، ومنه تخرج عند البيع وإليه تعود (`stock_home`)."""
    if not rows:
        raise ValueError("أضف باركود واحداً على الأقل")
    from models import stock_home as _sh
    dest_id = (_sh.check_wo_account(conn, dest_account_id)
               if dest_account_id else acc_id(conn, "1200"))
    prepared, here = [], set()
    for r in rows:
        wo_no = clean_no(r.get("wo_no"))
        gold = float(r.get("gold", 0) or 0)
        small = float(r.get("small_stones", 0) or 0)
        big = float(r.get("big_stones", 0) or 0)
        rate = r.get("discount_rate", config.STONE_DISCOUNT_RATE)
        # ملاحظة: الأجر صفر قيمة **صحيحة** (تشغيل بلا أجر). استخدام `or`
        # يعامله كغياب فيستبدله بالافتراضي — لذلك نفحص None صراحةً.
        _wg = r.get("wage_per_gram")
        wage = float(config.DEFAULT_WAGE_PER_GRAM if _wg is None or _wg == ""
                     else _wg)
        model_no = str(r.get("model_no") or "").strip() or None
        if not wo_no:
            raise ValueError("باركود فارغ في أحد الأسطر")
        if model_no is None and not is_bulk_no(wo_no):
            # 5.12.89: الرقم يذهب إلى موديله المحفوظ من سنةٍ سابقة
            model_no = saved_model(conn, wo_no)
        # الرقم التجميعي يقبل رصيداً افتتاحياً كغيره: فالمصنع قد
        # يبدأ برصيد وزني مجمّع بلا قطع مفردة. يُعالَج بزيادة رصيده
        # بدل إنشاء سجل جديد (لأنه سجل واحد ثابت).
        if gold + small + big <= 0:
            raise ValueError(f"أدخل وزناً صحيحاً للطقم {wo_no}")
        if not is_bulk_no(wo_no):
            assert_not_legacy(wo_no)
        if wo_no in here:
            # الرقم التجميعي يقبل التكرار: رصيد وزني مجمّع لا
            # قطعة مفردة، فتعدد سطوره في الدفعة الواحدة طبيعي.
            if not is_bulk_no(wo_no):
                raise ValueError(
                    f"الباركود {wo_no} مكرر داخل نفس الدفعة")
        here.add(wo_no)
        if not is_bulk_no(wo_no) and conn.execute(
                "SELECT 1 FROM work_orders WHERE work_order_no=?"
                " AND is_deleted=0", (wo_no,)).fetchone():
            raise ValueError(f"الباركود {wo_no} مستخدم مسبقاً")
        after = gold_math.stones_after_discount(big, rate)
        reg = gold_math.registered_weight(gold, small, big, rate)
        standing = gold_math.standing_gold(gold, small, big)
        prepared.append({"model_no": model_no,
                         "wo_no": wo_no, "gold": gold, "small": small,
                         "big": big, "after": after, "reg": reg,
                         "standing": standing, "rate": rate, "wage": wage,
                         "item_type": (r.get("item_type") or "").strip()
                         or classify_item(wo_no, gold, small, big),
                         "notes": r.get("notes", "رصيد افتتاحي مخزني")})

    total_reg = round(sum(p["reg"] for p in prepared), 3)
    n = len(prepared)
    ita_id, bulk_reg = _italian_share(conn, prepared, dest_id)
    lines = []
    if round(total_reg - bulk_reg, 3) > 0:
        lines.append({"account_id": dest_id,
                      "gold_debit": round(total_reg - bulk_reg, 3),
                      "line_desc": f"رصيد افتتاحي مخزني ({n} باركود)"})
    if bulk_reg > 0:
        lines.append({"account_id": ita_id, "gold_debit": bulk_reg,
                      "line_desc": "رصيد افتتاحي — ايطالي / نواعم"})
    lines.append({"account_id": acc_id(conn, "3900"), "gold_credit": total_reg,
                  "line_desc": "مقابل أرصدة مخزنية سابقة على تشغيل النظام"})
    entry_id = post_entry(
        conn, entry_date, f"رصيد افتتاحي مخزني ({n} باركود)", lines,
        source_table="work_orders", username=username)

    created = []
    for p in prepared:
        # الرقم التجميعي سجل واحد ثابت: يُزاد رصيده بدل إنشاء سجل جديد
        if is_bulk_no(p["wo_no"]):
            bulk = get_or_create_bulk_wo(conn, username, p["wo_no"])
            conn.execute(
                "UPDATE work_orders SET registered_weight=registered_weight+?,"
                " standing_gold=standing_gold+?, gold_weight=gold_weight+?"
                " WHERE id=?",
                (p["reg"], p["standing"], p["gold"], bulk["id"]))
            log_action(conn, username, "update", "work_orders", bulk["id"],
                       f"رصيد افتتاحي تجميعي +{_nf.f2(p['reg'], sep=False)}")
            created.append({"id": bulk["id"], "work_order_no": p["wo_no"],
                            "registered_weight": p["reg"]})
            continue
        barcode_path = generate_work_order_barcode(p["wo_no"])
        cur = conn.execute(
            "INSERT INTO work_orders(model_no,work_order_no,gross_weight,"
            "stones_weight,"
            "gold_weight,small_stones,big_stones,item_type,"
            "stones_after_discount,"
            "standing_gold,discount_rate,registered_weight,wage_per_gram,"
            "barcode_path,notes,entry_id,created_by)"
            " VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (p.get("model_no"),
             p["wo_no"], p["standing"], round(p["small"] + p["big"], 3),
             p["gold"], p["small"], p["big"], p["item_type"], p["after"],
             p["standing"], p["rate"], p["reg"], p["wage"], barcode_path,
             p["notes"], entry_id, username))
        wo_id = cur.lastrowid
        conn.execute("UPDATE work_orders SET stock_account_id=? WHERE id=?",
                     (dest_id, wo_id))
        log_action(conn, username, "create", "work_orders", wo_id,
                   f"opening reg={p['reg']}")
        created.append({"id": wo_id, "work_order_no": p["wo_no"],
                        "registered_weight": p["reg"]})
    # ربط القيد بأول طقم في الدفعة: بدونه يبقى `source_id` فارغاً
    # فلا يعرف كشف الحساب أي مستند يفتح عند التعديل أو المعاينة.
    if created:
        conn.execute(
            "UPDATE journal_entries SET source_id=? WHERE id=?",
            (created[0]["id"], entry_id))

    # حفظ حصة كل سطر كما أُدخلت — تُقرأ عند التعديل بدل رصيد
    # الطقم التراكمي (يهمّ خصوصاً الرقم التجميعي).
    for i, (p_, c_) in enumerate(zip(prepared, created)):
        conn.execute(
            "INSERT INTO wo_batch_lines(entry_id,work_order_id,model_no,"
            "wo_no,gold,small_stones,big_stones,discount_rate,"
            "registered_weight,wage_per_gram,notes,seq)"
            " VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
            (entry_id, c_["id"], p_.get("model_no"), p_["wo_no"],
             p_["gold"], p_["small"], p_["big"], p_["rate"],
             p_["reg"], p_.get("wage", 0), p_.get("notes", ""), i))

    return {"entry_id": entry_id, "total_registered": total_reg,
            "items": created}


# الطرف الدائن الآلي لأي زيادة في أوزان الطقوم — لا يختاره المستخدم.
# الذهب لا يُخلق من العدم: الزيادة تحويل مخزني بين الأصول (Asset→Asset)
# لا إيراد، فلا تتضخم الإيرادات وهمياً ويبقى ميزان الذهب سليماً.
WO_INCREASE_ACCOUNT = "1250"     # مخزون تسويات أوزان الطقوم (أصل)

# الحسابات المقابلة المتاحة عند **النقص** فقط (وجهة النقص يحددها المستخدم).
ADJUST_CONTRA_ACCOUNTS = [
    ("1100", "خزينة التصنيع (ذهب خام تحت التشغيل)"),
    ("1310", "صندوق كسر عيار 18"),
    ("1320", "صندوق كسر عيار 21"),

    ("5125", "فاقد التصفية والصب"),
    ("5140", "فاقد بيع الذهب"),
    ("5520", "الفصوص والأحجار المصروفة للتصنيع"),
    ("1250", "مخزون تسويات أوزان الطقوم"),
    ("5110", "فاقد تشغيلي — قسم التصنيع (خياس)"),
    ("5120", "الفاقد الفني للصب"),
    ("5130", "خسائر فروقات الجرد — الذهب المشغول"),
    ("4300", "أرباح فروقات الجرد والتسويات"),
]


def adjust_wo_weight(conn, wo_id, new_gold, new_small, new_big, username,
                     notes="", contra_code=None):
    """تسوية أوزان طقم بقيد **مزدوج وزني** كامل.

    فرق الوزن المقيد يُرحَّل بطرفين متوازنين: الذهب المشغول (1200) في
    طرف، والحساب المقابل الذي **يحدّده المستخدم** في الطرف الآخر —
    فلا يختلّ ميزان الذهب أبداً:

        زيادة (الجديد > القديم):
            من حـ/ الذهب المشغول (1200)        مدين بالفارق
                إلى حـ/ الحساب المقابل           دائن بالفارق
            (مثال: الزيادة مصدرها مخزون الخامات أو الكسر)

        نقص (الجديد < القديم):
            من حـ/ الحساب المقابل               مدين بالفارق
                إلى حـ/ الذهب المشغول (1200)     دائن بالفارق
            (مثال: النقص وجهته الفاقد أو عاد للخامات)

    **الزيادة**: الطرف الدائن آلي وإجباري إلى حساب «تسوية الزيادة في
    الطقوم» (4310) ولا يختاره المستخدم.
    **النقص**: `contra_code` إلزامي ويحدد وجهة النقص (فاقد/خامات/كسر)
    من `ADJUST_CONTRA_ACCOUNTS`.

    البيان: «زيادة/نقص في الباركود X»، وتظهر العملية في كشف الذهب
    المشغول كعملية «تسوية».
    """
    wo = conn.execute("SELECT * FROM work_orders WHERE id=? AND is_deleted=0",
                      (wo_id,)).fetchone()
    if not wo:
        raise ValueError("الطقم غير موجود")
    if wo["is_bulk"] or is_bulk_no(wo["work_order_no"]):
        raise ValueError(f"الرقم التجميعي {wo['work_order_no']}"
                         " يُعدَّل بالتوريد لا بالتسوية")
    new_gold = round(float(new_gold or 0), 3)
    new_small = round(float(new_small or 0), 3)
    new_big = round(float(new_big or 0), 3)
    if new_gold < 0 or new_small < 0 or new_big < 0:
        raise ValueError("الأوزان لا تقبل السالب")
    if new_gold + new_small + new_big <= 0:
        raise ValueError("لا يمكن تصفير الطقم بالكامل")
    rate = wo["discount_rate"]
    new_after = gold_math.stones_after_discount(new_big, rate)
    new_reg = gold_math.registered_weight(new_gold, new_small, new_big, rate)
    new_standing = gold_math.standing_gold(new_gold, new_small, new_big)
    diff = round(new_reg - wo["registered_weight"], 3)
    entry_id = None
    if abs(diff) >= 0.001:
        # الطقم في بيته: التسوية على حساب مخزنه لا على المشغول دائماً
        from models import stock_home
        worked = stock_home.home_account(conn, wo)
        no = wo["work_order_no"]
        if diff > 0:
            # الزيادة: الطرف الدائن آلي وإجباري — «مخزون تسويات أوزان
            # الطقوم» (تحويل مخزني بين الأصول)
            adj = acc_id(conn, WO_INCREASE_ACCOUNT)
        else:
            # النقص: وجهة النقص يحددها المستخدم صراحةً
            if not contra_code:
                raise ValueError(
                    "حدّد الحساب المقابل للنقص — القيد الوزني يجب أن يكون "
                    "مزدوجاً (وجهة النقص: فاقد أو خامات أو كسر)")
            adj = acc_id(conn, str(contra_code).strip())
            if adj == worked:
                raise ValueError(
                    "الحساب المقابل لا يصح أن يكون الذهب المشغول نفسه")
        if diff > 0:
            lines = [
                {"account_id": worked, "gold_debit": diff,
                 "line_desc": f"تسوية: زيادة في الباركود {no}"},
                {"account_id": adj, "gold_credit": diff,
                 "line_desc": f"تسوية وزن الباركود {no}"},
            ]
            label = f"زيادة في الباركود {no}"
        else:
            lines = [
                {"account_id": adj, "gold_debit": -diff,
                 "line_desc": f"تسوية وزن الباركود {no}"},
                {"account_id": worked, "gold_credit": -diff,
                 "line_desc": f"تسوية: نقص في الباركود {no}"},
            ]
            label = f"نقص في الباركود {no}"
        entry_id = post_entry(
            conn, __import__("datetime").date.today().isoformat(),
            f"تسوية وزن — {label}", lines,
            source_table="wo_adjust", source_id=wo_id,
            username=username, note=(notes or label))
    item_type = classify_item(wo["work_order_no"], new_gold, new_small, new_big)
    conn.execute(
        "UPDATE work_orders SET gold_weight=?, small_stones=?, big_stones=?,"
        " stones_after_discount=?, standing_gold=?, registered_weight=?,"
        " gross_weight=?, stones_weight=?, item_type=? WHERE id=?",
        (new_gold, new_small, new_big, new_after, new_standing, new_reg,
         new_standing, round(new_small + new_big, 3), item_type, wo_id))
    log_action(conn, username, "update", "work_orders", wo_id,
               f"weight adj diff={diff}")
    return {"id": wo_id, "diff": diff, "new_reg": new_reg,
            "entry_id": entry_id, "item_type": item_type,
            "contra_code": (WO_INCREASE_ACCOUNT if diff > 0 else contra_code)}


def item_history(conn, wo_no):
    """حركة الطقم (Item History): جدول زمني لكل حركات باركود معيّن —
    توريد، مبيعات، مرتجع، تسوية — مع الجهة المقابلة والأوزان ونوعه.

    تُعاد الصفوف مرتبة زمنياً تصاعدياً.
    """
    wo = get_wo_by_no(conn, wo_no)
    if not wo:
        raise ValueError(f"لا يوجد طقم بالباركود {wo_no}")
    from models import wo_moves
    rows = []
    # التوريد (إنشاء الطقم)
    src_entry = conn.execute(
        "SELECT entry_date FROM journal_entries WHERE id=?",
        (wo["entry_id"],)).fetchone() if wo["entry_id"] else None
    # 5.3.2: في أي فاتورة وارد ودفعة ومرجع سُجّل الطقم
    _bi = None
    if wo["entry_id"]:
        try:
            from models import supply_docs as _sd
            _bi = _sd.batch_info(conn, wo["entry_id"])
        except Exception:
            _bi = None
    rows.append({
        "kind": "توريد", "date": (src_entry["entry_date"] if src_entry
                                  else (wo["created_at"] or "")[:10]),
        "party": ("أُدخل بفاتورة مشتريات"
                  if wo_moves.BUY_NOTE in str(wo["notes"] or "")
                  else "أُدخل عبر مرتجع — بلا توريد"
                  if wo_moves.birth(wo) == wo_moves.SOLD
                  else (_bi["label"] if _bi else "خزينة التصنيع")),
        "batch": _bi,
        "gold": wo["gold_weight"], "small": wo["small_stones"],
        "big": wo["big_stones"], "reg": wo["registered_weight"],
        "left": (wo["registered_weight"] if not wo["is_bulk"]
                 and wo["entry_id"] else ""),
        "type": wo["item_type"] or "—"})
    _left, _bad, _rank = {}, set(), {}
    # المبيعات والمرتجعات من بنود الفواتير — بترتيب السلسلة المنظّمة
    # (4.75): حركات اليوم الواحد بالتناوب بيع ← مرتجع، لا بمعرّف الفاتورة
    _its = conn.execute(
            "SELECT i.*, it.registered_weight rw,"
            " e.name party FROM invoice_items it"
            " JOIN invoices i ON i.id=it.invoice_id"
            " LEFT JOIN entities e ON e.id=i.customer_id"
            " WHERE it.work_order_id=? AND i.is_deleted=0"
            " ORDER BY i.invoice_date, i.id", (wo["id"],)).fetchall()
    if not wo["is_bulk"]:
        _mv = {}
        for r in _its:
            if r["kind"] in ("sale", "sale_return"):
                m = _mv.setdefault(r["id"], {"id": r["id"], "kind": r["kind"],
                                            "date": r["invoice_date"],
                                            "w": 0.0})
                m["w"] += float(r["rw"] or 0)
        # وقت تسجيل كل فاتورة وتعديلات وزن التوريد: موضعها في السلسلة
        _adj = wo_moves.adj_moves(conn, [wo["id"]]).get(wo["id"], [])
        if _adj and _mv:
            q = ",".join("?" * len(_mv))
            for r in conn.execute(f"SELECT id, created_at FROM invoices"
                                  f" WHERE is_deleted=0 AND id IN ({q})",
                                  list(_mv)):
                _mv[r["id"]]["c"] = r["created_at"]
            wo_moves._seat(conn, list(_mv.values()))
        _all = list(_mv.values()) + _adj
        _tr = wo_moves.trail(_all, wo_moves.birth(wo),
                             wo["registered_weight"])
        _rank = {m["id"]: n for n, (m, _r, _o) in enumerate(_tr)}
        # 4.82: ما بقي في الخزنة بعد كل حركة — بيعُ جزءٍ يُرى باقيه
        _left = {m["id"]: r for m, r, _o in _tr}
        # 4.85: الحركة التي لا تسمح بها حالتها تُعلَّم — رسالة الرفض تُحيل
        # إليها هنا بأرقام فواتيرها
        _bad = {m["id"] for m in wo_moves.violations(
            _all, wo_moves.birth(wo), wo["registered_weight"])}
        # وزن التوريد بعد أن تحرّك الطقم: من يومه (لا من أول السلسلة)
        if _adj:
            for a in _adj:
                rows.append({
                    "kind": "تعديل توريد", "date": a["date"],
                    "party": ("زيادة" if a["w"] > 0 else "نقص")
                    + " في وزن التوريد — حركاته السابقة كما هي",
                    "gold": "", "small": "", "big": "",
                    "reg": round(float(a["w"]), 3),
                    "left": _left.get(a["id"], ""),
                    "_rank": _rank.get(a["id"], 10 ** 9),
                    "type": wo["item_type"] or "—"})
            # صفّ التوريد يبدأ بوزنه يوم وُرّد
            rows[0]["left"] = round(float(wo["registered_weight"] or 0)
                                    - sum(float(a["w"]) for a in _adj), 3)
        _its = sorted(_its, key=lambda r: (r["invoice_date"] or "",
                                           _rank.get(r["id"], 10 ** 9),
                                           r["id"]))
    from models import invoices as _iv
    for it in _its:
        rows.append({
            "kind": _iv.move_word(it["kind"], _iv.trade_of(it),
                                  "مبيعات", "مرتجع"),
            "date": it["invoice_date"], "party": it["party"] or "—",
            "gold": "", "small": "", "big": "", "reg": it["rw"],
            "left": _left.get(it["id"], ""), "inv": it["invoice_no"],
            "inv_id": it["id"], "bad": it["id"] in _bad, "_rank": _rank.get(it["id"], 10 ** 9),
            "type": wo["item_type"] or "—"})
    # تسويات الوزن على هذا الطقم
    for a in conn.execute(
            "SELECT e.entry_date d, e.user_note note FROM journal_entries e"
            " WHERE e.source_table='wo_adjust' AND e.source_id=?"
            " AND e.is_deleted=0 ORDER BY e.entry_date, e.id",
            (wo["id"],)).fetchall():
        rows.append({
            "kind": "تسوية", "date": a["d"], "party": a["note"] or "—",
            "gold": "", "small": "", "big": "", "reg": "", "left": "",
            "type": wo["item_type"] or "—"})
    # أصل الطقم أولاً دائماً (4.85): المُدخَل بمرتجعٍ مؤرَّخٍ قبل إنشاء
    # بطاقته كان يظهر أصله بعد حركاته
    rows[1:] = sorted(rows[1:], key=lambda r: (r["date"] or "",
                                               r.pop("_rank", 10 ** 9)))
    return wo, rows


# ══════════════════════════════════════════════════════════════════
# تحليلات دوران المخزون — تتبّع فردي على مستوى الباركود
# ══════════════════════════════════════════════════════════════════

TURNOVER_PANELS = [
    ("first_sale", "مبيعات من أول مرة",
     "مخزون ممتاز سريع الحركة — خرج مرة واحدة ولم يُرتجع"),
    ("resold_few", "أطقم خارجة أقل من 5 مرات",
     "خرجت 2 إلى 5 مرات — حركة طبيعية"),
    ("resold_many", "مبيعات خارجة أكثر من 5 مرات",
     "خرجت 6 مرات فأكثر — تكرار عالٍ يستدعي المراجعة"),
    ("returned_once", "أطقم مرتجعة لأول مرة",
     "مخزون مسترد ينتظر إعادة البيع"),
    ("returned_few", "أطقم مرتجعة أقل من 5 مرات",
     "أُرجعت 2 إلى 5 مرات — تحتاج مراجعة تسعير أو تصميم"),
    ("returned_many", "أطقم مرتجعة أكثر من 5 مرات",
     "أُرجعت 6 مرات فأكثر — مخزون حرج مرشّح للتكسير"),
]

# التتبّع على مستوى **الباركود الفردي** لا رقم الفاتورة: تُحسب
# حركات الخروج (بيع) والدخول (مرتجع) لكل طقم على حدة، فإرجاع بعض
# أطقم فاتورة لا يؤثر على بقيتها إطلاقاً.
# الحركات مُرشَّحة **بتاريخ الفاتورة** لا بتاريخ إنشاء الطقم.
# الترشيح بتاريخ الإنشاء كان يُظهر أطقماً تحرّكت في فترات سابقة
# داخل أي فترة يختارها المستخدم — فتفقد التحليلات معناها.
_MOVES_CTE = """
    WITH moves AS (
        SELECT it.work_order_id AS wid,
               SUM(CASE WHEN i.kind='sale'        THEN 1 ELSE 0 END) AS out_n,
               SUM(CASE WHEN i.kind='sale_return' THEN 1 ELSE 0 END) AS in_n,
               MAX(CASE WHEN i.kind='sale' THEN i.invoice_date END) AS last_out
        FROM invoice_items it
        JOIN invoices i ON i.id = it.invoice_id AND i.is_deleted = 0
        WHERE 1=1 {LIVE} {PERIOD}
        GROUP BY it.work_order_id
    )
"""

_PANEL_WHERE = {
    # خرج مرة واحدة · بلا مرتجع · وحالته مباع
    "first_sale":     "m.out_n = 1 AND m.in_n = 0 AND w.status = 'sold'",
    # خرج 2 إلى 5 مرات (حركة متكررة طبيعية)
    "resold_few":     "m.out_n BETWEEN 2 AND 5 AND w.status = 'sold'",
    # خرج 6 مرات فأكثر (تكرار عالٍ)
    "resold_many":    "m.out_n >= 6 AND w.status = 'sold'",
    # أُرجع مرة واحدة · وحالته بالمخزن
    "returned_once":  "m.in_n = 1 AND w.status = 'in_stock'",
    # أُرجع 2 إلى 5 مرات
    "returned_few":   "m.in_n BETWEEN 2 AND 5 AND w.status = 'in_stock'",
    # أُرجع 6 مرات فأكثر — مخزون حرج
    "returned_many":  "m.in_n >= 6 AND w.status = 'in_stock'",
}


def turnover_panel(conn, panel, date_from=None, date_to=None):
    """أطقم لوحة معيّنة: الباركود · الوزن المقيد · الوزن القائم."""
    where = _PANEL_WHERE.get(panel)
    if not where:
        raise ValueError(f"لوحة غير معروفة: {panel}")
    params = []
    period = ""
    if date_from:
        period += " AND i.invoice_date >= ?"
        params.append(date_from)
    if date_to:
        period += " AND i.invoice_date <= ?"
        params.append(date_to)
    # 5.12.51: الفاتورة الملغاة بعكس ومستند عكسها ليسا خروجاً ولا رجوعاً
    from models import reversal as _rv
    cte = _MOVES_CTE.replace("{PERIOD}", period).replace(
        "{LIVE}", _rv.live(conn, "i"))
    rows = conn.execute(
        cte +
        " SELECT w.work_order_no AS wo, w.registered_weight AS reg,"
        " w.standing_gold AS standing, m.out_n, m.in_n,"
        # البائع = آخر عميل أخذ الطقم · المُرجِع = آخر من أرجعه.
        # كلاهما يُجلب، والواجهة تعرض المناسب لطبيعة اللوحة.
        " (SELECT en.name FROM invoice_items it2"
        "   JOIN invoices i2 ON i2.id = it2.invoice_id"
        "   JOIN entities en ON en.id = i2.customer_id"
        "  WHERE it2.work_order_id = w.id AND i2.is_deleted = 0"
        "    AND i2.kind = 'sale'" + _rv.live(conn, "i2") +
        "  ORDER BY i2.invoice_date DESC, i2.id DESC LIMIT 1) AS buyer,"
        " (SELECT en.name FROM invoice_items it3"
        "   JOIN invoices i3 ON i3.id = it3.invoice_id"
        "   JOIN entities en ON en.id = i3.customer_id"
        "  WHERE it3.work_order_id = w.id AND i3.is_deleted = 0"
        "    AND i3.kind = 'sale_return'" + _rv.live(conn, "i3") +
        "  ORDER BY i3.invoice_date DESC, i3.id DESC LIMIT 1) AS returner,"
        " w.is_bulk AS is_bulk"
        " FROM work_orders w"
        " JOIN moves m ON m.wid = w.id"
        f" WHERE w.is_deleted = 0 AND ({where})"
        " ORDER BY w.work_order_no", params).fetchall()
    return [{"wo": r["wo"], "reg": round(r["reg"] or 0, 2),
             "standing": round(r["standing"] or 0, 2),
             "out_n": r["out_n"], "in_n": r["in_n"],
             # الرقم التجميعي رصيد مجمّع لا قطعة، فلا يُنسب لشخص
             "buyer": ("—" if r["is_bulk"] else (r["buyer"] or "—")),
             "returner": ("—" if r["is_bulk"]
                          else (r["returner"] or "—"))} for r in rows]


def turnover_all(conn, date_from=None, date_to=None):
    """اللوحات الأربع مع بنودها وإجمالياتها."""
    out = {}
    for key, title, hint in TURNOVER_PANELS:
        items = turnover_panel(conn, key, date_from, date_to)
        out[key] = {
            "title": title, "hint": hint, "items": items,
            "count": len(items),
            "total_reg": round(sum(i["reg"] for i in items), 2),
            "total_standing": round(sum(i["standing"] for i in items), 2),
        }
    return out


def saved_model(conn, wo_no):
    """موديل الرقم المحفوظ من سنةٍ سابقة — أو None (`model_years`)."""
    from models import model_years
    try:
        return model_years.saved_model(conn, wo_no) or None
    except Exception:                            # noqa: BLE001
        return None


# 5.12.100: رقمٌ غير موجود بِيع والخزنة بالأرقام («محلات»/«عميل»)
NUMERIC_SALE_NOTE = "طقم غير مسجّل بِيع مباشرةً — الخزنة بالأرقام"
# 5.12.133: طقمٌ جديد دخل بفاتورة مشتريات (فيه `wo_moves.BUY_NOTE`)
PURCHASE_NOTE = "طقم جديد أُدخل بفاتورة مشتريات"


def create_return_stub(conn, wo_no, gold, small_stones, big_stones,
                       discount_rate, wage_per_gram, username,
                       notes="طقم غير مسجّل أُدخل عبر مرتجع"):
    """ينشئ طقماً غير مسجّل عائداً بمرتجع، بحالة «مباع».

    **المنطق المحاسبي**: البضاعة العائدة كانت خارج المصنع أصلاً، فلا
    يجوز إثباتها في المخزون مرتين. لذلك يُنشأ السجل بحالة `sold` بلا
    أي قيد مالي — ثم يتولّى قيدُ المرتجع نفسه إدخالها للذهب المشغول
    مقابل ذمة العميل. فيبقى القيد المزدوج سليماً بلا ازدواج.
    """
    wo_no = str(wo_no).strip()
    if not wo_no:
        raise ValueError("أدخل الباركود")
    if is_bulk_no(wo_no):
        raise ValueError(f"الرقم {wo_no} محجوز للرصيد التجميعي")
    assert_not_legacy(wo_no)
    if get_wo_by_no(conn, wo_no):
        raise ValueError(f"الباركود {wo_no} مسجَّل مسبقاً")
    gold = float(gold or 0)
    small = float(small_stones or 0)
    big = float(big_stones or 0)
    if gold <= 0:
        raise ValueError("أدخل وزن الذهب")
    rate = float(discount_rate if discount_rate is not None
                 else config.STONE_DISCOUNT_RATE)
    after = gold_math.stones_after_discount(big, rate)
    reg = gold_math.registered_weight(gold, small, big, rate)
    standing = gold_math.standing_gold(gold, small, big)
    conn.execute(
        "INSERT INTO work_orders(model_no,work_order_no,gold_weight,"
        "small_stones,"
        "big_stones,stones_after_discount,discount_rate,registered_weight,"
        "standing_gold,gross_weight,stones_weight,"
        "wage_per_gram,item_type,status,notes,created_by)"
        " VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,'sold',?,?)",
        (saved_model(conn, wo_no), wo_no, gold, small, big, after, rate, reg,
         standing,
         standing, round(small + big, 3),
         float(config.DEFAULT_WAGE_PER_GRAM
               if wage_per_gram is None or wage_per_gram == ''
               else wage_per_gram),
         classify_item(wo_no, gold, small, big),
         notes, username))
    log_action(conn, username, "create", "work_orders", None,
               ("طقم جديد بالمشتريات" if notes == PURCHASE_NOTE else
                "طقم مرتجع غير مسجّل")
               + f": {wo_no} بوزن مقيد {_nf.f2(reg, sep=False)}")
    return get_wo_by_no(conn, wo_no)


# ══ سطر الذهب بالوزن بلا باركود (5.12.53) ══
# «عميل» و«محلات» يسجّلون الذهب بوزنه وحده (مثلاً 100 في خانة الذهب) بلا
# باركود. والسطر يحتاج بطاقةً يُسجَّل عليها خروجه ومرتجعه وتعديله —
# فتُعطى بطاقةً **داخلية** مفتاحها «⚖» ورقمٌ لا يتكرّر، ولا يظهر هذا
# المفتاح للمستخدم في أي مكان: يُعرض بدله «بالوزن» (`shown_no`).
WEIGHT_PREFIX = "⚖"
WEIGHT_SHOWN = "بالوزن"
# 5.12.52 كانت تكتبها «وزن 1» ظاهرةً — تُحوَّل بالترقية (6d5)
LEGACY_WEIGHT_LABEL = "وزن"


def is_weight_no(no):
    """هل الرقم مفتاح سطرٍ بالوزن بلا باركود؟"""
    return str(no or "").startswith(WEIGHT_PREFIX)


def is_weight_wo(wo):
    try:
        return is_weight_no(wo["work_order_no"]) if wo is not None else False
    except (IndexError, KeyError, TypeError):
        return False


def shown_no(no, weight=WEIGHT_SHOWN):
    """الباركود كما يُعرض: سطر الوزن بلا رقم ⇒ «بالوزن» (لا مفتاحه)."""
    return weight if is_weight_no(no) else (no if no is not None else "")


def next_weight_label(conn):
    """مفتاح بطاقة سطرٍ بالوزن وحده: «⚖1» · «⚖2» … — داخليٌّ لا يُعرض.

    التالي بعد أكبر ما سُجّل، ويشمل المحذوف عمداً: مفتاحُ سطرٍ حُذف لا
    يُعاد لسطرٍ آخر، فلا تجمع حركةٌ قديمة سطرين مختلفين."""
    n = 0
    for (no,) in conn.execute(
            "SELECT work_order_no FROM work_orders WHERE work_order_no LIKE ?",
            (WEIGHT_PREFIX + "%",)):
        tail = str(no or "")[len(WEIGHT_PREFIX):].strip()
        if tail.isdigit():
            n = max(n, int(tail))
    return f"{WEIGHT_PREFIX}{n + 1}"


def retire_weight_stubs(conn, wo_ids, username, cards=True):
    """بطاقات أسطر الوزن التي لم يبقَ لها سطرٌ في فاتورةٍ قائمة (حُذف
    السطر من فاتورةٍ تُعدَّل، أو حُذفت الفاتورة) تُطوى كأنها لم تكن —
    فلا يبقى في المخزون ذهبٌ مخفيٌّ بلا رقمٍ يُرى ولا يُباع.

    * بطاقة بيعٍ بالوزن عادت إلى الخزنة: يُعكس قيد إثباتها (مدين الذهب
      المشغول / دائن الأرصدة الافتتاحية) فتُحذف معه.
    * بطاقة مرتجعٍ بالوزن صارت «مباعة» ثانيةً: لا قيد لها — تُحذف فقط.
    وما بقي له سطرٌ في فاتورةٍ قائمة لا يُمسّ (مرتجعٌ أعاده إلى الخزنة ذهبٌ
    في اليد فعلاً).

    5.12.133: وكذلك بطاقة الطقم الجديد (`_line_card`) التي أنشأها سطر
    مشترياتٍ أو مرتجعٍ لم يبقَ — حُذف السطر قبل الترحيل أو حُذفت فاتورته.
    كانت تبقى طقماً «خارج الخزنة» لم يوجد قط: يُعدّ في دليل الموديلات
    وأوزانها، ويُقترح وزنه الأول إن أُعيد إدخال الباركود."""
    from models.wo_moves import RETIRED_NOTE
    done, held = 0, None
    for wid in dict.fromkeys(i for i in (wo_ids or []) if i):
        wo = conn.execute("SELECT * FROM work_orders WHERE id=?"
                          " AND is_deleted=0", (wid,)).fetchone()
        card = cards and wo is not None and _line_card(wo)
        if not wo or not (card or is_weight_no(wo["work_order_no"])):
            continue
        live = conn.execute(
            "SELECT 1 FROM invoice_items it JOIN invoices i"
            " ON i.id=it.invoice_id AND i.is_deleted=0"
            " WHERE it.work_order_id=? LIMIT 1", (wid,)).fetchone()
        if live:
            continue
        if card:
            if held is None:
                from models import pending
                held = pending.held_wo_ids(conn)
            if wid in held or conn.execute(
                    "SELECT 1 FROM wo_weight_edits WHERE work_order_id=?"
                    " LIMIT 1", (wid,)).fetchone():
                continue             # في فاتورةٍ معلّقة، أو عُدّل وزنه صراحةً
            conn.execute("UPDATE work_orders SET is_deleted=1,"
                         " notes=COALESCE(notes,'')||? WHERE id=?",
                         (RETIRED_NOTE, wid))
            log_action(conn, username, "soft_delete", "work_orders", wid,
                       f"طيّ بطاقة الباركود {wo['work_order_no']}: لم يبقَ له"
                       " سطرٌ في فاتورة")
            done += 1
            continue
        if wo["status"] == "in_stock" and wo["entry_id"]:
            e = conn.execute("SELECT is_deleted FROM journal_entries"
                             " WHERE id=?", (wo["entry_id"],)).fetchone()
            if e and not e["is_deleted"]:
                from services.audit import reverse_entry
                reverse_entry(conn, wo["entry_id"], username)
        conn.execute("UPDATE work_orders SET is_deleted=1 WHERE id=?"
                     " AND is_deleted=0", (wid,))
        log_action(conn, username, "soft_delete", "work_orders", wid,
                   "طيّ بطاقة سطرٍ بالوزن لم يبقَ لها سطرٌ في فاتورة")
        done += 1
    return done


def _line_card(wo):
    """بطاقةٌ لم ينشئها إلا سطر فاتورة: طقمٌ جديد بالمشتريات أو مرتجعٌ غير
    مسجّل (أو بيعٌ والخزنة بالأرقام) — لا توريد لها ولا رصيد افتتاحي."""
    from models import wo_moves
    if wo["is_bulk"] or wo["entry_id"] or is_weight_no(wo["work_order_no"]):
        return False
    return (wo_moves.is_stub(wo)
            or str(wo["notes"] or "").startswith(NUMERIC_SALE_NOTE))


def is_retired(wo):
    """بطاقةٌ طُويت مع مستندها — تعود باستعادته (لا ما حذفه المستخدم)."""
    from models.wo_moves import RETIRED_NOTE
    return RETIRED_NOTE in str(wo["notes"] or "")


def revive_weight_stubs(conn, wo_ids, username):
    """عكس `retire_weight_stubs` (5.12.119): فاتورةٌ فيها سطرٌ بالوزن وحده
    تُستعاد بعد حذفها — تعود بطاقته المخفية، وقيدُ إثباتها إن كان لها قيد
    طُوي معها. (كانت الاستعادة تُرفض.)"""
    from models.wo_moves import RETIRED_NOTE
    for wid in dict.fromkeys(i for i in (wo_ids or []) if i):
        wo = conn.execute("SELECT * FROM work_orders WHERE id=?"
                          " AND is_deleted=1", (wid,)).fetchone()
        if wo and is_retired(wo):
            if get_wo_by_no(conn, wo["work_order_no"]):
                raise ValueError(
                    f"الباركود {wo['work_order_no']} أُدخل من جديد بعد حذف"
                    " هذه الفاتورة — لا يدخل مرتين.\nاحذف إدخاله الجديد"
                    " أولاً إن أردت استعادتها.")
            conn.execute("UPDATE work_orders SET is_deleted=0,"
                         " notes=REPLACE(notes,?,'') WHERE id=?",
                         (RETIRED_NOTE, wid))
            log_action(conn, username, "restore", "work_orders", wid,
                       f"عودة بطاقة الباركود {wo['work_order_no']} مع"
                       " استعادة فاتورته")
            continue
        if not wo or not is_weight_no(wo["work_order_no"]):
            continue
        conn.execute("UPDATE work_orders SET is_deleted=0 WHERE id=?", (wid,))
        if wo["entry_id"]:
            conn.execute(
                "UPDATE journal_entries SET is_deleted=0, deleted_by=NULL,"
                " deleted_at=NULL WHERE id=? AND is_deleted=1 AND"
                " source_table='work_orders'", (wo["entry_id"],))
            from models import integrity
            integrity.mark(conn, wo["entry_id"])
        log_action(conn, username, "restore", "work_orders", wid,
                   "عودة بطاقة سطرٍ بالوزن مع استعادة فاتورته")


def migrate_weight_labels(conn):
    """أسطر الوزن التي كتبتها 5.12.52 «وزن N» ظاهرةً ⇒ «⚖N» الداخلي.

    تُعرف بثلاثتها معاً: الصيغة «وزن» ثم رقم، وبلا موديل، وأنشأتها شاشة
    المبيعات نفسها (بيعاً مباشراً أو مرتجعاً) — لا رقمٌ كتبه المستخدم."""
    done = 0
    # يشمل المحذوف عمداً: سطرٌ حُذف برقمه الظاهر يُحوَّل كذلك — فلا يعود
    # «وزن N» القديم يظهر في سجلٍّ أو حركةٍ سابقة
    for r in conn.execute(
            "SELECT id, work_order_no, is_deleted FROM work_orders"
            " WHERE work_order_no LIKE ?"
            " AND COALESCE(TRIM(model_no),'')=''"
            " AND notes IN ('طقم أُدخل مباشرةً من شاشة المبيعات',"
            " 'طقم غير مسجّل أُدخل عبر مرتجع')",
            (LEGACY_WEIGHT_LABEL + " %",)).fetchall():
        tail = str(r["work_order_no"])[len(LEGACY_WEIGHT_LABEL):].strip()
        if not tail.isdigit():
            continue
        new = next_weight_label(conn)
        conn.execute("UPDATE work_orders SET work_order_no=? WHERE id=?",
                     (new, r["id"]))
        done += 1
    return done


def create_direct_stock(conn, wo_no, gold, small_stones, big_stones,
                        discount_rate, wage_per_gram, entry_date, username):
    """طقمٌ يُباع مباشرةً من شاشة المبيعات بلا شاشة الوارد (نوع «عميل»).

    **المنطق المحاسبي**: الطقم في يد صاحب الحساب فعلاً قبل بيعه، فيُثبت
    في المخزون أولاً بقيد الرصيد الافتتاحي المخزني نفسه (مدين الذهب
    المشغول / دائن الأرصدة الافتتاحية 3900) بتاريخ الفاتورة — ثم يُخرجه
    قيدُ البيع إلى ذمة العميل كأي طقم. فلا يصير المخزون سالباً، ويبقى
    للطقم رقمه وحركته في «حركة الطقم» والكشوف.
    """
    wo_no = str(wo_no).strip()
    if not wo_no:
        raise ValueError("أدخل الباركود")
    if is_bulk_no(wo_no):
        raise ValueError(f"الرقم {wo_no} محجوز للرصيد التجميعي")
    if float(gold or 0) <= 0:
        raise ValueError("أدخل وزن الذهب")
    opening_stock_batch(conn, [{
        "wo_no": wo_no, "gold": gold, "small_stones": small_stones,
        "big_stones": big_stones,
        "discount_rate": (config.STONE_DISCOUNT_RATE if discount_rate is None
                          else discount_rate),
        "wage_per_gram": wage_per_gram,
        "notes": "طقم أُدخل مباشرةً من شاشة المبيعات"}],
        entry_date, username)
    return get_wo_by_no(conn, wo_no)


# ══════════════════════════════════════════════════════════════════
# تسويات أوزان الأطقم (حذف · زيادة · نقص)
# ══════════════════════════════════════════════════════════════════

ADJUST_ACCOUNT = "1250"          # مخزون تسويات أوزان الطقوم


def adjust_or_delete_wo(conn, wo_id, username, new_gold=None,
                        new_small=None, new_big=None, delete=False,
                        adjust_date=None, notes=""):
    """يحذف طقماً أو يعدّل وزنه مقابل **حساب التسويات** (1250).

    **المنطق المحاسبي**:

    * **حذف الطقم** → خرج من المخزون:
          دائن حـ/ الذهب المشغول (1200)   بالوزن المقيد
          مدين حـ/ تسويات (1250)
          البيان: «حذف الباركود ####»

    * **نقص الوزن** → نفس الاتجاه بفرق الوزن:
          البيان: «تعديل وزن الباركود ####»

    * **زيادة الوزن** → دخل للمخزون:
          مدين حـ/ الذهب المشغول (1200)   بفرق الوزن
          دائن حـ/ تسويات (1250)
          البيان: «زيادة في الباركود ####»

    فيبقى ميزان الذهب متوازناً دائماً، ويظهر أثر كل تسوية في كشف
    حساب التسويات باسم الباركود صراحةً.
    """
    import datetime as _dt

    wo = conn.execute("SELECT * FROM work_orders WHERE id=? AND is_deleted=0",
                      (wo_id,)).fetchone()
    if not wo:
        raise ValueError("الطقم غير موجود أو محذوف مسبقاً")
    # الطقم المباع يقبل التسوية أيضاً: تصحيح وزن مُدخل خطأً واجب
    # سواء بقي بالمخزن أو خرج. الفرق أن أثر التسوية يقع على حساب
    # العميل الذي أخذه لا على الذهب المشغول — وهو ما يفعله القيد
    # أصلاً (دائن 1200 / مدين 1250) فيبقى الميزان سليماً.
    if wo["is_bulk"]:
        raise ValueError(f"الرقم التجميعي {wo['work_order_no']}"
                         " يُعدَّل بالتوريد لا بالتسوية")

    date = adjust_date or _dt.date.today().isoformat()
    old_reg = round(wo["registered_weight"] or 0, 3)
    wo_no = wo["work_order_no"]

    if delete:
        # حذف طقمٍ تحرّك يترك فواتيره بلا أصل (4.75)
        from models import wo_moves
        wo_moves.assert_deletable(conn, [wo_id])
        diff = -old_reg
        label = f"حذف الباركود {wo_no}"
    else:
        g = float(new_gold if new_gold is not None else wo["gold_weight"])
        sm = float(new_small if new_small is not None else wo["small_stones"])
        bg = float(new_big if new_big is not None else wo["big_stones"])
        if g <= 0:
            raise ValueError("وزن الذهب يجب أن يكون أكبر من صفر")
        rate = wo["discount_rate"]
        new_reg = round(gold_math.registered_weight(g, sm, bg, rate), 3)
        diff = round(new_reg - old_reg, 3)
        if abs(diff) < 0.001:
            raise ValueError("لا تغيير في الوزن المقيد")
        from models import wo_moves as _wmr
        _rem = _wmr.state(conn, wo)["rem"]
        if _rem > _wmr.EPS and _rem + diff < -0.001:
            # 5.12.115: كان يبلغ الحارس فيُرفض برسالةٍ عن الحسابات
            raise ValueError(
                f"الطقم {wo_no}: الباقي منه في الخزنة {_nf.f2(_rem)} جم فقط،"
                f" والتسوية تنقصه {_nf.f2(-diff)} جم.\n"
                "صحّح فاتورة بيعه أو مرتجعه أولاً، أو اجعل النقص في حدود"
                " الباقي.")
        label = (f"زيادة في الباركود {wo_no}" if diff > 0
                 else f"تعديل وزن الباركود {wo_no}")

    amount = abs(diff)
    from models import stock_home
    mash = stock_home.home_account(conn, wo)     # حساب مخزن الطقم
    adj = acc_id(conn, ADJUST_ACCOUNT)
    if diff < 0:
        # خروج من المخزون: دائن الذهب المشغول / مدين التسويات
        lines = [{"account_id": adj, "gold_debit": amount,
                  "line_desc": label},
                 {"account_id": mash, "gold_credit": amount,
                  "line_desc": label}]
    else:
        # دخول للمخزون: مدين الذهب المشغول / دائن التسويات
        lines = [{"account_id": mash, "gold_debit": amount,
                  "line_desc": label},
                 {"account_id": adj, "gold_credit": amount,
                  "line_desc": label}]

    entry_id = post_entry(conn, date, label, lines,
                          source_table="work_orders", source_id=wo_id,
                          username=username, note=notes or label)

    if delete:
        conn.execute("UPDATE work_orders SET is_deleted=1 WHERE id=?",
                     (wo_id,))
    else:
        # 5.12.99: طقمٌ له فواتير (بِيع ثم رُدّ مثلاً) — الفرق حلقةٌ في
        # سلسلته بيومه، كتعديل التوريد (`_reweigh`): وإلا حُسب ما في الخزنة
        # منه بوزن مرتجعه القديم، فاختلف عن الحساب ورفض الحارس التسوية
        from models import wo_moves as _wm0
        _inv = _wm0.invoice_moves(_wm0.moves_of(conn, wo_id))
        if _inv:
            day = max([str(date)[:10]]
                      + [str(m["date"] or "")[:10] for m in _inv])
            _wm0.ensure_edits(conn)
            conn.execute(
                "INSERT INTO wo_weight_edits(work_order_id,entry_id,"
                "edit_date,delta,old_weight,new_weight,created_by,inside,"
                "after_id) VALUES(?,?,?,?,?,?,?,1,?)",
                (wo_id, entry_id, day, diff, old_reg, new_reg, username,
                 _wm0.last_invoice_id(conn)))
        else:
            _wm0.flatten_edits(conn, wo_id)
        after = gold_math.stones_after_discount(bg, rate)
        standing = gold_math.standing_gold(g, sm, bg)
        conn.execute(
            "UPDATE work_orders SET gold_weight=?, small_stones=?,"
            " big_stones=?, stones_after_discount=?, standing_gold=?,"
            " gross_weight=?, stones_weight=?, registered_weight=?,"
            " item_type=? WHERE id=?",
            (g, sm, bg, after, standing, standing, round(sm + bg, 3),
             new_reg, classify_item(wo_no, g, sm, bg), wo_id))

    # «قيد … كان …»: منها تعود أوزانه بالضبط إن حُذفت التسوية (5.12.107)
    log_action(conn, username, "adjust", "work_orders", wo_id,
               f"{label} | فرق {_nf.f2(diff, sep=False, sign=True)} جم"
               f" | قيد {entry_id} | كان " + "/".join(
                   str(round(float(wo[k] or 0), 3))
                   for k in ("gold_weight", "small_stones", "big_stones")))
    from models import wo_moves as _wm
    _wm.resync(conn, [wo_id], username)
    return {"wo_no": wo_no, "old_reg": old_reg,
            "new_reg": 0.0 if delete else new_reg,
            "diff": diff, "entry_id": entry_id, "label": label}


def rename_work_order(conn, wo_id, new_no, username, reason=""):
    """يصحّح الباركود لطقم أُدخل خطأً.

    **المنطق المحاسبي**: الباركود معرّف وصفي لا يحمل قيمة مالية،
    فتغييره **لا يمسّ أي رصيد ولا قيد**. لكنه يظهر في بيانات القيود
    والفواتير، فتُحدَّث تلك البيانات معه ليبقى الأثر متسقاً ويُتتبَّع
    الطقم برقمه الجديد في كل الكشوف.
    """
    # 5.9: رمز المدير — التعديل والحذف في البرنامج مقفلان به
    from services import desk_guard
    desk_guard.require(conn, "تعديل الباركود")
    new_no = clean_no(new_no)
    if not new_no:
        raise ValueError("أدخل الباركود الجديد")
    wo = conn.execute("SELECT * FROM work_orders WHERE id=? AND is_deleted=0",
                      (wo_id,)).fetchone()
    if not wo:
        raise ValueError("الطقم غير موجود")
    old_no = wo["work_order_no"]
    if new_no == old_no:
        return {"old": old_no, "new": new_no, "changed": 0}
    if wo["is_bulk"]:
        raise ValueError(f"الرقم التجميعي {old_no} ثابتٌ لا يُعاد ترقيمه")
    if is_bulk_no(new_no):
        raise ValueError(f"الرقم {new_no} محجوز للرصيد التجميعي")
    assert_not_legacy(new_no)
    if conn.execute("SELECT 1 FROM work_orders WHERE work_order_no=?"
                    " AND is_deleted=0 AND id<>?",
                    (new_no, wo_id)).fetchone():
        raise ValueError(f"الباركود {new_no} مستخدم لطقم آخر")

    conn.execute("UPDATE work_orders SET work_order_no=?,"
                 " item_type=? WHERE id=?",
                 (new_no,
                  classify_item(new_no, wo["gold_weight"],
                                wo["small_stones"], wo["big_stones"]),
                  wo_id))

    # سطور الدفعة تحمل الرقم نصاً، والباركود مرسومٌ بالرقم القديم.
    # تركُهما يجعل ورقة الدفعة وملصق الطقم يقولان رقماً والبطاقةُ
    # رقماً آخر — وهو أسوأ من عدم التصحيح.
    try:
        conn.execute("UPDATE wo_batch_lines SET wo_no=?"
                     " WHERE work_order_id=?", (new_no, wo_id))
    except Exception:
        pass
    try:
        path = generate_work_order_barcode(new_no)
        if path:
            conn.execute("UPDATE work_orders SET barcode_path=?"
                         " WHERE id=?", (path, wo_id))
    except Exception:
        pass

    # تحديث البيانات النصية التي تذكر الرقم القديم
    changed = 0
    for tbl, col in (("journal_entries", "description"),
                     ("journal_entries", "user_note"),
                     ("journal_lines", "line_desc")):
        try:
            cur = conn.execute(
                f"UPDATE {tbl} SET {col}=REPLACE({col}, ?, ?)"
                f" WHERE {col} LIKE ?",
                (old_no, new_no, f"%{old_no}%"))
            changed += cur.rowcount or 0
        except Exception:
            pass

    log_action(conn, username, "rename", "work_orders", wo_id,
               f"تصحيح الباركود: {old_no} ← {new_no}"
               + (f" | {reason}" if reason else ""))
    return {"old": old_no, "new": new_no, "changed": changed}


def batch_dest_line(conn, entry_id):
    """سطر القيد الذي دخلت إليه بضاعة الدفعة — وحسابه.

    الوجهة لا تُحفظ في عمودٍ مستقل: **القيد هو المستند**، فسطره
    المدين يقول إلى أي مخزنٍ دخلت البضاعة. وقراءته من القيد تجعل
    الدفعات القديمة (وكلها على الذهب المشغول) تُقرأ كالجديدة بلا
    ترقيةٍ ولا تخمين.
    """
    # سطر الإيطالي (5.2.0) ليس الوجهة: حصةٌ ثابتة لحسابها لا يختارها أحد
    from models.accounts import ITALIAN_GOLD
    from models import stock_home
    if stock_home.bulk_general(conn):
        # 5.12.110 «عام»: حصة الرقمين على الذهب المشغول — والوجهة سطرٌ
        # على غيره إن وُجد، وإلا فهي الذهب المشغول نفسه
        ita = stock_home.italian_account(conn) or -1
        return conn.execute(
            "SELECT l.id, l.account_id, l.gold_debit, a.code, a.name"
            " FROM journal_lines l JOIN accounts a ON a.id=l.account_id"
            " WHERE l.entry_id=? AND COALESCE(l.gold_debit,0) > 0"
            " AND a.code<>? ORDER BY (l.account_id=?), l.id LIMIT 1",
            (entry_id, ITALIAN_GOLD, ita)).fetchone()
    return conn.execute(
        "SELECT l.id, l.account_id, l.gold_debit, a.code, a.name"
        " FROM journal_lines l JOIN accounts a ON a.id=l.account_id"
        " WHERE l.entry_id=? AND COALESCE(l.gold_debit,0) > 0"
        " AND a.code<>? ORDER BY l.id LIMIT 1",
        (entry_id, ITALIAN_GOLD)).fetchone()


def batch_dest_karat(conn, entry_id):
    """عيار الكسر الذي دخلته الدفعة — من حركة الصندوق نفسها."""
    r = conn.execute(
        "SELECT karat FROM scrap_moves WHERE ref_table='work_orders'"
        " AND ref_id=? AND is_deleted=0 LIMIT 1", (entry_id,)).fetchone()
    return int(r["karat"]) if r else 0


def batch_reference(conn, entry_id):
    """مرجع الدفعة كما كتبه المستخدم مع قيدها — أو فراغ.

    5.12.144: الدفعة بلا مرجع يحمل قيدها رقماً آلياً (PRD-00001): كان
    يُفتح في خانة المرجع عند التعديل، فيُحفظ في البيان «مرجع: PRD-00001»."""
    from models.supply_docs import _AUTO_DOC
    r = conn.execute("SELECT doc_no FROM journal_entries WHERE id=?",
                     (entry_id,)).fetchone()
    ref = (r["doc_no"] or "").strip() if r else ""
    return "" if _AUTO_DOC.fullmatch(ref) else ref


def _batch_doc_no(conn, entry_id, ref):
    """رقم قيد الدفعة: مرجعها — وبلا مرجع رقمُه الآلي (لا يبقى بلا رقم)."""
    from models.numbering import next_no
    from models.supply_docs import _AUTO_DOC
    if ref and not _AUTO_DOC.fullmatch(ref):
        return ref
    r = conn.execute("SELECT doc_no FROM journal_entries WHERE id=?",
                     (entry_id,)).fetchone()
    now = (r["doc_no"] or "").strip() if r else ""
    return now if _AUTO_DOC.fullmatch(now) else next_no(conn, "PRD")


# 5.12.89: موديل سطر الدفعة موديلُ طقمه **الآن** (بعد إعادة تسميته أو ربطه
# في الدليل) — وإلا رجعت الدفعة كلها إلى الاسم القديم عند تعديل طقمٍ منها.
# والرقم التجميعي بسطره.
LINE_MODEL = ("CASE WHEN COALESCE(w.is_bulk,0)=1 THEN l.model_no"
              " ELSE w.model_no END")


def _batch_rows(conn, entry_id):
    """سطور الدفعة كما يقبلها `update_supply_batch` — لتعديل طقمٍ واحد
    منها أو حذفه دون المساس بإخوته في الدفعة نفسها (4.75)."""
    lines = conn.execute(
        "SELECT l.*, w.work_order_no wno, "
        + LINE_MODEL + " mnow FROM wo_batch_lines l"
        " JOIN work_orders w ON w.id=l.work_order_id AND w.is_deleted=0"
        " WHERE l.entry_id=? ORDER BY l.seq, l.id", (entry_id,)).fetchall()
    if lines:
        keys = lines[0].keys()
        return [{"wo_no": l["wno"], "gold": l["gold"],
                 "small_stones": l["small_stones"],
                 "big_stones": l["big_stones"],
                 "discount_rate": l["discount_rate"],
                 "wage_per_gram": l["wage_per_gram"],
                 "notes": l["notes"] or "", "model_no": l["mnow"],
                 "karat": l["karat"] if "karat" in keys else 0}
                for l in lines]
    return [{"wo_no": w["work_order_no"], "gold": w["gold_weight"],
             "small_stones": w["small_stones"],
             "big_stones": w["big_stones"],
             "discount_rate": w["discount_rate"],
             "wage_per_gram": w["wage_per_gram"], "notes": w["notes"] or "",
             "model_no": w["model_no"], "karat": 0}
            for w in conn.execute(
                "SELECT * FROM work_orders WHERE entry_id=? AND is_deleted=0"
                " ORDER BY id", (entry_id,))]


def edit_supply_item(conn, wo_id, gold, small_stones, big_stones, username,
                     wage_per_gram=None, notes=None, model_no=None):
    """يعدّل توريد طقمٍ واحد **في مكانه** داخل دفعته (4.75).

    كان التعديل يعكس قيد الدفعة كلها ويُعيد إنشاء الطقم برقمٍ داخلي
    جديد: فيُحذف إخوته في الدفعة معه، وتنقطع فواتيره القديمة عنه فتبقى
    «حركته» معلّقةً بلا أصل. الآن يُعدَّل سطره وحده والقيد بالفرق —
    والمباع كذلك: فاتورة بيعه لا تُمسّ (`update_supply_batch`).
    `model_no`: رقم موديلٍ جديد (None = يبقى كما هو).
    """
    # 5.9: رمز المدير — التعديل والحذف في البرنامج مقفلان به
    from services import desk_guard
    desk_guard.require(conn, "تعديل التوريد")
    wo = conn.execute("SELECT * FROM work_orders WHERE id=? AND is_deleted=0",
                      (wo_id,)).fetchone()
    if not wo:
        raise ValueError("الطقم غير موجود")
    if wo["is_bulk"]:
        # 5.12.63: الرقم التجميعي رصيدٌ من دفعاتٍ كثيرة — تعديله «كطقمٍ واحد»
        # كان يكتب الوزن نفسه على كل سطوره في الدفعة
        raise ValueError(
            f"الرقم {wo['work_order_no']} رصيدٌ تجميعي من دفعاتٍ كثيرة — "
            "يُعدَّل سطره من دفعة التوريد نفسها (افتح الدفعة ← تعديل).")
    if not wo["entry_id"]:
        raise ValueError("لا قيد توريد لهذا الطقم — عدّله بتسوية الوزن")
    rows = _batch_rows(conn, wo["entry_id"])
    for r in rows:
        if r["wo_no"] == wo["work_order_no"]:
            r.update({"gold": gold, "small_stones": small_stones,
                      "big_stones": big_stones})
            if wage_per_gram is not None:
                r["wage_per_gram"] = wage_per_gram
            if notes:
                r["notes"] = notes
            if model_no is not None:
                r["model_no"] = str(model_no).strip() or None
    d = conn.execute("SELECT entry_date FROM journal_entries WHERE id=?",
                     (wo["entry_id"],)).fetchone()
    update_supply_batch(conn, wo["entry_id"], rows,
                        d["entry_date"] if d else None, username)
    new = conn.execute("SELECT registered_weight FROM work_orders"
                       " WHERE id=?", (wo_id,)).fetchone()
    return {"wo_no": wo["work_order_no"],
            "old_reg": round(wo["registered_weight"] or 0, 2),
            "new_reg": round(new["registered_weight"] or 0, 2),
            "new_id": wo_id}


def delete_supply_item(conn, wo_id, username, notes=""):
    """يحذف توريد طقمٍ واحد **كأنه لم يدخل** (4.75).

    · له بيعٌ أو مرتجع ← يُرفض بأرقام فواتيره: تُحذف هي أولاً.
    · وحده في دفعته ← يُحذف قيد التوريد كله.
    · معه أطقم أخرى ← يُخرج سطره وحده من الدفعة ويُعدَّل قيدها بالفرق،
      فلا يُحذف إخوته معه (كان حذف القيد المشترك يحذفهم جميعاً).
    """
    # 5.9: رمز المدير — التعديل والحذف في البرنامج مقفلان به
    from services import desk_guard
    desk_guard.require(conn, "حذف التوريد")
    from models import wo_moves
    from services.audit import log_action, reverse_entry
    wo = conn.execute("SELECT * FROM work_orders WHERE id=? AND is_deleted=0",
                      (wo_id,)).fetchone()
    if not wo:
        raise ValueError("الطقم غير موجود أو محذوف مسبقاً")
    if wo["is_bulk"]:
        # 5.12.63: حذف «توريد» الرقم التجميعي كان يحذف بطاقته كلها برصيد
        # كل دفعاتها — يُحذف سطره من دفعته وحدها
        raise ValueError(
            f"الرقم {wo['work_order_no']} رصيدٌ تجميعي من دفعاتٍ كثيرة — "
            "لا يُحذف كطقم؛ احذف سطره من دفعة التوريد نفسها (تعديل الدفعة).")
    if wo["status"] != "in_stock":
        raise ValueError("الطقم مباع — أعد فاتورته أولاً")
    wo_moves.assert_deletable(conn, [wo_id])
    wo_moves.assert_no_adjust(conn, [wo_id])
    others = kept = 0
    if wo["entry_id"]:
        others = conn.execute(
            "SELECT COUNT(*) FROM work_orders WHERE entry_id=?"
            " AND is_deleted=0 AND id<>?",
            (wo["entry_id"], wo_id)).fetchone()[0]
        # 5.12.89: أخٌ حُذف من الخزنة بتسوية (أو من القوائم وهو مباع) سطرُه
        # باقٍ في الدفعة بوزنه، وخروجه بقيدٍ آخر — فعكسُ قيد الدفعة كله كان
        # يُخرج وزنه مرتين، فتردّه حماية الحسابات ولا يُحذف الطقم أبداً
        kept = conn.execute(
            "SELECT COUNT(*) FROM wo_batch_lines WHERE entry_id=?"
            " AND work_order_id<>?", (wo["entry_id"], wo_id)).fetchone()[0]
    if wo["entry_id"] and (others or kept):
        rows = [r for r in _batch_rows(conn, wo["entry_id"])
                if r["wo_no"] != wo["work_order_no"]]
        d = conn.execute("SELECT entry_date FROM journal_entries WHERE id=?",
                         (wo["entry_id"],)).fetchone()
        update_supply_batch(conn, wo["entry_id"], rows,
                            d["entry_date"] if d else None, username)
    elif wo["entry_id"]:
        reverse_entry(conn, wo["entry_id"], username)
    conn.execute("UPDATE work_orders SET is_deleted=1 WHERE id=?", (wo_id,))
    log_action(conn, username, "soft_delete", "work_orders", wo_id,
               f"حذف توريد {wo['work_order_no']}"
               + (f" | {notes}" if notes else ""))
    return {"wo_no": wo["work_order_no"], "batch_kept": others}


def work_order_delete_info(conn, wo_id):
    """ما يُعرض قبل حذف الباركود — أو لماذا لا يُحذف (`blocked`).

    الطقم ووزنه وموديله وحالته (في الخزنة أو مباع) وعدد فواتيره، ودفعة
    توريده وتاريخها. والحذف لا يمسّ رصيداً (`delete_work_order`)."""
    from models import wo_moves
    wo = conn.execute("SELECT * FROM work_orders WHERE id=? AND is_deleted=0",
                      (wo_id,)).fetchone()
    if not wo:
        raise ValueError("الباركود غير موجود أو محذوف مسبقاً")
    no = wo["work_order_no"]
    keys = wo.keys()
    bulk = bool(wo["is_bulk"]) or is_bulk_no(no)
    blocked = None
    if "is_service" in keys and wo["is_service"]:
        blocked = (f"{no} سجلٌّ خدمي لأسطر «أجر فقط» في الفواتير، لا طقم —"
                   " لا يُحذف.")
    invs = conn.execute(
        "SELECT DISTINCT i.invoice_no FROM invoice_items it"
        " JOIN invoices i ON i.id=it.invoice_id AND i.is_deleted=0"
        " WHERE it.work_order_id=? ORDER BY i.invoice_date, i.id",
        (wo_id,)).fetchall()
    entry = conn.execute(
        "SELECT entry_date FROM journal_entries WHERE id=? AND is_deleted=0",
        (wo["entry_id"],)).fetchone() if wo["entry_id"] else None
    model = (wo["model_no"] or "").strip()
    left = conn.execute(
        "SELECT COUNT(*) FROM work_orders WHERE is_deleted=0 AND id<>?"
        " AND TRIM(COALESCE(model_no,''))=?", (wo_id, model)).fetchone()[0] \
        if model else 0
    if bulk:
        weight = float(wo["registered_weight"] or 0)
    else:
        weight = wo_moves.state(conn, wo)["rem"] \
            if wo["status"] == "in_stock" else float(
                wo["registered_weight"] or 0)
    # حارس المخزون (5.3.2): حذفٌ «بلا أثر على الأرصدة» لطقمٍ في الخزنة
    # (أو رقمٍ تجميعي له رصيد) يترك وزنه في الحساب بلا شيءٍ يقابله —
    # عجزٌ مصنوع. يُرفض، ويُدلّ على الطريق الصحيح
    if not blocked and abs(weight) > 0.001 and (bulk or wo["status"] == "in_stock"):
        from models import stock_guard
        if not stock_guard._bypassed() and stock_guard.mode() == "on":
            blocked = (
                f"{no} رصيده {_nf.f2(weight)} جم — حذفه من القوائم يترك وزنه"
                " في حساب " + ("ايطالي / نواعم" if bulk else "الذهب المشغول")
                + " بلا شيءٍ يقابله فيظهر عجز.\n"
                + ("صفّر رصيده بمستندٍ صحيح (بيع أو تعديل توريده) ثم احذفه."
                   if bulk else
                   "لإخراجه من الحساب: احذف سطره من دفعة توريده في شاشة"
                   " الوارد (يُخرج وزنه)، أو بِعه بفاتورة."))
    return {"id": wo_id, "wo_no": no, "model": model, "bulk": bulk,
            "weight": round(weight, 3),
            "sold": wo["status"] != "in_stock" and not bulk,
            "invoices": [r[0] for r in invs],
            "date": entry["entry_date"] if entry else "",
            "model_left": left, "blocked": blocked}


def delete_work_order(conn, wo_id, username, reason=""):
    """يحذف باركود — **حذفاً فقط، بلا أي أثر على الأرصدة** (5.1.8).

    طلب صاحب النظام: أي طقمٍ أو رقمٍ تجميعي أو باركود يُحذف فيختفي من
    دليل الموديلات ولوحة التحكم وقوائم البيع، ولا تتأثر خزينة التصنيع ولا
    الذهب المشغول: قيد توريده يبقى بوزنه وتاريخه، وفواتير بيعه ومرتجعه
    تبقى كما هي وتُفتح وتُطبع وتُعدَّل. فرقه عن حذف التوريد
    (`delete_supply_item`) أن ذاك يُخرج وزنه من الحسابات وهذا لا يمسّها.

    والرقم التجميعي إن حُذف بدأ التوريد التالي برقمه رصيداً جديداً.
    ورقم الطقم المحذوف يعود متاحاً لطقمٍ جديد."""
    # 5.9: رمز المدير — التعديل والحذف في البرنامج مقفلان به
    from services import desk_guard
    desk_guard.require(conn, "حذف الباركود")
    from services.audit import log_action
    info = work_order_delete_info(conn, wo_id)
    if info["blocked"]:
        raise ValueError(info["blocked"])
    conn.execute("UPDATE work_orders SET is_deleted=1 WHERE id=?", (wo_id,))
    log_action(conn, username, "soft_delete", "work_orders", wo_id,
               f"حذف الباركود {info['wo_no']} من القوائم — بلا أثر على"
               " الأرصدة"
               + (f" · الموديل {info['model']}" if info["model"] else "")
               + f" · {_nf.f2(info['weight'], sep=False)} جم"
               + (f" | {reason}" if reason else ""))
    return info


def _reweigh(conn, wo, d, entry_id, username):
    """فرق وزن توريد طقمٍ مفرد `d` — من يوم التعديل لا من أوله.

    بلا حركة: لا شيء هنا، فوزن بطاقته الجديد هو وزنه من أوله. وله حركة
    (بيعٌ أو مرتجع): يُسجَّل الفرق حلقةً في سلسلته بتاريخ اليوم — أو
    بتاريخ آخر فواتيره إن كان بعد اليوم — فلا تتغيّر حركاته السابقة: ما في
    الخزنة منه يزيد أو ينقص بالفرق، والمباع كله يبقى كما هو.
    """
    import datetime as _dt
    from models import wo_moves as _wm
    inv = _wm.invoice_moves(_wm.moves_of(conn, wo["id"]))
    if not inv:
        _wm.flatten_edits(conn, wo["id"])
        return
    st = _wm.state(conn, wo)
    if st["rem"] > _wm.EPS and st["rem"] + d < -0.001:
        raise ValueError(
            f"الطقم {wo['work_order_no']}: الباقي منه في الخزنة "
            f"{_nf.f2(st['rem'])} جم فقط، والتعديل ينقصه "
            f"{_nf.f2(-d)} جم — ما خرج منه بفواتيره لا يُنقص من هنا.\n"
            "صحّح فاتورة بيعه أولاً، أو اجعل النقص في حدود الباقي.")
    day = max([_dt.date.today().isoformat()]
              + [str(m["date"] or "")[:10] for m in inv])
    _wm.ensure_edits(conn)
    conn.execute(
        "INSERT INTO wo_weight_edits(work_order_id,entry_id,edit_date,delta,"
        "old_weight,new_weight,created_by,inside,after_id)"
        " VALUES(?,?,?,?,?,?,?,?,?)",
        (wo["id"], entry_id, day, d,
         float(wo["registered_weight"] or 0),
         round(float(wo["registered_weight"] or 0) + d, 3), username,
         1 if st["rem"] > _wm.EPS else 0, _wm.last_invoice_id(conn)))
    if st["rem"] <= _wm.EPS:
        # خرج كله (5.3.2): الفرق ليس في الخزنة — قيد الدفعة زاد الذهب
        # المشغول (أو أنقصه) بوزنٍ لا طقم له فيها. يُنقل إلى «تسويات
        # الأوزان» (1250) ظاهراً باسم الطقم، فيبقى الحساب = ما في الخزنة
        # ويُرى الفرق ويُعالَج (يُحمَّل على الجهة أو يُسوّى)
        _wm.post_outside(conn, wo, d, day, username)


def _follow_models(conn, renamed):
    """صورة الموديل تتبع اسمه الجديد حين لم يبقَ للقديم طقم — تصحيح رقم
    موديلٍ كُتب خطأً لا يُفقد صورته في الدليل."""
    from models import models_catalog as _mc
    keys = {_mc.canon_model(r[0]) for r in conn.execute(
        "SELECT DISTINCT model_no FROM work_orders WHERE is_deleted=0"
        " AND TRIM(COALESCE(model_no,''))<>''")} if renamed else set()
    for old, new in dict.fromkeys(renamed):
        if not old or not new or old == new:
            continue
        if _mc.canon_model(old) not in keys:
            _mc._move_images(old, new)


def update_supply_batch(conn, entry_id, rows, entry_date, username,
                        dest_account_id=None, scrap_karat=None,
                        reference=None):
    """يحدّث دفعة توريد مُرحَّلة — **تفاضلياً** لا بإعادة إنشائها.

    **لماذا التفاضلي**: إعادة الإنشاء تتطلّب حذف الأطقم القديمة، وهذا
    مستحيل لما بيع منها — فتفشل العملية كلها لأن طقماً واحداً خرج.

    المنطق الصحيح محاسبياً:

      • طقم **تغيّر وزنه** — بالمخزن أو مباعاً: سطره في الدفعة يُعدَّل،
        والفرق يُرحَّل على الذهب المشغول في قيد الدفعة نفسه بتاريخها.
        وحركاته السابقة (فواتير بيعه ومرتجعه) لا تُمسّ: ما في الخزنة منه
        يزيد أو ينقص بالفرق من يوم التعديل، والمباع كله يبقى كما هو
        (`_reweigh` و`wo_moves.ADJ`)
      • **رقم الموديل** يُعدَّل في البطاقة والسطر معاً — فيتحدّث دليل
        الموديلات وتقرير الوارد، وتتبعه صورته إن لم يبقَ للقديم طقم
      • طقم **جديد**: يُنشأ ويُضاف كاملاً للذهب المشغول
      • طقم **حُذف من الدفعة** وما زال بالمخزن: يُحذف ويُخصم

    والقيد يُعدَّل بالفرق الصافي فقط — فلا يتضخّم دفتر الأستاذ بقيود
    عكسية لعملية لم تتغيّر إلا جزئياً.
    """
    # 5.9: رمز المدير — التعديل والحذف في البرنامج مقفلان به
    from services import desk_guard
    desk_guard.require(conn, "تعديل التوريد")
    entry = conn.execute(
        "SELECT * FROM journal_entries WHERE id=? AND is_deleted=0",
        (entry_id,)).fetchone()
    if not entry:
        raise ValueError("القيد غير موجود أو محذوف")
    # قيمة الدفعة **قبل** أن يُعدَّل قيدها
    from models import doc_edits as _de
    _before = _de.totals(conn, entry_id)
    # وصورة قالبه قبل التعديل: ما يُعدَّل في مكانه لا يُستعاد بعده
    _before_html = _de.capture(conn, "work_orders", entry_id, entry_id)

    # ══ الحالة الحالية: أطقم الدفعة كما هي الآن ══
    # الدفعات المُنشأة قبل وجود جدول السطور لا سطور لها؛ ولو اعتمدنا
    # عليه وحده لبدت كل أطقمها «جديدة» فيُرفض التعديل بحجّة تكرار
    # أرقام الباركود. لذلك نبني السطور من الأطقم نفسها عند غيابها —
    # فتُعدَّل الدفعات القديمة كالجديدة تماماً.
    old_lines = conn.execute(
        "SELECT * FROM wo_batch_lines WHERE entry_id=? ORDER BY seq, id",
        (entry_id,)).fetchall()
    if not old_lines:
        legacy = conn.execute(
            "SELECT * FROM work_orders WHERE entry_id=? AND is_deleted=0"
            " ORDER BY id", (entry_id,)).fetchall()
        for i, w in enumerate(legacy):
            conn.execute(
                "INSERT INTO wo_batch_lines(entry_id,work_order_id,"
                "model_no,wo_no,gold,small_stones,big_stones,"
                "discount_rate,registered_weight,wage_per_gram,notes,seq)"
                " VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                (entry_id, w["id"],
                 (w["model_no"] if "model_no" in w.keys() else None),
                 w["work_order_no"], w["gold_weight"] or 0,
                 w["small_stones"] or 0, w["big_stones"] or 0,
                 w["discount_rate"] or 0, w["registered_weight"] or 0,
                 w["wage_per_gram"] or 0, w["notes"] or "", i))
        old_lines = conn.execute(
            "SELECT * FROM wo_batch_lines WHERE entry_id=?"
            " ORDER BY seq, id", (entry_id,)).fetchall()

    by_no = {}
    gone = set()         # أطقمٌ حُذفت من القوائم (5.1.8): سطورها باقيةٌ كما هي
    # 5.12.63: الرقم التجميعي (00010 · 0010) **رصيدٌ وزني** يتكرّر في الدفعة
    # الواحدة سطوراً كثيرة. كان يُفهرس بالرقم كالطقم المفرد فيبقى آخر
    # سطرٍ منه وحده: سطرٌ جديدٌ منه في التعديل يحلّ محلّ القديم بدل أن
    # يُضاف إليه (100 ثم +40 = 40 لا 140)، وحفظُ دفعةٍ فيها سطران منه بلا
    # تغيير يُنقصها (30 + 70 ← 30 + 30) — فيضيع الوزن من حساب «ايطالي /
    # نواعم» ومن بطاقته ومن قيد الدفعة. الآن يُقارن **مجموع** سطوره قبل
    # التعديل وبعده، والفرق وحده يدخل البطاقة والقيد، وسطوره تُكتب كما
    # أُدخلت تماماً.
    bulk_old = {}        # رقم تجميعي ← سطوره في هذه الدفعة
    for ln in old_lines:
        wo = conn.execute(
            "SELECT * FROM work_orders WHERE id=? AND is_deleted=0",
            (ln["work_order_id"],)).fetchone()
        if wo and wo["is_bulk"]:
            bulk_old.setdefault(wo["work_order_no"], []).append(ln)
        elif wo:
            if wo["work_order_no"] in by_no:
                raise ValueError(
                    f"الباركود {wo['work_order_no']} مسجّلٌ مرتين في "
                    "هذه الدفعة — الدفعة تحتاج مراجعة قبل تعديلها "
                    "(شاشة «سلامة البيانات»).")
            by_no[wo["work_order_no"]] = {"line": ln, "wo": wo}
        else:
            gone.add(str(ln["wo_no"] or "").strip())
    bulk_new = {}        # رقم تجميعي ← [(الترتيب، السطر بأوزانه)]
    _single = set()

    delta = 0.0          # صافي التغيّر في الوزن المقيد
    added, updated, removed, kept_sold = [], [], [], []
    sold_edited = []     # مباعٌ عُدّل توريده: الدفعة تتغيّر وحركته لا
    renamed = []         # (الموديل القديم، الجديد) — لدليل الموديلات
    seen = set()

    for i, r in enumerate(rows):
        no = str(r.get("wo_no") or "").strip()
        if no not in by_no and no not in gone and no not in bulk_old:
            no = clean_no(no)            # رقمٌ يُضاف الآن (5.12.91)
        if not no:
            continue
        seen.add(no)
        gold = float(r.get("gold") or 0)
        small = float(r.get("small_stones") or 0)
        big = float(r.get("big_stones") or 0)
        rate = float(r.get("discount_rate") or 0)
        _wg = r.get("wage_per_gram")
        wage = float(config.DEFAULT_WAGE_PER_GRAM
                     if _wg is None or _wg == "" else _wg)
        if gold < 0 or small < 0 or big < 0:
            raise ValueError(f"الأوزان لا تقبل السالب للطقم {no}")
        if gold + small + big <= 0:
            raise ValueError(f"أدخل وزناً صحيحاً للطقم {no}")
        if not 0 <= rate <= 1:
            raise ValueError(f"نسبة الخصم غير منطقية للطقم {no}")
        if wage < 0:
            raise ValueError(f"أجر الجرام لا يكون سالباً — الطقم {no}")
        reg = gold_math.registered_weight(gold, small, big, rate)
        standing = gold_math.standing_gold(gold, small, big)
        after = gold_math.stones_after_discount(big, rate)
        if is_bulk_no(no):
            # يُجمع ويُعالَج بعد الحلقة: رصيدٌ وزني لا قطعة (5.12.63)
            bulk_new.setdefault(no, []).append((i, {
                "gold": gold, "small": small, "big": big, "rate": rate,
                "reg": reg, "wage": wage, "notes": r.get("notes", "") or "",
                "karat": int(r.get("karat") or 0)}))
            continue
        # الطقم المفرد مرةٌ واحدة في الدفعة — تكراره كان يُعدِّل سطراً
        # واحداً مرتين فيضيع أحدهما (5.12.63)
        if no in _single:
            raise ValueError(f"الباركود {no} مكرر داخل نفس الدفعة")
        _single.add(no)
        cur = by_no.get(no)
        if cur is None and no in gone:
            # طقمٌ حُذف من القوائم وسطره في هذه الدفعة: لا يُعاد إنشاؤه ولا
            # يُرحَّل وزنه مرةً ثانية — الحذف لا يمسّ القيد
            continue
        _m = str(r.get("model_no") or "").strip() or None
        if (cur is not None and _m == ITALIAN_MODEL and not is_bulk_no(no)
                and (cur["line"]["model_no"] or "").strip() == ITALIAN_MODEL):
            model_no = _m             # كما كان قبل القاعدة — لا يُرفض حفظه
        else:
            model_no = model_for(no, _m)
            if model_no is None and cur is None and conn.execute(
                    "SELECT 1 FROM journal_lines jl JOIN accounts a ON"
                    " a.id=jl.account_id WHERE jl.entry_id=? AND"
                    " a.code='3900' LIMIT 1", (entry_id,)).fetchone():
                # رقمٌ أُضيف إلى رصيدٍ افتتاحي: موديله المحفوظ (5.12.89)
                model_no = saved_model(conn, no)

        if cur is None:
            # ── طقم جديد يُضاف للدفعة ──
            if is_bulk_no(no):
                wid = adjust_bulk_wo(conn, reg, username, wo_no=no)["id"]
            else:
                assert_not_legacy(no)
                if conn.execute(
                        "SELECT 1 FROM work_orders WHERE work_order_no=?"
                        " AND is_deleted=0", (no,)).fetchone():
                    raise ValueError(
                        f"الباركود {no} مستخدم في عملية أخرى")
                cur2 = conn.execute(
                    "INSERT INTO work_orders(model_no,work_order_no,"
                    "gross_weight,stones_weight,gold_weight,small_stones,"
                    "big_stones,item_type,stones_after_discount,"
                    "standing_gold,discount_rate,registered_weight,"
                    "wage_per_gram,notes,entry_id,created_by)"
                    " VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (model_no, no, standing, round(small + big, 3), gold,
                     small, big, classify_item(no, gold, small, big),
                     after, standing, rate, reg, wage,
                     r.get("notes", ""), entry_id, username))
                wid = cur2.lastrowid
            conn.execute(
                "INSERT INTO wo_batch_lines(entry_id,work_order_id,"
                "model_no,wo_no,gold,small_stones,big_stones,"
                "discount_rate,registered_weight,wage_per_gram,notes,"
                "karat,seq)"
                " VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (entry_id, wid, model_no, no, gold, small, big, rate,
                 reg, wage, r.get("notes", ""), int(r.get("karat") or 0),
                 i))
            delta += reg
            added.append(no)
            continue

        wo, ln = cur["wo"], cur["line"]
        old_reg = float(ln["registered_weight"] or 0)
        d = round(reg - old_reg, 3)
        notes = r.get("notes", "") or ""
        karat = int(r.get("karat") or 0)
        _lk = ln.keys()
        same = (abs(d) < 0.001
                and (wo["model_no"] or "") == (model_no or "")
                and (ln["model_no"] or "") == (model_no or "")
                and all(abs(float(ln[k] or 0) - v) < 0.0005 for k, v in (
                    ("gold", gold), ("small_stones", small),
                    ("big_stones", big), ("discount_rate", rate),
                    ("wage_per_gram", wage)))
                and (ln["notes"] or "") == notes
                and (int(ln["karat"] or 0) if "karat" in _lk else 0) == karat)
        if same:
            if wo["status"] == "sold":
                kept_sold.append(no)
            continue

        # ══ يُعدَّل الطقم — بالخزنة كان أو مباعاً (4.x) ══
        # الدفعة تعتمد وزنه الجديد بتاريخها، والفرق يدخل الذهب المشغول.
        # وحركاته السابقة (فواتير بيعه ومرتجعه) لا تُمسّ: إن كان له حركة
        # سُجّل التعديل حلقةً في سلسلته يوم التعديل (`wo_moves.ADJ`)، فما
        # في الخزنة منه يزيد أو ينقص بالفرق، والمباع كله يبقى كما هو.
        if wo["is_bulk"]:
            if abs(d) >= 0.001:
                adjust_bulk_wo(conn, d, username, wo_id=wo["id"])
        else:
            if abs(d) >= 0.001 and float(wo["registered_weight"] or 0) \
                    + d < 0.0005:
                # 5.12.115: طقمٌ أنقصته تسوية وزنٍ ثم عُدّل توريده بأقلّ من
                # ذلك — كانت بطاقته تصير بوزنٍ سالب
                raise ValueError(
                    f"الطقم {no}: وزنه الآن"
                    f" {_nf.f2(wo['registered_weight'] or 0)} جم بعد تسوية"
                    f" وزنٍ سابقة عليه، وهذا التعديل ينقصه {_nf.f2(-d)} جم."
                    "\nاحذف التسوية أولاً ثم عدّل وزن التوريد.")
            if abs(d) >= 0.001:
                _reweigh(conn, wo, d, entry_id, username)
            # البطاقة بالفرق لا بوزن السطر: تسويةُ وزنٍ سابقة عليها (قيدها
            # قائم) تبقى كما هي
            c_gold = round(float(wo["gold_weight"] or 0) + gold
                           - float(ln["gold"] or 0), 3)
            c_small = round(float(wo["small_stones"] or 0) + small
                            - float(ln["small_stones"] or 0), 3)
            c_big = round(float(wo["big_stones"] or 0) + big
                          - float(ln["big_stones"] or 0), 3)
            c_reg = round(float(wo["registered_weight"] or 0) + d, 3)
            c_stand = gold_math.standing_gold(c_gold, c_small, c_big)
            conn.execute(
                "UPDATE work_orders SET model_no=?, gold_weight=?,"
                " small_stones=?, big_stones=?, stones_after_discount=?,"
                " standing_gold=?, gross_weight=?, stones_weight=?,"
                " discount_rate=?, registered_weight=?, wage_per_gram=?,"
                " item_type=?, notes=? WHERE id=?",
                (model_no, c_gold, c_small, c_big,
                 gold_math.stones_after_discount(c_big, rate), c_stand,
                 c_stand, round(c_small + c_big, 3), rate, c_reg, wage,
                 classify_item(no, c_gold, c_small, c_big),
                 notes, wo["id"]))
            if (wo["model_no"] or "").strip() != (model_no or ""):
                renamed.append(((wo["model_no"] or "").strip(),
                                model_no or ""))
        conn.execute(
            "UPDATE wo_batch_lines SET model_no=?, gold=?, small_stones=?,"
            " big_stones=?, discount_rate=?, registered_weight=?,"
            " wage_per_gram=?, notes=?, karat=?, seq=? WHERE id=?",
            (model_no, gold, small, big, rate, reg, wage,
             notes, karat, i, ln["id"]))
        delta += d
        updated.append(no)
        if wo["status"] == "sold":
            sold_edited.append(no)

    # ── الرقمان التجميعيان: مجموع السطور قبل وبعد، والفرق وحده ──
    for no in sorted(set(bulk_old) | set(bulk_new)):
        olds = bulk_old.get(no, [])
        news = bulk_new.get(no, [])
        old_t = round(sum(float(ln["registered_weight"] or 0)
                          for ln in olds), 3)
        new_t = round(sum(x["reg"] for _i, x in news), 3)
        d = round(new_t - old_t, 3)
        if olds:
            wid = int(olds[0]["work_order_id"])
            if abs(d) >= 0.001:
                adjust_bulk_wo(conn, d, username, wo_id=wid)
        else:
            wid = adjust_bulk_wo(conn, d, username, wo_no=no)["id"]
        _old_sig = sorted((round(float(ln["gold"] or 0), 3),
                           round(float(ln["small_stones"] or 0), 3),
                           round(float(ln["big_stones"] or 0), 3),
                           round(float(ln["registered_weight"] or 0), 3))
                          for ln in olds)
        _new_sig = sorted((round(x["gold"], 3), round(x["small"], 3),
                           round(x["big"], 3), round(x["reg"], 3))
                          for _i, x in news)
        conn.execute("DELETE FROM wo_batch_lines WHERE entry_id=? AND"
                     " work_order_id=?", (entry_id, wid))
        for i, x in news:
            conn.execute(
                "INSERT INTO wo_batch_lines(entry_id,work_order_id,"
                "model_no,wo_no,gold,small_stones,big_stones,"
                "discount_rate,registered_weight,wage_per_gram,notes,"
                "karat,seq) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (entry_id, wid, ITALIAN_MODEL, no, x["gold"], x["small"],
                 x["big"], x["rate"], x["reg"], x["wage"], x["notes"],
                 x["karat"], i))
        delta += d
        if not olds:
            added.append(no)
        elif not news:
            removed.append(no)
        elif _old_sig != _new_sig:
            updated.append(no)

    # ── أطقم حُذفت من الدفعة ──
    for no, cur in by_no.items():
        if no in seen:
            continue
        wo, ln = cur["wo"], cur["line"]
        from models import wo_moves as _wm
        if wo["status"] == "sold" or _wm.with_moves(conn, [wo["id"]]):
            # المباع — أو ما بِيع ثم رُدّ — لا يُحذف: فواتيره قائمة عليه
            kept_sold.append(no)
            continue
        old_reg = float(ln["registered_weight"] or 0)
        if not wo["is_bulk"]:
            _wm.assert_no_adjust(conn, [wo["id"]])
        if wo["is_bulk"]:
            adjust_bulk_wo(conn, -old_reg, username, wo_id=wo["id"])
        else:
            conn.execute("UPDATE work_orders SET is_deleted=1 WHERE id=?",
                         (wo["id"],))
        conn.execute("DELETE FROM wo_batch_lines WHERE id=?", (ln["id"],))
        delta -= old_reg
        removed.append(no)

    sync_diamonds(conn, entry_id, rows)

    # ══ نقل حساب الوجهة ══
    # البضاعة دخلت المخزن الخطأ: لا يُصحَّح بقيدٍ ثانٍ (فتُقرأ
    # عمليتان لعمليةٍ واحدة) بل **بنقل السطر نفسه** إلى حسابه
    # الصحيح. المبلغ لا يتغيّر فالقيد يبقى متوازناً بالضرورة.
    dest_line = batch_dest_line(conn, entry_id)
    _old_dest = dest_line["account_id"] if dest_line else None
    dest_id = resolve_dest(conn, dest_account_id) if dest_account_id \
        else _old_dest
    moved_dest = None
    if dest_line and dest_id and int(dest_id) != int(_old_dest):
        from models.accounts import account_name
        conn.execute("UPDATE journal_lines SET account_id=? WHERE id=?",
                     (dest_id, dest_line["id"]))
        moved_dest = (account_name(conn, _old_dest),
                      account_name(conn, dest_id))
    # أطقم الدفعة بيتها حساب وجهتها — المُضاف في هذا التعديل، وكلُّها
    # إن انتقلت الوجهة (إلا طقماً صار له بيتٌ آخر بمرتجعٍ لاحق)
    _d = dest_id or _old_dest
    if _d:
        conn.execute(
            "UPDATE work_orders SET stock_account_id=? WHERE is_bulk=0"
            " AND id IN (SELECT work_order_id FROM wo_batch_lines"
            "  WHERE entry_id=?)"
            " AND (stock_account_id IS NULL OR stock_account_id=?)",
            (_d, entry_id, _old_dest or _d))
    if moved_dest:
        # ما بِيع أو رُجّع من أطقمها خرج من الوجهة الخطأ (أو عاد إليها):
        # تُصحَّح أسطر تلك الفواتير إلى الوجهة الصحيحة، فلا يبقى في
        # الحساب القديم رصيدٌ لم يدخله أصلاً.
        from models.invoices import _rebuild_invoice_entry
        invs = [r["invoice_id"] for r in conn.execute(
            "SELECT DISTINCT it.invoice_id FROM invoice_items it"
            " JOIN invoices i ON i.id=it.invoice_id AND i.is_deleted=0"
            " WHERE it.stock_account_id=? AND it.work_order_id IN"
            " (SELECT work_order_id FROM wo_batch_lines WHERE entry_id=?)",
            (_old_dest, entry_id))]
        conn.execute(
            "UPDATE invoice_items SET stock_account_id=?"
            " WHERE stock_account_id=? AND work_order_id IN"
            " (SELECT work_order_id FROM wo_batch_lines WHERE entry_id=?)",
            (dest_id, _old_dest, entry_id))
        for iid in invs:
            _rebuild_invoice_entry(conn, iid)

    # ── القيد بعد التعديل ──
    # 5.12.63: كان الفرق الصافي يُضاف إلى أول سطرٍ مدين ثم تُنقل حصة
    # الإيطالي — وقد يبقى سطرٌ مدينٌ سالب أو يتراكم فرقٌ لا يراه القالب.
    # الآن يُبنى طرفا القيد من سطور الدفعة نفسها (`sync_batch_entry`).
    delta = round(delta, 3)
    # 5.12.63: القيد يُطابَق مع سطور الدفعة **تماماً** بعد كل تعديل —
    # فما يطبعه القالب (سطور الدفعة) هو ما في الحسابات، بلا فرقٍ يتراكم
    sync_batch_entry(conn, entry_id)

    if entry_date and entry_date != entry["entry_date"]:
        conn.execute("UPDATE journal_entries SET entry_date=? WHERE id=?",
                     (entry_date, entry_id))

    # ── البيان والمرجع يُعادان من الأسطر بعد التعديل ──
    # ملاحظةٌ أضيفت أو حُذفت أو مرجعٌ صُحّح: كشف الحساب يقرأ القيد لا
    # الأسطر، فلو لم يُحدَّث بيانه بقي يقول ما لم يعد صحيحاً.
    _ref = (batch_reference(conn, entry_id) if reference is None
            else str(reference or "").strip())
    _no = _batch_doc_no(conn, entry_id, _ref)
    conn.execute("UPDATE journal_entries SET user_note=?, doc_no=?"
                 " WHERE id=?",
                 (batch_note("" if _no != _ref else _ref, rows), _no,
                  entry_id))

    # تعديل دفعة التوريد يغيّر مبالغ القيد وتاريخه في مكانهما —
    # تعديلٌ مشروع من داخل النظام موثَّق في سجل التدقيق أدناه. يُوسَم
    # القيد ليُعاد ختمه في سلسلة البصمات عند إغلاق المعاملة، وإلا
    # ظهر التعديل السليم «عبثاً» في شاشة سلامة السجل.
    try:
        from models import integrity
        integrity.mark(conn, entry_id)
    except Exception:
        pass

    log_action(conn, username, "update", "work_orders", entry_id,
               f"تعديل دفعة توريد: +{len(added)} · ~{len(updated)} · "
               f"-{len(removed)} · مباع محفوظ {len(set(kept_sold))} · "
               + (f"مباع عُدّل توريده {len(sold_edited)} · "
                  if sold_edited else "")
               + f"صافي الوزن {_nf.f2(delta, sep=False, sign=True)} جم")
    _de.record(conn, "work_orders", entry_id, username, _before,
               doc_no=entry["doc_no"] or "", entry_id=entry_id,
               kind="inplace", before_html=_before_html,
               note=f"+{len(added)} · ~{len(updated)} · -{len(removed)}")
    # ══ `total_registered` — مفتاحٌ كان ناقصاً ══
    # الشاشة تعرضه في رسالة «تم الترحيل» للمسارين معاً: الإنشاء
    # والتعديل. وكان الإنشاء وحده يعيده، فالتعديل يرفع
    # `KeyError: 'total_registered'` **بعد** إغلاق المعاملة بنجاح —
    # فتُحفظ الدفعة ويرى المستخدم رسالة خطأ إنجليزية لا يفهمها ولا
    # تدلّ على شيء، ويظنّ أن التعديل لم يتمّ فيعيده.
    # ويُقرأ من القاعدة لا يُجمَع من السطور: هو وزن الدفعة كما صارت
    # بعد التعديل — بما فيها الأطقم المباعة التي بقيت كما هي.
    # من سطور الدفعة لا من البطاقات: البطاقة قد تحمل تسويةً بقيدٍ آخر،
    # والرقم التجميعي رصيدٌ تراكمي لكل دفعاته — والقيد وزن سطورها هي.
    # وسطور الأطقم المحذوفة من القوائم داخلةٌ فيه: قيدها باقٍ بوزنها (5.1.8)
    total_reg = conn.execute(
        "SELECT COALESCE(SUM(l.registered_weight),0) t FROM wo_batch_lines l"
        " WHERE l.entry_id=?", (entry_id,)).fetchone()["t"]
    # حركة صندوق الكسر تُكتب من إجمالي الدفعة **بعد** التعديل لا
    # بفرقه: استبدالٌ لسطرٍ واحد، فلا يتراكم إدخالان لدفعةٍ عُدِّلت.
    _dline = batch_dest_line(conn, entry_id)
    _k = int(scrap_karat if scrap_karat is not None
             else batch_dest_karat(conn, entry_id) or 0)
    sync_scrap_moves(conn, "work_orders", entry_id,
                     _dline["account_id"] if _dline else None, _k,
                     round(float(total_reg or 0), 3), sign=1)
    # وزن البطاقة تغيّر: الباقي في الخزنة يُعاد من سلسلة الحركة (4.82)
    from models import wo_moves as _wm
    _wm.resync(conn, [r["id"] for r in conn.execute(
        "SELECT id FROM work_orders WHERE entry_id=? AND is_deleted=0"
        " UNION SELECT work_order_id FROM wo_batch_lines WHERE entry_id=?",
        (entry_id, entry_id))], username)
    _follow_models(conn, renamed)
    return {"entry_id": entry_id, "added": added, "updated": updated,
            "removed": removed, "kept_sold": sorted(set(kept_sold)),
            "sold_edited": sold_edited,
            "delta": delta, "moved_dest": moved_dest, "reference": _ref,
            "dest_account_id": (_dline["account_id"] if _dline else None),
            "scrap_karat": _k,
            "total_registered": round(float(total_reg or 0), 3),
            "items": [{"work_order_no": n,
                       "registered_weight": 0, "standing_gold": 0}
                      for n in (added + updated)]}
