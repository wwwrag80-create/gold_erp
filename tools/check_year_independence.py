"""السنة الجديدة سنةٌ مستقلة بعملياتها وفواتيرها (5.12.80).

    python3 tools/check_year_independence.py

* تبدأ بلا فواتير ولا مشتريات ولا صور أسطر — ومعرّفاتها من 1 من جديد.
* فاتورتها الأولى بالمعرّف نفسه لفاتورةٍ في السنة السابقة: صورتها ملفٌّ
  آخر، و«عرض الصور» لكلٍّ منهما بصورتها هي — والقديمة لا تُمسّ.
* 5.12.81: أرقام المستندات تبدأ من 1 في كل سنةٍ مستقلة؛ وسنةٌ بُدئت قبل هذا
  الإصدار: ما لم يصدر فيه مستندٌ يبدأ من 1، وما صدر فيه يكمل.
* الفاتورة الإلكترونية للسنة السابقة لا تُنسب لفاتورة السنة الجديدة.
* المسوّدة تُكتب في ملف سنتها ولو انتقل البرنامج قبل أن يكتبها الكاتب،
  وتبديل السنة يحفظ مسوّدات الشاشات قبل نقل القاعدة.
* رابط المدير: صفحةٌ فُتحت قبل بدء السنة لا تحذف ولا تعدّل بمعرّفاتها.
* الصور المرفوعة لفواتير السنة السابقة لا تُحذف من التخزين من السنة
  الجديدة، والمحذوف منه يُنسى في كل السنوات.
* العودة للسنة السابقة تُري بياناتها كما كانت.
"""
import base64
import datetime
import os
import pathlib
import sqlite3
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
T = tempfile.mkdtemp(prefix="year_ind_")
os.environ["JADEITE_DATA_DIR"] = T
os.environ["GOLD_ERP_DATA_DIR"] = T
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import config  # noqa: E402
import main  # noqa: E402

from services import login_flow, tenant_db  # noqa: E402

TID = "factory-YI-4444"
tenant_db.set_active_tenant(TID)
for _l, f in main.prepare_steps():
    f()
login_flow.bootstrap_tenant_db()

from PyQt5 import QtWidgets  # noqa: E402

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
from database.database import db  # noqa: E402
from models import entities, line_photos  # noqa: E402
from services import drafts, invoice_share, work_year, year_db  # noqa: E402
from services import manager_web as mwb  # noqa: E402
from services import print_manager as pm  # noqa: E402
from services.fatoora import ledger  # noqa: E402
import ui.tax_purchases_screen as tps  # noqa: E402
import ui.tax_sets_sales as tss  # noqa: E402
import ui.widgets.common as uc  # noqa: E402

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

Y = datetime.date.today().year
NEW = Y + 1
D_OLD = datetime.date.today().isoformat()
MAIN = str(config.DB_PATH)
USER = {"username": "t", "role": "admin"}

with db() as c:
    from services.fatoora import profile as pf
    pf.save(c, {"vat": "399999999900003", "name": "مصنع الاختبار"}, "t")
    CUST = entities.add_entity(c, "عميل السنتين", "customer", username="t")
    SUP = entities.add_entity(c, "مورد السنتين", "supplier", username="t",
                              vat_number="311111111111113")
    work_year.set_year(c, "t", Y)

IMGS = pathlib.Path(tempfile.mkdtemp(prefix="year_ind_img_"))


def make_img(name, color):
    from PIL import Image
    p = IMGS / name
    Image.new("RGB", (80, 60), color).save(p)
    return str(p)


RED, GREEN, BLUE, GREY = (make_img("r.png", (210, 20, 20)),
                          make_img("g.png", (20, 170, 20)),
                          make_img("b.png", (20, 20, 210)),
                          make_img("k.png", (90, 90, 90)))


def thumb(html):
    """أول صورةٍ في ورقة «عرض الصور» (5.12.81)."""
    m = '<div class="gimg"><img src="data:'
    i = html.find(m)
    if i < 0:
        return None
    i = html.find("base64,", i) + len("base64,")
    j = html.find('"', i)
    return html[i:j]


def pics(kind, doc_id):
    return pm.build_body(kind, doc_id)


