# -*- coding: utf-8 -*-
"""إضافة صورة: من الملفات · أو تصويرها بالجوال برمز QR (5.12.68).

النقر على خانة الصورة (شاشة المبيعات والمرتجعات وغيرها) يسأل أولاً:

  📁 من ملفات الجهاز          ← نافذة اختيار الملف المعتادة
  📱 تصوير بالجوال (QR)       ← رمزٌ يُمسح بالجوال فتُفتح كاميرته، يصوّر
                                 ويضغط «موافق» فتظهر الصورة في الخانة

والخادم وأمانه في `services.phone_capture`.

**بلا إنترنت (5.12.97)**: يكفي أن يكون الجوال والكمبيوتر على شبكةٍ واحدة —
واي فاي المحل، أو نقطة اتصال الجوال ولو كانت بلا بيانات. وإن لم تكن شبكةٌ
أصلاً فزرّ «📶» يجعل هذا الجهاز يبثّ شبكته: رمزٌ أول يصل به الجوال إليها،
ثم رمز الصورة.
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
    NET_EVERY = 5                    # كم نبضةً بين قراءتين لشبكات الجهاز

    def __init__(self, parent=None, title="تصوير بالجوال"):
        super().__init__(parent)
        self.path = ""
        self.tok = None
        self._urls = []
        self._ui = 0
        self._beat = 0
        self._cast = ""              # "" · wait · join · page: بثّ الجهاز
        self._joined = 0
        self._fw = None              # هل يسمح جدار الحماية؟ (None لم يُعرف)
        self.setWindowTitle(title)
        self.setLayoutDirection(QtCore.Qt.RightToLeft)
        self.setMinimumWidth(460)
        lay = QtWidgets.QVBoxLayout(self)
        lay.setSpacing(8)
        steps = QtWidgets.QLabel(
            "١) امسح الرمز بكاميرا الجوال\n"
            "٢) اضغط «افتح الكاميرا» وصوّر ما أمامك\n"
            "٣) راجع الصورة واضغط «✔ موافق» — فتظهر في الخانة هنا\n"
            "لا يلزم إنترنت: يكفي أن يكون الجوال والكمبيوتر على شبكةٍ واحدة")
        steps.setObjectName("cardSub")
        lay.addWidget(steps)
        self.qr = QtWidgets.QLabel()
        self.qr.setAlignment(QtCore.Qt.AlignCenter)
        self.qr.setFixedSize(264, 264)
        self.qr.setWordWrap(True)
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
        self.btn_cast = kit.PushButton("")
        self.btn_cast.clicked.connect(self._cast_click)
        lay.addWidget(self.btn_cast)
        self.btn_fw = kit.PushButton(
            "🛡 الصفحة لا تفتح على الجوال؟ اسمح لها في جدار حماية ويندوز")
        self.btn_fw.setObjectName("ghost")
        self.btn_fw.clicked.connect(self._allow_firewall)
        self.btn_fw.hide()
        lay.addWidget(self.btn_fw)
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
        if self._urls:                   # شبكةٌ موجودة: البثّ خيارٌ ثانٍ
            self.btn_cast.setObjectName("ghost")
        self._ask_firewall()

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
        from services import photo_server
        if not self._urls and not photo_server.current():
            self.state.setText("تعذّر تشغيل خادم الصور على هذا الجهاز —"
                               " أضف الصورة من الملفات")
            self.btn_other.hide()
            self.btn_cast.hide()
            return
        self._ui = 0
        self._t0 = time.time()
        self._show()
        self.timer.start()

    def _draw(self, text):
        from services import photo_qr
        pix = QtGui.QPixmap()
        raw = photo_qr.qr_png_bytes(text, box_size=8, border=2)
        if raw:
            pix.loadFromData(raw)
            self.qr.setPixmap(pix.scaled(250, 250, QtCore.Qt.KeepAspectRatio,
                                         QtCore.Qt.FastTransformation))
        else:
            self.qr.setText("تعذّر رسم الرمز — افتح الرابط أدناه في الجوال")

    def _show(self):
        self._cast_button()
        if self._cast == "join":
            return self._show_join()
        if not self._urls:
            return self._show_no_net()
        self._ui = min(self._ui, len(self._urls) - 1)
        label, url = self._urls[self._ui]
        self._draw(url)
        self.net.setText(label)
        self.url_lbl.setText(url)
        self.btn_other.setVisible(len(self._urls) > 1)
        if len(self._urls) > 1:
            nxt = self._urls[(self._ui + 1) % len(self._urls)][0]
            self.btn_other.setText(f"⇄ لم تفتح الصفحة؟ استعمل: {nxt}")
        self._tick()

    # ── بلا شبكة: هذا الجهاز يبثّ شبكته (5.12.97) ──
    def _show_no_net(self):
        self.qr.setPixmap(QtGui.QPixmap())
        self.qr.setText("هذا الجهاز غير متصل بأي شبكة")
        self.net.setText("اختر واحدة — وكلتاهما بلا إنترنت:")
        self.url_lbl.setText("")
        self.btn_other.hide()
        self.state.setText(
            "شغّل نقطة اتصال الجوال واربط هذا الجهاز بها فيظهر الرمز هنا"
            " وحده" + (" — أو اضغط «📶» ليبثّ هذا الجهاز شبكةً للجوال"
                       if not self.btn_cast.isHidden() else ""))

    def _show_join(self):
        from services import hotspot
        c = hotspot.credentials()
        self._draw(hotspot.wifi_qr(c))
        self.net.setText("① امسح ليتصل الجوال بشبكة هذا الجهاز")
        self.url_lbl.setText(f"{c['ssid']}  ·  {c['password']}")
        self.btn_other.hide()
        self.state.setText("إن قال الجوال «لا يوجد إنترنت» فاختر «ابقَ متصلاً»"
                           " — ثم يظهر رمز الصورة هنا")

    def _cast_button(self):
        from services import hotspot
        b = self.btn_cast
        b.setEnabled(self._cast != "wait")
        if self._cast == "wait":
            b.setText("📶 جارٍ تشغيل الشبكة…")
        elif self._cast == "join":
            b.setText("② اتصل الجوال؟ اعرض رمز الصورة")
        elif hotspot.running():
            b.setText("📶 رمز الاتصال بشبكة هذا الجهاز")
        else:
            b.setText("📶 لا شبكة تجمعهما؟ اجعل هذا الجهاز يبثّ شبكةً للجوال"
                      " (بلا إنترنت)")
        b.setVisible(hotspot.supported())

    def _cast_click(self):
        from services import hotspot
        if self._cast == "join":
            return self._to_page()
        if hotspot.running():
            self._cast = "join"
            return self._show()
        self._cast = "wait"
        self._cast_button()
        hotspot.start()

    def _to_page(self):
        """اتصل الجوال: رمز الصورة بعنوان الشبكة التي يبثّها الجهاز."""
        from services import phone_capture
        self._cast = "page"
        self._urls = phone_capture.urls(self.tok)
        self._ui = 0
        self._show()

    def _cast_poll(self):
        from services import hotspot
        s = hotspot.status()
        if self._cast == "wait":
            if s["state"] == "on":
                self._cast, self._joined = "join", s["clients"]
                self._show()
            elif s["state"] in ("failed", "off"):
                self._cast = ""
                self._show()
                self.state.setText(
                    "هذا الجهاز لا يستطيع بثّ شبكة (لا واي فاي فيه أو"
                    " مُطفأ) — شغّل نقطة اتصال الجوال، ولو بلا إنترنت،"
                    " واربط هذا الجهاز بها")
                self._hold = time.time() + 12
        elif self._cast == "join" and s["clients"] > self._joined:
            self._to_page()
        if self._cast:
            hotspot.keep()

    def _nets_changed(self):
        """اتصل الجهاز بشبكةٍ أخرى والنافذة مفتوحة: الرمز يتبعها وحده."""
        from services import phone_capture
        new = phone_capture.urls(self.tok)
        if [u for _l, u in new] == [u for _l, u in self._urls]:
            return
        now = self._urls[self._ui][1] if self._urls else ""
        self._urls = new
        self._ui = next((i for i, (_l, u) in enumerate(new) if u == now), 0)
        if self._cast != "join":
            self._show()

    # ── جدار الحماية ──
    def _ask_firewall(self):
        import sys
        import threading
        if not sys.platform.startswith("win"):
            return

        def ask():
            from services import models_web, photo_server
            addr = photo_server.current()
            self._fw = models_web.firewall_ok(addr[1]) if addr else None
        threading.Thread(target=ask, daemon=True).start()

    def _allow_firewall(self):
        from services import models_web
        if models_web.firewall_allow():
            self._fw = None
            self.btn_fw.hide()

    def _switch(self):
        if len(self._urls) > 1:
            self._ui = (self._ui + 1) % len(self._urls)
            self._show()

    def _tick(self):
        from services import phone_capture
        if not self._urls or self._cast == "join" or \
                time.time() < self.__dict__.get("_hold", 0):
            return                   # نصٌّ أهم من العدّاد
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
        self._cast_poll()
        self._beat += 1
        if self._beat % self.NET_EVERY == 0:
            self._nets_changed()
        if self._fw is False and self.btn_fw.isHidden():
            self.btn_fw.show()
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
