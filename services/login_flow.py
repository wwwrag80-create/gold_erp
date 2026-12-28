# -*- coding: utf-8 -*-
"""مسار الدخول — منطقٌ واحد لشاشتَي الدخول.

**لماذا خرج المنطق من الشاشة**: الدخول ليس تحقّقاً من كلمة مرور
فحسب؛ بعده تُضبط هوية المصنع (وبها تُختار قاعدة بياناته)، وتُهيَّأ
قاعدته إن كانت جديدة. ولا يُستقبل من السحابة إلا حالة الحساب
(نشط/موقوف) — البيانات كلها على الجهاز. فلو نُسخ هذا كلُّه في شاشةٍ ثانية لتباعدت النسختان، ولدخل
المستخدم من إحداهما فرأى مصنعاً ومن الأخرى فرأى غيره — وهو أسوأ
خللٍ يمكن أن يقع في نظامٍ متعدّد المصانع.

فالمنطق هنا بلا أي عنصر واجهة: يُبلِّغ عن حاله برسائلَ عبر
`on_progress`، ويرفع `LoginError` برسالةٍ مفهومة عند الفشل.
"""
import sys


class LoginError(Exception):
    """فشلُ دخولٍ برسالةٍ تُعرض للمستخدم كما هي."""


def _noop(_msg):
    pass


def _diagnosed(msg):
    """يُلحق بالرسالة سببَ الفشل الحقيقي بدل غموضٍ لا يُعالَج."""
    try:
        from services import cloud_auth
        d = cloud_auth.diagnose()
        if not (d["url"] and d["pub"]):
            return msg + ("\n\nالسبب: إعدادات السحابة ناقصة في هذه "
                          "النسخة.\nإن كانت هذه «نسخة المجلد» الجديدة: افتح "
                          "البرنامج القديم مرةً واحدة وادخل به (بعد تثبيت "
                          "تحديث 5.11.1)، ثم أغلقه وافتح هذه.")
        if d.get("paused") or d.get("busy"):
            return msg             # السبب في الرسالة نفسها (5.12.103)
        if not d["reachable"]:
            return msg + "\n\nالسبب: تعذّر الوصول للخادم — تحقق من الإنترنت."
        if not d.get("rpc"):
            return msg + f"\n\nالسبب: {d['message']}"
    except Exception:
        pass
    return msg


def bootstrap_tenant_db():
    """يُنشئ جداول المصنع وشجرة حساباته إن كانت قاعدته جديدة.

    5.12.119: والقاعدة المفقودة أو التالفة تُستعاد أولاً من أحدث نسخةٍ
    سليمة — كانت تُنشأ فارغةً فيظنّ صاحبها أن بياناته ضاعت، أو يتعذّر
    الدخول. وتلفٌ لا يظهر إلا أثناء فتحها يُصلَح بالطريقة نفسها مرةً."""
    import sqlite3

    from services import storage
    storage.heal()
    try:
        _bootstrap_tenant_db()
    except sqlite3.OperationalError:
        raise                                    # محجوزةٌ أو لا تُفتح الآن
    except sqlite3.DatabaseError as e:
        if isinstance(e, sqlite3.IntegrityError) or not (
                "malformed" in str(e) or "not a database" in str(e)):
            raise
        if not storage.auto_recover(force=True)["recovered"]:
            raise
        _bootstrap_tenant_db()


def _bootstrap_tenant_db():
    from database.database import (create_tables, db, migrate_schema,
                                   run_migrations_files)
    from database.seed import (ensure_new_accounts, ensure_system_tags,
                               seed_initial_data)
    from models.entities import (ensure_employee_accrual_accounts,
                                 ensure_internal_counterparties)
    create_tables()
    migrate_schema()
    run_migrations_files()
    seed_initial_data()
    ensure_new_accounts()
    _trade_all_years()
    from models import purchase_pair
    purchase_pair.clean_quietly()                # 5.12.125
    with db() as conn:
        ensure_internal_counterparties(conn)
        ensure_employee_accrual_accounts(conn)
        ensure_system_tags(conn)
    try:
        # كل باركودٍ يُحفظ موديله بين السنوات (5.12.89)
        from models import model_years
        with db() as conn:
            model_years.fill_saved(conn)
    except Exception:                            # noqa: BLE001
        pass                                     # لا يمنع الدخول أبداً
    try:
        # رابط المدير ينتقل مع البرنامج إلى سنته — وقاعدتها جاهزة (5.12.95)
        from services import year_db
        year_db.follow_program()
    except Exception:                            # noqa: BLE001
        pass


