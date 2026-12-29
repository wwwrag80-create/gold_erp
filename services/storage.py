# -*- coding: utf-8 -*-
"""هيكلية الحفظ والنسخ الاحتياطي (TreeSoft).

**فصل التطبيق عن البيانات**: لا يُحفظ شيء داخل مجلد التثبيت ولا على
سطح المكتب. البيانات في مسار ثابت خارج التطبيق، فحذف الملف التنفيذي
أو تحديثه لا يمسّها إطلاقاً — والنسخة الجديدة تتعرّف عليها تلقائياً.

**ترتيب اختيار مجلد البيانات** (`core.config.choose_data_drive`):
    1. `D:/TreeSoft_System/Data`  — إن كان D قرصاً ثابتاً أو فيه البيانات
    2. `%APPDATA%/TreeSoft`       — بديل على ويندوز
    3. `~/.treesoft`              — أنظمة أخرى

**النسخ الاحتياطي — النظام الوحيد (4.29)**: كل مصنع يحفظ بياناته على
جهازه ولا يُرفع منها شيء. خيط خلفي ينسخ كل 30 دقيقة (وعند الإغلاق،
وعند الطلب) إلى `D:/TreeSoft_Backups/<المصنع>` (أو C كخطة بديلة)،
والمجلد **مخفي** عبر `ctypes`، ويُحتفظ **بآخر 20 نسخة**.

* **النسخة المطابقة لا تُحفظ مرتين**: إن لم يتغيّر شيء منذ آخر نسخة
  تُحذف الجديدة — فالعشرون عشرون حالةً مختلفة لا عشرون نسخةً من
  ليلةٍ لم يعمل فيها أحد، ولا تدهس نسخةُ الليل الفارغة نسخَ النهار.
* **كل استرجاع قابلٌ للتراجع**: قبل استبدال البيانات تُؤخذ نسخة
  «قبل الاسترجاع» تظهر في القائمة نفسها.

**الاسترداد التلقائي**: عند الإقلاع والدخول وفتح السنة، إن كانت قاعدة
البيانات مفقودةً أو تالفة تُستعاد من أحدث نسخةٍ سليمة، والتالفة تُحفظ جانباً.
"""
import os
import re
import shutil
import sys
import threading
from datetime import datetime
from pathlib import Path

from core import safefile

APP_FOLDER = "TreeSoft"
BACKUP_FOLDER = "TreeSoft_Backups"
SYSTEM_FOLDER = "TreeSoft_System"

BACKUP_EVERY_SEC = 30 * 60        # كل 30 دقيقة
KEEP_LAST = 20                    # آخر 20 نسخة (حالات مختلفة)
KEEP_DAYS = KEEP_LAST             # توافقٌ مع من يقرأ الاسم القديم

# أسباب النسخ كما تُعرض للمستخدم
REASONS = {
    "auto": "تلقائية", "manual": "يدوية", "exit": "عند الإغلاق",
    "before_restore": "قبل الاسترجاع", "before_reset": "قبل التهيئة",
    "before_update": "قبل التحديث", "login": "عند الدخول",
    "before_purchase_clean": "قبل تنظيف أوزان المشتريات",
}
# 5.12.125: لا تُحذف مع القديم — لا يُستبدل بها غيرها
KEEP_FOREVER = ("before_purchase_clean",)
DB_NAME = "gold_erp.db"


# ══════════════════════════════════════════════════════════════════
# 1) فصل التطبيق عن البيانات
# ══════════════════════════════════════════════════════════════════

_DRIVE_CACHE = {}
_DRIVE_TTL = 600.0


def _drive_exists(letter):
    """هل القرص موجود وقابل للكتابة؟ — يُفحص مرةً كل عشر دقائق (5.3.6).

    الفحص يكتب ملفاً ويحذفه في جذر القرص، و«D» على أجهزةٍ كثيرة قارئُ
    أقراصٍ أو بطاقات: سؤال ويندوز عن قرصٍ فارغ قد يستغرق ثوانيَ. كان
    يُفحص مع كل طلبٍ لمجلد البيانات أو النسخ."""
    import time as _t
    hit = _DRIVE_CACHE.get(letter)
    if hit is not None and _t.monotonic() - hit[1] < _DRIVE_TTL:
        return hit[0]
    ok = _probe_drive(letter)
    _DRIVE_CACHE[letter] = (ok, _t.monotonic())
    return ok


def _probe_drive(letter):
    if os.name != "nt":
        return False
    root = Path(f"{letter}:/")
    try:
        if not root.exists():
            return False
        probe = root / f".{APP_FOLDER}_probe"
        probe.write_text("x", encoding="utf-8")
        probe.unlink(missing_ok=True)
        return True
    except Exception:
        return False


def _steady(letter):
    """القرص مكانٌ ثابت للنسخ (5.12.97): قرصٌ في الجهاز، أو عليه بيانات
    البرنامج أو نسخه أصلاً — لا فلاشةٌ وُصلت الآن فتُؤخذ النسخ معها."""
    try:
        from core import config as _cfg
        if _cfg._drive_kind(letter) == 3:
            return True
        root = Path(f"{letter}:/")
        return ((root / BACKUP_FOLDER).is_dir()
                or _cfg._has_database(root / SYSTEM_FOLDER / "Data"))
    except Exception:
        return True


def data_dir():
    """مجلد البيانات الثابت — خارج مجلد التطبيق دائماً."""
    if os.name == "nt":
        # 5.12.97: المكان نفسه الذي يفتحه البرنامج — قاعدةٌ واحدة لا اثنتان
        try:
            from core import config as _cfg
            p = _cfg._persistent_dir()
            if p:
                return p
        except Exception:
            pass
    if _drive_exists("D"):
        d = Path("D:/") / SYSTEM_FOLDER / "Data"
    elif os.name == "nt":
        base = Path(os.environ.get("APPDATA") or Path.home())
        d = base / APP_FOLDER
    else:
        d = Path.home() / ".treesoft"
    d.mkdir(parents=True, exist_ok=True)
    return d


def backup_dir():
    """مجلد النسخ الاحتياطي — القرص D أولاً، وإلا C.

    مجلد فرعي لكل مصنع فلا تختلط نسخه بنسخ غيره.
    """
    sub = ""
    try:
        from services.tenant_db import active_tenant, active_year
        t = active_tenant()
        if t:
            sub = "".join(c for c in str(t) if c.isalnum() or c in "-_")[:64]
        # 5.11: لكل سنةٍ مستقلة نسخها في مجلّدها — لا تختلط بنسخ غيرها
        y = active_year()
        if y:
            sub = (sub or "main") + f"_Y{int(y)}"
    except Exception:
        pass
    if _drive_exists("D") and _steady("D"):
        d = Path("D:/") / BACKUP_FOLDER
    elif os.name == "nt":
        d = Path("C:/") / BACKUP_FOLDER
    else:
        d = Path.home() / f".{BACKUP_FOLDER.lower()}"
    d.mkdir(parents=True, exist_ok=True)
    hide_directory(d)
    if sub:
        d = d / sub
        d.mkdir(parents=True, exist_ok=True)
    return d


