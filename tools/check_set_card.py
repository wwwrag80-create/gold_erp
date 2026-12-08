"""بطاقة الطقم للطباعة من «حركة الطقم» (5.12.27).

    python3 tools/check_set_card.py

* بعد البحث برقم التشغيل يُفعَّل زر «🖨 طباعة بطاقة الطقم»، ويتعطّل مع
  البحث بالوزن أو رقمٍ غير موجود.
* القالب: «بطاقة الطقم» · رقم التشغيل بارزاً · صورة الموديل كبيرةً (بأكبر
  ما يتسع له مربعها مع حفظ نسبتها) · ثم لوحة البيانات نفسها التي على
  الشاشة (الأوزان · الحالة · مكانه الآن · الموديل · النوع · فاتورة الوارد
  وأطقمها وتاريخها ومرجعها).
* بلا صورة: «لا توجد صورة لهذا الموديل» ولا يتعطّل شيء — والمحرّكان
  (المتصفح و Qt) يبنيانه.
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
T = tempfile.mkdtemp(prefix="set_card_")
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
from services import karat_view as kv  # noqa: E402
import ui.item_history_screen as ih  # noqa: E402

OK, BAD = [], []


def check(name, cond, info=""):
    (OK if cond else BAD).append(name)
    print(("  ✔ " if cond else "  ✘ ") + name + ("" if cond else f"  [{info}]"))


D = datetime.date.today().isoformat()
with db() as c:
    A = add_entity(c, "مجوهرات البطاقة", "customer", username="t")
    inventory.create_work_orders_batch(c, [
        {"wo_no": "91501", "model_no": "SC-1", "gold": 38.4,
         "small_stones": 2.15, "big_stones": 1.4, "wage_per_gram": 12},
        {"wo_no": "91502", "model_no": "SC-2", "gold": 20,
         "small_stones": 0, "big_stones": 0, "wage_per_gram": 12}], D, "t")
    W = {r["work_order_no"]: r["id"] for r in c.execute(
        "SELECT id, work_order_no FROM work_orders WHERE work_order_no"
        " LIKE '9150%'")}
    invoices.create_sale(c, A, [{"work_order_id": W["91501"]}], D, "t",
                         apply_vat=False)
# صورةٌ عريضة (3:2) — تُكبَّر إلى عرض المربع كاملاً
im = QtGui.QImage(1200, 800, QtGui.QImage.Format_RGB32)
im.fill(QtGui.QColor("#c08020"))
im.save(str(pathlib.Path(T) / "sc1.png"))
mc.set_image("SC-1", pathlib.Path(T) / "sc1.png")

# ── الشاشة: زر الطباعة ──
pm_calls = []
pm.preview_document = lambda parent, t, i, *a, **k: pm_calls.append((t, i))
ih.err = lambda *a, **k: None
scr = ih.ItemHistoryScreen({"username": "t", "role": "admin"})
check("زر «طباعة بطاقة الطقم» معطّلٌ قبل البحث",
      not scr.btn_print.isEnabled())
scr.open_for_wo("91501")
check("بعد البحث برقم التشغيل يُفعَّل الزر", scr.btn_print.isEnabled())
scr.btn_print.click()
check("والنقر يفتح معاينة «بطاقة الطقم» للطقم المعروض",
      pm_calls == [("set_card", W["91501"])], pm_calls)
scr.open_for_wo("لا-يوجد")
check("رقمٌ غير موجود يعطّل الزر", not scr.btn_print.isEnabled())
scr.open_for_wo("91501")
scr.mode.setCurrentIndex(scr.mode.findData("reg"))
scr.search.setText("40")
scr.load()
check("البحث بالوزن (قائمة أطقم) يعطّل الزر", not scr.btn_print.isEnabled())

# ── القالب ──
with db() as c:
    h1 = pm._tpl_set_card(c, W["91501"])
    h2 = pm._tpl_set_card(c, W["91502"])
    h3 = pm._tpl_set_card(c, 0, wo_no="91502")
imgs = re.findall(r'<img src="data:image/[^"]{100,}" width="(\d+)" '
                  r'height="(\d+)" style="width:([\d.]+)mm;height:([\d.]+)mm;',
                  h1)
check("القالب: «بطاقة الطقم» ورقم التشغيل بارزاً",
      "بطاقة الطقم" in h1 and 'class="sc-no">91501<' in h1)
check("صورة الطقم مضمّنة وكبيرة: بعرض المربع كاملاً (182 مم) ونسبتها محفوظة",
      len(imgs) == 1 and float(imgs[0][2]) == 182.0
      and abs(float(imgs[0][2]) / float(imgs[0][3]) - 1.5) < 0.01, imgs)
check("والصورة لا يحدّها سقف الصور العام (110 بكسل)",
      "max-height:none" in h1)
labels = ("الوزن المقيد", "الوزن القائم", "الذهب", "الفصوص", "الأحجار",
          "الحالة", "مكانه الآن", "الموديل", "نوع الطقم", "أطقم الدفعة",
          "تاريخ التوريد", "اسم المرجع")
check("تحت الصورة لوحة البيانات كاملة (الأوزان · الحالة · المكان · "
      "الموديل · النوع · الوارد)", all(x in h1 for x in labels),
      [x for x in labels if x not in h1])
check("الأوزان بعيار المصنع (الذهب 38.40 · المقيد بقيمته)",
      ">38.40 <" in h1 and kv.unit() in h1)
check("المكان الآن: عند العميل الذي اشتراه", "مجوهرات البطاقة" in h1
      and "خارج / مباع" in h1)
check("الطقم بلا صورة: «لا توجد صورة لهذا الموديل» والبيانات كاملة",
      "لا توجد صورة لهذا الموديل" in h2 and "<img src=\"data" not in h2
      and "بالمخزون" in h2 and all(x in h2 for x in labels))
check("ويُطلب برقم التشغيل كذلك", h3 == h2.replace(
      re.search(r"طُبعت في [^<]+", h2).group(0),
      re.search(r"طُبعت في [^<]+", h3).group(0)))
try:
    from services import browser_print
    page = browser_print.build_page("set_card", W["91501"])
    ok_b = "بطاقة الطقم" in page
except Exception as e:  # noqa: BLE001
    ok_b, page = False, str(e)
check("محرّك المتصفح يبني الصفحة", ok_b, page[:200])
try:
    qt = pm.build_html("set_card", W["91502"])
    ok_q = "بطاقة الطقم" in qt
except Exception as e:  # noqa: BLE001
    ok_q, qt = False, str(e)
check("ومحرّك Qt الاحتياطي كذلك", ok_q, qt[:200])

print(f"\nالنتيجة: {len(OK)} ✔   {len(BAD)} ✘")
sys.exit(1 if BAD else 0)
