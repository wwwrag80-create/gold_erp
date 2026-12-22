"""كل رقم تشغيلٍ يُحفظ موديله بين كل السنوات، وللموديل اسمٌ واحد (5.12.89).

    python3 tools/check_saved_models.py

طلب صاحب النظام: «في الأرصدة الافتتاحية للسنة الجديدة، لما أسوي رقم تشغيل
وأرحّله يذهب إلى موديله في دليل الموديلات — كل رقم تشغيلٍ يُحفظ موديله بين كل
السنوات»، وجدول الربحية: «رقم الموديل · العدد بلا تكرار · المباع كم في الخارج
· المخزون الموجود حالياً».
"""
import datetime
import os
import pathlib
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
T = tempfile.mkdtemp(prefix="saved_models_")
os.environ["JADEITE_DATA_DIR"] = T
os.environ["GOLD_ERP_DATA_DIR"] = T
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import main  # noqa: E402
from PyQt5 import QtGui, QtWidgets  # noqa: E402

from database.database import db  # noqa: E402
from models import inventory as inv, invoices, stocktake  # noqa: E402
from models import model_profit as mp, models_catalog as mc  # noqa: E402
from models import opening_stock as ops, stock_aging as sa  # noqa: E402
from models.entities import add_entity  # noqa: E402
from services import login_flow, tenant_db, work_year, year_db  # noqa: E402

OK, BAD = [], []


def check(name, cond, info=""):
    (OK if cond else BAD).append(name)
    print(("  ✔ " if cond else "  ✘ ") + name + ("" if cond else f"  [{info}]"))


tenant_db.set_active_tenant("factory-R-7777")
for _l, f in main.prepare_steps():
    f()
login_flow.bootstrap_tenant_db()
app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
Y = datetime.date.today().year - 2
canon = mc.canon_model
ME = "محل النور"


def ln(no, model, gold):
    return {"wo_no": no, "model_no": model, "gold": gold, "small_stones": 0,
            "big_stones": 0, "wage_per_gram": 5}


def wid(c, no):
    return inv.get_wo_by_no(c, no)["id"]


def model_of(no):
    with db(readonly=True) as c:
        return c.execute("SELECT model_no FROM work_orders WHERE"
                         " work_order_no=? AND is_deleted=0", (no,)
                         ).fetchone()[0]


def open_(rows, day):
    with db() as c:
        ops.post(c, [], [dict(ln(no, m, g), discount_rate=.5)
                         for no, m, g in rows], day, "t")


def new_year(y):
    year_db.start_fresh_year(y, "t")
    year_db.activate(y)
    login_flow.bootstrap_tenant_db()
    with db() as c:
        work_year.set_year(c, "t", y)
        c.execute("DELETE FROM app_settings WHERE key LIKE 'desk_guard%'")


def guide():
    """{الرقم: (الموديل، في الخزنة؟، التاريخ)} كما في دليل الموديلات."""
    with db(readonly=True) as c:
        F = mc.full_catalog(c)
    return {i["wo"]: (m, k == "in_stock", i["date"]) for m, g in F.items()
            for k in ("in_stock", "sold") for i in g[k]}


print("── 1) الموديل محفوظٌ بين السنوات كلها")
with db() as c:
    who = add_entity(c, ME, "customer", username="t")
    inv.create_work_orders_batch(c, [
        ln("1", "K7", 10), ln("2", "K7", 12), ln("3", "k7", 9),
        ln("4", "Z", 20), ln("5", "Z", 21), ln("6", "Z", 22),
        ln("7", "Q", 30)], f"{Y}-02-01", "t")
    invoices.create_sale(c, who, [{"work_order_id": wid(c, "1")}],
                         f"{Y}-03-01", "t", apply_vat=False)
    invoices.create_sale_return(c, who, [{"work_order_id": wid(c, "1")}],
                                f"{Y}-04-01", "t", apply_vat=False)
    invoices.create_sale(c, who, [{"work_order_id": wid(c, "7")}],
                         f"{Y}-05-01", "t", apply_vat=False)
