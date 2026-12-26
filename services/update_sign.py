# -*- coding: utf-8 -*-
"""توقيع التحديثات — **أُلغي في 5.12.99** بطلب صاحب البرنامج.

في 5.12.98 كان جهاز العميل يرفض كل تحديثٍ غير موقّع بمفتاح جهاز المدير. ألغيت
الآن هذه الشروط كلها: الأجهزة تقبل التحديث كما كانت قبل 5.12.98، ولا مفتاح
يُولَّد ولا رمز استرداد ولا نوافذ.

وبقي هنا شيءٌ واحد للانتقال فقط: أجهزةٌ ثبّتت 5.12.98 وحفظت مفتاح المدير ما
زالت تفحص التوقيع **قبل** أن يصلها 5.12.99. فإن كان على جهاز المدير مفتاحٌ من
5.12.98 تُوقَّع به الحزمة المنشورة بصمت (`transition_key`) — فيصل التحديث
إليها أيضاً، ثم لا يفحص أحدٌ شيئاً بعده. وبلا مفتاحٍ تُنشر كما هي.
"""
import base64
import hashlib
import io
import json
import os
import re
import zipfile
from pathlib import Path

from services import p256

SIG = "update.sig"
KEYS = "update_keys.json"
PRIVATE = "update_sign.key"
CODE_ENV = "UPDATE_SIGN_KEY"           # للنشر من سطر الأوامر (رمز الاسترداد)
HEAD = b"GOLD-ERP-UPDATE-v1\n"


class SignatureError(ValueError):
    """توقيعٌ لا يطابق محتوى الحزمة (للتحقق بعد النشر)."""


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


# ── مفتاح 5.12.98 إن بقي على جهاز المدير ───────────────────────────────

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


def transition_key():
    """مفتاح 5.12.98 على هذا الجهاز (عدد) إن وُجد — أو None. لا يُولَّد أبداً."""
    try:
        return load_private()
    except ValueError:                 # رمزٌ خاطئ في متغيّر البيئة: بلا توقيع
        return None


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


def keys_json(d):
    return json.dumps({"keys": [_b64(p256.public_bytes(d))]})
