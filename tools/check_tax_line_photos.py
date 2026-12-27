"""صورة السطر في المبيعات والمشتريات الضريبية (5.12.79).

    python3 tools/check_tax_line_photos.py

* خانة «الصورة» في سطر الإدخال وعمودها في جدول الأصناف — بعد «م».
* الصورة تذهب مع سطرها، وتعود حين يُصحَّح، وتُمسح بعد الإضافة.
* تُحفظ مع المستند عند الترحيل: الإدخال اليدوي برقم السطر، والخزنة بالطقم،
  والمشتريات الضريبية برقم المستند (مفاتيح لا تلتقي بالمبيعات).
* 5.12.81: لا تُطبع في الفاتورة (لا عمود «الصورة» في القالب) — تُرى من كشف
  الحساب «🖼 عرض الصور»: الصور المُدخلة وحدها، لا صور الموديلات.
"""
import datetime
import os
import pathlib
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
os.environ["JADEITE_DATA_DIR"] = tempfile.mkdtemp(prefix="taxpics_")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import main  # noqa: E402

for _l, f in main.prepare_steps():
    f()
from PyQt5 import QtWidgets  # noqa: E402

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
from database.database import db  # noqa: E402
from models import entities, line_photos  # noqa: E402
from services import print_manager as pm  # noqa: E402
import ui.tax_purchases_screen as tps  # noqa: E402
import ui.tax_sets_sales as tss  # noqa: E402
import ui.widgets.common as uc  # noqa: E402
from ui import tax_trade_kit as tk  # noqa: E402

OK, BAD = [], []


def check(name, cond, info=""):
    (OK if cond else BAD).append(name)
    print(("  ✔ " if cond else "  ✘ ") + name + ("" if cond else f"  [{info}]"))


ERRS, POSTED = [], []
for mod in (tss, tps):
    mod.confirm_post = lambda *a, **k: True
    mod.posted = lambda _p, msg, doc, did, **k: POSTED.append((doc, did, msg))
    mod.err = lambda _p, e: ERRS.append(str(e))
uc.info = lambda _p, text, *a, **k: ERRS.append(str(text))

D = datetime.date.today().isoformat()
with db() as c:
    from services.fatoora import profile as pf
    pf.save(c, {"vat": "399999999900003", "name": "مصنع الاختبار"}, "t")
    CUST = entities.add_entity(c, "أحمد للمجوهرات", "customer", username="t")
    SUP = entities.add_entity(c, "مؤسسة الأمل", "supplier", username="t",
                              vat_number="311111111111113")

TMP = pathlib.Path(tempfile.mkdtemp(prefix="taxpics_img_"))


def make_img(name, color):
    from PIL import Image
    p = TMP / name
    Image.new("RGB", (80, 60), color).save(p)
    return str(p)


IMG1, IMG2, IMG3 = (make_img("a.png", (200, 30, 30)),
                    make_img("b.jpg", (30, 160, 30)),
                    make_img("c.png", (30, 30, 200)))
USER = {"username": "t", "role": "admin"}
# صورةٌ في ورقة «عرض الصور» (5.12.81)
IMG_TAG = '<img src="data:'
NO_PICS = "لا صور مُدخلة"


def sheet(kind, doc_id):
    return pm.build_body(kind, doc_id)


def no_col(html):
    """القالب المطبوع بلا عمود «الصورة» ولا مصغّرةٍ في جدوله."""
    return ">الصورة<" not in html and \
        'background-clip:padding-box;"><img' not in html


def pic_cell(tab, r):
    x = tab.tbl.item(r, tab.C_PIC)
    return x is not None and not x.icon().isNull()


def line(tab, no, w, rate, photo=None):
    tab.e_wo.setText(no)
    if not tab._free():
        tab._lookup() if hasattr(tab, "_lookup") else None
    tab.e_reg.setValue(w)
    tab.e_rate.setValue(rate)
    if photo:
        tab._set_line_photo(line_photos.stage(photo))
    app.processEvents()
    return tab.add_item()


# ══ 1) الشكل: العمود والخانة ══
for name, cls in (("المبيعات الضريبية", tss.SetsInvoiceTab),
                  ("المشتريات الضريبية", tps.PurchaseInvoiceTab)):
    check(f"{name}: عمود «الصورة» بعد «م» ثم «رقم الباركود/الصنف»",
          cls.COLS[cls.C_PIC] == "الصورة" and cls.COLS[1] == "م"
          and cls.COLS[cls.C_PIC + 1] == tk.ITEM_NO
          and cls.COLS[cls.C_NET] == "قبل الضريبة"
          and cls.COLS[cls.C_INCL] == tk.INCL_HEAD
          and cls.COLS[cls.C_GP] == "سعر الجرام", cls.COLS)

