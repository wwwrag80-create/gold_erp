# -*- coding: utf-8 -*-
"""لوحة المدير العام — الحسابات وإيقاف المصانع، وصيانة هذا الجهاز.

**منذ 4.29 لا تحمل السحابة أي بيانات لمصنع.** كل مشترك يعمل على جهازه
ويحفظ نسخه عليه، ولا «يدخل كـ» أحدٌ أحداً (أُلغي انتحال الشخصية مع إلغاء
الرفع). ما بقي للمدير سحابياً:

* **الحسابات**: إنشاء حساب مصنع (أو مستخدم إضافي لمصنع قائم) وحذفه.
* **الإيقاف**: إيقاف حساب، أو المصنع كله بكل حساباته — فيتوقّف
  البرنامج عنده خلال دقائق (`services/licensing.AccountGuard`).
* **رابط المدير لكل حساب** (5.12.108): عنوانُه وحده، يرسله جهاز الحساب إن
  فُعِّل عليه وتُرك خيار المدير العام في نافذته (`services/link_share`).

وتبويب «هذا الجهاز» لنسخ المدير المحلية وصيانة قاعدته — كأي مصنع.
"""
from PyQt5 import QtCore, QtWidgets

from ui import kit

from database.database import db
from services import licensing, tenant
from ui.widgets.common import (ask, big_label, err, fill, info, make_table,
                               title_label, warn)
from ui.widgets.flow_layout import FlowLayout
from ui.widgets.table_fit import fit_columns

USER_COLS = ["اسم المستخدم", "المنشأة", "هوية المنشأة", "الصلاحية",
             "نوع النظام", "الاشتراك حتى", "الأجهزة", "الحالة",
             "رابط المدير"]
LINK_COL = len(USER_COLS) - 1

# 5.12.99: آخر قائمة حساباتٍ جُلبت — تُعرض إن تعذّرت السحابة لحظتها بدل
# جدولٍ فارغ (على جهاز المدير العام وحده: أسماء وهويات بلا كلمات مرور)
LIST_CACHE = "admin_accounts.json"
RETRY_TRIES = 3
RETRY_WAIT = 1.5


def _retry(fn, tries=RETRY_TRIES, wait=RETRY_WAIT):
    """تعثّرٌ عابر (الخادم مشغول · الشبكة) يُعاد وحده قبل أن يُقال «تعذّر»."""
    import time
    from services import cloud_auth
    for i in range(tries):
        try:
            return fn()
        except (cloud_auth.ServerBusy, TimeoutError, OSError):
            if i == tries - 1:
                raise
            time.sleep(wait * (i + 1))


def _cache_path():
    from pathlib import Path
    import config
    return Path(config.BASE_DIR) / "data" / LIST_CACHE


def save_list_cache(users, plans):
    import time
    try:
        p = _cache_path()
        p.parent.mkdir(parents=True, exist_ok=True)
        keep = ("username", "full_name", "tenant_id", "role", "is_active")
        from core import safefile
        safefile.write_json(p, {
            "at": time.time(),
            "users": [{k: u.get(k) for k in keep} for u in users or []],
            "plans": plans or {}})
    except Exception:
        pass


def load_list_cache():
    import json
    try:
        return json.loads(_cache_path().read_text(encoding="utf-8"))
    except Exception:
        return {}


def explain(e, d=None):
    """سبب التعذّر بكلماتٍ واضحة وما يُفعل — من الخطأ وفحص الإعدادات."""
    from services import cloud_auth
    d = d or {}
    msg = str(e).strip().splitlines()[0] if str(e).strip() else type(e).__name__
    if d and not (d.get("url") and d.get("pub")):
        return ("إعدادات السحابة ناقصة على هذا الجهاز — اضغط «🔍 فحص "
                "الإعدادات»")
    # 5.12.103: المشروع موقوف — كان يُقال «لا اتصال (الإنترنت)»
    if d.get("paused") or isinstance(e, cloud_auth.ProjectPaused):
        return cloud_auth.PAUSED_FIX
    if d and not d.get("reachable") or isinstance(
            e, (TimeoutError, OSError)) and not isinstance(e, ValueError):
        return "لا اتصال بالخادم الآن (الإنترنت) — يُعاد وحده بعد قليل"
    if cloud_auth._missing_fn(e) or (d and not d.get("rpc")):
        return ("دوال الإدارة غير موجودة على الخادم — نفّذ ملف "
                "cloud/admin_rpc.sql في Supabase")
    if cloud_auth.is_token_error(e):
        return ("صلاحية الإدارة على هذا الجهاز تحتاج تجديداً — اضغط "
                "«↻ تحديث القائمة» وأدخل كلمة مرور المدير العام")
    return msg


