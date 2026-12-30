# -*- coding: utf-8 -*-
"""«🛡 نسخة الفلاشة» — النسخ التلقائي والاستعادة (5.12.37 · 5.12.87).

المحرّك في `services/usb_mirror.py` والاستعادة في `services/usb_restore.py`؛
هنا الواجهة وحدها: قائمة الفلاشات والأقراص التي يُنسخ إليها (واحدٌ أو أكثر
للأمان) وحال كلٍّ منها، ونسخٌ الآن، واستعادةٌ من فلاشة، واستئنافٌ بعد استعمال
الفلاشة على جهاز آخر (فتُحفظ نسختها جانباً لا تُحذف).
"""
from datetime import datetime
from pathlib import Path

from PyQt5 import QtCore, QtGui, QtWidgets

from services import usb_mirror as um
from ui import kit
from ui.widgets.common import ask, err, fill, info, make_table, run_bg, warn
from ui.widgets.table_fit import fit_columns
from ui.widgets import art_frame

INTRO = ("تبقى على كل فلاشة نسخة كاملة من البرنامج وكل بياناتك، تُحدَّث وحدها "
         "بعد كل حفظ بثوانٍ. أضف أكثر من فلاشة أو قرص للأمان.\n"
         "على أي جهاز آخر: ثبّت البرنامج واضغط «استعادة من فلاشة» في شاشة "
         "الدخول — تظهر بياناتك كلها كما هي هنا.")

COLORS = {"ok": "#1b7f3b", "warn": "#b26a00", "bad": "#b3261e",
          "info": "#1f5fa8", "off": "#6b6b6b"}
COLS = ["القرص", "الحال", "آخر نسخة"]


def _gb(n):
    return f"{n / 1024 ** 3:.1f} غ.ب"


def drive_text(d):
    kind = {"removable": "فلاشة", "fixed": "قرص"}.get(d.get("kind"), "قرص")
    label = f" «{d['label']}»" if d.get("label") else ""
    extra = " — عليه نسخة سابقة" if d.get("has_mirror") else ""
    return (f"{d['name']}  {kind}{label} — فارغ {_gb(d['free'])} "
            f"من {_gb(d['total'])}{extra}")


def target_line(t):
    """(الحال بكلمةٍ واضحة, اللون) لبندٍ واحد من القائمة."""
    if not t.get("enabled", True):
        return "⏸ موقوف", "off"
    st = um.state_of(t)
    s = st.get("state")
    if s == "ok":
        return "✓ محدَّثة", "ok"
    if s == "syncing":
        p = st.get("progress")
        return ("جارٍ النسخ" + (f" {int(p * 100)}%" if isinstance(p, float)
                                else "…")), "info"
    if s == "missing":
        return "غير موصولة", "warn"
    if s == "diverged":
        return ("عليها عملٌ أحدث من جهاز آخر" if st.get("taken")
                else "استُعملت على جهاز آخر"), "bad"
    if s == "error":
        return st.get("msg") or "خطأ", "bad"
    return "…", "info"


