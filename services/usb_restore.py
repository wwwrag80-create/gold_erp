# -*- coding: utf-8 -*-
"""الاستعادة من الفلاشة (5.12.87) — كل البيانات على أي جهاز كأنه الأول.

يُنسخ العمل على الفلاشة من جهاز المصنع (`services.usb_mirror`)، ثم:

    جهازٌ جديد ثُبّت عليه البرنامج ← «استعادة من فلاشة» في شاشة الدخول
    ← يعمل عليه ← ينسخ إلى الفلاشة نفسها ← يعود إلى جهازه الأول
    ← «استعادة» ← يظهر فيه كل ما عُمل على الجهاز الثاني.

**كيف لا يضيع شيء**:
* **التحضير** والبرنامج مفتوح: كل قاعدةٍ تُقرأ من الفلاشة إلى مجلدٍ جانبي
  على هذا الجهاز وتُفحص (`quick_check` وجداول البرنامج)، والملفات (الصور
  والإعدادات) تُنسخ ما اختلف منها. لا تُكتب على الفلاشة كلمة، وبيانات الجهاز
  لا تُمسّ بعد. أي خطأ (فلاشةٌ نُزعت، قاعدةٌ تالفة، مساحة) يلغي كل شيء.
* **التركيب** أول التشغيل التالي، قبل أن يُفتح أي ملف: القائم يُنقل جانباً
  إلى `_restore/<وقت>/old` والجديد مكانه — نقلٌ لا نسخ. انقطاع الكهرباء في
  منتصفه يُكمَل في التشغيل التالي، وتعذّرُه يعيد القائم كما كان.
* بيانات الجهاز قبل الاستعادة تبقى في القائمة نفسها: «استعادتها» تراجعٌ.
* ما يخصّ هذا الجهاز وحده لا يُستبدل: رمزه، وإعداد فلاشاته، ومفاتيح `.env`.

**وملف النسخة من رابط المدير (5.12.121)**: المحفوظ على جوال المدير
(`services.link_backup`) بترتيب الفلاشة نفسه — يُختار الملف كما نُزّل (أو يُعثر
عليه في «التنزيلات» وسطح المكتب والفلاشة)، فيُفكّ إلى مجلدٍ مؤقت ويُستعاد
بالخطوات نفسها.
"""
import atexit
import json
import os
import shutil
import sqlite3
import tempfile
import threading
import time
import zipfile
import zlib
from datetime import datetime
from pathlib import Path

from services import usb_mirror as um

PLAN = ".restore_plan.json"             # جاهزٌ للتركيب أول التشغيل التالي
DONE = ".restore_done.json"             # نتيجته — تُقال في شاشة الدخول
WORK = um.RESTORE_DIR
SIDE = ("-wal", "-shm", "-journal")
MAIN_DB = "gold_erp.db"
NEED_TABLES = ("accounts", "journal_entries", "journal_lines", "users")
MARGIN = 200 * 1024 * 1024              # يبقى على قرص الجهاز
KEEP_OLD = 10                           # نسخ «قبل الاستعادة» المحفوظة
KEEP_OLD_DAYS = 30
# من الفلاشة ولا يُستعاد: يخصّ الجهاز نفسه أو يُنشأ وحده
KEEP_LOCAL = {"data/device_id.txt", "data/admin_token.json",
              "data/screen_code.json"}
SKIP_TOP = ("logs", "_update_rollback", "_update_tmp")
CODE = um.EXACT_PREFIX                  # app_code… يُعالَج بإصداره لا بنسخه
AUTH = "data/auth_cache.json"

_BUSY = threading.Lock()
FILE_GLOB = "TreeSoft_Backup_*.zip"     # الاسم الذي يُنزَّل به من الرابط
_OPENED = {}                            # (الملف, بصمته) ← مجلده المفكوك
_BAD = {}                               # مجلدٌ مفكوك ← صورٌ تالفة في ملفه
_OPEN_LOCK = threading.Lock()


class RestoreError(um.MirrorError):
    """سببٌ مفهوم للمستخدم بالعربية."""


# ══════════════════════════ المصادر والنسخ ══════════════════════════

def _json(path):
    try:
        return um._read_json(path)
    except Exception:
        return {}


def _mtime(path):
    try:
        return os.stat(path).st_mtime
    except OSError:
        return 0.0


def _dbs_of(data):
    """قواعد البرنامج في مجلد بيانات: [(المسار النسبي, المسار)]."""
    root = Path(data) / "data"
    found = [root / MAIN_DB]
    try:
        found += sorted((root / "years").glob(f"*/{MAIN_DB}"))
        found += sorted((root / "tenants").glob(f"*/{MAIN_DB}"))
        found += sorted((root / "tenants").glob(f"*/years/*/{MAIN_DB}"))
    except OSError:
        pass
    return [(p.relative_to(data).as_posix(), p) for p in found if p.is_file()]


def is_data_dir(d):
    try:
        return bool(_dbs_of(d))
    except OSError:
        return False


def _snap(key, kind, title, data, when, base=None, pc=""):
    return {"key": key, "kind": kind, "title": title, "data": str(data),
            "base": str(base or ""), "when": when or 0.0, "pc": pc}


def _snapshots(mroot, mk, st):
    """آخر نسخة ثم نسخ الأيام وما حُفظ جانباً — الأحدث أولاً."""
    mroot, out = Path(mroot), []
    data = mroot / "Data"
    if is_data_dir(data):
        opened = (mroot / um.OPENED).exists()
        live = max([_mtime(p) for _r, p in _dbs_of(data)]
                   + [_mtime(str(p) + "-wal") for _r, p in _dbs_of(data)])
        when = st.get("last_ok") or live
        if opened or live > when + 5:
            when = live                  # أُدخل عليها بعد آخر نسخ
        out.append(_snap("latest", "latest", "آخر نسخة", data, when,
                         pc=mk.get("pc") or st.get("pc") or ""))
    rest = []
    try:
        days = [d for d in (mroot / "History").iterdir() if d.is_dir()]
    except OSError:
        days = []
    for d in days:
        inner = d / "Data"
        if not is_data_dir(inner):
            continue
        when = max(_mtime(p) for _r, p in _dbs_of(inner))
        if len(d.name) == 10 and d.name[4] == "-":
            rest.append(_snap(d.name, "day", f"نسخة يوم {d.name}", inner, when,
                              base=data))
        elif d.name.startswith("used_on_another_pc"):
            rest.append(_snap(d.name, "other",
                              "ما كان عليها من جهازٍ آخر (حُفظ جانباً)",
                              inner, when))
        elif d.name.startswith("handover"):
            rest.append(_snap(d.name, "handover",
                              "قبل أن يُكمل عليها جهازٌ آخر", inner, when,
                              base=data))
    rest.sort(key=lambda s: -s["when"])
    return out + rest


def _source(mroot):
    """وصف نسخةٍ على قرص — أو None إن لم يكن فيها بيانات."""
    mroot = Path(mroot)
    mk = um._read_marker(mroot)
    st = um._load_state(mroot, files=False)
    snaps = _snapshots(mroot, mk, st)
    if not snaps:
        return None
    root = mroot.parent
    ver = st.get("version") or _overlay_version(mroot / "Data") or ""
    return {"kind": "mirror", "mroot": str(mroot), "root": str(root),
            "drive": um._short(root), "label": um._label(root),
            "old": mroot.name != um.ROOT_NAME,
            "id": mk.get("id") or "", "prev": mk.get("prev") or [],
            "last": mk.get("last") or {}, "factory": mk.get("factory") or "",
            "pc": mk.get("pc") or st.get("pc") or "",
            "last_ok": st.get("last_ok") or 0.0, "version": ver,
            "upto": st.get("upto") or st.get("last_ok") or 0.0,
            "snaps": snaps}


