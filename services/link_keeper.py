# -*- coding: utf-8 -*-
"""رابط المدير يعمل دائماً (5.8.5) — ولو انطفأت الشاشة أو غاب المستخدم.

الرابط يُعرض من هذا الجهاز نفسه (`photo_server` + Tailscale)، فما يوقفه
أربعة أشياء — ولكلٍّ علاجه هنا، وكلها تلقائية ما دام الرابط مفعّلاً
وخيار «الرابط يعمل دائماً» مختاراً (الافتراضي):

1. **نوم الجهاز من الخمول**: طلبُ «النظام مطلوب» من ويندوز
   (`SetThreadExecutionState`) — كما تفعل برامج البثّ والخوادم: الشاشة
   تنطفئ كالمعتاد وتُقفل، والجهاز يبقى يعمل ومتصلاً. يُرفع الطلب فور
   إيقاف الرابط أو الخيار. وإغلاقُ غطاء الحاسب المحمول وهو على الكهرباء
   لا يُنيمه (يُعاد إعداده السابق عند الإيقاف).
2. **نومٌ أو انقطاعٌ حدث فعلاً** (زرّ السكون، أو بطارية): حارسٌ يلاحظ
   القفزة في الوقت عند الاستيقاظ أو توقّف الخادم — فيعيد تشغيل الرابط
   وتوجيه Tailscale بلا لمسة.
3. **إغلاق نافذة البرنامج**: تُخفى النافذة إلى جوار الساعة (أيقونة البرنامج)
   ويبقى الرابط يعمل — والخروج النهائي من قائمة الأيقونة.
4. **إعادة تشغيل الجهاز** (تحديثات ويندوز): البرنامج يبدأ مع ويندوز،
   والرابط يعمل من شاشة الدخول نفسها قبل أن يدخل أحد.

خارج ويندوز (الفحص) كل ما يخصّ النظام لا يفعل شيئاً.
"""
import json
import os
import sys
import threading
import time

K_ALWAYS = "link_always_on"            # "0" = المستخدم أوقف الخيار
K_LID_PREV = "link_lid_prev"           # إعداد الغطاء قبل أن يغيّره البرنامج
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_NAME = "GoldERP_ManagerLink"
CHECK_EVERY = 5                        # ثانية بين كل فحص (5.12.2: لحظةً بلحظة)
WAKE_GAP = 120                         # قفزة وقتٍ أطول من هذا = استيقظ الجهاز

ES_CONTINUOUS = 0x80000000
ES_SYSTEM_REQUIRED = 0x00000001
ES_AWAYMODE_REQUIRED = 0x00000040

_STATE = {"thread": None, "awake": False, "stop": None, "poke": None,
          "last": 0.0, "restarts": 0, "lid": False,
          # 5.12.1: حارس الطريق (آخر فحصٍ ونتيجته)
          "route_at": 0.0, "route": {}, "routing": False, "reapplied": 0.0,
          "ts_at": 0.0, "name_at": 0.0, "ts_v": None, "local_fails": 0,
          "ts_up_at": 0.0, "log": []}
# 5.12.2: الحارس لحظةً بلحظة — طبقاتٌ بحسب كلفتها:
ROUTE_EVERY = 5                        # البرنامج يردّ على الرابط؟ كل 5 ثوانٍ
TS_EVERY = 15                          # Tailscale متصلٌ وموجّهٌ إلى البرنامج؟
NAME_EVERY = 30                        # الاسم الثابت نفسه يفتح البرنامج؟
REAPPLY_GAP = 60                       # إعادة التوجيه بعد ردٍّ خاطئ: مرةً في الدقيقة
HANG_FAILS = 3                         # ثلاثة ردودٍ فاشلة متتالية = الخادم عالق
TS_UP_GAP = 600                        # إعادة وصل Tailscale الموقوف: كل 10 دقائق
LOG_KEEP = 60                          # آخر أحداث الحارس
# 5.12.137: من الإنترنت كما يفتحه الجوال (`link_public`) — في خيطٍ وحده
PUB_OK, PUB_BAD = 300, 45              # كل خمس دقائق وهو يصل، وإلا كل 45 ثانية
PUB_PUSH, PUB_PUSH_GAP = 180, 1800     # لا يصل منذ 3 دقائق: يُعاد نشر العنوان
_PUB = {"host": "", "r": {}, "at": 0.0, "bad": 0, "since": 0.0,
        "pushed": 0.0, "run": False}
