"""مبيعات «عميل» و«محلات» بالوزن · صورة سطر الفاتورة · الطرف المقابل للتوريد
(5.12.52).

    python3 tools/check_sales_photos_weight.py

1) كشف الحساب: مقابل التوريد خزينة التصنيع — لا «ايطالي / نواعم» في كشف
   الذهب المشغول ولا «الذهب المشغول» في كشف الايطالي (الجهة الأخرى أولاً).
2) صورة سطر الفاتورة (لكل مستخدم): بلا موديلٍ ولا رقم تشغيل — تُحفظ مع
   الفاتورة نفسها، وتظهر في الشاشة والفاتورة المطبوعة وصفحة صورها.
   وصورة الموديل تُضاف من شاشة المبيعات إلى «دليل الموديلات».
3) «عميل» و«محلات»: الذهب بالوزن وحده بلا رقم تشغيل («وزن 1»…)، ورقم
   التشغيل كلاماً أو رقماً — بيعاً ومرتجعاً. والمصنع كما كان.
4) «+ جهة» في المبيعات: نوع الجهة أولاً ثم الاسم — فتنضاف تحت نوعها.
"""
import os
import pathlib
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
os.environ["JADEITE_DATA_DIR"] = tempfile.mkdtemp(prefix="sales_pw_")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import main  # noqa: E402

for _l, f in main.prepare_steps():
    f()
from PyQt5 import QtCore, QtGui, QtWidgets  # noqa: E402

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
from database.database import db  # noqa: E402
from models import entities, inventory, journal, line_photos  # noqa: E402
from models import models_catalog as mc  # noqa: E402
from services import plan  # noqa: E402

OK, BAD = [], []


def check(name, cond, info=""):
    (OK if cond else BAD).append(name)
    print(("  ✔ " if cond else "  ✘ ") + name + ("" if cond else f"  [{info}]"))


def png(path, color="#c8a040", size=(120, 90)):
    img = QtGui.QImage(size[0], size[1], QtGui.QImage.Format_RGB32)
    img.fill(QtGui.QColor(color))
    img.save(str(path), "PNG")
    return str(path)


T = pathlib.Path(os.environ["JADEITE_DATA_DIR"])
IMG1 = png(T / "line1.png", "#7fb3d5")
IMG2 = png(T / "model.png", "#d98880")

print("── 1) مقابل التوريد في الكشف: خزينة التصنيع")
with db() as conn:
    inventory.create_work_orders_batch(conn, [
        {"wo_no": "700", "model_no": "M1", "gold": 10, "small_stones": 0,
         "big_stones": 0, "wage_per_gram": 10},
        {"wo_no": "0010", "gold": 5, "small_stones": 0, "big_stones": 0,
         "wage_per_gram": 5}], "2026-11-01", "t")
    acc = {r["code"]: r["id"] for r in conn.execute(
        "SELECT id, code FROM accounts WHERE code IN ('1100','1200','1210')")}
    who = {code: [r["name"] for r in journal.statement(conn, acc[code])
                  if r["src"] == "work_orders"]
           for code in ("1200", "1210")}
check("كشف الذهب المشغول: التوريد مقابل خزينة التصنيع",
      who["1200"] and all("خزينة التصنيع" in n for n in who["1200"]),
      who["1200"])
check("كشف الايطالي / النواعم: التوريد مقابل خزينة التصنيع",
      who["1210"] and all("خزينة التصنيع" in n for n in who["1210"]),
      who["1210"])

print("── 2) صورة سطر الفاتورة — نموذج البيانات")
with db() as conn:
    tbl = conn.execute("SELECT 1 FROM sqlite_master WHERE type='table'"
                       " AND name='invoice_photos'").fetchone()
check("جدول صور الأسطر من الترقية نفسها", tbl is not None)
staged = line_photos.stage(IMG1)
check("الصورة المختارة تُنسخ فوراً إلى «انتظار الحفظ»",
      pathlib.Path(staged).is_file()
      and pathlib.Path(staged).parent.name == "pending")
