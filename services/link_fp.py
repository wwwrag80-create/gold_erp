# -*- coding: utf-8 -*-
"""بصمات رابط المدير (5.12.122): «هل تغيّر شيءٌ مما تعرضه هذه الصفحة؟»

**لماذا**: كان الجوال يعدّ الكشف محدَّثاً ما دام عددُ حركات حسابه ومجموعُها
كما هما. فتعديلٌ لا يغيّر المجموع (تاريخٌ · بيانٌ · اسمُ عميلٍ أو صندوقٍ ·
مبلغان تبادلا · وصفُ سطرٍ · وزنُ طقم) لا يصل الجوال، والفاتورة تُعرض برصيد
العميل يومَ حُفظت لا رصيده الآن.

الآن البصمة من **كل حقلٍ** في كل ما تعرضه الصفحة: القيد وأسطره وأسماء حساباته
ومستنده وبنوده وأطقمها. ما تغيّر منه حرفٌ واحد تغيّرت بصمته.
"""
import os
import re
import time
import zlib
from pathlib import Path

_M = (1 << 61) - 1

# جدولٌ لكل سطرٍ فيه قيده (entry_id) — يدخل في بصمة القيد كاملاً
_BY_ENTRY = (
    "entry_karats", "invoices", "vouchers", "purchases", "set_purchases",
    "tax_sales", "tax_debit_notes", "fixing_ops", "melting_ops",
    "stocktakes", "workshop_losses", "shrinkage_ops", "payroll_ledger",
    "mfg_salaries", "prepaid_items", "depreciation_runs", "supply_docs",
    "wo_batch_lines", "wo_weight_edits", "work_orders")
# بنود المستند: (الجدول، مستنده، حقل رقمه)
_CHILDREN = (
    ("invoice_items", "invoices", "invoice_id"),
    ("invoice_photos", "invoices", "invoice_id"),
    ("tax_free_lines", "invoices", "invoice_id"),
    ("voucher_lines", "vouchers", "voucher_id"),
    ("purchase_lines", "purchases", "purchase_id"),
    ("set_purchase_lines", "set_purchases", "doc_id"),
    ("tax_sale_lines", "tax_sales", "sale_id"),
    ("melting_lines", "melting_ops", "op_id"),
    ("stocktake_lines", "stocktakes", "stocktake_id"),
    ("depreciation_lines", "depreciation_runs", "run_id"))
# ما تعرضه الورقة من رصيد كل حساباتها لا رصيد الجهة وحدها
_ALL_ACCOUNTS = ("workshop_losses", "purchases")
# إعدادات البرنامج التي تغيّر شكل الصفحات أو أرقامها. وما عداها (عرض
# الأعمدة · مفاتيح الربط · آخر دخول…) يتغيّر كل حينٍ ولا يظهر في صفحة
_CFG = re.compile(
    r"^(factory_|invoice_|customer_board|mw_|italian_|bulk_|credit_guard"
    r"|ecl_|party_groups|walkin|fiscal_|late_pay_days|mfg_|sales_analytics|purchase_analytics"
    r"|supply_entry|opening_entry|view_|show_|print_|doc_|fatoora\.profile)")
_CFG_NO = re.compile(r"^mw_(ops_pin|edit_pin|desk_pin|sec_reset)")


def crc(x):
    """رقمٌ ثابت لمحتوىً — واحدٌ في كل تشغيل (لا كـ`hash` في بايثون)."""
    b = repr(x).encode("utf-8", "surrogatepass")
    return zlib.crc32(b) | (zlib.adler32(b) << 32)


def _rows(conn, sql, args=()):
    """أسطر الاستعلام — وجدولٌ لم يُنشأ بعد كأنه فارغ."""
    import sqlite3
    try:
        for r in conn.execute(sql, args):
            yield tuple(r)
    except sqlite3.OperationalError as e:
        if "no such" not in str(e):
            raise


def _cols(conn, table):
    return [r[1] for r in conn.execute(f"PRAGMA table_info({table})")]


def _folder(p):
    try:
        st = os.stat(p)
        return f"{st.st_mtime_ns}"
    except OSError:
        return "-"


