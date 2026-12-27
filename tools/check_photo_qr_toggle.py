"""5.12.111: رمز QR لصور الموديلات في قالب «المبيعات والمرتجع» — مخفيٌّ
افتراضاً، و«⚙ عرض» يُظهره أو يخفيه. وشاشة «المبيعات والسداد» لا تومض نوافذ.

    python3 tools/check_photo_qr_toggle.py

- لا خانة «QR الصفحة» في شاشة المبيعات والمرتجع — والقرار من «⚙ عرض» وحده.
- مخفيٌّ: لا رمز في الفاتورة المطبوعة (ولو طُلب لفاتورةٍ قديمة)، ولا تُجهَّز
  صفحة الفاتورة عقب الترحيل. ظاهرٌ: الفاتورة الجديدة تحمل الرمز.
- رمز الهيئة (ZATCA) في الفاتورة الضريبية لا شأن له بهذا الخيار.
- فتح «المبيعات والسداد» على نوعٍ غير العملاء لا يُظهر نافذةً مستقلة.
"""
import os
import pathlib
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
os.environ["JADEITE_DATA_DIR"] = tempfile.mkdtemp(prefix="pqr_")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PyQt5 import QtCore, QtWidgets  # noqa: E402

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
import main  # noqa: E402

QtWidgets.QDialog.exec_ = lambda self, *a, **k: 0
QtWidgets.QMessageBox.exec_ = lambda self, *a, **k: 0
QtWidgets.QMenu.exec_ = lambda self, *a, **k: None
for _l, f in main.prepare_steps():
    f()
from database.database import db  # noqa: E402
from models import entities, inventory, invoices  # noqa: E402
from services import invoice_share, photo_qr, print_manager  # noqa: E402

OK, BAD = [], []


def check(name, cond, info=""):
    (OK if cond else BAD).append(name)
    print(("  ✔ " if cond else "  ✘ ") + name + ("" if cond else f"  [{info}]"))


SHOWN = []


class _Watch(QtCore.QObject):
    """كل نافذةٍ مستقلة تظهر (عدا النوافذ والحوارات المقصودة)."""
    def eventFilter(self, obj, ev):
        if ev.type() == QtCore.QEvent.Show and isinstance(obj, QtWidgets.QWidget) \
                and obj.isWindow() and not isinstance(
                    obj, (QtWidgets.QDialog, QtWidgets.QMainWindow, QtWidgets.QMenu)) \
                and obj.windowType() not in (QtCore.Qt.ToolTip, QtCore.Qt.Popup):
            SHOWN.append(type(obj).__name__)
        return False


_w = _Watch()
app.installEventFilter(_w)

# رمز الصور يُستبدل بوسمٍ معروف — فيُرى في القالب أو لا يُرى
photo_qr.qr_for_invoice = lambda *a, **k: "<!--PHOTO-QR-->"

with db() as c:
    cid = entities.add_entity(c, "عميل أ", "customer", username="admin")
    cid = cid if isinstance(cid, int) else cid["id"]
    entities.add_entity(c, "جهة ج", "other", username="admin")
    inventory.create_work_orders_batch(c, [
        {"wo_no": f"Q{i}", "gold": 10, "small_stones": 0, "big_stones": 0, "wage_per_gram": 10}
        for i in range(1, 5)], "2026-12-01", "admin")
    wo = {r["work_order_no"]: r["id"] for r in c.execute("SELECT id, work_order_no FROM work_orders")}
    old = invoices.create_sale(c, cid, [{"work_order_id": wo["Q1"]}], "2026-12-02", "admin",
                               apply_vat=False, qr_enabled=True)

print("── 1) الافتراضي: مخفي")
with db(readonly=True) as c:
    check("الخيار مخفيٌّ افتراضاً", not invoice_share.print_qr(c))
html = print_manager.build_html("invoice", old["id"])
check("فاتورةٌ قديمة طُلب لها الرمز: لا يُطبع وهو مخفي", "<!--PHOTO-QR-->" not in html)

