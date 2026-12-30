"""نافذة «طباعة صور الموديلات» قبل كل طباعة صور (5.12.7).

    python3 tools/check_photo_print.py

* كل زرّ طباعة صور في النظام يفتح النافذة أولاً: الموديلات التي عددها
  كذا فأكثر · عدد الصور في الصفحة (والشبكة) · بخلفيتها أو بدونها — ثم
  المعاينة بها. والإلغاء لا يطبع، والاختيار يُحفظ لكل ورقة.
* كل ورقة صور تحترم الخيارات الثلاثة: لوحة تحليل المبيعات · موديلات
  الفاتورة · المستند · دفعة التوريد · المجمّعة · الجهة · المبيعات · الوارد.
* بلا خيارات (رابط المدير) تبقى الأوراق كما كانت.
"""
import datetime
import os
import pathlib
import re
import sys
import tempfile
import time

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
T = tempfile.mkdtemp(prefix="photo_print_")
os.environ["JADEITE_DATA_DIR"] = T
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import main  # noqa: E402

for _l, f in main.prepare_steps():
    f()
from PyQt5 import QtGui, QtWidgets  # noqa: E402

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
from database.database import db  # noqa: E402
from models import inventory, invoices  # noqa: E402
from models import models_catalog as mc  # noqa: E402
from models.entities import add_entity  # noqa: E402
from services import print_manager as pm  # noqa: E402

OK, BAD = [], []


def check(name, cond, info=""):
    (OK if cond else BAD).append(name)
    print(("  ✔ " if cond else "  ✘ ") + name + ("" if cond else f"  [{info}]"))


D = datetime.date.today()
D0 = (D - datetime.timedelta(days=20)).isoformat()
D1 = (D - datetime.timedelta(days=15)).isoformat()


def png(path, color):
    im = QtGui.QImage(60, 60, QtGui.QImage.Format_RGB32)
    im.fill(QtGui.QColor(color))
    im.save(str(path))
    return path


with db() as c:
    A = add_entity(c, "عميل الصور", "customer", username="t")
    inventory.create_work_orders_batch(c, [
        {"wo_no": n, "model_no": m, "gold": 10, "small_stones": 0,
         "big_stones": 0, "wage_per_gram": 5}
        for n, m in (("81001", "PM1"), ("81002", "PM1"), ("81003", "PM1"),
                     ("81004", "PM2"))], D0, "t")
    W = {r["work_order_no"]: r["id"] for r in c.execute(
        "SELECT id, work_order_no FROM work_orders WHERE work_order_no"
        " LIKE '8100%'")}
    invoices.create_sale(c, A, [{"work_order_id": W[n]} for n in sorted(W)],
                         D1, "t", apply_vat=False)
    INV = c.execute("SELECT id FROM invoices WHERE customer_id=? AND"
                    " kind='sale' ORDER BY id DESC", (A,)).fetchone()["id"]
mc.set_image("PM1", png(pathlib.Path(T) / "pm1.png", "#c08020"))
mc.set_image("PM2", png(pathlib.Path(T) / "pm2.png", "#2080c0"))
# أصل PM1 «بخلفيته» — لونٌ آخر يُعرف به
png(mc._orig_dir() / (mc._safe_name("PM1") + ".png"), "#20a040")


def uris(html):
    return re.findall(r'src="(data:image/[^"]{20,})"', html)


print("── 0) صورةٌ أُضيفت بعد أخرى في لحظتها تظهر (5.12.125)")
# ويندوز يكتب تاريخ المجلد كل 16 م.ث (والفلاشة كل ثانيتين): صورتان في الدقّة
# نفسها لا تُغيّر ثانيتهما تاريخه — فتُحاكى بإعادة التاريخ كما كان
_dir = mc.images_dir()
_st = os.stat(_dir)
assert mc.image_path("PM1") is not None
png(_dir / "PM9.png", "#777777")
os.utime(_dir, ns=(_st.st_atime_ns, _st.st_mtime_ns))
time.sleep(0.12)
check("أُضيفت والمجلد بتاريخه السابق: تظهر", mc.image_path("PM9") is not None)
mc.set_image("PM8", _dir / "PM9.png")
os.utime(_dir, ns=(_st.st_atime_ns, _st.st_mtime_ns))
check("وما يضيفه البرنامج يظهر فوراً", mc.image_path("PM8") is not None)
mc.remove_image("PM8")
mc.remove_image("PM9")
check("وما يحذفه يختفي فوراً", mc.image_path("PM8") is None
      and mc.image_path("PM9") is None and mc.image_path("PM1") is not None)

print("── 1) الشبكة")
pp, cols, css, nrows = pm._recv_grid(4)
check("٤ في الصفحة: ٢×٢ وستة أسطر تحت الصورة (كما كانت)",
      (pp, cols, nrows) == (4, 2, 6) and "width: 50.00%" in css, (pp, cols, nrows))
