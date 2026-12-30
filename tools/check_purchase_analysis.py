# -*- coding: utf-8 -*-
"""قسم «المشتريات» في «تحليل مبيعات العملاء» (5.12.142).

    python3 tools/check_purchase_analysis.py

الطلب: «ابغا في شاشة تحليل مبيعات العملاء قسمين: مبيعات زي ما هو الآن،
ومشتريات نفسه ولكن على شاشة المشتريات ومرتجعات المشتريات، بنفس النظام
واللوحات وكل شي». ويُفحص: أن أرقام القسم هي أرقام الفواتير وقيودها، وأن كل
قسمٍ لا يعدّ ما في الآخر ولو كانت الجهة نفسها تبيع وتشتري، والمرتجع والملغى
والرقمان التجميعيان والفرز والتقرير والعيار والفترة والرصيد الافتتاحي
والسداد، والشاشة نفسها، والورقة وصورها، ورابط المدير وحفظه على الجوال.
"""
import datetime
import json
import os
import pathlib
import re
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
os.environ["JADEITE_DATA_DIR"] = tempfile.mkdtemp(prefix="buy_an_")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import main  # noqa: E402

for _l, f in main.prepare_steps():
    f()
from PyQt5 import QtWidgets  # noqa: E402

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
from database.database import db  # noqa: E402
from models import (entities, inventory as inv, invoices,  # noqa: E402
                    reversal, vouchers,
                    sales_analytics as sa)
from services import gold_math as gm, manager_web as mweb  # noqa: E402
from services import models_web as mw, print_manager as pm  # noqa: E402
from services.numfmt import f2  # noqa: E402

OK, BAD = [], []


def check(name, cond, info=""):
    (OK if cond else BAD).append(name)
    print(("  ✔ " if cond else "  ✘ ") + name + ("" if cond else f"  [{info}]"))


T = datetime.date.today()
D1, D2, D3 = (str(T - datetime.timedelta(days=n)) for n in (20, 10, 1))


def stub(c, no, g):
    return inv.create_return_stub(c, no, g, 0, 0, 0.5, 15, "t")["id"]


def buy(c, who, lines, day, back=False):
    fn = invoices.create_purchase_return if back else invoices.create_purchase
    return fn(c, who, [dict({"work_order_id": w, "wage_override": 10},
                            **({"weight": g} if g else {}))
                       for w, g in lines], day, "t", apply_vat=False)


def close(a, b):
    return abs(a - b) < 0.005


with db() as c:
    inv.create_work_orders_batch(
        c, [{"wo_no": n, "gold": g, "small_stones": 0, "big_stones": 0,
             "discount_rate": 0.5, "wage_per_gram": 20, "karat": 18}
            for n, g in (("00010", 100), ("0010", 50), ("901", 11))],
        D1, "t")
    W = {r[1]: r[0] for r in c.execute("SELECT id, work_order_no FROM"
                                       " work_orders")}
    S = entities.add_entity(c, "مورد الأطقم", "supplier", username="t",
                            open_gold=-7, open_cash=-70, opening_date=D1,
                            vat_number="300000000000003")
    S2 = entities.add_entity(c, "مورد بلا حركة", "supplier", username="t",
                             vat_number="300000000000013")
    C = entities.add_entity(c, "عميل نبيع له ونشتري منه", "customer",
                            username="t", open_gold=3, opening_date=D1)
    C2 = entities.add_entity(c, "عميل عادي", "customer", username="t")
    for n, g in (("B1", 10), ("B2", 20), ("B3", 40), ("B4", 6), ("B5", 9)):
        W[n] = stub(c, n, g)
    # المورد: B1 · B2 · 00010 (5) · 0010 (4) ثم B3، ويُردّ B2 و00010 (2)
    buy(c, S, [(W["B1"], 0), (W["B2"], 0), (W["00010"], 5),
               (W["0010"], 4)], D1)
    buy(c, S, [(W["B3"], 0)], D2)
    buy(c, S, [(W["B2"], 0), (W["00010"], 2)], D2, back=True)
    # ثم اشتُري B2 ثانيةً — فهو عندنا، وفي القائمة مرتين (الفرز يجمعهما)
    buy(c, S, [(W["B2"], 0)], D3)
    # فاتورةٌ أُلغيت بعكس ليست شراءً ولا مرتجعاً
    x = buy(c, S, [(W["B4"], 0)], D2)
    reversal.reverse(c, c.execute("SELECT entry_id FROM invoices WHERE id=?",
                                  (x["id"],)).fetchone()[0], "t", day=D2)
    # العميل: بيعٌ له وشراءٌ منه
    invoices.create_sale(c, C, [{"work_order_id": W["901"],
                                 "wage_override": 25}], D2, "t",
                         apply_vat=False)
    buy(c, C, [(W["B5"], 0)], D2)
    vouchers.create_voucher(c, "payment", D2, "t", entity_id=S, rows=[
        {"kind": "gold", "weight": 6, "karat": 18},
        {"kind": "cash", "amount": 150}])
    vouchers.create_voucher(c, "receipt", D2, "t", entity_id=S,
                            cash_amount=33)
    vouchers.create_voucher(c, "receipt", D2, "t", entity_id=C,
                            cash_amount=44)

