# -*- coding: utf-8 -*-
"""نسخة الفلاشة التلقائية (5.12.37) — بيانات المصنع والبرنامج على فلاشة،
تُفتح على أي جهاز كأنها جهاز المصنع.

الغرض: حريقٌ أو عطلٌ يُتلف جهاز المصنع لا يُضيّع شيئاً. يُختار قرص الفلاشة
مرةً واحدة، ثم يبقى ما عليها مطابقاً لجهاز المصنع حتى آخر ثوانٍ:

    <الفلاشة>:\\افتح نظام الذهب من الفلاشة.bat   ← يُشغَّل على أي جهاز
    <الفلاشة>:\\اقرأني - نسخة الفلاشة.txt
    <الفلاشة>:\\TreeSoft_Mirror\\
        mirror.json     هوية هذه الفلاشة (تُعرف بها ولو تغيّر حرف القرص)
        Program\\        نسخة البرنامج نفسه (gold_erp.exe ومكتباته)
        Data\\           نسخة مجلد البيانات كاملاً (القواعد والصور والتحديثات)
        Settings\\       إعدادات الاتصال العامة فقط (لا مفاتيح خدمة)
        History\\<يوم>\\  نسخة كل يوم من القواعد — آخر 30 يوماً

**الحرص على ألا يضيع شيء** — كل قاعدة:
* القواعد لا تُنسخ ملفاً بل بواجهة SQLite (`backup`) إلى ملفٍ مؤقت على
  الجهاز، ثم تُفحص (`quick_check`)، ثم تُكتب إلى الفلاشة باسمٍ مؤقت
  و`fsync` ثم تُبدَّل بالقديمة دفعةً واحدة. نزع الفلاشة في أي لحظة يترك
  النسخة السابقة سليمة — لا ملف نصف مكتوب.
* لا يُحذف من الفلاشة شيءٌ حُذف من الجهاز (إضافةٌ فقط) — إلا مجلدات الكود
  `app_code*` فهي تُطابَق تماماً كي لا يعمل كودٌ قديم.
* **فُتحت الفلاشة على جهاز آخر؟** (ملف المشغّل، أو ملفات قاعدةٍ مفتوحة، أو
  ملفٌّ تغيّر عمّا كُتب) ← يتوقف النسخ ولا يكتب فوق ما أُدخل هناك. والاستئناف
  ينقل نسخة الفلاشة كاملةً إلى History أولاً — لا يُحذف شيء.
* البرنامج المفتوح من الفلاشة نفسها لا ينسخ (لا ينسخ الشيء إلى نفسه).
* قفلٌ على الفلاشة: نسختان من البرنامج على جهازٍ واحد لا تكتبان معاً.
* المساحة تُفحص قبل كل ملفٍ كبير؛ وتُكتب نسخة أخيرة عند إغلاق البرنامج.
"""
import hashlib
import json
import os
import shutil
import sqlite3
import sys
import tempfile
import threading
import time
import uuid
from contextlib import contextmanager
from datetime import date, datetime, timedelta
from pathlib import Path

ROOT_NAME = "TreeSoft_Mirror"
MARKER = "mirror.json"
STATE_NAME = ".mirror_state.json"
LOCK_NAME = ".mirror.lock"
OPENED = "OPENED_FROM_FLASH.txt"
LOG_NAME = "mirror_log.txt"
LAUNCHER = "افتح نظام الذهب من الفلاشة.bat"
README = "اقرأني - نسخة الفلاشة.txt"
CONFIG = "usb_mirror.json"              # في مجلد البيانات
CHECK_EVERY = 3.0                       # فحص «هل كُتب شيء؟» كل 3 ثوانٍ
FULL_EVERY = 60.0                       # ومسحٌ كامل للملفات كل دقيقة
MISSING_EVERY = 5.0                     # البحث عن فلاشةٍ غير موصولة
ERROR_EVERY = 30.0                      # إعادة المحاولة بعد خطأ (مساحة، قفل…)
KEEP_DAYS = 30
MIN_FREE = 64 * 1024 * 1024             # يبقى على الفلاشة هذا القدر فارغاً
DB_EXT = (".db", ".sqlite", ".sqlite3")
SKIP_SUFFIX = ("-wal", "-shm", "-journal", ".tmp", ".part", ".lock",
               ".mirror-tmp")
SKIP_NAMES = {".boot_pending", "__pycache__", "Thumbs.db", "desktop.ini",
              ".DS_Store"}
EXACT_PREFIX = "app_code"               # الكود يُطابَق تماماً (لا إضافة فقط)
SETTINGS_FILES = ("cloud_public.env", "update_source.json")
SQLITE_HEAD = b"SQLite format 3\x00"

PROGRAM_DIR = None                      # للفحص: مجلد «البرنامج» بدل الـexe
_now = time.time                        # للفحص: ساعةٌ قابلة للتبديل

STATUS = {"state": "off", "drive": "", "last_ok": 0.0, "msg": "",
          "progress": None, "first": False, "files": 0, "dbs": 0}
_PASS = threading.Lock()
_worker = None


class MirrorError(Exception):
    """سببٌ مفهوم للمستخدم بالعربية."""


