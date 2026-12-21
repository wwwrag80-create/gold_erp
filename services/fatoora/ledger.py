# -*- coding: utf-8 -*-
"""سجل الفواتير الإلكترونية — العدّاد والسلسلة والإصدار والإرسال.

**ما تشترطه الهيئة وكيف يُحقَّق هنا**:
  · **عدّاد فواتير لا يُعاد ضبطه (ICV)**: رقمٌ يزيد بواحدٍ مع كل مستند،
    فريدٌ في الجدول، ولا يُحذف صفٌّ أبداً — فلا فجوة ولا تكرار.
  · **سلسلة بصمات (PIH)**: كل مستندٍ يحمل بصمة الذي قبله؛ تعديل أي
    مستندٍ سابق يكسر السلسلة من بعده ويُكشف في فحص الجاهزية.
  · **عدم القابلية للتعديل**: مُشغِّلات في قاعدة البيانات تمنع حذف أي
    مستند أو تعديل نصّه وبصمته وأرقامه — حتى من خارج البرنامج.
  · **لا تعديل ولا حذف لفاتورةٍ صدر مستندها**: التصحيح بإشعارٍ دائن
    (مرتجع) يشير إليها — كما يشترط نظام الفوترة.
  · **الإصدار داخل معاملة الفاتورة نفسها**: الفاتورة وقيدها ومستندها
    الإلكتروني يُحفظون معاً أو لا يُحفظ شيء — فلا فاتورة بلا مستند،
    ولا رقمٌ في السلسلة لفاتورةٍ أُلغي حفظها.
  · **الإرسال خارج المعاملة وفي الخلفية**: الشبكة لا تحبس قفل القاعدة
    ولا تُجمّد الواجهة، والمبسطة تُبلَّغ خلال 24 ساعة كما يُشترط.
"""
import json
import os
import threading
from datetime import datetime

from services.fatoora import api, ec, rules, ubl
from services.fatoora import profile as pf

STATUS_LABELS = {
    "pending": "بانتظار الإرسال", "reported": "أُبلغت ✔",
    "cleared": "اعتُمدت ✔", "warning": "قُبلت بتنبيهات",
    "rejected": "مرفوضة ✘", "error": "تعذّر الإرسال — سيُعاد",
}
ACCEPTED = ("reported", "cleared", "warning")
QR_TABLES = ("invoices", "tax_sales")      # جداولٌ تُطبع برمز QR المستند
KIND_LABELS = {"invoice": "فاتورة", "credit": "إشعار دائن",
               "debit": "إشعار مدين"}
SUB_LABELS = {"standard": "ضريبية (B2B)", "simplified": "مبسطة (B2C)"}


# ══════════════════════════ الجداول والحماية ══════════════════════════
DDL = (
    "CREATE TABLE IF NOT EXISTS fatoora_documents("
    " id INTEGER PRIMARY KEY AUTOINCREMENT,"
    " source_table TEXT NOT NULL, source_id INTEGER NOT NULL,"
    " doc_no TEXT NOT NULL, kind TEXT NOT NULL, subtype TEXT NOT NULL,"
    " uuid TEXT NOT NULL UNIQUE, icv INTEGER NOT NULL UNIQUE,"
    " pih TEXT NOT NULL, invoice_hash TEXT NOT NULL,"
    " qr TEXT NOT NULL, xml TEXT NOT NULL,"
    " issue_date TEXT, issue_time TEXT,"
    " net REAL, vat REAL, gross REAL, env TEXT,"
    " status TEXT NOT NULL DEFAULT 'pending',"
    " attempts INTEGER NOT NULL DEFAULT 0, last_error TEXT DEFAULT '',"
    " response TEXT DEFAULT '', cleared_xml TEXT DEFAULT '',"
    " cleared_qr TEXT DEFAULT '', submitted_at TEXT,"
    " archived INTEGER NOT NULL DEFAULT 0,"
    " created_by TEXT,"
    " created_at TEXT DEFAULT (datetime('now','localtime')))",
    "CREATE INDEX IF NOT EXISTS idx_fatoora_src"
    " ON fatoora_documents(source_table, source_id, archived)",
    "CREATE INDEX IF NOT EXISTS idx_fatoora_status"
    " ON fatoora_documents(status)",
    "CREATE TRIGGER IF NOT EXISTS fatoora_no_delete"
    " BEFORE DELETE ON fatoora_documents BEGIN"
    " SELECT RAISE(ABORT, 'مستندات الفوترة الإلكترونية لا تُحذف'); END",
    "CREATE TRIGGER IF NOT EXISTS fatoora_no_edit"
    " BEFORE UPDATE OF source_table, source_id, doc_no, kind, subtype,"
    " uuid, icv, pih, invoice_hash, qr, xml, issue_date, issue_time,"
    " net, vat, gross, env ON fatoora_documents BEGIN"
    " SELECT RAISE(ABORT, 'مستند الفوترة الإلكترونية لا يُعدَّل بعد إصداره');"
    " END",
)


