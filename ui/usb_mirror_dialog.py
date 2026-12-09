# -*- coding: utf-8 -*-
"""«🛡 نسخة الفلاشة التلقائية» (5.12.37) — اختيار الفلاشة ومتابعة حالتها.

المحرّك كله في `services/usb_mirror.py`؛ هنا الواجهة وحدها: يختار المستخدم
القرص مرةً واحدة، ثم يرى حال النسخ، وينسخ الآن، ويستأنف بعد استعمال الفلاشة
على جهاز آخر (فتُحفظ نسختها جانباً لا تُحذف).
"""
from datetime import datetime
from pathlib import Path

from PyQt5 import QtCore, QtGui, QtWidgets

from services import usb_mirror as um
from ui.widgets.common import ask, err, info, run_bg, warn

INTRO = ("تبقى على الفلاشة نسخة كاملة من البرنامج وكل بياناتك، يحدّثها "
         "البرنامج تلقائياً بعد كل حفظ بثوانٍ ما دامت موصولة.\n\n"
         "إن تعطّل هذا الجهاز (لا قدّر الله): صِل الفلاشة بأي جهاز ويندوز "
         "واضغط مرتين «افتح نظام الذهب من الفلاشة» — تظهر بياناتك كلها "
         "حتى آخر لحظة، كأنه جهاز المصنع.")

COLORS = {"ok": "#1b7f3b", "warn": "#b26a00", "bad": "#b3261e",
          "info": "#1f5fa8", "off": "#6b6b6b"}


def _gb(n):
    return f"{n / 1024 ** 3:.1f} غ.ب"


def drive_text(d):
    kind = {"removable": "فلاشة", "fixed": "قرص"}.get(d.get("kind"), "قرص")
    label = f" «{d['label']}»" if d.get("label") else ""
    extra = " — عليه نسخة سابقة" if d.get("has_mirror") else ""
    return (f"{d['name']}  {kind}{label} — فارغ {_gb(d['free'])} "
            f"من {_gb(d['total'])}{extra}")