def dominant(b64):
    """اللون الغالب في المصغّرة — فنعرف صورة أيّ سنةٍ طُبعت."""
    if not b64:
        return None
    from io import BytesIO
    from PIL import Image
    im = Image.open(BytesIO(base64.b64decode(b64))).convert("RGB")
    w, h = im.size
    r, g, b = im.getpixel((w // 2, h // 2))
    return max((("r", r), ("g", g), ("b", b)), key=lambda x: x[1])[0]


def sale(no, photo):
    """فاتورة ضريبية (إدخال يدوي) من شاشة المبيعات الضريبية بسطرٍ بصورة."""
    tab = tss.SetsInvoiceTab(USER)
    tab.reload()
    tab.resize(1300, 800)
    tab.show()
    app.processEvents()
    tab.b_simple.setChecked(True)
    tab.src_mode.set_mode("free")
    app.processEvents()
    tab.customer.setCurrentIndex(tab.customer.findData(CUST))
    tab.e_wo.setText(no)
    tab.e_reg.setValue(5)
    tab.e_rate.setValue(20)
    tab._set_line_photo(line_photos.stage(photo))
    app.processEvents()
    assert tab.add_item(), ERRS
    n0 = len(POSTED)
    tab.post()
    app.processEvents()
    tab.close()
    tab.deleteLater()
    return POSTED[-1][1] if len(POSTED) > n0 else None


def purchase(no, photo):
    tab = tps.PurchaseInvoiceTab(USER)
    tab.reload()
    tab.resize(1300, 800)
    tab.show()
    app.processEvents()
    tab.src_mode.set_mode("vault")
    app.processEvents()
    tab.supplier.setCurrentIndex(tab.supplier.findData(SUP))
    tab.sup_inv.setText(f"S-{no}")
    tab.e_wo.setText(no)
    tab.e_reg.setValue(8)
    tab.e_rate.setValue(20)
    tab._set_line_photo(line_photos.stage(photo))
    app.processEvents()
    assert tab.add_item(), ERRS
    n0 = len(POSTED)
    tab.post()
    app.processEvents()
    tab.close()
    tab.deleteLater()
    return POSTED[-1][1] if len(POSTED) > n0 else None


STORE = (f"https://x/storage/v1/object/public/{invoice_share.BUCKET}/")


# ══ 1) السنة السابقة: مبيعات ومشتريات ضريبية بصورها ══
print("── 1) السنة السابقة")
OLD_SALE = sale("OLD-1", RED)
OLD_PUR = purchase("OLD-P1", BLUE)
check("السابقة: فاتورة مبيعات ومشتريات ضريبية بصورهما",
      OLD_SALE and OLD_PUR and not ERRS, (OLD_SALE, OLD_PUR, ERRS))
with db() as c:
    OLD_NO = c.execute("SELECT invoice_no FROM invoices WHERE id=?",
                       (OLD_SALE,)).fetchone()[0]
    OLD_PNO = c.execute("SELECT doc_no FROM set_purchases WHERE id=?",
                        (OLD_PUR,)).fetchone()[0]
    OLD_SPIC = line_photos.tax_line_photo(c, OLD_SALE, 1)
    OLD_PPIC = line_photos.set_purchase_photo(c, OLD_PUR, 1)
    # فاتورةٌ منشورة برابطٍ للعميل وصورتها في التخزين
    c.execute("UPDATE invoices SET share_url='https://x/i/old', share_token="
              "'tok-old' WHERE id=?", (OLD_SALE,))
    c.execute("INSERT INTO cloud_assets(sha,url,size_bytes) VALUES(?,?,?)",
              ("sha-old", STORE + "sha-old", 10))
    c.execute("INSERT INTO invoice_assets(invoice_id,sha) VALUES(?,?)",
              (OLD_SALE, "sha-old"))
    c.execute("INSERT INTO cloud_assets(sha,url,size_bytes) VALUES(?,?,?)",
              ("sha-free", STORE + "sha-free", 7))
    ledger.ensure_tables(c)
    c.execute(
        "INSERT INTO fatoora_documents(source_table, source_id, doc_no, kind,"
        " subtype, uuid, icv, pih, invoice_hash, qr, xml) VALUES"
        " ('invoices', ?, ?, 'invoice', 'simplified', 'u-old', 1, 'p', 'h',"
        " 'q', 'x')", (OLD_SALE, OLD_NO))
OLD_HTML = pics("tax_line_photos", OLD_SALE)
check("السابقة: «عرض الصور» لفاتورتها بصورتها (الأحمر)",
      dominant(thumb(OLD_HTML)) == "r", dominant(thumb(OLD_HTML)))
OLD_SPIC_BYTES = pathlib.Path(OLD_SPIC).read_bytes()

# ══ 2) بدء السنة الجديدة ══
print("── 2) بدء السنة الجديدة والانتقال إليها")
dst = year_db.start_fresh_year(NEW, "t")
check("السنة الجديدة قاعدةٌ مستقلة", dst.exists() and str(NEW) in str(dst), dst)

# المسوّدة تُسلَّم للكاتب في السابقة، وينتقل البرنامج قبل أن يكتبها
drafts.save("year-ind", "t", {"x": "قديم"})          # مسوّدةٌ قديمة محفوظة
drafts._LOCK.acquire()
try:
    drafts.save_async("year-ind", "t", '{"x": "سابقة"}')
    year_db.activate(NEW)
finally:
    drafts._LOCK.release()
drafts.flush(5.0)
login_flow.bootstrap_tenant_db()
with db() as c:
    work_year.set_year(c, "t", NEW)
check("ورابط المدير انتقل معه", year_db.link_year() == NEW, year_db.link_year())
# 5.12.85: والمستند الضريبي بتاريخ اليوم وحده — فاليوم في السنة الجديدة
from services.fatoora import ledger as _fl  # noqa: E402
_fl.today = lambda: f"{NEW}-01-05"
check("البرنامج على قاعدة السنة الجديدة", str(config.DB_PATH) == str(dst),
      config.DB_PATH)
check("المسوّدة المسلَّمة قبل الانتقال لا تظهر في السنة الجديدة",
      drafts.load("year-ind", "t") == {}, drafts.load("year-ind", "t"))
old_drafts = sqlite3.connect(MAIN + ".drafts")
got = old_drafts.execute("SELECT payload FROM screen_drafts WHERE screen=?",
                         ("year-ind",)).fetchone()
old_drafts.close()
check("وكُتبت في ملف سنتها هي (السابقة)",
      got is not None and "سابقة" in got[0], got)

with db(readonly=True) as c:
    zero = {t: c.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
            for t in ("invoices", "invoice_items", "set_purchases",
                      "set_purchase_lines", "invoice_photos",
                      "journal_entries", "work_orders")}
check("الجديدة: بلا فواتير ولا مشتريات ولا صور أسطر ولا قيود",
      not any(zero.values()), zero)

# ══ 3) العمليات في السنة الجديدة ══
print("── 3) فواتير السنة الجديدة")
ERRS.clear()
NEW_SALE = sale("NEW-1", GREEN)
NEW_PUR = purchase("NEW-P1", GREY)
check("الجديدة: فاتورة مبيعات ومشتريات ضريبية بلا أخطاء",
      NEW_SALE and NEW_PUR and not ERRS, (NEW_SALE, NEW_PUR, ERRS))
check("ومعرّفاتها تبدأ من جديد (كالفاتورة الأولى في السابقة)",
      NEW_SALE == OLD_SALE and NEW_PUR == OLD_PUR,
      (NEW_SALE, OLD_SALE, NEW_PUR, OLD_PUR))
with db(readonly=True) as c:
    NEW_NO = c.execute("SELECT invoice_no FROM invoices WHERE id=?",
                       (NEW_SALE,)).fetchone()[0]
    NEW_PNO = c.execute("SELECT doc_no FROM set_purchases WHERE id=?",
                        (NEW_PUR,)).fetchone()[0]
    NEW_SPIC = line_photos.tax_line_photo(c, NEW_SALE, 1)
    NEW_PPIC = line_photos.set_purchase_photo(c, NEW_PUR, 1)
    edoc = ledger.doc_for(c, "invoices", NEW_SALE)
check("أرقام الفواتير تبدأ من 1 في السنة الجديدة (كأول فاتورةٍ في السابقة)",
      NEW_NO == OLD_NO and NEW_PNO == OLD_PNO
      and NEW_NO.endswith("-00001") and NEW_PNO.endswith("-00001"),
      (OLD_NO, NEW_NO, OLD_PNO, NEW_PNO))
check("صورة سطرها ملفٌّ آخر غير صورة فاتورة السابقة بالمعرّف نفسه",
      NEW_SPIC and NEW_PPIC and str(NEW_SPIC) != str(OLD_SPIC)
      and str(NEW_PPIC) != str(OLD_PPIC), (OLD_SPIC, NEW_SPIC))
check("وصورة السابقة باقيةٌ كما هي",
      pathlib.Path(OLD_SPIC).exists()
      and pathlib.Path(OLD_SPIC).read_bytes() == OLD_SPIC_BYTES
      and pathlib.Path(OLD_PPIC).exists())
NEW_HTML = pics("tax_line_photos", NEW_SALE)
check("«عرض الصور» لفاتورة الجديدة بصورتها هي (الأخضر)",
      dominant(thumb(NEW_HTML)) == "g" and "NEW-1" in NEW_HTML
      and "OLD-1" not in NEW_HTML, dominant(thumb(NEW_HTML)))
check("ومشترياتها بصورتها هي (الرمادي لا الأزرق)",
      dominant(thumb(pics("set_purchase_line_photos", NEW_PUR))) != "b")
check("وفاتورتها المطبوعة بلا عمود «الصورة»",
      ">الصورة<" not in pm.build_body("invoice", NEW_SALE)
      and ">الصورة<" not in pm.build_body("set_purchase", NEW_PUR))
# سنةٌ بُدئت قبل 5.12.81 (نُسخت إليها عدّادات السابقة)
from models import numbering  # noqa: E402
with db() as c:
    _pre = numbering.split_no(NEW_NO)[0]
    c.execute("INSERT OR REPLACE INTO doc_sequences(prefix,last)"
              " VALUES('RV',40)")
    c.execute("UPDATE doc_sequences SET last=150 WHERE prefix=?", (_pre,))
    c.execute("DELETE FROM app_settings WHERE key='numbering_own_year'")
    numbering.migrate(c)
    rv1 = numbering.next_no(c, "RV")
    kept = c.execute("SELECT last FROM doc_sequences WHERE prefix=?",
                     (_pre,)).fetchone()[0]
    numbering.migrate(c)                    # مرةً واحدة لا تتكرّر
    rv2 = numbering.next_no(c, "RV")
check("سنةٌ بُدئت قبل هذا الإصدار: دفترٌ لم يصدر فيه شيء يبدأ من 1",
      rv1 == "RV-00001" and rv2 == "RV-00002", (rv1, rv2))
check("ودفترٌ صدرت فيه مستندات يكمل كما هو", kept == 150, kept)
check("الفاتورة الإلكترونية للسابقة لا تُنسب لفاتورة الجديدة",
      edoc is None, dict(edoc) if edoc else None)
with db(readonly=True) as c:
    arch = c.execute("SELECT archived FROM fatoora_documents WHERE"
                     " uuid='u-old'").fetchone()
check("ومستندها محفوظٌ في الجديدة مؤرشفاً (للسلسلة)",
      arch is not None and arch[0] == 1, arch)

# ══ 4) تبديل السنة يحفظ المسوّدات في سنتها قبل نقل القاعدة ══
print("── 4) تبديل السنة من الشاشة")
from ui import main_window as mwin  # noqa: E402

SEEN = []


class _Win:
    user = {"username": "t"}

    def _release_screens(self):
        SEEN.append(("release", str(config.DB_PATH)))

    def _rebuild_screens(self):
        SEEN.append(("rebuild", str(config.DB_PATH)))

    def _refresh_year_button(self):
        pass


_rb = uc.run_bg
uc.run_bg = lambda fn, *_a, **_k: (True, fn(), None)
try:
    mwin.MainWindow._switch_year(_Win(), Y)
finally:
    uc.run_bg = _rb
rel = [p for k, p in SEEN if k == "release"]
reb = [p for k, p in SEEN if k == "rebuild"]
check("الشاشات تُغلق (فتُحفظ مسوّداتها) وهي على قاعدة سنتها",
      rel and rel[0] == str(dst), SEEN)
check("ثم تُبنى على قاعدة السنة المختارة",
      reb and reb[-1] == MAIN and str(config.DB_PATH) == MAIN, SEEN)

# ══ 5) العودة للسنة السابقة: كما كانت ══
print("── 5) السنة السابقة كما كانت")
with db(readonly=True) as c:
    back_no = c.execute("SELECT invoice_no FROM invoices WHERE id=?",
                        (OLD_SALE,)).fetchone()[0]
    back_pic = line_photos.tax_line_photo(c, OLD_SALE, 1)
    n_inv = c.execute("SELECT COUNT(*) FROM invoices").fetchone()[0]
    old_edoc = ledger.doc_for(c, "invoices", OLD_SALE)
check("فاتورتها برقمها وصورتها، ولم تدخلها فواتير الجديدة",
      back_no == OLD_NO and str(back_pic) == str(OLD_SPIC) and n_inv == 1,
      (back_no, back_pic, n_inv))
check("ومستندها الإلكتروني لها", old_edoc is not None
      and old_edoc["uuid"] == "u-old")
check("و«عرض الصور» لها بصورتها (الأحمر)",
      dominant(thumb(pics("tax_line_photos", OLD_SALE))) == "r")
with db() as c:
    numbering.migrate(c)
    seq_main = c.execute("SELECT COUNT(*) FROM doc_sequences").fetchone()[0]
    nxt = numbering.next_no(c, numbering.split_no(OLD_NO)[0])
check("والقاعدة الرئيسية تكمل أرقامها (لا تُمسّ عدّاداتها)",
      seq_main > 0 and nxt.endswith("-00002"), (seq_main, nxt))
check("ومسوّدتها فيها", drafts.load("year-ind", "t") == {"x": "سابقة"},
      drafts.load("year-ind", "t"))

# ══ 6) الصور المرفوعة: لا تُحذف صورةٌ تستعملها فاتورة سنةٍ أخرى ══
print("── 6) الصور المرفوعة المشتركة بين السنوات")
year_db.activate(NEW)
login_flow.bootstrap_tenant_db()
with db(readonly=True) as c:
    orph = [s for s, _z in invoice_share.orphan_images(c)]
check("الجديدة: صورة فاتورةٍ منشورة في السابقة ليست يتيمة",
      "sha-old" not in orph, orph)
check("وصورةٌ لا تستعملها أي سنة يتيمة", "sha-free" in orph, orph)
# قاعدة سنةٍ أخرى لا تُقرأ ← لا يُعدّ شيءٌ يتيماً (فلا يُحذف)
_rd = year_db.read_other


def _boom(*a, **k):
    if k.get("strict"):
        raise sqlite3.OperationalError("disk I/O error")
    return []


year_db.read_other = _boom
try:
    with db(readonly=True) as c:
        orph2 = invoice_share.orphan_images(c)
finally:
    year_db.read_other = _rd
check("وإن تعذّرت قراءة سنةٍ أخرى لا يُحذف شيء", orph2 == [], orph2)
# الحذف من التخزين يُنسى في كل السنوات
_del, _cfg = invoice_share._delete, invoice_share._cloud_cfg
invoice_share._delete = lambda _u, _k, names: len(names)
invoice_share._cloud_cfg = lambda: ("https://x", "k")
try:
    with db() as c:
        n, _mb = invoice_share.purge_orphan_images(c, "t")
finally:
    invoice_share._delete, invoice_share._cloud_cfg = _del, _cfg
r = sqlite3.connect(MAIN)
left = {s for (s,) in r.execute("SELECT sha FROM cloud_assets")}
r.close()
check("حذف الصورة اليتيمة من التخزين يمحوها من سجلّ السنة السابقة أيضاً",
      n == 1 and "sha-free" not in left and "sha-old" in left, (n, left))

# ══ 7) رابط المدير: صفحةٌ من قبل بدء السنة ══
print("── 7) رابط المدير بعد بدء السنة")
mwb._YV.v = None
msg = mwb._stale_year({"db": "main"}, "api", ["api", "delete"])
check("حذفٌ من صفحةٍ فُتحت في السنة السابقة يُرفض بعد بدء الجديدة",
      msg and "حدّث الصفحة" in msg, msg)
check("وتعديلٌ ودمجٌ كذلك",
      all(mwb._stale_year({"db": "main"}, "api", ["api", op])
          for op in ("edit", "merge")))
check("ومرتجعٌ ضريبي بمعرّف فاتورة",
      mwb._stale_year({"db": "main"}, "tax", ["tax", "post", "tax_sale_ret"]))
check("والصفحة من السنة نفسها تعمل",
      mwb._stale_year({"db": str(NEW)}, "api", ["api", "delete"]) is None)
check("والتسجيل الجديد (بلا معرّف) لا يُرفض",
      mwb._stale_year({"db": "main"}, "tax", ["tax", "post", "tax_sale"]) is None
      and mwb._stale_year({"db": "main"}, "api", ["api", "post"]) is None)
check("وطلبٌ بلا هويةٍ (صفحةٌ قديمة الإصدار) يمرّ كما كان",
      mwb._stale_year({}, "api", ["api", "delete"]) is None)
check("والصفحة تحمل هوية سنتها",
      mwb._db_tag() == str(NEW) and mwb._db_tag(page=False) == str(NEW))

print(f"\n{len(OK)} ✔   {len(BAD)} ✘")
sys.exit(1 if BAD else 0)
