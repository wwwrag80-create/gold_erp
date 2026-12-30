# -*- coding: utf-8 -*-
"""نافذتا رمز شاشة «الحسابات والإيقاف» (5.12.143): الدخول به، وتغييره.

الخطأ يُقال داخل النافذة نفسها — فلا نافذةٌ فوق نافذة."""
from PyQt5 import QtCore, QtWidgets

from services import screen_code
from ui import kit


class _Base(QtWidgets.QDialog):
    def __init__(self, parent, title, user):
        super().__init__(parent)
        self.user = user
        self.setWindowTitle(title)
        self.setLayoutDirection(QtCore.Qt.RightToLeft)
        self.setMinimumWidth(400)
        self.lay = QtWidgets.QVBoxLayout(self)
        self.lay.setContentsMargins(18, 16, 18, 14)
        self.lay.setSpacing(10)
        self.head = QtWidgets.QLabel("")
        self.head.setWordWrap(True)
        self.lay.addWidget(self.head)
        self.form = QtWidgets.QFormLayout()
        self.form.setVerticalSpacing(10)
        self.lay.addLayout(self.form)
        self.bad = QtWidgets.QLabel("")
        self.bad.setWordWrap(True)
        self.bad.setStyleSheet("color:#a4262c;font-weight:bold;")
        self.bad.hide()
        self.lay.addWidget(self.bad)

    def _field(self, label):
        e = kit.LineEdit()
        e.setEchoMode(QtWidgets.QLineEdit.Password)
        e.setMinimumWidth(210)
        e.returnPressed.connect(self._enter)
        self.form.addRow(label, e)
        return e

    def _buttons(self, ok_text, extra=None):
        self.b_ok = kit.PushButton(ok_text)
        self.b_ok.setObjectName("homeBtn")
        self.b_ok.setAutoDefault(False)
        self.b_ok.clicked.connect(lambda *_: self.go())
        b_no = kit.PushButton("إلغاء")
        b_no.setAutoDefault(False)
        b_no.clicked.connect(lambda *_: self.reject())
        row = QtWidgets.QHBoxLayout()
        row.addWidget(self.b_ok)
        row.addWidget(b_no)
        row.addStretch(1)
        if extra is not None:
            extra.setObjectName("ghost")
            extra.setAutoDefault(False)
            row.addWidget(extra)
        self.lay.addLayout(row)

    def _enter(self):
        """Enter ينزل إلى الخانة التالية، ومن آخرها ينفّذ."""
        fields = [self.form.itemAt(i, QtWidgets.QFormLayout.FieldRole).widget()
                  for i in range(self.form.rowCount())]
        cur = self.focusWidget()
        nxt = fields[fields.index(cur) + 1:] if cur in fields else []
        if nxt:
            nxt[0].setFocus()
        else:
            self.go()

    def say(self, text):
        self.bad.setText(str(text))
        self.bad.setVisible(bool(text))

    def go(self):
        self.say("")
        try:
            QtWidgets.QApplication.setOverrideCursor(QtCore.Qt.WaitCursor)
            try:
                self.run()
            finally:
                QtWidgets.QApplication.restoreOverrideCursor()
        except Exception as e:                       # noqa: BLE001
            self.say(e)


