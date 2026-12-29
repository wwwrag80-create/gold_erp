# -*- coding: utf-8 -*-
"""قطع الموديلات عبر السنوات (5.12.88) — مصدرٌ واحد للدليل والأعمار والربحية.

طلب صاحب النظام: «لما أفتح سنة جديدة كل الشاشات تكون صافية ما عدا شاشة دليل
الموديلات: تبقى الصور محفوظة، وتبقى أعمار الموديلات وربحية الموديل كلها
محفوظة. وأي طقمٍ محفوظٌ ببياناته».

ولكل سنةٍ مستقلة قاعدتها (`services.year_db`). فهنا تُقرأ قواعد السنوات
السابقة **للقراءة فقط** وتُوصل بقاعدة السنة المفتوحة قطعةً قطعة بالباركود:

* طقمٌ بقي في الخزنة ودخل السنة الجديدة برصيدٍ افتتاحي: القطعة نفسها — عمرها
  من **آخر دخولٍ فعليّ** لها (توريدها أو آخر مرتجعٍ رجع بها) لا من يوم الرصيد
  الافتتاحي، ولا تُعدّ وارداً مرةً ثانية.
* طقمٌ بِيع في سنةٍ سابقة: يبقى «في الخارج» عند صاحبه من آخر خروجٍ له حتى
  يرجع — فيبدأ عمره في الخزنة من يوم رجوعه.
* طقمٌ بقي في الخزنة ولم يُدخل رصيده بعد: يبقى ظاهراً ومعه سنته.
* رقمٌ أُعيد استعماله في السنة الجديدة لتوريدٍ جديد: قطعةٌ أخرى.
* طقمٌ حُذف بعد ترحيله (أو فُقد في الجرد): خرج من كل القوائم ولا يعود من سجل
  السنة السابقة. وسطرٌ أُلغي من الرصيد الافتتاحي: يعود كما كان قبل ترحيله.
* طقمٌ صُحّح رقمه بعد ترحيله: القطعة نفسها بعمرها وموديلها (5.12.89).

**وحركة القطعة تُعدّ بالقطعة لا بعدد الفواتير**: دخولٌ إلى الخزنة وخروجٌ
منها. طقمٌ بِيع على جزءين خرج مرةً واحدة (حين خرج آخره)، والفاتورة الملغاة
بعكسٍ لم تُخرجه ولم تُدخله. فيصحّ لكل موديلٍ وفي كل وقت:

        العدد = الوارد + المرتجع − المبيعات = ما في الخزنة

قراءةٌ محضة: لا تكتب في قاعدةٍ شيئاً. (إعادة تسمية موديلٍ في السنة الجديدة
تُحفظ في ملفٍّ مشترك تُقرأ به أسماء السنوات السابقة — `remember_rename`.)
"""
import json
import os
import pathlib
import threading

from models import wo_moves as wm

SUPPLY, RETURN, SALE = "supply", "return", "sale"
IN_STOCK, SOLD = wm.IN_STOCK, wm.SOLD
ALIAS_NAME = "model_alias.json"

_lock = threading.RLock()
_SNAP = {}                       # مسار القاعدة ← (بصمتها، قطعها)
_CHAIN = {}                      # مسار القاعدة ← (البصمات كلها، السلسلة)


# ══════════════════════════ أين نحن ══════════════════════════

def _file(conn):
    try:
        return conn.execute("PRAGMA database_list").fetchone()[2] or ""
    except Exception:                            # noqa: BLE001
        return ""


def _where(conn):
    """(مسار القاعدة، مجلّد المصنع، السنة أو None للرئيسية)."""
    f = _file(conn)
    if not f:
        return "", None, None
    p = pathlib.Path(f)
    if p.parent.parent.name == "years" and p.parent.name.isdigit():
        return f, p.parents[2], int(p.parent.name)
    return f, p.parent, None


def _earlier(root, year):
    """[(سنة القاعدة، مسارها)] لكل ما قبل `year` — الأقدم أولاً. والرئيسية
    تحمل ما قبل أول سنةٍ مستقلة، فسنتُها آخرُ سنةٍ فيها."""
    if not year or root is None:
        return []
    out, fresh = [], []
    try:
        for d in (root / "years").iterdir():
            if d.name.isdigit() and (d / "gold_erp.db").exists():
                fresh.append(int(d.name))
    except OSError:
        return []
    main = root / "gold_erp.db"
    if main.exists():
        out.append((min(fresh or [year]) - 1, main))
    out += [(y, root / "years" / str(y) / "gold_erp.db")
            for y in sorted(fresh) if y < year]
    return out


