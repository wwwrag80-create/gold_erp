# -*- coding: utf-8 -*-
"""رابط دليل الموديلات للمدير — ثابت ومجاني.

**الفكرة**: جهاز المصنع نفسه يعرض الدليل. البرنامج فيه أصلاً خادمٌ صغير
(`services.photo_server`) يعرض صور الفواتير على شبكة المصنع؛ وهنا يُضاف
إليه مسارٌ واحد `/m/<رمز>` يعرض **الشاشة كاملةً** للمدير على جواله:
كل موديل بصورته، وكم بالخزنة وكم عند المناديب، وكل باركود بوزنه ومع
من هو ومتى — والبضاعة الواردة بتاريخ. البيانات تُقرأ لحظةَ الفتح من قاعدة المصنع:
طقمٌ بِيع الآن يظهر مباعاً في الصفحة الآن.

**من الجهاز نفسه**: الصور تُصغَّر عند الطلب (نحو 50 كيلوبايت) وتُرسل مباشرةً
منه، وذاكرتها مؤقتة في الذاكرة لا على القرص. ولا يُرفع إلا نسخةٌ واحدة صغيرة
مشفّرة من صفحات العرض (5.12.135) تُفتح والجهاز مطفأ — `services.link_cloud`.

**الرابط الثابت المجاني** عبر Tailscale (حساب مجاني، بلا نطاقٍ ولا
رسوم): يعطي جهاز المصنع عنواناً دائماً `https://<الجهاز>.<شبكتك>.ts.net`،
والبرنامج يوجّهه إلى خادمه عند كل تشغيل — فالرابط لا يتغيّر أبداً.
وضعان:

  * **funnel** — رابطٌ يُفتح من أي متصفح (جوال المدير كما هو).
  * **serve**  — رابطٌ خاص لا يُفتح إلا على أجهزةٍ عليها Tailscale بالحساب
    نفسه (جوال المدير بعد تثبيت التطبيق عليه) — أعلى خصوصية.
  * **lan**    — شبكة المصنع وحدها، بلا إنترنت.

**والبرنامج مغلق**: لا يردّ الجهاز بشيء حتى يُفتح البرنامج ثانيةً — ويفتح
الجوال آخر نسخةٍ عليه أو في السحابة.

**الحماية**: رمزٌ عشوائي طويل في الرابط لا يُخمَّن (تغييره يُبطل القديم
فوراً)، ورمز دخول (PIN) اختياري يُحفظ في جوال المدير 30 يوماً، وقفلٌ بعد
محاولاتٍ خاطئة متكررة. والخادم **قراءةٌ فقط** إلا في أمرٍ واحد (4.65):
**طلبات العملاء** — تُسجَّل وتُعدَّل وتُطبع من الرابط كما في البرنامج،
فتُحفظ في قاعدة جهاز المصنع وتظهر في البرنامج وفي الرابط معاً. والكتابة
بنموذجٍ (POST) يحمل رمز تحقّقٍ من الصفحة نفسها (CSRF)، وكل حفظٍ يُسجَّل في
سجل التتبع باسم «رابط المدير». ولا مسار غيره يكتب في القاعدة.
"""
import hashlib
import hmac
import html
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import threading
import time
from collections import OrderedDict
from urllib.parse import parse_qs, quote
from services import numfmt as _nf
from core import safefile

PREFIX = "m"
K_TOKEN = "models_web_token"
K_SECRET = "models_web_secret"
K_PIN = "models_web_pin"
K_ENABLED = "models_web_enabled"
K_MODE = "models_web_mode"
K_TS = "models_web_ts_applied"       # ما وجّهه البرنامج في Tailscale
# 5.3.3: آخر عنوانٍ ثابت نجح (`<الجهاز>.<شبكتك>.ts.net`) — يُعرض الرابط
# الثابت نفسه ولو كان Tailscale غير متصل لحظةَ فتح النافذة، بدل رابط
# الشبكة المحلية الذي يبدو «رابطاً تغيّر»
K_TS_DNS = "models_web_ts_dns"

MODES = (
    ("funnel", "ثابت عبر الإنترنت — يُفتح من أي جوال"),
    ("serve", "ثابت وخاص — على أجهزة المدير التي عليها Tailscale"),
    ("lan", "الشبكة المحلية فقط — بلا إنترنت"),
)
COOKIE = "mw"
# 5.11.12: سنة — لا يُطلب رمز الدخول كل شهر (يبطل وحده إن تغيّر الرمز أو الرابط)
COOKIE_DAYS = 365
# المصغّرة أكبر قليلاً (4.57): الجوال يكبّر الشبكة بالأصابع فتُرى الصورة
# بأضعاف حجمها في الصف، وكاملُها يُفتح بالنقر عليها
THUMB_W, FULL_W = 640, 1600
# 5.11: نسخة الطباعة — 1000 بكسل ≈ 270 نقطة/بوصة في خانة 9 سم (أربع صور
# في الصفحة): حادّةٌ على الورق، وخُمس حجم الأصل. تُجهَّز في الخلفية كذلك
PRINT_W = 1000
CACHE_CAP = 96 * 1024 * 1024         # ذاكرة الصور المصغّرة (في الذاكرة)
IMG_CHECK_S = 20                     # الصفحة المفتوحة تتحقّق من تغيّر الصور
LOCK_AFTER, LOCK_WINDOW = 10, 15 * 60

_lock = threading.Lock()
_fails = []                          # محاولات الرموز الخاطئة (وقتها، أيّ رمز)
_tried = threading.local()           # آخر رمزٍ قورن في هذا الخيط
# 5.12.139: كانت عشر محاولاتٍ كل ربع ساعة بلا نهاية — ورمزٌ من أربع خاناتٍ
# يُخمَّن بها في أيام. الآن يطول القفل كلما تكررت، ويعود من أوله بعد الصحيح
_LOCKS = ((40, 24 * 3600, "إلى الغد"), (30, 6 * 3600, "ست ساعات"),
          (20, 3600, "ساعة"), (LOCK_AFTER, LOCK_WINDOW, "ربع ساعة"))
_thumbs = OrderedDict()              # (المسار, التعديل, العرض) → بايتات
_thumb_bytes = [0]
# 4.66: تصغير الصور ثقيل — ثلاثٌ معاً على الأكثر، والبقية تنتظر دورها بدل
# أن تتزاحم كلها فتبطؤ جميعاً حتى ينقطع بعضها في الطريق إلى الجوال
_gen = threading.BoundedSemaphore(3)
_warming = [False]
# 4.79: مهلةٌ بين صورةٍ وأخرى في التجهيز الخلفي — يتنفّس خيط الواجهة
WARM_PAUSE = 0.02


# ══════════════════════════════════════════════════════════════════
#  الإعدادات
# ══════════════════════════════════════════════════════════════════

def _get(conn, key, default=""):
    from models import fiscal
    return (fiscal.get_setting(conn, key, default) or default)


def _set(conn, key, value, username=None):
    from models import fiscal
    fiscal.set_setting(conn, key, value, username)


def ensure_token(conn):
    """رمز الرابط الثابت — يُولَّد مرةً ويبقى حتى يُغيَّر صراحةً."""
    tok = _get(conn, K_TOKEN).strip()
    if not tok:
        tok = secrets.token_urlsafe(18)
        _set(conn, K_TOKEN, tok)
    if not _get(conn, K_SECRET).strip():
        _set(conn, K_SECRET, secrets.token_hex(24))
    return tok


def settings(conn):
    m = _get(conn, K_MODE, "funnel")
    return {"token": _get(conn, K_TOKEN).strip(),
            "enabled": _get(conn, K_ENABLED, "0") == "1",
            "mode": m if m in dict(MODES) else "funnel",
            "has_pin": bool(_get(conn, K_PIN).strip())}


def regenerate(conn, username=None):
    """رابطٌ جديد — والقديم يبطل فوراً (لمن تسرّب إليه الرابط)."""
    tok = secrets.token_urlsafe(18)
    _set(conn, K_TOKEN, tok, username)
    _set(conn, K_SECRET, secrets.token_hex(24), username)
    _audit(conn, username, "تغيير رابط دليل الموديلات — القديم أُبطل")
    return tok


def set_mode(conn, mode, username=None):
    if mode not in dict(MODES):
        raise ValueError("نوع الرابط غير معروف")
    _set(conn, K_MODE, mode, username)
    return mode


def set_enabled(conn, on, username=None):
    _set(conn, K_ENABLED, "1" if on else "0", username)
    _audit(conn, username, "تشغيل رابط دليل الموديلات" if on
           else "إيقاف رابط دليل الموديلات")


def _hash_pin(pin, salt=None):
    salt = salt or secrets.token_hex(8)
    h = hashlib.pbkdf2_hmac("sha256", str(pin).encode("utf-8"),
                            salt.encode("ascii"), 120000).hex()
    return f"{salt}${h}"


def set_pin(conn, pin, username=None):
    """رمز الدخول: 4 إلى 12 خانة — وفارغٌ يلغيه."""
    pin = str(pin or "").strip()
    if pin and not (4 <= len(pin) <= 12):
        raise ValueError("رمز الدخول من 4 إلى 12 خانة")
    _set(conn, K_PIN, _hash_pin(pin) if pin else "", username)
    _audit(conn, username, "تعيين رمز دخول لرابط الموديلات" if pin
           else "إلغاء رمز دخول رابط الموديلات")


def _pin_ok(stored, pin):
    try:
        salt, _h = stored.split("$", 1)
    except ValueError:
        return False
    ok = hmac.compare_digest(_hash_pin(pin, salt), stored)
    _tried.h = stored
    if ok:
        with _lock:
            _fails[:] = [x for x in _fails if x[1] != stored]
    return ok


def _audit(conn, username, text):
    try:
        from services.audit import log_action
        log_action(conn, username or "system", "update", "app_settings",
                   None, text)
    except Exception:
        pass


# ══════════════════════════════════════════════════════════════════
#  الرابط
# ══════════════════════════════════════════════════════════════════

def lan_url(conn):
    from services import photo_server
    addr = photo_server.current()
    if not addr:
        return ""
    return f"http://{addr[0]}:{addr[1]}/{PREFIX}/{ensure_token(conn)}"


def ts_url(dns, token):
    return f"https://{dns}/{PREFIX}/{token}" if dns and token else ""


def register():
    from services import photo_server
    photo_server.add_route(PREFIX, handle)


# ══════════════════════════════════════════════════════════════════
#  Tailscale — العنوان الثابت المجاني
# ══════════════════════════════════════════════════════════════════

_TS_PATHS = (r"C:\Program Files\Tailscale\tailscale.exe",
             r"C:\Program Files (x86)\Tailscale\tailscale.exe",
             "/Applications/Tailscale.app/Contents/MacOS/Tailscale",
             "/usr/bin/tailscale", "/usr/local/bin/tailscale")


def ts_exe():
    p = shutil.which("tailscale")
    if p:
        return p
    for c in _TS_PATHS:
        if os.path.exists(c):
            return c
    return None


def _run_ts(args, timeout=25):
    """يشغّل أمر tailscale — (رمز الخروج, المخرجات) أو None إن لم يُثبَّت."""
    exe = ts_exe()
    if not exe:
        return None
    kw = {"capture_output": True, "timeout": timeout}
    if sys.platform.startswith("win"):
        kw["creationflags"] = 0x08000000        # بلا نافذة أوامر سوداء
    try:
        r = subprocess.run([exe] + [str(a) for a in args], **kw)
        out = (r.stdout or b"") + b"\n" + (r.stderr or b"")
        return r.returncode, out.decode("utf-8", "replace")
    except subprocess.TimeoutExpired as e:
        # أمر funnel الأول ينتظر الموافقة في المتصفح — مخرجاته الجزئية
        # تحمل رابط التفعيل
        out = (e.stdout or b"") + b"\n" + (e.stderr or b"")
        if isinstance(out, str):
            return -2, out
        return -2, out.decode("utf-8", "replace")
    except Exception as e:                      # noqa: BLE001
        return -1, str(e)


RUNNER = _run_ts            # يُستبدل في الاختبار


_URL_RE = re.compile(r"https://login\.tailscale\.com/\S+")


def ts_status():
    res = RUNNER(["status", "--json"], 15)
    if res is None:
        return {"installed": False, "running": False, "dns": ""}
    _code, out = res
    i = out.find("{")
    try:
        d = json.loads(out[i:out.rfind("}") + 1]) if i >= 0 else {}
    except Exception:
        d = {}
    state = d.get("BackendState") or ""
    dns = ((d.get("Self") or {}).get("DNSName") or "").rstrip(".")
    m = _URL_RE.search(out)
    return {"installed": True, "running": state == "Running",
            "state": state, "dns": dns,
            # 5.12.136: اسمه في ويندوز، وأسماء بقية أجهزة الحساب (المطفأ منها
            # كذلك) — لاعتماد رابط كمبيوترٍ قديم (`link_adopt`)
            "host": (d.get("Self") or {}).get("HostName") or "",
            "peers": [str((x or {}).get("DNSName") or "").rstrip(".").lower()
                      for x in (d.get("Peer") or {}).values()],
            "login_url": d.get("AuthURL") or (m.group(0) if m else "")}


def ts_apply(mode, port, reset=True):
    """يوجّه عنوان الجهاز الثابت إلى خادم البرنامج (أو يلغي التوجيه).

    `tailscale serve reset` قبل كل توجيه: فلا يبقى «funnel» عاماً حين
    يختار المستخدم «الخاص» أو «شبكة المصنع». (`reset=False` لحارس الرابط:
    النوع نفسه، فيُستبدل التوجيه في مكانه بلا لحظة انقطاع.)
    """
    if reset or mode not in ("funnel", "serve"):
        RUNNER(["serve", "reset"], 15)
    if mode not in ("funnel", "serve"):
        return {"ok": True, "message": "", "enable_url": ""}
    res = RUNNER([mode, "--bg", str(int(port))], 30)
    if res is None:
        return {"ok": False, "message": "Tailscale غير مثبّت",
                "enable_url": ""}
    code, out = res
    m = _URL_RE.search(out)
    if code == 0:
        return {"ok": True, "message": "", "enable_url": ""}
    msg = out.strip().splitlines()[-1] if out.strip() else ""
    if "flag provided but not defined" in out:
        msg = "نسخة Tailscale قديمة — حدّثها من tailscale.com"
    return {"ok": False, "message": msg[:300],
            "enable_url": m.group(0) if m else ""}


def activate(username=None):
    """يشغّل الرابط بنوعه المحفوظ ويعيد حاله ورابطه.

    يُستدعى من نافذة الرابط ومن الإقلاع (`autostart`) — في خيطٍ خلفي
    لأن أوامر Tailscale قد تستغرق ثواني.
    """
    from database.database import db
    from services import photo_server
    with db(readonly=True) as conn:
        st = settings(conn)
    if not st["token"] or not st["enabled"]:
        with db() as conn:           # كتابةٌ عند الحاجة وحدها لا كل إقلاع
            ensure_token(conn)
            if not st["enabled"]:
                set_enabled(conn, True, username)
            st = settings(conn)
    tok = st["token"]
    addr = photo_server.ensure_running(wait=8)
    if not addr:
        return {"ok": False, "url": "", "lan": "", "mode": st["mode"],
                "reason": "server",
                "message": "تعذّر تشغيل الخادم على هذا الجهاز (منفذ مشغول"
                           " أو جدار حماية)"}
    register()
    warm_async()                     # المصغّرات جاهزةٌ قبل أول فتح
    lan = f"http://{addr[0]}:{addr[1]}/{PREFIX}/{tok}"
    out = {"ok": True, "url": lan, "lan": lan, "mode": st["mode"],
           "reason": "", "message": "", "enable_url": "", "login_url": ""}
    if st["mode"] == "lan":
        if _ts_was_applied():
            ts_apply("lan", addr[1])
            _remember_ts("")
        return out
    ts = ts_status()
    if not ts["installed"]:
        out.update(ok=False, reason="no_ts",
                   message="Tailscale غير مثبّت على هذا الجهاز — الرابط"
                           " يعمل الآن على الشبكة المحلية وحدها")
        return out
    if not ts["running"] or not ts["dns"]:
        out.update(ok=False, reason="ts_off", login_url=ts["login_url"],
                   message="Tailscale مثبّت لكنه غير متصل — سجّل الدخول"
                           " فيه ثم أعد التفعيل")
        return out
    r = ts_apply(st["mode"], addr[1])
    if not r["ok"]:
        out.update(ok=False, reason="ts_apply", message=r["message"],
                   enable_url=r["enable_url"])
        return out
    _remember_ts(st["mode"], ts["dns"])
    out["url"] = ts_url(ts["dns"], tok)
    return out


def fixed_url(conn=None):
    """الرابط الثابت المعروف (آخر ما نجح) — أو "" إن لم ينجح قط."""
    from database.database import db
    try:
        if conn is None:
            with db(readonly=True) as c:
                dns, tok = _get(c, K_TS_DNS).strip(), _get(c, K_TOKEN)
        else:
            dns, tok = _get(conn, K_TS_DNS).strip(), _get(conn, K_TOKEN)
    except Exception:
        return ""
    return ts_url(dns, tok)


def peek():
    """حال الرابط الآن بلا أي تغيير — لنافذة الرابط عند فتحها."""
    from database.database import db
    from services import photo_server
    with db(readonly=True) as conn:
        st = settings(conn)
    addr = photo_server.current()
    lan = (f"http://{addr[0]}:{addr[1]}/{PREFIX}/{st['token']}"
           if addr and st["token"] else "")
    url, ts, down = (lan if st["enabled"] else ""), None, False
    if st["enabled"] and addr and st["mode"] in ("funnel", "serve"):
        ts = ts_status()
        if ts["running"] and ts["dns"] and _ts_was_applied():
            url = ts_url(ts["dns"], st["token"])
            if not fixed_url():
                _remember_ts(st["mode"], ts["dns"])
        else:
            # Tailscale غير متصل الآن: الرابط الثابت نفسه لم يتغيّر — يُعرض
            # هو مع التنبيه، لا رابط الشبكة المحلية
            fx = fixed_url()
            if fx:
                url, down = fx, True
    return {"settings": st, "lan": lan, "url": url, "ts": ts,
            "running": bool(addr), "ts_down": down}


def deactivate(username=None):
    """يوقف الرابط: الصفحة لا تُعرض، والعنوان العام يُلغى توجيهه."""
    from database.database import db
    with db() as conn:
        set_enabled(conn, False, username)
    if _ts_was_applied():
        ts_apply("lan", 0)
        _remember_ts("")
    return True


def _ts_was_applied():
    from database.database import db
    try:
        with db(readonly=True) as conn:
            return bool(_get(conn, K_TS).strip())
    except Exception:
        return False


def _remember_ts(mode, dns=None):
    from database.database import db
    try:
        with db() as conn:
            _set(conn, K_TS, mode or "")
            if dns:
                _set(conn, K_TS_DNS, str(dns).strip())
    except Exception:
        pass


# ══════════════════════════════════════════════════════════════════
#  فحص الرابط طبقةً طبقة (4.58)
# ══════════════════════════════════════════════════════════════════
# «الرابط لا يعمل على الجوال» جملةٌ واحدة لأعطالٍ مختلفة تماماً: البرنامج
# مغلق · الصفحة فيها خطأ · جدار الحماية · Tailscale غير متصل · العنوان
# الثابت غير موجَّه إلى البرنامج · الجوال يفتح رابط الشبكة المحلية من
# خارجها. والفحص يجرّب كل طبقة بالترتيب من جهاز المصنع نفسه ويقول أين
# انقطع الطريق وما إصلاحه — بدل التخمين.

FW_RULE = "Jadeite Models Link"


def _http_get(url, timeout, local=False):
    """(رمز HTTP أو None, نصّ قصير) — بلا وكيل للعناوين المحلية."""
    import urllib.error
    import urllib.request
    handlers = [urllib.request.ProxyHandler({})] if local else []
    op = urllib.request.build_opener(*handlers)
    req = urllib.request.Request(url, headers={"User-Agent":
                                               "Jadeite-LinkCheck"})
    try:
        with op.open(req, timeout=timeout) as r:
            return r.status, r.read(1500).decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        try:
            body = e.read(1500).decode("utf-8", "replace")
        except Exception:
            body = ""
        return e.code, body
    except Exception as e:                          # noqa: BLE001
        return None, f"{type(e).__name__}: {e}"


def ts_targets():
    """المنافذ المحلية التي وجّه إليها Tailscale عنوانَ الجهاز الثابت."""
    out = set()
    funnel = False
    for cmd in (["funnel", "status", "--json"], ["serve", "status",
                                                  "--json"]):
        res = RUNNER(cmd, 15)
        if not res:
            continue
        _c, txt = res
        for m in re.finditer(r"127\.0\.0\.1:(\d+)|localhost:(\d+)", txt):
            out.add(int(m.group(1) or m.group(2)))
        if '"AllowFunnel"' in txt and "true" in txt.split(
                '"AllowFunnel"', 1)[1][:200]:
            funnel = True
    return out, funnel


def firewall_ok(port):
    """هل يصل الجوال عبر جدار حماية ويندوز على شبكة الجهاز **الآن**؟
    (None خارج ويندوز)

    5.12.98: كان يسأل «هل القاعدة موجودة؟» فيقول نعم والجوال ممنوع — قاعدة
    منعٍ أقدم تغلبها، أو شبكةٌ بلا إنترنت يعدّها ويندوز «عامة»."""
    from services import firewall
    st = firewall.now(port)
    return None if st is None else st == "ok"


def firewall_allow(first_port=None):
    """يضيف استثناءً في جدار حماية ويندوز (يطلب موافقة المسؤول).

    يفتح نافذة «هل تسمح لهذا البرنامج بإجراء تغييرات؟» — بلا موافقتها
    لا يتغيّر شيء. المنافذ وحدها التي يستعملها الخادم (8733–8742).
    """
    if not sys.platform.startswith("win"):
        return False
    from services import photo_server
    a = int(first_port or photo_server.DEFAULT_PORT)
    fw = "netsh advfirewall firewall"
    # 5.12.97: من ضغط «إلغاء» في سؤال ويندوز الأول صارت لبرنامجه قاعدةُ منعٍ
    # تغلب كل سماح — تُمحى قواعد هذا البرنامج وحده ثم يُضاف السماح لكل
    # الشبكات (ومنها نقطة اتصالٍ بلا إنترنت: يعدّها ويندوز «عامة»)
    args = (f'/c "{fw} delete rule name=all dir=in program="{sys.executable}"'
            f' & {fw} delete rule name="{FW_RULE}"'
            f' & {fw} add rule name="{FW_RULE}" dir=in action=allow'
            f' protocol=TCP localport={a}-{a + 9} profile=any"')
    try:
        import ctypes
        rc = ctypes.windll.shell32.ShellExecuteW(None, "runas", "cmd.exe",
                                                 args, None, 0)
        return int(rc) > 32
    except Exception:
        return False


def diagnose():
    """يجرّب الرابط طبقةً طبقة — قائمة {key, ok, title, detail, fix}.

    `ok`: True نجح · False انقطع هنا · None معلومة/تنبيه.
    `fix`: activate · firewall · ts_install · ts_login · ts_enable · report
    """
    import config
    from database.database import db
    from services import photo_server
    out = []

    def add(key, ok, title, detail="", fix="", url=""):
        out.append({"key": key, "ok": ok, "title": title,
                    "detail": str(detail or ""), "fix": fix, "url": url})

    add("version", None, f"الإصدار الذي يعرض الرابط: "
                         f"{getattr(config, 'APP_VERSION', '?')}")
    # 5.12.2: حارس الرابط (يفحص لحظةً بلحظة ويُصلح وحده) — حاله وآخر أحداثه
    try:
        from services import link_keeper as _lk
        gs = _lk.route_state()
        if gs:
            add("guard", None, "حارس الرابط: " + str(gs.get("title") or ""),
                gs.get("detail") or "")
        evs = _lk.guard_log()[:12]
        if evs:
            add("guard_log", None, "آخر أحداث الحارس", "\n".join(
                time.strftime("%Y-%m-%d %H:%M ", time.localtime(e["at"]))
                + e["text"] for e in evs))
    except Exception:                               # noqa: BLE001
        pass
    with db(readonly=True) as conn:
        st = settings(conn)
    if not (st["enabled"] and st["token"]):
        add("enabled", False, "الرابط موقوف في البرنامج",
            "لا يُفتح من أي مكان حتى يُفعَّل.", "activate")
        return out
    add("enabled", True, "الرابط مفعّل في البرنامج")
    addr = photo_server.current()
    if not addr:
        add("server", False, "الخادم لا يعمل على هذا الجهاز",
            "اضغط «تفعيل الرابط» لتشغيله.", "activate")
        return out
    port = addr[1]
    add("server", True, f"الخادم يعمل على المنفذ {port}")
    tok = st["token"]
    try:
        with db(readonly=True) as conn:
            body = page_html(conn, {}, f"/{PREFIX}/{tok}")
        add("page", True, f"الصفحة تُبنى بلا أخطاء ({len(body) // 1024}"
                          " ك.ب)")
    except Exception as e:                          # noqa: BLE001
        import traceback
        add("page", False, "الصفحة فيها خطأ في البرنامج",
            f"{type(e).__name__}: {e}\n"
            + traceback.format_exc(limit=4), "report")
    le = photo_server.last_error()
    if le:
        add("last_error", None, f"آخر خطأ أثناء فتح الصفحة ({le['at']})",
            le["error"], "report")
    code, txt = _http_get(f"http://127.0.0.1:{port}/{PREFIX}/{tok}", 10,
                          local=True)
    add("local", code == 200, "الصفحة تُفتح على هذا الجهاز"
        if code == 200 else "الصفحة لا تُفتح حتى على هذا الجهاز",
        "" if code == 200 else f"HTTP {code or '—'} {txt[:200]}", "report")
    lan = f"http://{addr[0]}:{port}/{PREFIX}/{tok}"
    # 5.12.138: ما يخصّ الشبكة المحلية تنبيهٌ لا عطل حين يكون الرابط عبر الإنترنت
    near = False if st["mode"] == "lan" else None
    if str(addr[0]).startswith("127."):
        add("lan", near, "الجهاز غير متصل بشبكة محلية",
            "رابط الشبكة المحلية لا يعمل — يلزم الرابط الثابت عبر الإنترنت.")
    else:
        fw = firewall_ok(port)
        add("lan", None, "رابط الشبكة المحلية (يعمل فقط والجوال على شبكة"
                         " Wi-Fi نفسها)", lan, url=lan)
        if fw is False:
            add("firewall", near, "جدار حماية ويندوز قد يمنع الجوال على"
                                   " الشبكة المحلية",
                "يحتاجه رابط الشبكة المحلية وحده (الرابط الثابت عبر الإنترنت"
                " لا يتأثر به). «السماح عبر الجدار» يطلب موافقة المسؤول.",
                "firewall")
        elif fw:
            add("firewall", True, "جدار حماية ويندوز يسمح بالرابط")
    if st["mode"] == "lan":
        add("mode", None, "نوع الرابط: «الشبكة المحلية» — لا يُفتح من خارجها",
            "لرابطٍ يُفتح من أي مكان اختر «ثابت عبر الإنترنت» ثم «تفعيل"
            " الرابط».")
        return out
    ts = ts_status()
    if not ts["installed"]:
        add("ts", False, "برنامج Tailscale غير مثبّت على هذا الجهاز",
            "بدونه لا يوجد رابط ثابت عبر الإنترنت، ويعمل الرابط على الشبكة"
            " المحلية وحدها. نزّله مجاناً ثم سجّل الدخول وفعّل الرابط.",
            "ts_install", "https://tailscale.com/download/windows")
        return out
    if not (ts["running"] and ts["dns"]):
        add("ts", False, "Tailscale مثبّت لكنه غير متصل",
            f"الحالة: {ts.get('state') or '—'} — افتحه وسجّل الدخول ثم"
            " «تفعيل الرابط».", "ts_login", ts.get("login_url") or "")
        return out
    add("ts", True, f"Tailscale متصل — اسم الجهاز {ts['dns']}")
    targets, funnel_on = ts_targets()
    if port not in targets:
        add("route", False, "العنوان الثابت غير موجَّه إلى البرنامج",
            ("موجّه إلى المنفذ " + ", ".join(map(str, sorted(targets)))
             if targets else "لا توجيه مسجّل في Tailscale")
            + " — «تفعيل الرابط» يعيد توجيهه.", "activate")
    else:
        add("route", True, f"العنوان الثابت موجَّه إلى المنفذ {port}")
    if st["mode"] == "funnel" and not funnel_on:
        add("funnel", False, "ميزة Funnel (الفتح من الإنترنت) غير مفعّلة"
                             " في حساب Tailscale",
            "«تفعيل الرابط» يُظهر رابط الموافقة عليها — افتحه ووافق.",
            "activate")
    url = ts_url(ts["dns"], tok)
    if st["mode"] == "funnel":
        # 5.12.137: من الإنترنت كما يفتحه الجوال — لا من داخل هذا الجهاز
        from services import link_public
        p = link_public.probe(ts["dns"].lower(),
                              f"/{PREFIX}/{tok}/manifest.webmanifest")
        if p["ok"] is not None:
            add("public", p["ok"], p["title"], url if p["ok"] else
                p["detail"], "" if p["ok"] else "activate", url)
            return out
    code, txt = _http_get(url, 25)
    if code == 200 and st["mode"] == "funnel":
        add("public", None, "الرابط سليمٌ على هذا الجهاز، ولم يتيسّر فحصه من"
                            " الإنترنت", "جرّبه من جوالٍ على بيانات الجوال (بلا"
            " Wi-Fi).", url=url)
    elif code == 200:
        add("public", True, "الرابط الثابت يُفتح عبر الإنترنت", url,
            url=url)
    else:
        why = txt[:220] if code is None else f"HTTP {code}"
        if code is None and ("getaddrinfo" in txt or "Name or service"
                             in txt or "11001" in txt):
            why += " — اسم الرابط لم ينتشر بعد (قد يستغرق دقائق بعد أول" \
                   " تفعيل)"
        add("public", False, "الرابط الثابت لا يُفتح عبر الإنترنت", why,
            "activate", url)
    return out


