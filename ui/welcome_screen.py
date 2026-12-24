# -*- coding: utf-8 -*-
"""شاشة الترحيب — مساحة فارغة يتوسّطها شعار المصنع (من «هوية المصنع»).

تظهر عند فتح النظام وعند إغلاق أي شاشة، فتبقى الواجهة نظيفة والتنقّل
عبر الشريط الجانبي الثابت على اليمين.

**وهجٌ ساكن لا حركةٌ دائمة**: خلفُ الشعار تدرّجٌ ذهبيٌّ خافت يُرسم
مرةً ولا يتحرّك. هذه شاشةُ عملٍ تبقى مفتوحةً ساعات، وأي حركةٍ
مستمرة فيها تسرق النظر من الجداول وتُبقي وحدة المعالجة مشغولة بلا
عائد. الحركةُ كلُّها في البوابة، والراحةُ هنا.
"""
from pathlib import Path

from PyQt5 import QtCore, QtGui, QtWidgets

import config


class _Glow(QtWidgets.QWidget):
    """هالةٌ ذهبية خلف الشعار — تُرسم ولا تتحرّك."""

    def paintEvent(self, _e):
        w, h = self.width(), self.height()
        if w <= 0 or h <= 0:
            return
        p = QtGui.QPainter(self)
        p.setRenderHint(QtGui.QPainter.Antialiasing, True)
        g = QtGui.QRadialGradient(w * 0.5, h * 0.42, max(w, h) * 0.42)
        c0 = QtGui.QColor("#C9A227")
        c0.setAlpha(26)
        c1 = QtGui.QColor("#C9A227")
        c1.setAlpha(0)
        g.setColorAt(0.0, c0)
        g.setColorAt(1.0, c1)
        p.fillRect(self.rect(), QtGui.QBrush(g))
        p.end()


class StartCard(QtWidgets.QFrame):
    """قائمة الانطلاق لشركةٍ جديدة (5.12): خطواتٌ قليلة بترتيبها، كلٌّ بعلامة
    ✔ حين تتمّ وزرٍّ يفتح مكانها. تختفي وحدها حين تكتمل (أو بزر «إخفاء»)."""

    step = QtCore.pyqtSignal(str)
    dismissed = QtCore.pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("startCard")
        self.setMaximumWidth(620)
        self._lay = QtWidgets.QVBoxLayout(self)
        self._lay.setContentsMargins(18, 12, 18, 12)
        self._lay.setSpacing(6)
        head = QtWidgets.QHBoxLayout()
        self.title = QtWidgets.QLabel("🚀 خطوات البدء لشركتك")
        self.title.setObjectName("startTitle")
        head.addWidget(self.title, 1)
        self.count = QtWidgets.QLabel()
        self.count.setObjectName("startCount")
        head.addWidget(self.count)
        hide = QtWidgets.QPushButton("إخفاء")
        hide.setObjectName("startHide")
        hide.setCursor(QtCore.Qt.PointingHandCursor)
        hide.setToolTip("إخفاء القائمة نهائياً")
        hide.clicked.connect(self.dismissed.emit)
        head.addWidget(hide)
        self._lay.addLayout(head)
        self._rows = QtWidgets.QVBoxLayout()
        self._rows.setSpacing(4)
        self._lay.addLayout(self._rows)

    def set_steps(self, steps):
        while self._rows.count():
            it = self._rows.takeAt(0)
            w = it.widget()
            if w is not None:
                w.deleteLater()
        done = sum(1 for s in steps if s["done"])
        self.count.setText(f"{done} / {len(steps)}")
        nxt = next((s["key"] for s in steps if not s["done"]), None)
        for s in steps:
            row = QtWidgets.QWidget()
            h = QtWidgets.QHBoxLayout(row)
            h.setContentsMargins(0, 0, 0, 0)
            h.setSpacing(8)
            mark = QtWidgets.QLabel("✔" if s["done"] else "○")
            mark.setObjectName("startDone" if s["done"] else "startTodo")
            mark.setFixedWidth(22)
            h.addWidget(mark)
            txt = QtWidgets.QLabel(f"<b>{s['title']}</b> — {s['hint']}")
            txt.setObjectName("startText")
            txt.setWordWrap(True)
            h.addWidget(txt, 1)
            if not s["done"]:
                b = QtWidgets.QPushButton("ابدأ" if s["key"] == nxt
                                          else "افتح")
                b.setObjectName("startGo" if s["key"] == nxt else "startOpen")
                b.setCursor(QtCore.Qt.PointingHandCursor)
                b.clicked.connect(lambda _c=False, k=s["key"]:
                                  self.step.emit(k))
                h.addWidget(b)
            self._rows.addWidget(row)


