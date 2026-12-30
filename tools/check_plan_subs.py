# -*- coding: utf-8 -*-
"""لا يظهر في الحساب إلا ما اختاره المدير — حتى الشاشات التي بداخل الشاشات
(5.12.102).

    python3 tools/check_plan_subs.py [مجلد_الصور]

طلب صاحب النظام: «في شاشة الوارد من التصنيع لما سويت حساب محل جديد يظهر شاشة
ملخص قسم التصنيع … ما أبغاه يظهر أي شاشة إلا أختاره أنا، حتى الشاشات التي
تضمن شاشات بجانبها لا تظهر إلا بعد ما أختارها أنا».
"""
import os
import pathlib
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
T = tempfile.mkdtemp(prefix="plansubs_")
os.environ["JADEITE_DATA_DIR"] = T
os.environ["GOLD_ERP_DATA_DIR"] = T
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
OUT = sys.argv[1] if len(sys.argv) > 1 else ""

import main  # noqa: E402

for _l, f in main.prepare_steps():
    f()
from PyQt5 import QtCore, QtWidgets  # noqa: E402

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
from ui import kit  # noqa: E402

try:
    kit.apply(app)
except Exception:                                    # noqa: BLE001
    pass
from services import plan  # noqa: E402
from ui.plan_dialog import PlanDialog  # noqa: E402
import ui.main_window as mw  # noqa: E402

OK, BAD, INFO = [], [], []
mw.info = lambda *a, **k: INFO.append(a[1] if len(a) > 1 else "")
SUM = "ملخص قسم التصنيع"
SUPPLY = "الوارد من التصنيع"
FIN = "القوائم المالية"


def check(name, cond, info=""):
    (OK if cond else BAD).append(name)
    print(("  ✔ " if cond else "  ✘ ") + name + ("" if cond else f"  [{info}]"))


def window(p):
    plan.set_current(p)
    return mw.MainWindow({"username": "u", "full_name": "محل",
                          "role": "factory", "role_local": "accountant",
                          "tenant_id": "", "is_super": False})


def subs_of(win, key):
    for it, _p in win._iter_nav():
        if it.data(0, mw.NAV_KEY_ROLE) == key:
            return [it.child(i).data(0, mw.NAV_SUB_ROLE)[1]
                    for i in range(it.childCount())
                    if it.child(i).data(0, mw.NAV_SUB_ROLE)]
    return None


def tabs_of(scr, attr="tabs"):
    t = getattr(scr, attr)
    return [i for i in range(t.count()) if t.isTabVisible(i)]


U = {"id": 1, "username": "u", "full_name": "م", "role": "admin",
     "role_local": "accountant"}

print("① الحساب الجديد «محلات» كما يُنشأ من النافذة")
d = PlanDialog(None, "حساب جديد")
d.show()
d.kind.setCurrentIndex(d.kind.findData(plan.SHOP))
v = d.values()
check("كل قسمٍ داخل شاشةٍ معروضٌ في النافذة للاختيار",
      set(d._subs) == set(plan.ALL_SUBS), len(d._subs))
check("ولا قسم محدّدٌ من نفسه", d.checked_subs() == [], d.checked_subs())
if OUT:
    app.processEvents()
    d.resize(640, 760)
    d.screens.scrollToTop()
    app.processEvents()
    d.grab().save(f"{OUT}/plan_dialog.png")
w = window(dict(v, plan_type=v["type"]))
check("«ملخص قسم التصنيع» لا يظهر تحت «الوارد من التصنيع»",
      subs_of(w, SUPPLY) == [], subs_of(w, SUPPLY))
check("ولا يُفتح ولا يظهر في البحث",
      not w._plan_allows(w._sub_screens[SUM])
      and w._sub_screens[SUM] not in [x[3] for x in w._palette_static()])
w.switch(w._sub_screens[SUM])
check("وفتحه من رابطٍ يُرفض برسالة", INFO and "غير مفعّلة" in INFO[-1], INFO)
got = {k: subs_of(w, k) for k in plan.SUB_SCREENS if plan.allowed(k)}
check("ولا سهم بجانب أي شاشةٍ لم تُختر أقسامها",
      all(x == [] for x in got.values()), got)
check("والشاشات المختارة نفسها كلها ظاهرة",
      all(plan.allowed(s) for s in plan.PRESETS[plan.SHOP]))
w.close()

print("② التبويبات داخل الشاشة تتبع الاختيار")
from ui.customers_screen import CustomersScreen  # noqa: E402
from ui.reports.analysis_hub_screen import AnalysisHubScreen  # noqa: E402
from ui.reports.financial_statements_screen import (  # noqa: E402
    FinancialStatementsScreen)
from ui.reports.integrity_screen import IntegrityScreen  # noqa: E402

for cls, key, attr in ((CustomersScreen, "العملاء — المبيعات والسداد",
                        "sections"),
                       (AnalysisHubScreen, "التحليل والدراسات", "tabs"),
                       (FinancialStatementsScreen, FIN, "tabs"),
                       (IntegrityScreen, "سلامة السجل (بصمة القيود)",
                        "tabs")):
    scr = cls(U)
    t = getattr(scr, attr)
    check(f"«{key}»: بلا اختيارٍ يبقى أولها وحده بلا شريط تبويبات",
          tabs_of(scr, attr) == [0] and t.tabBar().isHidden(),
          tabs_of(scr, attr))
    names = plan.SUB_SCREENS[key]
    check("  وأسماء الأقسام بترتيب التبويبات نفسه", t.count() == len(names),
          (t.count(), len(names)))

