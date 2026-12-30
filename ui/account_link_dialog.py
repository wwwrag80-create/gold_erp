# -*- coding: utf-8 -*-
"""رابط المدير لحسابٍ من «الحسابات» (5.12.108) — ينسخه المدير العام ويفتحه
من جهازه أو جواله.

تُفتح وحدها بعد «➕ إنشاء الحساب»، ومن زر «🔗 رابط المدير لهذا الحساب» في أي
وقت. الرابط يولد على جهاز الحساب (`services.link_share`) — فقبل تفعيله هناك
تقول النافذة ما يُفعل، ثم **يظهر الرابط فيها وحده** حين يصل. ولا يُعرض رابطٌ
لا وجود له، وبجانب كل رابطٍ حاله الآن: يعمل، أو جهازه لا يردّ.
"""
import threading

from PyQt5 import QtCore, QtGui, QtWidgets

from ui import kit

OK_CSS = "color:#1E6B33;font-weight:bold;"
OFF_CSS = "color:#8B5E1E;font-weight:bold;"
WAIT_CSS = "color:#776b5e;"
AGAIN = 20_000                       # ملّي ثانية بين كل سؤالين ما لم يصل رابط

STEPS = (
    "<b>لم يصل رابط هذا الحساب بعد.</b> الرابط يولد على جهاز الحساب نفسه، "
    "ويظهر هنا وحده بعد تفعيله هناك — مرةً واحدة:<br>"
    "١. ادخل بهذا الحساب على جهازه (وعليه برنامج Tailscale متصلاً).<br>"
    "٢. انقر <b>اسم الحساب</b> في أسفل الشاشة ثلاث مرات ← «تفعيل»، واترك "
    "علامة «المدير العام يفتح هذا الرابط من جهازه».<br>"
    "٣. افتح هنا «🔗 رابط المدير لهذا الحساب» وانسخه.")
NEED_SQL = (
    "يلزم مرةً واحدة تحديث دوال الخادم: افتح Supabase ← SQL Editor ← New query،"
    " والصق ملف <b>admin_rpc.sql</b> كاملاً ثم اضغط RUN — وبعدها تصل روابط "
    "الحسابات إلى هنا.")


def sql_text():
    """نصّ `cloud/admin_rpc.sql` المرفق بالبرنامج — أو "" إن كان أقدم."""
    from pathlib import Path
    from services.cloud_auth import RPC_EXPECTED
    try:
        t = (Path(__file__).resolve().parents[1] / "cloud" / "admin_rpc.sql"
             ).read_text(encoding="utf-8")
    except Exception:                                  # noqa: BLE001
        return ""
    return t if f"SELECT '{RPC_EXPECTED}'::TEXT" in t else ""


def when_text(at):
    """«2026-12-26 18:40» بتوقيت هذا الجهاز من وقت الخادم — أو ""."""
    import datetime as dt
    try:
        d = dt.datetime.fromisoformat(str(at).replace("Z", "+00:00"))
        return f"{d.astimezone() if d.tzinfo else d:%Y-%m-%d %H:%M}"
    except Exception:                                  # noqa: BLE001
        return ""


