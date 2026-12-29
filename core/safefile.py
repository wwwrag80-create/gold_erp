# -*- coding: utf-8 -*-
"""كتابةُ ملفات النظام بأمان (5.12.134) — إعداداتٌ وصورٌ ومفاتيح.

**لماذا**: `write_text` يُفرغ الملف ثم يكتبه، ونظام التشغيل يؤخّر وصول
الكتابة إلى القرص ثوانيَ. فإن انقطعت الكهرباء بينهما بقي الملف فارغاً أو
أصفاراً: إعداداتٌ ضائعة، أو مفتاحُ ربطٍ لا يعود، أو صورةٌ لا تُفتح. قاعدة
البيانات محميةٌ من هذا (`synchronous=FULL`) وما حولها لم يكن.

  · الكتابة في ملفٍ مؤقت، ثم **تأكيد وصوله القرص** (`fsync`)، ثم يأخذ اسم
    القديم دفعةً واحدة: فلا يوجد في أي لحظةٍ إلا القديم كاملاً أو الجديد.
  · `keep=True` للمهمّ: نسخةٌ ثانية بجواره (`<الاسم>.twin`)؛ فإن تلف الملف
    نفسه لاحقاً (قطاعٌ تالف) قرأها `read_text` وأصلحه منها وحده.
"""
import json
import os
import shutil
import threading
import time
from contextlib import nullcontext
from pathlib import Path

TWIN = ".twin"
TRIES = 5                        # ملفٌّ يفحصه برنامج الحماية لحظة
_seen = set()                    # ما طوبقت نسخته الثانية في هذا التشغيل


def twin(path):
    return Path(str(path) + TWIN)


def flush(path):
    """يؤكّد وصول الملف إلى القرص نفسه (لا إلى ذاكرة النظام)."""
    with open(path, "r+b") as f:
        os.fsync(f.fileno())


def flush_tree(folder):
    """كل ملفات المجلد على القرص — قبل أن يُعتمد (تحديث البرنامج)."""
    n = 0
    for root, _dirs, names in os.walk(str(folder)):
        for name in names:
            try:
                flush(os.path.join(root, name))
                n += 1
            except OSError:
                pass
        _flush_dir(root)
    return n


def _flush_dir(folder):
    if os.name == "nt":
        return                   # ويندوز: سجلّ NTFS يرتّب تبديل الأسماء
    try:
        fd = os.open(str(folder), os.O_RDONLY)
    except OSError:
        return
    try:
        os.fsync(fd)
    except OSError:
        pass
    finally:
        os.close(fd)


def _swap(tmp, dst, io=None):
    for i in range(TRIES):
        try:
            with io or nullcontext():
                os.replace(tmp, dst)
            return
        except PermissionError:
            if i == TRIES - 1:
                raise
            time.sleep(0.04 * (i + 1))


def _tmp(dst):
    return dst.with_name(f"{dst.name}.{os.getpid():x}"
                         f"{threading.get_ident() & 0xffff:x}.tmp")


def _drop(p):
    try:
        os.unlink(p)
    except OSError:
        pass


def _put(dst, fill, mode=None, io=None):
    tmp = _tmp(dst)
    try:
        with open(tmp, "wb") as f:
            if mode is not None:
                try:
                    os.chmod(tmp, mode)
                except OSError:
                    pass
            fill(f)
            f.flush()
            os.fsync(f.fileno())
        try:
            _swap(tmp, dst, io)
        except PermissionError:
            # ويندوز يرفض تبديل ملفٍ يفتحه غيرنا، ويقبل الكتابة فيه
            with io or nullcontext(), open(dst, "r+b") as f:
                fill(f)
                f.truncate()
                f.flush()
                os.fsync(f.fileno())
    finally:
        _drop(tmp)
    _flush_dir(dst.parent)


def write_bytes(path, data, keep=False, mode=None, io=None):
    """يكتب الملف كاملاً أو لا يغيّره. ويرفع OSError كما ترفعه الكتابة."""
    dst = Path(path)
    data = bytes(data)
    _put(dst, lambda f: f.write(data), mode, io)
    if keep:
        try:
            _put(twin(dst), lambda f: f.write(data), mode)
            _seen.add(str(dst))
        except OSError:
            pass
    return dst


def write_text(path, text, encoding="utf-8", **kw):
    return write_bytes(path, str(text).encode(encoding), **kw)


def write_json(path, data, indent=None, **kw):
    return write_text(path, json.dumps(data, ensure_ascii=False,
                                       indent=indent), **kw)


def copy(src, dst, times=False):
    """نسخُ ملفٍ (صورة) يصل القرص كاملاً أو لا يظهر باسمه."""
    dst = Path(dst)
    with open(src, "rb") as fi:
        def fill(fo):
            fi.seek(0)
            shutil.copyfileobj(fi, fo, 1 << 20)
        _put(dst, fill)
    if times:
        try:
            shutil.copystat(src, dst)
        except OSError:
            pass
    return dst


def install(tmp, dst, io=None):
    """ملفٌ جُهّز مؤقتاً (بأي مكتبة) يأخذ اسمه بعد وصوله القرص."""
    flush(tmp)
    _swap(tmp, dst, io)
    _flush_dir(Path(dst).parent)
    return dst


def remove(path):
    """يحذف الملف ونسخته الثانية."""
    _drop(twin(path))
    _drop(path)


def _sound(raw, check):
    try:
        t = raw.decode("utf-8-sig")
        if "\0" in t or not t.strip():
            return None
        if check is not None:
            check(t)
        return t
    except Exception:                             # noqa: BLE001
        return None


def read_text(path, check=json.loads):
    """نصّ ملفٍ كُتب بـ`keep=True`: والتالف يُقرأ من نسخته الثانية ويُصلَح.

    `check`: دالةٌ ترفع خطأً إن كان النص غير صالح (الافتراضي: JSON).
    الملف غير الموجود يبقى غير موجود (FileNotFoundError): قد حُذف عمداً."""
    p = Path(path)
    raw = p.read_bytes()
    good = _sound(raw, check)
    tw = twin(p)
    if good is not None:
        if str(p) not in _seen:
            _seen.add(str(p))
            try:                                  # أول قراءة: نسخته كما هو
                if not tw.exists() or tw.read_bytes() != raw:
                    _put(tw, lambda f: f.write(raw), _mode(p))
            except OSError:
                pass
        return good
    try:
        spare = tw.read_bytes()
        t = _sound(spare, check)
    except OSError:
        t = None
    if t is None:
        return raw.decode("utf-8-sig", "replace")
    try:
        _put(p, lambda f: f.write(spare), _mode(p))
    except OSError:
        pass
    return t


def _mode(p):
    try:
        return None if os.name == "nt" else (os.stat(p).st_mode & 0o777)
    except OSError:
        return None


def read_json(path, default=None):
    """محتوى ملف JSON — و`default` إن لم يوجد أو تلف هو ونسخته."""
    try:
        return json.loads(read_text(path))
    except (OSError, ValueError):
        return default
