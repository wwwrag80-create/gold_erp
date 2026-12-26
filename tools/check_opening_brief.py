# -*- coding: utf-8 -*-
"""الأرصدة الافتتاحية المخزنية: «نوع الإدخال: مختصر · تفصيلي» (5.12.102).

    python3 tools/check_opening_brief.py [مجلد_الصور]

طلب صاحب النظام: «في الأرصدة الافتتاحية المخزنية ممكن نوع الإدخال يكون مختصر
يعني رقم باركود ووزن وكذا فقط». المختصر: الباركود والوزن (الوزن المقيد)
وحدهما، وآخر اختيارٍ يُحفظ، والرقم المحفوظ من السنة السابقة يأتي بوزنه
وبياناته كاملة ولو لم تظهر خاناتها.
"""
import datetime
import os
import pathlib
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
T = tempfile.mkdtemp(prefix="opbrief_")
os.environ["JADEITE_DATA_DIR"] = T
os.environ["GOLD_ERP_DATA_DIR"] = T
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
OUT = sys.argv[1] if len(sys.argv) > 1 else ""

import main  # noqa: E402
from services import login_flow, tenant_db, work_year, year_db  # noqa: E402

tenant_db.set_active_tenant("factory-OB-4444")
for _l, f in main.prepare_steps():
    f()
login_flow.bootstrap_tenant_db()
from PyQt5 import QtCore, QtWidgets  # noqa: E402
from PyQt5.QtTest import QTest  # noqa: E402

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
from database.database import db  # noqa: E402
from models import inventory  # noqa: E402
import ui.opening_stock_screen as os_  # noqa: E402
import ui.widgets.common as common  # noqa: E402

OK, BAD, MSGS = [], [], []


def check(name, cond, info=""):
    (OK if cond else BAD).append(name)
    print(("  ✔ " if cond else "  ✘ ") + name + ("" if cond else f"  [{info}]"))


os_.err = lambda _w, m, *a, **k: MSGS.append(f"ERR {m}")
os_.ask = lambda *a, **k: True
os_.info = lambda *a, **k: None
os_.posted = lambda *a, **k: MSGS.append("OK")
K = QtCore.Qt
U = {"id": 1, "username": "admin", "full_name": "م", "role": "admin",
     "role_local": "accountant"}
Y = datetime.date.today().year
with db() as c:
    inventory.create_work_orders_batch(c, [
        {"wo_no": "55001", "model_no": "MX7", "gold": 20, "small_stones": 1,
         "big_stones": 2, "wage_per_gram": 9, "discount_rate": 0.5}],
        datetime.date.today().isoformat(), "t")
year_db.start_fresh_year(Y + 1, "t")
year_db.activate(Y + 1)
login_flow.bootstrap_tenant_db()
with db() as c:
    work_year.set_year(c, "t", Y + 1)


def make():
    w = os_.OpeningStockScreen(U)
    w.resize(1366, 860)
    w.refresh()
    w.show()
    w.set_method(os_.M_WO)
    app.processEvents()
    return w


def shown(w):
    return [n for n in ("o_no", "o_w", "o_model", "o_gold", "o_small",
                        "o_big", "o_wage", "o_reg", "o_pic")
            if getattr(w, n).isVisible()]


def press(key=K.Key_Return):
    QTest.keyClick(app.focusWidget(), key)
    app.processEvents()


print("① التفصيلي كما كان")
s = make()
check("الافتراضي «تفصيلي» بكل خاناته",
      s.b_full.isChecked() and shown(s) == [
          "o_no", "o_model", "o_gold", "o_small", "o_big", "o_wage",
          "o_reg", "o_pic"], shown(s))
w0 = s.width()
if OUT:
    s.grab().save(f"{OUT}/opening_full.png")

print("② المختصر")
s.b_brief.click()
app.processEvents()
check("الباركود والوزن فقط", shown(s) == ["o_no", "o_w"], shown(s))
check("بلا أي تمدّدٍ في الشاشة", s.width() == w0
      and s.o_no.width() <= 320 and s.o_w.width() <= 200,
      (s.width(), w0, s.o_no.width(), s.o_w.width()))
check("والاختيار محفوظ",
      common.load_pref(os_.ENTRY_KIND_PREF, "") == "brief")
