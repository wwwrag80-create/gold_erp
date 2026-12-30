"""المشتريات تدخل **الحساب المختار** دائماً (5.12.145).

    python3 tools/check_purchase_account.py

طلب صاحب النظام: «خله يدخل دائماً في الحساب الذي أختاره». كان الطقم الذي
له حسابٌ من قبل (بِيع ثم اشتُري ثانيةً) يعود إلى حسابه القديم مهما اختير.
يُفحص من الشاشة نفسها ومن الترحيل: الشراء، وتعديل الحساب، وإضافة سطر،
والحذف والاستعادة، والبيع بعده، ومرتجع المشتريات، والرقم التجميعي،
والبيع الجزئي — وبعد كل خطوة: رصيد كل حسابٍ = أوزان الأطقم التي فيه.
"""
import datetime
import os
import pathlib
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
T = tempfile.mkdtemp(prefix="puracc_")
os.environ["GOLD_ERP_DATA_DIR"] = os.environ["JADEITE_DATA_DIR"] = T
import config  # noqa: E402

config.DB_PATH = pathlib.Path(T) / "t.db"
from PyQt5 import QtWidgets  # noqa: E402

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
import main  # noqa: E402

for _l, _f in main.prepare_steps():
    _f()
from database.database import db  # noqa: E402
from models import (coa, doc_check, doc_delete, doc_restore,  # noqa: E402
                    inventory, invoices, journal, stock_home, wo_moves)
from models.accounts import acc_id  # noqa: E402
from models.entities import add_entity, get_entity  # noqa: E402
import services.invoice_share as ish  # noqa: E402
import ui.purchase_invoices_screen as pis  # noqa: E402
import ui.sales_screen as ss  # noqa: E402

ish.ensure_published = lambda *a, **k: None
ERR, OK, BAD = [], [], []
ss.confirm_post = lambda *a, **k: True
ss.ask = lambda *a, **k: True
ss.err = lambda w, e, *a, **k: ERR.append(str(e))
ss.info = ss.posted = lambda *a, **k: None
USER = {"id": 1, "username": "admin", "full_name": "م", "role": "admin",
        "role_local": "accountant"}
D = datetime.date.today().isoformat()
BUY, RET = "sale_return", "sale"


def check(name, cond, info=""):
    (OK if cond else BAD).append(name)
    print(("  ✔ " if cond else "  ✘ ") + name + ("" if cond else f"  [{info}]"))


with db() as c:
    S = add_entity(c, "مورد", "supplier", username="t",
                   vat_number="300000000000003")
    A = add_entity(c, "عميل", "customer", username="t")
    G = acc_id(c, "1200")
    X = coa.add_sub_account(c, acc_id(c, invoices.GOLD_GROUP), "مخزن المعرض",
                            "t")["id"]
    Y = coa.add_sub_account(c, acc_id(c, invoices.GOLD_GROUP), "مخزن الفرع",
                            "t")["id"]
    inventory.create_work_orders_batch(c, [
        {"wo_no": f"V{i}", "gold": 10 + i, "small_stones": 0,
         "big_stones": 0, "wage_per_gram": 10} for i in range(1, 9)]
        + [{"wo_no": "00010", "gold": 100, "small_stones": 0,
            "big_stones": 0, "wage_per_gram": 10}], D, "t")
    W = {r[1]: r[0] for r in c.execute(
        "SELECT id, work_order_no FROM work_orders")}


def bal(c, a):
    r = c.execute(
        "SELECT COALESCE(SUM(gold_debit-gold_credit),0) FROM journal_lines l"
        " JOIN journal_entries e ON e.id=l.entry_id WHERE e.is_deleted=0"
        " AND l.account_id=?", (a,)).fetchone()[0]
    return round(r, 3)


def held(c, a):
    """أوزان الأطقم المفردة الموجودة في الحساب."""
    return round(sum(
        r["w"] for r in c.execute(
            "SELECT COALESCE(remaining_weight, registered_weight) w"
            " FROM work_orders WHERE is_deleted=0 AND is_bulk=0 AND"
            " COALESCE(is_service,0)=0 AND status='in_stock' AND"
            " stock_account_id=?", (a,))), 3)


