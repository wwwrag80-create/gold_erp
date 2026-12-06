"""رواتب العمال والإدارة: الإنتاج أولاً ويغذّي التارجت والرواتب · أيام
الشهر للكل · ملخص قسم التصنيع (5.12.15) — بلا لوحاتٍ كبيرة، وجدولان
أنيقان، و«الرصيد الواقعي» للمطابقة (5.12.16).

    python3 tools/check_mfg_dept.py
"""
import os
import pathlib
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
os.environ["JADEITE_DATA_DIR"] = tempfile.mkdtemp(prefix="mfgdept_")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import main  # noqa: E402

for _l, f in main.prepare_steps():
    f()
from PyQt5 import QtCore, QtGui, QtWidgets  # noqa: E402

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
from database.database import db  # noqa: E402
from models import entities  # noqa: E402
from models import mfg_dept_summary as ms  # noqa: E402
from models import reports  # noqa: E402
from models import worker_production as wp  # noqa: E402

OK, BAD = [], []


def check(name, cond, info=""):
    (OK if cond else BAD).append(name)
    print(("  ✔ " if cond else "  ✘ ") + name + ("" if cond else f"  [{info}]"))


with db() as c:
    entities.add_entity(c, "أحمد علي", "worker", username="t",
                        basic_salary=3000)
    entities.add_entity(c, "سالم", "worker", username="t", basic_salary=2500)

from ui import mfg_costs_screen as mcs  # noqa: E402
scr = mcs.MfgCostsScreen({"username": "t", "role": "admin"})
scr.reload()
titles = [scr.tabs.tabText(i) for i in range(scr.tabs.count())]
check("«إنتاج العمال» أول الأقسام، و«ملخص قسم التصنيع» قسمٌ جديد",
      titles[0] == "إنتاج العمال" and "ملخص قسم التصنيع" in titles, titles)
check("ويُفتح على «إنتاج العمال»", scr.tabs.currentIndex() == 0)
per = scr.period()

print("── الإنتاج يغذّي «الفعلي» و«الفاقد/ذهب»")
with db() as c:
    wp.save(c, per, "maker", [
        {"name": "أحمد علي", "issued": 100, "received": 20, "laser": 1,
         "polish": 2, "work1": 50, "work2": 10, "wire": 12, "karat": 740}],
        8, 4, 750)
    wp.save(c, per, "setter", [
        {"name": "احمد علي", "issued": 30, "work1": 5, "wire": 24,
         "karat": 750}], 8, 4, 750)
scr.reload()
tr = {r["name"]: r for r in scr.target_rows}
sr = {r["name"]: r for r in scr.salary_rows}
# المصنعين: إنتاج 60 · خياس 11.84 − 12.6 = −0.76 ؛ المركبين: إنتاج 5 ·
# صافي 30 − 5 − 0.4 = 24.6 · مرجع 24 ⇒ −0.6
check("«الفعلي» في التارجت = مجموع شغله في القسمين (60 + 5)",
      abs(tr["أحمد علي"]["actual_output"] - 65) < 1e-9
      and tr["أحمد علي"].get("from_prod"), tr["أحمد علي"]["actual_output"])
check("«الفاقد/ذهب» في الرواتب = خياسه (−0.76 + −0.6)",
      abs(sr["أحمد علي"]["gold_loss"] + 1.36) < 1e-9
      and sr["أحمد علي"].get("loss_from_prod"), sr["أحمد علي"]["gold_loss"])
check("ومن لا سطر له في الإنتاج يبقى كما هو",
      not tr["سالم"].get("from_prod") and not sr["سالم"].get("loss_from_prod"))
ci = [c[0] for c in mcs.TARGET_COLS].index("actual_output")
ri = [r["name"] for r in scr.target_rows].index("أحمد علي")
it = scr.t_table.item(ri, ci)
check("وخانته لا تُكتب يدوياً — وتلميحها يقول من أين",
      not (it.flags() & QtCore.Qt.ItemIsEditable)
      and "إنتاج العمال" in it.toolTip())
cg = [c[0] for c in mcs.SALARY_COLS].index("gold_loss")
rs = [r["name"] for r in scr.salary_rows].index("أحمد علي")
check("وكذلك «الفاقد/ذهب»",
      not (scr.s_table.item(rs, cg).flags() & QtCore.Qt.ItemIsEditable))

print("── أيام الشهر للكل")
scr.days_all.setValue(26)
scr.set_days_all()
check("«⤓ للكل» يضع 26 يوماً لكل العمال",
      all(r["month_days"] == 26 for r in scr.target_rows))
di = [c[0] for c in mcs.TARGET_COLS].index("month_days")
scr.t_table.item(1, di).setText("20")
scr.autosave()
scr.reload()
days = [r["month_days"] for r in scr.target_rows]
check("ويُعدَّل يوم أي عاملٍ وحده ويُحفظ", sorted(days) == [20, 26], days)

print("── ملخص قسم التصنيع")
d1, d2 = ms.month_range(per)
with db(readonly=True) as c:
    secs, tot = ms.losses(c, d1, d2)
    tf = reports.treasury_flow(c, d1, d2)