def ensure_tables(conn):
    for ddl in DDL:
        conn.execute(ddl)
    pf.ensure_tables(conn)
    # 5.12.84: مستنداتٌ استنفدت محاولاتها لأن جدار حماية البوابة
    # (Cloudflare 1010) حجب توقيع العميل القديم — لم تقرأها الهيئة أصلاً.
    # بعد إصلاح التوقيع تُعاد إلى الطابور مرةً واحدة فتُرسل تلقائياً
    # (العدّاد وحده يتغيّر — محتوى المستند محميٌّ من التعديل)
    conn.execute(
        "UPDATE fatoora_documents SET attempts=0 WHERE status='error'"
        " AND attempts>=50 AND " + _CF_BLOCK_SQL)


# ردّ جدار الحماية لا ردّ الهيئة: «Error 1010: Access denied» من Cloudflare
_CF_BLOCK_SQL = ("(response LIKE '%1010%' AND"
                 " lower(response) LIKE '%cloudflare%')")


DATE_MSG = ("تاريخ الفاتورة الضريبية والإشعار هو تاريخ اليوم ({today}) — "
            "لا يُصدر مستندٌ إلكتروني بتاريخ {date}: الهيئة تمنع تغيير "
            "تاريخ الفاتورة في نظام الفوترة")


def today():
    """تاريخ اليوم للمستند الضريبي (YYYY-MM-DD) — مصدرٌ واحد تقرؤه خانة
    التاريخ المقفلة في الشاشات وفحص الإصدار معاً."""
    return datetime.now().strftime("%Y-%m-%d")


def _cf_blocked(payload):
    s = json.dumps(payload or {}, ensure_ascii=False).lower()
    return "1010" in s and "cloudflare" in s


def _has_table(conn):
    return bool(conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table'"
        " AND name='fatoora_documents'").fetchone())


# ══ مصنعٌ مربوط وجهازٌ بلا شهادته (5.0.7) ══
# شهادة الربط ومفتاحها ملفٌّ على جهاز المصنع (لا في قاعدته: القاعدة تُنسخ
# احتياطياً والمفتاح سرٌّ). فإن انتقل المصنع إلى جهازٍ جديد أو أُعيد تثبيت
# البرنامج أو استُرجعت نسخة، بقي «الربط مفعّل» في القاعدة والجهازُ بلا
# شهادة — وكانت الفاتورة الضريبية تُحفظ حينها **بلا مستندٍ إلكتروني** دون
# أن يدري أحد. الآن تتوقف بهذه الرسالة حتى يُسجَّل الجهاز.
DEVICE_MSG = ("الفوترة الإلكترونية مفعّلة لهذا المصنع، لكن هذا الجهاز لا يحمل "
              "شهادة الربط مع الهيئة (جهازٌ جديد، أو أُعيد تثبيت البرنامج، أو "
              "استُرجعت نسخة احتياطية).\n\nلم تُحفظ الفاتورة الضريبية حتى لا "
              "تصدر بلا مستندٍ إلكتروني.\n\nالحل: «الربط مع الهيئة» ← "
              "«التسجيل والربط»: سجّل هذا الجهاز برمز OTP جديد (الخطوات "
              "①–④)، فيعود الإصدار والإرسال تلقائياً.")
