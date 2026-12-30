# -*- coding: utf-8 -*-
"""رمز شاشة «الحسابات والإيقاف» (5.12.143).

كانت تُفتح بكلمة مرور المدير العام وحدها، ولا تتغيّر إلا بتغيير كلمة مرور
الحساب نفسه. فصار للشاشة رمزٌ مستقل يضعه المدير ويغيّره من داخلها:

* **على هذا الجهاز وحده** ولكل مديرٍ رمزه — لا يُرفع ولا يُنسخ مع النسخ.
* يُحفظ **بصمةً** لا يُستخرج منها، ولا رمز افتراضياً مكتوباً في الشيفرة.
* بلا رمزٍ موضوع: كلمة مرور الحساب كما كانت. ومن نسي رمزه فتحها بكلمة مرور
  حسابه ووضع غيره — فلا يُحبس خارجها أبداً.
* خمس محاولاتٍ خاطئة توقفها دقيقة، ولو أُعيد تشغيل البرنامج.
"""
import json
import time

import config
from core import safefile

FILE = "screen_code.json"
MIN = 4
TRIES, WAIT = 5, 60
_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")


class Locked(ValueError):
    """محاولاتٌ خاطئة كثيرة — انتظر."""


def _path():
    return config.BASE_DIR / "data" / FILE


def _load():
    try:
        d = json.loads(safefile.read_text(_path()))
        return d if isinstance(d, dict) else {}
    except Exception:                                # noqa: BLE001
        return {}


def _save(d):
    p = _path()
    p.parent.mkdir(parents=True, exist_ok=True)
    safefile.write_json(p, d)


def _row(user):
    r = _load().get(str(user or "").strip().lower())
    return dict(r) if isinstance(r, dict) else {}


def _put(user, row):
    d, k = _load(), str(user or "").strip().lower()
    if row:
        d[k] = row
    else:
        d.pop(k, None)
    _save(d)


def clean(code):
    """الرمز كما يُقارن: بلا فراغٍ في طرفيه، والأرقام العربية كالإنجليزية."""
    return str(code or "").strip().translate(_DIGITS)


def is_set(user):
    return bool(_row(user).get("hash"))


def set_code(user, code):
    """يضع رمزاً جديداً للشاشة — ويرفع سبب الرفض بكلامٍ واضح."""
    from services.auth import hash_password
    code = clean(code)
    if len(code) < MIN:
        raise ValueError(f"الرمز {MIN} أرقامٍ أو أحرفٍ على الأقل")
    _put(user, {"hash": hash_password(code)})


def clear(user):
    """يُلغي الرمز: تُفتح الشاشة بكلمة مرور الحساب كما كانت."""
    _put(user, None)


def wait_left(user):
    """الثواني الباقية من وقفة المحاولات الخاطئة — صفرٌ إن لم تكن."""
    left = float(_row(user).get("until") or 0) - time.time()
    # ساعةٌ أُرجعت إلى الوراء لا تُطيل الوقفة على صاحبها
    return int(min(left, WAIT)) + 1 if left > 0 else 0


def attempt(user, ok):
    """محاولةٌ انتهت: الصحيحة تصفّر العدّاد، والخامسة الخاطئة توقف دقيقة."""
    row = _row(user)
    if ok:
        if row.pop("fails", None) or row.pop("until", None):
            row.pop("until", None)
            _put(user, row)
        return
    row["fails"] = int(row.get("fails") or 0) + 1
    if row["fails"] >= TRIES:
        row.update(fails=0, until=time.time() + WAIT)
    _put(user, row)


def guard(user):
    left = wait_left(user)
    if left:
        raise Locked(f"محاولاتٌ خاطئة كثيرة — حاول بعد {left} ثانية")


def check(user, code):
    """هل هو رمز الشاشة؟ (بلا عدّ — العدّ في `attempt`)"""
    from services.auth import verify_password
    h = _row(user).get("hash")
    return bool(h) and verify_password(clean(code), h)