_LOCK = threading.Lock()


def is_windows():
    return sys.platform.startswith("win")


# ══════════════════════════ الإعدادات ══════════════════════════
def _get(key, default=""):
    try:
        from database.database import db
        from models.fiscal import get_setting
        with db(readonly=True) as conn:
            return get_setting(conn, key, default)
    except Exception:                                  # noqa: BLE001
        return default


def _set(key, value, username="system"):
    try:
        from database.database import db
        from models.fiscal import set_setting
        with db() as conn:
            set_setting(conn, key, value, username)
        return True
    except Exception:                                  # noqa: BLE001
        return False


def link_on():
    """هل رابط المدير مفعّل؟"""
    try:
        from services import models_web as mw
        return _get(mw.K_ENABLED, "0") == "1"
    except Exception:                                  # noqa: BLE001
        return False


def always_on():
    """خيار «الرابط يعمل دائماً» (مختارٌ افتراضاً)."""
    return str(_get(K_ALWAYS, "1") or "1") != "0"


def active():
    """الرابط مفعّل والخيار مختار — فيعمل كل ما في هذا الملف."""
    return link_on() and always_on()


def set_always_on(on, username=None):
    _set(K_ALWAYS, "1" if on else "0", username or "system")
    apply_now()


# ══════════════════════════ 1) لا نوم من الخمول ══════════════════════════
def _execution_state(flags):
    """`SetThreadExecutionState` — يعيد True إن قبله ويندوز."""
    if not is_windows():
        return False
    try:
        import ctypes
        fn = ctypes.windll.kernel32.SetThreadExecutionState
        fn.restype = ctypes.c_uint
        return bool(fn(ctypes.c_uint(flags)))
    except Exception:                                  # noqa: BLE001
        return False


def _hold_awake(on):
    """يُنادى من خيط الحارس نفسه (الطلب يخصّ الخيط الذي طلبه)."""
    if on:
        # «وضع الغياب» حيث يسمح به ويندوز: زرّ السكون يطفئ الشاشة والصوت
        # ويبقي الجهاز يعمل — وإلا فطلب «النظام مطلوب» وحده
        ok = _execution_state(ES_CONTINUOUS | ES_SYSTEM_REQUIRED
                              | ES_AWAYMODE_REQUIRED) or \
            _execution_state(ES_CONTINUOUS | ES_SYSTEM_REQUIRED)
        _STATE["awake"] = ok
    elif _STATE["awake"]:
        _execution_state(ES_CONTINUOUS)
        _STATE["awake"] = False


# غطاء الحاسب المحمول على الكهرباء: «لا شيء» بدل «سكون» ما دام الرابط يعمل
def _powercfg(args, timeout=15):
    import subprocess
    kw = {}
    if is_windows():
        kw["creationflags"] = 0x08000000            # بلا نافذة سوداء
    r = subprocess.run(["powercfg"] + list(args), capture_output=True,
                       timeout=timeout, **kw)
    out = (r.stdout or b"").decode("utf-8", "replace")
    return r.returncode, out


def _lid_ac():
    """إعداد الغطاء الحالي على الكهرباء (0 لا شيء · 1 سكون · 2 إسبات ·
    3 إيقاف) — من آخر قيمتين ست عشريتين في الناتج (الكهرباء ثم البطارية)
    فلا تهمّ لغة ويندوز."""
    import re
    code, out = _powercfg(["/query", "SCHEME_CURRENT", "SUB_BUTTONS",
                           "LIDACTION"])
    vals = re.findall(r"0x([0-9a-fA-F]{8})", out)
    if code != 0 or len(vals) < 2:
        return None
    return int(vals[-2], 16)


