# -*- coding: utf-8 -*-
"""المراجع الآلي في الواجهة (5.12.82) — يراقب البيانات ويراجعها بنفسه.

بعد كل تغييرٍ في البيانات (من هذا الجهاز أو غيره) وبعد سكونٍ قصير:
  1) يُجري الإصلاحات الآمنة (`self_audit.autofix`) في معاملةٍ قصيرة.
  2) يفحص الدفاتر كلها في خيطٍ خلفي (قراءةٌ محضة) فلا تتجمّد الشاشة.
والنتيجة شارةٌ هادئة في الشريط السفلي — لا نوافذ منبثقة: «🩺 الحسابات
سليمة» أو «⚠ المراجع: 2»، والنقر يفتح التفصيل وما أُصلح آلياً.
وعند التشغيل فحصٌ شامل يشمل مطابقة كل مستندٍ لقيده.
"""
import threading
import time

from PyQt5 import QtCore, QtGui, QtWidgets

from ui import kit

MIN_GAP = 25.0        # ثوانٍ بين مراجعتين متتاليتين على الأقل
IDLE = 2.5            # سكونٌ بعد آخر تغيير قبل المراجعة
FIRST_DEEP_MS = 15_000


class SelfAuditWatcher(QtCore.QObject):
    updated = QtCore.pyqtSignal(dict)
    _done = QtCore.pyqtSignal(dict)

    def __init__(self, parent=None, interval_ms=3000, start=True):
        super().__init__(parent)
        self.result = None
        self.fixed_log = []          # [(الوقت، البند، التفصيل)] هذه الجلسة
        self._token = None
        self._pending = None
        self._last = 0.0
        self._busy = False
        self._done.connect(self._finish)
        self._timer = QtCore.QTimer(self)
        self._timer.timeout.connect(self._tick)
        if start:
            self._timer.start(interval_ms)
            QtCore.QTimer.singleShot(FIRST_DEEP_MS,
                                     lambda: self.run_now(deep=True))

    # ── المراقبة ──
    def _tick(self):
        try:
            from database.database import data_token
            tok = data_token()
        except Exception:
            return
        now = time.monotonic()
        if self._token is None:
            self._token = tok
            return
        if tok != self._token:
            self._token = tok
            self._pending = now
            return
        if self._pending is not None and now - self._pending >= IDLE \
                and now - self._last >= MIN_GAP:
            self._pending = None
            self.run_now()

    # ── المراجعة ──
    def run_now(self, deep=False, wait=False):
        """يُصلح ما يُصلح الآن، ثم يفحص في الخلفية (أو ينتظر مع `wait`)."""
        if self._busy:
            return False
        try:
            from database.database import db, in_transaction
            if in_transaction():
                self._pending = time.monotonic()    # بعد انتهاء العملية
                return False
        except Exception:
            return False
        from models import self_audit
        self._busy = True
        self._last = time.monotonic()
        fixed = []
        try:
            with db() as conn:
                fixed = self_audit.autofix(conn)
        except Exception:
            fixed = []                  # قاعدةٌ للقراءة وحدها مثلاً: يفحص فقط

        def work():
            res = None
            try:
                from database.database import close_thread_connection, db
                try:
                    with db(readonly=True) as conn:
                        res = self_audit.summarize(
                            self_audit.scan(conn, deep=deep), fixed, deep)
                finally:
                    close_thread_connection()
            except Exception as e:
                res = self_audit.summarize(
                    [(self_audit.WARN, "تعذّرت المراجعة", str(e)[:200], [])],
                    fixed, deep)
            if wait:
                return res
            self._done.emit(res)

        if wait:
            self._finish(work())
            return True
        threading.Thread(target=work, name="self-audit", daemon=True).start()
        return True

    def _finish(self, res):
        self._busy = False
        stamp = time.strftime("%H:%M")
        for title, detail in res.get("fixed") or []:
            self.fixed_log.append((stamp, title, detail))
        self.fixed_log = self.fixed_log[-200:]
        self.result = res
        try:
            from database.database import data_token
            self._token = data_token()   # ما كتبه الإصلاح لا يُعيد المراجعة
        except Exception:
            pass
        self.updated.emit(res)


class SelfAuditBadge(kit.PushButton):
    """شارة الشريط السفلي — والنقر يفتح التفصيل."""

    def __init__(self, watcher=None, parent=None):
        # بلا نصٍّ في البناء: زرّ الواجهة يعيد استدعاء `__init__` بالأب وحده
        # إن أُعطي نصاً — والنص بعده
        super().__init__()
        if parent is not None:
            self.setParent(parent)
        self.setText("🩺 …")
        self.watcher = watcher
        self.setObjectName("statusLink")
        self.setFlat(True)
        self.setCursor(QtCore.Qt.PointingHandCursor)
        self.setToolTip("المراجع الآلي: يراجع الحسابات بنفسه بعد كل تغيير")
        self.clicked.connect(self.open_dialog)
        watcher.updated.connect(self.show_result)

    def show_result(self, res):
        fixed = len(res.get("fixed") or [])
        if res["errors"]:
            # الخطأ وحده يُحمِّر الشارة: يُفسد القوائم ويحتاج يد المحاسب
            self.setText(f"⚠ المراجع الآلي: {res['errors']} خطأ")
            self.setStyleSheet("color:#9A0018;font-weight:bold")
        else:
            self.setText("🩺 الحسابات سليمة"
                         + (f" · {res['warnings']} تنبيه"
                            if res["warnings"] else "")
                         + (f" · أُصلح {fixed} آلياً" if fixed else ""))
            self.setStyleSheet("color:#8A5A00" if res["warnings"]
                               else "color:#0F5A24")
        self.setToolTip(f"آخر مراجعة {res['at']} — انقر للتفصيل")

    def open_dialog(self):
        SelfAuditDialog(self.window(), self.watcher).exec_()