def db_path():
    """مسار قاعدة البيانات **النشطة** — مسار المصنع الحالي.

    كان يُرجع مساراً خاصاً به لا يعرف عزل المصانع، فيعمل النسخ
    الاحتياطي على ملف غير موجود ولا يُنسخ شيء إطلاقاً — خطأ صامت
    خطير: المستخدم يظن بياناته محفوظة وهي ليست كذلك.
    """
    try:
        import config
        return Path(str(config.DB_PATH))
    except Exception:
        return data_dir() / DB_NAME


# ══════════════════════════════════════════════════════════════════
# 2) إخفاء المجلد (ويندوز)
# ══════════════════════════════════════════════════════════════════

FILE_ATTRIBUTE_HIDDEN = 0x02


def hide_directory(path):
    """يُخفي المجلد عن المستخدم — ترتيباً واحترافية."""
    if os.name != "nt":
        return False
    try:
        import ctypes
        ok = ctypes.windll.kernel32.SetFileAttributesW(
            str(path), FILE_ATTRIBUTE_HIDDEN)
        return bool(ok)
    except Exception:
        return False


def unhide_directory(path):
    """يُظهر المجلد عند الحاجة لمراجعته يدوياً."""
    if os.name != "nt":
        return False
    try:
        import ctypes
        return bool(ctypes.windll.kernel32.SetFileAttributesW(
            str(path), 0x80))          # FILE_ATTRIBUTE_NORMAL
    except Exception:
        return False


# ══════════════════════════════════════════════════════════════════
# 3) النسخ الاحتياطي
# ══════════════════════════════════════════════════════════════════

class Stalled(OSError):
    """القاعدة محجوزةٌ ولا تتقدّم نسختها — لا تُنتظر إلى ما لا نهاية."""


STALL_SEC = 20.0                  # أطول وقفةٍ بلا تقدّم قبل أن يُقال السبب


def _uri(path, params="mode=ro"):
    """عنوان ملف القاعدة — يصحّ ولو في اسم المجلد # أو % أو ? أو مسافة."""
    return Path(path).resolve().as_uri() + "?" + params


def _open_backup(path):
    """نسخةٌ محفوظة تُفتح للقراءة وحدها، ولا يُكتب بجوارها شيء."""
    import sqlite3
    still = not Path(str(path) + "-wal").exists()
    return sqlite3.connect(
        _uri(path, "mode=ro" + ("&immutable=1" if still else "")), uri=True,
        timeout=5)


def _copy_pages(src_con, dst_con, pages=64, sleep=0.002, stall=None):
    """`Connection.backup` لا يتوقف أبداً إن بقي أحد الملفين محجوزاً: يعيد
    المحاولة إلى الأبد فتتجمّد الواجهة. هنا وقفةٌ بلا تقدّم تُنهيه بخطأ —
    ويبقى الملف الوجهة كما كان (النسخ كلّه معاملةٌ واحدة)."""
    import time as _t
    limit = STALL_SEC if stall is None else stall
    seen = [None, _t.monotonic()]

    def step(_status, left, _total):
        now = _t.monotonic()
        if left != seen[0]:
            seen[:] = [left, now]
        elif now - seen[1] > limit:
            raise Stalled("قاعدة البيانات محجوزةٌ لعمليةٍ أخرى — أغلق البرنامج"
                          " وافتحه ثم أعد المحاولة")
    src_con.backup(dst_con, pages=pages, sleep=sleep, progress=step)


def safe_copy_db(source, dest):
    """ينسخ قاعدة البيانات بواجهة SQLite لا بنسخ الملف.

    **لماذا**: `shutil.copy2` يقرأ الملف كتلةً واحدة فيتنازع مع
    الواجهة على القفل، ويُنتج نسخة تالفة إن جرت كتابة أثناءه. واجهة
    `Connection.backup` تنسخ على دفعات صغيرة وتُفلت القفل بينها —
    فلا تتجمّد الواجهة ولا تتلف النسخة.
    """
    import sqlite3
    src_con = sqlite3.connect(_uri(source), uri=True, timeout=1)
    try:
        dst_con = sqlite3.connect(str(dest))
        try:
            # رقم إصدار الجداول يُؤخذ معها (المحرّك يضع غيره في النسخة): به
            # يُعرف لاحقاً أن وصف الجداول لم يتغيّر (`_fix_schema`)
            ver = src_con.execute("PRAGMA schema_version").fetchone()[0]
            # 64 صفحة لكل دفعة، مع تنفّس 2 مللي ثانية بينها
            _copy_pages(src_con, dst_con)
            dst_con.execute(f"PRAGMA schema_version = {int(ver)}")
        finally:
            dst_con.close()
    finally:
        src_con.close()
    return dest


def _disk_full(e):
    return (getattr(e, "errno", None) == 28
            or getattr(e, "winerror", None) in (39, 112)
            or "is full" in str(e).lower())


FULL = ("امتلأ القرص فلم تُحفظ النسخة — وبياناتك كما هي لم تتغيّر.\nأفرغ مساحةً"
        " على القرص ثم أعد المحاولة")


def _write_copy(source, dest):
    """النسخة تُكتب باسمٍ مؤقت ثم تأخذ اسمها كاملةً: لا نسخة ناقصة تظهر في
    القائمة إن امتلأ القرص أو انقطعت الكهرباء (5.12.119)."""
    part = Path(str(dest) + ".part")
    try:
        try:
            safe_copy_db(source, part)
        except Exception as e:                    # noqa: BLE001
            if _disk_full(e):
                raise
            try:
                # محجوزةٌ أو تعذّر فتحها: ملفّها **مع** ملف WAL ثم لقطةٌ منهما
                from services import usb_mirror
                part.unlink(missing_ok=True)
                usb_mirror.read_db(source, part)
            except Exception as e2:               # noqa: BLE001
                if _disk_full(e2):
                    raise
                # القاعدة نفسها تالفة: تُحفظ كما هي (قبل استرجاعٍ يصلحها)
                part.unlink(missing_ok=True)
                shutil.copy2(source, part)
                safefile.flush(part)
        os.replace(part, dest)
    except Exception as e:
        if _disk_full(e):
            raise ValueError(FULL) from e
        raise
    finally:
        for x in ("", "-wal", "-shm", "-journal"):
            try:
                Path(str(part) + x).unlink(missing_ok=True)
            except OSError:
                pass


