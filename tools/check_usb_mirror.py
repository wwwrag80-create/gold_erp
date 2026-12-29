"""نسخة الفلاشة التلقائية (5.12.37) — فحصٌ شامل بلا فلاشة حقيقية.

    python3 tools/check_usb_mirror.py

«الفلاشة» هنا مجلدٌ مؤقت يقوم مقام قرصٍ قابل للإزالة. يُفحص:
* النسخة الأولى: القاعدة الحقيقية للبرنامج (كل جدول بعدد صفوفه)، والصور،
  والبرنامج، والمشغّل، و«اقرأني»، وإعدادات الاتصال العامة فقط.
* البرنامج يكتب **أثناء** النسخ: كل نسخةٍ على الفلاشة سليمة ومتّسقة.
* نزع الفلاشة **أثناء** الكتابة: النسخة السابقة سليمة، ولا ملف نصف مكتوب،
  ويعود النسخ تلقائياً بعد إعادتها.
* تغيّر حرف القرص: تُعرف الفلاشة بهويتها.
* فُتحت على جهاز آخر (المشغّل، أو قاعدة مفتوحة، أو ملفٌّ تغيّر): يتوقف ولا
  يكتب فوقها؛ والاستئناف يحفظ نسختها كاملةً في History.
* البرنامج المفتوح من الفلاشة لا ينسخ إلى نفسه.
* الكود يُطابَق تماماً، والبيانات إضافةٌ فقط (لا يُحذف من الفلاشة ما حُذف هنا).
* لا مفاتيح خدمة على الفلاشة، والمساحة الممتلئة، والقفل بين نسختين،
  ونسخة كل يوم وحذف ما زاد على 30 يوماً، والخيط الخلفي، والواجهة.
* المشغّل يفتح البرنامج على بيانات الفلاشة (`main.py --about`).
"""
import json
import os
import pathlib
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
T = pathlib.Path(tempfile.mkdtemp(prefix="usb_mirror_"))
BASE = T / "factory_data"
BASE.mkdir()
os.environ["JADEITE_DATA_DIR"] = str(BASE)
os.environ["GOLD_ERP_DATA_DIR"] = str(BASE)
os.environ["APPDATA"] = str(T / "appdata")
HOME_USER = T / "home"
os.environ["HOME"] = str(HOME_USER)

OK, BAD = [], []


def check(name, cond, info=""):
    (OK if cond else BAD).append(name)
    print(("  ✔ " if cond else "  ✘ ") + name + ("" if cond else f"  [{info}]"))
    return cond


import config  # noqa: E402

DBP = BASE / "data" / "gold_erp.db"
config.DB_PATH = DBP
from database.database import (create_tables, db, migrate_schema,  # noqa: E402
                               run_migrations_files)
from database.seed import seed_initial_data  # noqa: E402

DBP.parent.mkdir(parents=True, exist_ok=True)
create_tables()
try:
    migrate_schema()
    run_migrations_files()
except Exception:
    pass
try:
    seed_initial_data()
except Exception as e:
    print("seed:", e)

from services import usb_mirror as um  # noqa: E402

PROG = T / "Program"
(PROG / "_internal" / "PyQt5").mkdir(parents=True)
(PROG / "gold_erp.exe").write_bytes(b"MZ" + b"\0" * 4000)
(PROG / "_internal" / "python311.dll").write_bytes(b"d" * 3000)
(PROG / "_internal" / "PyQt5" / "Qt5Core.dll").write_bytes(b"q" * 5000)
um.PROGRAM_DIR = str(PROG)
um.PROG_RESCAN = 0.0             # الفحص يغيّر ملفات البرنامج أثناء التشغيل

USB = T / "usbI"
USB.mkdir()
ROOTS = [USB]
um._drive_roots = lambda: list(ROOTS)


def mv(a, b):
    """نقل مجلد «الفلاشة» — ويندوز يرفضه لحظةَ يكون ملفٌّ فيه مفتوحاً."""
    for _ in range(50):
        try:
            os.replace(a, b)
            return
        except PermissionError:
            time.sleep(0.2)
    os.replace(a, b)


def tables(path):
    c = sqlite3.connect(str(path))
    try:
        names = [r[0] for r in c.execute(
            "SELECT name FROM sqlite_master WHERE type='table' "
            "AND name NOT LIKE 'sqlite_%' ORDER BY name")]
        return {n: c.execute(f'SELECT COUNT(*) FROM "{n}"').fetchone()[0]
                for n in names}
    finally:
        c.close()


def quick(path):
    c = sqlite3.connect(str(path))
    try:
        return c.execute("PRAGMA quick_check").fetchone()[0]
    finally:
        c.close()


def write_rows(n, tag="x"):
    with db() as conn:
        conn.execute("CREATE TABLE IF NOT EXISTS mirror_probe "
                     "(id INTEGER PRIMARY KEY, tag TEXT, blob TEXT)")
        conn.executemany("INSERT INTO mirror_probe (tag, blob) VALUES (?, ?)",
                         [(tag, "y" * 200) for _ in range(n)])


def probe_count(path):
    c = sqlite3.connect(str(path))
    try:
        return c.execute("SELECT COUNT(*) FROM mirror_probe").fetchone()[0]
    except sqlite3.OperationalError:
        return 0
    finally:
        c.close()


