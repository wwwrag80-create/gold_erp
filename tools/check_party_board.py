# -*- coding: utf-8 -*-
"""«المبيعات والسداد» لكل جهة (5.12.102).

    python3 tools/check_party_board.py [مجلد الصور]

طلب المدير: «تفرز لي خيار فوق أختار الجهة سواء عملاء أو موردين أو جهات جديدة
أخرى سويتها … بدل ما يظهر مبيعات يظهر مشتريات والمرتجعات والسداد اللي سددناهم
أنا، يعني عملية عكسية حسب نشاطهم».

يُفحص بكل مستندٍ يمسّ المورد (رصيد افتتاحي · فاتورة مشتريات ومرتجعها ·
المشتريات الضريبية ومرتجعها · المشتريات التشغيلية · سندا الصرف والقبض ·
التسكير · القيد اليومي · فاتورة بيعٍ له): أن كل رقمٍ في عموده، وأن الباقي هو
رصيد الدفتر معكوساً، وأن تفصيل الحركة = اللوحة، وأن العملاء كما كانوا؛ ثم
الشاشة والقالب ورابط المدير.
"""
import datetime
import os
import pathlib
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
os.environ["JADEITE_DATA_DIR"] = tempfile.mkdtemp(prefix="party_board_")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
SHOTS = sys.argv[1] if len(sys.argv) > 1 else ""
import main  # noqa: E402

for _l, f in main.prepare_steps():
    f()
from PyQt5 import QtWidgets  # noqa: E402

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
from database.database import db  # noqa: E402
from models import (customer_board as cb, entities, entity_types,  # noqa: E402
                    fixing, inventory as inv, invoices, purchases,
                    set_purchases as sp, vouchers)
from models.accounts import acc_id  # noqa: E402
from services.accounting_engine import post_entry  # noqa: E402

OK, BAD = [], []


def check(name, cond, info=""):
    (OK if cond else BAD).append(name)
    print(("  ✔ " if cond else "  ✘ ") + name + ("" if cond else f"  [{info}]"))


D = datetime.date.today().isoformat()
VAT = "300000000000003"


def acc(c, e):
    return entities.get_entity(c, e)["account_id"]


def ledger(c, e):
    return tuple(c.execute(
        "SELECT ROUND(COALESCE(SUM(l.gold_debit-l.gold_credit),0),3),"
        " ROUND(COALESCE(SUM(l.cash_debit-l.cash_credit),0),2)"
        " FROM journal_lines l JOIN journal_entries e ON e.id=l.entry_id"
        " AND e.is_deleted=0 WHERE l.account_id=?", (acc(c, e),)).fetchone())


def row_of(c, e, etype, **kw):
    a = acc(c, e)
    return next(r for r in cb.board(c, None, D, etype, **kw)["rows"]
                if r["account_id"] == a)


def near(a, b, eps=0.011):
    return abs(a - b) < eps


def moved(before, after, want, name):
    """ما زاد في الأعمدة بين قراءتين = المتوقع وحده — ولا شيء غيره."""
    got = {}
    for sd in ("gold", "cash"):
        for k in cb.KINDS:
            v = round(after[sd][k] - before[sd][k], 3)
            if abs(v) > 0.004:
                got[f"{sd}.{k}"] = v
    check(name, set(got) == set(want)
          and all(near(got[k], want[k]) for k in want), (got, want))


