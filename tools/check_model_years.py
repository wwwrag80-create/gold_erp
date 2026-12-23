"""الموديلات عبر السنوات: الأعمار · ربحية الموديل · الدليل (5.12.88).

    python3 tools/check_model_years.py

* أعمار الموديلات: صفٌّ واحد لكل موديل — صورته وعدده وأكثر عمرٍ وأقله — في
  الخزنة وفي الخارج، و«التفاصيل» كل أرقام تشغيله بأعمارها.
* ربحية الموديل: العدد = الوارد + المرتجع − المبيعات = ما في الخزنة فعلاً، في
  كل صفٍّ وكل فترة: بيعٌ على جزءين، ومرتجعٌ متكرّر، وفاتورةٌ محذوفة، وأخرى
  ملغاةٌ بعكس، ومشتريات.
* السنة الجديدة: كل الشاشات صافية إلا الدليل والأعمار والربحية — لا طقم
  يُعدّ مرتين، ولا عمرٌ يبدأ من جديد، ولا صورةٌ تضيع؛ وإدخال الطقم برقمه في
  الأرصدة الافتتاحية يأتي ببياناته وصورته ويدخل موديلَه.
* والسنوات السابقة تُقرأ ولا تُمسّ.
"""
import datetime
import hashlib
import os
import pathlib
import sqlite3
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
T = tempfile.mkdtemp(prefix="model_years_")
os.environ["JADEITE_DATA_DIR"] = T
os.environ["GOLD_ERP_DATA_DIR"] = T
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import config  # noqa: E402
import main  # noqa: E402
from PyQt5 import QtCore, QtGui, QtWidgets  # noqa: E402

from database.database import db  # noqa: E402
from models import doc_delete, inventory as inv, invoices  # noqa: E402
from models import model_orders  # noqa: E402
from models import model_profit as mp, model_years as my  # noqa: E402
from models import models_catalog as mc, opening_stock as ops  # noqa: E402
from models import reversal, stock_aging as sa  # noqa: E402
from models.entities import add_entity  # noqa: E402
from services import login_flow, models_web as mw, tenant_db  # noqa: E402
from services import work_year, year_db  # noqa: E402

OK, BAD = [], []


def check(name, cond, info=""):
    (OK if cond else BAD).append(name)
    print(("  ✔ " if cond else "  ✘ ") + name + ("" if cond else f"  [{info}]"))


tenant_db.set_active_tenant("factory-M-8888")
for _l, f in main.prepare_steps():
    f()
login_flow.bootstrap_tenant_db()
app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
Y = datetime.date.today().year
TODAY = datetime.date.today()
D0 = TODAY.isoformat()


def ago(n):
    return (TODAY - datetime.timedelta(days=n)).isoformat()


def batch(c, rows, day):
    inv.create_work_orders_batch(c, [
        dict({"gold": 10, "small_stones": 0, "big_stones": 0,
              "wage_per_gram": 5}, wo_no=n, model_no=m, **kw)
        for n, m, kw in rows], day, "t")


def wid(c, no):
    return inv.get_wo_by_no(c, no)["id"]


def sale(c, who, nos, day, **kw):
    return invoices.create_sale(c, who, [dict(
        {"work_order_id": wid(c, n)}, **kw) for n in nos], day, "t",
        apply_vat=False)


def ret(c, who, nos, day):
    return invoices.create_sale_return(
        c, who, [{"work_order_id": wid(c, n)} for n in nos], day, "t",
        apply_vat=False)


def rows_ok(rows):
    """العدد = قبل الفترة + الوارد + المرتجع − المبيعات في كل صفّ."""
    return [r["model"] for r in rows if not r["by_weight"] and
            r["before"] + r["supply"] + r["back"] - r["out"] != r["count"]]


def vault(c):
    """أطقم الخزنة فعلاً في هذه القاعدة: {مفتاح الموديل: عددها}."""
    out = {}
    for r in c.execute("SELECT model_no m FROM work_orders WHERE is_deleted=0"
                       " AND status='in_stock' AND is_bulk=0"
                       " AND COALESCE(is_service,0)=0"
                       " AND work_order_no NOT LIKE '⚖%'"):
        k = mc.canon_model(r["m"])
        out[k] = out.get(k, 0) + 1
    return out