# ملفاتٌ أخرى في مجلد البيانات كما على جهاز المصنع
(BASE / "data" / "images").mkdir(parents=True, exist_ok=True)
(BASE / "data" / "images" / "set_A1.jpg").write_bytes(b"\xff\xd8" + b"i" * 9000)
(BASE / "data" / "tenant.json").write_text(json.dumps(
    {"tenant_id": "F-TEST", "cloud_url": "https://example.supabase.co",
     "cloud_key": "sb_publishable_x"}), encoding="utf-8")
(BASE / "data" / "auth_cache.json").write_text("{}", encoding="utf-8")
(BASE / "app_code" / "services").mkdir(parents=True)
(BASE / "app_code" / "core").mkdir(parents=True)
(BASE / "app_code" / "core" / "config.py").write_text(
    'APP_VERSION = "9.9.9"\n', encoding="utf-8")
(BASE / "app_code" / "services" / "old_mod.py").write_text("x=1\n",
                                                            encoding="utf-8")
(BASE / "app_code" / ".boot_pending").write_text("1", encoding="utf-8")
(BASE / "app_code" / "__pycache__").mkdir()
(BASE / "app_code" / "__pycache__" / "c.pyc").write_bytes(b"pyc")
(BASE / ".env").write_text("SUPABASE_URL=https://example.supabase.co\n"
                           "SUPABASE_SERVICE_KEY=sb_secret_TOPSECRET\n"
                           "SUPABASE_PUBLISHABLE_KEY=sb_publishable_x\n",
                           encoding="utf-8")
import app_config  # noqa: E402

UD = pathlib.Path(str(app_config.USER_DIR))
UD.mkdir(parents=True, exist_ok=True)
(UD / "cloud_public.env").write_text("SUPABASE_URL=https://example.supabase.co"
                                     "\n", encoding="utf-8")
(UD / "publish.key").write_text('{"url":"u","key":"sb_secret_NOPE"}',
                                encoding="utf-8")
write_rows(50, "start")

print("── 1) لا إعداد بعد")
check("بلا اختيار فلاشة: الحالة «فعّل نسخة الفلاشة»",
      um.describe()[1] == "off" and "فعّل" in um.describe()[0], um.describe())
check("sync_now بلا إعداد: لا شيء", um.sync_now(1.0) is None)

print("── 2) النسخة الأولى")
r = um.configure(str(USB), factory="مصنع الفحص")
M = USB / um.ROOT_NAME
res = um.sync_once()
check("أول مرور: القاعدة + الملفات + البرنامج", res.get("dbs") == 1
      and res.get("files", 0) >= 5 and res.get("program") == 3, res)
UDB = M / "Data" / "data" / "gold_erp.db"
check("القاعدة على الفلاشة سليمة (quick_check)", quick(UDB) == "ok")
src_t, usb_t = tables(DBP), tables(UDB)
check(f"كل الجداول ({len(src_t)}) بعدد صفوفها نفسه", src_t == usb_t
      and len(src_t) > 20, (len(src_t), len(usb_t)))
check("الصور والإعدادات وذاكرة الدخول", (M / "Data/data/images/set_A1.jpg")
      .read_bytes() == (BASE / "data/images/set_A1.jpg").read_bytes()
      and (M / "Data/data/tenant.json").exists()
      and (M / "Data/data/auth_cache.json").exists())
check("التحديث المثبَّت (app_code) منسوخ — بلا .boot_pending ولا __pycache__",
      (M / "Data/app_code/core/config.py").exists()
      and not (M / "Data/app_code/.boot_pending").exists()
      and not (M / "Data/app_code/__pycache__").exists())
check("لا ملفات -wal/-shm على الفلاشة",
      not list((M / "Data").rglob("*-wal"))
      and not list((M / "Data").rglob("*-shm")))
envu = (M / "Data" / ".env").read_text(encoding="utf-8")
check(".env على الفلاشة بلا مفتاح الخدمة", "SECRET" not in envu
      and "SERVICE" not in envu and "SUPABASE_URL" in envu, envu)
check("Settings: إعدادات الاتصال العامة فقط (لا publish.key)",
      (M / "Settings/cloud_public.env").exists()
      and not (M / "Settings/publish.key").exists()
      and not list(M.rglob("publish.key")))
check("البرنامج كاملاً على الفلاشة", (M / "Program/gold_erp.exe").read_bytes()
      == (PROG / "gold_erp.exe").read_bytes()
      and (M / "Program/_internal/PyQt5/Qt5Core.dll").exists())
L = USB / um.LAUNCHER
lt = L.read_bytes()
check("المشغّل على جذر الفلاشة: لاتيني، CRLF، بيانات الفلاشة، علامة الفتح",
      lt.isascii() and b"\r\n" in lt and b"\n" not in lt.replace(b"\r\n", b"")
      and b'set "JADEITE_DATA_DIR=%ROOT%\\Data"' in lt
      and b'set "ROOT=%~dp0TreeSoft_Mirror"' in lt
      and b'> "%ROOT%\\OPENED_FROM_FLASH.txt" echo' in lt
      and b'Program\\gold_erp.exe" %*' in lt, lt[:200])
rd = (USB / um.README).read_bytes()
check("«اقرأني» بالعربية (UTF-8 BOM)", rd.startswith(b"\xef\xbb\xbf")
      and "افتح نظام الذهب من الفلاشة" in rd.decode("utf-8-sig"))
check("نسخة اليوم في History", list((M / "History").glob("*/Data/data/gold_erp.db")))
check("الحالة: ✓ مع حرف القرص", um.status()["state"] == "ok"
      and um.describe()[1] == "ok")