def _shared():
    from services.tenant_db import shared_dir
    return Path(str(shared_dir()))


def _logos():
    import config
    return Path(str(config.BASE_DIR)) / "branding"


# ══════════════════════════ بصمة القاعدة كلها ══════════════════════════
def stamp(db_path):
    """ما يتغيّر مع **كل** حفظ: [الملف · سجلّه · عدّاد حفظه · الصور].

    الحجم والتاريخ وحدهما لا يكفيان: سجلّ القاعدة (WAL) بعد أن يمتلئ يُكتب من
    أوله فيبقى حجمه كما هو، وتاريخُ ملفٍّ مفتوحٍ على ويندوز (وعلى فلاشة FAT
    خاصةً — دقّته ثانيتان) قد لا يتغيّر مع كل كتابة — فلا يعلم الجوال بالحركة.
    أما رأس `-shm` ففيه عدّادٌ تزيده القاعدة نفسها مع كل حفظ."""
    p = Path(str(db_path))
    out = []
    for f in (p, Path(str(p) + "-wal")):
        try:
            st = os.stat(f)
            out.append(f"{st.st_mtime_ns}:{st.st_size}")
        except OSError:
            out.append("-")
    try:
        # بلا تخزينٍ مؤقّت: 48 بايتاً وحدها — ما بعدها أقفال القاعدة
        with open(str(p) + "-shm", "rb", buffering=0) as fh:
            out.append(fh.read(48).hex())
    except OSError:
        out.append("-")
    # والصور والشعار ملفّاتٌ خارج القاعدة: صورةٌ أُضيفت أو بُدّلت خبرٌ كذلك
    try:
        d = _shared()
        out += [_folder(d / "model_images"), _folder(d / "invoice_photos"),
                _folder(_logos())]
    except Exception:                            # noqa: BLE001
        pass
    return out


