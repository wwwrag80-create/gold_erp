# -*- coding: utf-8 -*-
"""5.12.110: قائمة «⚙ عرض» — «🧾 نوع الفواتير المعتمد» و«🏷 باركود 00010/0010».

  * «نوع الفواتير المعتمد»: مفصّلة أو مختصرة ⇒ كل الشاشات (المبيعات
    والمرتجعات · المشتريات والمرتجعات · التوريد · الأرصدة الافتتاحية)
    على الاختيار، والمفتوحة منها تتحوّل في الحال، ولكلٍّ أن تُغيَّر من
    خانتها وحدها بعده.
  * «باركود 00010/0010»: فصل أو عام ⇒ يتبدّل الوضع بصمت (بلا نافذة)، والعلامة
    على المختار.

    python tools/check_view_options.py
"""
import os
import pathlib
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
T = tempfile.mkdtemp(prefix="view_opts_")
os.environ["GOLD_ERP_DATA_DIR"] = os.environ["JADEITE_DATA_DIR"] = T
import config  # noqa: E402

config.DB_PATH = pathlib.Path(T) / "t.db"

OK, BAD = [], []


def check(name, cond, info=""):
    (OK if cond else BAD).append(name)
    print(("  ✔ " if cond else "  ✘ ") + name + ("" if cond else f"  [{info}]"))


from PyQt5 import QtWidgets  # noqa: E402

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
import main  # noqa: E402

for _l, f in main.prepare_steps():
    f()
from ui import main_window as mwin, doc_layout  # noqa: E402
from ui.widgets.common import load_pref, save_pref  # noqa: E402
from database.database import db  # noqa: E402
from models import stock_home  # noqa: E402

popups = []
for name in ("info", "warn", "err", "ask"):
    if hasattr(mwin, name):
        setattr(mwin, name, lambda *a, _n=name, **k: popups.append((_n, a)) or True)
mwin.MainWindow._warn_guard_off = lambda self, *a, **k: None
win = mwin.MainWindow({"id": 1, "username": "admin", "full_name": "المدير",
                       "role": "admin", "is_super": True})
win.resize(1366, 768)
win.show()


def pump(n=6):
    for _ in range(n):
        app.processEvents()


pump(8)
menus = [b.menu() for b in win.findChildren(QtWidgets.QToolButton)
         if b.text() == "⚙ عرض" and b.menu()]
check("زر «⚙ عرض» وقائمته", bool(menus))
menu = menus[0]
subs = {a.text(): a.menu() for a in menu.actions() if a.menu()}
m_inv = subs.get("🧾 نوع الفواتير المعتمد")
m_bulk = subs.get("🏷 باركود 00010/0010")
check("في القائمة «🧾 نوع الفواتير المعتمد»", m_inv is not None, list(subs))
check("وفيها «🏷 باركود 00010/0010»", m_bulk is not None, list(subs))
inv_acts = {a.text().split(" —")[0]: a for a in m_inv.actions()}
bulk_acts = {a.text().split(" —")[0]: a for a in m_bulk.actions()}
check("«نوع الفواتير»: زرّان مفصّلة · مختصرة", sorted(inv_acts) == sorted(["مفصّلة", "مختصرة"]), list(inv_acts))
check("«باركود 00010/0010»: زرّان فصل · عام", sorted(bulk_acts) == sorted(["فصل", "عام"]), list(bulk_acts))

print("── 1) نوع الفواتير المعتمد")
for n in ("مبيعات/مرتجعات", "المشتريات/مرتجع المشتريات", "الوارد من التصنيع",
          "الأرصدة الافتتاحية المخزنية"):
    check(f"تُفتح «{n}»", win.goto_by_name(n))
    pump(6)
from ui.sales_screen import InvoiceLayoutBox  # noqa: E402
boxes = [b for b in win.findChildren(InvoiceLayoutBox)]
keys = sorted({b.key for b in boxes})
check("خانتا «نوع الفاتورة» في المبيعات والمشتريات", keys == ["invoice_layout_purchase", "invoice_layout_sale"], keys)
prod = win.production_screen() if callable(getattr(win, "production_screen", None)) else None
prods = [w for w in win.findChildren(QtWidgets.QWidget) if hasattr(w, "b_normal") and hasattr(w, "is_normal")]
opens = [w for w in win.findChildren(QtWidgets.QWidget) if hasattr(w, "b_brief") and hasattr(w, "is_brief")]
check("شاشة التوريد مفتوحة", bool(prods))
check("شاشة الأرصدة الافتتاحية مفتوحة", bool(opens))
# 5.12.113: «زر نوع الفاتورة الذي كان يظهر في الشاشات أخفِه — الاعتماد من عرض»
check("ولا خانة «نوع الفاتورة/الإدخال» في أيٍّ منها",
      not [b for b in boxes if b.isVisibleTo(win) or b.b_simple.isVisibleTo(b.window())]
      and not [w for w in prods if w.b_normal.isVisibleTo(w)] and not [w for w in opens if w.b_brief.isVisibleTo(w)])
