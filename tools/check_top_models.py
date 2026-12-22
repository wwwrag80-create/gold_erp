"""الأكثر مبيعاً بالصافي — بصورته (5.12.9).

    python3 tools/check_top_models.py

* «ربحية الموديل» ← «ما كسب»: الترتيب بالأكثر مبيعاً صافياً (مباع −
  مرتجع، ثم الوزن)، وصورة كل موديلٍ بجانبه، وبطاقة «الأكثر مبيعاً» بصورته.
* «ملف الجهة» ← «موديلاته»: أكثر ما أخذته الجهة بالصافي أولاً، بصورته،
  وبطاقته في رأس القسم.
"""
import datetime
import os
import pathlib
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
T = tempfile.mkdtemp(prefix="topmodels_")
os.environ["JADEITE_DATA_DIR"] = T
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import main  # noqa: E402

for _l, f in main.prepare_steps():
    f()
from PyQt5 import QtCore, QtGui, QtWidgets  # noqa: E402

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
from database.database import db  # noqa: E402
from models import dossier, inventory, invoices  # noqa: E402
from models import models_catalog as mc  # noqa: E402
from models.entities import add_entity  # noqa: E402

OK, BAD = [], []


def check(name, cond, info=""):
    (OK if cond else BAD).append(name)
    print(("  ✔ " if cond else "  ✘ ") + name + ("" if cond else f"  [{info}]"))


D = datetime.date.today()
D0 = (D - datetime.timedelta(days=20)).isoformat()
D1 = (D - datetime.timedelta(days=10)).isoformat()
D2 = (D - datetime.timedelta(days=5)).isoformat()
# TA: بِيع ٥ ورجع ٣ ← صافي ٢ · TB: بِيع ٣ ← صافي ٣ (الأعلى) · TC: بِيع ١
plan = {"TA": 5, "TB": 3, "TC": 1}
with db() as c:
    A = add_entity(c, "عميل الموديلات", "customer", username="t")
    n = 70000
    rows = []
    for m, k in plan.items():
        for _ in range(k):
            n += 1
            rows.append({"wo_no": str(n), "model_no": m, "gold": 10,
                         "small_stones": 0, "big_stones": 0,
                         "wage_per_gram": 5})
    inventory.create_work_orders_batch(c, rows, D0, "t")
    W = {}
    for r in c.execute("SELECT id, model_no FROM work_orders WHERE"
                       " work_order_no LIKE '700%' ORDER BY id"):
        W.setdefault(r["model_no"], []).append(r["id"])
    invoices.create_sale(c, A, [{"work_order_id": i} for m in W
                                for i in W[m]], D1, "t", apply_vat=False)
    invoices.create_sale_return(c, A, [{"work_order_id": i}
                                       for i in W["TA"][:3]], D2, "t",
                                apply_vat=False)
    # 5.12.10: «tb» و«T٣» كتابتان أخريان لموديلين موجودين — وطقمٌ من
    # مرتجع TA بِيع ثانيةً لجهةٍ أخرى
    B = add_entity(c, "عميل آخر", "customer", username="t")
    inventory.create_work_orders_batch(c, [
        {"wo_no": "70901", "model_no": "tb", "gold": 10, "small_stones": 0,
         "big_stones": 0, "wage_per_gram": 5},
        {"wo_no": "70902", "model_no": " TB ", "gold": 10, "small_stones": 0,
         "big_stones": 0, "wage_per_gram": 5}], D0, "t")
    x1, x2 = [r["id"] for r in c.execute(
        "SELECT id FROM work_orders WHERE work_order_no IN ('70901','70902')"
        " ORDER BY work_order_no")]
    invoices.create_sale(c, A, [{"work_order_id": x1}], D2, "t",
                         apply_vat=False)
    invoices.create_sale(c, B, [{"work_order_id": W["TA"][0]}], D2, "t",
                         apply_vat=False)
    # 5.12.11: طقم TC رجع ثم بِيع ثم رجع ثانيةً — مرتجعان لقطعةٍ واحدة
    d = lambda n: (D - datetime.timedelta(days=n)).isoformat()  # noqa: E731
    tc = W["TC"][0]
    invoices.create_sale_return(c, A, [{"work_order_id": tc}], d(4), "t",
                                apply_vat=False)
    invoices.create_sale(c, B, [{"work_order_id": tc}], d(3), "t",
                         apply_vat=False)
    invoices.create_sale_return(c, B, [{"work_order_id": tc}], d(2), "t",
                                apply_vat=False)
    inventory.create_work_orders_batch(c, [
        {"wo_no": f"7099{k}", "model_no": "TZ", "gold": 10, "small_stones": 0,
         "big_stones": 0, "wage_per_gram": 5} for k in (1, 2)], D0, "t")
for m, col in (("TA", "#c08020"), ("TB", "#2080c0")):
    im = QtGui.QImage(60, 60, QtGui.QImage.Format_RGB32)
    im.fill(QtGui.QColor(col))
    p = pathlib.Path(T) / f"{m}.png"
    im.save(str(p))
    mc.set_image(m, p)

print("── ربحية الموديل")
from ui.reports.model_profit_screen import ModelProfitScreen  # noqa: E402
s = ModelProfitScreen({"username": "t"})
s.d_from.setDate(QtCore.QDate.fromString(D0, "yyyy-MM-dd"))
s.d_to.setDate(QtCore.QDate.fromString(D.isoformat(), "yyyy-MM-dd"))
s.load()
for _ in range(10):
    app.processEvents()
