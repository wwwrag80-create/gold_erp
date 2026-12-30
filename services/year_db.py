# -*- coding: utf-8 -*-
"""السنوات المستقلة (5.11) — لكل سنةٍ جديدة قاعدة بياناتها وحدها.

طلب صاحب النظام: «عند بدء سنة جديدة لا تنتقل الأرصدة؛ أبدأ السنة ببياناتٍ
جديدة وأسجّل الأرصدة الافتتاحية لكل شيء يدوياً، وكل سنةٍ مستقلة عن الأخرى».

**كيف**: «بدء سنة جديدة» يُنشئ قاعدةً للسنة في مجلّد المصنع:

    tenants/<المصنع>/years/<السنة>/gold_erp.db

منسوخةً من القاعدة الحالية ثم **مُفرَّغةً من كل حركة**: لا قيود ولا فواتير
ولا سندات ولا أطقم ولا أرصدة. يبقى فيها ما هو «تعريف» لا «حركة»:

    شجرة الحسابات · العملاء والمصانع والجهات وأنواعها · الموظفون واتفاقات
    الأجور · مشترو الفوترة · المستخدمون · الإعدادات (هوية المصنع · رابط
    المدير ورموزه · الطباعة …)

وأرقام المستندات تبدأ من 1 في كل سنةٍ مستقلة (5.12.81): لكل سنةٍ فواتيرها
وسنداتها بأرقامها.

فيدخل صاحبها أرصدته الافتتاحية من شاشتيها كما يشاء. والسنة السابقة تبقى
كما هي في قاعدتها، يعود إليها من زرّ «📅» متى شاء — وكل سنةٍ بأرقامها وحدها.

ما يخصّ المصنع لا السنة يبقى مشتركاً في مجلّده (`shared_dir`): صور
الموديلات وفهرس البحث بالصورة والصور المصغّرة وملفّات الفوترة الإلكترونية
وترتيب القوائم. والنسخ الاحتياطية لكل سنةٍ في مجلّدها.

**السجلّ** `years.json` في مجلّد المصنع: السنوات المستقلة، وسنة عمل كل
مستخدم — يُقرأ قبل فتح أي قاعدة.
"""
import contextlib
import json
import os
import pathlib
import sqlite3
import threading

REG_NAME = "years.json"
YEARS_DIR = "years"
DB_NAME = "gold_erp.db"

# جداول «التعريف» التي تنتقل إلى السنة الجديدة — وما سواها يُفرَّغ. جدولٌ
# جديدٌ في إصدارٍ قادم يُفرَّغ افتراضاً (الأسلم: لا تنتقل حركةٌ بالخطأ)
KEEP_TABLES = {
    "accounts", "app_settings", "entities", "entity_types", "employees",
    "fatoora_buyers", "wage_agreements", "users", "cloud_assets",
    "schema_baseline", "schema_migrations",
    "salary_rates",                      # الراتب الأساسي بشهر بدايته
}
# 5.12.81: عدّادات الترقيم (`doc_sequences`) لا تنتقل — كل سنةٍ مستقلة تبدأ
# أرقام مستنداتها من 1 (S-00001 · RV-00001 …) كما طلب صاحب النظام؛ ورقم
# الفاتورة الإلكترونية الفريد وعدّادها وسلسلتها متّصلةٌ عبر السنوات كما هي
# 5.12.71: سجلّ الفوترة الإلكترونية لا يُحذف (مُشغِّلٌ يمنعه) — كانت «بدء سنة
# جديدة» تتوقف لأي مصنعٍ أصدر فاتورةً إلكترونية. فينتقل كما هو **مؤرشفاً**:
# لا يُنسب لفواتير السنة الجديدة (أرقامها تبدأ من جديد) ولا يُعاد إرساله منها،
# ويبقى العدّاد والسلسلة متّصلين كما تشترط الهيئة
ARCHIVE_TABLES = {"fatoora_documents": "UPDATE fatoora_documents SET archived=1"}
# 5.12.97: طلبات العملاء ليست حركةً ولا رصيداً — ما لم يُسلَّم منها ينتقل إلى
# السنة الجديدة بالباقي منه، وإلا ضاع طلبُ من ينتظر قطعته ليلة أول السنة
ORDER_TABLES = ("model_orders", "model_order_lines")
# إعداداتٌ تخصّ سنةً بعينها — لا تنتقل
DROP_SETTINGS_EXACT = {"fiscal_lock_date", "fiscal_started_through"}
DROP_SETTINGS_PREFIX = ("fiscal_work_year:",)

_lock = threading.RLock()


# ══════════════════════════ المسارات والسجلّ ══════════════════════════

