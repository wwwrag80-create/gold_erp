"""«الجهة / الحساب المقابل» في كشف الحساب (5.12.144).

    python3 tools/check_counter_account.py [مجلد_الصور]

فاتورة مشترياتٍ على «الذهب المشغول» كانت تُظهر في كشف المورد «مشتريات
الأطقم» لا الحساب المختار — والبيع يُظهر حسابه. فالقاعدة واحدة: مقابل
الفاتورة في كشف طرفها **الحساب الذي دخله الذهب أو خرج منه**، والمختار في
الشاشة أولاً. ويُفحص من الشاشة نفسها ومن كل طريقٍ آخر: المشتريات ومرتجعها،
والبيع ومرتجعه، والضريبية والعادية (وزناً وبالريال) وإشعارها، وتعديل الحساب
بعد الترحيل، والمشتريات النقدية بضريبة، والسندات — وفي الكشف والطباعة
ورابط المدير و«تفصيل الحركة»، وبلا أي تغييرٍ في القيود والأرصدة.
"""
import datetime
import os
import pathlib
import re
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
T = tempfile.mkdtemp(prefix="counter_")
os.environ["GOLD_ERP_DATA_DIR"] = os.environ["JADEITE_DATA_DIR"] = T
import config  # noqa: E402

config.DB_PATH = pathlib.Path(T) / "t.db"
from PyQt5 import QtWidgets  # noqa: E402

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
import main  # noqa: E402

for _l, _f in main.prepare_steps():
    _f()
from database.database import db  # noqa: E402
from models import (coa, customer_board, doc_check, inventory,  # noqa: E402
                    invoices, journal, purchases, set_purchases as sp,
                    tax_free as tf, tax_invoices as tx, vouchers)
from models.accounts import acc_id  # noqa: E402
from models.entities import add_entity, get_entity  # noqa: E402
import services.invoice_share as ish  # noqa: E402
from services import manager_web, print_manager  # noqa: E402
import ui.purchase_invoices_screen as pis  # noqa: E402
import ui.sales_screen as ss  # noqa: E402

ish.ensure_published = lambda *a, **k: None
ERR, OK, BAD, CONFIRM = [], [], [], []
ss.confirm_post = lambda s, t, *a, **k: CONFIRM.append(t) or True
ss.ask = lambda *a, **k: True
ss.err = lambda w, e, *a, **k: ERR.append(str(e))
ss.info = ss.posted = lambda *a, **k: None
USER = {"id": 1, "username": "admin", "full_name": "م", "role": "admin",
        "role_local": "accountant"}
D = datetime.date.today().isoformat()
BUY, RET = "sale_return", "sale"
WORKED, SHOW = "الذهب المشغول", "مخزن المعرض"
# لا اسمَ حسابِ إيرادٍ أو مشترياتٍ أو تسكيرٍ مقابل فاتورةٍ فيها ذهب
TECH = ("مشتريات", "مردودات", "المبيعات الضريبية", "إيرادات", "مركز التسكير",
        "ضريبة", "المستلم", "المسلَّم")


def check(name, cond, info=""):
    (OK if cond else BAD).append(name)
    print(("  ✔ " if cond else "  ✘ ") + name + ("" if cond else f"  [{info}]"))


def names(ent=None, account=None, op=None):
    """[(العملية، المقابل)] في كشف جهةٍ أو حساب."""
    with db(readonly=True) as c:
        a = account or get_entity(c, ent)["account_id"]
        return [(r["op"], r["name"]) for r in journal.statement(c, a)
                if r["eid"] and (op is None or r["op"] == op)]


def last(ent):
    return names(ent)[-1]


def pick(cb, v):
    i = cb.findData(v)
    assert i >= 0, v
    cb.setCurrentIndex(i)


with db() as c:
    S = add_entity(c, "مورد الأطقم", "supplier", username="t",
                   vat_number="300000000000003")
    A = add_entity(c, "عميل البيع", "customer", username="t",
                   vat_number="311111111111113")
    X = coa.add_sub_account(c, acc_id(c, invoices.GOLD_GROUP), SHOW, "t")["id"]
    G = acc_id(c, "1200")
    inventory.create_work_orders_batch(c, [
        {"wo_no": n, "gold": g, "small_stones": 0, "big_stones": 0,
         "wage_per_gram": 10}
        for n, g in (("V1", 30), ("V2", 40), ("V3", 20), ("V4", 15),
                     ("00010", 100))], D, "t")
    W = {r[1]: r[0] for r in c.execute(
        "SELECT id, work_order_no FROM work_orders")}


def fill(scr, kind, ent, acc, lines, vat=False):
    """فاتورةٌ من الشاشة كما يكتبها المستخدم."""
    ERR.clear()
    if scr.editing_id is not None:
        scr.cancel_edit()
    scr.refresh()
    scr.clear_items()
    pick(scr.kind, kind)
    pick(scr.customer, ent)
    pick(scr.source, acc)
    scr.vat_check.setChecked(vat)
    for no, w in lines:
        scr._clear_entry()
        scr.barcode.setText(no)
        scr._wo_lookup()
        if w:
            scr.line_reg.setValue(w)
        scr.line_wage.setValue(10)
        scr.add_item()
    scr.save()
    with db(readonly=True) as cc:
        return cc.execute("SELECT MAX(id) FROM invoices").fetchone()[0]