res2 = um.sync_once()
check("مرورٌ بلا تغيير: لا يُكتب شيء", res2 == {"dbs": 0, "files": 0,
                                                 "program": 0,
                                                 "target": str(M)}, res2)

print("── 3) ما يُدخل يصل الفلاشة")
write_rows(25, "after")
fs0 = (M / um.FILES_STATE).stat().st_mtime_ns
time.sleep(0.05)
res3 = um.sync_once()
check("فاتورةٌ جديدة: القاعدة وحدها تُنسخ", res3["dbs"] == 1
      and res3["files"] == 0, res3)
check("الصفوف الجديدة على الفلاشة", probe_count(UDB) == 75, probe_count(UDB))
check("حفظٌ عادي لا يعيد كتابة سجلّ الملفات على الفلاشة (أقل استهلاكاً لها)",
      (M / um.FILES_STATE).stat().st_mtime_ns == fs0)

print("── 4) البرنامج يكتب أثناء النسخ")
stop = threading.Event()
wrote = [0]


def writer():
    c = sqlite3.connect(str(DBP), timeout=30)
    while not stop.is_set():
        c.execute("INSERT INTO mirror_probe (tag, blob) VALUES ('w', ?)",
                  ("z" * 500,))
        c.commit()
        wrote[0] += 1
    c.close()


th = threading.Thread(target=writer)
th.start()
counts, sane = [], True
for _ in range(6):
    um.sync_once()
    sane = sane and quick(UDB) == "ok"
    counts.append(probe_count(UDB))
stop.set()
th.join()
check(f"6 نسخ أثناء كتابةٍ متواصلة ({wrote[0]} صفاً): كلها سليمة ومتزايدة",
      sane and counts == sorted(counts) and counts[-1] > 75 and wrote[0] > 10,
      (counts, wrote))
um.sync_once()
check("بعد توقف الكتابة: الفلاشة = الجهاز", probe_count(UDB) == probe_count(DBP),
      (probe_count(UDB), probe_count(DBP)))

print("── 5) نُزعت الفلاشة أثناء الكتابة")
before = probe_count(UDB)
write_rows(10, "cut")
real_copy = shutil.copyfileobj


def cut(fi, fo, n=0):
    fo.write(fi.read(4096))
    raise OSError(5, "device removed")


um.shutil.copyfileobj = cut
try:
    um.sync_once()
    cut_err = ""
except OSError as e:
    cut_err = str(e)
um.shutil.copyfileobj = real_copy
check("الانقطاع يُبلَّغ", "removed" in cut_err, cut_err)
check("النسخة السابقة على الفلاشة سليمة كما هي (لا نصف ملف)",
      quick(UDB) == "ok" and probe_count(UDB) == before)
check("لا ملفات مؤقتة باقية", not list(M.rglob("*.mirror-tmp")))
um.sync_once()
check("بعد عودتها: يكتمل النسخ", probe_count(UDB) == probe_count(DBP))

print("── 6) الفلاشة غير موصولة ثم بحرفٍ آخر")
ROOTS.clear()
USB2 = T / "usbK"
mv(USB, USB2)
r6 = um.sync_once()
check("غير موصولة: «غير موصولة» ولا خطأ", r6 == {"skipped": "missing"}
      and um.status()["state"] == "missing"
      and "غير موصولة" in um.describe()[0], (r6, um.describe()))
write_rows(5, "away")
ROOTS.append(USB2)
r7 = um.sync_once()
check("وُصلت بحرفٍ آخر: تُعرف بهويتها ويُكمَل النسخ",
      r7.get("dbs") == 1 and um.load_config()["root"] == str(USB2)
      and probe_count(USB2 / um.ROOT_NAME / "Data/data/gold_erp.db")
      == probe_count(DBP), r7)
USB, M = USB2, USB2 / um.ROOT_NAME
UDB = M / "Data" / "data" / "gold_erp.db"

print("── 7) الكود مطابق والبيانات إضافةٌ فقط")
(BASE / "app_code" / "services" / "old_mod.py").unlink()
(BASE / "app_code.new").mkdir()
(BASE / "app_code.new" / ".ready").write_text("1", encoding="utf-8")
um.sync_once()
check("app_code.new يصل الفلاشة", (M / "Data/app_code.new/.ready").exists())
shutil.rmtree(BASE / "app_code.new")
(BASE / "data/images/set_A1.jpg").unlink()
um.sync_once()
check("ملف كودٍ حُذف هنا يُحذف من الفلاشة",
      not (M / "Data/app_code/services/old_mod.py").exists())
check("app_code.new المنتهي يُحذف من الفلاشة (لا يُبدَّل كودٌ قديم)",
      not (M / "Data/app_code.new").exists())
check("صورةٌ حُذفت هنا تبقى على الفلاشة (لا يضيع شيء)",
      (M / "Data/data/images/set_A1.jpg").exists())
(BASE / "data/images/set_A1.jpg").write_bytes(b"\xff\xd8" + b"i" * 9000)

print("── 8) البرنامج: ما تغيّر فقط")
(PROG / "_internal" / "python311.dll").write_bytes(b"e" * 3100)
(PROG / "_internal" / "PyQt5" / "Qt5Core.dll").unlink()
r8 = um.sync_once()
check("ملفٌّ تغيّر يُنسخ وحده، والمحذوف يُحذف", r8["program"] == 1
      and (M / "Program/_internal/python311.dll").read_bytes() == b"e" * 3100
      and not (M / "Program/_internal/PyQt5/Qt5Core.dll").exists(), r8)