class Diverged(MirrorError):
    """الفلاشة استُعملت على جهازٍ آخر — لا يُكتب فوقها."""


class NoSpace(MirrorError):
    pass


def _set(**kw):
    STATUS.update(kw)


def status():
    return dict(STATUS)


# ── الإعداد (في مجلد البيانات) ─────────────────────────────────────────

def _base():
    import config
    return Path(str(config.BASE_DIR))


def _cfg_path():
    return _base() / CONFIG


def load_config():
    try:
        return json.loads(_cfg_path().read_text(encoding="utf-8"))
    except Exception:
        return {}


def save_config(cfg):
    p = _cfg_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + ".tmp")
    tmp.write_text(json.dumps(cfg, ensure_ascii=False, indent=1),
                   encoding="utf-8")
    os.replace(tmp, p)


def configured():
    c = load_config()
    return bool(c.get("id")) and c.get("enabled", True)


# ── الأقراص ────────────────────────────────────────────────────────────

@contextmanager
def _quiet_errors():
    """لا نافذة «لا يوجد قرص في المحرك» من ويندوز أثناء البحث."""
    old = None
    if os.name == "nt":
        try:
            import ctypes
            old = ctypes.windll.kernel32.SetErrorMode(0x8001)
        except Exception:
            old = None
    try:
        yield
    finally:
        if old is not None:
            try:
                import ctypes
                ctypes.windll.kernel32.SetErrorMode(old)
            except Exception:
                pass


def _drive_roots():
    """جذور الأقراص: القابلة للإزالة والثابتة (لا أقراص CD ولا الشبكة)."""
    if os.name != "nt":
        return []
    out = []
    try:
        import ctypes
        import string
        k = ctypes.windll.kernel32
        with _quiet_errors():
            mask = k.GetLogicalDrives()
            for i, letter in enumerate(string.ascii_uppercase):
                if not (mask >> i) & 1:
                    continue
                root = f"{letter}:\\"
                if k.GetDriveTypeW(ctypes.c_wchar_p(root)) in (2, 3):
                    out.append(Path(root))
    except Exception:
        pass
    return out


def _drive_kind(root):
    if os.name != "nt":
        return "removable"
    try:
        import ctypes
        t = ctypes.windll.kernel32.GetDriveTypeW(ctypes.c_wchar_p(str(root)))
        return {2: "removable", 3: "fixed"}.get(t, "other")
    except Exception:
        return "other"


def _label(root):
    if os.name != "nt":
        return ""
    try:
        import ctypes
        buf = ctypes.create_unicode_buffer(261)
        ok = ctypes.windll.kernel32.GetVolumeInformationW(
            ctypes.c_wchar_p(str(root)), buf, 261, None, None, None, None, 0)
        return buf.value if ok else ""
    except Exception:
        return ""


def _short(root):
    """«I:» من «I:\\» — أو المسار نفسه خارج ويندوز."""
    s = str(root)
    return s[:2] if len(s) >= 2 and s[1] == ":" else s


def candidate_drives():
    """الأقراص التي يصلح أن تكون فلاشة النسخ — الأنسب أولاً.

    لا قرص النظام ولا قرص البيانات نفسه (حريقٌ يُتلفهما معاً).
    """
    skip = set()
    for p in (os.environ.get("SystemDrive", "C:"), str(_base())):
        skip.add(_short(p).upper())
    out = []
    with _quiet_errors():
        for r in _drive_roots():
            if _short(r).upper() in skip:
                continue
            try:
                total, _used, free = shutil.disk_usage(str(r))
            except Exception:
                continue
            out.append({"root": str(r), "name": _short(r),
                        "label": _label(r), "kind": _drive_kind(r),
                        "free": free, "total": total,
                        "has_mirror": (r / ROOT_NAME / MARKER).exists()})
    out.sort(key=lambda d: (d["kind"] != "removable", -d["free"]))
    return out


def _read_marker(mroot):
    try:
        return json.loads((Path(mroot) / MARKER).read_text(encoding="utf-8"))
    except Exception:
        return {}


def find_target(cfg=None):
    """مجلد TreeSoft_Mirror على الفلاشة المختارة — أينما كان حرفها."""
    cfg = cfg or load_config()
    want = cfg.get("id")
    if not want:
        return None
    roots = []
    hint = cfg.get("root")
    if hint:
        roots.append(Path(hint))
    roots += [r for r in _drive_roots() if str(r) != hint]
    with _quiet_errors():
        for r in roots:
            m = r / ROOT_NAME
            try:
                if (m / MARKER).is_file() and _read_marker(m).get("id") == want:
                    if str(r) != hint:
                        cfg = dict(cfg, root=str(r))
                        try:
                            save_config(cfg)
                        except Exception:
                            pass
                    return m
            except Exception:
                continue
    return None


def running_from_mirror(base=None):
    """البرنامج مفتوحٌ من الفلاشة نفسها (مجلد بياناته داخل TreeSoft_Mirror)."""
    try:
        b = Path(base or _base()).resolve()
    except Exception:
        return False
    p = b.parent
    return b.name == "Data" and p.name == ROOT_NAME and (p / MARKER).exists()