VAT_MSG = ("شهادة الربط على هذا الجهاز صدرت لرقمٍ ضريبي غير رقم هذا المصنع "
           "({cert} ≠ {vat}).\nلا تُختم فاتورة مصنعٍ بشهادة غيره — أعد تسجيل "
           "الجهاز لهذا المصنع من «الربط مع الهيئة» (الخطوة ① برمز OTP جديد).")


def factory_on(conn):
    """الربط مفعّلٌ لهذا المصنع في قاعدته (أيّاً كان الجهاز)."""
    try:
        return bool(pf.load(conn).get("enabled"))
    except Exception:
        return False


def enabled(conn):
    """الربط مفعّل = شهادةٌ إنتاجية + تفعيلٌ صريح من المستخدم."""
    try:
        p = pf.load(conn)
        if not p.get("enabled"):
            return False
        tok, _s, src = pf.active_credentials(p.get("env") or "simulation")
        return bool(tok) and src == "production"
    except Exception:
        return False


def doc_for(conn, source_table, source_id):
    if not _has_table(conn):
        return None
    return conn.execute(
        "SELECT * FROM fatoora_documents WHERE source_table=? AND"
        " source_id=? AND archived=0 ORDER BY icv DESC LIMIT 1",
        (source_table, source_id)).fetchone()


def guard_change(conn, source_table, source_id, action="تعديل"):
    """يمنع تعديل/حذف مستندٍ صدرت له فاتورة إلكترونية.

    الهيئة لا تقبل تغيير فاتورةٍ بعد إصدارها — والمخرج النظامي
    إشعارٌ دائن (مرتجع) يشير إليها، أو إشعارٌ مدين للزيادة.
    """
    d = doc_for(conn, source_table, source_id)
    if d is None:
        return
    raise ValueError(
        f"لا يمكن {action} {d['doc_no']}: صدرت له فاتورة إلكترونية "
        f"(ICV {d['icv']} — {STATUS_LABELS.get(d['status'], d['status'])}).\n"
        "نظام الفوترة الإلكترونية لا يسمح بتعديل الفاتورة أو حذفها بعد "
        "إصدارها؛ صحّحها بمرتجع (إشعار دائن) يشير إليها ثم أصدر فاتورةً "
        "صحيحة.")


# ══ 5.12.71: العدّاد والسلسلة للمصنع كله لا لسنةٍ واحدة ══
# لكل سنةٍ مستقلة قاعدتها، لكن جهاز الفوترة (EGS) واحدٌ للمصنع: عدّاده لا
# يُعاد ضبطه وسلسلته لا تنقطع عند بدء سنةٍ جديدة. فرأس السلسلة أعلى عدّادٍ
# في قواعد سنوات **هذا المصنع** كلها — ولو أُصدرت فاتورةٌ في السنة السابقة
# بعد بدء الجديدة. ولا تُقرأ إلا قواعد المصنع نفسه (مجلّده).
def _db_file(conn):
    try:
        f = conn.execute("PRAGMA database_list").fetchone()[2]
        return os.path.realpath(f) if f else ""
    except Exception:
        return ""


def _other_year_dbs(conn):
    """قواعد سنوات المصنع الأخرى — [] إن لم تكن القاعدة إحدى قواعده."""
    try:
        from services import year_db
        return year_db.other_year_dbs(conn)
    except Exception:
        return []


def _read_other(path, sql, args=()):
    from services import year_db
    return year_db.read_other(path, sql, args, table="fatoora_documents")


