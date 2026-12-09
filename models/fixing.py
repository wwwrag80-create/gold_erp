# -*- coding: utf-8 -*-
"""التسكير: تسوية رصيد أي جهة تعامل (عميل/مورد/شريك/عامل/داخلي) عبر حساب
وسيط (6100)، بأحد قسمين — كلٌّ منهما يمسّ **ميزاناً واحداً** (5.12.38):

* **تسكير ذهب** (`kind="gold"`): ينقص رصيد الذهب للجهة بالوزن المكافئ،
  والرصيد النقدي لا يتغيّر. سعر الذهب اختياري — يُحفظ ويُطبع للعلم فقط.

* **تسكير نقداً** (`kind="cash"`): يُخصم من الرصيد النقدي/الأجور للجهة
  مبلغ (الوزن المكافئ × سعر الجرام)، ورصيد الذهب لا يتغيّر. مثال: عامل
  له 1000 ريال أجور ويقول «4 جرام صافي، سكّر لي بها أجوري» بسعر 250 ←
  تصير أجوره صفراً، وذهبه كما هو.

* `kind="both"` (العمليات القديمة قبل 5.12.38 — «تسكير بسعر»): الذهب
  والنقد معاً. يبقى لتعديل العمليات القديمة كما رُحِّلت، ولا يُعرض قسماً.

الوزن يُدخل بعياره (`orig_weight` + `karat`) ويُقيَّد بمكافئ عيار 18
(`weight`) كسائر النظام. والسعر لجرام عيار 18 مخزَّناً (`price`)، فالمبلغ
(الوزن × السعر) لا يتغيّر بعيار العرض.

**التعديل** يعكس القيد القديم ويرحّل الجديد **برقم العملية نفسه**.
"""
from models import numbering as _numbering
from models.accounts import acc_id
from models.entities import get_entity
from services.accounting_engine import post_entry
from services.audit import log_action
from services import numfmt as _nf

KINDS = ("gold", "cash", "both")
LABELS = {"gold": "تسكير ذهب", "cash": "تسكير نقداً", "both": "تسكير بسعر"}
KARATS = (18, 21, 22, 24)


def ensure_columns(conn):
    """أعمدة 5.12.38 (النوع والعيار والوزن الأصلي) — تُضاف مرةً لكل قاعدة."""
    cols = {r["name"] for r in conn.execute("PRAGMA table_info(fixing_ops)")}
    for name, ddl in (("kind", "TEXT"), ("karat", "INTEGER"),
                      ("orig_weight", "REAL"), ("notes", "TEXT")):
        if name not in cols:
            conn.execute(f"ALTER TABLE fixing_ops ADD COLUMN {name} {ddl}")


def kind_of(row):
    """نوع العملية — والقديمة بلا نوع: «both» إن كان لها مبلغ، وإلا «gold»."""
    try:
        k = row["kind"]
    except (KeyError, IndexError):
        k = None
    if k in KINDS:
        return k
    return "both" if float(row["amount"] or 0) > 0 else "gold"