def _digest(path):
    import hashlib
    h = hashlib.sha1()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def make_backup(reason="auto", src=None, force=False, purge=True):
    """نسخة كاملة من قاعدة البيانات + الإعدادات.

    النسخة التي لا تختلف عن أحدث نسخةٍ سابقة تُحذف ويُعاد مسار
    السابقة — إلا إن طُلبت صراحةً (`force`) أو كانت قبل استرجاع
    أو تهيئة (تُحفظ دائماً لأنها ما يُرجَع إليه عند التراجع).
    """
    source = Path(src) if src else db_path()
    if not source.exists():
        return None
    dest_dir = backup_dir()
    prev = list_backups()
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    dest = dest_dir / f"{DB_NAME}_{stamp}_{reason}.bak"
    n = 1
    while dest.exists():                       # نسختان في الثانية نفسها
        n += 1
        dest = dest_dir / f"{DB_NAME}_{stamp}-{n}_{reason}.bak"
    _write_copy(source, dest)
    _note_source(dest, source)
    keep_always = force or reason.startswith("before_") or reason == "manual"
    if prev and not keep_always:
        try:
            if _digest(dest) == _digest(prev[0]["path"]):
                dest.unlink(missing_ok=True)
                return prev[0]["path"]
        except Exception:
            pass
    sound = verify_backup(dest)[0]
    if not sound and prev and not keep_always and \
            not verify_backup(prev[0]["path"])[0]:
        dest.unlink(missing_ok=True)     # نسخةٌ واحدة من القاعدة التالفة تكفي
        return prev[0]["path"]
    # الإعدادات المرافقة
    for name in ("tenant.json", "nav_layout.json"):
        f = data_dir() / name
        if f.exists():
            try:
                safefile.copy(f, dest_dir / f"{name}_{stamp}.bak", times=True)
            except Exception:
                pass
    # 5.12.119: القاعدة تلفت؟ لا يُحذف شيءٌ من النسخ السابقة السليمة — كانت
    # عشرون نسخةً تالفة تمحو كل ما قبلها في يوم عمل
    if purge and sound:
        purge_old()
    return str(dest)


SOURCES = "sources.json"          # من أي ملفٍ أُخذت كل نسخة


def _sources():
    import json
    try:
        d = json.loads(safefile.read_text(backup_dir() / SOURCES))
        return d if isinstance(d, dict) else {}
    except Exception:                             # noqa: BLE001
        return {}


def _note_source(dest, source):
    """يُحفظ مع كل نسخةٍ مسار قاعدتها: مجلد النسخ على الجهاز واحد، وقد يعمل
    عليه البرنامج من فلاشةٍ أو من قرصٍ آخر — فلا تُستعاد نسخةُ هذه إلى تلك."""
    try:
        folder = Path(dest).parent
        d = {k: v for k, v in _sources().items() if (folder / k).exists()}
        d[Path(dest).name] = str(Path(source).resolve())
        safefile.write_json(folder / SOURCES, d, indent=1, keep=True)
    except Exception:                             # noqa: BLE001
        pass


def _installed():
    """البرنامج المثبَّت على مجلد بياناته المعتاد (لا فلاشة ولا اختبار)."""
    from core import config as _cfg
    return bool(getattr(sys, "frozen", False)
                and not (os.environ.get(_cfg.DATA_DIR_ENV) or "").strip())


def _own(backup, dst, sources):
    """النسخة من هذه القاعدة نفسها؟ وما قبل 5.12.119 بلا مصدرٍ محفوظ:
    يُعدّ لها في التثبيت العادي وحده."""
    src = sources.get(backup["name"])
    if not src:
        return _installed()
    return os.path.normcase(src) == os.path.normcase(str(dst.resolve()))


def _stamp_of(name):
    """الختم الزمني من اسم النسخة: gold_erp.db_<ختم>_<سبب>.bak"""
    core = name[len(DB_NAME) + 1:-4] if name.endswith(".bak") else name
    parts = core.split("_")
    return "_".join(parts[:2]) if len(parts) >= 2 else core


def _reason_of(name):
    core = name[len(DB_NAME) + 1:-4] if name.endswith(".bak") else name
    parts = core.split("_", 2)
    return parts[2] if len(parts) > 2 else "auto"


def purge_old(keep=KEEP_LAST):
    """يُبقي آخر `keep` نسخة ويحذف ما قبلها مع ملفاتها المرافقة."""
    removed = 0
    try:
        rows = [r for r in list_backups() if r["reason"] not in KEEP_FOREVER]
        for r in rows[keep:]:
            try:
                for x in ("-wal", "-shm", ""):
                    Path(r["path"] + x).unlink(missing_ok=True)
                removed += 1
                st = _stamp_of(r["name"]).split("-")[0]
                for comp in backup_dir().glob(f"*.json_{st}.bak"):
                    comp.unlink(missing_ok=True)
            except Exception:
                pass
    except Exception:
        pass
    return removed


def list_backups():
    """النسخ الأحدث أولاً — مع سببها وتاريخها وحجمها."""
    out = []
    try:
        for f in sorted(backup_dir().glob(f"{DB_NAME}_*.bak"),
                        key=lambda p: (p.stat().st_mtime, p.name),
                        reverse=True):
            st = f.stat()
            reason = _reason_of(f.name)
            out.append({
                "path": str(f), "name": f.name, "reason": reason,
                "reason_label": REASONS.get(reason, reason),
                "size_kb": round(st.st_size / 1024, 1),
                "when": datetime.fromtimestamp(st.st_mtime)
                .strftime("%Y-%m-%d %H:%M")})
    except Exception:
        pass
    return out


def verify_backup(path):
    """هل النسخة سليمة وقابلة للاسترجاع؟ يعيد (سليمة، سبب)."""
    try:
        con = _open_backup(path)
        try:
            ok = con.execute("PRAGMA quick_check").fetchone()[0]
            if str(ok).lower() != "ok":
                return False, f"الملف تالف: {ok}"
            n = con.execute("SELECT COUNT(*) FROM sqlite_master"
                            " WHERE type='table'").fetchone()[0]
            if n < 5:
                return False, "النسخة لا تحوي جداول النظام"
            try:
                e = con.execute("SELECT COUNT(*) FROM journal_entries"
                                " WHERE is_deleted=0").fetchone()[0]
            except Exception:
                e = 0
            return True, f"{e:,} قيد"
        finally:
            con.close()
    except Exception as ex:
        t = str(ex)
        if "not a database" in t or "malformed" in t:
            t = "الملف تالف"
        return False, t[:150]


# ── التلف يُكتشف مبكراً ويُصلح (5.12.134) ─────────────────────────────
#
# كان الفحص عند الفتح سريعاً (لا يصل كل الملف)، والنسخة التالفة تُؤخذ ولا
# يُقال لأحد: فقد يعمل المستخدم أياماً على ملفٍ فيه تلف، ثم لا يجد نسخةً
# سليمة إلا قديمة. الآن كل نسخةٍ تلقائية (نصف ساعة) تُفحص **كاملةً**؛ فإن
# وُجد التلف في القاعدة الحيّة وُضعت علامةٌ بجوارها وظهر في الشريط السفلي،
# ويُصلح أول فتحٍ تالٍ — من الملف نفسه أولاً، لا بالرجوع إلى نسخةٍ أقدم:
#   · تلفُ الفهارس: تُبنى من الجداول، ولا يضيع شيء.
#   · تلفُ موضعٍ في جدول: يُؤخذ كل ما عداه من الملف، وصفوفُ ذلك الموضع
#     وحدها من آخر نسخةٍ سليمة — ويُقبل إن توازنت القيود كلها.
#   · وإلا: آخر نسخةٍ سليمة كاملةً (`auto_recover`).