def _plain_source(data):
    """مجلد بياناتٍ عادي اختاره المستخدم (ليس مجلد الفلاشة المنظّم)."""
    data = Path(data)
    when = max(_mtime(p) for _r, p in _dbs_of(data))
    return {"kind": "folder", "mroot": "", "root": str(data),
            "drive": str(data), "label": "", "old": False, "id": "",
            "prev": [], "last": {}, "factory": "", "pc": "", "last_ok": 0.0,
            "version": _overlay_version(data) or "",
            "snaps": [_snap("folder", "folder", "بيانات المجلد", data, when)]}


def _local_source():
    """بيانات هذا الجهاز كما كانت قبل كل استعادة — للتراجع عنها."""
    snaps = []
    try:
        dirs = sorted((um._base() / WORK).iterdir(), reverse=True)
    except OSError:
        dirs = []
    for d in dirs:
        old = d / "old"
        if (d / "new").exists() or not is_data_dir(old):
            continue
        inf = _json(d / "info.json")
        if (inf.get("from") or {}).get("kind") == "backup":
            continue        # قاعدةٌ واحدة: تراجُعها من «النسخ الاحتياطية»
        when = inf.get("at") or _mtime(d)
        snaps.append(_snap(d.name, "local", "بيانات هذا الجهاز قبل استعادة "
                           + um._when(when), old, when))
    if not snaps:
        return None
    return {"kind": "local", "mroot": "", "root": str(um._base() / WORK),
            "drive": "هذا الجهاز", "label": "", "old": False, "id": "",
            "prev": [], "last": {}, "factory": "", "pc": um.device_name(),
            "last_ok": 0.0, "version": "", "snaps": snaps}


# ── ملف النسخة من رابط المدير (5.12.121) ──────────────────────────────

def file_source(path):
    """وصف ملف نسخةٍ نُزّل من رابط المدير — أو None إن لم يكن منه.

    يُقرأ منه سطرٌ واحد، ولا يُفكّ إلا حين يُقارَن أو يُستعاد (`_open_file`)."""
    p = Path(path)
    try:
        with zipfile.ZipFile(p) as z:
            top = um.ROOT_NAME + "/"
            mk = json.loads(z.read(top + um.MARKER).decode("utf-8"))
            st = json.loads(z.read(top + um.STATE_NAME).decode("utf-8"))
            if not any(n.startswith(top + "Data/data/")
                       and n.endswith("/" + MAIN_DB) for n in z.namelist()):
                return None
    except (OSError, ValueError, KeyError, RuntimeError,
            zipfile.BadZipFile, NotImplementedError):
        return None
    if not isinstance(mk, dict) or not isinstance(st, dict):
        return None
    when = st.get("last_ok") or 0.0
    pc = mk.get("pc") or ""
    return {"kind": "file", "mroot": "", "root": str(p), "drive": p.name,
            "file": str(p), "label": "", "old": False, "id": "", "prev": [],
            "last": {}, "factory": mk.get("factory") or "", "pc": pc,
            "relink": bool(mk.get("relink")), "last_ok": when, "upto": when,
            "version": st.get("version") or "",
            "snaps": [_snap("latest", "latest", "نسخة من رابط المدير", "",
                            when, pc=pc)]}


def _files():
    """ملفات النسخ حيث يضعها الناس: التنزيلات · سطح المكتب · جذر الفلاشة."""
    places = []
    try:
        home = Path.home()
        places = [home / "Downloads", home / "Desktop",
                  home / "OneDrive" / "Desktop", home / "Documents"]
    except Exception:
        pass
    try:
        places += [Path(r) for r in um._drive_roots()]
    except Exception:
        pass
    out, seen = [], set()
    with um._quiet_errors():
        for d in places:
            try:
                found = sorted(d.glob(FILE_GLOB), key=_mtime, reverse=True)
            except OSError:
                continue
            for p in found[:5]:
                s = file_source(p) if str(p) not in seen else None
                seen.add(str(p))
                if s:
                    out.append(s)
    out.sort(key=lambda s: -s["snaps"][0]["when"])
    return out[:6]


def _open_file(src):
    """يفكّ ملف النسخة إلى مجلدٍ مؤقت (مرةً واحدة) ويضع مكانه في `src`."""
    if src.get("kind") != "file":
        return
    p = Path(src["file"])
    with _OPEN_LOCK:
        try:
            s = p.stat()
        except OSError:
            raise RestoreError(f"الملف «{p.name}» لم يعد موجوداً في مكانه")
        key = (str(p), s.st_size, s.st_mtime_ns)
        d = _OPENED.get(key)
        if d is None or not (Path(d) / um.ROOT_NAME / "Data").is_dir():
            d = _OPENED[key] = _unzip(p)
    mroot = Path(d) / um.ROOT_NAME
    src["mroot"], src["bad"] = str(mroot), list(_BAD.get(d) or [])
    src["snaps"][0]["data"] = str(mroot / "Data")


def _close_file(src):
    with _OPEN_LOCK:
        for k in [k for k in _OPENED if k[0] == src.get("file")]:
            d = _OPENED.pop(k)
            _BAD.pop(d, None)
            shutil.rmtree(d, ignore_errors=True)


def _is_photo(name):
    """صورةٌ في ملف النسخة (لا قاعدةٌ ولا إعداد)."""
    from services import link_backup as lb
    return Path(name).suffix.lower() in (".png", ".jpg", ".jpeg", ".webp",
                                         ".bmp") and any(
        f"/{d}/" in name for d in lb.PHOTO_DIRS)


def _unzip(p):
    tmp = Path(tempfile.gettempdir())
    try:
        for d in tmp.glob("treesoft_zip_*"):     # بقايا مرةٍ سابقة
            if time.time() - _mtime(d) > 86400:
                shutil.rmtree(d, ignore_errors=True)
    except OSError:
        pass
    d = Path(tempfile.mkdtemp(prefix="treesoft_zip_"))
    atexit.register(shutil.rmtree, str(d), ignore_errors=True)
    try:
        with zipfile.ZipFile(p) as z:
            top = um.ROOT_NAME + "/"
            infos = [i for i in z.infolist() if i.filename.startswith(top)
                     and not i.is_dir()]
            _free_local(tmp, sum(i.file_size for i in infos),
                        margin=50 * 1024 * 1024)
            for i in infos:
                parts = i.filename.split("/")
                if ".." in parts or any(":" in x or "\\" in x or not x
                                        for x in parts):
                    raise RestoreError("هذا الملف ليس نسخةً من البرنامج")
                dst = d.joinpath(*parts)
                dst.parent.mkdir(parents=True, exist_ok=True)
                try:
                    with z.open(i) as fi, open(dst, "wb") as fo:
                        shutil.copyfileobj(fi, fo, 1 << 20)
                except (zipfile.BadZipFile, zlib.error):
                    # 5.12.124: صورةٌ تالفة لا تمنع استعادة الحسابات: تُترك
                    # وتُذكر باسمها. وما عدا الصور لا يُقبل فيه تلفٌ أبداً
                    if not _is_photo(i.filename):
                        raise
                    dst.unlink()
                    _BAD.setdefault(str(d), []).append(
                        i.filename[len(top + "Data/"):])
    except BaseException as e:
        shutil.rmtree(d, ignore_errors=True)
        if isinstance(e, RestoreError):
            raise
        if isinstance(e, OSError) and _full(e):
            raise RestoreError("امتلأ قرص هذا الجهاز — لم يتغيّر شيء في "
                               "بياناتك")
        if isinstance(e, Exception):
            raise RestoreError(
                f"الملف «{p.name}» ناقصٌ أو تالف — نزّله من رابط المدير مرةً "
                "أخرى، وانقله كما هو. لم يتغيّر شيء في بياناتك.")
        raise
    return str(d)