def create_fixing(conn, entity_id, weight, price, op_date, username,
                  notes="", *, kind=None, karat=None, orig_weight=None,
                  _number=None):
    """ينشئ عملية تسكير.

    `weight` بمكافئ عيار 18، و`price` لجرام عيار 18. `kind`:
    gold | cash | both — وبلا نوع (المستدعون القدامى): بسعرٍ = both،
    وبلا سعر = gold. `karat`/`orig_weight` الوزن كما أُدخل بعياره.
    """
    ensure_columns(conn)
    ent = get_entity(conn, entity_id)
    if not ent:
        raise ValueError("اختر الجهة")
    weight = round(float(weight or 0), 3)
    price = float(price or 0)
    if weight <= 0:
        raise ValueError("أدخل وزن التسكير")
    if price < 0:
        raise ValueError("سعر الجرام لا يقبل السالب")
    if kind is None:
        kind = "both" if price > 0 else "gold"
    if kind not in KINDS:
        raise ValueError(f"نوع تسكير غير معروف: {kind}")
    k0 = int(karat or 18)
    # المبلغ من الوزن كما أُدخل بعياره (لا من المكافئ المقرَّب لثلاث منازل):
    # 7 جم عيار 21 بسعر 300 لجرامه = 2100.00 بالضبط لا 2100.09
    exact = (float(orig_weight) * k0 / 18.0 if orig_weight is not None
             else weight)
    amount = round(exact * price, 2)
    if kind in ("cash", "both") and amount <= 0:
        raise ValueError("أدخل سعر الجرام — التسكير النقدي يحتاج سعراً")
    k = int(karat or 18)
    if k not in KARATS:
        raise ValueError(f"عيار غير مدعوم: {karat}")
    ow = round(float(orig_weight if orig_weight is not None else weight), 3)

    bridge = acc_id(conn, "6100")
    wtxt = (f"{_nf.f2(ow, sep=False)} جم عيار {k}"
            + (f" (مكافئ {_nf.f2(weight, sep=False)} جم عيار 18)"
               if k != 18 else ""))
    lines = []
    if kind in ("gold", "both"):
        lines += [
            {"account_id": bridge, "gold_debit": weight,
             "line_desc": f"تسكير ذهب: {wtxt}"},
            {"account_id": ent["account_id"], "gold_credit": weight,
             "line_desc": f"تسكير ذهب: تخفيض رصيد الذهب {wtxt}"},
        ]
    if kind in ("cash", "both"):
        lines += [
            {"account_id": ent["account_id"], "cash_debit": amount,
             "line_desc": f"تسكير نقداً: {wtxt} × "
                          f"{_nf.f2(price, sep=False)} ريال/جم 18"},
            {"account_id": bridge, "cash_credit": amount,
             "line_desc": "تسكير نقداً"},
        ]
    cur = conn.execute(
        "INSERT INTO fixing_ops(op_date,customer_id,weight,price,amount,"
        "created_by,kind,karat,orig_weight,notes)"
        " VALUES(?,?,?,?,?,?,?,?,?,?)",
        (op_date, entity_id, weight, price, amount, username, kind, k, ow,
         notes or ""))
    op_id = cur.lastrowid
    op_no = _number or _numbering.next_no(conn, "F")
    entry_id = post_entry(conn, op_date,
                          f"{LABELS[kind]} {op_no} — {ent['name']}", lines,
                          source_table="fixing_ops", source_id=op_id,
                          username=username, note=notes, doc_no=op_no)
    conn.execute("UPDATE fixing_ops SET op_no=?, entry_id=? WHERE id=?",
                 (op_no, entry_id, op_id))
    log_action(conn, username, "create", "fixing_ops", op_id, op_no)
    return {"id": op_id, "op_no": op_no, "amount": amount,
            "weight": weight, "kind": kind, "karat": k, "orig_weight": ow,
            "gold_only": kind == "gold", "cash_only": kind == "cash",
            "entry_id": entry_id}


def edit_fixing(conn, op_id, username, entity_id, weight, price, op_date,
                notes="", *, kind=None, karat=None, orig_weight=None):
    """تعديل عملية تسكير **برقمها نفسه**: يُعكس القيد القديم ويُلغى، ويأخذ
    القديم اسماً «محذوفاً» فيتحرّر رقمه للعملية المعدَّلة — داخل معاملة واحدة."""
    from models import editing
    ensure_columns(conn)
    old = conn.execute("SELECT * FROM fixing_ops WHERE id=?",
                       (int(op_id),)).fetchone()
    if not old or old["is_deleted"]:
        raise ValueError("عملية التسكير غير موجودة أو محذوفة")
    eid = editing.entry_of(conn, "fixing_ops", old["id"])
    if not eid:
        raise ValueError("قيد عملية التسكير غير موجود")
    no = old["op_no"] or ""
    keep = no if no and _numbering.RETIRED not in no else None

    def _create(conn):
        if keep:
            conn.execute("UPDATE fixing_ops SET op_no=? WHERE id=?",
                         (_numbering.retire_name(keep, old["id"]), old["id"]))
            conn.execute("UPDATE journal_entries SET doc_no=? WHERE id=?",
                         (_numbering.retire_name(keep, eid), eid))
        return create_fixing(conn, entity_id, weight, price, op_date,
                             username, notes, kind=kind, karat=karat,
                             orig_weight=orig_weight, _number=keep)

    return editing.repost(conn, eid, username, _create)


def recent_fixing(conn, limit=20):
    return conn.execute(
        "SELECT f.*, e.name customer_name FROM fixing_ops f"
        " JOIN entities e ON e.id=f.customer_id"
        " WHERE f.is_deleted=0 ORDER BY f.id DESC LIMIT ?", (limit,)).fetchall()


def search_fixing(conn, q="", date_from=None, date_to=None, limit=200):
    sql = ("SELECT f.*, e.name customer_name FROM fixing_ops f"
          " JOIN entities e ON e.id=f.customer_id WHERE f.is_deleted=0")
    params = []
    if q:
        sql += " AND (f.op_no LIKE ? OR e.name LIKE ?)"
        params += [f"%{q}%", f"%{q}%"]
    if date_from:
        sql += " AND f.op_date>=?"; params.append(date_from)
    if date_to:
        sql += " AND f.op_date<=?"; params.append(date_to)
    sql += " ORDER BY f.id DESC LIMIT ?"; params.append(limit)
    return conn.execute(sql, params).fetchall()
