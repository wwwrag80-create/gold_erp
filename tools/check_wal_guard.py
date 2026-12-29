# -*- coding: utf-8 -*-
"""دمج ملف WAL لا يلتقي كتابةً أبداً على محرّك SQLite قديم (5.12.131).

    python3 tools/check_wal_guard.py

خلل المحرّك (3.7.0 – 3.51.2): كتابةٌ ودمجٌ في اللحظة نفسها من اتصالين قد
يُضيعان صفحات. هنا: لا دمج إلا وقفل الكتابة بيد من يدمج — من الحفظ ومن
الصيانة — والقاعدة تحت كتابةٍ متواصلة من عدة خيوطٍ وقرّاء: لا سطر يضيع،
والملف سليم، وWAL لا يتضخّم.
"""
import os
import pathlib
import random
import shutil
import sqlite3
import sys
import tempfile
import threading
import time

os.environ["JADEITE_WAL_GUARD"] = "1"        # كأن المحرّك قديم
ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
T = pathlib.Path(tempfile.mkdtemp(prefix="wal_"))
os.environ["GOLD_ERP_DATA_DIR"] = os.environ["JADEITE_DATA_DIR"] = str(T)
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import config  # noqa: E402

config.DB_PATH = T / "t.db"
from database import database as D  # noqa: E402

OK, BAD = [], []


def check(name, cond, info=""):
    (OK if cond else BAD).append(name)
    print(("  ✔ " if cond else "  ✘ ") + name
          + ("" if cond else f"  [{str(info)[:500]}]"), flush=True)


print(f"── 1) المحرّك هنا {sqlite3.sqlite_version}")
f = D._wal_fixed
check("السليم والمصاب من الإصدارات كما أُعلن",
      [f(v) for v in ((3, 45, 1), (3, 44, 6), (3, 50, 4), (3, 50, 7),
                      (3, 51, 2), (3, 51, 3), (3, 53, 1), (4, 0, 0))]
      == [False, True, False, True, False, True, True, True])
check("والحماية تعمل على المصاب", D.WAL_FIXED is False)

# كل دمجٍ يُجرَّب عنده حفظٌ من اتصالٍ ثالث: يجب أن يُمنع
REAL = sqlite3.connect
MERGES, OPEN = [0], [0]


class Spy(sqlite3.Connection):
    def execute(self, sql, *a):
        if "wal_checkpoint" in sql:
            MERGES[0] += 1
            c = REAL(str(config.DB_PATH), timeout=0, isolation_level=None)
            try:
                c.execute("BEGIN IMMEDIATE")
                c.execute("ROLLBACK")
                OPEN[0] += 1
            except sqlite3.OperationalError:
                pass
            finally:
                c.close()
        return super().execute(sql, *a)


sqlite3.connect = lambda *a, **k: REAL(*a, **{"factory": Spy, **k})
with D.db() as c:
    c.execute("CREATE TABLE t(id INTEGER PRIMARY KEY, w TEXT, n INT, b BLOB)")
    c.execute("CREATE TABLE s(w TEXT PRIMARY KEY, n INT)")
print("── 2) ستة خيوطٍ تكتب وثلاثةٌ تقرأ والصيانة تدمج — 15 ثانية")
STOP, ERR, DONE, SLOW, PEAK = [0], [], {}, [0.0], [0]


def writer(name):
    r = random.Random(name)
    n = 0
    try:
        while not STOP[0]:
            t = time.monotonic()
            with D.db() as c:
                n += 1
                c.execute("INSERT INTO t(w,n,b) VALUES(?,?,?)",
                          (name, n, os.urandom(r.choice((200, 9000, 90000)))))
                c.execute("INSERT INTO s VALUES(?,?) ON CONFLICT(w) DO UPDATE"
                          " SET n=excluded.n", (name, n))
                if n % 7 == 0:
                    c.execute("UPDATE t SET b=zeroblob(500) WHERE w=? AND n<?",
                              (name, n - 20))
            SLOW[0] = max(SLOW[0], time.monotonic() - t)
            DONE[name] = n
            time.sleep(.002)
    except Exception as e:                           # noqa: BLE001
        ERR.append(f"{name}: {type(e).__name__}: {e}")
    finally:
        D.close_thread_connection()


