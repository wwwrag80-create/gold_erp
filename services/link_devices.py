# -*- coding: utf-8 -*-
"""الأجهزة التي فتحت رابط المدير (5.12.139).

الرابط مفتاح: من وصله (صورةٌ أُرسلت خطأً، جوالٌ ضاع) يفتحه، ولم يكن المدير يعرف.
الآن كل متصفحٍ يفتحه يُعطى رقماً عشوائياً في كوكي، وتظهر الأجهزة في صفحة «الرموز
والأقفال»: نوعها وأول فتحٍ وآخره. الرقم لا يفتح شيئاً — معرفةٌ لا صلاحية.

السجلّ ملفٌّ صغير بجانب ذاكرة الرابط لا في القاعدة: فتحُ صفحةٍ لا يغيّر بصمة
البيانات ولا يكتب في الدفاتر.
"""
import json
import os
import re
import secrets
import threading
import time
from pathlib import Path

FILE = "link_devices.json"
COOKIE = "mw_dev"
KEEP, DAYS = 40, 180
SAVE_EVERY = 60
_lock = threading.Lock()
_mem = {}                            # مسار الملف ← {"d": الأجهزة، "at": آخر حفظ}
_tl = threading.local()
_now = time.time                     # للفحص


def _path():
    from services.tenant_db import shared_dir
    return Path(str(shared_dir())) / "cache" / FILE


def name(ua):
    """«آيفون · سفاري» من تعريف المتصفح."""
    ua = str(ua or "")
    dev = next((t for k, t in (
        ("iPhone", "آيفون"), ("iPad", "آيباد"), ("Android", "أندرويد"),
        ("Windows", "كمبيوتر ويندوز"), ("Macintosh", "ماك أو آيباد"),
        ("CrOS", "كروم بوك"), ("Linux", "لينكس")) if k in ua), "جهاز")
    if dev == "أندرويد":
        m = re.search(r"Android [\d.]+; ([^;)]{2,24})", ua)
        if m and m.group(1).strip() != "K":
            dev += " " + m.group(1).split(" Build")[0].strip()
    app = next((t for k, t in (
        ("SamsungBrowser", "متصفح سامسونج"), ("Edg", "إيدج"),
        ("OPR", "أوبرا"), ("Firefox", "فايرفوكس"), ("FxiOS", "فايرفوكس"),
        ("CriOS", "كروم"), ("Chrome", "كروم"), ("Safari", "سفاري"))
        if k in ua), "")
    return dev + (" · " + app if app else "")


def _load():
    p = _path()
    m = _mem.get(str(p))
    if m is None:
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
            d = {k: v for k, v in d.items() if isinstance(v, dict)
                 and re.fullmatch(r"[0-9a-f]{16}", k)}
        except (OSError, ValueError, AttributeError):
            d = {}
        m = _mem[str(p)] = {"d": d, "at": 0.0}
    return p, m


def _save(p, m):
    m["at"] = _now()
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        t = p.with_suffix(".tmp")
        t.write_text(json.dumps(m["d"], ensure_ascii=False), encoding="utf-8")
        os.replace(t, p)
    except OSError:
        pass


def _hdr(headers, key):
    try:
        return str(headers.get(key) or headers.get(key.lower()) or "")
    except Exception:                                # noqa: BLE001
        return ""


def touch(headers, base, rest, cookies):
    """يسجّل فتحاً مأذوناً. جهازٌ بلا رقم يُعطاه عند فتح صفحةٍ (لا مع كل صورة)."""
    _tl.me = _tl.ck = ""
    try:
        me = cookies.get(COOKIE, "")
        known = bool(re.fullmatch(r"[0-9a-f]{16}", me))
        if not known and ("Mozilla" not in _hdr(headers, "User-Agent") or (
                "text/html" not in _hdr(headers, "Accept")
                and rest != ["offline", "list"])):
            return                       # صورةٌ، أو فحص البرنامج لنفسه
        now = int(_now())
        with _lock:
            p, m = _load()
            d = m["d"]
            new = me not in d
            if new:
                me = me if known else secrets.token_hex(8)
                d[me] = {"n": name(_hdr(headers, "User-Agent")), "a": now}
            d[me]["z"] = now
            old = sorted(d, key=lambda k: d[k].get("z") or 0, reverse=True)
            for k in old[KEEP:] + [k for k in old
                                   if now - (d[k].get("z") or 0) > DAYS * 86400]:
                d.pop(k, None)
            if new or now - m["at"] >= SAVE_EVERY:
                _save(p, m)
        _tl.me = me
        if not known:
            _tl.ck = (f"{COOKIE}={me}; Path={base}; Max-Age={400 * 86400};"
                      " HttpOnly; SameSite=Lax")
    except Exception:                                # noqa: BLE001
        pass


def stamp(r):
    """يضع رقم الجهاز الجديد على الردّ."""
    ck, _tl.ck = getattr(_tl, "ck", ""), ""
    if ck and isinstance(r, dict):
        h = r.setdefault("headers", {})
        was = h.get("Set-Cookie")
        h["Set-Cookie"] = ck if not was else \
            (list(was) if isinstance(was, (list, tuple)) else [was]) + [ck]
    return r


def rows():
    """[(الاسم، أول فتح، آخر فتح، هذا الجهاز؟)] — الأحدث أولاً."""
    with _lock:
        d = dict(_load()[1]["d"])
    me = getattr(_tl, "me", "")
    return [(v.get("n") or "جهاز", v.get("a") or 0, v.get("z") or 0, k == me)
            for k, v in sorted(d.items(), key=lambda x: -(x[1].get("z") or 0))]


def panel(login_set):
    """لوحة «الأجهزة التي فتحت الرابط» لصفحة الرموز."""
    from html import escape

    def when(t):
        x = time.localtime(t)
        return (f'<span dir="ltr">{time.strftime("%Y-%m-%d", x)} '
                f'{time.strftime("%H:%M", x)}</span>')
    trs = "".join(
        f'<tr><td><b>{escape(n)}</b>'
        + (' <span class="st on">هذا الجهاز</span>' if me else "")
        + f"</td><td>{when(a)}</td><td>{when(z)}</td></tr>"
        for n, a, z, me in rows())
    return (
        '<section class="panel"><h3>الأجهزة التي فتحت الرابط</h3>'
        '<div class="scroll"><table class="tbl"><thead><tr><th>الجهاز</th>'
        f'<th>أول فتح</th><th>آخر فتح</th></tr></thead><tbody>{trs}</tbody>'
        '</table></div><p class="note">ترى جهازاً لا تعرفه؟ '
        + ("غيّر «رمز دخول الرابط» فتخرج كل الأجهزة، ولا يعود إلا من يعرف "
           "الرمز الجديد." if login_set else
           "ضع «رمز دخول الرابط» فلا يفتحه بعدها إلا من يعرف الرمز.")
        + "</p></section>")