def sources(local=True):
    """كل ما يمكن الاستعادة منه الآن: الفلاشات والأقراص الموصولة أولاً."""
    out = []
    try:
        roots = um._drive_roots()
    except Exception:
        roots = []
    with um._quiet_errors():
        for r in roots:
            try:
                found = sorted(Path(r).glob(um.ROOT_NAME + "*"))
            except OSError:
                continue
            for d in found:
                try:
                    s = _source(d) if (d / "Data").is_dir() else None
                except OSError:
                    s = None
                if s:
                    out.append(s)
    out += _files()
    # ما أكمل عليه جهازٌ آخر بعد هذا الجهاز أولاً — ثم الأحدث
    mine = {t["id"] for t in um.targets()}
    out.sort(key=lambda s: (s["old"], s["id"] in mine
                            or not mine & set(s["prev"]),
                            -s["snaps"][0]["when"]))
    if local:
        loc = _local_source()
        if loc:
            out.append(loc)
    return out


def resolve(path):
    """ما اختاره المستخدم بيده: جذر القرص، أو TreeSoft_Mirror، أو Data، أو
    مجلد يومٍ من History، أو مجلد بياناتٍ منسوخ — أو None."""
    p = Path(path)
    if p.is_file():
        if p.suffix.lower() == ".zip":
            return file_source(p)
        p = p.parent
    with um._quiet_errors():
        try:
            for up in [p] + list(p.parents)[:6]:   # أي مجلدٍ داخل النسخة
                if up.name.startswith(um.ROOT_NAME) and (up / "Data").is_dir():
                    s = _source(up)
                    if s:
                        # اختار مجلد يومٍ بعينه: هو المحدَّد
                        hit = [x for x in s["snaps"]
                               if Path(x["data"]) == p
                               or Path(x["data"]).parent == p]
                        if hit:
                            s["pick"] = hit[0]["key"]
                        return s
            for m in [p / um.ROOT_NAME] + sorted(p.glob(um.ROOT_NAME + "_*")):
                if (m / "Data").is_dir():
                    s = _source(m)
                    if s:
                        return s
            for d in (p, p / "Data", p.parent):    # …وقد يختار «data» الداخلي
                if is_data_dir(d) and (d != p.parent
                                       or p.name.lower() == "data"
                                       or p == d / "data"):
                    return _plain_source(d)
            for f in sorted(p.glob(FILE_GLOB), key=_mtime, reverse=True):
                s = file_source(f)       # مجلدٌ فيه ملف النسخة نفسه
                if s:
                    return s
        except OSError:
            return None
    return None


# ══════════════════════════ المقارنة ══════════════════════════

# ما يُسجَّل بلا عملٍ من أحد: الدخول والخروج والنسخ وتجهيز الإقلاع
_WORK_ROWS = ("action NOT LIKE 'log%' AND action NOT LIKE '%backup%'"
              " AND COALESCE(username,'') NOT IN ('','system')")


def _open_ro(path, still=False):
    """فتحٌ للقراءة وحدها. `still`: ملفٌّ على الفلاشة لا يُكتب بجواره شيء."""
    uri = Path(path).resolve().as_uri() + "?mode=ro"
    if still and not Path(str(path) + "-wal").exists():
        uri += "&immutable=1"
    con = sqlite3.connect(uri, uri=True, timeout=5)
    con.execute("PRAGMA query_only = 1")
    return con


def _has(con, table):
    return con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND"
                       " name=?", (table,)).fetchone() is not None


def _facts(con):
    """(عدد القيود السارية, آخر عملٍ أُدخل) في قاعدة."""
    n, last = 0, ""
    if _has(con, "journal_entries"):
        n, last = con.execute(
            "SELECT COUNT(*), MAX(COALESCE(created_at,'')) FROM"
            " journal_entries WHERE COALESCE(is_deleted,0)=0").fetchone()
    if _has(con, "audit_log"):
        a = con.execute("SELECT MAX(created_at) FROM audit_log WHERE "
                        + _WORK_ROWS).fetchone()[0]
        last = max(last or "", a or "")
    return n or 0, last or ""


def summary(data, still=False):
    """{entries, last, factories, dbs} لمجلد بيانات — للعرض والمقارنة."""
    out = {"entries": 0, "last": "", "factories": 0, "dbs": 0}
    tenants = set()
    for rel, p in _dbs_of(data):
        try:
            con = _open_ro(p, still)
        except sqlite3.Error:
            continue
        try:
            n, last = _facts(con)
        except sqlite3.Error:
            continue
        finally:
            con.close()
        out["dbs"] += 1
        out["entries"] += n
        out["last"] = max(out["last"], last)
        parts = rel.split("/")
        if n and "tenants" in parts:
            tenants.add(parts[2])
    out["factories"] = len(tenants)
    return out


def _ids(con, table, since="", deleted=False):
    """هوية كل عملية — و`deleted` تشمل المحذوف: ما حُذف في النسخة وصلها."""
    args = []
    if table == "audit_log":
        where, key = " WHERE " + _WORK_ROWS, "id, created_at, action"
    else:
        where, key = (" WHERE " + ("" if deleted else
                                   "COALESCE(is_deleted,0)=0 AND")
                      + " COALESCE(created_by,'')<>'system'",
                      "id, created_at, ''")
    if since:
        where += " AND COALESCE(created_at,'') >= ?"
        args.append(since)
    return {tuple(r) for r in con.execute(
        f"SELECT {key} FROM {table}{where}", args)}


def only_here(src, snap):
    """كم عمليةً على هذا الجهاز ليست في النسخة (تبقى محفوظةً جانباً).

    `since`: آخر ما كتبه هذا الجهاز على هذه الفلاشة — ما قبله وصلها، وما
    حُذف منه هناك حُذف عمداً."""
    since = ""
    mine = {t["id"] for t in um.targets()} | set(
        um.load_config().get("known") or [])
    last = [v for k, v in (src.get("last") or {}).items() if k in mine]
    if src.get("id") in mine and src.get("upto"):
        last.append(src["upto"])
    if last and snap["kind"] == "latest":
        since = datetime.fromtimestamp(max(last)).strftime("%Y-%m-%d %H:%M:%S")
    theirs = dict(_dbs_of(snap["data"]))
    n = 0
    for rel, p in _dbs_of(um._base()):
        try:
            a = _open_ro(p)
        except sqlite3.Error:
            continue
        b = None
        try:
            if rel in theirs:
                b = _open_ro(theirs[rel], still=True)
            best = 0
            for t in ("journal_entries", "audit_log"):
                if not _has(a, t):
                    continue
                here = _ids(a, t, since)
                there = _ids(b, t, deleted=True) \
                    if b is not None and _has(b, t) else set()
                best = max(best, len(here - there))
            if b is None and not _facts(a)[0]:
                best = 0                 # قاعدةٌ لا عمل فيها
            n += best
        except sqlite3.Error:
            pass
        finally:
            a.close()
            if b is not None:
                b.close()
    return n


