# -*- coding: utf-8 -*-
"""«♻ استعادة من فلاشة أو قرص» (5.12.87) — من شاشة الدخول ومن داخل النظام.

المحرّك كله في `services/usb_restore.py`؛ هنا الواجهة وحدها: القرص (أو مجلدٌ
يختاره المستخدم)، ثم النسخة، ثم مقارنةٌ واضحة بين ما على هذا الجهاز وما في
النسخة، ثم زرٌّ واحد. ويُعاد فتح البرنامج وحده على البيانات المستعادة.
"""
import threading

from PyQt5 import QtCore, QtWidgets

from services import usb_mirror as um
from services import usb_restore as ur
from ui import kit
from ui.widgets.common import ask, err, fill, make_table
from ui.widgets.table_fit import fit_columns

TITLE = "♻ استعادة من فلاشة أو قرص"
INTRO = ("اختر الفلاشة ثم النسخة واضغط «استعد الآن»: تعود الحسابات والفواتير "
         "والمخزون والصور والمستخدمون والإعدادات كلها كما كانت، ويُعاد فتح "
         "البرنامج وحده.")
COLS = ["النسخة", "التاريخ والوقت", "من جهاز"]
CONTINUE = "بعد الاستعادة يُكمل هذا الجهاز النسخ على هذه الفلاشة نفسها"
CONTINUE_TIP = ("تبقى الفلاشة محدَّثة بما تعمله هنا — فإن رجعت إلى جهازك الأول "
                "استعدت منها كل ما عملته. وجهازك الأول لا يكتب فوقها.")


def _when_text(s):
    """«22/12/2026 18:40» من «2026-12-22 18:40:11»."""
    s = str(s or "")
    if len(s) < 16:
        return "—"
    return f"{s[8:10]}/{s[5:7]}/{s[:4]} {s[11:16]}"


def source_text(s):
    if s["kind"] == "local":
        return "🖥 هذا الجهاز — بياناته قبل استعادةٍ سابقة (للتراجع)"
    if s["kind"] == "folder":
        return f"📁 {s['root']}"
    if s["kind"] == "file":
        who = f" — {s['factory']}" if s.get("factory") else ""
        return f"📱 من رابط المدير{who} — {s['drive']}"
    label = f" · {s['label']}" if s.get("label") else ""
    who = f" — {s['factory']}" if s.get("factory") else ""
    old = " — نسخة قديمة محفوظة جانباً" if s.get("old") else ""
    return f"🛡 {s['drive']}{label}{who}{old}"


def _key(s):
    """المصدر نفسه؟ — ملف الرابط يُعرف باسمه (ومجلده المفكوك مؤقت)."""
    return s["root"] + ("" if s["kind"] == "file" else s["mroot"])


class _Job(QtCore.QObject):
    """عملٌ في خيطٍ جانبي تصل نتيجته إلى خيط الواجهة."""
    done = QtCore.pyqtSignal(object, object)
    progress = QtCore.pyqtSignal(float, str)

    def __init__(self, fn, parent=None):
        super().__init__(parent)
        self.fn = fn
        self.finished = False

    def start(self, name="usb_restore"):
        def run():
            res = ex = None
            try:
                res = self.fn(self)
            except Exception as e:               # noqa: BLE001
                ex = e
            self.finished = True
            try:
                self.done.emit(res, ex)
            except RuntimeError:
                pass                             # أُغلقت النافذة قبل النتيجة
        threading.Thread(target=run, daemon=True, name=name).start()
        return self


