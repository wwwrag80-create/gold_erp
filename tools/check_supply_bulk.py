"""الرقمان التجميعيان (00010 · 0010) في دفعات التوريد — 5.12.63.

    python3 tools/check_supply_bulk.py

الخلل الذي أُصلح: تعديل دفعة توريد كان يفهرس سطورها برقم التشغيل، فيبقى
آخر سطرٍ من 00010 وحده — سطرٌ جديدٌ منه يحلّ محلّ القديم (100 ثم +40 = 40)
وحفظُ دفعةٍ فيها سطران منه يُنقصها (30 + 70 ← 30 + 30)، فيضيع الوزن من
«ايطالي / نواعم» ومن بطاقته ومن القيد. يفحص هنا:
  · التعديل بإضافة/حذف/تغيير سطور الرقم التجميعي — والحساب = البطاقة = المستندات
  · قيد الدفعة = سطورها (ما يطبعه القالب = ما في الحسابات)
  · الحارس يرفض أي فرقٍ جديد بين القالب والقيد
  · تعديل الرقم التجميعي أو حذفه «كطقمٍ واحد» مرفوض
"""
import os
import pathlib
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
T = pathlib.Path(tempfile.mkdtemp(prefix="supply_bulk_"))
os.environ["JADEITE_DATA_DIR"] = str(T)
os.environ["GOLD_ERP_DATA_DIR"] = str(T)
OK, BAD = [], []


def check(name, cond, info=""):
    (OK if cond else BAD).append(name)
    print(("  ✔ " if cond else "  ✘ ") + name + ("" if cond else f"  [{info}]"))


import config  # noqa: E402
config.DB_PATH = T / "data" / "gold_erp.db"
config.DB_PATH.parent.mkdir(parents=True, exist_ok=True)
from database.database import (create_tables, db, migrate_schema,  # noqa: E402
                               run_migrations_files)
from database.seed import seed_initial_data  # noqa: E402
create_tables()
migrate_schema()
run_migrations_files()
seed_initial_data()
from models import inventory as inv, italian, entities, invoices  # noqa: E402
from models.accounts import acc_id  # noqa: E402
from services import karat_view as kv, health  # noqa: E402
kv.reset_cache()


def bal(code):
    with db() as c:
        a = acc_id(c, code)
        return c.execute(
            "SELECT ROUND(COALESCE(SUM(l.gold_debit-l.gold_credit),0),3)"
            " FROM journal_lines l JOIN journal_entries e ON e.id=l.entry_id"
            " AND e.is_deleted=0 WHERE l.account_id=?", (a,)).fetchone()[0]


def cards():
    with db() as c:
        return {r["work_order_no"]: r["registered_weight"] for r in c.execute(
            "SELECT work_order_no, registered_weight FROM work_orders"
            " WHERE is_bulk=1 AND is_deleted=0")}


def lines(eid):
    with db() as c:
        return [(r["wo_no"], r["registered_weight"]) for r in c.execute(
            "SELECT wo_no, registered_weight FROM wo_batch_lines"
            " WHERE entry_id=? ORDER BY seq,id", (eid,))]


def consistent():
    with db() as c:
        st = italian.statement(c)
        mm = inv.batch_mismatches(c)
    return (abs(st["card_total"] - bal("1210")) < 0.001
            and abs(st["gap"]) < 0.001 and not mm)


D = "2026-12-10"


def row(no, g, small=0, big=0, k=18):
    return {"wo_no": no, "gold": g, "small_stones": small, "big_stones": big,
            "discount_rate": 0.5, "wage_per_gram": 20, "karat": k}


print("── 1) إنشاء دفعة: 00010 = 100 وطقم 5001 = 50")
with db() as c:
    E = inv.create_work_orders_batch(c, [row("00010", 100), row("5001", 50)],
                                     D, "t")["entry_id"]
check("نواعم 100 · مشغول 50 · خزينة التصنيع −150",
      (bal("1210"), bal("1200"), bal("1100")) == (100.0, 50.0, -150.0)
      and cards() == {"00010": 100.0} and consistent())

