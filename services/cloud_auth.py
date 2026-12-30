# -*- coding: utf-8 -*-
"""التحقق من الهوية وإدارة الحسابات — مصدر واحد نظيف.

**المعمارية**:
* كل العمليات الإدارية تمر بدوال على الخادم (`cloud/admin_rpc.sql`)
  تتحقق من الرمز الإداري بنفسها — فلا يحمل الملف التنفيذي أي مفتاح
  خطير، ولا يستطيع العملاء إنشاء حسابات أو حذفها.
* الدخول يُتحقق سحابياً ثم يُحفظ محلياً، فيعمل المصنع بلا إنترنت
  بعد أول دخول ناجح.
* أول مدير يُنشأ عبر `bootstrap_admin` بلا رمز (ترفض العمل إن وُجد
  مدير مسبقاً).
"""
import json
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

import config
from services import tenant
from services.auth import hash_password, verify_password
from core import safefile

ROLE_SUPER = "super_admin"
ROLE_FACTORY = "factory"

CACHE = config.BASE_DIR / "data" / "auth_cache.json"
ADMIN_TOKEN_FILE = config.BASE_DIR / "data" / "admin_token.json"

OFFLINE_GRACE_DAYS = 30
# 5.6.0: محاولتا دخولٍ سحابي قبل النزول إلى الذاكرة المحلية
LOGIN_TRIES = 2
LOGIN_RETRY_WAIT = 1.2

# إصدار دوال الخادم المتوقَّع — إن اختلف فالترقية لم تُنفَّذ
RPC_EXPECTED = "3.3.0"
# أدنى إصدارٍ تعمل به إدارة الحسابات (3.1.0 تضيف الخطط والأجهزة)
RPC_MIN = "3.0.0"


# ══════════════════════════════════════════════════════════════════
# الذاكرة المحلية
# ══════════════════════════════════════════════════════════════════

def _cache_read():
    try:
        if CACHE.exists():
            return json.loads(safefile.read_text(CACHE))
    except Exception:
        pass
    return {"users": {}}


def _cache_write(data):
    try:
        CACHE.parent.mkdir(parents=True, exist_ok=True)
        safefile.write_json(CACHE, data, indent=1, keep=True)
    except Exception:
        pass


def _cache_put(username, row):
    data = _cache_read()
    old = data.setdefault("users", {}).get(username.lower()) or {}
    data["users"][username.lower()] = {
        # 5.12.128: الاسم كما أُنشئ — المفتاح هنا بحروفٍ صغيرة
        "username": row.get("username") or old.get("username") or username,
        "tenant_id": row.get("tenant_id", ""),
        # 3.0.0: حالة الحساب (حارس الإيقاف) تصل بلا بصمة — فتبقى المحفوظة
        "password_hash": (row.get("password_hash")
                          or old.get("password_hash", "")),
        "role": row.get("role") or ROLE_FACTORY,
        "full_name": row.get("full_name") or username,
        "is_active": bool(row.get("is_active", True)),
        "cached_at": time.time(),
        # 3.1.0: الخطة (النوع والشاشات والاشتراك) تنطبق بلا إنترنت أيضاً
        "plan": row.get("plan", old.get("plan")),
    }
    _cache_write(data)
    # 5.12.66: حالة الحساب تغيّرت ← رابط المدير يقرؤها من جديد فوراً
    try:
        from services import licensing
        licensing.forget_block_memo()
    except Exception:
        pass


def _cache_get(username):
    return _cache_read().get("users", {}).get(username.lower())


def clear_cache():
    for f in (CACHE, ADMIN_TOKEN_FILE):
        try:
            safefile.remove(f)
        except Exception:
            pass


# ══════════════════════════════════════════════════════════════════
# الرمز الإداري
# ══════════════════════════════════════════════════════════════════

def save_admin_token(tok):
    try:
        ADMIN_TOKEN_FILE.parent.mkdir(parents=True, exist_ok=True)
        safefile.write_json(ADMIN_TOKEN_FILE, {"token": tok})
    except Exception:
        pass


def clear_admin_token():
    """يمسح الرمز الإداري المحفوظ — عند رفض الخادم له."""
    try:
        ADMIN_TOKEN_FILE.unlink(missing_ok=True)
    except Exception:
        pass


def admin_token():
    try:
        if ADMIN_TOKEN_FILE.exists():
            return json.loads(
                ADMIN_TOKEN_FILE.read_text(encoding="utf-8")).get("token", "")
    except Exception:
        pass
    return ""


# ══════════════════════════════════════════════════════════════════
# استدعاء دوال الخادم
# ══════════════════════════════════════════════════════════════════

class ServerBusy(ConnectionError):
    """تعثّرٌ مؤقت في الخادم (5xx · 408 · 429) — ليس رفضاً لكلمة المرور.

    5.6.0: كان يُرفع `ValueError` برسالة «خطأ من الخادم (503)» فيفشل الدخول
    كله ولو كانت كلمة المرور صحيحة ومحفوظةً على الجهاز — وهو «الدخول يفشل
    أحياناً». صار تعثّراً في الاتصال: يُعاد الطلب، ثم يُدخل من الذاكرة
    المحلية إن لزم."""


class ProjectPaused(ServerBusy):
    """المشروع موقوفٌ في Supabase (HTTP 540) — 5.12.103.

    كان يُعدّ رفضاً فيُمنع الدخول ولو كانت كلمة المرور صحيحة ومحفوظةً على
    الجهاز. صار كانقطاع الاتصال: يُدخل من الذاكرة المحلية، ويُقال السبب."""


PAUSED_HTTP = 540
PAUSED_MSG = "خدمة الحسابات السحابية متوقفة"
PAUSED_FIX = ("المشروع السحابي موقوف — افتح supabase.com واضغط "
              "«Restore project»، ثم أعد المحاولة بعد دقائق")


class SettingsMissing(ValueError):
    """هذا الجهاز لا يعرف رابط السحابة ومفتاحها العام (5.12.126)."""


NO_SETTINGS = "هذا الجهاز لا يعرف رابط السحابة"
SETTINGS_FIX = ("بياناتك على فلاشة؟ استعدها أولاً ثم ادخل — أو اضغط "
                "«🔗 إعدادات السحابة»")