# ══════════════════════════ بصمة كل صفحة ══════════════════════════
class Prints:
    """بصمات دفترٍ في لحظة: `ent` القيد · `acc` الحساب بكل حركاته · `wo` الطقم
    بكل ما مرّ به · `names` شجرة الحسابات والجهات · `cfg` الإعدادات والشعار."""

    def __init__(self, conn):
        self.names_of, self.ent, self.acc, self.wo = {}, {}, {}, {}
        self._pairs, self._src, self._ent_acc = {}, {}, set()
        self._root = {}
        self._names(conn)
        self._config(conn)
        self._books(conn)

    # ——— الأسماء والإعدادات ———
    def _names(self, conn):
        nm, plain = self.names_of, 0
        ents = {}
        for r in _rows(conn, "SELECT account_id, capital_account_id, id, name,"
                             " phone, vat_number, address, entity_type,"
                             " share_percent, job_title, basic_salary,"
                             " credit_limit, credit_limit_gold, is_internal,"
                             " is_deleted, direct_pay, agreed_wage"
                             " FROM entities"):
            for a in {r[0], r[1]}:
                if a is not None:
                    ents[a] = (ents.get(a, 0) + crc(r)) & _M
        self._ent_acc = set(ents)
        for r in _rows(conn, "SELECT id, code, name, parent_id, is_active,"
                             " system_tag, type, is_postable, nature,"
                             " balance_type FROM accounts"):
            h = crc(r)
            nm[r[0]] = (h + ents.get(r[0], 0)) & _M
            if r[0] not in ents:
                plain = (plain + h) & _M
        self.names = sum(nm.values()) & _M       # كل الأسماء
        self.plain = plain                       # حسابات الشجرة بلا الجهات

    def _config(self, conn):
        h = 0
        for k, v in _rows(conn, "SELECT key, value FROM app_settings"):
            k = str(k or "")
            if _CFG.match(k) and not _CFG_NO.match(k):
                h = (h + crc((k, v))) & _M
        for r in _rows(conn, "SELECT code, label, plural, side, is_active"
                             " FROM entity_types"):
            h = (h + crc(r)) & _M
        try:
            h = (h + crc(_folder(_logos()))) & _M
        except Exception:                        # noqa: BLE001
            pass
        self.cfg = h

    # ——— القيود ومستنداتها ———
    def _books(self, conn):
        vers, key = {}, str
        try:
            from services import models_web as mw
            vers, key = mw._img_versions(), mw._vkey
        except Exception:                        # noqa: BLE001
            pass
        # الأطقم: سطرها وصورة موديلها
        wo = {}
        cols = _cols(conn, "work_orders")
        if cols:
            m = cols.index("model_no")
            for r in _rows(conn, "SELECT id, * FROM work_orders"):
                wo[r[0]] = (crc(r) + crc(vers.get(key(r[m + 1] or "")))) & _M
        # بنود كل مستند، ومعها أطقمها
        kids, wo_docs = {}, []
        for table, parent, fk in _CHILDREN:
            c = _cols(conn, table)
            if fk not in c:
                continue
            w = c.index("work_order_id") if "work_order_id" in c else None
            mo = c.index("model_no") if "model_no" in c else None
            f, bag = c.index(fk), kids.setdefault(parent, {})
            for r in _rows(conn, f"SELECT * FROM {table}"):
                h = crc((table, r))
                if w is not None and r[w] is not None:
                    h += wo.get(r[w], 0)
                    wo_docs.append((r[w], parent, r[f]))
                elif mo is not None and r[mo]:
                    h += crc(vers.get(key(r[mo])))
                bag[r[f]] = (bag.get(r[f], 0) + h) & _M
        # المستندات نفسها ← قيودها
        ex, ent_of, wo_ent = {}, {}, []
        for table in _BY_ENTRY:
            c = _cols(conn, table)
            if "entry_id" not in c:
                continue
            e, i = c.index("entry_id"), c.index("id") if "id" in c else None
            w = c.index("work_order_id") if "work_order_id" in c else None
            bag = kids.get(table, {})
            for r in _rows(conn, f"SELECT * FROM {table}"):
                h = crc((table, r))
                if i is not None:
                    h += bag.get(r[i], 0)
                    ent_of[(table, r[i])] = r[e]
                if table == "work_orders":
                    h += wo.get(r[i], 0)
                    wo_ent.append((r[i], r[e]))
                elif w is not None and r[w] is not None:
                    h += wo.get(r[w], 0)
                    wo_ent.append((r[w], r[e]))
                if r[e] is not None:
                    ex[r[e]] = (ex.get(r[e], 0) + h) & _M
        # «عُدّل» و«عُكس» وحالة الفاتورة الضريبية تظهر في الكشف والمستند
        for a, b, *r in _rows(conn, "SELECT entry_id, new_entry_id, id,"
                                    " edited_at, kind, note FROM doc_edits"):
            for x in {a, b}:
                ex[x] = (ex.get(x, 0) + crc(("ed", r))) & _M
        for a, b, *r in _rows(conn, "SELECT src_entry_id, rev_entry_id, id,"
                                    " src_no, rev_no, new_id"
                                    " FROM doc_reversals"):
            for x in {a, b}:
                ex[x] = (ex.get(x, 0) + crc(("rv", r))) & _M
        for t, i, *r in _rows(conn, "SELECT source_table, source_id, id,"
                                    " status, uuid, qr, replaced_by"
                                    " FROM fatoora_documents"):
            x = ent_of.get((t, i))
            if x is not None:
                ex[x] = (ex.get(x, 0) + crc(("ft", r))) & _M
        # أسطر القيود: كل سطرٍ بمبالغه ووصفه واسم حسابه
        nm, pairs = self.names_of, self._pairs
        for r in _rows(conn, "SELECT entry_id, account_id, id, cash_debit,"
                             " cash_credit, gold_debit, gold_credit,"
                             " line_desc FROM journal_lines"):
            ex[r[0]] = (ex.get(r[0], 0) + crc(r) + nm.get(r[1], 0)) & _M
            pairs.setdefault(r[0], set()).add(r[1])
        ent, src = self.ent, self._src
        for r in _rows(conn, "SELECT id, doc_no, sort_key, entry_date,"
                             " user_note, description, source_table,"
                             " source_id, created_by, created_at"
                             " FROM journal_entries WHERE is_deleted=0"):
            # تُخلط (crc) بعد الجمع: قيدان تبادلا قيمتيهما ليسا كما كانا
            ent[r[0]] = crc((r, ex.get(r[0], 0)))
            src[r[0]] = r[6]
            x = ent_of.get((r[6], r[7]))
            if x is not None and x != r[0]:
                self._root[r[0]] = x
        acc = {}
        for e, ids in pairs.items():
            h = ent.get(e)
            if h is not None:
                for a in ids:
                    acc[a] = (acc.get(a, 0) + h) & _M
        self.acc = {a: (h + nm.get(a, 0)) & _M for a, h in acc.items()}
        for w, table, i in wo_docs:
            wo_ent.append((w, ent_of.get((table, i))))
        for w, e in set(wo_ent):
            wo[w] = (wo.get(w, 0) + crc((w, ent.get(e, 0)))) & _M
        self.wo = wo

    # ——— ما تستعمله القائمة ———
    def doc(self, eid):
        """ورقة المستند: قيده ومستنده، ورصيد طرفه الآن (يُطبع في أسفلها)."""
        # قيدٌ على مستندٍ سابق (تعديل وزن طقمٍ من دفعة): ورقته ورقةُ ذلك المستند
        h = self.ent.get(eid, 0) + self.ent.get(self._root.get(eid), 0)
        every = self._src.get(eid) in _ALL_ACCOUNTS
        for a in self._pairs.get(eid, ()):
            if every or a in self._ent_acc:
                h = (h + self.acc.get(a, 0)) & _M
        return f"{h:x}"

    def one(self, kind, key):
        v = getattr(self, kind).get(key)
        return "" if v is None else f"{v:x}"


