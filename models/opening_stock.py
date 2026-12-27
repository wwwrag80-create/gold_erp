# -*- coding: utf-8 -*-
"""الأرصدة الافتتاحية للذهب والمخزون (5.11) — الجهة أولاً ثم الطريقة.

طلب صاحب النظام: «أحدّد جهة الرصيد الافتتاحي — أي حسابٍ في الدليل كله —
ثم طريقته: وزنٌ وأجور مباشرة، أو أرقام باركود، أو عيارات؛ وأسجّل حالها:
مدينٌ بالذهب أم دائن. والباركود تظهر بياناته المحفوظة تلقائياً، و0010
و00010 تتكرّر وتدخل النواعم، وأرقام الباركود تدخل الذهب المشغول».

* **وزن وأجور** و**عيارات**: سطرٌ على حساب الجهة — الذهب (بمكافئ 18) والأجور
  مدينةً أو دائنة — في القيد الافتتاحي (`closing.create_opening_entry`)
  وطرفه الموازن «الأرصدة الافتتاحية للتسوية».
* **أرقام الباركود**: تدخل المخزون أطقماً متاحةً للبيع
  (`inventory.opening_stock_batch`): الطقم في حساب الجهة المختارة — الذهب
  المشغول أو **أي حسابٍ يقبل الذهب** (5.12.86) — والرقمان التجميعيان في
  النواعم. ولكل حسابٍ قيدُه، فتُعدَّل دفعته وحدها.
* والكل في معاملةٍ واحدة: يُرحَّل كله أو لا شيء.
"""
from models import closing, inventory, stock_home
from services import gold_math

STOCK_CODE = "1200"                 # الذهب المشغول


def wo_info(conn, wo_no):
    """بيانات الباركود للأرصدة الافتتاحية.

    {"state": "bulk"|"used"|"prev"|"new", "row": {...}|None, "year": سنةٌ|None}
    * bulk — رقمٌ تجميعي (0010 · 00010): يتكرّر ويدخل النواعم.
    * used — مستخدمٌ في هذه السنة من قبل (لا يُضاف ثانية).
    * prev — محفوظٌ في سنةٍ سابقة: بياناته جاهزة، وموديله باسمه الحالي
      (فتظهر صورته) ولو أُعيدت تسميته في هذه السنة.
    * new — رقمٌ جديد: تُكتب بياناته."""
    no = inventory.clean_no(wo_no)
    if not no:
        return {"state": "new", "row": None, "year": None}
    if inventory.is_bulk_no(no):
        return {"state": "bulk", "row": None, "year": None}
    r = conn.execute("SELECT * FROM work_orders WHERE work_order_no=?"
                     " AND is_deleted=0 ORDER BY id DESC LIMIT 1",
                     (no,)).fetchone()
    if r:
        return {"state": "used", "row": dict(r), "year": None}
    prev = left(prev_row(conn, no))
    if prev:
        return {"state": "prev", "row": prev, "year": prev.get("db_year")}
    return {"state": "new", "row": None, "year": None}


def prev_row(conn, wo_no):
    """بيانات الطقم المحفوظة من سنةٍ سابقة — أو None."""
    try:
        from models import model_years
        from services import year_db
        r = year_db.lookup_prev_wo(wo_no)
        if r:
            r["model_no"] = (model_years.current_name(
                conn, r.get("model_no"), r.get("db_year"))
                or model_years.saved_model(conn, wo_no))
        return r
    except Exception:                            # noqa: BLE001
        return None


def left(row):
    """الطقم بما **بقي منه**: بِيع جزءٌ منه في سنته السابقة (12 جم بِيع منها
    4) فالذي في الخزنة 8 لا 12 — والجزء المباع عند صاحبه في رصيده. أوزانه
    بنسبة الباقي، ومقيدُها هو الباقي نفسه؛ و`part` = وزنه الأصلي (5.12.91)."""
    if not row or row.get("status") != "in_stock" or row.get("is_deleted") \
            or row.get("remaining_weight") is None:
        return row
    reg, rem = (float(row.get(k) or 0) for k in ("registered_weight",
                                                 "remaining_weight"))
    if not 0 < rem < reg:
        return row
    try:
        rate = float(row.get("discount_rate"))
    except (TypeError, ValueError):
        rate = 0.5
    small = round(float(row.get("small_stones") or 0) * rem / reg, 3)
    big = round(float(row.get("big_stones") or 0) * rem / reg, 3)
    gold = round(rem - gold_math.registered_weight(0, small, big, rate), 3)
    if gold < 0:
        gold, small, big = round(rem, 3), 0.0, 0.0
    return dict(row, gold_weight=gold, small_stones=small, big_stones=big,
                registered_weight=rem, part=reg)


