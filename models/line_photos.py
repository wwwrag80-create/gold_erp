# -*- coding: utf-8 -*-
"""صورة سطر الفاتورة — بلا رقم موديلٍ ولا باركود (5.12.52).

**لماذا**: صورة الموديل تُحفظ برقمه في «دليل الموديلات» وتظهر حيث ظهر.
لكن سطراً بلا موديل (وزنٌ مباشر، أو طقمٌ لم يُكتب موديله) لا مكان لصورته.
فتُحفظ هنا **للفاتورة نفسها**: صورةٌ لكل سطر (الفاتورة × الطقم)، تظهر في
شاشة المبيعات والمرتجع وفي الفاتورة المطبوعة وصفحة صورها.

وصفيةٌ بحتة بلا أثرٍ محاسبي، والملف يُنسخ داخل مساحة المصنع
(`shared_dir()/invoice_photos`) فيبقى مع النسخ الاحتياطي ولا ينكسر إن
نُقل الأصل أو حُذف.

**أيّ الصورتين تُعرض؟** صورة الموديل أولاً إن كان للسطر موديلٌ له صورة،
وإلا صورة السطر (`line_image`) — فلا تتعارض الصورتان أبداً.
"""
import os
from pathlib import Path

from core import safefile
from database.database import after_commit

MAX_BYTES = 8 * 1024 * 1024


def _exts():
    from models.models_catalog import IMAGE_EXTS
    return IMAGE_EXTS


def photos_dir():
    from services.tenant_db import shared_dir
    d = shared_dir() / "invoice_photos"
    d.mkdir(parents=True, exist_ok=True)
    return d


def ensure_schema(conn):
    conn.execute(
        "CREATE TABLE IF NOT EXISTS invoice_photos("
        " id INTEGER PRIMARY KEY AUTOINCREMENT,"
        " invoice_id INTEGER NOT NULL,"
        " work_order_id INTEGER NOT NULL DEFAULT 0,"
        " file TEXT NOT NULL,"
        " created_by TEXT,"
        " created_at TEXT DEFAULT (datetime('now','localtime')),"
        " UNIQUE(invoice_id, work_order_id))")
    conn.execute("CREATE INDEX IF NOT EXISTS ix_invoice_photos_wo"
                 " ON invoice_photos(work_order_id)")


def _has_table(conn):
    try:
        return conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table'"
            " AND name='invoice_photos'").fetchone() is not None
    except Exception:                            # noqa: BLE001
        return False


def check_file(src_path):
    """يرفع ValueError بسببٍ واضح إن لم يصلح الملف صورةً لسطر."""
    src = Path(str(src_path or ""))
    if not src.is_file():
        raise ValueError("الملف غير موجود")
    if src.suffix.lower() not in _exts():
        raise ValueError("صيغة غير مدعومة — المسموح: " + " · ".join(_exts()))
    if src.stat().st_size > MAX_BYTES:
        raise ValueError("حجم الصورة يتجاوز 8 ميجابايت")
    return src


def pending_dir():
    d = photos_dir() / "pending"
    d.mkdir(parents=True, exist_ok=True)
    return d


def stage(src_path):
    """ينسخ الصورة المختارة فوراً إلى «انتظار الحفظ» — فتبقى للمسوّدة
    والفاتورة المعلّقة ولو نُقل الأصل أو حُذف قبل الترحيل. يعيد مسارها."""
    import uuid
    src = check_file(src_path)
    dst = pending_dir() / f"{uuid.uuid4().hex}{src.suffix.lower()}"
    safefile.copy(src, dst)
    return str(dst)


def _is_pending(path):
    try:
        return Path(str(path)).resolve().parent == pending_dir().resolve()
    except OSError:
        return False


def here(path):
    """صورةٌ حُفظ مسارها في مسوّدةٍ أو فاتورةٍ معلّقة — على هذا الجهاز.

    5.12.123: المسار كاملٌ فيه مجلد الجهاز الذي كُتب عليه؛ وبعد الاستعادة على
    جهازٍ آخر (اسم مستخدمٍ آخر) كانت الصورة موجودةً ولا تُعرف فتسقط من السطر.
    فتُطلب باسمها في مجلدها هنا. يعيد مسارها أو ""."""
    s = str(path or "").strip()
    if not s:
        return ""
    try:
        if Path(s).is_file():
            return s
        name = s.replace("\\", "/").rsplit("/", 1)[-1]
        for d in (pending_dir(), photos_dir()):
            if name and (d / name).is_file():
                return str(d / name)
    except OSError:
        pass
    return ""


def _unlink(files):
    for f in files:
        try:
            f.unlink()
        except OSError:
            pass