AUTOSTART_TRIES = 20          # 5.3.3: إعادة المحاولة كل دقيقة حتى 20 دقيقة
AUTOSTART_WAIT = 60.0


def autostart(tries=None, wait=None):
    """عند تشغيل البرنامج: إن كان الرابط مفعّلاً يعود كما كان.

    5.3.3: Tailscale قد يتصل **بعد** البرنامج (إقلاع ويندوز، أو إعادة
    التشغيل بعد تحديث). كانت المحاولة الواحدة تفشل فيبقى الرابط الثابت
    متوقفاً حتى يُضغط «تفعيل الرابط» باليد — ويظهر للمستخدم كأن الرابط
    تغيّر. الآن تُعاد المحاولة كل دقيقة حتى يتصل، في الخيط الخلفي نفسه."""
    import time
    tries = AUTOSTART_TRIES if tries is None else tries
    wait = AUTOSTART_WAIT if wait is None else wait
    res = None
    for n in range(max(int(tries), 1)):
        try:
            from database.database import db
            with db(readonly=True) as conn:
                on = _get(conn, K_ENABLED, "0") == "1"
            if not on:
                return res
            res = activate("system")
        except Exception:
            res = None
        if res and (res.get("ok") or res.get("reason") in ("no_ts",
                                                           "server")):
            return res
        if n + 1 < tries:
            time.sleep(wait)
    return res


# ══════════════════════════════════════════════════════════════════
#  الدخول
# ══════════════════════════════════════════════════════════════════

def _cookie_value(token, secret, pin_hash):
    return hmac.new(secret.encode("utf-8"),
                    f"{token}|{pin_hash}".encode("utf-8"),
                    hashlib.sha256).hexdigest()[:40]


def _cookies(headers):
    out = {}
    raw = (headers.get("Cookie") if headers is not None else "") or ""
    for part in raw.split(";"):
        if "=" in part:
            k, v = part.split("=", 1)
            out[k.strip()] = v.strip()
    return out


def _locked():
    """كم يُنتظر بعد محاولاتٍ خاطئة («ربع ساعة» · «ساعة» …) — أو «»."""
    now = time.time()
    with _lock:
        _fails[:] = [x for x in _fails if now - x[0] < 7 * 86400]
        for n, wait, text in _LOCKS:
            if len(_fails) >= n:
                return text if now - _fails[-1][0] < wait else ""
    return ""


def _lock_text():
    w = _locked() or "ربع ساعة"
    return f"محاولات كثيرة — انتظر {w} ثم حاول ثانيةً"


def _fail():
    with _lock:
        _fails.append((time.time(), getattr(_tried, "h", "")))


# ══════════════════════════════════════════════════════════════════
#  الطلبات
# ══════════════════════════════════════════════════════════════════

_SEC = {
    "Referrer-Policy": "no-referrer",
    "X-Robots-Tag": "noindex, nofollow",
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Content-Security-Policy": (
        "default-src 'none'; img-src 'self' data:; style-src 'unsafe-inline';"
        " script-src 'unsafe-inline'; connect-src 'self';"
        " manifest-src 'self'; worker-src 'self';"
        " form-action 'self'; base-uri 'none'"),
    # 5.11.5: علامة «هذا الرد من جهاز المصنع نفسه» — صفحة خطأٍ من الوسيط
    # (والجهاز مطفأ) بلا هذه العلامة، فيعرض الجوال نسخته المحفوظة
    "X-MW": "1",
}


def _resp(code, body, ctype="text/html; charset=utf-8", headers=None):
    h = dict(_SEC)
    h.update(headers or {})
    return {"code": code, "body": body, "ctype": ctype, "headers": h}


_WAIT = ("<!DOCTYPE html><html dir='rtl' lang='ar'><meta charset='utf-8'>"
         "<meta name='viewport' content='width=device-width,initial-scale=1'>"
         "<body style='font-family:system-ui,Tahoma;padding:30px;"
         "text-align:center;color:#555'><h3>البرنامج يُفتح على الجهاز الرئيسي"
         "…</h3></body></html>")

def _blocked_page(state):
    why = ("انتهى الاشتراك" if state == "expired"
           else "الحساب موقوفٌ من الإدارة")
    return ("<!DOCTYPE html><html dir='rtl' lang='ar'><meta charset='utf-8'>"
            "<meta name='viewport' content='width=device-width,"
            "initial-scale=1'><body style='font-family:system-ui,Tahoma;"
            "padding:30px;text-align:center;color:#555'>"
            f"<h3>{why}</h3><p>الرابط متوقّفٌ حتى يُعاد التفعيل — تواصل مع"
            " الإدارة. لم يُمسح شيءٌ من بياناتك.</p></body></html>")


_GONE = ("<!DOCTYPE html><html dir='rtl' lang='ar'><meta charset='utf-8'>"
         "<meta name='viewport' content='width=device-width,initial-scale=1'>"
         "<body style='font-family:system-ui,Tahoma;padding:30px;"
         "text-align:center;color:#555'><h3>الرابط غير صالح أو موقوف</h3>"
         "<p>قد يكون البرنامج مغلقاً على الجهاز الرئيسي، أو غُيِّر الرابط.</p>"
         "</body></html>")


# ══════════════════════════════════════════════════════════════════
#  التثبيت واختصار سطح المكتب (4.82)
# ------------------------------------------------------------------
#  الرابط يعمل في المتصفح ولا يعمل من اختصاره: كان رمز الدخول في ملف
#  تعريفٍ بـ`SameSite=Strict`، وكثيرٌ من المتصفحات لا ترسله حين تُفتح
#  الصفحة من خارجها (اختصارٌ على سطح المكتب · تطبيقٌ مثبّت) فتُسأل عن
#  الرمز أو تُرفض. صار `Lax` — يُرسل عند فتح الرابط ولا يُرسل مع طلبٍ
#  من موقعٍ آخر (والطلبات المعدِّلة تحمل رمز CSRF أصلاً). ومعه ملف
#  تثبيتٍ (manifest) وأيقونة، وملفّ اختصارٍ لسطح المكتب يُنزَّل من الصفحة.
# ══════════════════════════════════════════════════════════════════

def _manifest(base):
    co = _company().strip() or "دليل الموديلات"
    return json.dumps({
        "name": f"{co} — دليل الموديلات",
        "short_name": co[:24],
        "id": base,
        "start_url": base,
        # النطاق بلا شرطة: الصفحة نفسها `/m/<رمز>` داخله (بشرطةٍ كانت
        # خارجه فيُهمل المتصفح النطاق)
        "scope": base,
        "display": "standalone",
        "dir": "rtl", "lang": "ar",
        "background_color": "#f7f4ee", "theme_color": "#2b2723",
        "icons": [{"src": f"{base}/icon-512.png", "sizes": "512x512",
                   "type": "image/png", "purpose": "any"},
                  {"src": f"{base}/icon-192.png", "sizes": "192x192",
                   "type": "image/png", "purpose": "any"}],
    }, ensure_ascii=False)


_ICONS = {}


def _logo_file():
    """شعار المصنع (هويته إن ضُبطت) — وإلا شعار البرنامج من أصوله."""
    from pathlib import Path
    cands = []
    try:
        import config
        if getattr(config, "LOGO_PATH", None):
            cands.append(Path(config.LOGO_PATH))
    except Exception:
        pass
    try:
        from services import app_icon
        for root in app_icon._roots():
            for n in ("logo.png", "logo_gold.png", "logo.ico"):
                cands.append(Path(root) / "assets" / n)
    except Exception:
        pass
    for p in cands:
        try:
            if p.is_file():
                return p
        except OSError:
            continue
    return None


def _icon_bytes(size=512):
    """بايتات الأيقونة PNG بالمقاس المطلوب — أو None."""
    r = _icon(size)
    return r["body"] if r["code"] == 200 else None


def _icon(size=512):
    """أيقونة التطبيق المثبّت بمقاسها الحقيقي — المتصفح يرفض التثبيت إن
    لم تطابق المقاس المعلن في ملف التثبيت."""
    try:
        if size not in _ICONS:
            import io
            from PIL import Image
            im = Image.open(_logo_file()).convert("RGBA")
            bg = Image.new("RGBA", im.size, (255, 255, 255, 255))
            bg.alpha_composite(im)
            out = io.BytesIO()
            bg.convert("RGB").resize((size, size), Image.LANCZOS).save(
                out, "PNG")
            _ICONS[size] = out.getvalue()
        return _resp(200, _ICONS[size], "image/png",
                     {"Cache-Control": "private, max-age=86400"})
    except Exception:
        try:
            return _resp(200, _logo_file().read_bytes(), "image/png")
        except Exception:
            return _resp(404, b"", "text/plain")