def program_source():
    """(مصدر البرنامج, هل هو مجلد) — None خارج النسخة المبنية."""
    if PROGRAM_DIR:
        return Path(PROGRAM_DIR), True
    if not getattr(sys, "frozen", False):
        return None, False
    exe = Path(sys.executable).resolve()
    if (exe.parent / "_internal").is_dir():
        return exe.parent, True
    return exe, False


def _exe_name():
    if PROGRAM_DIR:
        return "gold_erp.exe"
    try:
        return Path(sys.executable).name if getattr(sys, "frozen", False) \
            else "gold_erp.exe"
    except Exception:
        return "gold_erp.exe"


# ── أدوات الكتابة الآمنة ───────────────────────────────────────────────

def _skip(name):
    return name in SKIP_NAMES or name.endswith(SKIP_SUFFIX)


def _is_db(path):
    if not str(path).lower().endswith(DB_EXT):
        return False
    try:
        with open(path, "rb") as f:
            return f.read(16) == SQLITE_HEAD
    except Exception:
        return False


def _sig(path):
    try:
        st = os.stat(path)
        return [st.st_size, st.st_mtime_ns]
    except FileNotFoundError:
        return None


def _same_written(rec, now_sig):
    """ما على الفلاشة هو ما كتبناه؟ (حجمٌ مطابق، والوقت بتسامح FAT/التوقيت).

    ملفٌّ غير موجود على الفلاشة (حُذف منها) لا شيء فيه يُحمى: يُكتب من جديد.
    """
    if now_sig is None:
        return True
    if not rec:
        return False
    if rec[0] != now_sig[0]:
        return False
    d = abs(rec[1] - now_sig[1]) / 1e9
    if d <= 2.5:
        return True
    return abs(d - round(d / 3600) * 3600) <= 2.5     # فرق توقيتٍ صيفي فقط


def _free_ok(target, need):
    try:
        free = shutil.disk_usage(str(target)).free
    except Exception:
        return True
    if free - need < MIN_FREE:
        raise NoSpace(f"الفلاشة ممتلئة — يلزم {need / 1048576:.0f} م.ب "
                      f"والمتاح {free / 1048576:.0f} م.ب")
    return True


def _put(src, dst, keep_time=True, data=None):
    """يكتب ملفاً على الفلاشة: اسمٌ مؤقت ثم fsync ثم تبديلٌ دفعةً واحدة."""
    dst = Path(dst)
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp = dst.with_name(dst.name + ".mirror-tmp")
    try:
        with open(tmp, "wb") as fo:
            if data is not None:
                fo.write(data)
            else:
                with open(src, "rb") as fi:
                    shutil.copyfileobj(fi, fo, 1 << 20)
            fo.flush()
            os.fsync(fo.fileno())
        if keep_time and src is not None and data is None:
            try:
                shutil.copystat(src, tmp)
            except Exception:
                pass
        os.replace(tmp, dst)
    except BaseException:
        try:
            tmp.unlink()
        except Exception:
            pass
        raise


def snapshot_db(src, dst_local):
    """لقطةٌ متّسقة من قاعدةٍ قيد الاستعمال، مفحوصة — على قرص الجهاز."""
    src = Path(src)
    if not src.exists():
        raise MirrorError(f"القاعدة غير موجودة: {src.name}")
    con = sqlite3.connect(str(src), timeout=15)
    try:
        con.execute("PRAGMA query_only = 1")
        out = sqlite3.connect(str(dst_local))
        try:
            con.backup(out)                  # دفعةٌ واحدة: لقطةٌ واحدة متّسقة
        finally:
            out.close()
    finally:
        con.close()
    chk = sqlite3.connect(str(dst_local))
    try:
        res = chk.execute("PRAGMA quick_check").fetchone()[0]
    finally:
        chk.close()
    if res != "ok":
        raise MirrorError(f"لقطة {src.name} لم تجتز الفحص ({res})")
    return dst_local


@contextmanager
def _usb_lock(target):
    """قفلٌ على الفلاشة: نسختان من البرنامج لا تكتبان معاً."""
    p = Path(target) / LOCK_NAME
    f = open(p, "a+b")
    got = False
    try:
        try:
            if os.name == "nt":
                import msvcrt
                f.seek(0)
                msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            got = True
        except OSError:
            got = False
        yield got
    finally:
        if got:
            try:
                if os.name == "nt":
                    import msvcrt
                    f.seek(0)
                    msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)
                else:
                    import fcntl
                    fcntl.flock(f.fileno(), fcntl.LOCK_UN)
            except Exception:
                pass
        f.close()


def _log(target, msg):
    try:
        p = Path(target) / LOG_NAME
        if p.exists() and p.stat().st_size > 256 * 1024:
            os.replace(p, p.with_name(LOG_NAME + ".1"))
        with open(p, "a", encoding="utf-8") as f:
            f.write(f"{datetime.now():%Y-%m-%d %H:%M:%S}  {msg}\n")
    except Exception:
        pass


