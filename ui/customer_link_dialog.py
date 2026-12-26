# -*- coding: utf-8 -*-
"""«💬 إرسال البرنامج لعميل جديد» — ملفٌّ صغير يُلصق في واتساب (5.12.105)،
أو رابطٌ بدله (5.12.103).

ملف التثبيت الكامل نحو 150 ميجا فلا يناسب الإرسال؛ هنا رابطٌ قصير ثابت
ورسالةٌ جاهزة فيها ما يفعله العميل. تُفتح في واتساب بضغطة، أو تُنسخ.
"""
from urllib.parse import quote

from PyQt5 import QtCore, QtGui, QtWidgets

from ui import kit


class CustomerFileDialog(QtWidgets.QDialog):
    """الملف جاهزٌ ومنسوخ: يُلصق في محادثة العميل. `wants_link` إن اختار الرابط."""

    def __init__(self, parent, path, message, size=0):
        super().__init__(parent)
        self.path, self.message, self.wants_link = str(path), message, False
        self.setWindowTitle("إرسال البرنامج لعميل جديد")
        self.setLayoutDirection(QtCore.Qt.RightToLeft)
        lay = QtWidgets.QVBoxLayout(self)
        name = QtCore.QFileInfo(self.path).fileName()
        mb = f" ({size / 1048576:.0f} ميجا)" if size >= 1048576 else ""
        top = QtWidgets.QLabel(
            f"الملف جاهز على سطح المكتب: «{name}»{mb} — ومنسوخٌ الآن.\n"
            "افتح محادثة العميل في واتساب واضغط Ctrl+V ثم أرسل. ويصلح لكل "
            "العملاء، ويثبّت آخر إصدار دائماً.\nثم أرسل له هذه الخطوات:")
        top.setWordWrap(True)
        lay.addWidget(top)
        self.text = QtWidgets.QPlainTextEdit(message)
        self.text.setReadOnly(True)
        self.text.setMinimumHeight(230)
        lay.addWidget(self.text)
        row = QtWidgets.QHBoxLayout()
        self.btn_file = kit.PushButton("📎 نسخ الملف")
        self.btn_msg = kit.PushButton("📋 نسخ الخطوات")
        self.btn_dir = kit.PushButton("📂 مكان الملف")
        self.btn_link = kit.PushButton("🔗 رابط بدل الملف")
        self.btn_close = kit.PushButton("إغلاق")
        for b, fn in ((self.btn_file, self.copy_file),
                      (self.btn_msg, self.copy_message),
                      (self.btn_dir, self.open_dir),
                      (self.btn_link, self.pick_link),
                      (self.btn_close, self.accept)):
            b.clicked.connect(lambda _=False, f=fn: f())
            row.addWidget(b)
        lay.addLayout(row)
        lay.setStretch(1, 1)
        w = max(620, lay.minimumSize().width())
        self.resize(w, max(lay.sizeHint().height(),
                           lay.totalHeightForWidth(w)) + 12)
        self.copy_file()

    def copy_file(self):
        """الملف نفسه في الحافظة (كنسخه من المجلد) — يُلصق في واتساب."""
        mime = QtCore.QMimeData()
        mime.setUrls([QtCore.QUrl.fromLocalFile(self.path)])
        QtWidgets.QApplication.clipboard().setMimeData(mime)
        self.btn_file.setText("✓ الملف منسوخ")
        self.btn_msg.setText("📋 نسخ الخطوات")

    def copy_message(self):
        QtWidgets.QApplication.clipboard().setText(self.message)
        self.btn_msg.setText("✓ نُسخت الخطوات")
        self.btn_file.setText("📎 نسخ الملف")

    def open_dir(self):
        QtGui.QDesktopServices.openUrl(QtCore.QUrl.fromLocalFile(
            QtCore.QFileInfo(self.path).absolutePath()))

    def pick_link(self):
        self.wants_link = True
        self.accept()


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
