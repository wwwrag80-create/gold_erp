# -*- coding: utf-8 -*-
"""الجهة أو الحساب الجديد يظهر في البحث **فور إضافته** (5.12.116).

    python3 tools/check_quick_search.py

شكوى صاحب النظام: «أنشأت جهة باسم محمد، أبحث فوق: محمد — ما يظهر إلا بعد
فترة». كان فهرس البحث العلوي لا يُعاد قبل ربع دقيقة من آخر قراءة. يُفحص كما
يعمل المستخدم: النافذة مفتوحة، تُضاف الجهة، ثم يُكتب اسمها — وفي قوائم
الشاشات المفتوحة من قبل كذلك.
"""
import os
import pathlib
import shutil
import sys
import tempfile
import time

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
T = tempfile.mkdtemp(prefix="quick_")
os.environ["GOLD_ERP_DATA_DIR"] = os.environ["JADEITE_DATA_DIR"] = T
import config  # noqa: E402

config.DB_PATH = pathlib.Path(T) / "t.db"
from PyQt5 import QtCore, QtGui, QtWidgets  # noqa: E402

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
import main  # noqa: E402

for _l, f in main.prepare_steps():
    f()
from database.database import db  # noqa: E402
from models.entities import add_entity  # noqa: E402
from ui.main_window import MainWindow  # noqa: E402
from ui.widgets.common import SearchCombo  # noqa: E402

OK, BAD = [], []


def check(name, cond, info=""):
    (OK if cond else BAD).append(name)
    print(("  ✔ " if cond else "  ✘ ") + name
          + ("" if cond else f"   ← {str(info)[:300]}"), flush=True)


def pump(sec=0.05):
    t = time.time()
    while time.time() - t < sec:
        app.processEvents()
        time.sleep(0.005)


with db() as c:
    add_entity(c, "محل النخبة", "customer", username="t")
W = MainWindow({"id": 1, "username": "admin", "full_name": "م",
                "role": "admin", "role_local": "accountant"})
W.resize(1366, 728)
W.show()
W._load_quick_index()
Q, LE = W.quick, W.quick.lineEdit()


def suggested(text, focus=True):
    """يكتب المستخدم في البحث العلوي — وما يُقترح عليه."""
    if focus:
        LE.clearFocus()
        LE.clear()
        QtWidgets.QApplication.sendEvent(
            LE, QtGui.QFocusEvent(QtCore.QEvent.FocusIn))
    LE.clear()
    for ch in text:
        QtWidgets.QApplication.sendEvent(LE, QtGui.QKeyEvent(
            QtCore.QEvent.KeyPress, 0, QtCore.Qt.NoModifier, ch))
    p = Q._proxy
    return LE.text(), [p.index(i, 0).data() for i in range(p.rowCount())]


print("── البحث العلوي")
check("قبل إضافتها: لا «محمد»", suggested("محمد")[1] == [],
      suggested("محمد"))
with db() as c:
    add_entity(c, "محمد", "customer", username="t")
t, s = suggested("محمد")
check("أُنشئت جهة «محمد» ← تظهر في الحال", t == "محمد" and "محمد" in s,
      (t, s))
with db() as c:
    add_entity(c, "محمد السالم", "supplier", vat_number="300000000000003",
               username="t")
t, s = suggested("محمد", focus=False)
check("والخانة مفتوحةٌ من قبل: تظهر من أول حرف، وما كُتب يبقى",
      t == "محمد" and {"محمد", "محمد السالم"} <= set(s), (t, s))
OPEN = []
W.open_ledger = lambda code: OPEN.append(code)
Q._resolve()
W._quick_open()
with db(readonly=True) as c:
    code = c.execute("SELECT a.code FROM entities e JOIN accounts a ON"
                     " a.id=e.account_id WHERE e.name='محمد'").fetchone()[0]
check("واختيارها يفتح كشف حسابها", OPEN == [code], (OPEN, code))
with db() as c:
    p = c.execute("SELECT id FROM accounts WHERE is_postable=0 AND"
                  " type='asset' ORDER BY code LIMIT 1").fetchone()[0]
    r = c.execute("SELECT * FROM accounts WHERE is_postable=1 LIMIT 1"
                  ).fetchone()
    d = {k: r[k] for k in r.keys() if k not in ("id", "code", "name")}
    d.update(code="119977", name="صندوق الاختبار الجديد", parent_id=p,
             is_active=1)
    d.update({k: v for k, v in (("is_system", 0), ("system_tag", None))
              if k in d})
    c.execute(f"INSERT INTO accounts({','.join(d)}) VALUES("
              f"{','.join('?' * len(d))})", tuple(d.values()))
check("وحسابٌ جديد في الشجرة كذلك", any(
    "صندوق الاختبار" in x for x in suggested("صندوق الاختبار")[1]),
    suggested("صندوق الاختبار"))
with db() as c:
    c.execute("UPDATE entities SET name='محمد الخالد' WHERE name='محمد'")
check("وتعديل الاسم يظهر في الحال",
      "محمد الخالد" in suggested("الخالد")[1], suggested("الخالد"))
sig = W._quick_sig
n = []
W._load_quick_index = lambda: n.append(1)
suggested("مح")
check("وما لم يتغيّر شيءٌ لا يُعاد بناء الفهرس (لا بطء)", not n, n)

print("── قوائم الشاشات المفتوحة من قبل")
names = ["مبيعات/مرتجعات", "سندات قبض/صرف", "المشتريات/مرتجع المشتريات",
         "المبيعات الضريبية", "كشف حساب"]
it, have = QtWidgets.QTreeWidgetItemIterator(W.sidebar), []
while it.value():
    v = it.value().data(0, QtCore.Qt.UserRole)
    if v is not None and v >= 0:
        have.append(it.value().text(0))
    it += 1
names = [x for x in names if x in have]
for x in names:
    W.goto_by_name(x)
    pump(.2)
with db() as c:
    add_entity(c, "عبدالمجيد الجديد", "customer", username="t")
    add_entity(c, "عبدالمجيد المورد", "supplier", vat_number="300000000000003",
               username="t")
for x in names:
    W.goto_by_name(x)
    pump(.25)
    seen = [cb.itemText(i) for cb in W.stack.currentWidget().findChildren(
        QtWidgets.QComboBox) for i in range(cb.count())
        if "عبدالمجيد" in cb.itemText(i)]
    check(f"«{x}»: الجهة الجديدة في قائمتها", bool(seen), seen)

print(f"\nالنتيجة: {len(OK)} ✔   {len(BAD)} ✘")
shutil.rmtree(T, ignore_errors=True)
sys.stdout.flush()
os._exit(1 if BAD else 0)
