# -*- coding: utf-8 -*-
"""توقيع التحديثات: لا يُثبَّت عند عميلٍ إلا ما وقّعه صاحب البرنامج (5.12.98).

كان الجهاز يقبل أي حزمةٍ في مساحة التحديثات ما دامت بصمتها كما في البيان —
والبيان والحزمة في المكان نفسه، فمن كتب فيه (بكلمة مرورٍ مسروقة مثلاً) شغّل ما
يشاء على كل جهاز. الآن:

* **مفتاح التوقيع** يُولَّد على جهاز المدير وحده عند أول نشر، ولا يخرج منه: لا
  إلى السحابة ولا GitHub ولا الفلاشة (وعلى ويندوز محميٌّ بحساب المستخدم).
* كل حزمةٍ تُنشر تحمل `update.sig`: توقيع محتواها كله، ومعها
  `services/update_keys.json`: المفتاح **العام** وحده.
* جهاز العميل يحفظ المفتاح العام من أول تحديثٍ موقّع (أو من ملف تثبيته)، وبعدها
  لا يقبل إلا ما وُقّع به — ولو وُضعت حزمةٌ غريبة في مساحة التحديثات نفسها.
* **رمز الاسترداد**: المفتاح نفسه حروفاً تُكتب على ورقة. إن تلف جهاز المدير
  أُدخل في الجهاز الجديد فيتابع النشر.

جهاز المدير (وفيه المفتاح) يقبل الحزمة غير الموقّعة من الملفات: هو الذي يجرّبها
ثم يوقّعها بالنشر.
"""
import base64
import hashlib
import io
import json
import os
import re
import sys
import zipfile
from pathlib import Path

from services import p256

SIG = "update.sig"
KEYS = "update_keys.json"
PRIVATE = "update_sign.key"
CODE_ENV = "UPDATE_SIGN_KEY"           # للنشر من سطر الأوامر (رمز الاسترداد)
HEAD = b"GOLD-ERP-UPDATE-v1\n"


class SignatureError(ValueError):
    """الحزمة ليست من صاحب البرنامج أو عُدّلت بعد توقيعها."""


class NeedCode(ValueError):
    """التحديثات توقَّع بمفتاحٍ ليس على هذا الجهاز — يلزم رمز الاسترداد."""


def _user(name):
    from core import app_config
    return Path(str(app_config.USER_DIR)) / name


def _b64(raw):
    return base64.b64encode(raw).decode("ascii")


def key_id(pub):
    return hashlib.sha256(pub).hexdigest()[:16]


def _valid(text):
    """المفتاح العام من نصّه — أو None إن لم يكن نقطةً صحيحة."""
    try:
        raw = base64.b64decode(str(text).strip(), validate=True)
        p256.point_from_bytes(raw)
        return raw
    except Exception:                                   # noqa: BLE001
        return None


# ── المفتاح الخاص: جهاز المدير وحده ───────────────────────────────────

def _dpapi(raw, protect):
    """حماية ويندوز: لا يُفتح الملف إلا بحساب المستخدم نفسه على جهازه."""
    import ctypes as C
    from ctypes import wintypes as W

    class Blob(C.Structure):
        _fields_ = [("n", W.DWORD), ("p", C.POINTER(C.c_char))]
    buf = C.create_string_buffer(raw, len(raw))
    src, dst = Blob(len(raw), C.cast(buf, C.POINTER(C.c_char))), Blob()
    crypt = C.WinDLL("crypt32", use_last_error=True)
    fn = crypt.CryptProtectData if protect else crypt.CryptUnprotectData
    fn.argtypes = [C.POINTER(Blob), C.c_void_p, C.c_void_p, C.c_void_p,
                   C.c_void_p, W.DWORD, C.POINTER(Blob)]
    fn.restype = W.BOOL
    if not fn(C.byref(src), None, None, None, None, 1, C.byref(dst)):
        raise OSError(C.get_last_error(), "DPAPI")
    try:
        return C.string_at(dst.p, dst.n)
    finally:
        free = C.WinDLL("kernel32").LocalFree
        free.argtypes = [C.c_void_p]
        free(C.cast(dst.p, C.c_void_p))


def load_private():
    """المفتاح الخاص على هذا الجهاز (عدد) — أو None."""
    code = (os.environ.get(CODE_ENV) or "").strip()
    if code:
        return from_code(code)
    try:
        d = json.loads(_user(PRIVATE).read_text(encoding="utf-8"))
        raw = base64.b64decode(d["data"])
        if d.get("dpapi"):
            raw = _dpapi(raw, False)
        n = int.from_bytes(raw, "big")
        return n if len(raw) == 32 and 1 <= n < p256.N else None
    except Exception:                                   # noqa: BLE001
        return None


