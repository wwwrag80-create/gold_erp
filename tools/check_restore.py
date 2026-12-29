# -*- coding: utf-8 -*-
"""الاسترجاع ينجح بلا فشل (5.12.119): «النسخ الاحتياطية» والاستعادة وحدها.

    python3 tools/check_restore.py

في مجلدٍ اسمه بالعربية وفيه # و% ومسافة. يُتعمَّد كل عطل: قاعدةٌ محجوزة ·
نسخةٌ تالفة · ملفٌّ ليس قاعدة · القاعدة نفسها تالفة أو مفقودة · القرص ممتلئ ·
انقطاعٌ في منتصف التركيب · نسخةٌ من إصدارٍ أقدم · سنةٌ مستقلة · عملٌ كُتب
بعد التجهيز وقبل إعادة التشغيل. وفي كل حال: البيانات المطلوبة كاملةً، أو
بياناتك كما كانت ورسالةٌ واضحة — ولا يُحذف شيء.
(الاستعادة من الفلاشة: `check_usb_restore.py`، والمستندات: `check_every_doc.py`)
"""
import os
import pathlib
import re
import shutil
import sqlite3
import sys
import tempfile
import threading
import time

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
T = pathlib.Path(tempfile.mkdtemp(prefix="restore_")) / "بيانات #1 100% م"
BASE, HOME = T / "Data", T / "home"
HOME.mkdir(parents=True)
os.environ["JADEITE_DATA_DIR"] = os.environ["GOLD_ERP_DATA_DIR"] = str(BASE)
os.environ["HOME"] = os.environ["USERPROFILE"] = str(HOME)
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import main  # noqa: E402
from services import login_flow, storage, tenant_db, year_db  # noqa: E402
from services import usb_restore as ur  # noqa: E402
from database.database import close_thread_connection, db  # noqa: E402

if os.name == "nt":                     # مجلد النسخ في الاختبار وحده
    _bd = HOME / "TreeSoft_Backups"

    def _backup_dir():
        y, t = tenant_db.active_year(), tenant_db.active_tenant() or ""
        d = _bd / ((t or "main") + f"_Y{y}" if y else t)
        d.mkdir(parents=True, exist_ok=True)
        return d
    storage.backup_dir = _backup_dir
storage.STALL_SEC = 1.0
storage.start_backup_worker = lambda *a, **k: None
OK, BAD = [], []


def check(name, cond, info=""):
    (OK if cond else BAD).append(name)
    print(("  ✔ " if cond else "  ✘ ") + name + ("" if cond else f"  [{info}]"), flush=True)
    return cond


def arabic(e):
    return bool(e) and bool(re.search("[ء-ي]{3}", str(e)))


def use(tenant, year=None):
    close_thread_connection()
    if tenant:
        tenant_db.set_active_tenant(tenant)
    else:
        tenant_db.clear_active_tenant()
    tenant_db.set_active_year(year)
    close_thread_connection()


def work(n, tag="ق"):
    with db() as c:
        ids = [r[0] for r in c.execute("SELECT id FROM accounts WHERE is_postable=1 AND code LIKE '1%'"
                                       " ORDER BY code LIMIT 2")]
        for i in range(n):
            e = c.execute("INSERT INTO journal_entries(doc_no, entry_date, description, created_by)"
                          " VALUES(?,?,?,?)", (f"{tag}-{time.monotonic_ns()}-{i}", "2026-12-20", tag, "ali")).lastrowid
            c.execute("INSERT INTO journal_lines(entry_id, account_id, cash_debit) VALUES(?,?,100)", (e, ids[0]))
            c.execute("INSERT INTO journal_lines(entry_id, account_id, cash_credit) VALUES(?,?,100)", (e, ids[1]))


def count():
    with db(readonly=True) as c:
        assert c.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        return c.execute("SELECT COUNT(*) FROM journal_entries WHERE is_deleted=0").fetchone()[0]