print("── 1) المورد: كل مستندٍ في عموده وبإشارته")
with db() as c:
    inv.create_work_orders_batch(c, [
        {"wo_no": n, "gold": g, "small_stones": 0, "big_stones": 0,
         "discount_rate": 0.5, "wage_per_gram": 20, "karat": 18}
        for n, g in (("611", 10), ("612", 7))], D, "t")
    W = {r[1]: r[0] for r in c.execute(
        "SELECT id, work_order_no FROM work_orders")}
    S = entities.add_entity(c, "مورد الأطقم", "supplier", username="t",
                            vat_number=VAT, open_gold=-50, open_cash=-1000,
                            opening_date=D)
    C = entities.add_entity(c, "عميل البيع", "customer", username="t")
    invoices.create_sale(c, C, [{"work_order_id": W["611"]}], D, "t",
                         apply_vat=False)
    vouchers.create_voucher(c, "receipt", D, "t", entity_id=C,
                            rows=[{"kind": "cash", "amount": 60}])
    r0 = row_of(c, S, "supplier")
    check("الرصيد الافتتاحي للمورد موجبٌ له (50 جم · 1,000)",
          near(r0["gold"]["open"], 50) and near(r0["cash"]["open"], 1000)
          and near(r0["gold"]["remaining"], 50), (r0["gold"], r0["cash"]))

    def step(name, want, fn):
        a = row_of(c, S, "supplier")
        out = fn()
        moved(a, row_of(c, S, "supplier"), want, name)
        return out
    w1 = inv.create_return_stub(c, "P-1", 20, 0, 0, 0.5, 15, "t")["id"]
    w2 = inv.create_return_stub(c, "P-2", 5, 0, 0, 0.5, 15, "t")["id"]
    step("فاتورة مشتريات (25 جم · أجور 250) في «المشتريات»",
         {"gold.sales": 25, "cash.sales": 250},
         lambda: invoices.create_purchase(
             c, S, [{"work_order_id": w, "wage_override": 10}
                    for w in (w1, w2)], D, "t", apply_vat=False))
    step("ومرتجعها (5 جم · 50) في «المرتجع» موجباً",
         {"gold.returns": 5, "cash.returns": 50},
         lambda: invoices.create_purchase_return(
             c, S, [{"work_order_id": w2, "wage_override": 10}], D, "t",
             apply_vat=False))
    p = step("المشتريات الضريبية (10 جم · 120 + ضريبة 18)",
             {"gold.sales": 10, "cash.sales": 138},
             lambda: sp.create_purchase(c, S, D, "INV-1", [
                 {"wo_no": "1", "registered": 10, "karat": 18, "wage": 12}],
                 "t", pricing="wage", mode="free"))
    rr = sp.returnable(c, p["id"])
    step("ومرتجعها الضريبي (4 جم · 48 + 7.20)",
         {"gold.returns": 4, "cash.returns": 55.2},
         lambda: sp.create_return(c, p["id"], D, [
             {"line_id": rr[0]["line_id"], "weight": 4}], "عيب", "t"))
    net, vat = purchases.split_amount(230, "gross", "standard")
    step("المشتريات التشغيلية الآجلة (230)", {"cash.sales": 230},
         lambda: purchases.create_purchase(
             c, "expense", S, "كهرباء", net, vat, D, "t",
             supplier_invoice_no="E-1", account_code="5820",
             price_mode="gross"))
    step("ومرتجعها (115)", {"cash.returns": 115},
         lambda: purchases.create_purchase(
             c, "expense", S, "ردّ", 100, 15, D, "t",
             supplier_invoice_no="E-2", account_code="5820",
             is_return=True))
    # 5.12.106: المدفوعة نقداً أو من البنك تخرج من الصندوق رأساً ولا تمرّ
    # بحساب المورد — فكان صفراً في كل عمود
    step("المشتريات النقدية (460): مشترياتٌ وسدادٌ معاً",
         {"cash.sales": 460, "cash.paid": 460},
         lambda: purchases.create_purchase(
             c, "expense", S, "أدوات", 400, 60, D, "t",
             supplier_invoice_no="E-3", account_code="5820",
             pay_mode="cash"))
    step("وبتحويلٍ من البنك (100) كذلك",
         {"cash.sales": 100, "cash.paid": 100},
         lambda: purchases.create_purchase(
             c, "expense", S, "أدوات", 100, 0, D, "t",
             tax_treatment="exempt", account_code="5820", pay_mode="bank"))
    step("ومرتجعها المستردّ نقداً (115): مرتجعٌ ونقصٌ في السداد",
         {"cash.returns": 115, "cash.paid": -115},
         lambda: purchases.create_purchase(
             c, "expense", S, "ردّ أدوات", 100, 15, D, "t",
             supplier_invoice_no="E-4", account_code="5820",
             pay_mode="cash", is_return=True))
    step("سند صرفٍ له (300 نقداً) سدادٌ منّا", {"cash.paid": 300},
         lambda: vouchers.create_voucher(
             c, "payment", D, "t", entity_id=S,
             rows=[{"kind": "cash", "amount": 300}]))
    step("وسند صرف ذهب (12 جم) سدادٌ منّا", {"gold.paid": 12},
         lambda: vouchers.create_voucher(
             c, "payment", D, "t", entity_id=S,
             rows=[{"kind": "gold", "weight": 12, "karat": 18}]))
    step("وسند قبضٍ منه (40): استلمنا منه فصار له", {"cash.sales": 40},
         lambda: vouchers.create_voucher(
             c, "receipt", D, "t", entity_id=S,
             rows=[{"kind": "cash", "amount": 40}]))
    step("مشتريات تسكير (3 جم × 200): ذهبُه سداد وقيمته صارت له",
         {"gold.paid": 3, "cash.sales": 600},
         lambda: fixing.create_fixing(c, S, 3, 200, D, "t", kind="buy"))
    step("وتسكيرٌ عكسه (2 جم × 100): يُقرأ بأثره",
         {"gold.sales": 2, "cash.paid": 200},
         lambda: fixing.create_fixing(c, S, 2, 100, D, "t", kind="both"))
    step("قيدٌ يومي: دفعنا له من الصندوق (70)", {"cash.paid": 70},
         lambda: post_entry(c, D, "قيد", [
             {"account_id": acc(c, S), "cash_debit": 70},
             {"account_id": acc_id(c, "1400"), "cash_credit": 70}],
             username="t"))
    step("قيدٌ يومي: مصروفٌ اشتُري منه (90)", {"cash.sales": 90},
         lambda: post_entry(c, D, "قيد", [
             {"account_id": acc_id(c, "5820"), "cash_debit": 90},
             {"account_id": acc(c, S), "cash_credit": 90}], username="t"))
    step("وقيدٌ مقابل «الأرصدة الافتتاحية» رصيدٌ سابق (6 جم)",
         {"gold.open": 6},
         lambda: post_entry(c, D, "قيد", [
             {"account_id": acc_id(c, "3900"), "gold_debit": 6},
             {"account_id": acc(c, S), "gold_credit": 6}], username="t"))
    a = row_of(c, S, "supplier")
    invoices.create_sale(c, S, [{"work_order_id": W["612"]}], D, "t",
                         apply_vat=False)
    b = row_of(c, S, "supplier")
    check("فاتورة بيعٍ للمورد: «حركات أخرى» باسمها — لا مشتريات ولا سداد",
          near(b["gold"]["other"] - a["gold"]["other"], -7)
          and "فواتير مبيعات" in b["gold"]["other_parts"]
          and near(b["gold"]["sales"], a["gold"]["sales"])
          and near(b["gold"]["paid"], a["gold"]["paid"]), b["gold"])
    lg = ledger(c, S)
    check("والباقي = رصيد الدفتر معكوساً (ذهباً ونقداً)",
          near(b["gold"]["remaining"], -lg[0])
          and near(b["cash"]["remaining"], -lg[1]),
          (b["gold"]["remaining"], b["cash"]["remaining"], lg))
    det = cb.detail(c, acc(c, S), None, D, cb.BUY)
    diff = {(sd, k): (det["totals"][k][sd], b[sd][k])
            for sd in ("gold", "cash") for k in cb.KINDS
            if not near(det["totals"][k][sd], b[sd][k])}
    check("وتفصيل الحركة = أرقام اللوحة في كل عمود", not diff, diff)
    check("وتسمياته بالشراء: «مشتريات» و«مرتجع مشتريات»",
          {"مشتريات", "مرتجع مشتريات", "سداد"}
          <= {r["cat_label"] for r in det["rows"]}
          and "مبيعات" not in {r["cat_label"] for r in det["rows"]})
    check("آخر شراء وآخر سداد وعدد الفواتير",
          b["last_sale"] == D and b["last_paid"] == D
          and b["n_sales"] >= 3, (b["last_sale"], b["last_paid"],
                                  b["n_sales"]))