# ══ 2) المشتريات الضريبية — الخزنة (تُدخل الأطقم ليُباع منها) ══
pu = tps.PurchaseInvoiceTab(USER)
pu.reload()
pu.resize(1300, 800)
pu.show()
app.processEvents()
check("المشتريات: خانة «➕ صورة» في سطر الإدخال",
      pu.pic.isVisible() and pu.pic.text() == "➕ صورة", pu.pic.text())
pu.src_mode.set_mode("vault")
app.processEvents()
pu.supplier.setCurrentIndex(pu.supplier.findData(SUP))
pu.sup_inv.setText("S-900")
check("المشتريات: سطرٌ بصورة يُضاف وتظهر مصغّرته",
      line(pu, "PH-1", 10, 20, IMG1) and pic_cell(pu, 0), ERRS)
check("المشتريات: الخانة تُمسح بعد الإضافة",
      pu.__dict__.get("_line_photo") is None and pu.pic.text() == "➕ صورة")
check("المشتريات: سطرٌ بلا صورة خانته «➕»",
      line(pu, "PH-2", 5, 20) and not pic_cell(pu, 1)
      and pu.tbl.item(1, pu.C_PIC).text() == "➕")
check("المشتريات: الأعمدة بعد الصورة في أماكنها (الرقم · الصافي)",
      pu.tbl.item(0, pu.C_PIC + 1).text() == "PH-1"
      and pu.tbl.item(0, pu.C_NET).text() == "200.00",
      [pu.tbl.item(0, c).text() if pu.tbl.item(0, c) else None
       for c in range(1, len(pu.COLS))])
pu._edit(0)
app.processEvents()
check("المشتريات: تصحيح السطر يعيد صورته إلى الخانة",
      bool(pu.__dict__.get("_line_photo")) and pu.pic.text() == ""
      and len(pu.items) == 1)
pu.add_item()
app.processEvents()
pu.post()
app.processEvents()
pdoc = next((d for k, d, _m in POSTED if k == "set_purchase"), None)
check("المشتريات: الترحيل بلا أخطاء", pdoc is not None and not ERRS, ERRS)
with db(readonly=True) as c:
    lines = c.execute("SELECT line_no, wo_no FROM set_purchase_lines WHERE"
                      " doc_id=? ORDER BY line_no", (pdoc,)).fetchall()
    ph_line = next(r["line_no"] for r in lines if r["wo_no"] == "PH-1")
    p1 = line_photos.set_purchase_photo(c, pdoc, ph_line)
    other = [r["line_no"] for r in lines if r["wo_no"] != "PH-1"]
    p2 = line_photos.set_purchase_photo(c, pdoc, other[0])
    neg = c.execute("SELECT COUNT(*) FROM invoice_photos WHERE"
                    " invoice_id=?", (-pdoc,)).fetchone()[0]
check("المشتريات: الصورة محفوظة لسطرها (برقم المستند السالب) — والآخر بلا",
      p1 is not None and p2 is None and neg == 1, (p1, p2, neg))
check("المشتريات: الفاتورة المطبوعة بلا عمود «الصورة»",
      no_col(pm.build_body("set_purchase", pdoc)))
html = sheet("set_purchase_line_photos", pdoc)
check("المشتريات: «عرض الصور» من الكشف يُري صورة السطر المُدخلة وحدها",
      html.count(IMG_TAG) == 1 and "PH-1" in html and "PH-2" not in html,
      html.count(IMG_TAG))

# ══ 3) المبيعات الضريبية — من الخزنة (بالطقم) ══
sa = tss.SetsInvoiceTab(USER)
sa.reload()
sa.resize(1300, 800)
sa.show()
app.processEvents()
check("المبيعات: خانة «➕ صورة» في سطر الإدخال",
      sa.pic.isVisible() and sa.pic.text() == "➕ صورة", sa.pic.text())
sa.b_simple.setChecked(True)               # مبسطة: العميل فردٌ بلا رقمٍ ضريبي
sa.src_mode.set_mode("vault")
app.processEvents()
sa.customer.setCurrentIndex(sa.customer.findData(CUST))
app.processEvents()
check("المبيعات (الخزنة): سطرٌ بصورة يُضاف وتظهر مصغّرته",
      line(sa, "PH-1", 10, 30, IMG2) and pic_cell(sa, 0), ERRS)