def save_private(d, noted=False):
    raw, win = int(d).to_bytes(32, "big"), sys.platform.startswith("win")
    p = _user(PRIVATE)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + ".part")
    fd = os.open(str(tmp), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump({"v": 1, "dpapi": win, "noted": bool(noted),
                   "data": _b64(_dpapi(raw, True) if win else raw)}, f)
    os.replace(tmp, p)
    if load_private() != int(d):
        raise OSError("تعذّر حفظ مفتاح التوقيع على هذا الجهاز")


def noted(mark=False):
    """هل كتب المدير رمز الاسترداد؟ — `mark`: كتبه الآن. وإلا يُعرض عليه بعد كل
    نشرٍ حتى يكتبه (ولو انقطع النشر الأول)."""
    p = _user(PRIVATE)
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
        if mark and not d.get("noted"):
            d["noted"] = True
            p.write_text(json.dumps(d), encoding="utf-8")
        return bool(d.get("noted"))
    except Exception:                                   # noqa: BLE001
        return True                    # لا ملف: المفتاح من متغيّر البيئة


# ── رمز الاسترداد ─────────────────────────────────────────────────────

def to_code(d):
    """المفتاح حروفاً وأرقاماً (11 مجموعة من 5) — آخرها يكشف خطأ الكتابة."""
    raw = int(d).to_bytes(32, "big")
    raw += hashlib.sha256(raw).digest()[:2]
    s = base64.b32encode(raw).decode("ascii").rstrip("=")
    return "-".join(s[i:i + 5] for i in range(0, len(s), 5))


def from_code(code):
    s = re.sub(r"[^A-Z2-7]", "", str(code or "").upper()
               .replace("0", "O").replace("1", "I").replace("8", "B"))
    try:
        raw = base64.b32decode(s + "=" * (-len(s) % 8))
    except Exception:                                   # noqa: BLE001
        raw = b""
    if len(raw) != 34 or hashlib.sha256(raw[:32]).digest()[:2] != raw[32:]:
        raise ValueError("رمز الاسترداد غير صحيح — راجع الحروف")
    d = int.from_bytes(raw[:32], "big")
    if not 1 <= d < p256.N:
        raise ValueError("رمز الاسترداد غير صحيح")
    return d


# ── المفاتيح العامة الموثوقة على هذا الجهاز ───────────────────────────

def _read_keys(text):
    try:
        got = [_valid(k) for k in json.loads(text).get("keys") or []]
        return [k for k in got if k]
    except Exception:                                   # noqa: BLE001
        return []


def pin(keys):
    p = _user(KEYS)
    text = json.dumps({"keys": [_b64(k) for k in keys]})
    try:
        if not p.exists() or p.read_text(encoding="utf-8") != text:
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(text, encoding="utf-8")
    except OSError:
        pass


def trusted():
    """[المفتاح العام] الذي يقبله هذا الجهاز — أو [] إن لم يصله توقيعٌ بعد.

    ما حُفظ أولاً هو الحَكَم (ويكتبه ملف التثبيت المختوم لعميلٍ جديد)؛ وإلا
    فمن كود البرنامج المثبَّت، ويُحفظ من ساعته."""
    try:
        got = _read_keys(_user(KEYS).read_text(encoding="utf-8"))
        if got:
            return got
    except Exception:                                   # noqa: BLE001
        pass
    got = []
    try:
        got = _read_keys(Path(__file__).with_name(KEYS)
                         .read_text(encoding="utf-8"))
    except Exception:                                   # noqa: BLE001
        pass
    if got:
        pin(got)
    return got


# ── التوقيع والتحقق ───────────────────────────────────────────────────

def _digest(z):
    """بصمة محتوى الحزمة كله (الأسماء والبايتات) عدا ملف التوقيع نفسه."""
    names = z.namelist()
    if len(set(names)) != len(names):
        raise SignatureError("الحزمة فيها ملفٌّ مكرّر الاسم — مرفوضة")
    out = hashlib.sha256(HEAD)
    for n in sorted(names):
        if n != SIG:
            out.update(hashlib.sha256(n.encode("utf-8")).digest())
            out.update(hashlib.sha256(z.read(n)).digest())
    return out.digest()


def sign_bytes(data, d):
    """الحزمة نفسها ومعها `update.sig`."""
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        if SIG in z.namelist():
            raise ValueError("الحزمة موقّعةٌ أصلاً")
        dig = _digest(z)
    out = io.BytesIO(data)
    with zipfile.ZipFile(out, "a", zipfile.ZIP_DEFLATED) as z:
        z.writestr(SIG, json.dumps({
            "v": 1, "alg": "ES256", "key": _b64(p256.public_bytes(d)),
            "sig": _b64(p256.sign(d, dig))}))
    return out.getvalue()


def signer(package):
    """المفتاح العام الذي وقّع الحزمة — None إن كانت بلا توقيع، و
    `SignatureError` إن كان توقيعها لا يطابق محتواها."""
    src = io.BytesIO(package) if isinstance(package, bytes) else str(package)
    with zipfile.ZipFile(src) as z:
        if SIG not in z.namelist():
            return None
        try:
            s = json.loads(z.read(SIG).decode("utf-8"))
            pub, sig = _valid(s["key"]), base64.b64decode(s["sig"])
        except Exception:                               # noqa: BLE001
            pub, sig = None, b""
        if not pub or not p256.verify(pub, _digest(z), sig):
            raise SignatureError("توقيع الحزمة لا يطابق محتواها — عُدّلت بعد "
                                 "توقيعها أو تلفت. لم يُثبَّت شيء.")
    return pub


def guard(package):
    """هل يُثبَّت هذا الملف على هذا الجهاز؟ — "signed" · "owner" · "first"،
    أو `SignatureError` فلا يُمسّ شيء."""
    pub, keys = signer(package), trusted()
    if not keys:
        return "first"                 # لم يصل هذا الجهازَ توقيعٌ بعد
    if pub in keys:
        return "signed"
    if pub is None and load_private() is not None:
        return "owner"                 # جهاز المدير يجرّب قبل أن ينشر
    raise SignatureError(
        "هذا الملف غير موقّعٍ من صاحب البرنامج، فلم يُثبَّت شيء.\n"
        "حدّث بزرّ «⬆ تحديث» داخل البرنامج، أو اطلب من صاحب البرنامج الملف "
        "الذي ينتهي اسمه بـ «_factories».")


def learn(package):
    """بعد تثبيت حزمةٍ موقّعةٍ مقبولة: تُحفظ المفاتيح العامة التي تحملها."""
    pub = signer(package)
    if pub is None:
        return
    with zipfile.ZipFile(str(package)) as z:
        for n in z.namelist():
            if n.endswith("services/" + KEYS):
                got = _read_keys(z.read(n).decode("utf-8"))
                if pub in got:
                    return pin(got)
    if not trusted():
        pin([pub])


# ── النشر من جهاز المدير ──────────────────────────────────────────────

def key_for_publish(published_key=""):
    """المفتاح الخاص للنشر — يُولَّد أول مرة. `published_key`: معرّف مفتاح
    البيان المنشور. لا يُولَّد مفتاحٌ جديد حيث تنتظر الأجهزة مفتاحاً آخر."""
    d, keys = load_private(), trusted()
    if d is not None:
        pub = p256.public_bytes(d)
        if not keys or pub in keys:
            return d
        raise NeedCode("مفتاح التوقيع على هذا الجهاز ليس الذي تعرفه أجهزة "
                       "العملاء — أدخل رمز الاسترداد")
    if keys or published_key:
        raise NeedCode("تحديثاتك موقّعةٌ بمفتاحٍ على جهازٍ آخر — أدخل رمز "
                       "الاسترداد لتنشر من هذا الجهاز")
    d = p256.new_private()
    save_private(d)
    return d


def restore_code(code, published_key=""):
    """يُدخل رمز الاسترداد على هذا الجهاز — بعد التأكد أنه مفتاح العملاء."""
    d = from_code(code)
    pub, keys = p256.public_bytes(d), trusted()
    if (keys and pub not in keys) or (
            not keys and published_key and key_id(pub) != published_key):
        raise ValueError("الرمز صحيح الكتابة لكنه ليس المفتاح الذي تعرفه "
                         "أجهزة العملاء")
    save_private(d, noted=True)
    return pub


def keys_json(d):
    return json.dumps({"keys": [_b64(p256.public_bytes(d))]})


def public_line():
    """المفتاح العام لملف تثبيت العميل الجديد — أو ""."""
    keys = trusted()
    return _b64(keys[0]) if keys else ""
