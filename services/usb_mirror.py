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

**أكثر من فلاشة (5.12.87)**: قائمةٌ من الأقراص، لكلٍّ هويته وحالته وقفله —
فلاشةٌ غير موصولة أو ممتلئة لا توقف البقية.

**العمل بين جهازين (5.12.87)**: من استعاد من الفلاشة ثم أكمل عليها أخذها
باسمه: هوية الفلاشة تتغيّر، والسابقة تُحفظ في `prev`. فالجهاز الأول يعرف أن
ما عليها صار أحدث منه، ولا يكتب فوقه أبداً (ولا إصدارٌ أقدم من البرنامج: لا
يجد هويته فيراها «غير موصولة»)، ويُعرض عليه استعادته (`services.usb_restore`).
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
from contextlib import contextmanager, nullcontext
from datetime import date, datetime, timedelta
from pathlib import Path
from core import safefile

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
BUSY_TRIES = 6                          # ملفٌّ مشغول لحظة: نحو ثانيتين
ERROR_EVERY = 30.0                      # إعادة المحاولة بعد خطأ (مساحة، قفل…)
KEEP_DAYS = 30
MIN_FREE = 64 * 1024 * 1024             # يبقى على الفلاشة هذا القدر فارغاً
DB_EXT = (".db", ".sqlite", ".sqlite3")
SKIP_SUFFIX = ("-wal", "-shm", "-journal", ".tmp", ".part", ".lock",
               ".mirror-tmp", ".twin", ".check")
# وما يخصّ هذا الجهاز وحده: إعداد الفلاشات · تذكرة الفتح · مجلد الاستعادة
RESTORE_DIR = "_restore"
SKIP_NAMES = {".boot_pending", "__pycache__", "Thumbs.db", "desktop.ini",
              ".DS_Store", "usb_mirror.json", ".resume", ".resume_key",
              RESTORE_DIR, ".restore_plan.json", ".restore_done.json"}
EXACT_PREFIX = "app_code"               # الكود يُطابَق تماماً (لا إضافة فقط)
# إعداداتٌ عامة وحدها: ولا مفتاح النشر أبداً
SETTINGS_FILES = ("cloud_public.env", "update_source.json")
SQLITE_HEAD = b"SQLite format 3\x00"

PROGRAM_DIR = None                      # للفحص: مجلد «البرنامج» بدل الـexe
_now = time.time                        # للفحص: ساعةٌ قابلة للتبديل

_BLANK = {"state": "off", "drive": "", "last_ok": 0.0, "msg": "",
          "progress": None, "first": False, "files": 0, "dbs": 0,
          "taken": False}
STATUS = dict(_BLANK)                   # الحال العام (شريط الحالة)
STATES = {}                             # حال كل فلاشة على حدة {هويتها: حالها}
_LOCKS = {}                             # قفل كل فلاشة داخل البرنامج
_LOCKS_GUARD = threading.Lock()
_CFG_LOCK = threading.RLock()
_CFG_IO = threading.Lock()              # لحظة القراءة أو التبديل نفسها فقط
_TL = threading.local()                 # الفلاشة التي يعمل عليها هذا الخيط
REMEMBER_EVERY = 600.0                  # «آخر نسخة» تُحفظ في الإعداد كل 10 د
PREV_KEEP = 60                          # هويات سابقة تُحفظ على الفلاشة
HANDOVER_KEEP = 10
_worker = None


class MirrorError(Exception):
    """سببٌ مفهوم للمستخدم بالعربية."""


class Diverged(MirrorError):
    """الفلاشة استُعملت على جهازٍ آخر — لا يُكتب فوقها."""


class NoSpace(MirrorError):
    pass


def _lock_for(tid):
    with _LOCKS_GUARD:
        return _LOCKS.setdefault(tid or "", threading.Lock())


@contextmanager
def _as_target(tid):
    """ما يُقال من حالٍ في هذا الخيط يخصّ هذه الفلاشة."""
    old = getattr(_TL, "tid", None)
    _TL.tid = tid
    try:
        yield
    finally:
        _TL.tid = old


def _set(**kw):
    tid = getattr(_TL, "tid", None)
    if tid:
        STATES.setdefault(tid, dict(_BLANK)).update(kw)
    if tid and len(targets()) > 1:
        _total()
    else:
        STATUS.update(kw)


# الأهم أولاً: ما يحتاج يد المستخدم يظهر قبل غيره
_RANK = ("diverged", "error", "syncing", "missing", "ok", "off")


def _total():
    """الحال العام من أحوال الفلاشات كلها."""
    ts = [t for t in targets() if t.get("enabled", True)]
    sts = [STATES.get(t["id"]) or dict(_BLANK, state="syncing")
           for t in ts]
    if not sts:
        return
    good = [s for s in sts if s["state"] == "ok"]
    top = min(sts, key=lambda s: _RANK.index(s["state"])
              if s["state"] in _RANK else 99)
    STATUS.update(state=top["state"], drive=top.get("drive", ""),
                  msg=top.get("msg", ""), taken=top.get("taken", False),
                  progress=top.get("progress"), first=top.get("first", False),
                  files=top.get("files", 0), dbs=top.get("dbs", 0),
                  last_ok=max([s.get("last_ok") or 0.0 for s in sts]),
                  good=len(good), count=len(sts))


def status():
    return dict(STATUS)


def state_of(t):
    """حال فلاشةٍ بعينها (بندٌ من `targets()`)."""
    if len(targets()) <= 1:
        st = dict(STATUS)
    else:
        st = dict(STATES.get(t.get("id")) or _BLANK)
    if not st.get("last_ok") and t.get("last_ok"):
        st["last_ok"] = t["last_ok"]
    if not st.get("drive"):
        st["drive"] = _short(t.get("root") or "")
    return st


# ── الإعداد (في مجلد البيانات) ─────────────────────────────────────────

def _base():
    import config
    return Path(str(config.BASE_DIR))


def _cfg_path():
    return _base() / CONFIG


_TOP = ("id", "root", "enabled", "since")


def _normal(c):
    """الإعداد بقائمة `targets` — ومفاتيح الفلاشة الأولى مكرَّرةٌ في أعلاه
    كما كانت قبل 5.12.87 (فيقرؤه الإصدار الأقدم، ويُقرأ إعداده هو)."""
    if not isinstance(c, dict):
        return {}
    c = dict(c)
    ts = [dict(t) for t in c.get("targets") or []
          if isinstance(t, dict) and t.get("id")]
    if c.get("id"):
        top = {k: c[k] for k in _TOP if k in c}
        if ts and ts[0]["id"] == c["id"]:
            ts[0].update(top)
        elif c["id"] not in [t["id"] for t in ts]:
            ts.insert(0, top)
    if not ts:
        for k in _TOP:
            c.pop(k, None)
        c.pop("targets", None)
        return c
    c["targets"] = ts
    for k in _TOP:
        if k in ts[0]:
            c[k] = ts[0][k]
        else:
            c.pop(k, None)
    return c


