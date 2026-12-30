"""المرتجعات: أين كل باركودٍ الآن؟ (5.11.3) — البرنامج والرابط.

    python3 tools/check_returns_places.py

* `sales_analytics.wo_places`: «في الخزنة» لما رجع وبقي، و«عند فلان» لما
  رجع ثم بِيع لجهةٍ أخرى — كما تعرضه «حركة الطقم».
* ورقة صور لوحة المرتجعات: مكان كل رقمٍ تحت صورته، وعدد ما في الخزنة وما
  عند الجهات في رأسها.
* جدول المرتجعات في البرنامج وفي الرابط: عمود «الآن».
* الرابط: زرّ «🖼 عرض الصور» لكل لوحةٍ لها أرقام باركود، ويفتح ورقة الصور.
* الرابط: لوحات «المزيد» مفتوحةٌ عند الفتح، وتُطوى بالنقر.
"""
import datetime
import os
import pathlib
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
T = tempfile.mkdtemp(prefix="ret_places_")
os.environ["JADEITE_DATA_DIR"] = T
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import main  # noqa: E402

for _l, f in main.prepare_steps():
    f()
from PyQt5 import QtWidgets  # noqa: E402

from database.database import db  # noqa: E402
from models import inventory, invoices  # noqa: E402
from models import sales_analytics as sa  # noqa: E402
from models.entities import add_entity  # noqa: E402
from services import manager_web as mweb  # noqa: E402
from services import models_web as mw  # noqa: E402
from services import print_manager  # noqa: E402

OK, BAD = [], []


def check(name, cond, info=""):
    (OK if cond else BAD).append(name)
    print(("  ✔ " if cond else "  ✘ ") + name + ("" if cond else f"  [{info}]"))


D = datetime.date.today()
D0 = (D - datetime.timedelta(days=20)).isoformat()
D1 = (D - datetime.timedelta(days=15)).isoformat()
D2 = (D - datetime.timedelta(days=10)).isoformat()
D3 = (D - datetime.timedelta(days=5)).isoformat()
with db() as c:
    A = add_entity(c, "عميل المرتجعات", "customer", username="t")
    B = add_entity(c, "مندوب آخر", "customer", username="t")
    inventory.create_work_orders_batch(c, [
        {"wo_no": n, "model_no": "RM1", "gold": 10, "small_stones": 0,
         "big_stones": 0, "wage_per_gram": 5} for n in ("71001", "71002", "71003")],
        D0, "t")
    W = {r["work_order_no"]: r["id"] for r in c.execute(
        "SELECT id, work_order_no FROM work_orders WHERE work_order_no LIKE '7100%'")}
    invoices.create_sale(c, A, [{"work_order_id": W[n]} for n in W], D1, "t",
                         apply_vat=False)
    invoices.create_sale_return(c, A, [{"work_order_id": W["71001"]},
                                       {"work_order_id": W["71002"]}], D2, "t",
                                apply_vat=False)
    invoices.create_sale(c, B, [{"work_order_id": W["71002"]}], D3, "t",
                         apply_vat=False)

print("── 1) أين كل رقمٍ الآن")
with db(readonly=True) as c:
    pl = sa.wo_places(c, ["71001", "71002", "71003", sa.ITALIAN_LABEL,
                          sa.OPENING_LABEL, "NOPE"])
check("رجع وبقي: في الخزنة", pl.get("71001") == "في الخزنة", pl)
check("رجع ثم بِيع لجهةٍ أخرى: عند المندوب الآخر", pl.get("71002") == "عند مندوب آخر", pl)
check("لم يرجع: عند العميل نفسه", pl.get("71003") == "عند عميل المرتجعات", pl)
check("الرقمان التجميعيان والرصيد الافتتاحي ورقمٌ مجهول: بلا مكان",
      not ({sa.ITALIAN_LABEL, sa.OPENING_LABEL, "NOPE"} & set(pl)))

print("── 2) ورقة صور المرتجعات")
with db(readonly=True) as c:
    html = print_manager._tpl_panel_photos(c, A, "returns", D0, D.isoformat(),
                                           title="إجمالي المرتجعات", total="20")
    sales_html = print_manager._tpl_panel_photos(c, A, "sales", D0, D.isoformat(),
                                                 title="إجمالي المبيعات")
check("تحت الصورة: مكان كل رقم", "في الخزنة" in html and "عند مندوب آخر" in html
      and 'class="in"' in html and 'class="out"' in html)
check("وفي رأسها: 1 في الخزنة · 1 عند جهات", "في الخزنة · <b>" in html
      and "عند جهات" in html)
check("ولوحة المبيعات كما كانت (بلا مكان)", "في الخزنة" not in sales_html
      and "71003" in sales_html)

print("── 3) جدول المرتجعات في البرنامج")
app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
from ui.sales_analytics_screen import SalesAnalyticsScreen  # noqa: E402
_scr = SalesAnalyticsScreen({"username": "t"})
w = _scr.sales                  # 5.12.142: قسم المبيعات
w.customer_id = A
w.d_from.setDate(datetime.date.fromisoformat(D0))
w.d_to.setDate(D)
w.reload_panels()
t = w.columns["returns"].table
heads = [t.horizontalHeaderItem(i).text() for i in range(t.columnCount())]
vals = {t.item(i, 0).text(): t.item(i, 2).text() for i in range(t.rowCount())}
check("عمود «الآن»", heads[-1] == "الآن", heads)
check("بمكان كل رقم", vals == {"71001": "في الخزنة", "71002": "عند مندوب آخر"}, vals)
check("والمبيعات بلا عمود إضافي", w.columns["sales"].table.columnCount() == 2)