s.o_no.setFocus()
press()
check("Enter على باركودٍ فارغ يبقى مكانه", s.o_no.hasFocus() and not s.wos)
s.o_no.setText("N1")
press()
check("Enter ينتقل من الباركود إلى الوزن",
      s.o_w.hasFocus() or app.focusWidget() is s.o_w.lineEdit())
s.o_w.setValue(12.5)
press()
check("وEnter في الوزن يضيف السطر ويعود إلى الباركود",
      len(s.wos) == 1 and s.o_no.hasFocus() and s.o_w.value() == 0,
      (s.wos, MSGS))
check("بوزنه المقيد كما كُتب — بلا فصوصٍ ولا أحجار",
      s.wos and abs(s._wo_reg(s.wos[0]) - 12.5) < 1e-6
      and s.wos[0]["small_stones"] == s.wos[0]["big_stones"] == 0)
s.o_no.setText("N2")
s.o_no.setFocus()
press()
press()
check("بلا وزنٍ: يُرفض برسالةٍ واضحة", len(s.wos) == 1
      and MSGS and "اكتب الوزن" in MSGS[-1], MSGS[-1:])

print("③ رقمٌ محفوظٌ من السنة السابقة")
s.o_no.setText("55001")
s.o_no.setFocus()
press()
check("وزنه المقيد يظهر من نفسه (20 + 1 + 2×0.5 = 22)",
      abs(s.o_w.value() - s._wo_reg({
          "gold": 20, "small_stones": 1, "big_stones": 2,
          "discount_rate": 0.5})) < 0.01, s.o_w.value())
s.o_w.setFocus()
press()
w = s.wos[-1]
check("ويدخل ببياناته كاملةً: موديله وذهبه وفصوصه وأحجاره وأجره",
      w["wo_no"] == "55001" and w["model_no"] == "MX7"
      and (w["gold"], w["small_stones"], w["big_stones"]) == (20, 1, 2)
      and w["wage_per_gram"] == 9, w)
s.wos.pop()
s.o_no.setText("55001")
s.o_no.setFocus()
press()
s.o_w.setValue(15)
s.add_wo()
w = s.wos[-1]
check("وإن كُتب وزنٌ غيره فهو الوزن المقيد", abs(s._wo_reg(w) - 15) < 1e-6
      and w["model_no"] == "MX7", w)
s.o_no.setText("0010")
s.o_no.setFocus()
press()
s.o_w.setValue(3)
s.add_wo()
check("و0010 يدخل النواعم بوزنه", s.wos[-1]["bulk"]
      and abs(s._wo_reg(s.wos[-1]) - 3) < 1e-6)
if OUT:
    s.o_no.setText("N3")
    s.o_w.setValue(8.25)
    app.processEvents()
    s.grab().save(f"{OUT}/opening_brief.png")
    s.o_no.clear()
    s._clear_wo_fields()
s.post()
with db(readonly=True) as c:
    r = {x["work_order_no"]: x for x in c.execute(
        "SELECT work_order_no, registered_weight, model_no FROM work_orders"
        " WHERE is_deleted=0")}
check("الترحيل: الأطقم في الخزنة بأوزانها المقيدة", MSGS[-1] == "OK"
      and abs(r["N1"]["registered_weight"] - 12.5) < 0.01
      and abs(r["55001"]["registered_weight"] - 15) < 0.01,
      (MSGS[-1:], {k: dict(v) for k, v in r.items()}))

print("④ الاختيار يعود")
s2 = make()
check("شاشةٌ جديدة تفتح على «مختصر»", s2.b_brief.isChecked()
      and shown(s2) == ["o_no", "o_w"], shown(s2))
s2.o_no.setText("55001")
s2.o_no.setText("X9")
s2.o_w.setValue(7)
s2.b_full.click()
app.processEvents()
check("والتبديل إلى «تفصيلي» يحمل ما كُتب", abs(s2.o_gold.value() - 7) < 1e-6
      and s2.o_no.text() == "X9")
s2.o_small.setValue(1)
s2.b_brief.click()
app.processEvents()
check("والرجوع إلى «مختصر» يعرض الوزن المقيد نفسه",
      abs(s2.o_w.value() - float(s2.o_reg.text())) < 0.011,
      (s2.o_w.value(), s2.o_reg.text()))

print(f"\n{len(OK)} ✔   {len(BAD)} ✘")
sys.exit(1 if BAD else 0)
