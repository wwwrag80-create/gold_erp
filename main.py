# -*- coding: utf-8 -*-
"""نقطة تشغيل نظام محاسبة مصنع الذهب — عيار 18."""
import sys

_SPLASH = {"closed": False}


def _close_splash():
    """يُغلق شاشة بدء الـexe مرةً واحدة — من أي نداءٍ سبق.

    تُنادى من إشارة الرسم ومن مؤقّت الحارس معاً، فالحراسة من
    التكرار هنا لا عند كل نداء.
    """
    if _SPLASH["closed"]:
        return
    _SPLASH["closed"] = True
    if not __import__("os").environ.get("_PYI_SPLASH_IPC"):
        return                                 # exe بلا شاشة بدء
    try:
        import pyi_splash                      # داخل الـexe فقط
        pyi_splash.close()
    except Exception:
        pass


# 5.12.113: مهلة تناوب الخيوط على قفل بايثون (بالثواني)
# 5.12.130: ولويندوز مهلته — بايثون يقرّب المهلة هناك إلى الملّي ثانية
# نزولاً، فصار عُشرُها صفراً: خيوطٌ تتخاطف القفل بلا انتظار. قيس على
# ويندوز: عمل الخلفية نزل من 17000 دورة/ث إلى 500، وعملُ واجهةٍ من 4 م.ث
# بلغ 4 ثوانٍ مع ستة خيوط. وبملّي ثانيةٍ كاملةٍ ومؤقّتٍ بدقّتها: الخلفية
# بسرعتها الكاملة، والواجهة دون نصف ثانيةٍ في أسوأ حال.
GIL_SWITCH = 0.001 if sys.platform == "win32" else 0.0001


def smooth_ui():
    """الواجهة لا تنتظر عمل الخلفية (رابط المدير · النسخ · السحابة).

    كل حدثٍ في الواجهة يمرّ ببايثون لحظةً، وكان ينتظر دوره خلف أي خيطٍ
    يحسب: 5 م.ث في كل مرة (ونحو 15 على ويندوز) — ونافذةٌ واحدة آلاف
    الأحداث، فتتجمّد ثوانيَ ما دام جوال المدير يحدّث صفحاته. قيس: نافذة
    الفوترة 0.15 ث وحدها، و46 ث مع عملٍ في الخلفية — وبهذه المهلة 0.7."""
    try:
        sys.setswitchinterval(GIL_SWITCH)
    except Exception:
        pass
    if sys.platform != "win32":
        return
    try:
        import ctypes
        # بلا هذا أقصرُ انتظارٍ في ويندوز نحو 15 م.ث لا واحدة
        ctypes.windll.winmm.timeBeginPeriod(1)
        k32 = ctypes.WinDLL("kernel32")
        k32.GetCurrentThread.restype = ctypes.c_void_p
        k32.SetThreadPriority.argtypes = [ctypes.c_void_p, ctypes.c_int]
        k32.SetThreadPriority(k32.GetCurrentThread(), 1)   # فوق العادي
    except Exception:
        pass