def _set_lid_ac(value):
    code, _o = _powercfg(["/setacvalueindex", "SCHEME_CURRENT",
                          "SUB_BUTTONS", "LIDACTION", str(int(value))])
    if code == 0:
        _powercfg(["/setactive", "SCHEME_CURRENT"])
    return code == 0


def _hold_lid(on):
    if not is_windows():
        return
    try:
        if on and not _STATE["lid"]:
            cur = _lid_ac()
            if cur is None:
                return
            if cur != 0:
                prev = _get(K_LID_PREV, "")
                if not prev:
                    _set(K_LID_PREV, json.dumps({"ac": cur}))
                _set_lid_ac(0)
            _STATE["lid"] = True
        elif not on:
            prev = _get(K_LID_PREV, "")
            if prev:
                try:
                    _set_lid_ac(int(json.loads(prev).get("ac", 1)))
                finally:
                    _set(K_LID_PREV, "")
            _STATE["lid"] = False
    except Exception:                                  # noqa: BLE001
        pass


# ══════════════════════════ 4) البدء مع ويندوز ══════════════════════════
def _exe_command():
    """أمر تشغيل البرنامج — نسخة exe وحدها (لا نسخة المطوّر)."""
    if not getattr(sys, "frozen", False):
        return ""
    return f'"{os.path.abspath(sys.executable)}"'


def autostart_registered():
    if not is_windows():
        return False
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
            v, _t = winreg.QueryValueEx(k, RUN_NAME)
            return bool(v)
    except Exception:                                  # noqa: BLE001
        return False


def set_autostart(on):
    """يسجّل البرنامج (أو يلغيه) في «بدء التشغيل» للمستخدم الحالي — بلا
    صلاحيات مدير."""
    if not is_windows():
        return False
    try:
        import winreg
        cmd = _exe_command()
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0,
                            winreg.KEY_SET_VALUE) as k:
            if on and cmd:
                winreg.SetValueEx(k, RUN_NAME, 0, winreg.REG_SZ, cmd)
            elif not on:
                try:
                    winreg.DeleteValue(k, RUN_NAME)
                except FileNotFoundError:
                    pass
        return True
    except Exception:                                  # noqa: BLE001
        return False


# ══════════════════════════ 2) الحارس ══════════════════════════
def _restart_link(why=""):
    """يعيد تشغيل الخادم وتوجيه Tailscale — في خيطٍ منفصل (قد يطول)."""
    if _STATE.get("restarting"):
        return False                     # إعادةٌ جارية — لا تتراكم

    def work():
        try:
            from services import models_web
            models_web.autostart(tries=6, wait=20)
        except Exception:                              # noqa: BLE001
            pass
        finally:
            _STATE["restarting"] = False
    _STATE["restarting"] = True
    _STATE["restarts"] += 1
    threading.Thread(target=work, daemon=True,
                     name=f"link-restart-{why or 'x'}").start()
    return True


def _server_alive():
    try:
        from services import photo_server
        return photo_server.current() is not None
    except Exception:                                  # noqa: BLE001
        return True


