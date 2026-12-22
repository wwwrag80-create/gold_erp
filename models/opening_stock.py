# -*- coding: utf-8 -*-
"""الأرصدة الافتتاحية للذهب والمخزون (5.11) — الجهة أولاً ثم الطريقة.

طلب صاحب النظام: «أحدّد جهة الرصيد الافتتاحي — أي حسابٍ في الدليل كله —
ثم طريقته: وزنٌ وأجور مباشرة، أو أرقام تشغيل، أو عيارات؛ وأسجّل حالها:
مدينٌ بالذهب أم دائن. ورقم التشغيل تظهر بياناته المحفوظة تلقائياً، و0010
و00010 تتكرّر وتدخل النواعم، وأرقام التشغيل تدخل الذهب المشغول».

* **وزن وأجور** و**عيارات**: سطرٌ على حساب الجهة — الذهب (بمكافئ 18) والأجور
  مدينةً أو دائنة — في القيد الافتتاحي (`closing.create_opening_entry`)
  وطرفه الموازن «الأرصدة الافتتاحية للتسوية».
* **أرقام التشغيل**: تدخل المخزون أطقماً متاحةً للبيع
  (`inventory.opening_stock_batch`): الطقم في حساب الجهة المختارة — الذهب
  المشغول أو **أي حسابٍ يقبل الذهب** (5.12.86) — والرقمان التجميعيان في
  النواعم. ولكل حسابٍ قيدُه، فتُعدَّل دفعته وحدها.
* والكل في معاملةٍ واحدة: يُرحَّل كله أو لا شيء.
"""
from models import closing, inventory
from services import gold_math

STOCK_CODE = "1200"                 # الذهب المشغول


def wo_info(conn, wo_no):
    """بيانات رقم التشغيل للأرصدة الافتتاحية.

    {"state": "bulk"|"used"|"prev"|"new", "row": {...}|None, "year": سنةٌ|None}
    * bulk — رقمٌ تجميعي (0010 · 00010): يتكرّر ويدخل النواعم.
    * used — مستخدمٌ في هذه السنة من قبل (لا يُضاف ثانية).
    * prev — محفوظٌ في سنةٍ سابقة: بياناته جاهزة، وموديله باسمه الحالي
      (فتظهر صورته) ولو أُعيدت تسميته في هذه السنة.
    * new — رقمٌ جديد: تُكتب بياناته."""
    no = str(wo_no or "").strip()
    if not no:
        return {"state": "new", "row": None, "year": None}
    if inventory.is_bulk_no(no):
        return {"state": "bulk", "row": None, "year": None}
    r = conn.execute("SELECT * FROM work_orders WHERE work_order_no=?"
                     " AND is_deleted=0 ORDER BY id DESC LIMIT 1",
                     (no,)).fetchone()
    if r:
        return {"state": "used", "row": dict(r), "year": None}
    prev = prev_row(conn, no)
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


def home_for(conn, code):
    """(الرمز، الاسم) للحساب الذي يدخله طقمٌ مستورد من السنة السابقة: حسابه
    نفسه إن كان في دليل هذه السنة ويقبل أرقام التشغيل، وإلا الذهب المشغول."""
    from models import stock_home
    a = conn.execute(
        "SELECT code, name, balance_type FROM accounts WHERE code=? AND"
        " is_postable=1 AND is_active=1", (str(code or ""),)).fetchone()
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
        if inventory.is_bulk_no(str(r.get("wo_no") or "").strip()):
            code = STOCK_CODE            # التجميعي حسابه النواعم دائماً
        groups.setdefault(code, []).append(r)
    seen = set()
    for r in wo_rows or []:
        no = str(r.get("wo_no") or "").strip()
        if no in seen and not inventory.is_bulk_no(no):
            raise ValueError(f"رقم التشغيل {no} مكرر داخل نفس الدفعة")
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