print("── 4) الرابط")
with db() as c:
    tok = mw.ensure_token(c)
    mw.set_enabled(c, True)
with db(readonly=True) as c:
    page = mweb.analytics_page(c, "/m/" + tok, "csrf", {
        "c": str(A), "from": D0, "to": D.isoformat(), "k": "18"})
    page = page if isinstance(page, str) else page["body"]
    page = page.decode("utf-8") if isinstance(page, bytes) else page
check("جدول المرتجعات في الرابط: «الآن» ومكان كل رقم",
      "<th>الآن</th>" in page and "عند مندوب آخر" in page
      and 'class="at in"' in page and 'class="at out"' in page)
check("زرّ «عرض الصور» للمبيعات والمرتجعات والمباع الفعلي (لا للتحصيل)",
      page.count("🖼 عرض الصور") == 3, page.count("🖼 عرض الصور"))
import re  # noqa: E402
href = re.search(r'href="([^"]*panel_photos[^"]*p=returns[^"]*)"', page)
check("ورابطه لورقة صور لوحته", href is not None)
q = {"p": "returns", "from": D0, "to": D.isoformat(), "k": "18", "t": "20 جم 18"}
r = mweb.doc_page(["panel_photos", str(A)], "/m/" + tok, q)
body = r["body"].decode("utf-8") if isinstance(r["body"], bytes) else r["body"]
check("ورقة الصور تفتح في الرابط بمكان كل رقم", r["code"] == 200
      and "عند مندوب آخر" in body and "صور إجمالي المرتجعات" in body, r["code"])
r = mweb.doc_page(["panel_photos", str(A)], "/m/" + tok, dict(q, p="evil"))
check("ولوحةٌ غير معروفة ← المبيعات (لا خطأ)", r["code"] == 200)
with db(readonly=True) as c:
    home = mweb.home_page(c, "/m/" + tok, "csrf") if hasattr(mweb, "home_page") else None
if home is None:
    src = (ROOT / "services" / "manager_web.py").read_text(encoding="utf-8")
    check("«المزيد» مفتوحة عند الفتح", '<details class="more" id="more" open>' in src)
else:
    hb = home if isinstance(home, str) else home["body"]
    hb = hb.decode("utf-8") if isinstance(hb, bytes) else hb
    check("«المزيد» مفتوحة عند الفتح", '<details class="more" id="more" open>' in hb)
src = (ROOT / "services" / "manager_web.py").read_text(encoding="utf-8")
check("ولا يُعاد طيّها من اختيارٍ قديم محفوظ", "mw_more" not in src)

print("── 5) حركة الطقم في البرنامج: الصورة ودفعة التوريد ومرجعها")
from PyQt5 import QtCore, QtGui  # noqa: E402
from models import models_catalog as mc  # noqa: E402
with db() as c:
    inventory.create_work_orders_batch(c, [
        {"wo_no": "72001", "model_no": "RM1", "gold": 12, "small_stones": 0,
         "big_stones": 0, "wage_per_gram": 5}], D3, "t",
        reference="طلبية المعرض الشمالي")
im = QtGui.QImage(200, 150, QtGui.QImage.Format_RGB32)
im.fill(QtGui.QColor(200, 160, 40))
mc.images_dir().mkdir(parents=True, exist_ok=True)
im.save(str(mc.images_dir() / "RM1.png"))
from ui.item_history_screen import ItemHistoryScreen  # noqa: E402
ih = ItemHistoryScreen({"username": "t"})
ih.open_for_wo("72001")
cv = {k: v.text() for k, v in ih.card_vals.items()}
check("اسم المرجع في البطاقة", cv.get("ref") == "طلبية المعرض الشمالي", cv)
check("ودفعة التوريد بفاتورة الوارد وتاريخها",
      cv.get("batch", "").startswith("فاتورة وارد") and cv.get("bdate") == D3, cv)
pm = ih.photo.pixmap()
check("وصورة الموديل ظاهرة", pm is not None and not pm.isNull())
ih.open_for_wo("71003")                     # وُرّد بلا مرجع
cv = {k: v.text() for k, v in ih.card_vals.items()}
check("دفعةٌ بلا مرجع: «بلا مرجع» صراحةً", "بلا مرجع" in cv.get("ref", ""), cv)
with db() as c:
    inventory.create_work_orders_batch(c, [
        {"wo_no": "72002", "model_no": "NOPIC", "gold": 5, "small_stones": 0,
         "big_stones": 0, "wage_per_gram": 5}], D3, "t")
ih.open_for_wo("72002")
check("موديلٌ بلا صورة: «لا صورة» لا خطأ",
      "لا صورة" in ih.photo.text() and (ih.photo.pixmap() is None
                                       or ih.photo.pixmap().isNull()))
hh = ih.table.horizontalHeader()
check("عمود «الجهة المقابلة» يأخذ الباقي فلا يُقصّ المرجع",
      hh.sectionResizeMode(2) == QtWidgets.QHeaderView.Stretch
      and hh.sectionResizeMode(1) == QtWidgets.QHeaderView.ResizeToContents)
_ = QtCore

print(f"\nالنتيجة: {len(OK)} ✔   {len(BAD)} ✘")
sys.exit(1 if BAD else 0)