def _chain_head(conn):
    r = conn.execute("SELECT icv, invoice_hash FROM fatoora_documents"
                     " ORDER BY icv DESC LIMIT 1").fetchone()
    best = (int(r["icv"]), r["invoice_hash"]) if r else (0, ubl.FIRST_PIH)
    for p in _other_year_dbs(conn):
        for o in _read_other(p, "SELECT icv, invoice_hash FROM"
                             " fatoora_documents ORDER BY icv DESC LIMIT 1"):
            if int(o["icv"]) > best[0]:
                best = (int(o["icv"]), o["invoice_hash"])
    return best


def chain_docs(conn):
    """مستندات السلسلة كاملةً بترتيب العدّاد — من قواعد سنوات المصنع كلها
    (ما في هذه القاعدة أولى، وما انتقل منها إلى سنةٍ جديدة لا يُكرَّر).
    لكل صفٍّ `key` فريدٌ بين القواعد."""
    cols = "id, icv, pih, invoice_hash, xml, doc_no"
    out = {}
    for r in conn.execute(f"SELECT {cols} FROM fatoora_documents"):
        d = dict(r)
        d["key"] = f"0:{d['id']}"
        out[int(d["icv"])] = d
    for i, p in enumerate(_other_year_dbs(conn), 1):
        for d in _read_other(p, f"SELECT {cols} FROM fatoora_documents"):
            if int(d["icv"]) not in out:
                d["key"] = f"{i}:{d['id']}"
                out[int(d["icv"])] = d
    return [out[k] for k in sorted(out)]


# ══════════════════════════ من الفاتورة إلى المستند ══════════════════════════
def _seller(p):
    return {k: str(p.get(k, "") or "").strip() for k in
            ("name", "vat", "crn", "crn_scheme", "street", "building", "plot",
             "district", "city", "postal")}


def _lines(conn, invoice_id):
    """أسطر المستند الإلكتروني — وبعد الخصم النقدي (5.8.0) كل سطرٍ بصافيه
    بنسبته، فمجموعها = (الصافي − الخصم) = وعاء الضريبة بالهللة."""
    from models import tax_free as _tf
    out = (_free_lines(conn, invoice_id) if _tf.is_free(conn, invoice_id)
           else _set_lines(conn, invoice_id))
    r = conn.execute("SELECT * FROM invoices WHERE id=?",
                     (invoice_id,)).fetchone()
    disc = float(r["discount"] or 0) if r is not None and \
        "discount" in r.keys() else 0.0
    if disc > 0 and out:
        amts = _tf.spread([li["amount"] for li in out], disc)
        out = [dict(li, amount=a) for li, a in zip(out, amts)]
    return out


def _free_lines(conn, invoice_id):
    """أسطر فاتورة الإدخال اليدوي: رقم التشغيل كما كُتب ووزنه وعياره."""
    from models import tax_free as _tf
    out = []
    for ln in _tf.lines_of(conn, invoice_id):
        k = int(ln["karat"] or 18)
        w = float(ln["weight"] or 0) * 18.0 / k       # الوزن بعيار السطر
        model = f" · موديل {ln['model_no']}" if ln["model_no"] else ""
        gv = float(ln["gold_value"] or 0)
        what = "طقم ذهب (ذهب + مصنعية)" if gv else "مصنعية طقم ذهب"
        out.append({
            "name": (f"{what} {ln['wo_no']}{model} — عيار {k}: {w:,.3f} جم"
                     + (f" · {ln['pieces']} قطعة"
                        if int(ln["pieces"] or 1) > 1 else "")),
            "amount": round(float(ln["wages"] or 0) + gv, 2)})
    return out