P, V = pis.PurchaseInvoicesScreen(USER), ss.SalesScreen(USER)

print("── 1) من شاشة المشتريات: المقابل هو الحساب المختار")
i1 = fill(P, BUY, S, G, [("N1", 10)])
check("فاتورة مشتريات على الذهب المشغول ← «الذهب المشغول»",
      not ERR and last(S) == ("مشتريات", WORKED), (ERR, last(S)))
i2 = fill(P, BUY, S, X, [("N2", 12), ("N3", 8)], vat=True)
check("وعلى حسابٍ آخر اخترتَه (وبضريبة) ← اسمه", not ERR
      and last(S) == ("مشتريات", SHOW), (ERR, last(S)))
i3 = fill(P, RET, S, X, [("N3", 0)])
check("مرتجع المشتريات ← الحساب الذي خرج منه", not ERR
      and last(S) == ("مرتجع مشتريات", SHOW), (ERR, last(S)))
fill(P, BUY, S, X, [("N4", 5), ("00010", 7)])
check("طقمٌ ورقمٌ تجميعي: لكل فاتورةٍ حسابها", not ERR and
      {n for _o, n in names(S)[-2:]} == {SHOW, "ايطالي / نواعم"},
      (ERR, names(S)[-2:]))
check("كشف الحساب المختار نفسه يُظهر المورد",
      all(n == "مورد الأطقم" for _o, n in names(account=X)),
      names(account=X))

print("── 2) تعديل الحساب بعد الترحيل")
P.load_invoice(i1) if hasattr(P, "load_invoice") else P.edit_invoice(i1)
pick(P.source, X)
ERR.clear()
P.save()
row = [n for o, n in names(S) if o == "مشتريات"][0]
check("تغيّر الحساب في الشاشة ⇒ تغيّر في الكشف", not ERR and row == SHOW,
      (ERR, row))

print("── 3) فاتورةٌ أطقمها من حسابين")
with db() as c:
    n5 = inventory.create_return_stub(c, "N5", 6, 0, 0, .5, 5, "t")["id"]
    invoices.create_sale(c, A, [{"work_order_id": W["V1"]}], D, "t")
    invoices.create_purchase(c, S, [
        {"work_order_id": W["V1"], "wage_override": 5},
        {"work_order_id": n5, "wage_override": 5}], D, "t",
        source_account_id=X)
check("المختار أولاً ولو سبقه غيره في الأسطر", last(S)[1] == SHOW, last(S))
with db() as c:
    invoices.create_sale(c, A, [{"work_order_id": W["V1"]}], D, "t")
    invoices.create_purchase(c, S, [
        {"work_order_id": W["V1"], "wage_override": 5}], D, "t",
        source_account_id=G)
check("وطقمٌ له حسابه من قبل: يدخل المختار ويُعرض (5.12.145)",
      last(S)[1] == WORKED, last(S))

print("── 4) المبيعات ومرتجعها كما كانت")
fill(V, "sale", A, G, [("V2", 0)])
check("البيع ← الذهب المشغول", not ERR and last(A) == ("مبيعات", WORKED),
      (ERR, last(A)))
fill(V, "sale_return", A, G, [("V2", 0)])
check("ومرتجعه", not ERR and last(A) == ("مرتجع", WORKED), (ERR, last(A)))

print("── 5) الشاشات الضريبية والعادية — وزناً وبالريال")
with db() as c:
    t1 = tx.create_invoice(c, A, [{"work_order_id": W["V3"]}], D, "t", "wage")
    n1 = journal.statement(c, get_entity(c, A)["account_id"])[-1]
    t2 = tx.create_invoice(c, A, [{"work_order_id": W["V4"]}], D, "t",
                           "gram", gold_price=300, price_karat=18)
    n2 = journal.statement(c, get_entity(c, A)["account_id"])[-1]
check("مبيعات ضريبية (الأجور) ← الذهب المشغول", n1["name"] == WORKED, n1)
check("مبيعات ضريبية (بالريال) ← الذهب المشغول", n2["name"] == WORKED, n2)
with db() as c:
    it = c.execute("SELECT id FROM invoice_items WHERE invoice_id=?",
                   (t2["id"],)).fetchone()[0]
    tx.create_credit_note(c, t2["id"], D, [{"item_id": it}], "إرجاع", "t")
    n3 = journal.statement(c, get_entity(c, A)["account_id"])[-1]
check("وإشعارها الدائن", n3["name"] == WORKED
      and "إشعار دائن" in n3["op"], n3)
with db() as c:
    stock = tf.stock_accounts(c)[0]
    for vat, pr in ((True, "wage"), (False, "wage"), (False, "gram")):
        tf.create_sale(c, A, [{"wo_no": "Z", "weight": 3, "karat": 18,
                               "wage": 12, "gold_price": 300}], D, "t", pr,
                       gold_price=300, price_karat=18, vat=vat,
                       account_id=stock["id"])
        sp.create_purchase(c, S, D, f"F{vat}{pr}", [
            {"wo_no": "Z", "registered": 3, "standing": 3, "karat": 18,
             "wage": 5, "gold_price": 300}], "t", pricing=pr, gold_price=300,
            price_karat=18, mode="free", vat=vat,
            dest_account_id=stock["id"])
    want = journal.short_name(stock["code"], stock["name"])