print("── 9) فُتحت الفلاشة على جهاز آخر")
(M / um.OPENED).write_text("OTHER-PC 01/01/2027", encoding="utf-8")
write_rows(3, "factory")
try:
    um.sync_once()
    dv = ""
except um.Diverged as e:
    dv = str(e)
check("المشغّل استُعمل: يتوقف ولا يكتب", "جهاز آخر" in dv
      and um.status()["state"] == "diverged" and probe_count(UDB) <
      probe_count(DBP), dv)
check("الحالة حمراء «استُعملت على جهاز آخر»", um.describe()[1] == "bad"
      and "جهاز آخر" in um.describe()[0])
check("سجلّ الفلاشة يذكر التوقف", "STOPPED" in (M / um.LOG_NAME).read_text(
    encoding="utf-8"))
# أُدخل على الجهاز الآخر
c = sqlite3.connect(str(UDB))
c.execute("INSERT INTO mirror_probe (tag, blob) VALUES ('other-pc', 'x')")
c.commit()
c.close()
other_rows = probe_count(UDB)
aside = um.resume_after_use_elsewhere()
saved = pathlib.Path(aside) / "Data/data/gold_erp.db"
check("الاستئناف: نسخة الفلاشة (بما أُدخل هناك) محفوظة كاملةً في History",
      saved.exists() and probe_count(saved) == other_rows
      and (pathlib.Path(aside) / um.OPENED).exists(), aside)
um.sync_once()
check("ثم نسخةٌ جديدة من هذا الجهاز", probe_count(UDB) == probe_count(DBP)
      and um.status()["state"] == "ok")
# قاعدة مفتوحة على الفلاشة (-wal)
pathlib.Path(str(UDB) + "-wal").write_bytes(b"")
try:
    um.sync_once()
    dv2 = ""
except um.Diverged as e:
    dv2 = str(e)
check("قاعدة مفتوحة على الفلاشة (-wal): يتوقف", "مفتوحة" in dv2, dv2)
pathlib.Path(str(UDB) + "-wal").unlink()
# قاعدة تغيّرت بعد آخر نسخ (فُتحت وأُغلقت هناك)
with open(UDB, "ab") as f:
    f.write(b"\0" * 4096)
try:
    um.sync_once()
    dv3 = ""
except um.Diverged as e:
    dv3 = str(e)
check("قاعدة تغيّرت على الفلاشة بعد آخر نسخ: يتوقف", "تغيّرت" in dv3, dv3)
um.resume_after_use_elsewhere()
um.sync_once()
check("الاستئناف بعدها يعيد التطابق", probe_count(UDB) == probe_count(DBP)
      and quick(UDB) == "ok")
UDB.unlink()
(M / "Data/data/tenant.json").unlink()
r9 = um.sync_once()
check("ملفٌّ حُذف من الفلاشة (لا شيء فيه يُحمى): يُكتب من جديد بلا توقف",
      r9.get("dbs") == 1 and probe_count(UDB) == probe_count(DBP)
      and (M / "Data/data/tenant.json").exists(), r9)

print("── 10) البرنامج المفتوح من الفلاشة لا ينسخ إلى نفسه")
check("running_from_mirror: بيانات الفلاشة", um.running_from_mirror(M / "Data")
      and not um.running_from_mirror(BASE))
_b = um._base
um._base = lambda: M / "Data"
check("المرور من نسخة الفلاشة: لا شيء + «تعمل من نسخة الفلاشة»",
      um.sync_once() == {"skipped": "portable"}
      and "تعمل من نسخة الفلاشة" in um.describe()[0])
um._base = _b

print("── 11) القفل · المساحة")
with um._usb_lock(M) as got:
    check("القفل الأول يُؤخذ", got)
    out = {}

    def other():
        out["r"] = um.sync_once()
    t2 = threading.Thread(target=other)
    t2.start()
    t2.join()
check("نسخةٌ أخرى من البرنامج لا تكتب معاً", out.get("r") == {"skipped": "locked"},
      out)
write_rows(3, "full")
real_du = um.shutil.disk_usage
um.shutil.disk_usage = lambda p: real_du(p)._replace(free=10 * 1024 * 1024)
try:
    um.sync_once()
    sp = ""
except um.NoSpace as e:
    sp = str(e)
um.shutil.disk_usage = real_du
check("الفلاشة ممتلئة: رسالة واضحة ولا ملف ناقص", "ممتلئة" in sp
      and not list(M.rglob("*.mirror-tmp")) and quick(UDB) == "ok"
      and "ممتلئة" in um.describe()[0], sp)
um.sync_once()
check("بعد توفّر المساحة: يكتمل", probe_count(UDB) == probe_count(DBP))

print("── 12) نسخة كل يوم · آخر 30 يوماً")
(M / "History" / "2000-01-01" / "Data").mkdir(parents=True)
real_now = um._now
um._now = lambda: real_now() + 86400 * 2
write_rows(1, "day")
um.sync_once()
um._now = real_now
days = sorted(d.name for d in (M / "History").iterdir() if len(d.name) == 10)
check("نسخة يومٍ جديد", len(days) >= 2, days)
check("ما زاد على 30 يوماً يُحذف — ونسخ «جهاز آخر» تبقى",
      "2000-01-01" not in days and list((M / "History").glob(
          "used_on_another_pc_*")), days)