BUY, SALE = sa.BUY, sa.SALE

print("── 1) اللوحات: أرقام فواتير المشتريات نفسها")
with db(readonly=True) as c:
    P = sa.all_panels(c, S, side=BUY)
    DT = {k: sa.panel_details(c, k, S, side=BUY)
          for k in ("sales", "returns", "net_sold", "collection")}
    doc = {k: c.execute(
        "SELECT ROUND(SUM(i.total_weight),3), ROUND(SUM(i.total_wages),2)"
        " FROM invoices i WHERE i.customer_id=? AND i.is_deleted=0 AND"
        " i.trade='purchase' AND i.kind=? AND i.id NOT IN (SELECT src_id FROM"
        " doc_reversals WHERE src_table='invoices') AND i.id NOT IN (SELECT"
        " rev_id FROM doc_reversals WHERE rev_table='invoices')",
        (S, k)).fetchone() for k in ("sale_return", "sale")}
    acc = c.execute("SELECT account_id FROM entities WHERE id=?",
                    (S,)).fetchone()[0]
    led = c.execute("SELECT SUM(l.gold_credit-l.gold_debit) FROM"
                    " journal_lines l JOIN journal_entries e ON"
                    " e.id=l.entry_id WHERE e.is_deleted=0 AND"
                    " l.account_id=?", (acc,)).fetchone()[0]
check("إجمالي المشتريات: 99 جم + الافتتاحي 7 — كفواتيرها",
      close(P["sales"]["weight"], 106) and close(doc["sale_return"][0], 99)
      and close(P["sales"]["opening"], 7), (P["sales"], tuple(
          doc["sale_return"])))
check("وأجورها أجور الفواتير", close(P["sales"]["wages"],
                                     doc["sale_return"][1]), P["sales"])
check("مرتجع المشتريات: 22 جم كفاتورته", close(P["returns"]["weight"], 22)
      and close(doc["sale"][0], 22), (P["returns"], tuple(doc["sale"])))
check("المشترى الفعلي = المشتريات − المرتجع (77)",
      close(P["net_sold"]["weight"], 77), P["net_sold"])
check("السداد: سند الصرف وحده (6 جم · 150) لا سند القبض",
      P["collection"] == {"count": 1, "cash": 150.0, "gold": 6.0},
      P["collection"])
check("والكل يطابق دفتر المورد: الافتتاحي + الفعلي − السداد",
      close(led, 7 + 77 - 6), led)
check("الملغاة بعكس ليست شراءً ولا مرتجعاً", "B4" not in
      [r["wo"] for k in DT for r in DT[k]], DT)
check("سطر الرصيد الافتتاحي أول الجدول موجباً (له)",
      DT["sales"][0]["wo"] == sa.OPENING_LABEL
      and close(DT["sales"][0]["weight"], 7), DT["sales"][:1])