# عاملٌ خفيف يجعل الرابط قابلاً للتثبيت في المتصفحات التي تشترطه — لا
# يخزّن شيئاً: كل طلبٍ يمضي إلى جهاز المصنع كما هو (أرقامٌ حيّة دائماً)
# 5.11.5: عامل الخدمة — النسخة على جوال المدير بلا سحابة.
# الصفحة تُطلب من جهاز المصنع أولاً وتُحفظ على الجوال؛ فإن لم يردّ الجهاز
# (مطفأ · البرنامج مغلق · لا إنترنت) عُرضت آخر نسخةٍ محفوظة — و5.11.6: بلا
# شريطٍ ولا شرح، «● مباشر» يصير «● آخر تحديث» بوقتها. والتسجيل والتعديل
# يحتاجان الجهاز فيُرفضان برسالةٍ قصيرة.
_SW_JS = r"""var P='mw-pages-v1',I='mw-img-v1';
// 5.11.10: عند التثبيت تُحفظ الرئيسية فوراً — فلا يبقى الجوال بلا صفحة
self.addEventListener('install',function(e){self.skipWaiting();
 var home=self.registration.scope.replace(/\/$/,'');
 e.waitUntil(timed(fetch(home,{credentials:'same-origin'}).then(function(res){
  if(res.ok&&ours(res)&&html(res)&&res.headers.get('X-MW-Offline')!=='no')return keep(home,res);}),15000)
  .catch(function(){}));});
// 5.11.22: عاملٌ جديد (تحديث البرنامج على الجهاز) — يُبلَّغ كل صفحةٍ مفتوحة
// فتتجدّد وحدها، ولا يبقى الجوال على شكل الإصدار السابق
self.addEventListener('activate',function(e){e.waitUntil(self.clients.claim().then(function(){
 return self.clients.matchAll({includeUncontrolled:true});}).then(function(cs){
 cs.forEach(function(c){c.postMessage({mw:'sw-new',v:(typeof SWV==='string'?SWV:'')});});
 // 5.12.122: صفحةٌ من نسخةٍ قديمةٍ على الجوال لا تعرف التجدّد وحدها (الدليل ·
 // سجلّ الضريبية · ورقة المستند): تُعاد مرةً واحدة عند تحديث البرنامج
 return caches.open(P).then(function(x){return Promise.all(cs.map(function(c){
  if(!/[?&]tab=(guide|received|reg)|\/doc\/|\/m\/[^\/?]+\/?$/.test(c.url)||!c.navigate)return null;
  return x.match(c.url.split('#')[0]).then(function(h){// بلا انتظاره: فتحُها ينتظر هذا التفعيل نفسه
   if(h&&!h.headers.get('X-MW-H'))c.navigate(c.url).catch(function(){});}).catch(function(){});}));});
 }).catch(function(){}).then(function(){
 return waiting().then(function(w){return w?flush():null;}).catch(function(){});}));});
// ردٌّ من الجهاز: بعلامته، أو تحويلٌ (بعد رمز الدخول) لا تُقرأ رؤوسه
function ours(r){return !!(r&&(r.type==='opaqueredirect'||(r.headers&&r.headers.get('X-MW')==='1')));}
function html(r){return (r.headers.get('Content-Type')||'').indexOf('text/html')===0;}
// 5.12.4: كل مسحٍ (الخروج · رابطٌ أُوقف) يرفع رقم الجولة — فحفظٌ في الخلفية بدأ
// قبله يتوقف ولا يُعيد إلى الجوال شيئاً بعد الخروج
var WG=0;
function wipe(){WG++;return Promise.all([caches.delete(P),caches.delete(I),caches.delete(CN)]);}
function z(n){return (n<10?'0':'')+n;}
function fmt(t){if(!t)return '';var d=new Date(+t);return d.getFullYear()+'-'+z(d.getMonth()+1)+'-'+z(d.getDate())+' '+z(d.getHours())+':'+z(d.getMinutes());}
function esc(s){return String(s).replace(/[&<>"]/g,function(c){return {'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c];});}
function timed(p,ms){return new Promise(function(ok,no){var t=setTimeout(function(){no(new Error('timeout'));},ms);
 p.then(function(x){clearTimeout(t);ok(x);},function(e){clearTimeout(t);no(e);});});}
function bare(hs){var h=new Headers(hs);h.delete('Content-Encoding');h.delete('Content-Length');return h;}
// 5.11.12: تُحفظ مع الصفحة بصمتها (X-MW-F) وبصمة البيانات (X-MW-V) — فيعرف
// الجوال والعامل في الخلفية ما هو محدَّثٌ فلا يُنزَّل ثانيةً. وإن امتلأت مساحة
// الجوال (5.11.15): تُخلى المستندات المحفوظة (أقلّها حاجةً) وتُحفظ الصفحة —
// والصور لا تُمسّ أبداً (كان مسحها كلها يُخفي صور الدليل)
function put(n,url,mk){return caches.open(n).then(function(c){return c.put(url,mk());});}
function trim(){return caches.open(P).then(function(c){return c.keys().then(function(ks){
 return Promise.all(ks.filter(function(k){return /\/doc\//.test(new URL(k.url).pathname);})
  .map(function(k){return c['delete'](k);}));});});}
// 5.12.122: الجهاز يقول «نسختك كما هي»: يُجدَّد وقتها وبصمتها ولا يُنزَّل نصّها
var MS=/(● مباشر|مباشرةً من الجهاز الرئيسي) · \d{4}-\d\d-\d\d \d\d:\d\d/g;
function resay(t,hs){var T=hs.get('X-MW-T'),v=hs.get('X-MW-V');if(T)t=t.replace(MS,'$1 · '+T);
 return v?t.replace(/data-ver="[^"]*"/,'data-ver="'+v+'"'):t;}
function same(url,hit,hs,f,sn){return hit.text().then(function(t){t=resay(t,hs);var h=bare(hit.headers);
 ['X-MW-V','X-MW-H','X-MW-T','X-MW-Lock','X-MW-Until'].forEach(function(k){var x=hs.get(k);if(x)h.set(k,x);else if(k==='X-MW-Lock'||k==='X-MW-Until')h['delete'](k);});
 return keep(url,new Response(t,{status:200,headers:h}),f,null,sn).then(function(){h.set('X-MW-From','cache');
  return new Response(t,{status:200,headers:h});});});}
// يُسأل الجهاز ومعه بصمة ما عند الجوال
function ask(r,hit){var H=hit&&hit.headers.get('X-MW-H');if(!H)return fetch(r);
 var hs=new Headers(r.headers);hs.set('X-MW-H',H);
 return fetch(new Request(r.url,{headers:hs,credentials:'same-origin',redirect:'manual',cache:'no-store'}));}
// (`sn`: متى زارها المدير — تبقى معها وإن جُدّدت في الخلفية)
function keep(url,res,f,v,sn){return res.blob().then(function(b){var h=bare(res.headers);
 h.set('X-MW-Saved',String(Date.now()));if(f!=null)h.set('X-MW-F',f);if(v!=null)h.set('X-MW-V',v);if(sn)h.set('X-MW-Seen',String(sn));
 var mk=function(){return new Response(b,{status:200,headers:h});};
 return put(P,url,mk).catch(function(){return trim().then(function(){return put(P,url,mk);});});})
 .catch(function(){});}
function stale(c){return c.text().then(function(t){
 // بلا شريطٍ ولا شرح: «● مباشر» يصير «● آخر تحديث» بوقت النسخة نفسها
 t=t.replace(/<body([^>]*)>/,function(m){return m+'<i id="mwoff" hidden></i>';})
  .replace(/● مباشر/g,'● آخر تحديث').replace(/مباشرةً من الجهاز الرئيسي/g,'آخر تحديث');
 var h=bare(c.headers);h.set('X-MW-From','phone');
 return new Response(t,{status:200,headers:h});});}
var IDP=['acc','code','c','who','q','l','k','b','tab','edit','party','cat'];
function near(u,own){var ID=/\/doc\/(panel_photos|customer_analytics)\//.test(u.pathname)?IDP.concat('p','s'):IDP;   // ولا ورقة قسمٍ مكان الآخر
 return caches.open(P).then(function(c){
 // صفحةٌ لم تُحفظ بعينها (فترةٌ أخرى مثلاً): أقربُ محفوظٍ من الصفحة نفسها —
 // أكثرُها اشتراكاً في خياراتها (الحساب نفسه)، وإلا الرئيسية
 return c.match(u.href).then(function(x){if(x)return x;
  return c.keys().then(function(ks){var best=null,bs=-1,want=u.searchParams;
   ks.forEach(function(k){var v=new URL(k.url);if(v.pathname!==u.pathname)return;var sc=0;
    // 5.12.122: كشفُ حسابٍ آخر أو لوحةٌ أخرى ليس «أقرب» — لا يُعرض مكان المطلوب
    if(ID.some(function(q){var a=v.searchParams.get(q),b=want.get(q);return a!==b&&(a!==null||((q==='s'||q==='p')&&ID!==IDP));}))return;
    v.searchParams.forEach(function(val,key){if(want.get(key)===val)sc+=2;else sc-=1;});
    if(sc>bs||(sc===bs&&best&&k.url.length<best.length)){bs=sc;best=k.url;}});
   return best?c.match(best):null;});})
  .then(function(x){return x||own?x:c.match(self.registration.scope.replace(/\/$/,''));})
  .then(function(x){return x||own?x:c.match(self.registration.scope);});});}
// البحث والجهاز مطفأ: من فهرس الأسماء المحفوظ — بقواعد بحث الجهاز نفسها
function nz(t){return String(t||'').trim().toLowerCase().replace(/[أإآ]/g,'ا').replace(/ة/g,'ه')
 .replace(/ى/g,'ي').replace(/ـ/g,'').split(/\s+/).filter(Boolean).join(' ');}
// (ومن النسخة السحابية إن كانت أحدث — فيُعثر على حسابٍ أُنشئ بعد آخر فتحٍ للرابط)
function idx(){var u=new URL(cu('index'),self.location.origin);return caches.open(P).then(function(c){return c.match(u.href);})
 .then(function(x){return (down?cloudPage(u,x):Promise.resolve(null)).then(function(y){x=y||x;return x?x.json():null;});});}
function look(w,u,ix){var n=nz((u.searchParams.get('q')||'').slice(0,60)),st=[],hs=[];if(!n)return [];
 if(w==='models')return (ix.models||[]).filter(function(m){return nz(m).indexOf(n)>=0;}).slice(0,14)
  .map(function(m){return {label:m};});
 if(w==='acc'){var pp=u.searchParams.get('p')==='1';
  (ix.acc||[]).forEach(function(r){if(pp&&!r.p)return;var nm=nz(r.name),cd=String(r.code),s0=String(r.name),
   i=s0.indexOf(':'),core=nz(i>=0?s0.slice(i+1):s0);
   if(cd.indexOf(n)===0||nm.indexOf(n)===0||core.indexOf(n)===0)st.push(r);
   else if(nm.indexOf(n)>=0||cd.indexOf(n)>=0)hs.push(r);});
  return st.concat(hs).slice(0,30).map(function(r){return {id:r.id,code:r.code,name:r.name,label:r.label,sub:r.sub,group:r.group};});}
 var sb=u.searchParams.get('s')==='buy';                 // جهات قسم المشتريات في التحليل (5.12.142)
 (ix.party||[]).forEach(function(r){if(w==='cust'&&(sb?!r.b:r.type!=='customer'))return;var nm=nz(r.label);
  if(nm.indexOf(n)===0||String(r.code).indexOf(n)===0)st.push(r);else if(nm.indexOf(n)>=0)hs.push(r);});
 var L=st.concat(hs);L=w==='cust'&&!sb?L.slice(0,60).filter(function(r){return r.c;}).slice(0,14):L.slice(0,14);
 return L.map(function(r){return {id:r.id,label:r.label,acc:r.acc,type:r.type,sub:r.sub};});}
function json(x){return new Response(JSON.stringify(x),{status:200,headers:{'Content-Type':'application/json; charset=utf-8','X-MW-From':'phone'}});}
var down=0;
// 5.11.8: بيانات كل طقمٍ للبيع والمرتجع (كما يردّها الجهاز) — يكتمل سطر الطقم بلا جهاز
function wox(){return caches.open(P).then(function(c){return c.match(self.registration.scope.replace(/\/$/,'')+'/offline/wo');})
 .then(function(x){return x?x.json():null;});}
function woLook(u,ix){var no=String(u.searchParams.get('no')||'').trim(),m=u.searchParams.get('mode')||'sale',W=(ix&&ix.wo)||{};
 if(!no)return {ok:false,error:'اكتب الباركود'};
 if(m==='supply'){if((ix.bulk||[]).indexOf(no)>=0)return {ok:true,bulk:true,no:no,model:ix.model};
  if(W[no])return {ok:false,error:'الباركود '+no+' موجود من قبل — لكل طقمٍ رقمه'};return {ok:true,bulk:false,no:no,'new':true};}
 if(!W[no])return {ok:false,error:'الباركود '+no+' غير موجود'};return W[no][m==='sale'?0:1];}
// ── التسجيل والتعديل والحذف والجهاز مطفأ: تُحفظ على الجوال بترتيبها، وتُرسل
// وحدها حين يعود — بالرقم الفريد نفسه (nonce) فلا تُرحَّل مرتين أبداً، ويحكم
// الجهاز في كلٍّ منها عند وصولها كما لو سُجّلت عليه
function odb(){return new Promise(function(ok,no){var q=indexedDB.open('mw-out',1);
 q.onupgradeneeded=function(){var d=q.result;if(!d.objectStoreNames.contains('q'))d.createObjectStore('q',{keyPath:'k'});};
 q.onsuccess=function(){ok(q.result);};q.onerror=function(){no(q.error);};});}
function ost(mode,fn){return odb().then(function(d){return new Promise(function(ok,no){var t=d.transaction('q',mode),r=fn(t.objectStore('q'));
 t.oncomplete=function(){ok(r&&r.result);};t.onerror=function(){no(t.error);};});});}
function qall(){return ost('readonly',function(s){return s.getAll();});}
function qput(x){return ost('readwrite',function(s){return s.put(x);});}
function qdel(k){return ost('readwrite',function(s){return s['delete'](k);});}
var KN={sale:'فاتورة بيع',sale_return:'فاتورة مرتجع',receipt:'سند قبض',payment:'سند صرف',journal:'قيد يومي',supply:'دفعة توريد'};
// 5.12.4: والمبيعات والمشتريات الضريبية
var TK={tax_sale:'فاتورة ضريبية',tax_sale_ret:'مرتجع مبيعات ضريبي',tax_pur:'فاتورة مشتريات ذهب',tax_pur_ret:'مرتجع مشتريات',cash_pur:'مشتريات نقدية'};
function lbl(p){var t=p.match(/\/tax\/post\/([a-z_]+)$/);if(t)return TK[t[1]]||'مستند ضريبي';
 var m=p.match(/\/api\/(post|edit)\/([a-z_]+)/);if(m)return (m[1]==='edit'?'تعديل ':'')+(KN[m[2]]||m[2]);
 if(/\/api\/delete$/.test(p))return 'حذف مستند';if(/\/api\/merge$/.test(p))return 'دمج فواتير';return 'عملية';}
function hold(p,j){var m=p.match(/\/api\/post\/(sale|sale_return)$/)||(/\/tax\/post\/tax_sale$/.test(p)?[0,'sale']:null);
 if(!m||!j.lines)return Promise.resolve();
 var url=self.registration.scope.replace(/\/$/,'')+'/offline/wo',i=m[1]==='sale'?0:1;
 return caches.open(P).then(function(c){return c.match(url).then(function(x){if(!x)return;return x.json().then(function(ix){
  // الرقم التجميعي (0010 · 00010) يُباع مراراً — لا يُحجز
  (j.lines||[]).forEach(function(li){var no=String(li.no||'').trim();if(no&&ix.wo&&ix.wo[no]&&(ix.bulk||[]).indexOf(no)<0)
   ix.wo[no][i]={ok:false,error:'الطقم '+no+' في عمليةٍ محفوظة على الجوال لم تُرسل بعد'};});
  return c.put(url,new Response(JSON.stringify(ix),{headers:{'Content-Type':'application/json','X-MW':'1'}}));});});});}
function queue(rc,u){return rc.text().then(function(b){var j={};try{j=JSON.parse(b);}catch(_){}
 var k=String(j.nonce||'');if(k.length<8)return json({ok:false,error:'الجهاز الرئيسي مغلق أو غير متصل'});
 return qput({k:k,u:u.href,b:b,t:Date.now(),st:'wait',lb:lbl(u.pathname)}).then(function(){return hold(u.pathname,j);})
  .then(function(){tell({queued:1});later();return json({ok:true,queued:true,no:'',links:[],
   msg:lbl(u.pathname)+' محفوظة على الجوال — تُسجَّل في الدفاتر وحدها حين يعود الجهاز الرئيسي'});});});}
function tell(m){self.clients.matchAll({includeUncontrolled:true}).then(function(cs){
 cs.forEach(function(c){c.postMessage(Object.assign({mw:'out'},m));});});}
var flushing=false,AL=0;
// 5.11.22: كل ردٍّ من الجهاز يُرسل ما حُفظ على الجوال — مهما كان سبب الرد
function alive(){down=0;var n=Date.now();if(flushing||n-AL<3000)return Promise.resolve();AL=n;
 return waiting().then(function(w){return w?flush():null;}).catch(function(){});}
function flush(){if(flushing)return Promise.resolve();flushing=true;var sent=0,bad=0,stop=false;
 return qall().then(function(L){L=(L||[]).filter(function(x){return x.st==='wait';}).sort(function(a,b){return a.t-b.t;});
  return L.reduce(function(pr,x){return pr.then(function(){if(stop)return;
   return timed(fetch(x.u,{method:'POST',credentials:'same-origin',headers:{'Content-Type':'application/json','X-MW-Replay':'1'},body:x.b}),25000)
    .then(function(res){if(!ours(res)){stop=true;return;}
     if(html(res)){stop=true;x.e='ادخل الرابط برمزه لتُرسل';return qput(x);}   // صفحة رمز الدخول: تنتظر
     return res.json().catch(function(){return {ok:false,error:'ردٌّ غير مفهوم ('+res.status+')'};}).then(function(j){
      if(j.ok){sent++;return qdel(x.k);}
      if(j.locked){stop=true;x.e='افتح «تسجيل عمليات» برمزه لتُرسل';return qput(x);}
      if(j.retry){stop=true;x.e='الجهاز الرئيسي مشغول — تُرسل بعد لحظات';return qput(x);}
      bad++;x.st='bad';x.e=j.error||'تعذّر';return qput(x);});})
    .catch(function(){stop=true;});});},Promise.resolve());})
 .then(function(){flushing=false;if(sent){LV='';down=0;}if(sent||bad)tell({flushed:sent,bad:bad});},function(){flushing=false;});}
// 5.11.12: والرابط مغلق — يوقظ المتصفح العامل:
//  · «sync»: عاد الاتصال فتُرسل العمليات المحفوظة (ويعيد المحاولة وحده إن بقي شيء)
//  · «periodicsync» (الرابط المثبّت): تُحدَّث النسخة كلها في الخلفية بما تغيّر وحده
function waiting(){return qall().then(function(L){return (L||[]).some(function(x){return x.st==='wait';});});}
function later(){try{if(self.registration.sync)return self.registration.sync.register('mw-out').catch(function(){});}catch(_){}
 return Promise.resolve();}
// 5.11.13: آخر بصمةٍ لبيانات المنشأة يعرفها الجوال (من الصفحة المفتوحة كل لحظة)
// (CH: متى تغيّرت آخر مرة — تُجدَّد اللوحات كلها حين تهدأ الحركة ثلث دقيقة)
var LV='',LVt=0,CH=0,CUR={v:'',f:{}};
// 5.11.17: هل يعرض هذا الجوال WebP؟ (فتُنزَّل الصور بها أخفّ بنحو الثلث)
var WEBP=false;
try{if(self.createImageBitmap)fetch('data:image/webp;base64,UklGRhoAAABXRUJQVlA4TA0AAAAvAAAAEAcQERGIiP4HAA==')
 .then(function(r){return r.blob();}).then(function(b){return createImageBitmap(b);}).then(function(){WEBP=true;},function(){});}catch(_){}
var PV='';
function lastV(v){if(v){LV=String(v);LVt=Date.now();if(LV!==PV){PV=LV;CH=LVt;}}}
function tail(f){return String(f||'').split('%7C').pop();}
function known(){return LV&&Date.now()-LVt<60000&&Date.now()-down>=60000?LV:'';}
// 5.11.13: الحفظ كله في العامل لا في الصفحة — لا ينقطع بالتنقّل بين الصفحات.
// القائمة بترتيبها (الرئيسية والصناديق والكشوف أولاً)، والصفحات بحُزمٍ من
// الجهاز (طلبٌ واحد لكل 25 صفحة)، والصور معاً. لا يُنزَّل ما هو محدَّث.
var SY={v:'',ok:false,due:0,run:null};
function say(m){self.clients.matchAll({includeUncontrolled:true}).then(function(cs){
 cs.forEach(function(c){c.postMessage(Object.assign({mw:'sync'},m));});});}
function abs(u){return new URL(u,self.location.href).href;}
// 5.12.95: سنة البصمة (ما بعد نقطتها) — صفحةٌ حُفظت من سنةٍ أخرى تُجدَّد في الحال
function yr(v){v=String(v||'');var i=v.indexOf('.');return i<0?'main':v.slice(i+1);}
// وما حُفظ من سنةٍ أخرى ولا وجود له في هذه (كشفٌ · طقمٌ · مستند) يُزال من نسخة
// الجوال وحدها — وإلا عُرض والجهاز مطفأ كأنه كشف السنة الحالية
var PY='';
function prune(c,L,v){var y=yr(v);if(!v||PY===y)return Promise.resolve();var k={};
 L.forEach(function(it){k[abs(it.u)]=1;});
 return c.keys().then(function(ks){return Promise.all(ks.map(function(r){if(k[r.url])return null;
  return c.match(r).then(function(x){var w=x&&x.headers.get('X-MW-V');if(w&&yr(w)!==y)return c['delete'](r);});}));})
 .then(function(){PY=y;}).catch(function(){});}
// 5.12.122: صفحةٌ زارها المدير وليست في القائمة (فترةٌ اختارها · عرضٌ بعينه)
// كانت تبقى على الجوال كما زارها — فتُعرض والجهاز مطفأ بأرقام ذلك اليوم. الآن
// تُجدَّد مع غيرها (آخر 60 زيارة)، وما بعدها يُزال: أقربُ محفوظٍ محدَّثٍ خيرٌ منه
function seen(c,L){var k={};if(L.length<5)return Promise.resolve([]);L.forEach(function(it){k[abs(it.u)]=1;});
 return c.keys().then(function(ks){return Promise.all(ks.map(function(r){if(k[r.url]||/\/offline\//.test(r.url))return null;
  return c.match(r).then(function(x){return x&&!x.headers.get('X-MW-Lock')&&{u:r.url,f:'',r:300,s:1,t:+(x.headers.get('X-MW-Seen')||x.headers.get('X-MW-Saved')||0)};});}));})
 .then(function(X){X=X.filter(Boolean).sort(function(a,b){return b.t-a.t;});
  return Promise.all(X.slice(60).map(function(x){return c['delete'](x.u);})).then(function(){return X.slice(0,60);});})
 .catch(function(){return [];});}
function bgSync(v){if(SY.run){if(v&&v!==SY.rv)SY.again=true;return SY.run;}   // جديدٌ أثناء الحفظ: جولةٌ بعدها
 if(v&&SY.ok&&SY.v===v&&Date.now()<SY.due)return Promise.resolve();
 if(v&&!SY.ok&&SY.rv===v&&Date.now()-SY.at<30000)return Promise.resolve();   // تعثّرت قبل قليل: مهلة
 SY.rv=v||'';SY.again=false;
 SY.run=doSync().catch(function(){}).then(function(){SY.run=null;if(SY.again){SY.again=false;return bgSync('');}});
 return SY.run;}
function doSync(){var b=self.registration.scope.replace(/\/$/,''),due=Date.now()+1800000,full=true,done=0,total=0,shown=0,jv='',g0=WG;
 // 5.12.5: التقدّم من القائمة كلها — ما حُفظ من قبل محسوبٌ منها، فتبدأ النسبة
 // مما على الجوال فعلاً وتصل 100% (لا تعود من الصفر مع كل جولة)
 var all=0,have=0;
 // 5.12.122: وما اختلف شكله وحده (تحديثٌ للبرنامج) يُجدَّد آخراً ولا يُحسب فيها
 function step(it){if(it&&it.lo)return;done++;var n=Date.now();if(total>=20&&(n-shown>800||done>=total)){shown=n;
  say({done:have+done,total:all,left:total-done});}}
 return timed(fetch(b+'/offline/list',{cache:'no-store',credentials:'same-origin'}),30000).then(function(r){
  if(r.headers.get('X-MW-Gone')==='1')return wipe().then(function(){throw 0;});
  if(!r.ok||!ours(r)||(r.headers.get('Content-Type')||'').indexOf('json')<0)throw 0;return r.json();})
 .then(function(j){lastV(j.v);jv=j.v||'';AL=0;if('cloud' in j)cloudSet(j.cloud).catch(function(){});var fl=alive();return Promise.all([caches.open(P),caches.open(I),fl]).then(function(cs){var now=Date.now(),q=[],im=[];
  var L=j.pages||[],cf={};
  L.forEach(function(it){if(it.f&&!it.img)cf[abs(it.u)]=encodeURIComponent(it.f);});CUR={v:j.v,f:cf};
  return prune(cs[0],L,j.v).then(function(){return seen(cs[0],L);}).then(function(more){L=L.concat(more);return Promise.all(L.map(function(it,k){var u=abs(it.u);
   return cs[it.img?1:0].match(u).then(function(x){if(it.img){if(!x)im.push({k:k,u:u});return;}
    var f=x&&x.headers.get('X-MW-F'),v=x&&x.headers.get('X-MW-V'),t=+((x&&x.headers.get('X-MW-Saved'))||0),ef=encodeURIComponent(it.f||'');
    var H=(x&&x.headers.get('X-MW-H'))||'',lo=!!(x&&it.f&&f&&f!==ef&&tail(f)===tail(ef)&&yr(v)===yr(j.v));
    if(!x||(it.f&&f!==ef))q.push({k:lo?k+1000000:k,u:u,f:ef,h:H,lo:lo,sn:it.t});
    // أثناء العمل: بمهلتها (r) · وحين تهدأ الحركة ثلث دقيقة: كل اللوحات معاً (s)
    else if(it.r&&v!==j.v){var at=it.s?Math.min(t+it.r*1000,CH+20000):t+it.r*1000;
     if(now>=at||yr(v)!==yr(j.v))q.push({k:k,u:u,f:ef,h:H,sn:it.t});else due=Math.min(due,at);}});}));})
  .then(function(){q.sort(function(a,b){return a.k-b.k;});im.sort(function(a,b){return a.k-b.k;});total=q.filter(function(x){return !x.lo;}).length+im.length;all=L.length;have=all-total;
   var bad=0,packOK=true;
   function save(it,x,v){if(WG!==g0||!x||x.s!==200||(x.h&&x.h['X-MW-Offline']==='no'))return Promise.resolve();
    if(x.h&&x.h['X-MW-Gone']==='1')return wipe();
    var h=new Headers();Object.keys(x.h||{}).forEach(function(k){try{h.set(k,x.h[k]);}catch(_){}});
    h.set('Content-Type',x.c||'text/html; charset=utf-8');h.set('X-MW','1');
    var body=x.b64?Uint8Array.from(atob(x.b64),function(c){return c.charCodeAt(0);}):(x.b||'');
    return keep(it.u,new Response(body,{status:200,headers:h}),it.f,(x.h&&x.h['X-MW-V'])||v,it.sn);}
   function single(it){return timed(fetch(it.u,{credentials:'same-origin',headers:{'Accept':'text/html'}}),30000).then(function(res){
     if(!ours(res)||!res.ok){bad++;return;}bad=0;if(WG!==g0||res.headers.get('X-MW-Offline')==='no')return;
     return keep(it.u,res,it.f,res.headers.get('X-MW-V')||j.v,it.sn);},function(){bad++;}).then(function(){step(it);});}
   var qi=0;
   function pages(){if(WG!==g0||qi>=q.length||bad>=3)return Promise.resolve();
    if(!packOK)return single(q[qi++]).then(pages);
    var part=q.slice(qi,qi+25),hv={};qi+=part.length;
    part.forEach(function(x){if(x.h)hv[new URL(x.u).pathname+new URL(x.u).search]=x.h;});
    return timed(fetch(b+'/offline/pack',{method:'POST',credentials:'same-origin',headers:{'Content-Type':'application/json'},
      body:JSON.stringify({h:hv,u:part.map(function(x){return new URL(x.u).pathname+new URL(x.u).search;})})}),90000).then(function(res){
     if(res.status===404||res.status===405||!ours(res)||!res.ok){if(ours(res)&&res.status!==200)packOK=false;throw 0;}return res.json();})
    .then(function(pk){bad=0;var got={};(pk.p||[]).forEach(function(x){got[abs(x.u)]=x;});var back=[];
     return part.reduce(function(pr,it){return pr.then(function(){var x=got[it.u];
      if(!x){back.push(it);return;}if(x.s===0)return single(it);
      if(x.s>=500&&!it.re){it.re=1;back.push(it);return;}   // تعثّرت لحظة: مرةً أخرى
      if(x.s===304)return caches.open(P).then(function(c){return c.match(it.u);}).then(function(hit){
        if(WG!==g0)return;if(!hit||hit.headers.get('X-MW-H')!==it.h)return single(it);
        return same(it.u,hit,new Headers(x.h||{}),it.f).then(function(){step(it);});});
      // 5.12.122: مستندٌ زاره ثم حُذف في الجهاز: يُزال من الجوال كذلك
      if(it.sn!==undefined&&x.s>=300&&x.s<500)return caches.open(P).then(function(c){return c['delete'](it.u);}).then(function(){step(it);});
      return save(it,x,pk.v).then(function(){step(it);});});},Promise.resolve()).then(function(){
      if(back.length){q.splice.apply(q,[qi,0].concat(back));}});},
     function(){bad++;q.splice.apply(q,[qi,0].concat(part));})
    .then(pages);}
   var ii=0;
   function imgs(){if(WG!==g0||ii>=im.length||bad>=3)return Promise.resolve();var it=im[ii++];
    return timed(fetch(it.u,{credentials:'same-origin',headers:{'Accept':WEBP?'image/webp,image/*':'image/*'}}),30000).then(function(res){
     if(ours(res)&&res.ok&&WG===g0)return caches.open(I).then(function(c){return c.put(it.u,res);}).catch(function(){});},function(){})
    .then(function(){step(it);}).then(imgs);}
   return Promise.all([pages(),pages(),pages(),pages(),imgs(),imgs(),imgs(),imgs(),imgs(),imgs()]).then(function(){full=bad<3;});});});})
 .catch(function(){full=false;}).then(function(){SY.v=jv;SY.ok=full&&!!jv;SY.due=due;SY.at=Date.now();
  say({end:1,ok:full,done:done,total:total});});}
self.addEventListener('message',function(e){var d=e.data;
 if(d==='mw-flush')e.waitUntil(flush());
 else if(d==='mw-bg'){e.waitUntil(flush().then(function(){return bgSync('');}));e.waitUntil(MWB.sync(HB()));}
 // 5.12.124: ما سُجّل على الجوال والجهاز مطفأ يُرسل أولاً — فتدخله نسخة هذه اللحظة
 else if(d&&d.t==='bak')e.waitUntil((d.force?Promise.race([waiting().then(function(w){return w?flush():null;}),
  new Promise(function(r){setTimeout(r,3000);})]).catch(function(){}):Promise.resolve()).then(function(){return MWB.sync(HB(),{force:d.force,now:d.now});}));
 else if(d&&d.t==='v'){lastV(d.v);down=0;e.waitUntil(alive());}
 else if(d&&d.t==='bg'){lastV(d.v);down=0;e.waitUntil(flush().then(function(){return bgSync(d.v);}));e.waitUntil(MWB.sync(HB(),{v:d.v}));}
 // الجهاز لا يردّ — أو يطلب رمز الدخول / تغيّر الرابط: لا عرض فوري من الجوال
 // 5.12.135: وتُجلب آخر نسخةٍ سحابية إن كانت أحدث مما على الجوال
 else if(d&&d.t==='down'){down=Date.now();LV='';e.waitUntil(cloudPull());}
 else if(d&&d.t==='cloud')e.waitUntil(cloudPull());
 // 5.12.121: الجهاز ردّ (فليس مطفأً): الصفحة التالية تُسأل عنه لا من المحفوظ
 else if(d&&d.t==='auth'){LV='';down=0;CUR={v:'',f:{}};}});
self.addEventListener('sync',function(e){if(e.tag!=='mw-out')return;
 e.waitUntil(flush().then(waiting).then(function(w){if(w)throw new Error('wait');}));});
self.addEventListener('periodicsync',function(e){if(e.tag==='mw-pages'){e.waitUntil(MWB.sync(HB(),{soon:1}));e.waitUntil(flush().then(function(){return bgSync('');}));}});
// 5.12.30: بلا إشعاراتٍ ولا سؤالٍ أبداً. التحديث في الخلفية بما يسمح به المتصفح
// بصمت (لا يشترط إذناً ولا إشعاراً):
//  · «sync» (mw-pages): يُطلب كلما أُغلق الرابط أو انطفأت الشاشة — فيُكمل
//    المتصفح الحفظ وحده بعد الإغلاق، ويعيد المحاولة وحده إن لم يصل الجهاز أو
//    انقطع الإنترنت حتى يعود
//  · «periodicsync» (الرابط المثبّت): كل فترةٍ يحدّدها المتصفح
// وطرقات 5.12.28–29 أُلغيت: اشتراكٌ قديم يُلغى بصمت، وطرقةٌ متأخرة وصلت تُحفظ
// بلا إشعار ثم يُلغى اشتراكها فلا تصل غيرها
function retry(){try{if(self.registration.sync)return self.registration.sync.register('mw-pages').catch(function(){});}catch(_){}
 return Promise.resolve();}
function drop(){var b=self.registration.scope.replace(/\/$/,'');
 try{return self.registration.pushManager.getSubscription().then(function(x){if(!x)return;var e=x.endpoint;
  return x.unsubscribe().then(function(){return fetch(b+'/push/unsub',{method:'POST',credentials:'same-origin',
   headers:{'Content-Type':'application/json'},body:JSON.stringify({endpoint:e})});});}).catch(function(){});}
 catch(_){return Promise.resolve();}}
self.addEventListener('push',function(e){e.waitUntil(drop().then(flush).catch(function(){})
 .then(function(){return bgSync('');}).then(function(){if(!SY.ok)return retry();}));});
self.addEventListener('pushsubscriptionchange',function(e){e.waitUntil(drop());});
self.addEventListener('sync',function(e){if(e.tag!=='mw-pages')return;
 e.waitUntil(MWB.sync(HB(),{soon:1}));
 e.waitUntil(flush().catch(function(){}).then(function(){return bgSync('');}).then(function(){if(!SY.ok)throw new Error('wait');}));});
self.addEventListener('notificationclick',function(e){e.notification.close();});
function noedit(){return new Response('<!DOCTYPE html><html dir="rtl" lang="ar"><head><meta charset="utf-8">'+
 '<meta name="viewport" content="width=device-width,initial-scale=1"></head><body style="font-family:'+
 'system-ui,Tahoma,sans-serif;text-align:center;padding:40px;color:#555">تعديل هذا المستند يحتاج الجهاز الرئيسي — '+
 'آخر المستندات تُعدَّل من الجوال ولو كان مطفأً</body></html>',{status:200,headers:{'Content-Type':'text/html; charset=utf-8'}});}
// 5.12.4: لوحةٌ مقفلة حُفظت والجوال مفتوحٌ برمزها — تُعرض والجهاز مطفأ حتى
// ينتهي فتحها (12 ساعة من إدخال الرمز)، ثم «هذه اللوحة مقفلة» بدلها
function expired(x){return !!(x&&x.headers&&x.headers.get('X-MW-Lock')&&+(x.headers.get('X-MW-Until')||0)<Date.now());}
function lockedPage(){var b=self.registration.scope.replace(/\/$/,'');
 return new Response('<!DOCTYPE html><html dir="rtl" lang="ar"><head><meta charset="utf-8">'+
 '<meta name="viewport" content="width=device-width,initial-scale=1"></head><body style="font-family:'+
 'system-ui,Tahoma,sans-serif;text-align:center;padding:48px 20px;color:#5a4a36;background:#FBF8F1">'+
 '<div style="font-size:34px">🔒</div><h3 style="margin:12px 0 6px">هذه اللوحة مقفلة، يرجى إدخال الرمز</h3>'+
 '<p style="color:#8a7a66;max-width:420px;margin:8px auto;line-height:1.7">انتهت مدة فتحها على هذا الجوال — '+
 'يُدخل الرمز حين يتصل الجهاز الرئيسي، ثم تعمل اللوحة والجهاز الرئيسي مطفأ 12 ساعة.</p>'+
 '<p><a href="'+b+'" style="color:#8a5a2a">الرئيسية</a></p></body></html>',
 {status:200,headers:{'Content-Type':'text/html; charset=utf-8','X-MW-From':'phone'}});}
function taxIdx(){return caches.open(P).then(function(c){return c.match(self.registration.scope.replace(/\/$/,'')+'/offline/tax');})
 .then(function(x){return x?x.json():null;});}
function taxLook(w,u,ix){var id=String(u.searchParams.get('id')||'');
 if(w==='party'){var n=nz((u.searchParams.get('q')||'').slice(0,60)),std=u.searchParams.get('std')==='1',st=[],hs=[];
  if(!n)return [];(ix.party||[]).forEach(function(r){if(std&&!r.std)return;var nm=nz(r.label);
   if(nm.indexOf(n)===0)st.push(r);else if(nm.indexOf(n)>=0)hs.push(r);});
  return st.concat(hs).slice(0,30).map(function(r){return {id:r.id,label:r.label,sub:r.sub,vat:r.vat,type:r.type};});}
 if(w==='bal')return (ix.bal||{})[id]||{ok:false};
 return (ix[w]||{})[id]||{ok:false,error:'تفاصيل هذه الفاتورة تُجلب حين يتصل الجهاز الرئيسي — أو اخترها من آخر الفواتير'};}
// الصفحة المحفوظة تُعرض فوراً حين يبطؤ الاتصال، والجديدة تُحفظ في الخلفية
function slow(c){return c.text().then(function(t){
 t=t.replace(/<body([^>]*)>/,function(m){return m+'<i id="mwslow" hidden></i>';});
 var h=bare(c.headers);h.set('X-MW-From','phone');return new Response(t,{status:200,headers:h});});}
// أي صفحةٍ محفوظة (الرئيسية أولاً) — خيرٌ من صفحةٍ فارغة
function anyPage(){return caches.open(P).then(function(c){return c.keys().then(function(ks){
 var home=self.registration.scope.replace(/\/$/,''),k=null;
 ks.forEach(function(x){var v=new URL(x.url);if(k||/\/(offline|api)\//.test(v.pathname))return;k=x;});
 return c.match(home).then(function(h){return h||(k?c.match(k):null);});});});}
// ══ 5.12.121: «نسخة احتياطية» — محفوظةٌ على الجوال نفسه (`link_backup_ui`) ══
// صفحتها في خزانةٍ مستقلة لا يمسحها الخروج ولا تغيّر الرابط: تُفتح من الجوال
// إن أُطفئ الجهاز أو تعطّل، وإن أُوقف الرابط أو تغيّر أو توقّف الحساب
// المسار وحده (كما في الصفحة `data-base`) — به تُعرف النسخة في الموضعين
function HB(){return new URL(self.registration.scope).pathname.replace(/\/$/,'');}
function bakKept(frozen){return caches.open('mw-bak-v1').then(function(c){return c.match(HB()+'/backup');}).then(function(x){
 if(!x)return null;if(!frozen)return stale(x);
 // الجهاز يردّ لكن هذا الرابط لم يعد يعمل: صفحةٌ ساكنة لا تسأله ولا تُعيد نفسها
 return x.text().then(function(t){return new Response(t.replace(' data-base="',' data-base0="').replace(/● مباشر/g,'● محفوظةٌ هنا')
  .replace(/مباشرةً من الجهاز الرئيسي/g,'من هذا الجهاز').replace(/<nav class="mnav">[\s\S]*?<\/nav>/,''),
  {status:200,headers:{'Content-Type':'text/html; charset=utf-8','X-MW-From':'phone'}});});});}
function bakPage(r){var quick=Date.now()-down<60000;
 return (quick?Promise.reject(0):timed(fetch(r),8000)).then(function(res){
  if(res.type==='opaqueredirect')return res;if(!ours(res))throw 0;down=0;
  if(res.headers.get('X-MW-Gone')==='1')wipe();
  if(res.status===200&&res.headers.get('X-MW-Gone')!=='1'){
   if(res.headers.get('X-BK')==='1'){var c2=res.clone();caches.open('mw-bak-v1').then(function(c){return c.put(HB()+'/backup',c2);}).catch(function(){});}
   return res;}
  return bakKept(true).then(function(x){return x||res;});})
 .catch(function(){down=Date.now();return bakKept(false).then(function(x){return x||anyPage().then(function(a){return a?stale(a):wait();});});});}
// صفحة «الرابط موقوف» أو «جارٍ الاتصال» على جوالٍ عليه نسخ: بابٌ إليها
function withBak(res){return MWB.any().then(function(y){if(!y)return res;return caches.open('mw-bak-v1').then(function(c){return c.match(HB()+'/backup');}).then(function(p){
 if(!p)return res;return res.text().then(function(t){var a='<p style="text-align:center;margin:26px 0"><a href="'+HB()+'/backup" style="display:inline-block;'+
  'padding:12px 18px;border-radius:12px;background:#c9a24a;color:#2b2010;font-weight:700;text-decoration:none">🛡️ نسختك الاحتياطية محفوظةٌ هنا — افتحها</a></p>';
  t=t.indexOf('</body>')>=0?t.replace('</body>',function(){return a+'</body>';}):t+a;var h=bare(res.headers);
  return new Response(t,{status:res.status,headers:h});});});}).catch(function(){return res;});}
// لا شيء محفوظ بعد: صفحةٌ تتصل وحدها كل بضع ثوانٍ وتُفتح حين يرد الجهاز
function wait(){return withBak(wait0());}
function wait0(){var b=self.registration.scope.replace(/\/$/,'');
 // 5.11.22: صفحة الانتظار تقول السبب الحقيقي، وتُصلح نفسها: إن ردّ الجهاز
 // ولم تُفتح الصفحة عبر العامل مرتين — يُزال العامل وتُفتح مباشرةً من الجهاز
 return new Response('<!DOCTYPE html><html dir="rtl" lang="ar"><head><meta charset="utf-8">'+
 '<meta name="viewport" content="width=device-width,initial-scale=1"></head><body style="font-family:'+
 'system-ui,Tahoma,sans-serif;text-align:center;padding:48px 20px;color:#5a4a36;background:#FBF8F1">'+
 '<div style="font-size:34px">⏳</div><h3 style="margin:12px 0 6px">جارٍ الاتصال بالجهاز الرئيسي…</h3>'+
 '<p style="color:#8a7a66;margin:0">تُفتح الصفحة وحدها حين يتصل</p>'+
 '<p id="why" style="color:#8a5a2a;margin:14px auto 0;max-width:420px;font-size:14px;line-height:1.7"></p>'+
 '<p style="margin-top:18px"><button id="again" style="padding:9px 16px;border:0;border-radius:10px;'+
 'background:#c9a24a;font-weight:700;font-size:15px">↻ إعادة المحاولة الآن</button> '+
 '<button id="direct" style="padding:9px 16px;border:1px solid #c9a24a;border-radius:10px;'+
 'background:#fff;font-size:15px">فتح مباشرةً من الجهاز</button></p><script>(function(){'+
 'var B="'+b+'",n=0,why=document.getElementById("why");'+
 'function say(t){why.textContent=t;}'+
 'function direct(){try{sessionStorage.removeItem("mw_wait_n");}catch(e){}'+
 'var go=function(){location.replace(B+(B.indexOf("?")<0?"?":"&")+"mwfresh="+Date.now());};'+
 'if(navigator.serviceWorker&&navigator.serviceWorker.getRegistrations){navigator.serviceWorker.getRegistrations()'+
 '.then(function(rs){return Promise.all(rs.map(function(r){return r.unregister();}));}).then(go,go);}else go();}'+
 // 5.12.121: لا يُزال العامل إلا والجهاز يردّ والرابط يعمل — وإلا ضاع باب
 // النسخة الاحتياطية المحفوظة هنا
 'function ask(){fetch(B+"/ver",{cache:"no-store",credentials:"same-origin"}).then(function(r){'+
 'if(r.headers.get("X-MW")==="1"&&r.headers.get("X-MW-Gone")!=="1"&&r.headers.get("X-MW-Wait")!=="1")direct();else t();}).catch(t);}'+
 'function t(){n++;fetch(B+"/ver",{cache:"no-store",credentials:"same-origin"}).then(function(r){'+
 'if(r.headers.get("X-MW-Wait")==="1"){say("الجهاز الرئيسي يردّ، لكن البرنامج عليه لم يجهّز الرابط بعد — افتح البرنامج على الجهاز (أو انتظر اكتمال فتحه).");return;}'+
 'if(r.headers.get("X-MW-Gone")==="1"){say("هذا الرابط أُوقف أو تغيّر من البرنامج — اطلب الرابط الجديد من «رابط المدير» على الجهاز.");return;}'+
 // 5.12.1: عبر ts.net يُفتح الاتصال على الجهاز الرئيسي نفسه — فردٌّ بلا علامة
 // البرنامج يعني أن Tailscale على الجهاز يستقبل ولا يجد البرنامج (منفذٌ
 // تغيّر أو توجيهٌ مُسح): البرنامج يُصلحه وحده كل دقيقتين
 'if(r.headers.get("X-MW")!=="1"){say(location.hostname.indexOf(".ts.net")>0?'+
 '"الجهاز الرئيسي متصلٌ بالإنترنت، لكن Tailscale عليه لا يجد البرنامج (رمز "+r.status+"). البرنامج على الجهاز يُصلح هذا وحده خلال دقيقتين وتُفتح الصفحة وحدها — وإن طال: على الجهاز الرئيسي افتح «رابط المدير» ثم «تفعيل الرابط».":'+
 '"الشبكة التي على الجوال تردّ بدل الجهاز الرئيسي (رمز "+r.status+") — جرّب بيانات الجوال أو شبكةً أخرى، وتأكّد أن البرنامج يعمل على الجهاز.");return;}'+
 'var k=0;try{k=+(sessionStorage.getItem("mw_wait_n")||0)+1;sessionStorage.setItem("mw_wait_n",k);}catch(e){}'+
 'if(k>=3){say("الجهاز يردّ — تُفتح الصفحة مباشرةً منه…");direct();return;}location.reload();'+
 '}).catch(function(){say("لا يصل الجوال إلى الجهاز الرئيسي الآن (محاولة "+n+") — تأكّد من إنترنت الجهاز والجوال"+(location.hostname.indexOf(".ts.net")>0?"، ومن أن Tailscale متصلٌ على الجهاز وعلى الجوال":"")+". يعيد المحاولة وحده.");});}'+
 'document.getElementById("again").onclick=t;document.getElementById("direct").onclick=ask;'+
 't();setInterval(t,3000);document.addEventListener("visibilitychange",function(){if(!document.hidden)t();});window.addEventListener("online",t);})();'+
 '</script></body></html>',{status:200,headers:{'Content-Type':'text/html; charset=utf-8','X-MW-Page':'wait'}});}
function none(){return new Response('<!DOCTYPE html><html dir="rtl" lang="ar"><head><meta charset="utf-8">'+
 '<meta name="viewport" content="width=device-width,initial-scale=1"></head><body style="font-family:'+
 'system-ui,Tahoma,sans-serif;text-align:center;padding:40px;color:#555">الجهاز الرئيسي غير متصل الآن</body></html>',
 {status:200,headers:{'Content-Type':'text/html; charset=utf-8'}});}
self.addEventListener('fetch',function(e){
 var r=e.request,u=new URL(r.url);
 if(u.origin!==self.location.origin)return;
 if(r.method!=='GET'){
  if(/\/api\/(post\/[a-z_]+|edit\/[a-z_]+\/\d+|delete|merge)$/.test(u.pathname)||/\/tax\/post\/[a-z_]+$/.test(u.pathname)){var rc=r.clone();
   e.respondWith((Date.now()-down<60000?Promise.reject(0):timed(fetch(r),12000)).then(function(res){
    if(!ours(res))throw 0;down=0;LV='';return res;}).catch(function(){down=Date.now();return queue(rc,u);}));return;}
  e.respondWith(fetch(r).then(function(res){if(!ours(res))throw 0;LV='';return res;}).catch(function(){
   return new Response(JSON.stringify({ok:false,error:'الجهاز الرئيسي مغلق أو غير متصل — التسجيل والتعديل يعملان حين يعود'}),
    {status:503,headers:{'Content-Type':'application/json; charset=utf-8'}});}));return;}
 var p=u.pathname;
 if(p===HB()+'/backup'&&r.mode==='navigate'){e.respondWith(bakPage(r));return;}
 if(/\/logout$/.test(p)){e.respondWith(wipe().then(function(){return fetch(r);}));return;}
 // 5.12.4: نماذج المبيعات والمشتريات الضريبية والجهاز مطفأ — من بياناتها المحفوظة
 var tm=p.match(/\/tax\/api\/(party|bal|sret|pret)$/);
 if(tm){var toff=function(){return taxIdx().then(function(ix){return json(taxLook(tm[1],u,ix||{}));})
   .catch(function(){return json(tm[1]==='party'?[]:{ok:false,error:'الجهاز الرئيسي غير متصل الآن'});});};
  e.respondWith(Date.now()-down<60000?toff():timed(fetch(r),6000).then(function(res){
   if(!ours(res))throw 0;down=0;return res;}).catch(function(){down=Date.now();return toff();}));return;}
 var am=p.match(/\/api\/(acc|party|cust|models|wo)$/);
 if(am){var offl=function(){return (am[1]==='wo'?wox().then(function(ix){
     return json(ix?woLook(u,ix):{ok:false,error:'الجهاز الرئيسي غير متصل الآن'});}):
    idx().then(function(ix){return json(ix?look(am[1],u,ix):[]);}))
   .catch(function(){return json(am[1]==='wo'?{ok:false,error:'الجهاز الرئيسي غير متصل الآن'}:[]);});};
  e.respondWith(Date.now()-down<60000?offl():timed(fetch(r),6000).then(function(res){
   if(!ours(res))throw 0;down=0;return res;}).catch(function(){down=Date.now();return offl();}));return;}
 if(/\/(sw\.js|ver|imgver)$/.test(p)||/\/offline\/list$/.test(p)||/\/(api|vis|push)\//.test(p))return;
 // 5.12.5: خطّ المستندات — ملفٌّ ثابت: من الجوال دائماً بعد أول تنزيل
 if(/\/font\/[\w.\-]+\.ttf$/.test(p)){e.respondWith(caches.open(I).then(function(x){return x.match(u.href).then(function(hit){
   return hit||(Date.now()-down<60000?cloudAsset(p):Promise.resolve(null)).then(function(y){return y||fetch(r).catch(function(bad){return cloudAsset(p).then(function(y){if(y)return y;throw bad;});});}).then(function(res){if(ours(res)&&res.ok){var c=res.clone();e.waitUntil(x.put(u.href,c).catch(function(){}));}return res;});});})
   .catch(function(){return new Response('',{status:504});}));return;}
 // 5.12.138: صورةٌ داخل مستندٍ من النسخة السحابية
 if(p.indexOf(HB()+'/.p/')===0){e.respondWith(cloudAsset(p).then(function(x){return x||new Response('',{status:404});}));return;}
 if(/\/img\//.test(p)){
  // 5.11.13: الصورة برابط إصدارها (v=) لا تتغيّر أبداً — تُعرض من الجوال فوراً
  // بلا انتظار الجهاز؛ والكاملة والجهاز مطفأ: المصغّرة المحفوظة بدلها
  // 5.11.15: مفتاح الحفظ بلا «r=» (رقم إعادة المحاولة في الصفحة) — كانت
  // إعادة المحاولة تطلب رابطاً آخر فلا تجد المحفوظة فتبقى الصورة فارغة
  var key=new URL(u.href);key.searchParams.delete('r');var ks=key.href,fixed=key.searchParams.has('v'),
   isFull=key.searchParams.get('full')==='1';
  function thumb(){if(!isFull)return Promise.resolve(null);var t=new URL(ks);
   t.searchParams.delete('full');return caches.open(I).then(function(x){return x.match(t.href);});}
  // أي نسخةٍ محفوظة من الصورة نفسها (إصدارٌ أقدم أو المصغّرة) — خيرٌ من فراغ
  function anyVer(){return caches.open(I).then(function(x){return x.keys().then(function(L){var same=null,other=null;
   L.forEach(function(k){var v=new URL(k.url);if(v.pathname!==key.pathname)return;
    if((v.searchParams.get('full')==='1')===isFull)same=k;else other=k;});
   var k=same||other;return k?x.match(k):null;});});}
  function fromNet(){return fetch(r).then(function(res){if(!ours(res))throw 0;
   if(!res.ok)throw res;var c=res.clone();
   e.waitUntil(caches.open(I).then(function(x){return x.put(ks,c);}).catch(function(){}));return res;});}
  e.respondWith(caches.open(I).then(function(x){return x.match(ks);}).then(function(hit){
   if(hit&&fixed)return hit;
   return fromNet().catch(function(bad){return hit||thumb().then(function(t){return t||anyVer();}).then(function(t){return t||cloudAsset(p);})
    .then(function(t){return t||(bad instanceof Response?bad:new Response('',{status:504}));});});}));return;}
 var save=r.headers.get('X-MW-Save')==='1',nav=r.mode==='navigate'||save;
 if(!nav)return;
 function net(hit){return ask(r,hit).then(function(res){
  if(res.type==='opaqueredirect')return res;    // تحويلٌ من الجهاز: يتبعه المتصفح
  if(!ours(res))throw new Error('relay');      // صفحة خطأٍ من الوسيط: الجهاز مطفأ
  down=0;
  if(res.headers.get('X-MW-Gone')==='1'){e.waitUntil(wipe());return withBak(res);}
  if(res.headers.get('X-MW-Blocked'))return withBak(res);
  if(res.headers.get('X-MW-Same')==='1'){lastV(res.headers.get('X-MW-V'));e.waitUntil(alive());
   var sv=res.headers.get('X-MW-V'),sf=CUR.v&&CUR.v===sv?(CUR.f[r.url]||null):null;
   if(hit)return same(r.url,hit,res.headers,sf,Date.now());
   // سؤال الصفحة المفتوحة عن نفسها: تُجدَّد نسختها المحفوظة إن كانت هي
   e.waitUntil(caches.open(P).then(function(c){return c.match(r.url);}).then(function(x){
    if(x&&x.headers.get('X-MW-H')===res.headers.get('X-MW-H'))return same(r.url,x,res.headers,sf);}).catch(function(){}));
   return res;}
  if(res.status===200&&(html(res)||/\/offline\/(index|wo|tax)$/.test(p))&&res.headers.get('X-MW-Offline')!=='no'){
   var rv=res.headers.get('X-MW-V'),kf=CUR.v&&CUR.v===rv?(CUR.f[r.url]||null):null;
   var kp=keep(r.url,res.clone(),kf,null,Date.now());e.waitUntil(kp);
   // الصفحة تُعيد نفسها بعد هذا الردّ: تجد الجديدة محفوظةً فتُفتح في لحظتها
   if(save)return kp.then(function(){lastV(rv);return res;});}
  if(res.headers.get('X-MW-V'))lastV(res.headers.get('X-MW-V'));
  // 5.11.22: الجهاز ردّ — تُرسل العمليات المحفوظة على الجوال فوراً (لا تنتظر الصفحة)
  if(res.status===200)e.waitUntil(alive());
  return res;});}
 function fall(){down=Date.now();
  // صفحة تعديلٍ لم تُحفظ بعينها: لا «أقرب صفحة» (قد تكون نموذج تسجيلٍ جديد)
  if(/\/ops(\/|$)/.test(p)&&u.search)return caches.open(P).then(function(c){return c.match(u.href);})
   .then(function(c){return c?(expired(c)?lockedPage():stale(c)):noedit();});
  // 5.12.135: والنسخة السحابية إن كانت أحدث من المحفوظ هنا — وتُجلب في الخلفية
  // (أو تُنتظر إن لم يكن هنا شيء)، ثم تتجدّد الصفحة المفتوحة وحدها
  var pl=cloudPull();e.waitUntil(pl);
  return near(u,1).then(function(c){return c&&expired(c)?lockedPage():cloudPage(u,c).then(function(x){if(x)return stale(x);
   if(c)return stale(c);return timed(pl,20000).catch(function(){}).then(function(){return cloudPage(u,null);})
    .then(function(y){return y||near(u);}).then(function(y){return y&&!expired(y)?y:anyPage();}).then(function(a){return a?stale(a):wait();});});});}
 if(save){e.respondWith(timed(net(null),25000).catch(fall));return;}      // سؤال الصفحة عن نفسها
 e.respondWith(caches.open(P).then(function(c){return c.match(u.href);}).then(function(hit){
  if(expired(hit))hit=null;            // 5.12.4: انتهى فتح اللوحة المقفلة على الجوال
  // 5.11.13: النسخة المحفوظة هي آخر ما في الجهاز (بصمتها = بصمته الآن): تُعرض
  // فوراً كأنها من الجهاز — بلا انتظارٍ ولا «آخر تحديث»
  // (أو بصمة الصفحة نفسها = بصمتها في آخر قائمة — كشف حسابٍ لم يتحرّك)
  // 5.12.122: والثانية تُعرض فوراً ثم **تسأل الجهاز عن نفسها** (mwchk) ومعها
  // بصمة نصّها — فإن كان فيها شيءٌ لم تلتقطه بصمتها تجدّدت في لحظتها. وصفحات
  // التسجيل (فيها أرصدةٌ تتغيّر مع كل حركة) تُطلب من الجهاز دائماً
  var kv=known(),hf=hit&&hit.headers.get('X-MW-F'),eq=!!(hit&&kv&&hit.headers.get('X-MW-V')===kv);
  if(eq||(hit&&kv&&CUR.v===kv&&hf&&CUR.f[u.href]===hf&&hit.headers.get('X-MW-H')&&!/\/(ops|taxs|taxp)(\/|$)/.test(p))){
   var hh=bare(hit.headers);hh.set('X-MW-From','cache');
   return hit.text().then(function(t){
    if(!eq)t=t.replace(/<body([^>]*)>/,function(m){return m+'<i id="mwchk" hidden></i>';});
    return new Response(t.replace(/data-ver="[^"]*"/,'data-ver="'+kv+'"'),{status:200,headers:hh});});}
  var h2=hit&&hit.clone(),n=net(h2);e.waitUntil(n.catch(function(){}));
  if(!hit)return timed(n,25000).catch(fall);     // لا نسخة: يُنتظر الجهاز أطول
  return new Promise(function(ok){var done=false;
   var tm=setTimeout(function(){if(done)return;done=true;(Date.now()-down<60000?fall():slow(hit)).then(ok);},2000);
   n.then(function(res){if(done)return;done=true;clearTimeout(tm);ok(res);},
    function(){if(done)return;done=true;clearTimeout(tm);fall().then(ok);});});}));
});
"""