BUSY_READS = [0]                        # كم مرةً كان ملفٌّ مشغولاً لحظة قراءته
_CFG_SEEN = {}                          # آخر إعدادٍ قُرئ (المسار: محتواه)


def _read_json(path, sure=False, io=None, keep=False):
    """محتوى ملفّ JSON — أو {} إن لم يوجد أو تلف.

    5.12.87: ملفٌّ يُبدَّل أو يفحصه برنامج الحماية لحظةَ قراءته يرفضه ويندوز؛
    كان ذلك يُقرأ «لا إعداد» فيُتخطّى النسخ بلا كلمة. الآن يُعاد، وإن طال
    رُفع الخطأ. `sure`: الملف موجودٌ يقيناً — فغيابه لحظةً يُعاد أيضاً."""
    for i in range(9):
        try:
            with io or nullcontext():
                txt = safefile.read_text(path) if keep else \
                    Path(path).read_text(encoding="utf-8")
            d = json.loads(txt)
            return d if isinstance(d, dict) else {}
        except FileNotFoundError:
            if not sure or i >= 3:
                return {}
        except PermissionError:
            if i == 8:
                raise
        except (OSError, ValueError):
            return {}
        BUSY_READS[0] += 1
        time.sleep(0.03 * (i + 1))
    return {}


def load_config():
    p = _cfg_path()
    seen = _CFG_SEEN.get(str(p))
    try:
        c = _normal(_read_json(p, sure=bool(seen), io=_CFG_IO, keep=True))
    except Exception:
        return json.loads(seen) if seen else {}
    if c:
        _CFG_SEEN[str(p)] = json.dumps(c, ensure_ascii=False)
    else:
        _CFG_SEEN.pop(str(p), None)
    return c


def save_config(cfg):
    p = _cfg_path()
    with _CFG_LOCK:
        p.parent.mkdir(parents=True, exist_ok=True)
        # 5.12.116: الواجهة تقرأ هذا الملف والخيط يكتبه — وويندوز يرفض تبديل
        # ملفٍّ مفتوحٍ للقراءة ولو منّا. فلا يلتقيان في اللحظة نفسها
        safefile.write_json(p, _normal(cfg), indent=1, keep=True, io=_CFG_IO)


def targets():
    """كل الفلاشات والأقراص المختارة: [{id, root, enabled, since, …}]."""
    return load_config().get("targets") or []


def _save_targets(ts, **extra):
    with _CFG_LOCK:
        c = load_config()
        for k in _TOP:
            c.pop(k, None)
        c["targets"] = list(ts)
        if ts:
            c["id"] = ts[0]["id"]
            for k in _TOP[1:]:
                if k in ts[0]:
                    c[k] = ts[0][k]
        c.update(extra)
        save_config(c)


def update_target(tid, **kw):
    """يعدّل بنداً واحداً من القائمة — والقيمة None تحذف مفتاحها."""
    with _CFG_LOCK:
        ts = targets()
        for t in ts:
            if t["id"] == tid:
                t.update(kw)
                for k in [k for k, v in kw.items() if v is None]:
                    t.pop(k, None)
        _save_targets(ts)


def configured():
    return any(t.get("enabled", True) for t in targets())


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
        return _read_json(Path(mroot) / MARKER)
    except Exception:
        return {}


def locate(t):
    """(مجلد TreeSoft_Mirror, الحال) للفلاشة `t` أينما كان حرفها.

    الحال: "ok" · "taken" (أكمل عليها جهازٌ آخر بعد هذا الجهاز) · "missing".
    """
    want = (t or {}).get("id")
    if not want:
        return None, "missing"
    roots = []
    hint = t.get("root")
    if hint:
        roots.append(Path(hint))
    roots += [r for r in _drive_roots() if str(r) != hint]
    taken, _TL.held = None, False
    with _quiet_errors():
        for r in roots:
            m = r / ROOT_NAME
            try:
                if not (m / MARKER).is_file():
                    continue
                mk = _read_json(m / MARKER)
            except PermissionError:
                _TL.held = True          # موصولةٌ وملفّها مشغول لحظة
                continue
            except Exception:
                continue
            if mk.get("id") == want:
                if str(r) != hint:
                    try:
                        update_target(want, root=str(r))
                    except Exception:
                        pass
                return m, "ok"
            if taken is None and want in (mk.get("prev") or []):
                taken = m
    return (taken, "taken") if taken is not None else (None, "missing")


def find_target(t=None):
    """مجلد TreeSoft_Mirror على الفلاشة المختارة — أينما كان حرفها.

    بلا بندٍ: الفلاشة الأولى في القائمة."""
    m, how = locate(t or load_config())
    return m if how == "ok" else None


def device_name():
    try:
        import platform
        return (platform.node() or "").strip()[:40]
    except Exception:
        return ""


def _when(ts):
    return datetime.fromtimestamp(ts).strftime("%Y-%m-%d %H:%M") if ts else ""


def _taken_text(mroot):
    """من أكمل على هذه الفلاشة ومتى."""
    mk, st = _read_marker(mroot), _load_state(mroot, files=False)
    who = " · ".join(x for x in (mk.get("pc") or "",
                                 _when(st.get("last_ok"))) if x)
    return "على الفلاشة عملٌ أحدث من جهاز آخر" + (f" ({who})" if who else "")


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


def _head(path, at, n):
    try:
        with open(path, "rb") as f:
            f.seek(at)
            return f.read(n).hex()
    except OSError:
        return ""


def _db_sig(p):
    """حال قاعدةٍ على هذا الجهاز: [ملفها, ملف -wal] بعدّاد تغييرها هي.

    5.12.87: ويندوز يؤخّر وقت تعديل الملف وحجمُه ثابتٌ وهو مفتوح، فكان آخر
    ما حُفظ قد يُظنّ «لا جديد» ويبقى حتى الحفظ التالي. SQLite تغيّر رأس
    الفهرس (-shm) مع كل حفظ، وعدّاد رأس القاعدة نفسها بلا WAL."""
    s = _sig(p)
    if s is None:
        return None
    wal = _sig(str(p) + "-wal")
    return [s + [_head(p, 24, 4)],
            None if wal is None else wal + [_head(str(p) + "-shm", 0, 48)]]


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