FILES_STATE = ".mirror_files.json"     # سجلّ الملفات (كبير) — يُكتب حين يتغيّر


def _load_state(target):
    try:
        st = json.loads((Path(target) / STATE_NAME).read_text(
            encoding="utf-8"))
    except Exception:
        return {}
    try:
        st["files"] = json.loads((Path(target) / FILES_STATE).read_text(
            encoding="utf-8"))
    except Exception:
        st["files"] = {}
    return st


def _save_state(target, state, files=False):
    """الحالة الصغيرة (القواعد) تُكتب دائماً؛ سجلّ الملفات حين يتغيّر فقط —
    فلا يُعاد كتابة سجلٍّ كبير على الفلاشة بعد كل فاتورة."""
    small = {k: v for k, v in state.items() if k != "files"}
    if files:
        _put(None, Path(target) / FILES_STATE, keep_time=False,
             data=json.dumps(state.get("files") or {},
                             ensure_ascii=False).encode("utf-8"))
    _put(None, Path(target) / STATE_NAME, keep_time=False,
         data=json.dumps(small, ensure_ascii=False).encode("utf-8"))


# ── الفحص: هل استُعملت الفلاشة على جهاز آخر؟ ─────────────────────────

def check_diverged(target, state=None):
    """سبب التوقف (نص) إن فُتحت نسخة الفلاشة خارج هذا الجهاز — أو ""."""
    target = Path(target)
    state = _load_state(target) if state is None else state
    op = target / OPENED
    if op.exists():
        try:
            who = op.read_text(encoding="utf-8", errors="replace").strip()
        except Exception:
            who = ""
        return ("فُتح البرنامج من الفلاشة على جهاز آخر"
                + (f" ({who[:80]})" if who else ""))
    data = target / "Data"
    for rel, rec in (state.get("dbs") or {}).items():
        for ext in ("-wal", "-shm", "-journal"):
            if Path(str(data / rel) + ext).exists():
                return ("قاعدة على الفلاشة مفتوحة أو فُتحت خارج هذا الجهاز "
                        f"({Path(rel).name}{ext})")
        if not _same_written(rec[-1], _sig(data / rel)):
            return f"تغيّرت قاعدة على الفلاشة بعد آخر نسخ ({rel})"
    return ""


# ── المرور الواحد ──────────────────────────────────────────────────────

def _walk(base):
    """(المسار النسبي, المسار) لكل ملفٍ يُنسخ من مجلد البيانات."""
    base = Path(base)
    for dirpath, dirnames, filenames in os.walk(base):
        dirnames[:] = sorted(d for d in dirnames if not _skip(d))
        for n in sorted(filenames):
            if _skip(n):
                continue
            p = Path(dirpath) / n
            yield p.relative_to(base).as_posix(), p


def _env_filtered(path):
    """.env بلا مفاتيح الخدمة — لا يُوضع مفتاحٌ سري على فلاشة."""
    lines = Path(path).read_text(encoding="utf-8", errors="replace").splitlines()
    keep = [ln for ln in lines
            if not any(w in ln.split("=", 1)[0].upper()
                       for w in ("SERVICE", "SECRET"))]
    return ("\n".join(keep) + "\n").encode("utf-8")


def launcher_text(exe="gold_erp.exe"):
    """المشغّل على جذر الفلاشة — نصٌّ لاتيني (cmd)، واسمه بالعربية."""
    lines = [
        "@echo off",
        "setlocal",
        "rem Open the Gold ERP copy that lives on this flash drive.",
        "rem Data is read and written HERE, on the flash drive.",
        f'set "ROOT=%~dp0{ROOT_NAME}"',
        f'if not exist "%ROOT%\\Program\\{exe}" (',
        "  echo The program copy was not found on this flash drive.",
        "  pause",
        "  exit /b 1",
        ")",
        f'> "%ROOT%\\{OPENED}" echo %COMPUTERNAME% %DATE% %TIME%',
        'if not exist "%APPDATA%\\JadeiteERP\\cloud_public.env" '
        'if exist "%ROOT%\\Settings\\cloud_public.env" (',
        '  mkdir "%APPDATA%\\JadeiteERP" 2>nul',
        '  copy /y "%ROOT%\\Settings\\cloud_public.env" '
        '"%APPDATA%\\JadeiteERP\\cloud_public.env" >nul',
        ")",
        'set "JADEITE_DATA_DIR=%ROOT%\\Data"',
        f'start "" /d "%ROOT%\\Program" "%ROOT%\\Program\\{exe}" %*',
        "exit /b 0",
    ]
    return ("\r\n".join(lines) + "\r\n").encode("ascii")


