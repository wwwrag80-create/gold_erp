# -*- coding: utf-8 -*-
"""الترخيص — ما بقي من السحابة: المدير يوقف البرنامج عن أي مصنع.

**منذ 4.29 لا تُرفع بيانات مصنعٍ ولا تُستقبل.** كل مصنع يعمل على جهازه
وحده، ويحفظ نسخه عليه (`services/storage.py`). والذي يمرّ عبر الشبكة
شيئان فقط، وكلاهما عن **الحساب** لا عن البيانات:

1. عند الدخول: التحقق من اسم المستخدم وكلمة المرور وحالة الحساب.
2. أثناء العمل: سؤالٌ دوري صغير «هل الحساب ما زال نشطاً؟» — فإن أوقفه
   المدير توقّف البرنامج عند العميل خلال دقائق، لا عند الدخول القادم
   وحده (الذي قد يتأخر أياماً والجهاز لا يُطفأ).

بلا إنترنت يستمر العمل كما هو؛ وآخر حالةٍ معروفة تُحفظ على الجهاز،
فحسابٌ أُوقف لا يدخل ولو قُطع الإنترنت بعد إيقافه.
"""
import threading
import time
from pathlib import Path

import config

# كل كم يُسأل عن حالة الحساب أثناء العمل
CHECK_EVERY_SEC = 20 * 60

# مجلد النسخ القديم (قبل توحيد النسخ في storage) — يُمسح عند التهيئة
BACKUP_DIR = Path(str(config.BASE_DIR)) / "backups" / "auto"

APP_VERSION = getattr(config, "APP_VERSION", "1.0.0")


# ══════════════════════════════════════════════════════════════════
#  حالة الحساب
# ══════════════════════════════════════════════════════════════════

def account_status(username, timeout=10):
    """حالة الحساب من السحابة: {online, known, active}.

    * `online=False`: تعذّر السؤال (لا إنترنت) — لا يُتخذ أي قرار.
    * `known=False`: حسابٌ محلي لا سحابي (مدير النسخة الأصلية).
    تُحدَّث الذاكرة المحلية بالحالة، فالدخول بلا اتصال يعرفها أيضاً.
    """
    from services import cloud_auth
    name = (username or "").strip()
    if not name:
        return {"online": False, "known": False, "active": True}
    try:
        row = cloud_auth.fetch_user(name, timeout=timeout)
    except Exception:
        return {"online": False, "known": False, "active": True}
    if not row:
        return {"online": True, "known": False, "active": True}
    active = bool(row.get("is_active", True))
    try:
        cloud_auth._cache_put(name, row)
        forget_block_memo()
    except Exception:
        pass
    return {"online": True, "known": True, "active": active}


# ══════════════════════════════════════════════════════════════════
#  5.12.66: مصنعٌ موقوف أو منتهٍ اشتراكه — يتوقف رابطه أيضاً
# ══════════════════════════════════════════════════════════════════
#
# كان الإيقاف يغلق البرنامج ويمنع الدخول، ورابطُ المدير على جهاز المصنع
# يبقى يخدم بياناته من شاشة الدخول — فالإيقاف ناقص. الآن يُسأل الرابط عن
# حالة المصنع من الذاكرة المحلية (تحدّثها كل محاولة دخول، وحارس الحساب
# أثناء العمل، ومراقبٌ خفيف وشاشة الدخول ظاهرة): موقوفٌ ⇒ صفحة «موقوف»
# بلا بيانات ولا عمليات، ولا يُمسح شيءٌ من الجوال — فيعود كما كان فور
# إعادة التفعيل.

_BLOCK_MEMO = {}
_CLOUD_MEMO = {}