class AccountLinkDialog(QtWidgets.QDialog):
    """`fetch()` ← (روابط الحساب، هل دوال الخادم قديمة؟) — تُنادى في خيط."""

    def __init__(self, parent, name, fetch, head="", links=None,
                 need_sql=False, probe=None, cloud=True, on_cloud=None):
        super().__init__(parent)
        from services import link_share
        self._fetch, self._probe = fetch, probe or link_share.is_live
        self._job, self._rows, self.links = None, [], []
        self._cloud, self._on_cloud = bool(cloud), on_cloud
        self.setWindowTitle(f"رابط المدير — «{name}»")
        self.setLayoutDirection(QtCore.Qt.RightToLeft)
        self.setMinimumWidth(620)
        lay = QtWidgets.QVBoxLayout(self)
        lay.setContentsMargins(18, 16, 18, 14)
        lay.setSpacing(10)
        if head:
            h = QtWidgets.QLabel(head)
            h.setWordWrap(True)
            h.setTextInteractionFlags(QtCore.Qt.TextSelectableByMouse)
            lay.addWidget(h)
        self.box = QtWidgets.QVBoxLayout()
        self.box.setSpacing(8)
        lay.addLayout(self.box)
        self.note = QtWidgets.QLabel("")
        self.note.setWordWrap(True)
        self.note.setTextFormat(QtCore.Qt.RichText)
        lay.addWidget(self.note)
        # 5.12.141: لكل حسابٍ على حدة: نسخةٌ سحابية، أو مباشرٌ كالعادة
        self.cloud = kit.CheckBox(
            "☁ نسخة سحابية لهذا الحساب: يُفتح رابطه وجهازه مطفأ")
        self.cloud.setChecked(self._cloud)
        self.cloud.setToolTip(
            "بلا هذه العلامة يعمل الرابط مباشرةً من جهاز الحساب وحده، ولا"
            " يُرفع له شيء إلى السحابة ولا يأخذ من مساحتها")
        self.cloud.toggled.connect(self._cloud_toggled)
        self.cloud_note = QtWidgets.QLabel("")
        self.cloud_note.setObjectName("cardSub")
        self.cloud_note.setWordWrap(True)
        self.cloud_note.hide()
        if on_cloud is None:
            self.cloud.hide()
        lay.addWidget(self.cloud)
        lay.addWidget(self.cloud_note)
        lay.addStretch(1)
        row = QtWidgets.QHBoxLayout()
        self.btn_again = kit.PushButton("↻ تحديث")
        self.btn_again.clicked.connect(lambda *_: self.refresh())
        self.btn_sql = kit.PushButton("📋 نسخ ملف admin_rpc.sql")
        self.btn_sql.clicked.connect(lambda *_: self.copy_sql())
        self.btn_sql.hide()
        close = kit.PushButton("إغلاق")
        close.setObjectName("ghost")
        close.clicked.connect(self.accept)
        row.addWidget(self.btn_again)
        row.addWidget(self.btn_sql)
        row.addStretch(1)
        row.addWidget(close)
        lay.addLayout(row)
        self._timer = QtCore.QTimer(self)
        self._timer.setInterval(150)
        self._timer.timeout.connect(self._poll)
        self._again = QtCore.QTimer(self)
        self._again.setSingleShot(True)
        self._again.timeout.connect(self.refresh)
        self.show_links(links or [], need_sql)

    def _cloud_toggled(self, on):
        try:
            self._on_cloud(on)
        except Exception as e:                         # noqa: BLE001
            self.cloud.blockSignals(True)
            self.cloud.setChecked(not on)
            self.cloud.blockSignals(False)
            from ui.widgets.common import err
            err(self, e)
            return
        self._cloud = on
        self.cloud_note.setText(
            "✔ حُفظ — تبدأ نسخته السحابية بعد دخوله التالي." if on else
            "✔ حُفظ — رابطه مباشرٌ وحده، وتُحذف نسخته السحابية بعد دخوله"
            " التالي.")
        self.cloud_note.show()
        self.adjustSize()

    # ── العرض ──
    def show_links(self, links, need_sql=False):
        self.links = links
        while self.box.count():
            w = self.box.takeAt(0).widget()
            if w is not None:
                w.setParent(None)
                w.deleteLater()
        self._rows = []
        for x in links:
            self._add_row(x)
        self.note.setText("" if links else NEED_SQL if need_sql else STEPS)
        self.note.setVisible(not links)
        self.btn_sql.setVisible(bool(need_sql and not links and sql_text()))
        if links:
            self._again.stop()
            self._check_live()
        else:
            self._again.start(AGAIN)
        self.adjustSize()

    def _add_row(self, x):
        w = QtWidgets.QWidget()
        g = QtWidgets.QGridLayout(w)
        g.setContentsMargins(0, 0, 0, 0)
        g.setVerticalSpacing(4)
        where = " · ".join(t for t in (
            f"جهاز: {x['device']}" if x.get("device") else "",
            "على هذا الجهاز" if x.get("local") else "",
            f"آخر تأكيد {when_text(x.get('at'))}"
            if when_text(x.get("at")) else "",
            "يُفتح على الأجهزة التي عليها Tailscale بالحساب نفسه"
            if x.get("mode") == "serve" else "") if t)
        cap = QtWidgets.QLabel(where or "رابط المدير")
        cap.setObjectName("cardSub")
        cap.setWordWrap(True)
        # 5.12.136: يُعرض ويُنسخ رابط الحساب نفسه لا يتغيّر. و«فتح» من هنا
        # يفتح جهازه، أو آخر نسخةٍ منه وهو مطفأ
        from services.link_cloud import share_url
        link, near = x["url"], x.get("mode") == "serve"
        url = kit.LineEdit()
        url.setReadOnly(True)
        url.setText(link)
        url.setCursorPosition(0)
        url.setLayoutDirection(QtCore.Qt.LeftToRight)
        url.setAlignment(QtCore.Qt.AlignLeft)
        b_copy = kit.PushButton("📋 نسخ الرابط")
        b_copy.setObjectName("homeBtn")
        b_open = kit.PushButton("🌐 فتح")
        state = QtWidgets.QLabel("")
        b_copy.clicked.connect(lambda *_: self.copy(link, b_copy))
        b_open.clicked.connect(lambda *_: QtGui.QDesktopServices.openUrl(
            QtCore.QUrl(share_url(link, near) if self._cloud else link)))
        g.addWidget(cap, 0, 0, 1, 3)
        g.addWidget(url, 1, 0)
        g.addWidget(b_copy, 1, 1)
        g.addWidget(b_open, 1, 2)
        g.addWidget(state, 2, 0, 1, 3)
        g.setColumnStretch(0, 1)
        self.box.addWidget(w)
        self._rows.append({"url": url, "copy": b_copy, "state": state})

    def copy(self, url, btn):
        QtWidgets.QApplication.clipboard().setText(url)
        btn.setText("✔ نُسخ")
        QtCore.QTimer.singleShot(1500, lambda: self._unmark(btn))

    @staticmethod
    def _unmark(btn):
        try:
            btn.setText("📋 نسخ الرابط")
        except RuntimeError:             # أُغلقت النافذة قبلها
            pass

    def copy_sql(self):
        QtWidgets.QApplication.clipboard().setText(sql_text())
        self.btn_sql.setText("✔ نُسخ — الصقه في SQL Editor")

    # ── السؤال في الخلفية ──
    def refresh(self):
        self._run(self._fetch, lambda r: self.show_links(*r))

    def _check_live(self):
        urls = [x["url"] for x in self.links]
        for r in self._rows:
            r["state"].setStyleSheet(WAIT_CSS)
            r["state"].setText("…")

        def ask():
            return [self._probe(u) for u in urls]
        self._run(ask, self._live)

    def _live(self, res):
        for r, ok in zip(self._rows, res):
            css, text = {
                True: (OK_CSS, "✔ يعمل الآن"),
                False: (OFF_CSS, "✘ أُوقف هذا الرابط على جهاز الحساب"),
            }.get(ok, (OFF_CSS, "لا يردّ الآن — جهاز الحساب مطفأ أو بلا "
                                "إنترنت" + ("؛ والرابط يفتح آخر نسخةٍ سحابية"
                                            " منه" if self._cloud else "")))
            r["state"].setStyleSheet(css)
            r["state"].setText(text)

    def _run(self, fn, done):
        if self._job is not None:
            return
        box = {}

        def work():
            try:
                box["res"] = fn()
            except Exception as e:                     # noqa: BLE001
                box["err"] = e
        t = threading.Thread(target=work, daemon=True)
        self._job = (t, box, done)
        self.btn_again.setEnabled(False)
        t.start()
        self._timer.start()

    def _poll(self):
        if self._job is None or self._job[0].is_alive():
            return
        _t, box, done = self._job
        self._job = None
        self._timer.stop()
        self.btn_again.setEnabled(True)
        if "err" in box:
            if not self.links:                 # يُسأل من جديد وحده
                self._again.start(AGAIN)
            return
        done(box["res"])

    def done(self, r):
        self._timer.stop()
        self._again.stop()
        super().done(r)