d._item_changed  # noqa: B018
it = d._subs[plan.sub_key(FIN, "قائمة الدخل")]
it.setCheckState(QtCore.Qt.Checked)
d._subs[plan.sub_key(FIN, "ميزان المراجعة")].setCheckState(QtCore.Qt.Checked)
d._subs[plan.sub_key("العملاء — المبيعات والسداد", "ملف الجهة")
        ].setCheckState(QtCore.Qt.Checked)
v = d.values()
w = window(dict(v, plan_type=v["type"]))
check("ما اختاره يظهر في السهم بالضبط",
      subs_of(w, FIN) == ["ميزان المراجعة", "قائمة الدخل"],
      subs_of(w, FIN))
check("وقسمٌ واحد من الشاشة يظهر باسمه بدلها — بلا سهم (5.12.143)",
      subs_of(w, "العملاء — المبيعات والسداد") == []
      and [i.text(0) for i, _p in w._iter_nav() if i.data(
          0, mw.NAV_KEY_ROLE) == "العملاء — المبيعات والسداد"]
      == ["ملف الجهة"], subs_of(w, "العملاء — المبيعات والسداد"))
scr = FinancialStatementsScreen(U)
check("وتبويباته كذلك", tabs_of(scr) == [0, 2], tabs_of(scr))
check("وقسمٌ غير مختار لا يُفتح باسمه",
      scr.open_tab("التدفقات النقدية") is None
      and scr.tabs.currentIndex() == 0
      and scr.open_tab("قائمة الدخل") is not None)
c = CustomersScreen(U)
check("قسمٌ واحد غير الأول: يُفتح مبنيّاً مباشرةً",
      tabs_of(c, "sections") == [1] and c.sections.currentIndex() == 1
      and 0 in c._built, (tabs_of(c, "sections"), list(c._built)))
w.close()

print("③ النافذة: الربط بين الشاشة وأقسامها")
d._items[FIN].setCheckState(QtCore.Qt.Unchecked)
check("إزالة الشاشة تزيل أقسامها",
      not [k for k in d.checked_subs() if k.startswith(FIN)])
d._subs[plan.sub_key(FIN, "قائمة الدخل")].setCheckState(QtCore.Qt.Checked)
check("وتحديد القسم يحدد شاشته",
      d._items[FIN].checkState() == QtCore.Qt.Checked)
d._check(plan.ALL_SCREENS, plan.ALL_SUBS)
check("الكل بأقسامه = كل شيء، وما يُضاف بعده",
      plan.normalize(d.values())["screens"] == [])
d.cloud.setCurrentIndex(1)
check("ومعه نسخةٌ سحابية: قائمةٌ فارغة كما كانت", d.values()["screens"] == [])
d._check(plan.ALL_SCREENS)
check("والكل بلا أقسام = لا يظهر قسم",
      plan.STRICT in d.values()["screens"])
d._items["كشف حساب"].setCheckState(QtCore.Qt.Unchecked)
v = d.values()
check("شاشةٌ لم تُحدد لا تظهر تبعاً لغيرها",
      not plan.allows(plan.normalize(v), "كشف حساب")
      and plan.allows(plan.normalize(v), "الحركة اليومية"))
d._items["المبيعات"].setCheckState(QtCore.Qt.Unchecked)
check("«المبيعات» إن أُزيلت لا تعود مع «مبيعات/مرتجعات»",
      not plan.allows(plan.normalize(d.values()), "المبيعات"))
d._check(plan.PRESETS[plan.SHOP])
d._check_subs()
want = {k for k in plan.ALL_SUBS
        if k.split(" ‹ ")[0] in plan.PRESETS[plan.SHOP]}
check("زرّ «أقسام الشاشات المختارة» يحددها كلها",
      set(d.checked_subs()) == want)

print("④ الحسابات الموجودة من قبل لا تفقد شيئاً — إلا ملخص التصنيع")
old = {"plan_type": "shop", "screens": list(plan.PRESETS[plan.SHOP])}
w = window(old)
check("محلٌّ قديم: ملخص التصنيع لا يظهر", subs_of(w, SUPPLY) == [])
check("وأقسام شاشاته كما كانت",
      subs_of(w, FIN) == list(plan.SUB_SCREENS[FIN]))
w.close()
e = plan.effective(old)
d3 = PlanDialog(None, "تعديل", current=dict(old, max_devices=1))
check("ونافذة تعديله تعرض ما يظهر له الآن",
      set(d3.checked()) == set(e[0]) and set(d3.checked_subs()) == set(e[1])
      and plan.sub_key(SUPPLY, SUM) not in d3.checked_subs())
for name, p in (("مصنعٌ بقائمة", {"plan_type": "factory",
                                  "screens": [SUPPLY]}),
                ("محلٌّ عنده الرواتب", {
                    "plan_type": "shop",
                    "screens": [SUPPLY, "رواتب العمال والإدارة"]}),
                ("بكل الشاشات", {"plan_type": "shop", "screens": []})):
    plan.set_current(p)
    check(f"{name}: الملخص يبقى", plan.nav_subs(SUPPLY) == (SUM,))
plan.set_current(None)
check("بلا خطة (المدير · المحلي): كل الأقسام",
      plan.nav_subs(FIN) == plan.SUB_SCREENS[FIN]
      and plan.sections(FIN) == plan.SUB_SCREENS[FIN]
      and plan.allowed(SUM))
scr = FinancialStatementsScreen(U)
check("وتبويباتها كلها", len(tabs_of(scr)) == 6
      and not scr.tabs.tabBar().isHidden())
check("عدد الشاشات في رسالة التأكيد بلا الأقسام",
      plan.count_screens(["كشف حساب", plan.sub_key(FIN, "قائمة الدخل"),
                          plan.STRICT]) == 1
      and plan.count_screens([]) == len(plan.ALL_SCREENS))

print(f"\n{len(OK)} ✔   {len(BAD)} ✘")
sys.exit(1 if BAD else 0)
