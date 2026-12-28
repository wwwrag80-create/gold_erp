# -*- coding: utf-8 -*-
"""تنظيف أوزان المشتريات من حسابات مبيعات الذهب (5.12.125):
    python3 tools/check_purchase_clean.py

قاعدةٌ فيها كل أنواع العمليات، يُضاف إلى قيود مشترياتها ما كانت الإصدارات
السابقة تضيفه عند الفتح، ثم يُفتح البرنامج: يجب أن تعود كما كانت قبل الإضافة
صفاً صفاً — ولا يُمسّ غيرها، وتبقى نسخةٌ احتياطية بما كان.
"""
import os
import shutil
import sqlite3
import sys
import tempfile
from pathlib import Path

T = tempfile.mkdtemp(prefix="pclean_")
os.environ["GOLD_ERP_DATA_DIR"] = os.environ["JADEITE_DATA_DIR"] = T
os.environ["QT_QPA_PLATFORM"] = "offscreen"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [ROOT, os.path.join(ROOT, "tools")]
os.chdir(ROOT)

import full_seed  # noqa: E402
import main  # noqa: E402
from database.database import close_thread_connection, db  # noqa: E402
from models import (doc_delete, doc_restore, fiscal, integrity,  # noqa: E402
                    purchase_pair)  # noqa: E402
from services import login_flow, storage, tenant_db  # noqa: E402

BAD = [0]
# نسخ هذا الفحص في مجلده وحده — لا بين نسخ الجهاز
BK = Path(T) / "backups"
BK.mkdir()
storage.backup_dir = lambda: BK


def check(name, cond, info=None):
    BAD[0] += not cond
    print(f"  {'✔' if cond else '✘'} {name}" + ("" if cond else f"  [{info}]"))


def boot():
    close_thread_connection()
    for _label, step in main.prepare_steps():
        step()


def snap(c=None):
    q = ("SELECT entry_id, account_id, gold_debit, gold_credit, cash_debit,"
         " cash_credit, line_desc FROM journal_lines ORDER BY id")
    if c is not None:
        return [tuple(r) for r in c.execute(q)]
    with db(readonly=True) as c:
        return [tuple(r) for r in c.execute(q)]


def balances():
    with db(readonly=True) as c:
        return {r[0]: (r[1], r[2]) for r in c.execute(
            "SELECT a.code, ROUND(SUM(l.gold_debit-l.gold_credit),3),"
            " ROUND(SUM(l.cash_debit-l.cash_credit),2) FROM journal_lines l"
            " JOIN accounts a ON a.id=l.account_id JOIN journal_entries e ON"
            " e.id=l.entry_id AND e.is_deleted=0 GROUP BY a.code")}


def spoil(only=None):
    """ما كان `restore_gold_sale_pair` يفعله بالمشتريات حتى 5.12.122."""
    n = 0
    with db() as c:
        ids = {r[0]: r[1] for r in c.execute(
            "SELECT code, id FROM accounts WHERE code IN"
            " ('4110','4910','4950')")}
        for r in c.execute(
                "SELECT i.kind, i.total_weight w, e.id eid FROM invoices i"
                " JOIN journal_entries e ON e.source_table='invoices' AND"
                " e.source_id=i.id WHERE i.trade='purchase' AND"
                " i.total_weight>0.0005").fetchall():
            if only and r["eid"] not in only:
                continue
            w = round(float(r["w"]), 3)
            two = ([(ids["4950"], w, 0.0, "الذهب المسلَّم من المخزون"),
                    (ids["4110"], 0.0, w, "إيراد مبيعات ذهب (وزناً)")]
                   if r["kind"] == "sale" else
                   [(ids["4910"], w, 0.0, "مردودات مبيعات ذهب (وزناً)"),
                    (ids["4950"], 0.0, w, "عودة الذهب إلى المخزون")])
            for a, d, k, s in two:
                c.execute("INSERT INTO journal_lines(entry_id,account_id,"
                          "gold_debit,gold_credit,line_desc) VALUES(?,?,?,?,?)",
                          (r["eid"], a, d, k, s))
            n += 1
    return n


def saved():
    return [b for b in storage.list_backups()
            if b["reason"] == purchase_pair.REASON]