def main():
    smooth_ui()
    # 5.12.116: أول ما يشتغل البرنامج — المقاس الحقيقي مهما كان التكبير في
    # ويندوز، قبل أن تُنشأ أي نافذة (وملف البرنامج نفسه يحمل الإعلان ذاته)
    try:
        from services import device
        device.aware()
    except Exception:
        pass
    from services import crash_guard
    crash_guard.trace("بدء التشغيل")
    # 5.12.86: كل اتصالٍ مشفّر يتحقق بجذور ويندوز وقائمة موزيلا معاً
    try:
        from services import tls
        tls.install()
    except Exception:
        pass
    try:
        from PyQt5 import QtCore, QtWidgets
    except ImportError:
        print("يلزم تثبيت PyQt5 أولاً:  pip install PyQt5==5.15.11")
        return
    crash_guard.trace("حُمّلت Qt")
    from ui import styles
    from ui.gate_window import GateWindow
    crash_guard.trace("حُمّلت البوابة")
    # هوية المصنع قبل أول رسم: البوابة تظهر بشعار هذا المصنع واسمه
    try:
        from services import branding
        branding.apply_cached()
    except Exception:
        pass

    # 5.12.97: أي جهاز ويندوز — مقاسٌ واحد على كل كثافة، ومكبَّرٌ على اللوحي
    try:
        from services import device
        device.prepare()
    except Exception:
        pass
    app = QtWidgets.QApplication(sys.argv)
    crash_guard.trace("أُنشئ التطبيق")
    try:
        crash_guard.trace(device.describe())
    except Exception:
        pass
    # ══ نسخةٌ واحدة (5.0.5) ══ نقرةٌ ثانية على الرمز ترفع النسخة المفتوحة
    # ولا تفتح أخرى تنازعها قفل القاعدة («لا يستجيب» بلا سببٍ ظاهر)
    from services import single_instance
    if not single_instance.claim(app):
        crash_guard.trace("نسخةٌ أخرى تعمل — خروج")
        return
    # تناسب تلقائي مع حجم شاشة المستخدم: الخطوط والحشو تصغر على
    # الأجهزة الصغيرة وتكبر على الكبيرة — فيبدو النظام متناسقاً
    # على أي جهاز بلا ضبط يدوي.
    # أيقونة البرنامج: التطبيق وشريط المهام معاً
    try:
        from services import app_icon
        app_icon.apply(app)
    except Exception:
        pass

    # 5.12.97: نافذةٌ لا تتسع لها الشاشة تُمرَّر وأزرارها ظاهرة
    try:
        from ui.widgets import fit_screen
        fit_screen.install()
        from ui.widgets import touch
        touch.install(app)                 # شاشات اللمس وحدها
    except Exception:
        pass
    try:
        from ui.widgets.table_fit import apply_screen_scale
        apply_screen_scale(app)
    except Exception:
        pass
    styles.apply(app)

    # ══ البوابة أولاً، ثم التجهيز خلفها ══
    # كان التجهيز (إنشاء الجداول · الترقيات · بذر الحسابات) يسبق أول
    # رسمٍ للشاشة، فيقف صاحب النظام أمام سوادٍ ثوانيَ يظنّ الملف
    # معطّلاً — وهي أسوأ ثوانٍ في عمر أي برنامج. الآن تظهر البوابة في
    # أول لحظة ويجري التجهيز وهو يقرأ سطر الحالة يتقدّم.
    gate = GateWindow()
    crash_guard.trace("بُنيت البوابة")
    # ══ تسليمٌ بلا فجوة ولا تداخل ══
    # شاشة بدء الـexe تُغلق على **أول رسمٍ فعلي** للبوابة لا على
    # `show()`: بينهما على ويندوز عشراتُ ثانيةٍ يرى فيها المستخدم
    # الشعار يختفي ثم سواداً ثم البوابة تظهر — وهو «التداخل» الذي
    # شُكي منه. والمؤقّت حارسٌ إن لم يصل حدثُ الرسم (بيئةٌ بلا
    # عرض): لا يبقى الشعار فوق البوابة بحال.
    # ══ ظهورٌ مرتّب (4.19) ══ البوابة تظهر من الشفافية حول بطاقة التحميل،
    # وتُغلق البطاقة حين يكتمل المشهد الداكن (`revealed`) — فلا يُرى
    # سطحُ المكتب ولا شعارٌ ينبثق ثم يختفي. والمؤقّت حارسٌ إن لم تصل
    # الإشارة (بيئةٌ بلا عرض): لا تبقى البطاقة فوق البوابة بحال.
    # 5.4: بطاقة البدء تبقى حتى يبدأ العرض (`curtain`) — التجهيز يجري تحتها
    # والستارة ساكنة، ثم تُرفع البطاقة والمشهد يخرج من العتمة. والمؤقّت
    # حارسٌ إن طال التجهيز أو لم تصل الإشارة: لا تبقى البطاقة بحال.
    gate.curtain.connect(_close_splash)
    gate.revealed.connect(lambda: crash_guard.trace("ظهرت البوابة"))
    gate.curtain.connect(lambda: crash_guard.trace("بدأ العرض"))
    QtCore.QTimer.singleShot(9000, _close_splash)
    gate.showFullScreen()
    app.processEvents()
    crash_guard.trace("عُرضت البوابة")
    gate.prepare([(lbl, crash_guard.traced(lbl, fn))
                  for lbl, fn in prepare_steps() + _ui_steps()])
    # البوابة ظهرت والقاعدة جُهّزت بالكود المحدَّث: الإقلاع سليم
    try:
        import code_overlay
        code_overlay.boot_ok()
    except Exception:
        pass
    # 5.8.5: رابط المدير يعمل من شاشة الدخول نفسها (بعد إعادة تشغيل الجهاز
    # والبرنامج يبدأ مع ويندوز) — والحارس يبقي الجهاز مستيقظاً ويراقبه
    try:
        from services import link_keeper
        link_keeper.start()
    except Exception:
        pass
    # 5.12.66: إيقاف المصنع أو انتهاء اشتراكه يُعرف والجهاز على شاشة الدخول
    try:
        from services import licensing
        licensing.start_link_status_watch()
    except Exception:
        pass

    holder = wire_gate(app, gate)
    single_instance.set_target(lambda: holder.get("win") or gate)
    crash_guard.trace("حلقة الأحداث")
    sys.exit(app.exec_())