def tenant_root():
    """مجلّد المصنع الرئيسي (بلا سنة) — من مسار القاعدة المفتوحة."""
    from services import tenant_db
    return tenant_db.shared_dir()


def year_db_path(year):
    return tenant_root() / YEARS_DIR / str(int(year)) / DB_NAME


def _reg_path():
    return tenant_root() / REG_NAME


_LAST = {}                       # مسار السجلّ ← آخر ما قُرئ أو حُفظ سليماً


def _read_reg(p):
    """محتوى ملف سجلّ، أو None إن لم يوجد أو تلف أو كان مشغولاً الآن."""
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else None
    except (OSError, ValueError):
        return None


def _bak_path():
    return _reg_path().with_suffix(".bak")


def registry():
    """سجلّ السنوات. وإن تلف ملفه أو كان مشغولاً: آخر ما قُرئ منه، ثم نسخته،
    ثم قواعد السنوات نفسها.

    5.12.91: كان الملف التالف (انقطاع كهرباء) أو المشغول لحظةً (برنامج حماية
    على ويندوز) يُقرأ «لا سنوات»، وأول حفظٍ بعده يكتب ذلك — فتختفي السنة من
    القائمة ولا تُبدأ من جديد. ولا انتظار هنا: يُقرأ من خيط الواجهة."""
    d = None
    try:
        p = _reg_path()
        d = _read_reg(p)
        if d is not None:
            _LAST[str(p)] = json.dumps(d)
        elif p.exists():
            d = (json.loads(_LAST[str(p)]) if str(p) in _LAST
                 else _read_reg(_bak_path()))
            if d is None:
                d = {"fresh": [int(x.name) for x in
                               (tenant_root() / YEARS_DIR).iterdir()
                               if x.name.isdigit() and (x / DB_NAME).exists()]}
    except Exception:                            # noqa: BLE001
        pass
    d = d or {}
    d.setdefault("fresh", [])
    d.setdefault("work", {})
    return d


def _write(dst, data):
    tmp = dst.with_name(dst.name + ".tmp")
    with open(tmp, "wb") as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    try:
        os.replace(tmp, dst)
    except PermissionError:
        # ويندوز يرفض تبديل ملفٍّ يقرؤه غيرنا الآن، ويقبل الكتابة فيه
        with open(dst, "r+b") as f:
            f.write(data)
            f.truncate()
            f.flush()
            os.fsync(f.fileno())
        tmp.unlink(missing_ok=True)


def _save(reg):
    """النسخة أولاً ثم الأصل: فانقطاعٌ أثناء كتابة أحدهما يبقي الآخر."""
    p = _reg_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(reg, ensure_ascii=False, indent=1)
    try:
        _write(_bak_path(), text.encode("utf-8"))
    except OSError:
        pass
    _write(p, text.encode("utf-8"))
    _LAST[str(p)] = text


def fresh_years():
    """السنوات المستقلة (لكلٍّ قاعدتها) — مرتّبة."""
    out = []
    for y in registry().get("fresh") or []:
        try:
            y = int(y)
        except (TypeError, ValueError):
            continue
        if year_db_path(y).exists():
            out.append(y)
    return sorted(set(out))


# ══ تاريخ بداية السنة المستقلة (5.12.55) ══
# السنة لا تبدأ بالضرورة في 1 يناير: قد يعمل المصنع في 2026 حتى 5 يناير ثم
# يبدأ 2027 من ذلك اليوم بأرصدته الافتتاحية. فما قبل البداية يبقى في السنة
# السابقة، ومنها تتبع التواريخُ السنةَ الجديدة.

def _iso(v):
    import datetime as _dt
    try:
        return _dt.date.fromisoformat(str(v)[:10])
    except (TypeError, ValueError):
        return None


def year_start(year):
    """تاريخ بداية السنة المستقلة `YYYY-MM-DD` (1 يناير إن لم يُحدَّد)."""
    y = int(year)
    v = (registry().get("starts") or {}).get(str(y))
    d = _iso(v)
    return d.isoformat() if d and d.year == y else f"{y}-01-01"


def set_year_start(year, start):
    """يضبط بداية السنة — في يناير سنتها أو بعده من السنة نفسها."""
    y = int(year)
    d = _iso(start)
    if d is None or d.year != y:
        raise ValueError(f"بداية سنة {y} تاريخٌ من سنة {y} نفسها")
    with _lock:
        reg = registry()
        reg.setdefault("starts", {})[str(y)] = d.isoformat()
        _save(reg)
    return d.isoformat()


def _day_before(iso):
    import datetime as _dt
    return (_dt.date.fromisoformat(iso) - _dt.timedelta(days=1)).isoformat()