net = {r["wo"]: r["weight"] for r in DT["net_sold"]}
check("الصافي لكل باركود: B1 · B2 (رُدّ ثم اشتُري) · B3 · والتجميعيان معاً 7",
      net == {"B1": 10.0, "B2": 20.0, "B3": 40.0, sa.ITALIAN_LABEL: 7.0}, net)
with db(readonly=True) as c:
    mrg = sa.panel_details(c, "sales", S, merged=True, side=BUY)
    rep = sa.report_net(P)
check("«فرز»: B2 سطرٌ واحد بمجموع وزنيه (40) والإجمالي كما هو",
      [r["weight"] for r in mrg if r["wo"] == "B2"] == [40.0]
      and [r["wo"] for r in DT["sales"]].count("B2") == 2
      and close(sum(r["weight"] for r in mrg), P["sales"]["weight"]), mrg)
check("«تقرير»: المستلم − المرتجع", close(rep["weight"], 84), rep)
with db(readonly=True) as c:
    a = sa.all_panels(c, S, D2, D2, BUY)
    b = sa.all_panels(c, S, D3, D3, BUY)
check("الفترة: يوم الشراء الثاني وحده", close(a["sales"]["weight"], 40)
      and close(a["returns"]["weight"], 22) and a["sales"]["opening"] == 0
      and close(b["sales"]["weight"], 20) and b["collection"]["count"] == 0,
      (a, b))
with db(readonly=True) as c:
    pl = sa.wo_places(c, [r["wo"] for r in DT["returns"]])
check("«الآن» في المرتجع: B2 عاد إلى الخزنة بشرائه ثانيةً",
      pl.get("B2") == "في الخزنة", pl)

with db() as c:
    S3 = entities.add_entity(c, "مورد رُدّ عليه", "supplier", username="t",
                             vat_number="300000000000023")
    W["B7"] = stub(c, "B7", 5)
    buy(c, S3, [(W["B7"], 0)], D2)
    buy(c, S3, [(W["B7"], 0)], D3, back=True)
with db(readonly=True) as c:
    q = sa.all_panels(c, S3, side=BUY)
    pl = sa.wo_places(c, ["B7"])
check("وما رُدّ ولم يعد: «عند» مورده، والصافي صفرٌ بلا سطر",
      pl == {"B7": "عند مورد رُدّ عليه"} and q["net_sold"]["count"] == 0
      and q["net_sold"]["weight"] == 0, (pl, q))

print("── 2) كل قسمٍ وحده ولو كانت الجهة نفسها")
with db(readonly=True) as c:
    cs, cb = sa.all_panels(c, C), sa.all_panels(c, C, side=BUY)
    ss = sa.all_panels(c, S)
check("العميل في المبيعات: بيعه وحده (11 + افتتاحي 3) وتحصيله",
      close(cs["sales"]["weight"], 14) and cs["returns"]["count"] == 0
      and cs["collection"]["cash"] == 44.0, cs)
check("وفي المشتريات: ما اشتريناه منه وحده (9) — ورصيده الافتتاحي لا يُكرَّر",
      close(cb["sales"]["weight"], 9) and cb["sales"]["opening"] == 0
      and cb["collection"]["count"] == 0, cb)
check("والمورد في المبيعات: لا بيع ولا مرتجع", ss["sales"]["count"] == 0
      and ss["returns"]["count"] == 0, ss)
with db(readonly=True) as c:
    ns = {r["name"] for r in sa.parties(c)}
    nb = {r["name"] for r in sa.parties(c, BUY)}
    internal = {r[0] for r in c.execute(
        "SELECT name FROM entities WHERE is_internal=1")}
check("قائمة المبيعات: العملاء وحدهم كما كانت",
      ns == {"عميل نبيع له ونشتري منه", "عميل عادي"}, ns)
check("قائمة المشتريات: الموردون ومن اشترينا منه — بلا الداخلية",
      {"مورد الأطقم", "مورد بلا حركة", "عميل نبيع له ونشتري منه"} <= nb
      and "عميل عادي" not in nb and not nb & internal, nb)