print("── 13) فلاشة عليها نسخة سابقة بهويةٍ أخرى")
USB3 = T / "usbG"
(USB3 / um.ROOT_NAME / "Data").mkdir(parents=True)
(USB3 / um.ROOT_NAME / um.MARKER).write_text('{"id": "someone-else"}',
                                            encoding="utf-8")
(USB3 / um.ROOT_NAME / "Data" / "keep.txt").write_text("old", encoding="utf-8")
ROOTS[:] = [USB3]
r13 = um.configure(str(USB3))
check("تُنقل جانباً كما هي (لا حذف) وتبدأ نسخة جديدة",
      r13["moved"] and (pathlib.Path(r13["moved"]) / "Data/keep.txt").exists()
      and um._read_marker(USB3 / um.ROOT_NAME).get("id") != "someone-else",
      r13)
um.sync_once()
check("ونسختها الجديدة كاملة", quick(USB3 / um.ROOT_NAME /
                                    "Data/data/gold_erp.db") == "ok")
ROOTS[:] = [USB]
um.configure(str(USB))                 # العودة إلى الأولى: هويتها الجديدة
um.sync_once()

print("── 13.5) كل حفظٍ يُرى ولو لم يتغيّر حجم الملف ولا وقته (ويندوز)")
WAL = pathlib.Path(str(DBP) + "-wal")
missed = same = 0
for i in range(40):
    plain = um._sig(WAL)
    write_rows(1, f"tick{i}")
    same += um._sig(WAL) == plain        # ما كان يفوت بالحجم والوقت وحدهما
    um.sync_once()
    missed += probe_count(UDB) != probe_count(DBP)
check(f"40 حفظاً متتابعاً: كلها على الفلاشة (لم يتغيّر وقت الملف في {same})",
      missed == 0, missed)
if WAL.exists():
    st0 = WAL.stat()
    k0 = um._db_sig(DBP)
    for i in range(40):                  # حتى يدور الملف من أوله بحجمٍ ثابت
        write_rows(1, "frozen")
        os.utime(WAL, ns=(st0.st_atime_ns, st0.st_mtime_ns))
        k1 = um._db_sig(DBP)
        if k1 == k0:
            missed += 1
        k0 = k1
    check("ووقتٌ مجمّد: عدّاد القاعدة يكشف كل حفظ", missed == 0, missed)
    k0 = um._db_sig(DBP)
    probe_count(DBP)
    check("والقراءة وحدها ليست تغييراً", um._db_sig(DBP) == k0)
um.sync_once()

print("── 13.7) انقطاعٌ بين كتابة الملف وتسجيل بصمته: ما كتبناه ليس «جهازاً آخر»")
# 5.12.91: كشفه فحص ويندوز — كُتبت القاعدة على الفلاشة ثم انشغل سجلّها (أو
# نُزعت الفلاشة) فبقيت بصمتها القديمة، فتوقف النسخ: «تغيّرت قاعدة على الفلاشة»
NOTE, NEWF = BASE / "data" / "note_137.json", []
NOTE.write_text('{"n": 0}', encoding="utf-8")
um.sync_once()
_rep0, CUT, tries0 = um.os.replace, [-1, 0], um.BUSY_TRIES
um.BUSY_TRIES = 1


def _cut_replace(a, b):
    """ينقطع عند التبديل رقم CUT[0] على الفلاشة — وما بعده في المرور نفسه."""
    if str(b).startswith(str(USB)):
        CUT[1] += 1
        if 0 <= CUT[0] < CUT[1]:
            raise PermissionError(13, "in use")
    return _rep0(a, b)


def _aged(sec=600):
    """كأن آخر نسخٍ كان قبل عشر دقائق (لا قبل لحظة: فرقُ ثانيتين يُتسامح به)."""
    p = M / um.STATE_NAME
    st = json.loads(p.read_text(encoding="utf-8"))
    for rel, rec in st["dbs"].items():
        t = um.os.stat(M / "Data" / rel)
        um.os.utime(M / "Data" / rel,
                    ns=(t.st_atime_ns, t.st_mtime_ns - sec * 10 ** 9))
        rec[-1] = um._sig(M / "Data" / rel)
    p.write_text(json.dumps(st), encoding="utf-8")


um.os.replace = _cut_replace
wrong, most, done = [], 0, 0
for twice in (False, True):              # انقطاعٌ واحد · ثم اثنان متتاليان
    for k in range(12):
        _aged()
        write_rows(1, f"cut{k}")
        NOTE.write_text(json.dumps({"n": k, "t": twice, "x": "z" * (k + 9 * twice)}),
                        encoding="utf-8")
        (BASE / "data" / f"new_{twice}_{k}.json").write_text("{}", encoding="utf-8")
        for again in range(1 + twice):
            CUT[:] = [k, 0]
            try:
                um.sync_once()
            except um.Diverged as e:
                wrong.append((twice, k, again, str(e)))
            except PermissionError:
                pass
            most = max(most, CUT[1])
            write_rows(1, f"cut{k}b")
            NOTE.write_text(json.dumps({"n": k, "x": "w" * (40 + k + again)}),
                            encoding="utf-8")
        CUT[:] = [-1, 0]
        try:
            um.sync_once()
        except um.MirrorError as e:
            wrong.append((twice, k, "after", str(e)))
            um.resume_after_use_elsewhere()
            um.sync_once()
        done += (probe_count(UDB) == probe_count(DBP)
                 and (M / "Data/data/note_137.json").read_bytes()
                 == NOTE.read_bytes())