def db_for_date(day):
    """قاعدة تاريخٍ بعينه: أحدث سنةٍ مستقلة بدأت حتى ذلك اليوم، وإلا الرئيسية
    (None). فـ 2027-01-03 قبل بداية 2027 (5 يناير) في قاعدة 2026."""
    d = str(day or "")[:10]
    if not _iso(d):
        return None
    fr = [f for f in fresh_years() if year_start(f) <= d]
    return fr[-1] if fr else None


@contextlib.contextmanager
def reader(day):
    """(اتصال قراءة، السنة) للقاعدة التي فيها يومٌ بعينه (5.12.145).

    `السنة` None: اليوم في القاعدة المفتوحة. وإلا فهو من سنةٍ لها قاعدتها:
    اتصالٌ لا يكتب فيها — شهرٌ مضى يُعرض بأرقامه وإن انتقل البرنامج إلى
    السنة الجديدة، ولا يُسجَّل فيه شيءٌ من غير سنته."""
    from services import tenant_db
    own = db_for_date(day)
    if own == tenant_db.effective_year():
        from database.database import db
        with db(readonly=True) as conn:
            yield conn, None
        return
    c = _ro(year_db_path(own) if own else main_db_path())
    try:
        yield c, db_label(own, day)
    finally:
        c.close()


@contextlib.contextmanager
def conn_for(day, conn):
    """`conn` نفسه إن كان اليوم في القاعدة المفتوحة، وإلا اتصال قراءةٍ من
    قاعدة سنته — لقالب طباعةٍ يُعطى تاريخاً من سنةٍ أخرى."""
    if other_year(day) is None:
        yield conn
        return
    with reader(day) as (c, _y):
        yield c


def other_year(day):
    """سنةُ يومٍ ليس في القاعدة المفتوحة — أو None إن كان فيها."""
    from services import tenant_db
    own = db_for_date(day)
    return None if own == tenant_db.effective_year() else db_label(own, day)


def next_start_after(db_year):
    """(السنة التالية، بدايتها) لقاعدةٍ — أو (None, None) إن كانت الأحدث."""
    nxt = [f for f in fresh_years()
           if db_year is None or f > int(db_year)]
    return (nxt[0], year_start(nxt[0])) if nxt else (None, None)


def year_range(year):
    """(من، إلى) سنةٍ كاملة كما في قاعدتها: المستقلة من بدايتها حتى يومٍ قبل
    بداية التالية؛ وآخر سنوات الرئيسية حتى يومٍ قبل أول سنةٍ مستقلة."""
    y = int(year)
    fr = fresh_years()
    if y in fr:
        a = year_start(y)
        nxt = [f for f in fr if f > y]
        b = _day_before(year_start(nxt[0])) if nxt else f"{y}-12-31"
        return a, b
    first = fr[0] if fr else None
    if first is not None and y == first - 1:
        return f"{y}-01-01", _day_before(year_start(first))
    return f"{y}-01-01", f"{y}-12-31"


def db_label(db_year, day=None):
    """اسم السنة التي تعرضها قاعدة: المستقلة برقمها، والرئيسية بسنة التاريخ
    (ولا تتجاوز آخر سنواتها: ما قبل بداية أول مستقلة)."""
    import datetime as _dt
    if db_year:
        return int(db_year)
    fr = fresh_years()
    d = _iso(day) or _dt.date.today()
    return min(d.year, fr[0] - 1) if fr else d.year


def is_fresh(year):
    try:
        return int(year) in fresh_years()
    except (TypeError, ValueError):
        return False


def user_year(username):
    """سنة عمل المستخدم كما حُفظت في السجلّ — أو None."""
    v = (registry().get("work") or {}).get(str(username or ""))
    try:
        return int(v) if v else None
    except (TypeError, ValueError):
        return None


def set_user_year(username, year):
    with _lock:
        reg = registry()
        reg.setdefault("work", {})[str(username or "")] = int(year)
        _save(reg)


def other_year_dbs(conn):
    """مسارات قواعد سنوات المصنع الأخرى غير قاعدة `conn` — [] إن لم تكن
    إحدى قواعده. لما يخصّ المصنع كله لا سنةً واحدة (سلسلة الفوترة · صورٌ
    مرفوعة تشترك فيها فواتير السنوات)."""
    import os
    try:
        f = conn.execute("PRAGMA database_list").fetchone()[2]
        here = os.path.realpath(f) if f else ""
    except Exception:
        return []
    if not here:
        return []
    try:
        paths = [main_db_path()] + [year_db_path(y) for y in fresh_years()]
        real = [os.path.realpath(str(x)) for x in paths]
    except Exception:
        return []
    if here not in real:
        return []
    return [x for x in dict.fromkeys(real)
            if x != here and os.path.isfile(x)]


