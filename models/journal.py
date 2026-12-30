# -*- coding: utf-8 -*-
"""القيود اليدوية (افتتاحية/تسوية) وقوائم القيود وكشوف الحسابات."""
import re as _re

from services.accounting_engine import post_entry


def manual_entry(conn, entry_date, description, lines, username,
                 karat=None):
    """قيد يومية يدوي — نص المستخدم هنا هو البيان الحقيقي.

    5.12.59: `karat` عيار الذهب كما أُدخل في القيد (24 مثلاً) — الأسطر
    تصل بمكافئ عيار 18 (وحدة الدفتر)، والعيار يُحفظ مع القيد فيُطبع ويُفتح
    للتعديل كما أُدخل."""
    if not description.strip():
        raise ValueError("أدخل بيان القيد")
    eid = post_entry(conn, entry_date, description.strip(), lines,
                     source_table="manual", username=username,
                     note=description.strip())
    set_entry_karat(conn, eid, karat)
    sync_entry_scrap(conn, eid, karat)
    return eid


# ══ صندوق الكسر بعيار القيد (5.12.65) ══
SCRAP_REF = "journal_entries"


def sync_entry_scrap(conn, entry_id, karat):
    """قيدٌ يدوي بعيارٍ مُدخل يمسّ صندوق الكسر: يُكتب وزنه في صندوق عياره.

    **لماذا**: صندوق الكسر حسابٌ واحد للأعيرة كلها، وتفصيل كل عيار في
    `scrap_moves`. القيد اليدوي كان لا يمرّ به فيُنسب صافيه للعيار 18 —
    فـ10 جم عيار 21 تظهر 11.67 جم عيار 18 في لوحة الصناديق. الآن والعيار
    محفوظٌ مع القيد (5.12.59) يُكتب الوزن الفعلي بعياره كما في السندات.

    استبدالٌ لا إضافة: حركة هذا القيد تُمحى ثم تُكتب — فلا تتضاعف."""
    from models.accounts import is_scrap_account
    from models.inventory import add_scrap_move
    from services import gold_math
    import config as _cfg
    conn.execute("DELETE FROM scrap_moves WHERE ref_table=? AND ref_id=?",
                 (SCRAP_REF, int(entry_id)))
    try:
        k = int(karat or 0)
    except (TypeError, ValueError):
        k = 0
    if k not in _cfg.KARATS:
        return False
    net = 0.0
    for r in conn.execute(
            "SELECT account_id, SUM(gold_debit-gold_credit) g FROM"
            " journal_lines WHERE entry_id=? GROUP BY account_id",
            (int(entry_id),)):
        if is_scrap_account(conn, r["account_id"]):
            net += float(r["g"] or 0)
    net = round(net, 3)
    if abs(net) < 0.0005:
        return False
    add_scrap_move(conn, k, gold_math.from_base_karat(net, k), SCRAP_REF,
                   int(entry_id))
    return True


def backfill_scrap_moves(conn):
    """قيود 5.12.59–5.12.64 بعيارٍ على صندوق الكسر بلا حركة عيار: تُكتب
    حركتها مرةً واحدة (إضافةٌ لا تمسّ الأرصدة — توزّع الصندوق على عياره)."""
    try:
        ensure_karat_table(conn)
        from models.accounts import SCRAP_BOX
        rows = conn.execute(
            "SELECT DISTINCT e.id, k.karat FROM journal_entries e"
            " JOIN entry_karats k ON k.entry_id=e.id"
            " JOIN journal_lines l ON l.entry_id=e.id"
            " JOIN accounts a ON a.id=l.account_id AND a.code=?"
            " WHERE e.is_deleted=0 AND COALESCE(e.source_table,'')"
            " IN ('','manual') AND NOT EXISTS (SELECT 1 FROM scrap_moves m"
            " WHERE m.ref_table=? AND m.ref_id=e.id)",
            (SCRAP_BOX, SCRAP_REF)).fetchall()
    except Exception:
        return 0
    n = 0
    for r in rows:
        if sync_entry_scrap(conn, r["id"], r["karat"]):
            n += 1
    return n


# ══ عيار الذهب المُدخل في القيد اليدوي (5.12.59) ══
def settle_karat_residual(lines, entered):
    """5.12.59 — فرق التقريب بعد تحويل العيار يُسوّى في أكبر سطر.

    100 جم عيار 24 في سطرٍ مدين يقابلها 50 + 50 دائنة: كلٌّ يُحوَّل ويُقرَّب
    لثلاث منازل فيصير 133.333 مقابل 66.667 + 66.667 = 133.334 — فرق جزءٍ
    من الألف يُبقي الميزان مختلاً للأبد. فإن توازن ما أُدخل بعياره تماماً
    سُوّي الفرق في أكبر سطر من الطرف الأكبر ليتزن المكافئ تماماً."""
    ed = round(sum(e[0] for e in entered), 3)
    ec = round(sum(e[1] for e in entered), 3)
    if abs(ed - ec) > 0.0005:
        return lines
    gd = round(sum(l["gold_debit"] for l in lines), 3)
    gc = round(sum(l["gold_credit"] for l in lines), 3)
    diff = round(gd - gc, 3)
    if not diff or abs(diff) > 0.001 * max(1, len(lines)):
        return lines
    key = "gold_debit" if diff > 0 else "gold_credit"
    big = max(lines, key=lambda l: l[key])
    big[key] = round(big[key] - abs(diff), 3)
    return lines


def ensure_karat_table(conn):
    conn.execute("CREATE TABLE IF NOT EXISTS entry_karats("
                 "entry_id INTEGER PRIMARY KEY, karat INTEGER NOT NULL)")


def set_entry_karat(conn, entry_id, karat):
    """يحفظ عيار القيد — أو يمسحه إن لم يُحدَّد (فيُعرض بعيار المصنع)."""
    ensure_karat_table(conn)
    if karat:
        conn.execute("INSERT OR REPLACE INTO entry_karats(entry_id, karat)"
                     " VALUES(?,?)", (int(entry_id), int(karat)))
    else:
        conn.execute("DELETE FROM entry_karats WHERE entry_id=?",
                     (int(entry_id),))


