"""التسكير والتحويلات والقيد اليومي: الورقة = القيد (5.12.65).

    python3 tools/check_fix_journal_guard.py

كفحص المبيعات والسندات (5.12.64): التسكير بأنواعه الخمسة (ذهب · نقد · بسعر
· مشتريات · مبيعات) إنشاءً وتعديلاً ونقلاً وحذفاً، والتحويلات كلها (نقل
المستند · تحويل الفاتورة والسند · عكس النوع · الدمج · البيع من مرتجع)،
والقيد اليومي بعيارٍ على صندوق الكسر — ثم يُفحص أن كل مستندٍ يطابق قيده
وأن صندوق كل عيار يحمل وزنه الفعلي، وأن الحارس يرفض أي فرقٍ جديد.
"""
import os
import pathlib
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
T = pathlib.Path(tempfile.mkdtemp(prefix="fix_jr_guard_"))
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
                    vouchers, doc_check, doc_delete, fixing, doc_transfer,
                    operations as ops, journal, editing, reversal)
from models import stock_guard as sg  # noqa: E402
from models.accounts import acc_id  # noqa: E402
from services import karat_view as kv, health  # noqa: E402
from services.accounting_engine import post_entry  # noqa: E402
kv.reset_cache()
D = "2026-12-10"


def _bal(c, a):
    return tuple(c.execute(
        "SELECT ROUND(COALESCE(SUM(l.gold_debit-l.gold_credit),0),3),"
        " ROUND(COALESCE(SUM(l.cash_debit-l.cash_credit),0),2)"
        " FROM journal_lines l JOIN journal_entries e ON e.id=l.entry_id"
        " AND e.is_deleted=0 WHERE l.account_id=?", (a,)).fetchone())


def bal(code):
    with db() as c:
        return _bal(c, acc_id(c, code))


def ebal(eid):
    with db() as c:
        return _bal(c, entities.get_entity(c, eid)["account_id"])


def scrap():
    with db() as c:
        return {k: v for k, v in inv.scrap_actuals(c).items() if v}


def clean():
    """(سليم؟، المخالفات) — المستندات كلها = قيودها، والنواعم = بطاقاتها."""
    with db() as c:
        m = doc_check.mismatches(c)
        st = italian.statement(c)
        mm = inv.batch_mismatches(c)
    return (not m and not mm and abs(st["gap"]) < 0.001
            and abs(st["card_total"] - bal("1210")[0]) < 0.001), m


def row(no, g):
    return {"wo_no": no, "gold": g, "small_stones": 0, "big_stones": 0,
            "discount_rate": 0.5, "wage_per_gram": 20, "karat": 18}


with db() as c:
    inv.create_work_orders_batch(
        c, [row("00010", 200)] + [row(f"700{i}", 10 + i) for i in range(1, 9)],
        D, "t")
    C1 = entities.add_entity(c, "عميل أ", "customer", username="t")
    C2 = entities.add_entity(c, "عميل ب", "customer", username="t")
    C3 = entities.add_entity(c, "عميل ج", "customer", username="t")
    W = {r["work_order_no"]: r["id"] for r in c.execute(
        "SELECT id, work_order_no FROM work_orders")}
    A1 = entities.get_entity(c, C1)["account_id"]
    A2 = entities.get_entity(c, C2)["account_id"]
    SCR = acc_id(c, "1310")

# ══════════════════════════════════════════════════════════════════
print("── 1) التسكير بأنواعه الخمسة وبأعيرة")
F = {}
for kind, ent, w, price, k, wr in (
        ("gold", C1, 7, 0, 21, None), ("cash", C1, 10, 300, 18, None),
        ("both", C2, 5, 310, 22, None), ("buy", C1, 20, 290, 24, 12),
        ("sell", C2, 15, 295, 18, 9)):
    with db() as c:
        F[kind] = fixing.create_fixing(
            c, ent, round(w * k / 18, 3), price, D, "t", kind=kind, karat=k,
            orig_weight=w, wage_rate=wr)["id"]
