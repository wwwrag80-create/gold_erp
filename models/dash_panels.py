# -*- coding: utf-8 -*-
"""نموذج لوحات لوحة التحكم.

**الفكرة**: بدل بطاقات ثابتة يحددها المبرمج، يبني المستخدم لوحاته
بنفسه — كل لوحة عنوان وتحته مجموعة حسابات من الدليل. النقر على اللوحة
يفتح جدولها كاملاً: كل حساب بمدينه ودائنه ورصيده، وصف إجمالي أسفله.

**الأساس المحاسبي**: اللوحة تجميع **عرضي** لا محاسبي — لا تُنشئ حساباً
ولا قيداً، بل تعرض أرصدة حسابات قائمة. فتغييرها لا يمسّ أي ميزان.
"""
import copy
import json

# اللوحات الافتراضية عند أول تشغيل
ITALIAN = "@italian"        # صفّ «ايطالي / نواعم» (5.1.9) — صار حساباً (5.2.0)
ITALIAN_ACC = "1210"        # حسابه الرسمي في المخزون: صفّه كأي حساب

DEFAULTS = [
    {"key": "boxes", "title": "الصناديق",
     "accounts": ["1400", "1500", "1100", ITALIAN], "unit": "cash"},
    {"key": "loss", "title": "الذهب الفاقد",
     "accounts": ["5110"]},
    {"key": "sales", "title": "المبيعات",
     "accounts": ["4110", "4120", "4130", "1600"], "unit": "gold"},
    {"key": "scrap", "title": "صندوق الكسر",
     "accounts": ["1310"], "kind": "scrap"},
    {"key": "stock_wos", "title": "أرقام الباركود المتاحة",
     "accounts": [], "kind": "stock"},
]

# لوحاتٌ تُزرع مرةً واحدة في ملفات المستخدمين القدماء: من كانت له
# لوحاتٌ محفوظة لا تصله الإضافات الجديدة، فتُزرع عنده أول مرة.
# والزرع يُسجَّل في ملفٍ مجاور، فإن حذف اللوحة لم تعد تُزرع ثانية —
# وهو الفرق بين «أضِف ما ينقص» و«أعِد ما حُذف».
SEEDED = ["stock_wos"]
# وصفوفٌ تُزرع مرةً واحدة في لوحةٍ قائمة (5.1.9): «ايطالي / نواعم» في لوحة
# الصناديق — وإن حذفه المستخدم لم يُزرع ثانية
SEEDED_ROWS = {"italian_row": ITALIAN}
# 5.8.2: «المبيعات الضريبية» 4130 صفٌّ في لوحة المبيعات — مرةً واحدة
SEEDED_PANEL_ROWS = {"tax_sales_row": ("sales", "4130")}


def _cfg_path():
    from services.tenant_db import shared_dir
    d = shared_dir()
    d.mkdir(parents=True, exist_ok=True)
    return d / "dashboard_panels.json"


def _seed_path():
    return _cfg_path().with_suffix(".seeded.json")


def _seed_new(panels):
    """يزرع اللوحات المستحدثة في ملفٍ قديم — مرةً واحدة لكلٍّ."""
    try:
        done = []
        p = _seed_path()
        if p.exists():
            done = list(json.loads(p.read_text(encoding="utf-8")) or [])
    except Exception:
        done = []
    have = {str(x.get("key") or "") for x in panels}
    added = False
    for key, code in SEEDED_ROWS.items():
        if key in done:
            continue
        box = _boxes_panel(panels)
        if box is not None and code not in box["accounts"]:
            box["accounts"].append(code)
            added = True
        done.append(key)
    for key, (pkey, code) in SEEDED_PANEL_ROWS.items():
        if key in done:
            continue
        panel = next((x for x in panels if x.get("key") == pkey), None)
        if panel is not None and code not in (panel.get("accounts") or []):
            panel.setdefault("accounts", []).append(code)
            added = True
        done.append(key)
    for key in SEEDED:
        if key in done or key in have:
            continue
        src = next((d for d in DEFAULTS if d.get("key") == key), None)
        if src:
            panels.append(copy.deepcopy(src))
            added = True
        done.append(key)
    if added or done:
        try:
            _seed_path().write_text(
                json.dumps(done, ensure_ascii=False), encoding="utf-8")
        except Exception:
            pass
    if added:
        save_panels(panels)
    return panels