def _set_lines(conn, invoice_id):
    from services import karat_view as kv
    out = []
    for it in conn.execute(
            "SELECT it.*, w.work_order_no, w.model_no FROM invoice_items it"
            " JOIN work_orders w ON w.id=it.work_order_id"
            " WHERE it.invoice_id=? ORDER BY it.id", (invoice_id,)):
        k = int(it["karat"] or 0) or 18
        try:
            w = kv.g(it["registered_weight"], k)      # الوزن بعيار السطر
        except Exception:
            w = it["registered_weight"]
        model = f" · موديل {it['model_no']}" if it["model_no"] else ""
        # 5.5: الفاتورة الضريبية بالريال كاملاً — السطر ذهبٌ ومصنعية معاً
        gv = float(it["gold_value"] or 0) if "gold_value" in it.keys() \
            else 0.0
        what = "طقم ذهب (ذهب + مصنعية)" if gv else "مصنعية طقم ذهب"
        out.append({
            "name": (f"{what} {it['work_order_no']}{model} — "
                     f"عيار {k}: {w:,.3f} جم"),
            "amount": round(float(it["wages"] or 0) + gv, 2)})
    return out


def _original_refs(conn, invoice_id):
    """فواتير البيع الأصلية لأطقم المرتجع — مرجع الإشعار الدائن."""
    # 5.5: الإشعار الدائن من شاشة المبيعات الضريبية يحمل فاتورته صراحةً
    try:
        r = conn.execute(
            "SELECT o.invoice_no FROM invoices i JOIN invoices o"
            " ON o.id=i.ref_invoice_id WHERE i.id=?", (invoice_id,)).fetchone()
        if r and r["invoice_no"]:
            return [r["invoice_no"]]
    except Exception:
        pass
    rows = conn.execute(
        "SELECT DISTINCT i2.invoice_no FROM invoice_items it"
        " JOIN invoice_items it2 ON it2.work_order_id=it.work_order_id"
        " JOIN invoices i2 ON i2.id=it2.invoice_id"
        " WHERE it.invoice_id=? AND i2.kind='sale' AND i2.is_deleted=0"
        "   AND i2.id < ? ORDER BY i2.id DESC",
        (invoice_id, invoice_id)).fetchall()
    return [r["invoice_no"] for r in rows][:5]


def build_doc(conn, invoice_id, prof=None):
    """مستند الفاتورة (قبل العدّاد والبصمة) — للإصدار وللمعاينة."""
    p = prof or pf.load(conn)
    inv = conn.execute("SELECT * FROM invoices WHERE id=?",
                       (invoice_id,)).fetchone()
    if not inv:
        raise ValueError("الفاتورة غير موجودة")
    b = pf.buyer(conn, inv["customer_id"]) or {}
    std = pf.buyer_is_b2b(b)
    # 5.5.1: الفاتورة الضريبية بالأطقم تحمل نوعها صراحةً — المبسطة تبقى
    # مبسطةً ولو كان للمشتري رقمٌ ضريبي، والمشتري الفرد باسمه المكتوب
    _keys = inv.keys()
    _st = (inv["tax_subtype"] if "tax_subtype" in _keys else "") or ""
    if _st in ("standard", "simplified"):
        std = _st == "standard" and std
    _bn = (inv["buyer_name"] if "buyer_name" in _keys else "") or ""
    if _bn and not std:
        b = dict(b, name=_bn)
    kind = "invoice" if inv["kind"] == "sale" else "credit"
    created = str(inv["created_at"] or "")
    doc = {
        "kind": kind, "subtype": "standard" if std else "simplified",
        "number": inv["invoice_no"], "issue_date": inv["invoice_date"],
        "issue_time": created[11:19] if len(created) >= 19
        else datetime.now().strftime("%H:%M:%S"),
        "supply_date": inv["invoice_date"],
        "seller": _seller(p),
        "buyer": {"name": b.get("name", ""), "vat": b.get("vat", "")
                  if std else "", **({k: b.get(k, "") for k in
                                      pf.BUYER_FIELDS} if std else {})},
        "lines": _lines(conn, invoice_id),
        "payment_means": p.get("payment_means") or "30",
        "expect_gross": inv["grand_total"],
    }
    if kind == "credit":
        doc["billing_refs"] = _original_refs(conn, invoice_id) or \
            [f"مرتجع {inv['invoice_no']}"]
        doc["reason"] = (inv["description"] or "").strip() or \
            "إرجاع أطقم مباعة"
    return doc