def entry_karat(conn, entry_id):
    """عيار الذهب كما أُدخل في القيد — أو None (قيدٌ بعيار المصنع)."""
    try:
        r = conn.execute("SELECT karat FROM entry_karats WHERE entry_id=?",
                         (int(entry_id),)).fetchone()
    except Exception:                            # noqa: BLE001
        return None
    return int(r[0]) if r and r[0] else None


def list_entries(conn, limit=300):
    return conn.execute(
        "SELECT e.id, e.entry_date, e.description, e.source_table, e.source_id,"
        " e.is_deleted, e.created_by,"
        " COALESCE(SUM(l.gold_debit),0) gd, COALESCE(SUM(l.cash_debit),0) cd"
        " FROM journal_entries e LEFT JOIN journal_lines l ON l.entry_id=e.id"
        # 5.12.96: المعدَّل في موضعه الأصلي لا في أول القائمة
        " GROUP BY e.id ORDER BY COALESCE(e.sort_key,e.id) DESC, e.id DESC"
        " LIMIT ?", (limit,)).fetchall()


def search_manual_entries(conn, q="", date_from=None, date_to=None, limit=200):
    sql = ("SELECT e.id, e.entry_date, e.description, e.is_deleted, e.created_by,"
          # سجل القيود يعرض المحذوف عمداً (يشمل المحذوف منطقياً)
          # ليبقى أثر التدقيق كاملاً، وعمود «الحالة» يميّزه للمستخدم.
          " COALESCE(SUM(l.gold_debit),0) gd, COALESCE(SUM(l.cash_debit),0) cd"
          " FROM journal_entries e LEFT JOIN journal_lines l ON l.entry_id=e.id"
          " WHERE (e.source_table IS NULL OR e.source_table='manual')")
    params = []
    if q:
        sql += " AND (e.description LIKE ? OR CAST(e.id AS TEXT) LIKE ?)"
        params += [f"%{q}%", f"%{q}%"]
    if date_from:
        sql += " AND e.entry_date>=?"; params.append(date_from)
    if date_to:
        sql += " AND e.entry_date<=?"; params.append(date_to)
    sql += (" GROUP BY e.id ORDER BY COALESCE(e.sort_key,e.id) DESC,"
            " e.id DESC LIMIT ?")
    params.append(limit)
    return conn.execute(sql, params).fetchall()


def entry_lines(conn, entry_id):
    return conn.execute(
        "SELECT l.*, a.code acode, a.name aname"
        " FROM journal_lines l JOIN accounts a ON a.id=l.account_id"
        " WHERE l.entry_id=? ORDER BY l.id", (entry_id,)).fetchall()


OP_LABELS = {
    "invoices": "مبيعات", "vouchers": "سند", "work_orders": "توريد",
    "wo_adjust": "تسوية",
    "melting_ops": "صب وتصفية", "fixing_ops": "تسكير",
    "shrinkage_ops": "تسوية فاقد", "stocktakes": "جرد",
    "purchases": "مشتريات نقدية", "entities": "رصيد افتتاحي",
    "payroll_ledger": "راتب", "tax_debit_notes": "إشعار ضريبي",
    "tax_sales": "مبيعات ضريبية",
    "set_purchases": "مشتريات ضريبية",
    # 5.2.8: كل مصدرٍ باسم شاشته — لا اسم الجدول بالإنجليزية (رابط المدير وغيره)
    "workshop_losses": "فواقد الورشة", "rounding": "تصفير كسور", "mfg_salaries": "رواتب العمال والإدارة",
    "manual": "قيد يومي", "opening_entry": "رصيد افتتاحي",
    "year_close": "إقفال السنة", "year_open": "افتتاح السنة",
    "depreciation": "إهلاك", "prepaid": "مصروف مقدّم", "prepaid_amort": "إطفاء مصروف مقدّم",
    "accrual": "استحقاق", "accrual_rev": "عكس استحقاق",
    None: "قيد يومي",
}

# قيد تسوية وزن طقم (أو حذفه من بطاقته) يحمل مصدر التوريد نفسه — ويُعرف
# ببيانه. وبعد 5.12.100: والأقدم بالاسم السابق «رقم التشغيل»
_ADJ_DESC = tuple(f"{v} {n}" for n in ("الباركود", "رقم التشغيل")
                  for v in ("حذف", "زيادة في", "تعديل وزن"))


def is_wo_adjust(src, desc):
    """أهذا القيد تسويةُ وزنٍ أو حذفُ طقمٍ لا توريد؟"""
    return src == "wo_adjust" or (
        src == "work_orders" and str(desc or "").startswith(_ADJ_DESC))


# رقم المستند لكل نوع عملية (جدول المصدر → عمود الرقم)
DOC_NO_COL = {
    "invoices": "invoice_no", "vouchers": "voucher_no",
    "purchases": "purchase_no", "melting_ops": "op_no",
    "fixing_ops": "op_no", "shrinkage_ops": "op_no",
    "work_orders": "work_order_no", "tax_debit_notes": "note_no",
    "tax_sales": "doc_no", "set_purchases": "doc_no",
}


