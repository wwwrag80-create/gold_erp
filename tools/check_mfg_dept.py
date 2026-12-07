"""رواتب العمال والإدارة: الإنتاج أولاً ويغذّي التارجت والرواتب · أيام
الشهر للكل · ملخص قسم التصنيع (5.12.15) — بلا لوحاتٍ كبيرة، وجدولان
أنيقان، و«الرصيد الواقعي» للمطابقة (5.12.16) — ألوانٌ هادئة، والفواقد
عمودان (5.12.17) — لوحتا فواقد متجاورتان: خياس الإنتاج للعرض وحسابات
الفاقد من الدفتر · عناوين بلا تداخل · «الرصيد الواقعي» يُكتب فعلاً
(5.12.18).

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
# (5.12.18) عمليات «تسوية فواقد الورشة» على حسابين من حسابات الفاقد:
# الأول قبض 3 · والثاني قبض 2 ثم صرف 0.5 (صافيه 1.5) ⇒ فواقد الدفتر 4.5
from models import workshop_losses as wl  # noqa: E402
with db() as c:
    _a1 = wl.add_loss_type(c, "فاقد اختبار أول", "t")
    _a2 = wl.add_loss_type(c, "فاقد اختبار ثان", "t")
    wl.create_loss(c, _a1["id"], 3, d1, "t")
    wl.create_loss(c, _a2["id"], 2, d1, "t")
    wl.create_loss(c, _a2["id"], 0.5, d1, "t", kind="receipt")
    _types = [r["name"] for r in c.execute(
        "SELECT name FROM accounts WHERE parent_id=(SELECT id FROM accounts"
        " WHERE code=?) AND COALESCE(is_active,1)=1", (wl.LOSSES_PARENT,))]
dept = scr.dept
from ui.widgets.common import Card  # noqa: E402
scr.resize(1300, 820)
scr.show()
scr.tabs.setCurrentIndex(titles.index("ملخص قسم التصنيع"))
dept.load()
from PyQt5.QtTest import QTest  # noqa: E402
QTest.qWait(150)
check("لا لوحات كبيرة — لوحتا الفواقد متجاورتان ثم الرصيد",
      not hasattr(dept, "cards") and not dept.findChildren(Card)
      and dept.p_prod.title.text() == "خياس إنتاج العمال"
      and dept.p_wl.title.text() == "فواقد الورشة — من الدفتر"
      and "دفتر الأستاذ" in dept.p_bal.title.text()
      and "الأرقام بـ" in dept.p_bal.tag.text()
      and abs(dept.p_prod.y() - dept.p_wl.y()) <= 2
      and dept.p_prod.x() != dept.p_wl.x()
      and dept.p_bal.y() > dept.p_prod.y() + 20,
      (dept.p_prod.geometry(), dept.p_wl.geometry()))
from ui.mfg_dept_summary_tab import _parse  # noqa: E402


def _col(t):
    return ([t.item(r, 0).text() for r in range(t.rowCount())],
            [_parse(t.item(r, 1).text()) for r in range(t.rowCount())])


_pl, _pv = _col(dept.t_prod)
check("لوحة «خياس إنتاج العمال» للعرض فقط: المصنعين · المركبين · الإجمالي",
      _pl == ["فاقد المصنعين", "فاقد المركبين", "إجمالي الخياس"]
      and "للعرض فقط" in dept.p_prod.tag.text()
      and dept.t_prod.columnCount() == 2, (_pl, dept.p_prod.tag.text()))
check("وأرقامها نفسها التي في «إنتاج العمال»",
      abs(_pv[0] - secs[0]["section_loss"]) < 0.005
      and abs(_pv[1] - secs[1]["section_loss"]) < 0.005
      and abs(_pv[2] - _pv[0] - _pv[1]) < 0.005, (_pv, secs))
_wl, _wv = _col(dept.t_wl)
check("لوحة «فواقد الورشة — من الدفتر»: كل حسابات الفاقد ثم إجماليها",
      _wl[-1] == "إجمالي فواقد الورشة" and set(_types) <= set(_wl[:-1])
      and "فواقد الورشة (الدفتر)" not in _wl, (_wl, _types))
check("كل حسابٍ بصافيه (قبض − صرف): الأول 3 · الثاني 1.5",
      abs(_wv[_wl.index("فاقد اختبار أول")] - 3) < 0.005
      and abs(_wv[_wl.index("فاقد اختبار ثان")] - 1.5) < 0.005, (_wl, _wv))
_li = [k for k in ("opening", "supply", "stones", "losses", "gold", "other",
                   "closing") if k != "other" or dept._show_other].index(
                       "losses") + 1
check("وإجماليها 4.5 = بند «فواقد الورشة» في رصيد الخزينة",
      abs(_wv[-1] - 4.5) < 0.005
      and abs(_parse(dept.t_bal.item(0, _li).text()) - 4.5) < 0.005,
      (_wv[-1], dept.t_bal.item(0, _li).text()))
_tb = dept.t_wl.item(dept.t_wl.rowCount() - 1, 0).background().color()
check("ألوانٌ فاتحة هادئة (لا أسود) — ولكل لوحةٍ لونها",
      _tb.lightness() > 170
      and all(QtGui.QColor(p_.c["band"]).lightness() > 170
              for p_ in (dept.p_prod, dept.p_wl, dept.p_bal))
      and len({dept.p_prod.c["acc"], dept.p_wl.c["acc"],
               dept.p_bal.c["acc"]}) == 3, _tb.name())
_hh = dept.t_bal.horizontalHeader()
_fc, _fh = dept.p_bal.fonts()
_need = 2 * QtGui.QFontMetrics(_fh).lineSpacing()
check("لا تداخل في العناوين: رأس الرصيد يتسع لسطرين بخطّه الحقيقي",
      _hh.height() >= _need + 8
      and dept.t_bal.height() >= _hh.height() + 3 * dept.p_bal.row_h,
      (_hh.height(), _need))
check("ولا يُقصّ حرفٌ في الصفوف",
      dept.p_bal.row_h >= QtGui.QFontMetrics(_fc).lineSpacing() + 10,
      dept.p_bal.row_h)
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

print("── الكتابة الفعلية في «الرصيد الواقعي»")
_t = dept.t_bal
_tr = _t.editTriggers()
check("الجدول يقبل الكتابة: نقرتان · الكتابة مباشرة · F2",
      bool(_tr & QtWidgets.QAbstractItemView.DoubleClicked)
      and bool(_tr & QtWidgets.QAbstractItemView.AnyKeyPressed)
      and bool(_tr & QtWidgets.QAbstractItemView.EditKeyPressed), int(_tr))
_r = _t.visualItemRect(_t.item(1, 1))
QTest.mouseClick(_t.viewport(), QtCore.Qt.LeftButton, QtCore.Qt.NoModifier,
                 _r.center())
QTest.mouseDClick(_t.viewport(), QtCore.Qt.LeftButton, QtCore.Qt.NoModifier,
                  _r.center())
QTest.qWait(60)
_ed = [e for e in _t.findChildren(QtWidgets.QLineEdit) if e.isVisible()]
_editing = _t.state() == QtWidgets.QAbstractItemView.EditingState
if _ed:
    _ed[0].selectAll()
    QTest.keyClicks(_ed[0], "7.25")
    QTest.keyClick(_ed[0], QtCore.Qt.Key_Return)
QTest.qWait(60)
check("نقرتان على خانة «رصيد بداية الفترة» تفتح الكتابة، فيُكتب 7.25",
      _editing and bool(_ed) and abs(_parse(_t.item(1, 1).text()) - 7.25)
      < 0.005, (_editing, len(_ed), _t.item(1, 1).text()))
_t.setCurrentCell(1, 2)
QTest.keyClicks(_t, "4")
QTest.qWait(40)
_ed = [e for e in _t.findChildren(QtWidgets.QLineEdit) if e.isVisible()]
if _ed:
    QTest.keyClick(_ed[0], QtCore.Qt.Key_Return)
QTest.qWait(60)
check("والكتابة مباشرةً على خانةٍ محدّدة تكتب فيها (4)",
      abs(_parse(_t.item(1, 2).text()) - 4) < 0.005, _t.item(1, 2).text())
_cl = _t.columnCount() - 1
check("ورصيد النهاية الواقعي والفرق يتحدّثان فوراً",
      "غير مطابق" in dept.match.text()
      and _parse(_t.item(2, 1).text()) != 0, (dept.match.text(),
                                              _t.item(2, 1).text()))
# يطابق النظام كله ⇒ «مطابق»
for col in range(1, _t.columnCount() - 1):
    _t.item(1, col).setText(_t.item(0, col).text())
check("رصيدٌ واقعي يطابق النظام ⇒ «الرصيد الواقعي مطابق»",
      "الرصيد الواقعي مطابق" in dept.match.text()
      and "غير" not in dept.match.text()
      and not dept.match.isHidden(), dept.match.text())
_t.item(1, 1).setText("5")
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
check("ورقة الملخص: لوحتا الفواقد متجاورتان ورصيد الخزينة والرصيد الواقعي",
      "ملخص قسم التصنيع" in html and 'class="mrow"' in html
      and "خياس إنتاج العمال" in html and "للعرض فقط" in html
      and "فاقد المصنعين" in html and "فاقد المركبين" in html
      and "فواقد الورشة — من الدفتر" in html and "فاقد اختبار أول" in html
      and "فاقد اختبار ثان" in html and "إجمالي فواقد الورشة" in html
      and "رصيد بداية الفترة" in html and "الرصيد الواقعي" in html
      and "الفرق" in html)
check("والورقة بلا لوحاتٍ كبيرة ولا «يدوي» ولا صفّ «فواقد الورشة (الدفتر)»",
      "mcards" not in html and "يدوي" not in html
      and "فواقد الورشة (الدفتر)" not in html and "الخياس الموجب" not in html)
cap = []
pm.preview_document = lambda *a, **k: cap.append((a, k)) or True
scr.tabs.setCurrentIndex(titles.index("ملخص قسم التصنيع"))
scr.print_current()
check("زرّ الطباعة يطبع الملخص", cap and cap[-1][0][1] == "mfg_dept_summary")

print(f"\nالنتيجة: {len(OK)} ✔   {len(BAD)} ✘")
sys.exit(1 if BAD else 0)