def einvoice_back(snap):
    """(عدّاد الهيئة هنا, عدّاده في النسخة) حيث النسخة أقدم — أو None."""
    from services import storage
    theirs = dict(_dbs_of(snap["data"]))
    for rel, p in _dbs_of(um._base()):
        cur = storage.einvoice_head(p)
        if not cur:
            continue
        got = 0
        if rel in theirs:
            try:
                con = _open_ro(theirs[rel], still=True)
                try:
                    if _has(con, "fatoora_documents"):
                        got = int(con.execute(
                            "SELECT MAX(icv) FROM fatoora_documents WHERE"
                            " COALESCE(env,'')='production'").fetchone()[0]
                            or 0)
                finally:
                    con.close()
            except sqlite3.Error:
                got = 0
        if cur > got:
            return cur, got
    return None


def compare(src, snap):
    """كل ما يلزم لسؤالٍ واضح قبل الاستعادة."""
    _open_file(src)
    here = summary(um._base())
    there = summary(snap["data"], still=True)
    empty = not here["entries"] and not here["last"]
    return {"here": here, "there": there, "empty": empty,
            "only_here": 0 if empty else only_here(src, snap),
            "einvoice": None if empty else einvoice_back(snap),
            "newer": bool(there["last"] and there["last"] > here["last"]),
            "version": version_problem(src, snap)}


def is_mine(src):
    """النسخة على الفلاشة كتبها هذا الجهاز نفسه؟"""
    return bool(src.get("id")) and src["id"] in {
        t["id"] for t in um.targets()}


def can_continue(src):
    """يصحّ أن يُكمل هذا الجهاز النسخ على هذه الفلاشة بعد الاستعادة؟ (نسخةٌ
    يكتبها هو أصلاً ولم تُفتح على غيره: لا يتغيّر شيء فيها)."""
    if src.get("kind") != "mirror" or src.get("old") or not src.get("id"):
        return False
    if str(src.get("root")) not in {str(r) for r in um._drive_roots()}:
        return False                     # مجلدٌ منسوخ على القرص لا فلاشة
    return not is_mine(src) or _used_elsewhere(src)


def _used_elsewhere(src):
    m = src["mroot"]
    return bool(um.check_diverged(m, um._load_state(m, files=False)))


def offer():
    """فلاشةٌ موصولة عليها ما ليس هنا: أكمل عليها جهازٌ آخر بعد هذا الجهاز،
    أو هذا جهازٌ جديد لا بيانات عليه — أو None. (سطرٌ في شاشة الدخول)."""
    if um.running_from_mirror():
        return None
    found = [s for s in sources(local=False) if not s["old"]]
    if not found:
        return None
    srcs = [s for s in found if s["snaps"][0]["kind"] == "latest"]
    mine = {t["id"] for t in um.targets()}
    for s in srcs:
        if s["id"] and s["id"] not in mine and mine & set(s["prev"]):
            return dict(s, why="newer")
        if s["id"] in mine and _used_elsewhere(s):
            return dict(s, why="newer")  # فُتحت الفلاشة نفسها على جهاز آخر
    here = summary(um._base())
    if not here["entries"] and not here["last"]:
        # 5.12.120: وإن تلفت «آخر نسخة» كلها فنسخ الأيام تُعرض كذلك
        return dict((srcs or found)[0], why="empty")
    return None


# ══════════════════════════ الإصدار ══════════════════════════

def _overlay_version(data):
    try:
        import code_overlay
        return code_overlay.read_version(Path(data) / code_overlay.DIRNAME)
    except Exception:
        return ""


def _vt(v):
    import code_overlay
    return code_overlay._vtuple(v)


def _here_version():
    import config
    return str(config.APP_VERSION)


def _frozen():
    import sys
    return bool(getattr(sys, "frozen", False))


def _code_source(snap):
    """مجلد الكود المحدَّث على الفلاشة إن كان أحدث من هذا البرنامج."""
    data = Path(snap["base"] or snap["data"])
    v = _overlay_version(data)
    if v and _vt(v) > _vt(_here_version()):
        import code_overlay
        return data / code_overlay.DIRNAME, v
    return None, v


def version_problem(src, snap):
    """بيانات من إصدارٍ أحدث ولا كود له على الفلاشة ← رقمه، وإلا ""."""
    v = src.get("version") or ""
    if not v or _vt(v) <= _vt(_here_version()):
        return ""
    code, cv = _code_source(snap)
    if code is not None and _vt(cv) >= _vt(v):
        return ""
    return v


# ══════════════════════════ التحضير ══════════════════════════

def _kept(rel):
    """يُستبعد من الاستعادة؟ (يخصّ الجهاز، أو كودٌ، أو سجلات)."""
    top = rel.split("/", 1)[0]
    return (rel in KEEP_LOCAL or top in SKIP_TOP or top.startswith(CODE)
            or rel.startswith(".restore"))


def _collect(snap, lost=None):
    """[(النسبي, المسار, هل قاعدة)] لكل ما في النسخة.

    `lost`: يُضاف إليها ما تعذّرت قراءة مجلده على الفلاشة."""
    data, seen, out = Path(snap["data"]), set(), []
    bad = []
    for rel, p in um._walk(data, bad):
        if _kept(rel):
            continue
        seen.add(rel.lower())
        out.append((rel, p, _dbish(rel, p)))
    if snap["base"]:
        # نسخة يومٍ تحمل القواعد والإعدادات وحدها: الصور من آخر نسخة
        for rel, p in um._walk(snap["base"]):
            low = rel.lower()
            if _kept(rel) or low in seen or low.endswith(".json") \
                    or low.endswith(um.DB_EXT):
                continue
            out.append((rel, p, False))
    if lost is not None:
        lost.extend(Path(b).name for b in bad)
    return out


def _dbish(rel, p):
    if not rel.lower().endswith(um.DB_EXT):
        return False
    # القاعدة الرئيسية ولو تلف أولها: يُقال ذلك أو تُنقَذ (`_read_main`)
    return Path(rel).name == MAIN_DB or um._is_db(p)


# ── فلاشةٌ نُزعت أثناء الكتابة أو تلف فيها ملف (5.12.120) ──────────────

def _missing(src, snap, have):
    """قواعدُ حساباتٍ كُتبت على هذه الفلاشة ولم تعد في «آخر نسخة» — كانت
    الاستعادة تكتمل بدونها ولا يُقال شيء."""
    if snap["kind"] != "latest" or not src.get("mroot"):
        return []
    want = set(um._load_state(Path(src["mroot"]), files=False).get("dbs")
               or {})
    day = next((s for s in src["snaps"] if s["kind"] == "day"), None)
    if day:
        want |= {rel for rel, _p in _dbs_of(day["data"])}
    low = {h.lower() for h in have}
    return sorted(r for r in want if Path(r).name == MAIN_DB
                  and r.lower() not in low)


def _unreadable(p):
    """الملف نفسه لا يُقرأ كاملاً من الفلاشة؟ (لا خطأٌ على هذا الجهاز)."""
    try:
        n = 0
        with open(p, "rb") as f:
            while True:
                b = f.read(1 << 20)
                if not b:
                    return n != os.stat(p).st_size
                n += len(b)
    except OSError:
        return True