def by(rows, key="model"):
    return {mc.canon_model(r[key]): r for r in rows}


print("── 1) سنةٌ واحدة: الأعمار والعدد من الوارد والمرتجع والمبيعات")
with db() as c:
    A = add_entity(c, "محل النور", "customer", username="t")
    B = add_entity(c, "محل الأمل", "customer", username="t")
    batch(c, [("100", "A", {}), ("101", "A", {}), ("102", "a", {})], ago(300))
    batch(c, [("103", " A ", {}), ("104", "A", {})], ago(40))
    batch(c, [("200", "B", {}), ("201", "B", {}), ("202", "B", {})], ago(120))
    batch(c, [("300", "C", {}), ("301", "C", {})], ago(200))
    batch(c, [("400", "", {})], ago(15))
    batch(c, [("00010", None, {"gold": 500})], ago(100))
    sale(c, A, ["100"], ago(250))
    ret(c, A, ["100"], ago(20))                 # رجع: عمره من اليوم العشرين
    sale(c, A, ["101"], ago(100))               # خرج وبقي خارجاً
    sale(c, B, ["200", "201"], ago(90))
    ret(c, B, ["200"], ago(80))
    sale(c, A, ["200"], ago(70))
    ret(c, A, ["200"], ago(60))                 # خرج مرتين ورجع مرتين
    sale(c, A, ["202"], ago(50), weight=4)      # جزءٌ: ما زال في الخزنة
    sale(c, B, ["300"], ago(30), weight=6)
    sale(c, B, ["300"], ago(28), weight=4)      # خرج آخره: خروجٌ واحد
    bad = sale(c, B, ["301"], ago(27))
    e = c.execute("SELECT entry_id FROM invoices WHERE id=?",
                  (bad["id"] if isinstance(bad, dict) else bad,)).fetchone()
    reversal.reverse(c, e["entry_id"], "t", ago(26))
    sale(c, B, ["00010"], ago(26), weight=30)
IMG = {}
for m, col in (("A", "#c08020"), ("B", "#2080c0"), ("C", "#308050")):
    im = QtGui.QImage(80, 60, QtGui.QImage.Format_RGB32)
    im.fill(QtGui.QColor(col))
    p = pathlib.Path(T) / f"{m}_src.png"
    im.save(str(p))
    mc.set_image(m, p)
with db(readonly=True) as c:
    R = sa.report(c)
    P = by(mp.by_stock(c))
    V = vault(c)
I, O = by(R["in_models"]), by(R["out_models"])
check("الموديل صفٌّ واحد مهما كُتب رقمه (A · a · « A »)",
      len(I) == len(R["in_models"]) and I["a"]["count"] == 4,
      [(m["model"], m["count"]) for m in R["in_models"]])
check("أكثر عمرٍ وأقل عمر في الخزنة: ٣٠٠ و٢٠ (المرتجع يبدأ من رجوعه)",
      (I["a"]["oldest"], I["a"]["newest"]) == (300, 20),
      (I["a"]["oldest"], I["a"]["newest"]))
check("وتفاصيله كل أرقام تشغيله بأعمارها — الأقدم أولاً",
      [(x["wo_no"], x["days"]) for x in I["a"]["rows"]]
      == [("102", 300), ("103", 40), ("104", 40), ("100", 20)],
      [(x["wo_no"], x["days"]) for x in I["a"]["rows"]])
check("والخارج صفٌّ لكل موديل كذلك: عدده وأعماره وعند من",
      O["a"]["count"] == 1 and O["a"]["oldest"] == 100
      and O["a"]["rows"][0]["holder"] == "محل النور"
      and O["b"]["count"] == 1 and O["c"]["count"] == 1,
      [(m["model"], m["count"], m["oldest"]) for m in R["out_models"]])
check("الطقم المباع على جزءين عمره في الخارج من آخر خروج",
      O["c"]["oldest"] == 28, O["c"]["oldest"])
check("والرقم التجميعي خارج الموديلات بلا عمر",
      R["bulk"]["count"] == 1 and "ايطاليات" not in I, R["bulk"])
