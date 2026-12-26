# -*- coding: utf-8 -*-
"""نافذة «فحص · تفعيل» الصغيرة (5.12.99) — تُفتح بالنقر ثلاث مرات على اسم
الحساب في الشريط السفلي، لا من زرٍّ ظاهر.

طلب صاحب المحل: لا زرّ ولا نصّ يدلّ على الرابط في الشاشات؛ ولونُ اسم الحساب
وحده يقول حاله (أخضر يعمل · أحمر منقطع). وهذه النافذة زرّان فقط، **يعملان
وحدهما** حين تُفتح: التفعيل ثم الفحص — وما يُصلَح بلا إذنٍ يُصلَح وحده، وما
يحتاج إذن ويندوز أو حساب Tailscale يظهر له زرٌّ واحد. و«⋯» يفتح الإعدادات
كاملة (الرمز · النوع · رابط جديد) — `ui.models_link_dialog`.
"""
import threading

from PyQt5 import QtCore, QtGui, QtWidgets

from ui import kit

OK_CSS = "color:#0F5A24;font-weight:bold;font-size:15px;"
BAD_CSS = "color:#9A1414;font-weight:bold;font-size:15px;"
WAIT_CSS = "color:#776b5e;font-size:14px;"


SHARE_TEXT = "المدير العام يفتح هذا الرابط من جهازه"


def share_box(user):
    """5.12.108: خيارٌ ظاهر — أيصل عنوان الرابط إلى المدير العام (شاشة
    الحسابات عنده)؟ يُحفظ عند التفعيل، وإلغاؤه يحذفه من هناك. None للمدير
    العام نفسه (رابطه معه) وللحساب المحلي بلا هوية."""
    from services import link_share, tenant_db
    user = user or {}
    if user.get("is_super") or user.get("role") == "super_admin" \
            or not tenant_db.active_tenant():
        return None
    from database.database import db
    try:
        with db(readonly=True) as conn:
            on = link_share.choice(conn)
    except Exception:                                       # noqa: BLE001
        on = None
    box = kit.CheckBox(SHARE_TEXT)
    box.setToolTip("يصل عنوان الرابط وحده إلى شاشة «الحسابات» عند المدير العام"
                   " فيتابع هذا الحساب من جهازه — وأزل العلامة لإيقاف ذلك")
    box.setChecked(on is not False)
    box.toggled.connect(lambda on_: link_share.set_shared(
        on_, user.get("username")))
    return box


def save_share(box, user):
    """بعد «تفعيل»: ما في الخيار الظاهر هو المختار."""
    if box is None:
        return
    try:
        from services import link_share
        link_share.set_shared(box.isChecked(), (user or {}).get("username"))
        link_share.kick()
    except Exception:                                       # noqa: BLE001
        pass


