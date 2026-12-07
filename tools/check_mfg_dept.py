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
# (5.12.19) أنواع فاقدٍ كثيرة: الخامس بعد 5115 كان يأخذ 5120 المحجوز لحسابٍ
# آخر في الدليل فيفشل الحفظ
with db() as c:
    _codes = [wl.add_loss_type(c, f"نوع فاقد إضافي {i}", "t")["code"]
              for i in range(1, 6)]
    _a5120 = c.execute("SELECT name FROM accounts WHERE code='5120'").fetchone()
check("إضافة أنواع فاقدٍ كثيرة لا تصطدم برقم حسابٍ موجود (5120)",
      len(set(_codes)) == 5 and "5120" not in _codes
      and _a5120 and _a5120["name"].startswith("فاقد فني"), _codes)
dept = scr.dept
from ui.widgets.common import Card  # noqa: E402
scr.resize(1300, 820)
scr.show()
scr.tabs.setCurrentIndex(titles.index("ملخص قسم التصنيع"))
dept.load()
from PyQt5.QtTest import QTest  # noqa: E402
QTest.qWait(150)
check("لا لوحات كبيرة ولا لوحة لخياس الإنتاج — فواقد الدفتر ثم الرصيد",
      not hasattr(dept, "cards") and not dept.findChildren(Card)
      and not hasattr(dept, "p_prod")
      and dept.p_wl.title.text() == "فواقد الورشة — من الدفتر"
      and "دفتر الأستاذ" in dept.p_bal.title.text()
      and "الأرقام بـ" in dept.p_bal.tag.text()
      and dept.p_bal.y() > dept.p_wl.y() + 20, dept.p_wl.geometry())
from ui.mfg_dept_summary_tab import _parse  # noqa: E402
_vis = [t for t in dept.wl_tables if not t.isHidden()]
_acc = []
for _t in _vis:
    for _r in range(_t.rowCount()):
        if _t.item(_r, 0).text():
            _acc.append((_t.item(_r, 0).text(), _parse(_t.item(_r, 1).text())))
_names = [a_ for a_, _v in _acc]
check(f"حسابات الفاقد ({len(_names)}) على أعمدةٍ متجاورة لا قائمةٍ طويلة",
      len(_vis) == ms.wl_columns(len(_names)) and len(_vis) == 3
      and len({_t.rowCount() for _t in _vis}) == 1
      and len({_t.y() for _t in _vis}) == 1
      and len({_t.x() for _t in _vis}) == len(_vis),
      (len(_names), len(_vis), [_t.rowCount() for _t in _vis]))
check("وفيها كل حسابات الفاقد بترتيب الدليل",
      set(_types) <= set(_names) and len(_names) == len(set(_names)),
      (_names, _types))
_wv = dict(_acc)
check("كل حسابٍ بصافيه (قبض − صرف): الأول 3 · الثاني 1.5",
      abs(_wv["فاقد اختبار أول"] - 3) < 0.005
      and abs(_wv["فاقد اختبار ثان"] - 1.5) < 0.005, _wv)
_li = [k for k in ("opening", "supply", "stones", "losses", "gold", "other",
                   "closing") if k != "other" or dept._show_other].index(
                       "losses") + 1
_tot = _parse(dept.wl_total_val.text().split()[0])
check("شريط «إجمالي فواقد الورشة» 4.5 = بند «فواقد الورشة» في رصيد الخزينة",
      dept.wl_total_lbl.text() == "إجمالي فواقد الورشة"
      and abs(_tot - 4.5) < 0.005
      and abs(_parse(dept.t_bal.item(0, _li).text()) - 4.5) < 0.005
      and dept.wl_total.y() > _vis[0].y(),
      (dept.wl_total_val.text(), dept.t_bal.item(0, _li).text()))
check("ألوانٌ فاتحة هادئة (لا أسود) — ولكل لوحةٍ لونها",
      all(QtGui.QColor(p_.c["band"]).lightness() > 170
          for p_ in (dept.p_wl, dept.p_bal))
      and QtGui.QColor(dept.p_wl.c["tot"]).lightness() > 170
      and dept.p_wl.c["acc"] != dept.p_bal.c["acc"])
check("قاعدة الأعمدة: ٣ فأقل عمود · حتى ٨ عمودان · أكثر ثلاثة",
      [ms.wl_columns(n) for n in (1, 3, 4, 8, 9, 14)] == [1, 1, 2, 2, 3, 3])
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
check("ورقة الملخص: حسابات الفاقد على أعمدة وإجماليها ثم الرصيد الواقعي",
      "ملخص قسم التصنيع" in html and 'class="wlgrid c' in html
      and "فواقد الورشة — من الدفتر" in html and "فاقد اختبار أول" in html
      and "فاقد اختبار ثان" in html and "إجمالي فواقد الورشة" in html
      and "رصيد بداية الفترة" in html and "الرصيد الواقعي" in html
      and "الفرق" in html)
check("والورقة بلا لوحة خياس الإنتاج ولا لوحاتٍ كبيرة ولا «يدوي»",
      "خياس إنتاج العمال" not in html and "mcards" not in html
      and "يدوي" not in html and "فواقد الورشة (الدفتر)" not in html)
cap = []
pm.preview_document = lambda *a, **k: cap.append((a, k)) or True
scr.tabs.setCurrentIndex(titles.index("ملخص قسم التصنيع"))
scr.print_current()
check("زرّ الطباعة يطبع الملخص", cap and cap[-1][0][1] == "mfg_dept_summary")

print(f"\nالنتيجة: {len(OK)} ✔   {len(BAD)} ✘")
sys.exit(1 if BAD else 0)