class SelfAuditDialog(QtWidgets.QDialog):
    COLORS = {"خطأ": "#9A0018", "تنبيه": "#8A5A00", "ملاحظة": "#3A4A5A"}

    def __init__(self, parent, watcher):
        super().__init__(parent)
        self.watcher = watcher
        self.setWindowTitle("المراجع الآلي — مراجعة الحسابات")
        self.setLayoutDirection(QtCore.Qt.RightToLeft)
        self.resize(1000, 600)
        self.head = QtWidgets.QLabel()
        self.head.setWordWrap(True)
        self.table = kit.TableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(["الخطورة", "البند", "التفصيل",
                                              "الحسابات"])
        self.table.horizontalHeader().setSectionResizeMode(
            2, QtWidgets.QHeaderView.Stretch)
        self.table.setWordWrap(True)
        self.fixes = kit.TableWidget(0, 3)
        self.fixes.setHorizontalHeaderLabels(["الوقت", "ما أُصلح", "التفصيل"])
        self.fixes.horizontalHeader().setSectionResizeMode(
            2, QtWidgets.QHeaderView.Stretch)
        about = QtWidgets.QLabel(
            "يراجع البرنامج حساباته بنفسه بعد كل عملية: يُصلح آلياً ما لا"
            " يمسّ قيداً ولا رصيداً (نوع الجهة يتبع مكان حسابها في الدليل،"
            " وبنية الموظف، ونوع الحساب يتبع جذره، واسم حساب الجهة)، وينبّه"
            " هنا إلى ما يحتاج يد المحاسب: قيدٌ غير متوازن، ميزانيةٌ لا"
            " تتوازن، مستندٌ يخالف قيده، حسابٌ في غير مكانه…")
        about.setObjectName("cardSub")
        about.setWordWrap(True)
        btn_now = kit.PushButton("🔍 افحص الآن (شامل)")
        btn_now.setObjectName("homeBtn")
        btn_now.clicked.connect(self.check_now)
        btn_close = kit.PushButton("إغلاق")
        btn_close.clicked.connect(self.accept)
        row = QtWidgets.QHBoxLayout()
        row.addWidget(btn_now)
        row.addStretch(1)
        row.addWidget(btn_close)
        lay = QtWidgets.QVBoxLayout(self)
        lay.addWidget(self.head)
        lay.addWidget(about)
        lay.addWidget(self.table, 3)
        lay.addWidget(QtWidgets.QLabel("ما أصلحه المراجع الآلي في هذه الجلسة:"))
        lay.addWidget(self.fixes, 1)
        lay.addLayout(row)
        watcher.updated.connect(self._fill)
        if watcher.result is None:
            watcher.run_now(deep=True, wait=True)
        self._fill(watcher.result or {})

    def check_now(self):
        QtWidgets.QApplication.setOverrideCursor(QtCore.Qt.WaitCursor)
        try:
            self.watcher.run_now(deep=True, wait=True)
        finally:
            QtWidgets.QApplication.restoreOverrideCursor()

    def _fill(self, res):
        items = res.get("items") or []
        if res.get("ok"):
            self.head.setText(f"✔ الحسابات سليمة — لا أخطاء"
                              + (f" · {res.get('warnings')} تنبيه للمراجعة"
                                 if res.get("warnings") else "")
                              + f" — آخر مراجعة {res.get('at')}"
                              + (" (شاملة)" if res.get("deep") else ""))
            self.head.setStyleSheet("font-weight:bold;color:#0F5A24")
        else:
            self.head.setText(
                f"⚠ {res.get('errors', 0)} خطأ · {res.get('warnings', 0)}"
                f" تنبيه — آخر مراجعة {res.get('at')}")
            self.head.setStyleSheet("font-weight:bold;color:#9A0018")
        self.table.setRowCount(len(items))
        for i, (sev, title, detail, codes) in enumerate(items):
            for j, v in enumerate((sev, title, detail,
                                   "، ".join(map(str, codes[:12])))):
                it = QtWidgets.QTableWidgetItem(str(v))
                if j == 0:
                    it.setForeground(QtGui.QColor(self.COLORS.get(sev,
                                                                  "#333")))
                self.table.setItem(i, j, it)
        self.table.resizeRowsToContents()
        log = list(reversed(self.watcher.fixed_log))
        self.fixes.setRowCount(len(log))
        for i, row in enumerate(log):
            for j, v in enumerate(row):
                self.fixes.setItem(i, j, QtWidgets.QTableWidgetItem(str(v)))
