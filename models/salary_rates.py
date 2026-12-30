# -*- coding: utf-8 -*-
"""الراتب الأساسي بشهر بدايته (5.12.145).

طلب صاحب النظام: «عندما أغيّر راتب حساب يُعتمد راتبه من الشهر المغيَّر
وباقي الأشهر القادمة بالراتب الجديد» — وكل شهرٍ مضى يبقى براتبه.

كان الراتب رقماً واحداً في بطاقة الموظف: تغييره في جدول شهرٍ لا يصل إلى
الشهر الذي بعده، وتغييره في البطاقة يغيّر الأشهر الماضية التي لم تُحفظ.

الآن لكل تغييرٍ شهرُ بدايته، وراتبُ الشهر آخرُ تغييرٍ بدأ فيه أو قبله:

    employee_id | from_period | basic
    7           | ''          | 2500     ← ما كان عليه قبل أول تغيير
    7           | 2026-12     | 3000     ← من ديسمبر وما بعده

وبطاقة الموظف تحمل آخر راتبٍ له. ومن لم يتغيّر راتبه قطّ لا سطر له هنا:
راتبه ما في بطاقته. وصفرٌ يُكتب لشهرٍ (إجازةٌ بلا راتب) يخصّ شهره وحده.
"""
import datetime as _dt

from services.audit import log_action
from services import numfmt as _nf

SCHEMA = """
CREATE TABLE IF NOT EXISTS salary_rates(
  employee_id INTEGER NOT NULL,
  from_period TEXT NOT NULL,
  basic REAL NOT NULL,
  resume INTEGER DEFAULT 0,
  created_by TEXT,
  created_at TEXT DEFAULT (datetime('now','localtime')),
  PRIMARY KEY(employee_id, from_period)
)
"""
FIRST = ""                       # «منذ البداية» — يسبق كل شهر


_SEEDED = "mfg.salary_rates"       # قُرئت رواتب الأشهر السابقة سجلّاً


def ensure_schema(conn):
    conn.execute(SCHEMA)


def ready(conn):
    """قبل أول تغييرٍ في قاعدةٍ لم تُقرأ أشهرها بعد (نسخةٌ مستعادة مثلاً)."""
    from models import fiscal
    ensure_schema(conn)
    if fiscal.get_setting(conn, _SEEDED, "") != "1":
        seed(conn)
        fiscal.set_setting(conn, _SEEDED, "1", None)


def _rows(conn, employee_id):
    try:
        return conn.execute(
            "SELECT from_period, basic FROM salary_rates WHERE employee_id=?"
            " ORDER BY from_period", (int(employee_id),)).fetchall()
    except Exception:            # قاعدةٌ لم تُرقَّ بعد (قراءةٌ فقط)
        return []


def card(conn, employee_id):
    """الراتب في بطاقة الموظف."""
    r = conn.execute("SELECT basic_salary FROM employees WHERE id=?",
                     (int(employee_id),)).fetchone()
    return round(float((r["basic_salary"] if r else 0) or 0), 2)


def at(conn, employee_id, period):
    """راتبه الأساسي في شهرٍ بعينه."""
    out = None
    for r in _rows(conn, employee_id):
        if r["from_period"] <= period:
            out = float(r["basic"] or 0)
    return card(conn, employee_id) if out is None else round(out, 2)


def _put(conn, employee_id, period, basic, username, resume=0):
    conn.execute(
        "INSERT INTO salary_rates(employee_id,from_period,basic,created_by,"
        "resume) VALUES(?,?,?,?,?) ON CONFLICT(employee_id,from_period) DO"
        " UPDATE SET basic=excluded.basic, created_by=excluded.created_by,"
        " resume=excluded.resume, created_at=datetime('now','localtime')",
        (int(employee_id), period, round(float(basic), 2), username,
         int(resume)))


