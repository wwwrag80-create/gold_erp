# -*- coding: utf-8 -*-
"""5.12.113 — كل جهةٍ في لوحةٍ واحدة، و«الفئة» في أعمار الديون بنشاط الجهة.

طلب المستخدم: «هناك خطأ في رابط المدير في لوحة العملاء يظهر فيه جهات تتكرر هنا
وهناك» · «في قسم أعمار الديون الفئة تظهر جميع الفئات والجهات، وتظهر كل جهة حسب
نشاطها: فئة مبيعات وفئة مشتريات وفئة مشتريات نقدية وفئة سندات — النظام يتعرف
تلقائي على نشاطهم من حركتهم، وفي الرابط نفس الشيء».

    python3 tools/check_party_activity.py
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
os.environ["JADEITE_DATA_DIR"] = tempfile.mkdtemp(prefix="act_")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import main  # noqa: E402

for _l, f in main.prepare_steps():
    f()
from PyQt5 import QtWidgets  # noqa: E402

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
from database.database import db  # noqa: E402
from models import (aging, coa, customer_board as cb, entities,  # noqa: E402
                    fixing, inventory as inv, invoices, purchases, vouchers)
from models.accounts import acc_id  # noqa: E402
from services import manager_web as mweb, models_web as mw  # noqa: E402
from services import print_manager as pm  # noqa: E402

OK, BAD = [], []


def check(name, cond, info=""):
    (OK if cond else BAD).append(name)
    print(("  ✔ " if cond else "  ✘ ") + name + ("" if cond else f"  [{info}]"))


today = datetime.date.today()
D = today.isoformat()
OLD = max(today - datetime.timedelta(days=45),
          datetime.date(today.year, 1, 1)).isoformat()
B = "/m/x"
VAT = "300000000000003"


def ledger(c, aid):
    r = c.execute("SELECT COALESCE(SUM(l.gold_debit-l.gold_credit),0) g,"
                  " COALESCE(SUM(l.cash_debit-l.cash_credit),0) c FROM"
                  " journal_lines l JOIN journal_entries e ON e.id=l.entry_id"
                  " AND e.is_deleted=0 WHERE l.account_id=?",
                  (aid,)).fetchone()
    return round(r["g"], 3), round(r["c"], 2)


print("── 1) كل جهةٍ في لوحةٍ واحدة")
with db() as c:
    inv.create_work_orders_batch(c, [
        {"wo_no": str(n), "gold": 10, "small_stones": 0, "big_stones": 0,
         "discount_rate": 0.5, "wage_per_gram": 20, "karat": 18}
        for n in range(701, 712)], OLD, "t")
    W = {r[1]: r[0] for r in c.execute(
        "SELECT id, work_order_no FROM work_orders")}

    def ent(name, kind):
        e = entities.add_entity(c, name, kind, username="t",
                                vat_number=VAT if kind == "supplier" else "",
                                basic_salary=3000 if kind == "employee" else 0)
        e = e if isinstance(e, int) else e["id"]
        return e, c.execute("SELECT account_id FROM entities WHERE id=?",
                            (e,)).fetchone()[0]
    C1, C1a = ent("عميل البيع", "customer")
    C2, C2a = ent("عميل سندات", "customer")
    C3, C3a = ent("عميل يبيع لنا أكثر", "customer")
    S1, S1a = ent("مورد الأطقم", "supplier")
    S2, S2a = ent("مورد الأدوات", "supplier")
    O1, O1a = ent("جهة حكومية", "other")
    P1, P1a = ent("شريك أول", "partner")
    E1, E1a = ent("موظف أول", "employee")
    MD = coa.add_sub_account(c, acc_id(c, "1650"), "مدينون آخرون", "t")["id"]
    FH = coa.add_sub_account(c, MD, "فهد السالم", "t")["id"]
    RM = coa.add_sub_account(c, acc_id(c, "1600"), "عملاء الرميزان", "t")["id"]
    R1 = coa.add_sub_account(c, RM, "محل الرميزان الأول", "t")["id"]
    TR = coa.add_sub_account(c, acc_id(c, "1030"), "تجار السوق", "t")["id"]
    T1 = coa.add_sub_account(c, TR, "تاجر الذهب", "t")["id"]


def where(c):
    """{رقم الحساب: [اللوحات التي يظهر فيها]}."""
    out = {}
    for k, _t in cb.party_types(c):
        for m in cb.shown_members(c, k):
            for a in m["account_ids"]:
                out.setdefault(a, []).append(k)
    return out


with db(readonly=True) as c:
    w = where(c)
    twice = {a: k for a, k in w.items() if len(k) > 1}
    check("لا حساب في لوحتين", not twice, twice)
    check("«فهد السالم» في «مدينون آخرون» وحدها، لا في «الجهات الأخرى»",
          w.get(FH) == [f"acc:{MD}"] and w.get(O1a) == ["other"], w)
    check("و«محل الرميزان الأول» في «عملاء الرميزان» وحدها",
          w.get(R1) == [f"acc:{RM}"] and w.get(C1a) == ["customer"], w)
    check("ومجموعةٌ في الدليل بحساباتها", w.get(T1) == [f"acc:{TR}"], w)
    full = {a for k, _t in cb.party_types(c) for m in cb._members(c, k)
            for a in m["account_ids"]}
    check("ولا جهة ضاعت: كل من كان يظهر يظهر", set(w) == full,
          set(w) ^ full)
    check("والشريك والموظف في لوحتيهما", w.get(P1a) == ["partner"]
          and w.get(E1a) == ["employee"], (w.get(P1a), w.get(E1a)))
with db() as c:
    cb.add_account(c, T1, "t")              # بزرّ «إضافة حساب من الشجرة»
with db(readonly=True) as c:
    w = where(c)
    check("وما أُضيف بيد المستخدم إلى العملاء ففي العملاء وحدها",
          w.get(T1) == ["customer"], w.get(T1))
    check("ومجموعته التي فرغت لا تُخفي أحداً", set(w) == full,
          set(w) ^ full)
with db() as c:
    cb.remove_account(c, T1, "t")
    entities.delete_entity(c, O1, "t")
with db(readonly=True) as c:
    ks = [k for k, _t in cb.party_types(c)]
    check("ولا لوحة فارغة لنوعٍ توزّعت جهاته على أسمائها",
          "other" not in ks and f"acc:{MD}" in ks and ks[0] == "customer", ks)

print("── 2) النشاط من الحركة")
with db() as c:
    invoices.create_sale(c, C1, [{"work_order_id": W["701"]}], OLD, "t",
                         apply_vat=False)
    for _i in range(3):
        vouchers.create_voucher(c, "receipt", D, "t", entity_id=C1, rows=[
            {"kind": "cash", "amount": 20}])
    vouchers.create_voucher(c, "payment", OLD, "t", entity_id=C2, rows=[
        {"kind": "cash", "amount": 500}])
    invoices.create_sale(c, C3, [{"work_order_id": W["702"]}], OLD, "t",
                         apply_vat=False)

    def buy(eid, no, day):
        w = inv.create_return_stub(c, no, 5, 0, 0, 0.5, 15, "t")["id"]
        return invoices.create_purchase(
            c, eid, [{"work_order_id": w, "wage_override": 10}], day, "t",
            apply_vat=False)
    buy(S1, "801", OLD)
    buy(C3, "802", D)
    buy(C3, "803", D)
    purchases.create_purchase(c, "expense", S2, "أحبار وورق", 400, 60, D, "t",
                              supplier_invoice_no="E-1", account_code="5820",
                              pay_mode="cash")
    vouchers.create_voucher(c, "payment", D, "t", account_id=FH, rows=[
        {"kind": "gold", "karat": 18, "weight": 4},
        {"kind": "cash", "amount": 250}])
with db(readonly=True) as c:
    act = {}
    for k, _t in cb.party_types(c):
        act.update(cb.activities(c, cb.shown_members(c, k), None, k))
    want = {C1a: "sale", C2a: "voucher", C3a: "buy", S1a: "buy",
            S2a: "cash_buy", FH: "voucher", E1a: "other"}
    check("مبيعات · سندات · مشتريات · مشتريات نقدية — كلٌّ من حركته",
          all(act.get(a) == k for a, k in want.items()),
          {a: (act.get(a), k) for a, k in want.items() if act.get(a) != k})
with db() as c:
    N1, N1a = ent("عميل سنةٍ جديدة", "customer")
    cb_open = entities.add_entity(c, "مورد برصيدٍ افتتاحي", "supplier",
                                  username="t", open_cash=-700,
                                  vat_number=VAT,
                                  opening_date=D)
    cb_open = cb_open if isinstance(cb_open, int) else cb_open["id"]
    So = c.execute("SELECT account_id FROM entities WHERE id=?",
                   (cb_open,)).fetchone()[0]
with db(readonly=True) as c:
    a = cb.activities(c, cb.shown_members(c, "supplier"), None, "supplier")
    check("ومن ليس له إلا رصيدٌ افتتاحي فنشاطه نشاط نوعه (مورد ← مشتريات)",
          a[So] == "buy", a[So])
    check("ونشاط المجموعة من حركتها: «مدينون آخرون» نبيع لهم",
          cb.mode_of(c, f"acc:{MD}") == cb.SALE)
with db() as c:
    T2, T2a = ent("بائع من السوق", "other")
    buy(T2, "804", D)
with db(readonly=True) as c:
    check("ونوعٌ نشتري منهم يُعرف من فواتيره بلا اختيار",
          cb.mode_of(c, "other") == cb.BUY, cb.mode_of(c, "other"))

print("── 3) أعمار الديون بالفئة")
with db(readonly=True) as c:
    al = aging.listing(c, aging.ALL)
    ids = [r["entity_id"] for r in al]
    check("«كل الفئات والجهات»: كل جهةٍ لها رصيد مرةً واحدة",
          len(ids) == len(set(ids)) and {C1a, C2a, C3a, S1a, FH, So,
                                         T2a} <= set(ids), ids)
    bad = [(r["name"], r["gold"] + r["gold_credit"], ledger(c, r["entity_id"]))
           for r in al if abs(r["gold"] + r["gold_credit"]
                              - ledger(c, r["entity_id"])[0]) > 0.002
           or abs(r["cash"] + r["cash_credit"]
                  - ledger(c, r["entity_id"])[1]) > 0.02]
    check("ورصيد كل جهةٍ رصيدها في دفتر الأستاذ", not bad, bad)
    parts = {k: aging.listing(c, aging.ACT + k) for k, _t in cb.ACTIVITIES}
    got = [r["entity_id"] for v in parts.values() for r in v]
    check("والأنشطة تقسمها بلا تكرارٍ ولا نقص", sorted(got) == sorted(ids),
          set(got) ^ set(ids))
    check("وكل جهةٍ في فئة نشاطها", {r["entity_id"] for r in parts["voucher"]
                                      } == {C2a, FH}
          and C1a in {r["entity_id"] for r in parts["sale"]}
          and {S1a, C3a, So, T2a} == {r["entity_id"] for r in parts["buy"]},
          {k: [r["name"] for r in v] for k, v in parts.items()})
    s = next(r for r in parts["buy"] if r["entity_id"] == S1a)
    g, cash = ledger(c, S1a)
    days = (today - datetime.date.fromisoformat(OLD)).days
    check("وفي المشتريات الأعمار لما علينا لهم", abs(s["gold"] + g) < 0.002
          and abs(s["cash"] + cash) < 0.02 and s["days"] == days,
          (s["gold"], g, s["cash"], cash, s["days"], days))
    by = [aging.listing(c, k) for k, _t in cb.party_types(c)]
    got = [r["entity_id"] for v in by for r in v]
    check("و«حسب الجهة» كذلك: كل جهةٍ في نوعها مرةً واحدة",
          sorted(got) == sorted(ids), set(got) ^ set(ids))
    cats = aging.categories(c)

print("── 4) الشاشة والقالب")
from ui.reports.aging_screen import AgingScreen  # noqa: E402

scr = AgingScreen({"id": 1, "username": "admin", "role": "admin"},
                  embedded=True)
scr.refresh()
texts = [scr.kind.itemText(i) for i in range(scr.kind.count())]
check("خانة «الفئة»: الكل، ثم الأنشطة، ثم كل الجهات بأسمائها",
      texts[0] == "كل الفئات والجهات" and all(t in texts for t in (
          "مبيعات", "مشتريات", "مشتريات نقدية", "سندات", "العملاء",
          "الموردين", "مدينون آخرون", "عملاء الرميزان"))
      and scr.kind.currentData() == aging.ALL, texts)
hdr = [scr.table.horizontalHeaderItem(i).text()
       for i in range(scr.table.columnCount())]
rows = {scr.table.item(i, 0).text(): scr.table.item(i, 1).text()
        for i in range(scr.table.rowCount())}
check("وعمود «النشاط» أمام كل اسم", hdr[1] == "النشاط"
      and rows.get("عميل البيع") == "مبيعات"
      and rows.get("فهد السالم") == "سندات"
      and rows.get("مورد الأطقم") == "مشتريات", (hdr, rows))
scr.kind.setCurrentIndex(scr.kind.findData(aging.ACT + "voucher"))
names = [scr.table.item(i, 0).text() for i in range(scr.table.rowCount())]
check("واختيار «سندات» يعرض أهل السندات وحدهم",
      sorted(names) == sorted(["عميل سندات", "فهد السالم", "الإجمالي"]), names)
scr.kind.setCurrentIndex(scr.kind.findData(aging.ACT + "buy"))
check("وفي «مشتريات» آخر عمودٍ «لنا عليهم»",
      scr.table.horizontalHeaderItem(scr.table.columnCount() - 1).text()
      == "لنا عليهم" and "علينا لهم" in scr.note.text(), scr.note.text())
scr2 = AgingScreen({"id": 1, "username": "admin", "role": "admin"},
                   embedded=True)
check("والاختيار محفوظ", scr2.kind.currentData() == aging.ACT + "buy")
for cat, here, gone in ((aging.ALL, "فهد السالم", None),
                        (aging.ACT + "voucher", "عميل سندات", "عميل البيع"),
                        ("customer", "عميل البيع", "مورد الأطقم")):
    h = pm.build_html("aging", 0, entity_type=cat, as_of=D, dim="both")
    check(f"القالب بالفئة «{cat}»", here in h and (not gone or gone not in h)
          and h.count("<table") == h.count("</table>"))

print("── 5) رابط المدير")
with db(readonly=True) as c:
    pg = mw.page_html(c, {"tab": "customers", "party": "other"}, B)
    pm_ = mw.page_html(c, {"tab": "customers", "party": f"acc:{MD}"}, B)
    check("لوحة العملاء: الاسم في لوحته وحدها", "فهد السالم" not in pg
          and "بائع من السوق" in pg and "فهد السالم" in pm_
          and "بائع من السوق" not in pm_)
    us = {x["u"] for x in mweb.offline_list(c, B, True)}
    base = mw.page_html(c, {"tab": "customers", "side": "aging"}, B)
    links = {h.replace("&amp;", "&") for h in re.findall(
        r'href="([^"]*side=aging[^"]*)"', base)}
    check("«أعمار الديون» تُفتح على الكل وفوقها الأنشطة والجهات",
          "فهد السالم" in base and "مورد الأطقم" in base
          and "<th>النشاط</th>" in base and ">سندات</a>" in base
          and ">مشتريات نقدية</a>" in base and ">مدينون آخرون</a>" in base)
    seg = {u for u in links if "dim=" not in u}
    check("وصفحة كل زرٍّ منها محفوظةٌ على الجوال", seg and seg <= us, seg - us)
    v = mw._board(c, {"side": "aging", "cat": "act:voucher"}, B)
    check("و«سندات» في الرابط كالشاشة", "عميل سندات" in v[0]
          and "فهد السالم" in v[0] and "عميل البيع" not in v[0]
          and "cat=act" in v[3] + v[2] and 'name="cat"' in v[2], v[2][:300])
    cu = mw.page_html(c, {"tab": "customers", "side": "aging",
                          "party": "customer"}, B)
    check("وجهةٌ بعينها كذلك، وعنوانها باسمها", "عميل البيع" in cu
          and "مورد الأطقم" not in cu and "أعمار الديون — العملاء" in cu)
    by = mw._board(c, {"side": "aging", "cat": "act:buy"}, B)
    check("و«مشتريات»: «لنا عليهم» آخر الجدول", "لنا عليهم" in by[0]
          and "مورد الأطقم" in by[0])

print("═" * 62)
print(f"النتيجة: {len(OK)} ✔   {len(BAD)} ✘")
sys.exit(1 if BAD else 0)