def _doc_info(conn, src, sid, cache):
    """رقم المستند ونوع العملية الدقيق (صرف/قبض، مبيعات/مرتجع)."""
    if not src or not sid:
        return "", OP_LABELS.get(src, OP_LABELS[None])
    key = (src, sid)
    if key in cache:
        return cache[key]
    no, label = "", OP_LABELS.get(src, src)
    col = DOC_NO_COL.get(src)
    if col:
        try:
            r = conn.execute(f"SELECT {col} n FROM {src} WHERE id=?",
                             (sid,)).fetchone()
            no = (r["n"] if r and r["n"] else "") or ""
        except Exception:
            no = ""
    if src == "vouchers":
        r = conn.execute("SELECT kind FROM vouchers WHERE id=?", (sid,)).fetchone()
        if r:
            label = "قبض" if r["kind"] == "receipt" else "صرف"

    elif src == "invoices":
        r = conn.execute("SELECT * FROM invoices WHERE id=?", (sid,)).fetchone()
        if r:
            label = "مرتجع" if r["kind"] == "sale_return" else "مبيعات"
            # 5.12.74: فاتورة المشتريات ومرتجعها من شاشة المشتريات
            if "trade" in r.keys() and (r["trade"] or "") == "purchase":
                label = ("مشتريات" if r["kind"] == "sale_return"
                         else "مرتجع مشتريات")
            # 5.5: الفاتورة الضريبية بالأطقم وإشعارها الدائن (مرتجع مبيعات)
            if "pricing" in r.keys() and (r["pricing"] or ""):
                simple = ("tax_subtype" in r.keys()
                          and r["tax_subtype"] == "simplified")
                label = ("مرتجع مبيعات ضريبي (إشعار دائن)"
                         if r["kind"] == "sale_return" else
                         "مبيعات ضريبية مبسطة" if simple
                         else "مبيعات ضريبية")
                # 5.12.83: العادية من الشاشة نفسها (بلا ضريبة)
                if "vat_applied" in r.keys() and not r["vat_applied"]:
                    label = ("مرتجع مبيعات" if r["kind"] == "sale_return"
                             else "مبيعات عادية")
    elif src == "purchases":
        # 5.12.108: مرتجع المشتريات النقدية كان يظهر باسم «مشتريات»
        # 5.12.110: وباسمها «مشتريات نقدية» — فلا تختلط بمشتريات الذهب
        r = conn.execute("SELECT * FROM purchases WHERE id=?",
                         (sid,)).fetchone()
        label = "مشتريات نقدية"
        if r and "is_return" in r.keys() and r["is_return"]:
            label = "مرتجع مشتريات نقدية"
    elif src == "set_purchases":
        r = conn.execute("SELECT * FROM set_purchases WHERE id=?",
                         (sid,)).fetchone()
        if r:
            _pl = bool(dict(r).get("plain"))
            label = (("مرتجع مشتريات عادي" if _pl else "مرتجع مشتريات ضريبي")
                     if r["kind"] == "purchase_return"
                     else "مشتريات عادية" if _pl
                     else "مشتريات ضريبية")
    elif src == "tax_sales":
        r = conn.execute("SELECT kind FROM tax_sales WHERE id=?",
                         (sid,)).fetchone()
        if r:
            label = {"credit": "إشعار دائن ضريبي",
                     "debit": "إشعار مدين ضريبي"}.get(r["kind"],
                                                      "مبيعات ضريبية")
    elif src == "fixing_ops":
        # 5.12.66: «مشتريات تسكير» · «مبيعات تسكير» بحسب لوحة العملية
        try:
            r = conn.execute("SELECT * FROM fixing_ops WHERE id=?",
                             (sid,)).fetchone()
            if r:
                from models import fixing as _fx
                label = _fx.op_label(r)
        except Exception:
            pass
    cache[key] = (no, label)
    return no, label


def op_matches(kind, label):
    """هل يلتقط مرشّحُ «نوع العملية» `kind` هذا السطرَ؟

    بالاحتواء كما كان («مبيعات» يلتقط «مبيعات ضريبية»)، إلا التسكير:
    «مشتريات تسكير» و«مبيعات تسكير» (5.12.66) لا يلتقطهما مرشّح «مشتريات»
    أو «مبيعات» — يلتقطهما «تسكير» أو اسمهما الكامل.

    5.12.110: المشتريات ثلاثة لا يختلط بعضها ببعض: «مشتريات» = شراء الذهب
    (شاشة المشتريات ومرتجعها والضريبية) بلا مرتجعه، و«مرتجع مشتريات» =
    مرتجعه، و«مشتريات نقدية» = المصروفات والأصول ومرتجعها. و«مرتجع» وحده
    مرتجع المبيعات."""
    if not kind:
        return True
    label = label or ""
    if kind not in label:
        return False
    if "تسكير" in label:
        return "تسكير" in kind
    if "مشتريات" in label and "مشتريات" not in kind:
        return False
    if CASH_WORD in label and CASH_WORD not in kind:
        return False
    return not (kind == "مشتريات" and label.startswith("مرتجع"))


CASH_WORD = "نقدية"


SHORT_NAMES = {
    "1100": "خزينة التصنيع", "5520": "فصوص وأحجار",
    "5190": "مسترجع التصفية",
    "1200": "الذهب المشغول", "1210": "ايطالي / نواعم", "1250": "تسويات الأوزان",
    "1230": "مخزون الذهب", "4600": "خصم مكتسب",
    "4610": "خصم مكتسب وزناً", "5560": "مشتريات الأطقم",
    "5565": "مردودات المشتريات",
    "5200": "خصم مسموح به",
    "1300": "صناديق الكسر",
    "1310": "صندوق الكسر",
    "5125": "فاقد التصفية والصب", "5140": "فاقد بيع الذهب",
    "1400": "صندوق النقدي", "1410": "نثرية", "1500": "البنك",
    "1700": "أصول ثابتة", "1900": "ضريبة مدخلات",
    "1950": "سلف الموظفين", "1960": "عهد",
    "2100": "ضريبة مخرجات", "2150": "تسوية ضريبة",
    "2200": "مستحقات موظفين", "2300": "الموردون",
    "2900": "تسويات مباشرة",
    "3110": "رأس المال", "3120": "جاري الشركاء",
    "3200": "أرباح محتجزة", "3210": "أرباح العام",
    "3900": "أرصدة افتتاحية",
    "4100": "إيرادات أجور", "4200": "إيرادات أخرى",
    "4300": "أرباح فروقات",
    "5110": "فاقد التصنيع", "5120": "فاقد الصب",
    "5130": "خسائر الجرد", "5700": "مصروف الرواتب",
    "5800": "إدارية وعمومية",
}


