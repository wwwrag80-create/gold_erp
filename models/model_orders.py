# -*- coding: utf-8 -*-
"""طلبات العملاء من دليل الموديلات (4.59).

العميل يقلّب صور الموديلات ويختار: «من هذا ثلاثة، ومن ذاك اثنان».
كان ذلك يُكتب في ورقةٍ أو رسالة، فيضيع أو يُنسى أيُّ موديلٍ بأيّ عدد.
الطلب هنا سجلٌّ له رقمه (`OR-00001`)، واسم العميل، والموديلات بعددها،
وحالته (مفتوح · مُسلَّم · ملغى) — ويُطبع بصور موديلاته بالعدد الذي
يختاره المستخدم في الصفحة، كطباعة صور الدليل.

**ولا أثر محاسبي له إطلاقاً**: الطلب نيّةُ شراء لا بيع — لا قيد ولا
مخزون ولا رصيد. البيع يقع في شاشة المبيعات كالمعتاد.

**وما يلزم تصنيعه** يُحسب من الخزنة الآن: الموديل المطلوب منه خمسة
وفي الخزنة اثنان ينقصه ثلاثة — لطلبٍ واحد، وللطلبات المفتوحة كلها
مجتمعةً (خلاصة التصنيع).

**متى يُعدّ الموديل مُسلَّماً؟ (5.12.97)** حين يأخذه صاحبه: كل طقمٍ من
موديله بِيع **له** بعد تسجيل الطلب ينقص من المطلوب، فإن اكتمل صار الطلب
«مُسلَّم» وحده. ويُحسب من فواتير البيع القائمة لحظة القراءة لا من رقمٍ
مخزَّن — فتعديل الفاتورة أو حذفها أو استعادتها يُصحّحه بلا خطوةٍ أخرى.
وما لم يُسلَّم بعد يُنبّه عنه (`waiting`) كلما دخل الموديل أو خرج.
"""
import datetime as _dt

from services.audit import log_action

PREFIX = "OR"
STATUSES = {"open": "مفتوح", "done": "مُسلَّم", "cancelled": "ملغى"}

SCHEMA = """
CREATE TABLE IF NOT EXISTS model_orders(
  id            INTEGER PRIMARY KEY AUTOINCREMENT,
  order_no      TEXT    NOT NULL,
  customer_name TEXT    NOT NULL,
  entity_id     INTEGER,
  order_date    TEXT    NOT NULL,
  due_date      TEXT,
  status        TEXT    NOT NULL DEFAULT 'open',
  notes         TEXT    NOT NULL DEFAULT '',
  created_by    TEXT,
  created_at    TEXT    DEFAULT (datetime('now','localtime')),
  updated_at    TEXT,
  is_deleted    INTEGER NOT NULL DEFAULT 0,
  closed_item   INTEGER
);
CREATE TABLE IF NOT EXISTS model_order_lines(
  id        INTEGER PRIMARY KEY AUTOINCREMENT,
  order_id  INTEGER NOT NULL REFERENCES model_orders(id),
  model_no  TEXT    NOT NULL,
  qty       INTEGER NOT NULL DEFAULT 1,
  note      TEXT    NOT NULL DEFAULT '',
  seq       INTEGER NOT NULL DEFAULT 0,
  base_item INTEGER
);
CREATE INDEX IF NOT EXISTS idx_model_order_lines_order
  ON model_order_lines(order_id);
CREATE INDEX IF NOT EXISTS idx_model_orders_status
  ON model_orders(status, is_deleted);
"""


def ensure_schema(conn):
    for stmt in SCHEMA.split(";"):
        if stmt.strip():
            conn.execute(stmt)
    # 5.12.97: «آخر بند فاتورةٍ وقت تسجيل السطر» — فما بِيع قبله ليس تسليماً
    # له؛ و«آخر بندٍ وقت الإغلاق اليدوي» للطلب
    for t, c in (("model_order_lines", "base_item"),
                 ("model_orders", "closed_item")):
        if c not in _cols(conn, t):
            conn.execute(f"ALTER TABLE {t} ADD COLUMN {c} INTEGER")