README_TEXT = """نسخة الفلاشة — نظام محاسبة الذهب
====================================

هذه الفلاشة تحمل نسخة كاملة من برنامج المصنع وبياناته، يحدّثها البرنامج
تلقائياً كل بضع ثوانٍ ما دامت موصولة بجهاز المصنع.

إذا تعطّل جهاز المصنع (لا قدّر الله):
  1. صِل هذه الفلاشة بأي جهاز ويندوز.
  2. افتح الفلاشة واضغط مرتين على «افتح نظام الذهب من الفلاشة».
  3. سجّل الدخول باسمك وكلمة مرورك كالمعتاد — تظهر بياناتك كلها.
  (إن ظهرت رسالة Windows protected your PC: اضغط More info ثم Run anyway)

مهم:
  • البرنامج المفتوح من الفلاشة يحفظ ما تُدخله على الفلاشة نفسها.
  • بعد فتحها على جهاز آخر يتوقف جهاز المصنع عن الكتابة فوقها (حتى لا
    يضيع ما أدخلته هناك) — ويُعاد تشغيل النسخ من «🛡 الفلاشة» في البرنامج.
  • لا تحذف المجلد TreeSoft_Mirror ولا تعدّل ما فيه.
  • في المجلد History نسخة من كل يوم لآخر 30 يوماً.
  • احفظ الفلاشة في مكانٍ آمن خارج المصنع إن أمكن — عليها كل بياناتك.
"""


def _write_if_changed(path, data):
    path = Path(path)
    try:
        if path.exists() and path.read_bytes() == data:
            return False
    except Exception:
        pass
    _put(None, path, keep_time=False, data=data)
    return True


def _program_manifest(src, is_dir):
    if not is_dir:
        st = os.stat(src)
        return {_exe_name(): [st.st_size, st.st_mtime_ns]}
    out = {}
    for dirpath, dirnames, filenames in os.walk(src):
        dirnames[:] = sorted(d for d in dirnames if d != "__pycache__")
        for n in filenames:
            p = Path(dirpath) / n
            st = os.stat(p)
            out[p.relative_to(src).as_posix()] = [st.st_size, st.st_mtime_ns]
    return out


_PROG_CACHE = {}
PROG_RESCAN = 600.0                     # مجلد البرنامج لا يتغيّر أثناء التشغيل


def _program_now(src, is_dir):
    """(البصمة, القائمة) — تُحسب مرةً كل عشر دقائق لا مع كل حفظ."""
    key = (str(src), is_dir)
    hit = _PROG_CACHE.get(key)
    if hit and time.monotonic() - hit[0] < PROG_RESCAN:
        return hit[1], hit[2]
    man = _program_manifest(src, is_dir)
    sig = hashlib.sha1(json.dumps(sorted(man.items())).encode()).hexdigest()
    _PROG_CACHE.clear()
    _PROG_CACHE[key] = (time.monotonic(), sig, man)
    return sig, man


def _sync_program(target, state, budget):
    """البرنامج نفسه — يُنسخ أول مرة ثم ما تغيّر منه فقط."""
    src, is_dir = program_source()
    if src is None:
        return 0
    sig, man = _program_now(src, is_dir)
    dst = Path(target) / "Program"
    if state.get("program_sig") == sig and (dst / _exe_name()).exists():
        return 0
    mfile = dst / ".manifest.json"
    try:
        old = json.loads(mfile.read_text(encoding="utf-8"))
    except Exception:
        old = {}
    n = 0
    for rel, rec in sorted(man.items()):
        d = dst / rel
        s = (src / rel) if is_dir else src
        ds = _sig(d)
        if old.get(rel) == rec and ds and ds[0] == rec[0]:
            budget["done"] += rec[0]
            continue
        _free_ok(target, rec[0])
        _put(s, d)
        budget["done"] += rec[0]
        n += 1
    want = set(man)
    for dirpath, _dirs, files in os.walk(dst, topdown=False):
        for f in files:
            rel = (Path(dirpath) / f).relative_to(dst).as_posix()
            if rel != ".manifest.json" and rel not in want:
                try:
                    (Path(dirpath) / f).unlink()
                except Exception:
                    pass
    _put(None, mfile, keep_time=False,
         data=json.dumps(man).encode("utf-8"))
    state["program_sig"] = sig
    state["exe"] = _exe_name()
    return n


def _sync_exact(src_dir, dst_dir):
    """يُزيل من الفلاشة ما ليس في المصدر — لمجلدات الكود وحدها."""
    if not Path(dst_dir).exists():
        return
    for dirpath, dirs, files in os.walk(dst_dir, topdown=False):
        rel_dir = Path(dirpath).relative_to(dst_dir)
        for f in files:
            if not (Path(src_dir) / rel_dir / f).exists():
                try:
                    (Path(dirpath) / f).unlink()
                except Exception:
                    pass
        for d in dirs:
            if not (Path(src_dir) / rel_dir / d).exists():
                shutil.rmtree(Path(dirpath) / d, ignore_errors=True)


def _history(target, state, today):
    """نسخة اليوم من القواعد والإعدادات — مرةً في اليوم، آخر 30 يوماً."""
    if state.get("history_day") == today:
        return
    data = Path(target) / "Data"
    hist = Path(target) / "History"
    day = hist / today
    for rel, p in _walk(data):
        if rel.lower().endswith(DB_EXT) or rel.lower().endswith(".json"):
            _free_ok(target, p.stat().st_size)
            _put(p, day / "Data" / rel)
    state["history_day"] = today
    try:
        cut = (date.fromisoformat(today) - timedelta(days=KEEP_DAYS)).isoformat()
        for d in hist.iterdir():
            if d.is_dir() and len(d.name) == 10 and d.name[4] == "-" \
                    and d.name < cut:
                shutil.rmtree(d, ignore_errors=True)
    except Exception:
        pass