def reader():
    try:
        while not STOP[0]:
            with D.db(readonly=True) as c:
                a = dict(c.execute("SELECT w, COUNT(*) FROM t GROUP BY w"))
                time.sleep(random.random() * .05)
                b = {r[0]: r[1] for r in c.execute("SELECT w, n FROM s")}
            if a != b:
                ERR.append(f"قراءةٌ غير متّسقة {a} {b}")
            time.sleep(.01)
    except Exception as e:                           # noqa: BLE001
        ERR.append(f"قارئ: {type(e).__name__}: {e}")
    finally:
        D.close_thread_connection()


def keeper():
    from services import maintenance
    while not STOP[0]:
        maintenance.checkpoint()
        try:
            PEAK[0] = max(PEAK[0], os.stat(str(config.DB_PATH) + "-wal").st_size)
        except OSError:
            pass
        time.sleep(.05)


ts = [threading.Thread(target=writer, args=(f"و{i}",)) for i in range(6)] \
    + [threading.Thread(target=reader) for _ in range(3)] \
    + [threading.Thread(target=keeper)]
for x in ts:
    x.start()
time.sleep(15)
STOP[0] = 1
for x in ts:
    x.join(40)
total = sum(DONE.values())
print(f"    {total:,} حفظاً · {MERGES[0]:,} دمجاً · أطول حفظ"
      f" {SLOW[0]:.2f} ث · أكبر WAL {PEAK[0] / 2**20:.1f} م.ب")
check("بلا خطأٍ واحد", not ERR, ERR[:3])
check("جرى دمجٌ كثير، ولم يُفتح قفل الكتابة أثناءه مرةً",
      MERGES[0] > 50 and OPEN[0] == 0, (MERGES[0], OPEN[0]))
with D.db(readonly=True) as c:
    got = dict(c.execute("SELECT w, COUNT(*) FROM t GROUP BY w"))
    ok = c.execute("PRAGMA integrity_check").fetchone()[0]
check("كل ما حُفظ موجود، والملف سليم", got == DONE and ok == "ok", (got, DONE, ok))
# قرّاء لا ينقطعون لحظةً (حالٌ لا يقع): المحرّك السليم نفسه يبلغ 80 م.ب
check("وWAL لا يتضخّم بلا حدّ", PEAK[0] < 260 << 20, PEAK[0])

print("── 3) بلا صيانة: الحفظ نفسه يدمج متى كبر الملف")
wal = str(config.DB_PATH) + "-wal"
m0 = MERGES[0]
for i in range(120):
    with D.db() as c:
        c.execute("INSERT INTO t(w,n,b) VALUES('ح',?,?)", (i, os.urandom(90000)))
    time.sleep(.01)
big = os.stat(wal).st_size
check("دُمج من نفسه، وعاد WAL صغيراً", MERGES[0] > m0 and big < 12 << 20
      and OPEN[0] == 0, (MERGES[0] - m0, big))
D.close_thread_connection()
chk = REAL(str(config.DB_PATH))
check("بعد الإغلاق: كل شيءٍ في القاعدة وحدها",
      chk.execute("SELECT COUNT(*) FROM t WHERE w='ح'").fetchone()[0] == 120)
n = chk.execute("SELECT COUNT(*) FROM t").fetchone()[0]
check("والعدد كاملاً", n == total + 120, (n, total + 120))
chk.close()
shutil.rmtree(T, ignore_errors=True)
print(f"\n{'✅' if not BAD else '❌'} {len(OK)} ناجح · {len(BAD)} فشل")
sys.stdout.flush()
os._exit(1 if BAD else 0)