print("── 1ب) مورّدٌ كل تعامله مشترياتٌ نقدية (5.12.106)")
with db() as c:
    from services.audit import reverse_entry
    N = entities.add_entity(c, "محل الأدوات", "supplier", username="t",
                            vat_number=VAT)
    old = (datetime.date.today() - datetime.timedelta(days=40)).isoformat()

    def cash_buy(e, amt, day=D, **kw):
        return purchases.create_purchase(
            c, "expense", e, "أدوات", amt, 0, day, "t",
            tax_treatment="exempt", account_code="5820", pay_mode="cash",
            **kw)
    p1 = cash_buy(N, 500, old)
    p2 = cash_buy(N, 200)
    n = row_of(c, N, "supplier")
    check("مشترياته 700 وسداده 700 والباقي 0 — لا أصفار",
          near(n["cash"]["sales"], 700) and near(n["cash"]["paid"], 700)
          and near(n["cash"]["net"], 700) and near(n["cash"]["remaining"], 0)
          and n["active"], n["cash"])
    check("ونسبة سداده 100% وعدد فواتيره 2 وآخر شراءٍ وسدادٍ اليوم",
          near(n["cash"]["paid_pct"], 100) and n["n_sales"] == 2
          and n["last_sale"] == D and n["last_paid"] == D,
          (n["cash"]["paid_pct"], n["n_sales"], n["last_sale"]))
    f = next(r for r in cb.board(c, D, D, "supplier")["rows"]
             if r["account_id"] == acc(c, N))
    check("وفي فترة اليوم: فاتورة اليوم وحدها بلا رصيدٍ سابق",
          near(f["cash"]["sales"], 200) and near(f["cash"]["paid"], 200)
          and near(f["cash"]["open"], 0) and near(f["cash"]["remaining"], 0),
          f["cash"])
    dn = cb.detail(c, acc(c, N), None, D, cb.BUY)
    check("وتفصيله: كل فاتورةٍ مشترياتٌ وسدادٌ من صندوقها برقمها",
          [(r["doc_no"], r["cat"], abs(r["cash"])) for r in dn["rows"]]
          == [(p1["purchase_no"], "sales", 500.0),
              (p1["purchase_no"], "paid", 500.0),
              (p2["purchase_no"], "sales", 200.0),
              (p2["purchase_no"], "paid", 200.0)]
          and all(r["name"] and r["sid"] for r in dn["rows"])
          and near(dn["totals"]["sales"]["cash"], 700)
          and near(dn["totals"]["paid"]["cash"], 700), dn["rows"])
    check("وأرقام الدفتر كما هي: لا قيد على حسابه", ledger(c, N) == (0, 0))
    X9 = entity_types.create(c, "محلات الأدوات", label="محل", side="liability",
                             username="t")
    M9 = entities.add_entity(c, "محل النور", X9, username="t")
    cash_buy(M9, 80)
    check("والجهة التي أنشأها المستخدم كذلك",
          near(row_of(c, M9, X9)["cash"]["sales"], 80)
          and near(row_of(c, M9, X9)["cash"]["paid"], 80))
    from services import manager_web as _mw9, models_web as _md9
    a9 = acc(c, N)
    pg9 = _md9._who_page(c, {"party": "supplier", "side": "cash",
                             "who": str(a9)}, "/m/x")
    check("ورابط المدير: نشاطه بفواتيره وزرّ عرضها",
          pg9[0].count("مشتريات نقدية") >= 4 and p2["purchase_no"] in pg9[0]
          and "700" in pg9[1] and "/doc/purchases/" in pg9[0], pg9[0][:400])
    f1 = [x["f"] for x in _mw9.offline_list(c, "/m/x")
          if f"who={a9}" in x["u"]]
    reverse_entry(c, p2["entry_id"], "t")
    f2 = [x["f"] for x in _mw9.offline_list(c, "/m/x")
          if f"who={a9}" in x["u"]]
    check("ونسخته المحفوظة على الجوال تتجدد مع فواتيره النقدية",
          f1 and f2 and f1 != f2, (f1, f2))
    n = row_of(c, N, "supplier")
    check("وحذف الفاتورة يُخرجها من عموديها",
          near(n["cash"]["sales"], 500) and near(n["cash"]["paid"], 500)
          and n["n_sales"] == 1, n["cash"])