def sync_once(target=None, full=True):
    """مرورٌ واحد: البيانات ثم البرنامج ثم الملحقات. يُعيد ملخّصاً."""
    if running_from_mirror():
        _set(state="portable", msg="تعمل الآن من نسخة الفلاشة")
        return {"skipped": "portable"}
    cfg = load_config()
    target = Path(target) if target else find_target(cfg)
    if target is None:
        _set(state="missing", drive=cfg.get("root", ""),
             msg="الفلاشة غير موصولة")
        return {"skipped": "missing"}
    with _usb_lock(target) as got:
        if not got:
            return {"skipped": "locked"}
        return _sync_locked(target, cfg)


def _stopped(target, why):
    _set(state="diverged", drive=_short(Path(target).parent), msg=why,
         progress=None)
    if STATUS.get("_logged") != why:
        _log(target, f"STOPPED: {why}")
        STATUS["_logged"] = why
    raise Diverged(why)


def _sync_locked(target, cfg):
    target = Path(target)
    base = _base()
    state = _load_state(target)
    fresh = not state.get("dbs") and not state.get("files")
    why = check_diverged(target, state)
    if why:
        _stopped(target, why)
    data = target / "Data"
    files = state.setdefault("files", {})
    dbs = state.setdefault("dbs", {})
    todo, total = [], 0
    for rel, p in _walk(base):
        s = _sig(p)
        if s is None:
            continue
        if _is_db(p):
            wal = _sig(str(p) + "-wal")
            key = [s, wal]
            if (dbs.get(rel) or [None])[:2] != key or not (data / rel).exists():
                todo.append(("db", rel, p, key))
                total += s[0]
        else:
            if files.get(rel, [None])[0] != s or not (data / rel).exists():
                todo.append(("file", rel, p, s))
                total += s[0]
    first = fresh or STATUS.get("first")
    _set(drive=_short(target.parent), first=bool(fresh), progress=0.0 if
         (fresh and total) else None)
    if fresh:
        _set(state="syncing", msg="النسخة الأولى على الفلاشة جارية")
    budget = {"done": 0, "total": total}
    n_db = n_file = 0
    saved = [time.monotonic()]
    tmpdir = Path(tempfile.mkdtemp(prefix="gold_mirror_"))
    try:
        for kind, rel, p, key in todo:
            dst = data / rel
            if kind == "db":
                rec = dbs.get(rel)
                if rec and not _same_written(rec[-1], _sig(dst)):
                    _stopped(target, f"تغيّرت قاعدة على الفلاشة بعد آخر نسخ ({rel})")
                local = tmpdir / f"snap_{n_db}.db"
                snapshot_db(p, local)
                _free_ok(target, local.stat().st_size)
                _put(local, dst, keep_time=False)
                local.unlink()
                dbs[rel] = [key[0], key[1], _sig(dst)]
                n_db += 1
                _save_state(target, state)      # كل قاعدة تُسجَّل فور كتابتها
            else:
                rec = files.get(rel)
                if rec and len(rec) > 1 and not _same_written(rec[1], _sig(dst)):
                    _save_state(target, state, files=True)
                    _stopped(target, f"تغيّر ملفٌّ على الفلاشة بعد آخر نسخ ({rel})")
                _free_ok(target, key[0])
                if p.name == ".env":
                    _put(None, dst, keep_time=False, data=_env_filtered(p))
                else:
                    _put(p, dst)
                files[rel] = [key, _sig(dst)]
                n_file += 1
                if time.monotonic() - saved[0] > 5.0:   # لا يضيع سجلّ ما كُتب
                    _save_state(target, state, files=True)
                    saved[0] = time.monotonic()
            budget["done"] += key[0][0] if kind == "db" else key[0]
            if total and fresh:
                _set(progress=min(0.99, budget["done"] / max(1, total)))
        # الكود: مطابقٌ تماماً (لا يبقى على الفلاشة كودٌ حُذف هنا)
        for top in (data.iterdir() if data.exists() else []):
            if top.name.startswith(EXACT_PREFIX):
                src_top = base / top.name
                if not src_top.exists():
                    shutil.rmtree(top, ignore_errors=True) if top.is_dir() \
                        else top.unlink()
                elif top.is_dir():
                    _sync_exact(src_top, top)
        # البرنامج والإعدادات والمشغّل
        n_prog = _sync_program(target, state, {"done": 0})
        settings = target / "Settings"
        try:
            import app_config
            udir = Path(str(app_config.USER_DIR))
        except Exception:
            udir = None
        for name in SETTINGS_FILES:
            if udir and (udir / name).is_file():
                _write_if_changed(settings / name, (udir / name).read_bytes())
        exe = state.get("exe") or _exe_name()
        _write_if_changed(target.parent / LAUNCHER, launcher_text(exe))
        _write_if_changed(target.parent / README,
                          ("\ufeff" + README_TEXT).encode("utf-8"))
        today = datetime.fromtimestamp(_now()).date().isoformat()
        _history(target, state, today)
        state["last_ok"] = _now()
        state["id"] = cfg.get("id")
        n_gone = 0
        for rel in [r for r in files if r.startswith(EXACT_PREFIX)]:
            if not (base / rel).exists():
                files.pop(rel, None)
                n_gone += 1
        _save_state(target, state, files=bool(n_file or n_gone or fresh))
    except NoSpace as e:
        _set(state="error", msg=str(e), progress=None)
        _log(target, f"ERROR: {e}")
        raise
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)
    if n_db or n_file or n_prog or first:
        _log(target, f"ok: {n_db} db, {n_file} files, {n_prog} program files")
    _set(state="ok", msg="", last_ok=_now(), progress=None, first=False,
         files=len(files), dbs=len(dbs))
    STATUS.pop("_logged", None)
    return {"dbs": n_db, "files": n_file, "program": n_prog,
            "target": str(target)}