def attach(conn, invoice_id, work_order_id, src_path, username=None):
    """ينسخ الصورة إلى مساحة المصنع ويربطها بسطر الفاتورة — وتحلّ محلّ
    صورةٍ سابقة للسطر نفسه. يعيد مسار النسخة."""
    import uuid
    ensure_schema(conn)
    src = check_file(src_path)
    iid, wid = int(invoice_id), int(work_order_id or 0)
    old = path_for(conn, iid, wid)
    # 5.12.79: اسمٌ فريد لكل صورة — المجلد مشتركٌ بين سنوات المصنع، وأرقام
    # الفواتير تبدأ من 1 في السنة الجديدة؛ فالاسم برقمها وحده كان يكتب فوق
    # صورة فاتورةٍ بالرقم نفسه في سنةٍ سابقة
    if old is not None and old.resolve() == src.resolve():
        dst = old                    # صورته نفسها — لا نسخ
    else:
        dst = photos_dir() / (f"inv{iid}_wo{wid}_{uuid.uuid4().hex[:10]}"
                              f"{src.suffix.lower()}")
    if src.resolve() != dst.resolve():
        # 5.12.134: تصل القرص قبل أن تُثبَّت الفاتورة التي تذكرها
        safefile.copy(src, dst)
    os.utime(dst, None)
    # والقديمة (وصورة الانتظار) تُحذف بعد ثبوت الفاتورة لا قبله: إلغاؤها أو
    # انقطاع الكهرباء يعيدها إلى صورتها السابقة — فلا يُحذف ملفها قبل ذلك
    gone = []
    if old is not None and old.resolve() != dst.resolve():
        gone.append(old)
    if _is_pending(src) and src.resolve() != dst.resolve():
        gone.append(src)             # انتهى انتظارها — صارت للفاتورة
    new = [dst] if src.resolve() != dst.resolve() else []
    after_commit(lambda: _unlink(gone), lambda: _unlink(new))
    conn.execute(
        "INSERT INTO invoice_photos(invoice_id, work_order_id, file,"
        " created_by) VALUES(?,?,?,?) ON CONFLICT(invoice_id, work_order_id)"
        " DO UPDATE SET file=excluded.file, created_by=excluded.created_by,"
        " created_at=datetime('now','localtime')",
        (iid, wid, dst.name, username))
    return dst


def path_for(conn, invoice_id, work_order_id):
    """مسار صورة السطر إن وُجدت (والملف نفسه باقٍ) — وإلا None."""
    if not invoice_id or not _has_table(conn):
        return None
    r = conn.execute(
        "SELECT file FROM invoice_photos WHERE invoice_id=? AND"
        " work_order_id=?", (int(invoice_id), int(work_order_id or 0))
    ).fetchone()
    if not r:
        return None
    p = photos_dir() / r["file"]
    return p if p.is_file() else None


def for_invoice(conn, invoice_id):
    """{معرّف الطقم: مسار الصورة} لأسطر الفاتورة كلها."""
    if not invoice_id or not _has_table(conn):
        return {}
    out = {}
    d = photos_dir()
    for r in conn.execute(
            "SELECT work_order_id, file FROM invoice_photos WHERE"
            " invoice_id=?", (int(invoice_id),)):
        p = d / r["file"]
        if p.is_file():
            out[int(r["work_order_id"])] = p
    return out


def remove(conn, invoice_id, work_order_id):
    p = path_for(conn, invoice_id, work_order_id)
    if _has_table(conn):
        conn.execute("DELETE FROM invoice_photos WHERE invoice_id=? AND"
                     " work_order_id=?", (int(invoice_id),
                                          int(work_order_id or 0)))
    if p is not None:
        after_commit(lambda: _unlink([p]))
    return p is not None


# ══ 5.12.79: صور أسطر المبيعات والمشتريات الضريبية ══
# الجدول نفسه بلا تغييرٍ في بنيته — بمفاتيح لا تلتقي بمفاتيح المبيعات:
#   · الفاتورة الضريبية من الخزنة: (رقم الفاتورة، معرّف الطقم) كالمبيعات
#   · الإدخال اليدوي (بلا بطاقة طقم): (رقم الفاتورة، سالبُ رقم السطر)
#   · المشتريات الضريبية (جدولها مستقل): (سالبُ رقم المستند، رقم السطر)
def free_key(line_no):
    """مفتاح سطرٍ بلا بطاقة طقم: سالبُ رقمه — فلا يلتقي بمعرّف طقمٍ أبداً."""
    return -abs(int(line_no))


def set_purchase_key(doc_id):
    """مفتاح مستند المشتريات الضريبية في خانة الفاتورة: سالبُ رقمه —
    فلا يلتقي بفاتورةٍ حقيقية (أرقامها موجبة)."""
    return -abs(int(doc_id))


def tax_line_photo(conn, invoice_id, line_no, work_order_id=None):
    """صورة سطر الفاتورة الضريبية: بطاقة الطقم إن كانت، وإلا رقم السطر."""
    if work_order_id:
        return path_for(conn, invoice_id, work_order_id)
    return path_for(conn, invoice_id, free_key(line_no))


def set_purchase_photo(conn, doc_id, line_no):
    return path_for(conn, set_purchase_key(doc_id), int(line_no))


def line_image(conn, invoice_id, work_order_id, model_no=""):
    """الصورة التي تُعرض للسطر: صورة موديله أولاً، ثم صورة السطر نفسه."""
    from models import models_catalog as mc
    mn = str(model_no or "").strip()
    if mn and mn != "—":
        try:
            p = mc.image_path(mn)
        except Exception:                        # noqa: BLE001
            p = None
        if p is not None:
            return Path(str(p))
    return path_for(conn, invoice_id, work_order_id)