def _cols(conn, table):
    return {r[1] for r in conn.execute(f"PRAGMA table_info({table})")}


def _last_item(conn):
    """رقم آخر بند فاتورة — الترقيم متزايدٌ لا يُعاد، فهو «الآن»."""
    return int(conn.execute(
        "SELECT COALESCE(MAX(id),0) FROM invoice_items").fetchone()[0] or 0)


# ══════════════════════════════════════════════════════════════════
#  ما سُلِّم من الطلبات وما ينتظر (5.12.97)
# ══════════════════════════════════════════════════════════════════

def _who(conn, orders):
    """{رقم الطلب: معرّفات صاحبه بين الجهات} — ببطاقته إن رُبط بها، وإلا
    فبكل بطاقةٍ باسمه (الاسم المكتوب باليد يطابق بطاقته بلا تشديدٍ في
    الهمزات والمسافات)."""
    from models.entities import normalize_name as nn
    live, names = set(), {}
    for r in conn.execute("SELECT id, name FROM entities WHERE is_deleted=0"):
        live.add(r["id"])
        names.setdefault(nn(r["name"]), set()).add(r["id"])
    out = {}
    for o in orders:
        e = o["entity_id"]
        out[o["id"]] = ({e} if e in live else
                        set(names.get(nn(o["customer_name"]), ())))
    return out


def progress(conn, order_ids=None, model=None):
    """{معرّف السطر: {order_id, model, qty, done, left}} للطلبات غير الملغاة.

    الأقدم أولاً: من طلب الموديل مرّتين وأخذ قطعةً واحدة سُلِّم طلبه الأول.
    والقطعة تُحسب مرةً ولو رجعت وبيعت له ثانيةً، وما أخذه قبل الطلب ليس
    منه. والطلب المُغلق باليد لا يأخذ مما بِيع بعد إغلاقه.
    """
    from models.models_catalog import canon_model
    rows = conn.execute(
        "SELECT l.id lid, l.order_id oid, l.model_no m, l.qty q,"
        " l.base_item base, o.status, o.closed_item, o.created_at,"
        " o.entity_id, o.customer_name FROM model_order_lines l"
        " JOIN model_orders o ON o.id=l.order_id WHERE o.is_deleted=0"
        " AND o.status<>'cancelled' ORDER BY o.id, l.seq, l.id").fetchall()
    want = canon_model(model) if model else None
    lines = [dict(r, key=canon_model(r["m"])) for r in rows]
    if want:
        lines = [x for x in lines if x["key"] == want]
    if order_ids is not None:
        keys = {x["key"] for x in lines if x["oid"] in order_ids}
        lines = [x for x in lines if x["key"] in keys]
    if not lines:
        return {}
    who = _who(conn, [{"id": x["oid"], "entity_id": x["entity_id"],
                       "customer_name": x["customer_name"]}
                      for x in lines])
    ents = sorted(set().union(*who.values())) if who else []
    sold = {}               # (الجهة، الموديل) ← [(رقم البند، الطقم، وقته)]
    for n in range(0, len(ents), 400):
        part = ents[n:n + 400]
        for r in conn.execute(
                "SELECT it.id, it.work_order_id w, i.customer_id c,"
                " i.created_at t, wo.model_no m FROM invoice_items it"
                " JOIN invoices i ON i.id=it.invoice_id"
                " JOIN work_orders wo ON wo.id=it.work_order_id"
                " WHERE i.is_deleted=0 AND i.kind='sale'"
                " AND COALESCE(i.trade,'sale')='sale'"
                " AND COALESCE(wo.is_service,0)=0"
                " AND TRIM(COALESCE(wo.model_no,''))<>''"
                f" AND i.customer_id IN ({','.join('?' * len(part))})"
                " ORDER BY it.id", part):
            sold.setdefault((r["c"], canon_model(r["m"])), []).append(
                (r["id"], r["w"], r["t"] or ""))
    taken, out = set(), {}
    for x in lines:
        had, new = set(), []
        for e in who.get(x["oid"], ()):
            for iid, wo, t in sold.get((e, x["key"]), ()):
                before = (iid <= x["base"] if x["base"] is not None
                          else t < (x["created_at"] or ""))
                if before:
                    had.add(wo)
                else:
                    new.append((iid, e, wo))
        done = 0
        # المُغلق باليد: يُحسب له ما أخذه حتى إغلاقه وحده
        stop = x["closed_item"] if x["status"] == "done" else None
        if x["status"] != "done" or stop is not None:
            for iid, e, wo in sorted(new):
                if done >= int(x["q"]):
                    break
                if wo in had or (e, wo) in taken or \
                        (stop is not None and iid > stop):
                    continue
                taken.add((e, wo))
                done += 1
        if x["status"] == "done":
            done = int(x["q"])              # أُغلق باليد: سُلِّم كما قيل
        if order_ids is None or x["oid"] in order_ids:
            out[x["lid"]] = {
                "order_id": x["oid"], "model": x["m"], "qty": int(x["q"]),
                "status": x["status"], "customer": x["customer_name"],
                "entities": who.get(x["oid"], set()), "done": done,
                "left": max(0, int(x["q"]) - done)}
    return out


