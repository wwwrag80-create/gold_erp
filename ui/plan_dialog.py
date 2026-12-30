# -*- coding: utf-8 -*-
"""نافذة خطة الحساب — للمدير العام (5.2.1).

نوع النظام (مصنع · محلات · عميل) ← فتُحدَّد شاشاته الافتراضية، ثم يُعدَّل
ما يظهر منها بعلامة، ومدة الاشتراك (آخر يوم)، وعدد الأجهزة المسموح.
"""
import datetime as _dt

from PyQt5 import QtCore, QtWidgets

from services import plan
from ui import kit

# اسم الشاشة أو القسم — نصّ الصف يحمل معه عدد الأقسام المختارة
NAME_ROLE = QtCore.Qt.UserRole + 1

_NOTES = {
    # 5.12.143: لكل نوعٍ شاشاته وطريقة بيعه (`plan.PRESETS` · `free_sets`)
    plan.FACTORY: "شامل: كل الشاشات مع الورشة والوارد. والطقم يدخل الخزنة "
                  "أولاً ثم يُباع منها.",
    plan.SHOP: "محلات: كل شاشات البيع والحسابات بلا شاشات الورشة. ويبيع أي "
               "طقم بباركوده أو بوزنه وحده، ولو لم يُسجَّل من قبل.",
    plan.CUSTOMER: "عميل: الأساسيات — مبيعات ومشتريات وسندات وكشوف. ويبيع "
                   "بباركودٍ أو بوزنٍ وحده كالمحلات.",
}