img = QtGui.QImage(50, 50, QtGui.QImage.Format_RGB32)
img.fill(QtGui.QColor("#c08020"))
pic = pathlib.Path(T) / "k.png"
img.save(str(pic))
mc.set_image("K7", pic)
G = guide()
check("تاريخ الطقم في الدليل من آخر دخولٍ له (مرتجعه) لا من توريده",
      G["1"] == ("K7", True, f"{Y}-04-01"), G["1"])
check("و«K7» و«k7» موديلٌ واحد باسمٍ واحد وصورةٍ واحدة",
      G["3"][0] == "K7" and mc.image_path("k7") == mc.image_path("K7")
      and mc.image_path("k7") is not None, G["3"])
from services import print_manager as pm  # noqa: E402
html = pm.build_body("models_catalog", 0, expanded=["K7"])
check("وورقة الدليل تكتب «آخر دخول» بتاريخه",
      "آخر دخول" in html and f"{Y}-04-01" in html)

new_year(Y + 1)
open_([("1", "", 10), ("4", "", 20)], f"{Y + 1}-01-01")
G = guide()
check("رحّلته رصيداً افتتاحياً بلا موديل: ذهب إلى موديله في الدليل",
      model_of("1") == "K7" and G["1"][0] == "K7" and G["4"][0] == "Z", G)
check("وبعمره من آخر دخولٍ فعليّ — لا من يوم الرصيد الافتتاحي",
      G["1"][2] == f"{Y}-04-01", G["1"])
from ui.production_screen import ProductionScreen  # noqa: E402
ps = ProductionScreen({"username": "t", "role": "admin"})
ps.wo_no.setText("2")
ps.model_no.setCurrentText("")
ps.wo_no.editingFinished.emit()
check("وشاشة التوريد تُظهر موديل الرقم المحفوظ من نفسها",
      ps.model_no.currentText() == "K7", ps.model_no.currentText())
ps.model_no.setCurrentText("غيره")
ps.wo_no.editingFinished.emit()
check("ولا تمسّ موديلاً كتبه المستخدم", ps.model_no.currentText() == "غيره")

print("── 2) ما رُحّل قبل هذا التحديث بلا موديل يعود إلى موديله — مرةً واحدة")
with db() as c:
    c.execute("UPDATE work_orders SET model_no=NULL WHERE work_order_no='1'")
    c.execute("DELETE FROM app_settings WHERE key='saved_models_filled'")
login_flow.bootstrap_tenant_db()
check("عاد عند الدخول", model_of("1") == "K7", model_of("1"))
with db() as c:
    mc.assign_model(c, wid(c, "1"), "", "t")
login_flow.bootstrap_tenant_db()
check("وما أفرغه المستخدم بعدها يبقى كما أراد", not model_of("1"),
      model_of("1"))
with db() as c:
    mc.assign_model(c, wid(c, "1"), "K7", "t")

print("── 3) طقمٌ حُذف أو صُحّح رقمه في السنة الجديدة")
with db() as c:
    inv.adjust_or_delete_wo(c, wid(c, "4"), "t", delete=True,
                            adjust_date=f"{Y + 1}-02-01")
G = guide()
with db(readonly=True) as c:
    ages = {x["wo_no"] for m in sa.report(c)["in_models"] for x in m["rows"]}
check("المحذوف بعد ترحيله لا يعود من سجل السنة السابقة",
      "4" not in G and "4" not in ages, G.get("4"))
open_([("5", "", 21), ("6", "", 22)], f"{Y + 1}-02-02")
with db() as c:
    inv.rename_work_order(c, wid(c, "5"), "55", "t")
G = guide()
check("والمصحَّح رقمه قطعةٌ واحدة برقمه الجديد وعمره وموديله",
      "5" not in G and G["55"] == ("Z", True, f"{Y}-02-01"), G.get("55"))
with db() as c:
    inv.delete_supply_item(c, wid(c, "6"), "t")