class UsbMirrorDialog(QtWidgets.QDialog):
    def __init__(self, parent=None, factory=""):
        super().__init__(parent)
        self.factory = factory
        self.setWindowTitle("🛡 نسخة الفلاشة التلقائية")
        self.setLayoutDirection(QtCore.Qt.RightToLeft)
        self.setMinimumWidth(600)
        lay = QtWidgets.QVBoxLayout(self)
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
        self.detail = QtWidgets.QLabel("")
        self.detail.setWordWrap(True)
        lay.addWidget(self.detail)

        # اختيار القرص
        self.pick_box = QtWidgets.QGroupBox("اختر الفلاشة")
        pl = QtWidgets.QVBoxLayout(self.pick_box)
        row = QtWidgets.QHBoxLayout()
        self.drives = QtWidgets.QComboBox()
        self.drives.setMinimumWidth(380)
        row.addWidget(self.drives, 1)
        self.btn_refresh = QtWidgets.QPushButton("↻ تحديث القائمة")
        self.btn_refresh.clicked.connect(self.fill_drives)
        row.addWidget(self.btn_refresh)
        pl.addLayout(row)
        self.no_drive = QtWidgets.QLabel(
            "لا توجد فلاشة موصولة — صِلها بالجهاز ثم اضغط «تحديث القائمة».")
        self.no_drive.setWordWrap(True)
        pl.addWidget(self.no_drive)
        self.btn_activate = QtWidgets.QPushButton("✓ فعّل النسخ التلقائي على هذا القرص")
        self.btn_activate.clicked.connect(self.activate_selected)
        pl.addWidget(self.btn_activate)
        lay.addWidget(self.pick_box)

        # أزرار التشغيل
        btns = QtWidgets.QHBoxLayout()
        self.btn_now = QtWidgets.QPushButton("⟳ انسخ الآن")
        self.btn_now.clicked.connect(self.copy_now)
        self.btn_open = QtWidgets.QPushButton("📂 افتح الفلاشة")
        self.btn_open.clicked.connect(self.open_target)
        self.btn_change = QtWidgets.QPushButton("تغيير القرص")
        self.btn_change.clicked.connect(self.show_picker)
        self.btn_toggle = QtWidgets.QPushButton("")
        self.btn_toggle.clicked.connect(self.toggle)
        for b in (self.btn_now, self.btn_open, self.btn_change,
                  self.btn_toggle):
            btns.addWidget(b)
        lay.addLayout(btns)
        self.btn_resume = QtWidgets.QPushButton(
            "↺ استئناف النسخ من هذا الجهاز (نسخة الفلاشة تُحفظ جانباً)")
        self.btn_resume.clicked.connect(self.resume)
        lay.addWidget(self.btn_resume)

        close = QtWidgets.QDialogButtonBox()
        close.addButton("إغلاق", QtWidgets.QDialogButtonBox.RejectRole)
        close.rejected.connect(self.reject)
        lay.addWidget(close)

        self._picking = False
        self.fill_drives()
        self.refresh()
        self._timer = QtCore.QTimer(self)
        self._timer.timeout.connect(self.refresh)
        self._timer.start(1500)

    # ── العرض ──
    def fill_drives(self):
        self.drives.clear()
        try:
            self._drives = um.candidate_drives()
        except Exception:
            self._drives = []
        for d in self._drives:
            self.drives.addItem(drive_text(d), d["root"])
        has = bool(self._drives)
        self.drives.setVisible(has)
        self.no_drive.setVisible(not has)
        self.btn_activate.setEnabled(has)

    def refresh(self):
        cfg = um.load_config()
        st = um.status()
        text, kind = um.describe(st)
        self.state.setText(text)
        self.state.setStyleSheet(f"color: {COLORS.get(kind, '#333')};")
        has = bool(cfg.get("id"))
        lines = []
        if has:
            if cfg.get("root"):
                lines.append(f"القرص: {um._short(cfg['root'])}")
            if st.get("last_ok"):
                lines.append("آخر نسخة: " + datetime.fromtimestamp(
                    st["last_ok"]).strftime("%Y-%m-%d %H:%M:%S"))
            if st.get("msg"):
                lines.append(st["msg"])
            if st.get("state") == "diverged":
                lines.append("لن يكتب هذا الجهاز فوق ما في الفلاشة حتى تختار "
                             "«استئناف النسخ» — فلا يضيع ما أُدخل على الجهاز "
                             "الآخر (يُحفظ كاملاً في المجلد History).")
        self.detail.setText("\n".join(lines))
        on = has and cfg.get("enabled", True)
        portable = st.get("state") == "portable"
        self.pick_box.setVisible((not has or self._picking) and not portable)
        for b in (self.btn_now, self.btn_open, self.btn_change,
                  self.btn_toggle):
            b.setVisible(has and not portable)
        self.btn_now.setEnabled(bool(on))
        self.btn_toggle.setText("⏸ إيقاف النسخ" if on else "▶ تشغيل النسخ")
        self.btn_resume.setVisible(st.get("state") == "diverged")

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
        if d.get("has_mirror") and Path(d["root"], um.ROOT_NAME).exists():
            same = um._read_marker(Path(d["root"]) / um.ROOT_NAME).get("id") \
                == um.load_config().get("id")
            if not same and not ask(
                    self, f"على {d['name']} نسخة سابقة من البرنامج.\n\nتُنقل "
                          "جانباً كما هي (لا يُحذف منها شيء) وتبدأ نسخة جديدة "
                          "من هذا الجهاز. متابعة؟", "نسخة سابقة"):
                return False
        try:
            um.configure(d["root"], factory=self.factory)
        except Exception as e:
            err(self, f"تعذّر تجهيز الفلاشة: {e}")
            return False
        um.start_worker()
        self._picking = False
        self.refresh()
        info(self, f"تم ✓ — بدأ النسخ على {d['name']}.\n\nأول نسخة تأخذ دقائق "
                   f"(نحو {_gb(need)}) وتعمل في الخلفية؛ تابعها أسفل الشاشة "
                   "الرئيسية «🛡 الفلاشة». بعدها يُحدَّث ما على الفلاشة بعد كل "
                   "حفظ بثوانٍ.\n\nلا تنزع الفلاشة أثناء النسخة الأولى.",
             "نسخة الفلاشة")
        return True

    def copy_now(self):
        ok, res, ex = run_bg(lambda: um.sync_now(timeout=600.0), parent=self,
                             text="جارٍ النسخ على الفلاشة…",
                             stage="نسخة الفلاشة", timeout=1800.0)
        self.refresh()
        if ex or not ok:
            err(self, f"لم يكتمل النسخ: {ex or 'انتهت المهلة'}\n\nالنسخة "
                      "السابقة على الفلاشة سليمة كما هي.")
            return False
        if res and res.get("error"):
            err(self, res["error"])
            return False
        if res and res.get("skipped") == "missing":
            warn(self, "الفلاشة غير موصولة — صِلها ثم أعد المحاولة.")
            return False
        info(self, "الفلاشة محدَّثة الآن ✓", "نسخة الفلاشة")
        return True

    def toggle(self):
        cfg = um.load_config()
        on = cfg.get("enabled", True)
        if on and not ask(self, "إيقاف النسخ على الفلاشة؟\n\nما عليها الآن "
                                "يبقى كما هو، لكن ما تُدخله بعد الإيقاف لا "
                                "يُنسخ إليها.", "إيقاف النسخ"):
            return
        um.set_enabled(not on)
        if not on:
            um.start_worker()
        self.refresh()

    def resume(self):
        if not ask(self, "استئناف النسخ من هذا الجهاز؟\n\nما في الفلاشة الآن — "
                         "بما فيه أي إدخالٍ تم على الجهاز الآخر — يُنقل كاملاً "
                         "إلى المجلد History على الفلاشة ولا يُحذف، ثم تُكتب "
                         "نسخة جديدة من هذا الجهاز.", "استئناف النسخ"):
            return False
        try:
            aside = um.resume_after_use_elsewhere()
        except Exception as e:
            err(self, str(e))
            return False
        um.start_worker()
        self.refresh()
        info(self, f"تم ✓ — حُفظت نسخة الفلاشة السابقة في:\n{aside}\n\nويُنسخ "
                   "الآن من هذا الجهاز.", "نسخة الفلاشة")
        return True

    def open_target(self):
        t = um.find_target()
        if t is None:
            warn(self, "الفلاشة غير موصولة.")
            return
        QtGui.QDesktopServices.openUrl(QtCore.QUrl.fromLocalFile(
            str(t.parent)))


def open_dialog(parent=None, factory=""):
    dlg = UsbMirrorDialog(parent, factory=factory)
    dlg.exec_()
    return dlg