def _sw(base):
    # 5.11.22: رقم الإصدار في نصّ العامل — كل تحديثٍ للبرنامج يُثبَّت على الجوال
    # وحده (المتصفح يقارن نصّ العامل فيرى الجديد)
    import config
    ver = str(getattr(config, "APP_VERSION", "")).replace("'", "")
    from services import link_backup_ui, link_cloud, link_cloud_ui
    body = (link_backup_ui.LIB_JS + link_cloud_ui.MC_JS + _SW_JS
            + link_cloud_ui.CLOUD_JS
            + f"\nvar SWV='{ver}';\n// jadeite {ver}\n")
    return _resp(200, body, "text/javascript; charset=utf-8",
                 {"Cache-Control": "no-cache",
                  # العامل وحده يصل السحابة (الصفحات تبقى «self»)
                  "Content-Security-Policy": _SEC["Content-Security-Policy"]
                  .replace("connect-src 'self'",
                           "connect-src 'self' " + link_cloud.site()),
                  "Service-Worker-Allowed": base})


def _abs_url(base, headers):
    """الرابط الكامل كما فتحه الجهاز: https لرابط Tailscale، وإلا http."""
    h = {str(k).lower(): v for k, v in (headers or {}).items()}
    host = (h.get("x-forwarded-host") or h.get("host") or "").strip()
    proto = (h.get("x-forwarded-proto") or "").strip()
    if not proto:
        proto = "https" if host.split(":")[0].endswith(".ts.net") else "http"
    return f"{proto}://{host}{base}"


def _mobileconfig(base, headers):
    """أيقونة الرابط للآيفون والآيباد بنقرة (4.85) — ملف تعريفٍ «Web Clip».

    أبل لا تسمح لصفحةٍ بزرّ تثبيتٍ كما في كروم، لكنها تقبل ملف تعريفٍ
    يُنزَّل من الصفحة ويُثبَّت من «الإعدادات» بنقرة: فتظهر أيقونة الرابط على
    الشاشة الرئيسية وتفتحه بملء الشاشة كتطبيق. المعرّف ثابتٌ من الرابط
    نفسه، فإعادة التنزيل تستبدل الأيقونة لا تكرّرها."""
    import plistlib
    import uuid
    url = _abs_url(base, headers)
    co = _company().strip() or "دليل الموديلات"
    ident = ("local.jadeite.models."
             + hashlib.sha1(url.encode("utf-8")).hexdigest()[:12])
    clip = {"PayloadType": "com.apple.webClip.managed", "PayloadVersion": 1,
            "PayloadIdentifier": ident + ".clip",
            "PayloadUUID": str(uuid.uuid5(uuid.NAMESPACE_URL,
                                          url + "#clip")).upper(),
            "PayloadDisplayName": f"{co} — دليل الموديلات",
            "Label": co[:18], "URL": url, "IsRemovable": True,
            "FullScreen": True, "IgnoreManifestScope": True,
            "Precomposed": True}
    icon = _icon_bytes(180)
    if icon:
        clip["Icon"] = icon
    prof = {"PayloadContent": [clip], "PayloadType": "Configuration",
            "PayloadVersion": 1, "PayloadIdentifier": ident,
            "PayloadUUID": str(uuid.uuid5(uuid.NAMESPACE_URL, url)).upper(),
            "PayloadDisplayName": f"{co} — رابط المدير",
            "PayloadDescription": "أيقونة رابط المدير على الشاشة الرئيسية"
                                  " — تفتحه بنقرة كتطبيق.",
            "PayloadOrganization": co, "PayloadRemovalDisallowed": False}
    body = plistlib.dumps(prof, fmt=plistlib.FMT_XML)
    return _resp(200, body, "application/x-apple-aspen-config",
                 {"Content-Disposition":
                  'attachment; filename="models.mobileconfig"',
                  "Cache-Control": "no-store"})


def _shortcut(base, headers):
    """ملف اختصارٍ لسطح المكتب (Windows .url) يفتح الرابط في المتصفح."""
    url = _abs_url(base, headers)
    body = f"[InternetShortcut]\r\nURL={url}\r\n".encode("utf-8")
    name = quote("دليل الموديلات.url")
    return _resp(200, body, "application/internet-shortcut",
                 {"Content-Disposition":
                  f"attachment; filename=\"models.url\"; filename*=UTF-8''{name}",
                  "Cache-Control": "no-store"})


def _install_head(base):
    """وسوم التثبيت في رأس كل صفحة."""
    b = _e(base)
    return (f'<link rel="manifest" href="{b}/manifest.webmanifest">'
            f'<link rel="icon" href="{b}/icon.png">'
            f'<link rel="apple-touch-icon" sizes="180x180"'
            f' href="{b}/icon-180.png">'
            '<meta name="mobile-web-app-capable" content="yes">'
            '<meta name="apple-mobile-web-app-capable" content="yes">'
            '<meta name="apple-mobile-web-app-title" content="الدليل">'
            '<meta name="theme-color" content="#2b2723">')


_NO_SAVE = {"X-MW-Offline": "no"}

# 5.11.12: قوائم النسخة على الجوال (الصفحات · الفهرس · الأطقم) تُحسب مرةً
# لكل بصمة بيانات — جوالان أو ثلاثة يسألون معاً فلا يُعاد الاستعلام الثقيل،
# ولا تتغيّر النتيجة إلا إذا تغيّرت البيانات نفسها
_MEMO = {}
_MEMO_LOCK = threading.Lock()
_MEMO_BUSY = {}                   # نوعٌ يُحسب الآن: من يسأله معاً ينتظر ناتجه


def _memo(kind, key, fn):
    """نتيجة fn() محفوظةً بمفتاحها (القاعدة + البصمة) — آخر نتيجةٍ لكل نوع."""
    import config
    k = (str(config.DB_PATH), key)
    with _MEMO_LOCK:
        hit = _MEMO.get(kind)
        if hit and hit[0] == k:
            return hit[1]
        one = _MEMO_BUSY.setdefault(kind, threading.Lock())
    with one:                     # 5.12.122: جوالان معاً — يُحسب مرةً لا مرتين
        with _MEMO_LOCK:
            hit = _MEMO.get(kind)
            if hit and hit[0] == k:
                return hit[1]
        val = fn()
        with _MEMO_LOCK:
            _MEMO[kind] = (k, val)
        return val


# 5.12.122: بصمة البيانات **قبل** قراءة الصفحة. كانت الصفحة تحمل البصمة وقتَ
# كتابتها لا وقتَ قراءة أرقامها: فإن حفظ البرنامج شيئاً بينهما حملت بصمةَ
# الجديد وأرقامَ القديم — فلا تعلم أنها قديمة ولا تتجدّد حتى الحركة التالية
_AT = threading.local()


def page_version():
    """بصمة البيانات التي تُرسم عليها صفحةُ هذا الطلب."""
    return getattr(_AT, "v", None) or data_version()


def data_version():
    """بصمة بيانات المصنع الآن (5.11.5) — تتغيّر مع كل حفظٍ في القاعدة.

    من تاريخ ملفّ القاعدة وملف سجلّها (WAL) وحجميهما: قراءةٌ للقرص بلا
    استعلام، فسؤال الجوال كل دقيقة لا يكلّف الجهاز شيئاً."""
    import config
    from pathlib import Path
    from services import link_fp
    p = Path(str(config.DB_PATH))
    # 5.11.13: واليوم نفسه — صفحات «اليوم» و«الشهر» تتجدّد بعد منتصف الليل
    # 5.11.22: وإصدار البرنامج — تحديث الجهاز يجدّد نسخة الجوال كلها
    # 5.12.122: وعدّاد الحفظ في القاعدة نفسها، والصور — لا يفوت حفظٌ
    parts = [time.strftime("%Y-%m-%d"),
             str(getattr(config, "APP_VERSION", ""))] + link_fp.stamp(p)
    # 5.12.95: وبعد النقطة سنةُ القاعدة — يعرف بها الجوال أن كل ما حُفظ عنده من
    # سنةٍ أخرى فيجدّده فوراً، لا بعد مهلة كل صفحة
    year = p.parent.name if p.parent.parent.name == "years" else "main"
    return hashlib.sha1("|".join(parts).encode()).hexdigest()[:16] + "." + year


def _mark_offline(r, rest, query, headers=None, csrf=""):
    """يعلّم ما لا يُحفظ على جوال المدير: المقفل برمز · صفحات الرموز.

    5.12.4: لوحةٌ مقفلة فُتحت على هذا الجوال برمزها **تُحفظ** ومعها متى
    ينتهي فتحها (`X-MW-Lock` · `X-MW-Until`) — فتُفتح والجهاز مطفأ حتى ذلك
    الوقت، ثم يعرض الجوال «هذه اللوحة مقفلة» بدلها."""
    try:
        if r.get("code") == 200 and not r.get("headers", {}).get(
                "X-MW-Offline"):
            from database.database import db
            from services import manager_web
            with db(readonly=True) as conn:
                until = manager_web.ops_unlock_until(
                    conn, headers or {}, csrf) if headers else 0
                ok, key = manager_web.offline_rule(conn, rest, query,
                                                   until > 0)
            h = r.setdefault("headers", {})
            if not ok:
                h["X-MW-Offline"] = "no"
            elif key:
                h["X-MW-Lock"] = key
                h["X-MW-Until"] = str(int(until) * 1000)
    except Exception:                            # noqa: BLE001
        r.setdefault("headers", {})["X-MW-Offline"] = "no"
    return r


# 5.11.13: «حدث شيءٌ جديد؟» — يبقى سؤال الجوال معلّقاً حتى يتغيّر شيءٌ في
# قاعدة المصنع (أو تمضي LONGPOLL ثانية) فيصله الجديد خلال أقلّ من ثانية،
# بلا سحابة ولا اتصالٍ دائمٍ خاص. وحدٌّ لعدد المنتظرين معاً رفقاً بالجهاز
LONGPOLL = 25
_WAITERS = threading.BoundedSemaphore(24)
# وحزمة صفحاتٍ في طلبٍ واحد — يُنزَّل الرابط كله على الجوال بطلباتٍ قليلة
PACK_MAX = 30
PACK_SECONDS = 12
PACK_REST = 0.03          # ثانيةٌ تُترك للبرنامج بين صفحتين في الحزمة
# 5.12.130: الجوال يطلب أربع حزمٍ معاً (وجوالان ثمانياً) — وبايثون يحسب
# واحدةً في اللحظة على كل حال، فكثرتها لا تُسرّع شيئاً وتُطيل دور الشاشة
_PAGE_GATE = threading.BoundedSemaphore(2)


def _follow_year():
    """طلبٌ ينتظر والبرنامج انتقل إلى سنةٍ أخرى: ينتقل معه في لحظته."""
    try:
        from services import tenant_db, year_db
        if getattr(tenant_db._tl, "pinned", False):
            y = year_db.link_year()
            if y != tenant_db.effective_year():
                tenant_db.pin_thread_year(y)
    except Exception:                            # noqa: BLE001
        pass


def _wait_change(w):
    """ينتظر حتى تختلف بصمة البيانات عن w (أو تمضي المهلة) — ويردّها."""
    v = data_version()
    if not w or w != v or not _WAITERS.acquire(blocking=False):
        return v
    try:
        tick = threading.Event()
        end = time.monotonic() + LONGPOLL
        while time.monotonic() < end:
            tick.wait(0.35)
            _follow_year()
            v = data_version()
            if v != w:
                break
    finally:
        _WAITERS.release()
    return v


def _pack(want, base, token, headers, have=None):
    """صفحاتٌ كثيرة في ردٍّ واحد: [{u, s, c, h, b|b64}] — كما يردّها الرابط
    لكل صفحةٍ وحدها تماماً (المعالج نفسه بالرمز والدخول نفسيهما).

    `have` (5.12.122): بصمات ما عند الجوال — وما لم يتغيّر نصّه يُردّ «304»."""
    have = have if isinstance(have, dict) else {}
    import base64
    from urllib.parse import unquote, urlsplit
    from services import ui_watchdog
    v0, out, t0 = data_version(), [], time.monotonic()
    for u in list(want or [])[:PACK_MAX]:
        if out and time.monotonic() - t0 > PACK_SECONDS:
            break                    # الباقي في الحزمة التالية
        if out:
            # 5.12.113: الجوال يحفظ مئات الصفحات في الخلفية — يُترك بين
            # كل صفحتين نفَسٌ للبرنامج فلا يثقل على من يعمل عليه
            time.sleep(PACK_REST)
            ui_watchdog.give_way(2.0)
        u = str(u)
        sp = urlsplit(u)
        ps = [unquote(x) for x in sp.path.split("/") if x]
        if ps[:2] != [PREFIX, token] or ps[2:4] == ["offline", "pack"]:
            out.append({"u": u, "s": 404})
            continue
        q = {k: x[-1] for k, x in parse_qs(sp.query).items()}
        mine = _PAGE_GATE.acquire(timeout=15)    # ولا يعلق أبداً
        try:
            v1 = data_version()
            r = _hashed(_handle("GET", ps[1:], q, headers, None), v1,
                        str(have.get(u) or ""))
        except Exception:                        # noqa: BLE001
            out.append({"u": u, "s": 500})
            continue
        finally:
            if mine:
                _PAGE_GATE.release()
        if r.get("file"):
            out.append({"u": u, "s": 0})         # تُطلب وحدها
            continue
        h = dict(r.get("headers") or {})
        ct = r.get("ctype", "text/html; charset=utf-8")
        if h.get("X-MW-Same"):
            out.append({"u": u, "s": 304, "h": h})
            continue
        it = {"u": u, "s": r.get("code", 200), "c": ct, "h": h}
        b = r.get("body", b"")
        if isinstance(b, bytes):
            if ct.startswith(("text/", "application/json")):
                it["b"] = b.decode("utf-8", "replace")
            else:
                it["b64"] = base64.b64encode(b).decode("ascii")
        else:
            it["b"] = str(b)
        out.append(it)
    return json.dumps({"v": v0, "p": out}, ensure_ascii=False)


_LOCATED = {}                     # رمز الرابط ← المصنع (ذاكرة دقيقة)


def _locate_tenant(token):
    """5.11.22: الرابط يجد مصنعه بنفسه — أي قاعدة مصنعٍ على هذا الجهاز فيها
    رمزه (وإن لم يكن آخرَ من دخل، أو ضاع ملفّ «آخر مصنع»). يعيد معرّفه."""
    import sqlite3
    from pathlib import Path
    import config
    from services import tenant_db
    tok = str(token or "").strip()
    if len(tok) < 8:
        return None
    hit = _LOCATED.get(tok)
    if hit and time.monotonic() - hit[1] < 60:
        return hit[0]
    # 5.12.139: رموزٌ وهمية من ماسحٍ على الإنترنت لا تفتح القواعد كل مرة، ولا
    # تتراكم في الذاكرة: عشرون بحثاً في الدقيقة تكفي أي جوالٍ حقيقي
    now = time.monotonic()
    for k in [k for k, x in list(_LOCATED.items()) if now - x[1] >= 60]:
        _LOCATED.pop(k, None)
    if len(_LOCATED) >= 20:
        return None
    found = None
    try:
        dbs = tenant_db.list_tenant_dbs(config.BASE_DIR)
    except Exception:
        dbs = []
    # 5.12.95: وقواعد سنواته المستقلة — رمزٌ غُيّر في 2027 ليس في الرئيسية
    paths = [(t["tenant_id"], p) for t in dbs for p in
             [Path(str(t["path"]))] + sorted(Path(str(t["path"])).parent.glob(
                 "years/*/" + Path(str(t["path"])).name))]
    for tid, path in paths:
        try:
            c = sqlite3.connect(path.resolve().as_uri() + "?mode=ro",
                                uri=True, timeout=3)
            try:
                r = c.execute("SELECT value FROM app_settings WHERE key=?",
                              (K_TOKEN,)).fetchone()
            finally:
                c.close()
            if r and r[0] and hmac.compare_digest(str(r[0]).strip(), tok):
                found = tid
                break
        except Exception:
            continue
    _LOCATED[tok] = (found, time.monotonic())
    return found


def handle(method, parts, query, headers, body):
    """`_route`، ومعه بابٌ إلى النسخ المحفوظة على الجوال إن أُوقف الرابط أو
    تغيّر (5.12.121) — ولو أُزيل عامل الرابط من المتصفح أو كان بلا https."""
    if list(parts) == ["up"] and method == "GET":
        # 5.12.135: «هل جهاز البرنامج يعمل؟» — تسأله صفحة الرابط الدائم
        return _resp(200, '{"ok":1}', "application/json",
                     {"Cache-Control": "no-store",
                      "Access-Control-Allow-Origin": "*"})
    try:
        r = _route(method, parts, query, headers, body)
    except (OverflowError, UnicodeEncodeError):   # عنوانٌ مكتوبٌ باليد
        return _resp(404, "غير موجود")
    try:
        h = r.get("headers") or {}
        b = r.get("body")
        if method == "GET" and (h.get("X-MW-Gone") or h.get("X-MW-Blocked")) \
                and isinstance(b, str) and b.endswith("</body></html>"):
            from services import link_backup_ui
            r["body"] = b[:-14] + link_backup_ui.rescue() + "</body></html>"
    except Exception:                            # noqa: BLE001
        pass
    return r


def _route(method, parts, query, headers, body):
    """معالج `/m/<رمز>/…` — يستدعيه `photo_server` في خيط الطلب.

    5.11.22: لم يجد الرابط رمزه في القاعدة المفتوحة (مصنعٌ آخر دخل · ضاع ملفّ
    آخر مصنع · قاعدةٌ لم تُعرف بعد)؟ يبحث عنه في قواعد المصانع على الجهاز
    ويعمل عليها — بدل «جارٍ الاتصال…» بلا نهاية والجهاز يعمل."""
    r = _handle_v(method, parts, query, headers, body)
    try:
        h = r.get("headers") or {}
        if parts and (h.get("X-MW-Wait") == "1" or h.get("X-MW-Gone") == "1"):
            from services import tenant_db, year_db
            tid = _locate_tenant(parts[0])
            if tid and tid != tenant_db.active_tenant():
                # 5.12.4: يُعاد تثبيت الخيط كما كان بعد الطلب — فلا يبقى
                # خيطٌ يُنادي المعالج (غير خيط الطلب) على قاعدة مصنعٍ آخر
                tl = tenant_db._tl
                prev = (getattr(tl, "tpinned", False), getattr(tl, "tenant", None),
                        getattr(tl, "pinned", False), getattr(tl, "year", None))
                try:
                    tenant_db.pin_thread_tenant(tid)
                    tenant_db.pin_thread_year(None)
                    tenant_db.pin_thread_year(year_db.link_year())
                    tenant_db.remember_link_tenant(tid)
                    r = _handle_v(method, parts, query, headers, body)
                finally:
                    tl.tpinned, tl.tenant, tl.pinned, tl.year = prev
    except Exception:                            # noqa: BLE001
        pass
    return r


def _handle_v(method, parts, query, headers, body):
    """المعالج مع بصمة البيانات على كل صفحة.

    5.11.13: كل صفحةٍ تحمل بصمة البيانات التي رُسمت عليها (X-MW-V) — فيعرف
    الجوال أن نسخته المحفوظة هي آخر ما في الجهاز فيعرضها فوراً.

    5.12.122: وبصمة نصّها (X-MW-H). من عنده النسخة نفسها (يرسل بصمتها) يُردّ
    عليه «كما هي» بلا نصّها: يُسأل الجهاز عند كل فتحٍ بلا كلفة تنزيل."""
    v0 = data_version()
    r = _handle(method, parts, query, headers, body)
    if method != "GET":
        return r
    return _hashed(r, v0, _hdr(headers, "X-MW-H"))


def _hdr(headers, name):
    try:
        return str(headers.get(name) or headers.get(name.lower()) or "")
    except Exception:                            # noqa: BLE001
        return ""


def _hashed(r, v0, mine=""):
    """يضع على الصفحة بصمتيها — ويُفرغ نصّها إن كان عند الجوال كما هو."""
    try:
        if r.get("code") == 200 and not r.get("file") and str(
                r.get("ctype", "text/html")).startswith("text/html"):
            from services import link_fp
            h = r.setdefault("headers", {})
            h.setdefault("X-MW-V", v0)
            h.setdefault("X-MW-T", link_fp.clock())
            if "X-MW-H" not in h:
                h["X-MW-H"] = link_fp.body_hash(r.get("body") or "")
                r["body"] = link_fp.tagged(r.get("body") or "", h["X-MW-H"])
            if mine and mine == h["X-MW-H"] and h.get("X-MW-Offline") != "no":
                h["X-MW-Same"] = "1"
                r["body"] = ""
    except Exception:                            # noqa: BLE001
        pass
    return r