check("العدد يطابق ما في الخزنة فعلاً لكل موديل",
      {k: r["count"] for k, r in P.items() if r["count"]} == V,
      ({k: r["count"] for k, r in P.items()}, V))
check("والعدد = الوارد + المرتجع − المبيعات في كل صفّ",
      not rows_ok(P.values()), rows_ok(P.values()))


def q4(r):
    return (r["count"], r["supply"], r["back"], r["out"])


check("A: وارد ٥ + مرتجع ١ − مبيعات ٢ = ٤", q4(P["a"]) == (4, 5, 1, 2), q4(P["a"]))
check("B: وارد ٣ + مرتجع ٢ − مبيعات ٣ = ٢ (وجزءٌ بِيع لا يُخرج الطقم)",
      q4(P["b"]) == (2, 3, 2, 3), q4(P["b"]))
check("C: بيعٌ على جزءين مرةٌ واحدة، والفاتورة الملغاة بعكسٍ لا تُعدّ",
      q4(P["c"]) == (1, 2, 0, 1), q4(P["c"]))
check("والأعداد نفسها في الأعمار والربحية",
      all(I.get(k, {"count": 0})["count"] == r["count"]
          for k, r in P.items() if not r["by_weight"]))
check("والتجميعي رصيدٌ بالوزن في الربحية", P["ايطاليات"]["by_weight"],
      P.get("ايطاليات"))
with db(readonly=True) as c:
    part = by(mp.by_stock(c, ago(85), D0))
    mid = by(mp.by_stock(c, ago(400), ago(65)))
check("فترةٌ من وسط السنة: «قبل الفترة» يكمل الجمع والعدد نفسه",
      not rows_ok(part.values()) and part["b"]["before"] == 1
      and all(part[k]["count"] == P[k]["count"] for k in part
              if not part[k]["by_weight"]), q4(part["b"]))
check("وفترةٌ منتهيةٌ قبل اليوم: العدد كما كان يومها",
      mid["b"]["count"] == 1 and mid["c"]["count"] == 2
      and not rows_ok(mid.values()), (q4(mid["b"]), q4(mid["c"])))
with db() as c:
    s = sale(c, A, ["103"], ago(5))
    s = s["id"] if isinstance(s, dict) else s
    mid_n = by(mp.by_stock(c))["a"]["count"]
    e = c.execute("SELECT entry_id FROM invoices WHERE id=?", (s,)).fetchone()
doc_delete.delete_document(e["entry_id"], "t", "حذف")
with db(readonly=True) as c:
    back_n = by(mp.by_stock(c))["a"]["count"]
check("البيع يُنقص العدد فوراً وحذف فاتورته يعيده", (mid_n, back_n) == (3, 4),
      (mid_n, back_n))

print("── 2) الشاشتان")
from ui.reports.stock_aging_screen import StockAgingScreen  # noqa: E402
from ui.reports.model_profit_screen import ModelProfitScreen  # noqa: E402

U = {"username": "t", "role": "admin"}


def heads(t):
    return [t.horizontalHeaderItem(i).text() for i in range(t.columnCount())]


def col(t, c):
    return [t.item(i, c).text() for i in range(t.rowCount())]


def pump(n=12):
    for _ in range(n):
        app.processEvents()


ag = StockAgingScreen(U)
ag.load()
pump()
h = heads(ag.t_items)
check("أعمدة الأعمار كما طُلبت: الصورة · الموديل · العدد · أكثر عمر · أقل عمر"
      " · الوزن · التفاصيل",
      h[:5] == ["الصورة", "الموديل", "العدد", "أكثر عمر (يوم)",
                "أقل عمر (يوم)"] and h[-1] == "التفاصيل", h)
check("والخارج بالأعمدة نفسها", heads(ag.t_out) == h, heads(ag.t_out))
names = col(ag.t_items, 1)
check("ولا يتكرّر موديلٌ في الجدول", len(names) == len(set(names)), names)
row = names.index("A")
check("وصورة الموديل بجانبه — في الخزنة وفي الخارج",
      not ag.t_items.item(row, 0).icon().isNull()
      and not ag.t_out.item(col(ag.t_out, 1).index("A"), 0).icon().isNull())
