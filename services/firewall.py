# -*- coding: utf-8 -*-
"""جدار حماية ويندوز: هل يصل الجوال إلى هذا الجهاز؟ (5.12.98)

ويندوز يعدّ كل شبكةٍ **بلا إنترنت** «شبكةً عامة» ويمنع فيها كل داخل، ولو كان
البرنامج مسموحاً في الشبكة «الخاصة». فكان رمز التصوير يفتح حين تكون نقطة
الاتصال بها إنترنت، ولا يفتح حين تكون بلا إنترنت — والسبب الجدار لا الشبكة.

وقراءة «هل القاعدة موجودة؟» لا تكفي: قاعدة منعٍ واحدة لهذا البرنامج (تنشأ حين
يُضغط «إلغاء» في سؤال ويندوز الأول) تغلب كل سماح، وقاعدةٌ للشبكة الخاصة وحدها
لا تنفع في العامة. هنا تُقرأ القواعد نفسها من سجل ويندوز (بلا صلاحية مسؤول
وبلا نوافذ، وبأي لغة) ويُحسب الجواب كما يحسبه ويندوز لكل نوع شبكة.
"""
import ntpath
import sys

_BASE = r"SYSTEM\CurrentControlSet\Services\SharedAccess\Parameters\FirewallPolicy"
# نوع الشبكة ← مفتاحه في السجل. «الخاصة» اسمها القديم StandardProfile
PROFILES = {"Domain": "DomainProfile", "Private": "StandardProfile",
            "Public": "PublicProfile"}
BITS = {"Domain": 1, "Private": 2, "Public": 4}
TCP = "6"


def parse(text):
    """نص القاعدة «v2.31|Action=Allow|…» ← {حقل: [قيم]}."""
    out = {}
    for part in str(text or "").split("|"):
        k, sep, v = part.partition("=")
        if sep:
            out.setdefault(k.strip().casefold(), []).append(v.strip())
    return out


def _norm(path):
    return ntpath.normcase(ntpath.normpath(ntpath.expandvars(
        str(path or "").strip('"')))).casefold()


def _port_in(port, values):
    for v in values:
        a, _sep, b = v.partition("-")
        try:
            if int(a) <= port <= int(b or a):
                return True
        except ValueError:                     # RPC · IPHTTPS … ليست منفذنا
            continue
    return False


def applies(rule, port, exe):
    """هل تنطبق القاعدة على دخول الجوال إلى هذا البرنامج ومنفذه؟"""
    def one(k, d=""):
        return rule.get(k, [d])[0]
    if one("active").upper() != "TRUE" or one("dir").casefold() != "in":
        return False
    if one("protocol", TCP) not in (TCP, "256"):
        return False
    if one("app") and _norm(one("app")) != _norm(exe):
        return False
    # لخدمةٍ أو تطبيق متجرٍ أو بطاقةٍ أو عناوين بعينها: ليست لنا على العموم
    if any(rule.get(k) for k in ("svc", "apppkgid", "luauth", "la4", "if",
                                 "iftype", "rport")):
        return False
    if any(v.casefold() != "localsubnet" for v in rule.get("ra4", [])):
        return False
    ports = [v for k, vs in rule.items() if k.startswith("lport") for v in vs]
    return not ports or _port_in(port, ports)


def verdict(rules, port, exe, profiles):
    """{Public: "ok"|"no_rule"|"blocked"|"closed", Private: …}

    `profiles`: {نوع الشبكة: (الجدار يعمل؟, يمنع كل داخل ولو كان مسموحاً؟)}."""
    out = {}
    mine = [r for r in rules if applies(r, port, exe)]
    for prof, (on, shut) in profiles.items():
        here = [r for r in mine if not r.get("profile")
                or prof in r["profile"]]
        acts = {r.get("action", [""])[0].casefold() for r in here}
        if not on:
            out[prof] = "ok"
        elif shut:
            out[prof] = "closed"
        elif "block" in acts:
            out[prof] = "blocked"
        else:
            out[prof] = "ok" if "allow" in acts else "no_rule"
    return out


def _read():
    """(القواعد، حال كل نوع شبكة) من سجل ويندوز."""
    import winreg as w

    def values(key):
        n = 0
        while True:
            try:
                yield w.EnumValue(key, n)
            except OSError:
                return
            n += 1
    rules = []
    with w.OpenKey(w.HKEY_LOCAL_MACHINE, _BASE + r"\FirewallRules") as k:
        rules = [parse(v) for _n, v, _t in values(k)]
    profs = {}
    for name, key in PROFILES.items():
        got = {}
        try:
            with w.OpenKey(w.HKEY_LOCAL_MACHINE, _BASE + "\\" + key) as k:
                got = {n: v for n, v, _t in values(k)}
        except OSError:
            pass
        profs[name] = (bool(got.get("EnableFirewall", 1)),
                       bool(got.get("DoNotAllowExceptions", 0)))
    return rules, profs


def current():
    """أنواع الشبكات التي يتصل بها الجهاز **الآن** — أو [] إن لم تُعرف."""
    if not sys.platform.startswith("win"):
        return []
    import ctypes as C
    import uuid

    def guid(s):
        return (C.c_ubyte * 16).from_buffer_copy(uuid.UUID(s).bytes_le)
    ole = C.OleDLL("ole32")
    ptr = C.c_void_p()
    began = False
    try:
        try:
            ole.CoInitializeEx(None, 0)
            began = True
        except OSError:
            pass                               # مهيّأٌ أصلاً بوضعٍ آخر
        ole.CoCreateInstance(                  # HNetCfg.FwPolicy2
            C.byref(guid("E2B3C97F-6AE1-41AC-817A-F6F92166D7DD")), None, 1,
            C.byref(guid("98325047-C671-4174-8D81-DEFCD3F03186")),
            C.byref(ptr))
        table = C.cast(C.cast(ptr, C.POINTER(C.c_void_p))[0],
                       C.POINTER(C.c_void_p))
        bits = C.c_long()
        # بعد خانات IDispatch السبع: get_CurrentProfileTypes
        C.WINFUNCTYPE(C.c_long, C.c_void_p, C.POINTER(C.c_long))(
            table[7])(ptr, C.byref(bits))
        C.WINFUNCTYPE(C.c_ulong, C.c_void_p)(table[2])(ptr)
        return [n for n, b in BITS.items() if bits.value & b]
    except Exception:                                   # noqa: BLE001
        return []
    finally:
        if began:
            ole.CoUninitialize()


def state(port, exe=None):
    """حال كل نوع شبكة — أو None إن لم يُعرف (خارج ويندوز · تعذّرت القراءة)."""
    if not sys.platform.startswith("win"):
        return None
    try:
        rules, profs = _read()
    except Exception:                                   # noqa: BLE001
        return None
    return verdict(rules, int(port), exe or sys.executable, profs)


def now(port, exe=None):
    """حال الشبكات التي يتصل بها الجهاز الآن: "ok" · "no_rule" · "blocked" ·
    "closed" — أو None إن لم يُعرف. وإن لم تُعرف الشبكة حُسبت الخاصة والعامة."""
    st = state(port, exe)
    if st is None:
        return None
    here = [st[n] for n in (current() or ("Private", "Public")) if n in st]
    for bad in ("closed", "blocked", "no_rule"):
        if bad in here:
            return bad
    return "ok"