try:
    tenant_db.set_active_tenant("acc-x")
    boot()
    with db() as c:
        sk = full_seed.seed(c, n_wo=12).get("skipped")
    check("كل أنواع العمليات سُجّلت", not sk, sk)
    boot()
    good, bal = snap(), balances()
    with db(readonly=True) as c:
        kinds = {r[0] for r in c.execute(
            "SELECT kind FROM invoices WHERE trade='purchase'")}
        sales = c.execute(
            "SELECT COUNT(*) FROM journal_lines WHERE line_desc IN"
            " ('إيراد مبيعات ذهب (وزناً)','مردودات مبيعات ذهب (وزناً)')"
            ).fetchone()[0]
    check("فيها مشتريات ومرتجعها، ومبيعاتٌ لها زوجها الصحيح",
          kinds == {"sale", "sale_return"} and sales > 0, (kinds, sales))
    check("ولا نسخة ولا حذف حين لا خطأ", not saved(), saved())

    print("▸ ما أضافته الإصدارات السابقة يُحذف وحده")
    # وأحدُ القيود محذوفٌ في سلة المحذوفات (حذفُ المستخدم من البرنامج)
    with db(readonly=True) as c:
        gone = c.execute(
            "SELECT e.id FROM journal_entries e JOIN invoices i ON"
            " i.id=e.source_id AND i.trade='purchase' AND"
            " i.kind='sale' WHERE e.source_table='invoices' AND"
            " e.is_deleted=0 ORDER BY e.id DESC LIMIT 1").fetchone()[0]
    doc_delete.delete_document(gone, "admin")
    good = snap()
    n = spoil()
    wrong = snap()
    check(f"أُفسد {n} قيد مشتريات كما كان يحدث", n >= 2
          and len(wrong) == len(good) + 2 * n)
    # النسخة لا تُؤخذ ⇒ لا حذف، ويُعاد في الفتح التالي
    real, storage.make_backup = storage.make_backup, lambda *a, **k: None
    boot()
    storage.make_backup = real
    check("تعذّرت النسخة الاحتياطية ⇒ لا يُحذف شيء", snap() == wrong)
    boot()
    check("الفتح: كل القيود كما كانت قبل الخطأ — سطراً سطراً", snap() == good,
          len(snap()) - len(good))
    doc_restore.restore_document(gone, "admin")
    good = snap()
    check("وكل الأرصدة (عملاء · موردون · مخزون · مبيعات) كما كانت",
          balances() == bal,
          {k: (bal.get(k), v) for k, v in balances().items()
           if bal.get(k) != v})
    with db(readonly=True) as c:
        rep = integrity.verify(c, full=True)
        logs = c.execute("SELECT COUNT(*) FROM audit_log WHERE"
                         " action='purchase_pair_clean'").fetchone()[0]
    check("سلامة سجل القيود سليمة بعده", rep.get("ok"), rep)
    check("وسُجّل كل قيدٍ في سجل التدقيق", logs == n + 1, logs)
    b = saved()
    check("ونسخةٌ احتياطية واحدة قبل الحذف", len(b) == 1, b)
    con = sqlite3.connect(f"file:{b[0]['path']}?mode=ro", uri=True)
    check("فيها ما حُذف كله", snap(con) == wrong)
    con.close()
    for _ in range(2):
        boot()
    check("والفتح بعده لا يغيّر شيئاً ولا يأخذ نسخة", snap() == good
          and len(saved()) == 1)
    storage.purge_old(keep=0)
    check("ولا تُحذف هذه النسخة مع النسخ القديمة", len(saved()) == 1)

    print("▸ ما لا يُمسّ")
    # زوجٌ ناقص أو غيّره المستخدم ليس مما أضافه البرنامج
    spoil(only={gone})
    with db() as c:
        c.execute("UPDATE journal_lines SET gold_debit=gold_debit+1 WHERE"
                  " entry_id=? AND line_desc IN ('الذهب المسلَّم من المخزون',"
                  "'مردودات مبيعات ذهب (وزناً)')", (gone,))
    a = snap()
    boot()
    check("سطران غير متساويين يُتركان", snap() == a)
    with db() as c:
        c.execute("DELETE FROM journal_lines WHERE id IN (SELECT id FROM"
                  " journal_lines WHERE entry_id=? ORDER BY id DESC LIMIT 2)",
                  (gone,))
        day = c.execute("SELECT entry_date FROM journal_entries WHERE id=?",
                        (gone,)).fetchone()[0][:10]
    check("أُعيد كما كان", snap() == good)
    spoil(only={gone})
    with db() as c:
        fiscal.set_lock(c, day, "admin")
    a = snap()
    boot()
    check("فاتورةٌ في سنةٍ مقفلة لا تُمسّ", snap() == a)
    with db() as c:
        fiscal.set_lock(c, "", "admin")

    print("▸ وعند الدخول بالحساب (نسخة قديمة استُعيدت)")
    close_thread_connection()
    login_flow.bootstrap_tenant_db()
    check("تُنظَّف عند الدخول", snap() == good)
finally:
    close_thread_connection()
    shutil.rmtree(T, ignore_errors=True)
print("\n" + ("✔ نُظّفت أوزان المشتريات وحدها" if not BAD[0]
              else f"{BAD[0]} ✘"))
sys.stdout.flush()
os._exit(1 if BAD[0] else 0)