def on_invoice_saved(conn, invoice_id, username=None):
    """يُنادى من حفظ الفاتورة داخل معاملتها — لا يفعل شيئاً ما لم يُفعَّل
    الربط. فاتورة بلا ضريبة أو تحويلٌ داخلي لا يُصدر لهما مستند."""
    on = enabled(conn)
    if not on and not factory_on(conn):
        return None
    inv = conn.execute("SELECT i.*, e.entity_type FROM invoices i"
                       " JOIN entities e ON e.id=i.customer_id"
                       " WHERE i.id=?", (invoice_id,)).fetchone()
    if not inv or inv["entity_type"] == "internal" or not inv["vat_applied"]:
        return None
    # 5.12.74: فاتورة المشتريات ومرتجعها مستندُ المورد لا مستندنا — يصدرها
    # البائع لهيئة الزكاة، ونحن نحفظ ضريبتها مدخلاتٍ فقط
    if "trade" in inv.keys() and (inv["trade"] or "") == "purchase":
        return None
    if not on:
        raise ValueError(DEVICE_MSG)
    ensure_tables(conn)
    return issue(conn, "invoices", invoice_id, build_doc(conn, invoice_id),
                 username)


def issue(conn, source_table, source_id, doc, username=None):
    """يُصدر المستند: عدّادٌ تالٍ · بصمة السابق · ختمٌ · حفظٌ نهائي."""
    # 5.12.85: المستند الإلكتروني يُصدر بتاريخ يومه وحده — قواعد المرحلة
    # الثانية تمنع «تغيير الوقت» في نظام الفوترة، والمبسطة تُبلَّغ خلال 24
    # ساعة من إصدارها. يسري على كل طريق (الشاشة · الرابط · المناديب · الإشعارات)
    _today = today()
    if str(doc.get("issue_date") or "") != _today:
        raise ValueError(DATE_MSG.format(date=doc.get("issue_date") or "—",
                                         today=_today))
    p = pf.load(conn)
    env = p.get("env") or "simulation"
    keys = pf.load_keys(env)
    token, _secret, src = pf.active_credentials(env)
    if not (keys.get("private_key") and token):
        raise ValueError("لا توجد شهادة ربط لهذا الجهاز — افتح «الربط مع "
                         "الهيئة» وأكمل التسجيل")
    if keys.get("vat") and str(keys["vat"]) != str(p.get("vat") or ""):
        raise ValueError(VAT_MSG.format(cert=keys["vat"],
                                        vat=p.get("vat") or "—"))
    icv, pih = _chain_head(conn)
    doc = dict(doc, icv=icv + 1, pih=pih)
    errs, _w = rules.check_document(doc)
    if errs:
        raise ValueError("لا يمكن إصدار الفاتورة الإلكترونية — بيانات "
                         "ناقصة:\n• " + "\n• ".join(errs[:8]))
    key = ec.PrivateKey.from_pem(keys["private_key"])
    signed = ubl.sign_document(doc, key, api.token_certificate(token))
    t = signed["totals"]
    conn.execute(
        "INSERT INTO fatoora_documents(source_table,source_id,doc_no,kind,"
        "subtype,uuid,icv,pih,invoice_hash,qr,xml,issue_date,issue_time,"
        "net,vat,gross,env,created_by) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,"
        "?,?,?)",
        (source_table, source_id, doc["number"], doc["kind"], doc["subtype"],
         signed["uuid"], doc["icv"], pih, signed["hash"], signed["qr"],
         signed["xml"], doc["issue_date"], doc["issue_time"],
         float(t["net"]), float(t["vat"]), float(t["gross"]), env, username))
    if source_table in QR_TABLES:
        # الرمز المطبوع على الفاتورة يصير رمز المرحلة الثانية
        conn.execute(f"UPDATE {source_table} SET qr_base64=? WHERE id=?",
                     (signed["qr"], source_id))
    kick()
    return {"icv": doc["icv"], "uuid": signed["uuid"],
            "hash": signed["hash"], "qr": signed["qr"],
            "subtype": doc["subtype"]}


