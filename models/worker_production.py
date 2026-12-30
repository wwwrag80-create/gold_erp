# -*- coding: utf-8 -*-
"""إنتاج العمال (5.12.12) — المصنّعون والمركّبون، جدولٌ يُدخل يدوياً.

لكل شهرٍ ولكل قسم (مصنّعين · مركّبين) أسطرٌ باسم العامل:
  الصرف · القبض · الليز · البوليش · شغل (١) · شغل (٢) — تُدخل
  ذهب باقي   = الصرف − القبض − الليز − البوليش − شغل ١ − شغل ٢
  مسموح (١)  = شغل ١ × نسبة المسموح الأولى ٪   (٨٪ افتراضاً)
  مسموح (٢)  = شغل ٢ × نسبة المسموح الثانية ٪  (٤٪ افتراضاً)
  ذهب صافي   = ذهب باقي − مسموح ١ − مسموح ٢
  السلك الراجع · عيار الفحص — تُدخل (العيار بالألف: 750، أو بالقيراط: 18)
  المرجع ع   = السلك الراجع × عيار الفحص ÷ ع — «ع» عيار المرجع فوق الجدول
               (750 افتراضاً) واسم العمود يتبعه («المرجع 875»…)
  الإنتاج    = شغل ١ + شغل ٢
  الخياس     = المرجع − ذهب صافي                                   (5.12.14)
  وتحت الجدول خياس القسم = Σ ذهب باقي − Σ المرجع − Σ الخياس الموجب

ونسبتا المسموح والعيار الافتراضي محفوظةٌ لكل شهرٍ وقسم — فتغييرها في
شهرٍ لا يغيّر حساب شهرٍ مضى، والشهر الجديد يبدأ بآخر ما استُعمل.

جدول عملٍ للقسم: لا قيد فيه ولا يمسّ الحسابات.
"""

SECTIONS = {"maker": "المصنعين", "setter": "المركبين"}
REF = 750.0
DEFAULTS = {"rate1": 8.0, "rate2": 4.0, "karat": 750.0}

# الحقول المُدخلة بترتيبها في الجدول
INPUTS = ("issued", "received", "laser", "polish", "work1", "work2",
          "wire", "karat")

SCHEMA = """
CREATE TABLE IF NOT EXISTS worker_production(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  period TEXT NOT NULL,
  section TEXT NOT NULL,
  seq INTEGER DEFAULT 0,
  name TEXT DEFAULT '',
  issued REAL DEFAULT 0,
  received REAL DEFAULT 0,
  laser REAL DEFAULT 0,
  polish REAL DEFAULT 0,
  work1 REAL DEFAULT 0,
  work2 REAL DEFAULT 0,
  wire REAL DEFAULT 0,
  karat REAL DEFAULT 750,
  updated_at TEXT DEFAULT (datetime('now','localtime'))
);
CREATE INDEX IF NOT EXISTS ix_worker_production
  ON worker_production(period, section, seq);
CREATE TABLE IF NOT EXISTS worker_production_rates(
  period TEXT NOT NULL,
  section TEXT NOT NULL,
  rate1 REAL DEFAULT 8,
  rate2 REAL DEFAULT 4,
  karat REAL DEFAULT 750,
  PRIMARY KEY(period, section)
);
"""


def ensure_schema(conn):
    for stmt in SCHEMA.split(";"):
        if stmt.strip():
            conn.execute(stmt)


def _exists(conn):
    return conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND"
        " name='worker_production'").fetchone() is not None


def fineness(karat):
    """العيار بالألف: 750 كما هو، و18 قيراطاً ← 750 (21 ← 875)."""
    k = float(karat or 0)
    if 0 < k <= 24:
        return k * 1000.0 / 24.0
    return k