_t = [l.text() for l in win.findChildren(QtWidgets.QLabel) if l.isVisibleTo(win)
      and l.text().strip(" :") in ("نوع الفاتورة", "نوع الإدخال")]
check("ولا عنوانها", not _t, _t)
check("الافتراضي «مفصّلة» والعلامة عليها", doc_layout.current() == "full" and (
    win._sync_doc_layout() or inv_acts["مفصّلة"].isChecked()) and not inv_acts["مختصرة"].isChecked())
sizes0 = (win.width(), win.height())
inv_acts["مختصرة"].trigger()
pump(6)
check("مختصرة ⇒ المفاتيح الأربعة على المختصر", [load_pref(k, "") for k, _b, _f in doc_layout.PREFS]
      == ["simple", "simple", "normal", "brief"], [load_pref(k, "") for k, _b, _f in doc_layout.PREFS])
check("مختصرة ⇒ المبيعات والمشتريات المفتوحتان «عادية» في الحال", all(b.is_simple() for b in boxes))
check("مختصرة ⇒ التوريد المفتوح «عادي» في الحال", all(w.is_normal() for w in prods))
check("مختصرة ⇒ الأرصدة الافتتاحية «مختصر» في الحال", all(w.is_brief() for w in opens))
m_inv.aboutToShow.emit()
check("والعلامة على «مختصرة»", inv_acts["مختصرة"].isChecked() and not inv_acts["مفصّلة"].isChecked())
check("بلا أي نافذة منبثقة", not popups, popups)
check("ولا تمدّد للنافذة", (win.width(), win.height()) == sizes0, ((win.width(), win.height()), sizes0))
# اختيارٌ قديم لشاشةٍ وحدها (من نسخةٍ كانت خانتها فيها)
sale_box = next(b for b in boxes if b.key == "invoice_layout_sale")
sale_box.b_full.setChecked(True)
pump(3)
check("اختيارٌ قديم للمبيعات وحدها", load_pref("invoice_layout_sale", "") == "full"
      and load_pref("invoice_layout_purchase", "") == "simple" and all(w.is_normal() for w in prods))
m_inv.aboutToShow.emit()
check("ولا علامة على أيٍّ من الزرّين حين تختلف الشاشات", not inv_acts["مختصرة"].isChecked()
      and not inv_acts["مفصّلة"].isChecked())
doc_layout.unify("admin")
pump(3)
m_inv.aboutToShow.emit()
check("وعند فتح البرنامج تُوحَّد الشاشات على نوع المبيعات", doc_layout.current() == "full"
      and inv_acts["مفصّلة"].isChecked() and all(not b.is_simple() for b in boxes))
inv_acts["مختصرة"].trigger()
pump(6)
inv_acts["مفصّلة"].trigger()
pump(6)
check("مفصّلة ⇒ كل الشاشات «تفصيلية» في الحال", all(not b.is_simple() for b in boxes)
      and all(not w.is_normal() for w in prods) and all(not w.is_brief() for w in opens))
check("مفصّلة ⇒ المفاتيح الأربعة على المفصّل", [load_pref(k, "") for k, _b, _f in doc_layout.PREFS]
      == ["full", "full", "detail", "detail"])

print("── 2) باركود 00010/0010")
m_bulk.aboutToShow.emit()
check("الافتراضي «فصل» والعلامة عليه", bulk_acts["فصل"].isChecked() and not bulk_acts["عام"].isChecked())
bulk_acts["عام"].trigger()
pump(4)
with db(readonly=True) as c:
    check("«عام» ⇒ الوضع عام", stock_home.bulk_mode(c) == "general")
m_bulk.aboutToShow.emit()
check("والعلامة على «عام»", bulk_acts["عام"].isChecked() and not bulk_acts["فصل"].isChecked())
bulk_acts["فصل"].trigger()
pump(4)
with db(readonly=True) as c:
    check("«فصل» ⇒ الوضع فصل", stock_home.bulk_mode(c) == "split")
check("بلا أي نافذة منبثقة", not popups, popups)

print(f"\n{'✔' if not BAD else '✘'} {len(OK)} نجح · {len(BAD)} فشل")
win.close()
sys.exit(1 if BAD else 0)