def _handle(method, parts, query, headers, body):
    """صفحةٌ تُطلب والبرنامج يحفظ في اللحظة نفسها تُعاد وحدها (5.12.94) —
    والإرسال (POST) لا يُعاد هنا: له رقمه الفريد وردّه في `_guarded`."""
    import sqlite3
    from database.database import is_busy
    for n in range(4):
        try:
            _AT.v = data_version()
            return _handle_once(method, parts, query, headers, body)
        except sqlite3.OperationalError as e:
            if method != "GET" or n == 3 or not is_busy(e):
                raise
            time.sleep(0.15 * (n + 1))
        finally:
            _AT.v = None


def _handle_once(method, parts, query, headers, body):
    from database.database import db
    if not parts:
        return _resp(404, _GONE)
    with db(readonly=True) as conn:
        token = _get(conn, K_TOKEN).strip()
        enabled = _get(conn, K_ENABLED, "0") == "1"
        secret = _get(conn, K_SECRET).strip()
        pin_hash = _get(conn, K_PIN).strip()
    if not (token and secret):
        # 5.11.10: لا رابط في هذه القاعدة (لم تُعرف قاعدة المصنع بعد) — ليس
        # «أُلغي»: ردٌّ بلا علامة الجهاز، فيعرض الجوال نسخته المحفوظة ولا يمسحها
        return {"code": 503, "body": _WAIT, "ctype": "text/html; charset=utf-8",
                "headers": {"Cache-Control": "no-store", "Retry-After": "30",
                            "X-MW-Wait": "1"}}
    if not (enabled and hmac.compare_digest(str(parts[0]), token)):
        # 5.11.5: الرابط موقوفٌ أو تغيّر — تُمسح نسخته من جوال المدير
        return _resp(404, _GONE, headers={"X-MW-Gone": "1"})
    # 5.12.66: مصنعٌ أوقفته الإدارة أو انتهى اشتراكه — لا بيانات ولا
    # عمليات من الرابط (ولا يُمسح شيءٌ من الجوال: يعود بإعادة التفعيل)
    try:
        from services import licensing, tenant_db
        _blk = licensing.tenant_blocked(tenant_db.active_tenant())
    except Exception:
        _blk = ""
    if _blk:
        return {"code": 403, "body": _blocked_page(_blk),
                "ctype": "text/html; charset=utf-8",
                "headers": {"Cache-Control": "no-store", "X-MW-Blocked": _blk}}
    base = f"/{PREFIX}/{token}"
    # «/m/<رمز>/» بشرطةٍ في آخره (اختصارٌ أو مفضّلةٌ تُضيفها) هو الصفحة
    # نفسها — كانت تُرفض «غير موجودة» (4.82)
    rest = [p for p in parts[1:] if p != ""]
    # ملفات التثبيت بلا دخول: لا تكشف شيئاً لا يعرفه حامل الرابط
    if rest == ["manifest.webmanifest"]:
        return _resp(200, _manifest(base), "application/manifest+json",
                     {"Cache-Control": "no-cache"})
    if rest in (["icon.png"], ["icon-512.png"]):
        return _icon(512)
    if rest == ["icon-192.png"]:
        return _icon(192)
    if rest == ["icon-180.png"]:
        return _icon(180)
    if rest == ["ios.mobileconfig"]:
        return _mobileconfig(base, headers)
    if rest == ["sw.js"]:
        return _sw(base)
    if len(rest) == 2 and rest[0] == "font":
        # 5.12.5: خطّ المستندات — ملفٌّ ثابت يُحفظ على الجوال مرةً
        from services import print_fonts as _pf
        fb = _pf.font_bytes(rest[1])
        if fb is None:
            return _resp(404, b"", "text/plain")
        return _resp(200, fb, "font/ttf",
                     {"Cache-Control": "public, max-age=31536000, immutable"})
    if rest == ["shortcut.url"]:
        return _shortcut(base, headers)
    authed = (not pin_hash) or hmac.compare_digest(
        _cookies(headers).get(COOKIE, ""),
        _cookie_value(token, secret, pin_hash))

    if rest[:1] == ["login"] and method == "POST":
        if not pin_hash:
            return _resp(303, "", headers={"Location": base})
        if _locked():
            return _resp(429, login_page(base, _lock_text()),
                         headers=_NO_SAVE)
        form = parse_qs((body or b"").decode("utf-8", "replace"))
        pin = (form.get("pin") or [""])[-1].strip()
        if not _pin_ok(pin_hash, pin):
            _fail()
            return _resp(401, login_page(base, "الرمز غير صحيح"),
                         headers=_NO_SAVE)
        ck = (f"{COOKIE}={_cookie_value(token, secret, pin_hash)}; "
              f"Path={base}; Max-Age={COOKIE_DAYS * 86400}; HttpOnly;"
              " SameSite=Lax")
        return _resp(303, "", headers={"Location": base, "Set-Cookie": ck})
    if rest[:1] == ["logout"]:
        ck = f"{COOKIE}=; Path={base}; Max-Age=0; HttpOnly; SameSite=Lax"
        return _resp(303, "", headers={"Location": base, "Set-Cookie": ck})
    if not authed:
        if rest[:1] == ["img"]:
            return _resp(401, b"", "text/plain")
        return _resp(200, login_page(base), headers=_NO_SAVE)
    # 5.12.28: التحديث في الخلفية — مفتاح الرابط العام، وتسجيل الجوال وإلغاؤه
    if rest[:1] == ["push"] and len(rest) == 2:
        from services import link_push as _lp
        hdr = {"Cache-Control": "no-store", "X-MW-Offline": "no"}
        try:
            if rest[1] == "key" and method == "GET":
                with db() as conn:
                    k = _lp.public_key(conn)
                return _resp(200, json.dumps({"k": k}), "application/json",
                             hdr)
            if rest[1] in ("sub", "unsub") and method == "POST":
                j = json.loads((body or b"{}").decode("utf-8") or "{}")
                with db() as conn:
                    if rest[1] == "sub":
                        _lp.add(conn, j, (headers.get("User-Agent")
                                          if headers is not None else ""))
                    else:
                        _lp.remove(conn, str(j.get("endpoint") or ""))
                # 5.12.29: معرّف الجوال — يرسله مع «هل تغيّر شيء؟» فلا يُطرق
                # ورابطه مفتوح
                return _resp(200, json.dumps({
                    "ok": True, "id": _lp.sub_id(j.get("endpoint"))}),
                    "application/json", hdr)
        except Exception as e:                   # noqa: BLE001
            return _resp(400, json.dumps({"ok": False, "error": str(e)},
                                         ensure_ascii=False),
                         "application/json", hdr)
        return _resp(404, b"", "text/plain", hdr)
    # 5.11.5: «هل تغيّر شيء؟» — يسأل جوال المدير كل دقيقة (بصمةٌ صغيرة)
    if rest == ["bye"] and method == "POST":
        # 5.12.29: أُغلق الرابط على الجوال — تعود الطرقات إليه فوراً
        from services import link_push as _lp
        _lp.left(query.get("p"))
        return _resp(204, b"", "text/plain", {"Cache-Control": "no-store"})
    if rest == ["ver"] and method == "GET":
        if query.get("p"):
            from services import link_push as _lp
            _lp.seen(query.get("p"))         # 5.12.29: رابطه مفتوح الآن
        v = _wait_change(str(query.get("w") or ""))
        return _resp(200, json.dumps({"v": v, "a": _version(),
                                      "t": time.strftime("%Y-%m-%d %H:%M")}),
                     "application/json", {"Cache-Control": "no-store"})
    if rest == ["offline", "pack"] and method == "POST":
        have = None
        try:
            j = json.loads((body or b"{}").decode("utf-8"))
            want, have = j.get("u"), j.get("h")
        except Exception:                        # noqa: BLE001
            want = []
        return _resp(200, _pack(want if isinstance(want, list) else [],
                                base, token, headers, have),
                     "application/json", {"Cache-Control": "no-store"})
    if rest[:1] == ["offline"] and len(rest) == 2 and method == "GET" \
            and rest[1] in ("index", "wo", "list", "tax"):
        from services import manager_web as _mwo
        what, v = rest[1], data_version()
        # 5.12.4: جوالٌ فتح اللوحات المقفلة برمزها يحفظها كذلك (حتى ينتهي فتحها)
        with db(readonly=True) as conn:
            unl = _mwo.ops_unlock_until(conn, headers,
                                        _csrf(token, secret)) > 0
            tax_ok = _mwo.ops_enabled(conn) and (
                unl or not _mwo.panel_locked(conn, "tax"))

        def build():
            with db(readonly=True) as conn:
                if what == "index":
                    x = _mwo.offline_index(conn)
                elif what == "wo":
                    x = _mwo.offline_wo(conn, v)
                elif what == "tax":
                    from services import tax_web as _tw
                    x = _tw.offline_data(conn) if tax_ok else {}
                else:
                    from services import link_cloud as _lc
                    # 5.12.135: ومفتاح النسخة السحابية لمن دخل الرابط
                    x = {"v": v, "cloud": _lc.phone_config(conn),
                         "pages": _mwo.offline_list(conn, base, unl, v)}
            return json.dumps(x, ensure_ascii=False).encode("utf-8")
        return _resp(200, _memo(what, (base, v, unl, tax_ok), build),
                     "application/json",
                     {"Cache-Control": "no-store", "X-MW-V": v})
    # 5.12.121: النسخة الاحتياطية للجوال الذي فتح لوحتها (`link_backup`)
    if rest[:1] == ["backup"] and len(rest) > 1:
        if method != "GET":
            return _resp(405, "", headers={"X-MW-Offline": "no"})
        from services import link_backup
        return link_backup.api(rest[1:], query, headers,
                               _csrf(token, secret))
    # 5.6.0: الهيكل الجديد — الرئيسية والصناديق وحركة المصنع وكشف الحساب
    # وتسجيل العمليات (`services.manager_web`)
    from services import manager_web
    if manager_web.handles(rest, query):
        return _mark_offline(manager_web.sec_exit(
            manager_web.route(method, rest, query, headers, body, base,
                              _csrf(token, secret), bool(pin_hash)),
            method, rest, headers, base), rest, query, headers,
            _csrf(token, secret))
    # 5.10: البحث بالصورة في الدليل (`services.vision_search`)
    if rest[:1] == ["vis"]:
        from services import vision_search
        return vision_search.route(method, rest[1:], query, headers, body,
                                   base, _csrf(token, secret))
    if method != "GET":
        return _resp(405, _GONE)
    if rest[:1] == ["img"] and len(rest) == 2:
        return _image(rest[1], query.get("full") == "1", query.get("v"),
                      headers)
    if rest == ["imgver"]:
        return _resp(200, json.dumps(_img_versions()), "application/json",
                     {"Cache-Control": "no-store"})
    if rest:
        return _resp(404, _GONE)
    with db(readonly=True) as conn:
        # 5.8.6: اللوحة التي قفلها المدير (الدليل · الوارد · العملاء · الأرباح)
        gate = manager_web.tab_gate(conn, str(query.get("tab") or "guide"),
                                    headers, _csrf(token, secret), base)
        if gate is not None:
            return gate
        return _mark_offline(manager_web.sec_exit(
            _resp(200, page_html(conn, query, base)),
            method, ["guide"], headers, base), rest, query, headers,
            _csrf(token, secret))


def _ver_of(path):
    """إصدار الصورة من تاريخ ملفها وحجمه — يتغيّر متى استُبدلت أو عولجت."""
    from models.models_catalog import file_stamp
    try:
        st = os.stat(path)
    except OSError:
        return ""
    return f"{file_stamp(st):x}-{st.st_size:x}"


def _vkey(model):
    """مفتاح صورة الموديل في `_img_versions` — بلا فرقٍ بين الحروف
    الكبيرة والصغيرة كملفات ويندوز (A12 وa12 ملفٌ واحد هناك)."""
    from models.models_catalog import _safe_name
    return _safe_name(model).casefold()


def _img_versions():
    """{مفتاح الصورة: إصدارها} لكل صور الدليل — بقراءة المجلد مرةً واحدة.

    **لماذا**: كان رابط الصورة ثابتاً والجوال يحتفظ بها عشر دقائق، فإن
    استُبدلت صورة موديلٍ بقي الجوال يعرض القديمة. الآن الإصدار جزءٌ من
    الرابط (`?v=`) — صورةٌ جديدة = رابطٌ جديد، فتظهر فوراً. وإن تعدّد
    للموديل ملفان فالأحدث — كما يختار `image_path` تماماً.
    """
    from models import models_catalog as mc
    out, newest = {}, {}
    try:
        for f in mc.images_dir().iterdir():
            if f.suffix.lower() in mc.IMAGE_EXTS:
                try:
                    st = f.stat()
                except OSError:
                    continue
                k = f.stem.casefold()
                t = mc.file_stamp(st)
                if t > newest.get(k, -1):
                    newest[k] = t
                    out[k] = f"{t:x}-{st.st_size:x}"
    except Exception:
        pass
    return out


def _img_url(base, model, ver, full=False):
    q = (["full=1"] if full else []) + ([f"v={ver}"] if ver else [])
    return (f"{base}/img/{quote(str(model), safe='')}"
            + ("?" + "&".join(q) if q else ""))


def _find_ci(model_no):
    """صورة الموديل بلا فرقٍ بين الحروف الكبيرة والصغيرة — كما تراها
    الصفحة (`_vkey`)، على أي نظام ملفات. يُستدعى عند تعذّر المطابقة
    التامة وحدها."""
    from models import models_catalog as mc
    key, best, best_t = _vkey(model_no), None, -1
    try:
        for f in mc.images_dir().iterdir():
            if f.suffix.lower() in mc.IMAGE_EXTS \
                    and f.stem.casefold() == key:
                t = mc.file_stamp(f.stat())
                if t > best_t:
                    best, best_t = f, t
    except OSError:
        return None
    return best


def _image(model_no, full, v=None, headers=None):
    from models import models_catalog as mc
    try:
        p = mc.image_path(model_no) or _find_ci(model_no)
    except Exception:
        p = None
    if p is None:
        return _resp(404, b"", "text/plain")
    ver = _ver_of(p)
    # 5.11.17: WebP لمن يقبلها (كل متصفحٍ حديث) — الصورة نفسها بثلثي الحجم
    accept = str((headers.get("Accept") if headers is not None else "")
                 or "")
    webp = "image/webp" in accept
    etag = f'"{ver}-{"f" if full else "t"}{"w" if webp else ""}"'
    # برابطٍ يحمل الإصدار الحالي: تُحفظ في الجوال طويلاً (لن تتغيّر تحت
    # هذا الرابط أبداً). وبلا إصدار أو بإصدارٍ قديم: يُسأل الجهاز كل مرة
    cache = ("private, max-age=31536000, immutable" if v and v == ver
             else "private, no-cache")
    inm = (headers.get("If-None-Match") if headers is not None else "") or ""
    if etag in inm:
        return _resp(304, b"", "image/jpeg",
                     {"Cache-Control": cache, "ETag": etag, "Vary": "Accept"})
    width = FULL_W if full else THUMB_W
    data, ctype = thumb(p, width)
    if not data:
        return _resp(404, b"", "text/plain")
    if webp:
        w = thumb_webp(p, width)
        if w:
            data, ctype = w, "image/webp"
    return _resp(200, data, ctype, {"Cache-Control": cache, "ETag": etag,
                                    "Vary": "Accept"})


def warm_async():
    """يجهّز مصغّرات الدليل في الخلفية بترتيب الصفحة (4.66).

    أول فتحٍ للرابط بعد تشغيل البرنامج كان يصغّر كل الصور لحظتها فيبطؤ
    بعضها حتى يتعثّر. والتجهيز يقف قبل امتلاء ذاكرة المصغّرات فلا يطرد
    بعضُه بعضاً.
    """
    with _lock:
        if _warming[0]:
            return
        _warming[0] = True

    def run():
        try:
            from models import models_catalog as mc
            from services import ui_watchdog
            files = sorted((f for f in mc.images_dir().iterdir()
                            if f.suffix.lower() in mc.IMAGE_EXTS),
                           key=lambda f: mc.model_key(f.stem))
            # 5.11.17: المعاينات الضبابية أولاً (صغيرةٌ سريعة) — فتظهر في كل
            # بطاقةٍ من أول فتحٍ للدليل
            try:
                vers = _img_versions()
                for f in files:
                    blur_uri(f.stem, vers.get(f.stem.casefold()))
                    ui_watchdog.give_way()
            except Exception:
                pass
            for w in (THUMB_W, PRINT_W):
                for f in files:
                    with _lock:
                        full = _thumb_bytes[0] > CACHE_CAP * 0.85
                    if full and w == THUMB_W:
                        break
                    if full:
                        # الذاكرة امتلأت: نسخة الطباعة تُحفظ على القرص وحده
                        _disk_only(f, w)
                    else:
                        thumb(f, w)
                    time.sleep(WARM_PAUSE)
                    ui_watchdog.give_way()
        except Exception:
            pass
        finally:
            with _lock:
                _warming[0] = False
    threading.Thread(target=run, daemon=True,
                     name="models-web-warm").start()


def _disk_only(path, width):
    """يجهّز المصغّرة على القرص دون إبقائها في الذاكرة."""
    try:
        st = os.stat(path)
        from models.models_catalog import file_stamp
        key = (str(path), file_stamp(st), st.st_size, int(width))
        disk = _disk_path(key)
        if disk is None or disk.exists():
            return
        with _gen:
            _make_thumb(path, width, key)
        with _lock:
            hit = _thumbs.pop(key, None)
            if hit is not None:
                _thumb_bytes[0] -= len(hit[0])
    except Exception:
        pass


def thumb(path, width):
    """الصورة مصغّرةً ومضغوطة (JPEG) — من الذاكرة إن سبق تصغيرها."""
    try:
        st = os.stat(path)
    except OSError:
        return b"", ""
    from models.models_catalog import file_stamp
    key = (str(path), file_stamp(st), st.st_size, int(width))
    with _lock:
        hit = _thumbs.get(key)
        if hit is not None:
            _thumbs.move_to_end(key)
            return hit
    with _gen:
        with _lock:                  # صغّرها خيطٌ آخر وهذا ينتظر دوره؟
            hit = _thumbs.get(key)
        if hit is not None:
            return hit
        return _make_thumb(path, width, key)


def _disk_path(key, ext="jpg"):
    """ملف المصغّرة على القرص (4.79): تُصغَّر الصورة مرةً واحدة لا في كل
    تشغيل — فلا يعود التجهيز الخلفي يزاحم الواجهة بعد أول مرة."""
    try:
        from services.tenant_db import shared_dir
        d = shared_dir() / "cache" / "thumbs"
        d.mkdir(parents=True, exist_ok=True)
        h = hashlib.sha1("|".join(map(str, key)).encode("utf-8")).hexdigest()
        return d / f"{h}.{ext}"
    except Exception:
        return None


# ── 5.11.17: صورٌ أخفّ (WebP) ومعاينةٌ ضبابية فورية لكل صورة ─────────
def _reencode(data, fmt, quality, box=None):
    """يعيد ترميز صورةٍ (مصغّرة JPEG) بصيغةٍ أخرى — وبحجمٍ أصغر إن طُلب
    `box` (عرض أقصى). Pillow إن وُجدت (خارج قفل بايثون)، وإلا QImage."""
    try:
        import io
        from PIL import Image
        im = Image.open(io.BytesIO(data))
        if box and im.format == "JPEG":
            im.draft("RGB", (box, box))
        im.load()
        im = im.convert("RGB")
        if box and (im.width > box or im.height > box):
            im.thumbnail((box, box), Image.BILINEAR)
        out = io.BytesIO()
        im.save(out, fmt.upper(), quality=quality, method=4) \
            if fmt.lower() == "webp" else im.save(out, fmt.upper(),
                                                   quality=quality)
        return out.getvalue()
    except Exception:
        pass
    try:
        from PyQt5.QtCore import QBuffer, QByteArray, Qt
        from PyQt5.QtGui import QImage
        img = QImage()
        if not img.loadFromData(data):
            return None
        if box and (img.width() > box or img.height() > box):
            img = img.scaled(box, box, Qt.KeepAspectRatio,
                             Qt.SmoothTransformation)
        ba = QByteArray()
        buf = QBuffer(ba)
        buf.open(QBuffer.WriteOnly)
        ok = img.save(buf, fmt.upper(), quality)
        buf.close()
        return bytes(ba) if ok else None
    except Exception:
        return None


def thumb_webp(path, width):
    """المصغّرة نفسها بصيغة WebP (أصغر بنحو الثلث) — أو None فتُرسل JPEG.
    تُحفظ في الذاكرة وعلى القرص كالمصغّرة."""
    data, ctype = thumb(path, width)
    if not data or ctype != "image/jpeg":
        return None
    try:
        st = os.stat(path)
    except OSError:
        return None
    from models.models_catalog import file_stamp
    key = (str(path), file_stamp(st), st.st_size, int(width), "webp")
    with _lock:
        hit = _thumbs.get(key)
        if hit is not None:
            _thumbs.move_to_end(key)
            return hit[0] or None
    disk = _disk_path(key, "webp")
    w = None
    try:
        if disk is not None and disk.is_file():
            w = _whole(disk.read_bytes())
    except OSError:
        w = None
    if w is None:
        w = _reencode(data, "webp", 80)
        if w and len(w) < len(data):
            _save_disk(disk, w)
        else:
            w = b""                  # لا فائدة (أو لا مُرمِّز): JPEG
    _keep(key, (w or b"", "image/webp"))
    return w or None


_BLUR = {}                       # "مفتاح|إصدار" ← data:image/webp;base64,…
_BLUR_STATE = {"loaded": False, "busy": False, "queue": [], "dirty": 0}


def _blur_file():
    try:
        from services.tenant_db import shared_dir
        d = shared_dir() / "cache"
        d.mkdir(parents=True, exist_ok=True)
        return d / "blur.json"
    except Exception:
        return None


def _blur_load():
    # 5.12.71: المعاينات لكل مصنعٍ وحده — إن تبدّل المصنع في التشغيل نفسه
    # (خروجٌ ثم دخولٌ بحساب مصنعٍ آخر) أُسقط ما في الذاكرة وقُرئ ملفّه هو
    f = _blur_file()
    where = str(f) if f is not None else ""
    if _BLUR_STATE["loaded"] and _BLUR_STATE.get("where") == where:
        return
    _BLUR.clear()
    _BLUR_STATE["queue"] = []
    _BLUR_STATE["models"] = {}
    _BLUR_STATE["loaded"] = True
    _BLUR_STATE["where"] = where
    try:
        if f is not None and f.is_file():
            _BLUR.update(json.loads(f.read_text(encoding="utf-8")) or {})
    except Exception:
        pass


def _blur_save():
    f = _blur_file()
    if f is None:
        return
    try:
        cur = {f"{k}|{v}" for k, v in _img_versions().items()}
        with _lock:
            keep = {k: v for k, v in _BLUR.items() if k in cur}
        safefile.write_json(f, keep)
    except Exception:
        pass


def blur_uri(model, ver):
    """معاينةٌ ضبابية صغيرة جداً (نحو 200 بايت) تُكتب في الصفحة نفسها —
    تظهر في بطاقة الموديل فوراً قبل الصورة، وتبقى ظاهرةً إن تعذّرت الصورة
    (والجهاز مطفأ ولم تُحفظ بعد). ما لم يُجهَّز بعد يُجهَّز في الخلفية."""
    if not ver:
        return ""
    with _lock:
        _blur_load()
        k = f"{_vkey(model)}|{ver}"
        v = _BLUR.get(k)
        if v is None and k not in _BLUR_STATE["queue"]:
            _BLUR_STATE["queue"].append(k)
            q_model = _BLUR_STATE.setdefault("models", {})
            q_model[k] = model
    if v is None:
        _blur_kick()
    return v or ""


def _blur_kick():
    with _lock:
        if _BLUR_STATE["busy"] or not _BLUR_STATE["queue"]:
            return
        _BLUR_STATE["busy"] = True

    def run():
        import base64
        try:
            from models import models_catalog as mc
            while True:
                with _lock:
                    if not _BLUR_STATE["queue"]:
                        break
                    k = _BLUR_STATE["queue"].pop(0)
                    model = _BLUR_STATE.get("models", {}).pop(k, None)
                if model is None:
                    continue
                try:
                    p = mc.image_path(model) or _find_ci(model)
                    data, ctype = thumb(p, THUMB_W) if p else (b"", "")
                    tiny = _reencode(data, "webp", 40, box=24) if data else None
                except Exception:
                    tiny = None
                with _lock:
                    _BLUR[k] = ("data:image/webp;base64,"
                                + base64.b64encode(tiny).decode("ascii")
                                if tiny and len(tiny) < 1500 else "")
                    _BLUR_STATE["dirty"] += 1
                time.sleep(WARM_PAUSE)
        finally:
            with _lock:
                _BLUR_STATE["busy"] = False
                dirty = _BLUR_STATE["dirty"]
                _BLUR_STATE["dirty"] = 0
            if dirty:
                _blur_save()
    threading.Thread(target=run, daemon=True, name="models-web-blur").start()


def _pil_thumb(raw, width):
    """المصغّرة بـPillow — **تُفلت قفل بايثون** أثناء فكّ الصورة وتصغيرها.

    `QImage` يمسك القفل طوال فكّ الصورة وتصغيرها (~100 م.ث للصورة)، فكان
    التجهيز الخلفي لصور الدليل يوقف خيط الواجهة على دفعات: كل نقرةٍ على
    شاشة تنتظر دورها خلف صورة. Pillow تعمل في C خارج القفل، فتبقى الواجهة
    فورية. يعيد None إن لم تتوفّر فيُستعمل `QImage` كما كان."""
    try:
        import io
        from PIL import Image
    except Exception:
        return None
    try:
        im = Image.open(io.BytesIO(raw))
        if im.format == "JPEG":
            im.draft("RGB", (int(width), 1))   # فكٌّ مصغَّر مباشرة
        im.load()
        if im.width > width:
            h = max(1, round(im.height * width / im.width))
            im = im.resize((int(width), h), Image.LANCZOS)
        # JPEG بلا شفافية: الشفاف يوضع على أبيض البطاقة لا أسود
        if im.mode in ("RGBA", "LA") or (im.mode == "P"
                                         and "transparency" in im.info):
            im = im.convert("RGBA")
            bg = Image.new("RGB", im.size, (255, 255, 255))
            bg.paste(im, mask=im.getchannel("A"))
            im = bg
        out = io.BytesIO()
        im.convert("RGB").save(out, "JPEG", quality=84)
        return out.getvalue()
    except Exception:
        return None


def _make_thumb(path, width, key):
    import mimetypes
    try:
        with open(path, "rb") as fh:
            raw = fh.read()
    except OSError:                   # تُستبدل الآن — والصفحة تعيد المحاولة
        return b"", ""
    out = (raw, mimetypes.guess_type(str(path))[0] or "image/jpeg")
    disk = _disk_path(key)
    try:
        if disk is not None and disk.is_file():
            small = _whole(disk.read_bytes())
            if small:
                return _keep(key, (small, "image/jpeg")
                             if len(small) < len(raw) else out)
    except OSError:
        pass
    small = _pil_thumb(raw, width)
    if small is not None:
        if 0 < len(small) < len(raw):
            out = (small, "image/jpeg")
        _save_disk(disk, small)
        return _keep(key, out)
    try:
        from PyQt5.QtCore import QBuffer, QByteArray
        from PyQt5.QtGui import QImage
        img = QImage()
        if img.loadFromData(raw):
            if img.width() > width:
                img = img.scaledToWidth(int(width), 1)    # 1 = Smooth
            # JPEG بلا شفافية: الصورة المزالة خلفيتها تُوضع على أبيض
            # البطاقة نفسه — وإلا خرجت الأجزاء الشفافة سوداء
            from services.cutout import flatten
            img = flatten(img)
            ba = QByteArray()
            buf = QBuffer(ba)
            buf.open(QBuffer.WriteOnly)
            # 84 لا 70: خطوط الرسومات الدقيقة تتلطّخ بضغط JPEG الشديد
            if img.save(buf, "JPEG", 84):
                small = bytes(ba)
                if 0 < len(small) < len(raw):
                    out = (small, "image/jpeg")
                _save_disk(disk, small)
            buf.close()
    except Exception:
        pass
    return _keep(key, out)


def _whole(b):
    """الصورة المصغّرة المحفوظة كاملةً — أو None (قطعها انقطاع الكهرباء)
    فتُصنع من جديد. لا يُؤكَّد وصولها القرص: مئاتٌ منها، وتُعاد من أصلها."""
    ok = b[:2] == b"\xff\xd8" and b[-2:] == b"\xff\xd9" or (
        b[:4] == b"RIFF" and int.from_bytes(b[4:8], "little") + 8 == len(b)
        and any(b[-64:]))
    return b if ok else None


def _save_disk(disk, data):
    if disk is None or not data:
        return
    try:
        tmp = disk.with_suffix(".tmp")
        tmp.write_bytes(data)
        os.replace(tmp, disk)
    except OSError:
        pass


def _keep(key, out):
    with _lock:
        _thumbs[key] = out
        _thumb_bytes[0] += len(out[0])
        while _thumb_bytes[0] > CACHE_CAP and len(_thumbs) > 1:
            _k, v = _thumbs.popitem(last=False)
            _thumb_bytes[0] -= len(v[0])
    return out


# ══════════════════════════════════════════════════════════════════
#  الصفحة
# ══════════════════════════════════════════════════════════════════

# ══ تصميم الكمبيوتر حتى على الجوال (4.57) ══
# الصفحة تُرسم بعرضٍ ثابت كموقع كمبيوتر (`DESKTOP_W`)، فيفتحها الجوال
# مصغّرةً كاملة: خمس صورٍ في الصف (أو أربع/ست بالاختيار)، والتكبير
# والتصغير بالأصابع والتمرير في كل اتجاه كما في أي موقع كمبيوتر — لا
# صورةً واحدة في الشاشة يُسحب بعدها إلى الأسفل.
DESKTOP_W = 1280
COLS = (4, 5, 6)
DEFAULT_COLS = 5