def has_settings():
    """هل يعرف هذا الجهاز رابط السحابة ومفتاحها العام؟"""
    import app_config
    cfg = tenant.cloud_config()
    return bool((app_config.supabase_url() or cfg["url"])
                and (app_config.supabase_key() or cfg["key"]))


def find_settings():
    """يبحث عنهما إن لم يُعرفا: في بيانات البرنامج، ثم في فلاشةٍ موصولة —
    ويحفظهما في مجلد المستخدم. True إن صار الجهاز يعرفهما."""
    if has_settings():
        return True
    import app_config
    try:
        if app_config.adopt_from_data():
            return True
        from services import usb_restore
        url, key = usb_restore.cloud_from_drives()
        if url:
            app_config.save_public_cloud(url, key)
    except Exception:
        pass
    return has_settings()


def _transient(code):
    """تعثّرٌ في الخادم نفسه لا رفضٌ منه: كل 5xx، ومهلة الطلب وزحامه."""
    return code >= 500 or code in (408, 425, 429)


def _rpc(fn, payload, timeout=25, url=None, key=None):
    """ينادي دالة على الخادم بالمفتاح العام ويُرجع نتيجتها. (`url`/`key`:
    لتجربة إعداداتٍ قبل حفظها — 5.12.101)"""
    import app_config
    cfg = tenant.cloud_config()
    url = url or app_config.supabase_url() or cfg["url"]
    key = key or app_config.supabase_key() or cfg["key"]
    if not (url and key):
        raise SettingsMissing(f"{NO_SETTINGS}.\n{SETTINGS_FIX}")
    req = urllib.request.Request(
        f"{url.rstrip('/')}/rest/v1/rpc/{fn}",
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        method="POST",
        headers={"apikey": key, "Authorization": f"Bearer {key}",
                 "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = r.read().decode("utf-8", "replace")
            return json.loads(raw) if raw.strip() else None
    except urllib.error.HTTPError as e:
        detail = ""
        try:
            detail = e.read().decode("utf-8", "replace")
        except Exception:
            pass
        if e.code == 404:
            raise ValueError(
                "دوال الإدارة غير موجودة على الخادم.\n\n"
                "افتح Supabase ← SQL Editor ونفّذ الملف:\n"
                "    admin_rpc.sql") from e
        if e.code == PAUSED_HTTP:
            raise ProjectPaused(PAUSED_MSG) from e
        if _transient(e.code):
            raise ServerBusy(
                f"الخادم مشغولٌ مؤقتاً ({e.code}) — أعد المحاولة بعد "
                "لحظات") from e
        msg = ""
        try:
            msg = json.loads(detail).get("message", "")
        except Exception:
            msg = detail[:250]
        raise ValueError(msg or f"خطأ من الخادم ({e.code})") from e


def _missing_fn(e):
    """هل الخطأ أن الدالة ليست على الخادم بعد (ملف SQL لم يُنفَّذ)؟"""
    return "غير موجودة على الخادم" in str(e)


def _first(rows):
    if isinstance(rows, list):
        return dict(rows[0]) if rows else None
    return dict(rows) if isinstance(rows, dict) else None


def fetch_user(username, timeout=15):
    """حالة الحساب (فعّال؟ دوره؟ مصنعه؟) — **بلا أسرار** (3.0.0).

    يُسأل `auth_status`؛ وعلى خادمٍ لم يُرقَّ بعد `auth_login` القديمة."""
    try:
        return _first(_rpc("auth_status", {"p_username": username},
                           timeout=timeout))
    except ValueError as e:
        if not _missing_fn(e):
            raise
    return _first(_rpc("auth_login", {"p_username": username},
                       timeout=timeout))


def _secure_login(username, password, timeout=15):
    """الدخول بإثبات كلمة المرور للخادم (3.0.0) — لا تعود بصمتها ولا تُرسل.

    يعيد سجلّ المستخدم عند المطابقة، و{} عند الرفض، وNone إن لم تكن
    دوال 3.0.0 على الخادم بعد (فيُستعمل الطريق القديم إلى أن يُنفَّذ
    ملف SQL). والبصمة المحلية للدخول بلا إنترنت تُبنى هنا من الملح
    والإثبات نفسيهما."""
    import hashlib
    from services.auth import ITER
    try:
        salt = _rpc("auth_salt", {"p_username": username}, timeout=timeout)
    except ValueError as e:
        if _missing_fn(e):
            return None
        raise
    if not isinstance(salt, str) or not salt.strip():
        return None
    salt = salt.strip()
    try:
        raw_salt = bytes.fromhex(salt)
    except ValueError:
        return {}
    proof = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"),
                                raw_salt, ITER).hex()
    row = _first(_rpc("auth_login2", {"p_username": username,
                                      "p_proof": proof}, timeout=timeout))
    if not row:
        return {}
    row["password_hash"] = f"{salt}${proof}"
    if row.get("role") != ROLE_SUPER:
        try:
            row["plan"] = fetch_plan(username, proof, timeout=timeout)
        except ValueError:
            raise                  # رفضٌ صريح (اشتراك · أجهزة) يُعرض كما هو
        except Exception:
            # 5.6.0: تحقّقت كلمة المرور وتعثّر جلب الخطة وحدها — تبقى
            # الخطة المحفوظة على الجهاز ولا يفشل الدخول
            row["plan"] = (_cache_get(username) or {}).get("plan")
        # 3.2.0: ملف الحساب (القائمة والهوية) — لا يمنع الدخول أبداً
        try:
            row["profile"] = fetch_profile(username, proof, timeout=timeout,
                                           tenant_id=row.get("tenant_id"))
        except Exception:
            row["profile"] = None
    return row


# ══════════ الدخول السريع (5.12.116) ══════════
# كان الدخول أربعة طلباتٍ متتابعة (الملح · التحقق · الخطة · الملف)، كلٌّ
# باتصالٍ جديد: ثوانٍ على إنترنتٍ عادي، وعلى البطيء ينتظر كلٌّ منها ١٥
# ثانية قبل أن يُفتح من بيانات الجهاز. الآن — لمن سبق دخوله على هذا الجهاز
# وكلمة مروره هي نفسها — تُرسل الثلاثة **معاً**، وإن لم يُجب الخادم في أربع
# ثوانٍ يُفتح من بيانات الجهاز بشروط «الدخول بلا إنترنت» نفسها، ويُكمل
# التحقق في الخلفية: ما يصل متأخراً يُحفظ، والإيقاف يغلقه حارس الحساب.
FAST_WAIT = 4.0


def note_cloud(tenant_id, on):
    """اختار المدير العام النسخة السحابية لحسابٍ يعمل على جهازه هو أيضاً:
    تنطبق هنا الآن بلا دخولٍ جديد (5.12.141)."""
    from services import licensing
    data, hit = _cache_read(), False
    for u in data.get("users", {}).values():
        if (u.get("tenant_id") or "") == tenant_id and u.get("plan"):
            u["plan"]["no_cloud"], hit = not on, True
    if hit:
        _cache_write(data)
        licensing.forget_block_memo()
    return hit


def _known_proof(username, password):
    """(السجلّ المحفوظ، الملح، الإثبات) إن طابقت كلمةُ المرور آخرَ دخولٍ
    ناجح على هذا الجهاز — وإلا None فيُسلك الطريق المعتاد."""
    import hashlib
    import hmac
    from services.auth import ITER
    c = _cache_get(username) or {}
    salt, _, old = str(c.get("password_hash") or "").partition("$")
    if not (salt and old):
        return None
    try:
        raw = bytes.fromhex(salt)
    except ValueError:
        return None
    proof = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"),
                                raw, ITER).hex()
    return (c, salt, proof) if hmac.compare_digest(proof, old) else None