shown = {}


def _peek(where):
    d = ag._last_details
    shown[where] = (heads(d.table), [[d.table.item(i, c).text() for c in
                                      range(d.table.columnCount())]
                                     for i in range(d.table.rowCount())])
    d.accept()


for where, t in (("in", ag.t_items), ("out", ag.t_out)):
    QtCore.QTimer.singleShot(0, lambda w=where: _peek(w))
    t.cellClicked.emit(col(t, 1).index("A"), h.index("التفاصيل"))
check("«التفاصيل» تفتح أرقام تشغيل الموديل كلها بأعمارها",
      [r[:2] for r in shown["in"][1]]
      == [["102", "300"], ["103", "40"], ["104", "40"], ["100", "20"]],
      shown.get("in"))
check("وفي الخارج: الرقم وعمره وعند من",
      shown["out"][1][0][:3] == ["101", "100", "محل النور"], shown.get("out"))
ag.t_items.horizontalHeader().sectionClicked.emit(2)
check("فرز الجدول يُبقي الإجمالي آخره والتفاصيل على موديلها",
      col(ag.t_items, 1)[-1] == "الإجمالي"
      and ag.t_items.item(col(ag.t_items, 1).index("B"), 1)
      .data(QtCore.Qt.UserRole + 11) == "B", col(ag.t_items, 1))
pr = ModelProfitScreen(U)
pr.load()
pump()
h = heads(pr.table)
check("أعمدة الربحية: رقم الموديل · العدد · المباع · المخزون (5.12.89)",
      h[1:5] == ["رقم الموديل", "العدد", "المباع (في الخارج)",
                 "المخزون (الموجود حالياً)"], h)
r = col(pr.table, 1).index("A")
check("وصفّ A: ٥ قطعٍ بلا تكرار = ١ في الخارج + ٤ في المخزون",
      [pr.table.item(r, c).text() for c in range(2, 5)] == ["5", "1", "4"],
      [pr.table.item(r, c).text() for c in range(2, 5)])
check("والفترة تبدأ وحدها من أول حركة",
      pr.d_from.date().toString("yyyy-MM-dd") == ago(300),
      pr.d_from.date().toString("yyyy-MM-dd"))
pr.d_from.setDate(QtCore.QDate.fromString(ago(85), "yyyy-MM-dd"))
pr.load()
pump()
r = col(pr.table, 1).index("A")
check("وفترةٌ من وسطها: العدد والمباع والمخزون هي نفسها (حالٌ لا حركة)",
      [pr.table.item(r, c).text() for c in range(2, 5)] == ["5", "1", "4"]
      and heads(pr.table) == h, heads(pr.table))
from services import print_manager as pm  # noqa: E402
html = pm.build_body("stock_aging", 0, as_of=D0, detail=True)
check("وورقة الطباعة: صفٌّ للموديل وتحته أرقامه (عمرها)",
      html.count("<b>A</b>") == 2 and "<b>102</b> (300)" in html
      and "محل النور" in html, html.count("<b>A</b>"))

print("── 3) سنةٌ جديدة: الشاشات صافية إلا الموديلات")
MAIN = str(config.DB_PATH)
NEW = Y + 1
OPEN = f"{NEW}-01-01"
year_db.start_fresh_year(NEW, "t")
year_db.activate(NEW)
login_flow.bootstrap_tenant_db()
with db() as c:
    work_year.set_year(c, "t", NEW)


def digest(p):
    c0 = sqlite3.connect(p)
    try:
        return hashlib.sha256("\n".join(c0.iterdump()).encode()).hexdigest()
    finally:
        c0.close()


H0 = digest(MAIN)
with db(readonly=True) as c:
    ORD = {m["model"]: (m["in_count"], m["out_count"])
           for m in model_orders.catalog(c)}
    empty = all(c.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] == 0
                for t in ("work_orders", "invoices", "journal_entries",
                          "vouchers"))
    # بيوم التقرير نفسه: الشاشة في سنةٍ لم يأتِ يومها تحسب حتى أولها (5.12.95)
    R1 = sa.report(c, datetime.date.today().isoformat())
    P1 = by(mp.by_stock(c))
    L1 = {m["model"]: m for m in mc.list_models(c)}
    F1 = mc.full_catalog(c)
    N1 = mc.model_names(c)
    G1, _s1, _t1 = mw._guide(c, "/m/x", "all", "az", mw._img_versions(), "جم",
                             "")
