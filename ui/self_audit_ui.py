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
from ui.widgets.status_strip import set_forms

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
            set_forms(self, [f"⚠ المراجع الآلي: {res['errors']} خطأ",
                             f"⚠ الحسابات: {res['errors']} خطأ",
                             f"🩺 ✕ {res['errors']}"])
            self.setStyleSheet("color:#9A0018")
        else:
            warns = f" · {res['warnings']} تنبيه" if res["warnings"] else ""
            set_forms(self, ["🩺 الحسابات سليمة" + warns, "🩺 الحسابات ✓",
                             "🩺 ✓"])
            self.setStyleSheet("color:#8A5A00" if res["warnings"]
                               else "color:#0F5A24")
        self.setToolTip(f"آخر مراجعة {res['at']}"
                        + (f" · أُصلح {fixed} آلياً" if fixed else "")
                        + " — انقر للتفصيل")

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
        # 5.12.85: الجدول يقصّ النص الطويل بـ«…» — فالتفصيل الكامل للبند
        # المحدد يُعرض تحته (وأول تنبيهٍ محدَّدٌ عند الفتح)
        hh = self.table.horizontalHeader()
        for col, w in ((0, 90), (1, 260), (3, 110)):
            hh.setSectionResizeMode(col, QtWidgets.QHeaderView.Interactive)
            self.table.setColumnWidth(col, w)
        self.detail = QtWidgets.QLabel()
        self.detail.setWordWrap(True)
        self.detail.setTextFormat(QtCore.Qt.RichText)
        self.detail.setTextInteractionFlags(
            QtCore.Qt.TextSelectableByMouse)
        self.detail.setMinimumHeight(64)
        self.detail.setStyleSheet(
            "QLabel{background:rgba(154,123,34,0.08);border:1px solid"
            " rgba(154,123,34,0.35);border-radius:6px;padding:8px}")
        self._items = []
        self.table.currentCellChanged.connect(
            lambda r, *_a: self._show_detail(r))
        self.table.cellClicked.connect(lambda r, _c: self._show_detail(r))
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
        # 5.12.85: تنبيه 3900 يُحلّ من هنا — بقيدٍ يراه المستخدم قبل ترحيله
        self.btn_settle = kit.PushButton("⚖ تسوية الأرصدة الافتتاحية…")
        self.btn_settle.setToolTip(
            "ينقل رصيد «الأرصدة الافتتاحية للتسوية» 3900 إلى رأس المال"
            " بقيدٍ واحد — يُعرض قبل الترحيل")
        self.btn_settle.clicked.connect(self.settle_opening)
        self.btn_settle.hide()
        row = QtWidgets.QHBoxLayout()
        row.addWidget(btn_now)
        row.addWidget(self.btn_settle)
        row.addStretch(1)
        row.addWidget(btn_close)
        lay = QtWidgets.QVBoxLayout(self)
        lay.addWidget(self.head)
        lay.addWidget(about)
        lay.addWidget(self.table, 3)
        lay.addWidget(self.detail)
        lay.addWidget(QtWidgets.QLabel("ما أصلحه المراجع الآلي في هذه الجلسة:"))
        lay.addWidget(self.fixes, 1)
        lay.addLayout(row)
        watcher.updated.connect(self._fill)
        if watcher.result is None:
            watcher.run_now(deep=True, wait=True)
        self._fill(watcher.result or {})

    def _user(self):
        w = self.parent()
        while w is not None and not isinstance(getattr(w, "user", None),
                                               dict):
            w = w.parent()
        return getattr(w, "user", None) or {}

    def _may_settle(self):
        u = self._user()
        return bool(u) and (u.get("role") != "sales"
                            or bool(u.get("is_super")))

    def settle_opening(self):
        from database.database import db
        from models import closing
        from services import numfmt as nf
        try:
            with db(readonly=True) as conn:
                s = closing.opening_suspense(conn)
        except Exception as e:                       # noqa: BLE001
            kit.message(self, str(e), "تسوية الأرصدة الافتتاحية", "error")
            return
        if not s["rows"]:
            kit.message(self, "حساب الأرصدة الافتتاحية مصفَّر — لا شيء"
                        " يُسوّى.", "تسوية الأرصدة الافتتاحية")
            return
        dlg = OpeningSettleDialog(self, s, nf)
        if dlg.exec_() != QtWidgets.QDialog.Accepted:
            return
        try:
            with db() as conn:
                res = closing.settle_opening(
                    conn, dlg.target(), self._user().get("username"))
        except Exception as e:                       # noqa: BLE001
            kit.message(self, str(e), "تسوية الأرصدة الافتتاحية", "error")
            return
        kit.message(self, f"رُحّل قيد التسوية بتاريخ {res['date']} — نُقل"
                    f" الرصيد إلى «{res['target_name']}».\nيظهر في القيود"
                    " اليومية، ويُحذف منها إن أردت التراجع.",
                    "تسوية الأرصدة الافتتاحية", "success")
        self.check_now()

    def _show_detail(self, row):
        import html
        if not (0 <= row < len(self._items)):
            self.detail.setText("")
            return
        sev, title, detail, codes = self._items[row]
        col = self.COLORS.get(sev, "#333")
        self.detail.setText(
            f"<b style='color:{col}'>{html.escape(str(sev))}</b> — "
            f"<b>{html.escape(str(title))}</b><br>"
            f"{html.escape(str(detail))}"
            + (f"<br><span style='color:#666'>الحسابات: "
               f"{html.escape('، '.join(map(str, codes[:30])))}</span>"
               if codes else ""))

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
                it.setToolTip(str(v))
                if j == 0:
                    it.setForeground(QtGui.QColor(self.COLORS.get(sev,
                                                                  "#333")))
                self.table.setItem(i, j, it)
        self.table.resizeRowsToContents()
        self._items = list(items)
        first = next((i for i, x in enumerate(items) if x[0] != "ملاحظة"),
                     0 if items else -1)
        if first >= 0:
            self.table.setCurrentCell(first, 1)
        self._show_detail(first)
        self.btn_settle.setVisible(self._may_settle() and any(
            "3900" in [str(c) for c in (x[3] or [])] and x[0] == "تنبيه"
            for x in items))
        log = list(reversed(self.watcher.fixed_log))
        self.fixes.setRowCount(len(log))
        for i, row in enumerate(log):
            for j, v in enumerate(row):
                self.fixes.setItem(i, j, QtWidgets.QTableWidgetItem(str(v)))