class AccessDialog(_Base):
    """فتح الشاشة: برمزها إن وُضع، وإلا بكلمة مرور الحساب.
    `password_ok(user, plain)` تتحقق من كلمة المرور."""

    def __init__(self, parent, user, password_ok):
        super().__init__(parent, "الإدارة العليا", user)
        self.password_ok = password_ok
        self.forgot = False
        self.edit = self._field("الرمز:")
        self.b_forgot = kit.PushButton("نسيت الرمز؟")
        self.b_forgot.clicked.connect(lambda *_: self.use_password(True))
        self._buttons("فتح", self.b_forgot)
        if screen_code.is_set(user):
            self._ask("أدخل رمز هذه الشاشة للمتابعة:", "الرمز:")
        else:
            self.use_password(False)

    def _ask(self, line, label):
        self.head.setText("هذه الشاشة تدير النظام السحابي وكل المشتركين.\n"
                          + line)
        self.form.labelForField(self.edit).setText(label)
        self.edit.clear()
        self.edit.setFocus()

    def use_password(self, forgot):
        self.forgot = bool(forgot)
        self.b_forgot.hide()
        self.say("")
        self._ask(f"أدخل كلمة مرور حسابك ({self.user}) للمتابعة"
                  + (" — ثم ضع رمزاً جديداً:" if forgot else ":"),
                  "كلمة المرور:")

    def run(self):
        text = self.edit.text()
        if not text.strip():
            raise ValueError("اكتب كلمة المرور" if self.b_forgot.isHidden()
                             else "اكتب الرمز")
        screen_code.guard(self.user)
        by_code = screen_code.is_set(self.user) and not self.forgot
        ok = (screen_code.check(self.user, text) if by_code
              else self.password_ok(self.user, text))
        screen_code.attempt(self.user, ok)
        if ok:
            return self.accept()
        self.edit.selectAll()
        self.edit.setFocus()
        screen_code.guard(self.user)           # الخامسة: تُقال الوقفة
        raise ValueError("الرمز غير صحيح" if by_code
                         else "كلمة المرور غير صحيحة")


class CodeDialog(_Base):
    """«🔑 تغيير رمز الشاشة»: الحالي (أو كلمة مرور الحساب) ثم الجديد مرتين.
    `verified`: ثبتت هويته للتوّ بكلمة المرور (نسي الرمز) — لا تُسأل ثانيةً."""

    def __init__(self, parent, user, password_ok, verified=False):
        super().__init__(parent, "🔑 رمز شاشة «الحسابات والإيقاف»", user)
        self.password_ok = password_ok
        had = screen_code.is_set(user)
        self.head.setText(
            "الرمز الذي تُفتح به هذه الشاشة وحدها — على هذا الجهاز. ولا"
            " يغيّر كلمة مرور دخولك إلى النظام.")
        self.cur = None if verified else self._field(
            "الرمز الحالي أو كلمة المرور:" if had else "كلمة مرور حسابك:")
        self.new = self._field("الرمز الجديد:")
        self.new.setPlaceholderText(f"{screen_code.MIN} أرقام أو أحرف فأكثر")
        self.again = self._field("تأكيد الرمز الجديد:")
        self.b_off = kit.PushButton("إلغاء الرمز")
        self.b_off.setToolTip("تعود الشاشة تُفتح بكلمة مرور حسابك كما كانت")
        self.b_off.clicked.connect(lambda *_: self.turn_off())
        self._buttons("حفظ الرمز", self.b_off)
        self.b_off.setVisible(had)
        self.done_text = ""

    def _verify(self):
        if self.cur is None:
            return
        text = self.cur.text()
        if not text.strip():
            self.cur.setFocus()
            raise ValueError("اكتب الرمز الحالي أو كلمة مرور حسابك أولاً")
        screen_code.guard(self.user)
        ok = screen_code.check(self.user, text) \
            or self.password_ok(self.user, text)
        screen_code.attempt(self.user, ok)
        if not ok:
            self.cur.selectAll()
            self.cur.setFocus()
            screen_code.guard(self.user)
            raise ValueError("الرمز الحالي أو كلمة المرور غير صحيحة")

    def run(self):
        new = screen_code.clean(self.new.text())
        if len(new) < screen_code.MIN:
            self.new.setFocus()
            raise ValueError(f"الرمز الجديد {screen_code.MIN} أرقامٍ أو أحرفٍ"
                             " على الأقل")
        if new != screen_code.clean(self.again.text()):
            self.again.setFocus()
            raise ValueError("الرمز الجديد وتأكيده غير متطابقين")
        self._verify()
        screen_code.set_code(self.user, new)
        self.done_text = "حُفظ الرمز الجديد — تُفتح به هذه الشاشة من الآن"
        self.accept()

    def turn_off(self):
        self.say("")
        try:
            self._verify()
            screen_code.clear(self.user)
        except Exception as e:                       # noqa: BLE001
            return self.say(e)
        self.done_text = "أُلغي الرمز — تُفتح الشاشة بكلمة مرور حسابك"
        self.accept()