um.os.replace, um.BUSY_TRIES = _rep0, tries0
check("انقطاعٌ عند كل خطوة كتابة، مرةً ومرتين: يُكمل وحده ولا يُظنّ جهازاً آخر",
      not wrong and done == 24 and most >= 4, (most, done, wrong[:4], len(wrong)))
with open(M / "Data/data/note_137.json", "ab") as f:
    f.write(b"  edited elsewhere")
NOTE.write_text('{"n": "last"}', encoding="utf-8")
try:
    um.sync_once()
    got = ""
except um.Diverged as e:
    got = str(e)
check("وملفٌّ عدّله غيرنا فعلاً: يتوقف كما كان", "note_137" in got, got)
um.resume_after_use_elsewhere()
um.sync_once()
CUT_DB = sqlite3.connect(str(UDB))
CUT_DB.execute("INSERT INTO mirror_probe (tag, blob) VALUES ('other-pc', ?)",
               ("q" * 9000,))
CUT_DB.commit()
CUT_DB.close()
for x in ("-wal", "-shm"):
    pathlib.Path(str(UDB) + x).unlink(missing_ok=True)
write_rows(1, "mine")
try:
    um.sync_once()
    got = ""
except um.Diverged as e:
    got = str(e)
check("وقاعدةٌ أُدخل فيها على جهازٍ آخر: يتوقف ولا يكتب فوقها", "قاعدة" in got
      and probe_count(UDB), got)
um.resume_after_use_elsewhere()
um.sync_once()

print("── 14) الخيط الخلفي: يصل الحفظ خلال ثوانٍ")
um.CHECK_EVERY = 0.5
w = um.start_worker()
time.sleep(1.0)
n0 = probe_count(DBP)
write_rows(7, "worker")
deadline = time.time() + 15
while time.time() < deadline and probe_count(UDB) != n0 + 7:
    time.sleep(0.3)
check("حفظٌ في البرنامج ← على الفلاشة خلال ثوانٍ (بلا أي ضغطة)",
      probe_count(UDB) == n0 + 7, (probe_count(UDB), n0 + 7))
ROOTS.clear()
held = T / "held"
mv(USB, held)
deadline = time.time() + 15
while time.time() < deadline and um.status()["state"] != "missing":
    time.sleep(0.3)
check("نُزعت: الحالة «غير موصولة»", um.status()["state"] == "missing",
      um.status())
write_rows(2, "while-away")
mv(held, USB)
ROOTS.append(USB)
deadline = time.time() + 20
while time.time() < deadline and probe_count(UDB) != probe_count(DBP):
    time.sleep(0.3)
check("أُعيدت: يُكمَل تلقائياً ما فات", probe_count(UDB) == probe_count(DBP),
      um.status())
# 5.12.87: برنامج حمايةٍ يمسك ملفاً على الفلاشة (كما يفعل ويندوز)
end = time.time() + 15
while time.time() < end and um.status()["state"] != "ok":
    time.sleep(0.2)
_real_replace, BUSY = um.os.replace, [0, 0]


def _busy_replace(a, b):
    if BUSY[0] > 0 and str(b).startswith(str(USB)):
        BUSY[0] -= 1
        BUSY[1] += 1
        raise PermissionError(13, "in use")
    return _real_replace(a, b)


um.os.replace = _busy_replace
SEEN = set()
BUSY[0] = 3
write_rows(3, "busy-moment")
end = time.time() + 12
while time.time() < end and probe_count(UDB) != probe_count(DBP):
    SEEN.add(um.status()["state"])
    time.sleep(0.1)
check("ملفٌّ مشغول لحظة: يُعاد في المرور نفسه بلا خطأٍ أحمر",
      probe_count(UDB) == probe_count(DBP) and BUSY[1] == 3
      and "error" not in SEEN, (BUSY, SEEN, um.status()))
um.MISSING_EVERY = 1.0
BUSY[:] = [um.BUSY_TRIES, 0]
write_rows(3, "busy-longer")
end = time.time() + 15
while time.time() < end and probe_count(UDB) != probe_count(DBP):
    SEEN.add(um.status()["state"])
    time.sleep(0.1)
check("ومشغولٌ أطول: يُقال، ثم يُعاد خلال ثوانٍ لا نصف دقيقة",
      probe_count(UDB) == probe_count(DBP) and "error" in SEEN,
      (BUSY, SEEN, um.status()))
um.MISSING_EVERY = 5.0
um.os.replace = _real_replace
um.stop_worker()
w.join(5)

print("── 14.5) الإغلاق تحت الضغط: خيطٌ ينسخ وواجهةٌ تقرأ الحال")
STOP_UI, LOST = threading.Event(), []


def _ui():
    while not STOP_UI.is_set():
        um.describe()
        um.targets()


ui_th = threading.Thread(target=_ui, daemon=True)
um.BUSY_READS[0] = 0
ui_th.start()
for i in range(25):
    w = um.start_worker()
    um.kick()
    write_rows(2, f"rush{i}")
    um.update_target(um.targets()[0]["id"], last_ok=None)  # يُكتب الإعداد كل مرة
    write_rows(2, f"rush{i}b")
    time.sleep(0.02 * (i % 6))
    um.stop_worker()                      # بلا انتظار الخيط — كإغلاق البرنامج
    res = um.sync_last()
    if probe_count(UDB) != probe_count(DBP):
        LOST.append((i, res))
    w.join(10)