def compute(row, rate1, rate2, ref_karat=REF):
    """الأعمدة المحسوبة لسطرٍ واحد — دالةٌ واحدة للشاشة والطباعة.
    `ref_karat` عيار المرجع (فوق الجدول)."""
    f = {k: float(row.get(k) or 0) for k in INPUTS}
    remaining = (f["issued"] - f["received"] - f["laser"] - f["polish"]
                 - f["work1"] - f["work2"])
    allow1 = f["work1"] * float(rate1 or 0) / 100.0
    allow2 = f["work2"] * float(rate2 or 0) / 100.0
    net = remaining - allow1 - allow2
    base = fineness(ref_karat) or REF
    ref = f["wire"] * fineness(f["karat"]) / base
    return {"remaining": round(remaining, 3), "allow1": round(allow1, 3),
            "allow2": round(allow2, 3), "net": round(net, 3),
            "ref750": round(ref, 3),
            "production": round(f["work1"] + f["work2"], 3),
            # 5.12.14: الخياس = المرجع − ذهب صافي
            "loss": round(ref - net, 3)}


SUM_KEYS = ("issued", "received", "laser", "polish", "work1", "work2",
            "remaining", "allow1", "allow2", "net", "wire", "ref750",
            "production", "loss")


def totals(rows):
    out = {k: round(sum(float(r.get(k) or 0) for r in rows), 3)
           for k in SUM_KEYS}
    # خياس القسم: ذهب باقي − المرجع − الخياس الموجب وحده (5.12.13)
    pos = round(sum(max(float(r.get("loss") or 0), 0.0) for r in rows), 3)
    out["loss_pos"] = pos
    out["section_loss"] = round(out["remaining"] - out["ref750"] - pos, 3)
    return out


def settings(conn, period, section):
    """نسبتا المسموح والعيار الافتراضي للشهر والقسم — أو آخر ما استُعمل
    قبله، أو الافتراض (٨٪ · ٤٪ · 750)."""
    if not _exists(conn):
        return dict(DEFAULTS)
    try:
        r = conn.execute(
            "SELECT rate1, rate2, karat FROM worker_production_rates"
            " WHERE section=? AND period<=? ORDER BY period DESC LIMIT 1",
            (section, period)).fetchone()
    except Exception:
        r = None
    if r is None:
        return dict(DEFAULTS)
    return {"rate1": float(r["rate1"]), "rate2": float(r["rate2"]),
            "karat": float(r["karat"])}


def rows(conn, period, section):
    """أسطر الشهر والقسم بترتيبها. شهرٌ فارغ يبدأ بأسماء آخر شهرٍ سبقه
    (بلا أرقام) — فلا تُكتب الأسماء كل شهر. `carried` يقول ذلك."""
    if not _exists(conn):
        return [], False
    cols = "name," + ",".join(INPUTS)
    got = [dict(r) for r in conn.execute(
        f"SELECT {cols} FROM worker_production WHERE period=? AND"
        " section=? ORDER BY seq, id", (period, section))]
    if got:
        return got, False
    prev = conn.execute(
        "SELECT MAX(period) p FROM worker_production WHERE section=? AND"
        " period<?", (section, period)).fetchone()
    if not prev or not prev["p"]:
        return [], False
    st = settings(conn, period, section)
    names = [r["name"] for r in conn.execute(
        "SELECT name FROM worker_production WHERE period=? AND section=?"
        " ORDER BY seq, id", (prev["p"], section)) if (r["name"] or "").strip()]
    out = []
    for n in names:
        r = {"name": n}
        r.update({k: 0.0 for k in INPUTS})
        r["karat"] = st["karat"]
        out.append(r)
    return out, True


def save(conn, period, section, data, rate1, rate2, karat, username=None):
    """يحفظ أسطر الشهر والقسم كما في الجدول (يستبدلها) ونسبتيه وعياره."""
    ensure_schema(conn)
    if section not in SECTIONS:
        raise ValueError("قسمٌ غير معروف")
    conn.execute("DELETE FROM worker_production WHERE period=? AND"
                 " section=?", (period, section))
    seq = 0
    for r in data:
        name = " ".join(str(r.get("name") or "").split())
        vals = [float(r.get(k) or 0) for k in INPUTS]
        if not name and not any(vals[:-1]):
            continue                      # سطرٌ فارغ تماماً لا يُحفظ
        seq += 1
        conn.execute(
            "INSERT INTO worker_production(period,section,seq,name,"
            + ",".join(INPUTS) + ") VALUES(?,?,?,?" + ",?" * len(INPUTS)
            + ")", [period, section, seq, name] + vals)
    conn.execute(
        "INSERT INTO worker_production_rates(period,section,rate1,rate2,"
        "karat) VALUES(?,?,?,?,?) ON CONFLICT(period,section) DO UPDATE SET"
        " rate1=excluded.rate1, rate2=excluded.rate2, karat=excluded.karat",
        (period, section, float(rate1), float(rate2), float(karat)))
    try:
        from services.audit import log_action
        log_action(conn, username, "update", "worker_production", None,
                   f"إنتاج العمال — {SECTIONS[section]} {period}: {seq} سطراً")
    except Exception:
        pass
    return seq