def _open_left(conn):
    """{رقم الطلب المفتوح: ما بقي من قطعه} — والصفر مُسلَّمٌ كلّه."""
    out = {}
    for p in progress(conn).values():
        if p["status"] == "open":
            out[p["order_id"]] = out.get(p["order_id"], 0) + p["left"]
    return out


def waiting(conn, model, entity_id=None, taking=0):
    """أصحاب الطلبات الذين ينتظرون هذا الموديل: [{name, left}] — الأقدم
    طلباً أولاً. فارغةٌ ⇐ لا أحد يطلبه، أو سُلِّم لكل من طلبه.

    `taking` قطعٌ من الموديل نفسه في فاتورة هذا العميل (`entity_id`) لم
    تُرحَّل بعد: تُحسب له فلا يُنبَّه عمّا صار في يده.
    """
    model = str(model or "").strip()
    if not model:
        return []
    try:
        if not conn.execute("SELECT 1 FROM model_orders WHERE is_deleted=0"
                            " AND status='open' LIMIT 1").fetchone():
            return []
        prog = progress(conn, model=model)
    except Exception:                 # قاعدةٌ لم تُرحَّل بعد
        return []
    from models.entities import normalize_name as nn
    out, taking = {}, max(0, int(taking or 0))
    for p in prog.values():
        left = p["left"] if p["status"] == "open" else 0
        if left and taking and entity_id in p["entities"]:
            use = min(left, taking)
            left, taking = left - use, taking - use
        if left:
            k = nn(p["customer"])
            out.setdefault(k, {"name": p["customer"], "left": 0})
            out[k]["left"] += left
    return list(out.values())


def waiting_text(model, people, most=6):
    """نص الإشعار: «هذا طلب: محمد (2) · خالد — الموديل A12»."""
    if not people:
        return ""
    names = " · ".join(
        p["name"] + (f" ({p['left']})" if p["left"] > 1 else "")
        for p in people[:most])
    more = f" و{len(people) - most} غيرهم" if len(people) > most else ""
    return f"هذا طلب: {names}{more} — الموديل {str(model).strip()}"


