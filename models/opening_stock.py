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
  (`inventory.opening_stock_batch`): الطقم في الذهب المشغول، والرقمان
  التجميعيان في النواعم.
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
    * prev — محفوظٌ في السنة السابقة: بياناته جاهزة.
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
    try:
        from services import year_db, tenant_db
        prev = year_db.lookup_prev_wo(no)
        y = tenant_db.active_year()
    except Exception:
        prev, y = None, None
    if prev:
        return {"state": "prev", "row": prev, "year": (y - 1) if y else None}
    return {"state": "new", "row": None, "year": None}


def karat_eq18(weights):
    """{عيار: وزن} ← مكافئ 18 (كما يُخزَّن الذهب)."""
    return round(sum(gold_math.to_base_karat(float(w or 0), int(k))
                     for k, w in (weights or {}).items()), 3)


def post(conn, party_lines, wo_rows, entry_date, username, notes=""):
    """يرحّل الدفعة كلها في المعاملة المفتوحة.

    `party_lines`: [{"code", "gold" (مكافئ 18 · موجبٌ مدين), "cash", "desc"}]
    `wo_rows`: أسطر `inventory.opening_stock_batch` (أوزانها مكافئ 18)."""
    out = {"entry_id": None, "wo_entry_id": None, "wo_count": 0,
           "wo_registered": 0.0}
    if not party_lines and not wo_rows:
        raise ValueError("أضف رصيداً واحداً على الأقل قبل الترحيل")
    if party_lines:
        res = closing.create_opening_entry(conn, party_lines, entry_date,
                                           username, notes)
        out["entry_id"] = res["entry_id"]
    if wo_rows:
        res = inventory.opening_stock_batch(conn, wo_rows, entry_date, username)
        out["wo_entry_id"] = res["entry_id"]
        out["wo_count"] = len(res["items"])
        out["wo_registered"] = round(float(res["total_registered"] or 0), 3)
    return out