def tick(now=None):
    """فحصٌ واحد — يُنادى كل `CHECK_EVERY` ثانية من خيط الحارس.

    يعيد ما فعله (للفحص): awake/released/wake/server."""
    now = time.time() if now is None else now
    did = []
    on = active()
    if on and not _STATE["awake"]:
        _hold_awake(True)
        did.append("awake")
    elif not on and _STATE["awake"]:
        _hold_awake(False)
        did.append("released")
    elif on:
        _hold_awake(True)                # يُجدَّد الطلب (لا يضرّ تكراره)
    _hold_lid(on)
    last = _STATE["last"]
    _STATE["last"] = now
    # 5.12.108: عنوان الرابط لشاشة الحسابات عند المدير العام (إن اختير ذلك)
    try:
        from services import link_share
        if link_share.tick(now):
            did.append("share")
    except Exception:                                  # noqa: BLE001
        pass
    # 5.12.135: نسخةٌ سحابية واحدة مشفّرة — ليُفتح الرابط وهذا الجهاز مطفأ
    try:
        from services import link_cloud
        if link_cloud.tick(now):
            did.append("cloud")
    except Exception:                                  # noqa: BLE001
        pass
    if link_on():
        if last and now - last > WAKE_GAP:
            did.append("wake")           # استيقظ الجهاز — يعود الرابط
            _restart_link("wake")
            _STATE["route_at"] = now + 20      # ويُفحص الطريق بعدها
        elif not _server_alive():
            did.append("server")
            _restart_link("server")
        elif now - _STATE["route_at"] >= ROUTE_EVERY and \
                not _STATE.get("restarting"):
            did.append("route")
            _STATE["route_at"] = now
            _route_async()
        # 5.12.28: كل حركةٍ جديدة ← طرقةٌ فارغة توقظ الرابط على الجوال فيأخذ
        # الجديد من هذا الجهاز وشاشته مطفأة (والطرقة الأولى مع تشغيل البرنامج)
        if not _STATE.get("restarting") and _server_alive():
            try:
                from services import link_push
                why = link_push.tick(now)
                if why:
                    did.append("push")
            except Exception:                          # noqa: BLE001
                pass
    return did


# ══════════════════════════ 5) حارس الطريق (5.12.1) ══════════════════════════
# «الطريق إلى جهاز المصنع لا يصل (الوسيط يردّ بدل الجهاز)»: Tailscale على
# الجهاز متصلٌ ويستقبل الجوال — لكنه يوجّه إلى منفذٍ لم يعد البرنامج عليه
# (تغيّر بعد إعادة تشغيل أو تحديث)، أو مُسح توجيهه، أو اتصل Tailscale بعد
# أن توقّفت محاولات الإقلاع. كان لا يُصلح هذا إلا «تفعيل الرابط» باليد.
# الآن يُجرَّب الطريق كله من الجهاز نفسه كل دقيقتين: الخادم ← مسار الرابط ←
# توجيه Tailscale ← الاسم الثابت نفسه — ويُصلح ما انقطع وحده.

def _probe(url, timeout=10):
    """(رمز HTTP أو None, رؤوس الرد, نصّ الخطأ) — بلا وكيل."""
    import urllib.error
    import urllib.request
    op = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    req = urllib.request.Request(url, headers={"User-Agent": "LinkGuard"})
    try:
        with op.open(req, timeout=timeout) as r:
            return r.status, {k: v for k, v in r.headers.items()}, ""
    except urllib.error.HTTPError as e:
        return e.code, {k: v for k, v in (e.headers or {}).items()}, ""
    except Exception as e:                             # noqa: BLE001
        return None, {}, f"{type(e).__name__}: {e}"


def _ours(h):
    """ردٌّ من البرنامج نفسه (علامته X-MW: 1)؟

    5.12.3: **بلا تمييز حالة الحروف** — Tailscale (بلغة Go) يمرّر ردّ البرنامج
    لكنه يكتب اسم الرأس «X-Mw». كان الحارس يقرأ «X-MW» حرفياً فيظن الطريق
    مقطوعاً وهو سليم، فيعيد توجيه Tailscale كل دقيقة (فيقطعه لحظةً بنفسه)."""
    for k, v in (h or {}).items():
        if str(k).lower() == "x-mw":
            return str(v).strip() == "1"
    return False


def _log(text):
    """سجلّ الحارس: آخر ما انقطع وما أُصلح (للنافذة وشريط الحالة) — وملفٌّ
    صغير في مجلد السجلات يبقى بعد إغلاق البرنامج."""
    t = time.time()
    ev = {"at": t, "text": str(text)}
    log = _STATE.setdefault("log", [])
    if log and log[-1]["text"] == ev["text"] and t - log[-1]["at"] < 600:
        log[-1]["at"] = t                # الحدث نفسه يتكرّر: سطرٌ واحد
        return
    log.append(ev)
    del log[:-LOG_KEEP]
    try:
        import config
        d = os.path.join(str(config.BASE_DIR), "logs")
        os.makedirs(d, exist_ok=True)
        f = os.path.join(d, "link_guard.log")
        if os.path.exists(f) and os.path.getsize(f) > 256 * 1024:
            os.replace(f, f + ".1")
        with open(f, "a", encoding="utf-8") as fh:
            fh.write(time.strftime("%Y-%m-%d %H:%M:%S ", time.localtime(t))
                     + ev["text"] + "\n")
    except Exception:                                  # noqa: BLE001
        pass