def _stock(conn):
    """{الموديل: (بالخزنة، عند المناديب)} من الأطقم الآن."""
    from models import model_years, models_catalog as mc
    named, out = mc.namer(conn), {}
    for r in conn.execute(
            "SELECT TRIM(model_no) m,"
            " SUM(CASE WHEN status='in_stock' THEN 1 ELSE 0 END) i,"
            " SUM(CASE WHEN status='sold' THEN 1 ELSE 0 END) o"
            " FROM work_orders WHERE is_deleted=0 AND model_no IS NOT NULL"
            " AND TRIM(model_no)<>'' GROUP BY TRIM(model_no)"):
        i, o = out.get(named(r["m"]), (0, 0))
        out[named(r["m"])] = (i + int(r["i"] or 0), o + int(r["o"] or 0))
    # 5.12.88: وقطع السنوات السابقة التي لم تدخل هذه السنة بعد — العدد هنا
    # هو عدد «دليل الموديلات» نفسه
    for p in model_years.extra(conn):
        if not (p["model"] or "").strip():
            continue
        n = named(p["model"])
        i, o = out.get(n, (0, 0))
        out[n] = (i, o + 1) if p["status"] == "sold" else (i + 1, o)
    return out


def catalog(conn):
    """كل الموديلات التي يُطلب منها: المسجّلة في الأطقم، ومعها ما له
    صورةٌ في الدليل وإن لم تُنتج منه قطعة بعد (تصميمٌ يُعرض للعميل)."""
    from models import models_catalog as mc
    stock = _stock(conn)
    imgs = mc.models_with_images(conn)
    names = set(stock)
    known = {mc.canon_model(mc._safe_name(n)) for n in names}
    names |= {s for s in imgs if mc.canon_model(s) not in known}
    out = []
    for n in names:
        i, o = stock.get(n, (0, 0))
        out.append({"model": n, "in_count": i, "out_count": o,
                    "has_image": mc._stem(n) in imgs})
    out.sort(key=lambda m: mc.model_key(m["model"]))
    return out


def _clean_lines(lines):
    """يدمج الموديل المكرّر ويطرح الفارغ — والترتيب كما أُدخل."""
    merged, order = {}, []
    for ln in lines or []:
        m = str((ln.get("model") if isinstance(ln, dict) else ln[0])
                or "").strip()
        if not m:
            continue
        q = int((ln.get("qty") if isinstance(ln, dict) else ln[1]) or 0)
        note = str((ln.get("note") if isinstance(ln, dict) else "") or "")
        if q <= 0:
            continue
        if m not in merged:
            merged[m] = {"model": m, "qty": 0, "note": note.strip()}
            order.append(m)
        merged[m]["qty"] += q
        if note.strip() and not merged[m]["note"]:
            merged[m]["note"] = note.strip()
    return [merged[m] for m in order]


def save_order(conn, customer_name, lines, username, order_id=None,
               entity_id=None, order_date=None, due_date=None, notes=""):
    """يحفظ الطلب (جديداً أو تعديلاً لطلبٍ قائم) ويعيد رقمه."""
    ensure_schema(conn)
    name = str(customer_name or "").strip()
    if not name:
        raise ValueError("اكتب اسم العميل")
    items = _clean_lines(lines)
    if not items:
        raise ValueError("اختر موديلاً واحداً على الأقل بعددٍ أكبر من صفر")
    date = str(order_date or _dt.date.today().isoformat())[:10]
    due = str(due_date)[:10] if due_date else None
    from models import models_catalog as mc
    bases, now = {}, _last_item(conn)
    if order_id:
        cur = conn.execute("SELECT * FROM model_orders WHERE id=?"
                           " AND is_deleted=0", (order_id,)).fetchone()
        if not cur:
            raise ValueError("الطلب غير موجود")
        conn.execute(
            "UPDATE model_orders SET customer_name=?, entity_id=?,"
            " order_date=?, due_date=?, notes=?,"
            " updated_at=datetime('now','localtime') WHERE id=?",
            (name, entity_id, date, due, str(notes or ""), order_id))
        # ما سُلِّم من موديلٍ يبقى محسوباً بعد تعديل الطلب؛ والموديل المضاف
        # الآن يبدأ من الآن
        for r in conn.execute("SELECT model_no, base_item FROM"
                              " model_order_lines WHERE order_id=?",
                              (order_id,)):
            bases[mc.canon_model(r["model_no"])] = r["base_item"]
        conn.execute("DELETE FROM model_order_lines WHERE order_id=?",
                     (order_id,))
        oid, no = int(order_id), cur["order_no"]
        action = "update"
    else:
        from models import numbering
        no = numbering.next_no(conn, PREFIX)
        oid = conn.execute(
            "INSERT INTO model_orders(order_no,customer_name,entity_id,"
            "order_date,due_date,notes,created_by) VALUES(?,?,?,?,?,?,?)",
            (no, name, entity_id, date, due, str(notes or ""),
             username)).lastrowid
        action = "create"
    for i, ln in enumerate(items):
        conn.execute(
            "INSERT INTO model_order_lines(order_id,model_no,qty,note,seq,"
            "base_item) VALUES(?,?,?,?,?,?)",
            (oid, ln["model"], ln["qty"], ln["note"], i,
             bases.get(mc.canon_model(ln["model"]), now)))
    pieces = sum(ln["qty"] for ln in items)
    log_action(conn, username, action, "model_orders", oid,
               f"طلب {no} — {name}: {len(items)} موديل · {pieces} قطعة")
    return {"id": oid, "order_no": no, "models": len(items),
            "pieces": pieces}