STOP_UI.set()
ui_th.join(5)
check(f"25 إغلاقاً: لا يضيع حفظ (ملفٌّ كان مشغولاً {um.BUSY_READS[0]} مرة)",
      not LOST, LOST[:3])
check("وقائمة الفلاشات كما هي", len(um.targets()) == 1
      and um.load_config().get("known"), um.load_config())

# 5.12.116: ويندوز يرفض تبديل ملفٍّ مفتوحٍ للقراءة ولو قرأه البرنامج نفسه —
# نحاكيه: كل قراءةٍ تُبقي الملف مفتوحاً لحظة، والتبديل أثناءها يُرفض
from services.fatoora import profile as _pf  # noqa: E402
OPEN, DENIED, _rt0, _rp0 = {}, [], pathlib.Path.read_text, os.replace
_rb0 = pathlib.Path.read_bytes           # `core.safefile` يقرأ بها
_olock = threading.Lock()


def _win_read(self, *a, _real=None, **k):
    n = self.name
    with _olock:
        OPEN[n] = OPEN.get(n, 0) + 1
    try:
        time.sleep(0.004)
        return (_real or _rt0)(self, *a, **k)
    finally:
        with _olock:
            OPEN[n] -= 1


def _win_replace(a, b, *r, **k):
    n = pathlib.Path(b).name
    if OPEN.get(n):
        DENIED.append(n)
        raise PermissionError(13, "Access is denied", str(b))
    return _rp0(a, b, *r, **k)


def _hammer(read):
    while not STOP_UI.is_set():
        read()


STOP_UI.clear()
_pf.save_keys("sandbox", {"n": -1})
readers = [threading.Thread(target=_hammer, args=(f,), daemon=True)
           for f in (um.targets, um.targets, um.targets,
                     lambda: _pf.load_keys("sandbox"),
                     lambda: _pf.load_keys("sandbox"))]
pathlib.Path.read_text, os.replace = _win_read, _win_replace
pathlib.Path.read_bytes = lambda self: _win_read(self, _real=_rb0)
for t in readers:
    t.start()
ok116, tid116 = 0, um.load_config()["id"]
try:
    for i in range(30):
        um.update_target(tid116, note=i)
        _pf.save_keys("sandbox", {"n": i})
        ok116 += (um.targets()[0].get("note") == i
                  and _pf.load_keys("sandbox") == {"n": i})
except PermissionError as e:
    ok116 = repr(e)
STOP_UI.set()
for t in readers:
    t.join(5)
pathlib.Path.read_text, os.replace = _rt0, _rp0
pathlib.Path.read_bytes = _rb0
um.update_target(tid116, note=None)
check("الواجهة تقرأ الإعداد بلا توقف والحفظ يكتبه: لا يُرفض حفظٌ على ويندوز"
      " (إعداد الفلاشة · مفاتيح الهيئة)",
      ok116 == 30 and not DENIED, (ok116, len(DENIED), DENIED[:3]))
_rt, HIT = pathlib.Path.read_text, [0]


def _held(self, *a, _real=_rt, **k):
    if HIT[0] > 0 and self.name in ("usb_mirror.json", um.STATE_NAME, um.MARKER):
        HIT[0] -= 1
        raise PermissionError(13, "in use")
    return _real(self, *a, **k)


pathlib.Path.read_text = _held
pathlib.Path.read_bytes = lambda self: _held(self, _real=_rb0)
cfg0 = um.load_config()
HIT[0] = 3
check("ملف الإعداد مشغولٌ لحظة: تُقرأ القائمة لا «لا فلاشة»",
      um.load_config() == cfg0)
HIT[0] = 50
um.update_target(cfg0["id"], note=1)
HIT[0] = 0
check("ومشغولٌ طويلاً: لا تُمسح القائمة", um.load_config().get("known")
      == cfg0["known"] and um.targets()[0]["id"] == cfg0["id"], um.load_config())
um.update_target(cfg0["id"], note=None)
write_rows(1, "held")
HIT[0] = 11                             # السجلّ على الفلاشة مشغولٌ فوق ثانية
r145 = um.sync_last()
HIT[0] = 0
check("وملفات الفلاشة مشغولةٌ عند الإغلاق: يُعاد فيصل آخر حفظ",
      probe_count(UDB) == probe_count(DBP), r145)
write_rows(1, "held2")
pathlib.Path.read_bytes = _rb0           # ومشغولٌ بطاقتها وحدها (لا الإعداد)
HIT[0] = 11
r146 = um.sync_last()
HIT[0] = 0
check("وبطاقتها وحدها مشغولة: لا تُحسب غائبةً، ويصل آخر حفظ",
      probe_count(UDB) == probe_count(DBP), r146)
pathlib.Path.read_text = _rt

print("── 15) المشغّل: البرنامج يفتح على بيانات الفلاشة")
about = T / "about.json"
env = dict(os.environ, JADEITE_DATA_DIR=str(M / "Data"))
env.pop("GOLD_ERP_DATA_DIR", None)
p = subprocess.run([sys.executable, "main.py", "--about", str(about)],
                   env=env, cwd=str(ROOT), capture_output=True, timeout=120)
try:
    a = json.loads(about.read_text(encoding="utf-8"))