def _alive(snap):
    """الفلاشة ما زالت موصولةً وتُقرأ؟ وإلا فالخطأ نزعٌ لا ملفٌّ تالف."""
    try:
        for _rel, p in _dbs_of(snap["data"]):
            with open(p, "rb") as f:
                return bool(f.read(16)) or True
    except OSError:
        pass
    return False


def _read_main(src, snap, rel, p, dst):
    """القاعدة من الفلاشة مفحوصةً. تالفة أو مفقودة: مما كُتب كاملاً ونُزعت
    الفلاشة قبل تسميته — وإلا يُسمّى اليوم الذي تُؤخذ منه، ولا يُسكت عنها."""
    try:
        um.read_db(p, dst)
        _check_tables(dst, rel)
        return
    except (sqlite3.DatabaseError, um.MirrorError, OSError) as e:
        if isinstance(e, OSError) and (_full(e) or not _alive(snap)):
            raise
    tmp = Path(str(p) + ".mirror-tmp")
    if tmp.is_file():
        try:
            um.read_db(tmp, dst)
            _check_tables(dst, rel)
            return
        except (sqlite3.DatabaseError, um.MirrorError, OSError) as e:
            if isinstance(e, OSError) and _full(e):
                raise
    day = next((s["title"] for s in src.get("snaps") or []
                if s["kind"] != "latest" and s["key"] != snap["key"]
                and (Path(s["data"]) / rel).is_file()), "")
    raise RestoreError(
        f"القاعدة {rel} على الفلاشة "
        + ("تالفة" if Path(p).is_file() else "غير موجودة أو تالفة")
        + " — اختر نسخة يومٍ سابق من القائمة"
        + (f" («{day}»)" if day else "")
        + ". لم يتغيّر شيء في بياناتك ولا على الفلاشة.")


def _read_file(snap, rel, p, dst, size):
    """ملفٌّ غير القواعد (صورة، إعداد) — False إن كان تالفاً على الفلاشة.

    صورةٌ واحدة لا تُقرأ كانت توقف الاستعادة كلها. والنزع يوقفها كما كان."""
    for again in (True, False):
        try:
            um._put(p, dst)
            if os.stat(dst).st_size != size:
                raise OSError(f"نقصٌ في نسخ {rel}")
            return True
        except OSError as e:
            if _full(e):
                raise
            if again:
                time.sleep(0.2)
                continue
            if not _alive(snap) or not _unreadable(p):
                raise
    try:
        dst.unlink()
    except OSError:
        pass
    return False


def _full(e):
    return getattr(e, "errno", None) == 28 or \
        getattr(e, "winerror", None) in (39, 112)


def _check_tables(path, rel):
    con = sqlite3.connect(str(path))
    try:
        miss = [t for t in NEED_TABLES if not _has(con, t)]
    finally:
        con.close()
    if miss:
        raise RestoreError(f"الملف {rel} ليس قاعدة هذا البرنامج")


def _same_here(dst, sig, flash_sig):
    """الملف نفسه موجودٌ على هذا الجهاز؟ (حجمٌ ووقت)."""
    here = um._sig(dst)
    if here is None:
        return False
    if sig:
        return here[0] == sig[0] and abs(here[1] - sig[1]) < 2e6
    return here[0] == flash_sig[0] and um._same_written(here, flash_sig)


def _merge_auth(mine, theirs):
    """ذاكرة الدخول: الأحدث لكل مستخدم — فلا يفقد هذا الجهاز من دخل عليه."""
    a, b = _json(mine), _json(theirs)
    users = dict(a.get("users") or {})
    for k, v in (b.get("users") or {}).items():
        old = users.get(k) or {}
        if (v.get("cached_at") or 0) >= (old.get("cached_at") or 0):
            users[k] = v
    return json.dumps(dict(a, **dict(b, users=users)), ensure_ascii=False,
                      indent=1).encode("utf-8")


def _write_json(path, d):
    um._put(None, path, keep_time=False,
            data=json.dumps(d, ensure_ascii=False).encode("utf-8"))


def _free_local(base, need, margin=None):
    free = shutil.disk_usage(str(base)).free
    if free - need < (MARGIN if margin is None else margin):
        raise RestoreError(
            f"المساحة على هذا الجهاز لا تكفي — يلزم {need / 1048576:,.0f} م.ب "
            f"والمتاح {free / 1048576:,.0f} م.ب")


def prepare(src, snap, adopt=True, on_progress=None):
    """يجهّز الاستعادة على هذا الجهاز ويفحصها كاملة — ولا يمسّ بياناته.

    يُعيد ملخّصها. وتُركَّب أول التشغيل التالي (`apply_pending`)."""
    if um.running_from_mirror():
        raise RestoreError("البرنامج مفتوحٌ من الفلاشة نفسها — افتحه من هذا "
                           "الجهاز ثم استعد")
    if not _BUSY.acquire(blocking=False):
        raise RestoreError("استعادةٌ أخرى جارية الآن")
    try:
        out = _prepare(src, snap, adopt, on_progress or (lambda p, t: None))
        if src.get("kind") == "file":    # جُهّزت كلها هنا: لا يبقى منها مؤقت
            _close_file(src)
        return out
    except sqlite3.DatabaseError as e:
        raise RestoreError(f"تعذّرت قراءة النسخة: {e}")
    except RestoreError:
        raise
    except um.MirrorError as e:
        raise RestoreError(f"{e} — اختر نسخة يومٍ سابق من القائمة"
                           if "تالفة" in str(e) or "الفحص" in str(e)
                           else str(e))
    except OSError as e:
        if getattr(e, "errno", None) == 28 or \
                getattr(e, "winerror", None) in (39, 112):
            raise RestoreError("امتلأ قرص هذا الجهاز أثناء النسخ — لم يتغيّر "
                               "شيء في بياناتك")
        raise RestoreError("انقطعت قراءة الفلاشة أثناء النسخ — لم يتغيّر شيء "
                           f"في بياناتك. صِلها جيداً وأعد المحاولة. ({e})")
    finally:
        _BUSY.release()


def prepare_backup(path, dst):
    """نسخةٌ من «النسخ الاحتياطية» (5.12.119) تُجهَّز لتحلّ محلّ القاعدة `dst`
    أول التشغيل التالي — بالتركيب نفسه الذي للفلاشة.

    False إن كانت القاعدة خارج مجلد البيانات (فتُسترجع في مكانها)."""
    base = um._base()
    try:
        rel = Path(dst).resolve().relative_to(base.resolve()).as_posix()
    except ValueError:
        return False
    if not _BUSY.acquire(blocking=False):
        raise RestoreError("استعادةٌ أخرى جارية الآن")
    work = None
    try:
        if (_json(base / PLAN).get("from") or {}).get("kind") == "backup":
            cancel()                     # اختار نسخةً أخرى قبل إعادة التشغيل
        size = os.stat(path).st_size
        _free_local(base, 2 * size, margin=20 * 1024 * 1024)
        _drop_unfinished(base)
        work = um._new_name(base / WORK,
                            datetime.now().strftime("%Y%m%d_%H%M%S"))
        new = work / "new" / rel
        new.parent.mkdir(parents=True)
        um.read_db(path, new)
        _check_tables(new, Path(path).name)
        with open(new, "r+b") as f:
            os.fsync(f.fileno())
        plan = {"stamp": work.name, "at": time.time(), "items": [rel],
                "dbs": [rel], "stale": [], "settings": [],
                "from": {"kind": "backup"},
                "snap": {"key": Path(path).name, "kind": "backup",
                         "title": "نسخة احتياطية", "when": _mtime(path)},
                "adopt": False, "code": "", "summary": summary(work / "new")}
        _write_json(work / "info.json", plan)
        _write_json(base / PLAN, plan)
        return True
    except BaseException as e:
        if work is not None:
            shutil.rmtree(work, ignore_errors=True)
        if isinstance(e, sqlite3.DatabaseError):
            raise RestoreError(f"تعذّرت قراءة النسخة: {e}")
        if isinstance(e, OSError) and (
                getattr(e, "errno", None) == 28
                or getattr(e, "winerror", None) in (39, 112)):
            raise RestoreError("امتلأ قرص هذا الجهاز — لم يتغيّر شيء في "
                               "بياناتك")
        raise
    finally:
        _BUSY.release()