def has_earlier(conn):
    """هل القاعدة سنةٌ مستقلة قبلها سنواتٌ محفوظة؟"""
    _f, root, year = _where(conn)
    return bool(_earlier(root, year))


def _stamp(path):
    """بصمة القاعدة: تتغيّر مع كل كتابةٍ فيها (الملف وسجلّ WAL)."""
    out = []
    for p in (str(path), str(path) + "-wal"):
        try:
            st = os.stat(p)
            out.append((st.st_mtime_ns, st.st_size))
        except OSError:
            out.append(None)
    return tuple(out)


# ══════════════════════════ أسماء الموديلات ══════════════════════════

def _alias_path(root):
    return (root / ALIAS_NAME) if root is not None else None


def _renames(root):
    """[(السنة، مفتاح الاسم القديم، الاسم الجديد)] بترتيب حدوثها.

    إعادة تسميةٍ في سنة 2027 غيّرت أطقم 2027 في قاعدتها، وتُقرأ بها السنوات
    **قبلها** وحدها: من كتب الاسم القديم بعدها في 2028 يعني موديلاً آخر."""
    try:
        d = json.loads(_alias_path(root).read_text(encoding="utf-8"))
    except Exception:                            # noqa: BLE001
        return []
    if isinstance(d, dict):                      # صيغة 5.12.88
        return [(9999, k, str(v or "")) for k, v in d.items()]
    try:
        return [(int(y), str(k), str(v or "")) for y, k, v in d]
    except (TypeError, ValueError):
        return []


def _renamer(root, year, events=None):
    """دالةٌ تعيد اسم موديلٍ كُتب في قاعدة سنة `year` كما يُسمّى الآن —
    و'' إن حُذف موديله."""
    from models.models_catalog import canon_model
    ev = [e for e in (_renames(root) if events is None else events)
          if e[0] > (year or 0)]
    memo = {}

    def name(model):
        model = str(model or "").strip()
        if not ev or not model:
            return model
        if model not in memo:
            m = model
            for _y, old, new in ev:
                if m and canon_model(m) == old:
                    m = new
            memo[model] = m
        return memo[model]
    return name


def remember_rename(conn, old, new):
    """اسم الموديل الجديد في السنوات السابقة أيضاً — بلا كتابةٍ في قواعدها.

    الصورة تتبع الاسم الجديد (المجلّد مشترك)، وأطقمُ السنوات السابقة كُتب
    فيها الاسم القديم: فتُقرأ بالجديد. `new` فارغ = حُذف الموديل. ولا شيء
    يُكتب في القاعدة الرئيسية (لا سنوات قبلها)."""
    from models.models_catalog import canon_model
    _f, root, year = _where(conn)
    if not _earlier(root, year):
        return False
    a, b = canon_model(old), str(new or "").strip()
    if a == "—":
        return False
    with _lock:
        d = [list(e) for e in _renames(root)] + [[int(year), a, b]]
        p = _alias_path(root)
        tmp = p.with_suffix(".tmp")
        tmp.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
        tmp.replace(p)
    return True


def current_name(conn, model, year=None):
    """اسم موديلٍ كُتب في سنةٍ سابقة (`year`) كما يُسمّى الآن."""
    _f0, root, here = _where(conn)
    if not _earlier(root, here):
        return model
    return _renamer(root, year)(model)


# ══════════════════════════ قطع قاعدةٍ واحدة ══════════════════════════

def _cols(conn, table):
    return {r[1] for r in conn.execute(f"PRAGMA table_info({table})")}


def _f(v):
    try:
        return float(v or 0.0)
    except (TypeError, ValueError):
        return 0.0


def _steps(wo, moves, skip):
    """[(التاريخ، بيعٌ أو مرتجع، تجارتها)] — مرّات خروج القطعة من الخزنة كلها
    ودخولها إليها، بترتيب حركتها الحقيقي (`wo_moves.order`)."""
    mv = [m for m in moves if m["id"] not in skip]
    born = wm.birth(wo) or (wm._start(wm._by_date(mv)) if mv
                            else (wo["status"] or IN_STOCK))
    if not mv:
        return born, []
    full = wm._full(wo)
    state = wm._init(mv, born, full)
    out = []
    for m in wm.order(mv, born, full):
        was = state[0] > wm.EPS
        state = wm._apply(state, m)
        now = state[0] > wm.EPS
        if was and not now:
            out.append((str(m["date"] or "")[:10], SALE, m.get("trade")))
        elif now and not was:
            out.append((str(m["date"] or "")[:10], RETURN, m.get("trade")))
    return born, out