print("── 3) الشاشة: قسمان")
import ui.sales_analytics_screen as scr  # noqa: E402

ERR = []
scr.err = lambda _w, e: ERR.append(str(e))
w = scr.SalesAnalyticsScreen({"username": "t"})
w.resize(1300, 750)
w.show()
w.refresh()
app.processEvents()
check("قسمان «المبيعات» و«المشتريات»، والأول هو الظاهر",
      [w.sections.tabText(i) for i in range(w.sections.count())]
      == ["المبيعات", "المشتريات"] and w.current() is w.sales
      and w.purchases is None)
check("وقسم المبيعات كما كان: لوحاته وعنوانه",
      [col.title.text() for col in w.sales.columns.values()]
      == ["إجمالي المبيعات", "إجمالي المرتجعات", "إجمالي المباع الفعلي",
          "إجمالي التحصيل"] and "تحليل مبيعات العملاء" in
      w.sections.title.text())


def pick(sec, eid):
    sec.d_from.setDate(T - datetime.timedelta(days=60))
    sec.customer.setCurrentIndex(sec.customer.findData(eid))
    app.processEvents()


def table(sec, key):
    t = sec.columns[key].table
    return ([t.horizontalHeaderItem(i).text() for i in range(t.columnCount())],
            [[t.item(r, i).text() for i in range(t.columnCount())]
             for r in range(t.rowCount())])


pick(w.sales, C)
sold = {k: col.value.text() for k, col in w.sales.columns.items()}
w.sections.setCurrentIndex(1)
app.processEvents()
b = w.purchases
check("«المشتريات» يُفتح بلوحاته الأربع وعنوانه",
      b is not None and b.isVisible() and not w.sales.isVisible()
      and [col.title.text() for col in b.columns.values()]
      == ["إجمالي المشتريات", "إجمالي مرتجع المشتريات",
          "إجمالي المشترى الفعلي", "إجمالي السداد"]
      and "المشتريات" in w.sections.title.text())


def buttons(sec):
    return [x.text().replace("العميل", "·").replace("المورد", "·")
            for x in sec.findChildren(QtWidgets.QPushButton)
            if x.isVisibleTo(sec)]


check("وبأزرار قسم المبيعات نفسها", buttons(b) == buttons(w.sales)
      and len(buttons(b)) >= 9, (buttons(b), buttons(w.sales)))
pick(b, S)
val = {k: col.value.text() for k, col in b.columns.items()}
check("أرقام اللوحات", val == {
    "sales": "106.00 جم 18", "returns": "22.00 جم 18",
    "net_sold": "77.00 جم 18", "collection": "ذهب 6.00 · نقد 150.00"}, val)
h, rows = table(b, "returns")
check("جدول المرتجع بعمود «الآن»", h[-1] == "الآن"
      and ["B2", "20.00", "في الخزنة"] in rows, (h, rows))
check("وجدول السداد بالسند والذهب والنقد", table(b, "collection")[1][0][1:]
      == ["6.00", "150.00"], table(b, "collection"))
check("الرصيد المتبقي للمورد: 78 جم له", "الرصيد المتبقي للمورد" in
      b.remaining.text() and "78.00 جم عيار 18 (له)" in b.remaining.text(),
      b.remaining.text())
b.karat.setCurrentIndex(b.karat.findData(21))
check("العيار: 21", b.columns["sales"].value.text()
      == f"{f2(gm.from_base_karat(106, 21))} جم 21",
      b.columns["sales"].value.text())
b.karat.setCurrentIndex(b.karat.findData(18))
b.run_mode("report")
check("«تقرير»: ثلاث لوحات بلا جداول", b.columns["net_sold"].value.text()
      == "84.00 جم 18" and not b.columns["collection"].isVisible()
      and b.columns["sales"].title.text() == "المستلم (المشتريات)"
      and not b.columns["sales"].table.isVisible())