def guard_log():
    """آخر أحداث الحارس — الأحدث أولاً."""
    return list(reversed(_STATE.get("log") or []))


def _hard_restart(port):
    """الخادم عالقٌ لا يردّ: يُغلق ويُفتح من جديد على المنفذ نفسه."""
    from services import models_web as mw, photo_server
    try:
        photo_server.stop()
    except Exception:                                  # noqa: BLE001
        pass
    addr = photo_server.ensure_running(port=port, wait=5)
    if addr:
        mw.register()
    return addr


def check_route(fix=True, full=False):
    """يفحص طريق الرابط ويُصلح ما انقطع — لحظةً بلحظة (5.12.2).

    كل نداء: البرنامج يعمل ويردّ على الرابط على هذا الجهاز. وكل 15 ثانية:
    Tailscale متصلٌ وموجّهٌ إلى منفذ البرنامج. وكل 30 ثانية: الاسم الثابت
    نفسه. (`full`: كل الطبقات الآن.)

    {"ok": True/False/None, "step", "title", "detail", "fixed": [...], "at"}
    """
    from services import models_web as mw, photo_server
    now = time.time()
    res = {"ok": None, "step": "", "title": "", "detail": "", "fixed": [],
           "at": now}

    def done(ok, step, title, detail=""):
        prev = _STATE.get("route") or {}
        res.update(ok=ok, step=step, title=title, detail=detail)
        if res["fixed"]:
            _log("أُصلح: " + "، ".join(_FIX_TEXT.get(f, f)
                                        for f in res["fixed"]))
        if ok is False and (prev.get("ok") is not False
                            or prev.get("step") != step):
            _log("انقطع: " + title + (f" — {detail}" if detail else ""))
        elif ok and prev.get("ok") is False:
            _log("عاد الرابط يعمل ✔")
        _STATE["route"] = dict(res)
        return res
    try:
        from database.database import db
        with db(readonly=True) as conn:
            st = mw.settings(conn)
    except Exception as e:                             # noqa: BLE001
        return done(None, "db", "تعذّر قراءة إعداد الرابط", str(e))
    if not (st["enabled"] and st["token"]):
        return done(None, "off", "رابط المدير موقوف")
    addr = photo_server.current()
    if not addr:
        if fix:
            _restart_link("route")
            res["fixed"].append("restart")
        return done(False, "server", "خادم الرابط متوقف — يُعاد تشغيله الآن")
    # مسار الرابط على الخادم (كان يغيب إن بدأ الخادم قبل تفعيل الرابط)
    if fix and mw.PREFIX not in getattr(photo_server, "_routes", {}):
        mw.register()
        res["fixed"].append("register")
    port, tok = addr[1], st["token"]
    path = f"/{mw.PREFIX}/{tok}/manifest.webmanifest"
    code, h, err = _probe(f"http://127.0.0.1:{port}{path}", 6)
    if not _ours(h):
        _STATE["local_fails"] = _STATE.get("local_fails", 0) + 1
        if fix and _STATE["local_fails"] >= HANG_FAILS:
            _STATE["local_fails"] = 0
            na = _hard_restart(port)
            res["fixed"].append("hard_restart")
            if na and na[1] != port:
                _STATE["ts_at"] = 0.0          # المنفذ تغيّر: يُوجَّه الآن
        return done(False, "local", "البرنامج لا يردّ على الرابط على هذا "
                    "الجهاز — يُعاد تشغيل خادمه", err or f"HTTP {code}")
    _STATE["local_fails"] = 0
    if st["mode"] not in ("funnel", "serve"):
        return done(True, "lan", "رابط المدير يعمل على الشبكة المحلية")
    if not full and now - _STATE.get("ts_at", 0.0) < TS_EVERY \
            and _STATE.get("ts_v"):
        ok, step, title, detail = _STATE["ts_v"]
        return done(ok, step, title, detail)
    _STATE["ts_at"] = now

    def ts_done(ok, step, title, detail=""):
        _STATE["ts_v"] = (ok, step, title, detail)
        return done(ok, step, title, detail)
    ts = mw.ts_status()
    if not ts.get("installed"):
        return ts_done(False, "no_ts", "Tailscale غير مثبّت على هذا الجهاز",
                       "الرابط يعمل على الشبكة المحلية وحدها")
    if ts.get("state") == "Stopped" and fix and \
            now - _STATE.get("ts_up_at", 0.0) >= TS_UP_GAP:
        # موصولٌ بحسابه لكنه موقوف (زرّ «قطع»): يُعاد وصله
        _STATE["ts_up_at"] = now
        mw.RUNNER(["up"], 30)
        res["fixed"].append("ts_up")
        ts = mw.ts_status()
    if not (ts.get("running") and ts.get("dns")):
        state = ts.get("state") or ""
        if state == "NeedsLogin" or ts.get("login_url"):
            return ts_done(False, "ts_login", "Tailscale على هذا الجهاز يحتاج "
                           "تسجيل الدخول", ts.get("login_url") or
                           "افتح Tailscale وسجّل الدخول بحسابك")
        return ts_done(False, "ts_off", "Tailscale على هذا الجهاز غير متصل",
                       "افتح Tailscale (أو أعد تشغيل الجهاز) — والبرنامج "
                       "يوجّه الرابط وحده فور اتصاله")

    def reroute(why):
        # بلا «serve reset»: النوع نفسه، فيُستبدل التوجيه في مكانه بلا انقطاع
        r = mw.ts_apply(st["mode"], port, reset=False)
        _STATE["reapplied"] = time.time()
        if r.get("ok"):
            mw._remember_ts(st["mode"], ts["dns"])
            res["fixed"].append(why)
        return r
    targets, funnel_on = mw.ts_targets()
    if port not in targets:
        if not fix:
            return ts_done(False, "ts_route", "Tailscale موجَّهٌ إلى منفذٍ آخر",
                           f"البرنامج على {port} — والتوجيه إلى "
                           f"{', '.join(map(str, sorted(targets))) or 'لا شيء'}")
        r = reroute("ts_route")
        if not r.get("ok"):
            return ts_done(False, "ts_route", "تعذّر توجيه Tailscale إلى "
                           "البرنامج", r.get("message") or "")
        _STATE["name_at"] = 0.0                # يُجرَّب الاسم الآن
    if st["mode"] == "funnel":
        public_now(PUB_OK if _PUB["r"].get("ok") else PUB_BAD)

    def good(step, title, detail):
        """سليمٌ على هذا الجهاز — فهل يصل إليه الجوال من الإنترنت؟ (5.12.137)"""
        pub = public_state(ts["dns"]) if st["mode"] == "funnel" else {}
        if pub.get("ok") is False:
            return ts_done(False, "public", pub["title"], pub["detail"])
        return ts_done(True, step, title, detail)
    warn = ""
    if st["mode"] == "funnel" and not funnel_on:
        warn = ("ميزة Funnel قد تكون غير مفعّلة في حساب Tailscale — بدونها "
                "لا يُفتح الرابط إلا على جوالٍ عليه Tailscale")
    if not full and now - _STATE.get("name_at", 0.0) < NAME_EVERY:
        prev = _STATE.get("ts_v")
        if prev and prev[1] == "ts_proxy" and not res["fixed"]:
            return ts_done(*prev)
        return good("ok", "رابط المدير يعمل ✔", warn)
    _STATE["name_at"] = now
    # الاسم الثابت نفسه من هذا الجهاز: ردٌّ بلا علامة البرنامج = Tailscale
    # يستقبل ولا يجد البرنامج ⇒ يُعاد التوجيه (مرةً في الدقيقة على الأكثر)
    url = f"https://{ts['dns']}{path}"
    code, h, err = _probe(url, 12)
    if code is not None and not _ours(h):
        # ردّان خاطئان متتاليان قبل أي إعادة توجيه — لا يُحكم بردٍّ عابر
        _STATE["name_fails"] = _STATE.get("name_fails", 0) + 1
    else:
        _STATE["name_fails"] = 0
    if code is not None and not _ours(h) and fix and \
            _STATE["name_fails"] >= 2 and \
            time.time() - _STATE["reapplied"] >= REAPPLY_GAP:
        reroute("ts_reroute")
        code, h, err = _probe(url, 12)
        if code is None or _ours(h):
            _STATE["name_fails"] = 0
    if code is not None and not _ours(h) and _STATE.get("name_fails", 0) < 2:
        _STATE["ts_at"] = _STATE["name_at"] = 0.0      # يُعاد التأكد بعد 5 ثوانٍ
        return good("ok", "رابط المدير يعمل ✔ (يُعاد التأكد)", warn)
    if code is not None and not _ours(h):
        return ts_done(False, "ts_proxy", "Tailscale يستقبل الجوال لكنه لا "
                       "يجد البرنامج", f"HTTP {code} — يُعاد التوجيه وحده")
    if code is None:
        # الاسم لا يُفتح من الجهاز نفسه (DNS أو شهادة) — لا يُحكم به
        return good("ok_local", "رابط المدير يعمل (البرنامج ← Tailscale)",
                    warn)
    return good("ok", "رابط المدير يعمل ✔", warn)