print("── 2) الفترة: ما قبلها رصيدٌ سابق بإشارته")
with db() as c:
    nxt = (datetime.date.today() + datetime.timedelta(days=1)).isoformat()
    f = next(r for r in cb.board(c, nxt, nxt, "supplier")["rows"]
             if r["account_id"] == acc(c, S))
    check("الفترة التالية: الباقي نفسه كله «رصيد سابق»",
          near(f["gold"]["open"], b["gold"]["remaining"])
          and near(f["cash"]["open"], b["cash"]["remaining"])
          and near(f["gold"]["sales"], 0), f["gold"])

print("── 3) الأنواع التي ينشئها المستخدم ونشاطها")
with db() as c:
    SHOPS = entity_types.create(c, "محلات الجملة", "محل جملة",
                                side="liability", username="t")
    AGENTS = entity_types.create(c, "مناديب الخارج", "مندوب خارج",
                                 side="asset", username="t")
    M = entities.add_entity(c, "محل النور", SHOPS, username="t")
    G = entities.add_entity(c, "مندوب الشرق", AGENTS, username="t")
    types = dict(cb.party_types())
    # 5.12.106: وما لا حسابات تحته من أنواع البرنامج لا يزاحم القائمة
    check("القائمة: العملاء · الموردين · وما أنشأته — بلا أنواعٍ فارغة",
          list(types) == ["customer", "supplier", X9, SHOPS, AGENTS]
          and types[SHOPS] == "محلات الجملة"
          and types[AGENTS] == "مناديب الخارج", types)
    check("النشاط بطبيعة النوع: الدائنون شراء والمدينون بيع",
          cb.mode_of(c, SHOPS) == cb.BUY and cb.mode_of(c, AGENTS) == cb.SALE
          and cb.mode_of(c, "other") == cb.SALE)
    w3 = inv.create_return_stub(c, "P-3", 8, 0, 0, 0.5, 15, "t")["id"]
    invoices.create_purchase(c, M, [{"work_order_id": w3,
                                     "wage_override": 10}], D, "t",
                             apply_vat=False)
    m = row_of(c, M, SHOPS)
    check("مشترياتنا من محل الجملة 8 جم والباقي له 8",
          near(m["gold"]["sales"], 8) and near(m["gold"]["remaining"], 8),
          m["gold"])
    cb.set_mode(c, SHOPS, cb.SALE, "t")
    m2 = row_of(c, M, SHOPS)
    check("وتغيير نشاطه إلى «مبيعات» يقلب الشاشة: الشراء «حركات أخرى»",
          cb.mode_of(c, SHOPS) == cb.SALE and near(m2["gold"]["sales"], 0)
          and near(m2["gold"]["remaining"], -8), m2["gold"])
    cb.set_mode(c, SHOPS, cb.BUY, "t")
    cb.set_mode(c, "supplier", cb.SALE, "t")
    cb.set_mode(c, "customer", cb.BUY, "t")
    check("والعميل بيعٌ والمورد شراءٌ لا يتغيّران",
          cb.mode_of(c, "supplier") == cb.BUY
          and cb.mode_of(c, "customer") == cb.SALE)