def short_name(code, name):
    """اسم فني مختصر للحساب المقابل — بلا حشو.

    حسابات الجهات (عملاء/موردون/موظفون) تُعرض باسم الجهة مفرداً بعد
    إزالة البادئة الوصفية مثل «عميل: » أو «مورد: ».
    """
    if code and code in SHORT_NAMES:
        return SHORT_NAMES[code]
    n = (name or "").strip()
    for pref in ("عميل:", "مورد:", "موظف:", "شريك:", "جهة:", "حساب"):
        if n.startswith(pref):
            n = n[len(pref):].strip(" :")
            break
    # يُقتطع أي شرح بين قوسين أو بعد شرطة
    for sep in ("(", "—", " - ", "/"):
        if sep in n:
            n = n.split(sep)[0].strip()
    # الاسم يُعاد **كاملاً**. كان يُقتطع إلى كلمتين حتى لا يتمدّد
    # العمود أفقياً — لكن ذلك يخفي بقية الاسم فلا يُعرف صاحب الحركة،
    # وهو أهم ما في العمود. الحل في العرض لا في البيانات: الخلية
    # تلفّ الاسم على أسطر داخل عرضها الثابت (انظر `_fit_rows` في
    # ui/general_ledger_screen.py).
    return n or "—"


def _counterparty(conn, entry_id, self_names, cache, dim=None, ldesc=None,
                  side=None):
    """اسم الحساب المقابل في نفس القيد — وجهة الحركة.

    `side`: جهة الحساب المعروض في القيد («debit» · «credit»). المقابل هو
    من في **الجهة الأخرى** أولاً (5.12.52): توريدٌ فيه أطقمٌ وايطالي —
    الذهب المشغول مدين والايطالي مدين وخزينة التصنيع دائنة — فمقابل
    الذهب المشغول **خزينة التصنيع** لا «ايطالي / نواعم» الذي جاء معه في
    الجهة نفسها، ومقابل الايطالي خزينة التصنيع لا الذهب المشغول.

    `dim`: "gold" أو "cash" لعرض مقابل البُعد المعني فقط، فيظهر سطر
    الذهب مقابل صناديق الكسر وسطر النقد مقابل صندوق النقدي.

    `self_names` أسماء الحساب المعروض — **مجموعةٌ لا اسمٌ واحد**:
    كشفُ حسابٍ تجميعي يضمّ شجرته كلها، فلو استُثني اسمُ الأب وحده
    لظهر كلُّ ابنٍ «مقابلاً» لأبيه في حركةٍ داخل الشجرة نفسها.
    """
    key = (entry_id, dim, ldesc or "")
    if key in cache:
        names = cache[key]
    else:
        cond = ""
        # القيود المفصّلة (كالرواتب) تحمل بياناً مطابقاً لكل زوج أسطر،
        # فيُشتق المقابل من السطر المناظر بنفس البيان لا من القيد كله.
        params_extra = []
        if ldesc:
            cond += " AND l.line_desc=?"
            params_extra.append(ldesc)
        if dim == "gold":
            cond += " AND (l.gold_debit>0 OR l.gold_credit>0)"
        elif dim == "cash":
            cond += " AND (l.cash_debit>0 OR l.cash_credit>0)"
        # يُجلب النوع أيضاً لترتيب الأفضلية: الحسابات الحقيقية (أصول
        # وخصوم وجهات) أولى بالعرض من الحسابات الفنية (إيراد/مصروف).
        names = [(short_name(r["code"], r["name"]), r["type"])
                 for r in conn.execute(
            "SELECT DISTINCT a.id, a.code, a.name, a.type FROM journal_lines l"
            " JOIN accounts a ON a.id=l.account_id WHERE l.entry_id=?"
            + cond + " ORDER BY l.id", [entry_id] + params_extra)]
        nets = _side_nets(conn, entry_id, dim, ldesc)
        # 5.8.1: السطر المناظر بالبيان نفسه ولو في البُعد الآخر — سطر
        # «المشتريات الضريبية» يحمل الوزن والمصنعية، ومورده بالريال وحده
        if params_extra and len(names) < 2 and dim:
            names = [(short_name(r["code"], r["name"]), r["type"])
                     for r in conn.execute(
                "SELECT DISTINCT a.id, a.code, a.name, a.type"
                " FROM journal_lines l JOIN accounts a ON a.id=l.account_id"
                " WHERE l.entry_id=? AND l.line_desc=? ORDER BY l.id",
                (entry_id, ldesc))]
            nets = _side_nets(conn, entry_id, None, ldesc)
        # لو لم يعطِ الترشيح ببيان السطر مقابلاً (سطر مفرد لا زوج)،
        # نرجع للبحث في القيد كله.
        if params_extra and len(names) < 2:
            base = ""
            if dim == "gold":
                base = " AND (l.gold_debit>0 OR l.gold_credit>0)"
            elif dim == "cash":
                base = " AND (l.cash_debit>0 OR l.cash_credit>0)"
            names = [(short_name(r["code"], r["name"]), r["type"])
                     for r in conn.execute(
                "SELECT DISTINCT a.id, a.code, a.name, a.type"
                " FROM journal_lines l"
                " JOIN accounts a ON a.id=l.account_id WHERE l.entry_id=?"
                + base + " ORDER BY l.id", (entry_id,))]
            nets = _side_nets(conn, entry_id, dim, None)
        cache[key] = names = [(n, t, nets.get(n, (False, False)))
                              for n, t in names]
    others = [(n, t, v) for n, t, v in names if n not in self_names]
    if not others:
        return "—"
    # الجهة الأخرى أولاً (5.12.52): المعروض مدين ⇒ المقابل من له سطرٌ
    # دائن في القيد، والعكس. «سطرٌ» لا «صافي»: العميل في بيعٍ دفع فيه
    # كسراً مدينٌ بالطقم ودائنٌ بالكسر — فهو مقابل الصندوق كما كان
    if side in ("debit", "credit"):
        opp = [(n, t, v) for n, t, v in others
               if (v[1] if side == "debit" else v[0])]
        if opp:
            others = opp
        elif ldesc:
            # 5.12.144: ما شاركه البيانَ معه في الجهة نفسها (صندوقٌ وخصمٌ في
            # سند عكس) — فالمقابل من القيد كله لا من رفيقه في جهته
            return _counterparty(conn, entry_id, self_names, cache, dim,
                                 None, side)
    others = [(n, t) for n, t, _v in others]
    # 5.12.144: ضريبة المدخلات أو المخرجات ليست وجهة العملية: مصروفٌ بضريبة
    # كان يُظهر في كشف البنك أو المورد «ضريبة مدخلات» بدل المصروف المختار
    others = [(n, t) for n, t in others if n not in _VAT_NAMES] or others
    # أفضلية العرض: الطرف الحقيقي المقابل لا الحساب الفني.
    # فتحُ كشف العميل لعملية بيع يُظهر «الذهب المشغول»، وفتحُ كشف
    # الذهب المشغول يُظهر «محمد» — لا تكرار لاسم نوع العملية.
    real = [n for n, t in others if t not in ("revenue", "expense")]
    others = real or [n for n, _ in others]
    if len(others) == 1:
        return others[0]
    # عدة صناديق كسر ⇒ اسم جامع مختصر
    if all(n.startswith("كسر") for n in others):
        return "صندوق الكسر"
    return others[0]        # الأول فقط — بلا «وآخرون» ولا أعداد