def by_name(conn, period):
    """{الاسم الموحّد: {"production": Σ الشغل، "loss": Σ الخياس}} — من أسطر
    الشهر **المحفوظة** في القسمين (لا أسماء الشهر السابق المنقولة).

    5.12.15: منها يُملأ «الفعلي» في التارجت و«الفاقد/ذهب» في الرواتب لكل
    عاملٍ يطابق اسمُه سطرَه هنا."""
    from models.entities import normalize_name
    out = {}
    if not _exists(conn):
        return out
    for sec in SECTIONS:
        st = settings(conn, period, sec)
        for r in conn.execute(
                "SELECT name," + ",".join(INPUTS) + " FROM worker_production"
                " WHERE period=? AND section=?", (period, sec)):
            d = dict(r)
            k = normalize_name(d.get("name") or "")
            if not k:
                continue
            c = compute(d, st["rate1"], st["rate2"], st["karat"])
            o = out.setdefault(k, {"production": 0.0, "loss": 0.0})
            o["production"] += c["production"]
            o["loss"] += c["loss"]
    for o in out.values():
        o["production"] = round(o["production"], 3)
        o["loss"] = round(o["loss"], 3)
    return out


def rename(conn, old, new):
    """عاملٌ أُعيدت تسميته: أسطر أشهره السابقة تتبع اسمه (5.12.145) — كانت
    تبقى بالاسم القديم فيضيع شغله وخياسه من التارجت والرواتب."""
    from models.entities import normalize_name
    k, new = normalize_name(old or ""), " ".join(str(new or "").split())
    if not k or not new or k == normalize_name(new) or not _exists(conn):
        return 0
    if any(normalize_name(r["name"] or "") == k for r in conn.execute(
            "SELECT name FROM employees WHERE is_deleted=0")):
        return 0                          # غيره بالاسم نفسه: لا يُعرف لمن
    n = 0
    for r in conn.execute("SELECT id, name FROM"
                          " worker_production").fetchall():
        if normalize_name(r["name"] or "") == k:
            conn.execute("UPDATE worker_production SET name=? WHERE id=?",
                         (new, r["id"]))
            n += 1
    return n


def section_losses(conn, periods):
    """خياس كل قسمٍ في شهورٍ (لملخص قسم التصنيع): [{القسم، ذهب باقي،
    المرجع، الخياس الموجب، خياس القسم، عدد العمال}]."""
    out = []
    for sec, label in SECTIONS.items():
        agg = {"remaining": 0.0, "ref750": 0.0, "loss_pos": 0.0,
               "section_loss": 0.0, "workers": 0, "production": 0.0}
        if _exists(conn):
            for per in periods:
                st = settings(conn, per, sec)
                data = []
                for r in conn.execute(
                        "SELECT name," + ",".join(INPUTS) + " FROM"
                        " worker_production WHERE period=? AND section=?",
                        (per, sec)):
                    d = dict(r)
                    d.update(compute(d, st["rate1"], st["rate2"],
                                     st["karat"]))
                    data.append(d)
                t = totals(data)
                for k in ("remaining", "ref750", "loss_pos", "section_loss",
                          "production"):
                    agg[k] += t[k]
                agg["workers"] += len(data)
        out.append(dict({"section": sec, "label": label},
                        **{k: (round(v, 3) if isinstance(v, float) else v)
                           for k, v in agg.items()}))
    return out