def _renumbered(conn):
    """{معرّف الطقم: أرقامه السابقة} من سجل «تصحيح الباركود»."""
    out = {}
    try:
        rows = conn.execute(
            "SELECT record_id, details FROM audit_log WHERE action='rename'"
            " AND table_name='work_orders' ORDER BY id").fetchall()
    except Exception:                            # noqa: BLE001
        return out
    for wid, txt in rows:
        head, sep, rest = str(txt or "").partition(" ← ")
        old = head.partition(": ")[2].strip()
        if sep and old:
            out.setdefault(wid, []).append(old)
    return out


def snapshot(conn):
    """قطع هذه القاعدة وحدها: [قاموسٌ لكل باركود قائم].

    لا يدخلها السطر الخدمي «أجر» ولا بطاقات الذهب بالوزن بلا رقم «⚖».
    وما حُذف بعد دخوله (`gone`) يُذكر ليُعرف أنه خرج — ولا يُعرض: وعلامته أن
    قيد دخوله وسطره فيه قائمان (أو هو طقم مرتجع)، فإن أُلغي سطره أو قيده
    فكأنه لم يدخل هذه السنة."""
    from models import reversal
    wc, ic = _cols(conn, "work_orders"), _cols(conn, "invoices")
    if not wc:
        return []
    svc = " AND COALESCE(w.is_service,0)=0" if "is_service" in wc else ""
    trade = "COALESCE(i.trade,'sale')" if "trade" in ic else "'sale'"
    opening = {r[0] for r in conn.execute(
        "SELECT DISTINCT jl.entry_id FROM journal_lines jl JOIN accounts a"
        " ON a.id=jl.account_id WHERE a.code='3900'")}
    skip = reversal.cancelled_invoice_ids(conn)
    moves = {}
    for r in conn.execute(
            "SELECT it.work_order_id wid, i.id, i.kind, i.invoice_date date,"
            " SUM(it.registered_weight) w, i.created_at c, i.customer_id cid,"
            f" {trade} trade FROM invoice_items it"
            " JOIN invoices i ON i.id=it.invoice_id"
            " WHERE i.is_deleted=0 AND i.kind IN ('sale','sale_return')"
            " AND it.work_order_id IS NOT NULL"
            " GROUP BY it.work_order_id, i.id"):
        moves.setdefault(r["wid"], []).append(dict(r))
    wm.add_edits(conn, moves)
    names = {r[0]: r[1] for r in conn.execute("SELECT id, name FROM entities")}
    was = _renumbered(conn)

    out = []
    for w in conn.execute(
            "SELECT w.*, e.entry_date ed, e.source_table src"
            " FROM work_orders w LEFT JOIN journal_entries e"
            " ON e.id=w.entry_id WHERE (w.is_deleted=0 OR ("
            "  COALESCE(w.is_bulk,0)=0 AND (((w.notes LIKE ? OR w.notes LIKE ?)"
            "    AND w.notes NOT LIKE ?) OR ("
            "   e.is_deleted=0 AND EXISTS(SELECT 1 FROM wo_batch_lines l"
            "    WHERE l.work_order_id=w.id AND l.entry_id=w.entry_id)))))"
            " AND COALESCE(w.work_order_no,'') NOT LIKE '⚖%'" + svc
            + " ORDER BY w.id", tuple(f"%{n}%" for n in wm.STUB_NOTES)
            # 5.12.133: بطاقةٌ طُويت مع مستندها كأنها لم تكن
            + (f"%{wm.RETIRED_NOTE}%",)):
        mv = moves.get(w["id"], [])
        bulk = bool(w["is_bulk"])
        sup = str(w["ed"] or w["created_at"] or "")[:10]
        is_open = bool(w["entry_id"]) and w["entry_id"] in opening
        rem = w["remaining_weight"] if "remaining_weight" in wc else None
        big, aft = _f(w["big_stones"]), _f(w["stones_after_discount"])
        p = {
            "id": w["id"], "year": None, "wo": str(w["work_order_no"] or ""),
            "model": (w["model_no"] or "").strip(), "bulk": bulk,
            "status": SOLD if w["status"] == SOLD else IN_STOCK,
            "reg": _f(w["registered_weight"]),
            "weight": _f(w["registered_weight"] if rem is None else rem),
            "standing": _f(w["standing_gold"]), "gold": _f(w["gold_weight"]),
            "wage_per_gram": _f(w["wage_per_gram"]),
            "small_stones": _f(w["small_stones"]), "big_stones": big,
            "item_type": (w["item_type"] or "").strip(),
            "stones": big >= 0.005 and aft >= 0.005,
            "any_stones": big >= 0.005 or aft >= 0.005,
            "created": str(w["created_at"] or "")[:10], "sup": sup,
            "how": ("رصيد افتتاحي" if is_open else
                    "مشتريات" if w["src"] == "set_purchases" else "توريد"),
            # القطعة نفسها إن سبق رقمها في سنةٍ قبلها: رصيدٌ افتتاحي أو
            # طقمٌ أُدخل عبر مرتجع — لا توريدٌ جديد بالرقم نفسه
            "carry": is_open or any(n in str(w["notes"] or "")
                                    for n in wm.STUB_NOTES),
            "carried": False, "out_date": "", "holder": "—",
            "gone": bool(w["is_deleted"]), "was": was.get(w["id"], ()),
            "born": IN_STOCK, "ev": [], "ins": [], "outs": [],
        }
        live = [m for m in mv if m["id"] not in skip
                and m["kind"] != wm.ADJ]
        # كل بيعٍ بصاحبه: «في الخارج» من آخر خروجٍ حتى تاريخ التقرير
        p["outs"] = sorted(((str(m["date"] or "")[:10], m["id"],
                             names.get(m["cid"]) or "—") for m in live
                            if m["kind"] == wm.SALE), key=lambda t: t[:2])
        # العمر من آخر دخول: كل مرتجعٍ رجع به إلى الخزنة
        p["ins"] = [(str(m["date"] or "")[:10],
                     "مشتريات" if m.get("trade") == "purchase" else "مرتجع")
                    for m in live if m["kind"] == wm.RETURN]
        if not bulk:
            p["born"], steps = _steps(w, mv, skip)
            for d, kind, tr in steps:
                if tr == "purchase":     # من موردٍ لا من عميل: وارد أو نقصُه
                    p["ev"].append((d, SUPPLY, 1 if kind == RETURN else -1))
                else:
                    p["ev"].append((d, kind, 1))
        out.append(p)
    return out