ok, m = clean()
# أ: −8.167 (ذهب 7×21) · +3,000 (نقد) · +26.667 و−8,053.33 (مشتريات 24 بأجور)
check("أ = 18.50 جم و−5,053.33 ريال · ب = −21.11 جم و6,454.44 ريال · وكل"
      " تسكير = قيده", ebal(C1) == (18.5, -5053.33)
      and ebal(C2) == (-21.111, 6454.44) and ok, (ebal(C1), ebal(C2), m))
check("مركز التسكير يقابل الطرفين تماماً",
      bal("6100") == (2.611, -1401.11), bal("6100"))


def edit(key, **kw):
    with db() as c:
        o = c.execute("SELECT * FROM fixing_ops WHERE id=?",
                      (F[key],)).fetchone()
        a = dict(entity_id=o["customer_id"], price=o["price"],
                 op_date=o["op_date"], kind=fixing.kind_of(o),
                 karat=o["karat"], orig_weight=o["orig_weight"],
                 wage_rate=o["wage_rate"])
        a.update(kw)
        weight = round(float(a["orig_weight"]) * int(a["karat"]) / 18, 3)
        F[key] = fixing.edit_fixing(
            c, F[key], "t", a.pop("entity_id"), weight, a.pop("price"),
            a.pop("op_date"), **a)["id"]


print("── 2) تعديل التسكير: النوع · الطرف · العيار · الأجور")
edit("gold", kind="buy", entity_id=C2, karat=22, price=300, wage_rate=5)
edit("buy", wage_rate=0)
edit("sell", orig_weight=9, karat=21)
edit("cash", kind="both")
ok, m = clean()
with db() as c:
    nos = c.execute("SELECT op_no FROM fixing_ops WHERE is_deleted=0"
                    " ORDER BY op_no").fetchall()
    dup = c.execute("SELECT COUNT(*) FROM (SELECT op_no FROM fixing_ops"
                    " WHERE is_deleted=0 GROUP BY op_no HAVING COUNT(*)>1)"
                    ).fetchone()[0]
check("كل تعديل = قيده · الأرقام نفسها F-00001..F-00005 بلا تكرار",
      ok and dup == 0 and [r[0] for r in nos] ==
      [f"F-0000{i}" for i in range(1, 6)], ([r[0] for r in nos], m))

print("── 3) نقل التسكير لطرفٍ آخر · وحذفه")
before = ebal(C2)
with db() as c:
    doc_transfer.transfer(c, "fixing_ops", F["sell"], C3, "t")
ok, m = clean()
check("مبيعات التسكير انتقلت كلها إلى ج (−10.50 جم و3,192 ريال)",
      ebal(C3) == (-10.5, 3192.0) and ok, (ebal(C3), m))
with db() as c:
    eid = c.execute("SELECT entry_id FROM fixing_ops WHERE id=?",
                    (F["both"],)).fetchone()[0]
doc_delete.delete_document(eid, "t")
ok, m = clean()
with db() as c:
    gone = c.execute("SELECT is_deleted FROM fixing_ops WHERE id=?",
                     (F["both"],)).fetchone()[0]
check("حذف التسكير يعكس قيده ويُلغي ورقته", gone == 1 and ok, m)

# ══════════════════════════════════════════════════════════════════
print("── 4) التحويلات: نقل المستند · تحويل الفاتورة · عكس النوع · الدمج")
with db() as c:
    s1 = invoices.create_sale(
        c, C1, [{"work_order_id": W["7001"]}, {"work_order_id": W["7002"]},
                {"work_order_id": W["00010"], "weight": 10}], D, "t",
        apply_vat=False)
c1_0 = ebal(C1)
with db() as c:
    doc_transfer.transfer(c, "invoices", s1["id"], C2, "t")
    doc_transfer.transfer(c, "invoices", s1["split"]["id"], C2, "t")