try:
    line_photos.stage(str(T / "x.txt"))
    _bad = ""
except ValueError as e:
    _bad = str(e)
check("ملفٌ غير موجود أو بصيغةٍ أخرى: رسالة مفهومة",
      "غير موجود" in _bad or "صيغة" in _bad, _bad)

print("── 3) «محلات»: بالوزن بلا رقم تشغيل · ورقم تشغيلٍ كلاماً")
import services.invoice_share as _ish  # noqa: E402

_ish.ensure_published = lambda *a, **k: None
import ui.sales_screen as ss  # noqa: E402

ss.confirm_post = lambda *a, **k: True
MSGS = []                       # رسائل الشاشة تُسجَّل ولا تنتظر نقرة
ss.err = lambda parent, e, *a, **k: MSGS.append(("err", str(e)))
ss.info = lambda parent, t, *a, **k: MSGS.append(("info", str(t)))
ss.ask = lambda *a, **k: True
ss.posted = lambda *a, **k: MSGS.append(("posted", ""))
USER = {"id": 1, "username": "admin", "full_name": "م", "role": "admin",
        "role_local": "accountant"}
with db() as conn:
    SHOP_C = entities.add_entity(conn, "زبون المحل", "customer",
                                 username="t")
    SHOP_C = SHOP_C if isinstance(SHOP_C, int) else SHOP_C["id"]

plan.set_current(None)
scr_f = ss.SalesScreen(USER)
scr_f.refresh()
check("المصنع: لا بيع بالوزن بلا رقم (كما كان)",
      not plan.free_sets() and "اختياري" not in scr_f.barcode.placeholderText())
scr_f.line_reg.setValue(5)
scr_f.add_item()
check("المصنع: سطرٌ بلا رقم تشغيل لا يُضاف", scr_f.items == [],
      len(scr_f.items))

plan.set_current({"type": "shop"})
check("«محلات» يبيع بالوزن مباشرةً (free_sets)", plan.free_sets())
scr = ss.SalesScreen(USER)
scr.refresh()
check("خانة رقم التشغيل تقول إنه اختياري", "اختياري" in
      scr.barcode.placeholderText(), scr.barcode.placeholderText())
scr.customer.setCurrentIndex(scr.customer.findData(SHOP_C))
scr.kind.setCurrentIndex(scr.kind.findData("sale"))


def add_line(no="", reg=0.0, wage=0.0, photo=None, gold=0.0):
    scr._clear_entry()
    scr.barcode.setText(no)
    scr.line_reg.setValue(reg)
    scr.line_gold.setValue(gold)
    scr.line_wage.setValue(wage)
    if photo:
        scr._line_photo = photo
    return scr.add_item()


def n_weight_cards(deleted=False):
    with db() as conn:
        return conn.execute(
            "SELECT COUNT(*) FROM work_orders WHERE work_order_no LIKE '⚖%'"
            + ("" if deleted else " AND is_deleted=0")).fetchone()[0]


def bal(code):
    from services.accounting_engine import account_balance
    with db() as conn:
        aid = conn.execute("SELECT id FROM accounts WHERE code=?",
                           (code,)).fetchone()[0]
        return round(float(account_balance(conn, aid)[0] or 0), 3)


WO_COL = ss.SalesScreen.COLS.index("رقم التشغيل")
g1200, g3900 = bal("1200"), bal("3900")
add_line("", 0, 10, photo=staged, gold=100)        # طلب المستخدم: الذهب فقط
add_line("", 3.25, 10)
add_line("خاتم أ", 2.5, 10)
add_line("", 7, 10)
scr.remove_item(3)                                 # سطرٌ بالوزن يُحذف قبل الترحيل
nos = [scr.items_table.item(r, WO_COL).text() for r in range(len(scr.items))]
check("الذهب وحده (100 في خانة الذهب): يُضاف سطراً بوزنه 100",
      round(scr.items[0]["weight"], 2) == 100.0, scr.items[0]["weight"])
