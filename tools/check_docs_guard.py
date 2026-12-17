"""الفواتير والسندات: الورقة = القيد (5.12.64).

    python3 tools/check_docs_guard.py

كفحص دفعات التوريد (5.12.63): بيعٌ ومرتجعٌ وسند قبضٍ وصرف — إنشاءً وتعديلاً
وحذفاً، بأطقمٍ مفردة و00010 مكرّراً وسطر وزنٍ ومن صندوق الكسر وبأعيرةٍ ونقد —
ثم يُفحص أن كل مستندٍ يطابق قيده (`doc_check`) وأن حساب النواعم = بطاقاته،
وأن الحارس يرفض أي فرقٍ جديد بين الورقة والقيد.
"""
import os
import pathlib
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
T = pathlib.Path(tempfile.mkdtemp(prefix="docs_guard_"))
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
from models import (inventory as inv, italian, entities, invoices,  # noqa: E402
                    vouchers, doc_check, doc_delete)
from models.accounts import acc_id  # noqa: E402
from services import karat_view as kv, health  # noqa: E402
kv.reset_cache()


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




def bal(code):
    with db() as c:
        return c.execute(
            "SELECT ROUND(COALESCE(SUM(l.gold_debit-l.gold_credit),0),3),"
            " ROUND(COALESCE(SUM(l.cash_debit-l.cash_credit),0),2)"
            " FROM journal_lines l JOIN journal_entries e ON e.id=l.entry_id"
            " AND e.is_deleted=0 WHERE l.account_id=?",
            (acc_id(c, code),)).fetchone()[:]


def ebal(eid):
    with db() as c:
        a = entities.get_entity(c, eid)["account_id"]
        return c.execute(
            "SELECT ROUND(COALESCE(SUM(l.gold_debit-l.gold_credit),0),3),"
            " ROUND(COALESCE(SUM(l.cash_debit-l.cash_credit),0),2)"
            " FROM journal_lines l JOIN journal_entries e ON e.id=l.entry_id"
            " AND e.is_deleted=0 WHERE l.account_id=?", (a,)).fetchone()[:]


def clean():
    with db() as c:
        m = doc_check.mismatches(c)
        st = italian.statement(c)
    return (not m and abs(st["gap"]) < 0.001
            and abs(st["card_total"] - bal("1210")[0]) < 0.001), m


def cart_of(iid):
    with db() as c:
        # كما تبنيها الشاشة: الأجر المحفوظ يُرسل `wage_override`
        return [{"work_order_id": r[0], "weight": r[1], "wage_override": r[2]}
                for r in c.execute(
                    "SELECT work_order_id, registered_weight, wage_per_gram"
                    " FROM invoice_items WHERE invoice_id=? ORDER BY id",
                    (iid,))]


D = "2026-12-10"


def row(no, g, k=18):
    return {"wo_no": no, "gold": g, "small_stones": 0, "big_stones": 0,
            "discount_rate": 0.5, "wage_per_gram": 20, "karat": k}


with db() as c:
    inv.create_work_orders_batch(c, [row("00010", 200), row("6001", 30),
                                     row("6002", 40), row("6003", 25),
                                     row("6004", 15)], D, "t")
    C = entities.add_entity(c, "عميل أ", "customer", username="t")
    C2 = entities.add_entity(c, "عميل ب", "customer", username="t")
    W = {r["work_order_no"]: r["id"] for r in c.execute(
        "SELECT id, work_order_no FROM work_orders")}

print("── 1) فاتورة بيع: طقمان و00010 مرتين (تنقسم فاتورتين: أطقم · ايطالي)")
with db() as c:
    _s1 = invoices.create_sale(
        c, C, [{"work_order_id": W["6001"]}, {"work_order_id": W["6002"]},
               {"work_order_id": W["00010"], "weight": 10},
               {"work_order_id": W["00010"], "weight": 5}], D, "t",
        apply_vat=False)
SID, SIT = _s1["id"], _s1["split"]["id"]
ok, m = clean()
check("المشغول 40 · النواعم 185 · العميل 85 جم و1,700 ريال — والفاتورتان ="
      " قيدهما", bal("1200")[0] == 40.0 and bal("1210")[0] == 185.0
      and ebal(C) == (85.0, 1700.0) and ok, (bal("1200"), bal("1210"),
                                            ebal(C), m))