def _snap_file(path):
    from services import year_db
    key = str(path)
    st = _stamp(path)
    with _lock:
        hit = _SNAP.get(key)
        if hit and hit[0] == st:
            return hit[1]
    c = year_db._ro(path)
    try:
        rows = snapshot(c)
    finally:
        c.close()
    with _lock:
        _SNAP[key] = (st, rows, {p["wo"]: p["model"] for p in rows
                                 if p["model"] and not p["bulk"]})
    return rows


def saved_model(conn, wo_no):
    """موديل الباركود المحفوظ من السنوات السابقة — أحدثُها، وباسمه الحالي
    إن أُعيدت تسميته. '' إن لم يُحفظ له موديل (أو حُذف موديله).

    «كل باركودٍ يُحفظ موديله بين كل السنوات» (5.12.89): فالرقم الذي يدخل
    السنة الجديدة بلا موديلٍ مكتوب يذهب إلى موديله في الدليل."""
    no = str(wo_no or "").strip()
    _f0, root, year = _where(conn)
    early = _earlier(root, year)
    if not no or not early:
        return ""
    for y, path in reversed(early):
        try:
            _snap_file(path)
        except Exception:                        # noqa: BLE001
            continue
        with _lock:
            m = (_SNAP.get(str(path)) or (0, 0, {}))[2].get(no)
        if m:
            return _renamer(root, y)(m)
    return ""


# ══════════════════════════ السلسلة ══════════════════════════

def _begin(p):
    """قطعةٌ يبدأ بها سجلّها: وُلدت في الخزنة فهي واردة يوم دخولها."""
    p = dict(p)
    if p["born"] == IN_STOCK and not p["bulk"]:
        p["ev"] = [(p["sup"], SUPPLY, 1)] + p["ev"]
    if p["born"] == IN_STOCK or not p["ins"]:
        p["ins"] = [(p["sup"], p["how"])] + p["ins"]
    return p


