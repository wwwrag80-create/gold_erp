"""إنتاج العمال — المصنعين والمركبين (5.12.12).

    python3 tools/check_worker_production.py

* الحساب: ذهب باقي = الصرف − القبض − الليز − البوليش − شغل١ − شغل٢ ·
  مسموح = شغل × نسبته · ذهب صافي = باقي − المسموحين · المرجع 750 =
  السلك × العيار ÷ 750 · الإنتاج = شغل١ + شغل٢ · الخياس = صافي − المرجع.
* التبويب في شاشة رواتب العمال والإدارة: قسمان، جدولٌ يدوي، المحسوب
  يتحدّث مع كل رقم، والإجمالي العام، والنسب والعيار، والحفظ التلقائي،
  والشهر الجديد يبدأ بأسماء السابق، والطباعة.
"""
import os
import pathlib
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
os.environ["JADEITE_DATA_DIR"] = tempfile.mkdtemp(prefix="wprod_")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import main  # noqa: E402

for _l, f in main.prepare_steps():
    f()
from PyQt5 import QtWidgets  # noqa: E402

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
from database.database import db  # noqa: E402
from models import worker_production as wp  # noqa: E402

OK, BAD = [], []


def check(name, cond, info=""):
    (OK if cond else BAD).append(name)
    print(("  ✔ " if cond else "  ✘ ") + name + ("" if cond else f"  [{info}]"))


print("── الحساب")
row = {"issued": 100, "received": 20, "laser": 1, "polish": 2, "work1": 50,
       "work2": 10, "wire": 12, "karat": 740}
c = wp.compute(row, 8, 4)
check("ذهب باقي = 100 − 20 − 1 − 2 − 50 − 10 = 17", c["remaining"] == 17)
check("مسموح 8% من شغل 50 = 4 · مسموح 4% من شغل 10 = 0.4",
      c["allow1"] == 4 and c["allow2"] == 0.4, c)
check("ذهب صافي = 17 − 4 − 0.4 = 12.6", c["net"] == 12.6, c["net"])
check("المرجع 750 = 12 × 740 ÷ 750 = 11.84", c["ref750"] == 11.84, c["ref750"])
check("الإنتاج = 50 + 10 = 60", c["production"] == 60)
check("الخياس = المرجع − ذهب صافي = 11.84 − 12.6 = −0.76",
      abs(c["loss"] + 0.76) < 1e-9, c["loss"])
c2 = wp.compute(dict(row, karat=875), 8, 4, 875)
check("المرجع بعيار المرجع فوق الجدول: سلك 12 بعيار 875 ÷ 875 = 12",
      c2["ref750"] == 12, c2["ref750"])
_t = wp.totals([dict(row, **wp.compute(row, 8, 4)),
                dict(row, **wp.compute(dict(row, wire=20), 8, 4))])
# الأول: خياس −0.76 · الثاني: مرجع 19.733 − 12.6 = +7.133 (موجب)
check("خياس القسم = Σ ذهب باقي − Σ المرجع − Σ الخياس الموجب",
      abs(_t["section_loss"] - (34 - (11.84 + 19.733) - 7.133)) < 0.002
      and abs(_t["loss_pos"] - 7.133) < 0.002, _t)
check("العيار بالقيراط: 18 = 750 (المرجع = السلك نفسه)",
      wp.compute(dict(row, karat=18), 8, 4)["ref750"] == 12)

print("── التبويب في شاشة الرواتب")
from ui import mfg_costs_screen as mcs  # noqa: E402
import ui.worker_production_tab as wpt  # noqa: E402
wpt.ask = lambda *a, **k: True
scr = mcs.MfgCostsScreen({"username": "t", "role": "admin"})
titles = [scr.tabs.tabText(i) for i in range(scr.tabs.count())]
check("تبويب «إنتاج العمال»", "إنتاج العمال" in titles, titles)
scr.tabs.setCurrentIndex(titles.index("إنتاج العمال"))
p = scr.prod
check("قسمان: المصنعين والمركبين",
      [b.text() for b in p.seg_btns.values()] == ["المصنعين", "المركبين"])
hdr = [p.table.horizontalHeaderItem(i).text().replace("\n", " ")
       for i in range(p.table.columnCount())]
check("الأعمدة بالترتيب، و«مفنش» صار «شغل» بنسبته",
      hdr == ["الاسم", "الصرف", "القبض", "الليز", "البوليش", "شغل 8%",
              "شغل 4%", "ذهب باقي", "مسموح 8%", "مسموح 4%", "ذهب صافي",
              "السلك الراجع", "عيار الفحص", "المرجع 750", "الإنتاج",
              "الخياس"], hdr)
check("عيار المرجع فوق الجدول", any(
    w.text() == "عيار المرجع:" for w in p.findChildren(QtWidgets.QLabel)))
check("أزرار التارجت والرواتب مخفيّة هنا",
      not any(b.isVisibleTo(scr) for b in scr._head2))


def put(r, key, val):
    p.table.item(r, wpt.COL[key]).setText(str(val))


def cell(r, key):
    return p.table.item(r, wpt.COL[key]).text()


