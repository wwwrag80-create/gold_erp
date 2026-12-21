# -*- coding: utf-8 -*-
"""المراجع الآلي (5.12.82) — النظام يراجع نفسه محاسبياً بعد كل تغيير.

ما يُصلحه بنفسه (آمنٌ لا يمسّ قيداً ولا رصيداً — يغيّر التصنيف وحده):
  · نوع الجهة يتبع مكان حسابها في الدليل: حسابٌ نُقل بين العملاء والموردين
    والجهات الأخرى، أو تحت «سلف الموظفين» فتصير موظفاً ببنيته كاملة.
  · الموظف والعامل: بطاقة المسير وحساب المستحقات إن نقصا.
  · نوع الحساب يتبع جذره في الشجرة (أصول · خصوم · حقوق · إيرادات ·
    مصروفات) — فيُقرأ في قائمته الصحيحة.
  · بادئ اسم حساب الجهة يتبع نوعها («أخرى: سالم» ← «موظف: سالم»).

وما لا يُصلح إلا بيد المحاسب ينبّه إليه (مع مكانه وطريقة إصلاحه):
  · قيدٌ غير متوازن · حركةٌ على حسابٍ محذوف أو مغلق · حسابٌ نظامي مفقود.
  · الميزانية لا تتوازن (الأصول ≠ الخصوم + حقوق الملكية + نتيجة الفترة).
  · جهةٌ بلا حساب · موظفٌ نُقل حسابه ومستحقاته لم تُصرف.
  · كل ما يفحصه «فحص سلامة دليل الحسابات» (`coa_audit`).
  · والفحص الشامل: كل مستندٍ يخالف قيده (`doc_check`).

يُشغَّل آلياً من الواجهة بعد كل تغييرٍ في البيانات (`ui/self_audit_ui`)،
وعند الحاجة بزرّ «افحص الآن». كل إصلاحٍ يُسجَّل في سجل العمليات باسم
«المراجع الآلي».
"""
import datetime as _dt

from models import coa_audit

ERROR, WARN, INFO = coa_audit.ERROR, coa_audit.WARN, coa_audit.INFO
WHO = "المراجع الآلي"


# ══════════════════════════════ الإصلاح الآلي ══════════════════════════════

def _fix_entity_types(conn, username):
    from models import entities
    out = []
    for name, old, new in entities.resync_all_types(conn, username):
        out.append(("نوع جهة يتبع مكان حسابها في الدليل",
                    f"«{name}»: {old} ← {new}"))
    return out


def _fix_staff_structure(conn, username):
    """موظفٌ أو عاملٌ ينقصه حساب مستحقاته أو بطاقة مسيره."""
    from models import entities as en
    out = []
    for e in conn.execute(
            "SELECT * FROM entities WHERE is_deleted=0 AND entity_type IN"
            " ('employee','worker')").fetchall():
        made = []
        cap = e["capital_account_id"]
        if not cap or not conn.execute("SELECT 1 FROM accounts WHERE id=?",
                                       (cap,)).fetchone():
            dest = (en.EMPLOYEE_ACCRUED_PARENT if e["entity_type"] ==
                    "employee" else en.WORKER_ACCRUED_PARENT)
            label = en._accrued_label(e["entity_type"], e["name"])
            # حسابه موجودٌ وانقطع ربطه؟ يُعاد ربطه ولا يُنشأ مكرّر
            old = conn.execute(
                "SELECT a.id FROM accounts a JOIN accounts p"
                " ON p.id=a.parent_id WHERE p.code=? AND a.name=?"
                " AND NOT EXISTS (SELECT 1 FROM entities x WHERE"
                " x.is_deleted=0 AND (x.capital_account_id=a.id"
                " OR x.account_id=a.id)) ORDER BY a.id LIMIT 1",
                (dest, label)).fetchone()
            if old is not None:
                cap = old["id"]
                conn.execute("UPDATE accounts SET is_active=1 WHERE id=?",
                             (cap,))
                made.append("ربط حساب مستحقاته")
            else:
                cap = en._create_sub_account(conn, dest, label, "liability",
                                             "cash")
                made.append("حساب مستحقات")
            conn.execute("UPDATE entities SET capital_account_id=? WHERE"
                         " id=?", (cap, e["id"]))
        emp = e["employee_id"]
        if not emp or not conn.execute(
                "SELECT 1 FROM employees WHERE id=? AND is_deleted=0",
                (emp,)).fetchone():
            emp = conn.execute(
                "INSERT INTO employees(name,basic_salary,staff_kind,"
                "created_by) VALUES(?,?,?,?)",
                (e["name"], float(e["basic_salary"] or 0), e["entity_type"],
                 username)).lastrowid
            conn.execute("UPDATE entities SET employee_id=? WHERE id=?",
                         (emp, e["id"]))
            made.append("بطاقة مسير")
        if made:
            _log(conn, username, "entities", e["id"],
                 f"أُكملت بنية «{e['name']}»: " + " · ".join(made))
            out.append(("بنية موظفٍ أو عامل ناقصة",
                        f"«{e['name']}»: " + " و".join(made)))
    return out