def _ours(state, rel, rec_sig, dst):
    """ما على الفلاشة في `rel` نحن كتبناه: بصمته المسجّلة، أو ما أُعلن قبل
    كتابته ثم انقطع المرور قبل تسجيله (`next`).

    5.12.91: كُتبت القاعدة ثم انشغل سجلّ الفلاشة (برنامج حماية) أو نُزعت،
    فبقيت البصمة القديمة وتوقف النسخ: «تغيّرت قاعدة على الفلاشة» — ونحن
    الذين غيّرناها."""
    now_sig = _sig(dst)
    return _same_written(rec_sig, now_sig) or any(
        _same_written(x, now_sig) for x in (state.get("next") or {}).get(rel)
        or [])


def _announce(state, rel, dst, new_sig):
    """يُعلن في السجلّ ما سيُكتب في `rel` — قبل كتابته. يُعيد True إن تغيّر
    الإعلان (فيُحفظ السجلّ). والحاليّ على الفلاشة مذكورٌ معه: إن انقطع قبل
    التبديل بقي هو، وبعده صار الجديد — وكلاهما لنا."""
    nxt = state.setdefault("next", {})
    if any(_same_written(x, new_sig) for x in nxt.get(rel) or []):
        return False
    nxt[rel] = [x for x in (_sig(dst), list(new_sig)) if x]
    return True


def _free_ok(target, need):
    try:
        free = shutil.disk_usage(str(target)).free
    except Exception:
        return True
    if free - need < MIN_FREE:
        raise NoSpace(f"الفلاشة ممتلئة — يلزم {need / 1048576:.0f} م.ب "
                      f"والمتاح {free / 1048576:.0f} م.ب")
    return True


def _replace(tmp, dst, io=None):
    """تبديلٌ يصبر على برنامج حمايةٍ أو معاينةٍ يمسك الملف لحظة.

    `io`: قفلٌ يُمسك لحظة التبديل وحدها (لا أثناء الانتظار)."""
    for i in range(BUSY_TRIES):
        try:
            with io or nullcontext():
                os.replace(tmp, dst)
            return
        except PermissionError:
            if i == BUSY_TRIES - 1:
                raise
            time.sleep(0.15 * (i + 1))


def _put(src, dst, keep_time=True, data=None, before=None):
    """يكتب ملفاً على الفلاشة: اسمٌ مؤقت ثم fsync ثم تبديلٌ دفعةً واحدة.

    `before(بصمة المكتوب)`: يُنادى قبل التبديل (`_announce`)."""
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
        if before is not None:
            before(_sig(tmp))
        _replace(tmp, dst)
    except BaseException:
        try:
            tmp.unlink()
        except Exception:
            pass
        raise


def _app_version():
    try:
        import config
        return str(config.APP_VERSION)
    except Exception:
        return ""


def read_db(src, dst_local):
    """نسخةٌ محلية مفحوصة من قاعدةٍ على الفلاشة — **بلا أي كتابةٍ عليها**.

    تُنسخ مع ملفّها المفتوح (-wal أو -journal) إن وُجد فلا يضيع آخر ما أُدخل
    عليها، ثم تُفتح على هذا الجهاز وتُفحص."""
    src, dst = Path(src), Path(dst_local)
    raw = dst.with_name(dst.name + ".raw")
    parts = [(src, raw)] + [
        (Path(str(src) + e), Path(str(raw) + e)) for e in ("-wal", "-journal")
        if Path(str(src) + e).exists()]
    try:
        for a, b in parts:
            with open(a, "rb") as fi, open(b, "wb") as fo:
                shutil.copyfileobj(fi, fo, 1 << 20)
        try:
            snapshot_db(raw, dst)
        except sqlite3.DatabaseError as e:
            raise MirrorError(f"القاعدة {src.name} تالفة على الفلاشة ({e})")
    finally:
        for e in ("", "-wal", "-shm", "-journal"):
            try:
                Path(str(raw) + e).unlink()
            except FileNotFoundError:
                pass
            except Exception:
                pass
    return dst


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


def _load_state(target, files=True):
    """سجلّ ما كُتب على الفلاشة. مشغولٌ فوق ثانية: خطأٌ يُعاد بعده، لا «فارغ»
    (فيُنسخ كل شيء من جديد)."""
    st = _read_json(Path(target) / STATE_NAME)
    if st and files:
        st["files"] = _read_json(Path(target) / FILES_STATE)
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
        if not _ours(state, rel, rec[-1], data / rel):
            return f"تغيّرت قاعدة على الفلاشة بعد آخر نسخ ({rel})"
    return ""


# ── المرور الواحد ──────────────────────────────────────────────────────

def _walk(base, bad=None):
    """(المسار النسبي, المسار) لكل ملفٍ يُنسخ من مجلد البيانات.

    `bad`: قائمةٌ تُضاف إليها المجلدات التي تعذّرت قراءتها."""
    base = Path(base)
    for dirpath, dirnames, filenames in os.walk(
            base, onerror=None if bad is None else
            lambda e: bad.append(str(e.filename or ""))):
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


def public_settings():
    """`cloud_public.env` كما يعرفه هذا الجهاز ولو لم يكن الملف في مجلد
    المستخدم (5.12.126) — بايتات، أو b"". فلا تخرج نسخةٌ لا تعرف السحابة."""
    try:
        import app_config
        url, key = app_config.known_public_cloud()
        return app_config.public_text(url, key).encode("utf-8") \
            if url and key else b""
    except Exception:
        return b""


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

هذه الفلاشة تحمل نسخة كاملة من برنامجك وبياناته، يحدّثها البرنامج
تلقائياً كل بضع ثوانٍ ما دامت موصولة بالجهاز الرئيسي.

لتعمل على جهازٍ آخر (أو جديد) بكل بياناتك:
  1. ثبّت البرنامج عليه وافتحه، وصِل هذه الفلاشة.
  2. في شاشة الدخول اضغط «♻ استعادة من فلاشة» ثم «استعد الآن».
  3. يُعاد فتح البرنامج وحده وعليه كل بياناتك — سجّل الدخول واعمل.
  4. وعند رجوعك إلى الجهاز الأول: صِل الفلاشة به وافعل الشيء نفسه، فيظهر
     عليه كل ما عملته هناك.
  (اعمل على جهازٍ واحد في الوقت نفسه: عمل الجهازين معاً لا يُدمج)

إذا تعطّل الجهاز الرئيسي (لا قدّر الله) — بلا تثبيت:
  1. صِل هذه الفلاشة بأي جهاز ويندوز.
  2. افتح الفلاشة واضغط مرتين على «افتح نظام الذهب من الفلاشة».
  3. سجّل الدخول باسمك وكلمة مرورك كالمعتاد — تظهر بياناتك كلها.
  (إن ظهرت رسالة Windows protected your PC: اضغط More info ثم Run anyway)