# ══ 5.12.144: مقابل الفاتورة = الحساب الذي دخله الذهب أو خرج منه ══
# كشف العميل في البيع كان يُظهر «الذهب المشغول»، وفي المشتريات ومرتجعها
# والفواتير الضريبية يُظهر اسم حساب الإيراد أو المشتريات نفسه («مشتريات
# الأطقم» · «المبيعات الضريبية») لأن سطره يحمل بيان سطر الطرف — ونوع
# العملية له عموده. فالقاعدة واحدة لكل فاتورة: حساب البضاعة، وأوّله
# **المختار في الشاشة** متى دخله منها شيء.
_TECH_CODES = ("4110", "4120", "4910", "4920", "4950", "4130", "4930",
               "5540", "5545", "5549", "5560", "5565", "6100")
_NOT_GOODS = _TECH_CODES + ("5300", "4610")
_VAT_NAMES = (SHORT_NAMES["1900"], SHORT_NAMES["2100"])
_CHOSEN = {"invoices": "source_account_id",
           "set_purchases": "dest_account_id"}


def _goods_counter(conn, entry_id, st, sid, name, self_ids, cache):
    """اسم المقابل في سطر فاتورة: `name` كما وُجد، إلا أن يكون حساباً فنياً
    (أو أحد حسابات بضاعتها) فيُستبدل بحساب البضاعة — المختار أولاً.

    فاتورةٌ بلا ذهبٍ (أجورٌ فقط) لا حساب بضاعةٍ لها، فتبقى كما هي؛ وسطر
    الخصم يبقى مقابل «خصم مكتسب» أو «خصم مسموح به»."""
    if st not in _CHOSEN or not name or name == "—":
        return name
    tech = cache.get("tech")
    if tech is None:
        ph = ",".join("?" * len(_TECH_CODES))
        tech = cache["tech"] = {
            short_name(r["code"], r["name"]) for r in conn.execute(
                f"SELECT code, name FROM accounts WHERE code IN ({ph})",
                _TECH_CODES)}
    if entry_id not in cache:
        ph = ",".join("?" * len(_NOT_GOODS))
        rows = conn.execute(
            "SELECT a.id, a.code, a.name FROM journal_lines l JOIN accounts a"
            " ON a.id=l.account_id WHERE l.entry_id=? AND"
            " (l.gold_debit>0 OR l.gold_credit>0)"
            f" AND a.code NOT IN ({ph}) ORDER BY l.id",
            (entry_id,) + _NOT_GOODS).fetchall()
        doc = conn.execute(
            f"SELECT {_CHOSEN[st]} chosen, "
            + ("customer_id" if st == "invoices" else "supplier_id")
            + f" party FROM {st} WHERE id=?", (sid,)).fetchone()
        party = conn.execute(
            "SELECT account_id FROM entities WHERE id=?",
            (doc["party"],)).fetchone() if doc else None
        own = party["account_id"] if party else None
        cache[entry_id] = ([(r["id"], short_name(r["code"], r["name"]))
                            for r in rows if r["id"] != own],
                           doc["chosen"] if doc else None, own)
    every, chosen, own = cache[entry_id]
    goods = [(i, n) for i, n in every if i not in self_ids]
    if name not in tech and name not in {n for _i, n in goods}:
        return name
    if not goods:
        # كشف حساب البضاعة نفسه: مقابله صاحب الفاتورة لا «مركز التسكير»
        if every and own and own not in self_ids:
            r = conn.execute("SELECT code, name FROM accounts WHERE id=?",
                             (own,)).fetchone()
            return short_name(r["code"], r["name"]) if r else name
        return name
    return next((n for i, n in goods if i == chosen), goods[0][1])


def _side_nets(conn, entry_id, dim=None, ldesc=None):
    """{اسم الحساب المختصر: (له سطرٌ مدين؟, له سطرٌ دائن؟)} في القيد
    بالبُعد المعني (الذهب · النقد · أيّهما بلا بُعد)."""
    if dim == "gold":
        dr, cr = "l.gold_debit", "l.gold_credit"
    elif dim == "cash":
        dr, cr = "l.cash_debit", "l.cash_credit"
    else:
        dr = "(COALESCE(l.gold_debit,0) + COALESCE(l.cash_debit,0))"
        cr = "(COALESCE(l.gold_credit,0) + COALESCE(l.cash_credit,0))"
    sql = (f"SELECT a.code, a.name, MAX(COALESCE({dr},0)) d,"
           f" MAX(COALESCE({cr},0)) c FROM journal_lines l"
           " JOIN accounts a ON a.id=l.account_id WHERE l.entry_id=?")
    args = [entry_id]
    if ldesc:
        sql += " AND l.line_desc=?"
        args.append(ldesc)
    out = {}
    try:
        for r in conn.execute(sql + " GROUP BY a.id", args):
            k = short_name(r["code"], r["name"])
            d0, c0 = out.get(k, (False, False))
            out[k] = (d0 or float(r["d"] or 0) > 1e-9,
                      c0 or float(r["c"] or 0) > 1e-9)
    except Exception:                            # noqa: BLE001
        return {}
    return out


