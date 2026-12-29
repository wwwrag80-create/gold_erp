# -*- coding: utf-8 -*-
"""اعتماد رابط المدير القديم نفسه على جهازٍ جديد (5.12.136).

انتقل البرنامج إلى كمبيوترٍ آخر فتغيّر عنوان الرابط، والمدير معه رابطٌ أرسله
لغيره وثبّته في جواله. يُلصق الرابط القديم في نافذة «رابط المدير» فيصير هو
رابط هذا الجهاز حرفاً بحرف. وهو جزآن:

  * **اسم الجهاز** (قبل أول نقطة): يُسمّى به هذا الجهاز في Tailscale.
  * **رمز الرابط** (بعد ``/m/``): يُحفظ في بيانات الحساب كما كان.

**لا يُفقد الرابط الحالي عند أي تعثّر**: الاسم أولاً ثم الرمز، وإن لم يُقبل
الاسم (ما زال للكمبيوتر القديم · حساب Tailscale آخر) أُعيد كما كان ولم يُمسّ
الرمز، ويقال ما يُفعل بالضبط.
"""
import re
import threading
import time
from urllib.parse import unquote

from services import models_web as mw

MACHINES = "https://login.tailscale.com/admin/machines"
_LINK = re.compile(
    r"(?<![A-Za-z0-9.-])([a-z0-9](?:[a-z0-9-]*[a-z0-9])?)"
    r"((?:\.[a-z0-9](?:[a-z0-9-]*[a-z0-9])?)+\.ts\.net)(?::443)?"
    r"/(m/)?([A-Za-z0-9_-]{16,64})(?![A-Za-z0-9_-])(/s(?![A-Za-z0-9/]))?",
    re.IGNORECASE | re.ASCII)
WAIT, STEP = 25.0, 1.0               # انتظار الاسم الجديد من Tailscale


def parse(text):
    """(اسم الجهاز كاملاً، الرمز، خاص؟) من رابطٍ ملصوق — أو None.

    يُقبل كما يُرسل في واتساب: معه كلام، أو صفحةٌ من صفحاته، أو الرابط
    الإضافي (``…/m/#الجهاز/الرمز``)."""
    m = _LINK.search(unquote(str(text or "")))
    if not m:
        return None
    if not m.group(3) and "#" not in unquote(str(text)):
        return None                      # عنوان ts.net آخر، لا رابط المدير
    return ((m.group(1) + m.group(2)).lower(), m.group(4),
            bool(m.group(5)) and not m.group(3))


def _fail(step, message, **more):
    return dict({"ok": False, "step": step, "message": message,
                 "url": "", "lan": ""}, **more)


def _taken(name):
    return _fail(
        "taken",
        f"الاسم «{name}» ما زال محجوزاً للكمبيوتر القديم في Tailscale",
        page=MACHINES, name=name)


def _rename(name):
    r = mw.RUNNER(["set", "--hostname=" + name], 25)
    if r is None:
        return "Tailscale غير مثبّت"
    code, out = r
    if code == 0:
        return ""
    if "flag provided but not defined" in out or "unknown" in out.lower():
        return "نسخة Tailscale على هذا الجهاز قديمة — حدّثها ثم أعد المحاولة"
    last = [x for x in out.strip().splitlines() if x.strip()]
    return (last[-1] if last else "رفض Tailscale تغيير الاسم")[:200]


def _wait(ok):
    end, dns = time.monotonic() + WAIT, ""
    while True:
        dns = (mw.ts_status().get("dns") or "").lower()
        if ok(dns) or time.monotonic() >= end:
            return dns
        time.sleep(STEP)


def _take_name(host, ts):
    """يسمّي هذا الجهاز باسم القديم — None إن نجح، وإلا سببٌ واضح."""
    cur = ts["dns"].lower()
    if cur == host:
        return None
    name, net = host.split(".", 1)
    if cur.split(".", 1)[-1] != net:
        return _fail(
            "account", "Tailscale على هذا الجهاز مسجّلٌ بحسابٍ غير حساب الرابط"
            " القديم", want=net, have=cur.split(".", 1)[-1])
    if host in (ts.get("peers") or ()):
        return _taken(name)
    why = _rename(name)
    if why:
        return _fail("set", why, page=MACHINES, name=name)
    got = _wait(lambda d: d == host or (d and d != cur))
    if got == host:
        return None
    # صار «الاسم-1» (الاسم محجوز) أو لم يتغيّر (سُمّي يدوياً في الموقع):
    # يعود كما كان — فلا ينقطع الرابط الذي يعمل الآن
    _rename(ts.get("host") or cur.split(".", 1)[0])
    if got != cur:
        _wait(lambda d: d == cur)
        return _taken(name)
    return _fail("fixed_name", "اسم هذا الجهاز مثبّتٌ في موقع Tailscale — "
                 "فيُغيَّر من هناك", page=MACHINES, name=name)


def adopt(text, username=None):
    """يعتمد الرابط الملصوق رابطاً لهذا الجهاز. يُستدعى في خيطٍ خلفي."""
    if threading.current_thread() is threading.main_thread():
        raise RuntimeError("اعتماد الرابط ينتظر Tailscale — لا يجري على خيط"
                           " الواجهة")
    from database.database import db
    from services import tenant_db
    p = parse(text)
    if not p:
        raise ValueError("هذا ليس رابط المدير كاملاً — انسخه من جوالك كما هو:"
                         " فيه ts.net ثم /m/ ثم الرمز")
    host, tok, private = p
    other = mw._locate_tenant(tok)
    if other and other != tenant_db.active_tenant():
        raise ValueError("هذا رابط حسابٍ آخر على هذا الجهاز — ادخل بذلك"
                         " الحساب ثم اعتمده منه")
    ts = mw.ts_status()
    if not ts.get("installed"):
        return _fail("no_ts", "Tailscale غير مثبّت على هذا الجهاز — ثبّته"
                     " وسجّل الدخول بحساب الرابط القديم نفسه")
    if not ts.get("running") or not ts.get("dns"):
        return _fail("ts_off", "Tailscale غير متصل — سجّل الدخول فيه بحساب"
                     " الرابط القديم نفسه ثم أعد المحاولة",
                     login_url=ts.get("login_url") or "")
    bad = _take_name(host, ts)
    if bad:
        return bad
    with db() as conn:
        if mw._get(conn, mw.K_TOKEN).strip() != tok:
            mw._set(conn, mw.K_TOKEN, tok, username)
        mw.ensure_token(conn)
        mode = mw.settings(conn)["mode"]
        if private or mode == "lan":
            mode = mw.set_mode(conn, "serve" if private else "funnel", username)
        mw._set(conn, mw.K_TS_DNS, host)
        mw._audit(conn, username, "اعتماد رابط المدير القديم نفسه")
    mw._LOCATED.clear()
    r = mw.activate(username)
    r["adopted"] = True
    try:                                 # 5.12.137: ويُراقَب وصوله للجوالات
        from services import link_keeper
        link_keeper.public_now()
    except Exception:                                # noqa: BLE001
        pass
    return r