ok, m = clean()
check("نقل فاتورتي الأطقم والايطالي: الذمّة كلها تنتقل والمستندان = قيدهما",
      ok and ebal(C1)[0] == round(c1_0[0] - 33.0, 3), (ebal(C1), m))
with db() as c:
    t1 = ops.transfer_invoice(c, s1["id"], C1, "t")
    t2 = ops.transfer_invoice(c, s1["split"]["id"], C1, "t")
ok, m = clean()
check("تحويل الفاتورتين بالعكس والإصدار: الأطقم 1200 = 93 · النواعم 190",
      ok and bal("1200")[0] == 93.0 and bal("1210")[0] == 190.0,
      (bal("1200"), bal("1210"), m))
with db() as c:
    ops.flip_invoice(c, t1["new_id"], C1, "t")
    ops.flip_invoice_kind(c, t2["new_id"], "t")
    a = invoices.create_sale(c, C3, [{"work_order_id": W["7003"]}], D, "t",
                             apply_vat=False)
    b = invoices.create_sale(c, C3, [{"work_order_id": W["7004"]},
                                     {"work_order_id": W["7005"]}], D, "t",
                             apply_vat=False)
    ops.merge_invoices(c, [a["id"], b["id"]], "t")
    r = invoices.create_sale_return(c, C3, [{"work_order_id": W["7003"]}],
                                    D, "t", apply_vat=False)
    ops.resell_return(c, r["id"], C1, "t")
    keep = c.execute("SELECT id FROM invoices WHERE customer_id=? AND"
                     " is_deleted=0 AND kind='sale' ORDER BY id DESC",
                     (C3,)).fetchone()[0]
    ops.edit_invoice_items(c, keep, [{"work_order_id": W["7006"]},
                                     {"work_order_id": W["7004"]}], "t")
ok, m = clean()
check("عكس النوع · الدمج · البيع من مرتجع · تعديل البنود: كلها = قيودها",
      ok, m)

print("── 5) تحويل السند بأعيرة صندوق الكسر")
with db() as c:
    v1 = vouchers.create_voucher(c, "receipt", D, "t", entity_id=C1, rows=[
        {"kind": "gold", "weight": 10, "karat": 21},
        {"kind": "gold", "weight": 4, "karat": 24},
        {"kind": "cash", "amount": 500}])["id"]
    doc_transfer.transfer(c, "vouchers", v1, C2, "t")
    v2 = ops.transfer_voucher(c, v1, C1, "t")["new_id"]
ok, m = clean()
check("الصندوقان 21 = 10 و24 = 4 بعد النقل والتحويل · والسندات = قيودها",
      scrap() == {21: 10.0, 24: 4.0} and ok, (scrap(), m))
with db() as c:
    ops.flip_voucher(c, v2, C2, "t")
ok, m = clean()
check("وعكس نوعه يُخرجهما من صندوقيهما", scrap() == {} and ok, (scrap(), m))

# ══════════════════════════════════════════════════════════════════
print("── 6) القيد اليومي بعيارٍ على صندوق الكسر")


def je(desc, lines, k):
    with db() as c:
        return journal.manual_entry(c, D, desc, lines, "t", karat=k)


def gl(acc, w, side):
    return {"account_id": acc, f"gold_{side}": w}


w21 = round(10 * 21 / 18, 3)
J1 = je("تحويل ذهب", [gl(A1, w21, "debit"), gl(A2, w21, "credit")], 21)
J2 = je("كسر من أ", [gl(SCR, w21, "debit"), gl(A1, w21, "credit")], 21)
ok, m = clean()
check("10 جم عيار 21 في الصندوق تظهر في صندوق 21 (لا 11.67 في صندوق 18)",
      scrap() == {21: 10.0} and ok, (scrap(), m))
with db() as c:
    J1b = editing.repost_manual(c, J1, D, "تحويل معدّل",
                                [gl(A1, round(8 * 22 / 18, 3), "debit"),
                                 gl(A2, round(8 * 22 / 18, 3), "credit")],
                                "t", karat=22)
    k1 = journal.entry_karat(c, J1b)