# 5.4: اتّضاح النظام فوق مشهد البوابة الساكن — هادئٌ لا خاطف
REVEAL_MS = 260


def fade_ok():
    """هل يُسمح بالتلاشي؟ — يتبع مفتاح الحركة نفسه."""
    try:
        from ui.widgets.gold_stage import animations_on
        return animations_on()
    except Exception:
        return False


def wire_gate(app, gate, main_window_factory=None):
    """يربط البوابة بالنظام — ويُعيد قاموساً يحمل النافذة حين تُبنى.

    مفصولةٌ عن `main` لتُختبر: الاختبار يمرّر بوابةً ومصنعَ نافذةٍ
    ويتحقّق أن البوابة لا تختفي قبل أن يظهر النظام. وتسلسلُ الفتح
    عُطلٌ إن انكسر، فيستحقّ فحصاً دائماً كغيره.
    """
    from PyQt5 import QtCore

    # 5.4: الشاشات تُحمَّل في خطوات التجهيز على الستارة الساكنة (`main`) —
    # لا هنا: استيرادها كان يحبس خيط الواجهة لحظةَ بدء الحركة فتتقطّع
    def _factory(session):
        if main_window_factory is not None:
            return main_window_factory(session)
        from ui.main_window import MainWindow
        return MainWindow(session)

    # ══ مشهدٌ متّصل: البوابة لا تختفي حتى يصير النظام على الشاشة ══
    #
    # **العلة التي كانت**: البوابة كانت تُعرض بـ`exec_`، و`accept`
    # يُخفي النافذة في لحظته. فيرى صاحب النظام: شاشةً كاملة تختفي،
    # ثم سطحَ المكتب ثوانيَ بينما تُبنى الواجهة، ثم تظهر فجأة —
    # أي «خرج البرنامج ثم دخل». والموجة الذهبية كانت تُشغَّل على
    # نافذةٍ مخفيّة فلا يراها أحد أصلاً.
    #
    # **الترتيب الصحيح**: نجاحُ الدخول لا يُخفي شيئاً؛ البوابة تبقى
    # وتقول «جارٍ تجهيز الشاشات…»، ويُبنى النظام **تحتها**، ثم
    # تنطلق الموجة، ثم يتمازج الاثنان وتُغلق البوابة أخيراً. فلا
    # تظهر لحظةُ فراغٍ واحدة من النقرة إلى أول جدول.
    holder = {}

    def _close_gate():
        try:
            if gate.isVisible() or not getattr(gate, "_closed_once", False):
                gate._closed_once = True
                fin = getattr(gate, "finish", None)
                (fin if callable(fin) else gate.close)()
        except RuntimeError:
            pass                # حُذفت النافذة — لا شيء يُغلق

    def _reveal(win):
        if not fade_ok():
            win.setWindowOpacity(1.0)
            win.raise_()
            win.activateWindow()
            _close_gate()
            try:
                win.play_entrance()        # يبدأ تجهيز الشاشات (4.97)
            except Exception:
                pass
            return
        # ══ 5.4: النظام يتّضح **فوق** مشهدٍ ساكن — والبوابة لا تُمسّ ══
        # كانت البوابة تبهت هي أيضاً والنظام يظهر: نافذتان شفّافتان معاً
        # وبينهما سطحُ المكتب لحظة، والمشهد الحيّ لا يأتمن شفافية النافذة.
        # الآن البوابة ثابتةٌ بمشهدها الهادئ، والنظام وحده يتّضح فوقها
        # تدريجاً، ثم تُغلق من تحته وقد غطّاها — فلا فراغ ولا سواد.
        up = QtCore.QPropertyAnimation(win, b"windowOpacity", win)
        up.setStartValue(0.0)
        up.setEndValue(1.0)
        up.setDuration(REVEAL_MS)
        up.setEasingCurve(QtCore.QEasingCurve.InOutSine)
        up.finished.connect(lambda: QtCore.QTimer.singleShot(40, _close_gate))
        # احتياط: إن لم تكتمل حركة الشفافية (بطاقة عرضٍ لا تدعمها) تُغلق
        # البوابة على أي حال — لا نافذةٌ سوداء تبقى خلف النظام
        QtCore.QTimer.singleShot(REVEAL_MS + 1600, _close_gate)
        win._boot_anim = (up,)         # مرجعٌ يمنعها من الجمع مبكراً
        win.raise_()
        win.activateWindow()
        up.start()
        try:
            win.play_entrance()
        except Exception:
            pass

    def _build_system(session):
        """يُبنى النظام خلف المشهد الهادئ بعد الموجة، ثم يُسلَّم.

        **الترتيب (4.19)**: الموجة أولاً والبناء بعدها. كان البناء يسبق
        الموجة فيتوقّف الغبار والخواتم وسط حركتها ثانيةً كاملة — «يتوقف
        كل شيء ثم يدخل». الآن تنتهي الموجة إلى مشهدٍ ساكنٍ بطبعه (ليلٌ
        وتحيّة)، والبناء يجري عليه فلا يُرى توقّف، ثم يظهر النظام.
        """
        from services import crash_guard
        crash_guard.trace("بناء النافذة الرئيسية")
        try:
            win = _factory(session)
        except Exception as e:                   # noqa: BLE001
            # فشلُ البناء يُقال على البوابة — ويعود مشهدها كما كان
            crash_guard.trace(f"تعذّر بناء النافذة: {e}")
            try:
                from services.health import log_error
                log_error("main_window", e)
            except Exception:
                pass
            gate.fail(f"تعذّر فتح النظام: {e}")
            return
        crash_guard.trace("بُنيت النافذة الرئيسية")
        holder["win"] = win
        # تُعرض شفّافةً تماماً **فوق** البوابة (5.4) — فيُرى المشهد الساكن
        # من خلالها، ثم تتّضح هي وحدها (`_reveal`)
        win.setWindowOpacity(0.0 if fade_ok() else 1.0)
        win.showMaximized()
        # 5.12.116: وبعد الفتح يُتأكَّد أنها ملأت الشاشة — والأصغر تُكبَّر
        from ui.widgets import fill_screen
        fill_screen.keep(win)
        # ══ حارس التجمّد ══
        # يرصد توقّف خيط الواجهة عن معالجة أحداثه — وهو ما يراه
        # المستخدم «شاشة سوداء ولا يستجيب» — ويكتب في السجل موضعه
        # بالملف والسطر والدالة. لا يُعالج شيئاً؛ يجعل الشكوى دليلاً.
        try:
            from services import ui_watchdog
            ui_watchdog.start(win)
            # 5.0: تجمّدٌ بلغ «لا يستجيب» يُقال بموضعه بعد انفراجه —
            # صورةُ الإشعار تكفي لتحديد السبب بدل شكوى بلا دليل
            ui_watchdog.set_notifier(lambda sec, where: win.toast(
                f"⏱ تأخّر النظام {sec:.0f} ث عند: {where}\n"
                "سُجّل للتشخيص — صوّر هذا الإشعار وأرسله إن تكرّر.",
                9000))
        except Exception:
            pass
        # إطارٌ يُرسم فيه النظام كاملاً (وهو شفّاف) قبل أن يبدأ اتّضاحه —
        # فلا يُرسم أول مرةٍ في منتصف الحركة فتتعثّر
        QtCore.QTimer.singleShot(20, lambda: _reveal(win))

    def _on_signed_in(session):
        from services import crash_guard
        crash_guard.trace("نجح الدخول")
        # 5.4: التحيّة والسكون يبدآن فوراً من لحظة النجاح، والنظام يُبنى حين
        # يسكن المشهد — والبوابة ظاهرةٌ طوال ذلك
        gate.hand_off(lambda: QtCore.QTimer.singleShot(
            16, lambda: _build_system(session)))

    gate.on_signed_in = _on_signed_in
    # إغلاق البوابة قبل الدخول = إنهاء البرنامج، لا نافذةٌ معلّقة
    gate.rejected.connect(
        lambda: (None if holder.get("win") else app.quit()))
    return holder