print("── 2) تعديلهما: حذف طقم · إضافة آخر · الأجر · 00010 من 10 إلى 12")
with db() as c:
    cart = [x for x in cart_of(SID) if x["work_order_id"] != W["6002"]]
    cart.append({"work_order_id": W["6003"]})
    for x in cart:
        x["wage_override"] = 25.0
    invoices.update_invoice(c, SID, cart, "t")
    cart = cart_of(SIT)
    for x in cart:
        if x["weight"] == 10:
            x["weight"] = 12
    invoices.update_invoice(c, SIT, cart, "t")
ok, m = clean()
# أطقم: 30 + 25 = 55 × 25 = 1,375 · ايطالي: 12 + 5 = 17 × 20 = 340
check("المشغول 55 · النواعم 183 · العميل 72 جم و1,715 ريال",
      bal("1200")[0] == 55.0 and bal("1210")[0] == 183.0
      and ebal(C) == (72.0, 1715.0) and ok, (bal("1200"), bal("1210"),
                                            ebal(C), m))
with db() as c:
    invoices.update_invoice(c, SID, cart_of(SID), "t", entity_id=C2,
                            invoice_date="2026-12-11")
ok, m = clean()
check("ونقل فاتورة الأطقم لطرفٍ آخر: ذمّتها تنتقل كلها ولا تتكرّر",
      ebal(C) == (17.0, 340.0) and ebal(C2) == (55.0, 1375.0) and ok,
      (ebal(C), ebal(C2), m))

print("── 3) مرتجع وتعديله (00010 مكرّر)")
with db() as c:
    _r = invoices.create_sale_return(
        c, C2, [{"work_order_id": W["6003"]},
                {"work_order_id": W["00010"], "weight": 7}],
        "2026-12-12", "t", apply_vat=False)
    RID, RIT = _r["id"], _r["split"]["id"]
    cart = cart_of(RIT)
    for x in cart:
        x["weight"] = 3
    cart.append({"work_order_id": W["00010"], "weight": 2})
    invoices.update_invoice(c, RIT, cart, "t")
ok, m = clean()
check("النواعم 183 + 3 + 2 = 188 · المشغول يعود 25 · والمرتجع = قيده",
      bal("1210")[0] == 188.0 and bal("1200")[0] == 80.0 and ok,
      (bal("1210"), bal("1200"), m))

print("── 4) فاتورة بضريبة ثم إلغاؤها بالتعديل · سطر وزن")
with db() as c:
    s4 = invoices.create_sale(c, C, [{"work_order_id": W["6004"],
                                      "wage_per_gram": 30}], D, "t",
                              apply_vat=True)["id"]
    invoices.update_invoice(c, s4, cart_of(s4), "t", apply_vat=False)
    no = inv.next_weight_label(c)
    wo = inv.create_direct_stock(c, no, 33.0, 0, 0, 0.5, 20, D, "t")
    invoices.create_sale(c, C, [{"work_order_id": wo["id"],
                                 "weight": float(wo["registered_weight"])}],
                         D, "t", apply_vat=False)
ok, m = clean()
check("الضريبة أُزيلت من القيد · وسطر الوزن خرج من مخزونه", ok, m)

print("── 5) السندات: أعيرة ونقد · تعديلها · قبضٌ صار صرفاً")
with db() as c:
    VID = vouchers.create_voucher(c, "receipt", D, "t", entity_id=C, rows=[
        {"kind": "gold", "weight": 10, "karat": 21},
        {"kind": "gold", "weight": 5, "karat": 18},
        {"kind": "cash", "amount": 300}])["id"]
ok, m = clean()
check("قبض: الكسر 16.67 مكافئ · الصندوق 300 · والسند = قيده",
      abs(bal("1310")[0] - 16.667) < 0.001 and bal("1400")[1] == 300.0
      and ok, (bal("1310"), m))
with db() as c:
    vouchers.update_voucher(c, VID, "t", entity_id=C, rows=[
        {"kind": "gold", "weight": 12, "karat": 21},
        {"kind": "gold", "weight": 4, "karat": 22},
        {"kind": "cash", "amount": 250}], cash_account_code="1500")
ok, m = clean()
check("تعديله: الكسر 18.89 · النقد انتقل للبنك 250 · والصندوق صفر",
      abs(bal("1310")[0] - 18.889) < 0.001 and bal("1400")[1] == 0.0
      and bal("1500")[1] == 250.0 and ok, (bal("1310"), bal("1500"), m))
with db() as c:
    vouchers.update_voucher(c, VID, "t", kind="payment", entity_id=C, rows=[
        {"kind": "gold", "weight": 3, "karat": 24},
        {"kind": "cash", "amount": 100}])
    from models.inventory import scrap_actuals
    sa = scrap_actuals(c)