def _same(q, p):
    """هل `p` (سنةٌ لاحقة) هي القطعة `q` نفسها؟ الرصيد الافتتاحي والمرتجع:
    نعم. والتوريد بالرقم نفسه: نعم إن كانت ما زالت في الخزنة وبالوزن نفسه
    (أُدخل رصيدها توريداً) — وإلا فالرقم أُعيد استعماله لقطعةٍ أخرى."""
    if p["carry"]:
        return True
    if q["gone"]:                        # حُذف ثم وُرّد برقمه: قطعةٌ جديدة
        return False
    return (q["status"] == IN_STOCK and
            abs(q["weight"] - p["reg"]) <= max(0.05, 0.02 * q["weight"]))


def _link(live, rest, p):
    no = p["wo"]
    q = live.get(no)
    if q is None and p["carry"]:         # صُحّح رقمه بعد ترحيله
        for old in p["was"]:
            if old in live and not live[old]["bulk"] \
                    and live[old]["year"] != p["year"]:
                q = live.pop(old)
                break
    if q is None:
        live[no] = _begin(p)
        return
    if p["bulk"] and q["bulk"]:
        live[no] = _begin(p)             # رصيدٌ وزني: السنة الأحدث تحمله
        return
    if p["bulk"] or q["bulk"] or not _same(q, p):
        rest.append(q)
        live[no] = _begin(p)
        return
    n = dict(p)
    # ما مُسح موديله في السنة المفتوحة عمداً يبقى بلا موديل كما في الدليل
    n["model"] = p["model"] or ("" if p["id"] else q["model"])
    n["carried"] = True
    ev, ins = list(q["ev"]), list(q["ins"])
    if p["born"] == IN_STOCK:
        if q["status"] != IN_STOCK:      # كانت مباعة ودخلت الرصيد: رجعت
            ev.append((p["sup"], RETURN, 1))
            ins.append((p["sup"], p["how"]))
    elif q["status"] == IN_STOCK:        # رجعت من عميلٍ بلا فاتورة خروج
        first = p["ev"][0][0] if p["ev"] else p["sup"]
        ev.append((first, SALE, 1))
    n["ev"], n["ins"] = ev + p["ev"], ins + p["ins"]
    n["outs"] = q["outs"] + p["outs"]
    live[no] = n


def pieces(conn):
    """كل قطع الموديلات: هذه السنة وما قبلها — كل قطعةٍ مرةً واحدة بحالتها
    الأحدث. `year` سنةُ القاعدة إن كانت من سنةٍ سابقة ولم تدخل هذه (ولا
    `id` لها هنا)، و`carried` قطعةٌ موصولةٌ بسنواتٍ سابقة."""
    here, root, year = _where(conn)
    early = _earlier(root, year)
    key = None
    if here and not conn.in_transaction:
        key = (_stamp(here), tuple((str(p), _stamp(p)) for _y, p in early),
               _stamp(_alias_path(root)) if early else None)
        with _lock:
            hit = _CHAIN.get(here)
            if hit and hit[0] == key:
                return hit[1]
    from models.models_catalog import best_name, canon_model
    live, rest = {}, []
    events = _renames(root) if early else []
    for y, path in early:
        try:
            snap = _snap_file(path)
        except Exception:                        # noqa: BLE001
            continue                             # سنةٌ تعذّرت: الباقي يُعرض
        now = _renamer(root, y, events)
        for p in snap:
            _link(live, rest, dict(p, id=None, year=y,
                                   model=now(p["model"])))
    for p in snapshot(conn):
        _link(live, rest, p)
    out = [p for p in list(live.values()) + rest if not p["gone"]]
    votes = {}                       # الاسم الواحد كما في `models_catalog.namer`
    for p in out:
        if p["model"]:
            v = votes.setdefault(canon_model(p["model"]), {})
            v[p["model"]] = v.get(p["model"], 0) + 1
    shown = {k: best_name(v) for k, v in votes.items()}
    for p in out:
        if p["model"]:
            p["model"] = shown[canon_model(p["model"])]
    if key is not None:
        with _lock:
            _CHAIN[here] = (key, out)
    return out


def fill_saved(conn, username="system"):
    """مرةً واحدة لكل سنة: ما دخلها رصيداً افتتاحياً (أو مرتجعاً) وخانة
    موديله فارغة يعود إلى موديله المحفوظ (5.12.89). يعيد عدد ما عاد."""
    from models import models_catalog as mc
    key = "saved_models_filled"
    if not has_earlier(conn) or conn.execute(
            "SELECT 1 FROM app_settings WHERE key=?", (key,)).fetchone():
        return 0
    n = 0
    for p in snapshot(conn):
        if p["carry"] and not p["model"] and not p["bulk"] \
                and not p["gone"]:
            m = saved_model(conn, p["wo"])
            if m:
                mc.assign_model(conn, p["id"], m, username)
                n += 1
    conn.execute("INSERT INTO app_settings(key, value) VALUES(?,?)",
                 (key, str(n)))
    return n