pp, cols, css, nrows = pm._recv_grid(20)
check("٢٠ في الصفحة: ٥ أعمدة، والخلية الضيقة بلا جدول", (cols, nrows) == (5, 0),
      (cols, nrows))
_pp, _c, _css, fit4 = pm._panel_grid(4)
_pp, _c20, _css, fit20 = pm._panel_grid(20)
check("لوحة التحليل: أرقام الباركود بقدر ما يتسع تحت الصورة (لا تُقصّ بصمت)",
      fit4 == (4, 3, 1) and fit20[0] * fit20[1] < fit4[0] * fit4[1]
      and _c20 == 5, (fit4, fit20))
pages, n = pm._grid_pages(["<td>1</td>", "<td>2</td>", "<td>3</td>"], 2, 2)
check("التقسيم صفحاتٍ: ٣ بطاقات و٢ في الصفحة = صفحتان بفاصل",
      n == 2 and pages.count("page-break-before") == 1)

print("── 2) لوحة «تحليل مبيعات العملاء»")
with db(readonly=True) as c:
    h0 = pm._tpl_panel_photos(c, A, "sales", D0, D.isoformat(), title="المبيعات")
    h2 = pm._tpl_panel_photos(c, A, "sales", D0, D.isoformat(), title="المبيعات",
                              min_count=2)
    h9 = pm._tpl_panel_photos(c, A, "sales", D0, D.isoformat(), title="المبيعات",
                              per_page=9)
    hb = pm._tpl_panel_photos(c, A, "sales", D0, D.isoformat(), title="المبيعات",
                              with_bg=True)
check("بلا خيارات: الموديلان — وتحت كل صورة «PM1 (3 طقم)»",
      "<bdi>PM1</bdi> (3 طقم)" in h0 and "<bdi>PM2</bdi> (1 طقم)" in h0)
check("«عددها ٢ فأكثر»: PM1 وحده، والرأس يقول ذلك",
      "<bdi>PM1</bdi>" in h2 and "<bdi>PM2</bdi>" not in h2
      and "المطبوع: الموديلات التي عددها" in h2)
check("٩ في الصفحة: ٣ أعمدة", "width:33.33%" in h9)
check("بخلفيتها: صورة PM1 الأصلية لا المقصوصة", uris(hb)[0] != uris(h0)[0]
      and uris(hb)[1] == uris(h0)[1])

print("── 2ب) كل أرقام الباركود تحت صورتها (5.12.18)")
_PPS = (1, 2, 4, 6, 9, 12, 16, 20)
check("رقمان تحت الصورة يظهران كلاهما بأي عددٍ في الصفحة (كان يظهر واحدٌ"
      " و«+ رقمٍ آخر»)",
      all(pm._panel_fit(2, pm._panel_geom(n))[2] == 2 for n in _PPS),
      [pm._panel_fit(2, pm._panel_geom(n)) for n in _PPS])
check("وستة أرقام كذلك حتى ٢٠ صورة في الصفحة",
      all(pm._panel_fit(6, pm._panel_geom(n))[2] == 6 for n in _PPS))
_g4 = pm._panel_geom(4)
_f1, _f30 = pm._panel_fit(1, _g4), pm._panel_fit(30, _g4)
check("تصغر الصورة لتتسع الأرقام (لا تقلّ عن ١٤ ملم) ثم خطّها",
      _f30[0] < _f1[0] and _f30[0] >= 14.0 and _f30[2] == 30
      and _f1[1] == 1.0, (_f1, _f30))
with db(readonly=True) as c:
    h20 = pm._tpl_panel_photos(c, A, "sales", D0, D.isoformat(),
                               title="المبيعات", per_page=20)
check("٢٠ في الصفحة: أرقام PM1 الثلاثة بأوزانها كلها بلا «رقمٍ آخر»",
      all(f"{w} <small>" in h20 for w in ("81001", "81002", "81003"))
      and "رقمٍ آخر" not in h20 and "تتمة أرقام الباركود" not in h20)
check("وما لا يتسع أبداً (٢٠٠ رقم في خليةٍ صغيرة) يُكمَل آخر الورقة",
      pm._panel_fit(200, pm._panel_geom(20))[2] < 200)

print("── 3) موديلات الفاتورة · دفعة التوريد · المجمّعة")
with db(readonly=True) as c:
    i0 = pm._tpl_invoice_models(c, INV)
    i4 = pm._tpl_invoice_models(c, INV, per_page=4)
    im = pm._tpl_invoice_models(c, INV, per_page=1, min_count=2)
    ib = pm._tpl_invoice_models(c, INV, per_page=6, with_bg=True)
    s4 = pm._tpl_supply_models(c, W["81001"], per_page=4, min_count=2)
    k4 = pm._tpl_invoices_models_combined(c, 0, [INV], per_page=4,
                                         with_bg=True)
