# -*- coding: utf-8 -*-
"""نافذة «رابط المدير» في دليل الموديلات.

رابطٌ ثابت يفتح الشاشة كاملةً على جوال المدير — مباشرةً من جهاز المصنع
(`services.models_web`)، ومن نسخةٍ سحابية واحدة مشفّرة وهو مطفأ (5.12.135 —
`services.link_cloud`). النافذة تولّده وتنسخه وتعرض رمز QR له،
وتختار نوعه (عبر الإنترنت · خاص · شبكة المصنع)، ورمز الدخول، وتوقفه أو
تبدّله برابطٍ جديد يُبطل القديم.

أوامر Tailscale قد تستغرق ثواني — تجري في خيطٍ خلفي والنافذة لا تتجمّد.
"""
import threading
import time

from PyQt5 import QtCore, QtGui, QtWidgets

from ui import kit

from services import models_web as mw
from ui.widgets.common import ask, err, info

STEPS = (
    "<b>الرابط الثابت المجاني — مرةً واحدة فقط:</b><br>"
    "١. على الجهاز الرئيسي: نزّل برنامج <b>Tailscale</b> المجاني من "
    "tailscale.com وسجّل الدخول (حساب مجاني — بلا رسوم ولا نطاق).<br>"
    "٢. ارجع هنا واضغط «تفعيل الرابط». إن ظهر «رابط موافقة» افتحه "
    "ووافق على تفعيل Funnel، ثم اضغط «تفعيل الرابط» مرةً أخرى.<br>"
    "٣. انسخ الرابط وأرسله للمدير — <b>لن يتغيّر بعدها أبداً</b>، "
    "ويُفتح من الجهاز وهو يعمل، ومن آخر نسخةٍ سحابية وهو مطفأ.<br>"
    "• انتقلت إلى كمبيوترٍ جديد؟ اضغط «📌 اعتماد رابطي القديم» والصقه — "
    "فيبقى الرابط نفسه.<br>"
    "• في «الخاص»: ثبّت تطبيق Tailscale على جوال المدير بالحساب نفسه — "
    "فلا يُفتح الرابط إلا على أجهزته.")


ROAD = "<!--road-->"                      # مكان «هل يصل الجوال؟» في سطر الحال