def read_other(path, sql, args=(), table=None, strict=False):
    """صفوف استعلامٍ من قاعدة سنةٍ أخرى — للقراءة فقط، و[] إن لم يكن فيها
    الجدول `table`. وعند تعذّر القراءة: [] — أو يرفع الخطأ مع `strict`
    (لمن يحذف شيئاً بناءً على ما لم يجده فيها)."""
    try:
        uri = pathlib.Path(str(path)).resolve().as_uri() + "?mode=ro"
    except Exception:
        uri = f"file:{path}?mode=ro"
    try:
        c = sqlite3.connect(uri, uri=True, timeout=5)
    except Exception:
        if strict:
            raise
        return []
    try:
        c.row_factory = sqlite3.Row
        if table and not c.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
                (table,)).fetchone():
            return []
        return [dict(r) for r in c.execute(sql, args)]
    except Exception:
        if strict:
            raise
        return []
    finally:
        c.close()


# ══════════════════════════ التفعيل ══════════════════════════

def activate(year):
    """يوجّه البرنامج إلى قاعدة السنة إن كانت مستقلة، وإلا إلى الرئيسية.
    يعيد True إن تغيّرت القاعدة."""
    from services import tenant_db
    want = int(year) if (year and is_fresh(year)) else None
    if tenant_db.active_year() == want:
        return False
    tenant_db.set_active_year(want)
    return True


# ══ رابط المدير على سنة البرنامج (5.12.95) ══
# كان الرابط على سنة اليوم بالتاريخ: من انتقل بالبرنامج إلى 2027 في ديسمبر
# بقي رابطه على 2026 حتى يأتي يومها. الآن ينتقل **مع البرنامج نفسه** في
# اللحظة نفسها، ذهاباً ورجوعاً: ما يراه المدير هو ما يعمل عليه المصنع.
_OPEN = {}                       # مجلّد المصنع ← السنة المفتوحة فيه (0 = الرئيسية)

# إعدادات الرابط (رمزه وأقفاله وصناديقه وجوالاته) محفوظةٌ في قاعدة كل سنة
LINK_KEYS = ("models_web_", "mw_", "link_")


def link_year():
    """سنة رابط المدير: السنة المفتوحة في البرنامج — وعلى شاشة الدخول وبعد
    إعادة التشغيل آخرُ سنةٍ كان عليها. ولا يُعرف بعد (أول تشغيلٍ بعد
    التحديث وقبل الدخول)؟ فبتاريخ اليوم كما كان."""
    import datetime as _dt
    y = _OPEN.get(str(tenant_root()))
    if y is None:
        y = registry().get("open")
        try:
            y = int(y) if y is not None else None
        except (TypeError, ValueError):
            y = None
        if y is None or (y and not is_fresh(y)):
            return db_for_date(_dt.date.today().isoformat())
    return y or None


def follow_program():
    """البرنامج استقرّ على سنته (`login_flow.bootstrap_tenant_db`: بعد الدخول
    وبعد تبديل السنة، وقاعدتها مجهّزة) ⇐ ينتقل الرابط معه إليها."""
    from services import tenant_db
    now, was = tenant_db.active_year(), link_year()
    if now != was:
        _carry_link(was, now)
    _OPEN[str(tenant_root())] = now or 0
    if fresh_years():
        with _lock:
            reg = registry()
            if reg.get("open") != (now or 0):
                reg["open"] = now or 0
                _save(reg)


def _carry_link(src, dst):
    """إعدادات الرابط من السنة التي كان عليها إلى التي انتقل إليها.

    رمز الرابط وأقفاله وصناديقه وجوالاته في قاعدة كل سنة. فمن غيّر الرمز في
    2027 ثم فتح 2026 لمراجعةٍ وجد جوالُ المدير فيها رمزاً غير رمزه فيقول
    «أُلغي الرابط» ويمسح نسخته. إعدادٌ واحد يتبع الرابط حيث كان."""
    from database.database import wal_setup
    a, b = (year_db_path(y) if y else main_db_path() for y in (src, dst))
    like = " OR ".join("substr(key,1,%d)='%s'" % (len(k), k)
                       for k in LINK_KEYS)
    sql = f"SELECT key, value FROM app_settings WHERE {like}"
    try:
        c = _ro(a)
        try:
            new = {r[0]: r[1] for r in c.execute(sql)}
        finally:
            c.close()
        # مصدرٌ بلا رابط (لم يُفعَّل يوماً) لا يمحو رابط السنة الأخرى
        if not str(new.get("models_web_token") or "").strip():
            return
        c = wal_setup(sqlite3.connect(str(b), timeout=5))
        try:
            old = {r[0]: r[1] for r in c.execute(sql)}
            diff = [(k, v) for k, v in new.items() if old.get(k) != v]
            if diff:
                with c:
                    c.executemany(
                        "INSERT INTO app_settings(key,value,updated_by)"
                        " VALUES(?,?,'link') ON CONFLICT(key) DO UPDATE SET"
                        " value=excluded.value, updated_by='link',"
                        " updated_at=datetime('now','localtime')", diff)
        finally:
            c.close()
    except Exception as e:                       # noqa: BLE001
        try:
            from services.health import log_error
            log_error("year_db/carry_link", e)
        except Exception:                        # noqa: BLE001
            pass