class UsbMirrorDialog(QtWidgets.QDialog):
    def __init__(self, parent=None, factory=""):
        super().__init__(parent)
        self.factory = factory
        self.setWindowTitle("🛡 نسخة الفلاشة — نسخ واستعادة")
        self.setLayoutDirection(QtCore.Qt.RightToLeft)
        self.setMinimumWidth(680)
        lay = QtWidgets.QVBoxLayout(self)
        lay.setSpacing(10)
        t = QtWidgets.QLabel(INTRO)
        t.setWordWrap(True)
        lay.addWidget(t)

        self.state = QtWidgets.QLabel("")
        self.state.setWordWrap(True)
        self.state.setTextInteractionFlags(QtCore.Qt.TextSelectableByMouse)
        f = self.state.font()
        f.setBold(True)
        self.state.setFont(f)
        lay.addWidget(self.state)

        # ══ الفلاشات المختارة ══
        self.table = make_table()
        self.table.currentCellChanged.connect(lambda *_: self._buttons())
        lay.addWidget(self.table)
        self.detail = QtWidgets.QLabel("")
        self.detail.setWordWrap(True)
        lay.addWidget(self.detail)

        btns = QtWidgets.QHBoxLayout()
        self.btn_now = kit.PushButton("⟳ انسخ الآن")
        self.btn_now.setToolTip("على كل الفلاشات الموصولة")
        self.btn_now.clicked.connect(self.copy_now)
        self.btn_change = kit.PushButton("➕ إضافة فلاشة أو قرص")
        self.btn_change.clicked.connect(self.show_picker)
        self.btn_open = kit.PushButton("📂 فتح")
        self.btn_open.clicked.connect(self.open_target)
        self.btn_toggle = kit.PushButton("")
        self.btn_toggle.clicked.connect(self.toggle)
        self.btn_remove = kit.PushButton("إزالة من القائمة")
        self.btn_remove.setToolTip("يتوقف النسخ إلى المحدَّدة — وما عليها يبقى "
                                   "كما هو")
        self.btn_remove.clicked.connect(self.remove)
        for b in (self.btn_now, self.btn_change, self.btn_open,
                  self.btn_toggle, self.btn_remove):
            b.setAutoDefault(False)
            btns.addWidget(b)
        lay.addLayout(btns)

        # اختيار القرص
        self.pick_box = QtWidgets.QGroupBox("اختر الفلاشة أو القرص")
        pl = QtWidgets.QVBoxLayout(self.pick_box)
        row = QtWidgets.QHBoxLayout()
        self.drives = QtWidgets.QComboBox()
        self.drives.setMinimumWidth(380)
        row.addWidget(self.drives, 1)
        self.btn_refresh = kit.PushButton("↻ تحديث القائمة")
        self.btn_refresh.setAutoDefault(False)
        self.btn_refresh.clicked.connect(self.fill_drives)
        row.addWidget(self.btn_refresh)
        pl.addLayout(row)
        self.no_drive = QtWidgets.QLabel(
            "لا توجد فلاشة أخرى موصولة — صِلها بالجهاز ثم اضغط «تحديث "
            "القائمة».")
        self.no_drive.setWordWrap(True)
        pl.addWidget(self.no_drive)
        self.btn_activate = kit.PushButton(
            "✓ فعّل النسخ التلقائي على هذا القرص")
        self.btn_activate.setAutoDefault(False)
        self.btn_activate.clicked.connect(self.activate_selected)
        pl.addWidget(self.btn_activate)
        lay.addWidget(self.pick_box)

        self.btn_resume = kit.PushButton(
            "↺ استئناف النسخ من هذا الجهاز (نسخة الفلاشة تُحفظ جانباً)")
        self.btn_resume.setAutoDefault(False)
        self.btn_resume.clicked.connect(self.resume)
        lay.addWidget(self.btn_resume)

        foot = QtWidgets.QHBoxLayout()
        self.btn_restore = kit.PushButton("♻ استعادة من فلاشة أو قرص…")
        self.btn_restore.setObjectName("primary")
        self.btn_restore.setMinimumHeight(40)
        self.btn_restore.setAutoDefault(False)
        self.btn_restore.clicked.connect(self.open_restore)
        foot.addWidget(self.btn_restore, 1)
        close = kit.PushButton("إغلاق")
        close.setMinimumHeight(40)
        close.setAutoDefault(False)
        close.clicked.connect(self.reject)
        foot.addWidget(close)
        lay.addLayout(foot)

        self._picking = False
        self._shown = None
        self._ts = []
        self.fill_drives()
        self.refresh()
        self._timer = QtCore.QTimer(self)
        self._timer.timeout.connect(self.refresh)
        self._timer.start(1500)

    # ── العرض ──
    def fill_drives(self):
        self.drives.clear()
        try:
            used = {um._short(t.get("root") or "") for t in um.targets()
                    if um.locate(t)[1] != "missing"}
            self._drives = [d for d in um.candidate_drives()
                            if d["name"] not in used]
        except Exception:
            self._drives = []
        for d in self._drives:
            self.drives.addItem(drive_text(d), d["root"])
        has = bool(self._drives)
        self.drives.setVisible(has)
        self.no_drive.setVisible(not has)
        self.btn_activate.setEnabled(has)

    def current(self):
        """الفلاشة المحدَّدة في القائمة — أو الأولى."""
        r = self.table.currentRow()
        if 0 <= r < len(self._ts):
            return self._ts[r]
        return self._ts[0] if self._ts else None

    def refresh(self):
        self._ts = um.targets()
        text, kind = um.describe()
        self.state.setText(text)
        self.state.setStyleSheet(f"color: {COLORS.get(kind, '#333')};")
        rows, colors = [], []
        for t in self._ts:
            st = um.state_of(t)
            line, k = target_line(t)
            last = st.get("last_ok")
            rows.append((um._short(t.get("root") or "") or "—", line,
                         datetime.fromtimestamp(last).strftime(
                             "%d/%m/%Y %H:%M:%S") if last else "—"))
            colors.append(k)
        if rows != self._shown:          # لا يُعاد رسم الجدول بلا تغيير
            at = self.table.currentRow()
            self.table.blockSignals(True)
            fill(self.table, COLS, rows)
            fit_columns(self.table, [22, 48, 30])
            for i, k in enumerate(colors):
                it = self.table.item(i, 1)
                if it is not None:
                    it.setForeground(QtGui.QColor(COLORS.get(k, "#333")))
            if rows:
                self.table.setCurrentCell(min(max(at, 0), len(rows) - 1), 0)
            self.table.blockSignals(False)
            self._shown = rows
            # يتّسع لكل الفلاشات حتى أربع، وما زاد بالتمرير
            row = self.table.rowHeight(0) if rows else 40
            art_frame.fit_height(
                self.table, self.table.horizontalHeader().sizeHint().height()
                + row * min(4, max(1, len(rows))) + 12)
        self._buttons()

    def _buttons(self):
        t = self.current()
        portable = um.running_from_mirror()
        has = bool(self._ts) and not portable
        st = um.state_of(t) if t else {}
        lines = []
        if t and st.get("msg"):
            lines.append(st["msg"])
        div = bool(t) and st.get("state") == "diverged"
        if div:
            lines.append(
                "لا يكتب هذا الجهاز فوقها. «♻ استعادة» تجلب ذلك العمل إلى هذا "
                "الجهاز ويُكمل منه — أو «استئناف» يُبقي بيانات هذا الجهاز وتُحفظ "
                "نسخة الفلاشة كاملةً في المجلد History.")
        self.detail.setText("\n".join(lines))
        self.detail.setVisible(bool(lines))
        self.table.setVisible(has)
        on = has and t.get("enabled", True)
        self.pick_box.setVisible((not self._ts or self._picking)
                                 and not portable)
        for b in (self.btn_now, self.btn_open, self.btn_change,
                  self.btn_toggle, self.btn_remove):
            b.setVisible(has)
        self.btn_change.setEnabled(not self._picking)
        self.btn_now.setEnabled(has and any(x.get("enabled", True)
                                            for x in self._ts))
        self.btn_toggle.setText("⏸ إيقاف" if on else "▶ تشغيل")
        self.btn_resume.setVisible(div)
        self.btn_restore.setVisible(not portable)
        self._fit()

    def _fit(self):
        """النافذة تتّسع لما ظهر فيها — لا نصّ فوق جدول."""
        lay = self.layout()
        lay.activate()
        need = max(lay.minimumSize().height(),
                   lay.heightForWidth(self.width())
                   if lay.hasHeightForWidth() else 0)
        if need != self.height():
            self.setMinimumHeight(0)
            self.resize(self.width(), need)
            self.setMinimumHeight(need)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if e.oldSize().width() != e.size().width():
            QtCore.QTimer.singleShot(0, self._fit)

    def show_picker(self):
        self._picking = True
        self.fill_drives()
        self.refresh()

    # ── الأفعال ──
    def activate_selected(self):
        i = self.drives.currentIndex()
        if i < 0 or i >= len(self._drives):
            return False
        return self.activate(self._drives[i])

    def activate(self, d):
        ok, need, ex = run_bg(um.estimate_size, parent=self,
                              text="حساب حجم البيانات والبرنامج…",
                              stage="نسخة الفلاشة", timeout=120.0)
        need = need if ok and not ex else 0
        if d["free"] - need < um.MIN_FREE * 2:
            warn(self, f"المساحة الفارغة على {d['name']} ({_gb(d['free'])}) لا "
                       f"تكفي — يلزم نحو {_gb(need)}. اختر فلاشة أكبر.")
            return False
        if d.get("has_mirror") and Path(d["root"], um.ROOT_NAME).exists() \
                and not self._may_use(d):
            return False
        try:
            um.add_target(d["root"], factory=self.factory)
        except Exception as e:
            err(self, f"تعذّر تجهيز الفلاشة: {e}")
            return False
        um.start_worker()
        self._picking = False
        self.refresh()
        n = len(self._ts)
        info(self, f"تم ✓ — بدأ النسخ على {d['name']}.\n\nأول نسخة تأخذ دقائق "
                   f"(نحو {_gb(need)}) وتعمل في الخلفية؛ تابعها أسفل الشاشة "
                   "الرئيسية «🛡 الفلاشة». بعدها يُحدَّث ما على الفلاشة بعد كل "
                   "حفظ بثوانٍ.\n\nلا تنزع الفلاشة أثناء النسخة الأولى."
                   + (f"\n\nالنسخ يعمل الآن على {n} أقراص معاً." if n > 1
                      else ""),
             "نسخة الفلاشة")
        return True

    def _may_use(self, d):
        """على القرص نسخةٌ سابقة: نسختنا تُكمَّل، وغيرها يُنقل جانباً بعلمه."""
        cfg = um.load_config()
        mk = um._read_marker(Path(d["root"]) / um.ROOT_NAME)
        ours = set(cfg.get("known") or []) | {t["id"] for t in um.targets()} \
            | set(cfg.get("lineage") or {})
        if mk.get("id") in ours or ours & set(mk.get("prev") or []):
            return True
        return ask(
            self, f"على {d['name']} نسخة سابقة من البرنامج.\n\nإن كانت من "
                  "جهازك الآخر وتريد بياناتها هنا فاختر «لا» ثم «♻ استعادة من "
                  "فلاشة».\n\nوإن تابعت تُنقل النسخة السابقة جانباً كما هي (لا "
                  "يُحذف منها شيء) وتبدأ نسخة جديدة من هذا الجهاز. متابعة؟",
            "نسخة سابقة")

    def copy_now(self):
        ok, res, ex = run_bg(lambda: um.sync_now(timeout=600.0), parent=self,
                             text="جارٍ النسخ على الفلاشة…",
                             stage="نسخة الفلاشة", timeout=1800.0)
        self.refresh()
        if ex or not ok:
            err(self, f"لم يكتمل النسخ: {ex or 'انتهت المهلة'}\n\nالنسخة "
                      "السابقة على الفلاشة سليمة كما هي.")
            return False
        res = res or {}
        if res.get("error"):
            err(self, res["error"])
            return False
        if res.get("skipped") == "missing":
            warn(self, "الفلاشة غير موصولة — صِلها ثم أعد المحاولة.")
            return False
        if res.get("missing"):
            warn(self, f"نُسخ على {res['done']} من {res['count']} ✓\n\nغير "
                       "موصولة: " + " · ".join(res["missing"]))
            return True
        info(self, f"كل الفلاشات ({res['count']}) محدَّثة الآن ✓"
             if res.get("count", 1) > 1 else "الفلاشة محدَّثة الآن ✓",
             "نسخة الفلاشة")
        return True

    def toggle(self):
        t = self.current()
        if not t:
            return
        on = t.get("enabled", True)
        name = um._short(t.get("root") or "")
        if on and not ask(self, f"إيقاف النسخ على {name}؟\n\nما عليها الآن "
                                "يبقى كما هو، لكن ما تُدخله بعد الإيقاف لا "
                                "يُنسخ إليها.", "إيقاف النسخ"):
            return
        um.set_enabled(not on, t["id"])
        if not on:
            um.start_worker()
        self.refresh()

    def remove(self):
        t = self.current()
        if not t:
            return False
        name = um._short(t.get("root") or "")
        if not ask(self, f"إزالة {name} من القائمة؟\n\nيتوقف النسخ إليها، وما "
                         "عليها يبقى كما هو ولا يُحذف. وتستطيع إضافتها من جديد "
                         "فتُكمل.", "إزالة من القائمة"):
            return False
        try:
            um.remove_target(t["id"])
        except Exception as e:
            err(self, str(e))
            return False
        self.fill_drives()
        self.refresh()
        return True

    def resume(self):
        t = self.current()
        if not ask(self, "استئناف النسخ من هذا الجهاز؟\n\nما في الفلاشة الآن — "
                         "بما فيه أي إدخالٍ تم على الجهاز الآخر — يُنقل كاملاً "
                         "إلى المجلد History على الفلاشة ولا يُحذف، ثم تُكتب "
                         "نسخة جديدة من هذا الجهاز.\n\nإن أردت العمل الذي على "
                         "الجهاز الآخر فاختر «لا» ثم «♻ استعادة من فلاشة».",
                   "استئناف النسخ"):
            return False
        try:
            aside = um.resume_after_use_elsewhere(t["id"] if t else None)
        except Exception as e:
            err(self, str(e))
            return False
        um.start_worker()
        self.refresh()
        info(self, f"تم ✓ — حُفظت نسخة الفلاشة السابقة في:\n{aside}\n\nويُنسخ "
                   "الآن من هذا الجهاز.", "نسخة الفلاشة")
        return True

    def open_restore(self):
        from ui import usb_restore_dialog
        t = self.current()
        root = None
        if t and um.state_of(t).get("state") == "diverged":
            m = um.locate(t)[0]
            root = str(m.parent) if m else None
        usb_restore_dialog.open_dialog(self, prefer=root)

    def open_target(self):
        t = self.current()
        m = um.locate(t)[0] if t else None
        if m is None:
            warn(self, "الفلاشة غير موصولة.")
            return
        QtGui.QDesktopServices.openUrl(QtCore.QUrl.fromLocalFile(
            str(m.parent)))


def open_dialog(parent=None, factory=""):
    dlg = UsbMirrorDialog(parent, factory=factory)
    dlg.exec_()
    return dlg