def _ui_steps():
    """5.4: تحميل الشاشات خطوةً على الستارة الساكنة — لا لحظةَ يتحرّك المشهد.

    كان استيرادها يجري في `wire_gate` بعد ظهور البوابة مباشرةً، فيحبس خيط
    الواجهة ثانيةً أو أكثر على ويندوز في أول لحظات الحركة.
    """
    def _warm():
        try:
            import ui.main_window  # noqa: F401
        except Exception:
            pass                       # يُستورد عند البناء ويُقال عطله هناك
    return [("جارٍ تحميل الشاشات…", _warm)]


def prepare_steps():
    """خطوات تجهيز النظام — تُعرض أسماؤها على البوابة وهي تُنفَّذ.

    كانت كتلةً واحدة صامتة؛ صارت خطواتٍ مسمّاة: من يقف أمام الشاشة
    يعرف أين وصل، ومن يُبلّغ عن عطلٍ يعرف **أي** خطوةٍ توقّفت.
    """
    from database.database import (create_tables, db, migrate_schema,
                                   run_migrations_files)
    from database.seed import (ensure_new_accounts, ensure_system_tags,
                               seed_initial_data)
    from models.entities import (ensure_employee_accrual_accounts,
                                 ensure_internal_counterparties)

    def _recover():
        # استرداد تلقائي: إن كانت القاعدة مفقودة أو تالفة تُسحب أحدث نسخة
        # سليمة. 5.12.119: **قبل** إنشاء الجداول — كان بعده فلا يعمل أبداً
        try:
            from services import storage
            rec = storage.heal_shared()
            if rec.get("recovered"):
                print(f"[recovery] استُعيدت البيانات من {rec['from']}")
        except Exception:
            pass

    def _identities():
        from models import purchase_pair
        purchase_pair.clean_quietly()            # 5.12.125
        with db() as conn:
            ensure_internal_counterparties(conn)
            ensure_employee_accrual_accounts(conn)
            ensure_system_tags(conn)
            # 5.11.15: نوع كل جهةٍ تجارية يتبع مكان حسابها في الدليل — ما
            # نُقل قبل هذا الإصدار إلى مجموعةٍ بلا نوع (عميلٌ صار «جهة أخرى»)
            try:
                from models.entities import resync_all_types
                resync_all_types(conn, "system")
            except Exception:
                pass
            # 5.12.82: «مخزون الذهب الضريبي» ← «مخزون الذهب» من أول تشغيل
            try:
                from models import tax_free
                tax_free.ensure_schema(conn)
            except Exception:
                pass
            # حالة كل طقم من سلسلة حركته المنظّمة (4.75): ما أفسدته عملياتٌ
            # سابقة (نقل فاتورة · حذف بيعٍ قديم) يُصحَّح ويُسجَّل في السجل
            try:
                from models import stock_guard, wo_moves
                with stock_guard.allow("resync", conn):
                    wo_moves.resync(conn, None, "system")
            except Exception:
                pass
            # قيود الرواتب الجامعة (قبل 4.78) تُقسم قيداً لكل عامل، فيصحّ
            # المقابل في كشف كل عامل — وأي شكٍّ يترك القيد كما هو
            try:
                from models import mfg_costs
                mfg_costs.split_combined(conn, "system")
                # 5.12.145: كل راتبٍ مرحّل ببنوده كما في قيده
                mfg_costs.freeze_posted(conn)
            except Exception:
                pass
            # حارس المخزون (5.3.2): خطّ الأساس — الفرق القائم بين الدفتر
            # والخزنة (إن وُجد من بياناتٍ قديمة) يُحفظ كما هو، فلا يُرفض
            # العمل بسببه، ويُرفض كل ما يزيده أو يغيّره
            try:
                from models import stock_guard
                stock_guard.init(conn)
            except Exception:
                pass
            # بقايا طابور المزامنة من الإصدارات السابقة — لا شيء يُرفع
            try:
                from services import sync_queue
                sync_queue.purge_all(conn)
            except Exception:
                pass

    def _branding():
        # القاعدة هي المرجع: نسخةُ مصنعٍ مستعادة تأتي بهويتها
        # 5.12.66: قبل الدخول (لا حساب بعد) تبقى هوية آخر حسابٍ دخل على
        # الجهاز (نسختها المرآة) — لا هوية القاعدة المشتركة القديمة التي
        # قد تحمل شعار غيره. وبعد الدخول تُقرأ من قاعدة الحساب نفسه.
        try:
            import config as _cfg
            from services import branding, tenant_db
            if not tenant_db.active_tenant():
                if branding.has_mirror():
                    return
                lt = tenant_db.link_tenant()
                if lt and tenant_db.tenant_db_path(
                        _cfg.BASE_DIR, lt, year=False).exists():
                    tenant_db.pin_thread_tenant(lt)
                    try:
                        branding.sync_from_db()
                    finally:
                        tenant_db.unpin_thread_tenant()
                    return
            branding.sync_from_db()
        except Exception as ex:
            print(f"[branding] {ex}")

    def _sys(fn):
        # تجهيز الإقلاع عملٌ نظامي: لا يفحصه حارس المخزون (5.3.2) — وخطّ
        # الأساس يُعتمد بعده في «تجهيز الجهات»
        def run():
            from models import stock_guard
            with stock_guard.allow("startup"):
                return fn()
        return run

    return [(label, _sys(fn)) for label, fn in _steps(
        create_tables, _recover, migrate_schema, run_migrations_files,
        seed_initial_data, ensure_new_accounts, _identities, _branding)]