def _offline_ok(cached):
    """هل يصلح السجلّ المحفوظ لفتح البرنامج بلا جواب الخادم؟"""
    return bool(cached.get("is_active", True)) and (
        time.time() - cached.get("cached_at", 0)
        <= OFFLINE_GRACE_DAYS * 86400)


def _keep_row(username, row):
    _cache_put(username, row)
    if row.get("admin_token"):
        save_admin_token(row["admin_token"])


def _fast_login(username, known):
    """الجلسة — أو None ليُسلك الطريق المعتاد (خطأٌ أو كلمة مرورٍ تغيّرت)."""
    cached, salt, proof = known
    got, lock, box = {}, threading.Lock(), {"late": False, "sess": None}
    done = {}

    def full_row(row):
        """سجلّ الدخول كاملاً كما يبنيه `_secure_login`."""
        row["password_hash"] = f"{salt}${proof}"
        if row.get("role") != ROLE_SUPER:
            ok, plan_row = got.get("plan", (False, None))
            if not ok and isinstance(plan_row, ValueError):
                raise plan_row         # رفضٌ صريح (اشتراك · أجهزة)
            row["plan"] = plan_row if ok else cached.get("plan")
            ok, prof = got.get("profile", (False, None))
            row["profile"] = prof if ok else None
        return row

    def late(row):
        # جوابٌ وصل بعد أن فُتح البرنامج من بيانات الجهاز
        try:
            if row:
                _keep_row(username, full_row(row))
                if box["sess"] is not None:
                    box["sess"]["online"] = True
            elif row is not None:
                # كلمة المرور تغيّرت على الخادم: لا تفتح القديمة بعد الآن
                data = _cache_read()
                u = data.get("users", {}).get(username.lower())
                if u:
                    u["password_hash"] = ""
                    _cache_write(data)
        except Exception:
            pass

    def ask(name, fn):
        try:
            r = (True, fn())
        except Exception as e:                   # noqa: BLE001
            r = (False, e)
        with lock:
            got[name] = r
            was_late = box["late"]
        done[name].set()
        if name == "user" and was_late and r[0]:
            for k in ("plan", "profile"):
                if k in done:
                    done[k].wait(15)
            late(r[1] or {})

    jobs = {"user": lambda: _first(_rpc(
        "auth_login2", {"p_username": username, "p_proof": proof},
        timeout=15))}
    if cached.get("role") != ROLE_SUPER:
        jobs["plan"] = lambda: fetch_plan(username, proof)
        jobs["profile"] = lambda: fetch_profile(
            username, proof, tenant_id=cached.get("tenant_id"))
    for k in jobs:
        done[k] = threading.Event()
    for k, fn in jobs.items():
        threading.Thread(target=ask, args=(k, fn), daemon=True,
                         name=f"FastLogin-{k}").start()
    end = time.monotonic() + (FAST_WAIT if _offline_ok(cached) else 30)
    done["user"].wait(max(0.0, end - time.monotonic()))
    with lock:
        ok, row = got.get("user", (None, None))
        box["late"] = ok is None
    if ok is None:                               # لم يُجب الخادم في وقته
        if not _offline_ok(cached):
            return None
        box["sess"] = _session(username, cached, online=False)
        return box["sess"]
    if not ok and not isinstance(row, ValueError):
        raise row                                # تعثّرٌ في الشبكة أو الخادم
    if not ok or not row or row.get("role") != cached.get("role") \
            or (row.get("tenant_id") or "") != (cached.get("tenant_id") or "") \
            or not bool(row.get("is_active", True)):
        return None                              # الطريق المعتاد يقول السبب
    for k in ("plan", "profile"):
        if k in done:
            done[k].wait(max(1.0, end - time.monotonic()))
    row = full_row(row)
    _keep_row(username, row)
    return _session(username, row, online=True)


def _applied_profile_ver(tenant_id=None):
    """رقم ملف المدير المطبَّق — **في قاعدة هذا الحساب نفسه**.

    5.12.66: كان يُقرأ من القاعدة المفتوحة لحظة الدخول، وهي قاعدة من دخل
    قبله على الجهاز (أو القاعدة المشتركة قبل أي دخول) — فيُقال للخادم
    «طُبِّق» وهو لم يُطبَّق على حساب المصنع قط، فلا تصله هويته أبداً."""
    try:
        if tenant_id:
            import sqlite3
            from pathlib import Path
            from services import account_profile, tenant_db
            # المسار الذي ستفتحه الجلسة لهذا الحساب (لا قاعدة من قبله)
            tenant_db.pin_thread_tenant(tenant_id)
            try:
                path = Path(str(config.DB_PATH))
            finally:
                tenant_db.unpin_thread_tenant()
            if not path.exists():
                return 0
            c = sqlite3.connect(path.resolve().as_uri() + "?mode=ro",
                                uri=True, timeout=5)
            try:
                r = c.execute("SELECT value FROM app_settings WHERE key=?",
                              (account_profile.KEY_VER,)).fetchone()
            finally:
                c.close()
            return int(r[0]) if r and r[0] else 0
        from database.database import db
        from services import account_profile
        with db(readonly=True) as conn:
            return account_profile.applied_ver(conn)
    except Exception:
        return 0