_LAST = {1: None}


def prints(conn, v=None):
    """بصمات الدفتر — وتُعاد نفسها ما دامت بصمة القاعدة `v` كما هي.

    `v` تُؤخذ **قبل** فتح القراءة (`conn`): فلا تُحفظ أرقامٌ أقدم باسم أحدث."""
    import config
    k = v and (str(config.DB_PATH), v)
    hit = _LAST[1]
    if k and hit and hit[0] == k:
        return hit[1]
    px = Prints(conn)
    if k:
        _LAST[1] = (k, px)
    return px


# ══════════════════════════ نصّ الصفحة نفسها ══════════════════════════
# ما يختلف بين رسمتين للصفحة نفسها بلا أن يتغيّر شيءٌ فيها: وقتُ العرض
# وبصمةُ القاعدة ورمزُ الإرسال — والمعاينةُ الضبابية تحت صورةٍ جديدة (تُجهَّز
# بعد لحظةٍ من أول عرضٍ لها، والصورة نفسها ظاهرةٌ على كل حال)
CLOCK = re.compile(r"(● مباشر|مباشرةً من الجهاز الرئيسي)"
                   r" · \d{4}-\d\d-\d\d \d\d:\d\d")
_VAR = re.compile(r' data-(?:ver|csrf|h)="[^"]*"')
_BLUR = re.compile(r' style="background-image:url\(data:[^)"]*\)"')
_HTML = re.compile(r"<html\b")


def body_hash(body):
    """بصمة نصّ الصفحة — يسأل بها الجوال «هل نسختي كما هي؟»."""
    if isinstance(body, bytes):
        body = body.decode("utf-8", "replace")
    t = CLOCK.sub(r"\1", _VAR.sub("", str(body)))
    if "background-image:url(data:" in t:
        t = _BLUR.sub("", t)
    return f"{crc(t):x}"


def tagged(body, h):
    """الصفحة وبصمتُها فيها (`data-h`) — فتسأل الجهاز وهي مفتوحة: «أأنا كما
    أنا؟» ولا تُعيد نفسها إلا إن تغيّر ما تعرضه."""
    if isinstance(body, bytes):
        return body
    return _HTML.sub(f'<html data-h="{h}"', body, count=1)


def clock():
    return time.strftime("%Y-%m-%d %H:%M")