check("خياس كل قسمٍ وإجماليه",
      [s["label"] for s in secs] == ["المصنعين", "المركبين"]
      and tot["workers"] == 2, (secs, tot))
from models.accounts import acc_id  # noqa: E402
from services.accounting_engine import post_entry  # noqa: E402
with db() as c:
    post_entry(c, d1, "حركة خزينة", [
        {"account_id": acc_id(c, "1100"), "gold_debit": 50},
        {"account_id": acc_id(c, "3900"), "gold_credit": 50}], username="t")
dept = scr.dept
from ui.widgets.common import Card  # noqa: E402
scr.tabs.setCurrentIndex(titles.index("ملخص قسم التصنيع"))
dept.load()
check("لا لوحات كبيرة — جدولان في لوحتين بشريط عنوان",
      not hasattr(dept, "cards") and not hasattr(dept, "c_total")
      and not dept.findChildren(Card)
      and dept.p_loss.title.text() == "فواقد الورشة"
      and "دفتر الأستاذ" in dept.p_bal.title.text()
      and "عامل" in dept.p_loss.tag.text()
      and "الأرقام بـ" in dept.p_bal.tag.text())
check("جدول الفواقد: قسمان وصفّ الإجمالي", dept.t_loss.rowCount() == 3
      and dept.t_loss.item(2, 0).text() == "الإجمالي")
_tb = dept.t_loss.item(2, 0).background().color().name()
_tf = dept.t_loss.item(2, 0).foreground().color().name()
check("صفّ الإجمالي داكنٌ بخطٍّ ذهبي، وعمود «خياس القسم» عريض",
      QtGui.QColor(_tb).lightness() < 60
      and QtGui.QColor(_tf).lightness() > 150
      and dept.t_loss.item(0, 6).font().bold(), (_tb, _tf))
check("السطر الثاني اسمه «الرصيد الواقعي» ويُكتب، والنهاية محسوبة",
      dept.t_bal.item(1, 0).text() == "الرصيد الواقعي"
      and bool(dept.t_bal.item(1, 1).flags() & QtCore.Qt.ItemIsEditable)
      and not (dept.t_bal.item(1, dept.t_bal.columnCount() - 1).flags()
               & QtCore.Qt.ItemIsEditable))
hdr = [dept.t_bal.horizontalHeaderItem(i).text().replace("\n", " ")
       for i in range(dept.t_bal.columnCount())]
check("رصيد الخزينة: البداية · الوارد · الفصوص والأحجار · الفواقد · المصروف"
      " · النهاية", hdr[1].endswith("رصيد بداية الفترة")
      and "الوارد خلال الفترة" in hdr[2] and hdr[-1].endswith(
          "رصيد نهاية الفترة"), hdr)
check("ورصيد نهاية النظام = رصيد دفتر الأستاذ",
      abs(tf["closing"] - tf["ledger_closing"]) < 0.001)
# السطر اليدوي
for col in range(1, dept.t_bal.columnCount() - 1):
    dept.t_bal.item(1, col).setText(dept.t_bal.item(0, col).text())
check("رصيدٌ واقعي يطابق النظام ⇒ «الرصيد الواقعي مطابق»",
      "الرصيد الواقعي مطابق" in dept.match.text()
      and "غير" not in dept.match.text()
      and not dept.match.isHidden(), dept.match.text())
dept.t_bal.item(1, 1).setText("5")
check("وإن خالفه ⇒ «غير مطابق» بالفرق", "غير مطابق" in dept.match.text(),
      dept.match.text())
dept.autosave()
with db(readonly=True) as c:
    man = ms.manual(c, d1, d2)
check("والرصيد الواقعي يُحفظ لفترته", man and man["opening"] == 5, man)
dept.mode.setCurrentIndex(dept.mode.findData("custom"))
dept.d_from.setDate(QtCore.QDate.fromString(d1, "yyyy-MM-dd").addMonths(-2))
dept.load()
check("فترةٌ مخصّصة (من · إلى) تعرض شهورها",
      dept.span.text().startswith(dstr := dept.range()[0]), dept.span.text())

from services import print_manager as pm  # noqa: E402
html = pm.build_body("mfg_dept_summary", 0, date_from=d1, date_to=d2,
                     period_label="شهر")
check("ورقة الملخص: الفواقد ورصيد الخزينة و«الرصيد الواقعي» والفرق",
      "ملخص قسم التصنيع" in html and "خياس القسم" in html
      and "رصيد بداية الفترة" in html and "الرصيد الواقعي" in html
      and "الفرق" in html and 'class="mpanel"' in html)
check("والورقة بلا لوحاتٍ كبيرة ولا «يدوي»",
      "mcards" not in html and "خياس المصنعين" not in html
      and "يدوي" not in html and "إجمالي الخياس" not in html)
cap = []
pm.preview_document = lambda *a, **k: cap.append((a, k)) or True
scr.tabs.setCurrentIndex(titles.index("ملخص قسم التصنيع"))
scr.print_current()
check("زرّ الطباعة يطبع الملخص", cap and cap[-1][0][1] == "mfg_dept_summary")

print(f"\nالنتيجة: {len(OK)} ✔   {len(BAD)} ✘")
sys.exit(1 if BAD else 0)