def _trade_all_years():
    """5.12.74: عمود «المشتريات» في كل قواعد السنوات — لا المفتوحة وحدها."""
    try:
        from database.database import ensure_trade_column
        from services import year_db
        paths = [year_db.main_db_path()]
        paths += [year_db.year_db_path(y) for y in year_db.fresh_years()]
        for p in paths:
            try:
                ensure_trade_column(p)
            except Exception:
                pass
    except Exception:
        pass


def sign_in(username, password, on_progress=None, on_restored=None):
    """يُدخل المستخدم ويُعيد جلسته — أو يرفع `LoginError`.

    `on_progress(msg)` لسطر الحالة، و`on_restored(info)` يُنادى مرةً
    إن استُرجعت بيانات المصنع من النسخة السحابية.
    """
    say = on_progress or _noop
    user = str(username or "").strip()
    if not user:
        raise LoginError("أدخل اسم المستخدم")
    if not password:
        raise LoginError("أدخل كلمة المرور")

    from services import cloud_auth
    say("جارٍ التحقق…")
    try:
        session = cloud_auth.login(user, password)
    except Exception as e:                       # noqa: BLE001
        raise LoginError(_diagnosed(str(e)))
    # 5.11.1: دخولٌ ناجح ← يُحفظ الرابط والمفتاح العام في مجلد المستخدم،
    # فتعمل نسخة المجلد على هذا الجهاز (لا مفتاح خدمة، ولا يغلب إعداداً)
    if getattr(sys, "frozen", False):
        try:
            import app_config
            app_config.persist_public_cloud()
        except Exception:
            pass

    return _after_auth(session, user, say)


def _after_auth(session, user, say=_noop):
    """ما بعد التحقق من الحساب: مساحة المصنع وسنته والنسخ التلقائي —
    للدخول العادي، ولفتح البرنامج بعد التحديث (`resume`)."""
    # صلاحيات النظام المحلي تُشتق من صلاحية الحساب السحابي
    session["role_local"] = ("accountant" if session.get("is_super")
                             else "accountant")

    # ══ عزل البيانات ══
    # تُضبط هوية المصنع فوراً بعد التحقق، **قبل** أي قراءة أو كتابة —
    # فيُوجَّه النظام لقاعدة هذا المصنع وحده ولا يرى بيانات غيره.
    try:
        import config
        from services import tenant_db
        tid = session.get("tenant_id") or ""
        if tid:
            say("جارٍ تجهيز مساحة الحساب…")
            tenant_db.set_active_tenant(tid)
            # قاعدة الحساب المفقودة تعود من نسخها هي — قبل أن تحلّ محلّها
            # القاعدة المشتركة القديمة (5.12.119)
            from services import storage
            storage.heal()
            if session.get("is_super"):
                tenant_db.migrate_legacy_into(config.BASE_DIR, tid)
        # 5.11: سنة عمل المستخدم — إن كانت سنةً مستقلة فقاعدتها هي
        try:
            from services import year_db
            moved = year_db.activate_for_user(user)
        except Exception:
            moved = False
        if tid or moved:
            bootstrap_tenant_db()
    except Exception as e:                       # noqa: BLE001
        raise LoginError(f"تعذّر تجهيز مساحة عمل الحساب: {e}")

    # ══ 5.12.66: الهوية والقائمة لهذا الحساب وحده ══
    # ملف المدير يُطبَّق على قاعدة هذا الحساب (لا قاعدة من دخل قبله على
    # الجهاز)، ثم تُقرأ الهوية من قاعدته هو — فلا يبقى في الواجهة والأوراق
    # شعارُ حسابٍ آخر أو ما حمّله الإقلاع قبل الدخول.
    try:
        from services import cloud_auth
        cloud_auth.apply_pending_profile(session, user)
    except Exception:
        pass
    try:
        from services import branding
        branding.sync_from_db()
    except Exception:
        pass

    # ══ لا استرجاع سحابي (4.29) ══
    # بيانات المصنع على جهازه وحده ولا تُستقبل من السحابة. الجهاز
    # الجديد يبدأ فارغاً، أو يُسترجع إليه ملف نسخة محلية من «💾 نسخة».
    # النسخ التلقائي يعمل على قاعدة هذا المصنع بعد تحديد مساحته.
    try:
        from services import storage
        storage.start_backup_worker()
    except Exception:
        pass
    try:
        # ما استُعيد وحده من نسخةٍ يُقال ويُسجَّل — لا يُكتشف بالصدفة
        from services import storage
        told = storage.take_recovered()
        if told:
            session["recovered"] = told
            from database.database import db
            from services.audit import log_action
            with db() as conn:
                log_action(conn, user, "auto_recover", "database", 0, told)
    except Exception:
        pass
    say(session.get("notice") or "")
    return session