def ref_today():
    """«اليوم» داخل السنة التي تُقرأ قاعدتها الآن (`datetime.date`).

    5.12.95: من انتقل إلى 2027 في ديسمبر 2026 أرصدتُه الافتتاحية بتاريخ
    أول يومٍ فيها — فتقريرٌ «حتى اليوم» الحقيقي يخرج صفراً. فاليوم هنا أول
    يومٍ في سنةٍ لم يأتِ يومها، وآخرُ يومٍ في سنةٍ بدأت بعدها أخرى، واليوم
    نفسه فيما عدا ذلك."""
    import datetime as _dt
    from services import tenant_db
    t = _dt.date.today()
    try:
        y, d = tenant_db.effective_year(), t.isoformat()
        if y:
            d = max(d, year_start(y))
        _n, nst = next_start_after(y)
        if nst and d >= nst:
            d = _day_before(nst)
        return _dt.date.fromisoformat(d)
    except Exception:                            # noqa: BLE001
        return t


def floor_day(day):
    """تاريخ «من» الافتراضي لا يسبق بداية السنة المستقلة: ما قبلها ليس في
    قاعدتها — وإرساله من النموذج كان يفتح السنة السابقة للاطلاع."""
    from services import tenant_db
    try:
        y = tenant_db.effective_year()
        return max(str(day)[:10], year_start(y)) if y and day else day
    except Exception:                            # noqa: BLE001
        return day


def db_year_for(year):
    """قاعدة سنة `year`: أحدث سنةٍ مستقلة بدأت حتى `year`، وإلا الرئيسية
    (None) — فالرئيسية تحمل السنوات المتّصلة قبل أول سنةٍ مستقلة."""
    try:
        y = int(year)
    except (TypeError, ValueError):
        return link_year()
    fr = [f for f in fresh_years() if f <= y]
    return fr[-1] if fr else None


def view_for(date_from=None, date_to=None):
    """أيّ سنةٍ يعرضها رابط المدير لفترةٍ مختارة (5.12.54 · 5.12.55).

    بلا تاريخ: سنة البرنامج (`link_year`) — أرصدتها الافتتاحية وحركتها. وبتاريخٍ
    في سنةٍ أخرى: قاعدة تلك السنة **للاطلاع فقط** كما أُغلقت. والسنة تُعرف
    بتاريخ بدايتها لا بـ1 يناير: 2027-01-03 قبل بداية 2027 (5 يناير) يُقرأ
    من قاعدة 2026. والفترة التي تعبر سنتين تُعرض من سنة بدايتها وحدها: كل
    سنةٍ مستقلة بأرصدتها، وجمعهما يكرّر الرصيد المنقول يدوياً إلى الثانية.

    يعيد {db, year, cur, past, future, cross, to_year} — `past` لكل سنةٍ غير
    سنة الرابط (سابقةً أو قادمةً بدأها المصنع مبكراً): للاطلاع فقط."""
    cur_db = link_year()
    cur = db_label(cur_db)
    d1 = str(date_from or "")[:10]
    d2 = str(date_to or "")[:10]
    pick = d1 if _iso(d1) else (d2 if _iso(d2) else "")
    if not pick:
        return {"db": cur_db, "year": cur, "cur": cur, "past": False,
                "future": False, "cross": False, "to_year": None}
    db_y = db_for_date(pick)
    y = db_label(db_y, pick)
    cross = bool(_iso(d1) and _iso(d2) and db_for_date(d2) != db_y)
    other = db_y != cur_db
    return {"db": db_y, "year": y, "cur": cur, "past": other,
            "future": other and y > cur, "cross": cross,
            "to_year": db_label(db_for_date(d2), d2) if cross else None}