def _steps(create_tables, _recover, migrate_schema, run_migrations_files,
           seed_initial_data, ensure_new_accounts, _identities, _branding):
    return [
        ("جارٍ التحقّق من سلامة البيانات…", _recover),
        ("جارٍ تجهيز قاعدة البيانات…", create_tables),
        ("جارٍ ترقية المخطّط…", migrate_schema),
        ("جارٍ تطبيق التحديثات…", run_migrations_files),
        ("جارٍ تهيئة شجرة الحسابات…", seed_initial_data),
        ("جارٍ ضبط الحسابات المستحدثة…", ensure_new_accounts),
        ("جارٍ تجهيز الجهات والوسوم…", _identities),
        ("جارٍ تحميل هوية المنشأة…", _branding),
        ("جارٍ تشغيل الخدمات الخلفية…", start_background_workers),
    ]


def start_background_workers():
    """يشغّل الخدمات الخلفية بعد جهوزية قاعدة البيانات.

    كانت هذه الكتلة تُنفَّذ عند **استيراد** الملف، أي قبل إنشاء
    الجداول وقبل وجود QApplication، ومع كل استيراد لـ main من أي أداة
    (tools/…) — فتبدأ خيوط نسخ ومزامنة ورقابة على قاعدة قد لا تكون
    مهيأة بعد. ربطها بدالة تُستدعى في مكانها الصحيح يزيل هذا كله.
    """
    for label, fn in (
            ("tenant", lambda: __import__(
                "services.tenant", fromlist=["x"]).ensure_tenant_id()),
            # ══ لا مزامنة ولا نسخ سحابي (4.29) ══
            # بيانات المصنع على جهازه وحده: نسخٌ محلي تلقائي واحد يحفظ
            # آخر 20 نسخة، ويُسترجع منها أيّها من «💾 نسخة».
            ("disk_backup", lambda: __import__(
                "services.storage", fromlist=["x"]).start_backup_worker()),
            # مراقب سلامة القيود
            ("health", lambda: __import__(
                "services.health", fromlist=["x"]).start_health_worker()),
            # تحميل مسبق للوحدات الثقيلة (وحدة الطباعة أثقلها): تُحمَّل
            # في الخلفية بعد الإقلاع فتكون جاهزة عند أول استعمال، ولا
            # يتجمّد النظام عند أول فتح لمربع «تم الترحيل».
            ("preload", lambda: __import__(
                "services.preload", fromlist=["x"]).start(delay=2.0)),
            # صيانة يومية: تنظيف الطابور، تفتيش WAL، تحديث إحصاءات
            # مخطِّط الاستعلام — بها يبقى النظام سريعاً مع نموّ الدفتر
            ("maintenance", lambda: __import__(
                "services.maintenance", fromlist=["x"]).start_worker()),
    ):
        try:
            fn()
        except Exception as e:
            # فشل خدمة خلفية واحدة لا يمنع البقية — وكانت الصيغة
            # السابقة (try واحد يلفّها كلها) توقف كل ما بعد أول خطأ
            # وتبتلعه صامتاً بلا أثر يُشخَّص منه العطل.
            try:
                from services.health import log_error
                log_error(f"start_background_workers/{label}", e)
            except Exception:
                pass