def tenant_blocked(tenant_id, ttl=60):
    """«suspended» أوقفته الإدارة (كل حساباته) · «expired» انتهى اشتراكه ·
    "" يعمل — من الذاكرة المحلية بلا اتصال، ومحفوظاً دقيقةً."""
    tid = (tenant_id or "").strip()
    if not tid:
        return ""
    now = time.time()
    hit = _BLOCK_MEMO.get(tid)
    if hit and now - hit[0] < ttl:
        return hit[1]
    state = ""
    try:
        from services import cloud_auth, plan
        users = [u for u in cloud_auth._cache_read().get("users", {})
                 .values() if (u.get("tenant_id") or "") == tid
                 and u.get("role") != "super_admin"]
        if users and all(not u.get("is_active", True) for u in users):
            state = "suspended"
        else:
            plans = [u.get("plan") for u in users if u.get("plan")]
            lefts = []
            for pl in plans:
                try:
                    lefts.append(plan.days_left(plan.normalize(pl)))
                except Exception:
                    lefts.append(None)
            if lefts and all(x is not None and x < 0 for x in lefts):
                state = "expired"
    except Exception:
        state = ""
    _BLOCK_MEMO[tid] = (now, state)
    return state


def cloud_denied(tenant_id, ttl=60):
    """هل ألغى المدير العام النسخة السحابية لرابط هذا الحساب؟ (5.12.141 — من
    آخر خطةٍ وصلت الجهاز، بلا اتصال، ومحفوظاً دقيقةً). والرابط المباشر يعمل
    كما هو."""
    tid = (tenant_id or "").strip()
    if not tid:
        return False
    now = time.time()
    hit = _CLOUD_MEMO.get(tid)
    if hit and now - hit[0] < ttl:
        return hit[1]
    try:
        from services import cloud_auth, plan
        L = [u for u in cloud_auth._cache_read().get("users", {}).values()
             if (u.get("tenant_id") or "") == tid and u.get("plan")
             and u.get("role") != "super_admin"]
        last = max(L, key=lambda u: u.get("cached_at") or 0, default=None)
        off = bool(last) and not plan.cloud_ok(plan.normalize(last["plan"]))
    except Exception:
        return bool(hit and hit[1])
    _CLOUD_MEMO[tid] = (now, off)
    return off


def forget_block_memo():
    _BLOCK_MEMO.clear()
    _CLOUD_MEMO.clear()


class LinkStatusWatch(threading.Thread):
    """يسأل كل 20 دقيقة عن حالة آخر حسابٍ دخل على الجهاز — فيعرف الرابط
    الإيقاف والجهازُ على شاشة الدخول لا يدخله أحد. سؤالٌ صغير عن الحساب
    وحده، وبلا إنترنت لا يتغيّر شيء."""

    def __init__(self, interval=CHECK_EVERY_SEC, first_delay=120):
        super().__init__(daemon=True, name="LinkStatusWatch")
        self.interval = interval
        self.first_delay = first_delay
        self._stop = threading.Event()

    def stop(self):
        self._stop.set()

    def run(self):
        if self._stop.wait(timeout=self.first_delay):
            return
        while not self._stop.is_set():
            try:
                from services import login_flow
                user = login_flow.load_last_user()
                if user:
                    st = account_status(user)
                    if st.get("online"):
                        forget_block_memo()
            except Exception:
                pass
            if self._stop.wait(timeout=self.interval):
                return


_WATCH = None


def start_link_status_watch():
    global _WATCH
    if _WATCH is None or not _WATCH.is_alive():
        _WATCH = LinkStatusWatch()
        _WATCH.start()
    return _WATCH