_CSS = """
:root{--bg:#F6F2EA;--card:#fff;--ink:#2b2723;--muted:#776b5e;--line:#e7dfd1;
--brown:#5A3E1B;--gold:#A8822E;--in:#1E6B33;--out:#8B5E1E;--cols:5}
*{box-sizing:border-box}
html{-webkit-text-size-adjust:100%;text-size-adjust:100%}
body{margin:0;background:var(--bg);color:var(--ink);min-width:1200px;
font-family:system-ui,"Segoe UI",Tahoma,sans-serif;font-size:14px}
header{background:var(--brown);color:#fff;box-shadow:0 2px 8px rgba(0,0,0,.15)}
header .hi{max-width:1500px;margin:auto;padding:12px 22px;display:flex;
align-items:center;gap:20px}
header h1{font-size:20px;margin:0;white-space:nowrap}
header .sub{font-size:12px;opacity:.85;margin-top:3px;white-space:nowrap}
.bar{flex:1 1 auto;display:flex;justify-content:flex-end;gap:10px}
.inst{border:0;border-radius:9px;padding:9px 14px;font-size:14px;
background:#c9a24a;color:#2b2723;font-weight:700;cursor:pointer;
white-space:nowrap}
.instmsg{max-width:1500px;margin:0 auto;padding:10px 22px;background:#fff7e0;
color:#2b2723;font-size:14px;line-height:1.7;border-top:1px solid #e8d9a8}
@media (display-mode: standalone){.inst{display:none}}
.camb{border-radius:9px;padding:9px 16px;font-size:15px;font-weight:800;
background:#fff3cf;color:#4e3618;text-decoration:none;white-space:nowrap;
box-shadow:0 0 0 2px #c9a24a inset}
.bar input[type=search]{width:460px;padding:9px 12px;border:0;
border-radius:9px;font-size:14px}
main{padding:16px 22px;max-width:1500px;margin:auto}
.top{display:flex;align-items:center;gap:12px;flex-wrap:wrap;
margin:0 0 12px}
.tabs,.seg{display:flex;gap:6px;flex-wrap:wrap}
.tabs a,.seg a{padding:7px 14px;border-radius:20px;background:#fff;
border:1px solid var(--line);color:var(--ink);text-decoration:none;
font-size:13.5px;white-space:nowrap}
.tabs a.on,.seg a.on{background:var(--gold);border-color:var(--gold);
color:#fff;font-weight:600}
.seg span.off{padding:7px 14px;border-radius:20px;border:1px dashed
var(--line);color:#a99f90;font-size:13.5px;white-space:nowrap;cursor:help}
.sep{width:1px;height:26px;background:var(--line)}
form.tools{display:flex;gap:6px;flex-wrap:wrap;align-items:center;margin:0}
form.tools select,form.tools input,form.tools button{padding:6px 9px;
border:1px solid var(--line);border-radius:8px;background:#fff;font-size:13px}
form.tools button{background:var(--brown);color:#fff;border-color:var(--brown)}
.cols{display:flex;align-items:center;gap:4px;margin-inline-start:auto;
color:var(--muted);font-size:13px;white-space:nowrap}
.cols button{min-width:34px;padding:5px 0;border:1px solid var(--line);
border-radius:8px;background:#fff;color:var(--ink);font-weight:600;
font-size:13px;cursor:pointer}
.cols button.on{background:var(--brown);color:#fff;border-color:var(--brown)}
.sum{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));
gap:10px;margin:0 0 14px}
.sum div{background:#fff;border:1px solid var(--line);border-radius:12px;
padding:9px 12px}
.sum b{display:block;font-size:18px;margin-top:2px}
.sum .in b{color:var(--in)} .sum .out b{color:var(--out)}
.grid{display:grid;gap:14px;align-items:start;
grid-template-columns:repeat(var(--cols),minmax(0,1fr))}
.card{background:var(--card);border:1px solid var(--line);border-radius:12px;
overflow:hidden;display:flex;flex-direction:column}
.ph{display:block;background:transparent;aspect-ratio:1/1;padding:6px;
background-size:contain;background-repeat:no-repeat;background-position:center;
background-origin:content-box}
.card{content-visibility:auto;contain-intrinsic-size:auto 380px}
.card.xst{display:none!important}
.ph img{width:100%;height:100%;object-fit:contain;display:block}
.noimg{display:flex;align-items:center;justify-content:center;
color:var(--muted);font-size:13px;aspect-ratio:1/1;background:#f1ece2}
.b{padding:8px 10px 10px}
.b h2{font-size:15px;margin:0 0 6px;color:var(--brown)}
.chips{display:flex;gap:5px;flex-wrap:wrap}
.chip{font-size:12px;padding:2px 8px;border-radius:11px;background:#f3efe6;
white-space:nowrap}
.chip.in{color:var(--in);background:#e8f3ea}
.chip.out{color:var(--out);background:#f7eddd}
.chip.pick{color:#fff;background:#8a6d1d;font-weight:bold}
.sum .pick{grid-column:1/-1;border-color:#8a6d1d}
details{margin-top:7px;border-top:1px dashed var(--line);padding-top:5px}
summary{cursor:pointer;color:var(--gold);font-weight:600;font-size:13px}
h3{font-size:12.5px;margin:7px 0 3px}
h3.in{color:var(--in)} h3.out{color:var(--out)}
table{width:100%;border-collapse:collapse;font-size:12px}
th,td{padding:4px 3px;border-bottom:1px solid #f0ebe1;text-align:right;
vertical-align:top}
td .who{display:block}
td .d{display:block;color:var(--muted);font-size:10.5px;direction:ltr;
text-align:right;white-space:nowrap}
th{color:var(--muted);font-weight:600;font-size:11.5px;line-height:1.25}
details{overflow-x:auto}
td.n{direction:ltr;text-align:left;white-space:nowrap}
.empty{padding:30px;text-align:center;color:var(--muted);grid-column:1/-1}
.orders{display:flex;flex-direction:column;gap:16px}
.order{background:#fff;border:1px solid var(--line);border-radius:14px;
padding:12px 14px}
.oh{display:flex;flex-wrap:wrap;align-items:baseline;gap:6px 16px;
margin:0 0 10px;font-size:14px}
.oh .no{font-size:16px;font-weight:700;color:var(--brown)}
.oh .cu{font-size:16px;font-weight:700}
.oh .m{color:var(--muted);font-size:13px}
.st{padding:2px 10px;border-radius:11px;font-size:12px;font-weight:600}
.st.open{background:#f7eddd;color:var(--out)}
.st.done{background:#e8f3ea;color:var(--in)}
.st.cancelled{background:#eee;color:#777}
.og{display:grid;gap:10px;grid-template-columns:repeat(var(--cols),minmax(0,1fr))}
.oc{border:1px solid var(--line);border-radius:10px;overflow:hidden;
background:#fff}
.oc .b h2{font-size:14px;margin:0 0 5px}
.chip.q{color:#fff;background:var(--gold);font-weight:700}
.chip.short{color:#a4262c;background:#fbeaea}
.onote{margin-top:8px;color:var(--muted);font-size:13px}
.prod{background:#fff;border:1px solid var(--line);border-radius:14px;
padding:8px 14px}
.prod table{font-size:13px;margin-top:6px}
.prod th,.prod td,.prod td.n{text-align:center}
.prod th:first-child,.prod td:first-child,.prod th:last-child,
.prod td:last-child{text-align:right}
footer{padding:16px;text-align:center;color:var(--muted);font-size:12px}
footer a{color:var(--muted)}
"""

_JS = """
(function(){
 // 4.56: برقم الموديل يُعرض الموديل كاملاً؛ وباسم الجهة أو الباركود
 // تُعرض الأسطر المطابقة وحدها، وفي رأس البطاقة عددها ووزنها هي
 var q=document.getElementById('q');
 var sum=document.getElementById('pick');
 function fmt(x){return x.toLocaleString('en-US',{minimumFractionDigits:2,
  maximumFractionDigits:2});}
 function run(){
  var v=q.value.trim().toLowerCase(),n=0,tn=0,tw=0;
  document.querySelectorAll('.card').forEach(function(c){
   var rows=c.querySelectorAll('tr[data-r]'),whole=!v||
    (c.getAttribute('data-m')||'').indexOf(v)>=0,cn=0,cw=0;
   rows.forEach(function(r){
    var hit=whole||(r.getAttribute('data-r')||'').indexOf(v)>=0;
    r.style.display=hit?'':'none';
    if(hit&&!whole){cn++;cw+=parseFloat(r.getAttribute('data-w')||0);}});
   c.querySelectorAll('table').forEach(function(t){
    var vis=whole||t.querySelector('tr[data-r]:not([style*="none"])');
    t.style.display=vis?'':'none';
    var h=t.previousElementSibling;
    if(h&&h.tagName==='H3'){h.style.display=vis?'':'none';}});
   var show=whole||cn>0, pk=c.querySelector('.chip.pick');
   c.style.display=show?'':'none'; if(show&&!c.classList.contains('xst'))n++;
   var d=c.querySelector('details');
   if(pk){pk.style.display=(!whole&&cn)?'':'none';
    pk.textContent='نتيجة البحث: '+cn+' طقم · '+fmt(cw);}
   c.querySelectorAll('.chip:not(.pick)').forEach(function(x){
    x.style.display=(!whole&&cn)?'none':'';});
   if(d&&!whole&&cn){d.open=true;}
   if(!whole){tn+=cn;tw+=cw;}});
  // 4.59: الطلبات — بالعميل أو رقم الطلب أو رقم موديلٍ فيه
  // 4.73: والعملاء — باسم العميل أو رقم حسابه
  document.body.classList.toggle('srch',!!v);
  document.querySelectorAll('.order,tr.crow,.dayd').forEach(function(o){
   var hit=!v||(o.getAttribute('data-s')||'').indexOf(v)>=0;
   o.style.display=hit?'':'none'; if(hit)n++;});
  var e=document.getElementById('none'); if(e)e.style.display=n?'none':'';
  if(sum){sum.style.display=(v&&tn)?'':'none';
   sum.innerHTML='نتيجة البحث «'+v.replace(/[<>&"]/g,'')+'»<b>'+n+
    ' موديل · '+tn+' طقم · '+fmt(tw)+'</b>';}
 }
 if(q){q.addEventListener('input',run); if(q.value){run();}}
 // 5.12.106: العملاء والجهات — الاسم يفتح نشاطه، و«المبيعات/السداد…» تفرز
 document.addEventListener('click',function(e){var t=e.target;
  var c=t.closest&&t.closest('a[data-cat]');
  if(c){e.preventDefault();var k=c.getAttribute('data-cat');
   document.querySelectorAll('a[data-cat]').forEach(function(a){
    a.classList.toggle('on',a===c);});
   document.querySelectorAll('tr.crow[data-cat]').forEach(function(r){
    r.classList.toggle('catoff',!!k&&r.getAttribute('data-cat')!==k);});return;}
  if(t.closest&&t.closest('a,button,input,select,label'))return;
  var g=t.closest&&t.closest('tr.go[data-href]');
  if(g)location.href=g.getAttribute('data-href');});
 // عدد الصور في الصف — يُحفظ في الجهاز نفسه
 var cb=document.querySelectorAll('.cols button[data-c]');
 function setCols(n){
  document.documentElement.style.setProperty('--cols',n);
  cb.forEach(function(b){b.classList.toggle('on',b.getAttribute('data-c')==n);});
  try{localStorage.setItem('mw_cols',n);}catch(e){}}
 var sv=null; try{sv=localStorage.getItem('mw_cols');}catch(e){}
 if(cb.length){setCols(sv&&/^[3-8]$/.test(sv)?sv:
  (document.documentElement.getAttribute('data-cols')||'5'));}
 cb.forEach(function(b){b.addEventListener('click',function(){
  setCols(b.getAttribute('data-c'));});});
 // 5.11.17: فرز الدليل على الجوال نفسه — فوريٌّ بلا انتظار الجهاز، ويعمل
 // والجهاز مطفأ (النسخة المحفوظة واحدةٌ لكل عرض تُرتَّب هنا)
 var grid=document.querySelector('section.grid');
 function sortCards(so){var cs=[].slice.call(grid.querySelectorAll('article.card[data-k]'));
  function k(c){return +c.getAttribute('data-k');}function n(c){return +c.getAttribute('data-c');}
  cs.sort(function(a,b){if(so==='za')return k(b)-k(a);if(so==='most')return n(b)-n(a)||k(a)-k(b);
   if(so==='least')return n(a)-n(b)||k(a)-k(b);return k(a)-k(b);});
  var f=document.createDocumentFragment();cs.forEach(function(c){f.appendChild(c);});grid.appendChild(f);
  stonesMode(so);}
 // 5.12.49: «💎 أحجار فقط» — الموديل الذي كل أطقمه أحجار وحده، والملخّص منه
 // 5.12.115: و«🚫 بدون أحجار» — طقمٌ واحد فيه أحجار يُخرج الموديل كلّه
 function stonesMode(so){var m=0,ni=0,no=0,wi=0,wo=0,
   f=so==='stones'?'data-st':so==='nostones'?'data-ns':'',on=!!f;
  grid.querySelectorAll('article.card[data-k]').forEach(function(c){
   var x=on&&c.getAttribute(f)!=='1';c.classList.toggle('xst',x);if(x)return;
   m++;ni+=+(c.getAttribute('data-ni')||0);no+=+(c.getAttribute('data-no')||0);
   wi+=parseFloat(c.getAttribute('data-wi')||0);wo+=parseFloat(c.getAttribute('data-wo')||0);});
  var S={n:String(m),'in':ni+' طقم · '+fmt(wi),out:no+' طقم · '+fmt(wo)};
  document.querySelectorAll('[data-sum]').forEach(function(b){
   if(!b.hasAttribute('data-o'))b.setAttribute('data-o',b.textContent);
   b.textContent=on?S[b.getAttribute('data-sum')]:b.getAttribute('data-o');});
  var e=document.getElementById('nost');if(e){e.style.display=on&&!m?'':'none';
   e.textContent=so==='nostones'?'لا موديلات بدون أحجار':'لا موديلات كل أطقمها أحجار';}
  if(q&&q.value)run();}
 var ss=document.querySelector('select[name=sort][data-auto]');
 if(ss&&grid&&grid.querySelector('article.card[data-k]')){
  var want=new URLSearchParams(location.search).get('sort');
  if(want&&want!==ss.value&&ss.querySelector('option[value="'+want+'"]')){ss.value=want;sortCards(want);}
  else if(ss.value==='stones'||ss.value==='nostones'){sortCards(ss.value);}
  ss.removeAttribute('data-auto');
  ss.addEventListener('change',function(){sortCards(ss.value);try{var u=new URL(location.href);
   u.searchParams.set('sort',ss.value);history.replaceState(null,'',u.toString());}catch(e){}});}
 document.querySelectorAll('select[data-auto]').forEach(function(s){
  s.addEventListener('change',function(){s.form.submit();});});
})();
"""


_IMG_JS = """
(function(){
 // 5.12.138: النقر على الصورة يكبّرها فوق الصفحة نفسها (كانت تفتح صفحةً أخرى،
 // ومنها يرجع الجوال إلى الرئيسية) — والنقر أو زرّ الرجوع يعيد إليها كما كانت
 var big=null;
 function shut(){if(big){big.parentNode.removeChild(big);big=null;}}
 document.addEventListener('click',function(e){var a=e.target.closest&&e.target.closest('a[href*="/img/"]');
  if(!a||e.ctrlKey||e.metaKey||e.shiftKey)return;e.preventDefault();shut();
  var t=a.querySelector('img'),s=t&&(t.currentSrc||t.src)||'',n=t&&t.alt||'';
  big=document.createElement('div');big.id='mwbig';big.setAttribute('role','dialog');big.setAttribute('aria-label',n);
  big.style.cssText='position:fixed;inset:0;z-index:9999;background:rgba(20,16,12,.93);display:flex;flex-direction:column;'+
   'align-items:center;justify-content:center;gap:10px;padding:12px;box-sizing:border-box';
  var i=document.createElement('img');i.alt=n;i.src=s;i.style.cssText='width:100%%;min-height:0;flex:0 1 auto;max-height:86%%;object-fit:contain';
  // صفحةٌ بعرض الحاسب (الدليل): الزرّ بحجمه على شاشة الجوال لا بحجمها
  var z=Math.max(1,innerWidth/Math.min(screen.width||innerWidth,innerWidth));
  var c=document.createElement('button');c.type='button';c.textContent='✕ إغلاق'+(n?' · '+n:'');
  c.style.cssText='border:0;border-radius:'+11*z+'px;padding:'+10*z+'px '+20*z+'px;background:#c9a24a;color:#2b2010;font:700 '+16*z+'px system-ui,Tahoma,sans-serif';
  // المصغّرة فوراً، ثم الكاملة حين تصل — وإن لم تصل بقيت المصغّرة
  var f=new Image();f.onload=function(){if(f.naturalWidth>=(i.naturalWidth||0))i.src=f.src;};f.src=a.href;
  big.appendChild(i);big.appendChild(c);document.body.appendChild(big);
  big.onclick=function(x){if(x.target!==i)history.back();};
  history.pushState({mwbig:1},'');});
 window.addEventListener('popstate',shut);
 // والصفحة لا تُجدّد نفسها والصورة مفتوحة (تعدّ الحركة قراءةً)
 setInterval(function(){if(big)window.dispatchEvent(new Event('scroll'));},1000);
 document.addEventListener('keydown',function(e){if(big&&e.key==='Escape')history.back();});
 // 4.66: صورةٌ تعثّر تحميلها (انقطاعٌ في الطريق أو استبدالٌ لحظتها)
 // تُعاد تلقائياً بمهلةٍ تتضاعف — بدل أن تبقى مكسورة
 // 5.11.17: صورةٌ لم تصل بعد لا تُظهر علامة «صورة مكسورة» — تبقى المعاينة
 // الضبابية تحتها حتى تصل
 document.addEventListener('load',function(e){var t=e.target;
  if(t&&t.tagName==='IMG')t.style.opacity='';},true);
 document.addEventListener('error',function(e){var t=e.target;
  if(t&&t.tagName==='IMG')t.style.opacity='0';},true);
 document.addEventListener('error',function(e){var t=e.target;
  if(!t||t.tagName!=='IMG')return;var n=+(t.getAttribute('data-r')||0);
  if(n>=5)return;t.setAttribute('data-r',n+1);
  setTimeout(function(){var u=t.src.replace(/([?&])r=\\d+&?/,'$1')
   .replace(/[?&]$/,'');t.src=u+(u.indexOf('?')<0?'?':'&')+'r='+(n+1);},
   800*Math.pow(2,n));},true);
 // 5.11.15: صورةٌ بقيت فارغة بعد المحاولات: تُعاد كل 20 ثانية، وفوراً حين
 // تعود الشبكة أو الصفحة — فلا تبقى فارغةً أبداً
 function again(){[].forEach.call(document.querySelectorAll('img[data-r]'),function(t){
  if(t.complete&&t.naturalWidth>0)return;if(+(t.getAttribute('data-r')||0)<5)return;
  t.setAttribute('data-r','0');var u=t.src.replace(/([?&])r=\\d+&?/,'$1').replace(/[?&]$/,'');
  t.src=u+(u.indexOf('?')<0?'?':'&')+'r=9';});}
 setInterval(function(){if(!document.hidden)again();},20000);
 window.addEventListener('online',again);
 document.addEventListener('visibilitychange',function(){if(!document.hidden)again();});
 // والصورة المستبدَلة أو المضافة تظهر في الصفحة المفتوحة وحدها
 var base=document.documentElement.getAttribute('data-base');
 if(!base||!window.fetch||window.__mcv)return;
 function setv(u,v){return /[?&]v=/.test(u)?u.replace(/([?&]v=)[^&]*/,'$1'+v)
  :u+(u.indexOf('?')<0?'?':'&')+'v='+v;}
 function apply(m){
  document.querySelectorAll('img[data-s]').forEach(function(t){
   var v=m[t.getAttribute('data-s')];
   if(!v||v===t.getAttribute('data-v'))return;
   t.setAttribute('data-v',v);t.removeAttribute('data-r');
   t.src=setv(t.src.replace(/([?&])r=\\d+&?/,'$1').replace(/[?&]$/,''),v);
   var a=t.closest('a');if(a)a.href=setv(a.href,v);});
  document.querySelectorAll('.noimg[data-s]').forEach(function(d){
   var s=d.getAttribute('data-s'),v=m[s];if(!v)return;
   var n=d.getAttribute('data-n'),u=base+'/img/'+encodeURIComponent(n);
   var a=document.createElement('a');a.className='ph';a.target='_blank';
   a.rel='noopener';a.href=u+'?full=1&v='+v;
   var i=document.createElement('img');i.src=u+'?v='+v;i.alt=n;
   i.setAttribute('data-s',s);i.setAttribute('data-v',v);
   a.appendChild(i);d.parentNode.replaceChild(a,d);});}
 function check(){
  if(document.visibilityState&&document.visibilityState!=='visible')return;
  fetch(base+'/imgver',{cache:'no-store',credentials:'same-origin'})
   .then(function(r){return r.ok?r.json():null;})
   .then(function(m){if(m)apply(m);}).catch(function(){});}
 setInterval(check,%d);
 document.addEventListener('visibilitychange',check);
 window.addEventListener('pageshow',function(e){if(e.persisted)check();});
})();
""" % (IMG_CHECK_S * 1000)


def _e(v):
    return html.escape(str(v if v is not None else ""), quote=True)


def _w(v):
    from services import karat_view as kv
    return _nf.f2(kv.g(float(v or 0)))


def _who(holder, date, bulk=False):
    """الجهة وتحتها التاريخ بخطٍّ صغير — ثلاثة أعمدة تتّسع لها البطاقة
    في صفٍّ من خمس، فلا يُقصّ التاريخ ولا يُكسر الاسم بين حروفه."""
    extra = " · رصيد مجمّع" if bulk else ""
    return (f'<span class="who">{_e(holder)}{extra}</span>'
            f'<small class="d">{_e(date)}</small>')


def _version():
    try:
        import config
        return str(getattr(config, "APP_VERSION", ""))
    except Exception:
        return ""


def _rk(i, with_holder):
    """مفتاح بحث السطر ووزنه (بعيار العرض) — للبحث داخل البطاقة."""
    from services import karat_view as kv
    key = str(i["wo"]) + (" " + str(i["holder"]) if with_holder else "")
    return (f' data-r="{_e(key.lower())}"'
            f' data-w="{_nf.f2(kv.g(float(i["reg"] or 0)), sep=False)}"')


_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def _sorted(models, sort, view):
    from models.models_catalog import model_key as _k

    def _count(m):
        if view == "in_stock":
            return m["in_count"]
        if view == "sold":
            return m["out_count"]
        return m["count"]
    if sort == "za":
        return sorted(models, key=lambda m: _k(m["model"]), reverse=True)
    if sort == "most":
        return sorted(models, key=lambda m: (-_count(m), _k(m["model"])))
    if sort == "least":
        return sorted(models, key=lambda m: (_count(m), _k(m["model"])))
    return sorted(models, key=lambda m: _k(m["model"]))


def _company():
    try:
        import config
        return getattr(config, "COMPANY_NAME", "") or ""
    except Exception:
        return ""


def _link(base, **kw):
    q = "&".join(f"{k}={quote(str(v))}" for k, v in kw.items()
                 if v not in (None, ""))
    return base + ("?" + q if q else "")


def _photo(base, model, ver):
    """صورة الموديل برابطٍ يحمل إصدارها — أو «لا توجد صورة» تتحوّل إلى
    الصورة وحدها إن أُضيفت والصفحة مفتوحة (`_IMG_JS`)."""
    s = _e(_vkey(model))
    if not ver:
        return (f'<div class="noimg" data-s="{s}" data-n="{_e(model)}">'
                'لا توجد صورة</div>')
    bl = blur_uri(model, ver)
    st = f' style="background-image:url({bl})"' if bl else ""
    return (f'<a class="ph" href="{_e(_img_url(base, model, ver, True))}"'
            f' target="_blank" rel="noopener"{st}><img loading="lazy"'
            f' decoding="async" src="{_e(_img_url(base, model, ver))}"'
            f' alt="{_e(model)}" data-s="{s}" data-v="{_e(ver)}"></a>')


def page_html(conn, query, base):
    """الشاشة كاملةً بتصميم الكمبيوتر (يُفتح كذلك على الجوال ويُكبَّر
    بالأصابع) — الدليل، أو البضاعة الواردة بتاريخ."""
    from datetime import datetime

    from services import karat_view as kv
    tab = query.get("tab")
    if tab == "income":
        # روابط قائمة الدخل المحفوظة (قبل 4.89) تفتح اللوحة التي حلّت محلها
        tab = "pnl"
    # 5.6.1: «حركة اليوم» و«طلبات العملاء» حُذفتا من الرابط (حلّت محلهما
    # «حركة المصنع» في الرئيسية؛ والطلبات باقيةٌ في البرنامج نفسه)
    if tab not in ("guide", "received", "customers", "pnl"):
        tab = "guide"
    view = query.get("view") if query.get("view") in (
        "all", "in_stock", "sold") else "all"
    # 5.12.49: «💎 أحجار فقط» كالبرنامج — الموديل الذي كل أطقمه أحجار
    # 5.12.115: و«🚫 بدون أحجار» — لا طقم فيه أحجار ولا أحجار بعد الخصم
    sort = query.get("sort") if query.get("sort") in (
        "az", "za", "most", "least", "stones", "nostones") else "az"
    imgs = _img_versions()               # {اسم الملف: إصدار الصورة}
    warm_async()
    unit = _e(kv.unit())

    pnl_title = _e(_pnl_title())
    pbar = btitle = ""                   # للعملاء والجهات وحدها
    seg = "".join(
        f'<a class="{"on" if view == k else ""}" href="'
        f'{_e(_link(base, tab=tab, view=k, sort=sort, day=query.get("day")))}'
        f'">{t}</a>'
        for k, t in (("all", "الكل"), ("in_stock", "المتاح للبيع"),
                     ("sold", "طرف المناديب")))
    sort_sel = "".join(
        f'<option value="{k}"{" selected" if sort == k else ""}>{t}</option>'
        for k, t in (("az", "أ ← ي"), ("za", "ي ← أ"),
                     ("most", "الأكثر عدداً"), ("least", "الأقل عدداً"),
                     ("stones", "💎 أحجار فقط"),
                     ("nostones", "🚫 بدون أحجار")))

    if tab == "customers":
        w = (_who_page(conn, query, base)
             if str(query.get("who") or "").isdigit() else None)
        if not w and query.get("late") == "1":
            w = _late_page(conn, query, base) + ("المتأخرون في السداد",)
        body, summary, tools, seg = (w or _board(conn, query, base))[:4]
        pbar = "" if w else _party_bar(conn, query, base)
        btitle = _board_title(conn, query, base)
        if w:
            btitle = f"{w[4]} — {btitle.split(' — ')[0 if query.get('late') == '1' and not query.get('who') else -1]}"
    elif tab == "pnl":
        body, summary, tools, seg = _pnl(conn, query, base)
    elif tab == "received":
        body, summary, tools = _received(conn, query, base, view, sort,
                                         imgs, unit, sort_sel)
    else:
        body, summary, tools = _guide(conn, base, view, sort, imgs, unit,
                                      sort_sel)
    now = datetime.now().strftime("%Y-%m-%d %H:%M")
    co = _company().strip()
    # 5.6.0: شريط التنقل الموحّد (الرئيسية واللوحات) في رأس كل صفحة
    from services import manager_web as _mweb
    nav = _mweb.nav_html(base, tab)
    # 5.7.6: حال «قفل التعديل والحذف» — زرّه في الرئيسية وبقية الصفحات
    _hp, _lk = _mweb._edit_lock_state()
    lock_chip = (
        f'<a href="{_e(base)}" title="يُقفل ويُفتح من زر القفل في أعلى '
        f'الرئيسية برمزه" style="font-size:12.5px;font-weight:700;'
        f'border-radius:20px;padding:5px 12px;white-space:nowrap;'
        f'text-decoration:none;'
        + ("background:#F5E3B3;color:#4E3618\">🔒 التعديل والحذف مقفل"
           if _lk else "border:1px solid rgba(255,255,255,.35);color:"
           "#f7ecd3\">🔓 التعديل والحذف مفتوح")
        + '</a>') if _hp else ""
    board = tab in ("customers", "pnl")
    # 5.10: زرّ «البحث بالصورة» — يفتح كاميرا الجوال ويطابق الطقم بالدليل
    cam = (f'<a class="camb" href="{_e(base)}/vis" title="صوِّر طقماً أمامك'
           f' فيعرض لك أقرب موديلات الدليل إليه">📷 بحث بالصورة</a>'
           if tab == "guide" else "")
    title = ((pnl_title if tab == "pnl" else
              _e(btitle) if board else "دليل الموديلات")
             + (f" — {_e(co)}" if co else ""))
    cols = "".join(f'<button type="button" data-c="{c}">{c}</button>'
                   for c in COLS)
    cols_bar = ("" if board else
                f'<div class="cols">الصور في الصف: {cols}</div>')
    hint = ("ابحث في حسابات اللوحة…" if tab == "pnl" else
            "ابحث بالاسم أو رقم الحساب…" if board else
            "ابحث برقم الموديل أو الباركود أو اسم الجهة…")
    # 5.12.95: سنة البرنامج في رأس الدليل والعملاء والأرباح كبقية اللوحات
    yr = _mweb.year_now()
    yr = f'<b class="yrnow">📅 سنة {yr}</b> · ' if yr else ""
    sect = "board" if board else "grid"
    # اللوحة تتجدّد وحدها كل ربع ساعة: فترتها باسمها («هذا الشهر»)
    # تنتقل مع الأيام بلا لمس، وأرقام اليوم تتبع ما يُرحَّل
    refresh = ('<meta http-equiv="refresh" content="900">'
               if tab == "pnl" else "")
    again = (_link(base, tab=tab, side=query.get("side"),
                   **{k: query.get(k)
                      for k in ("from", "to", "all", "f", "party", "act",
                                "who", "late", "days", "sort", "dim", "per",
                                "m", "pv")})
             if board else
             _link(base, tab=tab, view=view, sort=sort,
                   day=query.get('day')))
    return f"""<!DOCTYPE html>
<html dir="rtl" lang="ar" data-cols="{DEFAULT_COLS}" data-base="{_e(base)}" data-ver="{_e(page_version())}" data-app="{_e(_version())}"><head>
<meta charset="utf-8">
<meta name="viewport" content="width={DESKTOP_W}">
<meta name="robots" content="noindex,nofollow">{_install_head(base)}{refresh}
<title>{title}</title>
<style>{_CSS}{_BOARD_CSS}{_PNL_CSS}{_mweb.NAV_CSS}{_mweb.LIVE_CSS}</style></head><body data-live="1">
<header><div class="hi"><div class="t"><h1>{title}</h1>
<div class="sub">{yr}مباشرةً من الجهاز الرئيسي · {now} · الأوزان {unit}</div></div>
<div class="bar">{lock_chip}{cam}<button type="button" id="inst" class="inst"
 title="يضع الرابط على سطح مكتب هذا الجهاز أيقونةً تفتحه بنقرة">📌 تثبيت
 على سطح المكتب</button><input id="q" type="search"
 placeholder="{hint}"></div>
</div>{nav}<div id="instmsg" class="instmsg" style="display:none"></div></header><main>
{pbar}<div class="top"><nav class="seg">{seg}</nav><span class="sep"></span>
{tools}
{cols_bar}</div>
<section class="sum">{summary}<div id="pick" class="pick"
 style="display:none"></div></section>
<section class="{sect}">{body}</section>
<div id="none" class="empty" style="display:none">لا نتائج للبحث</div>
</main>
<footer><a href="{_e(again)}">↻ تحديث</a>
 · إصدار {_e(_version())}
 · <a href="{_e(base)}/logout">خروج</a></footer>
<script>{_JS}{_IMG_JS}{_INSTALL_JS}{_mweb.LIVE_JS}</script></body></html>"""