def _flash_guard(src):
    """قفل الفلاشة أثناء القراءة: لا تُكتب نسخةٌ جديدة ونحن نقرأ القديمة."""
    m = src.get("mroot")
    if not m or src.get("old"):
        return None
    cm = um._usb_lock(Path(m))
    try:
        end = time.monotonic() + 60.0
        while True:
            if cm.__enter__():
                return cm
            cm.__exit__(None, None, None)
            # الانتظار في الخيط الجانبي وحده — لا تتجمّد به الواجهة
            if time.monotonic() > end or \
                    threading.current_thread() is threading.main_thread():
                raise RestoreError("البرنامج يكتب على الفلاشة الآن — أعد "
                                   "المحاولة بعد لحظات")
            time.sleep(0.5)
            cm = um._usb_lock(Path(m))
    except OSError:
        return None                      # فلاشةٌ مقفلة للقراءة فقط: لا كاتب


def _prepare(src, snap, adopt, say):
    v = version_problem(src, snap)
    if v:
        raise RestoreError(
            f"هذه النسخة من إصدارٍ أحدث ({v}) والبرنامج هنا {_here_version()}."
            "\n\nثبّت آخر إصدارٍ من البرنامج على هذا الجهاز أولاً ثم أعد "
            "الاستعادة — فلا يقرأ برنامجٌ قديم بيانات أحدث منه.")
    base = um._base()
    say(0.0, "قراءة محتوى النسخة…")
    _open_file(src)
    guard = _flash_guard(src)
    lost = list(src.get("bad") or [])    # ما تعذّرت قراءته: يُقال ولا يوقف
    try:
        items = _collect(snap, lost)
        if not any(d and Path(r).name == MAIN_DB for r, _p, d in items):
            raise RestoreError("لا توجد بيانات البرنامج في هذا المكان")
        for rel in _missing(src, snap, [i[0] for i in items]):
            items.append((rel, Path(snap["data"]) / rel, True))
        names = (_json(Path(src["mroot"]) / um.FILES_STATE)
                 if src.get("mroot") else {})
        todo, need, same = [], 0, 0
        for rel, p, isdb in items:
            if rel == ".env" and (base / rel).exists():
                continue                 # مفاتيح هذا الجهاز تبقى
            fs = um._sig(p)
            if fs is None and isdb:
                fs = um._sig(str(p) + ".mirror-tmp") or (0, 0)
            if fs is None:
                lost.append(rel)
                continue
            if isdb:
                wal = um._sig(str(p) + "-wal")
                need += 2 * fs[0] + (wal[0] if wal else 0)
                todo.append((rel, p, True, None, fs))
                continue
            rec = names.get(rel) or [None]
            sig = rec[0] if len(rec) > 1 and \
                um._same_written(rec[1], fs) else None
            if rel != AUTH and _same_here(base / rel, sig, fs):
                same += 1
                continue
            need += fs[0]
            todo.append((rel, p, False, sig, fs))
        _free_local(base, need)
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        work = um._new_name(base / WORK, stamp)
        stamp = work.name
        _drop_unfinished(base)
        new = work / "new"
        new.mkdir(parents=True)
        try:
            total = sum(t[4][0] for t in todo) or 1
            done, dbs = 0, []
            for rel, p, isdb, sig, fs in todo:
                say(min(0.95, done / total),
                    "قراءة قاعدة البيانات وفحصها…" if isdb
                    else "نسخ الصور والملفات…")
                dst = new / rel
                dst.parent.mkdir(parents=True, exist_ok=True)
                if isdb:
                    if Path(rel).name == MAIN_DB:
                        _read_main(src, snap, rel, p, dst)
                    else:
                        um.read_db(p, dst)
                    with open(dst, "r+b") as f:
                        os.fsync(f.fileno())
                    dbs.append(rel)
                elif rel == AUTH:
                    um._put(None, dst, keep_time=False,
                            data=_merge_auth(base / rel, p))
                elif not _read_file(snap, rel, p, dst, fs[0]):
                    lost.append(rel)
                elif sig:                # وقت الملف الأصلي على جهازه الأول
                    os.utime(dst, ns=(sig[1], sig[1]))
                done += fs[0]
            code_v = _stage_code(snap, base, say)
            udir_files = _stage_settings(src, work, snap)
            now = summary(new)
        except BaseException:
            shutil.rmtree(work, ignore_errors=True)
            raise
        plan = {"stamp": stamp, "at": time.time(),
                "items": [t[0] for t in todo if t[0] not in lost],
                "dbs": dbs, "lost": lost[:500],
                "stale": _stale(base, dbs), "settings": udir_files,
                "from": {k: src.get(k) for k in
                         ("kind", "id", "prev", "root", "drive", "pc",
                          "last_ok", "factory", "relink")},
                "snap": {k: snap[k] for k in ("key", "kind", "title", "when")},
                "adopt": bool(adopt and can_continue(src)),
                "code": code_v, "summary": now}
        _write_json(work / "info.json", plan)
        _write_json(base / PLAN, plan)   # آخرَ شيء: لا خطةَ بلا نسخةٍ كاملة
    finally:
        if guard is not None:
            guard.__exit__(None, None, None)
    say(1.0, "اكتمل التحضير")
    return dict(plan, same=same, copied=len(todo))


def _stale(base, dbs):
    """قواعد سنواتٍ لهذا المصنع على الجهاز وليست في النسخة: لو بقيت لاختلطت
    سنةٌ من هنا ببياناتٍ من هناك — تُنقل جانباً مع القائم."""
    scopes = {r.split("/")[2] for r in dbs if r.startswith("data/tenants/")}
    have, out = set(dbs), []
    for rel, _p in _dbs_of(base):
        parts = rel.split("/")
        tenant = parts[2] if parts[1] == "tenants" else None
        if rel in have:
            continue
        if tenant in scopes or (tenant is None and "years" in parts
                                and f"data/{MAIN_DB}" in have):
            out.append(rel)
    return out


