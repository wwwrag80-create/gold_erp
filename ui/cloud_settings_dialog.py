# -*- coding: utf-8 -*-
"""«🔗 إعدادات السحابة» — رابط المشروع ومفتاحه العام (5.12.101).

5.12.126: صارت تُفتح من شاشة الدخول أيضاً: كانت داخل البرنامج وحده، فجهازٌ
جديد لا يعرف الرابط لا يُدخَل إليه، ولا يُصلَح لأن إصلاحه خلف الدخول.

يُرفض المفتاح السري، ويُجرَّب الاثنان على الخادم قبل الحفظ، ويُحفظان في
مجلد المستخدم (كختم ملف التثبيت) — لا في .env.
"""
from PyQt5 import QtCore, QtWidgets

from ui import kit
from ui.widgets import common


def edit(parent=None, ask=None, err=None, info=None):
    """يعيد True إن حُفظا."""
    ask, err, info = (ask or common.ask, err or common.err,
                      info or common.info)
    import app_config
    from services import cloud_auth
    dlg = QtWidgets.QDialog(parent)
    dlg.setWindowTitle("🔗 إعدادات السحابة")
    dlg.setLayoutDirection(QtCore.Qt.RightToLeft)
    e_url = kit.LineEdit()
    e_url.setPlaceholderText("https://xxxx.supabase.co")
    e_url.setText(app_config.supabase_url())
    e_key = kit.LineEdit()
    e_key.setPlaceholderText("sb_publishable_… أو anon")
    e_key.setText(app_config.supabase_key())
    for e in (e_url, e_key):
        e.setLayoutDirection(QtCore.Qt.LeftToRight)
        e.setMinimumWidth(420)
    note = QtWidgets.QLabel(
        "انسخهما من صفحة مشروعك في Supabase ← Project Settings ← API:\n"
        "• رابط المشروع = Project URL\n"
        "• المفتاح العام = publishable أو anon\n"
        "ولا تضع المفتاح السري (secret) هنا.")
    note.setObjectName("cardSub")
    note.setWordWrap(True)
    f = QtWidgets.QFormLayout()
    f.addRow("رابط المشروع:", e_url)
    f.addRow("المفتاح العام:", e_key)
    box = QtWidgets.QDialogButtonBox(
        QtWidgets.QDialogButtonBox.Save
        | QtWidgets.QDialogButtonBox.Cancel)
    box.button(QtWidgets.QDialogButtonBox.Save).setText("تجربة وحفظ")
    box.button(QtWidgets.QDialogButtonBox.Cancel).setText("إلغاء")
    box.accepted.connect(dlg.accept)
    box.rejected.connect(dlg.reject)
    lay = QtWidgets.QVBoxLayout(dlg)
    lay.addWidget(note)
    lay.addLayout(f)
    lay.addWidget(box)
    while True:
        if dlg.exec_() != QtWidgets.QDialog.Accepted:
            return False
        url, key = e_url.text().strip(), e_key.text().strip()
        QtWidgets.QApplication.setOverrideCursor(QtCore.Qt.WaitCursor)
        try:
            r = cloud_auth.probe(url, key)
        finally:
            QtWidgets.QApplication.restoreOverrideCursor()
        if r["ok"]:
            break
        if not r["reachable"] and url.startswith("https://") and key \
                and "السري" not in r["message"]:
            if ask(parent, r["message"] + "\n\nأتحفظهما دون تجربة؟",
                   "تعذّر التحقق الآن"):
                break
            continue
        err(parent, r["message"] or "تعذّر التحقق")
    try:
        path = app_config.save_public_cloud(url, key)
    except Exception as e:                   # noqa: BLE001
        err(parent, e)
        return False
    msg = f"حُفظت إعدادات السحابة ✓\n\n{path}"
    if r.get("message"):
        msg += "\n\n" + r["message"]
    elif r.get("version"):
        msg += f"\n\nإصدار دوال الخادم: {r['version']}"
    info(parent, msg, "إعدادات السحابة")
    return True