G = guide()
check("وما أُلغي سطره من الرصيد الافتتاحي يعود كما كان قبل ترحيله",
      G["6"] == ("Z", True, f"{Y}-02-01"), G.get("6"))
open_([("6", "", 22)], f"{Y + 1}-02-03")
check("ثم يُرحَّل ثانيةً بموديله", model_of("6") == "Z")
open_([("901", "Z", 8), ("902", "Z", 9)], f"{Y + 1}-02-04")
with db() as c:
    inv.adjust_or_delete_wo(c, wid(c, "901"), "t", delete=True,
                            adjust_date=f"{Y + 1}-02-05")
    was = c.execute("SELECT SUM(registered_weight) FROM work_orders WHERE"
                    " is_deleted=0 AND status='in_stock'").fetchone()[0]
try:
    with db() as c:
        inv.delete_supply_item(c, wid(c, "902"), "t")
        now = c.execute("SELECT SUM(registered_weight) FROM work_orders WHERE"
                        " is_deleted=0 AND status='in_stock'").fetchone()[0]
    gone = round(was - now, 3)
except Exception as e:                           # noqa: BLE001
    gone = str(e)[:200]
check("وحذف سطرٍ من دفعةٍ حُذف أخوه بتسوية يتمّ — والحساب مطابقٌ للخزنة",
      gone == 9 and "902" not in guide() and "901" not in guide(), gone)
with db(readonly=True) as c:
    P = {canon(r["model"]): (r["pieces"], r["outside"], r["count"])
         for r in mp.by_stock(c) if not r["by_weight"]}
check("والربحية: العدد بلا تكرار = المباع في الخارج + المخزون",
      P == {"k7": (3, 0, 3), "z": (2, 0, 2), "q": (1, 1, 0)}, P)

print("── 4) إعادة التسمية تشمل كل كتابات الموديل ودفعات توريده")
with db() as c:
    inv.create_work_orders_batch(c, [
        ln("8", "k7", 5), ln("9", " K7 ", 6), ln("10", "K7", 7)],
        f"{Y + 1}-03-01", "t")
    r = mc.rename_model(c, "K7", "K8", "t")
G = guide()
check("«K7» و«k7» و« K7 » صارت كلها K8 — وما في السنة السابقة معها",
      {G[n][0] for n in ("1", "2", "3", "8", "9", "10")} == {"K8"}
      and r["count"] == 6, (r, G))
check("والصورة انتقلت معه", mc.image_path("K8") is not None
      and mc.image_path("K7") is None)
with db() as c:
    inv.edit_supply_item(c, wid(c, "9"), 6.5, 0, 0, "t")
    inv.delete_supply_item(c, wid(c, "10"), "t")
check("وتعديل طقمٍ من الدفعة أو حذفه لا يُرجع إخوته إلى الاسم القديم",
      {model_of("8"), model_of("9")} == {"K8"}, (model_of("8"), model_of("9")))

print("── 5) سنةٌ ثالثة: الموديل من أي سنةٍ سابقة وباسمه الحالي")
new_year(Y + 2)
open_([("1", "", 10), ("2", "", 12), ("55", "", 21)], f"{Y + 2}-01-01")
check("رقمٌ لم يُرحَّل في السنة الثانية يأتي موديله من الأولى باسمه الجديد",
      (model_of("1"), model_of("2"), model_of("55")) == ("K8", "K8", "Z"),
      (model_of("1"), model_of("2"), model_of("55")))
with db() as c:
    inv.create_return_stub(c, "7", 30, 0, 0, .5, 5, "t")
check("ومرتجعُ ما بِيع قبل سنتين يأتي بموديله", model_of("7") == "Q",
      model_of("7"))
with db() as c:
    stocktake.create_itemized_reconcile(c, ["2", "55"], f"{Y + 2}-02-01", "t")
check("وما فُقد في الجرد لا يعود من السنوات السابقة", "1" not in guide(),
      guide().get("1"))

print(f"\nالنتيجة: {len(OK)} ✔   {len(BAD)} ✘")
sys.stdout.flush()
os._exit(1 if BAD else 0)