def archive_all(conn):
    """عند مسح بيانات النظام: المستندات تبقى (لا تُحذف نظاماً) وتُعلَّم
    مؤرشفة فلا تُنسب لفواتير جديدة تحمل الأرقام نفسها."""
    if _has_table(conn):
        conn.execute("UPDATE fatoora_documents SET archived=1")


# ══════════════════════════ الإرسال ══════════════════════════
def _apply_result(conn, doc_id, status, payload, error=""):
    # 5.12.85: الفاتورة المختومة تُحفظ كاملةً في cleared_xml — نُسقطها من
    # نسخة الرد حتى لا يُقصّ الرد عند 20000 حرف فيفسد (فاتورةٌ طويلة البنود
    # كان ردّها يُقطع وسط النص فتتعذّر قراءة التنبيهات منه).
    _resp = dict(payload or {})
    if _resp.get("clearedInvoice"):
        _resp["clearedInvoice"] = "(محفوظة في cleared_xml)"
    fields = {"status": status, "response": json.dumps(_resp,
                                                        ensure_ascii=False)[:20000],
              "last_error": error[:2000],
              "submitted_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S")}
    cleared = (payload or {}).get("clearedInvoice")
    if cleared:
        import base64
        try:
            cx = base64.b64decode(cleared).decode("utf-8")
            fields["cleared_xml"] = cx
            import re
            m = re.search(r"<cbc:ID>QR</cbc:ID>\s*<cac:Attachment>\s*"
                          r"<cbc:EmbeddedDocumentBinaryObject[^>]*>([^<]+)<",
                          cx)
            if m:
                fields["cleared_qr"] = m.group(1)
        except Exception:
            pass
    sets = ", ".join(f"{k}=?" for k in fields)
    conn.execute(f"UPDATE fatoora_documents SET {sets},"
                 " attempts=attempts+1 WHERE id=?",
                 list(fields.values()) + [doc_id])
    if fields.get("cleared_qr"):
        d = conn.execute("SELECT source_table, source_id FROM"
                         " fatoora_documents WHERE id=?", (doc_id,)).fetchone()
        if d and d["source_table"] in QR_TABLES:
            conn.execute(f"UPDATE {d['source_table']} SET qr_base64=?"
                         " WHERE id=?", (fields["cleared_qr"], d["source_id"]))


def submit_one(doc_row, env):
    """يرسل مستنداً واحداً — يعيد (الحالة, الرد, الخطأ). بلا قاعدة بيانات."""
    token, secret, src = pf.active_credentials(env)
    if src != "production":
        return "error", {}, "لا توجد شهادة إنتاجية"
    try:
        st, payload = api.submit(env, token, secret, doc_row["invoice_hash"],
                                 doc_row["uuid"], doc_row["xml"],
                                 doc_row["subtype"] == "standard")
        if st == 303 and doc_row["subtype"] == "standard":
            # 5.12.24: الهيئة أوقفت الاعتماد مؤقتاً (303 See Other) — دليل
            # الربط: تُبلَّغ الفاتورة الضريبية حينها بواجهة الإبلاغ نفسها
            st, payload = api.submit(env, token, secret,
                                     doc_row["invoice_hash"],
                                     doc_row["uuid"], doc_row["xml"], False)
    except api.ApiError as e:
        return "error", {}, str(e)
    status, error = interpret(st, payload)
    return status, payload, error