ok, m = clean()
check("قبضٌ صار صرفاً: يخرج 3 جم عيار 24 من صندوقه و100 من البنك",
      bal("1310")[0] == -4.0 and bal("1500")[1] == -100.0
      and sa[24] == -3.0 and sa[21] == 0.0 and ok, (bal("1310"), sa, m))

print("── 6) البيع من صندوق الكسر بعياره · والحذف")
with db() as c:
    vouchers.create_voucher(c, "receipt", D, "t", entity_id=C2, rows=[
        {"kind": "gold", "weight": 21, "karat": 21}])
    inv.create_work_orders_batch(c, [row("6101", 7)], D, "t",
                                 dest_account_id=acc_id(c, "1310"),
                                 scrap_karat=21)
    w2 = c.execute("SELECT id FROM work_orders WHERE work_order_no='6101'"
                   ).fetchone()[0]
    invoices.create_sale(c, C, [{"work_order_id": w2}], D, "t",
                         apply_vat=False)
    sa = scrap_actuals(c)
ok, m = clean()
check("صندوق عيار 21: +21 ثم +6 بالتوريد ثم −6 بالبيع = 21",
      sa[21] == 21.0 and ok, (sa, m))
for q in (f"SELECT entry_id FROM invoices WHERE id={RIT}",
          f"SELECT entry_id FROM vouchers WHERE id={VID}"):
    with db() as c:
        eid = c.execute(q).fetchone()[0]
    doc_delete.delete_document(eid, "t")
with db() as c:
    sa = scrap_actuals(c)
ok, m = clean()
check("حذف مرتجع الإيطالي والسند يعكسهما كاملاً (النواعم 183 · صندوق 24"
      " صفر)", bal("1210")[0] == 183.0 and sa[24] == 0.0 and ok,
      (bal("1210"), sa, m))

print("── 7) الحارس: فرقٌ بين الورقة والقيد مرفوض")
for label, sql in (
        ("بند فاتورة يتغيّر وزنه وحده",
         f"UPDATE invoice_items SET registered_weight=registered_weight+4"
         f" WHERE invoice_id={SID} AND work_order_id={W['6001']}"),
        ("سطر قيد الفاتورة يتغيّر وحده",
         f"UPDATE journal_lines SET cash_debit=cash_debit+50 WHERE entry_id="
         f"(SELECT entry_id FROM invoices WHERE id={SID}) AND cash_debit>0"),
        ("سطر سند يتغيّر وحده",
         "UPDATE voucher_lines SET gold_weight=gold_weight+2 WHERE id="
         "(SELECT MAX(id) FROM voucher_lines WHERE line_kind='gold')")):
    _err = ""
    try:
        with db() as c:
            c.execute(sql)
    except Exception as e:                   # noqa: BLE001
        _err = str(e)
    ok, m = clean()
    check(f"{label} ⇒ مرفوض ولا يُحفظ منه شيء",
          "رُفضت" in _err and ok, _err[:140])

print("── 8) المراقب الدوري وشاشة «سلامة البيانات»")
from services import health  # noqa: E402
from models import stock_guard as _sg  # noqa: E402
with db() as c:
    check("لا مشكلات في المستندات", health.check_stock_docs(c) == [])
    rep = _sg.report(c)
check("التقرير يحمل المستندات (فارغةً لأنها سليمة)", rep.get("docs") == [])
with db() as c:
    with _sg.allow("بيانات قديمة مصطنعة للفحص", c):
        c.execute("UPDATE invoices SET total_wages=total_wages+9 WHERE id=?",
                  (SID,))
with db() as c:
    probs = health.check_stock_docs(c)
    rep = _sg.report(c)
check("فاتورةٌ قديمة تخالف قيدها: تنبيهٌ دوري وتظهر في التقرير",
      any("يخالف قيدُه" in p for p in probs)
      and any(d["id"] == SID for d in rep["docs"]), probs)
with db() as c:
    _cart = cart_of(SID)
    for x in _cart:
        x["wage_override"] = 26.0
    invoices.update_invoice(c, SID, _cart, "t")
with db() as c:
    check("وتعديلها مرةً أخرى يُصلحها ويخرجها من القائمة",
          health.check_stock_docs(c) == [] and _sg.report(c)["docs"] == [])

print(f"\nالنتيجة: {len(OK)} ✔   {len(BAD)} ✘")
sys.exit(1 if BAD else 0)