MARKED = ".check"                 # <القاعدة>.check: فيها تلفٌ ينتظر الإصلاح
_damaged = {}                     # المسار ← ما وُجد (في هذا التشغيل)
# ليست تلفاً في الملف: قيمةٌ قديمة لا توافق شرطاً أُضيف لاحقاً إلى الجدول
_SOFT = re.compile(r"CHECK constraint failed in |\S+ value in \S+\.\S+")


def faults(con):
    """كل ما يجده الفحص الكامل من تلفٍ في الملف — [] إن كان سليماً."""
    import sqlite3
    out = []
    try:
        for r in con.execute("PRAGMA integrity_check(5000)"):
            out += [x for x in str(r[0]).split("\n")
                    if x and x != "ok" and not x.startswith("***")
                    and not _SOFT.match(x)]
    except sqlite3.OperationalError:
        raise                            # محجوزة — لا تلف
    except sqlite3.DatabaseError as e:
        out.append(str(e))
    return out


def _file_faults(path):
    import sqlite3
    con = sqlite3.connect(_uri(path), uri=True, timeout=5)
    try:
        return faults(con)
    finally:
        con.close()


def mark_damaged(path, why=""):
    """علامةٌ بجوار القاعدة: تُفحص كاملةً وتُصلح قبل أن تُفتح ثانيةً."""
    _damaged[str(path)] = str(why)[:300] or "?"
    try:
        safefile.write_text(str(path) + MARKED, str(why)[:2000] or "?")
    except OSError:
        pass


def damaged(path=None):
    """ما وُجد من تلفٍ في القاعدة المفتوحة — أو ""."""
    return _damaged.get(str(path or db_path()), "")


def _look_over(copy, live):
    """يفحص النسخة المأخوذة كاملةً (ملفٌ ساكن: لا يُوقف أحداً)، فإن وُجد
    فيها تلفٌ سُئلت القاعدة نفسها: أهو فيها أم في النسخة وحدها؟"""
    con = _open_backup(copy)
    try:
        bad = faults(con)
    finally:
        con.close()
    bad = _file_faults(live) if bad else []
    if bad:
        mark_damaged(live, "\n".join(bad[:20]))
    return bad


def _ends(old, name, cols, doubt=()):
    """صفوف جدولٍ فيه موضعٌ تالف: من أوله حتى الموضع، ومن آخره حتى الموضع.

    `doubt`: أرقام صفوف الصفحة التالفة — ما يُقرأ منها قد يكون عبثاً ولو لم
    يعترض المحرّك. يعيد ({رقم الصف: قيمه}، آخر رقمٍ قبله، أول رقمٍ بعده،
    {صفوف الصفحة التالفة كما قُرئت})."""
    import sqlite3
    # اتصالٌ يقرأ وحده: خطأ القراءة لا يمسّ معاملة القاعدة الجديدة
    con, got, edge, maybe = sqlite3.connect(str(old)), {}, [None, None], {}
    try:
        for i, way in enumerate(("", " DESC")):
            q = f'SELECT rowid, {cols} FROM "{name}" NOT INDEXED'
            seen = 0
            try:
                cur = con.execute(f"{q} ORDER BY rowid{way}")
                for r in iter(cur.fetchone, None):
                    if r[0] in got or seen > 5000:
                        break            # التقى الطرفان
                    if seen or r[0] in doubt or not (
                            edge[i] is None or
                            (r[0] < edge[i] if i else r[0] > edge[i])):
                        seen += 1        # دخل الموضع: يُجمع ولا يُعتمد
                        maybe.setdefault(r[0], r)
                        continue
                    got[r[0]], edge[i] = r, r[0]
            except sqlite3.DatabaseError:
                pass
            try:                         # والصف الملاصق للموضع (يُقرأ وحده)
                while edge[i] is not None and not seen:
                    r = con.execute(f"{q} WHERE rowid {'<' if i else '>'} ?"
                                    f" ORDER BY rowid{way} LIMIT 1",
                                    (edge[i],)).fetchone()
                    if r is None or r[0] in got or r[0] in doubt or \
                            abs(r[0] - edge[i]) != 1:
                        break            # البحث في صفحةٍ تالفة يقفز صفوفاً
                    got[r[0]], edge[i] = r, r[0]
            except sqlite3.DatabaseError:
                pass
    finally:
        con.close()
    return got, edge[0], edge[1], maybe


def _hurt_pages(old, found):
    """من وصف التلف: {الجدول: أرقام صفحاته التالفة}، وهل عُرف كله؟"""
    import sqlite3
    con = sqlite3.connect(str(old))
    try:
        roots = {r[0]: r[1:] for r in con.execute(
            "SELECT rootpage, type, tbl_name FROM sqlite_master WHERE"
            " rootpage>0")}
    except sqlite3.DatabaseError:
        return {}
    finally:
        con.close()
    out = {}
    for x in found:
        m = re.match(r"Tree (\d+) page (\d+)", x)
        if m and roots.get(int(m.group(1)), ("",))[0] == "table":
            out.setdefault(roots[int(m.group(1))][1], set()).add(
                int(m.group(2)))
    return out


def _rowids_on(old, pages):
    """أرقام الصفوف المكتوبة في صفحاتٍ بعينها (صفحة صفوفٍ: نوعها 13)."""
    out = set()
    with open(old, "rb") as f:
        size = int.from_bytes(f.read(18)[16:18], "big")
        size = 65536 if size == 1 else size
        for n in pages:
            f.seek((n - 1) * size)
            b = f.read(size)
            o = 100 if n == 1 else 0
            if len(b) < size or b[o] != 13:
                continue
            for c in range(int.from_bytes(b[o + 3:o + 5], "big")):
                try:
                    at = o + 8 + 2 * c
                    at = int.from_bytes(b[at:at + 2], "big")
                    out.add(_varint(b, _varint(b, at)[1])[0])
                except (IndexError, TypeError):
                    continue
    return out


def _varint(b, i):
    v = 0
    for k in range(9):
        c = b[i + k]
        if k == 8:
            return v << 8 | c, i + 9
        v = v << 7 | c & 0x7F
        if c < 0x80:
            return v, i + k + 1