def prev_stock(conn, skip=()):
    """أطقم خزنة السنة السابقة التي لم تُدخل هذه السنة بعد — جاهزةً للدفعة:
    رقمها وموديلها باسمه الحالي، وما بقي من وزنها، وحسابها (5.12.91: باستعلامٍ
    واحد لا باستعلامين لكل طقم — آلاف الأطقم بلا انتظار)."""
    from models import model_years as my
    from services import year_db
    have = {inventory.clean_no(r[0]) for r in conn.execute(
        "SELECT work_order_no FROM work_orders WHERE is_deleted=0")}
    have |= {inventory.clean_no(n) for n in skip}
    names, homes, out = {}, {}, []
    for r in year_db.prev_in_stock():
        no = inventory.clean_no(r.get("work_order_no"))
        if not no or no in have:
            continue
        have.add(no)
        k = (r.get("model_no"), r.get("db_year"))
        if k not in names:
            names[k] = str(my.current_name(conn, *k) or "") if k[0] else ""
        h = (r.get("home_code"), r.get("home_acc") or "")
        if h not in homes:
            homes[h] = home_for(conn, *h)
        out.append(dict(left(r), work_order_no=no,
                        model_no=names[k] or my.saved_model(conn, no) or "",
                        home_code=homes[h][0], home_name=homes[h][1]))
    return out


def first_day():
    """يوم الأرصدة الافتتاحية: بداية السنة المستقلة المفتوحة — أو None في
    القاعدة الرئيسية (تاريخ القطع يختاره صاحبه)."""
    from services import tenant_db, year_db
    try:
        y = tenant_db.effective_year()
        return year_db.year_start(y) if y else None
    except Exception:                            # noqa: BLE001
        return None


def already(conn, party_lines=(), wo_rows=()):
    """ما سيتكرّر لو رُحّلت هذه الدفعة — أسطرٌ تُقال في سؤال الترحيل نفسه.

    5.12.91: الرصيد الافتتاحي يُدخل مرةً واحدة. الترحيل مرةً ثانية للحساب
    نفسه (من هذه الشاشة أو من شاشة أول المدة أو من بطاقة الجهة) يُضاف إلى
    الأول فيتضاعف. لا يُمنع — قد يكون إكمالاً مقصوداً — لكنه لا يمرّ صامتاً:

    * حسابٌ له رصيدٌ افتتاحي مرحّل، أو سطرٌ مكرّر بأرقامه نفسها في الدفعة.
    * حسابٌ أُدخل وزنُه مباشرةً ثم أُدخلت أطقمه (أو العكس): الوزن نفسه مرتين.
    * رقمٌ تجميعي (0010 · 00010) له رصيدٌ افتتاحي من قبل.
    """
    from models import opening_docs as od
    from services import karat_view as kv, numfmt as nf
    acc = {r["code"]: r["name"] for r in conn.execute(
        "SELECT code, name FROM accounts")}
    done = od.operations(conn)
    have, direct, sets, bulk = {}, {}, {}, {}
    for o in done:
        for x in o["lines"]:
            t = have.setdefault(x["code"], [0.0, 0.0])
            g = x["gold_debit"] - x["gold_credit"]
            t[0] += g
            t[1] += x["cash_debit"] - x["cash_credit"]
            if o["kind"] == od.SETS:
                sets[x["code"]] = sets.get(x["code"], 0.0) + g
            else:
                direct[x["code"]] = direct.get(x["code"], 0.0) + g
        for s in o["sets"]:
            if s["bulk"]:
                bulk[s["wo_no"]] = bulk.get(s["wo_no"], 0.0) + s["weight"]

    def w(v):
        return f"{nf.f2(kv.g(abs(v)))} {kv.unit()}"

    def state(g, c):
        return " · ".join(
            [("مدين " if g > 0 else "دائن ") + w(g)] * (abs(g) >= 0.005)
            + [("مدين " if c > 0 else "دائن ") + f"{nf.f2(abs(c))} ريال"]
            * (abs(c) >= 0.005)) or "صفر"

    out, seen, batch = [], set(), {}
    for x in party_lines or ():
        code = str(x.get("code") or "")
        g, c = float(x.get("gold") or 0), float(x.get("cash") or 0)
        batch[code] = batch.get(code, 0.0) + g
        name = acc.get(code, code)
        if code in have and ("old", code) not in seen:
            seen.add(("old", code))
            out.append(f"«{name}» له رصيد افتتاحي مرحّل من قبل: "
                       f"{state(*have[code])}")
        if (code, round(g, 3), round(c, 2)) in seen:
            out.append(f"«{name}» مكرّر في هذه الدفعة بالرصيد نفسه: "
                       f"{state(g, c)}")
        seen.add((code, round(g, 3), round(c, 2)))
    into = {}
    for r in wo_rows or ():
        no = inventory.clean_no(r.get("wo_no"))
        if inventory.is_bulk_no(no):
            if no in bulk and ("bulk", no) not in seen:
                seen.add(("bulk", no))
                out.append(f"{no} له رصيد افتتاحي مرحّل من قبل: "
                           f"{w(bulk[no])}")
            continue
        code = str(r.get("code") or STOCK_CODE)
        into[code] = into.get(code, 0) + 1
    for code in into:
        g = direct.get(code, 0.0) + batch.get(code, 0.0)
        if abs(g) >= 0.005:
            out.append(f"«{acc.get(code, code)}» أُدخل وزنه مباشرةً "
                       f"({w(g)}) — وأرقام الباركود تُضيف وزنها إليه")
    return out


