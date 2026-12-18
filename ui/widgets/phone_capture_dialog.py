# -*- coding: utf-8 -*-
"""إضافة صورة: من الملفات · أو تصويرها بالجوال برمز QR (5.12.68).

النقر على خانة الصورة (شاشة المبيعات والمرتجعات وغيرها) يسأل أولاً:

  📁 من ملفات الجهاز          ← نافذة اختيار الملف المعتادة
  📱 تصوير بالجوال (QR)       ← رمزٌ يُمسح بالجوال فتُفتح كاميرته، يصوّر
                                 ويضغط «موافق» فتظهر الصورة في الخانة

والخادم وأمانه في `services.phone_capture`.
"""
import time

from PyQt5 import QtCore, QtGui, QtWidgets

from ui import kit

IMAGE_FILTER = "صور (*.png *.jpg *.jpeg *.webp *.bmp)"


class ImageSourceDialog(QtWidgets.QDialog):
    """خياران كبيران: من الملفات · تصوير بالجوال."""

    def __init__(self, parent=None, title="إضافة صورة"):
        super().__init__(parent)
        self.choice = None
        self.setWindowTitle(title)
        self.setLayoutDirection(QtCore.Qt.RightToLeft)
        self.setMinimumWidth(420)
        lay = QtWidgets.QVBoxLayout(self)
        lay.setSpacing(10)
        head = QtWidgets.QLabel("من أين الصورة؟")
        head.setObjectName("chipTitle")
        lay.addWidget(head)
        for key, text, sub in (
                ("file", "📁  من ملفات الجهاز",
                 "اختر صورةً محفوظة على هذا الجهاز"),
                ("phone", "📱  تصوير بالجوال (QR)",
                 "امسح الرمز بجوالك فتُفتح كاميرته — صوّر واضغط «موافق»"
                 " فتظهر الصورة هنا")):
            b = kit.PushButton(text)
            b.setObjectName("primary" if key == "phone" else "")
            b.setMinimumHeight(46)
            b.clicked.connect(lambda _=False, k=key: self._pick(k))
            hint = QtWidgets.QLabel(sub)
            hint.setObjectName("cardSub")
            hint.setWordWrap(True)
            lay.addWidget(b)
            lay.addWidget(hint)
        cancel = kit.PushButton("إلغاء")
        cancel.setObjectName("ghost")
        cancel.clicked.connect(self.reject)
        row = QtWidgets.QHBoxLayout()
        row.addStretch(1)
        row.addWidget(cancel)
        lay.addLayout(row)

    def _pick(self, key):
        self.choice = key
        self.accept()