I1, O1 = by(R1["in_models"]), by(R1["out_models"])
check("السنة الجديدة فارغةٌ من كل حركة", empty)
check("وأعمار الموديلات محفوظةٌ كما كانت — في الخزنة والخارج",
      [(m["model"], m["count"], m["oldest"], m["newest"])
       for m in R1["in_models"] + R1["out_models"]]
      == [(m["model"], m["count"], m["oldest"], m["newest"])
          for m in R["in_models"] + R["out_models"]],
      [(m["model"], m["count"], m["oldest"]) for m in R1["in_models"]])
check("وربحية الموديل محفوظة: الأعداد والأوزان والأجور",
      {k: (q4(r), round(r["net_weight"], 3), round(r["wages"], 2))
       for k, r in P1.items()}
      == {k: (q4(r), round(r["net_weight"], 3), round(r["wages"], 2))
          for k, r in P.items()}, {k: q4(r) for k, r in P1.items()})
check("والدليل بموديلاته وصورها وأعدادها",
      L1["A"]["in_count"] + L1["A"]["out_count"]
      + sum(L1[m]["count"] for m in L1 if m != "A"
            and mc.canon_model(m) == "a") == 5
      and mc.image_path("A") is not None and "🖼" not in L1, L1.get("A"))
check("ومعلّمٌ أنها من سنةٍ سابقة ولم تدخل هذه (بلا معرّفٍ يُعدَّل به)",
      all(i["id"] is None and i["year"] == Y for g in F1.values()
          for i in g["in_stock"] + g["sold"])
      and R1["pending"] == R1["total"]["count"], R1["pending"])
check("وأرقام الموديلات تُقترح في التوريد", {"A", "B", "C"} <= set(N1), N1)
check("ورابط المدير: دليل الموديلات كذلك", "الموديل A" in G1 and "102" in G1)

check("وشاشة طلبات الموديلات بأعداد الدليل نفسها",
      ORD["B"] == (L1["B"]["in_count"], L1["B"]["out_count"]) == (2, 1),
      ORD)

print("── 4) الرصيد الافتتاحي برقم التشغيل: بياناته وصورته وعمره")
with db(readonly=True) as c:
    w = ops.wo_info(c, "102")
    s0 = ops.wo_info(c, "101")
check("رقم التشغيل يأتي ببياناته المحفوظة وموديله",
      w["state"] == "prev" and w["year"] == Y
      and float(w["row"]["gold_weight"]) == 10
      and mc.image_path("A") is not None, w)
from ui.opening_stock_screen import OpeningStockScreen  # noqa: E402
os_ = OpeningStockScreen(U)
os_.o_no.setText("102")
os_.lookup_wo()
pump()
check("وصورة موديله تظهر بجانبه في شاشة الأرصدة الافتتاحية",
      os_.o_pic.pixmap() is not None and not os_.o_pic.pixmap().isNull())


def opening(c, nos, day=OPEN):
    rows = []
    for n in nos:
        o = ops.prev_row(c, n)
        rows.append({"wo_no": n, "model_no": o["model_no"],
                     "gold": o["gold_weight"], "small_stones": 0,
                     "big_stones": 0, "discount_rate": o["discount_rate"],
                     "wage_per_gram": o["wage_per_gram"]})
    return ops.post(c, [], rows, day, "t")


T1 = f"{NEW}-01-10"


def days_to(d_old, d_new=T1):
    return (datetime.date.fromisoformat(d_new)
            - datetime.date.fromisoformat(d_old)).days


with db() as c:
    opening(c, ["102", "103", "200"])
with db(readonly=True) as c:
    R2 = sa.report(c, T1)
    P2 = by(mp.by_stock(c, None, T1))
    F2 = mc.full_catalog(c)
    L2 = {m["model"]: m for m in mc.list_models(c)}