check("لا رقم تشغيل يظهر لسطر الوزن — «بالوزن» في خانته",
      nos[:2] == ["بالوزن", "بالوزن"] and not any("⚖" in x or "وزن " in x
                                                   for x in nos), nos)
check("ورقم التشغيل كلاماً يُقبل كما كُتب", nos[2:] == ["خاتم أ"], nos)
check("وأوزانها كما كُتبت", [round(i["weight"], 2) for i in scr.items]
      == [100.0, 3.25, 2.5], [i["weight"] for i in scr.items])
check("لا يُكتب في الدفتر شيءٌ قبل الترحيل (ولا أثر للسطر المحذوف)",
      n_weight_cards(deleted=True) == 0, n_weight_cards(deleted=True))
tot_txt = scr.items_table.item(len(scr.items), WO_COL).text()
check("سطر الإجمالي يعدّ الوزن وحده: «1 طقم + 2 بالوزن»",
      tot_txt == "1 طقم + 2 بالوزن", tot_txt)
check("وصورة السطر الأول معه في السلة", scr.items[0].get("photo") == staged)
# المسوّدة تحفظ سطر الوزن وتعيده كما هو (بلا بطاقة)
_d = scr.draft_state()
_s2 = ss.SalesScreen(USER)
_s2.refresh()
_s2.apply_draft(_d)
check("المسوّدة: سطر الوزن يعود بوزنه بلا رقم",
      [round(i["weight"], 2) for i in _s2.items] == [100.0, 3.25, 2.5]
      and _s2._is_weight_item(_s2.items[0])
      and _s2.items[0]["wo"]["id"] is None,
      [(i["weight"], i["wo"]["id"]) for i in _s2.items])
scr._fill_pics()
pic0 = scr.items_table.item(0, scr.C_PIC)
pic1 = scr.items_table.item(1, scr.C_PIC)
check("الجدول: صورة السطر في عمودها، و«➕» لسطرٍ بلا صورة",
      pic0 is not None and not pic0.icon().isNull()
      and pic1 is not None and pic1.text() == "➕",
      (pic0 and pic0.icon().isNull(), pic1 and pic1.text()))
scr.save()
with db() as conn:
    inv = conn.execute("SELECT * FROM invoices WHERE customer_id=? AND"
                       " kind='sale' AND is_deleted=0 ORDER BY id DESC",
                       (SHOP_C,)).fetchone()
    n_items = conn.execute("SELECT COUNT(*) FROM invoice_items WHERE"
                           " invoice_id=?", (inv["id"],)).fetchone()[0] \
        if inv else 0
    ph = line_photos.for_invoice(conn, inv["id"]) if inv else {}
    w1 = inventory.get_wo_by_no(conn, "⚖1")
check("الفاتورة رُحِّلت بأسطرها الثلاثة", inv is not None and n_items == 3,
      (n_items, MSGS))
check("الوزن على العميل = مجموع الأسطر (105.75)",
      inv is not None and abs(float(inv["total_weight"]) - 105.75) < 0.01,
      inv and inv["total_weight"])
check("بطاقتا الوزن الداخليتان أُنشئتا مع الترحيل وحده (اثنتان)",
      n_weight_cards() == 2 and w1 is not None, n_weight_cards())
# 5.12.100: «محلات» — الخزنة بالأرقام: ما يُباع يخرج منها وحده (بلا رصيدٍ
# افتتاحي يسبقه) — 100 + 3.25 + 2.5
check("الذهب المشغول بعد البيع −105.75 (الخزنة بالأرقام) · بلا 3900",
      abs(bal("1200") - (g1200 - 105.75)) < 0.001 and bal("3900") == g3900,
      (g1200, bal("1200"), g3900, bal("3900")))
check("وصورة السطر محفوظةٌ للفاتورة نفسها",
      w1 is not None and w1["id"] in ph and ph[w1["id"]].is_file(), ph)
check("وانتهى انتظارها (لا نسخةٌ باقية في «انتظار الحفظ»)",
      not pathlib.Path(staged).exists())

with db() as conn:
    lines = _ish.model_lines(conn, inv["id"])
