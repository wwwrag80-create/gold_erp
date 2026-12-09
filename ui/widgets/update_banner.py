# -*- coding: utf-8 -*-
"""شريط «يتوفّر تحديث جديد» أعلى البرنامج (5.12.33).

يفحص البرنامج كل ساعة بيان التحديث المنشور (رقم الإصدار وحده — لا يرسل شيئاً
من بيانات المصنع). فإن وُجد إصدارٌ أحدث ظهر هذا الشريط بألوانٍ فاتحة واضحة:
«يتوفّر تحديث جديد X — ⬆ تحديث الآن · لاحقاً»، ومعه إشعار ويندوز بجوار الساعة
وزرّ التحديث في الشريط العلوي يتلوّن. ويبقى يذكّر حتى يُحدَّث:
«لاحقاً» يخفيه `SNOOZE_HOURS` ساعات ثم يعود، ويعود مع كل تشغيلٍ للبرنامج.
التثبيت نفسه بضغطة المستخدم وحدها (لا يثبّت وحده — أماناً).
"""
import time

from PyQt5 import QtCore, QtWidgets

SNOOZE_HOURS = 4
CHECK_EVERY_MIN = 60          # فحصٌ كل ساعة
FIRST_CHECK_S = 20            # وأول فحصٍ بعد تشغيل البرنامج
TRAY_EVERY_H = 6              # إشعار ويندوز مرةً كل 6 ساعات على الأكثر


class UpdateBanner(QtWidgets.QFrame):
    """الشريط نفسه — `on_update()` يُنادى بزرّ «تحديث الآن»."""

    def __init__(self, on_update, parent=None):
        super().__init__(parent)
        self.setObjectName("updateBanner")
        self.setStyleSheet(
            "#updateBanner{background:#FFF6DC;border-bottom:1px solid #E2CF95;}"
            "#updateBanner QLabel{color:#2B2418;font-size:14px;}"
            "#updateBanner QPushButton#ubNow{background:#C9A24A;color:#2B2418;"
            "border:0;border-radius:8px;padding:6px 18px;font-weight:bold;}"
            "#updateBanner QPushButton#ubLater{background:#FFFFFF;"
            "color:#6B5B3A;border:1px solid #D8CDB4;border-radius:8px;"
            "padding:6px 14px;}")
        lay = QtWidgets.QHBoxLayout(self)
        lay.setContentsMargins(16, 7, 16, 7)
        lay.setSpacing(10)
        self.text = QtWidgets.QLabel("")
        self.text.setWordWrap(True)
        self.btn_now = QtWidgets.QPushButton("⬆ تحديث الآن")
        self.btn_now.setObjectName("ubNow")
        self.btn_now.setCursor(QtCore.Qt.PointingHandCursor)
        self.btn_later = QtWidgets.QPushButton("لاحقاً")
        self.btn_later.setObjectName("ubLater")
        self.btn_later.setCursor(QtCore.Qt.PointingHandCursor)
        lay.addWidget(self.text, 1)
        lay.addWidget(self.btn_now)
        lay.addWidget(self.btn_later)
        self.btn_now.clicked.connect(lambda: on_update())
        self.btn_later.clicked.connect(lambda *_: self.snooze())   # لا يُمرَّر «checked»
        self.version = ""
        self._snoozed = {}            # الإصدار ← حتى متى يُخفى
        self.hide()

    def snoozed(self, version, now=None):
        now = time.time() if now is None else now
        return now < self._snoozed.get(version, 0)

    def snooze(self, now=None):
        now = time.time() if now is None else now
        if self.version:
            self._snoozed[self.version] = now + SNOOZE_HOURS * 3600
        self.hide()

    def show_for(self, version, date="", now=None):
        """يظهر لإصدارٍ أحدث — إلا إن أُخِّر («لاحقاً») ولم تمضِ مدّته.
        يعيد True إن ظهر."""
        self.version = str(version or "")
        if not self.version or self.snoozed(self.version, now):
            self.hide()
            return False
        when = f" · نُشر {date}" if date else ""
        self.text.setText(
            f"🔔 <b>يتوفّر تحديث جديد للبرنامج — الإصدار {self.version}</b>"
            f"{when}<br><span style='color:#6B5B3A'>يُحمَّل ويُفحص ويُثبَّت "
            "بضغطة، وتُؤخذ نسخة احتياطية أولاً — والبيانات لا تُمسّ.</span>")
        self.show()
        return True