print("── 2) التعديل: إضافة سطرٍ ثانٍ من 00010 = 40")
with db() as c:
    inv.update_supply_batch(c, E, inv._batch_rows(c, E) + [row("00010", 40)],
                            D, "t")
check("يُضاف ولا يحلّ محلّ القديم: نواعم 140 (كان يصير 40)",
      bal("1210") == 140.0 and cards() == {"00010": 140.0}
      and sorted(lines(E)) == [("00010", 40.0), ("00010", 100.0),
                               ("5001", 50.0)] and consistent(),
      (bal("1210"), cards(), lines(E)))
with db() as c:
    inv.update_supply_batch(c, E, inv._batch_rows(c, E), D, "t")
check("وحفظه بلا تغيير لا يغيّر شيئاً", bal("1210") == 140.0
      and bal("1100") == -190.0 and consistent())

print("── 3) دفعةٌ أُنشئت بسطرين من 00010 (30 + 70) ثم حُفظت بلا تغيير")
with db() as c:
    E2 = inv.create_work_orders_batch(
        c, [row("00010", 30), row("00010", 70), row("5002", 10)], D,
        "t")["entry_id"]
    inv.update_supply_batch(c, E2, inv._batch_rows(c, E2), D, "t")
check("تبقى 30 + 70 (كانت تصير 30 + 30 ويضيع 40)",
      sorted(lines(E2)) == [("00010", 30.0), ("00010", 70.0), ("5002", 10.0)]
      and bal("1210") == 240.0 and cards() == {"00010": 240.0}
      and consistent(), (lines(E2), bal("1210")))

print("── 4) بيعٌ بسطرين من 00010 وتعديله — والمستندات = الحساب = البطاقة")
with db() as c:
    C = entities.add_entity(c, "عميل الفحص", "customer", username="t")
    bid = c.execute("SELECT id FROM work_orders WHERE work_order_no='00010'"
                    " AND is_deleted=0").fetchone()[0]
    s = invoices.create_sale(c, C, [{"work_order_id": bid, "weight": 10},
                                    {"work_order_id": bid, "weight": 20}],
                             D, "t", apply_vat=False)
    items = c.execute("SELECT work_order_id, registered_weight, wage_per_gram"
                      " FROM invoice_items WHERE invoice_id=?",
                      (s["id"],)).fetchall()
    cart = [{"work_order_id": x[0], "weight": x[1], "wage_per_gram": x[2]}
            for x in items]
    invoices.update_invoice(c, s["id"], cart + [
        {"work_order_id": bid, "weight": 5, "wage_per_gram": 5}], "t")
check("240 − 10 − 20 − 5 = 205 في الحساب والبطاقة والمستندات",
      bal("1210") == 205.0 and cards() == {"00010": 205.0} and consistent())

print("── 5) حذف سطرٍ منه وتغيير آخر وإضافة 0010")
with db() as c:
    inv.update_supply_batch(c, E2, [row("00010", 35), row("5002", 10),
                                    row("0010", 20)], D, "t")
check("00010: 205 − 70 + 5 = 140 · 0010: 20 · نواعم 160",
      cards() == {"00010": 140.0, "0010": 20.0} and bal("1210") == 160.0
      and bal("1100") == -255.0 and consistent(), (cards(), bal("1210")))

print("── 6) الحارس: فرقٌ بين القالب والقيد مرفوض")
_err = ""
try:
    with db() as c:
        c.execute("UPDATE wo_batch_lines SET registered_weight="
                  "registered_weight+7 WHERE entry_id=? AND wo_no='00010'",
                  (E2,))
except Exception as e:                       # noqa: BLE001
    _err = str(e)
check("تغيير سطور الدفعة وحدها يُرفض ولا يُحفظ منه شيء",
      "دفعة التوريد" in _err and consistent(), _err[:120])
_err = ""
try:
    with db() as c:
        c.execute("UPDATE journal_lines SET gold_debit=gold_debit+3 WHERE"
                  " entry_id=? AND account_id=?", (E2, acc_id(c, "1200")))
        c.execute("UPDATE journal_lines SET gold_credit=gold_credit+3 WHERE"
                  " entry_id=? AND account_id=?", (E2, acc_id(c, "1100")))
