# -*- coding: utf-8 -*-
"""تلفٌ في ملف البيانات على القرص: يُكتشف ويُصلح ولا يضيع شيء (5.12.134).

    python3 tools/check_damaged_db.py

يُتلَف موضعٌ عشوائي من القاعدة (صفحةٌ أصفار · قطاعٌ أصفار · محتوى عشوائي)
بعد أن أُدخل عملٌ بعد آخر نسخة، ثم تُفتح كما يفتحها الدخول. المطلوب:

  · تلف الفهارس: كل صفٍّ باقٍ.  · تلف موضعٍ في جدول: كذلك، والموضع من النسخة.
  · وما لا يُصلح من الملف نفسه: آخر نسخةٍ سليمة — والملف التالف محفوظ.
  · ولا يُقال «لم يُفقد شيء» إلا صدقاً. والتلف أثناء العمل يظهر في الشريط.
"""
import collections
import json
import os
import pathlib
import random
import shutil
import sqlite3
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
T = pathlib.Path(tempfile.mkdtemp(prefix="damage_"))
HOME = T / "home"
HOME.mkdir()
os.environ["JADEITE_DATA_DIR"] = os.environ["GOLD_ERP_DATA_DIR"] = \
    str(T / "Data")
os.environ["HOME"] = os.environ["USERPROFILE"] = str(HOME)
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import main  # noqa: E402
from core import safefile  # noqa: E402
from database.database import close_thread_connection, db  # noqa: E402
from services import storage  # noqa: E402

if os.name == "nt":                     # مجلد النسخ في الاختبار وحده
    _bd = HOME / "TreeSoft_Backups"
    _bd.mkdir()
    storage.backup_dir = lambda: _bd
storage.start_backup_worker = lambda *a, **k: None
OK, BAD = [], []


def check(name, cond, info=""):
    (OK if cond else BAD).append(name)
    print(("  ✔ " if cond else "  ✘ ") + name
          + ("" if cond else f"  [{info}]"), flush=True)
    return cond


def work(n, tag):
    with db() as c:
        a = [r[0] for r in c.execute("SELECT id FROM accounts WHERE"
                                     " is_postable=1 AND code LIKE '1%' LIMIT 2")]
        for i in range(n):
            e = c.execute("INSERT INTO journal_entries(doc_no, entry_date,"
                          " description, created_by) VALUES(?,?,?,?)",
                          (f"{tag}-{i}", "2026-12-20", f"قيد {tag} {i}", "x")
                          ).lastrowid
            for col, acc in (("cash_debit", a[0]), ("cash_credit", a[1])):
                c.execute(f"INSERT INTO journal_lines(entry_id, account_id,"
                          f" {col}, line_desc) VALUES(?,?,100,?)",
                          (e, acc, f"سطر {tag} {i}"))
            c.execute("INSERT INTO audit_log(username, action, table_name, details)"
                      " VALUES('x','add','journal_entries',?)", (f"{tag}{i}",))


def rows(path):
    c = sqlite3.connect(path)
    try:
        return {t: collections.Counter(map(repr, c.execute(
            f'SELECT * FROM "{t}"'))) for (t,) in c.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
            " AND name NOT LIKE 'sqlite_%'").fetchall()}
    finally:
        c.close()


def schema(path):
    c = sqlite3.connect(path)
    try:
        return sorted(c.execute("SELECT type, name, sql FROM sqlite_master"
                                " WHERE name NOT LIKE 'sqlite_%'").fetchall())
    finally:
        c.close()


def put(data):
    """القاعدة كما يجدها البرنامج عند تشغيله."""
    close_thread_connection()
    for f in DB.parent.glob("gold_erp.db*"):
        f.unlink()
    DB.write_bytes(data)
    storage._damaged.clear()
    storage.take_recovered()


for _l, fn in main.prepare_steps()[:-1]:
    fn()
DB = storage.db_path()
work(700, "قبل")
BACKUP = storage.make_backup("manual")
work(60, "بعد")
close_thread_connection()
con = sqlite3.connect(DB)
con.execute("PRAGMA wal_checkpoint(TRUNCATE)")
PAGES, SIZE = (con.execute(f"PRAGMA {p}").fetchone()[0]
               for p in ("page_count", "page_size"))
con.close()
CLEAN, WANT, SHAPE = DB.read_bytes(), rows(DB), schema(DB)