def _fix_account_types(conn, username):
    """نوع الحساب يخالف جذره: يُقرأ في غير قائمته — يتبع جذره."""
    from models import statements as st
    rows, by_id, _roots = st._tree(conn)
    out = []
    for r in rows:
        root = st._root_of(r, by_id)
        if root is None or not root.get("type") or r["type"] == root["type"]:
            continue
        conn.execute("UPDATE accounts SET type=? WHERE id=?",
                     (root["type"], r["id"]))
        _log(conn, username, "accounts", r["id"],
             f"نوع الحساب {r['code']} يتبع جذره: {r['type']} ←"
             f" {root['type']}")
        out.append(("نوع حسابٍ يخالف جذره",
                    f"{r['code']} {r['name']}: يُقرأ الآن مع"
                    f" «{root['name']}»"))
    return out


def _fix_entity_prefixes(conn, username):
    """«أخرى: سالم» وسالم موظف ← «موظف: سالم» (البادئ الثابت وحده)."""
    from models import entities as en
    prefixes = {t: dict.__getitem__(en.PREFIX, t)
                for t in ("customer", "supplier", "employee", "worker",
                          "other")}
    out = []
    for e in conn.execute(
            "SELECT e.id, e.name, e.entity_type, a.id aid, a.name aname"
            " FROM entities e JOIN accounts a ON a.id=e.account_id"
            " WHERE e.is_deleted=0").fetchall():
        want = prefixes.get(e["entity_type"])
        if not want or (e["aname"] or "").startswith(want):
            continue
        for t, p in prefixes.items():
            if t != e["entity_type"] and (e["aname"] or "").startswith(p):
                new = want + e["aname"][len(p):]
                conn.execute("UPDATE accounts SET name=? WHERE id=?",
                             (new, e["aid"]))
                _log(conn, username, "accounts", e["aid"],
                     f"اسم حساب الجهة يتبع نوعها: {e['aname']} ← {new}")
                out.append(("اسم حساب جهة لا يوافق نوعها",
                            f"{e['aname']} ← {new}"))
                break
    return out


FIXERS = (_fix_entity_types, _fix_staff_structure, _fix_account_types,
          _fix_entity_prefixes)


def autofix(conn, username=WHO):
    """يُجري الإصلاحات الآمنة كلها — [(البند، التفصيل)] بما أُصلح.

    كل مُصلِحٍ في نقطة حفظٍ مستقلة: ما فشل يتراجع وحده ولا يُفشل غيره."""
    out = []
    for i, fn in enumerate(FIXERS):
        sp = f"self_audit_{i}"
        conn.execute(f"SAVEPOINT {sp}")
        try:
            out += fn(conn, username)
            conn.execute(f"RELEASE {sp}")
        except Exception:
            conn.execute(f"ROLLBACK TO {sp}")
            conn.execute(f"RELEASE {sp}")
    return out


# ══════════════════════════════ الفحص ══════════════════════════════

def _check_lines(conn):
    out = []
    r = conn.execute(
        "SELECT COUNT(*) n, GROUP_CONCAT(DISTINCT COALESCE(e.doc_no,e.id)) d"
        " FROM journal_lines l JOIN journal_entries e ON e.id=l.entry_id"
        " AND e.is_deleted=0 LEFT JOIN accounts a ON a.id=l.account_id"
        " WHERE a.id IS NULL").fetchone()
    if r["n"]:
        out.append((ERROR, "أسطر قيود على حسابٍ غير موجود في الدليل",
                    f"{r['n']} سطر — في القيود: {(r['d'] or '')[:200]}"
                    " — لا تظهر في أي قائمة؛ أعد توجيهها لحسابٍ صحيح", []))
    return out