check("بلا خيارات (الرابط): ثلاثٌ في الصف كما كانت",
      i0.count("table.gal td.g {") == 1 and "td.g { width: 33.3%" in i0
      and i0.count('class="gal"') == 1 and "page-break-before" not in i0)
check("٤ في الصفحة: عمودان", "table.gal td.g { width: 50.00%; }" in i4)
check("صورةٌ في الصفحة: صفحةٌ لكل موديل بفاصل",
      "table.gal td.g { width: 100.00%; }" in im
      and im.count("page-break-before") == 0 and "1 من 2" in im
      and "81004" not in im)
check("بخلفيتها في الفاتورة", uris(ib)[0] != uris(i0)[0])
check("دفعة التوريد بالخيارات", "50.00%" in s4 and "81004" not in s4
      and "81001" in s4)
check("المجمّعة بالخيارات", "50.00%" in k4 and len(uris(k4)) == 2)

print("── 4) الجهة · المبيعات · الوارد")
with db(readonly=True) as c:
    d2 = pm._tpl_dossier_models(c, A, D0, D.isoformat(), per_page=9,
                                min_count=2)
    ss = pm._tpl_sales_sets(c, 0, [INV], per_page=6, min_count=2)
    rv = pm._tpl_models_received_photos(c, 0, D0, D.isoformat(), per_page=2,
                                        min_count=3, with_bg=True)
    rv0 = pm._tpl_models_received_photos(c, 0, D0, D.isoformat())
check("موديلات الجهة: ٣ أعمدة و«عددها ٢ فأكثر»",
      "width: 33.33%" in d2 and "PM2" not in d2 and "1</b> من 2" in d2)
check("المبيعات — أين صارت الأطقم: PM1 وحده بأطقمه الثلاثة",
      "PM2" not in ss and all(n in ss for n in ("81001", "81002", "81003")))
check("الوارد: الحدّ والعدد في الصفحة والخلفية",
      "PM2" not in rv and "width: 100.00%" in rv
      and uris(rv)[0] != uris(rv0)[0])
check("والوارد بلا خيارات كما كان: الموديلان وعمودان",
      "PM2" in rv0 and "width: 50.00%" in rv0)

print("── 5) النافذة قبل كل طباعة")
from ui.widgets import common  # noqa: E402

CAP, SEEN = [], []
STATE = {"answer": "ok", "min": 2, "per": 9, "bg": True}


def fake_exec(dlg):
    labels = [w.text() for w in dlg.findChildren(QtWidgets.QLabel)]
    SEEN.append({"title": dlg.windowTitle(), "labels": labels,
                 "min": dlg._min.value(), "per": dlg._per.value(),
                 "grid": dlg._grid.text(),
                 "buttons": [b.text() for b in
                             dlg.findChildren(QtWidgets.QAbstractButton)]})
    if STATE["answer"] != "ok":
        return QtWidgets.QDialog.Rejected
    dlg._min.setValue(STATE["min"])
    dlg._per.setValue(STATE["per"])
    (dlg._bg_choice.org_btn if STATE["bg"] else
     dlg._bg_choice.cut_btn).setChecked(True)
    return QtWidgets.QDialog.Accepted


common._exec_photo_dialog = fake_exec
pm.preview_document = lambda parent, t, i, landscape=None, **kw: CAP.append(
    (t, i, kw)) or True
common.err = lambda *a, **k: print("   رسالة خطأ:", *a[1:])
USER = {"username": "t", "role": "admin"}


def last():
    return CAP[-1] if CAP else (None, None, {})


from ui.sales_analytics_screen import SalesAnalyticsScreen  # noqa: E402
import ui.sales_analytics_screen as _sa  # noqa: E402
_sa.err = common.err
_scr = SalesAnalyticsScreen(USER)
w = _scr.sales                  # 5.12.142: قسم المبيعات
w.customer_id = A
w.d_from.setDate(datetime.date.fromisoformat(D0))
w.d_to.setDate(D)
w.reload_panels()
w.print_panel_photos("sales")
t, i, kw = last()
s = SEEN[-1]
check("تحليل المبيعات «صور» ← النافذة: العنوان والحقول الثلاثة والزرّان",
      s["title"] == "طباعة صور الموديلات"
      and "الموديلات التي عددها (قطعة فأكثر):" in s["labels"]
      and "عدد الصور في الصفحة:" in s["labels"] and "الصور:" in s["labels"]
      and "معاينة وطباعة" in s["buttons"] and "إلغاء" in s["buttons"]
      and "بدون خلفية (شفافة)" in s["buttons"]
      and "بخلفيتها الأصلية" in s["buttons"], s)
