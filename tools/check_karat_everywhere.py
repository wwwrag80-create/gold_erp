"""5.12.110: العيار المختار في الأعلى = عيار النظام كله.

    python3 tools/check_karat_everywhere.py

يُختار عيارٌ من الشريط العلوي ⇐ كل خانة عيارٍ في كل شاشات البرنامج تفتح
عليه (تُفتح الشاشات كلها واحدةً واحدة، وكل تبويباتها)، والأوزان تُعرض به،
ورابط المدير يقرؤه — ولكل السنوات: بُدِّل في سنةٍ فتُفتح الأخرى عليه.
والقيد يبقى بمكافئ 18 لا يتغيّر فيه رقم.
"""
import os
import pathlib
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
T = tempfile.mkdtemp(prefix="karat_all_")
os.environ["JADEITE_DATA_DIR"] = T
os.environ["GOLD_ERP_DATA_DIR"] = T
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import main  # noqa: E402
from services import login_flow, tenant_db  # noqa: E402

tenant_db.set_active_tenant("factory-KA-1010")
for _l, f in main.prepare_steps():
    f()
login_flow.bootstrap_tenant_db()
from PyQt5 import QtWidgets  # noqa: E402

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
# لا نافذة تنتظر ضغطةً في الفحص
QtWidgets.QDialog.exec_ = lambda self, *a, **k: 0
QtWidgets.QMessageBox.exec_ = lambda self, *a, **k: 0
QtWidgets.QMenu.exec_ = lambda self, *a, **k: None
from database.database import db  # noqa: E402
from models import fiscal, inventory  # noqa: E402
from services import karat_view as kv, year_db  # noqa: E402

OK, BAD = [], []


def check(name, cond, info=""):
    (OK if cond else BAD).append(name)
    print(("  ✔ " if cond else "  ✘ ") + name + ("" if cond else f"  [{info}]"))


def stored():
    with db(readonly=True) as c:
        return fiscal.get_setting(c, kv.SETTING_KEY, "")


print("── 1) الاختيار يُحفظ للنظام")
with db() as c:
    inventory.create_work_orders_batch(c, [
        {"wo_no": "K1", "gold": 21, "small_stones": 0, "big_stones": 0, "wage_per_gram": 14}],
        "2026-12-01", "t")
kv.set_active(21, "t")
kv.reset_cache()
check("عيار 21 محفوظ ويُقرأ بعد إعادة التشغيل", kv.active() == 21 and stored() == "21", stored())
check("الأوزان تُعرض به والقيد بمكافئ 18: 21 جم(18) = 18 جم(21)",
      abs(kv.g(21) - 18) < 1e-9 and abs(kv.store(18) - 21) < 1e-9)
check("والأجر للجرام عكسه — فالإجمالي النقدي كما هو (بالهللة)",
      abs(kv.rate(14) * kv.g(21) - 14 * 21) < 0.1 and abs(kv.rate(14) - 16.33) < 0.005, kv.rate(14))

print("── 2) لكل السنوات")
NEW = 2027
year_db.start_fresh_year(NEW, "t")
year_db.activate(NEW)
login_flow.bootstrap_tenant_db()
check(f"السنة الجديدة {NEW} تفتح على 21", kv.active() == 21, kv.active())
kv.set_active(22, "t")
year_db.activate(None)
check("بُدِّل إلى 22 في السنة الجديدة ⇒ السابقة تفتح على 22 أيضاً", kv.active() == 22 and stored() == "22",
      (kv.active(), stored()))
kv.set_active(21, "t")
year_db.activate(NEW)
check("ورجوعاً: 21 في السابقة ⇒ الجديدة على 21", kv.active() == 21, kv.active())
year_db.activate(None)

print("── 3) كل خانات العيار في كل الشاشات")
import ui.main_window as mwin  # noqa: E402
import ui.widgets.common as wc  # noqa: E402
for name in ("info", "ask", "err", "warn", "notify"):
    for mod in (mwin, wc):
        if hasattr(mod, name):
            setattr(mod, name, lambda *a, **k: True)
mwin.MainWindow._warn_guard_off = lambda self, *a, **k: None
KS = {18, 21, 22, 24}
for K in (22, 21):
    kv.set_active(K, "t")
    win = mwin.MainWindow({"id": 1, "username": "admin", "full_name": "م", "role": "admin", "is_super": True})
    win.resize(1366, 768)
    win.show()
    for _ in range(6):
        app.processEvents()
    top = getattr(win, "karat_box", None)
    check(f"عيار {K}: الشريط العلوي عليه", top is not None and top.currentData() == K,
          top.currentData() if top else None)
    seen, bad, screens = 0, [], 0
    for idx in range(1, len(win.screens)):
        name = win._screen_keys.get(idx, str(idx))
        if name == "الحسابات والإيقاف":          # يتصل بالسحابة — بلا خانة عيار
            continue
        try:
            win.switch(idx)
        except Exception as e:                       # noqa: BLE001
            bad.append((name, f"لم تُفتح: {e}"))
            continue
        screens += 1
        for _ in range(3):
            app.processEvents()
        w = win.stack.currentWidget()
        for tw in w.findChildren(QtWidgets.QTabWidget):
            for i in range(tw.count()):
                tw.setCurrentIndex(i)
                app.processEvents()
        for cb in w.findChildren(QtWidgets.QComboBox):
            data = [cb.itemData(i) for i in range(cb.count())]
            ints = {int(d) for d in data if isinstance(d, int) and not isinstance(d, bool)}
            if len(ints) >= 2 and ints <= KS and len(ints) == len([d for d in data if d is not None]):
                seen += 1
                if cb.currentData() != K:
                    bad.append((name, cb.currentData(), cb.toolTip()[:60]))
    check(f"عيار {K}: كل خانات العيار ({seen}) في {screens} شاشة تفتح عليه", seen >= 15 and not bad, bad)
    win.close()
    win.deleteLater()
    app.processEvents()

print("── 4) رابط المدير")
from services import manager_web as mweb  # noqa: E402
check("رابط المدير يقرأ عيار النظام نفسه", int(kv.active()) == 21 and "kv.active()" in
      pathlib.Path(mweb.__file__).read_text(encoding="utf-8"))

print(f"\nالنتيجة: {len(OK)} ✔   {len(BAD)} ✘")
sys.exit(1 if BAD else 0)