# ── التحكم ──────────────────────────────────────────────────────────────

def estimate_size():
    """حجم ما سيُنسخ تقريباً (بايت): البيانات + البرنامج."""
    n = 0
    for _rel, p in _walk(_base()):
        try:
            n += p.stat().st_size
        except Exception:
            pass
    src, is_dir = program_source()
    if src is not None:
        try:
            n += sum(v[0] for v in _program_manifest(src, is_dir).values())
        except Exception:
            pass
    return n


def configure(root, factory=""):
    """يختار الفلاشة: يكتب هويتها ويبدأ النسخ.

    مجلد TreeSoft_Mirror قديم بهويةٍ أخرى على القرص نفسه لا يُحذف: يُنقل
    جانباً باسمٍ فيه التاريخ.
    """
    if not _PASS.acquire(timeout=8.0):
        raise MirrorError("النسخ جارٍ الآن — أعد المحاولة بعد لحظات")
    try:
        return _configure(Path(root), factory)
    finally:
        _PASS.release()


def _configure(root, factory):
    mroot = root / ROOT_NAME
    cfg = load_config()
    old = _read_marker(mroot) if mroot.exists() else {}
    moved = ""
    if mroot.exists() and not (old.get("id") and old.get("id") == cfg.get("id")):
        stamp = f"{ROOT_NAME}_old_{datetime.now():%Y%m%d_%H%M%S}"
        aside, n = root / stamp, 1
        while aside.exists():
            n += 1
            aside = root / f"{stamp}_{n}"
        os.replace(mroot, aside)
        moved = str(aside)
    if old.get("id") and old.get("id") == cfg.get("id"):
        mid = old["id"]
    else:
        mid = uuid.uuid4().hex
        mroot.mkdir(parents=True, exist_ok=True)
        _put(None, mroot / MARKER, keep_time=False, data=json.dumps(
            {"id": mid, "created": datetime.now().isoformat(timespec="seconds"),
             "factory": factory}, ensure_ascii=False).encode("utf-8"))
    save_config({"id": mid, "root": str(root), "enabled": True,
                 "since": datetime.now().isoformat(timespec="seconds")})
    _set(state="syncing", drive=_short(root), msg="", first=True)
    kick()
    return {"target": str(mroot), "moved": moved}


def set_enabled(on):
    cfg = load_config()
    if cfg.get("id"):
        cfg["enabled"] = bool(on)
        save_config(cfg)
    _set(state="ok" if on else "off", msg="")
    if on:
        kick()


def resume_after_use_elsewhere():
    """بعد فتح الفلاشة على جهاز آخر: نسختها تُنقل كاملةً إلى History ثم
    يُستأنف النسخ من هذا الجهاز. لا يُحذف شيء."""
    target = find_target()
    if target is None:
        raise MirrorError("الفلاشة غير موصولة")
    if not _PASS.acquire(timeout=8.0):
        raise MirrorError("النسخ جارٍ الآن — أعد المحاولة بعد لحظات")
    try:
        return _resume(target)
    finally:
        _PASS.release()


def _resume(target):
    with _usb_lock(target) as got:
        if not got:
            raise MirrorError("نسخةٌ أخرى من البرنامج تكتب على الفلاشة الآن")
        stamp = f"used_on_another_pc_{datetime.now():%Y%m%d_%H%M%S}"
        aside, n = target / "History" / stamp, 1
        while aside.exists():                 # استئنافان في الثانية نفسها
            n += 1
            aside = target / "History" / f"{stamp}_{n}"
        aside.mkdir(parents=True)
        for name in ("Data", OPENED, STATE_NAME, FILES_STATE):
            p = target / name
            if p.exists():
                try:
                    os.replace(p, aside / name)
                except OSError:
                    raise MirrorError("ملفات الفلاشة مستعملة الآن — أغلق "
                                      "البرنامج المفتوح من الفلاشة ثم أعد "
                                      "المحاولة")
        _log(target, f"resumed: previous flash copy kept in {aside.name}")
    STATUS.pop("_logged", None)
    _set(state="syncing", msg="", first=True)
    kick()
    return str(aside)