def get_order(conn, order_id):
    """الطلب بأسطره، ومع كل موديل ما بالخزنة منه الآن وما ينقصه."""
    ensure_schema(conn)
    from models import models_catalog as mc
    o = conn.execute("SELECT * FROM model_orders WHERE id=? AND"
                     " is_deleted=0", (order_id,)).fetchone()
    if not o:
        return None
    stock = _stock(conn)
    named = mc.namer(conn)
    imgs = mc.models_with_images(conn)
    lines = []
    prog = progress(conn, {int(order_id)})
    for r in conn.execute("SELECT * FROM model_order_lines WHERE"
                          " order_id=? ORDER BY seq, id", (order_id,)):
        i, o_n = stock.get(named(r["model_no"]), (0, 0))
        p = prog.get(r["id"]) or {"done": 0, "left": int(r["qty"])}
        lines.append({"model": r["model_no"], "qty": int(r["qty"]),
                      "note": r["note"] or "", "in_count": i,
                      "done": p["done"], "left": p["left"],
                      "short": max(0, p["left"] - i),
                      "has_image": mc._stem(r["model_no"]) in imgs})
    d = dict(o)
    d["lines"] = lines
    d["models"] = len(lines)
    d["pieces"] = sum(x["qty"] for x in lines)
    d["delivered"] = sum(x["done"] for x in lines)
    if d["status"] == "open" and not any(x["left"] for x in lines):
        d["status"], d["auto"] = "done", True      # أخذ صاحبه كل ما طلب
    d["short"] = (sum(x["short"] for x in lines)
                  if d["status"] == "open" else 0)
    d["status_label"] = STATUSES.get(d["status"], d["status"])
    return d