b.run_mode("detail")
b._sort_actions["sales"].trigger()
check("«فرز» المشتريات يُحفظ وحده ولا يمسّ فرز المبيعات",
      table(b, "sales")[0][0] == scr.WO_UNIQUE and w.sales.merged == set()
      and scr.AnalysisSection({"username": "t"}, BUY).merged == {"sales"}
      and scr.AnalysisSection({"username": "t"}).merged == set())
b.set_merged(())
w.sections.setCurrentIndex(0)
app.processEvents()
check("والعودة إلى المبيعات: عميلها وأرقامها كما تُركت",
      w.sales.customer.currentData() == C and sold ==
      {k: col.value.text() for k, col in w.sales.columns.items()}
      and "تحليل مبيعات العملاء" in w.sections.title.text(), sold)
with db() as c:
    W["B6"] = stub(c, "B6", 3)
    buy(c, S, [(W["B6"], 0)], str(T))
w.sections.setCurrentIndex(1)
app.processEvents()
check("شراءٌ جديد يظهر بمجرد العودة إلى القسم",
      b.columns["sales"].value.text() == "109.00 جم 18",
      b.columns["sales"].value.text())
SEEN = []
_old = pm.preview_document
pm.preview_document = lambda _p, t, i, **kw: SEEN.append((t, i, kw))
import ui.widgets.common as common  # noqa: E402

_ph = common.preview_photos
common.preview_photos = lambda _p, t, i, **kw: SEEN.append((t, i, kw))
b.print_report()
b.columns["returns"].photos.click()
b.customer_id = None
b.print_report()
pm.preview_document, common.preview_photos = _old, _ph
check("زرّا الطباعة: ورقة القسم وصور لوحته",
      [x[0] for x in SEEN] == ["customer_analytics", "panel_photos"]
      and all(x[1] == S and x[2]["side"] == BUY for x in SEEN), SEEN)
check("وبلا مورد: يُطلب اختياره — ولا خطأ غيره",
      ERR == ["اختر المورد أولاً"], ERR)

from ui.reports.factory_reports_screen import FactoryReportsScreen  # noqa: E402
from ui.main_window import MainWindow  # noqa: E402

fr = FactoryReportsScreen({"username": "t"})
check("شريط القسمين في رأس صفحة الشاشة — لا في رأس «تقارير المبيعات"
      " والإنتاج» حيث يظهر تقريرٌ غيره",
      MainWindow._page_sections(w) is w.sections
      and MainWindow._page_sections(fr) is None
      and fr.analytics.sections.bar.isVisibleTo(fr.analytics))

print("── 4) الورقة")
for t, i, kw in SEEN:
    h = pm.build_body(t, i, **kw)
    tx = re.sub(r"<style.*?</style>|<[^>]+>", " ", h, flags=re.S)
    if t == "customer_analytics":
        check("«تقرير المشتريات» بمسمّياته وأرقامه", all(
            s in tx for s in ("تقرير المشتريات", "اسم المورد", "مورد الأطقم",
                              "مرتجع المشتريات", "المشترى الصافي",
                              "السداد له", "B3", "109.00", "22.00", "80.00",
                              "دائن"))
              and "المصروف" not in tx and "العميل:" not in tx, tx[:600])
    else:
        check("ورقة صور مرتجع المشتريات: المورد واللوحة وباركودها",
              "المورد:" in tx and "إجمالي مرتجع المشتريات" in tx
              and "B2" in tx and "B1" not in tx, tx[:400])
h = pm.build_body("customer_analytics", C)
check("وورقة المبيعات كما كانت", "تقرير المبيعات" in h and "المصروف" in h
      and "اسم العميل" in h and "B5" not in h)
check("والطباعة بالصيغة الأخرى تُبنى", "تقرير المشتريات" in pm.build_html(
    "customer_analytics", S, side=BUY))

print("── 5) رابط المدير")
with db() as c:
    tok = mw.ensure_token(c)
    mw.set_enabled(c, True)
BASE = "/m/" + tok


def get(path, **q):
    r = mw.handle("GET", [tok] + path.split("/"), q, {}, None)
    b_ = r["body"]
    return r["code"], b_.decode("utf-8") if isinstance(b_, bytes) else b_


