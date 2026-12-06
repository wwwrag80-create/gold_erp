# -*- coding: utf-8 -*-
"""ملخص قسم التصنيع (5.12.15) — لشهرٍ أو لفترةٍ مخصّصة.

١) فواقد الورشة: خياس كل قسمٍ (المصنعين · المركبين) من «إنتاج العمال»
   وإجماليها — ومعها فواقد الورشة المسجّلة في الدفتر للمقارنة.
٢) رصيد خزينة التصنيع في دفتر الأستاذ (`reports.treasury_flow`):
     رصيد بداية الفترة − الوارد (التوريد) + الفصوص والأحجار − فواقد الورشة
     + الذهب الداخل (المصروف) [± حركات أخرى] = رصيد نهاية الفترة
   ورصيد النهاية هو رصيد الأستاذ نفسه دائماً.
٣) سطرٌ يدوي بالأعمدة نفسها للمطابقة — يُحفظ لكل فترة، ويُحسب رصيد
   نهايته بالمعادلة نفسها، ويظهر الفرق عن النظام.
"""
import calendar
import datetime as _dt

COLS = ("opening", "supply", "stones", "losses", "gold", "other")
LABELS = {"opening": "رصيد بداية الفترة", "supply": "الوارد خلال الفترة",
          "stones": "الفصوص والأحجار", "losses": "فواقد الورشة",
          "gold": "الذهب الداخل (المصروف)", "other": "حركات أخرى",
          "closing": "رصيد نهاية الفترة"}
SIGNS = {"supply": "−", "stones": "+", "losses": "−", "gold": "+",
         "other": "±"}

SCHEMA = """
CREATE TABLE IF NOT EXISTS mfg_dept_manual(
  key TEXT PRIMARY KEY,
  opening REAL DEFAULT 0,
  supply REAL DEFAULT 0,
  stones REAL DEFAULT 0,
  losses REAL DEFAULT 0,
  gold REAL DEFAULT 0,
  other REAL DEFAULT 0,
  updated_at TEXT DEFAULT (datetime('now','localtime'))
)
"""


def month_range(period):
    """«YYYY-MM» ← (أول يوم، آخر يوم)."""
    y, m = (int(x) for x in str(period).split("-")[:2])
    return (f"{y:04d}-{m:02d}-01",
            f"{y:04d}-{m:02d}-{calendar.monthrange(y, m)[1]:02d}")


def months_between(d1, d2):
    """شهور الفترة («YYYY-MM») من تاريخها الأول إلى الآخر."""
    a = _dt.date.fromisoformat(str(d1)[:10]).replace(day=1)
    b = _dt.date.fromisoformat(str(d2)[:10]).replace(day=1)
    out = []
    while a <= b and len(out) < 240:
        out.append(f"{a.year:04d}-{a.month:02d}")
        a = (a.replace(day=28) + _dt.timedelta(days=4)).replace(day=1)
    return out


def closing_of(v):
    """المعادلة نفسها للنظام وللسطر اليدوي."""
    g = {k: float(v.get(k) or 0) for k in COLS}
    return round(g["opening"] - g["supply"] + g["stones"] - g["losses"]
                 + g["gold"] + g["other"], 3)


def system(conn, d1, d2):
    """أرقام الدفتر (بمكافئ 18) — من حركة خزينة التصنيع نفسها."""
    from models import reports
    r = reports.treasury_flow(conn, d1, d2)
    t = r["totals"]
    out = {"opening": r["opening"], "supply": t["supply"],
           "stones": t["stones"], "losses": t["losses"], "gold": t["gold"],
           "other": t["other"], "closing": r["closing"],
           "ledger_closing": r["ledger_closing"],
           "gold_issued": r["gold_issued"],
           "gold_received": r["gold_received"], "counts": r["counts"]}
    return out


def losses(conn, d1, d2):
    from models import worker_production as wp
    secs = wp.section_losses(conn, months_between(d1, d2))
    tot = {k: round(sum(s[k] for s in secs), 3)
           for k in ("remaining", "ref750", "loss_pos", "section_loss",
                     "production")}
    tot["workers"] = sum(s["workers"] for s in secs)
    return secs, tot


# (5.12.17) جدول الفواقد: اسم الفاقد وكمّه فقط — خياس كل قسمٍ من
# «إنتاج العمال»، ثم فواقد الورشة المسجّلة في الدفتر (عملية «فواقد
# الورشة»)، ثم إجماليها. الأوزان بمكافئ 18 (تُعرض بعيار المصنع).
LOSS_LABELS = {"maker": "فاقد المصنعين", "setter": "فاقد المركبين"}
LEDGER_LOSS = "فواقد الورشة (الدفتر)"
LOSS_TOTAL = "إجمالي الفواقد"


def loss_rows(secs, sysv):
    rows = [{"key": s["section"],
             "label": LOSS_LABELS.get(s["section"], f"فاقد {s['label']}"),
             "v18": round(float(s.get("loss18", s["section_loss"]) or 0), 3),
             "src": "إنتاج العمال"} for s in secs]
    rows.append({"key": "ledger", "label": LEDGER_LOSS,
                 "v18": round(float(sysv.get("losses") or 0), 3),
                 "src": "الدفتر", "count": (sysv.get("counts") or {}).get(
                     "losses", 0)})
    return rows, round(sum(r["v18"] for r in rows), 3)


def _key(d1, d2):
    return f"{d1}|{d2}"


def manual(conn, d1, d2):
    try:
        r = conn.execute("SELECT * FROM mfg_dept_manual WHERE key=?",
                         (_key(d1, d2),)).fetchone()
    except Exception:
        r = None
    if r is None:
        return None
    return {k: float(r[k] or 0) for k in COLS}


def save_manual(conn, d1, d2, vals, username=None):
    conn.execute(SCHEMA)
    v = [float(vals.get(k) or 0) for k in COLS]
    conn.execute(
        "INSERT INTO mfg_dept_manual(key," + ",".join(COLS) + ")"
        " VALUES(?" + ",?" * len(COLS) + ") ON CONFLICT(key) DO UPDATE SET "
        + ", ".join(f"{k}=excluded.{k}" for k in COLS)
        + ", updated_at=datetime('now','localtime')", [_key(d1, d2)] + v)
    try:
        from services.audit import log_action
        log_action(conn, username, "update", "mfg_dept_manual", None,
                   f"مطابقة خزينة التصنيع {d1} ← {d2}")
    except Exception:
        pass