print("── 4) العملاء كما كانوا")
with db() as c:
    cr = row_of(c, C, "customer")
    lg = ledger(c, C)
    check("مبيعات العميل 10 جم وسداده 60 والباقي رصيد دفتره",
          near(cr["gold"]["sales"], 10) and near(cr["cash"]["paid"], 60)
          and near(cr["gold"]["remaining"], lg[0])
          and near(cr["cash"]["remaining"], lg[1]), (cr["gold"], cr["cash"]))
    d0 = cb.board(c, None, D)
    check("والاستدعاء القديم بلا نوعٍ = العملاء وحدهم",
          [r["account_id"] for r in d0["rows"]] == [acc(c, C)]
          and d0["etype"] == "customer")
    a1 = acc_id(c, "1500")
    cb.add_account(c, a1, "t", "supplier")
    check("والحساب المضاف إلى الموردين لا يظهر في العملاء",
          a1 in cb.extra_accounts(c, "supplier")
          and a1 not in cb.extra_accounts(c))
    cb.remove_account(c, a1, "t", "supplier")
    check("والمتأخرون في السداد لمن نبيع لهم وحدهم",
          cb.late_payers(c, 1, etype="supplier") == [])

print("── 5) الشاشة")
from ui import customers_screen as cs  # noqa: E402