except Exception as e:                       # noqa: BLE001
    _err = str(e)
check("وتغيير القيد وحده يُرفض كذلك", "رُفضت" in _err and consistent(),
      _err[:120])

print("── 7) الرقم التجميعي لا يُعدَّل ولا يُحذف «كطقمٍ واحد»")
with db() as c:
    bid = c.execute("SELECT id FROM work_orders WHERE work_order_no='00010'"
                    " AND is_deleted=0").fetchone()[0]
for label, fn in (("تعديل", lambda c: inv.edit_supply_item(c, bid, 1, 0, 0,
                                                           "t")),
                  ("حذف", lambda c: inv.delete_supply_item(c, bid, "t"))):
    _err = ""
    try:
        with db() as c:
            fn(c)
    except Exception as e:                   # noqa: BLE001
        _err = str(e)
    check(f"{label} بطاقة 00010 كطقمٍ مفرد مرفوض — بطاقته وحسابه كما هما",
          "رصيدٌ تجميعي" in _err and cards()["00010"] == 140.0
          and consistent(), _err[:80])

print("── 8) الطقم المفرد مرتين في تعديل الدفعة مرفوض")
_err = ""
try:
    with db() as c:
        inv.update_supply_batch(c, E2, [row("00010", 35), row("5002", 10),
                                        row("5002", 12), row("0010", 20)],
                                D, "t")
except Exception as e:                       # noqa: BLE001
    _err = str(e)
check("رقم 5002 مكرّر ⇒ رسالة ولا شيء يتغيّر",
      "مكرر" in _err and bal("1200") == 60.0 and consistent(), _err[:80])

print("── 9) المراقب الدوري")
with db() as c:
    check("لا مشكلات في المخزون مقابل مستنداته",
          health.check_stock_docs(c) == [])
_dup = False
try:
    with db() as c:
        c.execute("INSERT INTO work_orders(work_order_no,gross_weight,"
                  "stones_weight,gold_weight,small_stones,big_stones,"
                  "stones_after_discount,standing_gold,discount_rate,"
                  "registered_weight,wage_per_gram,created_by)"
                  " VALUES('5001',1,0,1,0,0,0,1,0,1,0,'t')")
except Exception:                            # noqa: BLE001
    _dup = True
check("القاعدة نفسها ترفض رقم تشغيلٍ مكرّراً لطقمٍ مفرد", _dup)

print("── 10) شاشة «سلامة البيانات»")
from models import stock_guard as _sg  # noqa: E402
with db() as c:
    _sg._set(c, "bulk_fix_at", "2999-01-01 00:00:00")
    rep = _sg.report(c)
check("التقرير يحمل الدفعات والأرقام المكرّرة وتعديلات النواعم السابقة",
      rep["batches"] == [] and rep["duplicates"] == []
      and len(rep["bulk_suspect"]) >= 2
      and all(x["doc"] for x in rep["bulk_suspect"]), rep["bulk_suspect"][:2])
from PyQt5 import QtWidgets  # noqa: E402
app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
import ui.reports.integrity_screen as _isc  # noqa: E402
_isc.err = lambda *a, **k: (_ for _ in ()).throw(RuntimeError(a[1]))
scr = None
for cls in [getattr(_isc, n) for n in dir(_isc)]:
    if isinstance(cls, type) and hasattr(cls, "load_stock"):
        try:
            scr = cls({"username": "t", "role": "admin"})
        except TypeError:
            scr = cls()
        break
scr.load_stock()
check("والشاشة تعرضها بلا خطأ (تعديلات النواعم السابقة للمراجعة)",
      "قبل إصلاح 5.12.63" in scr.stock_dups.text()
      and "تعديل نواعم" in scr.stock_state.text(), scr.stock_dups.text()[:120])

print(f"\nالنتيجة: {len(OK)} ✔   {len(BAD)} ✘")
sys.exit(1 if BAD else 0)
