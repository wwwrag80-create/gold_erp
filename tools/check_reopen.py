# -*- coding: utf-8 -*-
"""إغلاق البرنامج وفتحه لا يغيّر شيئاً (5.12.123):  python3 tools/check_reopen.py

خطوات بدء التشغيل ترقّي القاعدة وتُكمل ما ينقصها في كل فتح. فإن أضافت إلى قيدٍ
قائمٍ أو غيّرت اسماً تغيّرت الأرقام وحدها — وهذا ما كان: فاتورة المشتريات يُضاف
إلى قيدها وزنٌ في «إيرادات مبيعات ذهب»، واسم صندوق الكسر يعود كما كان.
هنا: كل أنواع العمليات، ثم يُفتح البرنامج مرتين، ويُقارن كل جدولٍ صفاً صفاً.
"""
import os
import shutil
import sys
import tempfile

T = tempfile.mkdtemp(prefix="reopen_")
os.environ["GOLD_ERP_DATA_DIR"] = os.environ["JADEITE_DATA_DIR"] = T
os.environ["QT_QPA_PLATFORM"] = "offscreen"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [ROOT, os.path.join(ROOT, "tools")]
os.chdir(ROOT)

import full_seed  # noqa: E402
import main  # noqa: E402
from database.database import close_thread_connection, db  # noqa: E402
from services import tenant_db  # noqa: E402

BAD = [0]
# ما يُكتب عند كل فتحٍ بطبيعته: السجلّ وأوقات الترقية
SKIP = {"audit_log", "sqlite_sequence", "sqlite_stat1"}


def check(name, cond, info=None):
    BAD[0] += not cond
    print(f"  {'✔' if cond else '✘'} {name}" + ("" if cond else f"  [{info}]"))


def boot():
    close_thread_connection()
    for _label, step in main.prepare_steps():
        step()


def snap():
    out = {}
    with db(readonly=True) as c:
        for (t,) in c.execute("SELECT name FROM sqlite_master WHERE"
                              " type='table'").fetchall():
            if t not in SKIP and not t.startswith("sqlite_"):
                out[t] = sorted((tuple(r) for r in c.execute(
                    f'SELECT * FROM "{t}"')), key=repr)
    return out


try:
    tenant_db.set_active_tenant("acc-x")
    boot()
    with db() as c:
        sk = full_seed.seed(c, n_wo=12).get("skipped")
        c.execute("UPDATE accounts SET name='خزنة الكسر عندي', name_locked=1"
                  " WHERE code='1310'")
    check("كل أنواع العمليات سُجّلت", not sk, sk)
    a = snap()
    with db(readonly=True) as c:
        names = [tuple(r) for r in c.execute(
            "SELECT id,code,name,is_active FROM accounts ORDER BY id")]
    check("وفيها مشتريات ومرتجعها ومبيعات ومرتجعها",
          len(a["invoices"]) >= 4 and len(a["journal_lines"]) > 60)
    for n in (1, 2):
        boot()
        b = snap()
        diff = {t: [r for r in b.get(t, []) if r not in a.get(t, [])][:3]
                for t in set(a) | set(b) if a.get(t) != b.get(t)}
        led = {t: diff[t] for t in ("journal_lines", "journal_entries",
                                    "invoices", "work_orders", "vouchers")
               if t in diff}
        check(f"الفتح {n}: القيود والفواتير والسندات والأطقم كما هي", not led,
              led)
        with db(readonly=True) as c:
            now = [tuple(r) for r in c.execute(
                "SELECT id,code,name,is_active FROM accounts ORDER BY id")]
        check(f"الفتح {n}: وأسماء الحسابات وأرقامها", now == names,
              [x for x in now if x not in names][:3])
        # الفتح الأول يُكمل الناقص (مستوى الحساب في الشجرة، رقم سند الوارد)
        if n > 1:
            check(f"الفتح {n}: وبقية الجداول ({len(b)} جدولاً)", not diff,
                  diff)
        a = b
    with db(readonly=True) as c:
        wrong = c.execute(
            "SELECT COUNT(*) FROM journal_lines l JOIN journal_entries e ON"
            " e.id=l.entry_id AND e.source_table='invoices' JOIN invoices i ON"
            " i.id=e.source_id AND i.trade='purchase' JOIN accounts a ON"
            " a.id=l.account_id WHERE a.code IN ('4110','4910','4950')"
            ).fetchone()[0]
    check("ولا وزن مشترياتٍ في إيرادات المبيعات", wrong == 0, wrong)
finally:
    close_thread_connection()
    shutil.rmtree(T, ignore_errors=True)
print("\n" + ("✔ لا يتغيّر شيء" if not BAD[0] else f"{BAD[0]} ✘"))
sys.stdout.flush()
os._exit(1 if BAD[0] else 0)