def _boxes_panel(panels):
    """لوحة الصناديق: بمفتاحها، أو باسمٍ فيه «صناديق»، أو بحساب خزينة
    التصنيع أو النقدية."""
    acc = [p for p in panels if (p.get("kind") or "accounts") == "accounts"]
    for test in (lambda p: p.get("key") == "boxes",
                 lambda p: "صناديق" in str(p.get("title") or ""),
                 lambda p: "1100" in p["accounts"] or "1400" in p["accounts"]):
        hit = next((p for p in acc if test(p)), None)
        if hit is not None:
            return hit
    return None


# ══ الفترة: يُختار اسمُها فتُحسب تواريخها تلقائياً (4.49) ══
# كان المستخدم يكتب «من» و«إلى» بيده لكل لوحة. والفترة المختارة تُحفظ
# باسمها لا بتواريخها: «هذا الشهر» يبقى هذا الشهر في كل يومٍ تُفتح فيه
# اللوحة، ولا يتجمّد على الشهر الذي اختيرت فيه.
PERIODS = (
    ("all", "كل الحركة"),
    ("today", "اليوم"),
    ("yesterday", "أمس"),
    ("week", "هذا الأسبوع"),
    ("month", "هذا الشهر"),
    ("prev_month", "الشهر الماضي"),
    ("last3", "آخر 3 أشهر"),
    ("last6", "آخر 6 أشهر"),
    ("quarter", "هذا الربع"),
    ("year", "هذه السنة"),
    ("prev_year", "السنة الماضية"),
    ("custom", "فترة مخصّصة…"),
)


def _month_start(d, back=0):
    import datetime as _dt
    y, m = d.year, d.month - back
    while m <= 0:
        m += 12
        y -= 1
    return _dt.date(y, m, 1)