class AccountGuard(threading.Thread):
    """خيطٌ خلفي يسأل عن حالة الحساب كل `interval` ثانية.

    عند الإيقاف يُنادى `on_suspended()` مرةً واحدة — والواجهة تتولّى
    العرض والإغلاق على خيطها هي. لا يُرسل شيئاً عن بيانات المصنع.
    """

    def __init__(self, username, on_suspended, interval=CHECK_EVERY_SEC,
                 first_delay=90):
        super().__init__(daemon=True, name="AccountGuard")
        self.username = username
        self.on_suspended = on_suspended
        self.interval = interval
        self.first_delay = first_delay
        self._stop = threading.Event()
        self.last = {"when": "", "online": False, "active": True}
        # سبب الإغلاق: «suspended» أوقفته الإدارة · «expired» انتهى الاشتراك
        self.reason = ""

    def stop(self):
        self._stop.set()

    def check_now(self):
        st = account_status(self.username)
        self.last = dict(st, when=time.strftime("%Y-%m-%d %H:%M"))
        expired = False
        try:
            from services import plan
            left = plan.days_left(plan.current())
            expired = left is not None and left < 0
        except Exception:
            pass
        if expired or (st["online"] and st["known"] and not st["active"]):
            self.reason = "expired" if expired else "suspended"
            self._stop.set()
            try:
                self.on_suspended()
            except Exception:
                pass
        return st

    def run(self):
        if self._stop.wait(timeout=self.first_delay):
            return
        while not self._stop.is_set():
            self.check_now()
            if self._stop.wait(timeout=self.interval):
                return


# ══════════════════════════════════════════════════════════════════
#  إيقاف مصنع كامل — للمدير
# ══════════════════════════════════════════════════════════════════

def factory_accounts(users, tenant_id):
    """حسابات المصنع الواحد من قائمة الحسابات."""
    return [u for u in (users or [])
            if (u.get("tenant_id") or "") == (tenant_id or "")
            and u.get("role") != "super_admin"]


def set_factory_active(tenant_id, active, users=None):
    """يوقف مصنعاً (كل حساباته) أو يفعّله — للمدير العام.

    الإيقاف على مستوى الحساب لأن الحساب هو ما يُسأل عنه عند الدخول
    وأثناء العمل؛ فإيقاف كل حسابات المصنع يوقف البرنامج عنده كله.
    يعيد عدد الحسابات التي تغيّرت.
    """
    from services import cloud_auth
    if not tenant_id:
        raise ValueError("حدّد المنشأة")
    rows = factory_accounts(
        users if users is not None else cloud_auth.list_users(), tenant_id)
    if not rows:
        raise ValueError("لا حسابات لهذه المنشأة")
    # 5.12.71: انقطاعٌ في منتصف الحسابات كان يوقف الحلقة ويترك المصنع
    # نصفَ موقوف (حسابٌ يدخل ورابطه يعمل). الآن تُكمَّل البقية، ويُذكر ما
    # تعذّر بالاسم لتُعاد المحاولة — والمحاولة الثانية تكمل الناقص وحده
    n, bad = 0, []
    for u in rows:
        if bool(u.get("is_active")) != bool(active):
            try:
                cloud_auth.set_user_active(u.get("username"), bool(active))
                n += 1
            except Exception as e:
                if cloud_auth.is_token_error(e):
                    raise            # صلاحية الإدارة انتهت: تُجدَّد ثم يُعاد كلّه
                bad.append(f"{u.get('username')}: {str(e)[:80]}")
    if bad:
        word = "تفعيل" if active else "إيقاف"
        e = PartialFactoryChange(
            f"لم يكتمل {word} المنشأة — تغيّر {n} حساب وتعذّر:\n"
            + "\n".join(bad) + "\n\nتحقّق من الاتصال ثم أعد المحاولة "
            "(تُكمَّل الحسابات الناقصة وحدها).")
        e.changed = n
        raise e
    return n


class PartialFactoryChange(ValueError):
    """تغيّر بعض حسابات المصنع وتعذّر بعضها — `changed` عدد ما تغيّر."""
    changed = 0


def factory_suspended(users, tenant_id):
    """كل حسابات المصنع موقوفة (أوقفه المدير)؟"""
    rows = factory_accounts(users, tenant_id)
    return bool(rows) and all(not u.get("is_active", True) for u in rows)


def _ver_tuple(v):
    parts = []
    for p in str(v).strip().split("."):
        try:
            parts.append(int("".join(c for c in p if c.isdigit()) or 0))
        except Exception:
            parts.append(0)
    while len(parts) < 3:
        parts.append(0)
    return tuple(parts[:3])