check("المبيعات (الخزنة): الأعمدة بعد الصورة في أماكنها",
      sa.tbl.item(0, sa.C_PIC + 1).text() == "PH-1"
      and sa.tbl.item(0, sa.C_NET).text() == "300.00",
      [sa.tbl.item(0, c).text() if sa.tbl.item(0, c) else None
       for c in range(1, len(sa.COLS))])
sa.post()
app.processEvents()
sdoc = POSTED[-1][1] if POSTED and POSTED[-1][0] == "invoice" else None
with db(readonly=True) as c:
    wid = c.execute("SELECT id FROM work_orders WHERE work_order_no='PH-1'"
                    " AND is_deleted=0").fetchone()[0]
    sp1 = line_photos.path_for(c, sdoc, wid) if sdoc else None
    own = line_photos.for_invoice(c, sdoc) if sdoc else {}
check("المبيعات (الخزنة): الصورة محفوظة بالطقم في فاتورته",
      sdoc is not None and sp1 is not None and list(own) == [wid],
      (sdoc, sp1, own, ERRS))
check("المبيعات (الخزنة): الفاتورة المطبوعة بلا عمود «الصورة»",
      no_col(pm.build_body("invoice", sdoc)))
html = sheet("tax_line_photos", sdoc)
check("المبيعات (الخزنة): «عرض الصور» يُري صورة السطر المُدخلة",
      html.count(IMG_TAG) == 1 and "PH-1" in html, html.count(IMG_TAG))

# ══ 4) المبيعات الضريبية — الإدخال اليدوي (برقم السطر) ══
sa.src_mode.set_mode("free")
app.processEvents()
sa.customer.setCurrentIndex(sa.customer.findData(CUST))
ok1 = line(sa, "F-1", 4, 25)
ok2 = line(sa, "F-1", 6, 25, IMG3)        # الرقم نفسه يتكرّر في اليدوي
check("المبيعات (اليدوي): سطران — الصورة للثاني وحده",
      ok1 and ok2 and not pic_cell(sa, 0) and pic_cell(sa, 1), ERRS)
# نقرة العمود تفتح الصورة — «حذف» ثم إعادة اختيارها من جديد
_orig = tk.photo_dialog
tk.photo_dialog = lambda _p, cur: None if cur else False
sa._pic_clicked(1, sa.C_PIC)
check("المبيعات: حذف صورة السطر من عمودها", not pic_cell(sa, 1)
      and "photo" not in sa.items[1])
tk.photo_dialog = lambda _p, cur: line_photos.stage(IMG3)
sa._pic_clicked(1, sa.C_PIC)
sa._pic_clicked(1, sa.C_PIC + 1)            # نقرة عمودٍ آخر لا تفتح شيئاً
tk.photo_dialog = _orig
check("المبيعات: إضافة صورةٍ من عمودها", pic_cell(sa, 1))
n0 = len(POSTED)
sa.post()
app.processEvents()
fdoc = POSTED[-1][1] if len(POSTED) > n0 else None
with db(readonly=True) as c:
    f2 = line_photos.tax_line_photo(c, fdoc, 2) if fdoc else None
    f1 = line_photos.tax_line_photo(c, fdoc, 1) if fdoc else None
    keys = sorted(line_photos.for_invoice(c, fdoc)) if fdoc else []
check("المبيعات (اليدوي): الصورة محفوظة برقم السطر (2) لا بطقم",
      fdoc is not None and f2 is not None and f1 is None and keys == [-2],
      (fdoc, f1, f2, keys, ERRS))
check("المبيعات (اليدوي): الفاتورة المطبوعة بلا عمود «الصورة»",
      no_col(pm.build_body("invoice", fdoc)))
html = sheet("tax_line_photos", fdoc)
check("المبيعات (اليدوي): «عرض الصور» يُري صورة السطر الثاني وحده",
      html.count(IMG_TAG) == 1 and "F-1" in html, html.count(IMG_TAG))

# ══ 5) بلا صور: القالب كما كان ══
line(sa, "N-1", 3, 20)
sa.post()
app.processEvents()
ndoc = POSTED[-1][1]
check("فاتورةٌ بلا صور: بلا عمود «الصورة»",
      no_col(pm.build_body("invoice", ndoc)))
html = sheet("tax_line_photos", ndoc)
check("وورقة «عرض الصور» لها: لا صور مُدخلة",
      NO_PICS in html and IMG_TAG not in html)