def extra(conn):
    """قطعُ السنوات السابقة التي لا سجلّ لها في هذه السنة — تُضاف إلى ما
    يُقرأ من قاعدتها مباشرةً. لا شيء في القاعدة الرئيسية."""
    if not has_earlier(conn):
        return []
    return [p for p in pieces(conn) if p["year"] is not None]


def carried(conn):
    """{معرّف الطقم هنا: قطعته الموصولة} لما دخل هذه السنة من سابقاتها."""
    if not has_earlier(conn):
        return {}
    return {p["id"]: p for p in pieces(conn)
            if p["carried"] and p["id"] is not None}


def each_earlier(conn, read):
    """صفوف `read(قاعدةٍ سابقة)` من كل سنةٍ قبل المفتوحة — قراءةٌ فقط، وحقل
    `model` بالاسم الجديد إن أُعيدت تسميته. وسنةٌ تعذّرت قراءتها تُترك."""
    from services import year_db
    _f0, root, year = _where(conn)
    out = []
    early = _earlier(root, year)
    events = _renames(root) if early else []
    for y, path in early:
        try:
            c = year_db._ro(path)
        except Exception:                        # noqa: BLE001
            continue
        try:
            now = _renamer(root, y, events)
            for r in read(c):
                out.append(dict(r, model=now(r.get("model"))
                                or "— بلا موديل —"))
        except Exception:                        # noqa: BLE001
            pass
        finally:
            c.close()
    return out


def last_in(p, as_of="9999"):
    """(تاريخ آخر دخولٍ للخزنة حتى `as_of`، كيف دخل) — أو None."""
    best = None
    for d, how in p["ins"]:
        if d and d <= as_of and (best is None or d >= best[0]):
            best = (d, how)
    return best


def last_out(p, as_of="9999"):
    """(تاريخ آخر خروجٍ حتى `as_of`، عند من) — أو None."""
    best = None
    for d, _i, who in p["outs"]:
        if d and d <= as_of and (best is None or d >= best[0]):
            best = (d, who)
    return best


def first_day(conn):
    """أول يومٍ تحرّكت فيه قطعة — بداية «كل الفترات»."""
    days = [d for p in pieces(conn) for d, _k, _n in p["ev"] if d]
    return min(days) if days else None


def counts(conn, date_from=None, date_to=None):
    """{مفتاح الموديل: {name, before, supply, returned, sold, count, pieces}}
    — بالقطعة.

    5.12.89: `pieces` كل قطع الموديل حتى آخر الفترة **بلا تكرار** (خرجت ورجعت
    عشر مراتٍ فهي قطعةٌ واحدة) — فما في الخارج منها = pieces − count.

    before = ما كان في الخزنة قبل الفترة · supply = الوارد فيها · returned =
    ما رجع · sold = ما خرج بالبيع · count = before + supply + returned − sold:
    ما في الخزنة آخر الفترة. والرقم التجميعي رصيدٌ بالوزن لا قطع."""
    from models.models_catalog import canon_model
    d1, d2 = str(date_from or ""), str(date_to or "9999")
    out, votes = {}, {}
    for p in pieces(conn):
        if p["bulk"]:
            continue
        ev = [e for e in p["ev"] if e[0] <= d2]
        if not ev and (p["ev"] or p["sup"] > d2):
            continue
        name = p["model"] or "— بلا موديل —"
        k = canon_model(name)
        r = out.setdefault(k, {"name": name, "before": 0, "supply": 0,
                               "returned": 0, "sold": 0, "count": 0,
                               "pieces": 0})
        r["pieces"] += 1
        v = votes.setdefault(k, {})
        v[name] = v.get(name, 0) + 1
        for d, kind, n in ev:
            sign = -n if kind == SALE else n
            r["count"] += sign
            if d < d1:
                r["before"] += sign
            elif kind == SALE:
                r["sold"] += n
            elif kind == RETURN:
                r["returned"] += n
            else:
                r["supply"] += n
    for k, r in out.items():             # الاسم الظاهر أكثرُ كتابةٍ وروداً
        r["name"] = max(votes[k].items(), key=lambda t: t[1])[0]
    return out