def activate_for_user(username):
    """عند الدخول: سنة عمل المستخدم (قبل تجهيز القاعدة).

    5.12.95: مستخدمٌ لم يختر سنةً من قبل يدخل على السنة التي يعمل عليها
    البرنامج — كان يُفتح له ملفّ السنة الأولى وزرّ السنة يقول غيرها."""
    y = user_year(username)
    if y is None and fresh_years():
        y = db_label(link_year())
        if username:
            set_user_year(username, y)
    return activate(y)


# ══════════════════════════ بدء سنةٍ مستقلة ══════════════════════════

def _has_moves(path):
    """هل في قاعدة السنة حركة؟ (وما تعذّرت قراءته يُعدّ فيه — لا يُمسّ)"""
    try:
        c = _ro(path)
        try:
            return any(c.execute(f"SELECT 1 FROM {t} LIMIT 1").fetchone()
                       for t in ("journal_entries", "work_orders"))
        finally:
            c.close()
    except Exception:                            # noqa: BLE001
        return True


def _unlisted(y, dst):
    """قاعدة السنة موجودةٌ وليست في السجلّ: انقطع البرنامج بين إنشائها
    وتسجيلها. الفارغة تُجنَّب ويُعاد بناؤها بأحدث التعريفات، وما فيها عملٌ
    يعود إلى القائمة كما هو — ولا يُحذف شيء."""
    if _has_moves(dst):
        reg = registry()
        reg["fresh"] = sorted({int(x) for x in reg.get("fresh") or []} | {y})
        _save(reg)
        raise ValueError(f"سنة {y} موجودةٌ ببياناتها — أُعيدت إلى القائمة."
                         " انتقل إليها من زرّ «📅»")
    n = 0
    while True:
        n += 1
        aside = dst.with_name(f"{dst.name}.unfinished{n}")
        if not aside.exists():
            break
    for e in ("-wal", "-shm"):
        side = pathlib.Path(str(dst) + e)
        if side.exists():
            side.replace(str(aside) + e)
    dst.replace(aside)


def start_fresh_year(year, username, start=None):
    """ينشئ قاعدة سنة `year` ببيانات التعريف وحدها — بلا حركةٍ ولا أرصدة.

    المصدر: قاعدة أحدث سنة (فيها أحدث التعريفات) أياً كانت السنة المفتوحة
    الآن. ويُرفض إن كانت للسنة قاعدةٌ من قبل. يعيد مسار القاعدة الجديدة."""
    y = int(year)
    if start is not None:
        _d = _iso(start)
        if _d is None or _d.year != y:
            raise ValueError(f"بداية سنة {y} تاريخٌ من سنة {y} نفسها")
    dst = year_db_path(y)
    with _lock:
        if dst.exists():
            if y in fresh_years():
                raise ValueError(
                    f"سنة {y} مستقلةٌ من قبل — انتقل إليها من زرّ «📅»")
            _unlisted(y, dst)
        fr = [f for f in fresh_years() if f < y]
        src_path = year_db_path(fr[-1]) if fr else main_db_path()
        dst.parent.mkdir(parents=True, exist_ok=True)
        tmp = dst.with_suffix(".building")
        if tmp.exists():
            tmp.unlink()
        src = sqlite3.connect(str(src_path))
        try:
            out = sqlite3.connect(str(tmp))
            try:
                src.backup(out)                  # لقطةٌ متّسقة ولو كان يُكتب فيها
            finally:
                out.close()
        finally:
            src.close()
        try:
            purge(tmp, username, y)
        except Exception:
            tmp.unlink(missing_ok=True)
            raise
        reg = registry()
        tmp.replace(dst)
        reg["fresh"] = sorted({int(x) for x in (reg.get("fresh") or [])} | {y})
        # بدايتها معها في الحفظ نفسه: لا سنةٌ مسجّلة بلا بدايتها (5.12.91)
        starts = reg.setdefault("starts", {})
        starts.pop(str(y), None)
        if start is not None:
            starts[str(y)] = _d.isoformat()
        _save(reg)
    return dst