# ══════════ من الإنترنت كما يفتحه الجوال (5.12.137) ══════════
def public_state(host=""):
    """آخر حكمٍ على وصول الجوال إلى هذا العنوان — {} ما لم يُجرَّب بعد."""
    if host and _PUB["host"] != str(host).lower():
        return {}
    return dict(_PUB["r"])


def public_now(min_age=0):
    """يجرّب الطريق في الخلفية إن مضى على آخر تجربةٍ `min_age` ثانية."""
    if _PUB["run"] or time.time() - _PUB["at"] < min_age:
        return False
    _PUB["run"] = True

    def work():
        try:
            public_check()
        except Exception:                              # noqa: BLE001
            pass
        finally:
            _PUB["at"] = time.time()
            _PUB["run"] = False
    threading.Thread(target=work, daemon=True, name="link-public").start()
    return True


def public_check():
    """تجربةٌ واحدة الآن (في خيطٍ خلفي) — وتُحفظ لشريط الحالة والنافذة.

    عابرٌ لا يُحكم به: كان يصل ثم تعثّر مرةً ⇒ يُعاد التأكد. ولا يصل منذ ثلاث
    دقائق ⇒ يُطفأ النشر ويُشغَّل من جديد (كل نصف ساعة على الأكثر): العنوان لا
    يفتحه أحدٌ أصلاً، فلا ينقطع شيء، والرابط نفسه لا يتغيّر."""
    from database.database import db
    from services import link_public, models_web as mw, photo_server
    with db(readonly=True) as conn:
        st = mw.settings(conn)
        host = mw._get(conn, mw.K_TS_DNS).strip().lower()
    addr = photo_server.current()
    if not (st["enabled"] and st["token"] and st["mode"] == "funnel"
            and host and addr):
        _PUB["r"] = {}
        return {}
    if host != _PUB["host"]:
        _PUB.update(host=host, r={}, bad=0, since=0.0)
    r = link_public.probe(
        host, f"/{mw.PREFIX}/{st['token']}/manifest.webmanifest")
    if r["ok"] is None:
        return r                             # لا إنترنت هنا: يبقى آخر حكم
    if r["ok"]:
        if _PUB["r"].get("ok") is False:
            _log("وصل العنوان: الرابط يُفتح من الإنترنت ✔")
        _PUB.update(r=r, bad=0, since=0.0)
        return r
    now = time.time()
    _PUB["bad"] += 1
    _PUB["since"] = _PUB["since"] or now
    if _PUB["bad"] < 2 and _PUB["r"].get("ok"):
        return r
    _PUB["r"] = r
    if now - _PUB["since"] >= PUB_PUSH and \
            now - _PUB["pushed"] >= PUB_PUSH_GAP:
        _PUB["pushed"] = now
        if mw.ts_apply(st["mode"], addr[1]).get("ok"):
            _log("أُعيد نشر عنوان الرابط على الإنترنت")
    return r