def fetch_profile(username, proof, timeout=15, tenant_id=None):
    """ملف الحساب (3.2.0): {ver, data} — والبيانات فقط إن كان أحدث مما
    طُبِّق على هذا الجهاز. None إن لم تُرقَّ دوال الخادم."""
    try:
        row = _first(_rpc("auth_profile", {
            "p_username": username, "p_proof": proof,
            "p_have": _applied_profile_ver(tenant_id)}, timeout=timeout))
    except ValueError as e:
        if _missing_fn(e) or "auth_profile" in str(e):
            return None
        raise
    if not row:
        return None
    return {"ver": int(row.get("ver") or 0), "data": row.get("data") or ""}


def apply_pending_profile(session, username=None):
    """5.12.66: ملف المدير الذي جاء مع الدخول يُطبَّق الآن — بعد أن صارت
    قاعدة هذا الحساب هي المفتوحة (`login_flow._after_auth`).

    كان يُطبَّق داخل `login` قبل تبديل القاعدة: فتُحفظ هوية المصنع في قاعدة
    من دخل قبله على الجهاز (المدير) أو في القاعدة المشتركة، ويظهر شعاره
    هناك ولا يظهر في حسابه."""
    prof = (session or {}).pop("_profile", None)
    if not prof:
        return []
    return _apply_profile(prof, username or session.get("username"))


def _apply_profile(prof, username):
    """يطبّق ملف المدير على هذا الجهاز إن كان أحدث — بصمت عند أي خطأ."""
    if not prof or not prof.get("data"):
        return []
    try:
        from database.database import db
        from services import account_profile
        with db() as conn:
            return account_profile.apply(conn, prof.get("ver"),
                                         prof.get("data"), username)
    except Exception:
        return []


def owner_device():
    """هل هذا جهاز المدير العام؟ — رمزه الإداري عليه ودخل منه حديثاً.

    (جهاز عميلٍ دخله المدير مرةً ليضبطه يعود جهازَ عميلٍ بعد المهلة.)"""
    if not admin_token():
        return False
    old = time.time() - OFFLINE_GRACE_DAYS * 86400
    return any(u.get("role") == ROLE_SUPER and u.get("cached_at", 0) >= old
               for u in _cache_read().get("users", {}).values())


def fetch_plan(username, proof, timeout=15):
    """خطة الحساب (3.1.0) — ويُسجَّل هذا الجهاز ضمن أجهزته.

    None إن لم تكن دوال 3.1.0 على الخادم بعد (فلا قيود).

    5.12.128: من أنشأ حساباً وجرّبه على جهازه هو أخذ مكانَ جهاز العميل
    («اكتمل عدد الأجهزة المسموح») فلا يدخل العميل. جهاز المدير العام لا
    يُسجَّل ضمن أجهزة الحساب ولا يُرفض."""
    from services import plan
    try:
        row = _first(_rpc("auth_plan", {
            "p_username": username, "p_proof": proof,
            "p_device": "" if owner_device() else plan.device_id(),
            "p_device_name": plan.device_name()}, timeout=timeout))
    except ValueError as e:
        if _missing_fn(e) or "auth_plan" in str(e):
            return None
        raise
    return plan.normalize(row) if row else None


# ══════════════════════════════════════════════════════════════════
# تسجيل الدخول
# ══════════════════════════════════════════════════════════════════

def _default_admin_allowed(username):
    """الحسابات المحلية (`admin` · `sales`) تأتي مع كل تثبيت بكلمة مرورٍ
    معروفة: تصلح لجهازٍ جديد لم يدخل عليه حسابٌ سحابي، وتتوقف كلها بعده.

    5.12.97: كان التوقف لـ`admin` وحده — فبقي `sales` يفتح جهاز أي عميلٍ
    بصلاحية المدير العام. الآن القاعدة واحدة لكل حسابٍ محلي."""
    return not _cache_read().get("users", {})


def _session(username, row, online, notice=""):
    from services import plan
    role = row.get("role") or ROLE_FACTORY
    tid = row.get("tenant_id") or ""
    p = None if role == ROLE_SUPER else row.get("plan")
    if p:
        p = plan.normalize(p)
        plan.check(p)              # اشتراكٌ منتهٍ أو جهازٌ زائد ← لا دخول
        notice = "  ·  ".join(x for x in (notice, plan.notice(p)) if x)
    plan.set_current(p)
    if tid:
        tenant.update(tenant_id=tid,
                      role=(ROLE_SUPER if role == ROLE_SUPER else "factory"))
    sess = {"username": username,
            "full_name": row.get("full_name") or username,
            "role": role, "role_local": "accountant", "tenant_id": tid,
            "is_super": role == ROLE_SUPER, "plan": p,
            "online": online, "notice": notice}
    if role != ROLE_SUPER and row.get("profile"):
        # يُطبَّق بعد فتح قاعدة هذا الحساب لا قبله (5.12.66)
        sess["_profile"] = row.get("profile")
    return sess


def _retry_pause(seconds):
    """مهلة قصيرة قبل إعادة محاولة الدخول — خارج خيط الواجهة فقط.

    الدخول يجري عادةً في خيطٍ منفصل (بوابة الدخول)، فتُنتظر لحظةٌ كي
    يتعافى الخادم. أمّا إن نودي من خيط الواجهة فتُعاد المحاولة فوراً
    دون انتظار، كي لا تتجمّد النافذة.
    """
    if threading.current_thread() is threading.main_thread():
        return
    threading.Event().wait(max(0.0, float(seconds)))