مهم:
  • البرنامج المفتوح من الفلاشة يحفظ ما تُدخله على الفلاشة نفسها.
  • بعد فتحها على جهاز آخر يتوقف الجهاز الرئيسي عن الكتابة فوقها (حتى لا
    يضيع ما أدخلته هناك) — ويُعاد تشغيل النسخ من «🛡 الفلاشة» في البرنامج.
  • لا تحذف المجلد TreeSoft_Mirror ولا تعدّل ما فيه.
  • في المجلد History نسخة من كل يوم لآخر 30 يوماً.
  • احفظ الفلاشة في مكانٍ آمن بعيداً عن الجهاز إن أمكن — عليها كل بياناتك.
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
            if n.lower().endswith((".env", "publish.key")):
                continue                 # قد يحمل مفتاح خدمة — لا يُنسخ أبداً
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


def sync_once():
    """مرورٌ واحد على كل الفلاشات: البيانات ثم البرنامج ثم الملحقات.

    فلاشةٌ واحدة: يُعيد ملخّصها ويرفع خطأها. وأكثر: ملخّصٌ جامع، وخطأ
    إحداها لا يوقف غيرها."""
    if running_from_mirror():
        STATUS.update(state="portable", msg="تعمل الآن من نسخة الفلاشة")
        return {"skipped": "portable"}
    ts = targets()
    ts = [t for t in ts if t.get("enabled", True)] or ts[:1]
    if not ts:
        STATUS.update(state="missing", drive="", msg="الفلاشة غير موصولة")
        return {"skipped": "missing"}
    if len(ts) == 1:
        return sync_target(ts[0])
    out = {}
    for t in ts:
        out[t["id"]] = _guarded(t)
    return _summary(ts, out)


def sync_target(t):
    """مرورٌ واحد على فلاشةٍ بعينها."""
    with _as_target(t["id"]):
        target, how = locate(t)
        if target is None:
            if _TL.held:                 # 5.12.134: مشغولةٌ لا غائبة — يُعاد
                raise PermissionError(13, "marker in use")
            _set(state="missing", drive=_short(t.get("root") or ""),
                 msg="الفلاشة غير موصولة", taken=False)
            return {"skipped": "missing"}
        with _usb_lock(target) as got:
            if not got:
                return {"skipped": "locked"}
            if t.get("adopt"):
                t = _adopt(target, t)
                _TL.tid = t["id"]
            elif how == "taken":
                _stopped(target, _taken_text(target), taken=True)
            return _sync_locked(target, t)


def _guarded(t):
    """مرورٌ لا يرفع خطأً: السبب في النتيجة وفي حال الفلاشة."""
    with _as_target(t["id"]):
        try:
            return sync_target(t)
        except MirrorError as e:
            if (STATES.get(t["id"]) or {}).get("state") not in ("error",
                                                                "diverged"):
                _set(state="error", msg=str(e))
            return {"error": str(e)}
        except PermissionError:
            # برنامج حماية أو معاينة ويندوز يمسك ملفاً على الفلاشة لحظة
            msg = ("ملفٌّ على الفلاشة مشغول الآن (برنامج حماية؟) — سيُعاد "
                   "تلقائياً")
            _set(state="error", msg=msg, progress=None)
            return {"error": msg, "busy": True}
        except OSError:
            # نُزعت الفلاشة أثناء الكتابة: النسخة السابقة عليها سليمة
            msg = "انقطع الاتصال بالفلاشة أثناء النسخ — سيُعاد تلقائياً"
        except Exception as e:                     # noqa: BLE001
            msg = f"{type(e).__name__}: {e}"[:200]
        _set(state="error", msg=msg, progress=None)
        return {"error": msg}


def _summary(ts, res):
    """ملخّصٌ لأكثر من فلاشة: ما نُسخ، وما لم يُنسخ ولماذا."""
    bad, missing, done = [], [], 0
    for t in ts:
        r = res.get(t["id"]) or {}
        drv = _short(t.get("root") or "")
        if r.get("error"):
            bad.append(f"{drv}: {r['error']}")
        elif r.get("skipped") == "missing":
            missing.append(drv)
        elif not r.get("skipped"):
            done += 1
    out = {"targets": res, "done": done, "count": len(ts), "missing": missing}
    for k in ("dbs", "files", "program"):
        out[k] = sum((r or {}).get(k) or 0 for r in res.values())
    if any(r.get("busy") or r.get("skipped") in ("locked", "busy")
           for r in res.values() if r):
        out["busy"] = True
    if bad:
        out["error"] = "\n".join(bad)
    elif missing and not done:
        out["skipped"] = "missing"
    return out


def _stopped(target, why, taken=False):
    _set(state="diverged", drive=_short(Path(target).parent), msg=why,
         progress=None, taken=taken)
    st = STATES.setdefault(getattr(_TL, "tid", None) or "", dict(_BLANK))
    if st.get("_logged") != why:
        _log(target, f"STOPPED: {why}")
        st["_logged"] = why
    raise Diverged(why)


def _keep_dbs(target, aside):
    """نسخةٌ من قواعد الفلاشة وإعداداتها كما هي الآن في `aside` — وما فيها من
    ملفات قاعدةٍ مفتوحة (-wal) يُدمج في قاعدته أولاً."""
    data = Path(target) / "Data"
    tmpdir = Path(tempfile.mkdtemp(prefix="gold_keep_"))
    try:
        for rel, p in list(_walk(data)):
            low = rel.lower()
            if low.endswith(DB_EXT) and _is_db(p):
                local = tmpdir / "one.db"
                read_db(p, local)
                _free_ok(target, 2 * local.stat().st_size)
                _put(local, aside / "Data" / rel, keep_time=False)
                side = [Path(str(p) + e) for e in ("-wal", "-shm", "-journal")]
                if any(s.exists() for s in side):
                    _put(local, p, keep_time=False)
                    for s in side:
                        if s.exists():
                            s.unlink()
                local.unlink()
            elif low.endswith(".json"):
                _free_ok(target, p.stat().st_size)
                _put(p, aside / "Data" / rel)
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)


def _new_name(folder, name):
    p, n = Path(folder) / name, 1
    while p.exists():
        n += 1
        p = Path(folder) / f"{name}_{n}"
    return p