got = [n for _o, n in names(A)[-3:]] + [n for _o, n in names(S)[-3:]]
check(f"الإدخال اليدوي بيعاً وشراءً (ضريبي · عادي · بالريال) ← {want}",
      got == [want] * 6, got)
with db() as c:
    q = sp.create_purchase(c, S, D, "F9", [
        {"wo_no": "T9", "model_no": "", "pieces": 1, "registered": 4,
         "standing": 4, "karat": 18, "wage": 5}], "t", dest_account_id=X)
    ln = sp.returnable(c, q["id"])[0]["line_id"]
    sp.create_return(c, q["id"], D, [{"line_id": ln}], "عيب", "t")
check("مشتريات ضريبية بالأطقم على حسابك المختار ومرتجعها",
      [n for _o, n in names(S)[-2:]] == [SHOW, SHOW], names(S)[-2:])
check("وكشف مخزن الذهب نفسه: صاحب الفاتورة لا «مركز التسكير»",
      not any("التسكير" in n for _o, n in names(account=stock["id"])
              + names(account=G)), names(account=stock["id"]))

print("── 6) المشتريات النقدية والسندات")
with db() as c:
    bank = acc_id(c, "1500")
    purchases.create_purchase(c, "expense", S, "", 100, 15, D, "t",
                              account_code="5830", pay_mode="bank",
                              pay_account_id=bank)
    purchases.create_purchase(c, "expense", S, "", 200, 30, D, "t",
                              supplier_invoice_no="77", account_code="5830")
check("مصروفٌ بضريبة: كشف البنك ← المصروف المختار لا «ضريبة مدخلات»",
      "الصيانة" in names(account=bank)[-1][1], names(account=bank)[-1])
check("وكشف المورد كذلك", "الصيانة" in last(S)[1], last(S))
with db() as c:
    vouchers.create_voucher(c, "payment", D, "t", entity_id=S,
                            gold_weight=2, gold_karat=18, gold_account_id=X)
check("سند صرف ذهبٍ من حسابٍ مختار ← اسمه", last(S)[1] == SHOW, last(S))

print("── 7) لا اسمَ حسابٍ فنيٍّ مقابل فاتورةٍ فيها ذهب — كل الكشوف")
with db(readonly=True) as c:
    bad = []
    for e in (S, A):
        for r in journal.statement(c, get_entity(c, e)["account_id"]):
            if r["src"] in ("invoices", "set_purchases") \
                    and any(t in r["name"] for t in TECH):
                bad.append((r["op"], r["name"]))
    aid = get_entity(c, S)["account_id"]
    html = print_manager._tpl_statement(c, aid, None, None)
    det = customer_board.detail(c, aid, mode=customer_board.BUY,
                                etype="supplier")
    page = manager_web.stmt_page(c, "/m/x", "csrf", {"acc": str(aid)})
    mism = doc_check.mismatches(c)
check("كشفا المورد والعميل", not bad, bad)
page = page if isinstance(page, str) else page["body"]
page = page.decode("utf-8") if isinstance(page, bytes) else page
for t, h in (("طباعة الكشف", html), ("كشف رابط المدير", page)):
    # خلايا الجدول وحدها: القائمة الجانبية فيها اسم شاشة المشتريات الضريبية
    cells = " ".join(re.findall(r"<td[^>]*>(.*?)</td>", h, re.S))
    check(f"{t}: «{SHOW}» و«{WORKED}» ولا «مشتريات الأطقم»",
          SHOW in cells and WORKED in cells and "مشتريات الأطقم" not in cells
          and "المشتريات الضريبية" not in cells)
check("«المبيعات والسداد» — تفصيل الحركة كذلك",
      any(r["name"] == SHOW for r in det["rows"])
      and not any("مشتريات" in r["name"] for r in det["rows"]),
      [r["name"] for r in det["rows"]])
check("القيود لم تتغيّر: كل مستندٍ يطابق قيده", not mism, mism)

print("── 8) أجورٌ فقط: لا حساب ذهبٍ لها فتبقى باسم حسابها")
with db() as c:
    invoices.create_purchase(c, S, [
        {"wage_only": True, "amount": 50, "note": "تلميع"}], D, "t",
        source_account_id=X)
check("فاتورة أجورٍ بلا ذهب", last(S)[1] == "مشتريات الأطقم", last(S))

if len(sys.argv) > 1:
    out = pathlib.Path(sys.argv[1])
    out.mkdir(parents=True, exist_ok=True)
    (out / "stmt.html").write_text(html, encoding="utf-8")
print("\n" + (f"✔ {len(OK)} فحصاً" if not BAD else
              f"✘ {len(BAD)} من {len(OK) + len(BAD)}: {BAD}"))
os._exit(1 if BAD else 0)