def _verify_code_cli():
    """`gold_erp.exe --verify-code <مجلد> [ملف-النتيجة]`

    يفحص الـexe نفسه حزمةَ تحديثٍ فُكّت قبل اعتمادها (4.55): تُترجم
    ملفاتها وتُستورد وحداتها بمكتبات الـexe. لا نافذة ولا بيانات.
    """
    import io
    import traceback
    i = sys.argv.index("--verify-code")
    cdir = sys.argv[i + 1] if len(sys.argv) > i + 1 else ""
    out = sys.argv[i + 2] if len(sys.argv) > i + 2 else ""
    buf = io.StringIO()
    sys.stdout = sys.stderr = buf            # الـexe بلا نافذة سوداء
    _close_splash()
    try:
        import code_overlay
        ok = code_overlay.verify(cdir, out=lambda m: buf.write(f"{m}\n"))
    except BaseException:                    # noqa: BLE001
        traceback.print_exc()
        ok = False
    if out:
        try:
            with open(out, "w", encoding="utf-8") as f:
                f.write(buf.getvalue())
        except Exception:
            pass
    return 0 if ok else 1


def _about_cli():
    """`gold_erp.exe --about [ملف]`: أي كودٍ يعمل الآن — للتشخيص.

    يكتب الإصدار الفعلي ومصدره (مدمج أم تحديثٌ مثبَّت) ثم يخرج.
    """
    import json
    out = ""
    i = sys.argv.index("--about")
    if len(sys.argv) > i + 1:
        out = sys.argv[i + 1]
    try:
        import code_overlay
        import config
        info = {"version": config.APP_VERSION,
                "config_file": str(getattr(config, "__file__", "")),
                "bundle_dir": str(config.BUNDLE_DIR),
                "data_dir": str(getattr(config, "BASE_DIR", "")),
                "overlay": dict(code_overlay.STATE)}
        try:                                     # 5.12.97: المعمارية والشاشة
            from services import device
            info["device"] = device.describe()
        except Exception as e:                   # noqa: BLE001
            info["device"] = f"{type(e).__name__}: {e}"
        # 5.11.1: طريقة التشغيل، وهل وُجدت إعدادات السحابة (نعم/لا فقط)
        try:
            from services import perf_report
            info["package"] = perf_report.package_kind()
        except Exception as e:                   # noqa: BLE001
            info["package"] = f"{type(e).__name__}: {e}"
        try:
            import app_config
            info["cloud"] = {"url": bool(app_config.supabase_url()),
                             "key": bool(app_config.supabase_key())}
        except Exception as e:                   # noqa: BLE001
            info["cloud"] = f"{type(e).__name__}: {e}"
    except Exception as e:                       # noqa: BLE001
        info = {"error": f"{type(e).__name__}: {e}"}
    # مكتبة الواجهة الحديثة (4.69): هل بُني هذا الـexe بها؟
    try:
        from ui import kit
        info["ui_kit"] = kit.status()
    except Exception as e:                       # noqa: BLE001
        info["ui_kit"] = {"error": f"{type(e).__name__}: {e}"}
    txt = json.dumps(info, ensure_ascii=False, indent=1)
    if out:
        with open(out, "w", encoding="utf-8") as f:
            f.write(txt)
    elif sys.stdout:
        print(txt)
    return 0