class PhoneCaptureDialog(QtWidgets.QDialog):
    """رمز QR يُمسح بالجوال — وتُستقبل الصورة فور «موافق» على الجوال."""

    POLL_MS = 400

    def __init__(self, parent=None, title="تصوير بالجوال"):
        super().__init__(parent)
        self.path = ""
        self.tok = None
        self._urls = []
        self._ui = 0
        self.setWindowTitle(title)
        self.setLayoutDirection(QtCore.Qt.RightToLeft)
        self.setMinimumWidth(460)
        lay = QtWidgets.QVBoxLayout(self)
        lay.setSpacing(8)
        steps = QtWidgets.QLabel(
            "١) امسح الرمز بكاميرا الجوال\n"
            "٢) اضغط «افتح الكاميرا» وصوّر ما أمامك\n"
            "٣) راجع الصورة واضغط «✔ موافق» — فتظهر في الخانة هنا")
        steps.setObjectName("cardSub")
        lay.addWidget(steps)
        self.qr = QtWidgets.QLabel()
        self.qr.setAlignment(QtCore.Qt.AlignCenter)
        self.qr.setMinimumSize(260, 260)
        self.qr.setStyleSheet("background:#ffffff; border-radius:10px;")
        lay.addWidget(self.qr, 0, QtCore.Qt.AlignHCenter)
        self.net = QtWidgets.QLabel()
        self.net.setAlignment(QtCore.Qt.AlignCenter)
        self.net.setObjectName("chipTitle")
        lay.addWidget(self.net)
        self.url_lbl = QtWidgets.QLabel()
        self.url_lbl.setAlignment(QtCore.Qt.AlignCenter)
        self.url_lbl.setTextInteractionFlags(
            QtCore.Qt.TextSelectableByMouse)
        self.url_lbl.setLayoutDirection(QtCore.Qt.LeftToRight)
        self.url_lbl.setObjectName("cardSub")
        self.url_lbl.setWordWrap(True)
        lay.addWidget(self.url_lbl)
        self.btn_other = kit.PushButton("")
        self.btn_other.setObjectName("ghost")
        self.btn_other.clicked.connect(self._switch)
        lay.addWidget(self.btn_other)
        self.state = QtWidgets.QLabel()
        self.state.setAlignment(QtCore.Qt.AlignCenter)
        self.state.setWordWrap(True)
        lay.addWidget(self.state)
        row = QtWidgets.QHBoxLayout()
        self.btn_new = kit.PushButton("↻ رمزٌ جديد")
        self.btn_new.clicked.connect(self._start)
        self.btn_new.hide()
        cancel = kit.PushButton("إلغاء")
        cancel.setObjectName("ghost")
        cancel.clicked.connect(self.reject)
        row.addWidget(self.btn_new)
        row.addStretch(1)
        row.addWidget(cancel)
        lay.addLayout(row)
        self.timer = QtCore.QTimer(self)
        self.timer.setInterval(self.POLL_MS)
        self.timer.timeout.connect(self._poll)
        self._start()

    # ── الرمز ──
    def _start(self):
        from services import phone_capture
        if self.tok:
            phone_capture.cancel(self.tok)
        self.btn_new.hide()
        try:
            self.tok = phone_capture.new_session()
            self._urls = phone_capture.urls(self.tok)
        except Exception as e:                      # noqa: BLE001
            self.tok, self._urls = None, []
            self.state.setText(f"تعذّر تشغيل خادم الصور: {e}")
            return
        if not self._urls:
            self.state.setText("تعذّر تشغيل خادم الصور على هذا الجهاز —"
                               " أضف الصورة من الملفات")
            return
        self._ui = 0
        self._t0 = time.time()
        self._show()
        self.timer.start()

    def _show(self):
        from services import photo_qr
        label, url = self._urls[self._ui]
        pix = QtGui.QPixmap()
        raw = photo_qr.qr_png_bytes(url, box_size=8, border=2)
        if raw:
            pix.loadFromData(raw)
            self.qr.setPixmap(pix.scaled(250, 250, QtCore.Qt.KeepAspectRatio,
                                         QtCore.Qt.FastTransformation))
        else:
            self.qr.setText("تعذّر رسم الرمز — افتح الرابط أدناه في الجوال")
        self.net.setText(label)
        self.url_lbl.setText(url)
        others = [x for i, x in enumerate(self._urls) if i != self._ui]
        self.btn_other.setVisible(bool(others))
        if others:
            self.btn_other.setText(f"⇄ لم تفتح الصفحة؟ استعمل: {others[0][0]}")
        self._tick()

    def _switch(self):
        if len(self._urls) > 1:
            self._ui = (self._ui + 1) % len(self._urls)
            self._show()

    def _tick(self):
        from services import phone_capture
        left = max(0, int(phone_capture.TTL - (time.time() - self._t0)))
        self.state.setText(f"⏳ بانتظار الصورة من الجوال…   (صالح "
                           f"{left // 60}:{left % 60:02d})")

    def _poll(self):
        from services import phone_capture
        if not self.tok:
            return
        st, path = phone_capture.status(self.tok)
        if st == "done" and path:
            self.timer.stop()
            self.path = path
            self.state.setText("✔ وصلت الصورة")
            self.accept()
            return
        if st in ("expired", "cancelled"):
            self.timer.stop()
            self.state.setText("⌛ انتهت صلاحية الرمز — اضغط «رمزٌ جديد»")
            self.btn_new.show()
            return
        self._tick()

    def reject(self):
        self.timer.stop()
        if self.tok and not self.path:
            from services import phone_capture
            phone_capture.cancel(self.tok)
        super().reject()


def choose_image(parent=None, title="اختر صورة"):
    """مسار صورةٍ من الملفات أو مصوَّرةٍ بالجوال — أو "" إن تراجع."""
    src = ImageSourceDialog(parent, title)
    if src.exec_() != QtWidgets.QDialog.Accepted or not src.choice:
        return ""
    if src.choice == "file":
        path, _ = QtWidgets.QFileDialog.getOpenFileName(parent, title, "",
                                                        IMAGE_FILTER)
        return path or ""
    dlg = PhoneCaptureDialog(parent, title)
    if dlg.exec_() != QtWidgets.QDialog.Accepted:
        return ""
    return dlg.path or ""