class UsbRestoreDialog(QtWidgets.QDialog):
    def __init__(self, parent=None, relaunch=None, prefer=None):
        """`relaunch()`: يُغلق البرنامج ويفتحه (تختلف في شاشة الدخول)."""
        super().__init__(parent)
        self.relaunch = relaunch or default_relaunch
        self.prefer = prefer                     # جذر قرصٍ يُختار أولاً
        self.srcs, self.cmp = [], None
        self.busy = self.ready = False
        self._stop = False
        self._turn = 0
        self.setWindowTitle(TITLE)
        self.setLayoutDirection(QtCore.Qt.RightToLeft)
        self.resize(760, 620)
        lay = QtWidgets.QVBoxLayout(self)
        lay.setSpacing(10)
        t = QtWidgets.QLabel(INTRO)
        t.setWordWrap(True)
        lay.addWidget(t)

        row = QtWidgets.QHBoxLayout()
        self.box = QtWidgets.QComboBox()
        self.box.setMinimumWidth(240)
        self.box.currentIndexChanged.connect(self._source_changed)
        row.addWidget(self.box, 1)
        self.btn_refresh = kit.PushButton("↻ تحديث")
        self.btn_refresh.setToolTip("بعد وصل فلاشةٍ أو قرص")
        self.btn_refresh.clicked.connect(self.load)
        row.addWidget(self.btn_refresh)
        self.btn_folder = kit.PushButton("📁 اختيار مجلد…")
        self.btn_folder.setToolTip("إن كانت النسخة في مجلدٍ على هذا الجهاز أو "
                                   "على قرصٍ لم يظهر في القائمة")
        self.btn_folder.clicked.connect(self.pick_folder)
        row.addWidget(self.btn_folder)
        self.btn_file = kit.PushButton("📄 ملف من الرابط…")
        self.btn_file.setToolTip("الملف الذي نزّلته من «نسخة احتياطية» في رابط "
                                 "المدير — كما هو، بلا فكّ ضغط")
        self.btn_file.clicked.connect(self.pick_file)
        row.addWidget(self.btn_file)
        lay.addLayout(row)
        self.none = QtWidgets.QLabel(
            "لا توجد فلاشة عليها نسخة من البرنامج — صِلها بالجهاز ثم اضغط "
            "«تحديث»، أو اختر مجلد النسخة بيدك، أو الملف الذي نزّلته من رابط "
            "المدير.")
        self.none.setWordWrap(True)
        self.none.setStyleSheet("color:#b26a00")
        lay.addWidget(self.none)

        self.table = make_table()
        self.table.setMinimumHeight(150)
        self.table.currentCellChanged.connect(
            lambda r, _c, pr, _pc: self._snap_changed() if r != pr else None)
        lay.addWidget(self.table, 1)

        self.info = QtWidgets.QLabel("")
        self.info.setWordWrap(True)
        self.info.setTextFormat(QtCore.Qt.RichText)
        self.info.setMinimumHeight(118)
        self.info.setAlignment(QtCore.Qt.AlignTop | QtCore.Qt.AlignRight
                               | QtCore.Qt.AlignAbsolute)
        self.info.setStyleSheet(
            "QLabel{background:rgba(154,123,34,0.08);border:1px solid"
            " rgba(154,123,34,0.35);border-radius:8px;padding:10px}")
        lay.addWidget(self.info)
        self.go_on = QtWidgets.QCheckBox(CONTINUE)
        self.go_on.setToolTip(CONTINUE_TIP)
        self.go_on.setChecked(True)
        lay.addWidget(self.go_on)

        self.bar = QtWidgets.QProgressBar()
        self.bar.setRange(0, 100)
        self.bar.setTextVisible(True)
        lay.addWidget(self.bar)
        self.step = QtWidgets.QLabel("")
        self.step.setWordWrap(True)
        lay.addWidget(self.step)
        self.bar.hide()

        btns = QtWidgets.QHBoxLayout()
        self.btn_go = kit.PushButton("♻ استعد الآن")
        self.btn_go.setObjectName("primary")
        self.btn_go.setMinimumHeight(42)
        self.btn_go.clicked.connect(self.restore)
        btns.addWidget(self.btn_go, 1)
        self.btn_close = kit.PushButton("إغلاق")
        self.btn_close.setMinimumHeight(42)
        self.btn_close.clicked.connect(self._close_or_stop)
        btns.addWidget(self.btn_close)
        lay.addLayout(btns)
        for b in (self.btn_refresh, self.btn_folder, self.btn_file,
                  self.btn_close):
            b.setAutoDefault(False)
        self._show_sources([])
        self.info.setText("جارٍ البحث عن الفلاشات…")
        self.none.hide()
        QtCore.QTimer.singleShot(0, self.load)

    # ── المصادر ──
    def load(self):
        """يبحث عن الفلاشات في خيطٍ جانبي (قرصٌ بطيء لا يجمّد النافذة)."""
        if self.busy:
            return
        self.btn_refresh.setEnabled(False)
        job = self._job = _Job(lambda _j: ur.sources(), self)
        job.done.connect(self._loaded)
        job.start()

    def _loaded(self, srcs, ex):
        self.btn_refresh.setEnabled(not self.busy)
        # ما اختاره المستخدم بيده يبقى أول القائمة بعد التحديث
        mine = [s for s in self.srcs if s.get("picked")]
        have = {_key(s) for s in mine}
        self._show_sources(mine + [s for s in srcs or []
                                   if _key(s) not in have])

    def _show_sources(self, srcs, pick=None):
        self.srcs = list(srcs)
        self.box.blockSignals(True)
        self.box.clear()
        for s in self.srcs:
            self.box.addItem(source_text(s))
        want = 0
        if pick is not None:
            want = pick
        elif self.prefer:
            want = next((i for i, s in enumerate(self.srcs)
                         if s["root"] == self.prefer), 0)
        self.box.setCurrentIndex(want if self.srcs else -1)
        self.box.blockSignals(False)
        real = any(s["kind"] != "local" for s in self.srcs)
        self.none.setVisible(not real)
        self.box.setEnabled(bool(self.srcs))
        self._source_changed()

    def pick_folder(self):
        d = QtWidgets.QFileDialog.getExistingDirectory(
            self, "اختر الفلاشة أو مجلد النسخة")
        if d:
            self.use_folder(d)

    def pick_file(self):
        """ملف النسخة الذي نُزّل من رابط المدير (5.12.121)."""
        from pathlib import Path
        start = Path.home() / "Downloads"
        f, _k = QtWidgets.QFileDialog.getOpenFileName(
            self, "اختر ملف النسخة الذي نزّلته من رابط المدير",
            str(start if start.is_dir() else Path.home()),
            "ملف النسخة (*.zip)")
        if f:
            self.use_file(f)

    def use_file(self, f):
        s = ur.file_source(f)
        if s is None:
            err(self, "هذا الملف ليس نسخةً من رابط المدير، أو لم يكتمل تنزيله."
                      "\n\nنزّله من الرابط ← «نسخة احتياطية» مرةً أخرى، وانقله "
                      "كما هو بلا فكّ ضغط.")
            return False
        s["picked"] = True
        self._show_sources([s] + [x for x in self.srcs
                                  if _key(x) != _key(s)], pick=0)
        return True

    def use_folder(self, d):
        try:
            s = ur.resolve(d)
        except Exception as e:                   # noqa: BLE001
            err(self, f"تعذّرت قراءة المجلد: {e}")
            return False
        if s is None:
            err(self, "لا توجد بيانات البرنامج في هذا المجلد.\n\nاختر الفلاشة "
                      f"نفسها، أو مجلد «{um.ROOT_NAME}» الذي عليها.")
            return False
        s["picked"] = True
        srcs = [x for x in self.srcs if _key(x) != _key(s)]
        self._show_sources([s] + srcs, pick=0)
        return True

    def source(self):
        i = self.box.currentIndex()
        return self.srcs[i] if 0 <= i < len(self.srcs) else None

    def snap(self):
        s, r = self.source(), self.table.currentRow()
        return s["snaps"][r] if s and 0 <= r < len(s["snaps"]) else None

    def _source_changed(self, *_a):
        s = self.source()
        snaps = s["snaps"] if s else []
        self.table.blockSignals(True)
        fill(self.table, COLS, [
            (x["title"], _when_text(um._when(x["when"]) + ":00"),
             x["pc"] or "—") for x in snaps])
        fit_columns(self.table, [50, 28, 22])
        at = 0
        if s and s.get("pick"):
            at = next((i for i, x in enumerate(snaps)
                       if x["key"] == s["pick"]), 0)
        if snaps:
            self.table.setCurrentCell(at, 0)
        self.table.blockSignals(False)
        self._snap_changed()

    # ── المقارنة ──
    def _snap_changed(self):
        src, snap = self.source(), self.snap()
        self.cmp = None
        self._turn += 1
        turn = self._turn
        self.btn_go.setEnabled(False)
        can = False
        try:
            can = bool(src) and ur.can_continue(src)
        except Exception:
            pass
        self.go_on.setVisible(can)
        if not snap:
            self.info.setText("" if self.srcs else
                              "صِل الفلاشة التي نسخت عليها من جهازك الآخر.")
            return
        self.info.setText("جارٍ قراءة النسخة ومقارنتها بهذا الجهاز…")
        job = self._cmp_job = _Job(lambda _j: ur.compare(src, snap), self)
        job.done.connect(lambda r, ex: self._compared(turn, r, ex))
        job.start("usb_restore_compare")

    def _compared(self, turn, res, ex):
        if turn != self._turn or self.busy:
            return
        if ex or not res:
            self.info.setText("<span style='color:#b3261e'>تعذّرت قراءة هذه "
                              f"النسخة: {ex}</span>")
            return
        self.cmp = res
        self.info.setText(self._compare_html(res))
        self.btn_go.setEnabled(not res["version"]
                               and bool(res["there"]["dbs"]))

    def _compare_html(self, c):
        h, t = c["here"], c["there"]

        def line(name, x):
            return (f"<b>{name}</b> {x['entries']:,} قيداً · آخر عمل "
                    f"{_when_text(x['last'])}")
        out = [line("في النسخة:", t),
               "<b>على هذا الجهاز:</b> لا بيانات بعد (جهازٌ جديد)"
               if c["empty"] else line("على هذا الجهاز:", h)]
        red = "<span style='color:#b3261e'>{}</span>"
        if c["version"]:
            out.append(red.format(
                f"هذه النسخة من إصدارٍ أحدث ({c['version']}) — ثبّت آخر إصدارٍ "
                "من البرنامج على هذا الجهاز ثم أعد الاستعادة."))
        elif c["empty"]:
            out.append("<span style='color:#1b7f3b'>جاهزة للاستعادة ✓</span>")
        elif c["only_here"]:
            out.append(red.format(
                f"⚠ على هذا الجهاز {c['only_here']:,} عمليةً ليست في النسخة: "
                "لن تظهر بعد الاستعادة (وتبقى محفوظةً على هذا الجهاز)."))
        else:
            out.append("<span style='color:#1b7f3b'>كل ما على هذا الجهاز "
                       "موجودٌ في النسخة ✓</span>")
        if c["einvoice"]:
            out.append(red.format(
                "⚠ على هذا الجهاز فواتير أُرسلت للهيئة أحدث من هذه النسخة."))
        return "<br>".join(out)

    # ── الاستعادة ──
    def _question(self, src, snap, c):
        what = f"{snap['title']} — {_when_text(um._when(snap['when']) + ':00')}"
        q = [f"استعادة: {what}؟", ""]
        if c["einvoice"]:
            q += ["⚠ على هذا الجهاز فواتير إلكترونية أُرسلت للهيئة بعد هذه "
                  f"النسخة (العدّاد هنا {c['einvoice'][0]}، وفيها "
                  f"{c['einvoice'][1] or 'لا شيء'}). الرجوع عنها يُصدر فواتير "
                  "جديدة بأرقامٍ أُبلغت بها الهيئة — وهذا مخالف. راجع محاسبك "
                  "أولاً.", ""]
        if c["only_here"]:
            q += [f"⚠ {c['only_here']:,} عمليةً أُدخلت على هذا الجهاز وليست في "
                  "النسخة لن تظهر بعد الاستعادة. لا يمكن دمج عمل الجهازين معاً.",
                  ""]
        q += ["• تحلّ بيانات النسخة محل بيانات هذا الجهاز كاملة.",
              "• بيانات هذا الجهاز الآن لا تُحذف: تُحفظ جانباً، وتجدها في هذه "
              "القائمة نفسها إن أردت التراجع.",
              "• يُغلق البرنامج ويُفتح وحده."]
        return "\n".join(q)

    def restore(self):
        src, snap, c = self.source(), self.snap(), self.cmp
        if self.busy or not (src and snap and c):
            return False
        if not c["empty"] and not ask(self, self._question(src, snap, c),
                                      "استعادة البيانات"):
            return False
        adopt = self.go_on.isChecked()
        self._stop = False
        self._set_busy(True)

        def work(job):
            def say(p, text):
                if self._stop:
                    raise ur.RestoreError("أُلغيت الاستعادة — لم يتغيّر شيء في "
                                          "بيانات هذا الجهاز")
                job.progress.emit(float(p), text)
            return ur.prepare(src, snap, adopt=adopt, on_progress=say)

        job = self._restore_job = _Job(work, self)
        job.progress.connect(self._progress)
        job.done.connect(self._prepared)
        job.start()
        return True

    def _progress(self, p, text):
        self.bar.setValue(int(p * 100))
        self.step.setText(text)

    def _set_busy(self, on):
        self.busy = on
        self.bar.setVisible(on)
        self.step.setText("")
        self.bar.setValue(0)
        for w in (self.box, self.btn_refresh, self.btn_folder, self.btn_file,
                  self.table, self.go_on, self.btn_go):
            w.setEnabled(not on)
        self.btn_close.setText("إلغاء" if on else "إغلاق")

    def _prepared(self, res, ex):
        if ex:
            self._set_busy(False)
            self.btn_go.setEnabled(bool(self.cmp))
            err(self, str(ex))
            return
        um.stop_worker()                 # لا نسخ من البيانات القديمة بعد الآن
        self.ready = True
        self.btn_close.setEnabled(False)
        self.bar.setValue(100)
        self.step.setText("✔ جُهّزت البيانات وفُحصت — يُعاد فتح البرنامج الآن…")
        QtCore.QTimer.singleShot(1200, self._leave)

    def _leave(self):
        self.busy = False
        self.accept()
        self.relaunch()

    def _close_or_stop(self):
        if self.busy:
            self._stop = True
            self.step.setText("جارٍ الإلغاء…")
            return
        self.reject()

    def reject(self):
        if self.busy:                    # لا تُغلق والنسخ جارٍ: «إلغاء» أولاً
            return
        self._turn += 1
        super().reject()


def default_relaunch():
    """من داخل النظام: نافذته تُغلق إغلاقها العادي ثم يُفتح من جديد."""
    app = QtWidgets.QApplication.instance()
    for w in (app.topLevelWidgets() if app else []):
        if callable(getattr(w, "_restart_app", None)):
            w._restart_app(resume=False)
            return
    gate_relaunch()


def gate_relaunch():
    """من شاشة الدخول: لا نافذة نظامٍ بعد — خروجٌ ثم فتح."""
    import os
    from ui.main_window import spawn_again
    try:
        spawn_again()
    except Exception as e:                       # noqa: BLE001
        err(None, f"أغلق البرنامج وافتحه من جديد لتظهر البيانات.\n{e}")
        return
    threading.Timer(6.0, lambda: os._exit(0)).start()
    QtWidgets.QApplication.quit()


def open_dialog(parent=None, relaunch=None, prefer=None):
    dlg = UsbRestoreDialog(parent, relaunch=relaunch, prefer=prefer)
    dlg.exec_()
    return dlg