check("ثم المعاينة بالخيارات", t == "panel_photos" and kw.get("panel") == "sales"
      and kw.get("min_count") == 2 and kw.get("per_page") == 9
      and kw.get("with_bg") is True, (t, kw))
html = pm.build_body(t, i, **kw)
check("والورقة تُبنى بها", "width:33.33%" in html and "PM2" not in html)
n0 = len(CAP)
w.print_panel_photos("sales")
check("الاختيار محفوظ: تفتح النافذة بآخر ما اختير (٢ · ٩)",
      SEEN[-1]["min"] == 2 and SEEN[-1]["per"] == 9
      and "الصفحة: 3 × 3" in SEEN[-1]["grid"], SEEN[-1])
STATE["answer"] = "cancel"
w.print_panel_photos("sales")
check("«إلغاء» لا يطبع شيئاً", len(CAP) == n0 + 1, len(CAP))
STATE["answer"] = "ok"

import ui.general_ledger_screen as _gl  # noqa: E402
_gl.err = common.err
g = _gl.GeneralLedgerScreen(USER)
_orig_menu_exec = QtWidgets.QMenu.exec_
QtWidgets.QMenu.exec_ = lambda self, *a: self.actions()[1]
STATE.update(min=1, per=4, bg=False)
g._preview("invoices", INV)
t, i, kw = last()
check("كشف الحساب «🖼 صور موديلات الفاتورة» ← النافذة ثم المعاينة",
      t == "invoice_models" and i == INV and kw.get("per_page") == 4
      and SEEN[-1]["per"] == 6, (t, kw, SEEN[-1]["per"]))
check("وورقتها عمودان", "50.00%" in pm.build_body(t, i, **kw))
QtWidgets.QMenu.exec_ = _orig_menu_exec

from ui.daily_moves_screen import DailyMovesScreen  # noqa: E402
import ui.daily_moves_screen as _dm  # noqa: E402
_dm.err = common.err
dm = DailyMovesScreen(USER)
dm.shown = [{"src": "invoices", "sid": INV}]
dm.photos(0)
t, i, kw = last()
check("الحركة اليومية «🖼 الصور» ← النافذة ثم المعاينة",
      t == "invoice_models" and kw.get("per_page") == 4, (t, kw))

from ui.sales_sets_screen import SalesSetsScreen  # noqa: E402
ss_ = SalesSetsScreen(USER)
ss_.chosen = [INV]
ss_.print_report()
t, i, kw = last()
check("«المبيعات — أين صارت الأطقم» ← النافذة ثم المعاينة",
      t == "sales_sets" and kw.get("invoice_ids") == [INV]
      and "per_page" in kw, (t, kw))

from ui.reports.dossier_screen import DossierScreen  # noqa: E402
ds_ = DossierScreen(USER)
ds_.party.currentData = lambda *a: A
ds_.show_model_photos()
t, i, kw = last()
check("ملف الجهة «عرض صور الموديلات» ← النافذة ثم المعاينة",
      t == "dossier_models" and i == A and "min_count" in kw, (t, kw))

common.preview_photos(g, "invoices_models_combined", 0, invoice_ids=[INV])
t, i, kw = last()
check("الصور المجمّعة ← النافذة ثم المعاينة",
      t == "invoices_models_combined" and kw.get("invoice_ids") == [INV]
      and "with_bg" in kw)
common.preview_photos(g, "supply_models", W["81001"])
t, i, kw = last()
check("صور دفعة التوريد ← النافذة ثم المعاينة", t == "supply_models"
      and "per_page" in kw)

from ui.models_screen import ModelsScreen  # noqa: E402
ms = ModelsScreen(USER)
STATE.update(min=1, per=20, bg=False)
ms.print_photos()
t, i, kw = last()
check("دليل الموديلات «🖼 طباعة الصور»: النافذة نفسها كما كانت",
      t == "model_photos" and kw.get("per_page") == 20
      and kw.get("min_count") == 1, (t, kw))
ms.by_date.setChecked(True)
STATE.update(min=1, per=2, bg=True)
ms.print_photos()
t, i, kw = last()
s = SEEN[-1]
# 5.12.77: الوارد بتاريخ بقالب «صور الموديلات» نفسه — مقيّداً بالفترة
check("وصور الوارد صارت بالخيارات الثلاثة كذلك",
      t == "model_photos" and kw.get("date_from") and kw.get("date_to")
      and kw.get("per_page") == 2
      and kw.get("with_bg") is True and "min_count" in kw
      and "الموديلات التي عددها (قطعة فأكثر):" in s["labels"], (t, kw))

print(f"\nالنتيجة: {len(OK)} ✔   {len(BAD)} ✘")
sys.exit(1 if BAD else 0)