def _schema_pages(b, size):
    """أرقام صفحات وصف الجداول (شجرة الصفحة الأولى وتتمّاتها) — من ملفٍ سليم."""
    def n4(i):
        return int.from_bytes(b[i:i + 4], "big")
    out, todo, use = [], [1], size - b[20]
    while todo:
        n = todo.pop()
        out.append(n)
        base = (n - 1) * size
        o = base + (100 if n == 1 else 0)
        cells = o + (12 if b[o] == 5 else 8)
        for c in range(int.from_bytes(b[o + 3:o + 5], "big")):
            at = cells + 2 * c
            at = base + int.from_bytes(b[at:at + 2], "big")
            if b[o] == 5:
                todo.append(n4(at))
                continue
            p, at = _varint(b, at)
            at, top = _varint(b, at)[1], use - 35
            if p > top:                  # نصٌّ طويل: بقيته في صفحاتٍ أخرى
                low = (use - 12) * 32 // 255 - 23
                k = low + (p - low) % (use - 4)
                nxt = n4(at + (k if k <= top else low))
                while nxt:
                    out.append(nxt)
                    nxt = n4((nxt - 1) * size)
        if b[o] == 5:
            todo.append(n4(o + 8))
    return out


def _fix_schema(old, spare):
    """التلف في وصف الجداول نفسه (أول الملف): يُؤخذ من النسخة السليمة إن
    ثبت أن الوصف لم يتغيّر منذ أُخذت — فالصفوف كلها في مواضعها."""
    a, b = bytearray(Path(old).read_bytes()), Path(spare).read_bytes()
    size = int.from_bytes(b[16:18], "big")
    size = 65536 if size == 1 else size
    pages = _schema_pages(b, size)
    if len(a) < max(pages) * size:
        return False
    head = a[:20] == b[:18] + a[18:20] and a[18] in (1, 2)
    if head and a[40:44] != b[40:44]:
        return False                     # أُضيف جدولٌ أو عُدّل بعد النسخة
    if not head:                         # أول الملف نفسه تالف
        # ولا يُعرف رقمه: يكفي أن بقية الوصف مطابقةٌ للنسخة حرفاً بحرف
        rest = [((n - 1) * size, n * size) for n in pages if n != 1]
        if not rest or any(a[i:j] != b[i:j] for i, j in rest):
            return False
        a[:100] = b[:100]
        a[28:32] = (len(a) // size).to_bytes(4, "big")
        a[32:40] = bytes(8)
        wal = Path(str(old) + "-wal")
        a[18:20] = b"\2\2" if wal.exists() and wal.stat().st_size else b"\1\1"
    for n in pages:
        i = (n - 1) * size
        a[max(i, 100):i + size] = b[max(i, 100):i + size]
    Path(old).write_bytes(a)
    return True


def _readable(con):
    """هل يُقرأ وصف الجداول؟"""
    import sqlite3
    try:
        con.execute("SELECT COUNT(*) FROM sqlite_master").fetchone()
        return True
    except sqlite3.OperationalError:
        raise
    except sqlite3.DatabaseError:
        return False


def _rebuild(old, new, found=(), spare=None):
    """قاعدةٌ جديدة من صفوف `old` كلها، وفهارسها تُبنى من أولها.

    يعيد الجداول التي أُخذ موضعٌ منها من النسخة `spare` — أو None إن لم
    تكتمل أو لم تصحّ (فيُرجع إلى النسخة كاملةً)."""
    pages = _hurt_pages(old, found)
    if pages and not spare:
        return None                      # في الجداول تلف: يلزمه نسخة
    hurt = sorted(pages)
    while True:
        _wipe(new)
        bad = _build(old, new, spare, hurt, pages)
        # جدولٌ فيه موضعٌ تالف: يُعاد من أوله وهو معروف — SQLite يمنع كل
        # كتابةٍ على اتصالٍ صادف تلفاً حتى تنتهي معاملته
        if not isinstance(bad, str) or not spare or bad in hurt:
            return hurt if bad is True else None
        hurt.append(bad)


def _build(old, new, spare, hurt, pages):
    """True إن اكتملت وصحّت · اسم الجدول الذي تعذّرت قراءته · False."""
    import sqlite3
    con = sqlite3.connect(str(new), isolation_level=None)
    name = None
    try:
        con.execute("PRAGMA foreign_keys = OFF")
        con.execute("ATTACH ? AS old", (str(old),))
        if spare:
            con.execute("ATTACH ? AS spare", (str(spare),))
        for p in ("user_version", "application_id"):
            v = con.execute(f"PRAGMA old.{p}").fetchone()[0]
            con.execute(f"PRAGMA main.{p} = {int(v)}")
        con.execute("BEGIN")             # بلا قفلٍ على الملفين المقروءين
        parts = con.execute(
            "SELECT type, name, sql FROM old.sqlite_master WHERE sql NOT NULL"
            " ORDER BY rowid").fetchall()
        for t, name, q in parts:
            if t != "table" or name.startswith("sqlite_"):
                continue
            con.execute(q)
            info = con.execute(f'PRAGMA old.table_info("{name}")').fetchall()
            alias = any(c[5] and str(c[2]).upper() == "INTEGER" for c in info)
            cols = ", ".join(f'"{c[1]}"' for c in info)
            into = cols if alias else "rowid, " + cols
            plain = f'INSERT INTO main."{name}"({into}) SELECT {into} FROM'
            if name not in hurt:
                # WHERE يمنع نقل الفهارس كما هي (طريق SQLite المختصر)
                con.execute(f'{plain} old."{name}" NOT INDEXED WHERE 1=1')
                continue
            marks = ", ".join("?" * (len(info) + 1))
            got, lo, hi, maybe = _ends(
                old, name, cols, _rowids_on(old, pages.get(name, ())))
            con.executemany(f'INSERT INTO main."{name}"(rowid, {cols})'
                            f" VALUES({marks})", got.values())
            gap = [f"rowid > {int(lo)}"] if lo is not None else []
            gap += [f"rowid < {int(hi)}"] if hi is not None else []
            con.execute(f'{plain.replace("INSERT", "INSERT OR IGNORE")}'
                        f' spare."{name}" NOT INDEXED WHERE '
                        + (" AND ".join(gap) or "1=1"))
            # وما أُدخل بعد النسخة في الصفحة التالفة نفسها: كما قُرئ إن صحّ
            con.executemany(
                f'INSERT OR IGNORE INTO main."{name}"(rowid, {cols})'
                f" VALUES({marks})",
                [r for i, r in maybe.items() if (lo is None or i > lo)
                 and (hi is None or i < hi)])
        name = None
        if con.execute("SELECT 1 FROM old.sqlite_master WHERE"
                       " name='sqlite_sequence'").fetchone():
            con.execute("DELETE FROM main.sqlite_sequence")
            con.execute("INSERT INTO main.sqlite_sequence SELECT * FROM"
                        " old.sqlite_sequence")
        for kind in ("index", "view", "trigger"):
            for t, _n, q in parts:
                if t == kind:
                    con.execute(q)
        con.execute("COMMIT")
        con.execute("DETACH old")
        if spare:
            con.execute("DETACH spare")
        # ما بقي من الموضع وليس في النسخة يُخلّ بقيدٍ أو مستند: فلا تُقبل
        return not faults(con) and not (hurt and _odd(con) - _odd(spare))
    except sqlite3.DatabaseError as e:
        if _disk_full(e):
            raise
        return name if name and "malformed" in str(e) else False
    finally:
        con.close()


def _odd(db):
    """ما لا يستقيم في القاعدة: قيدٌ غير متوازن أو بلا أسطر، ومستندٌ بلا
    قيده، وصفٌّ بلا أصله — يُقاس بعد جمع صفوفٍ من موضعين."""
    import sqlite3

    from services import health
    con = db if isinstance(db, sqlite3.Connection) else _open_backup(db)
    con.row_factory = sqlite3.Row
    try:
        return ({("قيد", r["id"]) for r in health.check_double_entry(con)}
                | set(health.check_orphans(con))
                | {tuple(r) for r in con.execute("PRAGMA foreign_key_check")})
    finally:
        con.row_factory = None
        if con is not db:
            con.close()


def _sound_copy(dst, folder_file):
    """أحدث نسخةٍ سليمة من هذه القاعدة، منسوخةً بجوارها — أو None."""
    known, since = _sources(), _reset_at()
    for b in list_backups():
        try:
            if not _own(b, dst, known) or \
                    since and Path(b["path"]).stat().st_mtime <= since:
                continue
            if not verify_backup(b["path"])[0]:
                continue
            shutil.copyfile(b["path"], folder_file)
            return b
        except Exception as e:                    # noqa: BLE001
            if _disk_full(e):
                raise
    return None


def _mend(dst):
    """يُصلح القاعدة من ملفها نفسه — True إن أُصلحت.

    يعمل على نسخةٍ من ملفاتها، والأصل يُنقل جانباً ولا يُحذف."""
    import sqlite3
    old, new, spare = (Path(f"{dst}.{x}.part")
                       for x in ("mend", "mended", "spare"))
    try:
        for x in ("", "-wal"):
            p = Path(str(dst) + x)
            if p.exists():
                _copy_anyhow(p, str(old) + x)
        copy = None                      # النسخة السليمة إن لزمت
        for again in (False, True):
            con = sqlite3.connect(str(old))
            try:
                found = faults(con)
                if not found and not again:
                    return False         # لا تلف في الملف: ليس هذا علاجه
                if _readable(con):
                    con.execute("PRAGMA wal_checkpoint(TRUNCATE)")
                    break
            finally:
                con.close()
            copy = None if again else _sound_copy(dst, spare)
            if not copy or not _fix_schema(old, spare):
                return False
        b, n = None, _rebuild(old, new, found)
        if n is None:
            b = copy or _sound_copy(dst, spare)
            n = _rebuild(old, new, found, spare) if b else None
        if n is None:
            return False
        safefile.flush(new)
        _close_mine()
        kept = _aside(dst)
        os.replace(new, dst)
        _tell({"recovered": True, "why": "patched" if n else "mended",
               "from": b["name"] if b else "", "kept": str(kept),
               "when": b["when"] if b else ""})
        return True
    except sqlite3.DatabaseError as e:
        if _disk_full(e):
            raise
        return False
    finally:
        _wipe(old, new, spare)


def _copy_anyhow(src, dst):
    """نسخُ ملفٍ على قرصٍ فيه قطاعٌ لا يُقرأ: موضعه أصفار، وما عداه كما هو."""
    try:
        shutil.copyfile(src, dst)
        return
    except OSError as e:
        if _disk_full(e):
            raise
    size, step = os.path.getsize(src), 4096
    with open(src, "rb", buffering=0) as fi, open(dst, "wb") as fo:
        for at in range(0, size, step):
            try:
                fi.seek(at)
                b = fi.read(step)
            except OSError:
                b = b""
            fo.write(b.ljust(min(step, size - at), b"\0"))


def _unreadable(path):
    """على القرص موضعٌ من الملف لا يُقرأ (قطاعٌ تالف) — لا ملفٌ محجوز."""
    for _i in range(2):
        try:
            with open(path, "rb") as f:
                while f.read(1 << 20):
                    pass
            return False
        except PermissionError:
            return False
        except OSError:
            continue
    return True


def _wipe(*files):
    for f in files:
        for x in ("", "-wal", "-shm", "-journal"):
            try:
                Path(str(f) + x).unlink(missing_ok=True)
            except OSError:
                pass


def _close_mine():
    try:
        from database.database import close_thread_connection
        close_thread_connection()
    except Exception:                             # noqa: BLE001
        pass


def _heal_marked(dst):
    """قاعدةٌ وُجد فيها تلفٌ في تشغيلٍ سابق: تُفحص كاملةً الآن وتُصلح."""
    import sqlite3
    mark = Path(str(dst) + MARKED)
    if not mark.exists() or db_state(dst) == "missing":
        return None
    r = None
    try:
        bad = _file_faults(dst)          # [] : سليمة (استُرجعت نسخةٌ مثلاً)
    except sqlite3.OperationalError as e:
        if not _unreadable(dst):
            return None                  # محجوزة الآن — العلامة تبقى
        bad = [str(e)]
    except sqlite3.DatabaseError as e:
        bad = [str(e)]
    if bad:
        r = auto_recover(dst, force=True)
        if not r["recovered"]:
            _damaged[str(dst)] = r["reason"]
            return r                     # العلامة تبقى: يُعاد في الفتح التالي
    _damaged.pop(str(dst), None)
    try:
        mark.unlink()
    except OSError:
        pass
    return r


class BackupWorker(threading.Thread):
    """خيط خلفي ينسخ تلقائياً بلا تدخل المستخدم ولا تعطيل الواجهة."""

    def __init__(self, interval=BACKUP_EVERY_SEC):
        super().__init__(daemon=True, name="TreeSoftBackup")
        self.interval = interval
        self._stop = threading.Event()
        self.last = {"when": "", "ok": False, "path": "", "error": ""}

    def stop(self):
        self._stop.set()

    def run(self):
        # أول نسخة بعد دقيقة من الإقلاع
        if self._stop.wait(timeout=60):
            return
        while True:
            live = db_path()
            try:
                p = make_backup("auto", src=live)
                if p:
                    _look_over(p, live)
                self.last = {"when": datetime.now().strftime("%Y-%m-%d %H:%M"),
                             "ok": bool(p), "path": p or "", "error": ""}
            except Exception as e:
                self.last = {"when": datetime.now().strftime("%Y-%m-%d %H:%M"),
                             "ok": False, "path": "", "error": str(e)[:150]}
                if not _disk_full(e) and _unreadable(live):
                    mark_damaged(live, str(e))
            if self._stop.wait(timeout=self.interval):
                return


_worker = None


def start_backup_worker(interval=BACKUP_EVERY_SEC):
    global _worker
    if _worker is None or not _worker.is_alive():
        _worker = BackupWorker(interval)
        _worker.start()
    return _worker


def status():
    return dict(_worker.last) if _worker else {
        "when": "", "ok": False, "path": "", "error": "لم يبدأ بعد"}


# ══════════════════════════════════════════════════════════════════
# 4) الاسترداد التلقائي
# ══════════════════════════════════════════════════════════════════

RESET_MARK = ".data_reset_at"     # تهيئةٌ كاملة طلبها المستخدم: لا تُسترجع
RECOVERED = ".recovered.json"      # ما استُعيد تلقائياً — يُقال مرةً واحدة


def _base_dir():
    import config
    return Path(str(config.BASE_DIR))


def mark_reset():
    """التهيئة الكاملة تحذف القواعد عمداً: النسخ التي قبلها لا تعود وحدها
    (تبقى في القائمة لمن يريدها)."""
    import time as _t
    try:
        d = _base_dir() / "data"
        d.mkdir(parents=True, exist_ok=True)
        safefile.write_text(d / RESET_MARK, repr(_t.time()))
    except Exception:                             # noqa: BLE001
        pass


def _reset_at():
    try:
        return float((_base_dir() / "data" / RESET_MARK)
                     .read_text(encoding="utf-8"))
    except Exception:                             # noqa: BLE001
        return 0.0


def db_state(path):
    """حال ملف القاعدة: missing · bad · ok. و«محجوزة» ليست تالفة."""
    import sqlite3
    p = Path(path)
    try:
        if not p.exists() or p.stat().st_size == 0:
            return "missing"
    except OSError:
        return "ok"
    try:
        con = sqlite3.connect(str(p), timeout=2)
        try:
            con.execute("PRAGMA schema_version").fetchone()
            names = {r[0] for r in con.execute(
                "SELECT name FROM sqlite_master WHERE type='table'")}
            for t in ("accounts", "users", "journal_entries",
                      "journal_lines"):
                if t in names:
                    con.execute(f"SELECT * FROM {t} LIMIT 1").fetchone()
        finally:
            con.close()
    except sqlite3.OperationalError as e:
        # محجوزة أو لا تُفتح الآن — لا تُمسّ. إلا قطاعاً تالفاً (5.12.134)
        return "bad" if "I/O" in str(e) and _unreadable(p) else "ok"
    except sqlite3.DatabaseError:
        return "bad"
    return "ok"


def _aside(dst):
    """القاعدة التالفة تُنقل جانباً بملفّاتها — لا يُحذف منها شيء."""
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    n, keep = 1, dst.with_name(f"{dst.name}.damaged_{stamp}")
    while keep.exists():
        n += 1
        keep = dst.with_name(f"{dst.name}.damaged_{stamp}-{n}")
    for x in ("-wal", "-shm", "-journal", ""):   # القاعدة نفسها آخراً
        p = Path(str(dst) + x)
        if p.exists():
            os.replace(p, str(keep) + x)
    return keep


def auto_recover(target=None, force=False):
    """يستعيد أحدث نسخةٍ **سليمة** إن كانت القاعدة مفقودةً أو تالفة.

    يُستدعى قبل فتح القاعدة وإنشاء جداولها (الإقلاع، ودخول الحساب، وفتح
    السنة). 5.12.119: كان يُستدعى بعد إنشاء الجداول فلا يجد شيئاً مفقوداً،
    ولا يجرّب إلا أحدث نسخةٍ ولو كانت تالفة، ولا يعرف قواعد الحسابات. الآن
    يمرّ على النسخ من الأحدث حتى يجد السليمة، ويبنيها بجوار مكانها ثم
    يضعها فيه دفعةً واحدة، والتالفة تُنقل جانباً ولا تُحذف.

    `force`: ظهر التلف أثناء فتحها (في موضعٍ لا يصله الفحص السريع)."""
    dst = Path(target) if target else db_path()
    state = "bad" if force else db_state(dst)
    if state == "ok":
        return {"recovered": False, "reason": "قاعدة البيانات موجودة"}
    if state == "bad":
        # 5.12.134: يُصلح من ملفه نفسه أولاً — فيبقى ما أُدخل بعد آخر نسخة
        try:
            if _mend(dst):
                return {"recovered": True, "mended": True, "from": "",
                        "why": "mended"}
        except Exception as e:                    # noqa: BLE001
            if _disk_full(e):
                return {"recovered": False, "reason": FULL, "state": state}
    since = _reset_at()
    tried = []
    tmp = Path(str(dst) + ".recovering")
    known = _sources()
    for b in list_backups():
        try:
            if not _own(b, dst, known):
                continue
            if since and Path(b["path"]).stat().st_mtime <= since:
                continue
            ok, why = verify_backup(b["path"])
            if not ok:
                tried.append(f"{b['name']}: {why}")
                continue
            dst.parent.mkdir(parents=True, exist_ok=True)
            tmp.unlink(missing_ok=True)
            con = _open_backup(b["path"])
            try:
                import sqlite3
                out = sqlite3.connect(str(tmp))
                try:
                    _copy_pages(con, out, pages=-1)
                finally:
                    out.close()
            finally:
                con.close()
            with open(tmp, "r+b") as f:
                os.fsync(f.fileno())
            _close_mine()
            kept = _aside(dst) if state == "bad" else None
            for x in ("-wal", "-shm", "-journal"):
                p = Path(str(dst) + x)
                if p.exists():                    # بقايا قاعدةٍ لم تعد موجودة
                    os.replace(p, str(dst) + f".lost{x}")
            os.replace(tmp, dst)
            res = {"recovered": True, "from": b["name"], "when": b["when"],
                   "why": state, "kept": str(kept or ""), "entries": why}
            _tell(res)
            return res
        except Exception as e:                    # noqa: BLE001
            if _disk_full(e):
                return {"recovered": False, "reason": FULL, "state": state}
            tried.append(f"{b['name']}: {e}"[:200])
        finally:
            for x in ("", "-wal", "-shm", "-journal"):
                try:
                    Path(str(tmp) + x).unlink(missing_ok=True)
                except OSError:
                    pass
    return {"recovered": False, "state": state, "tried": tried,
            "reason": ("كل النسخ الاحتياطية تالفة" if tried
                       else "لا توجد نسخة احتياطية")}


def _tell(res):
    """يُحفظ ما استُعيد ليُقال في شاشة الدخول وسجلّ النشاط — مرةً واحدة."""
    try:
        d = _base_dir() / "data"
        d.mkdir(parents=True, exist_ok=True)
        safefile.write_json(d / RECOVERED, res)
    except Exception:                             # noqa: BLE001
        pass


def take_recovered():
    """نصّ ما استُعيد تلقائياً منذ آخر سؤال — ثم يُمحى."""
    import json
    try:
        p = _base_dir() / "data" / RECOVERED
        d = json.loads(p.read_text(encoding="utf-8"))
        p.unlink(missing_ok=True)
    except Exception:                             # noqa: BLE001
        return ""
    if d.get("why") == "mended":
        return ("ظهر تلفٌ في ملف البيانات فأُصلح وحده — ولم يُفقد من بياناتك"
                " شيء. إن تكرّر هذا فالقرص نفسه يحتاج فحصاً")
    if d.get("why") == "patched":
        return ("ظهر تلفٌ في ملف البيانات فأُصلح وحده: بقي كل ما أدخلته، وما"
                f" كان في الموضع التالف عاد من نسخة {d.get('when')}. راجع آخر"
                " ما عدّلته. وإن تكرّر هذا فالقرص نفسه يحتاج فحصاً")
    return (("ملف البيانات كان تالفاً" if d.get("why") == "bad"
             else "ملف البيانات كان مفقوداً")
            + f" — فاستُعيد وحده من نسخة {d.get('when')} ({d.get('entries')})."
              " راجع ما أُدخل بعدها")


def heal_shared():
    """قبل الدخول: القاعدة المشتركة القديمة (`data/gold_erp.db`).

    تُستعاد فقط إن كانت هي قاعدة العمل (لا حسابات على الجهاز): وإلا فقد
    انتقلت بياناتها إلى حسابها ولا تعود — لا تُرى بيانات حسابٍ في غيره."""
    from services import tenant_db
    dst = db_path()
    if tenant_db.list_tenant_dbs(_base_dir()) or \
            dst.with_name("gold_erp_legacy_backup.db").exists():
        if db_state(dst) == "bad":
            _aside(dst)                           # فارغةٌ تُنشأ من جديد
        return {"recovered": False, "reason": "البيانات في حساباتها"}
    return _heal_marked(dst) or auto_recover(dst)


def heal():
    """قبل فتح قاعدة الحساب أو السنة: المفقودة والتالفة تُستعادان من نسخها.

    يرفع خطأً واضحاً إن كانت تالفةً ولا نسخة سليمة — ولا يُنشئ فوقها."""
    r = _heal_marked(db_path()) or auto_recover()
    if not r["recovered"] and r.get("state") == "bad" and \
            db_state(db_path()) == "bad":
        raise ValueError(
            "ملف بيانات هذا الحساب تالف، ولم تُستعد نسخةٌ منه: "
            f"{r['reason']}.\nلم يُحذف شيء — استعد من الفلاشة من شاشة الدخول"
            f" («استعادة من فلاشة»).\nالملف: {db_path()}")
    return r


def einvoice_head(path):
    """آخر عدّاد فاتورةٍ إلكترونية (ICV) في ملف قاعدة — 0 إن لم يكن.

    يُقرأ للقراءة وحدها: يُقارَن به قبل الاسترجاع (5.0.7)."""
    import sqlite3
    try:
        con = sqlite3.connect(_uri(path), uri=True, timeout=5)
        try:
            if not con.execute("SELECT 1 FROM sqlite_master WHERE"
                               " type='table' AND name='fatoora_documents'"
                               ).fetchone():
                return 0
            r = con.execute("SELECT MAX(icv) FROM fatoora_documents"
                            " WHERE COALESCE(env,'')='production'"
                            ).fetchone()
            return int(r[0] or 0)
        finally:
            con.close()
    except Exception:
        return 0


def einvoice_rollback(backup_path):
    """كم فاتورةً إلكترونية أُرسلت للهيئة بعد هذه النسخة؟

    استرجاعُ نسخةٍ أقدم من آخر مستندٍ رسمي يعيد العدّاد وأرقام الفواتير
    إلى الوراء — فتصدر فواتير جديدة بأرقامٍ وعدّاداتٍ سبق أن أُبلغت بها
    الهيئة. يعيد (عدّاد القاعدة الحالية، عدّاد النسخة)."""
    try:
        cur = einvoice_head(db_path())
    except Exception:
        cur = 0
    return cur, einvoice_head(backup_path)


def restore(backup_path, target=None, staged=False):
    """يسترجع نسخة محددة — ويحفظ الحالية أولاً نسخةً «قبل الاسترجاع».

    `staged` (5.12.119، وهو ما تستعمله نافذة النسخ): تُجهَّز النسخة وتُفحص
    الآن وتوضع مكان القاعدة **أول التشغيل التالي** قبل أن يفتحها أحد
    (`usb_restore.apply_pending`): لا قفل يمنعها، ولا خيط خلفي يكتب فيها
    قبل إعادة التشغيل، وانقطاع الكهرباء يُكمَل أو تبقى البيانات كما هي.
    يُعيد pending=True. وإلا (أو كانت القاعدة خارج مجلد البيانات) فالاستبدال
    عبر `sqlite3.backup` **داخل** ملف القاعدة القائم: الاتصالات المفتوحة
    تقرأ المحتوى الجديد مباشرة، ولا يبقى ملف WAL قديمٌ يخلط النسختين.
    """
    import sqlite3
    dst = Path(target) if target else db_path()
    src = Path(backup_path)
    if not src.exists():
        raise FileNotFoundError("النسخة غير موجودة")
    ok, why = verify_backup(src)
    if not ok:
        raise ValueError(f"لا تُسترجع هذه النسخة — {why}")
    _damaged.pop(str(dst), None)
    before = None
    if dst.exists():
        # بلا تدوير الآن: لو كانت المسترجَعة أقدمَ العشرين لحذفها
        # التدوير قبل قراءتها. يُدوَّر بعد اكتمال الاسترجاع.
        before = make_backup("before_restore", src=dst, force=True,
                             purge=False)
    if staged:
        from services import usb_restore
        if usb_restore.prepare_backup(src, dst):
            purge_old()
            return {"restored": src.name, "before": before, "pending": True}
    try:
        from database.database import close_thread_connection
        close_thread_connection()
    except Exception:
        pass
    dst.parent.mkdir(parents=True, exist_ok=True)
    if db_state(dst) == "bad":
        _aside(dst)                      # لا يُكتب داخل ملفٍ تالف
    s_con = _open_backup(src)
    from database.database import wal_setup
    d_con = wal_setup(sqlite3.connect(str(dst), timeout=1))
    try:
        _copy_pages(s_con, d_con, pages=256)
        d_con.commit()
    except sqlite3.OperationalError as e:
        if _disk_full(e):
            raise ValueError(FULL) from e
        raise
    finally:
        d_con.close()
        s_con.close()
    purge_old()
    return {"restored": src.name, "before": before, "pending": False}


def info():
    """معلومات المسارات — لعرضها في شاشة الصيانة."""
    try:
        import config
        base = str(config.BASE_DIR)
    except Exception:
        base = ""
    return {
        # مجلد العمل الفعلي: هو ما يحدّد مكان القاعدة، وقد يختلف عن
        # `data_dir` أدناه. إظهاره يجيب سؤال «أين بياناتي؟» بلا تخمين.
        "base_dir": base,
        "data_dir": str(data_dir()),
        "backup_dir": str(backup_dir()),
        "db_path": str(db_path()),
        "db_exists": db_path().exists(),
        "db_size_kb": (round(db_path().stat().st_size / 1024, 1)
                       if db_path().exists() else 0),
        "backups": len(list_backups()),
        "keep_last": KEEP_LAST,
        "keep_days": KEEP_DAYS,
        "interval_min": BACKUP_EVERY_SEC // 60,
        "frozen": bool(getattr(sys, "frozen", False)),
    }