I2 = by(R2["in_models"])
got = {x["wo_no"]: x for x in I2["a"]["rows"]}
check("العمر يكمل من أول دخول لا من يوم الرصيد الافتتاحي",
      got["102"]["days"] == days_to(ago(300)) and got["102"]["how"] == "توريد"
      and got["102"]["year"] is None, got["102"])
check("ومرتجعُ السنة السابقة عمره من يوم رجوعه",
      by(R2["in_models"])["b"]["rows"][0]["wo_no"] == "202"
      and {x["wo_no"]: x["days"] for x in I2["b"]["rows"]}["200"]
      == days_to(ago(60)))
check("ولا طقم يُعدّ مرتين: الأعداد نفسها بعد الإدخال",
      {k: r["count"] for k, r in I2.items()}
      == {k: r["count"] for k, r in I.items()}
      and {k: q4(r) for k, r in P2.items()} == {k: q4(r) for k, r in P.items()},
      {k: q4(r) for k, r in P2.items()})
check("وما لم يُدخل بعد يُعدّ في «pending»",
      R2["pending"] == R1["pending"] - 3, R2["pending"])
i102 = next(i for g in F2.values() for i in g["in_stock"] if i["wo"] == "102")
check("وفي الدليل دخل موديلَه بمعرّفٍ حيّ وتاريخ دخوله الأول",
      i102["id"] and not i102.get("year") and i102["date"] == ago(300), i102)
check("ومجموع الدليل لم يتغيّر",
      sum(m["count"] for m in L2.values())
      == sum(m["count"] for m in L1.values()))

print("── 5) الحركة عبر السنوات")
with db() as c:
    sale(c, B, ["102"], f"{NEW}-01-03")           # بِيع في السنة الجديدة
    st = inv.create_return_stub(c, "101", 10, 0, 0, 0.5, 5, "t")
    mc.assign_model(c, st["id"], "A", "t")
    ret(c, A, ["101"], f"{NEW}-01-04")            # بِيع العام الماضي ورجع الآن
    batch(c, [("201", "D", {"gold": 33})], f"{NEW}-01-05")  # رقمٌ أُعيد استعماله
    batch(c, [("900", "A", {})], f"{NEW}-01-06")
with db(readonly=True) as c:
    R3 = sa.report(c, T1)
    P3 = by(mp.by_stock(c, None, T1))
    A3 = by(mp.by_stock(c, OPEN, T1))
I3, O3 = by(R3["in_models"]), by(R3["out_models"])
check("طقمٌ بِيع العام الماضي ورجع الآن: عاد إلى الخزنة وعمره من رجوعه",
      {x["wo_no"]: x["days"] for x in I3["a"]["rows"]}.get("101")
      == days_to(f"{NEW}-01-04")
      and "101" not in [x["wo_no"] for x in O3["a"]["rows"]],
      I3["a"]["rows"])
check("وما بِيع الآن خرج من الخزنة إلى الخارج عند صاحبه",
      [(x["wo_no"], x["holder"]) for x in O3["a"]["rows"]]
      == [("102", "محل الأمل")], O3["a"]["rows"])
check("A عبر السنتين: وارد ٦ + مرتجع ٢ − مبيعات ٣ = ٥",
      q4(P3["a"]) == (5, 6, 2, 3), q4(P3["a"]))
check("رقمٌ أُعيد استعماله قطعةٌ أخرى: الجديدة في D والقديمة ما زالت في الخارج",
      q4(P3["d"]) == (1, 1, 0, 0) and
      [x["wo_no"] for x in O3["b"]["rows"]] == ["201"], O3.get("b"))
check("والفترة من أول السنة الجديدة: قبلها ٤ + وارد ١ + مرتجع ١ − مبيعات ١",
      (A3["a"]["before"], *q4(A3["a"])[1:], A3["a"]["count"])
      == (4, 1, 1, 1, 5) and not rows_ok(A3.values()), A3["a"])
check("والمعادلة صحيحةٌ في كل صفّ عبر السنوات", not rows_ok(P3.values()),
      rows_ok(P3.values()))
check("والأعمار والربحية بعددٍ واحد",
      all(I3.get(k, {"count": 0})["count"] == r["count"]
          for k, r in P3.items() if not r["by_weight"]))