_FIX_TEXT = {"restart": "إعادة تشغيل الرابط", "register": "تسجيل مسار الرابط",
             "hard_restart": "إعادة تشغيل خادم الرابط العالق",
             "ts_route": "توجيه Tailscale إلى منفذ البرنامج",
             "ts_reroute": "إعادة توجيه Tailscale",
             "ts_up": "إعادة وصل Tailscale"}


def _route_async():
    if _STATE.get("routing"):
        return False

    def work():
        try:
            check_route(True)
        except Exception:                              # noqa: BLE001
            pass
        finally:
            _STATE["routing"] = False
    _STATE["routing"] = True
    threading.Thread(target=work, daemon=True, name="link-route").start()
    return True


def route_state():
    """آخر نتيجةٍ لحارس الطريق (لشريط الحالة) — {} قبل أول فحص."""
    return dict(_STATE.get("route") or {})


def _loop(stop, poke):
    # طلب «النظام مطلوب» يخصّ الخيط الذي طلبه — فكل فحصٍ في هذا الخيط
    # وحده؛ ومن خارجه «نكزة» (`apply_now`) توقظه ليفحص الآن
    try:
        _STATE["last"] = time.time()
        # أول فحصٍ للطريق بعد 15 ثانية — بعد أن يُكمل الإقلاع توجيهه
        _STATE["route_at"] = time.time() + 15
        if link_on():
            _restart_link("start")           # الرابط يعود مع البرنامج
    except Exception:                                  # noqa: BLE001
        pass
    while not stop.is_set():
        try:
            tick()
        except Exception:                              # noqa: BLE001
            pass
        poke.wait(CHECK_EVERY)
        poke.clear()
    _hold_awake(False)