# ══════════════════════════════════════════════════════════════════
# 5.11.9: بعد التحديث يفتح البرنامج مباشرةً — بلا شاشة دخولٍ ثانية
# ══════════════════════════════════════════════════════════════════
#
# قبل إعادة التشغيل يكتب البرنامج «تذكرةً» صغيرة بجلسة المستخدم نفسه،
# موقّعةً بسرٍّ على هذا الجهاز وحده، صالحةً دقيقتين ولمرةٍ واحدة: النسخة
# الجديدة تقرؤها فتُمسح فوراً، وتفتح النظام لصاحبها. وإن انتهت مدتها أو
# لم يصحّ توقيعها تظهر شاشة الدخول كالعادة. لا كلمة مرور تُكتب أبداً.

RESUME_TTL = 120


def _resume_files():
    # مجلد بيانات البرنامج الثابت — لا مجلد المصنع: النسخة الجديدة تقرأ
    # التذكرة قبل أن تعرف أي مصنعٍ هي
    from pathlib import Path

    import config
    d = Path(str(config.BASE_DIR))
    d.mkdir(parents=True, exist_ok=True)
    return d / ".resume", d / ".resume_key"


def _resume_key():
    import os
    _p, k = _resume_files()
    try:
        b = k.read_bytes()
        if len(b) >= 32:
            return b
    except OSError:
        pass
    b = os.urandom(32)
    k.write_bytes(b)
    return b


def write_resume(session):
    """تذكرة الفتح بعد التحديث (دقيقتان · مرةٌ واحدة)."""
    import hashlib
    import hmac
    import json
    import time
    try:
        body = json.dumps({"s": dict(session or {}), "t": time.time()},
                          ensure_ascii=False, default=str)
        sig = hmac.new(_resume_key(), body.encode("utf-8"),
                       hashlib.sha256).hexdigest()
        p, _k = _resume_files()
        p.write_text(sig + "\n" + body, encoding="utf-8")
        return True
    except Exception:
        return False


def take_resume():
    """الجلسة من التذكرة إن صحّت ولم تنتهِ — وتُمسح في كل حال."""
    import hashlib
    import hmac
    import json
    import time
    p, _k = _resume_files()
    try:
        raw = p.read_text(encoding="utf-8")
    except OSError:
        return None
    try:
        p.unlink()
    except OSError:
        pass
    try:
        sig, body = raw.split("\n", 1)
        good = hmac.new(_resume_key(), body.encode("utf-8"),
                        hashlib.sha256).hexdigest()
        if not hmac.compare_digest(sig, good):
            return None
        d = json.loads(body)
        if not (0 <= time.time() - float(d.get("t") or 0) <= RESUME_TTL):
            return None
        s = d.get("s") or {}
        return s if s.get("username") else None
    except Exception:
        return None


def resume(session, on_progress=None):
    """يفتح جلسة التذكرة: مساحة المصنع وسنته كما في الدخول العادي."""
    return _after_auth(dict(session), session.get("username") or "",
                       on_progress or _noop)


# ══════════════════════════════════════════════════════════════════
# اسمُ آخر من دخل — تيسيرٌ لا تخزينَ سرّ
# ══════════════════════════════════════════════════════════════════
#
# يُحفظ **الاسم وحده**؛ كلمة المرور لا تُكتب على القرص أبداً مهما
# بدا ذلك مريحاً. والملف في مساحة النظام لا في مجلد البرنامج، فيبقى
# مع المستخدم ولا يضيع مع كل تحديث.

def _last_user_path():
    from pathlib import Path

    from services import tenant_db
    d = Path(tenant_db.shared_dir())          # 5.11: لا يتبع السنة
    d.mkdir(parents=True, exist_ok=True)
    return d / "last_user.txt"


def load_last_user():
    try:
        p = _last_user_path()
        if p.exists():
            return p.read_text(encoding="utf-8").strip()[:80]
    except Exception:
        pass
    return ""


def save_last_user(username):
    try:
        name = str(username or "").strip()[:80]
        if name:
            _last_user_path().write_text(name, encoding="utf-8")
        else:
            p = _last_user_path()
            if p.exists():
                p.unlink()
        return True
    except Exception:
        return False