def warn_text(lines):
    """تتمّة سؤال الترحيل: «تنبيه — سيُضاف إلى …»، أو ''."""
    if not lines:
        return ""
    more = len(lines) - 8
    return ("\n\n⚠ تنبيه تكرار — سيُضاف إلى ما رُحّل من قبل:\n• "
            + "\n• ".join(lines[:8])
            + (f"\n• و{more} غيرها" if more > 0 else ""))


def home_for(conn, code, name=""):
    """(الرمز، الاسم) للحساب الذي يدخله طقمٌ مستورد من السنة السابقة: حسابه
    نفسه إن كان في دليل هذه السنة ويقبل أرقام الباركود، وإلا الذهب المشغول.

    5.12.114: الكود يتغيّر بنقل الحساب في الدليل، فمن اختلف اسمه بين
    السنتين يُبحث عنه باسمه أولاً."""
    from models import stock_home
    a = conn.execute(
        "SELECT code, name, balance_type FROM accounts WHERE code=? AND"
        " is_postable=1 AND is_active=1", (str(code or ""),)).fetchone()
    if name and (not a or a["name"] != name):
        same = conn.execute(
            "SELECT code, name, balance_type FROM accounts WHERE name=? AND"
            " is_postable=1 AND is_active=1", (name,)).fetchall()
        a = same[0] if len(same) == 1 else a
    if a and not stock_home.wo_refusal(a["code"], a["balance_type"]):
        return a["code"], a["name"]
    a = conn.execute("SELECT code, name FROM accounts WHERE code=?",
                     (STOCK_CODE,)).fetchone()
    return a["code"], a["name"]


def karat_eq18(weights):
    """{عيار: وزن} ← مكافئ 18 (كما يُخزَّن الذهب)."""
    return round(sum(gold_math.to_base_karat(float(w or 0), int(k))
                     for k, w in (weights or {}).items()), 3)


def post(conn, party_lines, wo_rows, entry_date, username, notes=""):
    """يرحّل الدفعة كلها في المعاملة المفتوحة.

    `party_lines`: [{"code", "gold" (مكافئ 18 · موجبٌ مدين), "cash", "desc"}]
    `wo_rows`: أسطر `inventory.opening_stock_batch` (أوزانها مكافئ 18)،
    ولكلٍّ `code` حسابُه (بلا حسابٍ: الذهب المشغول)."""
    out = {"entry_id": None, "wo_entry_id": None, "wo_entries": [],
           "wo_count": 0, "wo_registered": 0.0}
    if not party_lines and not wo_rows:
        raise ValueError("أضف رصيداً واحداً على الأقل قبل الترحيل")
    if party_lines:
        res = closing.create_opening_entry(conn, party_lines, entry_date,
                                           username, notes)
        out["entry_id"] = res["entry_id"]
    groups = {}
    for r in wo_rows or []:
        code = str(r.get("code") or STOCK_CODE)
        if inventory.is_bulk_no(r.get("wo_no")) and \
                not stock_home.bulk_general(conn):
            code = STOCK_CODE            # التجميعي حسابه النواعم («فصل»)
        # 5.12.112 «عام»: التجميعي يدخل الحساب المختار كبقية الأرقام
        groups.setdefault(code, []).append(r)
    seen = set()
    for r in wo_rows or []:
        no = inventory.clean_no(r.get("wo_no"))
        if no in seen and not inventory.is_bulk_no(no):
            raise ValueError(f"الباركود {no} مكرر داخل نفس الدفعة")
        seen.add(no)
    for code, rows in groups.items():
        a = conn.execute("SELECT id, name FROM accounts WHERE code=?",
                         (code,)).fetchone()
        if not a:
            raise ValueError(f"الحساب {code} غير موجود")
        res = inventory.opening_stock_batch(conn, rows, entry_date, username,
                                            dest_account_id=a["id"])
        out["wo_entry_id"] = out["wo_entry_id"] or res["entry_id"]
        out["wo_entries"].append((a["name"], res["entry_id"],
                                  len(res["items"])))
        out["wo_count"] += len(res["items"])
        out["wo_registered"] = round(out["wo_registered"] + float(
            res["total_registered"] or 0), 3)
    return out