def _entry_party(conn, entry_id, self_ids, cache, ldesc=None):
    """الجهة صاحبة المستند (عميل · مورد · مندوب …) من أسطر القيد نفسه —
    غير الحساب المعروض، وغير الخزائن والصناديق الداخلية (5.11.8).

    كان عمود «الطرف» يُظهر الحساب المقابل وحده: فاتورةٌ فيها طقمٌ
    وايطالي تُظهر في كشف الذهب المشغول «ايطالي / نواعم» بلا اسم العميل،
    ودفعةٌ بكسرٍ تُظهر «صندوق الكسر» بلا صاحبها. الآن يُعرف صاحب
    المستند أولاً، والحساب المقابل تحته."""
    key = (entry_id, ldesc or "")
    if key not in cache:
        sql = ("SELECT a.id, a.code, a.name FROM journal_lines l"
               " JOIN accounts a ON a.id=l.account_id"
               " JOIN entities n ON n.account_id=a.id AND n.is_deleted=0"
               "  AND n.entity_type<>'internal' AND COALESCE(n.is_internal,0)=0"
               " WHERE l.entry_id=?")
        found = []
        try:
            if ldesc:
                found = conn.execute(sql + " AND l.line_desc=? ORDER BY l.id",
                                     (entry_id, ldesc)).fetchall()
            if not found:
                found = conn.execute(sql + " ORDER BY l.id",
                                     (entry_id,)).fetchall()
        except Exception:                        # noqa: BLE001
            found = []
        cache[key] = [(r["id"], short_name(r["code"], r["name"]))
                      for r in found]
    for aid, name in cache[key]:
        if aid not in self_ids:
            return name
    return None


def _party_text(party, counter):
    """«العميل» ثم تحته الحساب المقابل — أو أحدهما إن تطابقا أو غاب الآخر."""
    if not party or party == counter:
        return counter
    if not counter or counter == "—":
        return party
    return f"{party}\n{counter}"


def _row_side(r):
    """جهة سطر الكشف: «debit» أو «credit» — بالذهب أولاً ثم النقد."""
    g = float(r["gd"] or 0) - float(r["gc"] or 0)
    if abs(g) > 1e-9:
        return "debit" if g > 0 else "credit"
    c = float(r["cd"] or 0) - float(r["cc"] or 0)
    if abs(c) > 1e-9:
        return "debit" if c > 0 else "credit"
    return None


def _op_label(source_table, entry_desc):
    if source_table:
        return OP_LABELS.get(source_table, source_table)
    return "قيد يومية يدوي"


# 5.12.144: دفعةٌ بلا مرجعٍ عُدّلت بالنسخ السابقة كُتب في بيانها رقمُ قيدها
# الآلي «مرجع: PRD-00001» — ليس نصاً كتبه المستخدم فلا يُعرض بياناً
_AUTO_REF = _re.compile(r"^مرجع: PRD-\d+(?:\s+—\s+|$)")


def _no_auto_ref(note):
    return _AUTO_REF.sub("", (note or "").strip()).strip()