def _relaunch():
    """يعيد تشغيل الـexe (بعد تعطيل تحديثٍ لم يُقلع)."""
    try:
        import subprocess
        env = dict(__import__("os").environ)
        env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
        env.pop("_MEIPASS2", None)
        env["GOLD_ERP_RELAUNCH"] = "1"     # تنتظر خروج هذه النسخة
        subprocess.Popen([sys.executable] + sys.argv[1:], env=env,
                         close_fds=True)
        return True
    except Exception:
        return False


def run():
    """التشغيل من الملف التنفيذي أو `START.bat`: بحارس الأعطال.

    أي عطلٍ يمنع الإقلاع يُغلق شاشة البدء أولاً ثم يُقال في رسالة
    ويُكتب في `logs/crash.log` — بدل أن يختفي البرنامج بلا أثر.

    **ونسخة الـexe** تقرأ أولاً التحديث المثبَّت بالزر (`code_overlay`)
    إن كان أحدث من كودها المدمج. وإن منع التحديثُ الإقلاع عُطّل وأُعيد
    تشغيل الـexe بكوده المدمج — فلا يبقى المصنع بلا نظام بسبب تحديث.
    """
    if "--verify-code" in sys.argv:
        sys.exit(_verify_code_cli())
    overlay = None
    try:
        import code_overlay
        overlay = code_overlay.activate(count="--about" not in sys.argv)
    except Exception:
        overlay = None
    if "--about" in sys.argv:
        sys.exit(_about_cli())
    try:
        from services import crash_guard
        crash_guard.install()
    except BaseException as e:                   # noqa: BLE001
        if overlay and code_overlay.on_fatal(repr(e)) and _relaunch():
            _close_splash()
            sys.exit(0)
        raise
    try:
        main()
    except SystemExit:
        raise
    except BaseException as e:                   # noqa: BLE001
        _close_splash()
        if overlay and code_overlay.on_fatal(repr(e)) and _relaunch():
            sys.exit(0)
        crash_guard.fatal(e)
        sys.exit(1)


if __name__ == "__main__":
    run()