def set_from(conn, employee_id, period, basic, username, last=False):
    """راتبٌ جديد من `period` وما بعده — والأشهر قبله على ما كانت.

    تغييرٌ أحدث سُجّل لشهرٍ بعده يبقى من شهره؛ و`last` (من بطاقة الموظف)
    يجعله آخر راتبٍ له: ما سُجّل لأشهرٍ بعده يُلغى. يعيد True إن تغيّر."""
    ready(conn)
    eid, basic = int(employee_id), round(float(basic or 0), 2)
    rows = _rows(conn, eid)
    later = [r["from_period"] for r in rows if r["from_period"] > period]
    if last and later:
        conn.execute("DELETE FROM salary_rates WHERE employee_id=? AND"
                     " from_period>?", (eid, period))
        rows = _rows(conn, eid)
        later = []
    old = at(conn, eid, period)
    if abs(old - basic) < 0.005:
        _sync_card(conn, eid)
        return False
    if not rows:
        _put(conn, eid, FIRST, old, username)
    _put(conn, eid, period, basic, username)
    nxt = next_period(period)
    if not basic:
        # صفرٌ لهذا الشهر وحده: يعود راتبه من الشهر الذي بعده
        if nxt not in later:
            _put(conn, eid, nxt, old, username, resume=1)
    else:
        conn.execute("DELETE FROM salary_rates WHERE employee_id=? AND"
                     " from_period=? AND resume=1", (eid, nxt))
    _sync_card(conn, eid)
    log_action(conn, username, "update", "employees", eid,
               f"الراتب الأساسي من {period}: {_nf.f2(old)} ←"
               f" {_nf.f2(basic)}")
    if basic:
        _later_years(conn, eid, old, basic)
    return True


def _later_years(conn, eid, old, new):
    """سنةٌ مستقلة بدأت من قبل: راتبُه فيها يتبع التغيير (بعد ثبوته) — إن
    كان فيها على الراتب القديم نفسه؛ وما عُدّل فيها وحدها يبقى."""
    try:
        from database.database import after_commit
        from services import year_db
        name = conn.execute("SELECT name FROM employees WHERE id=?",
                            (eid,)).fetchone()["name"]
        here = conn.execute("PRAGMA database_list").fetchone()[2]
        paths = _after(year_db, here)
    except Exception:            # noqa: BLE001
        return
    if paths:
        after_commit(lambda: [_carry(p, eid, name, old, new)
                              for p in paths])


def _after(year_db, here):
    """قواعد السنوات التي بعد القاعدة `here`."""
    import os
    fresh = year_db.fresh_years()
    alls = [year_db.main_db_path()] + [year_db.year_db_path(y)
                                       for y in fresh]
    real = [os.path.realpath(str(p)) for p in alls]
    h = os.path.realpath(here or "")
    if h not in real:
        return []
    return [p for p in real[real.index(h) + 1:] if os.path.isfile(p)]


def _carry(path, eid, name, old, new):
    import sqlite3
    c = sqlite3.connect(path, timeout=10)
    try:
        c.row_factory = sqlite3.Row
        c.execute("BEGIN IMMEDIATE")
        e = c.execute("SELECT name FROM employees WHERE id=? AND"
                      " is_deleted=0", (eid,)).fetchone()
        rows = _rows(c, eid)
        first = rows[0] if rows else None
        cur = float(first["basic"]) if first else card(c, eid)
        if e and e["name"] == name and abs(cur - old) < 0.005:
            if first:
                # من أول السنة حتى أول تغييرٍ سُجّل فيها
                for r in rows:
                    if abs(float(r["basic"]) - old) >= 0.005:
                        break
                    c.execute("UPDATE salary_rates SET basic=? WHERE"
                              " employee_id=? AND from_period=?",
                              (new, eid, r["from_period"]))
                _sync_card(c, eid)
            else:
                c.execute("UPDATE employees SET basic_salary=? WHERE id=?",
                          (new, eid))
                c.execute("UPDATE entities SET basic_salary=? WHERE"
                          " employee_id=?", (new, eid))
        c.execute("COMMIT")
    finally:
        c.close()


def _sync_card(conn, eid):
    """بطاقة الموظف = آخر راتبٍ له."""
    rows = _rows(conn, eid)
    if not rows:
        return
    v = round(float(rows[-1]["basic"] or 0), 2)
    conn.execute("UPDATE employees SET basic_salary=? WHERE id=?", (v, eid))
    conn.execute("UPDATE entities SET basic_salary=? WHERE employee_id=?",
                 (v, eid))


def this_period():
    """الشهر الجاري في السنة المفتوحة."""
    try:
        from services import year_db
        return year_db.ref_today().isoformat()[:7]
    except Exception:            # noqa: BLE001
        return _dt.date.today().isoformat()[:7]