with db(readonly=True) as c:
    days = [d["date"] for d in mc.received_days(c)]
    rec = mc.received(c, ago(300), ago(300))
it = {i["wo"]: i for m in rec["models"] for i in m["items"]}
check("«الوارد بتاريخ» يُري أيام السنوات السابقة ومكان القطعة اليوم",
      ago(300) in days and f"{NEW}-01-05" in days
      and it["102"]["holder"] == "محل الأمل" and it["101"]["safe"],
      (days, it.get("102")))

print("── 6) إعادة التسمية والحذف في السنة الجديدة")
with db() as c:
    c.execute("DELETE FROM app_settings WHERE key LIKE 'desk_guard%'")
    r = mc.rename_model(c, "B", "B-NEW", "t")
with db(readonly=True) as c:
    L4 = {m["model"]: m for m in mc.list_models(c)}
    O4 = by(sa.report(c, T1)["out_models"])
    w = ops.wo_info(c, "202")
check("الاسم الجديد يشمل قطع السنة السابقة، والصورة معه",
      "B" not in L4 and L4["B-NEW"]["count"] == 3 and r["count"] == 3
      and mc.image_path("B-NEW") is not None and "b-new" in O4,
      (r, sorted(L4)))
check("ورقمُ تشغيلٍ منه يأتي بالاسم الجديد", w["row"]["model_no"] == "B-NEW",
      w["row"]["model_no"])
from ui.models_screen import ModelsScreen  # noqa: E402
ms = ModelsScreen(U)
ms.refresh(force=True)
pump()
tx = [ms.model.item(i, 0).text() for i in range(ms.model.rowCount())]
check("وشاشة الدليل تعرضها كلها بصورها",
      any("B-NEW" in x and "🖼" in x for x in tx)
      and any(x.endswith("الموديل C") for x in tx), tx)
node = next(ms.model.item(i, 0) for i in range(ms.model.rowCount())
            if "الموديل C" in ms.model.item(i, 0).text())
ms._build_model(node)
leaves = [node.child(a, 0).child(b, k).text() for a in range(node.rowCount())
          for b in range(node.child(a, 0).rowCount()) for k in (0, 3)]
check("وقطعة السنة السابقة مكتوبٌ بجانبها سنتها", any(f"سنة {Y}" in x
                                                       for x in leaves), leaves)
check("والسنة السابقة لم تُمسّ: قاعدتها كما هي حرفاً بحرف",
      digest(MAIN) == H0)

print("── 7) سنةٌ ثالثة، والعودة إلى الأولى")
year_db.start_fresh_year(NEW + 1, "t")
year_db.activate(NEW + 1)
login_flow.bootstrap_tenant_db()
with db(readonly=True) as c:
    R5 = sa.report(c, f"{NEW + 1}-01-01")
    P5 = by(mp.by_stock(c, None, f"{NEW + 1}-01-01"))
    imp = {r["work_order_no"] for r in year_db.prev_in_stock()}
    old = ops.wo_info(c, "300")
check("السنة الثالثة ترى السنتين قبلها بالأعداد نفسها",
      q4(P5["a"]) == q4(P3["a"]) and not rows_ok(P5.values()), q4(P5["a"]))
check("والقطعة من السنة الأولى تأتي ببياناتها (لا السابقة وحدها)",
      old["state"] == "prev" and old["year"] == Y, old["state"])
check("واستيراد أطقم الخزنة يشمل ما بقي من السنتين",
      imp == {"103", "200", "101", "900", "201",
              "100", "104", "202", "301", "400"}, sorted(imp))
year_db.activate(Y)
with db(readonly=True) as c:
    R6 = sa.report(c)
    P6 = by(mp.by_stock(c))
check("والعودة إلى السنة الأولى: أرقامها وحدها كما كانت",
      {k: q4(r) for k, r in P6.items()} == {k: q4(r) for k, r in P.items()}
      and R6["pending"] == 0 and not my.extra(sqlite3.connect(":memory:")))

print(f"\nالنتيجة: {len(OK)} ✔   {len(BAD)} ✘")
sys.stdout.flush()
os._exit(1 if BAD else 0)
