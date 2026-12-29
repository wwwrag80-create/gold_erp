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
import shutil
import sys
import threading
from datetime import datetime
from pathlib import Path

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
            # 64 صفحة لكل دفعة، مع تنفّس 2 مللي ثانية بينها
            _copy_pages(src_con, dst_con)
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
                shutil.copy2(f, dest_dir / f"{name}_{stamp}.bak")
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
        d = json.loads((backup_dir() / SOURCES).read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except Exception:                             # noqa: BLE001
        return {}


def _note_source(dest, source):
    """يُحفظ مع كل نسخةٍ مسار قاعدتها: مجلد النسخ على الجهاز واحد، وقد يعمل
    عليه البرنامج من فلاشةٍ أو من قرصٍ آخر — فلا تُستعاد نسخةُ هذه إلى تلك."""
    import json
    try:
        folder = Path(dest).parent
        d = {k: v for k, v in _sources().items() if (folder / k).exists()}
        d[Path(dest).name] = str(Path(source).resolve())
        tmp = folder / (SOURCES + ".part")
        tmp.write_text(json.dumps(d, ensure_ascii=False, indent=1),
                       encoding="utf-8")
        os.replace(tmp, folder / SOURCES)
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
            try:
                p = make_backup("auto")
                self.last = {"when": datetime.now().strftime("%Y-%m-%d %H:%M"),
                             "ok": bool(p), "path": p or "", "error": ""}
            except Exception as e:
                self.last = {"when": datetime.now().strftime("%Y-%m-%d %H:%M"),
                             "ok": False, "path": "", "error": str(e)[:150]}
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
        (d / RESET_MARK).write_text(repr(_t.time()), encoding="utf-8")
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
    except sqlite3.OperationalError:
        return "ok"                      # محجوزة أو لا تُفتح الآن — لا تُمسّ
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
            try:
                from database.database import close_thread_connection
                close_thread_connection()
            except Exception:                     # noqa: BLE001
                pass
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
    import json
    try:
        d = _base_dir() / "data"
        d.mkdir(parents=True, exist_ok=True)
        (d / RECOVERED).write_text(json.dumps(res, ensure_ascii=False),
                                   encoding="utf-8")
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
    return auto_recover(dst)


def heal():
    """قبل فتح قاعدة الحساب أو السنة: المفقودة والتالفة تُستعادان من نسخها.

    يرفع خطأً واضحاً إن كانت تالفةً ولا نسخة سليمة — ولا يُنشئ فوقها."""
    r = auto_recover()
    if not r["recovered"] and r.get("state") == "bad":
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