class PlanDialog(QtWidgets.QDialog):
    """`values()` ← {type, screens, expires_at, max_devices}."""

    def __init__(self, parent, title, current=None, devices_used=None,
                 on_reset_devices=None):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setLayoutDirection(QtCore.Qt.RightToLeft)
        self.setMinimumSize(560, 620)
        cur = plan.normalize(current) if current else None
        self._on_reset = on_reset_devices

        # ── نوع النظام ──
        self.kind = kit.ComboBox()
        for k, label in plan.TYPES:
            self.kind.addItem(label, k)
        self.kind_note = QtWidgets.QLabel("")
        self.kind_note.setObjectName("cardSub")
        self.kind_note.setWordWrap(True)

        # ── الشاشات ──
        self.screens = QtWidgets.QListWidget()
        self._items = {}
        # 5.12.102: الأقسام التي بداخل الشاشة تُختار معها واحداً واحداً
        self._subs = {}
        # 5.12.143: وأقسام باقي الشاشات (التبويبات وأنواع العملية) كذلك
        self._inner = {}
        self._kids = {}           # الشاشة ← صفوف أقسامها كلها
        self._opened = set()      # الشاشات المعروضة أقسامها
        self._just = None         # صفٌّ تغيّرت علامته بالنقرة نفسها
        self._syncing = False
        for head, names in (("الشاشات الرئيسية", plan.MAIN_SCREENS),
                            ("الإدارة والتقارير", plan.ADMIN_SCREENS)):
            h = QtWidgets.QListWidgetItem(f"— {head} —")
            h.setFlags(QtCore.Qt.NoItemFlags)
            f = h.font()
            f.setBold(True)
            h.setFont(f)
            self.screens.addItem(h)
            for n in names:
                it = QtWidgets.QListWidgetItem(n)
                it.setFlags(QtCore.Qt.ItemIsEnabled
                            | QtCore.Qt.ItemIsUserCheckable)
                it.setCheckState(QtCore.Qt.Unchecked)
                it.setData(NAME_ROLE, n)
                self.screens.addItem(it)
                self._items[n] = it
                self._kids[n] = []
                for group, names_ in ((self._inner, plan.INNER.get(n, ())),
                                      (self._subs,
                                       plan.SUB_SCREENS.get(n, ()))):
                    for s in names_:
                        ch = QtWidgets.QListWidgetItem(f"        ⮐  {s}")
                        ch.setFlags(QtCore.Qt.ItemIsEnabled
                                    | QtCore.Qt.ItemIsUserCheckable)
                        ch.setCheckState(QtCore.Qt.Unchecked)
                        ch.setToolTip(f"{n} ← {s}")
                        ch.setData(QtCore.Qt.UserRole, n)
                        ch.setData(NAME_ROLE, s)
                        self.screens.addItem(ch)
                        group[plan.sub_key(n, s)] = ch
                        self._kids[n].append(ch)
        self.screens.itemChanged.connect(self._item_changed)
        self.screens.itemClicked.connect(self._item_clicked)
        b_all = kit.PushButton("تحديد الكل")
        b_all.clicked.connect(lambda *_: self._check(plan.ALL_SCREENS,
                                                     plan.ALL_SUBS))
        b_none = kit.PushButton("مسح الكل")
        b_none.clicked.connect(lambda *_: self._check(()))
        b_def = kit.PushButton("شاشات النوع الافتراضية")
        b_def.clicked.connect(self._preset)
        sb = QtWidgets.QHBoxLayout()
        b_subs = kit.PushButton("أقسام الشاشات المختارة")
        b_subs.setObjectName("ghost")
        b_subs.setToolTip("يحدد كل الأقسام التي بداخل الشاشات المختارة —"
                          " ثم أزل ما لا تريده")
        b_subs.clicked.connect(self._check_subs)
        self.b_open = kit.PushButton("")
        self.b_open.setObjectName("ghost")
        self.b_open.clicked.connect(self._open_all)
        sb.addWidget(b_all)
        sb.addWidget(b_none)
        sb.addWidget(b_def)
        sb.addWidget(b_subs)
        sb.addStretch(1)
        self.sub_note = QtWidgets.QLabel(
            "لا يظهر في نظامه إلا ما تحدده هنا. اضغط اسم الشاشة التي بجانبها"
            " «أقسام» لتظهر أقسامها (⮐): حدّد قسماً واحداً منها فيظهر وحده"
            " باسمه بدل الشاشة كلها.")
        self.sub_note.setObjectName("cardSub")
        self.sub_note.setWordWrap(True)

        # ── مدة الاشتراك ──
        self.unlimited = kit.CheckBox("بلا نهاية")
        self.expires = kit.DateEdit()
        self.expires.setCalendarPopup(True)
        self.expires.setDate(QtCore.QDate.currentDate().addYears(1))
        self.unlimited.toggled.connect(
            lambda on: self.expires.setEnabled(not on))
        exp_row = QtWidgets.QHBoxLayout()
        exp_row.addWidget(self.expires)
        for label, months in (("شهر", 1), ("3 أشهر", 3), ("سنة", 12)):
            b = kit.PushButton(f"+ {label}")
            b.clicked.connect(lambda _=False, m=months: self._extend(m))
            exp_row.addWidget(b)
        exp_row.addWidget(self.unlimited)
        exp_row.addStretch(1)

        # ── الأجهزة ──
        self.devices = kit.SpinBox()
        self.devices.setRange(0, 999)
        self.devices.setSpecialValueText("بلا حد")
        self.devices.setMinimumWidth(96)        # الرقم بعيدٌ عن سهميه
        self.devices.setAlignment(QtCore.Qt.AlignCenter)
        self.devices.setValue(1)
        dev_row = QtWidgets.QHBoxLayout()
        dev_row.addWidget(self.devices)
        used = QtWidgets.QLabel(
            f"المسجّل الآن: {devices_used} جهاز" if devices_used is not None
            else "")
        used.setObjectName("cardSub")
        dev_row.addWidget(used)
        if on_reset_devices is not None:
            b_reset = kit.PushButton("تفريغ قائمة الأجهزة")
            b_reset.setToolTip("يُسجَّل كل جهازٍ من جديد عند دخوله التالي "
                               "— لاستبدال جهازٍ تعطّل أو بِيع")
            b_reset.clicked.connect(self._reset_devices)
            dev_row.addWidget(b_reset)
        dev_row.addStretch(1)

        # ── 5.12.110: زرّ «🗑 حذف» في كشف الحساب — يُفتح أو يُلغى لكل حساب ──
        self.delete_btn = kit.ComboBox()
        self.delete_btn.addItem("ظاهر — يحذف العملية من كشف الحساب", True)
        self.delete_btn.addItem("مخفي — لا زرّ حذف في كشف الحساب", False)
        self.delete_btn.setToolTip(
            "زرّ «🗑 حذف» في كشف الحساب لهذا الحساب: «ظاهر» يحذف العملية"
            " المحددة بأثرها كاملاً، و«مخفي» يُلغي الزرّ — ويُطبَّق عند دخوله"
            " التالي")

        # ── 5.12.141: رابط المدير — معه نسخةٌ سحابية، أو مباشرٌ وحده ──
        self.cloud = kit.ComboBox()
        self.cloud.addItem("مباشر فقط — يُفتح وجهازه يعمل، بلا سحابة", False)
        self.cloud.addItem("مباشر + نسخة سحابية — يُفتح وجهازه مطفأ", True)
        self.cloud.setToolTip(
            "رابط المدير لهذا الحساب: «مباشر فقط» لا يُرفع له شيءٌ إلى السحابة"
            " ولا يأخذ من مساحتها، و«نسخة سحابية» تتجدّد كل خمس دقائق."
            " الإلغاء يحذف نسخته — ويُطبَّق عند دخوله التالي")

        form = QtWidgets.QFormLayout()
        form.addRow("نوع النظام:", self.kind)
        form.addRow("", self.kind_note)
        form.addRow("الاشتراك حتى:", exp_row)
        form.addRow("عدد الأجهزة:", dev_row)
        form.addRow("زر الحذف في كشف الحساب:", self.delete_btn)
        form.addRow("رابط المدير:", self.cloud)

        box = QtWidgets.QDialogButtonBox(
            QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel)
        box.button(QtWidgets.QDialogButtonBox.Ok).setText("حفظ")
        box.button(QtWidgets.QDialogButtonBox.Cancel).setText("إلغاء")
        box.accepted.connect(self._accept)
        box.rejected.connect(self.reject)

        lay = QtWidgets.QVBoxLayout(self)
        lay.addLayout(form)
        cap = QtWidgets.QHBoxLayout()
        cap.addWidget(QtWidgets.QLabel("الشاشات التي تظهر في نظامه:"))
        cap.addStretch(1)
        cap.addWidget(self.b_open)
        lay.addLayout(cap)
        lay.addWidget(self.screens, 1)
        lay.addWidget(self.sub_note)
        lay.addLayout(sb)
        lay.addWidget(box)

        # القيم الحالية — أو افتراضي «مصنع» لحسابٍ جديد
        if cur:
            i = self.kind.findData(cur["type"])
            self.kind.setCurrentIndex(max(0, i))
            self._check(*plan.effective(cur), plan.effective_inner(cur))
            if cur["expires_at"]:
                self.expires.setDate(QtCore.QDate.fromString(
                    cur["expires_at"], "yyyy-MM-dd"))
                self.unlimited.setChecked(False)
            else:
                self.unlimited.setChecked(True)
            self.devices.setValue(cur["max_devices"])
            self.delete_btn.setCurrentIndex(
                1 if cur.get("no_delete") else 0)
            self.cloud.setCurrentIndex(1 if plan.cloud_ok(cur) else 0)
        else:
            self._preset()
        self._note()
        # الشاشة المختار بعضُ أقسامها تُفتح أقسامها — فيُرى ما اختير منها
        self._opened = {n for n in self._items if self._partial(n)}
        self._show_kids()
        self.kind.currentIndexChanged.connect(self._kind_changed)

    # ── سلوك ──
    def _note(self):
        self.kind_note.setText(_NOTES.get(self.kind.currentData(), ""))

    def _kind_changed(self, *_):
        self._note()
        self._preset()

    def _preset(self):
        k = self.kind.currentData()
        self._check(plan.PRESETS.get(k, plan.ALL_SCREENS),
                    plan.preset_subs(k))

    def _check(self, names, subs=(), inner=None):
        """`inner` بلا قيمة: كل أقسام الشاشات المحددة."""
        names, subs = set(names or ()), set(subs or ())
        inner = {k for k in self._inner if k.split(" ‹ ", 1)[0] in names} \
            if inner is None else set(inner)
        self._syncing = True
        try:
            for group, want in ((self._items, names), (self._subs, subs),
                                (self._inner, inner)):
                for n, it in group.items():
                    it.setCheckState(QtCore.Qt.Checked if n in want
                                     else QtCore.Qt.Unchecked)
        finally:
            self._syncing = False
        self._show_kids()

    def _check_subs(self):
        """يحدد أقسام الشاشات المختارة كلها."""
        for n, it in self._items.items():
            if it.checkState() == QtCore.Qt.Checked:
                for ch in self._kids[n]:
                    ch.setCheckState(QtCore.Qt.Checked)

    def _item_changed(self, it):
        """القسم بلا شاشته لا يُفتح: تحديده يحدد شاشته، وإزالة الشاشة تزيل
        أقسامها. وتحديد الشاشة يحدد أقسامها كلها (5.12.143) إلا الشاشات التي
        في سهمها — وإزالة آخر قسمٍ منها تزيلها."""
        if self._syncing:
            return
        self._syncing = True
        ON, OFF = QtCore.Qt.Checked, QtCore.Qt.Unchecked
        try:
            par = it.data(QtCore.Qt.UserRole)
            on = it.checkState() == ON
            name = it.data(NAME_ROLE)
            if par:
                if on:
                    self._items[par].setCheckState(ON)
                if par in plan.INNER:
                    self._fit(par, name if on else "")
            else:
                for k, ch in list(self._subs.items()) + list(
                        self._inner.items()):
                    if ch.data(QtCore.Qt.UserRole) == name and (
                            not on or k in self._inner):
                        ch.setCheckState(ON if on else OFF)
                self._opened |= {name} if on and self._kids[name] else set()
            self._just = it
        finally:
            self._syncing = False
        self._show_kids()

    def _fit(self, par, picked=""):
        """أقسام الشاشة بعد تغيير واحدٍ منها: ما لا يعمل وحده (المعلّقات)
        يُحدَّد معه ما يحتاجه أو يُزال معه — والشاشة بلا أي قسمٍ تُزال."""
        ON = QtCore.Qt.Checked
        rows = {k.split(" ‹ ", 1)[1]: ch for k, ch in self._inner.items()
                if ch.data(QtCore.Qt.UserRole) == par}
        need = plan.NEEDS.get(plan.sub_key(par, picked))
        if need and not any(rows[n].checkState() == ON for n in need):
            rows[need[0]].setCheckState(ON)
        got = [s for s, ch in rows.items() if ch.checkState() == ON]
        for s in set(got) - set(plan.fit_needs(par, got)):
            rows[s].setCheckState(QtCore.Qt.Unchecked)
        if not any(ch.checkState() == ON for ch in self._kids[par]):
            self._items[par].setCheckState(QtCore.Qt.Unchecked)

    # ── أقسام كل شاشة: مطويةٌ تحت اسمها، ويُقال كم اختير منها ──
    def _rows(self, name):
        """صفوف أقسام الشاشة المعروضة لنوع النظام المختار."""
        ok = set(plan.inner_names(name, self.kind.currentData()))
        return [ch for ch in self._kids[name]
                if plan.sub_key(name, ch.data(NAME_ROLE)) in self._subs
                or ch.data(NAME_ROLE) in ok]

    def _partial(self, name):
        rows = self._rows(name)
        n = sum(1 for c in rows if c.checkState() == QtCore.Qt.Checked)
        return 0 < n < len(rows)

    def _show_kids(self):
        """يعرض أقسام الشاشات المفتوحة ويطوي غيرها — وعدد المختار منها."""
        was, self._syncing = self._syncing, True
        try:
            for name, it in self._items.items():
                if not self._kids[name]:
                    continue
                rows, open_ = self._rows(name), name in self._opened
                n = sum(1 for c in rows
                        if c.checkState() == QtCore.Qt.Checked)
                on = it.checkState() == QtCore.Qt.Checked
                it.setText(f"{name}    {'▾' if open_ else '◂'} " + (
                    ("قسمان" if len(rows) == 2 else f"{len(rows)} أقسام") if not on or n == len(rows)
                    # بلا قسمٍ محدد: تُفتح على أولها وحده (`plan.sections`)
                    else f"أول قسمٍ فقط من {len(rows)}" if not n
                    else f"المختار {n} من {len(rows)}"))
                it.setToolTip("اضغط الاسم لتظهر أقسام هذه الشاشة أو تُطوى")
                for ch in self._kids[name]:
                    ch.setHidden(not open_ or ch not in rows)
        finally:
            self._syncing = was
        self.b_open.setText("طيّ الأقسام" if self._opened
                            else "عرض كل الأقسام")

    def _item_clicked(self, it):
        """النقر على الاسم يفتح أقسام الشاشة أو يطويها — والنقر على العلامة
        يحدد فقط."""
        just, self._just = self._just, None
        name = it.data(NAME_ROLE)
        if just is it or it.data(QtCore.Qt.UserRole) \
                or not self._kids.get(name):
            return
        self._opened ^= {name}
        self._show_kids()

    def _open_all(self, *_):
        self._opened = set() if self._opened else {
            n for n, kids in self._kids.items() if kids}
        self._show_kids()

    def _extend(self, months):
        base = self.expires.date()
        today = QtCore.QDate.currentDate()
        if self.unlimited.isChecked() or base < today:
            base = today
        self.unlimited.setChecked(False)
        self.expires.setDate(base.addMonths(months))

    def _reset_devices(self):
        try:
            if self._on_reset():
                kit.notify(self, "فُرّغت قائمة الأجهزة")
        except Exception as e:
            from ui.widgets.common import err
            err(self, e)

    def _accept(self):
        if not self.checked():
            from ui.widgets.common import err
            err(self, "اختر شاشةً واحدة على الأقل")
            return
        self.accept()

    def checked(self):
        return [n for n, it in self._items.items()
                if it.checkState() == QtCore.Qt.Checked]

    def checked_subs(self):
        return [k for k, it in self._subs.items()
                if it.checkState() == QtCore.Qt.Checked]

    def checked_inner(self):
        """أقسام باقي الشاشات المحددة (5.12.143)."""
        return [k for k, it in self._inner.items()
                if it.checkState() == QtCore.Qt.Checked]

    def delete_ok(self):
        return bool(self.delete_btn.currentData())

    def cloud_ok(self):
        return bool(self.cloud.currentData())

    def values(self):
        # كل الشاشات بأقسامها ⇒ قائمة فارغة: «الكل» — فالشاشة الجديدة بعد
        # أي تحديث تظهر له أيضاً. وإلا المختار بالضبط (5.12.102)
        scr = plan.pack_screens(self.checked(), self.checked_subs(),
                                no_delete=not self.delete_ok(),
                                no_cloud=not self.cloud_ok(),
                                inner=self.checked_inner(),
                                kind_=self.kind.currentData())
        exp = ""
        if not self.unlimited.isChecked():
            from ui.widgets.common import dstr
            exp = dstr(self.expires)
        return {"type": self.kind.currentData(), "screens": scr,
                "expires_at": exp, "max_devices": int(self.devices.value()),
                "no_delete": not self.delete_ok(),
                "no_cloud": not self.cloud_ok()}


def summary(p):
    """سطرٌ مختصر للخطة في الجدول: النوع · حتى · الأجهزة."""
    if not p:
        return ("—", "—", "—")
    p = plan.normalize(p)
    exp = p["expires_at"] or "بلا نهاية"
    left = plan.days_left(p, _dt.date.today())
    if left is not None and left < 0:
        exp += " (منتهٍ)"
    dev = (f"{p['devices_used']} / {p['max_devices']}" if p["max_devices"]
           else f"{p['devices_used']} / بلا حد")
    return (plan.TYPE_LABEL.get(p["type"], p["type"]), exp, dev)
