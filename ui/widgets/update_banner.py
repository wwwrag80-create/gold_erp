# -*- coding: utf-8 -*-
"""«⬆ تحديث جديد» — بندٌ صغير في الشريط السفلي (5.12.99).

كان شريطاً عريضاً بسطرين أعلى البرنامج (5.12.33) يدفع الشاشة كلها إلى أسفل
حين يظهر، وزرّ التحديث في الشريط العلوي يطول نصّه («تحديث متاح X») فيزاحم
اسم البرنامج على الشاشات الصغيرة. طلب صاحب البرنامج: «شريط التحديث لا يسبّب
تداخلاً في الشاشة». الآن:

* بندٌ ذهبيّ في الشريط السفلي «⬆ تحديث جديد X» — الشريط يقيس عرضه، فلا يدفع
  شيئاً ولا يُقصّ؛ والنقر عليه يحمّل ويثبّت.
* وزرّ «⬆ تحديث» في الشريط العلوي يتلوّن ذهبياً **بنصّه نفسه** (لا يطول).
* لا إشعار ويندوز ولا نافذة تقفز.

يفحص البرنامج كل ساعة بيان التحديث المنشور (رقم الإصدار وحده — لا يرسل شيئاً
من بيانات المصنع). التثبيت بضغطة المستخدم وحدها.
"""
from PyQt5 import QtCore, QtWidgets

from ui.widgets.status_strip import set_forms

CHECK_EVERY_MIN = 60          # فحصٌ كل ساعة
FIRST_CHECK_S = 20            # وأول فحصٍ بعد تشغيل البرنامج
CSS = "color:#8B6914;font-weight:bold;"


class UpdateBanner(QtWidgets.QPushButton):
    """البند نفسه — `on_update()` يُنادى بالنقر عليه."""

    def __init__(self, on_update, parent=None):
        super().__init__(parent)
        self.setObjectName("statusLink")
        self.setFlat(True)
        self.setCursor(QtCore.Qt.PointingHandCursor)
        self.setStyleSheet(CSS)
        self.clicked.connect(lambda *_: on_update())
        self.version = ""
        self._forms = []
        self.hide()

    @property
    def shown(self):
        """هل في البند إصدارٌ يُعرض؟ (يظهر حين يظهر الشريط السفلي)"""
        return bool(self.version)

    def show_for(self, version, date=""):
        """يُعرض لإصدارٍ أحدث. يعيد True إن تغيّر."""
        version = str(version or "")
        if not version:
            self.clear()
            return False
        if version == self.version:
            return False
        self.version = version
        when = f" · نُشر {date}" if date else ""
        self.setToolTip(f"الإصدار {version} جاهز{when} — انقر للتحديث.\n"
                        "تُؤخذ نسخة احتياطية أولاً، والبيانات لا تُمسّ.")
        set_forms(self, [f"⬆ تحديث جديد {version}", "⬆ تحديث جديد", "⬆"])
        return True

    def clear(self):
        self.version = ""
        self.setToolTip("")
        set_forms(self, None)