def _stage_code(snap, base, say):
    """نسخة الـexe: الكود المحدَّث على الفلاشة إن كان أحدث — يُفحص داخل هذا
    البرنامج ثم يُفعَّل أول التشغيل التالي كأي تحديث."""
    if not _frozen():
        return ""
    code, v = _code_source(snap)
    if code is None:
        return ""
    import code_overlay

    from services import updater
    new = base / (code_overlay.DIRNAME + ".new")
    if (new / code_overlay.READY).exists() and \
            _vt(code_overlay.read_version(new)) >= _vt(v):
        return v                         # تحديثٌ أحدث ينتظر التفعيل أصلاً
    say(0.96, "تجهيز إصدار البرنامج نفسه…")
    if new.exists():
        shutil.rmtree(new, ignore_errors=True)
    shutil.copytree(code, new, ignore=shutil.ignore_patterns(
        "__pycache__", code_overlay.MARK, code_overlay.READY))
    ok, detail = updater._verify_frozen(new)
    if not ok:
        shutil.rmtree(new, ignore_errors=True)
        raise RestoreError(
            f"النسخة من الإصدار {v} وهو يحتاج ملف برنامجٍ أحدث من المثبَّت "
            "هنا — ثبّت آخر إصدارٍ من البرنامج على هذا الجهاز ثم أعد "
            f"الاستعادة.\n{detail[-200:]}")
    from core import safefile
    safefile.flush_tree(new)
    safefile.write_text(new / code_overlay.READY, "restore")
    return v


def _cloud_files(mroot, data=None):
    """كل موضعٍ في النسخة قد يُكتب فيه رابط السحابة — الأوثق أولاً."""
    import app_config
    out = []
    if mroot:
        m = Path(mroot)
        out += [m / "Settings" / um.SETTINGS_FILES[0]]
        out += app_config.data_files(m / "Data")
        out += [m / "Program" / ".env", m / "Program" / "_internal" / ".env"]
    if data:
        out += app_config.data_files(data)
        out.append(Path(data).parent / "Settings" / um.SETTINGS_FILES[0])
    return out


def cloud_from_drives():
    """5.12.126: (الرابط، المفتاح العام) من فلاشةٍ موصولة — لجهازٍ استُعيدت
    بياناته ولم يعرف السحابة. ("", "") إن لم يوجد."""
    import app_config
    with um._quiet_errors():
        try:
            for r in um._drive_roots():
                for m in sorted(Path(r).glob(um.ROOT_NAME + "*")):
                    got = app_config.public_from(*_cloud_files(m))
                    if got[0]:
                        return got
        except Exception:
            pass
    return "", ""


def _stage_settings(src, work, snap=None):
    """إعدادات الاتصال العامة — تُركَّب إن لم تكن على هذا الجهاز.

    5.12.126: نسخةٌ بلا `cloud_public.env` (أو مجلد «Data» منسوخٌ وحده) كانت
    تُستعاد كاملةً ثم يُرفض الدخول: «إعدادات السحابة غير مكتملة». يُؤخذ
    الرابط الآن من أي موضعٍ آخر في النسخة يحمله."""
    out = _copy_settings(src, work)
    try:
        import app_config
        name = um.SETTINGS_FILES[0]
        have = work / "settings" / name
        if not app_config.public_from(have)[0]:
            url, key = app_config.public_from(
                *_cloud_files(src.get("mroot"), (snap or {}).get("data")))
            if url:
                um._put(None, have, keep_time=False,
                        data=app_config.public_text(url, key).encode("utf-8"))
                if name not in out:
                    out.append(name)
    except Exception:                            # noqa: BLE001
        pass
    return out


def _copy_settings(src, work):
    out = []
    if not src.get("mroot"):
        return out
    for name in um.SETTINGS_FILES:
        p = Path(src["mroot"]) / "Settings" / name
        try:
            if p.is_file():
                um._put(p, work / "settings" / name)
                out.append(name)
        except OSError:
            pass
    return out


def _drop_unfinished(base):
    """بقايا تحضيرٍ لم يكتمل (نسخٌ مما على الفلاشة، لا بيانات هذا الجهاز)."""
    if (base / PLAN).exists():
        raise RestoreError("استعادةٌ جاهزة تنتظر — أغلق البرنامج وافتحه")
    try:
        for d in (base / WORK).iterdir():
            if (d / "new").exists() and not (d / "old").exists():
                shutil.rmtree(d, ignore_errors=True)
    except OSError:
        pass


def cancel():
    """يلغي استعادةً جُهّزت ولم تُركَّب بعد."""
    base = um._base()
    plan = _json(base / PLAN)
    try:
        (base / PLAN).unlink()
    except OSError:
        return False
    if plan.get("stamp"):
        shutil.rmtree(base / WORK / plan["stamp"], ignore_errors=True)
    return True


# ══════════════════════════ التركيب عند الإقلاع ══════════════════════════

def _move(a, b, tries=12):
    """نقلٌ مع محاولات — برنامج حمايةٍ قد يمسك ملفاً لحظة."""
    b = Path(b)
    b.parent.mkdir(parents=True, exist_ok=True)
    for i in range(tries):
        try:
            os.replace(a, b)
            return
        except PermissionError:
            if i == tries - 1:
                raise
            time.sleep(0.15 * (i + 1))


def _put_aside(base, old, rel, log):
    """القائم ينتقل جانباً مع ملفات قاعدته المفتوحة — ولا يُكتب فوق ما نُقل."""
    for e in ("",) + SIDE:
        cur, keep = Path(str(base / rel) + e), Path(str(old / rel) + e)
        if cur.exists():
            if keep.exists():            # نُقل قبل انقطاعٍ سابق
                keep = um._new_name(keep.parent, keep.name + ".again")
            _move(cur, keep)
            log.append((keep, cur))


def _swap(base, work, plan):
    """يُكمل من حيث توقّف: ما انتقل من `new` صار في مكانه."""
    new, old, log = work / "new", work / "old", []
    old.mkdir(parents=True, exist_ok=True)
    try:
        for rel in plan.get("stale") or []:
            _put_aside(base, old, rel, log)
        for rel in plan["items"]:
            src, dst = new / rel, base / rel
            if not src.exists():
                if dst.exists():
                    continue
                raise OSError(f"ملفٌّ ناقص في النسخة المجهَّزة: {rel}")
            _put_aside(base, old, rel, log)
            _move(src, dst)
            log.append((dst, src))
    except BaseException:
        for a, b in reversed(log):       # يعود كل شيء كما كان
            _move(a, b)
        raise


def apply_pending(on_text=None):
    """يُستدعى أول الإقلاع وهذه هي النسخة الوحيدة المفتوحة وقبل فتح أي
    قاعدة: يركّب استعادةً جُهّزت. لا يفعل شيئاً إن لم توجد.

    يُعيد None، أو {"ok": …}. ويرفع خطأً فقط إن بقيت البيانات بين الحالين
    (نادر): تُكمَل في التشغيل التالي ولا يُفتح البرنامج عليها."""
    base = um._base()
    pf = base / PLAN
    if not pf.exists():
        return None
    plan = _json(pf)
    stamp = plan.get("stamp")
    work = base / WORK / str(stamp or "?")
    if not stamp or not plan.get("items") or not (work / "new").is_dir():
        try:
            pf.unlink()
        except OSError:
            pass
        return None
    if on_text:
        on_text("جارٍ تركيب البيانات المستعادة…")
    before = um.targets()
    out = {"at": time.time(), "snap": plan.get("snap") or {},
           "from": plan.get("from") or {}, "summary": plan.get("summary") or {},
           "stamp": stamp, "lost": plan.get("lost") or []}
    try:
        _swap(base, work, plan)
    except Exception as e:                       # noqa: BLE001
        if not _whole(base, plan, work):
            raise RestoreError("توقّف تركيب البيانات قبل أن يكتمل — أعد تشغيل "
                               f"الجهاز ثم افتح البرنامج ليُكمل. ({e})")
        out.update(ok=False, why=f"{type(e).__name__}: {e}"[:300])
        pf.unlink()
        shutil.rmtree(work, ignore_errors=True)
        _write_json(base / DONE, out)
        return out
    out["ok"] = True
    try:
        inf = _json(work / "info.json")
        inf["targets_before"] = before   # للتراجع: تعود القائمة كما كانت
        _write_json(work / "info.json", inf)
    except OSError:
        pass
    try:
        _follow(plan, before)
    except Exception as e:                       # noqa: BLE001
        out["note"] = str(e)[:200]
    _settings(work, plan)
    _write_json(base / DONE, out)
    pf.unlink()
    shutil.rmtree(work / "new", ignore_errors=True)
    shutil.rmtree(work / "settings", ignore_errors=True)
    _prune(base)
    return out


