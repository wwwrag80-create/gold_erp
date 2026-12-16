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


def add_line(no="", reg=0.0, wage=0.0, photo=None):
    scr._clear_entry()
    scr.barcode.setText(no)
    scr.line_reg.setValue(reg)
    scr.line_wage.setValue(wage)
    if photo:
        scr._line_photo = photo
    return scr.add_item()


add_line("", 5.0, 10, photo=staged)
add_line("", 3.25, 10)
add_line("خاتم أ", 2.5, 10)
nos = [i["wo"]["work_order_no"] for i in scr.items]
check("بالوزن وحده: «وزن 1» ثم «وزن 2» — رقمٌ تلقائي لا يتكرّر",
      nos[:2] == ["وزن 1", "وزن 2"], nos)
check("ورقم التشغيل كلاماً يُقبل كما كُتب", nos[2:] == ["خاتم أ"], nos)
check("وأوزانها كما كُتبت", [round(i["weight"], 2) for i in scr.items]
      == [5.0, 3.25, 2.5], [i["weight"] for i in scr.items])
check("وصورة السطر الأول معه في السلة", scr.items[0].get("photo") == staged)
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
    w1 = inventory.get_wo_by_no(conn, "وزن 1")
check("الفاتورة رُحِّلت بأسطرها الثلاثة", inv is not None and n_items == 3,
      n_items)
check("الوزن على العميل = مجموع الأسطر",
      inv is not None and abs(float(inv["total_weight"]) - 10.75) < 0.01,
      inv and inv["total_weight"])
check("وصورة السطر محفوظةٌ للفاتورة نفسها",
      w1 is not None and w1["id"] in ph and ph[w1["id"]].is_file(), ph)
check("وانتهى انتظارها (لا نسخةٌ باقية في «انتظار الحفظ»)",
      not pathlib.Path(staged).exists())

with db() as conn:
    lines = _ish.model_lines(conn, inv["id"])
check("صفحة صور الفاتورة: السطر بصورته باسم رقمه",
      any(x["model"] == "وزن 1" and x["path"] for x in lines), lines)
from services import print_manager as pm  # noqa: E402

html = pm.build_html("invoice", inv["id"])
check("الفاتورة المطبوعة: صورة السطر في خانته",
      html.count("data:image/png;base64") >= 1)

scr2 = ss.SalesScreen(USER)
scr2.refresh()
scr2.load_invoice(inv["id"])
check("فتح الفاتورة للتعديل يُعيد صورة سطرها",
      any(i.get("photo") for i in scr2.items),
      [i.get("photo") for i in scr2.items])

print("── 4) مرتجعٌ بالوزن وحده («محلات»)")
scr.kind.setCurrentIndex(scr.kind.findData("sale_return"))
scr.customer.setCurrentIndex(scr.customer.findData(SHOP_C))
scr.items = []
add_line("", 1.5, 10)
check("مرتجعٌ بلا رقم: «وزن 3» برقمٍ تلقائي",
      [i["wo"]["work_order_no"] for i in scr.items] == ["وزن 3"],
      [i["wo"]["work_order_no"] for i in scr.items])
scr.save()
with db() as conn:
    r_inv = conn.execute("SELECT * FROM invoices WHERE customer_id=? AND"
                         " kind='sale_return' AND is_deleted=0",
                         (SHOP_C,)).fetchone()
check("والمرتجع رُحِّل", r_inv is not None
      and abs(float(r_inv["total_weight"]) - 1.5) < 0.01)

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