def books(tag):
    with db(readonly=True) as c:
        d = {a: (bal(c, a), held(c, a)) for a in (G, X, Y)}
        mm = doc_check.mismatches(c)
        tb = c.execute(
            "SELECT ROUND(SUM(gold_debit)-SUM(gold_credit),3),"
            " ROUND(SUM(cash_debit)-SUM(cash_credit),2) FROM journal_lines l"
            " JOIN journal_entries e ON e.id=l.entry_id"
            " WHERE e.is_deleted=0").fetchone()
    check(f"{tag}: رصيد كل حسابٍ = أطقمه، والقيود متوازنة",
          all(abs(b - h) < .01 for b, h in d.values()) and not mm
          and abs(tb[0]) < .001 and abs(tb[1]) < .01, (d, mm, tuple(tb)))


def home(no):
    with db(readonly=True) as c:
        return c.execute("SELECT stock_account_id FROM work_orders WHERE"
                         " id=?", (W[no],)).fetchone()[0]


def sell(no, **k):
    with db() as c:
        return invoices.create_sale(c, A, [dict(work_order_id=W[no], **k)],
                                    D, "t")


def buy(nos, acc, **k):
    with db() as c:
        return invoices.create_purchase(
            c, S, [dict(work_order_id=W[n], wage_override=5, **k)
                   for n in nos], D, "t", source_account_id=acc)


def line_acc(iid):
    with db(readonly=True) as c:
        return {r["account_id"]: round(r["g"], 3) for r in c.execute(
            "SELECT l.account_id, SUM(l.gold_debit-l.gold_credit) g FROM"
            " journal_lines l JOIN invoices i ON i.entry_id=l.entry_id"
            f" WHERE i.id=? AND l.account_id IN ({G},{X},{Y})"
            " GROUP BY 1 HAVING ABS(g)>0.0005", (iid,))}


def pick(cb, v):
    i = cb.findData(v)
    assert i >= 0, v
    cb.setCurrentIndex(i)


P = pis.PurchaseInvoicesScreen(USER)
print("── 1) من الشاشة: طقمٌ بِيع ثم اشتُري ثانيةً")
sell("V1")
ERR.clear()
P.refresh()
P.clear_items()
pick(P.kind, BUY)
pick(P.customer, S)
pick(P.source, X)
P.barcode.setText("V1")
P._wo_lookup()
P.line_wage.setValue(5)
P.add_item()
P.save()
with db(readonly=True) as c:
    i1 = c.execute("SELECT MAX(id) FROM invoices").fetchone()[0]
    st = journal.statement(c, get_entity(c, S)["account_id"])[-1]
check("الذهب دخل الحساب المختار لا القديم",
      not ERR and line_acc(i1) == {X: 11.0}, (ERR, line_acc(i1)))
check("والطقم صار فيه، والكشف يُظهره", home("V1") == X
      and st["name"] == "مخزن المعرض", (home("V1"), st["name"]))
books("بعد الشراء")

print("── 2) تعديل الحساب بعد الترحيل")
P.load_invoice(i1)
pick(P.source, Y)
ERR.clear()
P.save()
check("تعديل الحساب ينقل الطقم والذهب معه", not ERR
      and line_acc(i1) == {Y: 11.0} and home("V1") == Y,
      (ERR, line_acc(i1), home("V1")))
books("بعد تعديل الحساب")
with db() as c:
    stock_home.backfill_items(c)        # ما يفعله الإقلاع
P.load_invoice(i1)
pick(P.source, X)
P.save()
check("وبعد إعادة تشغيل البرنامج كذلك", not ERR
      and line_acc(i1) == {X: 11.0} and home("V1") == X,
      (ERR, line_acc(i1), home("V1")))
books("بعد التعديل الثاني")

print("── 3) إضافة سطرٍ وحذفُه")
sell("V2")
with db() as c:
    its = [dict(r) for r in c.execute(
        "SELECT * FROM invoice_items WHERE invoice_id=?", (i1,))]
    old = [{"item_id": r["id"], "work_order_id": r["work_order_id"],
            "weight": r["registered_weight"], "wage_override": 5}
           for r in its]
    invoices.update_invoice(c, i1, old + [
        {"work_order_id": W["V2"], "wage_override": 5}], "t")
check("السطر المضاف يدخل حساب الفاتورة", home("V2") == X
      and line_acc(i1) == {X: 23.0}, (home("V2"), line_acc(i1)))
books("بعد إضافة سطر")
with db() as c:
    invoices.update_invoice(c, i1, old, "t")
check("وحذفُه يعيد الطقم إلى حسابه السابق", home("V2") == G
      and line_acc(i1) == {X: 11.0}, (home("V2"), line_acc(i1)))