def statement(conn, account_id, date_from=None, date_to=None,
              exclude_sql=None):
    """كشف حساب مزدوج بأعمدة مرتبة:

    التاريخ | نوع العملية | رقم السند | اسم الجهة/الحساب المقابل |
    البيان (فارغ ما لم يكتب المستخدم ملاحظة) | مدين/دائن/رصيد ذهب |
    مدين/دائن/رصيد نقد.

    `exclude_sql`: شرطٌ على القيد `e` تُستبعد به قيودٌ من الرصيد والحركة
    معاً — تفصيل بندٍ في القوائم المالية يستبعد ما تستبعده القائمة نفسها
    (قيود الإقفال الدفتري) فيطابق آخرُ رصيدٍ في الكشف رقمَ القائمة.
    """
    skip = f" AND NOT ({exclude_sql})" if exclude_sql else ""
    # **حسابٌ واحد أو شجرةُ حسابٍ تجميعي**: يُقبل رقمٌ أو قائمة أرقام.
    # فكشفُ «إجمالي العملاء» هو كشفُ فروعه مجموعةً — ولا يُرحَّل على
    # الحساب التجميعي نفسه شيء، فقراءتُه وحده تعطي كشفاً خاوياً.
    ids = ([int(account_id)] if isinstance(account_id, int)
           else [int(x) for x in account_id])
    ph = ",".join("?" * len(ids))
    self_names, own_name = set(), {}
    for r in conn.execute(
            f"SELECT id, code, name FROM accounts WHERE id IN ({ph})", ids):
        self_names.add(short_name(r["code"], r["name"]))
        own_name[r["id"]] = short_name(r["code"], r["name"])

    rows, params = [], list(ids)
    gb = cb = 0.0
    if date_from:
        op = conn.execute(
            "SELECT COALESCE(SUM(l.gold_debit-l.gold_credit),0) g,"
            " COALESCE(SUM(l.cash_debit-l.cash_credit),0) c"
            " FROM journal_lines l JOIN journal_entries e ON e.id=l.entry_id"
            f" WHERE e.is_deleted=0 AND l.account_id IN ({ph})"
            "   AND e.entry_date<?" + skip,
            ids + [date_from]).fetchone()
        gb, cb = round(op["g"], 3), round(op["c"], 2)
        rows.append({"date": date_from, "eid": "", "op": "رصيد سابق",
                     "doc_no": "", "name": "—", "desc": "",
                     "src": None, "sid": None,
                     "gd": 0, "gc": 0, "gbal": gb,
                     "cd": 0, "cc": 0, "cbal": cb})
    q = ("SELECT e.entry_date d, e.id eid, e.user_note un,"
         " e.description dsc, e.source_table st, e.source_id sid,"
         " l.gold_debit gd, l.gold_credit gc, l.cash_debit cd, l.cash_credit cc,"
         " l.line_desc ld, e.doc_no jdoc, l.account_id aid,"
         " (SELECT i.kind FROM invoices i WHERE i.id=e.source_id) _kind"
         " FROM journal_lines l JOIN journal_entries e ON e.id=l.entry_id"
         f" WHERE e.is_deleted=0 AND l.account_id IN ({ph})" + skip)
    if date_from:
        q += " AND e.entry_date>=?"; params.append(date_from)
    if date_to:
        q += " AND e.entry_date<=?"; params.append(date_to)
    # الترتيب بمفتاح ثابت لا بمعرّف القيد: القيد المُعاد ترحيله بعد
    # التعديل يرث مفتاح سلفه فيبقى في موضعه الزمني نفسه.
    q += " ORDER BY e.entry_date, COALESCE(e.sort_key, e.id), e.id, l.id"
    dcache, ccache, pcache, gcache = {}, {}, {}, {}
    self_ids = set(ids)

    # دمج أسطر القيد الواحد على نفس الحساب: الذهب في سطر إجمالي واحد
    # (مهما تعددت الأعيرة) والنقد في سطر مستقل — وتفاصيل الأعيرة
    # تُعرض بمعاينة السند نفسه.
    merged = []
    for r in conn.execute(q, params):
        # الدمج يشترط تطابق القيد **وبيان السطر** معاً: فالفاتورة تُدمج
        # في سطر واحد، بينما قيد الرواتب يبقى مفصّلاً بسطر لكل موظف
        # لأن بيان كل سطر يحمل اسمه.
        key = (r["eid"], (r["ld"] or "").strip(), r["aid"])
        if merged and merged[-1]["_eid"] == key:
            m = merged[-1]
            m["gd"] = round(m["gd"] + r["gd"], 3)
            m["gc"] = round(m["gc"] + r["gc"], 3)
            m["cd"] = round(m["cd"] + r["cd"], 2)
            m["cc"] = round(m["cc"] + r["cc"], 2)
            continue
        # ══ البيان = ما كتبه المستخدم، لا شيء غيره ══
        # كان يُملأ بوصف السطر الآلي حين يخلو من نصّ المستخدم
        # («مديونية ذهب وأجور» · «خروج الذهب من المخزون»)، فيمتلئ
        # العمود بجملٍ يعرفها النظام ولا تفيد قارئ الكشف، ويضيع
        # فيها السطر الذي كتبه المحاسب بيده. وكانت الفواتير تُستثنى
        # فيُمحى بيانها أصلاً — فمن كتب بياناً في شاشة المبيعات لم
        # يجده في الكشف إطلاقاً.
        #
        # القاعدة الآن واحدة لكل مستند: البيان نصُّ المستخدم
        # (`user_note`) إن كتبه، وإلا فراغ. واسم الجهة المقابلة له
        # عموده، ونوع العملية له عموده — فلا يحتاج البيان أن ينوب
        # عنهما.
        merged.append({"_eid": key, "d": r["d"], "eid": r["eid"],
                       "un": _no_auto_ref(r["un"]),
                       "st": r["st"], "sid": r["sid"],
                       "_kind": r["_kind"], "_ld": (r["ld"] or "").strip(),
                       "dsc": r["dsc"],
                       "jdoc": r["jdoc"], "aid": r["aid"],
                       "gd": r["gd"], "gc": r["gc"],
                       "cd": r["cd"], "cc": r["cc"]})

    # سطر واحد متكامل لكل مستند يجمع الوزن والنقد معاً
    split = merged

    # ══ القيد اليومي يُقرأ بحسابه المقابل ══
    # «قيد يومي» وحده لا يقول ما جرى. فيُضاف إليه معناه من الطرف
    # المقابل (`models.entry_kind`): «قيد يومي · مبيعات» حين يصير
    # الحساب مديناً مقابل جهةٍ أو بضاعة، «· مرتجع» حين يصير دائناً،
    # «· سداد» مقابل الصندوق، «· افتتاحي» مقابل الأرصدة الافتتاحية.
    # فيفهم قارئ الكشف القيد كما يفهمه المحاسب — والمرشّح بنوع العملية
    # يلتقطه مع جنسه («مبيعات» يُظهر فواتير البيع وقيودها معاً).
    _kinds = None

    for r in split:
        gb = round(gb + r["gd"] - r["gc"], 3)
        cb = round(cb + r["cd"] - r["cc"], 2)
        doc_no, label = _doc_info(conn, r["st"], r["sid"], dcache)
        cat = None
        if (r["st"] or "") in ("", "manual", "tax_debit_notes"):
            try:
                if _kinds is None:
                    from models.entry_kind import Kinds
                    _kinds = Kinds(conn)
                # بمنظور الجهة وحدها: كشف الصندوق أو المخزون يُقرأ
                # فيه القيد بمعنى معكوس، فلا يُوسَم هناك
                if not all(i in _kinds.party for i in ids):
                    raise LookupError
                cat = _kinds.main_cat(r["eid"], ids)
                from models.entry_kind import journal_label
                label = journal_label(label, cat)
            except Exception:
                cat = None
        # قيود التسوية تُميَّز عن التوريد بوصف القيد نفسه
        if is_wo_adjust(r["st"], r["dsc"]) or is_wo_adjust(r["st"], r["un"]):
            label = "تسوية"
        rows.append({"date": r["d"], "eid": r["eid"], "op": label,
                     "doc_no": doc_no or r.get("jdoc") or f"#{r['eid']}",
                     # كشفٌ يجمع عدة حسابات (صندوقٌ · إجمالي العملاء):
                     # صاحبُ السطر منها أولاً — وإلا فصاحبُ المستند
                     "name": _party_text(
                         (own_name.get(r["aid"]) if len(ids) > 1 else
                          _entry_party(conn, r["eid"], self_ids, pcache,
                                       r.get("_ld") or None)),
                         _goods_counter(
                             conn, r["eid"], r["st"], r["sid"],
                             _counterparty(
                                 conn, r["eid"], self_names, ccache,
                                 "gold" if (r["gd"] or r["gc"]) else
                                 ("cash" if (r["cd"] or r["cc"]) else None),
                                 ldesc=(r.get("_ld") or None),
                                 side=_row_side(r)), self_ids, gcache)),
                     "desc": r["un"] or "",
                     "src": r["st"], "sid": r["sid"], "cat": cat,
                     "gd": r["gd"], "gc": r["gc"], "gbal": gb,
                     "cd": r["cd"], "cc": r["cc"], "cbal": cb})
    return rows