ERR = []
cs.err = lambda _w, e: ERR.append(repr(e))
U = {"username": "admin", "role": "admin", "id": 1}
if SHOTS:
    from ui import theme
    theme.apply(app)
scr = cs.CustomersScreen(U)
scr.resize(1366, 768)
scr.show()
scr.refresh()


def heads(t):
    return [t.horizontalHeaderItem(i).text() for i in range(t.columnCount())
            if not t.isColumnHidden(i)]


def pick(code):
    scr.party.setCurrentIndex(scr.party.findData(code))
    app.processEvents()


def shot(name):
    if SHOTS:
        os.makedirs(SHOTS, exist_ok=True)
        from PyQt5 import QtTest
        QtTest.QTest.qWait(250)
        scr.grab().save(os.path.join(SHOTS, name + ".png"))


check("تفتح على العملاء بأعمدتها المعروفة",
      scr.etype() == "customer" and scr.title.text()
      == "العملاء — المبيعات والسداد" and "المبيعات" in heads(scr.t_gold)
      and "التقدير" in heads(scr.t_gold)
      and scr.t_gold.item(0, 0).text() == "عميل البيع", heads(scr.t_gold))
check("ونشاط العملاء لا يُسأل عنه", not scr.mode.isVisible())
shot("customers")
pick("supplier")
h = heads(scr.t_gold)
check("اختيار «الموردين»: مشتريات ومرتجع وسداد وباقٍ — بلا «مبيعات»",
      scr.title.text() == "الموردين — المشتريات والسداد"
      and {"المورد", "المشتريات", "المرتجع", "صافي المشتريات", "السداد",
           "الباقي"} <= set(h) and not any("مبيعات" in x for x in h)
      and "التقدير" not in h, h)
i = next(i for i in range(scr.t_gold.rowCount())
         if scr.t_gold.item(i, 0).text() == "مورد الأطقم")
from services import karat_view as kv, numfmt as nf  # noqa: E402
check("وسطر المورد بأرقام اللوحة",
      scr.t_gold.item(i, 2).text() == nf.f2(kv.g(b["gold"]["sales"]))
      and scr.t_gold.item(i, 5).text() == nf.f2(kv.g(b["gold"]["paid"]))
      and scr.t_gold.item(i, 7).text() == nf.f2(kv.g(b["gold"]["remaining"])))
check("واللوحات: «المشتريات» و«الباقي للموردين»",
      scr.c_sales.title_lbl.text() == "المشتريات"
      and scr.c_rem.title_lbl.text() == "الباقي للموردين"
      and scr.c_count.title_lbl.text() == "الموردين",
      scr.c_rem.title_lbl.text())