check("تعديل قيدٍ لا يمسّ الصندوق: عياره ينتقل والصندوق كما هو",
      k1 == 22 and scrap() == {21: 10.0}, (k1, scrap()))
with db() as c:
    J2b = editing.repost_manual(c, J2, D, "كسر معدّل",
                                [gl(SCR, round(6 * 22 / 18, 3), "debit"),
                                 gl(A1, round(6 * 22 / 18, 3), "credit")],
                                "t", karat=22)
ok, m = clean()
check("تعديله إلى 6 جم عيار 22: يخرج من 21 ويدخل 22 بلا تكرار",
      scrap() == {22: 6.0} and ok, (scrap(), m))
J3 = je("كسر 24", [gl(SCR, round(5 * 24 / 18, 3), "debit"),
                   gl(A2, round(5 * 24 / 18, 3), "credit")], 24)
with db() as c:
    reversal.reverse(c, J3, "t")
ok, m = clean()
check("عكس القيد بقيدٍ مقابل يُخرج الـ5 جم من صندوق 24",
      scrap() == {22: 6.0} and ok, (scrap(), m))
doc_delete.delete_document(J2b, "t")
ok, m = clean()
check("حذف القيد يُخرجه من صندوق عياره", scrap() == {} and ok, (scrap(), m))
J4 = je("كسر 21", [gl(SCR, w21, "debit"), gl(A1, w21, "credit")], 21)
with db() as c:
    st = inv.scrap_karat_statement(c, 21)
check("كشف صندوق 21 يربط الحركة بقيدها (رقمه ونوعه)",
      any(r["op"] == "قيد يومي" and r["inw"] == 10.0 and r["eid"] == J4
          for r in st["rows"]), [(r["doc_no"], r["op"]) for r in st["rows"]])
J5 = je("بلا صندوق", [gl(A1, 3, "debit"), gl(A2, 3, "credit")], 18)
with db() as c:
    n5 = c.execute("SELECT COUNT(*) FROM scrap_moves WHERE ref_table="
                   "'journal_entries' AND ref_id=?", (J5,)).fetchone()[0]
check("قيدٌ لا يمسّ الصندوق لا يكتب حركة عيار", n5 == 0, n5)

print("── 7) قيود 5.12.59–5.12.64 على الصندوق بلا حركة عيار: تُستكمل مرةً")
with db() as c:
    with sg.allow("قيدٌ قديم مصطنع للفحص", c):
        old = post_entry(c, D, "كسر قديم", [gl(SCR, round(3 * 22 / 18, 3),
                                                "debit"),
                                             gl(A2, round(3 * 22 / 18, 3),
                                                "credit")],
                         source_table="manual", username="t", note="قديم")
        journal.set_entry_karat(c, old, 22)
with db() as c:
    bad = doc_check.manual_problems(c, old)
    s_before = inv.scrap_actuals(c)
check("قبل الاستكمال: يظهر في صندوق 18 ويُكشف مخالفاً",
      bool(bad) and abs(s_before[18] - 3.667) < 0.001, (bad, s_before))
with db() as c:
    n = journal.backfill_scrap_moves(c)
    n2 = journal.backfill_scrap_moves(c)
ok, m = clean()
check("الاستكمال: 3 جم في صندوق 22 · ومرةً واحدة لا تتكرّر",
      n == 1 and n2 == 0 and scrap() == {21: 10.0, 22: 3.0} and ok,
      (n, n2, scrap(), m))