def _rename_mirror(target, extra=None):
    """هويةٌ جديدة للفلاشة، والسابقة في `prev` — فيعرف الجهاز الذي كان يكتب
    عليها أن غيره أكمل بعده."""
    mk = _read_marker(target)
    old = mk.get("id")
    prev = [i for i in mk.get("prev") or [] if i != old]
    if old:
        prev.append(old)
    mk.update(id=uuid.uuid4().hex, prev=prev[-PREV_KEEP:], pc=device_name(),
              taken_at=datetime.now().isoformat(timespec="seconds"))
    seen = dict(mk.get("last") or {})
    st = _load_state(target, files=False)
    last = st.get("upto") or st.get("last_ok")
    if old and last:
        seen[old] = last                 # آخر ما كتبه صاحبها السابق
    mk["last"] = {k: v for k, v in seen.items() if k in mk["prev"]}
    mk.update(extra or {})
    _put(None, Path(target) / MARKER, keep_time=False,
         data=json.dumps(mk, ensure_ascii=False).encode("utf-8"))
    return mk["id"]


def _forget_last(target):
    """ما على الفلاشة لم يعد امتداداً لما كتبته الأجهزة قبلنا (استُعيدت على
    هذا الجهاز نسخةٌ أقدم أو غيرها) — فلا يُقال لها «عملكم وصل»."""
    mk = _read_marker(target)
    if mk.get("last"):
        mk["last"] = {}
        _put(None, Path(target) / MARKER, keep_time=False,
             data=json.dumps(mk, ensure_ascii=False).encode("utf-8"))


def _adopt(target, t):
    """هذا الجهاز استعاد من الفلاشة ويُكمل عليها: ما عليها الآن يُحفظ في
    History، ثم تصير باسمه — ويُنسخ إليها ما تغيّر وحده."""
    target = Path(target)
    state = _load_state(target)
    was = t.get("adopt_ok")
    if was is not None and abs((state.get("last_ok") or 0) - was) > 1.0:
        # كُتب عليها من جهازٍ آخر بعد استعادتنا: ليست النسخة التي استعدناها
        update_target(t["id"], adopt=None, adopt_ok=None)
        why = _taken_text(target)
        mk = _read_marker(target)
        if mk.get("id") == t["id"]:      # صاحبها كتب بهويته: لا نكتب بها
            tid = uuid.uuid4().hex
            _put(None, target / MARKER, keep_time=False, data=json.dumps(
                dict(mk, prev=(mk.get("prev") or []) + [tid]),
                ensure_ascii=False).encode("utf-8"))
            _rekey(t["id"], tid)
            _TL.tid = tid
        _stopped(target, why, taken=True)
    aside = _new_name(target / "History",
                      f"handover_{datetime.now():%Y%m%d_%H%M%S}")
    _keep_dbs(target, aside)
    data = target / "Data"
    if (target / OPENED).exists():
        aside.mkdir(parents=True, exist_ok=True)
        os.replace(target / OPENED, aside / OPENED)
    # ما على الفلاشة الآن هو المعتمد: بصماته من واقعها، والقواعد تُنسخ كلها
    state["dbs"] = {rel: [None, None, _sig(data / rel)]
                    for rel in state.get("dbs") or {} if (data / rel).exists()}
    files = state.get("files") or {}
    for rel, rec in list(files.items()):
        s = _sig(data / rel)
        if s is None:
            files.pop(rel)
        elif not _same_written(rec[1] if len(rec) > 1 else None, s):
            files[rel] = [None, s]
    state["files"] = files
    state.pop("next", None)
    _save_state(target, state, files=True)
    tid = _rename_mirror(target, {"last": {}} if t.get("cut") else None)
    with _CFG_LOCK:
        known = list(dict.fromkeys(
            (load_config().get("known") or []) + [t["id"], tid]))[-PREV_KEEP:]
        _rekey(t["id"], tid, adopt=None, adopt_ok=None, cut=None)
        c = load_config()
        c["known"] = known
        save_config(c)
    _log(target, f"taken over by this PC ({device_name()}); previous copy "
                 f"kept in {aside.name}")
    try:
        old = sorted(d for d in (target / "History").iterdir()
                     if d.is_dir() and d.name.startswith("handover_"))
        for d in old[:-HANDOVER_KEEP]:
            shutil.rmtree(d, ignore_errors=True)
    except Exception:
        pass
    return next((x for x in targets() if x["id"] == tid),
                {"id": tid, "root": str(target.parent)})


def _rekey(old, new, **kw):
    """هوية بندٍ في القائمة تتغيّر، وحاله معه."""
    with _CFG_LOCK:
        ts = targets()
        for x in ts:
            if x["id"] == old:
                x["id"] = new
                x.update(kw)
                for k in [k for k, v in kw.items() if v is None]:
                    x.pop(k, None)
        _save_targets(ts)
    if old in STATES:
        STATES[new] = STATES.pop(old)