check("وشريط المتأخرين لا يظهر للموردين", not scr.late_bar.isVisible())
shot("suppliers")
scr.tabs.setCurrentIndex(1)
shot("suppliers_cash")
scr.tabs.setCurrentIndex(2)
h = heads(scr.t_over)
check("و«نظرة عامة»: «آخر شراء» بلا تقدير",
      "آخر شراء" in h and not any("تقدير" in x for x in h), h)
scr.tabs.setCurrentIndex(0)
pick(SHOPS)
check("والنوع الذي أنشأته: مشترياته، ونشاطه يُختار بجانبه",
      scr.title.text() == "محلات الجملة — المشتريات والسداد"
      and scr.mode.isVisible() and scr.mode.currentData() == cb.BUY
      and scr.t_gold.item(0, 0).text() == "محل النور", scr.title.text())
shot("custom_type")
scr.mode.setCurrentIndex(scr.mode.findData(cb.SALE))
scr.mode.activated.emit(scr.mode.currentIndex())
check("وتبديل نشاطه من الشاشة يقلب أسماءها ويُحفظ",
      scr.title.text() == "محلات الجملة — المبيعات والسداد"
      and "المبيعات" in heads(scr.t_gold), scr.title.text())
with db() as c:
    check("والمحفوظ «مبيعات» لهذا النوع وحده",
          cb.mode_of(c, SHOPS) == cb.SALE
          and cb.mode_of(c, "supplier") == cb.BUY)
    cb.set_mode(c, SHOPS, cb.BUY, "t")
    entity_types.create(c, "ورش الجلي", "ورشة جلي", side="liability",
                        username="t")
pick("supplier")
scr.refresh()
check("ونوعٌ يُنشأ والشاشة مفتوحة يظهر في القائمة مع «تحديث»",
      scr.party.findText("ورش الجلي") >= 0 and scr.etype() == "supplier")
scr2 = cs.CustomersScreen(U)
check("ويُفتح في المرة القادمة على آخر اختيار", scr2.etype() == "supplier")
got = {}


class _Dlg:
    def __init__(self, _p, name, res, *a, buy=False):
        got.update(name=name, res=res, buy=buy)

    def exec_(self):
        return 0


real, cs.MovementDetailDialog = cs.MovementDetailDialog, _Dlg
i = next(i for i in range(scr.t_gold.rowCount())
         if scr.t_gold.item(i, 0).text() == "مورد الأطقم")
scr.t_gold.setCurrentCell(i, 0)
scr.show_detail()
cs.MovementDetailDialog = real
check("تفصيل الحركة يفتح بنشاط الشراء", got.get("buy") is True
      and got["name"] == "مورد الأطقم", got.get("name"))
dlg = real(scr, got["name"], got["res"], None, buy=True)
check("ونافذته بأسماء الشراء",
      dlg.filter.itemText(2) == "مشتريات" and "مشتريات" in dlg.totals.text()
      and "مبيعات" not in dlg.totals.text(), dlg.totals.text())
check("بلا أخطاء في الشاشة", not ERR, ERR[:2])

print("── 6) القالب ورابط المدير")
from services import models_web, print_manager as pm  # noqa: E402

html = pm.build_html("customer_board", 0, side="gold", date_from=None,
                     date_to=D, etype="supplier")
check("القالب: «الموردين — المشتريات والسداد» بأعمدة الشراء بلا تقدير",
      "الموردين — المشتريات والسداد" in html and "صافي المشتريات" in html
      and "صافي المبيعات" not in html and "التقدير" not in html
      and "مورد الأطقم" in html)
html = pm.build_html("customer_board", 0, side="gold", date_from=None,
                     date_to=D)
check("وقالب العملاء كما كان", "صافي المبيعات" in html
      and "التقدير" in html and "عميل البيع" in html
      and "مورد الأطقم" not in html)
with db(readonly=True) as c:
    pg = models_web._board(c, {"party": "supplier"}, "/m/x")
    cu = models_web._board(c, {}, "/m/x")
    ag = models_web._board(c, {"party": "supplier", "side": "aging"}, "/m/x")
    bar = models_web._party_bar(c, {"party": "supplier"}, "/m/x")