books("بعد حذف السطر")

print("── 4) حذف الفاتورة واستعادتها")
with db() as c:
    e1 = c.execute("SELECT entry_id FROM invoices WHERE id=?",
                   (i1,)).fetchone()[0]
    doc_delete.delete(c, e1, "t")
check("الحذف: الطقم خارجٌ وحسابه حيث كان قبل الشراء", home("V1") == G,
      home("V1"))
books("بعد الحذف")
with db() as c:
    doc_restore.restore(c, e1, "t")
check("الاستعادة: عاد إلى الحساب المختار", home("V1") == X
      and line_acc(i1) == {X: 11.0}, (home("V1"), line_acc(i1)))
books("بعد الاستعادة")
with db() as c:
    doc_delete.delete(c, e1, "t")
with db() as c:
    r = invoices.create_sale_return(c, A, [{"work_order_id": W["V1"]}], D,
                                    "t")
check("ومرتجع بيعه الأول يعود إلى حسابه الأصلي",
      line_acc(r["id"]) == {G: 11.0}, line_acc(r["id"]))
books("بعد المرتجع")

print("── 5) ثم يُباع أو يُرجع من حسابه الجديد")
sell("V3")
i3 = buy(["V3"], X)["id"]
s3 = sell("V3")["id"]
check("بيعه بعد الشراء يخرج من الحساب المختار",
      line_acc(s3) == {X: -13.0}, line_acc(s3))
books("بعد البيع")
with db() as c:
    it = c.execute("SELECT id FROM invoice_items WHERE invoice_id=?",
                   (i3,)).fetchone()[0]
    res = invoices.update_invoice(c, i3, [
        {"item_id": it, "work_order_id": W["V3"], "weight": 13,
         "wage_override": 5}], "t", source_account_id=Y)
check("تعديل حساب شراءٍ بِيع طقمُه: يبقى حيث خرج، ويُقال ذلك",
      line_acc(i3) == {X: 13.0} and any("V3" in n for n in res["notes"]),
      (line_acc(i3), res["notes"]))
books("بعد تعديل حساب المباع")
sell("V4")
buy(["V4"], Y)
with db() as c:
    r = invoices.create_purchase_return(
        c, S, [{"work_order_id": W["V4"], "wage_override": 5}], D, "t",
        source_account_id=G)
check("مرتجع المشتريات يخرج من الحساب الذي فيه الطقم",
      line_acc(r["id"]) == {Y: -14.0}, line_acc(r["id"]))
books("بعد مرتجع المشتريات")

print("── 6) أكثر من طقم، والرقم التجميعي، والبيع الجزئي")
sell("V5")
sell("V6")
with db() as c:
    before = stock_home.italian_account(c)
    ib = bal(c, before)
i5 = buy(["V5", "V6"], Y)["id"]
check("طقمان لهما حسابهما ⇒ المختار", line_acc(i5) == {Y: 31.0},
      line_acc(i5))
with db() as c:
    r = invoices.create_purchase(c, S, [
        {"work_order_id": W["00010"], "weight": 7, "wage_override": 5}], D,
        "t", source_account_id=Y)
    check("الرقم التجميعي كما كان: حسابه هو", bal(c, before) == ib + 7,
          (bal(c, before), ib))
sell("V7", weight=9)
i7 = buy(["V7"], X, weight=9)["id"]
check("بقي منه جزءٌ في الخزنة: يلحق باقيه (الطقم في حسابٍ واحد)",
      home("V7") == G and line_acc(i7) == {G: 9.0}, (home("V7"),
                                                     line_acc(i7)))
books("في الختام")

print("── 7) المبيعات ومرتجعها كما كانت")
s8 = sell("V8")["id"]
with db() as c:
    r = invoices.create_sale_return(c, A, [{"work_order_id": W["V8"]}], D,
                                    "t", source_account_id=X)
check("مرتجع البيع يعود إلى حساب الطقم", line_acc(s8) == {G: -18.0}
      and line_acc(r["id"]) == {G: 18.0}, (line_acc(s8), line_acc(r["id"])))
with db(readonly=True) as c:
    check("ولا سلسلة حركةٍ مكسورة",
          not wo_moves.bad_ids(c, list(W.values())))
books("النهاية")

print("\n" + (f"✔ {len(OK)} فحصاً" if not BAD else
              f"✘ {len(BAD)} من {len(OK) + len(BAD)}: {BAD}"))
os._exit(1 if BAD else 0)