print("1) تلفٌ عشوائي ثم فتح البرنامج")
rnd, got, wrong = random.Random(11), collections.Counter(), []
for i in range(60):
    b, at = bytearray(CLEAN), (rnd.randint(2, PAGES) - 1) * SIZE
    how = rnd.choice(("صفحة أصفار", "قطاع أصفار", "عشوائي"))
    if how == "صفحة أصفار":
        b[at:at + SIZE] = bytes(SIZE)
    elif how == "عشوائي":
        b[at:at + SIZE] = rnd.randbytes(SIZE)
    else:
        at += 512 * rnd.randrange(SIZE // 512)
        b[at:at + 512] = bytes(512)
    put(b)
    bad = storage._file_faults(DB)
    if bad:                              # كما يجده فحص النسخة التلقائية
        storage.mark_damaged(DB, bad[0])
    storage.heal()
    said, now = storage.take_recovered(), rows(DB)
    lost = sum(sum((WANT[t] - now[t]).values()) for t in WANT)
    kind = ("سليم" if not said else "أُصلح" if "لم يُفقد" in said else
            "رُقّع" if "الموضع" in said else "نسخة")
    got[kind] += 1
    if storage._file_faults(DB) or schema(DB) != SHAPE or \
            (kind != "نسخة" and (lost or now != WANT)) or \
            storage.damaged(DB) or \
            pathlib.Path(str(DB) + storage.MARKED).exists() or \
            (kind != "سليم") != bool(list(DB.parent.glob("*.damaged_*"))):
        wrong.append((i, how, kind, lost, bad[:2]))
    if list(DB.parent.glob("*.part*")):
        wrong.append((i, "بقايا"))
print("    ", dict(got))
check("60 تلفاً عشوائياً: كل صفٍّ باقٍ في ما أُصلح، ولا تلف بقي", not wrong,
      wrong[:4])
check("وأغلبها يُصلح من الملف نفسه بلا رجوعٍ إلى نسخة",
      got["نسخة"] <= 4 and got["أُصلح"] + got["رُقّع"] >= 50, dict(got))
for name, page in (("أول الملف كله", 1), ("آخر وصف الجداول",
                   storage._schema_pages(CLEAN, SIZE)[1])):
    b = bytearray(CLEAN)
    b[(page - 1) * SIZE:page * SIZE] = bytes(SIZE)
    put(b)
    r = storage.heal()
    check(f"تلف {name}: يُصلح ولا يضيع صفّ",
          r["recovered"] and rows(DB) == WANT and schema(DB) == SHAPE
          and not storage._file_faults(DB)
          and "لم يُفقد" in storage.take_recovered(), r)

put(CLEAN)
c = sqlite3.connect(DB)
c.execute("ALTER TABLE accounts ADD COLUMN later TEXT DEFAULT ''")
c.execute("PRAGMA wal_checkpoint(TRUNCATE)")
c.close()
b = bytearray(DB.read_bytes())
page = storage._schema_pages(bytes(b), SIZE)[1]
b[(page - 1) * SIZE:page * SIZE] = bytes(SIZE)
put(b)
r, said = storage.heal(), storage.take_recovered()
check("ووصفٌ تغيّر بعد النسخة لا يُؤخذ منها ويُقال إنه لم يُفقد شيء",
      r["recovered"] and "لم يُفقد" not in said and "الموضع" not in said
      and not storage._file_faults(DB), said)

print("2) التلف أثناء العمل")
put(CLEAN)
b = bytearray(CLEAN)


def root(name):
    c = sqlite3.connect(DB)
    try:
        return c.execute("SELECT rootpage FROM sqlite_master WHERE name=?",
                         (name,)).fetchone()[0]
    finally:
        c.close()


leaf = (root("journal_lines") - 1) * SIZE    # صفحة صفوفٍ في وسط الجدول
leaf += int.from_bytes(CLEAN[leaf + 16:leaf + 18], "big")
leaf = int.from_bytes(CLEAN[leaf:leaf + 4], "big")
b[(leaf - 1) * SIZE:leaf * SIZE] = bytes(SIZE)
put(b)
check("الفحص السريع عند الفتح لا يراه (لذلك تُفحص النسخة كاملةً)",
      storage.db_state(DB) == "ok", storage.db_state(DB))
copy = storage.make_backup("auto")
storage._look_over(copy, DB)
check("النسخة التلقائية تكشفه وتضع العلامة",
      storage.damaged(DB) and pathlib.Path(str(DB) + storage.MARKED).exists())
put(b)
try:
    with db(readonly=True) as c:
        c.execute("SELECT SUM(cash_debit) FROM journal_lines").fetchone()
except sqlite3.DatabaseError:
    pass
check("وأي شاشةٍ تصادفه تضع العلامة كذلك", bool(storage.damaged(DB)))
close_thread_connection()
r = storage.heal()
check("ويُصلح في الفتح التالي ويُقال، وتُمحى العلامة",
      r["recovered"] and not storage.damaged(DB) and rows(DB) == WANT
      and "الموضع" in storage.take_recovered()
      and not pathlib.Path(str(DB) + storage.MARKED).exists(), r)
put(CLEAN)
storage.mark_damaged(DB, "x")
r = storage.heal()
check("علامةٌ على قاعدةٍ سليمة: تُمحى ولا يُمسّ شيء",
      not r["recovered"] and not storage.damaged(DB)
      and DB.read_bytes() == CLEAN and not storage.take_recovered(), r)

print("3) تلفٌ ولا نسخة احتياطية أبداً")
keep = [(p, p.read_bytes()) for p in storage.backup_dir().iterdir()
        if p.is_file()]
for p, _d in keep:
    p.unlink()
idx = root("idx_lines_entry")
b2 = bytearray(CLEAN)
b2[(idx - 1) * SIZE:idx * SIZE] = bytes(SIZE)
put(b2)
storage.mark_damaged(DB, "x")
r = storage.heal()
check("تلف الفهرس يُصلح بلا نسخة", r["recovered"] and rows(DB) == WANT, r)
put(b)
storage.mark_damaged(DB, "x")
r = storage.heal()
check("وتلف الجدول: يبقى الملف كما هو والتنبيه ظاهر — ولا يُنشأ فارغ",
      not r["recovered"] and storage.damaged(DB)
      and DB.read_bytes() == bytes(b), r)
for p, d in keep:
    p.write_bytes(d)
os.utime(BACKUP)

print("4) قطاعٌ لا يُقرأ من القرص")
if sys.platform.startswith("linux") and shutil.which("gcc"):
    lib = T / "lib.so"
    subprocess.run(["gcc", "-shared", "-fPIC", "-O1", "-w",
                    "-D_LARGEFILE64_SOURCE", "-o", str(lib),
                    "tools/power_cut.c", "-ldl", "-lpthread"], check=True)
    put(CLEAN)
    r = subprocess.run(
        [sys.executable, "-c", "import sys; sys.path.insert(0, '.')\n"
         "from services import storage\n"
         "p = storage.db_path()\n"
         "print(storage._unreadable(p))\n"
         "try: storage.make_backup('auto')\n"
         "except Exception as e: storage.mark_damaged(p, str(e))\n"
         "print(storage.heal().get('recovered'), storage.take_recovered())"],
        env=dict(os.environ, LD_PRELOAD=str(lib), PC_EIO_FILE=str(DB),
                 PC_EIO=f"{(leaf - 1) * SIZE}:{SIZE}",
                 PYTHONIOENCODING="utf-8"), capture_output=True, text=True)
    now = rows(DB)
    miss = sum(sum((WANT[t] - now[t]).values()) for t in WANT)
    check("موضعٌ لا يُقرأ: يُؤخذ ما عداه، والقاعدة سليمة",
          r.stdout.startswith("True\nTrue") and not storage._file_faults(DB),
          (r.stdout, r.stderr[-300:], miss))
else:
    print("  (على لينكس وحده)")

print("5) ملفات النظام")
p = T / "Data" / "data" / "x.json"
safefile.write_json(p, {"a": 1}, keep=True)
for name, junk in (("أصفار", bytes(40)), ("فارغ", b""), ("مقطوع", b'{"a": '),
                   ("عبث", os.urandom(50))):
    p.write_bytes(junk)
    check(f"إعدادٌ تالف ({name}) يُقرأ من نسخته الثانية ويُصلَح",
          safefile.read_json(p) == {"a": 1}
          and json.loads(p.read_text("utf-8")) == {"a": 1})
p.write_text('{"a": 2}', encoding="utf-8")   # كتبه إصدارٌ سابق أو استعادة
safefile._seen.clear()
safefile.read_json(p)
p.write_bytes(b"")
check("وما كُتب بغير هذا الطريق تتبعه نسخته الثانية",
      safefile.read_json(p) == {"a": 2})
safefile.remove(p)
check("والمحذوف عمداً لا يعود", safefile.read_json(p) is None
      and not safefile.twin(p).exists())
from services import usb_mirror  # noqa: E402
check("والنسخ الثانية والعلامات لا تُنسخ إلى الفلاشة",
      usb_mirror._skip("egs_production.json.twin")
      and usb_mirror._skip("gold_erp.db.check"))

print("6) الشريط السفلي")
from PyQt5 import QtWidgets  # noqa: E402
from ui.widgets.status_strip import StatusStrip, set_forms  # noqa: E402
app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
from ui import main_window as mw  # noqa: E402


class _W:
    _tick_data = mw.MainWindow._tick_data


w, strip = _W(), StatusStrip()
w._sb_data = QtWidgets.QPushButton("")
strip.add("data", w._sb_data)
set_forms(w._sb_data, None)
strip.resize(900, 30)
strip.show()
put(CLEAN)
w._tick_data()
quiet = w._sb_data.isVisible()
storage.mark_damaged(DB, "x")
w._tick_data()
check("لا شيء يظهر والملف سليم، ويظهر عند التلف بلا نافذة",
      not quiet and w._sb_data.isVisible() and "تلف" in w._sb_data.text()
      and "9A1414" in w._sb_data.styleSheet(),
      (quiet, w._sb_data.text()))
storage._damaged.clear()
w._tick_data()
check("ويختفي بعد الإصلاح", not w._sb_data.isVisible())

close_thread_connection()
shutil.rmtree(T, ignore_errors=True)
print(f"\n{'✔' if not BAD else '✘'} ناجح {len(OK)} · فاشل {len(BAD)}")
os._exit(1 if BAD else 0)