# ══════════════════════════════════════════════════════════════════
#  العملاء — المبيعات والسداد (4.73): شاشة العملاء نفسها في الرابط
# ------------------------------------------------------------------
#  الأرقام من `customer_board.board` الذي تقرأ منه الشاشة على الجهاز —
#  فلا يختلف ما يراه المدير في الرابط عمّا في البرنامج. ثلاثة أقسام
#  كالشاشة: الذهب · النقد · نظرة عامة، والفترة أو «منذ البداية».
# ══════════════════════════════════════════════════════════════════

_BOARD_CSS = """
.board{background:#fff;border:1px solid var(--line);border-radius:12px;
padding:6px 8px;overflow:auto}
.board table{font-size:13px}
.board th{position:sticky;top:0;background:#f4efe5;color:var(--ink);
padding:8px 6px;border-bottom:2px solid var(--line);line-height:1.3}
.board td{padding:7px 6px;border-bottom:1px solid #f0eadf;text-align:center;
white-space:nowrap;font-variant-numeric:tabular-nums}
.board td.n{text-align:right;font-weight:600}
.board tr.crow:nth-child(even) td{background:#fbf8f2}
body:not(.srch) .board tr.idle{display:none}
.board tr.tot td{background:#2b2723;color:#fff;font-weight:700}
.board td.rem{font-weight:700}
.g-ok{color:var(--in);font-weight:600} .g-mid{color:#8a6d1d;font-weight:600}
.g-low{color:#b0791c;font-weight:600} .g-bad{color:#b3261e;font-weight:600}
.cr{color:var(--in)} .late{color:#b3261e}
form.tools label{display:flex;gap:4px;align-items:center;font-size:13px}
.sum a.tap{color:inherit;text-decoration:none;display:block}
.sum a.tap div{height:100%;box-sizing:border-box;cursor:pointer}
.sum a.tap:hover div{background:#FFF6E0}
.pbar{margin-bottom:6px}.plbl{font-weight:700;color:#6b5a45;font-size:13.5px}
.board tr.go{cursor:pointer}.board tr.go:hover td{background:#FFF6E0!important}
.board a.who{color:inherit;text-decoration:none;display:block}
.board td small{color:#8a7a66;font-weight:400;white-space:normal}
.board tr.catoff{display:none!important}
.board .c-sales{color:#8a6a1e}.board .c-returns{color:#b3261e}
.board .c-paid{color:var(--in)}.board .c-open,.board .c-other{color:#8a7a66}
.btn.sm{display:inline-flex;gap:4px;align-items:center;font-size:12.5px;
padding:5px 11px;border-radius:9px;text-decoration:none;font-weight:700}
.btn.gold{background:var(--gold);color:#fff}
.btn.gh{background:#fff;border:1px solid var(--line);color:var(--brown)}
"""

_GRADE_CSS = {"مسدَّد": "g-ok", "ممتاز": "g-ok", "جيد": "g-mid",
              "مقبول": "g-low", "سيء": "g-bad"}


# ══════════════════════════════════════════════════════════════════
#  الأرباح والخسائر (4.89): لوحة لوحة التحكم نفسها في الرابط
# ------------------------------------------------------------------
#  حلّت محل قائمة الدخل. اللوحة يبنيها المستخدم في «لوحة التحكم»
#  (`models.dash_panels`): حساباتها وفترتها باسمها («هذا الشهر» …)
#  ونسبها — فيرى المدير في الرابط ما يراه على الجهاز رقماً برقم.
#  والسالب أحمر بإشارة ناقص «-10» لا بين قوسين.
# ══════════════════════════════════════════════════════════════════

_PNL_CSS = """
.board td.lbl{text-align:right;white-space:normal}
.board td.bal{background:#FFF4D6!important;font-weight:700}
.board td.r{text-align:right}
.board td.r small{color:#8a7a66;font-weight:400}
.board td.bal small{font-weight:400;color:#8a7a66}
.board td.who{text-align:right;white-space:normal;min-width:160px}
.board td.who small{color:#8a7a66}
.board td.doc a{color:#7a5a12;font-weight:700;text-decoration:none}
.pnote{color:#6b5d4b;font-size:12.5px;margin:6px 2px 0}
.board td.neg,.sum .neg b{color:#b3261e}
.board tr.tot td.neg{color:#ff9a8f}
.ratios{margin:10px 2px 2px;display:grid;gap:6px}
.ratios div{background:#fffaf0;border:1px solid #e6d8b8;border-radius:10px;
padding:7px 12px;font-size:13.5px}
"""


def _pnl_panel():
    """لوحة «الأرباح والخسائر» من لوحات لوحة التحكم — بعنوانها."""
    try:
        from models import dash_panels as dp
        return dp.pnl_panel()
    except Exception:
        return None


def _pnl_title():
    p = _pnl_panel()
    return (p or {}).get("title") or "الأرباح والخسائر"


def _pnl_period(query, start=None, today=None):
    """فترة الرابط من الاستعلام — «خلال السنة» افتراضاً (`dp.pnl_range`)."""
    from models import dash_panels as dp
    from services import year_db
    today = today or year_db.ref_today()
    per = "month" if query.get("per") == "month" else "year"
    try:
        m = int(query.get("m") or 0)
    except ValueError:
        m = 0
    return dp.pnl_range(per, m, start, today)


def _pnl(conn, query=None, base="", today=None):
    from models import dash_panels as dp
    from services import karat_view as kv
    query = query or {}
    p = _pnl_panel()
    if p is None:
        return ('<div class="empty">لا لوحة «الأرباح والخسائر» في لوحة'
                ' التحكم — أنشئها هناك بحساباتها فتظهر هنا.</div>',
                "", "", "")
    start = dp.pnl_start(p)
    rg = _pnl_period(query, start, today)
    d1, d2, label, per, m = (rg["from"], rg["to"], rg["label"], rg["per"],
                             rg["m"])
    # ══ الفترة: خلال السنة · الشهر الحالي · الشهر السابق (4.91) ══
    # «الشهر السابق» يرجع شهراً في كل نقرة: من السنة أو الحالي إلى
    # السابق، ومن السابق إلى الذي قبله وهكذا — ويقف عند شهر بداية
    # الاعتماد (4.92). و«الشهر الأحدث» يتقدّم شهراً.
    back = m + 1 if per == "month" and m >= 1 else 1
    on = ("year" if per == "year" else "cur" if m == 0 else "prev")
    # 5.12.61: «📋 تقرير» (الأرصدة كما كانت) · «📑 تفصيلي» كشفٌ بمدين ودائن
    # ورصيد لحسابات اللوحة في الفترة نفسها — والفترات تحفظ الاختيار
    pv = "det" if query.get("pv") == "det" else None
    seg = "".join(
        f'<a class="{"on" if k == on else ""}" href="{_e(u)}">{t}</a>'
        for k, t, u in (
            ("year", "خلال السنة", _link(base, tab="pnl", pv=pv)),
            ("cur", "الشهر الحالي",
             _link(base, tab="pnl", pv=pv, per="month", m=0))))
    if back <= rg["max"]:
        seg += (f'<a class="{"on" if on == "prev" else ""}" href="'
                f'{_e(_link(base, tab="pnl", pv=pv, per="month", m=back))}">'
                "الشهر السابق</a>")
    else:
        seg += (f'<span class="off{" on" if on == "prev" else ""}"'
                f' title="يبدأ الاعتماد من {start}">الشهر السابق</span>')
    if per == "month" and m >= 2:
        seg += (f'<a href="{_e(_link(base, tab="pnl", pv=pv, per="month", m=m - 1))}"'
                '>الشهر الأحدث</a>')
    tog = "".join(
        f'<a class="{"on" if pv == k else ""}" href="{_e(u)}">{t}</a>'
        for k, t, u in (
            (None, "📋 تقرير", _link(base, tab="pnl", per=query.get("per"),
                                   m=query.get("m"))),
            ("det", "📑 تفصيلي", _link(base, tab="pnl", pv="det",
                                       per=query.get("per"),
                                       m=query.get("m")))))
    tools = f'<nav class="seg" title="عرض الجدول">{tog}</nav>'
    if pv:
        return _pnl_detail(conn, base, p, d1, d2, label) + (tools, seg)

    rows = dp.account_rows(conn, p["accounts"], d1.isoformat(),
                           d2.isoformat())
    bars = dp.ratio_bars(rows, p.get("ratios") or [], p.get("unit"))
    # بمنظور الربح (4.90): الدائن (ربح) موجب والمدين (خسارة) سالبٌ أحمر
    rows, bars = dp.profit_view(rows), dp.profit_bars(bars)
    t = dp.totals(rows)

    def num(v, gold=False):
        v = kv.g(v or 0.0) if gold else float(v or 0.0)
        txt = _nf.f2(abs(v))
        # LRM قبل الناقص: في السطر العربي يُعرض «-300» لا «300-»
        return (f"\u200e-{txt}", "neg") if v < -0.004 else (txt, "")

    def tds(r):
        g, gc = num(r["gold_balance"], True)
        c, cc = num(r["cash_balance"])
        return f'<td class="{gc}">{g}</td><td class="{cc}">{c}</td>'

    by_code = {}
    for b in bars:
        by_code.setdefault(b["second"], []).append(b)

    def pct(v):
        return "—" if v is None else f"{_nf.f2(v)}%"
    head = (["النسبة"] if bars else []) + [
        f"الحساب — {label}", f"رصيد الذهب ({kv.unit()})",
        "الرصيد النقدي (ريال)"]
    trs = []
    for r in rows:
        ratio = ""
        if bars:
            ratio = "<td>" + _e("   ·   ".join(
                f"{x['title']}: {pct(x['pct'])}"
                for x in by_code.get(r["code"], [])) or "—") + "</td>"
        s_ = _e(f"{r['code']} {r['name']}".lower())
        trs.append(f'<tr class="crow" data-s="{s_}">{ratio}'
                   f'<td class="lbl">{_e(r["code"])} — {_e(r["name"])}</td>'
                   f"{tds(r)}</tr>")
    # 5.2.5: لا «إجمالي نسب» — جمعُ نسبٍ مختلفة يتخطّى المئة بلا معنى
    tot_ratio = "<td></td>" if bars else ""
    body = ("<table><thead><tr>"
            + "".join(f"<th>{_e(h)}</th>" for h in head)
            + "</tr></thead><tbody>" + "".join(trs) + "</tbody><tfoot>"
            + f'<tr class="tot">{tot_ratio}<td class="lbl">الإجمالي</td>'
            + f"{tds(t)}</tr></tfoot></table>")
    if bars:
        body += '<div class="ratios">' + "".join(
            f"<div><b>{_e(b['title'])}: {pct(b['pct'])}</b> — "
            f"{_e(b['second_name'])} {num(b['second_value'])[0]} ÷ "
            f"{_e(b['first_name'])} {num(b['first_value'])[0]}"
            f" {_e(b.get('unit', ''))}</div>" for b in bars) + "</div>"
    if not rows:
        body = '<div class="empty">لا حسابات في هذه اللوحة</div>'
    g, gc = num(t["gold_balance"], True)
    c, cc = num(t["cash_balance"])
    summary = (f"<div>الفترة<b>{_e(label)}</b>من {d1.isoformat()} إلى"
               f" {d2.isoformat()}</div>"
               f'<div class="{gc}">الإجمالي ذهباً<b>{g}</b>'
               f"{_e(kv.unit())} · الموجب ربح والسالب خسارة</div>"
               f'<div class="{cc}">الإجمالي نقداً<b>{c}</b>'
               "ريال · الموجب ربح والسالب خسارة</div>")
    return body, summary, tools, seg


def _pnl_detail(conn, base, p, d1, d2, label):
    """«تفصيلي» لوحة الأرباح (5.12.62): حسابٌ في كل سطر — حركته في الفترة
    في عمود المدين أو الدائن، ثم الرصيد الجاري بجانبه («دائن» ربح ·
    «مدين» خسارة بالأحمر). لا عمليات الحسابات. يعيد (الجدول، الملخص)."""
    from models import dash_panels as dp
    from services import karat_view as kv
    from services import manager_web as mw
    rows = dp.account_rows(conn, p.get("accounts") or [], d1.isoformat(),
                           d2.isoformat())

    def g(v):
        return _nf.f2(kv.g(v or 0.0))

    def c(v):
        return _nf.f2(v or 0.0)
    # الخسارة (المدين) بالأحمر كما في «تقرير» اللوحة
    body = mw._acc_detail(rows, g, c, kv.unit(), cls="", debit_red=True)
    gb = sum(float(r.get("gold_balance") or 0) for r in rows)
    cb = sum(float(r.get("cash_balance") or 0) for r in rows)

    def sd(v, tol):
        return ("مدين — خسارة" if v > tol else "دائن — ربح" if v < -tol
                else "—")

    def kc(v, tol):
        return ' class="neg"' if v > tol else ""
    summary = (f"<div>الفترة<b>{_e(label)}</b>من {d1.isoformat()} إلى"
               f" {d2.isoformat()}</div>"
               f"<div{kc(gb, 0.0005)}>رصيد الذهب<b>{g(abs(gb))}</b>"
               f"{_e(kv.unit())} · {sd(gb, 0.0005)}</div>"
               f"<div{kc(cb, 0.005)}>رصيد النقد<b>{c(abs(cb))}</b>ريال · "
               f"{sd(cb, 0.005)}</div>")
    return body + ('<div class="pnote">«تفصيلي»: كل حسابٍ في سطر بمدينه أو '
                   'دائنه، والرصيد الجاري بعده — «دائن» ربح و«مدين» خسارة.'
                   '</div>'), summary


# ══════════════════════════════════════════════════════════════════
#  «📌 تثبيت على سطح المكتب» (4.84)
# ------------------------------------------------------------------
#  المتصفح لا يسمح لأي موقعٍ بأن يكتب ملفاً على سطح المكتب بنفسه — في
#  أي جهاز. الطريق المسموح «تثبيت التطبيق»: نقرةٌ واحدة ونافذة تأكيد من
#  المتصفح، فيضع أيقونةً على سطح المكتب (ويندوز وماك وأندرويد في كروم
#  وإيدج) تفتح الرابط في نافذته بلا شريط عنوان. والآيفون لا يسمح بزرٍّ
#  لذلك: يُشرح الطريق (مشاركة ← إضافة إلى الشاشة الرئيسية). والرابط غير
#  الآمن (شبكة المصنع http) لا يُثبَّت: يُنزَّل ملف اختصارٍ بديلاً.
# ══════════════════════════════════════════════════════════════════

_INSTALL_JS = r"""
(function(){
 var b=document.getElementById('inst'),m=document.getElementById('instmsg');
 if(!b)return;
 var base=document.documentElement.getAttribute('data-base')||'';
 var ask=null;
 function say(t){m.innerHTML=t;m.style.display='block';}
 if(window.matchMedia&&matchMedia('(display-mode: standalone)').matches){
  b.style.display='none';}
 if('serviceWorker' in navigator&&window.isSecureContext&&!window.__mcv){
  try{navigator.serviceWorker.register(base+'/sw.js',{scope:base})
   .catch(function(){});}catch(e){}}
 window.addEventListener('beforeinstallprompt',function(e){
  e.preventDefault();ask=e;b.textContent='📌 تثبيت على سطح المكتب ✓';});
 window.addEventListener('appinstalled',function(){
  b.style.display='none';
  say('✔ ثُبّت الرابط — أيقونته على سطح المكتب وفي قائمة البرامج، تفتحه'+
      ' بنقرة.');});
 b.addEventListener('click',function(){
  var ua=navigator.userAgent||'';
  if(ask){ask.prompt();ask.userChoice.then(function(r){
    if(r&&r.outcome==='accepted'){b.style.display='none';
     say('✔ ثُبّت الرابط — أيقونته على سطح المكتب وفي قائمة البرامج.');}
    ask=null;});return;}
  if(/iphone|ipad|ipod/i.test(ua)||(/macintosh/i.test(ua)&&
     navigator.maxTouchPoints>1)){
   say('<b>الآيفون والآيباد — طريقتان (افتح الرابط في سفاري):</b><br>'+
       '① بنقرة: <a class="inst" href="'+base+'/ios.mobileconfig">⬇ أيقونة'+
       ' الآيفون</a> ثم «سماح» ← افتح <b>الإعدادات</b> ← «تم تنزيل ملف'+
       ' التعريف» أعلى القائمة ← <b>تثبيت</b>. تظهر أيقونة الرابط على'+
       ' الشاشة الرئيسية وتفتحه كتطبيق.<br>'+
       '② يدوياً: زرّ المشاركة <b>⬆</b> ← <b>«إضافة إلى الشاشة'+
       ' الرئيسية»</b>.<br><small>أول فتحٍ من الأيقونة يطلب رمز الدخول'+
       ' مرةً واحدة.</small>');return;}
  if(!window.isSecureContext){
   say('التثبيت يحتاج الرابط الآمن (يبدأ بـ https). هذا رابط الشبكة المحلية'+
       ' — نُزّل لك ملف اختصار: انقله إلى سطح المكتب وافتحه بنقرة.');
   location.href=base+'/shortcut.url';return;}
  if(/firefox/i.test(ua)){
   say('فايرفوكس لا يثبّت الروابط: اسحب القفل 🔒 بجانب العنوان إلى سطح'+
       ' المكتب فيصير اختصاراً — أو افتح الرابط في كروم أو إيدج واضغط'+
       ' هذا الزرّ.');return;}
  say('من قائمة المتصفح <b>⋮</b> اختر <b>«تثبيت…»</b> (كروم: «حفظ'+
      ' ومشاركة ← تثبيت الصفحة كتطبيق» · إيدج: «التطبيقات ← تثبيت هذا'+
      ' الموقع كتطبيق») — فتظهر أيقونته على سطح المكتب.');
 });
})();
"""


def _board_period(query):
    """الفترة من الرابط: «منذ البداية» افتراضاً كالشاشة."""
    from services import year_db
    to = query.get("to") if _DATE.match(query.get("to") or "") else ""
    to = to or year_db.ref_today().isoformat()
    frm = query.get("from") if _DATE.match(query.get("from") or "") else ""
    # النموذج يرسل `f=1`: بلا مربّع «منذ البداية» المؤشَّر ← الفترة
    all_ = (query.get("all") == "1") if query.get("f") == "1" else not frm
    if not frm:
        frm = year_db.floor_day(f"{to[:4]}-01-01")
    return (None if all_ else frm), frm, to, all_


def _board_ctx(conn, query, base):
    """ما تقرؤه اللوحة من الرابط: الجهة ونشاطها والفترة والترتيب والقسم —
    و`keep` ما يخالف الافتراضي وحده، فالرابط واحدٌ كل يوم والنسخة المحفوظة
    على الجوال تُفتح به."""
    from models import customer_board as cb
    from services import year_db
    side = query.get("side") if query.get("side") in (
        "gold", "cash", "aging") else "gold"
    d_from, frm, to, all_ = _board_period(query)
    # 5.12.102: الجهة كما في الشاشة — العملاء أو الموردون أو أي نوعٍ أنشأه
    # المستخدم، ومن نشتري منهم بأسماء الشراء
    parties = cb.party_types(conn)
    known = dict(parties)
    party = query.get("party") if query.get("party") in known else (
        "customer" if "customer" in known else parties[0][0])
    # 5.12.113: «أعمار الديون» بفئتها — كل الجهات، أو نشاطٌ يُعرف من حركتهم
    # (`cat`)، أو جهةٌ بعينها (`party`)
    from models import aging as _ag
    cat = query.get("cat") or ""
    if side != "aging":
        cat = ""
    elif cat not in {_ag.ACT + k for k in cb.ACT_LABEL}:
        cat = party if query.get("party") in known else _ag.ALL
    # 5.12.106: ونشاطهم كالشاشة — محفوظُ البرنامج ما لم يُختر هنا غيره
    saved = cb.mode_of(conn, party)
    mode = query.get("act") if (party not in cb.FIXED_MODE and query.get(
        "act") in (cb.SALE, cb.BUY)) else saved
    # 5.11.18: الترتيب باختيار المدير — الأعلى رصيداً (الافتراضي) أو سداداً
    srt = query.get("sort") if query.get("sort") in (
        "remaining", "paid", "sales", "name") else "remaining"
    return {"side": side, "d_from": d_from, "from": frm, "to": to,
            "all": all_, "parties": parties, "party": party, "mode": mode,
            "cat": cat, "sort": srt, "keep": {
                "party": None if party == "customer" and cat != party
                else party,
                "act": None if mode == saved else mode,
                "from": None if all_ else frm,
                "to": None if to == year_db.ref_today().isoformat() else to,
                "sort": None if srt == "remaining" else srt}}


def _cust_link(base, side="gold", **keep):
    return _link(base, tab="customers",
                 side=None if side == "gold" else side, **keep)


def _party_bar(conn, query, base):
    """سطر «الجهة» ثم «نشاطهم» أعلى اللوحة — كشاشة «المبيعات والسداد» في
    البرنامج (5.12.106)."""
    from models import customer_board as cb
    x = _board_ctx(conn, query, base)
    if x["side"] == "aging":
        return _cat_bar(x, base)
    pick = "".join(
        f'<a class="{"on" if x["party"] == k else ""}" href="'
        f'{_e(_cust_link(base, x["side"], **dict(x["keep"], party=None if k == "customer" else k, act=None)))}">'
        f'{_e(t)}</a>' for k, t in x["parties"])
    act = ""
    if x["party"] not in cb.FIXED_MODE:
        saved = cb.mode_of(conn, x["party"])
        act = ('<span class="plbl">نشاطهم</span><nav class="seg">' + "".join(
            f'<a class="{"on" if x["mode"] == k else ""}" href="'
            f'{_e(_cust_link(base, x["side"], **dict(x["keep"], act=None if k == saved else k)))}">'
            f'{t}</a>' for k, t in ((cb.SALE, "نبيع لهم"),
                                    (cb.BUY, "نشتري منهم"))) + "</nav>")
    return (f'<div class="top pbar"><span class="plbl">الجهة</span>'
            f'<nav class="seg">{pick}</nav>{act}</div>')


def _cat_bar(x, base):
    """«الفئة» في أعمار الديون (5.12.113): الكل · الأنشطة · الجهات."""
    from models import aging
    from models import customer_board as cb
    rest = {k: x["keep"][k] for k in ("from", "to", "sort")}

    def pill(key, label, **q):
        return (f'<a class="{"on" if x["cat"] == key else ""}" href="'
                f'{_e(_cust_link(base, "aging", **q, **rest))}">'
                f'{_e(label)}</a>')
    acts = pill(aging.ALL, "الكل") + "".join(
        pill(aging.ACT + k, t, cat=aging.ACT + k) for k, t in cb.ACTIVITIES)
    who = "".join(pill(k, t, party=k) for k, t in x["parties"])
    return (f'<div class="top pbar"><span class="plbl">النشاط</span>'
            f'<nav class="seg">{acts}</nav></div>'
            '<div class="top pbar"><span class="plbl">الجهة</span>'
            f'<nav class="seg">{who}</nav></div>')


def _who_page(conn, query, base):
    """نشاط اسمٍ واحد: كل عملياته — الأحدث أولاً — وفي أي عمودٍ حُسبت،
    وصورها وفاتورتها (5.12.106). هو «تفصيل الحركة» في البرنامج بأرقامه."""
    from models import customer_board as cb
    from services import karat_view as kv
    from services import manager_web as _mweb
    x = _board_ctx(conn, query, base)
    who = int(query["who"])
    m = next((r for r in cb._members(conn, x["party"])
              if r["account_id"] == who), None)
    if m is None:
        return None
    trm = cb.terms(x["party"], x["mode"])
    res = cb.detail(conn, m["account_ids"], x["d_from"], x["to"], x["mode"],
                    x["party"])
    t = res["totals"]
    u = _e(kv.unit())

    def rem(d):
        return (t["open"][d] + t["sales"][d] - t["returns"][d]
                - t["paid"][d] + t["other"][d])

    def card(title, g, c, css=""):
        return (f'<div{css}>{_e(title)}<b>{_nf.f2(kv.g(g))} '
                f'<small>{u}</small></b>{_nf.f2(c)} ريال</div>')
    summary = (
        card(trm["sales"], t["sales"]["gold"], t["sales"]["cash"])
        + card("المرتجع", t["returns"]["gold"], t["returns"]["cash"],
               ' class="out"')
        + card("السداد", t["paid"]["gold"], t["paid"]["cash"], ' class="in"')
        + card("الباقي", rem("gold"), rem("cash")))
    rows = list(reversed(res["rows"]))
    cats = [k for k in cb.KINDS if any(r["cat"] == k for r in rows)]
    names = {r["cat"]: r["cat_label"] for r in rows}
    seg = ('<a class="on" href="#" data-cat="">الكل</a>' + "".join(
        f'<a href="#" data-cat="{k}">{_e(names[k])}</a>' for k in cats))
    keep = x["keep"]
    tools = (
        f'<a class="btn sm gh" href="{_e(_cust_link(base, x["side"], **keep))}">'
        f'→ {_e(trm["plural"])}</a>'
        '<form class="tools" method="get" action="' + _e(base) + '">'
        + "".join(f'<input type="hidden" name="{k}" value="{_e(v)}">'
                  for k, v in (("tab", "customers"), ("side", x["side"]),
                               ("party", x["party"]), ("act", keep["act"]),
                               ("sort", keep["sort"]), ("who", who),
                               ("f", "1")) if v not in (None, ""))
        + f'<label>من <input type="date" name="from" value="{_e(x["from"])}">'
          f'</label><label>إلى <input type="date" name="to" value="'
          f'{_e(x["to"])}"></label><label><input type="checkbox" name="all"'
          f' value="1"{" checked" if x["all"] else ""}> منذ البداية</label>'
          '<button type="submit">عرض</button></form>'
        + (f'<a class="btn sm gh" href="'
           f'{_e(_mweb._link(base, "/stmt", acc=who))}">كشف الحساب</a>'))
    shown = rows[:_mweb.LATEST_ROWS]
    trs = []
    for r in shown:
        sg = -1.0 if r["cat"] in ("returns", "paid") else 1.0
        s_ = _e(" ".join(str(v) for v in (
            r["date"], r["op"], r["doc_no"], r["name"], r["desc"],
            r["cat_label"]) if v).lower())
        prev = r["op"] == "رصيد سابق"
        trs.append(
            f'<tr class="crow" data-s="{s_}" data-cat="{r["cat"]}">'
            f'<td>{_e("" if prev else r["date"])}</td><td>{_e(r["op"])}</td>'
            f'<td>{_e(r["doc_no"] or "—")}</td><td class="n">{_e(r["name"])}'
            + (f'<br><small>{_e(r["desc"])}</small>' if r["desc"] else "")
            + f'</td><td><b class="c-{r["cat"]}">{_e(r["cat_label"])}</b></td>'
            f'<td>{_nf.f2(kv.g(r["gold"] * sg)) if r["gold"] else ""}</td>'
            f'<td>{_nf.f2(r["cash"] * sg) if r["cash"] else ""}</td><td>'
            + ("" if prev else _mweb._doc_links(base, r["src"], r["sid"],
                                                r["eid"])) + '</td></tr>')
    if not trs:
        body = '<div class="empty">لا عمليات في هذه الفترة</div>'
    else:
        body = ("<table><thead><tr>" + "".join(
            f"<th>{h}</th>" for h in (
                "التاريخ", "العملية", "المستند", "الطرف / البيان", "يُحسب في",
                f"الذهب ({u})", "النقد (ريال)", "")) + "</tr></thead><tbody>"
            + "".join(trs) + "</tbody></table>"
            + _mweb._more_note(len(rows) - len(shown)))
    return body, summary, tools, seg, m["name"]