class LinkQuickDialog(QtWidgets.QDialog):
    """زرّان: «فحص» و«تفعيل» — ويعملان وحدهما عند الفتح."""

    def __init__(self, parent, user, auto=True):
        super().__init__(parent)
        self.user = user or {}
        self.setWindowTitle("فحص · تفعيل")
        self.setLayoutDirection(QtCore.Qt.RightToLeft)
        self.setMinimumWidth(360)
        lay = QtWidgets.QVBoxLayout(self)
        lay.setContentsMargins(18, 16, 18, 14)
        lay.setSpacing(12)
        row = QtWidgets.QHBoxLayout()
        self.btn_check = kit.PushButton("🔎 فحص")
        self.btn_on = kit.PushButton("✔ تفعيل")
        for b in (self.btn_check, self.btn_on):
            b.setMinimumHeight(40)
            row.addWidget(b, 1)
        self.btn_more = kit.PushButton("⋯")
        self.btn_more.setFixedWidth(40)
        self.btn_more.setMinimumHeight(40)
        row.addWidget(self.btn_more)
        lay.addLayout(row)
        self.state = QtWidgets.QLabel("")
        self.state.setWordWrap(True)
        self.state.setAlignment(QtCore.Qt.AlignCenter)
        lay.addWidget(self.state)
        self.btn_fix = kit.PushButton("")
        self.btn_fix.hide()
        lay.addWidget(self.btn_fix)
        self.share = share_box(self.user)
        if self.share is not None:
            lay.addWidget(self.share)
        self.btn_check.clicked.connect(lambda *_: self.check())
        self.btn_on.clicked.connect(lambda *_: self.activate())
        self.btn_more.clicked.connect(lambda *_: self.open_full())
        self.btn_fix.clicked.connect(lambda *_: self._run_fix())
        self._job = None
        self._fix = None
        self._reactivated = False
        self._timer = QtCore.QTimer(self)
        self._timer.setInterval(120)
        self._timer.timeout.connect(self._poll)
        if auto:
            QtCore.QTimer.singleShot(150, self.auto)

    # ── التشغيل التلقائي: تفعيلٌ ثم فحص ──
    def auto(self):
        self.activate(then=self.check)

    def activate(self, then=None):
        from services import models_web as mw
        uname = self.user.get("username")
        self._run(lambda: mw.activate(uname),
                  lambda res: self._activated(res, then))

    def _activated(self, res, then):
        save_share(self.share, self.user)
        self._kick_keeper()
        if res.get("ok"):
            self._say(True, "✔ مفعّل")
        else:
            self._say(False, "✘ " + (res.get("message") or "تعذّر التفعيل"))
            for key in ("enable_url", "login_url"):
                if res.get(key):
                    self._offer("🔑 فتح صفحة الموافقة", ("url", res[key]))
                    break
        if callable(then):
            then()

    def check(self):
        from services import models_web as mw
        self._run(mw.diagnose, self._checked)

    def _checked(self, items):
        from ui.models_link_dialog import ModelsLinkDialog
        ok, _head = ModelsLinkDialog.verdict(items or [])
        fixes = {it["fix"]: it for it in items or []
                 if it.get("fix") and it.get("ok") is not True}
        if ok:
            self._say(True, "✔ يعمل")
            self.btn_fix.hide()
        else:
            bad = [i for i in items if i.get("ok") is False]
            self._say(False, "✘ " + (bad[0]["title"] if bad else "منقطع"))
            # إصلاحٌ بلا إذن: إعادة التفعيل وحدها — مرةً واحدة
            if "activate" in fixes and not self._reactivated:
                self._reactivated = True
                return self.activate(then=self.check)
            if "firewall" in fixes:
                self._offer("🛡 سماح", ("firewall", None))
            elif "ts_login" in fixes or "ts_install" in fixes:
                it = fixes.get("ts_login") or fixes.get("ts_install")
                self._offer("🔑 Tailscale", ("url", it.get("url")
                                            or "https://tailscale.com/download"))
        self._kick_keeper()

    # ── أدوات ──
    def _say(self, ok, text):
        self.state.setStyleSheet(OK_CSS if ok else BAD_CSS)
        self.state.setText(text)

    def _offer(self, text, fix):
        self._fix = fix
        self.btn_fix.setText(text)
        self.btn_fix.show()

    def _run_fix(self):
        kind, arg = self._fix or (None, None)
        if kind == "firewall":
            from services import models_web as mw
            mw.firewall_allow()
            QtCore.QTimer.singleShot(4000, self.check)
        elif kind == "url" and arg:
            QtGui.QDesktopServices.openUrl(QtCore.QUrl(arg))
        self.btn_fix.hide()

    def _kick_keeper(self):
        """الحارس يعيد فحص الطريق الآن — فيتلوّن اسم الحساب بالحال الجديد."""
        try:
            from services import link_keeper
            threading.Thread(target=lambda: link_keeper.check_route(
                fix=True), daemon=True).start()
        except Exception:                                   # noqa: BLE001
            pass

    def open_full(self):
        from ui.models_link_dialog import ModelsLinkDialog
        ModelsLinkDialog(self, self.user).exec_()

    def _run(self, fn, done):
        if self._job is not None:
            return
        box = {}

        def work():
            try:
                box["res"] = fn()
            except Exception as e:                          # noqa: BLE001
                box["err"] = e
        for b in (self.btn_check, self.btn_on):
            b.setEnabled(False)
        self.state.setStyleSheet(WAIT_CSS)
        self.state.setText("…")
        self._job = (threading.Thread(target=work, daemon=True), box, done)
        self._job[0].start()
        self._timer.start()

    def _poll(self):
        if self._job is None or self._job[0].is_alive():
            return
        _t, box, done = self._job
        self._job = None
        self._timer.stop()
        for b in (self.btn_check, self.btn_on):
            b.setEnabled(True)
        if "err" in box:
            self._say(False, f"✘ {box['err']}")
            return
        done(box.get("res") if box.get("res") is not None else {})

    def closeEvent(self, e):
        self._timer.stop()
        super().closeEvent(e)


class TripleClick(QtCore.QObject):
    """ثلاث نقرات متتالية (خلال `GAP` ملّي ثانية بين كل نقرتين) على عنصرٍ ⇒ `fn`."""

    GAP = 600

    def __init__(self, widget, fn):
        super().__init__(widget)
        self._fn = fn
        self._n = 0
        self._last = QtCore.QElapsedTimer()
        widget.installEventFilter(self)

    def eventFilter(self, obj, ev):
        t = ev.type()
        if t in (QtCore.QEvent.MouseButtonPress,
                 QtCore.QEvent.MouseButtonDblClick) \
                and ev.button() == QtCore.Qt.LeftButton:
            if self._last.isValid() and self._last.elapsed() <= self.GAP:
                self._n += 1
            else:
                self._n = 1
            self._last.restart()
            if self._n >= 3:
                self._n = 0
                QtCore.QTimer.singleShot(0, self._fn)
        return False