def login(username, password):
    """الدخول بثلاث مراحل: محلي ← سحابي ← ذاكرة محلية."""
    username = (username or "").strip()
    if not username or not password:
        raise ValueError("أدخل اسم المستخدم وكلمة المرور")

    # (1) الحساب المحلي — مدير عام في أي نسخة، ويُعطَّل تلقائياً بعد
    #     إنشاء أول حساب سحابي فلا يصل للعملاء.
    try:
        from services import auth as local_auth
        lu = local_auth.verify_login(username, password)
        if lu and _default_admin_allowed(username):
            from services import plan
            plan.set_current(None)
            tenant.update(role="super_admin")
            return {"username": lu["username"],
                    "full_name": lu.get("full_name") or lu["username"],
                    "role": ROLE_SUPER,
                    "role_local": lu.get("role", "accountant"),
                    "tenant_id": tenant.tenant_id(),
                    "is_super": True, "online": False, "notice": ""}
    except Exception:
        pass

    # (2) الحساب السحابي — بالإثبات الآمن، أو بالطريق القديم إلى أن
    #     يُنفَّذ ملف SQL الجديد على الخادم.
    # 5.6.0: تعثّرٌ عابر في الشبكة أو الخادم يُعاد مرةً بعد لحظة — قبل
    # النزول إلى الذاكرة المحلية (كان يُحسم من أول تعثّر)
    online, row, net_err = True, None, ""
    secure, paused, tries = None, False, LOGIN_TRIES
    # 5.12.126: جهازٌ استُعيدت بياناته ولا يعرف رابط السحابة — كان يُرفض
    # الدخول والبيانات كلها عليه. هو كالعمل بلا إنترنت: من ذاكرة الجهاز
    unset = False
    find_settings()
    known = _known_proof(username, password)
    if known:                      # كتبه بحروفٍ كبيرة؟ يُعرف باسمه المحفوظ
        username = known[0].get("username") or username
    if known:                      # 5.12.116: الطلبات معاً لا متتابعة
        try:
            fast = _fast_login(username, known)
            if fast is not None:
                return fast
        except SettingsMissing:
            pass                   # يُقال في الطريق المعتاد
        except ValueError:
            raise                  # رفضٌ صريح من الخادم (اشتراك · أجهزة)
        except ProjectPaused as e:
            online, net_err, paused, tries = False, str(e), True, 0
        except Exception as e:                   # noqa: BLE001
            online, net_err = False, (str(e) if isinstance(e, ServerBusy)
                                      else type(e).__name__)
            tries -= 1             # هذه محاولةٌ — تبقى الثانية
            _retry_pause(LOGIN_RETRY_WAIT)
    for attempt in range(tries):
        online, row, net_err, secure = True, None, "", None
        try:
            secure = _secure_login(username, password)
            if secure is None:
                row = _first(_rpc("auth_login", {"p_username": username}))
            break
        except SettingsMissing:
            online, unset, net_err = False, True, NO_SETTINGS
            break
        except ValueError:
            raise                  # رسالة الخادم الواضحة تُعرض كما هي
        except ProjectPaused as e:
            online, net_err, paused = False, str(e), True
            break                  # الإيقاف ليس عابراً — لا ينتظر المستخدم
        except Exception as e:
            online, net_err = False, (str(e) if isinstance(e, ServerBusy)
                                      else type(e).__name__)
            if attempt + 1 < tries:
                _retry_pause(LOGIN_RETRY_WAIT)

    if online:
        if not secure and not row:
            # 5.12.128: «Amal» و«amal» اسمٌ واحد لمن يكتبه — الخادم يفرّق
            # بين الحروف الكبيرة والصغيرة فكان يرفض حساباً صحيحاً
            real = _name_as_saved(username)
            if real:
                return login(real, password)
        if secure is not None:
            if not secure:
                raise ValueError("اسم المستخدم أو كلمة المرور غير صحيحة")
            row = secure
        elif not row or not verify_password(password,
                                            row.get("password_hash", "")):
            raise ValueError("اسم المستخدم أو كلمة المرور غير صحيحة")
        if not bool(row.get("is_active", True)):
            # 5.12.66: يُحفظ الإيقاف أولاً — فيعرفه رابط المدير على الجهاز
            # (يتوقف معه) والدخول بلا اتصال
            try:
                _cache_put(username, row)
                from services import licensing
                licensing.forget_block_memo()
            except Exception:
                pass
            raise ValueError("الحساب موقوف — يرجى مراجعة الإدارة")
        _cache_put(username, row)
        if row.get("admin_token"):
            save_admin_token(row["admin_token"])
        return _session(username, row, online=True)

    # (3) بلا اتصال: الذاكرة المحلية
    cached = _cache_get(username)
    if not cached:
        if unset:
            raise SettingsMissing(f"{NO_SETTINGS}.\n{SETTINGS_FIX}")
        if paused:
            raise ValueError(
                PAUSED_MSG + " الآن — لم يُتحقَّق من كلمة المرور.\n\n"
                "أول دخولٍ لهذا الحساب على هذا الجهاز يحتاجها.\n"
                "لصاحب النظام: " + PAUSED_FIX + ".")
        # 5.6.0: لا يُقال «كلمة المرور غير صحيحة» والسبب انقطاعٌ لا خطأ
        raise ValueError(
            "تعذّر الوصول إلى الخادم الآن — لم يُتحقَّق من كلمة المرور.\n\n"
            "أول دخولٍ لهذا الحساب على هذا الجهاز يحتاج اتصالاً بالإنترنت؛ "
            "تحقّق من الاتصال ثم أعد المحاولة."
            + (f"\n\n({net_err})" if net_err else ""))
    if not verify_password(password, cached.get("password_hash", "")):
        raise ValueError("اسم المستخدم أو كلمة المرور غير صحيحة")
    if not cached.get("is_active", True):
        raise ValueError("الحساب موقوف — يرجى مراجعة الإدارة")
    age = (time.time() - cached.get("cached_at", 0)) / 86400
    if age > OFFLINE_GRACE_DAYS:
        raise ValueError(
            f"مضى {int(age)} يوماً بلا تحقّق من الحساب — "
            + ("لصاحب النظام: " + PAUSED_FIX if paused
               else "اضغط «🔗 إعدادات السحابة»" if unset
               else "اتصل بالإنترنت للمتابعة"))
    return _session(username, cached, online=False,
                    notice=(PAUSED_FIX if paused
                            and cached.get("role") == ROLE_SUPER
                            else f"عمل دون اتصال ({net_err})"))


# ══════════════════════════════════════════════════════════════════
# إدارة الحسابات (عبر دوال الخادم)
# ══════════════════════════════════════════════════════════════════