except Exception:
    a = {}
check("main.py --about بمجلد بيانات الفلاشة: data_dir = الفلاشة",
      pathlib.Path(a.get("data_dir", "")).resolve() == (M / "Data").resolve(),
      (a.get("data_dir"), p.stderr[-300:]))

print("── 16) الواجهة")
from PyQt5 import QtWidgets  # noqa: E402

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
import ui.usb_mirror_dialog as umd  # noqa: E402

MSG = []
umd.ask = lambda *a, **k: MSG.append(("ask", a[1])) or True
umd.info = lambda *a, **k: MSG.append(("info", a[1]))
umd.err = lambda *a, **k: MSG.append(("err", a[1]))
umd.warn = lambda *a, **k: MSG.append(("warn", a[1]))
um.save_config({})
um.STATUS.update(state="off", msg="")
USB4 = T / "usbJ"
USB4.mkdir()
ROOTS[:] = [USB4]
um.candidate_drives = lambda: [{"root": str(USB4), "name": "J:", "label": "USB",
                                "kind": "removable", "free": 50 * 1024 ** 3,
                                "total": 57 * 1024 ** 3, "has_mirror": False}]
dlg = umd.UsbMirrorDialog(None, factory="مصنع")
check("نافذة بلا إعداد: قائمة الأقراص وزر التفعيل ظاهران",
      not dlg.pick_box.isHidden() and dlg.drives.count() == 1
      and "J:" in dlg.drives.itemText(0) and "50.0 غ.ب" in dlg.drives.itemText(0)
      and dlg.btn_now.isHidden(), dlg.drives.itemText(0))
check("«تفعيل» يجهّز الفلاشة ويبدأ", dlg.activate_selected()
      and um.load_config().get("root") == str(USB4) and MSG[-1][0] == "info"
      and "بدأ النسخ" in MSG[-1][1], MSG)
um.stop_worker()
dlg.refresh()
check("بعد التفعيل: أزرار «انسخ الآن» و«إيقاف» ظاهرة، والقائمة مخفية",
      not dlg.btn_now.isHidden() and dlg.pick_box.isHidden()
      and "إيقاف" in dlg.btn_toggle.text())
MSG.clear()
check("«انسخ الآن»: الفلاشة محدَّثة", dlg.copy_now() and MSG[-1][0] == "info"
      and (USB4 / um.ROOT_NAME / "Data/data/gold_erp.db").exists(), MSG)
(USB4 / um.ROOT_NAME / um.OPENED).write_text("PC2", encoding="utf-8")
MSG.clear()
dlg.copy_now()
dlg.refresh()
check("استُعملت على جهاز آخر: زر الاستئناف ظاهر والسبب واضح",
      not dlg.btn_resume.isHidden() and "جهاز آخر" in dlg.state.text()
      and "History" in dlg.detail.text(), (dlg.state.text(), MSG))
MSG.clear()
check("الاستئناف من النافذة", dlg.resume() and MSG[-1][0] == "info"
      and "History" in MSG[-1][1], MSG)
um.stop_worker()
MSG.clear()
dlg.toggle()
check("إيقاف النسخ (بتأكيد) ثم الحالة «موقوفة»", not um.load_config()["enabled"]
      and "موقوفة" in um.describe()[0] and MSG and MSG[0][0] == "ask",
      (MSG, um.describe(), um.load_config()))
dlg.toggle()
um.stop_worker()
check("ثم تشغيله", um.load_config()["enabled"])
dlg.close()

import ui.main_window as mwin  # noqa: E402
from ui.main_window import MainWindow  # noqa: E402

for k in ("ask", "info", "err", "warn"):
    setattr(mwin, k, lambda *a, **kw: None)
win = MainWindow({"username": "admin", "full_name": "المدير", "role": "admin",
                  "is_super": True})
um.stop_worker()
um.STATUS.update(state="ok", last_ok=time.time(), drive="J:")
win._tick_usb()
check("شريط الحالة: «🛡 الفلاشة J: ✓» بالأخضر", "J:" in win._sb_usb.text()
      and "✓" in win._sb_usb.text() and "1b7f3b" in win._sb_usb.styleSheet(),
      win._sb_usb.text())
um.STATUS.update(state="diverged")
win._tick_usb()
check("وبالأحمر عند «استُعملت على جهاز آخر»", "b3261e" in
      win._sb_usb.styleSheet())
acts = [a.text() for a in win._backup_menu.actions()]
check("قائمة «💾 نسخة» فيها «🛡 نسخة الفلاشة التلقائية…»",
      any("نسخة الفلاشة" in t for t in acts), acts)
OPENED_DLG = []
umd.open_dialog = lambda parent=None, factory="": OPENED_DLG.append(factory)
win._sb_usb.click()
check("النقر على المؤشر يفتح النافذة", OPENED_DLG)
# الإغلاق: آخر ما أُدخل يصل الفلاشة
um.STATUS.update(state="ok")
write_rows(4, "close")
UDB4 = USB4 / um.ROOT_NAME / "Data/data/gold_erp.db"
win.close()
check("إغلاق البرنامج: آخر ما أُدخل على الفلاشة", probe_count(UDB4)
      == probe_count(DBP), (probe_count(UDB4), probe_count(DBP)))

print(f"\n{len(OK)} ✔   {len(BAD)} ✘")
shutil.rmtree(T, ignore_errors=True)
sys.exit(1 if BAD else 0)