check("صفحة صور الفاتورة: السطر بصورته باسم «بالوزن» لا برقم",
      any(x["model"] == "بالوزن" and x["path"] for x in lines)
      and not any("⚖" in str(x["model"]) for x in lines), lines)
from services import print_manager as pm  # noqa: E402

html = pm.build_html("invoice", inv["id"])
check("الفاتورة المطبوعة: صورة السطر في خانته",
      html.count("data:image/png;base64") >= 1)
check("الفاتورة المطبوعة: «بالوزن» ولا رقم تشغيل للوزن",
      "بالوزن" in html and "⚖" not in html)
# 5.12.56: البيان في مربع البيانات تحت «الوقت» — يلتفّ بطوله، ومُؤمَّن
_LONG = ("بيانٌ طويل: يُسلَّم الطقم بعد تلميعه وتعديل مقاسه، والدفعة الثانية"
         " من الأجور نهاية الشهر <حسب الاتفاق>")
for _d, _al in (("تسليم يدوي", "center"), (_LONG, "right")):
    with db() as conn:
        conn.execute("UPDATE invoices SET description=? WHERE id=?",
                     (_d, inv["id"]))
    _h = pm.build_html("invoice", inv["id"])
    _shown_d = _d.replace("<", "&lt;").replace(">", "&gt;")
    check(f"البيان ({'قصير' if _al == 'center' else 'طويل'}): في المربع تحت"
          " الوقت، لا «ملاحظات» أسفل الورقة",
          _shown_d in _h and "ملاحظات:" not in _h
          and _h.index("الوقت") < _h.index("البيان") < _h.index(_shown_d)
          < _h.index("اسم العميل") and f'align="{_al}"' in _h,
          (_shown_d in _h, "ملاحظات:" in _h))
check("ونصّه مُؤمَّن (لا وسوم من البيان)", "<حسب" not in _h)
with db() as conn:
    conn.execute("UPDATE invoices SET description='' WHERE id=?", (inv["id"],))
check("وبلا بيان: لا صفّ له", "البيان" not in pm.build_html("invoice",
                                                          inv["id"]))
from services import manager_web as _mw  # noqa: E402

check("رابط المدير (تعديل الفاتورة): «بالوزن» للعرض والمفتاح للحفظ",
      _mw._inv_shown("⚖1") == "بالوزن" and _mw._inv_shown("خاتم أ")
      == "خاتم أ")

scr2 = ss.SalesScreen(USER)
scr2.refresh()
scr2.load_invoice(inv["id"])
check("فتح الفاتورة للتعديل يُعيد صورة سطرها",
      any(i.get("photo") for i in scr2.items),
      [i.get("photo") for i in scr2.items])
nos2 = [scr2.items_table.item(r, WO_COL).text()
        for r in range(len(scr2.items))]
check("وفي التعديل «بالوزن» كذلك", nos2.count("بالوزن") == 2, nos2)

print("── 3ب) تعديل فاتورةٍ فيها أسطر بالوزن")
# وزن السطر الثاني 3.25 ← 4 : يصير سطراً جديداً وتُطوى بطاقته القديمة
r2 = [n for n, i in enumerate(scr2.items) if scr2._is_weight_item(i)][1]
old_id = scr2.items[r2]["wo"]["id"]
scr2._edit_weight_item(scr2.items[r2], scr2.items[r2]["karat"],
                       scr2.items[r2]["karat"], 4.0,
                       scr2.items[r2]["weight"], 10.0,
                       {"gold": 3.25, "small": 0.0, "big": 0.0}, 0.0, "")
check("تغيير وزن سطرٍ محفوظ: يصير سطراً بالوزن جديداً (4)",
      scr2.items[r2]["wo"]["id"] is None
      and round(scr2.items[r2]["weight"], 2) == 4.0,
      (scr2.items[r2]["wo"]["id"], scr2.items[r2]["weight"]))