def _new_tenant_id():
    import uuid
    return f"F-{uuid.uuid4().hex[:12].upper()}"


def _need_token():
    tok = admin_token()
    if not tok:
        raise ValueError(
            "أنشئ حساب المدير العام أولاً.\n\n"
            "ضع علامة على «حساب مدير عام»، واكتب اسم مستخدم وكلمة "
            "مرور، ثم اضغط «إنشاء الحساب».")
    return tok


def _admin_call(fn, payload, timeout=20):
    """ينادي دالة إدارية، ويمسح الرمز الميت عند رفضه.

    فلا يبقى النظام عالقاً برمز لا وجود له بعد حذف الحسابات.
    """
    try:
        return _rpc(fn, payload, timeout=timeout)
    except ValueError as e:
        if "رمز إداري" in str(e):
            clear_admin_token()
            raise ValueError(
                "الرمز الإداري لم يعد صالحاً — جُدِّد على الخادم (ترقية "
                "الأمان 3.0.0) أو حُذفت الحسابات.\n\nسجّل الخروج ثم ادخل "
                "بحساب المدير العام فيُحفظ رمزه الجديد. وإن حُذفت "
                "الحسابات فأنشئ المدير العام من جديد.") from e
        raise


def refresh_admin_token(username, password):
    """يجدّد الرمز الإداري بدخولٍ سحابي — بلا تسجيل خروج (5.6.0).

    الرمز يُحفظ عند الدخول السحابي وحده؛ فمن دخل والإنترنت منقطع، أو جُدِّد
    رمزه على الخادم، وجد «الحسابات والمصانع» ترفض العمل حتى يخرج ويدخل.
    الآن تُطلب كلمة مروره في الشاشة نفسها ويُجدَّد الرمز."""
    row = _secure_login((username or "").strip(), password or "")
    if row is None:
        row = _first(_rpc("auth_login", {"p_username": username}))
        if not row or not verify_password(password,
                                          row.get("password_hash", "")):
            raise ValueError("كلمة المرور غير صحيحة")
    if not row:
        raise ValueError("كلمة المرور غير صحيحة")
    if row.get("role") != ROLE_SUPER:
        raise ValueError("هذا الحساب ليس مديراً عاماً")
    tok = row.get("admin_token") or ""
    if not tok:
        raise ValueError("لم يُرسل الخادم رمزاً إدارياً لهذا الحساب — نفّذ "
                         "ملف admin_rpc.sql المحدَّث على الخادم")
    save_admin_token(tok)
    _cache_put(username, row)
    return True


def is_token_error(e):
    """هل الخطأ أن الرمز الإداري غائبٌ أو منتهٍ؟ (يُجدَّد بكلمة المرور)"""
    t = str(e)
    return ("الرمز الإداري" in t or "رمز إداري" in t
            or "أنشئ حساب المدير العام أولاً" in t)


def server_version():
    """إصدار دوال الخادم — يكشف عدم تنفيذ ملف SQL المحدَّث."""
    try:
        v = _rpc("rpc_version", {}, timeout=12)
        return v if isinstance(v, str) else ""
    except Exception:
        return ""


def _ver(v):
    from services.licensing import _ver_tuple
    return _ver_tuple(v or "0")


def _require_current_rpc(minimum=RPC_MIN):
    """يمنع العمليات إن كانت دوال الخادم قديمة، ويشرح الحل."""
    v = server_version()
    if v and _ver(v) < _ver(minimum):
        raise ValueError(
            f"دوال الخادم قديمة (إصدار {v}، المطلوب {minimum}).\n\n"
            f"افتح Supabase ← SQL Editor ← New query\n"
            f"والصق ملف admin_rpc.sql كاملاً ثم اضغط RUN.\n\n"
            f"تأكد أن الملف كامل من أول سطر إلى آخره.")
    if not v:
        raise ValueError(
            "دوال الإدارة غير موجودة على الخادم.\n\n"
            "افتح Supabase ← SQL Editor ← New query\n"
            "والصق ملف admin_rpc.sql كاملاً ثم اضغط RUN.")


def create_admin(username, password, full_name="المدير العام"):
    """ينشئ حساب مدير عام.

    أول مدير يُنشأ عبر `bootstrap_admin` **بلا رمز** — وهي دالة على
    الخادم ترفض العمل إن وُجد مدير مسبقاً. والمدراء التالون يُنشأون
    بالرمز الإداري كأي حساب.
    """
    username = (username or "").strip()
    if not username:
        raise ValueError("أدخل اسم المستخدم")
    if len(password or "") < 4:
        raise ValueError("كلمة المرور قصيرة — 4 أحرف على الأقل")
    _require_current_rpc()
    tid = _new_tenant_id()

    # الرمز المحفوظ محلياً قد يكون **ميتاً**: لو حُذفت حسابات المصانع
    # من السحابة يبقى الملف عندنا فيُرسَل رمز لا وجود له ويفشل بـ
    # «رمز إداري غير صالح» — والنظام يعجز عن إنشاء أول مدير من جديد.
    # لذلك نجرّب بالرمز، وعند رفضه نسقط تلقائياً إلى التأسيس.
    if admin_token():
        try:
            return create_user(username, password, role=ROLE_SUPER,
                               full_name=full_name,
                               factory_name="الإدارة العامة")
        except ValueError as e:
            # 5.12.99: `_admin_call` يعيد صياغة الرفض («الرمز الإداري لم يعد
            # صالحاً…») فلم تكن «رمز إداري» فيه — فبقي الرمز الميت يمنع
            # إنشاء المدير العام بدل السقوط إلى التأسيس
            if not is_token_error(e):
                raise
            clear_admin_token()

    tok = _rpc("bootstrap_admin", {"p_username": username,
                                   "p_hash": hash_password(password),
                                   "p_tenant": tid})
    if isinstance(tok, str) and tok:
        save_admin_token(tok)
    return {"username": username, "tenant_id": tid, "role": ROLE_SUPER}