def list_orders(conn, status="open", q=""):
    """الطلبات — الأحدث أولاً، والبحث باسم العميل أو رقم الطلب أو موديل."""
    ensure_schema(conn)
    sql = ("SELECT o.*, (SELECT COUNT(*) FROM model_order_lines l"
           "  WHERE l.order_id=o.id) n_models,"
           " (SELECT COALESCE(SUM(qty),0) FROM model_order_lines l"
           "  WHERE l.order_id=o.id) n_pieces"
           " FROM model_orders o WHERE o.is_deleted=0")
    p = []
    if status == "done":           # والمفتوح الذي سُلِّم كلّه مُسلَّمٌ أيضاً
        sql += " AND o.status IN ('done','open')"
    elif status and status != "all":
        sql += " AND o.status=?"
        p.append(status)
    q = str(q or "").strip()
    if q:
        sql += (" AND (o.customer_name LIKE ? OR o.order_no LIKE ? OR"
                " EXISTS (SELECT 1 FROM model_order_lines l WHERE"
                " l.order_id=o.id AND l.model_no LIKE ?))")
        p += [f"%{q}%"] * 3
    sql += " ORDER BY o.order_date DESC, o.id DESC"
    stock = _stock(conn)
    from models import models_catalog as mc
    named = mc.namer(conn)
    rows = conn.execute(sql, p).fetchall()
    by = {}
    for ln in progress(conn, {r["id"] for r in rows}).values():
        by.setdefault(ln["order_id"], []).append(ln)
    out = []
    for r in rows:
        d, lines = dict(r), by.get(r["id"], [])
        d["n_done"] = sum(x["done"] for x in lines)
        if d["status"] == "open" and lines and \
                not any(x["left"] for x in lines):
            d["status"], d["auto"] = "done", True
        if status and status != "all" and d["status"] != status:
            continue
        d["status_label"] = STATUSES.get(d["status"], d["status"])
        d["short"] = sum(
            max(0, x["left"] - stock.get(named(x["model"]), (0, 0))[0])
            for x in lines) if d["status"] == "open" else 0
        out.append(d)
    return out


def count_open(conn):
    try:
        ensure_schema(conn)
        return sum(1 for left in _open_left(conn).values() if left)
    except Exception:
        return 0


def set_status(conn, order_id, status, username):
    if status not in STATUSES:
        raise ValueError("حالة غير معروفة")
    ensure_schema(conn)
    o = conn.execute("SELECT order_no FROM model_orders WHERE id=? AND"
                     " is_deleted=0", (order_id,)).fetchone()
    if not o:
        raise ValueError("الطلب غير موجود")
    now = _last_item(conn)
    conn.execute("UPDATE model_orders SET status=?, closed_item=?,"
                 " updated_at=datetime('now','localtime') WHERE id=?",
                 (status, now if status == "done" else None, order_id))
    if status == "open" and not _open_left(conn).get(int(order_id), 1):
        # سُلِّم كلّه ثم أُعيد فتحه: يُطلب من جديد — ويُحسب ما يُباع من الآن
        conn.execute("UPDATE model_order_lines SET base_item=? WHERE"
                     " order_id=?", (now, order_id))
    log_action(conn, username, "update", "model_orders", order_id,
               f"طلب {o['order_no']} ← {STATUSES[status]}")
    return True


def delete_order(conn, order_id, username):
    """حذفٌ منطقي — الطلب لا يظهر ويبقى أثره في سجل التتبع."""
    # 5.9: رمز المدير — التعديل والحذف في البرنامج مقفلان به
    from services import desk_guard
    desk_guard.require(conn, "حذف الطلبات")
    ensure_schema(conn)
    o = conn.execute("SELECT order_no FROM model_orders WHERE id=?",
                     (order_id,)).fetchone()
    if not o:
        raise ValueError("الطلب غير موجود")
    conn.execute("UPDATE model_orders SET is_deleted=1 WHERE id=?",
                 (order_id,))
    log_action(conn, username, "soft_delete", "model_orders", order_id,
               f"حذف الطلب {o['order_no']}")
    return True


def production(conn):
    """خلاصة التصنيع: ما تطلبه الطلبات **المفتوحة** كلها مجتمعةً من كل
    موديل، وما في الخزنة منه، وما يلزم تصنيعه — الأكثر نقصاً أولاً."""
    ensure_schema(conn)
    stock = _stock(conn)
    from models import models_catalog as mc
    named = mc.namer(conn)
    agg = {}
    for p in progress(conn).values():
        if p["status"] != "open" or not p["left"]:
            continue                      # ما أخذه صاحبه لا يُصنَّع ثانيةً
        m = named(p["model"])
        a = agg.setdefault(m, {"model": m, "qty": 0, "customers": set()})
        a["qty"] += p["left"]
        a["customers"].add(p["customer"])
    out = []
    for a in agg.values():
        i = stock.get(a["model"], (0, 0))[0]
        out.append({"model": a["model"], "qty": a["qty"],
                    "customers": sorted(a["customers"]),
                    "in_count": i, "short": max(0, a["qty"] - i)})
    out.sort(key=lambda x: (-x["short"], mc.model_key(x["model"])))
    return out