scr2.save()
with db() as conn:
    old = conn.execute("SELECT is_deleted FROM work_orders WHERE id=?",
                       (old_id,)).fetchone()
    inv_b = conn.execute("SELECT * FROM invoices WHERE id=?",
                         (inv["id"],)).fetchone()
check("والبطاقة القديمة طُويت (لا ذهب مخفي باقٍ)",
      old is not None and old["is_deleted"] == 1, old and dict(old))
check("والفاتورة في مكانها بوزنها الجديد (106.5)",
      abs(float(inv_b["total_weight"]) - 106.5) < 0.01,
      inv_b["total_weight"])
check("والذهب المشغول بعد التعديل −106.5 (الوزن الجديد وحده)",
      abs(bal("1200") - (g1200 - 106.5)) < 0.001, (g1200, bal("1200")))
scr3 = ss.SalesScreen(USER)
scr3.refresh()
scr3.load_invoice(inv["id"])
rw = [n for n, i in enumerate(scr3.items) if scr3._is_weight_item(i)]
gone_id = scr3.items[rw[-1]]["wo"]["id"]
scr3.remove_item(rw[-1])
scr3.save()
with db() as conn:
    gone = conn.execute("SELECT is_deleted FROM work_orders WHERE id=?",
                        (gone_id,)).fetchone()
check("حذف سطرٍ بالوزن من فاتورةٍ محفوظة: بطاقته تُطوى",
      gone is not None and gone["is_deleted"] == 1)
check("والذهب المشغول بعد حذف السطر (4) −102.5",
      abs(bal("1200") - (g1200 - 102.5)) < 0.001, (g1200, bal("1200")))

print("── 4) مرتجعٌ بالوزن وحده («محلات»)")
scr.kind.setCurrentIndex(scr.kind.findData("sale_return"))
scr.customer.setCurrentIndex(scr.customer.findData(SHOP_C))
scr.items = []
before = n_weight_cards()
add_line("", 1.5, 10)
check("مرتجعٌ بلا رقم: «بالوزن» ولا بطاقة قبل الترحيل",
      scr.items_table.item(0, WO_COL).text() == "بالوزن"
      and n_weight_cards() == before)
scr.save()
with db() as conn:
    r_inv = conn.execute("SELECT * FROM invoices WHERE customer_id=? AND"
                         " kind='sale_return' AND is_deleted=0",
                         (SHOP_C,)).fetchone()
check("والمرتجع رُحِّل — وذهبه دخل الخزنة فعلاً (+1.5)",
      r_inv is not None and abs(float(r_inv["total_weight"]) - 1.5) < 0.01
      and abs(bal("1200") - (g1200 - 102.5 + 1.5)) < 0.001,
      (r_inv and r_inv["total_weight"], g1200, bal("1200")))

print("── 4ب) حذف فاتورةٍ فيها أسطر بالوزن")
from models import doc_delete  # noqa: E402

with db() as conn:
    eid = conn.execute("SELECT entry_id FROM invoices WHERE id=?",
                       (inv["id"],)).fetchone()[0]
    wids = [r[0] for r in conn.execute(
        "SELECT work_order_id FROM invoice_items WHERE invoice_id=?",
        (inv["id"],))]
try:
    with db() as conn:
        doc_delete.delete(conn, eid, "admin")
    _del = ""
except Exception as e:                           # noqa: BLE001
    _del = str(e)
with db() as conn:
    left = conn.execute(
        "SELECT COUNT(*) FROM work_orders WHERE is_deleted=0 AND"
        f" work_order_no LIKE '⚖%' AND id IN ({','.join('?' * len(wids))})",
        wids).fetchone()[0]
check("حذف الفاتورة يطوي بطاقات أسطرها بالوزن",
      not _del and left == 0, (_del, left))
check("ويبقى في الخزنة ما دخل بالمرتجع (1.5) — والمحذوف عاد كأنه لم يُبع",
      abs(bal("1200") - (g1200 + 1.5)) < 0.001 and bal("3900") == g3900,
      (g1200, bal("1200")))