def attempt(fn, limit=20.0):
    """(النتيجة، الخطأ، المدة) — وما لا ينتهي يُعدّ تجمّداً."""
    box, t0 = {}, time.monotonic()

    def go():
        try:
            box["r"] = fn()
        except BaseException as e:                   # noqa: BLE001
            box["e"] = e
        finally:
            close_thread_connection()
    th = threading.Thread(target=go, daemon=True)
    th.start()
    th.join(limit)
    if th.is_alive():
        return None, TimeoutError("تجمّد"), limit
    return box.get("r"), box.get("e"), time.monotonic() - t0


def restart(tenant, year=None):
    """إغلاق البرنامج وفتحه والدخول: (نتيجة التركيب، الجلسة)."""
    use(None)
    said = []
    ok = ur.at_boot(show=said.append)
    res = ur.take_result()
    if not ok:
        return {"stop": said}, None
    for _l, f in main.prepare_steps()[:-1]:
        f()
    session = {"tenant_id": tenant, "is_super": False}
    old, year_db.activate_for_user = year_db.activate_for_user, lambda u: (tenant_db.set_active_year(year), bool(year))[1]
    try:
        login_flow._after_auth(session, "ali")
    finally:
        year_db.activate_for_user = old
    return res, session


def live():
    return pathlib.Path(str(storage.db_path()))


def newest(reason):
    return next(b["path"] for b in storage.list_backups() if b["reason"] == reason)


def litter():
    """بقايا مؤقتة لا يصح أن تبقى."""
    return [p.name for p in list(BASE.rglob("*")) + list(HOME.rglob("*"))
            if p.name.endswith((".part", ".recovering", ".raw", ".moving"))]


print("── 1) الاسترجاع من نافذة النسخ، والتراجع عنه")
restart("fac-1")
work(5)
A5 = storage.make_backup("manual")
work(3)
con = sqlite3.connect(str(live()))                  # اتصالٌ مفتوح فتبقى آخر القيود في WAL
con.execute("SELECT COUNT(*) FROM journal_entries").fetchone()
r, e, dt = attempt(lambda: storage.restore(A5, staged=True))
check("تُجهَّز وتُفحص ولا تُمسّ البيانات قبل إعادة التشغيل", not e and r["pending"] and count() == 8, (r, e))
check("و«قبل الاسترجاع» فيها الثمانية كلها (وما في WAL)", storage.verify_backup(r["before"]) == (True, "8 قيد"), r)
work(2, "خيطٌ خلفي")
con.close()
res, _s = restart("fac-1")
check("بعد إعادة التشغيل: الخمسة وحدها — ولا أثر لما كُتب بين الأمرين", count() == 5, count())
check("وشاشة الدخول تقول: استُعيدت، بعدد قيودها", "✔" in ur.result_text(res) and "5" in ur.result_text(res),
      ur.result_text(res))
r, e, _t = attempt(lambda: storage.restore(newest("before_restore"), staged=True))
restart("fac-1")
check("والتراجع: نسخة «قبل الاسترجاع» تعيد الثمانية", not e and count() == 8, (e, count()))
check("ولا تظهر في قائمة الفلاشات (قاعدةٌ واحدة لا بيانات الجهاز كلها)", not any(
    s["kind"] == "local" for s in ur.sources()), [s["kind"] for s in ur.sources()])

print("── 2) القاعدة محجوزة لعمليةٍ أخرى")
con = sqlite3.connect(str(live()), isolation_level=None)
con.execute("BEGIN EXCLUSIVE")
r, e, dt = attempt(lambda: storage.restore(A5, staged=True))
con.execute("ROLLBACK")
con.close()
restart("fac-1")
check("الاسترجاع ينجح ولا يتجمّد", not e and dt < 15 and count() == 5, (e, dt, count()))
out = T / "خارج.db"                                 # قاعدةٌ خارج مجلد البيانات: في مكانها
storage.safe_copy_db(live(), out)
con = sqlite3.connect(str(out), isolation_level=None)
con.execute("PRAGMA journal_mode=DELETE")
con.execute("DELETE FROM journal_lines")
con.execute("BEGIN EXCLUSIVE")
r, e, dt = attempt(lambda: storage.restore(A5, target=out))
n = con.execute("SELECT COUNT(*) FROM journal_entries").fetchone()[0]
con.execute("ROLLBACK")
check("وخارج مجلد البيانات: رسالةٌ واضحة خلال ثوانٍ، والملف كما هو", arabic(e) and not isinstance(e, TimeoutError)
      and dt < 15 and n == 5, (e, dt, n))