def _late_page(conn, query, base):
    """من هم المتأخرون في السداد: نافذة البرنامج نفسها بأعمدتها وعدد أيامها
    — والاسم يفتح نشاطه (5.12.106)."""
    from models import customer_board as cb
    from services import karat_view as kv
    x = _board_ctx(conn, query, base)
    trm = cb.terms(x["party"], x["mode"])
    raw = str(query.get("days") or "")
    d0 = cb.late_days(conn)
    days = min(3650, max(1, int(raw))) if raw.isdigit() else d0
    rows = cb.late_payers(conn, days, etype=x["party"], once=True)
    u, keep = _e(kv.unit()), x["keep"]
    summary = (
        f'<div class="out">⚠ متأخرون في السداد<b>{len(rows):,}</b>'
        f'لم يسدّدوا منذ أكثر من {days} يوماً</div>'
        f'<div>عليهم ذهب<b>{_nf.f2(kv.g(sum(r["gold"] for r in rows)))}</b>'
        f'{u}</div><div>عليهم نقد<b>{_nf.f2(sum(r["cash"] for r in rows))}</b>'
        'ريال</div>')
    seg = (f'<a href="{_e(_cust_link(base, x["side"], **keep))}">→ '
           f'{_e(trm["plural"])}</a><a class="on" href="#">المتأخرون في '
           'السداد</a>')
    tools = (
        '<form class="tools" method="get" action="' + _e(base) + '">'
        + "".join(f'<input type="hidden" name="{k}" value="{_e(v)}">'
                  for k, v in (("tab", "customers"), ("side", x["side"]),
                               ("party", keep["party"]), ("act", keep["act"]),
                               ("late", "1")) if v)
        + f'<label>لم يسدّد منذ أكثر من <input type="number" name="days" '
          f'min="1" max="3650" value="{days}" style="width:80px"> يوماً'
          '</label><button type="submit">عرض</button></form>')
    if not rows:
        return ('<div class="empty">لا متأخرين في هذه المدة</div>', summary,
                tools, seg)
    trs = []
    for r in rows:
        href = _e(_cust_link(base, x["side"], **keep, who=r["account_id"]))
        s_ = _e(f'{r["name"]} {r.get("code") or ""} {r["phone"]}'.lower())
        trs.append(
            f'<tr class="crow go" data-href="{href}" data-s="{s_}">'
            f'<td class="n"><a class="who" href="{href}">{_e(r["name"])}</a>'
            f'</td><td>{_e(r["phone"] or "—")}</td>'
            f'<td>{_e(r["last_paid"] or "لم يسدّد أبداً")}</td>'
            f'<td class="late"><b>{r["days"]:,}</b>'
            + (" <small>منذ آخر بيع</small>" if r["never"] else "") + '</td>'
            f'<td>{_nf.f2(kv.g(r["gold"])) if r["gold"] > 0.005 else "—"}</td>'
            f'<td>{_nf.f2(r["cash"]) if r["cash"] > 0.005 else "—"}</td></tr>')
    body = ("<table><thead><tr>" + "".join(
        f"<th>{h}</th>" for h in (_e(trm["one"]), "الجوال", "آخر سداد",
                                  "الأيام", f"عليه ذهب ({u})",
                                  "عليه نقد (ريال)"))
        + "</tr></thead><tbody>" + "".join(trs) + "</tbody></table>")
    return body, summary, tools, seg


def board_offline_urls(conn, base):
    """[(الرابط، كل كم ثانية)] صفحات الجهات بأقسامها — كما تطلبها أزرارها."""
    from models import aging
    from models import customer_board as cb
    out = []
    for k, _t in cb.party_types(conn):
        p = None if k == "customer" else k
        for side in ("gold", "cash"):
            if (k, side) != ("customer", "gold"):     # تلك أُدرجت أصلاً
                out.append((_cust_link(base, side, party=p), 300))
        out.append((_cust_link(base, "aging", party=k), 300))
        if cb.mode_of(conn, k) == cb.SALE and k != "partner":
            out += [(_cust_link(base, side, party=p, late="1"), 300)
                    for side in ("gold", "cash")]
    # 5.12.113: أعمار الديون — الكل ثم كل نشاط
    return out + [(_cust_link(base, "aging"), 300)] + [
        (_cust_link(base, "aging", cat=aging.ACT + a), 300)
        for a in cb.ACT_LABEL]


def who_offline_urls(conn, base):
    """[(رابط نشاط الاسم، حساباته)] — للقسمين: الذهب والنقد."""
    from models import customer_board as cb
    out = []
    for k, _t in cb.party_types(conn):
        p = None if k == "customer" else k
        for m in cb.shown_members(conn, k):
            out += [(_cust_link(base, side, party=p, who=m["account_id"]),
                     m["account_ids"]) for side in ("gold", "cash")]
    return out


def _board_title(conn, query, base):
    from models import customer_board as cb
    x = _board_ctx(conn, query, base)
    if x["cat"]:
        from models import aging
        return f"أعمار الديون — {aging.category_label(conn, x['cat'])}"
    return cb.terms(x["party"], x["mode"])["title"]


def _board(conn, query, base):
    from models import customer_board as cb
    from services import karat_view as kv
    # «نظرة عامة» أُلغيت من الرابط (4.89) — ورابطها المحفوظ يفتح الذهب
    x = _board_ctx(conn, query, base)
    side, frm, to, all_ = x["side"], x["from"], x["to"], x["all"]
    party, srt, keep = x["party"], x["sort"], x["keep"]
    res = ({"rows": [], "mode": x["mode"]} if side == "aging" else
           cb.board(conn, x["d_from"], to, party, x["mode"], once=True))
    trm = cb.terms(party, res["mode"])
    buy = trm["buy"]
    rows = res["rows"]
    # 5.12.106: من تعاملهم نقدٌ كله (مشتريات نقدية) يُفتح لهم قسم النقد —
    # لا جدول ذهبٍ كله أصفار
    no_gold = side in ("gold", "cash") and cb.only_cash(rows)
    side = "cash" if no_gold else side

    def fmt(sd, v):
        return _nf.f2(kv.g(v)) if sd == "gold" else _nf.f2(v)

    def pct(v):
        return "—" if v is None else f"{v:,.1f}%"

    def grade(gr):
        return f'<span class="{_GRADE_CSS.get(gr, "")}">{_e(gr)}</span>'

    def srch(r):
        return _e(f'{r["name"]} {r.get("code") or ""}'.lower())

    seg = "".join(
        '<span class="off" title="لا حركة ذهب لهم">الذهب</span>'
        if k == "gold" and no_gold else
        f'<a class="{"on" if side == k else ""}" href="'
        f'{_e(_cust_link(base, k, **(dict(keep, cat=_act_cat(x)) if k == "aging" else keep)))}">{t}</a>'
        for k, t in (("gold", "الذهب"), ("cash", "النقد"),
                     ("aging", "أعمار الديون")))
    tools = (
        f'<form class="tools" method="get" action="{_e(base)}">'
        '<input type="hidden" name="tab" value="customers">'
        f'<input type="hidden" name="side" value="{_e(side)}">'
        '<input type="hidden" name="f" value="1">'
        + (f'<input type="hidden" name="party" value="{_e(party)}">'
           if keep["party"] and not _act_cat(x) else "")
        + (f'<input type="hidden" name="cat" value="{_e(x["cat"])}">'
           if _act_cat(x) else "")
        + (f'<input type="hidden" name="act" value="{_e(keep["act"])}">'
           if keep["act"] else "") +
        f'<label>من <input type="date" name="from" value="{_e(frm)}"></label>'
        f'<label>إلى <input type="date" name="to" value="{_e(to)}"></label>'
        f'<label><input type="checkbox" name="all" value="1"'
        f'{" checked" if all_ else ""}> منذ البداية</label>'
        '<label>الترتيب <select name="sort" data-auto>' + "".join(
            f'<option value="{k}"{" selected" if srt == k else ""}>{t}</option>'
            for k, t in (("remaining", "الأعلى رصيداً"),
                         ("paid", "الأعلى سداداً"),
                         ("sales", f'الأعلى {trm["sales"][2:]}'),
                         ("name", "بالاسم")))
        + '</select></label>'
        '<button type="submit">عرض</button></form>')
    if side == "aging":
        return _aging(conn, query, base, to, dict(keep, cat=_act_cat(x)),
                      tools, seg, x["cat"])

    # اللوحات: كالشاشة — الذهب إلا في قسم النقد
    ps = "cash" if side == "cash" else "gold"
    tot = {k: sum(r[ps][k] for r in rows) for k in cb.KINDS}
    s = cb._side(tot, ps)
    u = _e(kv.unit()) if ps == "gold" else "ريال"
    active = sum(1 for r in rows if r["active"])
    owing = sum(1 for r in rows if r[ps]["remaining"] > 0.005)
    # في كل قسمٍ من له فيه حركة كالشاشة — ومن سواه يجده البحث باسمه
    here = sum(1 for r in rows if cb.moved(r, ps))
    summary = (
        f'<div>{_e(trm["plural"])}<b>{here:,}</b>{active:,} بحركة من '
        f'{len(rows):,}</div>'
        f'<div>{trm["sales"]}<b>{fmt(ps, s["sales"])}</b>{u} · صافيها '
        f'{fmt(ps, s["net"])}</div>'
        f'<div class="out">المرتجع<b>{fmt(ps, s["returns"])}</b>{u} · '
        f'{pct(s["ret_pct"])}</div>'
        f'<div class="in">السداد<b>{fmt(ps, s["paid"])}</b>{u} · '
        f'{pct(s["paid_pct"])} من المستحق</div>'
        f'<div>الباقي<b>{fmt(ps, s["remaining"])}</b>{u} · '
        + (f'لهم رصيد: {owing:,}</div>' if buy else f'على {owing:,} '
           + _e(cb.COUNT_WORD.get(party, "جهة")) + "</div>"))
    # 5.11.19: المتأخرون في السداد — كتنبيه البرنامج
    try:
        late = [] if buy else cb.late_payers(conn, etype=party, once=True)
        if late:
            # 5.12.106: النقر على اللوحة يعرض من هم — كشاشة البرنامج
            href = _cust_link(base, side, **keep, late="1")
            summary += (f'<a class="tap" href="{_e(href)}"><div class="out">'
                        f'⚠ متأخرون في السداد<b>{len(late):,}</b>لم يسدّدوا'
                        f' منذ أكثر من {cb.late_days(conn)} يوماً ‹</div></a>')
    except Exception:                            # noqa: BLE001
        pass

    # الترتيب المختار — الافتراضي: الأعلى مديونيةً أولاً (4.89)
    other = "cash" if side == "gold" else "gold"
    if srt == "name":
        rows = sorted(rows, key=lambda r: r["name"])
    else:
        rows = sorted(rows, key=lambda r: (-r[side][srt], -r[other][srt],
                                           r["name"]))
    rows.sort(key=lambda r: not cb.moved(r, side))
    # 5.12.97: بلا عمود «رصيد سابق» — الباقي يشمله أصلاً (سابق + صافي
    # المبيعات − السداد + حركات أخرى)، فما كان على العميل قبل الفترة في
    # باقيه مباشرةً. و«حركات أخرى» تُخفى إن خلَت
    show_other = any(abs(r[side]["other"]) > 0.005 for r in rows)
    cols = [(trm["one"], None),
            (trm["sales"], "sales"), ("المرتجع", "returns"),
            (trm["net"], "net"), ("السداد", "paid"),
            ("حركات أخرى", "other"), ("الباقي", "remaining"),
            ("نسبة المرتجع", "ret_pct"), ("نسبة السداد", "paid_pct"),
            ("آخر سداد", "last"), ("التقدير", "grade")]
    cols = [c for c in cols
            if (c[1] != "other" or show_other)
            and not (buy and c[1] == "grade")]
    head = [c[0] for c in cols]

    def _href(r):
        return _cust_link(base, side, **keep, who=r["account_id"])

    def cell(r, key, x):
        if key is None:
            return (f'<td class="n"><a class="who" href="{_e(_href(r))}">'
                    f'{_e(r["name"])}</a></td>')
        if key in ("ret_pct", "paid_pct"):
            warn = (key == "ret_pct" and x[key] is not None
                    and x[key] >= 20)
            return f'<td{" class=late" if warn else ""}>{pct(x[key])}</td>'
        if key == "last":
            return f'<td>{_e(r["last_paid"] or "—")}</td>'
        if key == "grade":
            return f'<td>{grade(x["grade"])}</td>'
        if key == "remaining":
            cr = " cr" if x[key] < -0.005 else ""
            return f'<td class="rem{cr}">{fmt(side, x[key])}</td>'
        return f'<td>{fmt(side, x[key])}</td>'
    trs = [f'<tr class="crow go{"" if cb.moved(r, side) else " idle"}" '
           f'data-href="{_e(_href(r))}" '
           f'data-s="{srch(r)}">'
           + "".join(cell(r, k, r[side]) for _t, k in cols) + "</tr>"
           for r in rows]
    t2 = cb._side({k: sum(r[side][k] for r in rows) for k in cb.KINDS},
                  side)

    def tcell(key):
        if key is None:
            return f'<td class="n">الإجمالي ({here})</td>'
        if key in ("ret_pct", "paid_pct"):
            return f"<td>{pct(t2[key])}</td>"
        if key in ("last", "grade"):
            return "<td></td>"
        return f"<td>{fmt(side, t2[key])}</td>"
    foot = ('<tr class="tot">' + "".join(tcell(k) for _t, k in cols)
            + "</tr>")
    if not here:
        return ('<div class="empty">لا حركة في هذه الفترة</div>', summary,
                tools, seg)
    body = ("<table><thead><tr>"
            + "".join(f"<th>{_e(h)}</th>" for h in head)
            + "</tr></thead><tbody>" + "".join(trs) + "</tbody><tfoot>"
            + foot + "</tfoot></table>")
    return body, summary, tools, seg


def _act_cat(x):
    """فئة النشاط المختارة في «أعمار الديون» — أو None (الكل أو جهة)."""
    from models import aging
    return x["cat"] if str(x["cat"]).startswith(aging.ACT) else None


def _aging(conn, query, base, to, keep, tools, seg, cat):
    """أعمار الديون كما في البرنامج (`models.aging`): رصيد كل جهةٍ
    موزَّعاً على فئاته العمرية حتى تاريخ «إلى» — الذهب أولاً ثم الأجور.
    و`cat` الفئة (5.12.113): الكل أو نشاطٌ أو جهة — ومع كلٍّ نشاطه."""
    from models import aging
    from services import karat_view as kv
    dim = query.get("dim") if query.get("dim") in (
        "both", "gold", "cash") else "both"
    rows = aging.listing(conn, cat, to)
    owed = aging.owed_to_them(conn, cat)
    t = aging.totals(rows)
    dims = "".join(
        f'<a class="{"on" if dim == k else ""}" href="'
        f'{_e(_cust_link(base, "aging", dim=k, **keep))}">'
        f'{x}</a>'
        for k, x in (("both", "نقد وذهب معاً"), ("gold", "الذهب فقط"),
                     ("cash", "النقد فقط")))
    tools = (tools.replace('name="side" value="aging">',
                           'name="side" value="aging">'
                           f'<input type="hidden" name="dim" value="{dim}">')
             + f'<nav class="seg">{dims}</nav>')
    labels = aging.BUCKET_LABELS
    # الجدول وحده (4.89): بلا لوحات الملخّص — والأقدم ديناً أولاً بحسب
    # البُعد المعروض (أقدم دين ذهبٍ في «الذهب فقط» وهكذا)
    summary = ""

    def _oldest(r):
        od = aging.ages(r, dim)[1]
        return (od is None, -(od or 0), -abs(r["cash"]), -abs(r["gold"]))
    rows = sorted(rows, key=_oldest)
    both = dim == "both"
    head = ["الجهة", "النشاط", "الجوال", "أحدث دين", "أقدم دين"]
    if dim in ("both", "gold"):
        head += [(f"ذهب {b}" if both else b) for b in labels] + [
            "إجمالي الذهب"]
    if dim in ("both", "cash"):
        head += [(f"أجور {b}" if both else b) for b in labels] + [
            "إجمالي الأجور"]
    head.append("لنا عليهم" if owed else "له علينا")

    def g(x):
        return _nf.f2(kv.g(x)) if x else ""

    def c(x):
        return _nf.f2(x) if x else ""

    trs = []
    for r in rows:
        nd, od = aging.ages(r, dim)
        cells = [f'<td class="n">{_e(r["name"])}</td>',
                 f'<td>{_e(r["activity_label"])}</td>',
                 f'<td>{_e(r["phone"] or "—")}</td>',
                 f'<td>{"—" if nd is None else nd}</td>',
                 f'<td>{"—" if not od else od}</td>']
        if dim in ("both", "gold"):
            cells += [f"<td>{g(x)}</td>" for x in r["gold_buckets"]]
            cells.append(f'<td class="rem">{g(r["gold"])}</td>')
        if dim in ("both", "cash"):
            cells += [f"<td>{c(x)}</td>" for x in r["cash_buckets"]]
            cells.append(f'<td class="rem">{c(r["cash"])}</td>')
        cr = []
        if r["cash_credit"]:
            cr.append(f"نقد {_nf.f2(abs(r['cash_credit']))}")
        if r["gold_credit"]:
            cr.append(f"ذهب {_nf.f2(kv.g(abs(r['gold_credit'])))}")
        cells.append(f'<td class="cr">{" · ".join(cr) or "—"}</td>')
        # المتعثّر يُلوَّن كالشاشة: العين تلتقطه قبل الأرقام
        tone = (' style="color:#9A1414"' if r["days"] >= 91 else
                ' style="color:#5E4A0C"' if r["days"] >= 61 else "")
        s_ = _e(f'{r["name"]} {r.get("code") or ""}'.lower())
        trs.append(f'<tr class="crow" data-s="{s_}"{tone}>'
                   + "".join(cells) + "</tr>")
    if not rows:
        return ('<div class="empty">لا أرصدة قائمة</div>',
                summary, tools, seg)
    tot = ['<td class="n">الإجمالي</td>'] + ["<td>—</td>"] * 4
    if dim in ("both", "gold"):
        tot += [f"<td>{_nf.f2(kv.g(x))}</td>" for x in t["gold_buckets"]]
        tot.append(f"<td>{_nf.f2(kv.g(t['gold']))}</td>")
    if dim in ("both", "cash"):
        tot += [f"<td>{_nf.f2(x)}</td>" for x in t["cash_buckets"]]
        tot.append(f"<td>{_nf.f2(t['cash'])}</td>")
    tot.append(f"<td>نقد {_nf.f2(abs(t['cash_credit']))}</td>"
               if t["cash_credit"] else "<td>—</td>")
    body = ("<table><thead><tr>"
            + "".join(f"<th>{_e(h)}</th>" for h in head)
            + "</tr></thead><tbody>" + "".join(trs) + "</tbody><tfoot>"
            + '<tr class="tot">' + "".join(tot) + "</tr></tfoot></table>")
    return body, summary, tools, seg


def _guide(conn, base, view, sort, imgs, unit, sort_sel):
    from models import models_catalog as mc
    from services import karat_view as kv
    models = mc.list_models(conn)
    if view == "in_stock":
        models = [m for m in models if m["in_count"]]
    elif view == "sold":
        models = [m for m in models if m["out_count"]]
    models = _sorted(models, sort, view)
    full = mc.full_catalog(conn)
    # 5.11.17: ترتيب الأبجدية وعدد القطع على البطاقة — فيُعاد الفرز على
    # الجوال نفسه فوراً بلا طلبٍ من الجهاز (ولا تُحفظ نسخةٌ لكل فرز)
    from models.models_catalog import model_key as _mk
    rank = {m["model"]: i for i, m in enumerate(
        sorted(models, key=lambda m: _mk(m["model"])))}

    def _cnt(m):
        return (m["in_count"] if view == "in_stock" else
                m["out_count"] if view == "sold" else m["count"])
    cards = []
    for m in models:
        name = m["model"]
        g = full.get(name, {"sold": [], "in_stock": []})
        sold = g["sold"] if view in ("all", "sold") else []
        stock = g["in_stock"] if view in ("all", "in_stock") else []
        keys = " ".join([str(name)] + [str(i["wo"]) for i in sold + stock]
                        + [str(i["holder"]) for i in sold]).lower()
        chips = []
        if view in ("all", "in_stock"):
            chips.append(f'<span class="chip in">بالخزنة {m["in_count"]}'
                         f' · {_w(m["in_weight"])}</span>')
        if view in ("all", "sold"):
            chips.append(f'<span class="chip out">عند المناديب'
                         f' {m["out_count"]} · {_w(m["out_weight"])}</span>')
        det = []
        if sold:
            det.append('<h3 class="out">طرف المناديب</h3><table><tr>'
                       '<th>الباركود</th><th>الوزن</th>'
                       '<th>مع من · التاريخ</th></tr>' + "".join(
                           f'<tr{_rk(i, True)}><td>{_e(i["wo"])}</td>'
                           f'<td class="n">{_w(i["reg"])}</td>'
                           f'<td>{_who(i["holder"], i["date"])}</td></tr>'
                           for i in sold) + '</table>')
        if stock:
            det.append('<h3 class="in">الموجود (متاح للبيع)</h3><table><tr>'
                       '<th>الباركود</th><th>الوزن</th><th>آخر دخول</th>'
                       '</tr>' + "".join(
                           f'<tr{_rk(i, False)}><td>{_e(i["wo"])}</td>'
                           f'<td class="n">{_w(i["reg"])}</td>'
                           f'<td class="n">{_e(i["date"])}</td></tr>'
                           for i in stock) + '</table>')
        n = len(sold) + len(stock)
        # 5.12.49: كل أطقم الموديل أحجارٌ (أحجار وأحجار بعد الخصم) — بكل
        # أطقمه لا المعروض منها، كالبرنامج تماماً (`mc.all_stones`)
        st = mc.all_stones(g["sold"] + g["in_stock"])
        cards.append(
            f'<article class="card" data-s="{_e(keys)}"'
            f' data-m="{_e(str(name).lower())}" data-k="{rank.get(name, 0)}"'
            f' data-c="{int(_cnt(m) or 0)}"'
            + (' data-st="1"' if st else "")
            + ("" if m.get("any_stones") else ' data-ns="1"')
            + f' data-ni="{int(m["in_count"] or 0)}"'
            f' data-no="{int(m["out_count"] or 0)}"'
            f' data-wi="{_nf.f2(kv.g(float(m["in_weight"] or 0)), sep=False)}"'
            f' data-wo="{_nf.f2(kv.g(float(m["out_weight"] or 0)), sep=False)}">'
            f'{_photo(base, name, imgs.get(_vkey(name)))}'
            f'<div class="b"><h2>الموديل {_e(name)}</h2>'
            f'<div class="chips">{"".join(chips)}'
            f'<span class="chip pick" style="display:none"></span></div>'
            + (f'<details><summary>التفاصيل — {n} قطعة</summary>'
               f'{"".join(det)}</details>' if det else "")
            + '</div></article>')
    n_in = sum(m["in_count"] for m in models)
    n_out = sum(m["out_count"] for m in models)
    w_in = sum(m["in_weight"] for m in models)
    w_out = sum(m["out_weight"] for m in models)
    summary = (f'<div>الموديلات<b data-sum="n">{len(models)}</b></div>'
               + (f'<div class="in">المتاح للبيع<b data-sum="in">{n_in} طقم'
                  f' · {_w(w_in)}</b></div>' if view != "sold" else "")
               + (f'<div class="out">عند المناديب<b data-sum="out">{n_out}'
                  f' طقم · {_w(w_out)}</b></div>' if view != "in_stock"
                  else ""))
    tools = (f'<form class="tools" method="get" action="{_e(base)}">'
             f'<input type="hidden" name="tab" value="guide">'
             f'<input type="hidden" name="view" value="{view}">'
             f'<label>الفرز: <select name="sort" data-auto>{sort_sel}'
             f'</select></label></form>')
    body = ("".join(cards) + '<div id="nost" class="empty" style="display:'
            'none;grid-column:1/-1">لا موديلات كل أطقمها أحجار</div>'
            if cards else '<div class="empty">لا موديلات</div>')
    return body, summary, tools


def _received(conn, query, base, view, sort, imgs, unit, sort_sel):
    from models import models_catalog as mc
    days = mc.received_days(conn, 120)
    day = query.get("day") if _DATE.match(query.get("day") or "") else ""
    d1 = query.get("from") if _DATE.match(query.get("from") or "") else ""
    d2 = query.get("to") if _DATE.match(query.get("to") or "") else ""
    if not (d1 and d2):
        day = day or (days[0]["date"] if days else "")
        d1 = d2 = day
    day_opts = "".join(
        f'<option value="{_e(d["date"])}"'
        f'{" selected" if d["date"] == day else ""}>{_e(d["date"])} — '
        f'{d["count"]} طقم · {d["models"]} موديل</option>' for d in days)
    tools = (f'<form class="tools" method="get" action="{_e(base)}">'
             f'<input type="hidden" name="tab" value="received">'
             f'<input type="hidden" name="view" value="{view}">'
             f'<select name="day" data-auto>{day_opts or "<option>لا وارد"}'
             f'</select>'
             f'<label>من <input type="date" name="from" value="'
             f'{_e(d1 if not day else "")}"></label>'
             f'<label>إلى <input type="date" name="to" value="'
             f'{_e(d2 if not day else "")}"></label>'
             f'<select name="sort" data-auto>{sort_sel}</select>'
             f'<button>عرض</button></form>')
    if not d1:
        return ('<div class="empty">لا وارد مسجَّل</div>', "", tools)
    res = mc.received(conn, d1, d2)
    models = []
    for m in res["models"]:
        # 5.12.49: «أحجار فقط» — كل أطقم الموديل في الفترة أحجار (كالبرنامج)
        if sort == "stones" and not mc.all_stones(m["items"]):
            continue
        if sort == "nostones" and not mc.no_stones(m["items"]):
            continue
        items = [i for i in m["items"]
                 if view == "all" or (view == "in_stock" and i["safe"])
                 or (view == "sold" and not i["safe"])]
        if not items:
            continue
        g = dict(m, items=items, count=len(items),
                 weight=round(sum(i["reg"] for i in items), 2))
        g["in_count"] = sum(1 for i in items if i["safe"])
        g["out_count"] = g["count"] - g["in_count"]
        models.append(g)
    models = _sorted(models, sort, view)
    cards = []
    for m in models:
        name = m["model"]
        keys = " ".join([str(name)] + [str(i["wo"]) for i in m["items"]]
                        + [str(i["holder"]) for i in m["items"]]).lower()
        rows = "".join(
            f'<tr{_rk(i, True)}><td>{_e(i["wo"])}</td>'
            f'<td class="n">{_w(i["reg"])}</td>'
            f'<td>{_who(i["holder"], i["date"], i["bulk"])}</td></tr>'
            for i in m["items"])
        cards.append(
            f'<article class="card" data-s="{_e(keys)}"'
            f' data-m="{_e(str(name).lower())}">'
            f'{_photo(base, name, imgs.get(_vkey(name)))}'
            f'<div class="b"><h2>الموديل {_e(name)}</h2>'
            f'<div class="chips"><span class="chip pick" style="display:none">'
            f'</span><span class="chip">{m["count"]} طقم ·'
            f' {_w(m["weight"])}</span>'
            + (f'<span class="chip in">بالخزنة {m["in_count"]}</span>'
               if m["in_count"] else "")
            + (f'<span class="chip out">عند الجهات {m["out_count"]}</span>'
               if m["out_count"] else "")
            + f'</div><details open><summary>أرقام الباركود</summary>'
              f'<table><tr><th>الباركود</th><th>الوزن</th>'
              f'<th>مع من الآن · الوارد</th></tr>{rows}</table>'
              f'</details></div></article>')
    span = d1 if d1 == d2 else f"{d1} ← {d2}"
    n_in = sum(m["in_count"] for m in models)
    n_out = sum(m["out_count"] for m in models)
    summary = (f'<div>الوارد في<b>{_e(span)}</b></div>'
               f'<div>الموديلات<b>{len(models)}</b></div>'
               f'<div class="in">بالخزنة<b>{n_in} طقم</b></div>'
               f'<div class="out">عند الجهات<b>{n_out} طقم</b></div>')
    body = "".join(cards) or (f'<div class="empty">لا وارد في {_e(span)}'
                              f'</div>')
    return body, summary, tools


def _csrf(token, secret):
    """رمز التحقّق في كل نموذج — صفحةٌ من موقعٍ آخر لا تعرفه فلا تكتب."""
    return hmac.new(secret.encode("utf-8"), f"csrf|{token}".encode("utf-8"),
                    hashlib.sha256).hexdigest()[:32]


def login_page(base, error=""):
    err = (f'<p style="color:#a4262c;margin:0 0 10px">{_e(error)}</p>'
           if error else "")
    return f"""<!DOCTYPE html>
<html dir="rtl" lang="ar"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="robots" content="noindex,nofollow">{_install_head(base)}<title>دخول</title>
<style>{_CSS}
.box{{max-width:340px;margin:12vh auto;background:#fff;border-radius:16px;
border:1px solid var(--line);padding:22px;text-align:center}}
.box input{{width:100%;padding:12px;font-size:20px;text-align:center;
letter-spacing:6px;border:1px solid var(--line);border-radius:10px;
margin:8px 0 12px}}
.box button{{width:100%;padding:12px;border:0;border-radius:10px;
background:var(--brown);color:#fff;font-size:16px}}</style></head><body>
<div class="box"><h2 style="margin:0 0 6px;color:var(--brown)">دليل
 الموديلات</h2><p style="color:var(--muted);margin:0 0 10px">أدخل رمز
 الدخول</p>{err}
<form method="post" action="{_e(base)}/login">
<input name="pin" type="password" inputmode="numeric" autocomplete="off"
 autofocus required minlength="4" maxlength="12">
<button>دخول</button></form></div></body></html>"""