def card_changed(conn, employee_id, old, new, username):
    """تغيّر الراتب في بطاقة الموظف: يسري من الشهر الجاري وما بعده.

    ومن أُنشئت بطاقته هذا الشهر ولم يُسجَّل له راتبٌ بعد: تصحيحٌ لا
    تغيير — فلا تاريخَ يُحفظ لرقمٍ كُتب خطأً."""
    old, new = round(float(old or 0), 2), round(float(new or 0), 2)
    if abs(old - new) < 0.005:
        return False
    ready(conn)
    eid, now = int(employee_id), this_period()
    e = conn.execute("SELECT created_at FROM employees WHERE id=?",
                     (eid,)).fetchone()
    used = conn.execute("SELECT 1 FROM mfg_salaries WHERE employee_id=?"
                        " LIMIT 1", (eid,)).fetchone()
    if not used and not _rows(conn, eid) and \
            str((e["created_at"] if e else "") or "")[:7] >= now:
        return False
    if not _rows(conn, eid):
        _put(conn, eid, FIRST, old, username)
    return set_from(conn, eid, now, new, username, last=True)


def _card_edited_after(conn, employee_id, stamp):
    """أعُدّلت بطاقته بعد `stamp`؟ (سجلّ العمليات)"""
    try:
        return bool(conn.execute(
            "SELECT 1 FROM audit_log a JOIN entities e ON e.id=a.record_id"
            " WHERE a.table_name='entities' AND a.action='update'"
            " AND e.employee_id=? AND a.created_at>? LIMIT 1",
            (int(employee_id), str(stamp or ""))).fetchone())
    except Exception:            # noqa: BLE001
        return False


def next_period(period):
    y, m = (int(x) for x in period.split("-")[:2])
    return f"{y + m // 12:04d}-{m % 12 + 1:02d}"


def seed(conn):
    """مرّةً لكل موظف: رواتبه كما حُفظت في أشهره السابقة تصير سجلَّه —
    فلا يتغيّر رقمُ شهرٍ محفوظ بهذا الإصدار.

    وآخر شهرٍ محفوظ إن خالف البطاقة: راتبٌ **زِيد** في جدول الشهر يستمر لما
    بعده (كان يعود إلى البطاقة)؛ وراتبٌ أقلّ منها، أو بطاقةٌ عُدّلت بعده،
    فالبطاقة هي الراتب من الشهر التالي — كما كان يظهر."""
    ensure_schema(conn)
    n = 0
    have = {r["employee_id"] for r in conn.execute(
        "SELECT DISTINCT employee_id FROM salary_rates")}
    rows = {}
    for r in conn.execute(
            "SELECT employee_id, period, COALESCE(basic_salary,0) basic_salary,"
            " updated_at FROM mfg_salaries"
            # صفٌّ أنشأه الترحيل وحده (بلا بنود) لا راتبَ فيه يُقرأ
            " WHERE COALESCE(basic_salary,0)<>0 OR"
            " (COALESCE(net_salary,0)=0 AND COALESCE(is_posted,0)=0)"
            " ORDER BY period"):
        rows.setdefault(r["employee_id"], []).append(r)
    for eid, months in rows.items():
        if eid in have:
            continue
        cur, last, changes, prev = None, None, [], ""
        for r in months:
            b = round(float(r["basic_salary"]), 2)
            if cur == 0 and last and next_period(prev) < r["period"]:
                changes.append((next_period(prev), last))
                cur = last                # صفرُ شهرٍ لا يمتدّ لما بعده
            if cur is None or abs(b - cur) >= 0.005:
                changes.append((FIRST if cur is None else r["period"], b))
                cur = b
            last, prev = (b or last), r["period"]
        c = card(conn, eid)
        if c and abs(c - cur) >= 0.005 and (
                cur < c or _card_edited_after(conn, eid,
                                              months[-1]["updated_at"])):
            changes.append((next_period(months[-1]["period"]), c))
        if len(changes) < 2 and abs(c - cur) < 0.005:
            continue                     # لم يتغيّر قطّ: بطاقته تكفي
        for per, b in changes:
            _put(conn, eid, per, b, "system")
        n += 1
    return n