def start():
    """يبدأ الحارس مرةً واحدة (من الإقلاع، قبل الدخول) — ويُعيد True إن
    بدأ الآن."""
    with _LOCK:
        t = _STATE["thread"]
        if t is not None and t.is_alive():
            return False
        stop, poke = threading.Event(), threading.Event()
        _STATE["stop"], _STATE["poke"] = stop, poke
        t = threading.Thread(target=_loop, args=(stop, poke), daemon=True,
                             name="link-keeper")
        _STATE["thread"] = t
        t.start()
    try:
        sync_autostart()
    except Exception:                                  # noqa: BLE001
        pass
    return True


def started():
    t = _STATE["thread"]
    return t is not None and t.is_alive()


def stop():
    with _LOCK:
        ev, poke = _STATE["stop"], _STATE["poke"]
        if ev is not None:
            ev.set()
        if poke is not None:
            poke.set()


def sync_autostart():
    """البدء مع ويندوز يتبع الرابط والخيار معاً."""
    want = active()
    if want != autostart_registered():
        set_autostart(want)


def apply_now():
    """بعد تفعيل الرابط أو إيقافه أو تغيير الخيار: يُطبَّق كل شيء الآن."""
    if not started():
        start()
    elif _STATE["poke"] is not None:
        _STATE["poke"].set()             # الحارس يفحص الآن في خيطه
    try:
        sync_autostart()
    except Exception:                                  # noqa: BLE001
        pass


def status_text():
    """سطرٌ لنافذة الرابط يقول ما يُفعل الآن."""
    if not link_on():
        return "الرابط موقوف"
    if not always_on():
        return "الرابط يعمل والبرنامج مفتوح فقط (الخيار موقوف)"
    # سطرٌ واحد: النافذة تتسع لشاشات 768 بلا سطرٍ مقصوص (5.12.136)
    return ("الجهاز لا ينام (الشاشة تنطفئ عادياً) · يبقى بجوار الساعة · بلا"
            " إشعاراتٍ ولا سؤال")