def check_new_user(username, password, users=()):
    """يرفض ما لا يصلح لحسابٍ جديد — قبل أن تُختار شاشاته (5.12.128).

    «Amal» و«amal» اسمٌ واحد: حسابان بهما يختلطان على الجهاز الواحد."""
    username = (username or "").strip()
    if not username:
        raise ValueError("أدخل اسم المستخدم")
    if len(password or "") < 4:
        raise ValueError("كلمة المرور قصيرة — 4 أحرف على الأقل")
    for u in users or ():
        if (u.get("username") or "").lower() == username.lower():
            raise ValueError(
                f"اسم المستخدم «{u['username']}» مستخدمٌ لحساب "
                f"«{u.get('full_name') or u.get('tenant_id')}» — اختر غيره")


def _name_as_saved(username):
    """الاسم كما أُنشئ على الخادم إن اختلف عن المكتوب في حالة الأحرف
    وحدها — وإلا None (ولا طلب لاسمٍ عربي: لا حالة لأحرفه)."""
    seen = {username}
    try:
        if username.lower() == username.upper() or fetch_user(username):
            return None                          # الاسم صحيح — فالخطأ غيره
    except Exception:                            # noqa: BLE001
        return None
    for name in (username.lower(), username.capitalize(), username.title(),
                 username.upper()):
        if name in seen:
            continue
        seen.add(name)
        try:
            row = fetch_user(name)
        except Exception:                        # noqa: BLE001
            return None
        if row:
            return row.get("username") or name
    return None


def create_user(username, password, role=ROLE_FACTORY, tenant_id=None,
                full_name="", factory_name=""):
    """ينشئ حساب مصنع. الخادم ينشئ سجل المصنع والمستخدم معاً."""
    username = (username or "").strip()
    check_new_user(username, password)
    _require_current_rpc()
    check_new_user(username, password, list_users())
    tid = tenant_id or _new_tenant_id()
    _admin_call("admin_create_user", {
        "p_token": _need_token(), "p_username": username,
        "p_hash": hash_password(password), "p_role": role,
        "p_tenant": tid, "p_name": factory_name or full_name or username})
    return {"username": username, "tenant_id": tid, "role": role}


def list_users(timeout=15):
    return _admin_call("admin_list_users", {"p_token": _need_token()},
                timeout=timeout) or []


def set_user_active(username, active):
    _admin_call("admin_set_active", {"p_token": _need_token(),
                              "p_username": username,
                              "p_active": bool(active)})
    return True


def delete_user(username):
    _admin_call("admin_delete_user", {"p_token": _need_token(),
                               "p_username": username})
    try:
        data = _cache_read()
        data.get("users", {}).pop(username.lower(), None)
        _cache_write(data)
    except Exception:
        pass
    return True


# ── الخطط (3.1.0) ──

def list_plans(timeout=15):
    """خطط المصانع: {tenant_id: خطة} — فارغ إن لم تُرقَّ دوال الخادم."""
    from services import plan
    try:
        rows = _admin_call("admin_list_plans", {"p_token": _need_token()},
                           timeout=timeout) or []
    except ValueError as e:
        if _missing_fn(e):
            return {}
        raise
    out = {}
    for r in rows:
        p = plan.normalize(r)
        p["name"] = r.get("name") or ""
        out[r.get("tenant_id") or ""] = p
    return out


def set_plan(tenant_id, plan_type, screens, expires_at, max_devices):
    """يحفظ خطة المصنع: النوع · الشاشات · آخر يوم · عدد الأجهزة."""
    if not tenant_id:
        raise ValueError("حدّد الحساب")
    _require_current_rpc("3.1.0")
    _admin_call("admin_set_plan", {
        "p_token": _need_token(), "p_tenant": tenant_id,
        "p_type": plan_type,
        "p_screens": json.dumps(list(screens or []), ensure_ascii=False)
        if screens else "",
        "p_expires": expires_at or None,
        "p_max_devices": int(max_devices or 0)})
    return True


# ── تعديل الحساب وملفه (3.2.0) ──

def update_account(username, full_name="", password="", factory_name=""):
    """يعدّل حساباً قائماً: الاسم الظاهر · كلمة المرور · اسم المصنع.
    الفارغ يبقى كما هو."""
    username = (username or "").strip()
    if not username:
        raise ValueError("اختر الحساب")
    if password and len(password) < 4:
        raise ValueError("كلمة المرور قصيرة — 4 أحرف على الأقل")
    if not (full_name or password or factory_name):
        raise ValueError("لا تعديل — اكتب ما تريد تغييره")
    _require_current_rpc("3.2.0")
    _admin_call("admin_update_user", {
        "p_token": _need_token(), "p_username": username,
        "p_full_name": (full_name or "").strip(),
        "p_hash": hash_password(password) if password else "",
        "p_factory_name": (factory_name or "").strip()})
    if password:
        # الحساب على هذا الجهاز يدخل بكلمته الجديدة لا القديمة
        try:
            data = _cache_read()
            data.get("users", {}).pop(username.lower(), None)
            _cache_write(data)
        except Exception:
            pass
    return True


def get_profile(tenant_id, timeout=20):
    """(الملف كقاموس، رقم إصداره) — ({}, 0) إن لم يُحفظ بعد."""
    from services import account_profile
    _require_current_rpc("3.2.0")
    row = _first(_admin_call("admin_get_profile", {
        "p_token": _need_token(), "p_tenant": tenant_id}, timeout=timeout))
    if not row:
        return {}, 0
    return (account_profile.unpack(row.get("data")),
            int(row.get("ver") or 0))


def set_profile(tenant_id, nav_nodes=None, identity=None, timeout=40):
    """يحفظ ملف الحساب ويعيد رقم إصداره الجديد — يُطبَّق عند دخوله التالي."""
    from services import account_profile
    if not tenant_id:
        raise ValueError("حدّد الحساب")
    txt = account_profile.pack(nav_nodes, identity)
    _require_current_rpc("3.2.0")
    v = _admin_call("admin_set_profile", {
        "p_token": _need_token(), "p_tenant": tenant_id,
        "p_profile": txt}, timeout=timeout)
    if isinstance(v, list):
        v = _first(v)
        v = (list(v.values())[0] if isinstance(v, dict) and v else 0)
    return int(v or 0)


# ── رابط المدير لكل حساب (3.3.0) ──