def _sync_locked(target, cfg):
    target = Path(target)
    base = _base()
    state = _load_state(target)
    fresh = not state.get("dbs") and not state.get("files")
    why = check_diverged(target, state)
    if why:
        _stopped(target, why)
    if cfg.get("cut"):
        _forget_last(target)
        update_target(cfg.get("id"), cut=None)
    began = _now()               # ما يُدخل بعد هذه اللحظة قد لا يشمله المرور
    data = target / "Data"
    files = state.setdefault("files", {})
    dbs = state.setdefault("dbs", {})
    todo, total = [], 0
    for rel, p in _walk(base):
        s = _sig(p)
        if s is None:
            continue
        if _is_db(p):
            key = _db_sig(p)
            if key is None:
                continue
            if (dbs.get(rel) or [None])[:2] != key or not (data / rel).exists():
                todo.append(("db", rel, p, key))
                total += s[0]
        else:
            if files.get(rel, [None])[0] != s or not (data / rel).exists():
                todo.append(("file", rel, p, s))
                total += s[0]
    first = fresh or (STATES.get(cfg.get("id")) or STATUS).get("first")
    _set(drive=_short(target.parent), first=bool(fresh), progress=0.0 if
         (fresh and total) else None)
    if fresh:
        _set(state="syncing", msg="النسخة الأولى على الفلاشة جارية")
    budget = {"done": 0, "total": total}

    def announced(rel, dst):
        """قبل تبديل ما كتبناه من قبل: يُعلن الجديد في السجلّ أولاً."""
        def go(sig):
            if _announce(state, rel, dst, sig):
                _save_state(target, state)
        return go

    # الملفات المستبدَلة تُعلن دفعةً واحدة (تحديث البرنامج يبدّل مئات)
    fix = False
    for kind, rel, _p, key in todo:
        rec = files.get(rel) if kind == "file" else None
        if not rec:
            continue
        if len(rec) > 1 and not _ours(state, rel, rec[1], data / rel):
            _stopped(target, f"تغيّر ملفٌّ على الفلاشة بعد آخر نسخ ({rel})")
        fix = _announce(state, rel, data / rel, key) or fix
    if fix:
        _save_state(target, state)
    n_db = n_file = 0
    saved = [time.monotonic()]
    tmpdir = Path(tempfile.mkdtemp(prefix="gold_mirror_"))
    try:
        for kind, rel, p, key in todo:
            dst = data / rel
            if kind == "db":
                rec = dbs.get(rel)
                if rec and not _ours(state, rel, rec[-1], dst):
                    _stopped(target, f"تغيّرت قاعدة على الفلاشة بعد آخر نسخ ({rel})")
                local = tmpdir / f"snap_{n_db}.db"
                snapshot_db(p, local)
                _free_ok(target, local.stat().st_size)
                _put(local, dst, keep_time=False,
                     before=announced(rel, dst) if rec else None)
                local.unlink()
                dbs[rel] = [key[0], key[1], _sig(dst)]
                n_db += 1
                if not rec:                     # وما قبلها أُعلن قبل كتابته
                    _save_state(target, state)
            else:
                rec = files.get(rel)
                if rec and len(rec) > 1 and not _ours(state, rel, rec[1], dst):
                    _save_state(target, state, files=True)
                    _stopped(target, f"تغيّر ملفٌّ على الفلاشة بعد آخر نسخ ({rel})")
                _free_ok(target, key[0])
                if p.name == ".env":
                    _put(None, dst, keep_time=False, data=_env_filtered(p),
                         before=announced(rel, dst) if rec else None)
                else:
                    _put(p, dst, before=announced(rel, dst) if rec else None)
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
            elif name == SETTINGS_FILES[0]:
                data_ = public_settings()
                if data_:
                    _write_if_changed(settings / name, data_)
        exe = state.get("exe") or _exe_name()
        _write_if_changed(target.parent / LAUNCHER, launcher_text(exe))
        _write_if_changed(target.parent / README,
                          ("\ufeff" + README_TEXT).encode("utf-8"))
        today = datetime.fromtimestamp(_now()).date().isoformat()
        _history(target, state, today)
        state["last_ok"] = _now()
        state["upto"] = began
        state["id"] = cfg.get("id")
        state["pc"] = device_name()
        state["version"] = _app_version()
        n_gone = 0
        for rel in [r for r in files if r.startswith(EXACT_PREFIX)]:
            if not (base / rel).exists():
                files.pop(rel, None)
                n_gone += 1
        state.pop("next", None)          # سُجّل كل شيءٍ ببصمته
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
         files=len(files), dbs=len(dbs), taken=False)
    (STATES.get(cfg.get("id")) or {}).pop("_logged", None)
    if abs(_now() - (cfg.get("last_ok") or 0)) >= REMEMBER_EVERY:
        try:
            update_target(cfg.get("id"), last_ok=_now())
        except Exception:
            pass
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
    """فلاشةٌ واحدة بدل كل ما في القائمة (وما على الأقراص الأخرى يبقى)."""
    return _choose(Path(root), factory, only=True)


def add_target(root, factory=""):
    """يضيف فلاشةً أو قرصاً إلى القائمة ويبدأ النسخ عليه مع البقية."""
    return _choose(Path(root), factory, only=False)


def remove_target(tid):
    """يُخرج قرصاً من القائمة: يتوقف النسخ إليه، وما عليه يبقى كما هو."""
    lock = _lock_for(tid)
    if not lock.acquire(timeout=8.0):
        raise MirrorError("النسخ جارٍ الآن — أعد المحاولة بعد لحظات")
    try:
        with _CFG_LOCK:
            _save_targets([t for t in targets() if t["id"] != tid])
        STATES.pop(tid, None)
        left = targets()
        if len(left) == 1:
            STATUS.update(dict(_BLANK, state="syncing"))
            STATUS.update(STATES.get(left[0]["id"]) or {})
        elif left:
            _total()
        else:
            STATUS.update(_BLANK)
    finally:
        lock.release()


def _choose(root, factory, only):
    """يجهّز القرص: يكتب هويته ويُدخله القائمة.

    نسخةٌ سابقة على القرص: نسختنا نحن (أُخرجت ثم أُعيدت) تُكمَّل؛ ونسخةٌ
    استعدنا منها ولم تتغيّر بعدها نأخذها باسمنا؛ ونسخةٌ أكمل عليها جهازٌ
    آخر بعدنا تبقى كما هي حتى يختار المستخدم (استعادتها أو الاستئناف)؛
    وغير ذلك يُنقل جانباً باسمٍ فيه التاريخ — لا يُحذف.
    """
    cur = targets()
    locks = [_lock_for(t["id"]) for t in cur]
    got = []
    try:
        for k in locks:
            if not k.acquire(timeout=8.0):
                raise MirrorError("النسخ جارٍ الآن — أعد المحاولة بعد لحظات")
            got.append(k)
        return _configure(root, factory, only)
    finally:
        for k in got:
            k.release()


def _configure(root, factory, only=True):
    mroot = root / ROOT_NAME
    cfg = load_config()
    ts = cfg.get("targets") or []
    old = _read_marker(mroot) if mroot.exists() else {}
    oid = old.get("id")
    mine = set(cfg.get("known") or []) | {t["id"] for t in ts}
    ours = [i for i in old.get("prev") or [] if i in mine]
    seen = (cfg.get("lineage") or {}).get(oid) if oid else None
    if seen is not None:
        last = _load_state(mroot, files=False).get("last_ok") or 0
        if abs(last - seen) > 1.0:
            seen = None                  # تغيّرت بعد استعادتنا منها
    moved, extra = "", {}
    if oid and oid in mine:
        mid = oid
        keep = next((t for t in ts if t["id"] == oid), {})
        extra = {k: v for k, v in keep.items() if k not in _TOP}
    elif oid and seen is not None:
        mid = oid
        extra = {"adopt": True, "adopt_ok": seen}
    elif ours:
        mid = ours[-1]                   # locate() يراها «taken» فلا يُكتب
    else:
        if mroot.exists():
            aside = _new_name(
                root, f"{ROOT_NAME}_old_{datetime.now():%Y%m%d_%H%M%S}")
            os.replace(mroot, aside)
            moved = str(aside)
        mid = uuid.uuid4().hex
        mroot.mkdir(parents=True, exist_ok=True)
        _put(None, mroot / MARKER, keep_time=False, data=json.dumps(
            {"id": mid, "created": datetime.now().isoformat(timespec="seconds"),
             "factory": factory, "pc": device_name()},
            ensure_ascii=False).encode("utf-8"))
    t = dict(extra, id=mid, root=str(root), enabled=True,
             since=datetime.now().isoformat(timespec="seconds"))
    if only:
        new = [t]
    else:
        new = [t if x["id"] == mid else x for x in ts]
        if t not in new:
            new.append(t)
    known = list(dict.fromkeys((cfg.get("known") or [])
                               + [x["id"] for x in ts] + [mid]))[-PREV_KEEP:]
    _save_targets(new, known=known)
    if only:
        for k in list(STATES):
            STATES.pop(k, None)
        STATUS.pop("good", None)
        STATUS.pop("count", None)
    with _as_target(mid):
        _set(state="syncing", drive=_short(root), msg="", first=True,
             taken=False)
    kick()
    return {"target": str(mroot), "moved": moved, "id": mid}


