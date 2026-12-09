# -*- coding: utf-8 -*-
"""ربط زرّ «📤 نشر» بحساب Supabase — مرةً واحدة على جهاز المدير (5.12.35).

المدير العام يدخل البرنامج بحسابه السحابي، ولا يحمل جهازه «مفتاح الخدمة»
الذي يحتاجه رفع التحديثات. هنا يلصقه **في برنامجه هو** مرةً واحدة: يُتحقَّق
منه على التخزين ثم يُحفظ في ملف `.env` على هذا الجهاز وحده — لا يُرسل إلى
أحد ولا يظهر في أي مكان، والخانة مخفيّة الحروف.
"""
from PyQt5 import QtCore, QtWidgets

HELP = ("لنشر التحديثات لكل المصانع يحتاج البرنامج «مفتاح الخدمة» لحسابك في "
        "Supabase — يُحفظ على هذا الجهاز وحده ولا يُرسل لأي أحد.\n\n"
        "من أين تأخذه:\n"
        "1) ادخل supabase.com وافتح مشروعك\n"
        "2) Project Settings ← API (أو API Keys)\n"
        "3) انسخ مفتاح «service_role» (أو «secret») والصقه هنا")


def ask_service_key(parent=None):
    """نافذة لصق المفتاح — يعيد النصّ الملصوق أو "" عند الإلغاء."""
    dlg = QtWidgets.QDialog(parent)
    dlg.setWindowTitle("ربط النشر بحسابك على Supabase")
    dlg.setLayoutDirection(QtCore.Qt.RightToLeft)
    dlg.setMinimumWidth(520)
    lay = QtWidgets.QVBoxLayout(dlg)
    t = QtWidgets.QLabel(HELP)
    t.setWordWrap(True)
    lay.addWidget(t)
    ed = QtWidgets.QLineEdit()
    ed.setEchoMode(QtWidgets.QLineEdit.Password)
    ed.setPlaceholderText("الصق مفتاح الخدمة هنا")
    ed.setLayoutDirection(QtCore.Qt.LeftToRight)
    lay.addWidget(ed)
    show = QtWidgets.QCheckBox("إظهار المفتاح")
    show.toggled.connect(lambda on: ed.setEchoMode(
        QtWidgets.QLineEdit.Normal if on else QtWidgets.QLineEdit.Password))
    lay.addWidget(show)
    bb = QtWidgets.QDialogButtonBox()
    ok = bb.addButton("حفظ وتحقّق", QtWidgets.QDialogButtonBox.AcceptRole)
    bb.addButton("إلغاء", QtWidgets.QDialogButtonBox.RejectRole)
    ok.setEnabled(False)
    ed.textChanged.connect(lambda s: ok.setEnabled(len(s.strip()) >= 20))
    bb.accepted.connect(dlg.accept)
    bb.rejected.connect(dlg.reject)
    lay.addWidget(bb)
    if dlg.exec_() != QtWidgets.QDialog.Accepted:
        return ""
    return ed.text().strip()