from models import models_catalog as mc  # noqa: E402
from models import set_purchases as sp  # noqa: E402
from models import tax_invoices as tx  # noqa: E402
with db() as c:
    rl = tx.returnable(c, ndoc)
    cn = tx.create_credit_note(c, ndoc, D, [
        {"item_id": rl[0]["item_id"], "weight": 1}], "مرتجع جزئي", "t")
    rr = sp.returnable(c, pdoc)
    pr = sp.create_return(c, pdoc, D, [
        {"line_id": next(r for r in rr if r["wo_no"] != "PH-1")["line_id"],
         "weight": 1}], "عيب", "t")
check("الإشعار الدائن: بلا عمود «الصورة»",
      no_col(pm.build_body("invoice", cn["id"])))
check("مرتجع المشتريات: بلا عمود «الصورة»",
      no_col(pm.build_body("set_purchase", pr["id"])))
# سطرٌ بلا صورةٍ له وموديله في الدليل بصورة ← صورة الموديل
mc.set_image("M-55", IMG2, "t")
with db() as c:
    c.execute("UPDATE work_orders SET model_no='M-55' WHERE"
              " work_order_no='PH-1'")
    line_photos.remove(c, sdoc, wid)
html = sheet("tax_line_photos", sdoc)
check("«عرض الصور» لا يُري صورة الموديل من الدليل — المُدخلة وحدها",
      NO_PICS in html and IMG_TAG not in html, html.count(IMG_TAG))
check("والفاتورة المطبوعة بلا صورة الموديل أيضاً",
      no_col(pm.build_body("invoice", sdoc)))

# ══ 5.5) كشف الحساب: «🖼 عرض الصور» للفاتورة الضريبية والمشتريات ══
import ui.general_ledger_screen as _gl  # noqa: E402
_gl.err = lambda _p, e: ERRS.append(str(e))
SHOWN = []
_pv = pm.preview_document
pm.preview_document = lambda _p, t, i, **kw: SHOWN.append((t, i, kw))
_mx = QtWidgets.QMenu.exec_
LABELS = []


def _pick(menu, *a):
    LABELS.append([x.text() for x in menu.actions()])
    return menu.actions()[1]


QtWidgets.QMenu.exec_ = _pick
try:
    g = _gl.GeneralLedgerScreen(USER)
    g._preview("invoices", fdoc)
    g._preview("set_purchases", pdoc)
finally:
    QtWidgets.QMenu.exec_ = _mx
    pm.preview_document = _pv
check("كشف الحساب: الفاتورة الضريبية «🖼 عرض الصور» ← صورها المُدخلة",
      LABELS[:1] == [["📄 معاينة الفاتورة", "🖼 عرض الصور"]]
      and SHOWN[:1] == [("tax_line_photos", fdoc, {})], (LABELS, SHOWN))
check("والمشتريات الضريبية «🖼 عرض الصور» ← صورها المُدخلة",
      LABELS[1:2] == [["📄 معاينة المستند", "🖼 عرض الصور"]]
      and SHOWN[1:2] == [("set_purchase_line_photos", pdoc, {})],
      (LABELS, SHOWN))

# ══ 6) اسمٌ فريد لكل صورة: السنة الجديدة تبدأ أرقامها من 1 والمجلد مشترك ══
with db() as c:
    a = line_photos.attach(c, 9001, line_photos.free_key(1), IMG1, "t")
    # قاعدة سنةٍ أخرى: الجدول فارغ والرقم نفسه — صورةٌ أخرى للسطر نفسه
    c.execute("DELETE FROM invoice_photos WHERE invoice_id=9001")
    b = line_photos.attach(c, 9001, line_photos.free_key(1), IMG2, "t")
    same = line_photos.attach(c, 9001, line_photos.free_key(1), str(b), "t")
    n_rows = c.execute("SELECT COUNT(*) FROM invoice_photos WHERE"
                       " invoice_id=9001").fetchone()[0]
check("صورة السنة السابقة لا يُكتب فوقها (اسمٌ فريد لكل صورة)",
      a.is_file() and b.is_file() and a.name != b.name
      and a.read_bytes() != b.read_bytes(), (a, b))
check("إعادة حفظ الصورة نفسها لا تنسخها من جديد",
      same == b and b.is_file() and n_rows == 1, (same, b, n_rows))
check("بلا رسائل خطأ", not ERRS, ERRS)

print(f"\nالنتيجة: {len(OK)} ✔   {len(BAD)} ✘")
sys.exit(1 if BAD else 0)
