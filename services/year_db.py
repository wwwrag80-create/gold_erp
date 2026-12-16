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
    المدير ورموزه · الطباعة …) · عدّادات الترقيم (لا يتكرّر رقم مستندٍ بين
    سنتين)

فيدخل صاحبها أرصدته الافتتاحية من شاشتيها كما يشاء. والسنة السابقة تبقى
كما هي في قاعدتها، يعود إليها من زرّ «📅» متى شاء — وكل سنةٍ بأرقامها وحدها.

ما يخصّ المصنع لا السنة يبقى مشتركاً في مجلّده (`shared_dir`): صور
الموديلات وفهرس البحث بالصورة والصور المصغّرة وملفّات الفوترة الإلكترونية
وترتيب القوائم. والنسخ الاحتياطية لكل سنةٍ في مجلّدها.

**السجلّ** `years.json` في مجلّد المصنع: السنوات المستقلة، وسنة عمل كل
مستخدم — يُقرأ قبل فتح أي قاعدة.
"""
import json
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
    "doc_sequences", "schema_baseline", "schema_migrations",
}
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


def registry():
    try:
        d = json.loads(_reg_path().read_text(encoding="utf-8"))
        if isinstance(d, dict):
            d.setdefault("fresh", [])
            d.setdefault("work", {})
            return d
    except Exception:
        pass
    return {"fresh": [], "work": {}}


def _save(reg):
    p = _reg_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(reg, ensure_ascii=False, indent=1),
                   encoding="utf-8")
    tmp.replace(p)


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


def link_year():
    """سنة رابط المدير: سنة اليوم الحقيقي — أحدث سنةٍ مستقلة بدأت حتى اليوم،
    وإلا القاعدة الرئيسية (None). لا تتبع السنة المفتوحة على الجهاز: من
    يراجع سنةً سابقة على الحاسب لا يُري المديرَ أرقامها على جواله."""
    import datetime as _dt
    t = _dt.date.today().year
    fr = [y for y in fresh_years() if y <= t]
    return fr[-1] if fr else None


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
    """أيّ سنةٍ يعرضها رابط المدير لفترةٍ مختارة (5.12.54).

    بلا تاريخ: سنة اليوم (`link_year`) — أرصدتها الافتتاحية وحركتها. وبتاريخٍ
    في سنةٍ أخرى: قاعدة تلك السنة **للاطلاع فقط** كما أُغلقت. والفترة التي
    تعبر سنتين تُعرض من سنة بدايتها وحدها: كل سنةٍ مستقلة بأرصدتها، وجمعهما
    يكرّر الرصيد المنقول يدوياً إلى الثانية.

    يعيد {db, year, cur, past, future, cross, to_year} — `past` لكل سنةٍ غير
    سنة الرابط (سابقةً أو قادمةً بدأها المصنع مبكراً): للاطلاع فقط."""
    import datetime as _dt
    cur_db = link_year()
    cur = cur_db or _dt.date.today().year
    d1 = str(date_from or "")[:10]
    d2 = str(date_to or "")[:10]
    pick = d1 or d2
    try:
        y = int(pick[:4]) if pick else None
    except ValueError:
        y = None
    if y is None:
        return {"db": cur_db, "year": cur, "cur": cur, "past": False,
                "future": False, "cross": False, "to_year": None}
    db_y = db_year_for(y)
    try:
        y2 = int(d2[:4]) if d1 and d2 else None
    except ValueError:
        y2 = None
    cross = bool(y2 and db_year_for(y2) != db_y)
    other = db_y != cur_db
    return {"db": db_y, "year": y, "cur": cur, "past": other,
            "future": other and y > cur, "cross": cross,
            "to_year": y2 if cross else None}


def activate_for_user(username):
    """عند الدخول: سنة عمل المستخدم (قبل تجهيز القاعدة)."""
    return activate(user_year(username))


# ══════════════════════════ بدء سنةٍ مستقلة ══════════════════════════

def start_fresh_year(year, username):
    """ينشئ قاعدة سنة `year` ببيانات التعريف وحدها — بلا حركةٍ ولا أرصدة.

    المصدر: قاعدة أحدث سنة (فيها أحدث التعريفات) أياً كانت السنة المفتوحة
    الآن. ويُرفض إن كانت للسنة قاعدةٌ من قبل. يعيد مسار القاعدة الجديدة."""
    y = int(year)
    dst = year_db_path(y)
    with _lock:
        if dst.exists():
            raise ValueError(f"سنة {y} مستقلةٌ من قبل — انتقل إليها من زرّ «📅»")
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
        tmp.replace(dst)
        reg = registry()
        reg["fresh"] = sorted({int(x) for x in (reg.get("fresh") or [])} | {y})
        _save(reg)
    return dst


def purge(path, username="", year=None):
    """يفرّغ القاعدة من كل حركةٍ ورصيد — ويُبقي التعريف (`KEEP_TABLES`)."""
    c = sqlite3.connect(str(path))
    try:
        c.execute("PRAGMA foreign_keys=OFF")
        tables = [r[0] for r in c.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
            " AND name NOT LIKE 'sqlite_%'")]
        emptied = []
        for t in tables:
            if t in KEEP_TABLES:
                continue
            c.execute(f'DELETE FROM "{t}"')
            emptied.append(t)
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
    if not tenant_db.active_year():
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

    منها تُقرأ بيانات أرقام التشغيل المحفوظة (الوزن · الموديل · الأحجار …)
    عند تسجيل الأرصدة الافتتاحية بأرقام التشغيل."""
    from services import tenant_db
    y = tenant_db.active_year()
    if not y:
        return None
    prev = [f for f in fresh_years() if f < y]
    p = year_db_path(prev[-1]) if prev else main_db_path()
    return p if p.exists() else None


def lookup_prev_wo(wo_no):
    """بيانات رقم تشغيلٍ من السنة السابقة (للأرصدة الافتتاحية) — أو None."""
    p = prev_db_path()
    if p is None or not str(wo_no or "").strip():
        return None
    try:
        c = _ro(p)
    except Exception:
        return None
    try:
        r = c.execute(
            "SELECT * FROM work_orders WHERE work_order_no=? AND is_deleted=0"
            " ORDER BY id DESC LIMIT 1", (str(wo_no).strip(),)).fetchone()
        return dict(r) if r else None
    except Exception:
        return None
    finally:
        c.close()


# ══════════════════ 5.11.18: الطقم عبر السنوات ══════════════════

def earlier_db_paths():
    """[(السنة أو None للرئيسية، المسار)] — كل ما قبل السنة المفتوحة، الأحدث
    أولاً. في القاعدة الرئيسية (لا سنة مستقلة مفتوحة): لا شيء."""
    from services import tenant_db
    try:
        y = tenant_db.active_year()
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
    """سجلّ رقم التشغيل في السنوات السابقة — [{year, label, wo, rows}]:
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


def prev_in_stock():
    """أطقم السنة السابقة الباقية في الخزنة (لا تجميعي ولا خدمة) — لاستيرادها
    أرصدةً افتتاحية بنقرة، ببياناتها كلها. [صفّ work_orders كقاموس]."""
    p = prev_db_path()
    if p is None:
        return []
    try:
        c = _ro(p)
    except Exception:
        return []
    try:
        return [dict(r) for r in c.execute(
            "SELECT * FROM work_orders WHERE is_deleted=0 AND status='in_stock'"
            " AND COALESCE(is_bulk,0)=0 AND COALESCE(is_service,0)=0"
            " ORDER BY work_order_no")]
    except Exception:
        return []
    finally:
        c.close()