def sync_now(timeout=30.0):
    """نسخٌ فوري (عند الإغلاق أو بطلب) — ينتظر مروراً جارياً إن وُجد."""
    if not configured() or running_from_mirror():
        return None
    if not _PASS.acquire(timeout=timeout):
        return None
    try:
        return sync_once()
    except MirrorError as e:
        return {"error": str(e)}
    finally:
        _PASS.release()


def _writes_token():
    try:
        from database.database import _WRITES
        return _WRITES[0]
    except Exception:
        return None


class _Worker(threading.Thread):
    def __init__(self):
        super().__init__(daemon=True, name="usb_mirror")
        self.stop_evt = threading.Event()
        self.force = threading.Event()
        self.last_w = object()
        self.last_full = 0.0
        self.last_missing = 0.0
        self.last_presence = 0.0

    def run(self):
        while not self.stop_evt.is_set():
            try:
                self.tick()
            except Exception:
                pass
            self.forced = self.force.wait(CHECK_EVERY)
            self.force.clear()

    forced = False

    def tick(self):
        cfg = load_config()
        if not cfg.get("id"):
            _set(state="off", msg="")
            return
        if not cfg.get("enabled", True):
            _set(state="off", msg="النسخ موقوف")
            return
        if running_from_mirror():
            _set(state="portable", msg="تعمل الآن من نسخة الفلاشة")
            return
        now = time.monotonic()
        wait = ERROR_EVERY if STATUS.get("state") == "error" else MISSING_EVERY
        if STATUS.get("state") in ("missing", "diverged", "error") \
                and now - self.last_missing < wait and not self.forced:
            return
        w = _writes_token()
        due = (w != self.last_w or now - self.last_full >= FULL_EVERY
               or STATUS.get("state") in ("missing", "syncing", "error",
                                          "diverged", "off"))
        if not due:
            # لا جديد للنسخ — لكن نُزعت الفلاشة؟ تظهر الحالة خلال ثوانٍ لا دقيقة
            if now - self.last_presence >= MISSING_EVERY:
                self.last_presence = now
                if find_target(cfg) is None:
                    _set(state="missing", msg="الفلاشة غير موصولة")
                    self.last_missing = now
            return
        if not _PASS.acquire(blocking=False):
            return
        try:
            self.last_w = w
            sync_once()
            self.last_full = now
        except Diverged:
            self.last_missing = now
        except MirrorError as e:
            self.last_missing = now
            if STATUS.get("state") != "error":
                _set(state="error", msg=str(e))
        except PermissionError:
            # برنامج حماية أو معاينة ويندوز يمسك ملفاً على الفلاشة لحظة
            self.last_missing = now
            _set(state="error", msg="ملفٌّ على الفلاشة مشغول الآن (برنامج "
                                    "حماية؟) — سيُعاد تلقائياً")
        except OSError:
            # نُزعت الفلاشة أثناء الكتابة: النسخة السابقة عليها سليمة
            self.last_missing = now
            _set(state="error", msg="انقطع الاتصال بالفلاشة أثناء النسخ — "
                                    "سيُعاد تلقائياً")
        except Exception as e:                     # noqa: BLE001
            self.last_missing = now
            _set(state="error", msg=f"{type(e).__name__}: {e}"[:200])
        finally:
            _PASS.release()
            if STATUS.get("state") == "missing":
                self.last_missing = now


def start_worker():
    global _worker
    if _worker is None or not _worker.is_alive():
        _worker = _Worker()
        _worker.start()
    return _worker


def kick():
    if _worker is not None:
        _worker.force.set()


def stop_worker():
    if _worker is not None:
        _worker.stop_evt.set()
        _worker.force.set()


def describe(st=None):
    """(النص القصير لشريط الحالة, اللون: ok/warn/bad/info/off)."""
    st = st or status()
    s, drv = st.get("state"), st.get("drive") or ""
    cfg = load_config()
    if cfg.get("id") and not cfg.get("enabled", True) and s != "portable":
        return "🛡 نسخة الفلاشة موقوفة", "warn"
    if s == "ok":
        t = datetime.fromtimestamp(st.get("last_ok") or _now())
        return f"🛡 الفلاشة {drv} ✓ {t:%H:%M:%S}", "ok"
    if s == "syncing":
        pr = st.get("progress")
        pct = f" {int(pr * 100)}%" if isinstance(pr, float) else ""
        return f"🛡 الفلاشة {drv}: جارٍ النسخ{pct}", "info"
    if s == "missing":
        last = st.get("last_ok")
        when = f" — آخر نسخة {datetime.fromtimestamp(last):%H:%M}" \
            if last else ""
        return f"🛡 الفلاشة غير موصولة{when}", "warn"
    if s == "diverged":
        return "🛡 الفلاشة استُعملت على جهاز آخر — النسخ متوقف", "bad"
    if s == "error":
        return f"🛡 الفلاشة: {st.get('msg') or 'خطأ'}"[:70], "bad"
    if s == "portable":
        return "🛡 تعمل من نسخة الفلاشة", "info"
    if cfg.get("id"):
        return "🛡 الفلاشة: …", "info"
    return "🛡 فعّل نسخة الفلاشة", "off"