class WelcomeScreen(QtWidgets.QWidget):
    def __init__(self, user):
        super().__init__()
        self.user = user
        self.setObjectName("welcomeRoot")

        self.glow = _Glow(self)
        self.glow.lower()

        self.box = QtWidgets.QWidget(self)
        lay = QtWidgets.QVBoxLayout(self.box)
        lay.setAlignment(QtCore.Qt.AlignCenter)
        lay.addStretch(1)

        self.logo = QtWidgets.QLabel()
        self.logo.setAlignment(QtCore.Qt.AlignCenter)
        lay.addWidget(self.logo)

        self.name = QtWidgets.QLabel()
        self.name.setObjectName("welcomeName")
        self.name.setAlignment(QtCore.Qt.AlignCenter)
        lay.addWidget(self.name)

        self.sub = QtWidgets.QLabel()
        self.sub.setObjectName("welcomeSub")
        self.sub.setAlignment(QtCore.Qt.AlignCenter)
        lay.addWidget(self.sub)
        self.refresh_identity()

        # 5.12: قائمة الانطلاق — لشركةٍ جديدة لم تكتمل خطواتها (للإدارة وحدها)
        self.on_step = None          # تضبطها النافذة الرئيسية: فتح مكان الخطوة
        self.start = StartCard()
        self.start.hide()
        self.start.step.connect(self._step)
        self.start.dismissed.connect(self._hide_start)
        lay.addSpacing(10)
        lay.addWidget(self.start, 0, QtCore.Qt.AlignHCenter)

        hint = QtWidgets.QLabel(
            "اختر شاشة من القائمة على اليمين للبدء  ·  أو اضغط Ctrl+K "
            "للبحث الموحّد (اسم · رقم تشغيل · رقم فاتورة · اسم شاشة)")
        hint.setObjectName("welcomeHint")
        hint.setAlignment(QtCore.Qt.AlignCenter)
        hint.setWordWrap(True)
        lay.addSpacing(18)
        lay.addWidget(hint)
        lay.addStretch(2)

        # 5.12.97: تُمرَّر على الشاشة القصيرة — كانت تفرض طولها على النافذة
        # فتخرج عن شاشة 768 واللوحي ما دامت «خطوات البدء» ظاهرة
        area = QtWidgets.QScrollArea(self)
        area.setObjectName("welcomeArea")
        area.setWidgetResizable(True)
        area.setFrameShape(QtWidgets.QFrame.NoFrame)
        area.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarAlwaysOff)
        area.setWidget(self.box)
        self._area = area
        outer = QtWidgets.QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(area)

    def refresh_identity(self):
        """الشعار والاسم من «هوية المصنع» — يُعاد بعد اعتمادها."""
        path = getattr(config, "LOGO_GOLD_PATH", None) or \
            getattr(config, "LOGO_PATH", None)
        if not (path and Path(str(path)).exists()):
            # 5.12: مصنعٌ بلا شعار — شعار البرنامج (الخاتم والماسة) لا فراغ
            try:
                from services import branding
                path = branding.product_logo()
            except Exception:
                path = None
        pix = QtGui.QPixmap(str(path)) if path and Path(str(path)).exists() \
            else QtGui.QPixmap()
        if pix.isNull():
            self.logo.clear()
            self.logo.hide()
        else:
            self.logo.setPixmap(pix.scaled(
                300, 220, QtCore.Qt.KeepAspectRatio,
                QtCore.Qt.SmoothTransformation))
            # الشعار كاملٌ دائماً — القصير يُمرَّر ولا يقصّه
            self.logo.setMinimumHeight(self.logo.pixmap().height())
            self.logo.show()
        self.name.setText(config.COMPANY_NAME)
        self.sub.setText("  ·  ".join(
            x for x in (getattr(config, "COMPANY_NAME_EN", ""),
                        getattr(config, "COMPANY_TAGLINE", "")) if x))

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.glow.setGeometry(self.rect())
        # بطاقة الخطوات بعرضها كاملاً (620) ما اتّسعت الشاشة — كانت تضيق
        # إلى نصفه فيُقصّ شرح كل خطوة
        self.start.setMinimumWidth(max(240, min(620, self.width() - 40)))

    def play_entrance(self):
        """ظهورٌ صاعدٌ مرةً واحدة عند أول دخول — ثم يُرفع المؤثّر."""
        try:
            from ui.widgets.gold_stage import animations_on
            if not animations_on():
                return
        except Exception:
            return
        eff = QtWidgets.QGraphicsOpacityEffect(self.box)
        eff.setOpacity(0.0)
        self.box.setGraphicsEffect(eff)
        anim = QtCore.QVariantAnimation(self)
        anim.setStartValue(0.0)
        anim.setEndValue(1.0)
        anim.setDuration(620)
        anim.setEasingCurve(QtCore.QEasingCurve.OutCubic)

        # 5.11.9: ظهورٌ بالشفافية وحدها — بلا تحريك موضعٍ داخل التخطيط
        # (كان يُبقي المربّع في موضعٍ قديم إن تغيّر حجم النافذة أثناءه)
        def _step(v):
            eff.setOpacity(float(v))

        def _end():
            try:
                self.box.setGraphicsEffect(None)
                lay = self.layout()
                if lay is not None:
                    lay.invalidate()
                    lay.activate()
            except Exception:
                pass

        anim.valueChanged.connect(_step)
        anim.finished.connect(_end)
        self._entrance = anim
        QtCore.QTimer.singleShot(160, anim.start)

    def refresh(self):
        self.refresh_start()

    def _can_manage(self):
        """البائع لا يراها — هي لمن يجهّز الشركة (المدير والمحاسب)."""
        return (self.user or {}).get("role") != "sales"

    def refresh_start(self):
        """قائمة الانطلاق: تظهر ما دامت خطوةٌ لم تتمّ ولم يخفها المدير."""
        try:
            if not self._can_manage():
                self.start.hide()
                return
            from database.database import db
            from services import onboarding
            with db(readonly=True) as conn:
                show = onboarding.should_show(conn)
                steps = onboarding.status(conn) if show else []
            if show:
                self.start.set_steps(steps)
            self.start.setVisible(show)
        except Exception:
            self.start.hide()

    def _step(self, key):
        if callable(self.on_step):
            self.on_step(key)
        QtCore.QTimer.singleShot(400, self.refresh_start)

    def _hide_start(self):
        try:
            from database.database import db
            from services import onboarding
            with db() as conn:
                onboarding.hide(conn, (self.user or {}).get("username"))
        except Exception:
            pass
        self.start.hide()

    def showEvent(self, e):
        super().showEvent(e)
        QtCore.QTimer.singleShot(0, self.refresh_start)