def _whole(base, plan, work):
    """بعد التراجع: كل القواعد المجهَّزة عادت إلى مجلدها، والقائم في مكانه؟"""
    new, old = work / "new", work / "old"
    try:
        for rel in plan["items"]:
            if not (new / rel).exists():
                return False
        for rel in list(plan["items"]) + list(plan.get("stale") or []):
            if (old / rel).exists():
                return False
    except OSError:
        return False
    return True


def _follow(plan, before):
    """من يكتب على الفلاشة بعد الآن؟ هذا الجهاز (`adopt`) — أو يُتذكَّر أنه
    استعاد منها، فإن فعّلها لاحقاً أكمل عليها بلا نسخةٍ ثانية."""
    src, snap = plan.get("from") or {}, plan.get("snap") or {}
    fid = src.get("id")
    latest = bool(fid) and snap.get("kind") == "latest"
    if src.get("kind") == "local":
        # تراجعٌ عن استعادة: ما لم يُكمَل عليه بعد من الفلاشات يعود كما كان
        inf = _json(um._base() / WORK / str(snap.get("key")) / "info.json")
        if any(t.get("adopt") for t in before) \
                and isinstance(inf.get("targets_before"), list):
            before = inf["targets_before"]
    # محتوى هذا الجهاز تبدّل: ما سيُكتب على الفلاشات ليس امتداداً لما عليها
    # (`cut`) إلا التي استُعيد آخرُ ما فيها
    before = [t if latest and t["id"] == fid else dict(t, cut=True)
              for t in before]
    line = {fid: src.get("last_ok") or 0.0} if latest else {}
    if not plan.get("adopt"):
        um._save_targets(before, lineage=line)
        return
    chain = {fid} | set(src.get("prev") or [])
    t = {"id": fid, "root": src.get("root") or "", "enabled": True,
         "since": datetime.now().isoformat(timespec="seconds"),
         "adopt": True, "adopt_ok": src.get("last_ok") or 0.0}
    if not latest:
        t["cut"] = True
    rest = [x for x in before if x["id"] not in chain]
    at = next((i for i, x in enumerate(before) if x["id"] in chain),
              len(before))
    at = min(at, len(rest))
    um._save_targets(rest[:at] + [t] + rest[at:], lineage=line)


def _settings(work, plan):
    try:
        import app_config
        udir = Path(str(app_config.USER_DIR))
        for name in plan.get("settings") or []:
            s, d = work / "settings" / name, udir / name
            # ملفٌّ موجودٌ بلا رابطٍ ولا مفتاح ليس إعداداً — يُستبدل (5.12.126)
            empty = name == um.SETTINGS_FILES[0] and d.exists() \
                and not app_config.public_from(d)[0]
            if s.is_file() and (empty or not d.exists()):
                udir.mkdir(parents=True, exist_ok=True)
                from core import safefile
                safefile.copy(s, d, times=True)
    except Exception:
        pass
    try:
        import app_config
        app_config.reload()              # يُقرأ الآن لا بعد تشغيلٍ آخر
        app_config.adopt_from_data()
    except Exception:
        pass


def _prune(base):
    """نسخ «قبل الاستعادة»: آخر عشرٍ دائماً، وما زاد يُزال بعد 30 يوماً."""
    try:
        ds = sorted((d for d in (base / WORK).iterdir() if d.is_dir()),
                    reverse=True)
        cut = time.time() - KEEP_OLD_DAYS * 86400
        for d in ds[KEEP_OLD:]:
            at = _json(d / "info.json").get("at") or _mtime(d)
            if at < cut:
                shutil.rmtree(d, ignore_errors=True)
    except OSError:
        pass


def take_result():
    """نتيجة آخر تركيب — تُقرأ مرةً واحدة (في شاشة الدخول)."""
    p = um._base() / DONE
    if not p.exists():
        return None
    d = _json(p)
    try:
        p.unlink()
    except OSError:
        pass
    return d or None


def result_text(d):
    if not d:
        return ""
    if not d.get("ok"):
        return ("لم تكتمل الاستعادة وبياناتك كما كانت لم تتغيّر — أعد المحاولة"
                + (f" ({d.get('why')})" if d.get("why") else ""))
    s, sm = d.get("snap") or {}, d.get("summary") or {}
    n, lost = sm.get("entries") or 0, d.get("lost") or []
    return ("✔ استُعيدت بياناتك" + ("" if lost else " كاملة")
            + (f" — نسخة {um._when(s.get('when'))}" if s.get("when") else "")
            + (f" · {n:,} قيداً" if n else "") + " — سجّل الدخول كالمعتاد"
            + (f"\n⚠ {len(lost)} من الصور أو الملفات تالفٌ "
               + ("في ملف النسخة" if (d.get("from") or {}).get("kind")
                  == "file" else "على الفلاشة") + " فلم "
               f"يُنسخ ({'، '.join(Path(x).name for x in lost[:3])}"
               + ("…" if len(lost) > 3 else "") + ") — والحسابات كلها سليمة"
               if lost else "")
            + ("\nالربط مع هيئة الزكاة لا يُحفظ في نسخة الرابط: اربط هذا الجهاز "
               "برمزٍ جديد من بوابة «فاتورة»" if (d.get("from") or {}).get(
                   "relink") and not _has_zatca_key() else ""))


def _has_zatca_key():
    try:
        return any((um._base() / "data").glob(
            "**/fatoora/egs_production.json"))
    except OSError:
        return False


def _boot_message(text):
    """رسالةٌ قبل ظهور أي نافذة (تعذّرٌ نادر)."""
    try:
        from PyQt5 import QtWidgets
        QtWidgets.QMessageBox.critical(None, "استعادة البيانات", text)
    except Exception:
        pass


def at_boot(show=_boot_message):
    """خطّاف الإقلاع (`single_instance.claim`): True ليُكمل البرنامج."""
    try:
        if not (um._base() / PLAN).exists():
            return True
    except Exception:
        return True
    from services import crash_guard
    crash_guard.trace("تركيب بياناتٍ مستعادة")
    try:
        r = apply_pending()
    except RestoreError as e:
        crash_guard.trace(f"تعذّر التركيب: {e}")
        show(str(e))
        return False
    except Exception as e:                       # noqa: BLE001
        crash_guard.trace(f"خطأ في التركيب: {type(e).__name__}: {e}")
        show(f"تعذّر تركيب البيانات المستعادة: {e}\n\nأعد تشغيل الجهاز ثم "
             "افتح البرنامج.")
        return False
    crash_guard.trace("رُكّبت" if (r or {}).get("ok") else "لم تُركَّب")
    if (r or {}).get("ok"):
        try:
            # هوية المصنع وشعاره من البيانات الجديدة قبل ظهور البوابة
            from services import branding
            branding.apply_cached()
        except Exception:
            pass
    return True
