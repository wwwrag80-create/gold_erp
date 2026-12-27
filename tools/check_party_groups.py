# -*- coding: utf-8 -*-
"""5.12.106 — «المبيعات والسداد»: كل جهةٍ تحتها حسابات، في البرنامج ورابط المدير.

طلب المستخدم: «ابغا اي جهه تحتها حسابات مثل الشركاء وغيرهم، مستقبلاً ممكن اضيف
ناس اتعامل معهم باسم جهه معين — فرتبها بشكل سلس ونظامي» · «لوحه العملاء ف الرابط
نفس نظام الشاشه: نختار الجهه ونشاطهم» · «النقر على متأخرون في السداد يعرض من هم»
· «الفواقد والتسكيرات لوحة واحدة اسمها أخرى، ولوحة المشتريات ولوحة مرتجعها».

    python3 tools/check_party_groups.py [مجلد الصور]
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
os.environ["JADEITE_DATA_DIR"] = tempfile.mkdtemp(prefix="groups_")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import main  # noqa: E402

for _l, f in main.prepare_steps():
    f()
from PyQt5 import QtWidgets  # noqa: E402

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
from database.database import db  # noqa: E402
from models import (coa, customer_board as cb, entities, entity_types,  # noqa: E402
                    fixing, inventory as inv, invoices, journal, payroll,
                    vouchers, workshop_losses as wl)
from models.accounts import acc_id  # noqa: E402
from services import manager_web as mweb, models_web as mw  # noqa: E402
from services.accounting_engine import account_balance  # noqa: E402

OK, BAD = [], []


def check(name, cond, info=""):
    (OK if cond else BAD).append(name)
    print(("  ✔ " if cond else "  ✘ ") + name + ("" if cond else f"  [{info}]"))


today = datetime.date.today()
D = today.isoformat()
OLD = (today - datetime.timedelta(days=70)).isoformat()
B = "/m/x"


def keys(c):
    return [k for k, _t in cb.party_types(c)]


def pay(c, e, g=0.0, cash=0.0, kind="payment", **kw):
    rows = ([{"kind": "gold", "karat": 18, "weight": g}] if g else []) + (
        [{"kind": "cash", "amount": cash}] if cash else [])
    return vouchers.create_voucher(c, kind, D, "t", entity_id=e, rows=rows,
                                   expense_account_id=0, **kw)


print("── 1) الجهات: ما تحته حسابات وحده، بترتيبٍ ثابت")
with db() as c:
    check("قاعدةٌ جديدة: العملاء والموردون وحدهما", keys(c) == [
        "customer", "supplier"], cb.party_types(c))
    CUS = entities.add_entity(c, "محل الياسمين", "customer", username="t",
                              phone="0551112223")
    SUP = entities.add_entity(c, "مورد الأطقم", "supplier", username="t",
                              vat_number="300000000000003")
    PAR = entities.add_entity(c, "أبو خالد", "partner", username="t")
    EMP = entities.add_entity(c, "سالم", "employee", username="t",
                              basic_salary=3000)
    WRK = entities.add_entity(c, "بابو", "worker", username="t",
                              basic_salary=2000)
    OTH = entities.add_entity(c, "جهة حكومية", "other", username="t")
    SHIP = entity_types.create(c, "شركات الشحن", label="شركة شحن",
                               side="liability", username="t")
    SM = entities.add_entity(c, "سمسا", SHIP, username="t")
    # «ناس أتعامل معهم باسم جهةٍ معيّنة»: مجموعةٌ من دليل الحسابات بلا بطاقات
    G = coa.add_sub_account(c, acc_id(c, "1030"), "المعارض", "t")["id"]
    G1 = coa.add_sub_account(c, G, "معرض جدة", "t")["id"]
    G2 = coa.add_sub_account(c, G, "معرض الرياض", "t")["id"]
    check("كل جهةٍ ظهرت وحدها وبترتيبها", keys(c) == [
        "customer", "supplier", "partner", "employee", "worker", "other",
        SHIP, f"acc:{G}"], cb.party_types(c))
    check("وبأسمائها", [t for _k, t in cb.party_types(c)] == [
        "العملاء", "الموردين", "الشركاء", "الموظفين", "العمال",
        "الجهات الأخرى", "شركات الشحن", "المعارض"], cb.party_types(c))

print("── 2) الحركات: ذهبٌ ونقدٌ لكل جهة")
with db() as c:
    inv.create_work_orders_batch(c, [
        {"wo_no": n, "model_no": "M1", "gold": 10, "small_stones": 0,
         "big_stones": 0, "wage_per_gram": 5} for n in ("A1", "A2", "A3")],
        OLD, "t")
    W = {r["work_order_no"]: r["id"] for r in c.execute(
        "SELECT id, work_order_no FROM work_orders")}
    invoices.create_sale(c, CUS, [{"work_order_id": W["A1"]}], OLD, "t",
                         apply_vat=False)
    vouchers.create_voucher(c, "receipt", D, "t", entity_id=SUP, rows=[
        {"kind": "gold", "karat": 18, "weight": 20}])
    pay(c, PAR, 12, 700)
    pay(c, EMP, 2, 500)                    # صرف ذهبٍ لموظف — كان يُرفض
    pay(c, EMP, 0.5, 0, "receipt")
    pay(c, WRK, 0, 300)
    pay(c, SM, 0, 150)
    vouchers.create_voucher(c, "payment", D, "t", account_id=G1, rows=[
        {"kind": "gold", "karat": 18, "weight": 6},
        {"kind": "cash", "amount": 80}])
    vouchers.create_voucher(c, "receipt", D, "t", account_id=G2, rows=[
        {"kind": "gold", "karat": 18, "weight": 1}])
    journal.manual_entry(c, D, "بيعٌ بقيد", [
        {"account_id": G1, "cash_debit": 40.0},
        {"account_id": acc_id(c, "1100"), "cash_credit": 40.0}], "t")

BUYING = {"supplier", "employee", "worker", SHIP}
with db(readonly=True) as c:
    for k, t in cb.party_types(c):
        mode = cb.mode_of(c, k)
        res = cb.board(c, None, D, k)
        bad = []
        for r in res["rows"]:
            g = cash = 0.0
            for a in r["account_ids"]:
                x = account_balance(c, a)
                g, cash = g + x[0], cash + x[1]
            sg = -1 if mode == cb.BUY else 1
            if (abs(r["gold"]["remaining"] - sg * g) > 0.002
                    or abs(r["cash"]["remaining"] - sg * cash) > 0.011):
                bad.append((r["name"], r["gold"]["remaining"], g))
            d = cb.detail(c, r["account_ids"], None, D, mode, k)["totals"]
            for side in ("gold", "cash"):
                for kind in cb.KINDS:
                    if abs(d[kind][side] - r[side][kind]) > 0.011:
                        bad.append((r["name"], kind, side, d[kind][side],
                                    r[side][kind]))
        check(f"{t}: الباقي = رصيد دفتر الأستاذ، والتفصيل = اللوحة"
              f" ({len(res['rows'])})", res["rows"] and not bad, bad)
        check(f"{t}: نشاطهم", (mode == cb.BUY) == (k in BUYING), mode)
    rows = {r["name"]: r for r in cb.board(c, None, D, "employee")["rows"]}
    check("الموظف: ما صُرف له ذهباً ونقداً سدادٌ، وما أعاده ينقصه",
          abs(rows["سالم"]["gold"]["paid"] - 1.5) < 0.001
          and abs(rows["سالم"]["cash"]["paid"] - 500) < 0.01,
          rows["سالم"])
    rows = {r["name"]: r for r in cb.board(c, None, D, f"acc:{G}")["rows"]}
    check("«المعارض» من الدليل وحده: معرضان بأوزانهما",
          set(rows) == {"معرض جدة", "معرض الرياض"}
          and abs(rows["معرض جدة"]["gold"]["remaining"] - 6) < 0.001
          and abs(rows["معرض جدة"]["cash"]["remaining"] - 120) < 0.01, rows)

print("── 3) الشاشة: تختار الجهة فتتغيّر الأسماء والأعمدة")
from ui.customers_screen import CustomersScreen  # noqa: E402

U = {"id": 1, "username": "admin", "full_name": "م", "role": "admin",
     "role_local": "accountant"}
s = CustomersScreen(U)
s.resize(1366, 740)
s.show()
s.refresh()
app.processEvents()
check("القائمة كما في الدليل", [s.party.itemData(i) for i in range(
    s.party.count())] == ["customer", "supplier", "partner", "employee",
                          "worker", "other", SHIP, f"acc:{G}"])
SH = sys.argv[1] if len(sys.argv) > 1 else ""
for k, word, vis in (("partner", "المبيعات", True),
                     ("employee", "المستحقات", False),
                     (f"acc:{G}", "المبيعات", True)):
    s.party.setCurrentIndex(s.party.findData(k))
    app.processEvents()
    hd = [s.t_gold.horizontalHeaderItem(j).text().replace("\n", " ")
          for j in range(s.t_gold.columnCount())]
    check(f"{s.party.currentText()}: «{word}»، ونشاطهم "
          + ("يُختار" if vis else "ثابت"), word in hd
          and s.mode.isVisibleTo(s) == vis, hd)
    if SH:
        s.grab().save(f"{SH}/board_{k.split(':')[0]}.png")

print("── 4) رابط المدير: الجهة ونشاطهم، والاسم يفتح نشاطه")
with db(readonly=True) as c:
    bar = mw._party_bar(c, {}, B)
    check("سطر «الجهة» بكل الجهات", all(
        f">{t}</a>" in bar for _k, t in cb.party_types(c))
        and "نشاطهم" not in bar, bar)
    bar = mw._party_bar(c, {"party": SHIP}, B)
    check("وللجهة المضافة «نشاطهم»: نبيع لهم · نشتري منهم (المختار نشتري)",
          "نشاطهم" in bar and re.search(r'class="on"[^>]*>نشتري منهم', bar)
          and f"party={SHIP}&amp;act=sale" in bar, bar)
    b1 = mw._board(c, {"party": SHIP}, B)[0]
    b2 = mw._board(c, {"party": SHIP, "act": "sale"}, B)[0]
    check("واختيار «نبيع لهم» يبدّل الأعمدة ولا يغيّر البرنامج",
          "صافي المشتريات" in b1 and "صافي المبيعات" in b2
          and cb.mode_of(c, SHIP) == cb.BUY)
    pg = mw.page_html(c, {"tab": "customers", "party": "employee"}, B)
    check("صفحة الموظفين كاملة بعنوانها وعمود «المستحقات»",
          "<h1>الموظفين — المستحقات والسداد" in pg and ">الجهة<" in pg
          and "سالم" in pg)
    aid = entities.get_entity(c, EMP)["account_id"]
    href = f"{B}?tab=customers&amp;party=employee&amp;who={aid}"
    check("والاسم يفتح نشاطه", href in pg, re.findall(r'data-href="[^"]+"', pg))
    q = {"tab": "customers", "party": "employee", "who": str(aid)}
    w = mw.page_html(c, q, B)
    body = mw._who_page(c, q, B)
    n = body[0].count("<tr class")
    check("نشاط سالم: سنداه بعمودهما وزرّ عرضهما", "<h1>سالم" in w and n == 3
          and "صرف" in body[0] and "قبض" in body[0] and ">سداد</b>" in body[0]
          and "/doc/vouchers/" in body[0], (n, body[0][:900]))
    check("ومجاميعه = اللوحة", "1.50" in body[1] and "500.00" in body[1],
          body[1])
    check("والأزرار تفرز بالعمود", 'data-cat="paid"' in body[3]
          and 'tr.crow[data-cat]' in w)
    cid = entities.get_entity(c, CUS)["account_id"]
    cw = mw._who_page(c, {"who": str(cid)}, B)[0]
    check("ونشاط العميل: الفاتورة وصورها", "/doc/invoices/" in cw
          and "/doc/invoice_models/" in cw, cw[:600])
    check("واسمٌ ليس من الجهة لا يُفتح", mw._who_page(
        c, {"party": "supplier", "who": str(cid)}, B) is None)

print("── 5) المتأخرون في السداد: النقر يعرض من هم")
with db(readonly=True) as c:
    r = mw._board(c, {}, B)
    check("اللوحة تُنقر", f'<a class="tap" href="{B}?tab=customers&amp;late=1">'
          in r[1] and "متأخرون في السداد<b>1</b>" in r[1], r[1])
    lt = mw._late_page(c, {"late": "1"}, B)
    late = cb.late_payers(c)
    check("وفيها أعمدة شاشة البرنامج نفسها", all(
        f">{h}" in lt[0] for h in ("العميل", "الجوال", "آخر سداد", "الأيام",
                                   "عليه ذهب", "عليه نقد")), lt[0][:500])
    check("والاسم والجوال والأيام والمبلغ", len(late) == 1
          and "محل الياسمين" in lt[0] and "0551112223" in lt[0]
          and "لم يسدّد أبداً" in lt[0] and "<b>70</b>" in lt[0]
          and "10.00" in lt[0] and "50.00" in lt[0], lt[0])
    check("والمدة تُختار: أكثر من 90 يوماً لا أحد",
          "لا متأخرين" in mw._late_page(c, {"late": "1", "days": "90"}, B)[0])
    pg = mw.page_html(c, {"tab": "customers", "late": "1"}, B)
    check("والصفحة بعنوانها، والنقر على الاسم يفتح نشاطه",
          "<h1>المتأخرون في السداد — العملاء" in pg
          and f"who={cid}" in pg)
    r = mw._board(c, {"party": "supplier"}, B)
    check("ولا تظهر لمن نشتري منهم", "متأخرون" not in r[1])

print("── 6) «الفواتير والحركة»: أخرى · المشتريات · مرتجع المشتريات")
with db() as c:
    la = wl.add_loss_type(c, "فاقد الصبّ", "t")
    la = la["id"] if isinstance(la, dict) else la
    wl.create_loss(c, la, 1.25, D, "t", description="فاقد مرحلة الصبّ")
    fixing.create_fixing(c, CUS, 2.0, 250.0, D, "t")
from models import day_feed  # noqa: E402

with db(readonly=True) as c:
    per = day_feed.period(c, D, D, ("fixing", "workshop", "other"))
    ops = {d["op"] for d in per["docs"]}
    h = mweb.moves_page(c, B, "", {"g": "other"})
h = h["body"] if isinstance(h, dict) else h
h = h.decode("utf-8") if isinstance(h, bytes) else h
check("«أخرى» فيها الفواقد والتسكيرات كلٌّ باسم عمليته",
      "فواقد الورشة" in ops and any("تسكير" in o for o in ops)
      and all(f'data-op="{o}"' in h for o in ops), ops)
check("والتسكير باسم جهته لا «مركز التسكير»", [d["party"] for d in per["docs"]
      if d["group"] == "fixing"] == ["محل الياسمين"] and "مركز التسكير" not in h)
check("ولوحاتها: المشتريات · مرتجع المشتريات · أخرى — ولا لوحة للتسكير أو"
      " الفواقد وحدها", all(f"<b>{t}</b>" in h for t in (
          "المشتريات", "مرتجع المشتريات", "أخرى"))
      and "<b>التسكير</b>" not in h and "<b>فواقد الورشة</b>" not in h)
check("والمشتريات ومرتجعها مفصولان في المصدر", [day_feed._group(
    {"src": "set_purchases", "op": o}) for o in (
        "مشتريات عادية", "مرتجع مشتريات عادي")]
    == ["purchase", "purchase_return"] and [day_feed._group(
        {"src": "invoices", "op": o}) for o in (
            "مشتريات", "مرتجع مشتريات", "مرتجع مبيعات")]
    == ["purchase", "purchase_return", "sale_return"])

print("── 6ب) 5.12.108: «المشتريات» للذهب وحده — والنقدية في «أخرى» باسمها")
from models import purchases, set_purchases as sp  # noqa: E402

with db() as c:
    SH = entities.add_entity(c, "مكتبة القلم", "supplier", username="t",
                             vat_number="300000000000013")
    purchases.create_purchase(c, "expense", SH, "أحبار وورق", 400, 60, D, "t",
                              pay_mode="cash")
    purchases.create_purchase(c, "expense", SH, "قهوة وماء", 100, 15, D, "t")
    purchases.create_purchase(c, "expense", SH, "أحبار مرتجعة", 50, 7.5, D,
                              "t", pay_mode="cash", is_return=True)
    w1 = inv.create_return_stub(c, "GP-1", 5, 0, 0, 0.5, 15, "t")["id"]
    w2 = inv.create_return_stub(c, "GP-2", 3, 0, 0, 0.5, 15, "t")["id"]
    invoices.create_purchase(c, SUP, [
        {"work_order_id": w1, "wage_override": 10},
        {"work_order_id": w2, "wage_override": 10}], D, "t", apply_vat=False)
    invoices.create_purchase_return(
        c, SUP, [{"work_order_id": w2, "wage_override": 10}], D, "t",
        apply_vat=False)
    sp.create_purchase(c, SUP, D, "INV-77", [
        {"wo_no": "1", "registered": 10, "karat": 18, "wage": 12}], "t",
        pricing="wage", mode="free")


def page(g):
    with db(readonly=True) as cc:
        x = mweb.moves_page(cc, B, "", {"g": g})
    x = x["body"] if isinstance(x, dict) else x
    return x.decode("utf-8") if isinstance(x, bytes) else x


def tile(h, title):
    m = re.search(rf"<b>{title}</b><span class=\"n\">(\d+)</span>", h)
    return int(m.group(1)) if m else None


with db(readonly=True) as c:
    got = {g: [(d["op"], d["party"], d["weight"], d["cash"]) for d in
               day_feed.period(c, D, D, g)["docs"]]
           for g in ("purchase", "purchase_return", "cash_purchase",
                     "cash_purchase_return")}
check("لوحة «المشتريات»: فاتورة شاشة المشتريات والضريبية — بمورّدها ووزن"
      " الفاتورة", sorted(got["purchase"], key=lambda x: x[2]) == [
          ("مشتريات", "مورد الأطقم", 8.0, 80.0),
          ("مشتريات ضريبية", "مورد الأطقم", 10.0, 138.0)], got["purchase"])
check("ولوحة «مرتجع المشتريات»: مرتجع الذهب وحده", got["purchase_return"] == [
    ("مرتجع مشتريات", "مورد الأطقم", 3.0, 30.0)], got["purchase_return"])
check("والنقدية باسمها ومورّدها: «مشتريات نقدية» و«مرتجع مشتريات نقدية»",
      [x[:2] for x in got["cash_purchase"]] == [
          ("مشتريات نقدية", "مكتبة القلم")] * 2
      and got["cash_purchase_return"] == [
          ("مرتجع مشتريات نقدية", "مكتبة القلم", 0.0, 57.5)], got)
hb, hr, ho = page("purchase"), page("purchase_return"), page("other")
check("لا نقدية في لوحتي الذهب", "مشتريات نقدية" not in hb + hr
      and "مكتبة القلم" not in hb + hr and "مورد الأطقم" in hb)
check("و«أخرى» تجمعها مع التسكير والفواقد — كلٌّ باسم عمليته ويُفرز به", all(
    f'data-op="{o}"' in ho for o in ("مشتريات نقدية", "مرتجع مشتريات نقدية",
                                     "فواقد الورشة"))
      and "مورد الأطقم" not in ho)
check("والأعداد على اللوحات: المشتريات 2 · مرتجعها 1 · وأخرى فيها النقدية",
      (tile(ho, "المشتريات"), tile(ho, "مرتجع المشتريات")) == (2, 1)
      and tile(ho, "أخرى") == len(re.findall(r'<tr data-s=', ho)),
      [tile(ho, t) for t in ("المشتريات", "مرتجع المشتريات", "أخرى")])

print("── 6ج) 5.12.110: كل جهةٍ باسمها وحساباتها — لا تذوب في «الجهات الأخرى»")
with db() as c:
    MD = coa.add_sub_account(c, acc_id(c, "1650"), "مدينون آخرون", "t")["id"]
    FH = coa.add_sub_account(c, MD, "فهد السالم", "t")["id"]
    RM = coa.add_sub_account(c, acc_id(c, "1600"), "عملاء الرميزان", "t")["id"]
    R1 = coa.add_sub_account(c, RM, "محل الرميزان الأول", "t")["id"]
    vouchers.create_voucher(c, "payment", D, "t", account_id=FH, rows=[
        {"kind": "gold", "karat": 18, "weight": 4},
        {"kind": "cash", "amount": 250}])
    vouchers.create_voucher(c, "payment", D, "t", account_id=R1, rows=[
        {"kind": "cash", "amount": 90}])
with db(readonly=True) as c:
    pt = cb.party_types(c)
    ks = [k for k, _t in pt]
    check("«مدينون آخرون» لوحةٌ باسمها بعد «الجهات الأخرى» مباشرة",
          (f"acc:{MD}", "مدينون آخرون") in pt
          and ks.index(f"acc:{MD}") == ks.index("other") + 1, pt)
    check("و«عملاء الرميزان» (تحت العملاء) لوحةٌ باسمها بعد العملاء",
          (f"acc:{RM}", "عملاء الرميزان") in pt
          and ks.index(f"acc:{RM}") == ks.index("customer") + 1, pt)

    def names(k):
        return {r["name"]: r
                for r in cb.board(c, None, D, k, once=True)["rows"]}
    md, oth = names(f"acc:{MD}"), names("other")
    check("وفيها حساباتها وحدها بأرصدتها (4 جم · 250 ريال)",
          list(md) == ["فهد السالم"]
          and abs(md["فهد السالم"]["gold"]["remaining"] - 4) < 1e-6
          and abs(md["فهد السالم"]["cash"]["remaining"] - 250) < 1e-6, md)
    check("ولا تتكرر في «الجهات الأخرى» (5.12.113)",
          "فهد السالم" not in oth and "جهة حكومية" in oth
          and "جهة حكومية" not in md, list(oth))
    rm = names(f"acc:{RM}")
    check("و«عملاء الرميزان» حساباته وحده (90 ريال)", list(rm) == [
        "محل الرميزان الأول"] and abs(rm["محل الرميزان الأول"]["cash"][
            "remaining"] - 90) < 1e-6, rm)
    check("ونشاطها بطبيعة حسابها: نبيع لهم", cb.mode_of(
        c, f"acc:{MD}") == cb.SALE and cb.mode_of(c, f"acc:{RM}") == cb.SALE)
    bar = mw._party_bar(c, {}, B)
    pg = mw.page_html(c, {"tab": "customers", "party": f"acc:{MD}"}, B)
    check("رابط المدير: الاسمان في سطر «الجهة»، وصفحتها بعنوانها وحساباتها",
          ">مدينون آخرون</a>" in bar and ">عملاء الرميزان</a>" in bar
          and "<h1>مدينون آخرون" in pg and "فهد السالم" in pg
          and "جهة حكومية" not in pg, re.findall(r"<h1>[^<]*", pg))
with db() as c:
    c.execute("UPDATE accounts SET name='إجمالي جهات التعامل' WHERE"
              " code='1650'")
    lbl = dict(cb.party_types(c)).get("other")
    lbl2 = cb.plural_of("other", c)
    c.execute("UPDATE accounts SET name=? WHERE code='1650'",
              ("إجمالي الجهات الأخرى (مدينون آخرون)",))
check("وتسمية «الجهات الأخرى» في الدليل تسمّي لوحتها (بلا «إجمالي»)",
      lbl == lbl2 == "جهات التعامل", (lbl, lbl2))
with db(readonly=True) as c:
    check("وبالاسم الأصلي تبقى «الجهات الأخرى»",
          dict(cb.party_types(c)).get("other") == "الجهات الأخرى")

print("── 7) جوال المدير بلا جهاز: كل جهةٍ وكل اسمٍ محفوظ")
with db(readonly=True) as c:
    us = [x["u"] for x in mweb.offline_list(c, B, True)]
check("صفحات الجهات والمتأخرين ونشاط الأسماء كما تطلبها الأزرار", all(
    u in us for u in (f"{B}?tab=customers&party=employee",
                      f"{B}?tab=customers&late=1",
                      f"{B}?tab=customers&side=cash",
                      f"{B}?tab=customers&party=employee&who={aid}",
                      f"{B}?tab=customers&who={cid}")),
      [u for u in us if "customers" in u][:12])

print(f"\nالنتيجة: {len(OK)} ✔   {len(BAD)} ✘")
sys.stdout.flush()
os._exit(1 if BAD else 0)