p.add_row()
for k, v in (("name", "أحمد"), ("issued", 100), ("received", 20),
             ("laser", 1), ("polish", 2), ("work1", 50), ("work2", 10),
             ("wire", 12), ("karat", 740)):
    put(0, k, v)
check("الأعمدة المحسوبة تتحدّث مع الإدخال",
      (cell(0, "remaining"), cell(0, "allow1"), cell(0, "net"),
       cell(0, "ref750"), cell(0, "production"), cell(0, "loss"))
      == ("17.00", "4.00", "12.60", "11.84", "60.00", "(0.76)"),
      [cell(0, k) for k in ("remaining", "allow1", "net", "ref750",
                            "production", "loss")])
check("والمحسوب لا يُكتب فيه", not (p.table.item(0, wpt.COL["net"]).flags()
                                   & 2))
p.add_row()
for k, v in (("name", "سالم"), ("issued", 50), ("work1", 30), ("wire", 10)):
    put(1, k, v)
last = p.table.rowCount() - 1
check("صفّ «الإجمالي العام»: الصرف 150 · الإنتاج 90",
      p.table.item(last, 0).text() == "الإجمالي العام"
      and cell(last, "issued") == "150.00"
      and cell(last, "production") == "90.00"
      and cell(last, "karat") == "—")
check("سطرٌ جديد يأخذ عيار الفحص الافتراضي (750)", cell(1, "karat") == "750")
p.rate1.setValue(10)
check("تغيير نسبة المسموح: العنوان والحساب",
      p.table.horizontalHeaderItem(wpt.COL["allow1"]).text()
      .replace("\n", " ") == "مسموح 10%"
      and cell(0, "allow1") == "5.00", cell(0, "allow1"))
check("خياس القسم تحت الجدول بأجزائه", "خياس المصنعين" in p.sec_loss.text()
      and "الخياس الموجب" in p.sec_loss.text(), p.sec_loss.text())
p.karat.setValue(760)
check("عيار المرجع فوق الجدول يتبعه ما كان على الافتراضي — لا ما عُدّل",
      cell(1, "karat") == "760" and cell(0, "karat") == "740",
      (cell(0, "karat"), cell(1, "karat")))
check("واسم عمود المرجع يتبع العيار: «المرجع 760»",
      p.table.horizontalHeaderItem(wpt.COL["ref750"]).text()
      .replace("\n", " ") == "المرجع 760")
check("والمرجع يُحسب به: أحمد 12 × 740 ÷ 760 = 11.68",
      cell(0, "ref750") == "11.68", cell(0, "ref750"))
p.move(-1) if False else None
p.table.setCurrentCell(1, 0)
p.move(-1)
check("▲ يرفع السطر", cell(0, "name") == "سالم" and cell(1, "name") == "أحمد")
p.autosave()
per = scr.period()
with db(readonly=True) as conn:
    saved, _c = wp.rows(conn, per, "maker")
    st = wp.settings(conn, per, "maker")
check("الحفظ التلقائي: الأسطر بترتيبها ونسبها",
      [r["name"] for r in saved] == ["سالم", "أحمد"]
      and saved[1]["issued"] == 100 and st["rate1"] == 10
      and st["karat"] == 760, (saved, st))

p.switch("setter")
check("المركبين جدولٌ مستقل (فارغ)", p.table.rowCount() == 1
      and p.rate1.value() == 8)
p.switch("maker")
check("والعودة للمصنعين بأرقامه", cell(1, "name") == "أحمد"
      and cell(1, "net") == "11.60" and p.rate1.value() == 10,
      cell(1, "net"))

# شهرٌ جديد: يبدأ بأسماء الشهر السابق بلا أرقام
i = scr.month.currentIndex()
scr.year.setValue(scr.year.value() + (1 if i == 11 else 0))
scr.month.setCurrentIndex((i + 1) % 12)
check("الشهر الجديد يبدأ بأسماء السابق بلا أرقام، وبنسبه",
      p.table.rowCount() == 3 and cell(0, "name") == "سالم"
      and cell(0, "issued") == "0.00" and p.rate1.value() == 10,
      (p.table.rowCount(), cell(0, "name")))

print("── الطباعة")
from services import print_manager as pm  # noqa: E402
html = pm.build_body("worker_production", 0, period=per,
                     period_label="شهر", section="maker")
check("ورقة إنتاج العمال: الأعمدة والأسطر والإجمالي العام",
      "إنتاج العمال — المصنعين" in html and "شغل 10%" in html
      and "سالم" in html and "الإجمالي العام" in html
      and "11.60" in html and "المرجع 760" in html
      and "خياس المصنعين" in html, html[:200])
from services import browser_print  # noqa: E402
check("وعلى ورقةٍ عرضية", "landscape" in
      browser_print._page_setup("worker_production")["size"])
captured = []
pm.preview_document = lambda *a, **k: captured.append((a, k)) or True
scr.tabs.setCurrentIndex(titles.index("إنتاج العمال"))
scr.print_current()
check("زرّ الطباعة في الشاشة يطبع هذا التبويب",
      captured and captured[-1][0][1] == "worker_production"
      and captured[-1][1].get("section") == "maker")

print(f"\nالنتيجة: {len(OK)} ✔   {len(BAD)} ✘")
sys.exit(1 if BAD else 0)