class ModelsLinkDialog(QtWidgets.QDialog):

    @staticmethod
    def allowed(parent, user):
        """5.9: لا تُفتح إلا برمز المدير (إن ضبطه من رابطه) — فلا يعبث بها
        المستخدم على جهاز المصنع. والمدير العام يفتحها بلا رمز: منها يعيد
        ضبط الرموز إن نُسيت."""
        user = user or {}
        if user.get("is_super") or user.get("role") == "super_admin":
            return True
        from database.database import db
        from services import manager_web
        with db(readonly=True) as conn:
            if not manager_web.has_desk_pin(conn):
                return True
        from ui.desk_prompt import ask_manager_code
        pin = ask_manager_code("فتح نافذة «رابط المدير»")
        if pin is None:
            return False
        with db(readonly=True) as conn:
            ok = manager_web.check_desk_pin(conn, pin)
        if not ok:
            err(parent, "رمز المدير غير صحيح")
        return ok

    def __init__(self, parent, user):
        super().__init__(parent)
        self.user = user or {}
        self.setWindowTitle("رابط دليل الموديلات للمدير")
        self.setMinimumWidth(640)
        self._job = None
        self._qr = {}

        note = QtWidgets.QLabel(
            "رابطٌ ثابت يفتح لوحات البرنامج على جوال المدير: من هذا الجهاز وهو"
            " يعمل، <b>ومن آخر نسخةٍ سحابية مشفّرة وهو مطفأ</b>.")
        note.setWordWrap(True)
        note.setObjectName("cardSub")
        # 5.12.141: حسابٌ رابطُه «مباشر» وحده — لا يُذكر له غيره
        from services import link_cloud
        denied = link_cloud.denied()
        if denied:
            note.setText("رابطٌ ثابت يفتح لوحات البرنامج على جوال المدير من"
                         " هذا الجهاز وهو يعمل.")

        self.mode = kit.ComboBox()
        for k, lbl in mw.MODES:
            self.mode.addItem(lbl, k)

        self.pin = kit.LineEdit()
        self.pin.setEchoMode(QtWidgets.QLineEdit.Password)
        self.pin.setPlaceholderText("4 إلى 12 خانة — مستحسن")
        self.pin.setMaxLength(12)
        self.pin.setMaximumWidth(200)
        btn_pin = kit.PushButton("حفظ الرمز")
        btn_pin.clicked.connect(self.save_pin)
        btn_nopin = kit.PushButton("بلا رمز")
        btn_nopin.setObjectName("ghost")
        btn_nopin.clicked.connect(lambda: self.save_pin(clear=True))
        self.pin_state = QtWidgets.QLabel("")

        self.btn_on = kit.PushButton("✔ تفعيل الرابط")
        self.btn_on.setObjectName("homeBtn")
        self.btn_on.clicked.connect(self.enable)
        self.btn_off = kit.PushButton("⏹ إيقاف")
        self.btn_off.clicked.connect(self.disable)
        self.btn_new = kit.PushButton("↻ رابط جديد (يُبطل القديم)")
        self.btn_new.setObjectName("ghost")
        self.btn_new.clicked.connect(self.new_link)
        # 4.58: يجرّب الرابط فعلاً من هذا الجهاز طبقةً طبقة ويقول أين انقطع
        self.btn_check = kit.PushButton("🔎 فحص الرابط")
        self.btn_check.setToolTip("يجرّب الرابط من البرنامج إلى الإنترنت "
                                  "ويقول أين ينقطع وما إصلاحه")
        self.btn_check.clicked.connect(self.check)

        self.status = QtWidgets.QLabel("")
        self.status.setWordWrap(True)
        self.status.setTextFormat(QtCore.Qt.RichText)
        self.status.setOpenExternalLinks(True)

        self.url = kit.LineEdit()
        self.url.setReadOnly(True)
        self.url.setLayoutDirection(QtCore.Qt.LeftToRight)
        self.url.setAlignment(QtCore.Qt.AlignLeft)
        btn_copy = kit.PushButton("📋 نسخ")
        btn_copy.clicked.connect(self.copy)
        btn_open = kit.PushButton("🌐 فتح")
        btn_open.setObjectName("ghost")
        btn_open.clicked.connect(self.open_url)
        # 5.10: البحث بالصورة على هذا الجهاز — متصفّحه يجهّز صور الدليل
        # للبحث أسرع بكثيرٍ من الجوال، فيجدها الجوال جاهزة
        btn_vis = kit.PushButton("📷 البحث بالصورة على هذا الجهاز")
        btn_vis.setObjectName("ghost")
        btn_vis.setToolTip("يفتح صفحة «البحث بالصورة» في متصفّح هذا الجهاز —"
                           " وأول مرة يجهّز صور الدليل للبحث (أسرع من الجوال)")
        btn_vis.clicked.connect(self.open_vision)
        self.qr = QtWidgets.QLabel()
        self.qr.setAlignment(QtCore.Qt.AlignCenter)
        self.qr.setFixedSize(176, 176)

        steps = QtWidgets.QLabel(STEPS if not denied else STEPS.replace(
            "ويُفتح من الجهاز وهو يعمل، ومن آخر نسخةٍ سحابية وهو مطفأ.",
            "ويُفتح ما دام هذا الجهاز يعمل."))
        steps.setWordWrap(True)
        steps.setTextFormat(QtCore.Qt.RichText)
        steps.setObjectName("cardSub")

        g = QtWidgets.QGridLayout()
        g.addWidget(QtWidgets.QLabel("نوع الرابط:"), 0, 0)
        g.addWidget(self.mode, 0, 1, 1, 4)
        # 5.8.6: الرموز والأقفال يضبطها المدير من الرابط نفسه («🔐 الرموز
        # والأقفال») — لا تظهر هنا على جهاز المصنع. وتبقى خاناتها القديمة
        # مخفيّة (لا تُضاف للنافذة)
        sec = QtWidgets.QLabel(
            "🔐 رموز الرابط وأقفاله يضبطها المدير من الرابط نفسه: «الرموز» في"
            " أعلى صفحاته.")
        sec.setWordWrap(True)
        sec.setObjectName("cardSub")
        g.addWidget(sec, 1, 0, 1, 5)
        self.btn_reset = kit.PushButton("إعادة ضبط رموز الرابط (عند نسيانها)")
        self.btn_reset.setObjectName("ghost")
        self.btn_reset.setToolTip("للمدير العام وحده: تُلغى رموز الرابط كلها "
                                  "ليضبطها المدير من جديد — ويظهر ذلك له في "
                                  "الرابط")
        self.btn_reset.clicked.connect(self.reset_codes)
        su = self.user or {}
        self.btn_reset.setParent(self)       # 5.12.111: بأبٍ قبل إظهاره — بلا أبٍ يومض نافذةً مستقلة (ويندوز)
        self.btn_reset.setVisible(bool(su.get("is_super")
                                       or su.get("role") == "super_admin"))
        g.addWidget(self.btn_reset, 2, 0, 1, 2)
        # 5.12.136: كمبيوترٌ جديد — والرابط الذي مع المدير يبقى هو نفسه
        self.btn_adopt = kit.PushButton("📌 اعتماد رابطي القديم")
        self.btn_adopt.setObjectName("ghost")
        self.btn_adopt.setToolTip(
            "انتقلت إلى كمبيوترٍ جديد فتغيّر الرابط؟ الصق رابطك القديم هنا"
            " فيصير هو رابط هذا الجهاز نفسه — بلا إرسال رابطٍ جديد لأحد")
        self.btn_adopt.clicked.connect(self.adopt_old)
        g.addWidget(self.btn_adopt, 2, 2, 1, 3)
        # 5.6.0: تسجيل العمليات من الرابط (بيع · مرتجع · قبض · صرف · قيد ·
        # توريد). 5.6.1: خيارٌ واحد — يُسمح أو لا يُسمح — بلا اشتراط رمز
        self.ops = kit.CheckBox("السماح بتسجيل العمليات من الرابط")
        self.ops.setToolTip("بيع · مرتجع · قبض · صرف · قيد يومي · توريد — "
                            "تُرحَّل في دفاتر هذا الجهاز باسم «رابط المدير»")
        self.ops.toggled.connect(self._ops_toggled)
        # 5.7.0: رمزٌ خاص بلوحة «تسجيل العمليات» (والتعديل والحذف والدمج من
        # الرابط) — فلا يسجّل فيها إلا من يعرفه، ولو فُتح الرابط نفسه
        self.ops_pin = kit.LineEdit()
        self.ops_pin.setEchoMode(QtWidgets.QLineEdit.Password)
        self.ops_pin.setPlaceholderText("4 إلى 12 خانة")
        self.ops_pin.setMaxLength(12)
        self.ops_pin.setMaximumWidth(200)
        b_opin = kit.PushButton("حفظ الرمز")
        b_opin.clicked.connect(self.save_ops_pin)
        b_noopin = kit.PushButton("إلغاء الرمز")
        b_noopin.setObjectName("ghost")
        b_noopin.clicked.connect(lambda: self.save_ops_pin(clear=True))
        self.ops_pin_state = QtWidgets.QLabel("")
        # 5.7.6: رمز «قفل التعديل والحذف» — زرٌّ في أعلى صفحات الرابط يقفل
        # التعديل والحذف والعكس والدمج كلها أو يفتحها بهذا الرمز
        self.edit_pin = kit.LineEdit()
        self.edit_pin.setEchoMode(QtWidgets.QLineEdit.Password)
        self.edit_pin.setPlaceholderText("4 إلى 12 خانة")
        self.edit_pin.setMaxLength(12)
        self.edit_pin.setMaximumWidth(200)
        b_epin = kit.PushButton("حفظ الرمز")
        b_epin.clicked.connect(self.save_edit_pin)
        b_noepin = kit.PushButton("إلغاء الرمز")
        b_noepin.setObjectName("ghost")
        b_noepin.setToolTip("يلغي الرمز ويفتح القفل إن كان مقفلاً")
        b_noepin.clicked.connect(lambda: self.save_edit_pin(clear=True))
        self.edit_pin_state = QtWidgets.QLabel("")
        self.edit_lock = kit.CheckBox(
            "التعديل والحذف في الرابط مقفلان الآن")
        self.edit_lock.setToolTip(
            "يُقفل ويُفتح من زر «🔒» في أعلى صفحات الرابط برمز القفل — "
            "أو من هنا مباشرةً")
        self.edit_lock.toggled.connect(self._edit_lock_toggled)
        # 5.8.5: الرابط يعمل دائماً — ولو انطفأت الشاشة أو أُغلقت النافذة
        self.always = kit.CheckBox(
            "الرابط يعمل دائماً: الجهاز لا ينام · البرنامج يبقى في الخلفية"
            " · يبدأ مع ويندوز")
        self.always.setToolTip(
            "ما دام الرابط مفعّلاً: الشاشة تنطفئ وتُقفل كالمعتاد والجهاز يبقى"
            " يعمل ومتصلاً، وإغلاق الغطاء على الكهرباء لا يُنيمه،\nوزرّ الإغلاق"
            " يُخفي البرنامج بجوار الساعة بدل إيقافه، وبعد إعادة تشغيل الجهاز"
            " يبدأ البرنامج والرابط وحدهما،\nوإن نام الجهاز ثم استيقظ عاد"
            " الرابط بلا لمسة. يُرفع كل ذلك عند إيقاف الرابط أو هذا الخيار.")
        self.always.toggled.connect(self._always_toggled)
        g.addWidget(self.always, 6, 1, 1, 4)
        self.always_state = QtWidgets.QLabel("")
        self.always_state.setObjectName("cardSub")
        self.always_state.setWordWrap(True)
        g.addWidget(self.always_state, 7, 1, 1, 4)
        # 5.12.135: يُفتح الرابط من أي جهازٍ وهذا الجهاز مطفأ
        self.cloud = kit.CheckBox(
            "☁ يُفتح الرابط وهذا الجهاز مطفأ (نسخة سحابية تتجدّد وحدها)")
        self.cloud.setToolTip(
            "ينسخ البرنامج في الخلفية صفحات الرابط وصورها مشفّرةً كل خمس دقائق"
            " (ما تغيّر منها وحده)، ويحذف القديم — فلا تبقى إلا نسخةٌ واحدة.\n"
            "لا يقرؤها إلا من معه الرابط (ورمزه). ولا تدخلها اللوحات المقفلة"
            " برمز. إلغاء الخيار يحذفها من السحابة.")
        self.cloud.toggled.connect(self._cloud_toggled)
        g.addWidget(self.cloud, 8, 1, 1, 4)
        self.cloud_state = QtWidgets.QLabel("")
        self.cloud_state.setObjectName("cardSub")
        self.cloud_state.setWordWrap(True)
        # 5.12.136: رابطك المعروض لا يتغيّر أبداً — وهذا رابطٌ إضافي لجوالٍ
        # لم يفتحه من قبل والجهاز مطفأ (صفحته في الموقع لا على هذا الجهاز)
        self.btn_perm = kit.PushButton("📋 رابطٌ لجوالٍ جديد والجهاز مطفأ")
        self.btn_perm.setObjectName("ghost")
        self.btn_perm.setToolTip(
            "رابطك نفسه يكفي كل جوالٍ فتحه مرةً والجهاز يعمل. وهذا الرابط"
            " الإضافي يفتحه جوالٌ جديد ولو كان الجهاز مطفأً")
        self.btn_perm.clicked.connect(self.copy_perm)
        self.btn_perm.setEnabled(False)
        # 5.12.138: كم تستهلك من السحابة، ونسخةٌ الآن بلا انتظار الخمس دقائق
        self.cloud_bar = QtWidgets.QProgressBar()
        self.cloud_bar.setTextVisible(False)
        self.cloud_bar.setFixedHeight(6)
        self.cloud_bar.setRange(0, 1000)
        self.cloud_bar.hide()
        self.btn_now = kit.PushButton("⟳ انسخ الآن")
        self.btn_now.setObjectName("ghost")
        self.btn_now.clicked.connect(self.copy_now)
        self.btn_now.setEnabled(False)
        col = QtWidgets.QVBoxLayout()
        col.setSpacing(3)
        col.setContentsMargins(0, 0, 0, 4)
        col.addWidget(self.cloud_state)
        col.addWidget(self.cloud_bar)
        row = QtWidgets.QHBoxLayout()
        row.addLayout(col, 1)
        row.addWidget(self.btn_now)
        row.addWidget(self.btn_perm)
        g.addLayout(row, 9, 1, 1, 4)
        for x in (self.cloud, self.cloud_state, self.btn_now, self.btn_perm):
            if denied:                   # إخفاءٌ فقط: إظهارُ ما لا أب له يومض نافذة
                x.hide()
        g.setColumnStretch(4, 1)

        acts = QtWidgets.QHBoxLayout()
        acts.addWidget(self.btn_on, 1)
        acts.addWidget(self.btn_check)
        acts.addWidget(self.btn_off)
        acts.addWidget(self.btn_new)

        link = QtWidgets.QHBoxLayout()
        link.addWidget(self.url, 1)
        link.addWidget(btn_copy)
        link.addWidget(btn_open)
        link.addWidget(btn_vis)

        lay = QtWidgets.QVBoxLayout(self)
        lay.addWidget(note)
        lay.addLayout(g)
        lay.addLayout(acts)
        lay.addWidget(self.status)
        lay.addLayout(link)
        # رمز QR بجانب خطوات الإعداد — لا تحتها، فلا تطول النافذة
        bottom = QtWidgets.QHBoxLayout()
        bottom.addWidget(self.qr, 0, QtCore.Qt.AlignTop)
        bottom.addWidget(steps, 1)
        lay.addLayout(bottom)
        self.resize(760, 640)

        self._timer = QtCore.QTimer(self)
        self._timer.setInterval(150)
        self._timer.timeout.connect(self._poll)
        self._html, self._road_txt = "", ""  # سطر الحال، ومنه «هل يصل الجوال؟»
        self._raw = None                     # عنوان الجهاز نفسه (ts.net)
        self._ctimer = QtCore.QTimer(self)
        self._ctimer.setInterval(3000)
        self._ctimer.timeout.connect(self._cloud_label)
        self._ctimer.start()
        self._load()

    # ══════════ الحال ══════════
    def _load(self):
        try:
            from database.database import db
            with db(readonly=True) as conn:
                st = mw.settings(conn)
        except Exception as e:
            err(self, e)
            return
        i = self.mode.findData(st["mode"])
        self.mode.setCurrentIndex(max(i, 0))
        self._pin_label(st["has_pin"])
        try:
            from services import manager_web
            with db(readonly=True) as conn:
                on = manager_web.ops_enabled(conn)
            self.ops.blockSignals(True)
            self.ops.setChecked(on)
            self.ops.blockSignals(False)
            with db(readonly=True) as conn:
                self._ops_pin_label(manager_web.has_ops_pin(conn))
                self._edit_lock_label(manager_web.has_edit_pin(conn),
                                      manager_web.edits_locked(conn))
        except Exception:
            pass
        try:
            from services import link_keeper
            self.always.blockSignals(True)
            self.always.setChecked(link_keeper.always_on())
            self.always.blockSignals(False)
            self._always_label()
        except Exception:
            pass
        self._cloud_label()
        if st["enabled"]:
            # 5.11.7: النافذة تظهر أولاً، ثم يُقرأ حال الرابط في الخلفية (كان
            # فتحها يتوقف ثوانيَ على ويندوز)
            self.status.setText("<span style='color:#776b5e'>جارٍ قراءة حال"
                                " الرابط…</span>")
            QtCore.QTimer.singleShot(
                120, lambda: self._run(mw.peek, self._show_peek,
                                       "جارٍ قراءة حال الرابط…"))
        else:
            self._show(None, "<span style='color:#776b5e'>الرابط موقوف —"
                             " اضغط «تفعيل الرابط»</span>")

    def reset_codes(self):
        """المدير العام وحده: تُلغى رموز الرابط كلها عند نسيانها."""
        su = self.user or {}
        if not (su.get("is_super") or su.get("role") == "super_admin"):
            err(self, "إعادة ضبط رموز الرابط للمدير العام وحده")
            return
        if not ask(self, "إعادة ضبط رموز الرابط كلها؟\n\nيُلغى رمز الدخول ورمز "
                         "اللوحات المقفلة ورمز قفل التعديل والحذف — ويضبطها "
                         "المدير من جديد من «الرموز والأقفال» في الرابط (ويرى "
                         "هناك أنها أُعيد ضبطها)."):
            return
        try:
            from services import manager_web
            manager_web.reset_codes(su.get("username") or "admin")
        except Exception as e:
            err(self, e)
            return
        self._show(None, "<span style='color:#1F8A4C'>أُعيد ضبط رموز الرابط —"
                         " اضبطها من «الرموز والأقفال» في الرابط</span>")

    def _always_toggled(self, on):
        try:
            from services import link_keeper
            link_keeper.set_always_on(on, self.user.get("username"))
        except Exception as e:
            err(self, e)
        self._always_label()

    def showEvent(self, ev):
        super().showEvent(ev)
        QtCore.QTimer.singleShot(0, self._tall)

    def _tall(self):
        """ارتفاعٌ على قدر الشروح — كانت حافة السطر الثاني تُقصّ (5.12.135)."""
        try:
            if self.isVisible() and not self.property("screenFit"):
                need = self.layout().heightForWidth(self.width())
                room = self.screen().availableGeometry().height() - 60
                if self.height() < need <= room:
                    self.resize(self.width(), need)
        except Exception:                            # noqa: BLE001
            pass

    def _always_label(self):
        try:
            from services import link_keeper
            self.always_state.setText(link_keeper.status_text())
        except Exception:
            self.always_state.setText("")

    def _cloud_toggled(self, on):
        try:
            from database.database import db
            from services import link_cloud
            with db() as conn:
                link_cloud.set_on(conn, on, self.user.get("username"))
        except Exception as e:
            err(self, e)
        self._cloud_label()

    def _cloud_label(self):
        """حال النسخة السحابية — والرابط المعروض يبقى كما هو."""
        try:
            from services import link_cloud
            s = link_cloud.status()
        except Exception:
            return
        self.cloud.blockSignals(True)
        self.cloud.setChecked(s["on"])
        self.cloud.blockSignals(False)
        if not s["on"]:
            t = "الرابط يُفتح وهذا الجهاز يعمل فقط"
        elif not s["want"]:
            t = "تبدأ حين يُفعَّل الرابط عبر الإنترنت"
        elif s["ready"]:
            full, tip = link_cloud.FREE_MB * 1e6, ""
            t = time.strftime("%Y-%m-%d %H:%M", time.localtime(
                max(s["at"], s["seen"])))
            t = (("⟳ يُنسخ الآن…" if s["busy"] else f"✔ آخر نسخة {t}")
                 + (f" · {s['pages']:,} صفحة" if s["pages"] else "")
                 + (f" و{s['pics']:,} صورة" if s["pics"] else "")
                 + f"\nتستهلك {s['size'] / 1e6:.1f} ميجا من"
                 f" {link_cloud.FREE_MB} المجانية ({s['size'] / full:.1%})")
            su = self.user or {}
            if su.get("is_super") or su.get("role") == "super_admin":
                tip = (f"روابط كل الحسابات معاً: {s['used'] / 1e6:.1f} ميجا من"
                       f" {link_cloud.FREE_MB}"
                       f"\nالكتابة اليومية المجانية: {s['load']}% حتى الآن"
                       ) if s["used"] else ""
                if s["used"] > full * 0.75:
                    t += " · ⚠ السحابة تكاد تمتلئ"
            self.cloud_bar.setValue(max(int(s["size"] / full * 1000), 4))
            self.cloud_bar.setToolTip(tip)
            self.cloud_state.setToolTip(tip)
            if s["gap"] > link_cloud.GAP:
                t += f" · النسخ اليوم كل {s['gap'] // 60} دقيقة"
            if s["err"]:
                t += " · تُعاد المحاولة وحدها"
        elif s["busy"] or not s["err"]:
            t = "جارٍ إرسال أول نسخة…"
        else:
            t = f"لم تُرسل بعد ({s['err']}) — تُعاد المحاولة وحدها"
        self.cloud_bar.setVisible(bool(s["on"] and s["ready"]))
        self.btn_now.setEnabled(bool(s["want"] and not s["busy"]))
        self._ctimer.setInterval(600 if s["busy"] else 3000)
        if self.cloud_state.text() != t:
            self.cloud_state.setText(t)
            QtCore.QTimer.singleShot(0, self._tall)
        self._perm_state()
        self._road_tick()

    def _road(self, url):
        """هل يصل الجوال إلى هذا الجهاز؟ — مجرَّباً من الإنترنت (5.12.137)."""
        from urllib.parse import urlsplit
        from services import link_keeper
        s = link_keeper.public_state(urlsplit(url or "").hostname or "-")
        ok = s.get("ok")
        link_keeper.public_now(300 if ok else 20)
        if ok:
            t = time.strftime("%H:%M", time.localtime(s["at"]))
            return (f"<span style='color:#1E6B33'>✔ جُرّب من الإنترنت كما يفتحه"
                    f" الجوال ({t}).</span>")
        if ok is False:
            return ("<span style='color:#8B5E1E'>⏳ " + s["title"] + " — حين يصل"
                    " يظهر هنا ✔ وتتحدّث صفحة الجوال وحدها.</span>")
        return ("<span style='color:#776b5e'>يُجرَّب الآن من الإنترنت كما يفتحه"
                " الجوال…</span>")

    def _road_tick(self):
        if ROAD not in self._html or self._job is not None:
            return
        t = self._road(self._raw)
        if t != self._road_txt:
            self._road_txt = t
            self.status.setText(self._html.replace(ROAD, t))

    def copy_now(self):
        """«انسخ الآن»: ما تغيّر يُرفع في الحال، وإن لم يتغيّر شيءٌ يتجدّد وقتها."""
        try:
            from services import link_cloud
            link_cloud.kick()
            link_cloud.tick()
        except Exception as e:                       # noqa: BLE001
            err(self, e)
        self._cloud_label()

    def _perm(self):
        """الرابط الإضافي — أو "" ما لم تصل أول نسخةٍ سحابية."""
        try:
            from services import link_cloud
            u = link_cloud.link_for(self._raw) if self._raw else ""
            return u if u != self._raw else ""
        except Exception:
            return ""

    def _perm_state(self):
        self.btn_perm.setEnabled(bool(self._perm()))

    def copy_perm(self):
        u = self._perm()
        if u:
            QtWidgets.QApplication.clipboard().setText(u)
            self.btn_perm.setText("✔ نُسخ")
            QtCore.QTimer.singleShot(1500, self._perm_text)

    def _perm_text(self):
        try:
            self.btn_perm.setText("📋 رابطٌ لجوالٍ جديد والجهاز مطفأ")
        except RuntimeError:                 # أُغلقت النافذة قبلها
            pass

    def _keeper_now(self):
        """بعد التفعيل أو الإيقاف: الجهاز والبدء مع ويندوز يتبعان الرابط."""
        try:
            from services import link_keeper
            link_keeper.apply_now()
        except Exception:
            pass
        QtCore.QTimer.singleShot(400, self._always_label)

    def _ops_toggled(self, on):
        try:
            from database.database import db
            from services import manager_web
            user = (getattr(self, "user", None) or {}).get("username")
            with db() as conn:
                manager_web.set_ops_enabled(conn, on, user)
        except Exception as e:
            err(self, e)

    def save_ops_pin(self, clear=False):
        try:
            from database.database import db
            from services import manager_web
            with db() as conn:
                manager_web.set_ops_pin(
                    conn, "" if clear else self.ops_pin.text(),
                    (getattr(self, "user", None) or {}).get("username"))
            self.ops_pin.clear()
            self._ops_pin_label(not clear)
            info(self, "أُلغي رمز لوحة تسجيل العمليات." if clear else
                 "حُفظ رمز لوحة تسجيل العمليات — يُطلب قبل التسجيل أو التعديل"
                 " أو الحذف أو الدمج من الرابط، ويبقى مفتوحاً على الجهاز 12"
                 " ساعة.")
        except Exception as e:
            err(self, e)

    def save_edit_pin(self, clear=False):
        try:
            from database.database import db
            from services import manager_web
            with db() as conn:
                manager_web.set_edit_pin(
                    conn, "" if clear else self.edit_pin.text(),
                    (getattr(self, "user", None) or {}).get("username"))
                has = manager_web.has_edit_pin(conn)
                locked = manager_web.edits_locked(conn)
            self.edit_pin.clear()
            self._edit_lock_label(has, locked)
            info(self, "أُلغي رمز قفل التعديل والحذف، وفُتح القفل." if clear
                 else "حُفظ رمز قفل التعديل والحذف — زرّ «🔒» في أعلى صفحات "
                 "الرابط يقفل التعديل والحذف والعكس والدمج أو يفتحها بهذا "
                 "الرمز.")
        except Exception as e:
            err(self, e)

    def _edit_lock_toggled(self, on):
        try:
            from database.database import db
            from services import manager_web
            user = (getattr(self, "user", None) or {}).get("username")
            with db() as conn:
                if not manager_web.has_edit_pin(conn):
                    raise ValueError("اضبط رمز القفل أولاً")
                manager_web.set_edits_locked(conn, on, user)
                self._edit_lock_label(True, manager_web.edits_locked(conn))
        except Exception as e:
            try:                       # يُعاد الحال كما هو في الدفاتر
                from database.database import db
                from services import manager_web
                with db(readonly=True) as conn:
                    self._edit_lock_label(manager_web.has_edit_pin(conn),
                                          manager_web.edits_locked(conn))
            except Exception:
                pass
            err(self, e)

    def _edit_lock_label(self, has, locked):
        self.edit_pin_state.setText(
            ("🔒 مقفل الآن" if locked else "✔ برمز — مفتوح الآن") if has
            else "بلا رمز — زرّ القفل في الرابط لا يعمل")
        self.edit_lock.blockSignals(True)
        self.edit_lock.setChecked(bool(locked))
        self.edit_lock.setEnabled(bool(has))
        self.edit_lock.blockSignals(False)

    def _ops_pin_label(self, has):
        self.ops_pin_state.setText(
            "✔ اللوحة برمز" if has
            else "⚠ بلا رمز — يسجّل فيها كل من معه الرابط")

    def _pin_label(self, has):
        self.pin_state.setText("✔ عليه رمز دخول" if has
                               else "⚠ بلا رمز — يفتحه كل من معه الرابط")

    def _show(self, url, html):
        self._html, self._road_txt = html, ""
        if ROAD in html:
            self._road_txt = self._road(url)
            html = html.replace(ROAD, self._road_txt)
        self.status.setText(html)
        QtCore.QTimer.singleShot(0, self._tall)
        self._raw = url
        self.url.setText(url or "")
        self.url.setCursorPosition(0)        # يظهر أوله لا آخره
        self._perm_state()
        self.qr.clear()
        if url:
            try:
                png = self._qr.get(url)
                if png is None:
                    from services.photo_qr import qr_png_bytes
                    png = qr_png_bytes(url, box_size=5)
                pm = QtGui.QPixmap()
                if pm.loadFromData(png):
                    self.qr.setPixmap(pm.scaled(
                        170, 170, QtCore.Qt.KeepAspectRatio,
                        QtCore.Qt.FastTransformation))
            except Exception:
                pass

    def _show_peek(self, res):
        st = res["settings"]
        if not res["running"]:
            return self._show(None, "<span style='color:#a4262c'>الخادم غير"
                                    " مشغّل — اضغط «تفعيل الرابط»</span>")
        if res.get("ts_down"):
            return self._show(res["url"], (
                "<span style='color:#8B5E1E'><b>هذا رابطك الثابت نفسه — لم"
                " يتغيّر.</b> لكن Tailscale غير متصل على هذا الجهاز الآن، فلا"
                " يُفتح من الجوال حتى يتصل: افتح Tailscale من شريط المهام"
                " وتأكّد أنه «Connected»، ثم اضغط «✔ تفعيل الرابط»."
                "<br><b>لا تضغط «رابط جديد»</b> — فهو وحده يغيّر الرابط.</span>"))
        if st["mode"] != "lan" and res["url"] == res["lan"]:
            return self._show(res["lan"], "<span style='color:#8B5E1E'>"
                              "الرابط الثابت غير مفعّل بعد — هذا رابط الشبكة"
                              " المحلية. اضغط «تفعيل الرابط».</span>")
        self._show(res["url"], self._ok_text(st["mode"]))

    def _ok_text(self, mode):
        where = {"funnel": "لأي جوالٍ عبر الإنترنت",
                 "serve": "يُفتح على أجهزة المدير التي عليها Tailscale",
                 "lan": "يُفتح من أي جهاز على الشبكة المحلية"}[mode]
        return (f"<span style='color:#1E6B33'><b>✔ الرابط مفعّل</b> — "
                f"{where}. يبقى ثابتاً ما دام لم يُضغط «رابط جديد».</span><br>"
                + (ROAD if mode == "funnel" else
                   "<span style='color:#776b5e'>للتأكد أنه يُفتح فعلاً"
                   " اضغط «🔎 فحص الرابط».</span>"))

    def _show_activate(self, res):
        if res.get("ok"):
            return self._show(res["url"], self._ok_text(res["mode"]))
        extra = ""
        for key, label in (("enable_url", "رابط الموافقة على التفعيل"),
                           ("login_url", "رابط تسجيل الدخول في Tailscale")):
            if res.get(key):
                extra += (f"<br><a href='{res[key]}'>افتح {label}</a> ثم"
                          f" اضغط «تفعيل الرابط» مرةً أخرى.")
        fx = mw.fixed_url() if res.get("mode") in ("funnel", "serve") else ""
        if fx:
            # رابطٌ ثابت نجح من قبل: هو نفسه يُعرض — لا رابط الشبكة المحلية
            return self._show(fx, (
                f"<span style='color:#a4262c'><b>{res.get('message') or 'تعذّر التفعيل'}"
                f"</b></span>{extra}<br><span style='color:#8B5E1E'>الرابط"
                " أدناه رابطك الثابت نفسه — لم يتغيّر، ويعود يعمل حين يتصل"
                " Tailscale وتضغط «تفعيل الرابط». لا تضغط «رابط جديد».</span>"))
        self._show(res.get("lan") or None,
                   f"<span style='color:#a4262c'><b>{res.get('message') or 'تعذّر التفعيل'}"
                   f"</b></span>{extra}"
                   + ("<br>الرابط أدناه يعمل على الشبكة المحلية وحدها إلى أن"
                      " يكتمل الإعداد." if res.get("lan") else ""))

    # ══════════ الخيط الخلفي ══════════
    def _run(self, fn, done, wait_text):
        if self._job is not None:
            return
        box = {}

        def work():
            try:
                box["res"] = fn()
            except Exception as e:                  # noqa: BLE001
                box["err"] = e
                return
            # رمز QR يُرسم هنا لا على خيط الواجهة
            try:
                from services.photo_qr import qr_png_bytes
                res = box["res"] if isinstance(box["res"], dict) else {}
                for u in (res.get("url"), res.get("lan")):
                    if u and u not in self._qr:
                        self._qr[u] = qr_png_bytes(u, box_size=5)
            except Exception:                       # noqa: BLE001
                pass
        self._job = (threading.Thread(target=work, daemon=True), box, done)
        for b in (self.btn_on, self.btn_off, self.btn_new,
                  self.btn_check, self.btn_adopt):
            b.setEnabled(False)
        self.status.setText(f"<span style='color:#776b5e'>{wait_text}</span>")
        self._job[0].start()
        self._timer.start()

    def _poll(self):
        if self._job is None or self._job[0].is_alive():
            return
        _t, box, done = self._job
        self._job = None
        self._timer.stop()
        for b in (self.btn_on, self.btn_off, self.btn_new,
                  self.btn_check, self.btn_adopt):
            b.setEnabled(True)
        if "err" in box:
            self._show(None, f"<span style='color:#a4262c'>{box['err']}</span>")
            return
        done(box.get("res") or {})

    # ══════════ الإجراءات ══════════
    def enable(self):
        try:
            from database.database import db
            with db() as conn:
                mw.set_mode(conn, self.mode.currentData(),
                            self.user.get("username"))
        except Exception as e:
            err(self, e)
            return
        uname = self.user.get("username")

        def _done(res):
            from ui.link_quick_dialog import report_link
            report_link(self.user)
            self._cloud_kick()
            self._show_activate(res)
            self._keeper_now()
        self._run(lambda: mw.activate(uname), _done,
                  "جارٍ تفعيل الرابط… (قد يستغرق ثواني)")

    @staticmethod
    def _cloud_kick():
        """تفعيلٌ أو إيقافٌ أو رمزٌ جديد: تُحدَّث النسخة السحابية الآن."""
        try:
            from services import link_cloud
            link_cloud.kick()
        except Exception:
            pass

    def disable(self):
        uname = self.user.get("username")
        def _done(_r):
            self._show(None, "<span style='color:#776b5e'>الرابط موقوف — لا"
                             " يُفتح من أي مكان</span>")
            self._cloud_kick()
            self._keeper_now()
        self._run(lambda: mw.deactivate(uname), _done, "جارٍ الإيقاف…")

    def new_link(self):
        if not ask(self, "إنشاء رابطٍ جديد؟\n\nالرابط القديم يبطل فوراً ولا"
                         " يُفتح بعدها — أرسل الجديد للمدير."):
            return
        try:
            from database.database import db
            with db() as conn:
                mw.regenerate(conn, self.user.get("username"))
        except Exception as e:
            err(self, e)
            return
        self.enable()

    # ══════════ اعتماد الرابط القديم (5.12.136) ══════════
    def _ask_old(self):
        from services import link_adopt
        clip = QtWidgets.QApplication.clipboard().text()
        d = QtWidgets.QInputDialog(self)
        d.setWindowTitle("اعتماد رابطي القديم")
        d.setLayoutDirection(QtCore.Qt.RightToLeft)
        d.setInputMode(QtWidgets.QInputDialog.TextInput)
        d.setLabelText("الصق رابط المدير القديم كما هو في جوالك — فيصير هو"
                       " رابط هذا الجهاز:")
        d.setTextValue(clip.strip() if link_adopt.parse(clip) else "")
        d.setOkButtonText("اعتماد")
        d.setCancelButtonText("إلغاء")
        for e in d.findChildren(QtWidgets.QLineEdit):
            e.setLayoutDirection(QtCore.Qt.LeftToRight)
            e.setAlignment(QtCore.Qt.AlignLeft)
        d.resize(620, d.sizeHint().height())
        return d.textValue() if d.exec_() == QtWidgets.QDialog.Accepted \
            else None

    def adopt_old(self):
        from services import link_adopt
        text = self._ask_old()
        if not (text or "").strip():
            return
        if not link_adopt.parse(text):
            err(self, "هذا ليس رابط المدير كاملاً.\n\nانسخه من جوالك كما هو: فيه"
                      " ts.net ثم /m/ ثم الرمز.")
            return
        uname, keep = self.user.get("username"), self._raw

        def work():
            try:
                return link_adopt.adopt(text, uname)
            except ValueError as e:
                return {"ok": False, "step": "refused", "message": str(e)}

        def done(res):
            if res.get("step"):              # لم يُمسّ شيء: الرابط الحالي كما كان
                return self._show(keep, self._adopt_help(res))
            i = self.mode.findData(res.get("mode"))
            if i >= 0:
                self.mode.setCurrentIndex(i)
            from ui.link_quick_dialog import report_link
            report_link(self.user)
            self._cloud_kick()
            self._keeper_now()
            if not res.get("ok"):
                return self._show_activate(res)
            self._show(res["url"], (
                "<span style='color:#1E6B33'><b>✔ اعتُمد رابطك القديم نفسه</b> —"
                " هو الآن رابط هذا الجهاز، ولا حاجة لإرسال غيره لأحد.</span>"
                "<br>" + (ROAD if res.get("mode") == "funnel" else "")))
        self._run(work, done, "جارٍ اعتماد رابطك القديم… (قد يستغرق نصف دقيقة)")

    @staticmethod
    def _adopt_help(res):
        """سببٌ واحد وما يُفعل — ورابطك الحالي يبقى يعمل."""
        s, page = res["step"], res.get("page")
        name = res.get("name") or ""
        open_ = f"<a href='{page}'>افتح أجهزتك في Tailscale</a>" if page else ""
        todo = {
            "taken": f"١. {open_}<br>٢. الكمبيوتر <b>القديم</b> ({name}): اضغط ⋯"
                     " ثم Edit machine name، وألغِ علامة Auto-generate،"
                     " واكتب <b>old-pc</b> ثم احفظ.<br>٣. ارجع هنا واضغط"
                     " «📌 اعتماد رابطي القديم» مرةً أخرى.",
            "fixed_name": f"١. {open_}<br>٢. <b>هذا</b> الكمبيوتر: اضغط ⋯ ثم"
                          f" Edit machine name، واكتب <b>{name}</b> ثم احفظ."
                          "<br>٣. ارجع هنا واضغط «📌 اعتماد رابطي القديم»"
                          " مرةً أخرى.",
            "account": "سجّل الخروج من Tailscale على هذا الجهاز، ثم ادخل"
                       " بالحساب الذي كان على الكمبيوتر القديم، ثم أعد المحاولة."
                       f"<br><span dir='ltr'>{res.get('want')} ≠"
                       f" {res.get('have')}</span>",
        }.get(s, "")
        if res.get("login_url"):
            todo = f"<a href='{res['login_url']}'>افتح تسجيل الدخول في Tailscale</a>"
        if s == "set" and open_:
            todo = f"{open_} وسمّ هذا الكمبيوتر <b>{name}</b>، ثم أعد المحاولة."
        return (f"<span style='color:#a4262c'><b>{res.get('message')}</b></span>"
                " <span style='color:#776b5e'>— رابطك الحالي يبقى كما هو.</span>"
                + (f"<br>{todo}" if todo else ""))

    # ══════════ فحص الرابط ══════════
    def check(self):
        keep = self._html

        def done(items):
            # سطر الحال يعود كما كان (كان يبقى «جارٍ فحص الرابط…» بعد الفحص)
            if keep:
                self._show(self._raw, keep)
            self._show_diag(items)
        self._run(mw.diagnose, done,
                  "جارٍ فحص الرابط من البرنامج إلى الإنترنت… "
                  "(قد يستغرق نصف دقيقة)")

    @staticmethod
    def diag_text(items):
        """النتيجة نصّاً — تُنسخ وتُرسل كما هي."""
        mark = {True: "✔", False: "✘", None: "•"}
        out = []
        for it in items:
            out.append(f"{mark[it['ok']]} {it['title']}")
            if it["detail"]:
                out.append("    " + it["detail"].replace("\n", "\n    "))
        return "\n".join(out)

    @staticmethod
    def verdict(items):
        """جملة الخلاصة: أين انقطع الطريق — أو أن الرابط سليم."""
        bad = [i for i in items if i["ok"] is False]
        pub = [i for i in items if i["key"] == "public"]
        if not bad and pub and pub[0]["ok"]:
            return (True, "الرابط يعمل من الإنترنت ✔ — إن لم يُفتح على "
                    "جوال المدير: تأكّد أنه يفتح الرابط الذي يبدأ بـ "
                    "https:// (لا رابط 192.168) وأن الإنترنت في الجوال "
                    "يعمل، وجرّب متصفحاً آخر (كروم/سفاري).")
        if not bad and pub:
            return (True, "الجهاز سليم — ولم يتيسّر فحص الرابط من الإنترنت الآن."
                    " جرّبه من جوالٍ على بيانات الجوال (بلا Wi-Fi).")
        if not bad:
            return (True, "لا عطل في البرنامج — الرابط المتاح الآن رابط "
                    "الشبكة المحلية، فيُفتح والجوال على شبكة Wi-Fi نفسها.")
        b = bad[0]
        return (False, f"موضع الانقطاع: {b['title']}.")

    def _show_diag(self, items):
        import html as _h
        ok, head = self.verdict(items)
        color = {True: "#1E6B33", False: "#a4262c", None: "#776b5e"}
        mark = {True: "✔", False: "✘", None: "•"}
        rows = []
        for it in items:
            det = ""
            if it["detail"]:
                det = ("<div style='color:#555;font-size:12px;"
                       "white-space:pre-wrap' dir='auto'>"
                       f"{_h.escape(it['detail'][:1500])}</div>")
            rows.append(
                f"<div style='margin:6px 0'><b style='color:"
                f"{color[it['ok']]}'>{mark[it['ok']]}</b> "
                f"<b>{_h.escape(it['title'])}</b>{det}</div>")
        dlg = QtWidgets.QDialog(self)
        dlg.setWindowTitle("فحص رابط المدير")
        dlg.resize(720, 560)
        lay = QtWidgets.QVBoxLayout(dlg)
        top = QtWidgets.QLabel(head)
        top.setWordWrap(True)
        top.setStyleSheet(f"font-weight:bold;font-size:15px;color:"
                          f"{color[ok]}")
        lay.addWidget(top)
        view = QtWidgets.QTextBrowser()
        view.setOpenExternalLinks(True)
        view.setHtml("".join(rows))
        lay.addWidget(view, 1)
        btns = QtWidgets.QHBoxLayout()
        fixes = {it["fix"]: it for it in items if it["fix"]
                 and it["ok"] is not True}

        def _btn(text, fn):
            b = kit.PushButton(text)
            b.clicked.connect(fn)
            btns.addWidget(b)
            return b

        if "firewall" in fixes:
            def _fw():
                if mw.firewall_allow():
                    info(dlg, "وافق على نافذة ويندوز التي ظهرت، ثم اضغط "
                              "«🔎 فحص الرابط» مرةً أخرى.")
                else:
                    err(dlg, "تعذّر طلب الإذن من ويندوز — شغّل البرنامج "
                             "كمسؤول وأعد المحاولة.")
            _btn("🛡 السماح عبر جدار الحماية", _fw)
        if "activate" in fixes:
            def _act():
                dlg.accept()
                self.enable()
            _btn("↻ إعادة تفعيل الرابط", _act)
        for key, label in (("ts_install", "⬇ تنزيل Tailscale"),
                           ("ts_login", "🔑 تسجيل الدخول في Tailscale")):
            if key in fixes:
                u = fixes[key].get("url") or "https://tailscale.com/download"
                _btn(label, lambda _=False, u=u:
                     QtGui.QDesktopServices.openUrl(QtCore.QUrl(u)))
        txt = self.diag_text(items)

        def _copy():
            QtWidgets.QApplication.clipboard().setText(txt)
            top.setText(head + "  —  📋 نُسخت النتيجة، أرسلها للدعم.")
        _btn("📋 نسخ النتيجة", _copy)
        btns.addStretch(1)
        close = kit.PushButton("إغلاق")
        close.clicked.connect(dlg.accept)
        btns.addWidget(close)
        lay.addLayout(btns)
        self._diag = dlg
        dlg.exec_()

    def save_pin(self, clear=False):
        try:
            from database.database import db
            with db() as conn:
                mw.set_pin(conn, "" if clear else self.pin.text(),
                           self.user.get("username"))
            self.pin.clear()
            self._pin_label(not clear)
            info(self, "أُلغي رمز الدخول." if clear else
                 "حُفظ رمز الدخول — يُطلب مرةً على جوال المدير ويُحفظ فيه"
                 " 30 يوماً.")
        except Exception as e:
            err(self, e)

    def copy(self):
        if self.url.text():
            QtWidgets.QApplication.clipboard().setText(self.url.text())
            self.status.setText(self.status.text()
                                + "<br>📋 نُسخ الرابط — الصقه في واتساب.")

    def open_url(self):
        if self.url.text():
            QtGui.QDesktopServices.openUrl(QtCore.QUrl(self.url.text()))

    def open_vision(self):
        """صفحة البحث بالصورة على عنوان هذا الجهاز نفسه (127.0.0.1): آمنٌ عند
        المتصفّح كالرابط المشفّر، فيعمل المحرّك بكل أنوية المعالج."""
        from database.database import db
        from services import photo_server
        cur = photo_server.current()
        with db(readonly=True) as conn:
            st = mw.settings(conn)
        if not cur or not st.get("enabled") or not st.get("token"):
            err(self, "فعّل الرابط أولاً (✔ تفعيل الرابط) ثم اضغط الزر.")
            return
        QtGui.QDesktopServices.openUrl(QtCore.QUrl(
            f"http://127.0.0.1:{cur[1]}/{mw.PREFIX}/{st['token']}/vis"))

    def closeEvent(self, e):
        self._timer.stop()
        self._ctimer.stop()
        super().closeEvent(e)