FR = str(T - datetime.timedelta(days=60))
code, h = get("analytics")
check("زرّا القسمين، والمبيعات هي المفتوحة", code == 200
      and re.search(r'<a class="on" href="[^"]*/analytics">', h)
      and f'href="{BASE}/analytics/buy"' in h and "اكتب اسم العميل" in h)
code, h = get("analytics/buy", c=str(S), **{"from": FR}, k="18", mf="1")
check("قسم المشتريات بأرقام الشاشة نفسها", code == 200
      and all(x in h for x in ("109.00 جم 18", "22.00 جم 18", "80.00 جم 18",
                               "ذهب 6.00 · نقد 150.00", "1 سند صرف",
                               "إجمالي المشترى الفعلي",
                               "81.00 جم عيار 18 (له)"))
      and f'action="{BASE}/analytics/buy"' in h
      and 'class="at in"' in h, code)
pr = re.search(r'id="anprint" href="([^"]+)"', h).group(1).replace("&amp;", "&")
ph = re.search(r'href="([^"]*panel_photos[^"]*p=returns[^"]*)"',
               h).group(1).replace("&amp;", "&")
from urllib.parse import parse_qsl, urlsplit  # noqa: E402

for name, u, want in (("تقرير", pr, "تقرير المشتريات"),
                      ("صور", ph, "إجمالي مرتجع المشتريات")):
    s = urlsplit(u)
    code, d = get(s.path[len(BASE) + 1:], **dict(parse_qsl(s.query)))
    check(f"زرّ «{name}» يفتح ورقة القسم", code == 200 and want in d
          and "المورد" in d, (code, u))
code, h = get("analytics/buy", c=str(S), **{"from": FR}, mode="report", k="18")
check("«تقرير» في الرابط", "المستلم (المشتريات)" in h and "87.00 جم 18" in h
      and h.count('class="ancol"') == 3)
code, h = get("analytics/buy", c=str(C2))
check("من لم نشترِ منه لا يُفتح في القسم", code == 200
      and 'class="ancol"' not in h)
code, h = get("analytics", c=str(S))
check("والمورد لا يُفتح في المبيعات", 'class="ancol"' not in h)
ids = lambda **q: {x["id"] for x in json.loads(get("api/cust", **q)[1])}  # noqa: E731
check("البحث: كل قسمٍ بجهاته", ids(q="عميل", s="buy") == {C}
      and ids(q="عميل") == {C, C2} and ids(q="مورد", s="buy") == {S, S2, S3}
      and ids(q="مورد") == set(), (ids(q="عميل", s="buy"), ids(q="مورد")))
with db(readonly=True) as c:
    lst = {x["u"] for x in mweb.offline_list(c, BASE)}
    ix = {x["id"]: x for x in mweb.offline_index(c)["party"]}
check("ويُحفظ على الجوال: القسم وصفحة كل من اشترينا منه",
      {f"{BASE}/analytics/buy", f"{BASE}/analytics/buy?c={S}",
       f"{BASE}/analytics/buy?c={C}", f"{BASE}/analytics?c={C}"} <= lst
      and f"{BASE}/analytics/buy?c={C2}" not in lst,
      [u for u in lst if "analytics" in u])
check("وفهرس البحث بلا جهاز يعرف جهات القسمين",
      ix[S]["b"] == 1 and ix[C]["b"] == 1 and ix[C2]["b"] == 0
      and ix[C]["c"] == 1 and ix[S]["c"] == 0)
with db() as c:
    mweb._set(c, mweb.K_OPS_PIN, mw._hash_pin("2468"))
    mweb._set(c, mweb.K_LOCKED, json.dumps(["analytics"]))
code, h = get("analytics/buy", c=str(S))
check("وقفل اللوحة يقفل القسمين وورقتيهما", 'class="ancol"' not in h
      and "تقرير المشتريات" not in get(f"doc/customer_analytics/{S}",
                                       s="buy")[1])

print(f"\nالنتيجة: {len(OK)} ✔   {len(BAD)} ✘")
sys.exit(1 if BAD else 0)