order = [s.table.item(i, 1).text() for i in range(s.table.rowCount())]
check("الأكثر مبيعاً أولاً: TB (٤) ثم TA (٣) ثم ما لم يُبَع بحسب باقيه",
      order == ["TB", "TA", "TZ", "TC", "الإجمالي"], order)
check("والموديل لا يتكرّر: «tb» و« TB » صفٌّ واحد مع TB",
      order.count("TB") == 1 and "tb" not in order, order)
hdr = [s.table.horizontalHeaderItem(i).text()
       for i in range(s.table.columnCount())]
row = {s.table.item(i, 1).text(): i for i in range(s.table.rowCount())}


def cell(model, title):
    return s.table.item(row[model], hdr.index(title)).text()


check("الأعمدة كما طُلبت: الموديل · العدد · الوارد · المرتجع · المبيعات (5.12.88)",
      hdr[1:6] == ["الموديل", "العدد", "الوارد (+)", "المرتجع (+)",
                   "المبيعات (−)"], hdr)


def nums(model):
    return tuple(int(cell(model, h)) for h in hdr[2:6])


check("TA: وارد ٥ + مرتجع ٣ − مبيعات ٦ = ٢ (طقمٌ بِيع مرتين خرج مرتين)",
      nums("TA") == (2, 5, 3, 6), nums("TA"))
check("TC: طقمٌ بِيع ورجع وبِيع ورجع: ١ + ٢ − ٢ = ١ في الخزنة",
      nums("TC") == (1, 1, 2, 2), nums("TC"))
check("وTB: وارد ٥ − مبيعات ٤ = ١", nums("TB") == (1, 5, 0, 4), nums("TB"))
_bad = [(m, nums(m)) for m in row
        if nums(m)[1] + nums(m)[2] - nums(m)[3] != nums(m)[0]]
check("وفي كل صفٍّ (والإجمالي): العدد = الوارد + المرتجع − المبيعات", not _bad,
      _bad)
with db(readonly=True) as c:
    n_vault = c.execute("SELECT COUNT(*) FROM work_orders WHERE is_deleted=0"
                        " AND status='in_stock' AND is_bulk=0"
                        " AND COALESCE(is_service,0)=0").fetchone()[0]
check("ومجموع العدد = عدد أطقم المخزن الفعلي", nums("الإجمالي")[0] == n_vault,
      (nums("الإجمالي"), n_vault))
check("وموديلٌ لم يُبَع منه شيء يظهر: عدده وارده",
      "TZ" in row and nums("TZ") == (2, 2, 0, 0), row)
uns = [s.table_unsold.item(i, 0).text()
       for i in range(s.table_unsold.rowCount())]
check("و«ما لم يُبَع بعد» بلا تكرار", len(uns) == len(set(uns)), uns)
check("عمود الصورة أولاً، وفيه صورة الموديل",
      s.table.horizontalHeaderItem(0).text() == "الصورة"
      and not s.table.item(0, 0).icon().isNull()
      and s.table.item(2, 0).text() == "—", s.table.item(2, 0).text())
check("وبطاقة «الأكثر مبيعاً» باسمه وصورته",
      s.c_top.name.text().strip("\u200f") == "TB" and s.c_top.pic.pixmap() is not None
      and not s.c_top.pic.pixmap().isNull() and "مبيعات 4 · مرتجع 0 · في الخزنة 1" in s.c_top.sub.text(),
      (s.c_top.name.text(), s.c_top.sub.text()))
check("وصفّ الإجمالي بلا صورة", s.table.item(s.table.rowCount() - 1, 0)
      .icon().isNull())

print("── ملف الجهة ← موديلاته")
with db(readonly=True) as c:
    top = dossier._top_models(c, A, D0, D.isoformat(), limit=10)
check("أكثر ما أخذته الجهة بالصافي أولاً — والموديل لا يتكرّر",
      [x["model"] for x in top] == ["TB", "TA", "TC"]
      and top[0]["net_count"] == 4,
      [(x["model"], x["net_count"]) for x in top])
from ui.reports.dossier_screen import DossierScreen  # noqa: E402
ds = DossierScreen({"username": "t"})
ds.party.currentData = lambda *a: A
ds.d_from.setDate(QtCore.QDate.fromString(D0, "yyyy-MM-dd"))
ds.d_to.setDate(QtCore.QDate.fromString(D.isoformat(), "yyyy-MM-dd"))
ds.load()
for _ in range(10):
    app.processEvents()
mo = [ds.t_models.item(i, 1).text() for i in range(ds.t_models.rowCount())]
check("جدول «موديلاته» بالترتيب نفسه وبعمود الصورة",
      mo[:3] == ["TB", "TA", "TC"]
      and ds.t_models.horizontalHeaderItem(0).text() == "الصورة"
      and not ds.t_models.item(0, 0).icon().isNull(), mo)
check("وبطاقة «أكثر موديلٍ أخذه» باسمه وصورته",
      ds.top_model.name.text().strip("\u200f") == "TB"
      and not ds.top_model.pic.pixmap().isNull())

print(f"\nالنتيجة: {len(OK)} ✔   {len(BAD)} ✘")
sys.exit(1 if BAD else 0)