class SuperAdminScreen(QtWidgets.QWidget):
    # ══ تأكيد الهوية قبل فتح الشاشة ══
    # هذه الشاشة تدير المصانع والنظام السحابي كله، فخطؤها يمسّ كل
    # العملاء لا مصنعاً واحداً. فهي طبقة ثانية بعد تسجيل الدخول: حتى
    # لو تُرك الجهاز مفتوحاً لا تُفتح بنقرة.
    # 5.0: **كلمة مرور المدير العام نفسه** لا رمزٌ ثابت مكتوبٌ في الشيفرة
    # — كان الرمز مقروءاً لكل من رأى الشيفرة أو فكّ الملف التنفيذي.
    # 5.12.143: أو رمزٌ يضعه هو للشاشة (`services/screen_code`) — بصمتُه على
    # جهازه وحده.
    _unlocked = False

    @staticmethod
    def _password_ok(username, plain):
        """كلمة المرور تطابق حساب المستخدم الحالي (سحابياً أو محلياً)."""
        if not username or not plain:
            return False
        try:
            from services import cloud_auth
            from services.auth import verify_password
            c = cloud_auth._cache_get(username)
            if c and c.get("password_hash") and verify_password(
                    plain, c["password_hash"]):
                return True
        except Exception:
            pass
        try:
            from services import auth as local_auth
            if local_auth.verify_login(username, plain):
                return True
        except Exception:
            pass
        # 5.6.0: بصمةٌ محلية قديمة (غُيّرت كلمة المرور من جهازٍ آخر) كانت
        # تُرفض بها كلمة المرور الصحيحة — فيُتحقَّق منها سحابياً قبل الرفض
        try:
            from services import cloud_auth
            row = cloud_auth._secure_login(username, plain, timeout=12)
            if row:
                cloud_auth._cache_put(username, row)
                if row.get("admin_token"):
                    cloud_auth.save_admin_token(row["admin_token"])
                return True
        except Exception:
            pass
        return False

    @classmethod
    def request_access(cls, parent=None, username=None):
        """يطلب رمز الشاشة (5.12.143) — وبلا رمزٍ موضوع كلمة مرور المدير
        العام. مرة واحدة لكل تشغيل."""
        if username is None:
            username = ((getattr(parent, "user", None) or {})
                        .get("username") or "")
        if cls._unlocked is True or (username and cls._unlocked == username):
            return True
        from ui.screen_code_dialog import AccessDialog
        dlg = AccessDialog(parent, username, cls._password_ok)
        ok = dlg.exec_() == QtWidgets.QDialog.Accepted
        dlg.deleteLater()           # لا تبقى كلمة المرور في نافذةٍ مخفية
        if not ok:
            return False
        cls._unlocked = username
        if dlg.forgot:              # نسي رمزه ودخل بكلمة مروره: يضع غيره
            cls.change_code(parent, username, verified=True)
        return True

    @classmethod
    def change_code(cls, parent, username, verified=False):
        """«🔑 تغيير رمز الشاشة»."""
        from ui.screen_code_dialog import CodeDialog
        dlg = CodeDialog(parent, username, cls._password_ok, verified)
        ok = dlg.exec_() == QtWidgets.QDialog.Accepted
        dlg.deleteLater()
        if ok:
            kit.notify(parent, dlg.done_text)

    def title_widgets(self):
        """زرّ الرمز بجوار اسم الشاشة في الشريط العلوي."""
        return [self.btn_code]

    _fetched = QtCore.pyqtSignal(object)

    def __init__(self, user):
        super().__init__()
        self.user = user
        self.factories = []
        self._load_no = 0            # رقم آخر جلبٍ — فلا تكتب نتيجةٌ أقدم
        self._fetching = False
        self._fetched.connect(self._on_fetched)

        # 5.12.143: رمزٌ لهذه الشاشة وحدها يضعه المدير ويغيّره
        self.btn_code = kit.PushButton("🔑 تغيير رمز الشاشة")
        self.btn_code.setObjectName("ghost")
        self.btn_code.setToolTip("الرمز الذي تُفتح به هذه الشاشة على هذا"
                                 " الجهاز — غير كلمة مرور الدخول")
        self.btn_code.clicked.connect(lambda *_: self.change_code(
            self, (self.user or {}).get("username") or ""))

        tabs = QtWidgets.QTabWidget()
        tabs.addTab(self._users_tab(), "الحسابات")
        tabs.addTab(self._maint_tab(), "هذا الجهاز — النسخ والصيانة")

        lay = QtWidgets.QVBoxLayout(self)
        lay.addWidget(title_label("الإدارة العامة"))
        note = QtWidgets.QLabel(
            "كل مشترك يعمل على جهازه ويحفظ بياناته ونسخه عليه — لا يُرفع "
            "منها شيء ولا يُستقبل. السحابة فيها الحسابات وحالتها، وعنوان "
            "رابط المدير لمن فعّله على جهازه: إنشاء المستخدمين وإيقاف "
            "الحسابات ونسخ روابطها من هنا.")
        note.setObjectName("cardSub")
        note.setWordWrap(True)
        lay.addWidget(note)
        lay.addWidget(tabs, 1)

    def _users_tab(self):
        """إنشاء حسابات المصانع وإدارتها — للمدير العام حصراً."""
        w = QtWidgets.QWidget()
        self.nu_factory = kit.LineEdit()
        self.nu_factory.setPlaceholderText("اسم المنشأة")
        self.nu_user = kit.LineEdit()
        self.nu_user.setPlaceholderText("اسم المستخدم")
        self.nu_pass = kit.LineEdit()
        self.nu_pass.setPlaceholderText("كلمة المرور")
        self.nu_pass.setEchoMode(QtWidgets.QLineEdit.Password)
        # 5.2.1: نوع النظام — والشاشات والاشتراك والأجهزة تُحدَّد بعده
        from services import plan as _plan
        self.nu_kind = kit.ComboBox()
        for _k, _label in _plan.TYPES:
            self.nu_kind.addItem(_label, _k)
        self.nu_kind.setToolTip("شامل · محلات · عميل — بعد «إنشاء الحساب» "
                                "تُحدَّد شاشاته ومدة اشتراكه وعدد أجهزته")
        self.nu_is_admin = kit.CheckBox("حساب مدير عام")
        self.nu_is_admin.toggled.connect(
            lambda on: self.nu_kind.setEnabled(not on))
        self.nu_is_admin.setToolTip(
            "المدير العام يرى شاشات الإدارة من أي نسخة")
        btn_new = kit.PushButton("➕ إنشاء الحساب")
        btn_new.setObjectName("homeBtn")
        btn_new.clicked.connect(self.create_factory_user)
        btn_load = kit.PushButton("↻ تحديث القائمة")
        btn_load.clicked.connect(self.load_users)
        btn_toggle = kit.PushButton("⛔ إيقاف / تفعيل الحساب")
        btn_toggle.clicked.connect(self.toggle_user)
        btn_fac_stop = kit.PushButton("⛔ إيقاف المنشأة كاملةً")
        btn_fac_stop.setToolTip("يوقف كل حسابات المنشأة المحدَّدة — فيتوقّف "
                                "البرنامج عنده خلال دقائق")
        btn_fac_stop.clicked.connect(lambda: self.set_factory(False))
        btn_fac_go = kit.PushButton("✔ تفعيل المنشأة")
        btn_fac_go.clicked.connect(lambda: self.set_factory(True))
        btn_add = kit.PushButton("➕ مستخدم إضافي لهذه المنشأة")
        btn_add.setToolTip("حساب دخول ثانٍ للمنشأة المحدَّدة نفسها")
        btn_add.clicked.connect(self.add_user_to_factory)
        btn_plan = kit.PushButton("⚙ النوع والشاشات والاشتراك والأجهزة")
        btn_plan.setObjectName("homeBtn")
        btn_plan.setToolTip("نوع النظام · الشاشات الظاهرة · آخر يوم في "
                            "الاشتراك · عدد الأجهزة — للحساب المحدَّد")
        btn_plan.clicked.connect(self.edit_plan)
        # 5.12.108: رابط المدير لكل حساب — يُنسخ ويُفتح من جهاز المدير العام
        btn_link = kit.PushButton("🔗 رابط المدير لهذا الحساب")
        btn_link.setObjectName("homeBtn")
        btn_link.setToolTip("رابط الحساب المحدَّد: نسخ · فتح · هل يعمل الآن")
        btn_link.clicked.connect(lambda *_: self.show_link())
        # 5.5: تعديل أي حساب · وتجهيز قائمته وهويته قبل تسليمه
        btn_edit = kit.PushButton("✎ تعديل الحساب")
        btn_edit.setToolTip("الاسم الظاهر · اسم المنشأة أو المحل · كلمة مرور "
                            "جديدة — للحساب المحدَّد")
        btn_edit.clicked.connect(self.edit_account)
        btn_prof = kit.PushButton("☰ تجهيز القائمة والهوية")
        btn_prof.setObjectName("homeBtn")
        btn_prof.setToolTip("ترتيب شاشات الحساب وأسمائها وشاشاتٌ داخل شاشات "
                            "· هوية المنشأة وشعارها — تصل جاهزةً عند دخوله")
        btn_prof.clicked.connect(self.edit_profile)
        btn_del = kit.PushButton("🗑 حذف الحساب نهائياً")
        btn_del.setObjectName("ghost")
        btn_del.clicked.connect(self.delete_user)
        btn_purge = kit.PushButton("🧹 حذف البيانات القديمة المرفوعة")
        btn_purge.setToolTip("يمسح من السحابة ما رفعته الإصدارات السابقة "
                             "من فواتير وقيود وسندات لكل المشتركين")
        btn_purge.clicked.connect(self.purge_old_cloud_data)

        btn_diag2 = kit.PushButton("🔍 فحص الإعدادات")
        btn_diag2.setToolTip("يوضّح ما إذا كانت المفاتيح مقروءة فعلاً")
        btn_diag2.clicked.connect(self.check_keys)
        # 5.12.101: رابط المشروع ومفتاحه العام يُدخلان هنا — كانت نسخة الملف
        # العام بلا إعدادات ولا طريق لإدخالها إلا ملفاً مخفياً
        btn_cloud = kit.PushButton("🔗 إعدادات السحابة")
        btn_cloud.setToolTip("رابط المشروع والمفتاح العام (لا المفتاح السري) —"
                             " يُجرَّبان على الخادم قبل الحفظ")
        btn_cloud.clicked.connect(lambda *_: self.edit_cloud())

        # 5.12.53: كانت الخانات والأزرار صفّين أفقيين (١١ زراً وخانة) يفرضان
        # على الشاشة ١٣٨٣ بكسلاً على الأقل — فتتمدّد خلف إطار النافذة
        # وتُسحب. الآن بطاقاتٌ مرتّبة: «حساب جديد» شبكةٌ من سطرين، والأزرار
        # مجموعةٌ بحسب ما تعمل عليه وتنطوي على سطرٍ جديد إن ضاق العرض.
        new_box = QtWidgets.QGroupBox("➕ حساب جديد")
        g = QtWidgets.QGridLayout(new_box)
        g.setHorizontalSpacing(10)
        g.setVerticalSpacing(8)
        g.addWidget(QtWidgets.QLabel("المنشأة / المحل:"), 0, 0)
        g.addWidget(self.nu_factory, 0, 1)
        g.addWidget(QtWidgets.QLabel("النوع:"), 0, 2)
        g.addWidget(self.nu_kind, 0, 3)
        g.addWidget(QtWidgets.QLabel("اسم المستخدم:"), 1, 0)
        g.addWidget(self.nu_user, 1, 1)
        g.addWidget(QtWidgets.QLabel("كلمة المرور:"), 1, 2)
        g.addWidget(self.nu_pass, 1, 3)
        g.addWidget(self.nu_is_admin, 2, 1, QtCore.Qt.AlignLeading
                    | QtCore.Qt.AlignVCenter)
        g.addWidget(btn_new, 2, 3)
        g.setColumnStretch(1, 3)
        g.setColumnStretch(3, 2)

        def _group(title, buttons):
            box = QtWidgets.QGroupBox(title)
            v = QtWidgets.QVBoxLayout(box)
            v.setContentsMargins(10, 8, 10, 10)
            v.setSpacing(6)
            for b in buttons:
                b.setSizePolicy(QtWidgets.QSizePolicy.Expanding,
                                QtWidgets.QSizePolicy.Fixed)
                v.addWidget(b)
            return box

        # عمود الأوامر بجوار الجدول: الجدول يأخذ ارتفاع الشاشة كله، والأوامر
        # مجموعةٌ بحسب ما تعمل عليه — وإن قصُرت النافذة مُرِّر العمود وحده
        side = QtWidgets.QWidget()
        sv = QtWidgets.QVBoxLayout(side)
        sv.setContentsMargins(0, 0, 4, 0)
        sv.setSpacing(10)
        sv.addWidget(_group("الحساب المحدَّد في الجدول",
                            [btn_link, btn_plan, btn_prof, btn_edit,
                             btn_add, btn_toggle, btn_del]))
        sv.addWidget(_group("المنشأة المحدَّدة كاملةً",
                            [btn_fac_stop, btn_fac_go]))
        sv.addWidget(_group("أدوات", [btn_load, btn_diag2, btn_cloud,
                                      btn_purge]))
        sv.addStretch(1)
        self.side_scroll = QtWidgets.QScrollArea()
        self.side_scroll.setWidgetResizable(True)
        self.side_scroll.setFrameShape(QtWidgets.QFrame.NoFrame)
        self.side_scroll.setHorizontalScrollBarPolicy(
            QtCore.Qt.ScrollBarAlwaysOff)
        self.side_scroll.setWidget(side)
        self.side_scroll.setFixedWidth(side.sizeHint().width() + 16)

        self.users_table = make_table()
        self.users_table.cellDoubleClicked.connect(
            lambda _r, c: self.show_link() if c == LINK_COL else None)
        note = QtWidgets.QLabel(
            "الحساب الجديد يُنشأ بهويةٍ فريدة، وكلمة المرور تُجزَّأ "
            "(PBKDF2) ولا تُخزَّن نصاً صريحاً. سلّم العميل نفس الملف "
            "التنفيذي واسم المستخدم وكلمة المرور — بياناته تبقى على جهازه، "
            "وتُخفى عنه شاشات الإدارة. الإيقاف يصل البرنامجَ خلال دقائق "
            "ويمنعه من الدخول ولو بلا إنترنت.")
        note.setObjectName("cardSub")
        note.setWordWrap(True)

        lay = QtWidgets.QVBoxLayout(w)
        lay.setSpacing(10)
        lay.addWidget(note)
        lay.addWidget(new_box)
        # 5.12.99: حال القائمة سطرٌ هنا (لا نافذة «فشل» فوق جدولٍ فارغ)
        srow = QtWidgets.QHBoxLayout()
        self.list_state = QtWidgets.QLabel("")
        self.list_state.setWordWrap(True)
        self.list_state.setTextInteractionFlags(
            QtCore.Qt.TextSelectableByMouse)
        srow.addWidget(self.list_state, 1)
        self.btn_retry = kit.PushButton("↻ إعادة المحاولة")
        self.btn_retry.clicked.connect(lambda *_: self.load_users())
        self.btn_retry.hide()
        srow.addWidget(self.btn_retry)
        lay.addLayout(srow)
        self._retry_timer = QtCore.QTimer(self)
        self._retry_timer.setSingleShot(True)
        self._retry_timer.timeout.connect(self._auto_retry)
        body = QtWidgets.QHBoxLayout()
        body.setSpacing(10)
        body.addWidget(self.users_table, 1)
        body.addWidget(self.side_scroll)
        lay.addLayout(body, 1)
        return w

    def check_keys(self):
        """يعرض حالة الإعدادات والاتصال بدقة."""
        try:
            from services import cloud_auth
            import app_config
            d = cloud_auth.diagnose()
            lines = [
                f"ملف الإعدادات: {app_config.ENV_FILE}",
                "",
                f"{'✔' if d['url'] else '✘'} رابط السحابة: "
                f"{d['url'] or 'غير مضبوط'}",
                f"{'✔' if d['pub'] else '✘'} المفتاح العام",
                f"{'✔' if d['reachable'] else '✘'} الاتصال بالخادم",
                f"{'✔' if d['rpc'] else '✘'} دوال الإدارة على الخادم",
                f"{'✔' if d.get('rpc_version') == d.get('expected') else '✘'}"
                f" إصدار الدوال: {d.get('rpc_version') or 'غير معروف'}"
                f" (المطلوب {d.get('expected')})",
                f"{'✔' if d['has_token'] else '—'} الرمز الإداري",
                "",
                d["message"],
            ]
            # 5.12.101: الحلّ بحسب السبب الفعلي — كان يقول «نفّذ admin_rpc.sql»
            # ولو كان الجهاز لا يعرف رابط السحابة أصلاً، وعنوانه «تم بنجاح»
            missing = not (d["url"] and d["pub"])
            if missing:
                lines += [
                    "",
                    "الحل: اضغط «🔗 إعدادات السحابة» وأدخل «رابط المشروع»",
                    "و«المفتاح العام» من Supabase ← Project Settings ← API.",
                ]
            elif d.get("paused"):
                lines += ["", "الحل: " + cloud_auth.PAUSED_FIX + "."]
            elif d.get("busy"):
                lines += ["", "الحل: انتظر دقيقة ثم أعد الفحص."]
            elif not d["reachable"]:
                lines += ["", "الحل: تأكّد من الإنترنت ثم أعد الفحص."]
            elif not d["rpc"]:
                lines += [
                    "",
                    "الحل: افتح Supabase ← SQL Editor",
                    "ونفّذ الملف:  admin_rpc.sql",
                ]
            elif d.get("rpc_version") != d.get("expected"):
                lines += ["", "الحل: نفّذ ملف admin_rpc.sql كاملاً في "
                              "Supabase ← SQL Editor."]
            elif not d["has_token"]:
                lines += [
                    "",
                    "الخطوة التالية: ضع علامة «حساب مدير عام»",
                    "واكتب اسم مستخدم وكلمة مرور ثم اضغط «إنشاء الحساب».",
                ]
            text = "\n".join(lines)
            if missing:
                if ask(self, text + "\n\nأتدخلهما الآن؟",
                       "إعدادات السحابة ناقصة"):
                    self.edit_cloud()
            elif d["rpc"] and d.get("rpc_version") == d.get("expected"):
                info(self, text, "فحص الإعدادات")
            else:
                warn(self, text, "فحص الإعدادات")
        except Exception as e:
            err(self, e)

    def edit_cloud(self):
        """5.12.101: «🔗 إعدادات السحابة» — رابط المشروع ومفتاحه العام.

        يُرفض المفتاح السري، ويُجرَّب الاثنان على الخادم قبل الحفظ، ويُحفظان
        في النسخة الاحتياطية بمجلد المستخدم (كختم ملف التثبيت) — لا في .env.
        يعيد True إن حُفظا."""
        from ui import cloud_settings_dialog as csd
        if not csd.edit(self, ask=ask, err=err, info=info):
            return False
        try:
            self.load_users()
        except Exception:
            pass
        return True

    def create_factory_user(self):
        try:
            from services import cloud_auth
            fac = self.nu_factory.text().strip()
            usr = self.nu_user.text().strip()
            pwd = self.nu_pass.text()
            if not (usr and pwd):
                raise ValueError("أدخل اسم المستخدم وكلمة المرور")
            if not self.nu_is_admin.isChecked() and not fac:
                raise ValueError("أدخل اسم المنشأة")
            if self.nu_is_admin.isChecked():
                # اسم المصنع اختياري لحساب المدير — نضمن قيمة دائماً
                r = self._admin(lambda: cloud_auth.create_admin(
                    usr, pwd, full_name=(fac or "الإدارة العامة")))
                info(self, f"أُنشئ حساب مدير عام: {r['username']}\n\n"
                           f"تستطيع الدخول به من أي نسخة، بما فيها "
                           f"الملف التنفيذي الموزَّع على العملاء.")
                self.nu_factory.clear()
                self.nu_user.clear()
                self.nu_pass.clear()
                self.nu_is_admin.setChecked(False)
                self.load_users()
                return
            # الاسم المستخدَم وكلمة المرور القصيرة يُقالان الآن — لا بعد
            # اختيار الشاشات والاشتراك (5.12.128)
            cloud_auth.check_new_user(usr, pwd, getattr(self, "users", None))
            # الخطة تُختار قبل الإنشاء — فلا يُنشأ حسابٌ ثم يُنسى ضبطه
            from ui.plan_dialog import PlanDialog
            dlg = PlanDialog(self, f"الحساب الجديد «{fac}» — الشاشات "
                                   "والاشتراك والأجهزة")
            # النوع المختار في السطر ← شاشاته الافتراضية (سنة · جهاز واحد)
            dlg.kind.setCurrentIndex(max(0, dlg.kind.findData(
                self.nu_kind.currentData())))
            if dlg.exec_() != QtWidgets.QDialog.Accepted:
                return
            pv = dlg.values()
            r = self._admin(lambda: cloud_auth.create_user(
                usr, pwd, role=cloud_auth.ROLE_FACTORY,
                full_name=fac, factory_name=fac))
            plan_msg = ""
            try:
                self._admin(lambda: cloud_auth.set_plan(
                    r["tenant_id"], pv["type"], pv["screens"],
                    pv["expires_at"], pv["max_devices"]))
                plan_msg = "\n" + _plan_text(pv)
            except Exception as pe:
                plan_msg = (f"\n\n⚠ لم تُحفظ الخطة: {pe}\n"
                            "اضبطها لاحقاً من «⚙ النوع والشاشات…».")
            self.nu_factory.clear()
            self.nu_user.clear()
            self.nu_pass.clear()
            self.load_users()
            self.show_link(
                {"tenant_id": r["tenant_id"], "full_name": fac},
                head=f"✔ أُنشئ حساب «{fac}».\n\n"
                     f"اسم المستخدم : {r['username']}\n"
                     f"هوية المنشأة  : {r['tenant_id']}{plan_msg}\n\n"
                     f"سلّم العميل الملف التنفيذي مع اسم المستخدم "
                     f"وكلمة المرور فقط.")
        except Exception as e:
            err(self, e)

    # ══ 5.12.108: رابط المدير لكل حساب ══
    def _fetch_links(self, tid=None, users=None):
        """يجلب الروابط (في خيطٍ جانبي): ما أرسلته أجهزة الحسابات وما على
        هذا الجهاز. ولحسابٍ واحد يعيد (روابطه، هل دوال الخادم قديمة؟)."""
        from services import cloud_auth, link_share
        ids = [u.get("tenant_id") for u in (
            users if users is not None else getattr(self, "users", [])) or []]
        local = link_share.local_links(ids + [tid])
        try:
            cloud = cloud_auth.list_links()
        except Exception:                          # noqa: BLE001
            if tid is None or not local.get(tid):
                raise
            cloud = {}
        self.links = (cloud or {}, local, cloud is None)
        return self._links_of(tid)

    def _links_of(self, tid):
        from services import link_share
        cloud, local, old = getattr(self, "links", None) or ({}, {}, False)
        return link_share.merged(tid, cloud, local), old

    def show_link(self, account=None, head=""):
        """نافذة رابط الحساب: نسخ · فتح · حاله الآن — أو كيف يُفعَّل."""
        try:
            from services import plan
            from ui.account_link_dialog import AccountLinkDialog
            u = account or self._selected_user()
            tid = u.get("tenant_id")
            links, old = self._links_of(tid)
            p = (getattr(self, "plans", {}) or {}).get(tid) or {}
            dlg = AccountLinkDialog(
                self, u.get("full_name") or u.get("username") or tid,
                lambda: self._fetch_links(tid), head=head, links=links,
                need_sql=old, cloud=plan.cloud_ok(p),
                on_cloud=(lambda on: self._set_cloud(tid, on)) if p else None)
            if not links:
                dlg.refresh()
            dlg.exec_()
            self._fill_links()
        except Exception as e:
            err(self, e)

    def _fill_links(self):
        for i, u in enumerate(getattr(self, "users", []) or []):
            it = self.users_table.item(i, LINK_COL)
            if it is not None:
                it.setText(self._link_text(u.get("tenant_id")))

    def _link_text(self, tid):
        return "🔗 نسخ" if self._links_of(tid)[0] else "—"

    def _admin(self, fn):
        """ينفّذ عمليةً إدارية — وإن غاب الرمز الإداري أو انتهى طُلبت كلمة
        المرور هنا وجُدِّد ثم أُعيدت العملية (5.6.0)، بدل «سجّل الخروج ثم
        ادخل» الذي كان يوقف الشاشة كلها."""
        from services import cloud_auth
        from ui.widgets.common import cloud_call
        try:
            return cloud_call(fn, self)
        except Exception as e:                   # noqa: BLE001
            if not cloud_auth.is_token_error(e):
                raise
        got = self._ask_admin_login()
        if not got:
            raise ValueError("لم تُجدَّد صلاحية الإدارة — أُلغيت العملية")
        username, pwd = got
        cloud_call(lambda: cloud_auth.refresh_admin_token(username, pwd), self)
        return cloud_call(fn, self)

    def _admin_username(self):
        """اسم حساب المدير العام السحابي: الحالي — أو (إن دخل بحسابٍ محلي)
        آخر مديرٍ عام سحابي دخل على هذا الجهاز."""
        from services import cloud_auth
        me = ((self.user or {}).get("username") or "").strip()
        try:
            users = cloud_auth._cache_read().get("users", {}) or {}
        except Exception:
            users = {}
        if me.lower() in users or not users:
            return me
        sup = [n for n, r in users.items()
               if (r or {}).get("role") == cloud_auth.ROLE_SUPER]
        return sup[0] if sup else me

    def _ask_admin_login(self):
        """(اسم المستخدم، كلمة المرور) لحساب المدير العام السحابي — أو None.

        5.12.99: كانت تُطلب كلمة مرور الحساب الحالي وحده؛ فمن دخل بالحساب
        المحلي («admin») لم يجد ما يُجدَّد به — فتُرفض ويبقى الجدول فارغاً.
        الآن يُكتب اسم المدير العام السحابي نفسه (مُعبّأً إن عُرف)."""
        dlg = QtWidgets.QDialog(self)
        dlg.setWindowTitle("تجديد صلاحية الإدارة")
        dlg.setLayoutDirection(QtCore.Qt.RightToLeft)
        v = QtWidgets.QFormLayout(dlg)
        head = QtWidgets.QLabel("أدخل حساب المدير العام (السحابي) — يُجدَّد "
                                "الرمز وتكمل الشاشة بلا خروج:")
        head.setWordWrap(True)
        v.addRow(head)
        user = kit.LineEdit()
        user.setText(self._admin_username())
        pwd = kit.LineEdit()
        pwd.setEchoMode(QtWidgets.QLineEdit.Password)
        v.addRow("اسم المستخدم:", user)
        v.addRow("كلمة المرور:", pwd)
        bb = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Ok
                                        | QtWidgets.QDialogButtonBox.Cancel)
        bb.accepted.connect(dlg.accept)
        bb.rejected.connect(dlg.reject)
        v.addRow(bb)
        (pwd if user.text() else user).setFocus()
        self._login_dlg = (dlg, user, pwd)
        if dlg.exec_() != QtWidgets.QDialog.Accepted:
            return None
        u, p = user.text().strip(), pwd.text()
        return (u, p) if u and p else None

    def load_users(self):
        """5.12.99: التعثّر العابر يُعاد وحده، والتعذّر سطرٌ واضح في الشاشة مع
        آخر قائمةٍ محفوظة — لا نافذة «فشل» فوق جدولٍ فارغ."""
        from services import cloud_auth
        self._load_no += 1               # ما يجري في الخلفية صار أقدم
        self._fetching = False
        try:
            users = self._admin(lambda: _retry(cloud_auth.list_users))
        except Exception as e:                      # noqa: BLE001
            self._list_failed(e)
            return
        try:
            from ui.widgets.common import cloud_call
            plans = cloud_call(lambda: _retry(cloud_auth.list_plans), self)
        except Exception:
            plans = None
        if plans is None:      # تعذّرت الخطط وحدها: آخر ما حُفظ لها
            plans = (load_list_cache().get("plans") or {})
        self.users, self.plans = list(users or []), dict(plans or {})
        try:
            cloud_call(self._fetch_links, self)
        except Exception:                          # noqa: BLE001
            pass                 # تعذّرت الروابط وحدها: القائمة لا تتوقف لها
        self._listed()

    def _listed(self):
        self._fill_users()
        save_list_cache(self.users, self.plans)
        self._retry_n = 0
        self._say(True, f"✔ {len(self.users)} حساب — من السحابة الآن")

    def fetch_users(self):
        """5.12.113: فتح الشاشة لا ينتظر السحابة — تظهر فوراً بآخر قائمةٍ
        محفوظة، والجديد يُجلب في الخلفية ويُكتب مكانها حين يصل (كان الفتح
        يأخذ 3 ثوانٍ، و14 حين تتأخر السحابة)."""
        if self._fetching:
            return
        if not getattr(self, "users", None):
            c = load_list_cache()
            self.users = list(c.get("users") or [])
            self.plans = dict(c.get("plans") or {})
            self._fill_users()
        self.list_state.setText("⏳ يُحدَّث من السحابة…")
        self.list_state.setStyleSheet("")
        self.btn_retry.setVisible(False)
        self._load_no += 1
        self._fetching = True
        no = self._load_no

        def work():
            from services import cloud_auth
            r = {"no": no, "users": None, "plans": None, "err": None,
                 "diag": None}
            try:
                r["users"] = list(_retry(cloud_auth.list_users) or [])
                try:
                    r["plans"] = _retry(cloud_auth.list_plans)
                except Exception:                  # noqa: BLE001
                    pass             # تعذّرت الخطط وحدها: آخر ما حُفظ لها
                try:
                    self._fetch_links(users=r["users"])
                except Exception:                  # noqa: BLE001
                    pass
            except Exception as e:                 # noqa: BLE001
                r["err"] = e
                if not cloud_auth.is_token_error(e):
                    try:
                        r["diag"] = cloud_auth.diagnose()
                    except Exception:              # noqa: BLE001
                        pass
            try:
                self._fetched.emit(r)
            except RuntimeError:
                pass                 # أُغلقت الشاشة قبل أن يصل الردّ
        import threading
        threading.Thread(target=work, daemon=True,
                         name="admin-users").start()

    def _on_fetched(self, r):
        if r["no"] != self._load_no:
            return                   # جُلبت قائمةٌ أحدث بعدها
        self._fetching = False
        try:
            e = r["err"]
            if e is None:
                self.users = r["users"]
                self.plans = dict(r["plans"] if r["plans"] is not None else
                                  load_list_cache().get("plans") or {})
                self._listed()
                return
            from services import cloud_auth
            if cloud_auth.is_token_error(e):
                if self.isVisible():
                    self.load_users()    # يطلب كلمة المرور ويُكمل كما كان
                else:
                    self._say(False, "✘ تعذّر جلب الحسابات: " + explain(e))
                return
            self._list_failed(e, r["diag"] or {})
        except Exception as e:                     # noqa: BLE001
            self._say(False, "✘ تعذّر جلب الحسابات: " + explain(e))

    def _list_failed(self, e, d=None):
        try:
            if d is None:
                from services import cloud_auth
                from ui.widgets.common import cloud_call
                d = cloud_call(cloud_auth.diagnose, self, timeout=30)
        except Exception:
            d = None
        why = explain(e, d)
        cache = load_list_cache()
        if cache.get("users"):
            import datetime as _dt
            self.users = cache["users"]
            self.plans = cache.get("plans") or {}
            self._fill_users()
            at = _dt.datetime.fromtimestamp(cache.get("at") or 0)
            why += (f"\nالمعروض آخر قائمةٍ جُلبت ({at:%Y-%m-%d %H:%M}) — "
                    "الأوامر تعمل حين يعود الاتصال.")
        self._say(False, "✘ تعذّر جلب الحسابات: " + why)
        # انقطاعٌ عابر: يُعاد وحده بعد قليل (حتى ثلاث مرات)
        n = getattr(self, "_retry_n", 0)
        if ("لا اتصال" in why or "مشغول" in str(e)) and n < 3:
            self._retry_n = n + 1
            self._retry_timer.start(20_000 * (n + 1))

    def _auto_retry(self):
        if self.isVisible():
            self.fetch_users()

    def _say(self, ok, text):
        self.list_state.setText(text)
        self.list_state.setStyleSheet(
            "color:%s;font-weight:bold;" % ("#1E6B33" if ok else "#a4262c"))
        self.btn_retry.setVisible(not ok)

    def _set_cloud(self, tid, on):
        """5.12.141: النسخة السحابية لرابط حسابٍ واحد — وباقي خطته كما هي.

        تُقرأ خطته من الخادم أولاً: القائمة على الشاشة قد تكون أقدم منها.
        ويعيد: هل حُفظ؟ (وإلا قيل السبب)"""
        try:
            from services import cloud_auth, plan
            p = self._admin(cloud_auth.list_plans).get(tid)
            if not p:
                raise ValueError("لا خطة محفوظة لهذا الحساب — اضبطها من «⚙"
                                 " النوع والشاشات والاشتراك والأجهزة»")
            self._admin(lambda: cloud_auth.set_plan(
                tid, p["type"], plan.with_cloud(p, on), p["expires_at"],
                p["max_devices"]))
        except Exception as e:                         # noqa: BLE001
            err(QtWidgets.QApplication.activeWindow() or self, e)
            return False
        self.plans[tid] = dict(p, no_cloud=not on)
        self._note_cloud(tid, on)
        return True

    @staticmethod
    def _note_cloud(tid, on):
        """والحساب نفسه إن كان على هذا الجهاز: ينطبق الآن. حُفظ في الخادم من
        قبل — فتعذّره هنا لا يُقال «فشل»؛ يصله مع الدخول التالي."""
        try:
            from services import cloud_auth
            cloud_auth.note_cloud(tid, on)
        except Exception:                              # noqa: BLE001
            pass

    def edit_plan(self):
        """نوع النظام والشاشات والاشتراك والأجهزة — للحساب المحدَّد."""
        try:
            from services import cloud_auth
            from ui.plan_dialog import PlanDialog
            u = self._selected_user()
            if u.get("role") == "super_admin":
                raise ValueError("المدير العام بلا قيود — اختر حساب منشأة")
            tid = u.get("tenant_id")
            cur = (getattr(self, "plans", {}) or {}).get(tid)
            name = u.get("full_name") or tid

            def reset():
                if not ask(self, f"تفريغ قائمة أجهزة «{name}»؟\n\n"
                                 "يُسجَّل كل جهازٍ من جديد عند دخوله التالي "
                                 "(حتى العدد المسموح)."):
                    return False
                self._admin(lambda: cloud_auth.reset_devices(tid))
                return True
            dlg = PlanDialog(self, f"«{name}» — الشاشات والاشتراك والأجهزة",
                             current=cur,
                             devices_used=(cur or {}).get("devices_used"),
                             on_reset_devices=reset)
            if dlg.exec_() != QtWidgets.QDialog.Accepted:
                return
            pv = dlg.values()
            self._admin(lambda: cloud_auth.set_plan(
                tid, pv["type"], pv["screens"], pv["expires_at"],
                pv["max_devices"]))
            self._note_cloud(tid, not pv["no_cloud"])
            info(self, f"حُفظت خطة «{name}».\n\n{_plan_text(pv)}\n\n"
                       "تنطبق عند دخوله التالي.")
            self.load_users()
        except Exception as e:
            err(self, e)

    def edit_account(self):
        """تعديل أي حساب: الاسم · اسم المصنع · كلمة المرور (3.2.0)."""
        try:
            from ui.account_profile_dialog import EditAccountDialog
            u = self._selected_user()
            dlg = EditAccountDialog(self, u)
            if dlg.exec_() == QtWidgets.QDialog.Accepted:
                info(self, f"عُدِّل الحساب «{u.get('username')}».")
                self.load_users()
        except Exception as e:
            err(self, e)

    def edit_profile(self):
        """ترتيب قائمة الحساب وأسماء شاشاته وهويته وشعاره (3.2.0)."""
        try:
            from ui.account_profile_dialog import AccountProfileDialog
            u = self._selected_user()
            if u.get("role") == "super_admin":
                raise ValueError("المدير العام بلا ملف — اختر حساب منشأة أو "
                                 "محل أو عميل")
            tid = u.get("tenant_id")
            cur = (getattr(self, "plans", {}) or {}).get(tid) or {}
            # قائمةٌ فارغة في الخطة = كل الشاشات (كما في `plan.allowed`)
            screens = cur.get("screens") or None
            from services import cloud_auth
            self._admin(lambda: cloud_auth.get_profile(tid))
            dlg = AccountProfileDialog.create(self, tid,
                                              u.get("full_name") or tid,
                                              screens=screens, user=self.user)
            if dlg is not None:
                dlg.exec_()
        except Exception as e:
            err(self, e)

    def _fill_users(self):
        """جدول الحسابات — حسابات المصنع الواحد متجاورة."""
        self.users = sorted(
            getattr(self, "users", []) or [],
            key=lambda u: (u.get("role") == "super_admin",
                           u.get("full_name") or "", u.get("username", "")))
        from ui.plan_dialog import summary
        plans = getattr(self, "plans", {}) or {}
        rows = []
        for u in self.users:
            sup = u.get("role") == "super_admin"
            pk, pe, pd = (("—", "—", "—") if sup
                          else summary(plans.get(u.get("tenant_id"))))
            rows.append((u.get("username", ""), u.get("full_name") or "—",
                         u.get("tenant_id", ""),
                         "المدير العام" if sup else "حساب",
                         pk, pe, pd,
                         "نشط" if u.get("is_active") else "موقوف",
                         self._link_text(u.get("tenant_id"))))
        fill(self.users_table, USER_COLS, rows)
        fit_columns(self.users_table, [13, 18, 22, 10, 10, 13, 8, 8, 10])

    def delete_user(self):
        """يحذف حساب مصنع نهائياً من السحابة."""
        try:
            from services import cloud_auth
            i = self.users_table.currentRow()
            if not (0 <= i < len(getattr(self, "users", []))):
                raise ValueError("اختر حساباً من الجدول")
            u = self.users[i]
            if u.get("role") == "super_admin":
                if not ask(self, "هذا حساب مدير عام.\n"
                                 "حذفه قد يمنعك من الدخول إن كان حسابك.\n\n"
                                 "متأكد؟"):
                    return
            if not ask(self, f"حذف حساب «{u.get('username')}» نهائياً؟\n\n"
                             f"لن يستطيع الدخول بعدها إطلاقاً.\n"
                             f"(بياناته المحلية والسحابية تبقى كما هي)\n\n"
                             f"هذا الإجراء لا يمكن التراجع عنه."):
                return
            self._admin(lambda: cloud_auth.delete_user(u.get("username")))
            info(self, f"حُذف حساب «{u.get('username')}» نهائياً.")
            self.load_users()
        except Exception as e:
            err(self, e)

    def toggle_user(self):
        try:
            from services import cloud_auth
            i = self.users_table.currentRow()
            if not (0 <= i < len(getattr(self, "users", []))):
                raise ValueError("اختر حساباً من الجدول")
            u = self.users[i]
            new_state = not bool(u.get("is_active"))
            word = "تفعيل" if new_state else "إيقاف"
            if not ask(self, f"{word} حساب «{u.get('username')}»؟"
                             + ("\n\nسيُمنع من الدخول عند أول اتصال."
                                if not new_state else "")):
                return
            self._admin(lambda: cloud_auth.set_user_active(
                u.get("username"), new_state))
            info(self, f"تم {word} الحساب.")
            self.load_users()
        except Exception as e:
            err(self, e)

    def _selected_user(self):
        i = self.users_table.currentRow()
        if not (0 <= i < len(getattr(self, "users", []))):
            raise ValueError("اختر حساباً من الجدول")
        return self.users[i]

    def set_factory(self, active):
        """يوقف المصنع المحدَّد بكل حساباته أو يفعّله."""
        try:
            u = self._selected_user()
            if u.get("role") == "super_admin":
                raise ValueError("هذا حساب المدير العام — اختر حساب منشأة")
            tid = u.get("tenant_id")
            accts = licensing.factory_accounts(self.users, tid)
            name = u.get("full_name") or tid
            word = "تفعيل" if active else "إيقاف"
            names = "، ".join(a.get("username", "") for a in accts)
            if not ask(self, f"{word} المنشأة «{name}» كاملةً؟\n\n"
                             f"حساباته: {names}\n\n"
                             + ("سيتوقّف البرنامج عنده خلال دقائق، ولا "
                                "يستطيع الدخول ولو بلا إنترنت.\n"
                                "بياناته على جهازه لا تُمسّ."
                                if not active else
                                "يستطيع الدخول والعمل من جديد.")):
                return
            users = list(self.users)
            try:
                n = self._admin(lambda: licensing.set_factory_active(
                    tid, active, users=users))
            except licensing.PartialFactoryChange as pe:
                if pe.changed:
                    self.load_users()        # الجدول بالحالة الفعلية
                raise
            info(self, f"تم {word} المنشأة «{name}» — {n} حساب تغيّر.")
            self.load_users()
        except Exception as e:
            err(self, e)

    def add_user_to_factory(self):
        """مستخدم إضافي لمصنعٍ قائم — بالهوية نفسها وعلى جهازه نفسه."""
        try:
            from services import cloud_auth
            u = self._selected_user()
            if u.get("role") == "super_admin":
                raise ValueError("اختر حساب منشأة")
            fac = u.get("full_name") or u.get("tenant_id")
            usr, ok = QtWidgets.QInputDialog.getText(
                self, "مستخدم إضافي", f"اسم المستخدم الجديد لمنشأة «{fac}»:")
            if not ok or not usr.strip():
                return
            pwd, ok = QtWidgets.QInputDialog.getText(
                self, "مستخدم إضافي", "كلمة المرور:",
                QtWidgets.QLineEdit.Password)
            if not ok or not pwd:
                return
            # 5.12.71: مستخدمٌ جديد لمصنعٍ موقوف كان يُنشأ نشطاً — فيعود
            # المصنع يعمل (يدخل به ورابطه يعود) دون أن يُفعَّل. الآن يُنشأ
            # موقوفاً مثل حساباته، ويعمل كلّه معاً عند «تفعيل المنشأة»
            stopped = licensing.factory_suspended(self.users,
                                                  u.get("tenant_id"))
            r = self._admin(lambda: cloud_auth.create_user(
                usr.strip(), pwd, role=cloud_auth.ROLE_FACTORY,
                tenant_id=u.get("tenant_id"), full_name=fac,
                factory_name=fac))
            if stopped:
                self._admin(lambda: cloud_auth.set_user_active(
                    r["username"], False))
            info(self, f"أُنشئ المستخدم «{r['username']}» لمنشأة «{fac}»."
                 + ("\n\nالمنشأة موقوفة، فأُنشئ موقوفاً مثل حساباتها — "
                    "ويعمل معها عند «تفعيل المنشأة»." if stopped else ""))
            self.load_users()
        except Exception as e:
            err(self, e)

    def purge_old_cloud_data(self):
        """يمسح ما رفعته الإصدارات السابقة — مرةً واحدة تكفي."""
        try:
            from services import cloud_auth
            users = getattr(self, "users", None) or cloud_auth.list_users()
            tids = sorted({u.get("tenant_id") for u in users
                           if u.get("tenant_id")})
            if not tids:
                raise ValueError("لا حسابات في القائمة — اضغط «تحديث» أولاً")
            if not ask(self, f"حذف البيانات القديمة المرفوعة لـ{len(tids)} "
                             "منشأة من السحابة؟\n\n"
                             "فواتير وقيود وسندات رفعتها الإصدارات السابقة. "
                             "البيانات على أجهزة المشتركين لا تُمسّ، والحسابات "
                             "تبقى كما هي."):
                return
            ok, bad = 0, []
            for t in tids:
                try:
                    cloud_auth._admin_call(
                        "admin_wipe_tenant",
                        {"p_token": cloud_auth._need_token(),
                         "p_tenant": t})
                    ok += 1
                except Exception as ex:
                    bad.append(f"{t}: {str(ex)[:80]}")
            info(self, f"مُسحت البيانات القديمة لـ{ok} منشأة."
                       + ("\n\nتعذّر:\n" + "\n".join(bad) if bad else "")
                       + "\n\nوملفات النسخ السحابية القديمة تُحذف من "
                         "لوحة Supabase ← Storage ← factory-backups.")
        except Exception as e:
            err(self, e)

    def _maint_tab(self):
        w = QtWidgets.QWidget()
        btn_now = kit.PushButton("💾 أخذ نسخة احتياطية الآن")
        btn_now.setObjectName("homeBtn")
        btn_now.clicked.connect(self.backup_now)
        btn_list = kit.PushButton("↻ تحديث القائمة")
        btn_list.clicked.connect(self.load_backups)
        btn_health = kit.PushButton("🩺 فحص سلامة النظام")
        btn_health.setToolTip(
            "يتحقق من توازن كل القيود وسلامة قاعدة البيانات")
        btn_health.clicked.connect(self.check_health)
        btn_restore = kit.PushButton("♻ استرجاع نسخة…")
        btn_restore.setObjectName("homeBtn")
        btn_restore.clicked.connect(self.open_restore)
        btn_tune = kit.PushButton("⚡ صيانة سريعة")
        btn_tune.setToolTip(
            "تنظيف طابور المزامنة المرفوع، دمج ملف WAL، وتحديث "
            "إحصاءات مخطِّط الاستعلام. آمن أثناء العمل ويستغرق ثوانيَ.")
        btn_tune.clicked.connect(self.run_maintenance)
        btn_compact = kit.PushButton("🗜 ضغط قاعدة البيانات")
        btn_compact.setToolTip(
            "يعيد بناء الملف بلا صفحات محرَّرة فيصغر حجمه ومعه كل "
            "نسخة احتياطية. يقفل النظام أثناء التنفيذ — نفّذه وقت "
            "الفراغ.")
        btn_compact.clicked.connect(self.compact_db)
        btn_dbstats = kit.PushButton("📊 حجم الجداول")
        btn_dbstats.clicked.connect(self.show_db_stats)

        row = FlowLayout(hspacing=8, vspacing=8)
        row.addWidget(btn_now)
        row.addWidget(btn_restore)
        row.addWidget(btn_list)
        row.addWidget(btn_health)
        row.addStretch(1)

        row_maint = FlowLayout(hspacing=8, vspacing=8)
        row_maint.addWidget(btn_tune)
        row_maint.addWidget(btn_compact)
        row_maint.addWidget(btn_dbstats)
        row_maint.addStretch(1)
        self.maint_label = QtWidgets.QLabel("")
        self.maint_label.setObjectName("cardSub")
        self.maint_label.setProperty("live", True)
        self.maint_label.setWordWrap(True)

        self.bk_table = make_table()
        self.upd_label = big_label(
            f"الإصدار: {licensing.APP_VERSION}")
        from services import storage
        note = QtWidgets.QLabel(
            f"نسخ هذا الجهاز: تُؤخذ نسخة تلقائياً كل "
            f"{storage.BACKUP_EVERY_SEC // 60} دقيقة وعند الإغلاق، ويُحتفظ "
            f"بآخر {storage.KEEP_LAST} نسخة. ولا يُرفع منها شيء للسحابة.")
        note.setObjectName("cardSub")
        note.setWordWrap(True)

        lay = QtWidgets.QVBoxLayout(w)
        lay.addWidget(note)
        lay.addLayout(row)
        lay.addWidget(self.bk_table, 1)
        maint_box = QtWidgets.QGroupBox("صيانة قاعدة البيانات")
        ml = QtWidgets.QVBoxLayout(maint_box)
        mnote = QtWidgets.QLabel(
            "قاعدة البيانات لا تبطؤ فجأة بل ببطء: الإحصاءات تتقادم "
            "فيختار المخطِّط مساراً أبطأ، وملف WAL يتضخّم، والصفحات "
            "المحرَّرة تبقى في الملف. الصيانة السريعة تعالج ذلك "
            "تلقائياً كل يوم، وهذه الأزرار لتشغيلها فوراً عند الحاجة.")
        mnote.setObjectName("cardSub")
        mnote.setWordWrap(True)
        ml.addWidget(mnote)
        ml.addLayout(row_maint)
        ml.addWidget(self.maint_label)
        lay.addWidget(maint_box)
        lay.addWidget(self.upd_label)

        # ── منطقة الخطر ──
        danger = QtWidgets.QGroupBox("⚠ منطقة الخطر")
        dl = QtWidgets.QVBoxLayout(danger)
        dnote = QtWidgets.QLabel(
            "مسح كافة بيانات النظام على هذا الجهاز: يحذف كل المبيعات "
            "والمشتريات والخزينة والقيود والرواتب والتارجت والذهب "
            "ويحذف النسخ الاحتياطية، ويعيد النظام كأنه مثبَّت لأول مرة "
            "مع الإبقاء على حساب المدير.\n"
            "لا يمكن التراجع عن هذا الإجراء.")
        dnote.setObjectName("cardSub")
        dnote.setWordWrap(True)
        btn_wipe = kit.PushButton("🔥 مسح كافة بيانات النظام")
        btn_wipe.setObjectName("dangerBtn")
        btn_wipe.clicked.connect(self.wipe_system)
        dl.addWidget(dnote)
        # زرٌّ بحجمه لا شريطٌ أحمر بعرض الشاشة كلها (5.12.53)
        wipe_row = QtWidgets.QHBoxLayout()
        wipe_row.addWidget(btn_wipe)
        wipe_row.addStretch(1)
        dl.addLayout(wipe_row)
        lay.addWidget(danger)
        return w

    # ══════════════════════════════════════════════════════════════
    #  صيانة قاعدة البيانات
    # ══════════════════════════════════════════════════════════════

    def run_maintenance(self):
        try:
            from services import maintenance
            res = maintenance.light_maintenance()
            wal = res.get("wal")
            parts = [f"حُذفت {res.get('purged', 0):,} حزمة مزامنة مرفوعة"]
            if wal:
                parts.append(f"دُمج ملف WAL ({wal[1]} صفحة)")
            if res.get("optimized"):
                parts.append("حُدِّثت إحصاءات المخطِّط")
            self.maint_label.setText("✔ " + " · ".join(parts))
            info(self, "اكتملت الصيانة السريعة.\n\n" + "\n".join(parts))
        except Exception as e:
            err(self, e)

    def compact_db(self):
        try:
            from services import maintenance
            if not ask(self,
                       "ضغط قاعدة البيانات؟\n\n"
                       "يعيد بناء الملف فيصغر حجمه ومعه كل نسخة "
                       "احتياطية. النظام يتوقّف عن الاستجابة أثناء "
                       "التنفيذ (ثوانٍ إلى دقائق حسب الحجم)، "
                       "والبيانات لا تُمسّ.\n\n"
                       "وتُؤخذ نسخةٌ احتياطية أولاً. "
                       "يُنصح بتنفيذه خارج وقت العمل."):
                return
            from services import storage
            if not storage.make_backup("manual"):
                raise ValueError("تعذّر أخذ نسخةٍ احتياطية — لم يُضغط شيء")
            before, after = maintenance.compact()
            saved = round(before - after, 1)
            self.maint_label.setText(
                f"✔ ضُغطت القاعدة: {before} → {after} ميجابايت")
            info(self, f"اكتمل الضغط.\n\nقبل: {before} ميجابايت\n"
                       f"بعد: {after} ميجابايت\nالموفَّر: {saved} ميجابايت")
        except Exception as e:
            err(self, e)

    def show_db_stats(self):
        try:
            from services import maintenance
            st = maintenance.db_stats()
            lines = [f"حجم القاعدة: {st['db_mb']} ميجابايت",
                     f"ملف WAL: {st['wal_mb']} ميجابايت", "",
                     "أكبر الجداول:"]
            for t in st["tables"]:
                lines.append(f"   {t['table']}: {t['rows']:,} سجل")
            info(self, "\n".join(lines), "حجم قاعدة البيانات")
        except Exception as e:
            err(self, e)

    def wipe_system(self):
        """تهيئة كاملة — بتأكيد مغلَّظ وكلمة المرور."""
        try:
            if not tenant.is_super_admin() and not self.user.get("is_super"):
                raise PermissionError("متاح للمدير العام فقط")
            if not ask(self,
                       "⚠ تحذير أخير\n\n"
                       "سيُمسح كل شيء: المبيعات · المشتريات · الخزينة · "
                       "القيود · الرواتب · التارجت · الذهب · الجهات\n"
                       "لكل المشتركين على هذا الجهاز،\n"
                       "مع حذف النسخ الاحتياطية.\n\n"
                       "لا يمكن التراجع إطلاقاً.\n\nهل أنت متأكد؟"):
                return
            # تأكيد نصي صريح
            txt, ok = QtWidgets.QInputDialog.getText(
                self, "تأكيد المسح",
                "اكتب الكلمة التالية للتأكيد:\n\n    مسح نهائي\n")
            if not ok or str(txt).strip() != "مسح نهائي":
                info(self, "أُلغي المسح — لم تُكتب كلمة التأكيد.")
                return
            # كلمة مرور المدير
            pwd, ok2 = QtWidgets.QInputDialog.getText(
                self, "كلمة المرور", "أدخل كلمة مرور المدير:",
                QtWidgets.QLineEdit.Password)
            if not ok2 or not pwd:
                return
            from services import cloud_auth
            try:
                cloud_auth.login(self.user["username"], pwd)
            except Exception:
                raise ValueError("كلمة المرور غير صحيحة — أُلغي المسح")

            from models import system_reset
            with db() as conn:
                res = system_reset.full_reset(conn)
            msg = [f"تم مسح النظام.",
                   f"جداول مُفرَّغة: {len(res['local'])}",
                   f"قواعد حسابات محذوفة: {len(res.get('tenants') or [])}",
                   f"نسخ احتياطية محذوفة: {res['backups']}"]
            if res.get("last_backup"):
                msg.append(f"\nنسخة ما قبل المسح محفوظة في:\n"
                           f"{res['last_backup']}")
            msg.append("\nأغلق النظام وأعد تشغيله الآن.")
            info(self, "\n".join(msg))
        except Exception as e:
            err(self, e)

    def check_health(self):
        """تقرير سلامة شامل: توازن القيود · اليتامى · سلامة الملف."""
        try:
            from services import health
            with db(readonly=True) as conn:
                h = health.full_health(conn)
            lines = ["حالة النظام: " + ("✔ سليم" if h["ok"]
                                        else "⚠ توجد ملاحظات"), ""]
            if h["unbalanced"]:
                lines.append(f"✘ قيود غير متوازنة: {len(h['unbalanced'])}")
                for u in h["unbalanced"][:5]:
                    lines.append(
                        f"   {u['doc_no']} — {u['date']} — "
                        f"فرق ذهب {u['gold_diff']} · نقد {u['cash_diff']}")
            else:
                lines.append("✔ كل القيود متوازنة")
            if h["orphans"]:
                lines.append("")
                lines.append("✘ سجلات يتيمة:")
                for o in h["orphans"]:
                    lines.append(f"   {o}")
            else:
                lines.append("✔ لا توجد سجلات يتيمة")
            lines.append("")
            lines.append("✔ سلامة قاعدة البيانات" if not h["integrity"]
                         else "✘ " + " · ".join(h["integrity"]))
            lines.append(f"أخطاء مسجّلة: {h['recent_errors']}")
            info(self, "\n".join(lines))
        except Exception as e:
            err(self, e)

    def open_restore(self):
        try:
            from ui.backups_dialog import open_dialog
            open_dialog(self, self.user)
            self.load_backups()
        except Exception as e:
            err(self, e)

    def backup_now(self):
        try:
            from services import storage
            p = storage.make_backup("manual")
            if not p:
                raise ValueError("لا توجد قاعدة بيانات لنسخها")
            info(self, f"أُخذت النسخة:\n{p}")
            self.load_backups()
        except Exception as e:
            err(self, e)

    def load_backups(self):
        try:
            from services import storage
            rows = storage.list_backups()
            fill(self.bk_table, ["التاريخ والوقت", "النوع", "الحجم (ك.ب)",
                                 "الملف"],
                 [(r["when"], r.get("reason_label", ""),
                   f"{r['size_kb']:,.1f}", r["name"]) for r in rows])
        except Exception as e:
            err(self, e)

    def refresh(self):
        self.load_backups()
        try:
            self.fetch_users()
        except Exception:
            pass


def _plan_text(pv):
    """وصفٌ مقروء للخطة في رسائل التأكيد."""
    from services import plan
    n = plan.count_screens(pv.get("screens"))
    return (f"نوع النظام : {plan.TYPE_LABEL.get(pv['type'], pv['type'])}\n"
            f"الشاشات    : {n} شاشة\n"
            f"زر الحذف في كشف الحساب: "
            f"{'مخفي' if pv.get('no_delete') else 'ظاهر'}\n"
            f"رابط المدير: "
            f"{'مباشر فقط' if pv.get('no_cloud') else 'مباشر + نسخة سحابية'}\n"
            f"الاشتراك حتى: {pv.get('expires_at') or 'بلا نهاية'}\n"
            f"الأجهزة    : {pv.get('max_devices') or 'بلا حد'}")