check("رابط المدير: سطر الجهة أعلاه، والموردون بمشترياتهم",
      ">الجهة<" in bar and ">العملاء<" in bar and ">الموردين<" in bar and "صافي المشتريات" in pg[0]
      and "مورد الأطقم" in pg[0] and "صافي المبيعات" not in pg[0]
      and "party=supplier" in pg[3] and "التقدير" not in pg[0])
# 5.12.106: من تعامله نقدٌ كله يُفتح لهم قسم النقد — لا جدول ذهبٍ أصفار
names = lambda t: [t.item(i, 0).text() for i in range(t.rowCount())]  # noqa: E731
pick("supplier")
check("مورد المشتريات النقدية في قسم النقد بأرقامه، ولا سطر أصفارٍ له في الذهب",
      scr.tabs.currentIndex() == 0 and "محل الأدوات" not in names(scr.t_gold)
      and "مورد الأطقم" in names(scr.t_gold)
      and "محل الأدوات" in names(scr.t_cash)
      and "محل الأدوات" in names(scr.t_over)
      and "500.00" in [scr.t_cash.item(names(scr.t_cash).index("محل الأدوات"),
                                       k).text() for k in range(12)],
      (scr.tabs.currentIndex(), names(scr.t_gold), names(scr.t_cash)))
scr.search.setText("محل الأدوات")
check("والبحث عنه في الذهب يجده", "محل الأدوات" in names(scr.t_gold))
scr.search.clear()
pick(X9)
check("وجهةٌ كل تعاملها نقد: يُفتح لها قسم النقد وحده بلا أن يُحفظ",
      scr.tabs.currentIndex() == 1 and "محل النور" in names(scr.t_cash)
      and cs.load_pref("customers.tab", "0") == "0", scr.tabs.currentIndex())
shot("cash_only")
pick("supplier")
check("ثم يعود القسم المختار مع غيرها", scr.tabs.currentIndex() == 0)
scr.tabs.setCurrentIndex(1)
scr.refresh()
check("والقسم الذي يختاره المستخدم يبقى عند التحديث",
      scr.tabs.currentIndex() == 1
      and cs.load_pref("customers.tab", "0") == "1")
scr.tabs.setCurrentIndex(0)
with db(readonly=True) as c:
    w9 = models_web._board(c, {"party": X9}, "/m/x")
    ws = models_web._board(c, {"party": "supplier"}, "/m/x")
    wc = models_web._board(c, {"party": "supplier", "side": "cash"}, "/m/x")
row = lambda h, n: next((x for x in h.split("<tr ") if n in x), "")  # noqa: E731
check("ورابط المدير كذلك: النقد مفتوح لهم و«الذهب» مطفأ",
      "محل النور" in w9[0] and ">80.00<" in w9[0]
      and '<span class="off"' in w9[3], (w9[3], w9[0][-600:]))
check("وفي الموردين: صفر الذهب مخفيٌّ عن الجدول ويجده البحث، وأرقامه في النقد",
      "idle" in row(ws[0], "محل الأدوات")[:40]
      and "idle" not in row(ws[0], "مورد الأطقم")[:40]
      and "idle" not in row(wc[0], "محل الأدوات")[:40]
      and ">500.00<" in row(wc[0], "محل الأدوات")
      and '<span class="off"' not in ws[3], row(ws[0], "محل الأدوات")[:200])
check("والعملاء فيه كما كانوا", "صافي المبيعات" in cu[0]
      and "عميل البيع" in cu[0] and "party=" not in cu[3])
check("وأعمار الديون تتبع الجهة المختارة", "عميل البيع" not in ag[0]
      and "مورد الأطقم" in ag[0] and "<th>النشاط</th>" in ag[0], ag[0][:200])

print(f"\nالنتيجة: {len(OK)} ✔   {len(BAD)} ✘")
sys.exit(1 if BAD else 0)