def interpret(st, payload):
    """ردّ البوابة ← (الحالة، نص الخطأ) — للإرسال الحقيقي والتجارب معاً."""
    errs, warns = api.messages(payload)
    if st in (200, 202):
        rs = str(payload.get("clearanceStatus") or payload.get(
            "reportingStatus") or "").upper()
        if rs in ("CLEARED", "REPORTED") or st == 202:
            if warns or st == 202:
                return "warning", "؛ ".join(warns)
            return ("cleared" if rs == "CLEARED" else "reported"), ""
        return "rejected", "؛ ".join(errs) or rs
    if st == 400:
        return "rejected", "؛ ".join(errs) or "رفضت الهيئة المستند"
    if st == 409:                       # أُرسل من قبل — مقبولٌ لديها
        return "reported", "مُرسلٌ سابقاً"
    if st == 403 and _cf_blocked(payload):
        return "error", ("حجب جدار الحماية لدى بوابة الهيئة الاتصال قبل "
                         "قراءة المستند (Cloudflare 1010) — يُعاد الإرسال "
                         "تلقائياً؛ وإن تكرّر فحدّث البرنامج")
    if st in (401, 403):
        return "error", ("رفضت الهيئة بيانات الاعتماد — جدّد الشهادة من "
                         "«الربط مع الهيئة»")
    return "error", f"ردّ غير متوقع من البوابة ({st})"


def process_queue(limit=25):
    """يرسل المستندات المعلّقة بالترتيب — الشبكة خارج أي معاملة.

    5.12.71: الدفعة كلها لمصنعٍ واحد وسنةٍ واحدة — يُثبَّت للخيط المصنعُ
    والسنة المفتوحان عند بدئها. كان الخروج ثم الدخول بمصنعٍ آخر أثناء
    الإرسال (عشرات الثواني مع الشبكة) يجعل بقية الدفعة تُختم بشهادة المصنع
    الآخر وتُكتب نتائجها في قاعدته على أرقام مستنداتٍ ليست له."""
    from services import tenant_db
    tid = tenant_db.active_tenant()
    if not tid:
        return 0
    year = tenant_db.effective_year()
    tenant_db.pin_thread_tenant(tid)
    tenant_db.pin_thread_year(year)
    try:
        return _process_queue(limit)
    finally:
        tenant_db.unpin_thread_tenant()
        tenant_db.unpin_thread_year()


def _process_queue(limit):
    from database.database import db
    with db(readonly=True) as conn:
        if not _has_table(conn) or not enabled(conn):
            return 0
        env = pf.load(conn).get("env") or "simulation"
        rows = [dict(r) for r in conn.execute(
            "SELECT * FROM fatoora_documents WHERE archived=0 AND env=?"
            " AND status IN ('pending','error') AND attempts < 50"
            " ORDER BY icv LIMIT ?", (env, limit))]
    done = 0
    for r in rows:
        status, payload, err = submit_one(r, env)
        with db() as conn:
            _apply_result(conn, r["id"], status, payload, err)
        done += 1
        if status == "error" and not api.LAST.get("reachable", True):
            break                        # الشبكة منقطعة — نعيد لاحقاً
    return done


# ══════════════════════════ العامل الخلفي ══════════════════════════
_wake = threading.Event()
_worker = {"thread": None}


def kick():
    _wake.set()


def start_worker(interval=60):
    """خيطٌ واحد يرسل المعلّق كل دقيقة، أو فور إصدار مستندٍ جديد."""
    t = _worker.get("thread")
    if t is not None and t.is_alive():
        return t

    def _loop():
        import time
        while True:
            _wake.wait(interval)
            _wake.clear()
            time.sleep(2)                # تُغلق معاملة الحفظ أولاً
            try:
                process_queue()
            except Exception as e:       # لا يسقط العامل أبداً
                try:
                    from services.health import log_error
                    log_error("fatoora/process_queue", e)
                except Exception:
                    pass

    t = threading.Thread(target=_loop, daemon=True, name="FatooraSender")
    t.start()
    _worker["thread"] = t
    return t


# ══════════════════════════ الملخّص ══════════════════════════
def summary(conn):
    if not _has_table(conn):
        return {"total": 0, "by_status": {}, "last_icv": 0}
    by = {r["status"]: r["n"] for r in conn.execute(
        "SELECT status, COUNT(*) n FROM fatoora_documents WHERE archived=0"
        " GROUP BY status")}
    icv, _h = _chain_head(conn)
    return {"total": sum(by.values()), "by_status": by, "last_icv": icv}