def report_link(tenant_id, url, mode="funnel", timeout=15):
    """جهاز الحساب يرسل عنوان رابطه (أو يحذفه بعنوانٍ فارغ) — العنوان وحده.

    يُستدعى من `services.link_share` بإذن صاحب الجهاز (الخيار في نافذة
    الرابط)، ولا يقبله الخادم إلا من جهازٍ مسجّل للحساب."""
    from services import plan
    return _rpc("device_link", {
        "p_tenant": tenant_id, "p_device": plan.device_id(),
        "p_url": url or "", "p_mode": mode or "funnel",
        "p_name": plan.device_name()}, timeout=timeout)


def list_links(timeout=15):
    """روابط الحسابات للمدير العام: {tenant_id: [{url, mode, device, at}]} —
    الأحدث أولاً. None إن لم تُرقَّ دوال الخادم إلى 3.3.0."""
    try:
        rows = _admin_call("admin_list_links", {"p_token": _need_token()},
                           timeout=timeout) or []
    except ValueError as e:
        if _missing_fn(e):
            return None
        raise
    out = {}
    for r in rows:
        out.setdefault(r.get("tenant_id") or "", []).append({
            "url": r.get("url") or "", "mode": r.get("mode") or "funnel",
            "device": r.get("device_name") or "",
            "at": r.get("updated_at") or ""})
    return out


def reset_devices(tenant_id):
    """يفرّغ قائمة أجهزة المصنع — فيُسجَّل كل جهازٍ من جديد عند دخوله."""
    _require_current_rpc("3.1.0")
    _admin_call("admin_reset_devices", {"p_token": _need_token(),
                                        "p_tenant": tenant_id})
    return True


def user_exists(username, timeout=10):
    try:
        return fetch_user(username, timeout=timeout) is not None
    except Exception:
        return False


# ══════════════════════════════════════════════════════════════════
# التشخيص
# ══════════════════════════════════════════════════════════════════

def probe(url, key, timeout=12):
    """5.12.101: يجرّب رابطاً ومفتاحاً عامّاً **قبل حفظهما** —
    {"ok", "reachable", "rpc", "version", "message"}. لا يحفظ شيئاً.

    ok: الخادم قبل المفتاح (ولو كانت دوال الإدارة ناقصة — هذه تُصلَح بملف
    SQL، والإعدادات نفسها صحيحة). والمفتاح السري يُرفض قبل أي اتصال."""
    import app_config
    from services.customer_setup import is_secret_key
    url, key = app_config.clean_url(url), str(key or "").strip()
    out = {"ok": False, "reachable": False, "rpc": False, "version": "",
           "message": ""}
    if not url.startswith("https://") or "." not in url:
        out["message"] = "الرابط غير صحيح — يبدأ بـ https:// (Project URL)"
        return out
    if not key:
        out["message"] = "اكتب المفتاح العام"
        return out
    if is_secret_key(key):
        out["message"] = ("هذا مفتاح الخدمة السري — لا يوضع هنا. ضع المفتاح "
                          "العام (publishable أو anon)")
        return out
    try:
        _rpc("auth_login", {"p_username": "__probe__"}, timeout=timeout,
             url=url, key=key)
        out.update(ok=True, reachable=True, rpc=True)
    except ProjectPaused:
        out.update(reachable=True, message=PAUSED_FIX)
        return out
    except ServerBusy as e:
        out.update(reachable=True, message=str(e))
        return out
    except ValueError as e:
        out["reachable"] = True
        txt = str(e)
        low = txt.lower()
        if _missing_fn(e):
            out["ok"] = True
            out["message"] = ("الرابط والمفتاح صحيحان، لكن دوال الإدارة غير "
                              "موجودة على الخادم — نفّذ cloud/admin_rpc.sql "
                              "في Supabase")
            return out
        if ("api key" in low or "apikey" in low or "jwt" in low
                or "401" in low or "403" in low or "unauthor" in low):
            out["message"] = "المفتاح غير صحيح لهذا المشروع"
            return out
        # ردٌّ عاديٌّ من الدالة (مثل «اسم المستخدم غير موجود»): الخادم قبِل
        out.update(ok=True, rpc=True)
    except Exception as e:                       # noqa: BLE001
        out["message"] = (f"تعذّر الوصول للرابط ({type(e).__name__}) — "
                          "تأكّد من الرابط ومن الإنترنت")
        return out
    try:
        v = _rpc("rpc_version", {}, timeout=timeout, url=url, key=key)
        out["version"] = v if isinstance(v, str) else ""
    except Exception:
        pass
    return out


def diagnose():
    """فحص شامل: الإعدادات · الاتصال · الدوال · الرمز الإداري."""
    import app_config
    out = {"url": "", "pub": False, "reachable": False, "rpc": False,
           "paused": False, "has_token": bool(admin_token()), "rpc_version": "",
           "expected": RPC_EXPECTED, "message": ""}
    try:
        cfg = tenant.cloud_config()
        out["url"] = app_config.supabase_url() or cfg.get("url") or ""
        out["pub"] = bool(app_config.supabase_key() or cfg.get("key"))
    except Exception:
        pass
    if not (out["url"] and out["pub"]):
        out["message"] = ("هذا الجهاز لا يعرف رابط السحابة ومفتاحها العام — "
                          "أدخلهما من «🔗 إعدادات السحابة»")
        return out
    try:
        _rpc("auth_login", {"p_username": "__probe__"}, timeout=12)
        out["reachable"] = out["rpc"] = True
        out["rpc_version"] = server_version()
        if _ver(out["rpc_version"]) < _ver(RPC_EXPECTED):
            out["message"] = (
                f"دوال الخادم قديمة ({out['rpc_version'] or 'غير معروف'}) — "
                f"المطلوب {RPC_EXPECTED}.\n"
                f"نفّذ ملف admin_rpc.sql كاملاً في Supabase.")
        else:
            out["message"] = ("جاهز — أنشئ حساب المدير العام"
                              if not out["has_token"] else "جاهز تماماً")
    except ValueError as e:
        out["reachable"] = True
        out["message"] = str(e).splitlines()[0]
    except ProjectPaused:
        out.update(reachable=True, paused=True, message=PAUSED_MSG)
    except ServerBusy as e:
        out.update(reachable=True, busy=True, message=str(e))
    except Exception as e:
        out["message"] = f"تعذّر الاتصال: {type(e).__name__}"
    return out


def is_owner_copy():
    """للتوافق مع كود قديم — لم تعد تُستخدم في أي قرار."""
    return True
