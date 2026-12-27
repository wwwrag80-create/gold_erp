# -*- coding: utf-8 -*-
"""أزرار كل النوافذ بالعربية — لا Save ولا Cancel ولا OK (5.12.116).

    python3 tools/check_arabic_buttons.py
"""
import os
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PyQt5 import QtCore, QtWidgets  # noqa: E402

OK, BAD = [], []


def check(name, cond, info=""):
    (OK if cond else BAD).append(name)
    print(("  ✔ " if cond else "  ✘ ") + name
          + ("" if cond else f"   ← {str(info)[:400]}"), flush=True)


app = QtWidgets.QApplication([])
app.setLayoutDirection(QtCore.Qt.RightToLeft)
from ui import styles  # noqa: E402

styles.apply(app)
check("اتجاه النظام بقي من اليمين", app.layoutDirection()
      == QtCore.Qt.RightToLeft)


def english(w):
    return [b.text() for b in w.findChildren(QtWidgets.QAbstractButton)
            if any("a" <= c.lower() <= "z" for c in b.text())]


B = QtWidgets.QDialogButtonBox
every = B.StandardButtons(0)
for n in ("Ok Save SaveAll Open Yes YesToAll No NoToAll Abort Retry Ignore"
          " Close Cancel Discard Help Apply Reset RestoreDefaults").split():
    every |= getattr(B, n)
box = B(every)
check(f"كل الأزرار الجاهزة ({len(box.buttons())}) بالعربية",
      len(box.buttons()) == 18 and not english(box), english(box))
row = B(B.Save | B.Cancel)
check("«تعديل السطر»: حفظ · إلغاء", (row.button(B.Save).text(),
      row.button(B.Cancel).text()) == ("حفظ", "إلغاء"),
      [b.text() for b in row.buttons()])
row.button(B.Save).setText("تجربة وحفظ")
check("والنص الذي كتبته النافذة بنفسها يبقى",
      row.button(B.Save).text() == "تجربة وحفظ")

import gc  # noqa: E402

junk = [bytes(1500) for _ in range(20000)]
del junk
gc.collect()
junk = [b"x" * n for n in range(1, 6000)]
late = B(B.Close)
check("وتبقى سليمةً بعد استهلاك الذاكرة",
      late.button(B.Close).text() == "إغلاق", late.button(B.Close).text())
GOT = []


def snap():
    d = app.activeModalWidget()
    if d is None:
        return QtCore.QTimer.singleShot(50, snap)
    GOT.append((type(d).__name__, [b.text() for b in d.findChildren(
        QtWidgets.QPushButton)], english(d)))
    d.reject()


QtCore.QTimer.singleShot(50, snap)
QtWidgets.QInputDialog.getText(None, "اسم", "اكتب الاسم")
QtCore.QTimer.singleShot(50, snap)
m = QtWidgets.QMessageBox(QtWidgets.QMessageBox.Question, "سؤال", "أكمل؟",
                          QtWidgets.QMessageBox.Yes
                          | QtWidgets.QMessageBox.No)
m.setDetailedText("تفاصيل")
m.exec_()
check("نافذة كتابة الاسم: موافق · إلغاء", GOT and set(GOT[0][1])
      == {"موافق", "إلغاء"}, GOT)
check("ونافذة السؤال: نعم · لا · إظهار التفاصيل", len(GOT) == 2
      and not GOT[1][2] and {"نعم", "لا"} <= set(GOT[1][1]), GOT)
print(f"\nالنتيجة: {len(OK)} ✔   {len(BAD)} ✘")
sys.stdout.flush()
os._exit(1 if BAD else 0)