def purge(path, username="", year=None):
    """يفرّغ القاعدة من كل حركةٍ ورصيد — ويُبقي التعريف (`KEEP_TABLES`)."""
    c = sqlite3.connect(str(path))
    try:
        c.execute("PRAGMA foreign_keys=OFF")
        c.row_factory = sqlite3.Row
        tables = [r[0] for r in c.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
            " AND name NOT LIKE 'sqlite_%'")]
        emptied, orders = [], None
        if set(ORDER_TABLES) <= set(tables):
            from models import model_orders
            try:
                orders = model_orders.carry_open(c)
            except sqlite3.Error:          # قاعدةٌ ناقصة: تبدأ بلا طلبات
                orders = None
        for t in tables:
            if t in KEEP_TABLES or (orders and orders[1]
                                    and t in ORDER_TABLES):
                continue
            if t in ARCHIVE_TABLES:
                c.execute(ARCHIVE_TABLES[t])
                continue
            c.execute(f'DELETE FROM "{t}"')
            emptied.append(t)
        if orders and orders[1]:
            model_orders.keep_only(c, *orders)
        has_seq = c.execute("SELECT 1 FROM sqlite_master WHERE name="
                            "'sqlite_sequence'").fetchone()
        if has_seq and emptied:
            ph = ",".join("?" * len(emptied))
            c.execute(f"DELETE FROM sqlite_sequence WHERE name IN ({ph})",
                      emptied)
        cols = {r[1] for r in c.execute("PRAGMA table_info(entities)")}
        if "opening_entry_id" in cols:
            c.execute("UPDATE entities SET opening_entry_id=NULL")
        if c.execute("SELECT 1 FROM sqlite_master WHERE name='app_settings'"
                     ).fetchone():
            keys = [r[0] for r in c.execute("SELECT key FROM app_settings")]
            for k in keys:
                if k in DROP_SETTINGS_EXACT or k.startswith(DROP_SETTINGS_PREFIX):
                    c.execute("DELETE FROM app_settings WHERE key=?", (k,))
        c.commit()
        c.execute("VACUUM")
    finally:
        c.close()
    return True


# ══════════════════════════ القائمة والسنة السابقة ══════════════════════════

def main_db_path():
    """قاعدة المصنع الرئيسية (سنواته المتّصلة قبل أول سنةٍ مستقلة)."""
    import config
    from services import tenant_db
    from pathlib import Path
    # 5.12.95: سنة الخيط لا سنة الجهاز — صفحةٌ في الرابط على سنةٍ أخرى كانت
    # تقرأ قاعدتها هي على أنها الرئيسية
    if not tenant_db.effective_year():
        return Path(str(config.DB_PATH))
    return tenant_root() / DB_NAME


def _ro(path):
    """اتصالٌ للقراءة فقط (query_only — يعمل مع WAL دون ملفّاته المساعدة)."""
    from pathlib import Path
    if not Path(str(path)).exists():
        raise FileNotFoundError(str(path))
    c = sqlite3.connect(str(path), timeout=5)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA query_only=1")
    return c


def all_years():
    """[{year, closed, fresh, current}] — سنوات القاعدة الرئيسية ثم المستقلة."""
    import datetime as _dt
    from models import fiscal_years
    out, fresh = [], fresh_years()
    first_fresh = fresh[0] if fresh else None
    try:
        c = _ro(main_db_path())
        try:
            for y in fiscal_years.years(c):
                # القاعدة الرئيسية تغطّي ما قبل أول سنةٍ مستقلة فقط
                if first_fresh is None or y["year"] < first_fresh:
                    out.append({"year": y["year"], "closed": y["closed"],
                                "fresh": False, "current": y["current"]})
        finally:
            c.close()
    except Exception:
        pass
    cur = _dt.date.today().year
    for y in fresh:
        out.append({"year": y, "closed": False, "fresh": True,
                    "current": y == cur})
    out.sort(key=lambda r: r["year"])
    return out


def latest_year():
    ys = all_years()
    return ys[-1]["year"] if ys else __import__("datetime").date.today().year


def prev_db_path():
    """قاعدة السنة السابقة للسنة المستقلة المفتوحة — أو None في الرئيسية.

    منها تُقرأ بيانات أرقام الباركود المحفوظة (الوزن · الموديل · الأحجار …)
    عند تسجيل الأرصدة الافتتاحية بأرقام الباركود."""
    from services import tenant_db
    y = tenant_db.effective_year()
    if not y:
        return None
    prev = [f for f in fresh_years() if f < y]
    p = year_db_path(prev[-1]) if prev else main_db_path()
    return p if p.exists() else None


def lookup_prev_wo(wo_no):
    """بيانات باركودٍ من السنوات السابقة (للأرصدة الافتتاحية) — أو None.

    5.12.88: من كل السنوات لا السابقة وحدها، الأحدث أولاً: طقمٌ بِيع قبل
    سنتين ورجع الآن بياناته محفوظةٌ كلها. و`db_year` سنةُ ما وُجد فيها.
    5.12.90: وإن لم يكن قائماً في أي سنة — أُخرج من خزنتها قبل الانتقال
    (حُذف) — فبياناته كما كانت يومها، و`is_deleted` = 1: «إن لم تكن الأطقم
    موجودةً أسجّل أرقامها فتظهر بياناتها المعروفة وأوزانها وموديلاتها»."""
    from models.inventory import clean_no
    no = clean_no(wo_no)
    if not no:
        return None
    gone = None
    for y, p in earlier_db_paths():
        try:
            c = _ro(p)
        except Exception:
            continue
        try:
            r = c.execute(
                "SELECT * FROM work_orders WHERE work_order_no=?"
                " ORDER BY is_deleted, id DESC LIMIT 1", (no,)).fetchone()
        except Exception:
            r = None
        finally:
            c.close()
        if r is None:
            continue
        first = min(fresh_years() or [0])
        row = dict(r, db_year=y or ((first - 1) if first else None))
        if not row["is_deleted"]:
            return row
        gone = gone or row
    return gone