# ══════════════════════════════════════════════════════════════════
print("── 8) الحارس: فرقٌ بين الورقة والقيد مرفوض")
for label, sql in (
        ("وزن التسكير يتغيّر وحده",
         "UPDATE fixing_ops SET weight=weight+1 WHERE id=(SELECT MAX(id)"
         " FROM fixing_ops WHERE is_deleted=0)"),
        ("سطر الطرف في قيد التسكير يتغيّر وحده",
         f"UPDATE journal_lines SET cash_debit=cash_debit+10 WHERE entry_id="
         f"(SELECT entry_id FROM fixing_ops WHERE id={F['sell']})"
         " AND cash_debit>0"),
        ("مركز التسكير يُستبدل بحسابٍ آخر", "BRIDGE_SWAP"),
        ("حركة صندوق عيار لقيدٍ يومي تتغيّر وحدها",
         "UPDATE scrap_moves SET actual_delta=actual_delta+1 WHERE"
         " ref_table='journal_entries' AND is_deleted=0"),
        ("عيار حركة سندٍ في الصندوق يتغيّر وحده",
         "UPDATE scrap_moves SET karat=22 WHERE ref_table='vouchers'"
         " AND is_deleted=0 AND karat=21"),
        ("قيدٌ يومي يمسّ الصندوق ثم تُمحى حركته",
         f"DELETE FROM scrap_moves WHERE ref_table='journal_entries'"
         f" AND ref_id={J4}")):
    if sql == "BRIDGE_SWAP":
        with db() as c:
            bridge = acc_id(c, "6100")
            other = acc_id(c, "1400")
        sql = (f"UPDATE journal_lines SET account_id={other} WHERE"
               f" account_id={bridge} AND entry_id=(SELECT entry_id FROM"
               f" fixing_ops WHERE id={F['buy']})")
    _err = ""
    try:
        with db() as c:
            c.execute(sql)
    except Exception as e:                   # noqa: BLE001
        _err = str(e)
    ok, m = clean()
    check(f"{label} ⇒ مرفوض ولا يُحفظ منه شيء",
          "رُفضت" in _err and ok, _err[:160] or m)

print("── 9) المراقب الدوري وشاشة «سلامة البيانات»")
with db() as c:
    check("لا مشكلات في المستندات", health.check_stock_docs(c) == [])
with db() as c:
    with sg.allow("تسكيرٌ قديم مصطنع للفحص", c):
        c.execute("UPDATE fixing_ops SET amount=amount+50 WHERE id=?",
                  (F["buy"],))
with db() as c:
    probs = health.check_stock_docs(c)
    rep = sg.report(c)
    legacy = sg._doc_legacy(c)
check("تسكيرٌ يخالف قيده: تنبيهٌ دوري ويظهر في التقرير ويُعتمد قديماً",
      any("تسكير" in p for p in probs)
      and any(d["table"] == "fixing_ops" and d["id"] == F["buy"]
              for d in rep["docs"]) and f"fx:{F['buy']}" in legacy,
      (probs, legacy))
with db() as c:
    nb = c.execute("SELECT customer_id FROM fixing_ops WHERE id=?",
                   (F["buy"],)).fetchone()[0]
    doc_transfer.transfer(c, "fixing_ops", F["buy"], C3 if nb != C3 else C1,
                          "t")
check("والقديم لا يعطّل العمل عليه (نُقل لطرفٍ آخر)", True)
edit("buy")
with db() as c:
    check("وتعديله يُصلحه ويخرجه من القائمة",
          health.check_stock_docs(c) == [] and sg.report(c)["docs"] == []
          and f"fx:{F['buy']}" not in sg._doc_legacy(c))

print("── 10) الإقلاع على قاعدة 5.12.64: التسكير المخالف يُعتمد قديماً")
with db() as c:
    with sg.allow("بيانات قديمة", c):
        c.execute("UPDATE fixing_ops SET amount=amount+7 WHERE id=?",
                  (F["gold"],))
        c.execute("DELETE FROM stock_guard_state WHERE key IN"
                  " ('doc_bad_65')")
        c.execute("UPDATE stock_guard_state SET val='[]' WHERE"
                  " key='doc_bad'")
with db() as c:
    sg.init(c)
    leg = sg._doc_legacy(c)
check("init يضيف التسكير المخالف لخطّ الأساس", f"fx:{F['gold']}" in leg, leg)

print(f"\nالنتيجة: {len(OK)} ✔   {len(BAD)} ✘")
sys.exit(1 if BAD else 0)