def open_for_customer(conn, entity_id=None, name=""):
    """الطلبات المفتوحة لعميلٍ — لتنبيه شاشة المبيعات عند اختياره.

    خفيفةٌ عمداً (استعلامٌ واحد بلا صورٍ ولا خزنة): تُستدعى كلما تبدّل
    العميل في الفاتورة.
    """
    name = str(name or "").strip()
    if not entity_id and not name:
        return []
    try:
        rows = conn.execute(
            "SELECT o.id, o.order_no, o.order_date, o.due_date,"
            " (SELECT COUNT(*) FROM model_order_lines l"
            "  WHERE l.order_id=o.id) n_models,"
            " (SELECT COALESCE(SUM(qty),0) FROM model_order_lines l"
            "  WHERE l.order_id=o.id) n_pieces"
            " FROM model_orders o WHERE o.is_deleted=0 AND o.status='open'"
            " AND (o.entity_id=? OR (? <> '' AND TRIM(o.customer_name)=?))"
            " ORDER BY o.order_date, o.id",
            (entity_id or -1, name, name)).fetchall()
        if not rows:
            return []
        left, models = {}, {}
        for p in progress(conn, {r["id"] for r in rows}).values():
            if p["left"]:
                left[p["order_id"]] = left.get(p["order_id"], 0) + p["left"]
                models[p["order_id"]] = models.get(p["order_id"], 0) + 1
    except Exception:                 # قاعدةٌ لم تُرحَّل بعد
        return []
    # الباقي وحده: ما أخذه العميل خرج من التنبيه
    return [dict(r, n_models=models[r["id"]], n_pieces=left[r["id"]])
            for r in rows if left.get(r["id"])]


def carry_open(conn):
    """عند بدء سنةٍ جديدة: ما لم يُسلَّم من الطلبات المفتوحة —
    ليبقى في السنة الجديدة برقمه وبالباقي منه وحده."""
    ensure_schema(conn)
    live = {i: p for i, p in progress(conn).items()
            if p["status"] == "open" and p["left"]}
    return ({i: p["left"] for i, p in live.items()},
            {p["order_id"] for p in live.values()})


def keep_only(conn, lines, orders):
    """يُبقي في قاعدة السنة الجديدة ما أعاده `carry_open` ويمسح ما سواه."""
    for r in conn.execute("SELECT id FROM model_order_lines").fetchall():
        if r[0] in lines:
            conn.execute("UPDATE model_order_lines SET qty=?, base_item=0"
                         " WHERE id=?", (lines[r[0]], r[0]))
        else:
            conn.execute("DELETE FROM model_order_lines WHERE id=?", (r[0],))
    for r in conn.execute("SELECT id FROM model_orders").fetchall():
        if r[0] not in orders:
            conn.execute("DELETE FROM model_orders WHERE id=?", (r[0],))


def share_text(order):
    """الطلب نصّاً يُلصق في واتساب كما هو."""
    lines = [f"طلب {order['order_no']} — {order['customer_name']}",
             f"التاريخ: {order['order_date']}"
             + (f" · التسليم: {order['due_date']}"
                if order.get("due_date") else "")]
    for i, ln in enumerate(order["lines"], 1):
        lines.append(f"{i}. الموديل {ln['model']} × {ln['qty']}"
                     + (f" — {ln['note']}" if ln.get("note") else ""))
    lines.append(f"المجموع: {order['models']} موديل · "
                 f"{order['pieces']} قطعة")
    if order.get("notes"):
        lines.append(f"ملاحظات: {order['notes']}")
    return "\n".join(lines)