def set_enabled(on, tid=None):
    """تشغيل النسخ أو إيقافه — لفلاشةٍ واحدة، أو لها كلها بلا `tid`."""
    with _CFG_LOCK:
        ts = targets()
        for t in ts:
            if tid is None or t["id"] == tid:
                t["enabled"] = bool(on)
        _save_targets(ts)
    for t in ts:
        if tid is None or t["id"] == tid:
            with _as_target(t["id"]):
                _set(state="syncing" if on and len(ts) > 1 else
                     "ok" if on else "off", msg="")
    if len(ts) > 1 and not any(t.get("enabled", True) for t in ts):
        STATUS.update(_BLANK)
    if on:
        kick()


def resume_after_use_elsewhere(tid=None):
    """بعد فتح الفلاشة على جهاز آخر (أو أكمل عليها جهازٌ آخر): نسختها تُنقل
    كاملةً إلى History ثم يُستأنف النسخ من هذا الجهاز. لا يُحذف شيء."""
    ts = targets()
    if tid is None:
        t = next((x for x in ts if state_of(x).get("state") == "diverged"),
                 ts[0] if ts else None)
    else:
        t = next((x for x in ts if x["id"] == tid), None)
    target, _how = locate(t)
    if target is None:
        raise MirrorError("الفلاشة غير موصولة")
    lock = _lock_for(t["id"])
    if not lock.acquire(timeout=8.0):
        raise MirrorError("النسخ جارٍ الآن — أعد المحاولة بعد لحظات")
    try:
        with _as_target(t["id"]):
            return _resume(target, t)
    finally:
        lock.release()


def _resume(target, t):
    with _usb_lock(target) as got:
        if not got:
            raise MirrorError("نسخةٌ أخرى من البرنامج تكتب على الفلاشة الآن")
        aside = _new_name(target / "History", "used_on_another_pc_"
                          f"{datetime.now():%Y%m%d_%H%M%S}")
        aside.mkdir(parents=True)
        # الهوية أولاً: الجهاز الآخر (إن بقي يعمل) لا يكتب فوق ما سيُنسخ
        try:
            # يُكتب عليها ما على هذا الجهاز لا ما كان عليها: `last` يُنسى
            tid = _rename_mirror(target, {"last": {}})
        except OSError:
            raise MirrorError("تعذّرت الكتابة على الفلاشة — أعد المحاولة")
        for name in ("Data", OPENED, STATE_NAME, FILES_STATE):
            p = target / name
            if p.exists():
                try:
                    os.replace(p, aside / name)
                except OSError:
                    _rekey(t["id"], tid)
                    raise MirrorError("ملفات الفلاشة مستعملة الآن — أغلق "
                                      "البرنامج المفتوح من الفلاشة ثم أعد "
                                      "المحاولة")
        _rekey(t["id"], tid, adopt=None, adopt_ok=None, cut=None)
        _TL.tid = tid
        with _CFG_LOCK:
            c = load_config()
            c["known"] = list(dict.fromkeys(
                (c.get("known") or []) + [t["id"], tid]))[-PREV_KEEP:]
            save_config(c)
        _log(target, f"resumed: previous flash copy kept in {aside.name}")
    (STATES.get(tid) or {}).pop("_logged", None)
    _set(state="syncing", msg="", first=True, taken=False)
    kick()
    return str(aside)


def sync_last(budget=25.0):
    """آخر نسخٍ عند إغلاق البرنامج: ملفٌّ مشغول لحظةً أو مرورٌ جارٍ لا يُبقي
    آخر ما أُدخل خارج الفلاشة — يُعاد، بوقتٍ محدود."""
    if not configured() or running_from_mirror():
        return None
    end, res = time.monotonic() + budget, None
    for i in range(5):
        left = end - time.monotonic()
        if i and left < 1.0:
            break
        res = sync_now(timeout=max(1.0, min(20.0, left)))
        if res and not res.get("busy") and res.get("skipped") not in (
                "locked", "busy"):
            break
        time.sleep(0.5)
    return res


def sync_now(timeout=30.0):
    """نسخٌ فوري (عند الإغلاق أو بطلب) — على كل الفلاشات معاً، وينتظر
    مروراً جارياً إن وُجد."""
    if not configured() or running_from_mirror():
        return None
    ts = [t for t in targets() if t.get("enabled", True)]
    if len(ts) == 1:
        return _now_one(ts[0], timeout)
    if not ts:
        return None
    res = {}

    def one(t):
        res[t["id"]] = _now_one(t, timeout) or {"skipped": "busy"}

    ths = [threading.Thread(target=one, args=(t,), daemon=True,
                            name="usb_mirror_now") for t in ts]
    for th in ths:
        th.start()
    for th in ths:
        th.join()
    return _summary(ts, res)


def _now_one(t, timeout):
    lock = _lock_for(t["id"])
    if not lock.acquire(timeout=timeout):
        return None
    try:
        # هويتها قد تتغيّر أثناء الانتظار (أخذناها باسمنا)
        t = next((x for x in targets() if x["id"] == t["id"]), None) or next(
            (x for x in targets() if x.get("root") == t.get("root")), t)
        return _guarded(t)
    finally:
        lock.release()


def _writes_token():
    try:
        from database.database import _WRITES
        return _WRITES[0]
    except Exception:
        return None


class _Mem:
    """ما يتذكّره الخيط الخلفي عن فلاشةٍ واحدة."""

    def __init__(self):
        self.last_w = object()
        self.last_full = -1e9
        self.last_missing = -1e9
        self.last_presence = 0.0
        self.busy = False