# ══════════════════════════════════════════════════════════════════
#  دفتر اليومية — كل الحركات في فترة، بلا تحديد حساب
# ══════════════════════════════════════════════════════════════════

ALL_ACCOUNTS = "*"

# قيد الفاتورة يحمل وزنها مرتين: المخزون مقابل الطرف، ثم المبيعات (أو
# المشتريات) مقابل «الذهب المسلَّم» — ليبقى الدفتر متوازناً وزناً ولا يدخل
# الذهب في الأرباح. فوزن **المستند** مجموع مدينه بلا هذه الحسابات.
# 5.12.131: «الإغلاق اليومي» و«كل الحسابات» في الكشف و«بتاريخٍ مغاير»
# وسجل التعديلات كانت تعرض وزن الفاتورة ضعفه (القيد والأرصدة سليمة).
_MIRROR_CODES = ("4110", "4910", "4950", "4130", "4930",
                 "5540", "5545", "5549", "5560", "5565")
_TWICE = ("invoices", "set_purchases", "tax_sales")


def doc_gold_sql():
    """تعبير SQL لوزن المستند من قيده — `e` القيد و`l` سطوره."""
    skip = ("(SELECT id FROM accounts WHERE code IN (%s))"
            % ",".join(f"'{c}'" for c in _MIRROR_CODES))
    return ("ROUND(CASE WHEN e.source_table IN (%s) THEN COALESCE(NULLIF("
            "SUM(CASE WHEN l.account_id IN %s THEN 0 ELSE l.gold_debit END),0)"
            ",SUM(l.gold_debit)) ELSE SUM(l.gold_debit) END,3)"
            % (",".join(f"'{t}'" for t in _TWICE), skip))


def doc_amounts(conn, entry_id):
    """(وزن المستند، نقده) من قيده."""
    r = conn.execute(
        f"SELECT {doc_gold_sql()} g, ROUND(SUM(l.cash_debit),2) c"
        " FROM journal_entries e JOIN journal_lines l ON l.entry_id=e.id"
        " WHERE e.id=?", (entry_id,)).fetchone()
    return (float(r["g"] or 0.0), float(r["c"] or 0.0)) if r else (0.0, 0.0)


def day_book(conn, date_from=None, date_to=None, kind=None, limit=3000):
    """كل عمليات الفترة على **جميع الحسابات** — سطر لكل مستند.

    كشف الحساب يتطلب اختيار حساب، والرصيد التراكمي فيه لا معنى له
    عبر الحسابات. لكن السؤال المتكرر بعد كل جرد أو مراجعة هو: «ماذا
    جرى في هذا اليوم؟» — لمعرفة مصدر خطأ دون معرفة حسابه مسبقاً.

    فهذا عرض مختلف: سطر واحد لكل قيد، فيه رقم السند ونوع العملية
    والحسابات التي مسّها وإجمالي وزنه ونقده ومن أنشأه. بلا أرصدة
    تراكمية لأنها بلا معنى هنا.
    """
    q = ("SELECT e.id eid, e.entry_date d, e.doc_no jdoc, e.user_note un,"
         " e.description dsc, e.source_table st, e.source_id sid,"
         " e.created_by who, e.created_at whn,"
         f" {doc_gold_sql()} gd, ROUND(SUM(l.cash_debit),2) cd,"
         " COUNT(l.id) nlines"
         " FROM journal_entries e JOIN journal_lines l ON l.entry_id=e.id"
         " WHERE e.is_deleted=0")
    params = []
    if date_from:
        q += " AND e.entry_date>=?"
        params.append(date_from)
    if date_to:
        q += " AND e.entry_date<=?"
        params.append(date_to)
    q += (" GROUP BY e.id"
          " ORDER BY e.entry_date, COALESCE(e.sort_key, e.id), e.id"
          " LIMIT ?")
    params.append(int(limit))

    dcache = {}
    out = []
    for r in conn.execute(q, params):
        doc_no, label = _doc_info(conn, r["st"], r["sid"], dcache)
        if is_wo_adjust(r["st"], r["dsc"]):     # 5.12.107: كما في الكشف
            label = "تسوية"
        if kind and not op_matches(kind, label):
            continue
        # الحسابات التي مسّها القيد — مختصرةً فتُقرأ في سطر
        accs = [f"{a['code']} {a['name']}" for a in conn.execute(
            "SELECT DISTINCT a.code, a.name FROM journal_lines l"
            " JOIN accounts a ON a.id=l.account_id"
            " WHERE l.entry_id=? ORDER BY a.code", (r["eid"],))]
        shown = " · ".join(accs[:3])
        if len(accs) > 3:
            shown += f" … (+{len(accs) - 3})"
        out.append({
            "date": r["d"], "eid": r["eid"], "op": label,
            "doc_no": doc_no or r["jdoc"] or f"#{r['eid']}",
            "accounts": shown, "n_accounts": len(accs),
            "desc": (r["un"] or "").strip() or (r["dsc"] or "").strip(),
            # 5.12.72: بيان المستخدم وحده (لعمود «البيان» في رابط المدير)
            "note": (r["un"] or "").strip(),
            "gold": r["gd"] or 0.0, "cash": r["cd"] or 0.0,
            "who": r["who"] or "", "when": r["whn"] or "",
            "src": r["st"], "sid": r["sid"]})
    return out