con.close()
r, e, dt = attempt(lambda: storage.restore(A5, target=out))
con = sqlite3.connect(str(out))
check("وبعد فكّ الحجز يكتمل", not e and con.execute("SELECT COUNT(*) FROM journal_lines").fetchone()[0] == 10, e)
con.close()

print("── 3) نسخٌ لا تصلح: تُرفض ولا يتغيّر شيء")
raw = pathlib.Path(A5).read_bytes()
for name, data in (("ناقصة", raw[:len(raw) // 3]), ("ليست قاعدة", b"xxxx" * 5000), ("فارغة", b""),
                   ("مخرّبة الوسط", raw[:8192] + b"\x07" * (len(raw) - 8192))):
    p = storage.backup_dir() / f"gold_erp.db_20200101_000000_{name}.bak"
    p.write_bytes(data)
    r, e, _t = attempt(lambda: storage.restore(p, staged=True))
    check(f"نسخةٌ {name}: مرفوضةٌ بسببٍ واضح", arabic(e) and count() == 5 and not (BASE / ur.PLAN).exists(), (r, e))
    p.unlink()
other = storage.backup_dir() / "gold_erp.db_20200101_000000_غير.bak"
con = sqlite3.connect(str(other))
for i in range(6):
    con.execute(f"CREATE TABLE t{i}(x)")
con.commit()
con.close()
r, e, _t = attempt(lambda: storage.restore(other, staged=True))
check("قاعدة برنامجٍ آخر: مرفوضة", arabic(e) and count() == 5 and not (BASE / ur.PLAN).exists(), (r, e))
other.unlink()

print("── 4) القرص ممتلئ")
du = shutil.disk_usage
shutil.disk_usage = lambda p: du(p)._replace(free=2_000_000)
r, e, _t = attempt(lambda: storage.restore(A5, staged=True))
shutil.disk_usage = du
check("لا مساحة للتجهيز: رسالةٌ بالمطلوب والمتاح، ولا شيء تغيّر", arabic(e) and "المساحة" in str(e)
      and count() == 5 and not (BASE / ur.PLAN).exists(), e)
n = len(storage.list_backups())
sc = storage.safe_copy_db


def full(s, d):
    pathlib.Path(d).write_bytes(b"half")
    raise sqlite3.OperationalError("database or disk is full")


storage.safe_copy_db = full
r, e, _t = attempt(lambda: storage.make_backup("manual"))
storage.safe_copy_db = sc
check("امتلأ أثناء النسخ: رسالةٌ واضحة ولا نسخة ناقصة في القائمة", arabic(e) and "امتلأ" in str(e)
      and len(storage.list_backups()) == n and not litter(), (e, litter()))

print("── 5) انقطاعٌ في منتصف التركيب")
work(4)
attempt(lambda: storage.restore(A5, staged=True))
mv = ur._move


def broken(a, b, tries=12):
    if "new" in pathlib.Path(a).parts and str(a).endswith("gold_erp.db"):
        raise PermissionError("محجوز")
    return mv(a, b, tries)


ur._move = broken
res, _s = restart("fac-1")
ur._move = mv
check("تعذّر وضعها: بياناتك كما كانت (9) ويُقال ذلك", count() == 9 and "كما كانت" in ur.result_text(res),
      (count(), res))
attempt(lambda: storage.restore(A5, staged=True))
plan = ur._json(BASE / ur.PLAN)
use(None)
ur._put_aside(BASE, BASE / ur.WORK / plan["stamp"] / "old", plan["items"][0], [])    # انقطعت الكهرباء هنا
check("انقطعت الكهرباء والقاعدة نُقلت جانباً…", not (BASE / plan["items"][0]).exists())
res, _s = restart("fac-1")
check("…يُكمَل عند الفتح: الخمسة كاملة", count() == 5 and res["ok"], (count(), res))

print("── 6) القاعدة نفسها تالفة أو مفقودة: تُستعاد وحدها عند الدخول")
work(2)
B7 = storage.make_backup("auto")
p7 = live()


def gone(*exts):
    use(None)
    for x in exts or ("", "-wal", "-shm"):
        pathlib.Path(str(p7) + x).unlink(missing_ok=True)


gone()
_r, s = restart("fac-1")
check("مفقودة: عادت السبعة من آخر نسخة", count() == 7, count())
check("ويُقال ذلك مرةً واحدة ويُسجَّل", "مفقوداً" in s.get("recovered", "") and "7 قيد" in s["recovered"]
      and "recovered" not in restart("fac-1")[1], s)
with db(readonly=True) as c:
    check("في سجلّ النشاط", c.execute("SELECT COUNT(*) FROM audit_log WHERE action='auto_recover'").fetchone()[0] == 1)
bad_bak = storage.backup_dir() / "gold_erp.db_20991231_235959_auto.bak"
bad_bak.write_bytes(raw[:9000])                      # الأحدث تالفة
storage._note_source(bad_bak, p7)
os.utime(bad_bak, (time.time() + 60,) * 2)
use(None)
p7.write_bytes(b"\x00garbage" * 4000)
_r, s = restart("fac-1")
aside = [p for p in p7.parent.iterdir() if ".damaged_" in p.name]
check("تالفة وأحدث نسخةٍ تالفة كذلك: تُستعاد من التي قبلها", count() == 7 and "تالفاً" in s.get("recovered", ""),
      (count(), s))
check("والتالفة محفوظةٌ جانباً لم تُحذف", len(aside) == 1 and aside[0].read_bytes().startswith(b"\x00garbage"), aside)
use(None)
con = sqlite3.connect(str(p7))
con.execute("PRAGMA wal_checkpoint(TRUNCATE)")
pg = con.execute("SELECT rootpage FROM sqlite_master WHERE name='entities'").fetchone()[0]
sz = con.execute("PRAGMA page_size").fetchone()[0]
con.close()
with open(p7, "r+b") as f:                           # تلفٌ في جدولٍ لا يصله الفحص السريع
    f.seek((pg - 1) * sz)
    f.write(b"\xff" * sz)
check("(الفحص السريع لا يراه)", storage.db_state(p7) == "ok", storage.db_state(p7))
_r, s = restart("fac-1")
# 5.12.134: يُؤخذ كل ما في الملف نفسه، والموضع التالف وحده من النسخة
check("تلفٌ يظهر أثناء الفتح: يُصلح كذلك ويُقال", count() == 7 and "تلفٌ في ملف البيانات فأُصلح" in s.get("recovered", ""), (count(), s))
use(None)
p7.write_bytes(b"")
_r, s = restart("fac-1")
check("ملفٌ فارغ (0 بايت): تُستعاد", count() == 7, count())
use("fac-1")
con = sqlite3.connect(str(p7), isolation_level=None)
con.execute("PRAGMA locking_mode=EXCLUSIVE")
con.execute("BEGIN EXCLUSIVE")
st = storage.db_state(p7)
con.execute("ROLLBACK")
con.close()
check("والمحجوزة ليست تالفة: لا تُمسّ", st == "ok" and count() == 7, st)

use(None)
good = {b["name"] for b in (use("fac-1"), storage.list_backups())[1] if storage.verify_backup(b["path"])[0]}
keep = p7.read_bytes()
use(None)
for i in range(storage.KEEP_LAST + 5):               # يومُ عملٍ على قاعدةٍ تلفت ولم يُنتبه لها
    with open(p7, "r+b") as f:
        f.seek((pg - 1) * sz)
        f.write(bytes([i + 1]) * sz)
    tenant_db.set_active_tenant("fac-1")
    storage.make_backup("auto")
left = {b["name"] for b in storage.list_backups()}
check("قاعدةٌ تالفة لا تمحو نسخُها النسخَ السليمة، ولا تتراكم", good <= left and len(left - good) <= 2,
      (len(good), len(good - left), len(left - good)))
use(None)
p7.write_bytes(keep)
restart("fac-1")

print("── 7) لا تُستعاد إلا حيث يصح")
_r, s = restart("fac-new")
check("حسابٌ جديد بلا نسخ: يبدأ فارغاً كما كان", count() == 0 and "recovered" not in s, (count(), s))
work(1)
use(None)
pn = tenant_db.tenant_db_path(BASE, "fac-new")
pn.write_bytes(b"not a database at all" * 500)
before = pn.read_bytes()
try:
    restart("fac-new")
    e = None
except login_flow.LoginError as x:
    e = x
check("تالفٌ ولا نسخة له: رسالةٌ واضحة ترشد إلى الفلاشة، ولا يُنشأ فوقه", arabic(e) and "الفلاشة" in str(e)
      and pn.read_bytes() == before, e)
use("fac-2")
restart("fac-2")
work(3)
storage.make_backup("manual")
src = storage.backup_dir() / storage.SOURCES
src.write_text(src.read_text("utf-8").replace("fac-2", "على قرصٍ آخر"), "utf-8")
use(None)
tenant_db.tenant_db_path(BASE, "fac-2").unlink()
_r, s = restart("fac-2")
check("نسخةٌ أُخذت من مجلد بياناتٍ آخر (فلاشة مثلاً): لا تُستعاد هنا وحدها", count() == 0, count())
work(3)
storage.make_backup("manual")
storage.mark_reset()
use(None)
for x in ("", "-wal", "-shm"):
    pathlib.Path(str(tenant_db.tenant_db_path(BASE, "fac-2")) + x).unlink(missing_ok=True)
_r, s = restart("fac-2")
check("وبعد «التهيئة الكاملة» التي طلبها صاحبها: لا تعود بياناته وحدها", count() == 0, count())
(BASE / "data" / storage.RESET_MARK).unlink()

print("── 8) السنة المستقلة وحدها")
use("fac-1", 2027)
login_flow.bootstrap_tenant_db()
work(4, "2027")
Y4 = storage.make_backup("manual")
work(6, "2027")
r, e, _t = attempt(lambda: storage.restore(Y4, staged=True))
restart("fac-1", 2027)
y = count()
use("fac-1")
check("استرجاع نسخة 2027 لا يمسّ 2026", (y, count()) == (4, 7) and not e, (y, count(), e))
use("fac-1", 2027)
py = live()
use(None)
for x in ("", "-wal", "-shm"):
    pathlib.Path(str(py) + x).unlink(missing_ok=True)
_r, s = restart("fac-1", 2027)
check("وقاعدتها المفقودة تُستعاد من نسخها هي", count() in (4, 10) and "recovered" in s, (count(), s))

print("── 9) نسخةٌ من إصدارٍ أقدم")
use("fac-1")
old = pathlib.Path(storage.make_backup("manual"))
con = sqlite3.connect(str(old))
drop = [r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table' AND name IN"
                                  " ('set_purchase_lines','set_purchases','doc_reversals','wo_photos',"
                                  "'workshop_losses','model_saved','doc_number_pool')")]
for t_ in drop:
    con.execute(f"DROP TABLE {t_}")
have = {r[1] for r in con.execute("PRAGMA table_info(invoices)")}
for col in ("trade", "disc_cash", "disc_gold"):
    if col in have:
        con.execute(f"ALTER TABLE invoices DROP COLUMN {col}")
con.commit()
con.close()
r, e, _t = attempt(lambda: storage.restore(old, staged=True))
restart("fac-1")
with db(readonly=True) as c:
    have = {r[1] for r in c.execute("PRAGMA table_info(invoices)")}
work(1)
check(f"تُستعاد وتُرقّى وتعمل (نقصتها {len(drop)} جداول وأعمدة)", not e and count() == 8 and "trade" in have
      and len(drop) >= 3, (e, count(), drop))

print("── 10) القاعدة المشتركة قبل أي حساب")
use(None)
shared = BASE / "data" / "gold_erp.db"
for x in ("", "-wal", "-shm"):
    pathlib.Path(str(shared) + x).unlink(missing_ok=True)
hold = BASE / "data" / "tenants"
hold.rename(BASE / "data" / "tenants_x")             # جهازٌ بلا حسابات بعد
tenant_db._MADE.clear()
main.prepare_steps()[1][1]()                         # إنشاء الجداول
for _l, f in main.prepare_steps()[:-1]:
    f()
work(2)
storage.make_backup("manual")
use(None)
for x in ("", "-wal", "-shm"):
    pathlib.Path(str(shared) + x).unlink(missing_ok=True)
for _l, f in main.prepare_steps()[:-1]:
    f()
check("مفقودة وهي قاعدة العمل: تُستعاد عند الإقلاع قبل إنشاء الجداول", count() == 2, count())
use(None)
shutil.rmtree(BASE / "data" / "tenants", ignore_errors=True)
(BASE / "data" / "tenants_x").rename(hold)
for x in ("", "-wal", "-shm"):
    pathlib.Path(str(shared) + x).unlink(missing_ok=True)
for _l, f in main.prepare_steps()[:-1]:
    f()
check("والحسابات على الجهاز: لا تعود بياناتٌ مشتركة قديمة لغير صاحبها", count() == 0, count())

print("── 11) النافذة نفسها")
from PyQt5 import QtWidgets  # noqa: E402

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
from ui import backups_dialog as bd  # noqa: E402

restart("fac-1")
SAID, GO = [], []
bd.ask = lambda *a, **k: True
bd.info = lambda _p, t, *a, **k: SAID.append(t)
bd.err = lambda _p, t, *a, **k: SAID.append("✘ " + str(t))
bd.restart_app = lambda: GO.append(1)
d = bd.BackupsDialog()
d.table.setCurrentCell(next(i for i, r in enumerate(d.rows) if r["path"] == A5), 0)
d.restore()
check("اختيار نسخةٍ يجهّزها ثم يُعاد التشغيل وحده", GO == [1] and d.restored and "✘" not in "".join(SAID), SAID)
d = bd.BackupsDialog()                               # غيّر رأيه قبل إعادة التشغيل
d.table.setCurrentCell(next(i for i, r in enumerate(d.rows) if r["path"] == B7), 0)
d.restore()
restart("fac-1")
check("واختيار نسخةٍ أخرى قبلها: الأخيرة هي التي تُركَّب", GO == [1, 1] and count() == 7, (SAID, count()))
from types import SimpleNamespace  # noqa: E402

from ui import main_window as mw  # noqa: E402

TOLD = []
mw.info = lambda _p, t, *a, **k: TOLD.append(t)
me = SimpleNamespace(user={"recovered": "كان ملف البيانات مفقوداً"})
mw.MainWindow._say_recovered(me)
mw.MainWindow._say_recovered(me)
mw.MainWindow._say_recovered(SimpleNamespace(user={"username": "ali"}))
check("وما استُعيد وحده يُقال بعد الدخول مرةً واحدة، وإلا فلا رسالة", len(TOLD) == 1, TOLD)
check("لا بقايا مؤقتة", not litter(), litter())
use(None)
print(f"\nالنتيجة: {len(OK)} ✔   {len(BAD)} ✘")
sys.stdout.flush()
shutil.rmtree(T.parent, ignore_errors=True)
os._exit(1 if BAD else 0)