def period_range(key, today=None):
    """(من، إلى) نصّاً لفترةٍ باسمها — أو (None, None) لكل الحركة.

    الأسبوع يبدأ السبت كما في التقويم المعمول به. و«آخر 3 أشهر» تشمل
    الشهر الجاري وشهرين قبله، حتى اليوم.
    """
    import datetime as _dt
    t = today or _dt.date.today()
    if key in (None, "", "all", "custom"):
        return None, None
    if key == "today":
        a = b = t
    elif key == "yesterday":
        a = b = t - _dt.timedelta(days=1)
    elif key == "week":
        a, b = t - _dt.timedelta(days=(t.weekday() - 5) % 7), t
    elif key == "month":
        a, b = _month_start(t), t
    elif key == "prev_month":
        a = _month_start(t, 1)
        b = _month_start(t) - _dt.timedelta(days=1)
    elif key == "last3":
        a, b = _month_start(t, 2), t
    elif key == "last6":
        a, b = _month_start(t, 5), t
    elif key == "quarter":
        a, b = _dt.date(t.year, 3 * ((t.month - 1) // 3) + 1, 1), t
    elif key == "year":
        a, b = _dt.date(t.year, 1, 1), t
    elif key == "prev_year":
        a, b = _dt.date(t.year - 1, 1, 1), _dt.date(t.year - 1, 12, 31)
    else:
        return None, None
    return a.isoformat(), b.isoformat()


def panel_period(p):
    """اسم فترة اللوحة — والمحفوظة قبل 4.49 بتواريخ يدوية «مخصّصة»."""
    k = p.get("period")
    if k in dict(PERIODS):
        return k
    return "custom" if (p.get("date_from") or p.get("date_to")) else "all"


def apply_period(p, today=None):
    """يكتب تواريخ اللوحة من اسم فترتها (والمخصّصة تبقى كما كُتبت)."""
    k = panel_period(p)
    if k != "custom":
        d1, d2 = period_range(k, today)
        p["date_from"], p["date_to"] = d1 or "", d2 or ""
    return k


def rename_titles(old, new):
    """يستبدل نصّاً في عناوين اللوحات المحفوظة (إعادة تسمية مصطلح)."""
    p = _cfg_path()
    if not p.exists():
        return 0
    panels = load_panels()
    n = 0
    for x in panels:
        t = str(x.get("title") or "")
        if old in t:
            x["title"] = t.replace(old, new)
            n += 1
    if n:
        save_panels(panels)
    return n


def rename_codes(mapping):
    """5.11.15: حسابٌ تغيّر كوده في الدليل (نقلٌ بإعادة ترقيم) — يتبعه في
    اللوحات وأشرطة نسبها، فلا يختفي صفّه من الجدول. يعيد عدد التغييرات."""
    mapping = {str(a): str(b) for a, b in (mapping or {}).items() if a != b}
    if not mapping or not _cfg_path().exists():
        return 0
    panels, n = load_panels(), 0
    for x in panels:
        accs = x.get("accounts") or []
        for lst in (accs, x.get("hidden") or []):
            for i, c in enumerate(lst):
                if c in mapping:
                    lst[i] = mapping[c]
                    n += 1
        for r in x.get("ratios") or []:
            for k in ("first", "second"):
                if r.get(k) in mapping:
                    r[k] = mapping[r[k]]
                    n += 1
    if n:
        save_panels(panels)
    return n


def load_panels():
    """لوحات المستخدم — أو الافتراضية عند أول تشغيل."""
    try:
        p = _cfg_path()
        if p.exists():
            data = json.loads(p.read_text(encoding="utf-8"))
            if isinstance(data, list) and data:
                out = []
                for d in data:
                    if not isinstance(d, dict) or not d.get("title"):
                        continue
                    out.append({
                        "key": d.get("key") or d["title"],
                        "title": d["title"],
                        "accounts": [str(x) for x in
                                     (d.get("accounts") or [])],
                        # لوحة الكسر: حسابُ أعيرةٍ أزاله المستخدم منها
                        "hidden": [str(x) for x in
                                   (d.get("hidden") or [])],
                        "kind": d.get("kind") or "accounts",
                        # أشرطة النسب: كل شريط اسم وحسابان
                        "ratios": list(d.get("ratios") or []),
                        # نطاق التاريخ المحفوظ لهذه اللوحة
                        "date_from": d.get("date_from") or "",
                        "date_to": d.get("date_to") or "",
                        # المدة باسمها (4.49) — تُحسب تواريخها عند كل فتح
                        "period": d.get("period") or "",
                        # وحدة الرقم المعروض على واجهة اللوحة
                        "unit": d.get("unit") or "gold",
                        # بداية اعتماد «الأرباح والخسائر» (4.92)
                        "start": d.get("start") or "",
                    })
                if out:
                    return _seed_new(out)
    except Exception:
        pass
    return copy.deepcopy(DEFAULTS)


def save_panels(panels):
    try:
        _cfg_path().write_text(
            json.dumps(panels, ensure_ascii=False, indent=1),
            encoding="utf-8")
        return True
    except Exception:
        return False


def _subtree_ids(conn, code):
    """الحساب وكل فروعه — استعلام واحد (انظر models/accounts.py)."""
    from models.accounts import subtree_ids_by_code
    return subtree_ids_by_code(conn, code)


def account_rows(conn, codes, date_from=None, date_to=None):
    """صفوف الجدول: كل حساب بمدينه ودائنه ورصيده (ذهباً ونقداً).

    المدين والدائن **مجموع الحركة** لا الرصيد — فيرى المستخدم حجم
    النشاط على الحساب لا محصّلته وحدها.
    """
    out = []
    for code in codes:
        if code == ITALIAN:
            # 5.2.0: حسابٌ رسمي — رصيده من القيود كغيره، ويدخل المجاميع
            code = ITALIAN_ACC
            if not conn.execute("SELECT 1 FROM accounts WHERE code=?",
                                (code,)).fetchone():
                from models import italian
                out.append(italian.panel_row(conn, date_from, date_to))
                continue
        ids = _subtree_ids(conn, code)
        if not ids:
            continue
        acc = conn.execute("SELECT code, name FROM accounts WHERE code=?",
                           (code,)).fetchone()
        qs = ",".join("?" * len(ids))
        p = list(ids)
        clause = ""
        if date_from:
            clause += " AND e.entry_date>=?"
            p.append(date_from)
        if date_to:
            clause += " AND e.entry_date<=?"
            p.append(date_to)
        r = conn.execute(
            "SELECT COALESCE(SUM(l.gold_debit),0) gd,"
            " COALESCE(SUM(l.gold_credit),0) gc,"
            " COALESCE(SUM(l.cash_debit),0) cd,"
            " COALESCE(SUM(l.cash_credit),0) cc"
            " FROM journal_lines l JOIN journal_entries e"
            "  ON e.id=l.entry_id"
            f" WHERE e.is_deleted=0 AND l.account_id IN ({qs})" + clause,
            p).fetchone()
        gd, gc = round(r["gd"] or 0, 3), round(r["gc"] or 0, 3)
        cd, cc = round(r["cd"] or 0, 2), round(r["cc"] or 0, 2)
        out.append({
            "code": acc["code"], "name": acc["name"],
            "gold_debit": gd, "gold_credit": gc,
            "gold_balance": round(gd - gc, 3),
            "cash_debit": cd, "cash_credit": cc,
            "cash_balance": round(cd - cc, 2),
        })
    return out


def ratio_bars(rows, ratios, unit=None):
    """يحسب أشرطة النسب أسفل الجدول.

    **المعنى المحاسبي**: النسبة = رصيد الحساب الثاني ÷ رصيد الأول.
    تُعرض أسفل الجدول لا فيه، لأنها **مؤشر** لا رصيد — إدراجها بين
    الصفوف يُفسد الإجمالي. ولا «إجمالي نسب»: جمع نسبٍ لمقاماتٍ مختلفة
    رقمٌ بلا معنى يتخطّى المئة (5.2.5).

    `unit`: وحدة اللوحة ("cash"/"gold") — البعد التلقائي يتبعها أولاً
    (لوحة الصناديق نقدية: نسبتها بالريال وإن كان للحساب رصيدٌ ذهبي)."""
    by_code = {r["code"]: r for r in rows}
    out = []
    for spec in (ratios or []):
        a = str(spec.get("first") or "")
        b = str(spec.get("second") or "")
        # «ايطالي / نواعم» صار حساباً رسمياً (1210): صفّه برمزه
        a = ITALIAN_ACC if a == ITALIAN else a
        b = ITALIAN_ACC if b == ITALIAN else b
        ra, rb = by_code.get(a), by_code.get(b)
        ga = float(ra["gold_balance"]) if ra else 0.0
        gb = float(rb["gold_balance"]) if rb else 0.0
        ca = float(ra["cash_balance"]) if ra else 0.0
        cb = float(rb["cash_balance"]) if rb else 0.0
        forced = str(spec.get("dim") or "").lower()
        if forced in ("cash", "gold"):
            dim = forced
        elif unit == "cash":
            dim = "cash" if abs(ca) > 1e-9 or abs(ga) < 1e-9 else "gold"
        elif unit == "gold":
            dim = "gold" if abs(ga) > 1e-9 or abs(ca) < 1e-9 else "cash"
        else:
            # بلا وحدة: الذهب إن كان للمقام رصيدٌ ذهبي، وإلا النقد
            dim = "cash" if abs(ga) < 1e-9 and abs(ca) > 1e-9 else "gold"
        if dim == "cash":
            va, vb, unit_lbl = ca, cb, "ريال"
        else:
            va, vb, unit_lbl = ga, gb, "جم"
        # نمط النسبة:
        #   مباشرة (direct): الثاني ÷ الأول    → 8÷10 = 80%
        #   عكسية  (inverse): الفرق ÷ الأول    → (10-8)÷10 = 20%
        mode = str(spec.get("mode") or "direct").lower()
        # ══ النسبة تُحسب بالقيم المطلقة ══
        # إشارة الرصيد تدلّ على طبيعة الحساب (مدين أو دائن) لا على
        # مقداره. حساب العملاء دائن بطبعه والمخزون مدين، فقسمة أحدهما
        # على الآخر بإشارتهما تُنتج نسبة سالبة لا معنى لها. المقصود
        # نسبة **الحجم** لا اتجاه الرصيد.
        aa, ab = abs(va), abs(vb)
        if aa > 1e-9:
            pct = ((ab / aa * 100) if mode != "inverse"
                   else (abs(aa - ab) / aa * 100))
        else:
            pct = None
        out.append({
            "title": spec.get("title") or f"{b} ÷ {a}",
            "first": a, "second": b, "unit": unit_lbl,
            "first_name": ra["name"] if ra else a,
            "second_name": rb["name"] if rb else b,
            "first_value": round(va, 3), "second_value": round(vb, 3),
            "dim": dim,
            "mode": mode,
            "pct": (round(pct, 2) if pct is not None else None),
        })
    return out


# ══ لوحة «الأرباح والخسائر» بمنظور الربح (4.91) ══
# الرصيد في اللوحات مدينٌ ناقص دائن: فالمصروف والفاقد (مدينان) موجبان،
# والإيراد والمسترجع (دائنان) سالبان — فيُقرأ الربح خسارة. لوحة
# الأرباح والخسائر وحدها تُعكس إشارتها: الدائن (ربح) موجب والمدين
# (خسارة) سالب. وبقية اللوحات (الصناديق …) على طبيعتها.

def _norm_ar(t):
    return (str(t or "").replace("أ", "ا").replace("إ", "ا")
            .replace("آ", "ا"))


def is_pnl(p):
    """هل اللوحة «الأرباح والخسائر»؟ — بعنوانها، ولوحة حساباتٍ لا صندوق."""
    if (p.get("kind") or "accounts") != "accounts":
        return False
    t = _norm_ar(p.get("title"))
    return any(k in t for k in ("ارباح", "خسائر", "ربح", "خسار"))


def pnl_panel(panels=None):
    """أول لوحة «أرباح وخسائر» — «الأرباح والخسائر» نصّاً قبل «ربح»."""
    panels = load_panels() if panels is None else panels
    for keys in (("ارباح", "خسائر"), ("ربح", "خسار")):
        for p in panels:
            if is_pnl(p) and any(k in _norm_ar(p.get("title"))
                                 for k in keys):
                return p
    return None


def profit_view(rows):
    """الصفوف نفسها برصيدٍ معكوس: الربح موجب والخسارة سالبة."""
    return [dict(r, gold_balance=-r["gold_balance"],
                 cash_balance=-r["cash_balance"]) for r in rows]


def profit_bars(bars):
    """قيم أشرطة النسب بالإشارة نفسها (النسبة لا تتغيّر — بالمطلق)."""
    return [dict(b, first_value=-b["first_value"],
                 second_value=-b["second_value"]) for b in bars]


# ══ فترات «الأرباح والخسائر» وبداية اعتمادها (4.92) ══
# خلال السنة (افتراضاً) · الشهر الحالي · الشهر السابق نقرةً بعد نقرة —
# في الرابط ولوحة التحكم معاً. و«بداية الاعتماد» تحدّ الأشهر وحدها:
# الرجوع بالأشهر يقف عند شهرها. أما «خلال السنة» فالسنة كاملةً من
# أولها بأشهرها السابقة (4.94).
PNL_START = "2026-10-01"
MONTHS_AR = ("يناير", "فبراير", "مارس", "أبريل", "مايو", "يونيو",
             "يوليو", "أغسطس", "سبتمبر", "أكتوبر", "نوفمبر", "ديسمبر")


def pnl_start(p=None):
    """تاريخ بداية الاعتماد للوحة — المحفوظ معها، وإلا `PNL_START`."""
    import datetime as _dt
    for v in (str((p or {}).get("start") or "")[:10], PNL_START):
        try:
            return _dt.date.fromisoformat(v)
        except ValueError:
            continue
    return None


def pnl_range(per="year", m=0, start=None, today=None):
    """{"from", "to", "label", "m", "max"} لفترةٍ باسمها.

    `per="month"`: `m=0` الشهر الحالي حتى اليوم، `m=1` السابق كاملاً …
    و`max` أبعد رجوعٍ مسموح (شهر بداية الاعتماد) — `m` لا يتجاوزه."""
    import datetime as _dt
    t = today or _dt.date.today()
    mx = 0
    if start and start <= t:
        mx = (t.year - start.year) * 12 + t.month - start.month
    if per != "month":
        return {"from": _dt.date(t.year, 1, 1), "to": t,
                "label": f"خلال السنة {t.year}",
                "m": 0, "max": mx, "per": "year"}
    m = max(0, min(int(m or 0), mx))
    y, mo = t.year, t.month - m
    while mo <= 0:
        mo += 12
        y -= 1
    d1 = _dt.date(y, mo, 1)
    d2 = (d1 + _dt.timedelta(days=32)).replace(day=1) - _dt.timedelta(days=1)
    if start and d1 < start <= d2:
        d1 = start
    return {"from": d1, "to": min(d2, t), "label": f"{MONTHS_AR[mo - 1]} {y}",
            "m": m, "max": mx, "per": "month"}


def totals(rows):
    # صفّ «ايطالي / نواعم» للعرض: وزنه داخل الذهب المشغول، فلا يُجمع
    rows = [r for r in rows if not r.get("virtual")]
    return {
        "gold_debit": round(sum(r["gold_debit"] for r in rows), 3),
        "gold_credit": round(sum(r["gold_credit"] for r in rows), 3),
        "gold_balance": round(sum(r["gold_balance"] for r in rows), 3),
        "cash_debit": round(sum(r["cash_debit"] for r in rows), 2),
        "cash_credit": round(sum(r["cash_credit"] for r in rows), 2),
        "cash_balance": round(sum(r["cash_balance"] for r in rows), 2),
    }


def scrap_rows(conn):
    """صفوف صندوق الكسر: كل عيار بوزنه الفعلي ومكافئه بعيار 18.

    الصندوق حساب واحد (1310) يضمّ الأعيرة الأربعة. الرصيد المحاسبي
    بمكافئ 18 دائماً، والوزن الفعلي لكل عيار يُقرأ من سجل الحركات
    الوزنية — فيُعرف كم في الصندوق فعلياً من كل عيار.
    """
    import config
    from models.inventory import scrap_actuals
    actual = scrap_actuals(conn)
    from services.gold_math import to_base_karat
    out = []
    for k in config.KARATS:
        w = round(float(actual.get(k, 0) or 0), 3)
        out.append({"karat": k, "actual": w,
                    "eq18": round(to_base_karat(w, k), 3)})
    return out


# ══ 5.12.129: كل حسابٍ له عيارات — باسمه وتحته عياراته ══
# لوحة صندوق الكسر كانت للصندوق (1310) وحده، والأعيرة تدخل حساباتٍ أخرى
# كذلك (الأمانات وما يفتحه المصنع من مخازن بسنداتٍ وأرصدةٍ افتتاحية).
# فتظهر معه **تلقائياً** متى كان لها وزنٌ بعيارٍ مكتوب، ويُضاف إليها أي
# حسابٍ من الدليل («إضافة حساب») أو يُزال («حذف الحساب المحدد»).
SCRAP_CODE = "1310"
# مخازن الأطقم الجاهزة: أرقامها في لوحة الباركود لا أعيرةٌ خام
_NO_KARATS = ("1200", "1210")


def karat_groups(conn, codes=None, hidden=None, only=None):
    """حسابات الأعيرة بعياراتها: الصندوق أولاً، ثم ما أضافه المستخدم
    بترتيبه، ثم ما له عياراتٌ من مخازن الذهب.

    [{"code", "name", "rows": [{"karat", "actual", "eq18"}], "actual",
      "eq18"}] — و`only` حسابٌ واحد برمزه."""
    from models.accounts import gold_accounts
    from models.vouchers import karats_of
    from services.gold_math import to_base_karat

    def group(code, name, karats):
        rows = [{"karat": k, "actual": round(float(w or 0), 3),
                 "eq18": round(to_base_karat(float(w or 0), k), 3)}
                for k, w in karats]
        return {"code": code, "name": name, "rows": rows,
                "actual": round(sum(r["actual"] for r in rows), 3),
                "eq18": round(sum(r["eq18"] for r in rows), 3)}
    box = conn.execute("SELECT name FROM accounts WHERE code=?",
                       (SCRAP_CODE,)).fetchone()
    out = [group(SCRAP_CODE, box["name"] if box else "صندوق الكسر",
                 [(r["karat"], r["actual"]) for r in scrap_rows(conn)])]
    done = {SCRAP_CODE}
    hidden = {str(h) for h in hidden or ()}
    mine = [str(c) for c in codes or ()]
    todo = [(c, True) for c in mine] + [
        (r["code"], False) for r in gold_accounts(conn)
        if r["code"] not in _NO_KARATS and r["code"] not in hidden]
    for code, asked in todo:
        if code in done:
            continue
        a = conn.execute("SELECT id, name FROM accounts WHERE code=?",
                         (code,)).fetchone()
        if a is None:
            continue
        done.add(code)
        known = []
        g = group(code, a["name"], sorted(
            karats_of(conn, a["id"], known).items()))
        if asked or (known and any(abs(r["actual"]) > 0.004
                                   for r in g["rows"])):
            out.append(g)
    return [g for g in out if only in (None, "", g["code"])]


# ══════════════════════════════════════════════════════════════════
#  مقارنة فترتين
# ------------------------------------------------------------------
#  رقم الفترة وحده لا يقول إن كان النشاط يصعد أو يهبط. المقارنة
#  بالفترة السابقة **المساوية لها طولاً** هي ما يحوّل الرقم إلى خبر.
# ══════════════════════════════════════════════════════════════════

def stock_rows(conn, search=""):
    """أرقام الباركود المتاحة للبيع — ببياناتها الوزنية كاملة.

    **لماذا في لوحة التحكم**: السؤال «ما الذي أستطيع بيعه الآن؟»
    يُسأل كل يوم، وجوابُه كان يقتضي فتح شاشةٍ أخرى. واللوحة عرضٌ
    محض: الأوزان تُقرأ من بطاقات الأطقم ولا تُنشئ قيداً ولا تمسّه.

    الرقم التجميعي يظهر كغيره — رصيدُه المتاح وزنٌ حقيقي
    يُباع منه، وإخفاؤه يجعل مجموع اللوحة أقلَّ من المخزون.
    """
    q = str(search or "").strip()
    p = []
    clause = ""
    if q:
        clause = (" AND (w.work_order_no LIKE ?"
                  " OR COALESCE(w.model_no,'') LIKE ?)")
        p = [f"%{q}%", f"%{q}%"]
    rows = conn.execute(
        "SELECT w.id, w.work_order_no wo,"
        " COALESCE(NULLIF(TRIM(w.model_no),''),'') model,"
        " w.gold_weight gold, w.small_stones small, w.big_stones big,"
        " w.stones_after_discount after, w.discount_rate rate,"
        " COALESCE(w.remaining_weight, w.registered_weight) reg, w.standing_gold standing,"
        " w.wage_per_gram wage, w.is_bulk bulk"
        " FROM work_orders w"
        " WHERE w.is_deleted=0 AND w.status='in_stock'" + clause +
        " ORDER BY model<>'' DESC, model, w.work_order_no", p).fetchall()
    return [{"id": r["id"], "wo": r["wo"], "model": r["model"] or "—",
             "gold": round(r["gold"] or 0, 2),
             "small": round(r["small"] or 0, 2),
             "big": round(r["big"] or 0, 2),
             "after": round(r["after"] or 0, 2),
             "rate": round(r["rate"] or 0, 3),
             "reg": round(r["reg"] or 0, 2),
             "standing": round(r["standing"] or 0, 2),
             "wage": round(r["wage"] or 0, 2),
             "bulk": bool(r["bulk"])} for r in rows]


def stock_groups(conn, search="", only=None):
    """أرقام الباركود المتاحة تحت حساباتها (5.12.129): كل حسابٍ له أرقام —
    باسمه وعددها وأوزانها — ثم أرقامه.

    الطقم في «بيته» (`models/stock_home`)، والرقمان التجميعيان في «ايطالي /
    نواعم» («فصل») أو حيث رصيدهما («عام»): يُقسم الرقم بين الحسابات التي
    فيها وزنُه، فلا يزيد المجموع ولا ينقص."""
    from models import stock_home
    from models.accounts import FINISHED_GOLD
    rows = stock_rows(conn, search)
    fin = conn.execute("SELECT id FROM accounts WHERE code=?",
                       (FINISHED_GOLD,)).fetchone()
    fin = int(fin["id"]) if fin else 0
    ita = stock_home.italian_account(conn)
    names = {int(r["id"]): (r["code"], r["name"]) for r in conn.execute(
        "SELECT id, code, name FROM accounts WHERE is_active=1"
        " AND is_postable=1")}
    home = {r["id"]: r["a"] for r in conn.execute(
        "SELECT id, stock_account_id a FROM work_orders WHERE is_deleted=0"
        " AND status='in_stock' AND is_bulk=0"
        " AND stock_account_id IS NOT NULL")}
    spread = {}
    if not ita and any(r["bulk"] for r in rows):
        from models.stock_guard import bulk_by_account
        for (wo, acc), w in bulk_by_account(conn).items():
            if acc in names:
                spread.setdefault(wo, []).append((acc, w))
    by = {}
    for r in rows:
        if not r["bulk"]:
            a = home.get(r["id"])
            by.setdefault(a if a in names else fin, []).append(r)
            continue
        if ita:
            by.setdefault(ita, []).append(r)
            continue
        rest = r["reg"]
        for acc, w in spread.get(r["id"], ()):
            w = round(w, 2)
            by.setdefault(acc, []).append(
                {**r, "gold": w, "reg": w, "standing": w, "part": True})
            rest = round(rest - w, 2)
        if abs(rest) > 0.004 or r["id"] not in spread:
            by.setdefault(fin, []).append(
                {**r, "gold": rest, "reg": rest, "standing": rest,
                 "part": True} if r["id"] in spread else r)
    out = []
    for acc, items in by.items():
        code, name = names.get(acc, (FINISHED_GOLD, "الذهب المشغول"))
        out.append({"code": code, "name": name, "rows": items,
                    "totals": stock_totals(items)})
    out.sort(key=lambda g: (g["code"] != FINISHED_GOLD, g["code"]))
    return [g for g in out if only in (None, "", g["code"])]


def stock_summary(conn):
    """عدد المتاح للبيع ووزنه المقيد — باستعلامٍ واحد لواجهة اللوحة (5.2.9).

    رقم الزرّ كان يُحسب بقراءة **كل** أرقام الباركود المتاحة (آلاف الصفوف)
    ثم جمعها في بايثون — مع كل نقرةٍ على أي لوحة. المجموع نفسه (كل وزنٍ
    مقرَّب لمنزلتين كما في الجدول) من القاعدة مباشرة."""
    r = conn.execute(
        "SELECT COUNT(*) n, COALESCE(SUM(ROUND(COALESCE("
        "w.remaining_weight, w.registered_weight, 0), 2)), 0) reg"
        " FROM work_orders w WHERE w.is_deleted=0"
        " AND w.status='in_stock'").fetchone()
    return {"count": int(r["n"] or 0), "reg": round(float(r["reg"] or 0), 2)}


def stock_totals(rows):
    keys = ("gold", "small", "big", "after", "reg", "standing")
    t = {k: round(sum(float(r.get(k) or 0) for r in rows), 2) for k in keys}
    t["count"] = len(rows)
    t["models"] = len({r["model"] for r in rows if r["model"] != "—"})
    return t


def previous_period(date_from, date_to):
    """الفترة السابقة المساوية في الطول، المنتهية قبل بداية الحالية.

    فترة 1–31 يناير تُقارَن بـ1–31 ديسمبر لا بشهر تقويمي ناقص: طول
    الفترتين يجب أن يتساوى وإلا كانت المقارنة كذباً مهذّباً.
    """
    import datetime as _dt
    try:
        d1 = _dt.date.fromisoformat(str(date_from)[:10])
        d2 = _dt.date.fromisoformat(str(date_to)[:10])
    except Exception:
        return None, None
    if d2 < d1:
        d1, d2 = d2, d1
    span = (d2 - d1).days
    p2 = d1 - _dt.timedelta(days=1)
    p1 = p2 - _dt.timedelta(days=span)
    return p1.isoformat(), p2.isoformat()


def _pct(cur, prev):
    """نسبة التغيّر. `None` حين لا معنى لها (القسمة على صفر)."""
    if abs(prev) < 1e-9:
        return None
    return round((cur - prev) / abs(prev) * 100.0, 1)


def compare_rows(conn, codes, date_from, date_to):
    """صفوف اللوحة مع نظيرتها من الفترة السابقة والفرق والنسبة.

    المقارنة على **حجم الحركة** (المدين والدائن) لا على الرصيد
    التراكمي: الرصيد يحمل تاريخ ما قبل الفترة كله، فمقارنته بفترة
    أخرى تقارن أعماراً لا نشاطاً.
    """
    p1, p2 = previous_period(date_from, date_to)
    cur = {r["code"]: r for r in account_rows(conn, codes, date_from,
                                              date_to)}
    prev = ({r["code"]: r for r in account_rows(conn, codes, p1, p2)}
            if p1 else {})
    out = []
    for code in codes:
        c = cur.get(code)
        if not c:
            continue
        p = prev.get(code) or {"gold_debit": 0.0, "gold_credit": 0.0,
                               "cash_debit": 0.0, "cash_credit": 0.0,
                               "gold_balance": 0.0, "cash_balance": 0.0}
        cur_g = round(c["gold_debit"] + c["gold_credit"], 3)
        prev_g = round(p["gold_debit"] + p["gold_credit"], 3)
        cur_c = round(c["cash_debit"] + c["cash_credit"], 2)
        prev_c = round(p["cash_debit"] + p["cash_credit"], 2)
        out.append({
            "code": code, "name": c["name"], "virtual": c.get("virtual"),
            "gold": cur_g, "gold_prev": prev_g,
            "gold_diff": round(cur_g - prev_g, 3),
            "gold_pct": _pct(cur_g, prev_g),
            "cash": cur_c, "cash_prev": prev_c,
            "cash_diff": round(cur_c - prev_c, 2),
            "cash_pct": _pct(cur_c, prev_c),
        })
    return {"rows": out, "from": p1, "to": p2}


def compare_totals(rows):
    """إجمالي المقارنة — صف الإجمالي أسفل الجدول."""
    rows = [r for r in rows if not r.get("virtual")]
    cg = round(sum(r["gold"] for r in rows), 3)
    pg = round(sum(r["gold_prev"] for r in rows), 3)
    cc = round(sum(r["cash"] for r in rows), 2)
    pc = round(sum(r["cash_prev"] for r in rows), 2)
    return {"gold": cg, "gold_prev": pg, "gold_diff": round(cg - pg, 3),
            "gold_pct": _pct(cg, pg),
            "cash": cc, "cash_prev": pc, "cash_diff": round(cc - pc, 2),
            "cash_pct": _pct(cc, pc)}
