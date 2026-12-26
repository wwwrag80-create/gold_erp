# -*- coding: utf-8 -*-
"""ربط زرّ «📤 نشر» بحساب Supabase — مرةً واحدة على جهاز المدير (5.12.35 · 5.12.36).

المدير العام قد يدخل البرنامج بالحساب المحلي فلا يحمل جهازه إعدادات السحابة
ولا «مفتاح الخدمة» الذي يحتاجه رفع التحديثات. هنا يلصقهما **في برنامجه هو**
مرةً واحدة: رابط المشروع (إن لم يكن معروفاً) ومفتاح الخدمة — يُتحقَّق منهما على
التخزين ثم يُحفظان على هذا الجهاز وحده، لا يُرسلان إلى أحد، وخانة المفتاح
مخفيّة الحروف.
"""
from PyQt5 import QtCore, QtWidgets

HELP_KEY = ("لنشر التحديثات لكل المشتركين يحتاج البرنامج من حسابك في Supabase "
            "ما يلي — يُحفظ على هذا الجهاز وحده ولا يُرسل لأي أحد.\n\n"
            "من أين تأخذه:\n"
            "1) ادخل supabase.com وافتح مشروعك\n"
            "2) Project Settings ← API (أو Data API و API Keys)\n")
HELP_URL = "3) انسخ «Project URL» (مثل https://abcd.supabase.co) والصقه في الخانة الأولى\n"
HELP_SECRET = "• انسخ مفتاح «service_role» (أو «secret») والصقه في خانة المفتاح"


def ask_service_key(parent=None, need_url=False):
    """نافذة الربط — يعيد {"url", "key"} أو None عند الإلغاء."""
    dlg = QtWidgets.QDialog(parent)
    dlg.setWindowTitle("ربط النشر بحسابك على Supabase")
    dlg.setLayoutDirection(QtCore.Qt.RightToLeft)
    dlg.setMinimumWidth(540)
    lay = QtWidgets.QVBoxLayout(dlg)
    t = QtWidgets.QLabel(HELP_KEY + (HELP_URL if need_url else "") + HELP_SECRET)
    t.setWordWrap(True)
    lay.addWidget(t)
    url = None
    if need_url:
        url = QtWidgets.QLineEdit()
        url.setPlaceholderText("Project URL — https://xxxx.supabase.co")
        url.setLayoutDirection(QtCore.Qt.LeftToRight)
        lay.addWidget(QtWidgets.QLabel("رابط المشروع:"))
        lay.addWidget(url)
    ed = QtWidgets.QLineEdit()
    ed.setEchoMode(QtWidgets.QLineEdit.Password)
    ed.setPlaceholderText("الصق مفتاح الخدمة هنا")
    ed.setLayoutDirection(QtCore.Qt.LeftToRight)
    lay.addWidget(QtWidgets.QLabel("مفتاح الخدمة:"))
    lay.addWidget(ed)
    show = QtWidgets.QCheckBox("إظهار المفتاح")
    show.toggled.connect(lambda on: ed.setEchoMode(
        QtWidgets.QLineEdit.Normal if on else QtWidgets.QLineEdit.Password))
    lay.addWidget(show)
    bb = QtWidgets.QDialogButtonBox()
    ok = bb.addButton("حفظ وتحقّق", QtWidgets.QDialogButtonBox.AcceptRole)
    bb.addButton("إلغاء", QtWidgets.QDialogButtonBox.RejectRole)

    def _ready(*_):
        good = len(ed.text().strip()) >= 20
        if url is not None:
            good = good and "." in url.text().strip()
        ok.setEnabled(good)
    ok.setEnabled(False)
    ed.textChanged.connect(_ready)
    if url is not None:
        url.textChanged.connect(_ready)
    bb.accepted.connect(dlg.accept)
    bb.rejected.connect(dlg.reject)
    lay.addWidget(bb)
    if dlg.exec_() != QtWidgets.QDialog.Accepted:
        return None
    return {"url": url.text().strip() if url is not None else "",
            "key": ed.text().strip()}
