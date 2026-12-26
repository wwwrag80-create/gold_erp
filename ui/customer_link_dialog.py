# -*- coding: utf-8 -*-
"""«🔗 رابط البرنامج لعميل جديد» (5.12.103) — للإرسال بواتساب.

ملف التثبيت الكامل نحو 150 ميجا فلا يناسب الإرسال؛ هنا رابطٌ قصير ثابت
ورسالةٌ جاهزة فيها ما يفعله العميل. تُفتح في واتساب بضغطة، أو تُنسخ.
"""
from urllib.parse import quote

from PyQt5 import QtCore, QtGui, QtWidgets

from ui import kit


class CustomerLinkDialog(QtWidgets.QDialog):
    def __init__(self, parent, link, message):
        super().__init__(parent)
        self.link, self.message = link, message
        self.setWindowTitle("رابط البرنامج لعميل جديد")
        self.setLayoutDirection(QtCore.Qt.RightToLeft)
        self.setMinimumWidth(520)
        lay = QtWidgets.QVBoxLayout(self)
        top = QtWidgets.QLabel(
            "أرسل هذه الرسالة للعميل — يفتح الرابط من جهازه فيُثبَّت البرنامج، "
            "ثم يدخل بالحساب الذي أنشأته له.\nالرابط ثابت لكل العملاء، ويثبّت "
            "آخر إصدار دائماً.")
        top.setWordWrap(True)
        lay.addWidget(top)
        self.text = QtWidgets.QPlainTextEdit(message)
        self.text.setReadOnly(True)
        self.text.setMinimumHeight(260)
        lay.addWidget(self.text)
        row = QtWidgets.QHBoxLayout()
        self.btn_wa = kit.PushButton("💬 إرسال بواتساب")
        self.btn_msg = kit.PushButton("📋 نسخ الرسالة")
        self.btn_link = kit.PushButton("🔗 نسخ الرابط وحده")
        self.btn_close = kit.PushButton("إغلاق")
        for b, fn in ((self.btn_wa, self.whatsapp),
                      (self.btn_msg, lambda: self._copy(self.message,
                                                        self.btn_msg)),
                      (self.btn_link, lambda: self._copy(self.link,
                                                         self.btn_link)),
                      (self.btn_close, self.accept)):
            b.clicked.connect(lambda _=False, f=fn: f())
            row.addWidget(b)
        lay.addLayout(row)
        # النص الأول يلتفّ على سطرين فأكثر: ارتفاعٌ يكفيه والرسالةَ والأزرار
        # معاً (كان المقاس التلقائي أقصر فتركب الأزرار على الرسالة)
        lay.setStretch(1, 1)
        w = 580
        self.resize(w, max(lay.sizeHint().height(),
                           lay.totalHeightForWidth(w)) + 12)

    def _copy(self, text, btn):
        QtWidgets.QApplication.clipboard().setText(text)
        if not btn.text().startswith("✓"):
            btn.setText("✓ نُسخ")

    def wa_url(self):
        """واتساب بالرسالة جاهزةً — يختار المدير جهة الاتصال بنفسه."""
        return "https://wa.me/?text=" + quote(self.message, safe="")

    def whatsapp(self):
        QtGui.QDesktopServices.openUrl(QtCore.QUrl.fromEncoded(
            self.wa_url().encode("ascii")))