def _check_entities(conn):
    from models import entities as en
    out = []
    lost = [r["name"] for r in conn.execute(
        "SELECT e.name FROM entities e LEFT JOIN accounts a"
        " ON a.id=e.account_id WHERE e.is_deleted=0"
        " AND COALESCE(e.entity_type,'')<>'internal' AND a.id IS NULL")]
    if lost:
        out.append((ERROR, "جهات بلا حساب في الدليل",
                    "، ".join(lost[:15]) + " — حركاتها لا تُرحَّل", []))
    stuck = []
    for e in conn.execute(
            "SELECT * FROM entities WHERE is_deleted=0 AND entity_type IN"
            " ('employee','worker') AND account_id IS NOT NULL").fetchall():
        if en.staff_type_of_account(conn, e["account_id"]) is None and \
                en.type_of_account(conn, e["account_id"]):
            stuck.append(e["name"])
    if stuck:
        out.append((WARN, "موظفون نُقلت حساباتهم إلى مجموعة جهاتٍ تجارية",
                    "، ".join(stuck[:15]) + " — لهم مستحقاتٌ لم تُصرف فبقوا"
                    " موظفين: اصرفها أو حوّلها بقيد، فيُنقل نوعهم آلياً", []))
    return out


def _check_position(conn):
    from models import statements as st
    from services import numfmt as _nf
    try:
        fp = st.financial_position(conn, compare_to="")
    except Exception as e:                      # لا يُفشل الفحص كله
        return [(WARN, "تعذّر حساب قائمة المركز المالي", str(e)[:200], [])]
    out = []
    for dim, unit, ok in (("cash", "ريال", fp["balanced_cash"]),
                          ("gold", "جم", fp["balanced_gold"])):
        if not ok:
            d = fp[dim]["totals"].get("diff", 0)
            out.append((ERROR, "قائمة المركز المالي لا تتوازن"
                        + (" (الذهب)" if dim == "gold" else ""),
                        f"الفرق {_nf.f2(d)} {unit}: الأصول ≠ الخصوم + حقوق"
                        " الملكية + نتيجة الفترة", []))
    return out


def _check_documents(conn, limit=30):
    from models import doc_check
    out = []
    try:
        ms = doc_check.mismatches(conn, limit=limit)
    except Exception:
        return out
    if ms:
        out.append((ERROR, "مستندات يخالف قيدُها ورقتها",
                    " · ".join(f"{m['kind']} {m['doc']} ({m['date']}):"
                               f" {m['problems'][0]}" for m in ms[:8])
                    + (f" … و{len(ms) - 8} غيرها" if len(ms) > 8 else ""),
                    []))
    return out


def scan(conn, deep=False):
    """الفحص وحده (قراءةٌ محضة) — [(الخطورة، البند، التفصيل، الأكواد)]."""
    items = []
    for fn in (coa_audit.audit, _check_lines, _check_entities,
               _check_position):
        try:
            items += fn(conn)
        except Exception as e:
            items.append((WARN, f"تعذّر فحصٌ ({fn.__name__})", str(e)[:200],
                          []))
    if deep:
        items += _check_documents(conn)
    order = {ERROR: 0, WARN: 1, INFO: 2}
    items.sort(key=lambda x: order.get(x[0], 3))
    return items


def summarize(items, fixed=(), deep=False):
    errors = sum(1 for s, *_ in items if s == ERROR)
    warns = sum(1 for s, *_ in items if s == WARN)
    return {"items": list(items), "fixed": list(fixed), "errors": errors,
            "warnings": warns, "ok": errors == 0,
            "deep": bool(deep),
            "at": _dt.datetime.now().strftime("%Y-%m-%d %H:%M")}


def run(conn, fix=True, deep=False, username=WHO):
    """الإصلاح الآمن ثم الفحص — ملخصٌ واحد (في معاملة كتابة إن `fix`)."""
    fixed = autofix(conn, username) if fix else []
    return summarize(scan(conn, deep=deep), fixed, deep)


def _log(conn, username, table, rec_id, msg):
    try:
        from services.audit import log_action
        log_action(conn, username, "update", table, rec_id, msg)
    except Exception:
        pass