# ══════════════════ 5.11.18: الطقم عبر السنوات ══════════════════

def earlier_db_paths():
    """[(السنة أو None للرئيسية، المسار)] — كل ما قبل السنة المفتوحة، الأحدث
    أولاً. في القاعدة الرئيسية (لا سنة مستقلة مفتوحة): لا شيء."""
    from services import tenant_db
    try:
        y = tenant_db.effective_year()
    except Exception:
        y = None
    if not y:
        return []
    out = []
    for f in sorted((f for f in fresh_years() if f < y), reverse=True):
        p = year_db_path(f)
        if p.exists():
            out.append((f, p))
    mp = main_db_path()
    if mp.exists():
        out.append((None, mp))
    return out


def prev_years_history(wo_no):
    """سجلّ الباركود في السنوات السابقة — [{year, label, wo, rows}]:
    حركته كاملةً من قاعدة كل سنة (قراءةٌ فقط) — فبطاقة الطقم في السنة
    الجديدة تُري تاريخه كله لا حركة هذه السنة وحدها."""
    no = str(wo_no or "").strip()
    if not no:
        return []
    from models import inventory
    out = []
    first = min(fresh_years() or [0]) or None
    for y, p in earlier_db_paths():
        try:
            c = _ro(p)
        except Exception:
            continue
        try:
            try:
                wo, rows = inventory.item_history(c, no)
            except ValueError:
                continue
            out.append({"year": y, "wo": dict(wo), "rows": rows,
                        "label": (f"سنة {y}" if y else
                                  (f"ما قبل {first}" if first else
                                   "السنوات السابقة"))})
        except Exception:
            continue
        finally:
            c.close()
    return out


def prev_bulk():
    """[(الرقم التجميعي، رصيده)] في السنة السابقة مباشرةً — رصيدٌ بالوزن لا
    أطقم، فلا يدخل الاستيراد ويُذكَّر به (5.12.91)."""
    p = prev_db_path()
    if p is None:
        return []
    try:
        c = _ro(p)
        try:
            return [(r[0], round(float(r[1] or 0), 3)) for r in c.execute(
                "SELECT work_order_no, registered_weight FROM work_orders"
                " WHERE is_deleted=0 AND COALESCE(is_bulk,0)=1"
                " ORDER BY id") if abs(float(r[1] or 0)) >= 0.005]
        finally:
            c.close()
    except Exception:                            # noqa: BLE001
        return []


def prev_in_stock():
    """أطقم السنوات السابقة الباقية في الخزنة (لا تجميعي ولا خدمة) —
    لاستيرادها أرصدةً افتتاحية بنقرة، ببياناتها كلها. [صفّ work_orders
    كقاموس]، ومعه `home_code` رمز الحساب الذي يقيم فيه الطقم (5.12.86).

    5.12.88: من كل السنوات: ما بقي في خزنة 2026 ولم يُدخل في 2027 يُستورد
    في 2028 أيضاً — وحالة الرقم من أحدث سنةٍ ورد فيها."""
    out, seen = [], set()
    first = min(fresh_years() or [0])
    for y, p in earlier_db_paths():
        try:
            c = _ro(p)
        except Exception:
            continue
        try:
            homes = {r["id"]: (r["code"], r["name"]) for r in c.execute(
                "SELECT id, code, name FROM accounts")}
            here = set()
            for r in c.execute(
                    "SELECT * FROM work_orders WHERE is_deleted=0"
                    " AND COALESCE(is_bulk,0)=0 AND COALESCE(is_service,0)=0"
                    " AND work_order_no NOT LIKE '⚖%'"
                    " ORDER BY work_order_no"):
                no = str(r["work_order_no"] or "").strip()
                here.add(no)
                if r["status"] == "in_stock" and no not in seen:
                    out.append(dict(
                        r, db_year=y or ((first - 1) if first else None),
                        home_code=homes.get(r["stock_account_id"],
                                            ("", ""))[0],
                        home_acc=homes.get(r["stock_account_id"],
                                           ("", ""))[1]))
            seen |= here
        except Exception:
            continue
        finally:
            c.close()
    return out