class OpeningSettleDialog(QtWidgets.QDialog):
    """5.12.85: يعرض قيد تسوية 3900 قبل ترحيله — المبلغان والحساب المقابل."""

    def __init__(self, parent, s, nf):
        super().__init__(parent)
        from models import closing
        self.setWindowTitle("تسوية الأرصدة الافتتاحية")
        self.setLayoutDirection(QtCore.Qt.RightToLeft)
        c, g = s["cash"], s["gold"]

        def side(v, unit, dec=2):
            if abs(v) < 10 ** -dec:
                return "صفر"
            return f"{nf.f2(abs(v))} {unit} " + ("دائن" if v < 0 else "مدين")
        paras = [
            "<b>رصيد «الأرصدة الافتتاحية للتسوية» 3900:</b><br>"
            f"نقد: {side(c, 'ريال')} &nbsp;·&nbsp; ذهب: {side(g, 'جم', 3)}",
            "كل رصيدٍ افتتاحي أُدخل (قيد الافتتاح، بطاقات الجهات، جرد"
            " المخزون) يقابله هذا الحساب — فرصيده الآن صافي ما بدأ به المصنع:"
            " أصوله ناقص التزاماته، أي <b>رأس ماله الافتتاحي</b>.",
            "سيُرحَّل قيدٌ واحد يصفّر 3900 ويقيّد الرصيد نفسه في الحساب الذي"
            " تختاره. مجموع القوائم لا يتغيّر: ينتقل البند داخل حقوق الملكية"
            " من «الأرصدة الافتتاحية» إلى الحساب المختار.",
            "<b>رحّله فقط بعد اكتمال إدخال الأرصدة الافتتاحية ومطابقتها.</b>"
            " وإن أُدخل رصيدٌ افتتاحي بعده يعود التنبيه فتُسوّى الزيادة بالزر"
            " نفسه. والقيد يُحذف من القيود اليومية إن أردت التراجع.",
        ]
        labels = []
        for t in paras:
            lb = QtWidgets.QLabel(t)
            lb.setWordWrap(True)
            lb.setTextFormat(QtCore.Qt.RichText)
            labels.append(lb)
        self.combo = kit.ComboBox()
        for code, name in closing.SETTLE_TARGETS:
            self.combo.addItem(f"{code} — {name}", code)
        hint = QtWidgets.QLabel(
            "رأس مال الشركاء: إن لم يُسجَّل رأس المال من قبل (الأشيع). "
            "الأرباح المحتجزة: إن كان رأس المال مسجّلاً والفرق أرباحٌ سابقة.")
        hint.setObjectName("cardSub")
        hint.setWordWrap(True)
        ok = kit.PushButton("ترحيل قيد التسوية")
        ok.clicked.connect(self.accept)
        cancel = kit.PushButton("إلغاء")
        cancel.clicked.connect(self.reject)
        row = QtWidgets.QHBoxLayout()
        row.addWidget(ok)
        row.addStretch(1)
        row.addWidget(cancel)
        lay = QtWidgets.QVBoxLayout(self)
        lay.setSpacing(10)
        for lb in labels:
            lay.addWidget(lb)
        form = QtWidgets.QFormLayout()
        form.addRow("يُنقل الرصيد إلى:", self.combo)
        lay.addLayout(form)
        lay.addWidget(hint)
        lay.addLayout(row)
        # النص الملتفّ لا يُعطي النافذة ارتفاعه وحده — عرضٌ ثابت وارتفاع كل
        # فقرةٍ من عرضها، فلا تُقصّ فقرة
        self.setFixedWidth(620)
        m = lay.contentsMargins()
        inner = 620 - m.left() - m.right()
        for lb in labels + [hint]:
            lb.setMinimumHeight(lb.heightForWidth(inner) + 2)
        self.adjustSize()

    def target(self):
        return self.combo.currentData()