class _Worker(threading.Thread):
    def __init__(self):
        super().__init__(daemon=True, name="usb_mirror")
        self.stop_evt = threading.Event()
        self.force = threading.Event()
        self.mem = {}
        self.kids = {}
        self.forced = False

    def run(self):
        while not self.stop_evt.is_set():
            try:
                self.tick()
            except Exception:
                pass
            self.forced = self.force.wait(CHECK_EVERY)
            self.force.clear()
        for k in list(self.kids.values()):
            k.join(5.0)

    def tick(self):
        if running_from_mirror():
            STATUS.update(state="portable", msg="تعمل الآن من نسخة الفلاشة")
            return
        ts = targets()
        if not ts:
            STATUS.update(state="off", msg="")
            return
        on = [t for t in ts if t.get("enabled", True)]
        if not on:
            STATUS.update(state="off", msg="النسخ موقوف")
            return
        if len(on) == 1:
            self.one(on[0])
            return
        # أكثر من فلاشة: لكلٍّ خيطٌ وقتَ النسخ — البطيئة لا تؤخّر غيرها
        for t in on:
            k = self.kids.get(t["id"])
            if k is not None and k.is_alive():
                continue
            w = _writes_token()
            if not self.due(t, w):
                continue
            k = threading.Thread(target=self.copy, args=(t, w), daemon=True,
                                 name="usb_mirror_copy")
            self.kids[t["id"]] = k
            k.start()

    def one(self, t):
        w = _writes_token()
        if self.due(t, w):
            self.copy(t, w)

    def due(self, t, w):
        m = self.mem.setdefault(t["id"], _Mem())
        st = state_of(t).get("state")
        now = time.monotonic()
        wait = ERROR_EVERY if st == "error" and not m.busy else MISSING_EVERY
        if st in ("missing", "diverged", "error") \
                and now - m.last_missing < wait and not self.forced:
            return False
        if (w != m.last_w or now - m.last_full >= FULL_EVERY or st in
                ("missing", "syncing", "error", "diverged", "off")):
            return True
        # لا جديد للنسخ — لكن نُزعت الفلاشة؟ تظهر الحالة خلال ثوانٍ لا دقيقة
        if now - m.last_presence >= MISSING_EVERY:
            m.last_presence = now
            if locate(t)[1] != "ok":
                return True
        return False

    def copy(self, t, w):
        tid = t["id"]
        lock = _lock_for(tid)
        if not lock.acquire(blocking=False):
            return
        m = self.mem.setdefault(tid, _Mem())
        now = time.monotonic()
        try:
            res = _guarded(t)
            m.busy = bool(res.get("busy"))   # مشغولٌ لحظة: يُعاد خلال ثوانٍ
            if res.get("error"):
                m.last_missing = now
            elif res.get("skipped") == "missing":
                m.last_missing = now
            elif not res.get("skipped"):
                m.last_w, m.last_full = w, now
        finally:
            lock.release()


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
    ts = targets()
    on = [t for t in ts if t.get("enabled", True)]
    whole = st is None
    st = st or status()
    s, drv = st.get("state"), st.get("drive") or ""
    name = drv.rstrip(":")               # «E:» لا «E::» قبل النقطتين
    if s == "portable":
        return "🛡 تعمل من نسخة الفلاشة", "info"
    if ts and not on:
        return "🛡 نسخة الفلاشة موقوفة", "warn"
    many = whole and len(on) > 1
    if s == "diverged":
        head = f"🛡 الفلاشة {name}" if many else "🛡 الفلاشة"
        if st.get("taken"):
            return f"{head}: عملٌ أحدث من جهاز آخر — استعده", "bad"
        return f"{head}: استُعملت على جهاز آخر — توقّف النسخ", "bad"
    if s == "error":
        head = f"🛡 الفلاشة {name}" if many else "🛡 الفلاشة"
        return f"{head}: {st.get('msg') or 'خطأ'}"[:70], "bad"
    if many:
        n, good = st.get("count") or len(on), st.get("good") or 0
        last = st.get("last_ok")
        when = f" {datetime.fromtimestamp(last):%H:%M}" if last else ""
        if s == "syncing":
            pr = st.get("progress")
            pct = f" {int(pr * 100)}%" if isinstance(pr, float) else ""
            return f"🛡 الفلاشات {good}/{n}: جارٍ النسخ{pct}", "info"
        if good == n:
            return f"🛡 الفلاشات {n}/{n} ✓{when}", "ok"
        return (f"🛡 الفلاشات {good}/{n} ✓{when}" if good
                else "🛡 الفلاشات غير موصولة"), "warn"
    if s == "ok":
        t = datetime.fromtimestamp(st.get("last_ok") or _now())
        return f"🛡 الفلاشة {drv} ✓ {t:%H:%M}", "ok"
    if s == "syncing":
        pr = st.get("progress")
        pct = f" {int(pr * 100)}%" if isinstance(pr, float) else ""
        return f"🛡 الفلاشة {name}: جارٍ النسخ{pct}", "info"
    if s == "missing":
        last = st.get("last_ok") or (on[0].get("last_ok") if len(on) == 1
                                     else 0)
        when = f" — آخر نسخة {_ago(last)}" if last else ""
        return f"🛡 الفلاشة غير موصولة{when}", "warn"
    if ts:
        return "🛡 الفلاشة: …", "info"
    return "🛡 فعّل نسخة الفلاشة", "off"


def short_forms(kind):
    """صيغٌ أقصر لشريط الحالة حين تضيق الشاشة."""
    on = [t for t in targets() if t.get("enabled", True)]
    st = status()
    mark = {"ok": "✓", "warn": "⚠", "bad": "✕", "info": "…"}.get(kind, "")
    if len(on) > 1:
        n = f"{st.get('good') or 0}/{st.get('count') or len(on)}"
        mid = f"🛡 الفلاشات {n} {mark}"
        if st.get("state") == "diverged":
            mid = "🛡 عملٌ أحدث على الفلاشة ✕"
        return [mid, f"🛡 {n} {mark}"]
    if kind == "off":
        return ["🛡 الفلاشة", "🛡"]
    if st.get("state") == "diverged":
        return ["🛡 عملٌ أحدث على الفلاشة ✕" if st.get("taken")
                else "🛡 استُعملت على جهاز آخر ✕", "🛡 الفلاشة ✕"]
    drv = st.get("drive") or ""
    return [f"🛡 الفلاشة {drv} {mark}" if drv else f"🛡 الفلاشة {mark}",
            f"🛡 {drv} {mark}" if len(drv) <= 3 and drv else f"🛡 {mark}"]


def _ago(ts):
    """«10:32» اليوم، و«21/12» قبله."""
    d = datetime.fromtimestamp(ts)
    return f"{d:%H:%M}" if d.date() == datetime.fromtimestamp(_now()).date() \
        else f"{d:%d/%m}"