print("── 4ج) ترقية أسطر 5.12.52 («وزن N» الظاهرة)")
with db() as conn:
    inventory.create_direct_stock(conn, "وزن 9", 2, 0, 0, None, 0,
                                  "2026-12-16", "t")
    inventory.create_direct_stock(conn, "وزن خاص", 2, 0, 0, None, 0,
                                  "2026-12-16", "t")
    n_mig = inventory.migrate_weight_labels(conn)
    still = inventory.get_wo_by_no(conn, "وزن 9")
    typed = inventory.get_wo_by_no(conn, "وزن خاص")
check("«وزن 9» تصير مفتاحاً داخلياً لا يُعرض — و«وزن خاص» لا تُمسّ",
      n_mig == 1 and still is None and typed is not None, n_mig)

print("── 5) صورة الموديل تُضاف من شاشة المبيعات إلى الدليل")
from ui.widgets import common as cm  # noqa: E402

cm.ask = lambda *a, **k: True
cm.pick_image_file = lambda *a, **k: IMG2
cm.show_model_image = lambda *a, **k: True
mc.enhance_image = lambda *a, **k: "كما هي"
check("موديلٌ بلا صورة قبلها", mc.image_path("MX9") is None)
added = cm.view_or_add_model_image(None, "MX9", "admin")
check("تُضاف بنقرة الصورة — وتُحفظ في دليل الموديلات",
      added and mc.image_path("MX9") is not None)

print("── 6) «+ جهة»: نوع الجهة أولاً ثم الاسم")
from ui import tax_sales_screen as tss  # noqa: E402

check("الزرّ «+ جهة» وتلميحه يذكر النوع",
      "نوع" in [b for b in scr.findChildren(QtWidgets.QPushButton)
                if b.text() == "+ جهة"][0].toolTip())


tss.err = lambda parent, e, *a, **k: MSGS.append(("tss-err", str(e)))
PICK = {}


def _exec(self):
    self.name.setText(PICK["name"])
    self.vat.setText(PICK.get("vat", ""))
    self.type.setCurrentIndex(self.type.findData(PICK["type"]))
    self.save()
    return (QtWidgets.QDialog.Accepted if self.customer_id
            else QtWidgets.QDialog.Rejected)


def _added(name):
    with db() as conn:
        return conn.execute("SELECT * FROM entities WHERE name=?",
                            (name,)).fetchone()


tss.NewCustomerDialog.exec_ = _exec
PICK.update(name="مورد الذهب الجديد", type="supplier", vat="")
scr.new_customer()
check("المورد بلا رقمٍ ضريبي: يُطلب رقمه ولا يُضاف",
      _added("مورد الذهب الجديد") is None
      and any(m[0] == "tss-err" and "الرقم الضريبي" in m[1] for m in MSGS),
      MSGS)
MSGS.clear()
PICK.update(vat="300000000000003")
scr.new_customer()
e = _added("مورد الذهب الجديد")
check("تنضاف تحت النوع المختار (مورد)",
      e is not None and e["entity_type"] == "supplier",
      e and e["entity_type"])
check("وتُختار في الفاتورة مباشرةً",
      e is not None and scr.customer.currentData() == e["id"])

from models import entity_types  # noqa: E402

with db() as conn:
    new_t = entity_types.create(conn, "محلات الجملة", "محل جملة",
                                username="admin")
PICK.update(name="محل الندى", type=new_t, vat="")
scr.new_customer()
e2 = _added("محل الندى")
check("ونوعٌ جديد أنشأه المستخدم: تنضاف تحته",
      e2 is not None and e2["entity_type"] == new_t,
      (new_t, e2 and e2["entity_type"]))
check("وتُختار في الفاتورة مباشرةً (النوع الجديد)",
      e2 is not None and scr.customer.currentData() == e2["id"],
      scr.customer.currentData())
plan.set_current(None)

check("ولا رسالة خطأ ظهرت في الطريق", not [m for m in MSGS
                                         if m[0] == "err"], MSGS)
print(f"\nالنتيجة: {len(OK)} ✔   {len(BAD)} ✘")
sys.exit(1 if BAD else 0)
