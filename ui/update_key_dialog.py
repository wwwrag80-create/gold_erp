# -*- coding: utf-8 -*-
"""رمز استرداد توقيع التحديثات — عرضه مرةً ليُكتب، وإدخاله على جهازٍ جديد (5.12.98).

كل تحديثٍ يُنشر يوقَّع بمفتاحٍ على جهاز المدير وحده، ولا يقبل العملاء غيره. فإن
تلف الجهاز لزم المفتاح على الجهاز الجديد: هذا الرمز هو المفتاح نفسه مكتوباً.
"""
from PyQt5 import QtCore, QtWidgets

from ui import kit

WHY = ("من الآن يقبل برنامج عملائك التحديث الذي توقّعه أنت وحدك.\n"
       "التوقيع محفوظٌ على هذا الجهاز. فإن تلف الجهاز أو تغيّر، تحتاج هذا الرمز "
       "لتنشر من جهازٍ آخر.\n\n"
       "اكتبه على ورقة واحفظها مع أوراقك المهمة، ولا ترسله لأحد:")


def show_code(parent, code):
    """يعرض الرمز كبيراً في سطورٍ تُكتب بسهولة."""
    dlg = QtWidgets.QDialog(parent)
    dlg.setWindowTitle("رمز استرداد التحديثات")
    dlg.setLayoutDirection(QtCore.Qt.RightToLeft)
    dlg.setMinimumWidth(480)
    lay = QtWidgets.QVBoxLayout(dlg)
    lay.setSpacing(10)
    t = QtWidgets.QLabel(WHY)
    t.setWordWrap(True)
    lay.addWidget(t)
    parts = str(code).split("-")
    box = QtWidgets.QLabel("\n".join(
        "  -  ".join(parts[i:i + 4]) for i in range(0, len(parts), 4)))
    box.setObjectName("chipTitle")
    box.setLayoutDirection(QtCore.Qt.LeftToRight)
    box.setAlignment(QtCore.Qt.AlignCenter)
    box.setTextInteractionFlags(QtCore.Qt.TextSelectableByMouse)
    box.setStyleSheet("font-family:Consolas,'DejaVu Sans Mono',monospace;"
                      "font-size:17px; padding:14px; background:#ffffff;"
                      "color:#111111; border-radius:8px;")
    lay.addWidget(box)
    row = QtWidgets.QHBoxLayout()
    done = kit.PushButton("✔ كتبتُه")
    done.setObjectName("primary")
    done.clicked.connect(dlg.accept)
    row.addStretch(1)
    row.addWidget(done)
    lay.addLayout(row)
    dlg.exec_()
    return dlg


def ask_code(parent, why):
    """يطلب الرمز — نصُّه، أو "" عند الإلغاء."""
    dlg = QtWidgets.QDialog(parent)
    dlg.setWindowTitle("رمز استرداد التحديثات")
    dlg.setLayoutDirection(QtCore.Qt.RightToLeft)
    dlg.setMinimumWidth(480)
    lay = QtWidgets.QVBoxLayout(dlg)
    t = QtWidgets.QLabel(str(why) + "\n\nهو الرمز الذي كتبته على ورقة عند أول "
                         "نشرٍ موقّع (11 مجموعة من 5 حروف).")
    t.setWordWrap(True)
    lay.addWidget(t)
    ed = QtWidgets.QPlainTextEdit()
    ed.setLayoutDirection(QtCore.Qt.LeftToRight)
    ed.setFixedHeight(84)
    lay.addWidget(ed)
    bb = QtWidgets.QDialogButtonBox()
    ok = bb.addButton("متابعة", QtWidgets.QDialogButtonBox.AcceptRole)
    bb.addButton("إلغاء", QtWidgets.QDialogButtonBox.RejectRole)
    ok.setEnabled(False)
    ed.textChanged.connect(
        lambda: ok.setEnabled(len(ed.toPlainText().strip()) >= 50))
    bb.accepted.connect(dlg.accept)
    bb.rejected.connect(dlg.reject)
    lay.addWidget(bb)
    if dlg.exec_() != QtWidgets.QDialog.Accepted:
        return ""
    return ed.toPlainText().strip()