import ui.main_window as mwin  # noqa: E402
import ui.widgets.common as wc  # noqa: E402
for name in ("info", "ask", "err", "warn", "notify"):
    for mod in (mwin, wc):
        if hasattr(mod, name):
            setattr(mod, name, lambda *a, **k: True)
mwin.MainWindow._warn_guard_off = lambda self, *a, **k: None
from ui.widgets.common import save_pref  # noqa: E402
save_pref("customers.party", "other", "admin")
win = mwin.MainWindow({"id": 1, "username": "admin", "full_name": "م", "role": "admin", "is_super": True})
win.resize(1366, 768)
win.show()
for _ in range(5):
    app.processEvents()
SHOWN.clear()
a = getattr(win, "_a_pqr", None)
check("بندٌ في «⚙ عرض»: «🖼 رمز QR للصور في قالب المبيعات والمرتجع»",
      a is not None and a in win._view_menu.actions() and a.isCheckable()
      and "رمز QR للصور" in a.text(), a.text() if a else None)
check("وبلا علامة (مخفي)", a is not None and not a.isChecked())

from ui.sales_screen import SalesScreen  # noqa: E402
ss = SalesScreen({"id": 1, "username": "admin", "role": "admin"})
ss.resize(1300, 800)
ss.show()
app.processEvents()
check("لا خانة «QR الصفحة» في شاشة المبيعات والمرتجع", not ss.qr_check.isVisibleTo(ss))
check("والقرار من «⚙ عرض»: مخفي ⇒ لا رمز للفاتورة الجديدة", ss._qr_printed() is False)

print("── 2) «⚙ عرض» يُظهره")
a.trigger()
app.processEvents()
with db(readonly=True) as c:
    check("الخيار ظاهرٌ الآن ومحفوظ", invoice_share.print_qr(c) and a.isChecked())
check("والشاشة تتبعه في الترحيل", ss._qr_printed() is True)
with db() as c:
    new = invoices.create_sale(c, cid, [{"work_order_id": wo["Q2"]}], "2026-12-03", "admin",
                               apply_vat=False, qr_enabled=ss._qr_printed())
    q = c.execute("SELECT qr_enabled FROM invoices WHERE id=?", (new["id"],)).fetchone()[0]
check("الفاتورة الجديدة تحمل طلب الرمز", q == 1, q)
html = print_manager.build_html("invoice", new["id"])
check("والرمز مطبوعٌ في قالبها", "<!--PHOTO-QR-->" in html)

print("── 3) ويخفيه")
a.trigger()
app.processEvents()
with db(readonly=True) as c:
    check("الخيار مخفيٌّ من جديد", not invoice_share.print_qr(c) and not a.isChecked())
html = print_manager.build_html("invoice", new["id"])
check("ولا رمز في القالب ولو طُلب له", "<!--PHOTO-QR-->" not in html)
check("ولا تُرفع صفحات الفواتير المعلّقة", invoice_share.republish_pending("x") == (0, 0))

print("── 4) «المبيعات والسداد» لا تومض نوافذ")
idx = next(i for i, n in win._screen_keys.items() if n == "العملاء — المبيعات والسداد")
SHOWN.clear()
win.switch(idx)
for _ in range(4):
    app.processEvents()
scr = win.stack.currentWidget()
cs = scr if hasattr(scr, "etype") else scr.findChild(QtWidgets.QWidget, "") and next(
    (w for w in scr.findChildren(QtWidgets.QWidget) if hasattr(w, "etype")), None)
check("فُتحت على «الجهات الأخرى» (فيها اختيار النشاط)", cs is not None and cs.etype() == "other"
      and cs.mode.isVisibleTo(cs), cs.etype() if cs else None)
check("ولم تظهر نافذةٌ مستقلة عند فتحها", SHOWN == [], SHOWN)

print(f"\nالنتيجة: {len(OK)} ✔   {len(BAD)} ✘")
sys.exit(1 if BAD else 0)
