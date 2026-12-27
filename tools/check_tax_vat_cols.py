"""الشاشات الضريبية والطباعة والقوائم (5.12.24).

    python3 tools/check_tax_vat_cols.py

* كل جدول أصنافٍ ضريبي: «الضريبة» بعد الأجور ثم «شامل الضريبة» — في فاتورة
  البيع ومرتجعها وفاتورة الشراء ومرتجعها، وفي الطباعة.
* خانة الحساب: الاقتراح من أول حرف وبمطابقةٍ عربية (ا = أ = إ)، والأقرب أولاً،
  وفي «ضريبية (شركة)» تظهر كل الحسابات وما لا رقم ضريبي له يُعلَّم.
* القوائم المالية: إجمالياتٌ ومستوياتٌ بألوانٍ فاتحة لا سوداء.
* الطباعة: بيانات الفاتورة في جدولين خفيفين، والرقم الضريبي للبائع من بيانات
  المنشأة.
"""
import datetime
import os
import pathlib
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
os.environ["JADEITE_DATA_DIR"] = tempfile.mkdtemp(prefix="taxcols_")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import main  # noqa: E402

for _l, f in main.prepare_steps():
    f()
from PyQt5 import QtCore, QtGui, QtWidgets  # noqa: E402

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
from database.database import db  # noqa: E402
from models import entities, tax_free  # noqa: E402

OK, BAD = [], []


def check(name, cond, info=""):
    (OK if cond else BAD).append(name)
    print(("  ✔ " if cond else "  ✘ ") + name + ("" if cond else f"  [{info}]"))


D = datetime.date.today().isoformat()
with db() as c:
    from services.fatoora import profile as pf
    pf.save(c, {"vat": "399999999900003", "name": "مصنع الاختبار"}, "t")
    A = entities.add_entity(c, "أحمد للمجوهرات", "customer", username="t")
    B = entities.add_entity(c, "محل النور", "customer", username="t",
                            vat_number="300000000000003")
    entities.add_entity(c, "مؤسسة الأمل", "supplier", username="t",
                        vat_number="311111111111113")
    entities.add_entity(c, "إبراهيم العلي", "customer", username="t")
    r = tax_free.create_sale(c, B, [
        {"wo_no": "A-1", "model_no": "", "pieces": 1, "weight": 10.0,
         "karat": 21, "wage": 12.0}], D, "t", "wage")
    INV = r["id"] if isinstance(r, dict) else r


def heads(t):
    return [t.horizontalHeaderItem(i).text() if t.horizontalHeaderItem(i)
            else "" for i in range(t.columnCount())]


def key(w, ch):
    for et in (QtCore.QEvent.KeyPress, QtCore.QEvent.KeyRelease):
        QtWidgets.QApplication.sendEvent(
            w, QtGui.QKeyEvent(et, 0, QtCore.Qt.NoModifier, ch))
    app.processEvents()


def typed(cb, s):
    le = cb.lineEdit()
    le.setFocus()
    le.clear()
    cb.setCurrentIndex(-1)
    app.processEvents()
    for ch in s:
        key(le, ch)
    pm = cb.completer().popup().model()
    return [pm.index(i, 0).data() for i in range(pm.rowCount())]


USER = {"username": "t", "role": "admin"}
from ui.tax_purchases_screen import PurchaseInvoiceTab, PurchaseReturnTab  # noqa: E402
from ui.tax_sets_sales import SetsCreditTab, SetsInvoiceTab  # noqa: E402

inv = SetsInvoiceTab(USER)
inv.reload()
inv.resize(1300, 800)
inv.show()
app.processEvents()
h = heads(inv.tbl)
check("فاتورة البيع: «الأجور» ثم «الضريبة 15%» ثم «شامل الضريبة»",
      h[inv.C_NET] == "الأجور" and h[inv.C_VAT] == "الضريبة 15%"
      and h[inv.C_INCL] == "شامل الضريبة", h)
inv.items = [{"wo_no": "X-1", "pieces": 1, "w18": 10.0, "wage18": 10.0,
              "karat": 18, "piece_price": 0, "gold_price": 0}]
inv._render()
vals = [inv.tbl.item(0, c).text() for c in (inv.C_NET, inv.C_VAT,
                                             inv.C_INCL)]
check("وسطرها: 100.00 · 15.00 · 115.00", vals == ["100.00", "15.00",
                                                   "115.00"], vals)
items = [inv.customer.itemText(i) for i in range(inv.customer.count())]
check("«ضريبية (شركة)»: كل الحسابات تظهر — وما بلا رقمٍ ضريبي مُعلَّم",
      any("أحمد" in x and "بلا رقم ضريبي" in x for x in items)
      and any("محل النور" in x and "بلا رقم" not in x for x in items), items)
got = typed(inv.customer, "ا")
check("حرف «ا» وحده: يقترح «أحمد» و«إبراهيم» أولاً (الهمزة لا تمنع)",
      len(got) >= 2 and "أحمد" in got[0] + got[1]
      and "إبراهيم" in got[0] + got[1], got)
got = typed(inv.customer, "م")
check("حرف «م»: «محل النور» و«مؤسسة الأمل» في المقدمة",
      got[:2] and all(x.startswith(("محل", "مؤسسة")) for x in got[:2]), got)
got = typed(inv.customer, "نور محل")
check("كلمتان بأي ترتيب: «نور محل» تجد «محل النور»",
      len(got) == 1 and "محل النور" in got[0], got)
typed(inv.customer, "إبر")
pop = inv.customer.completer().popup()
pop.setCurrentIndex(pop.model().index(0, 0))
QtWidgets.QApplication.sendEvent(pop, QtGui.QKeyEvent(
    QtCore.QEvent.KeyPress, QtCore.Qt.Key_Return, QtCore.Qt.NoModifier))
app.processEvents()
check("الاختيار من الاقتراح يختار الحساب نفسه وينبّه أنه بلا رقمٍ ضريبي",
      "إبراهيم" in inv.customer.currentText()
      and inv.customer.currentData() is not None
      and "بلا رقم ضريبي" in inv.cust_field.caption.text(),
      (inv.customer.currentText(), inv.cust_field.caption.text()))
inv.b_simple.setChecked(True)
app.processEvents()
got = typed(inv.customer, "ا")
check("«مبسطة»: الحرف الأول يقترح الأسماء كذلك", got and "أحمد" in got[0],
      got)

cn = SetsCreditTab(USER)
cn.reload()
h = heads(cn.tbl)
check("مرتجع المبيعات: «قبل الضريبة» · «الضريبة 15%» · «شامل الضريبة»",
      h[cn.C_NET] == "قبل الضريبة" and h[cn.C_VAT] == "الضريبة 15%"
      and h[cn.C_INCL] == "شامل الضريبة", h)
i = cn.inv.findData(INV)
cn.inv.setCurrentIndex(i)
cn._load()
cn.tbl.item(0, 0).setCheckState(QtCore.Qt.Checked)
app.processEvents()
vals = [cn.tbl.item(0, c).text() for c in (cn.C_NET, cn.C_VAT, cn.C_INCL)]
check("وسطر المرتجع يملأ الثلاثة: 120.00 · 18.00 · 138.00",
      vals == ["120.00", "18.00", "138.00"], vals)
cn.tbl.item(0, 0).setCheckState(QtCore.Qt.Unchecked)
app.processEvents()
check("وإلغاء الإرجاع يفرّغها", [cn.tbl.item(0, c).text() for c in (
    cn.C_NET, cn.C_VAT, cn.C_INCL)] == ["", "", ""])

pu = PurchaseInvoiceTab(USER)
pu.reload()
h = heads(pu.tbl)
check("فاتورة الشراء: الضريبة ثم شامل الضريبة بعد الأجور",
      h[pu.C_NET] == "الأجور" and h[pu.C_VAT] == "الضريبة 15%"
      and h[pu.C_INCL] == "شامل الضريبة", h)
got = typed(pu.supplier, "ا")
check("وخانة الحساب فيها: الاقتراح من أول حرف", len(got) >= 2, got)
pr = PurchaseReturnTab(USER)
h = heads(pr.tbl)
check("مرتجع المشتريات: الضريبة ثم شامل الضريبة",
      h[pr.C_VAT] == "الضريبة 15%" and h[pr.C_INCL] == "شامل الضريبة", h)

# ── القوائم المالية: ألوانٌ فاتحة ──
from ui.reports.financial_statements_screen import FinancialStatementsScreen  # noqa: E402
from ui.widgets import common as cm  # noqa: E402
fs = FinancialStatementsScreen(USER)
fs.resize(1300, 760)
tbls = fs.screens[0].findChildren(QtWidgets.QTableWidget)
check("القوائم المالية: جداولها معلَّمة بالألوان الهادئة",
      tbls and all(t.property("softTotals") for t in tbls))
t = cm.make_table()                 # جدولٌ بخاصية جداول القوائم نفسها
t.setProperty("softTotals", True)
t.setColumnCount(2)
t.setRowCount(1)
cm.style_total_row(t, 0)
bg = t.item(0, 0).background().color()
check("وصفّ الإجمالي فيها فاتحٌ (لا أسود)", bg.lightness() > 180,
      bg.name())
cm.style_group_row(t, 0, 1)
bg = t.item(0, 0).background().color()
check("ورأس المستوى الأول فاتحٌ كذلك", bg.lightness() > 180, bg.name())
other = cm.make_table()
other.setColumnCount(1)
other.setRowCount(1)
cm.style_total_row(other, 0)
check("وبقية الشاشات كما هي (لم يتغيّر غيرها)",
      other.item(0, 0).background().color().lightness() < 60)

# ── الطباعة ──
from services import print_manager as pm  # noqa: E402
with db(readonly=True) as c:
    inv_row = c.execute("SELECT * FROM invoices WHERE id=?",
                        (INV,)).fetchone()
html = pm.build_html("invoice", INV)
# صفحة المتصفح (الطباعة الفعلية) — محرك Qt الاحتياطي يعكس الأعمدة فيزيائياً
from services import browser_print as _bp0  # noqa: E402
_page = _bp0.build_page("invoice", INV, auto_print=False)
_a = _page.find("رقم الباركود/الصنف")
_row = _page[_a:_page.find("</tr>", _a)]
check("طباعة الفاتورة: «الأجور» ثم «الضريبة 15%» ثم «شامل الضريبة»",
      0 < _row.find("الأجور") < _row.find("الضريبة 15%")
      < _row.find("شامل الضريبة"), _row[:300])
check("وبيانات الفاتورة في جدولين خفيفين (رقم الفاتورة · الوقت · المشتري)",
      "#FAF7F0" in html and "رقم الفاتورة" in html and "الوقت" in html)
check("والرقم الضريبي للبائع من بيانات المنشأة", "399999999900003" in html)
from services import browser_print as bp  # noqa: E402
check("ألوان الطباعة فاتحة: لا إطار داكن ولا حدود رمادية غامقة",
      "#3A342A" not in bp.PRINT_CSS and "solid #999" not in bp.PRINT_CSS)

# ── 5.12.25: سطر الإدخال — «الضريبة» ثم «شامل الضريبة» يُكتب فيُحسب الأجر ──
from PyQt5 import QtTest  # noqa: E402
from ui import tax_trade_kit as tk  # noqa: E402
import ui.tax_sets_sales as _ss  # noqa: E402
import ui.tax_purchases_screen as _ps  # noqa: E402
for _m in (_ss, _ps):
    _m.err = lambda *a, **k: ERRS.append(str(a[1:]))
ERRS = []


def type_incl(tab, mode, karat, gp, amount):
    tab.items = []
    tab._render()
    tab.pricing.mode.setCurrentIndex(tab.pricing.mode.findData(mode))
    tab.e_wo.setText("Z-1")
    tk.set_karat(tab.e_karat, karat)
    tab.e_reg.setValue(10)
    if gp:
        tab.e_gp.setValue(gp)
    app.processEvents()
    tab.e_net.setFocus()
    QtTest.QTest.keyClicks(tab.e_net, amount)
    app.processEvents()
    vat, rate = tab.e_vat.text(), tab.e_rate.value()
    added = tab.add_item()
    app.processEvents()
    cells = [tab.tbl.item(0, c).text() for c in (tab.C_NET, tab.C_VAT,
                                                  tab.C_INCL)]
    return vat, rate, added, cells


for name, tab in (("المبيعات", SetsInvoiceTab(USER)),
                  ("المشتريات", PurchaseInvoiceTab(USER))):
    tab.reload()
    tab.resize(1300, 800)
    tab.show()
    app.processEvents()
    check(f"{name} — سطر الإدخال: «الضريبة 15%» ثم «شامل الضريبة» (لا «صافي"
          " السطر»)", tab.l_vat.text() == "الضريبة 15%"
          and tab.l_net.text() == "شامل الضريبة" and not tab.e_net.isReadOnly(),
          (tab.l_vat.text(), tab.l_net.text()))
    v, r, a, cells = type_incl(tab, "wage", 18, 0, "1150")
    check(f"{name} — «الأجر فقط»: كتابة 1150 شاملاً ← الأجر 100/جم والضريبة 150",
          r == 100.0 and v == "150.00" and a
          and cells == ["1,000.00", "150.00", "1,150.00"], (v, r, a, cells))
    if isinstance(tab, SetsInvoiceTab):
        # 5.12.111: المبيعات بطريقتين — «حرة» (أعلاه) و«تلقائية» من إجمالي
        # الفاتورة (`tools/check_tax_auto.py`) — لا «سعر الجرام + الأجر» بالسطر
        modes = [tab.pricing.mode.itemData(i)
                 for i in range(tab.pricing.mode.count())]
        check(f"{name} — طريقتا التسعير: حرة · تلقائية", modes == ["wage", "auto"],
              modes)
        continue
    v, r, a, cells = type_incl(tab, "gram", 21, 250, "3450")
    check(f"{name} — «سعر الجرام + الأجر»: 3450 شاملاً ← تُطرح قيمة الذهب "
          "ويُحسب الأجر، والسطر 3450 بالضبط",
          a and cells == ["3,000.00", "450.00", "3,450.00"] and 49 < r < 51,
          (v, r, a, cells))
    tab.items = []
    tab._render()
    tab.pricing.mode.setCurrentIndex(tab.pricing.mode.findData("gram"))
    tab.e_wo.setText("Z-2")
    tab.e_reg.setValue(10)
    tab.e_gp.setValue(250)
    tab.e_net.setFocus()
    QtTest.QTest.keyClicks(tab.e_net, "100")
    app.processEvents()
    check(f"{name} — مبلغٌ أقل من قيمة الذهب: تنبيهٌ لا أجرٌ سالب",
          "أقل من قيمة الذهب" in tab.e_net.toolTip(), tab.e_net.toolTip())
for name, tab in (("المبيعات", SetsInvoiceTab(USER)),
                  ("المشتريات", PurchaseInvoiceTab(USER))):
    tab.reload()
    got = {}
    sales = isinstance(tab, SetsInvoiceTab)
    for mode in (("wage",) if sales else
                 ("wage_incl", "piece_incl", "wage", "piece")):
        tab.pricing.mode.setCurrentIndex(tab.pricing.mode.findData(mode))
        app.processEvents()
        got[mode] = tab.l_rate.text()
    check(f"{name} — اسم الخانة «الأجر/جم» و«سعر الطقم» بلا «شامل الضريبة» "
          "في الطريقتين", got == ({"wage": "الأجر/جم"} if sales else
                                  {"wage_incl": "الأجر/جم", "wage": "الأجر/جم",
                                   "piece_incl": "سعر الطقم (ريال)",
                                   "piece": "سعر الطقم (ريال)"}), got)
check("بلا رسائل خطأ في سطر الإدخال", not ERRS, ERRS)
from ui.tax_sales_screen import RepTaxPanel  # noqa: E402
_cn = RepTaxPanel.CN_COLS
check("مرتجع لوحة المندوب (الإشعار الدائن): صافي المرتجع ثم الضريبة ثم "
      "«شامل الضريبة»", _cn[-3:] == ["صافي المرتجع", tk.VAT_HEAD,
                                     tk.INCL_HEAD], _cn)

# ── 5.12.25: قوالب الطباعة كلها بألوانٍ فاتحة — والقوائم المالية ──
import re as _re  # noqa: E402
_src = open(ROOT / "services" / "print_manager.py", encoding="utf-8").read()
_dark = [c for c in _re.findall(r"background(?:-color)?:\s*(#[0-9A-Fa-f]{6})",
                                _src)
         if sum(int(c[i:i + 2], 16) for i in (1, 3, 5)) / 3 < 110]
check("قوالب الطباعة: لا خلفية داكنة (رؤوس القوائم المالية فاتحة)",
      not _dark and "#2b2723" not in _src and "#4A3B17" not in _src, _dark)
check("ولا خطوط سوداء للإجماليات", "#333" not in _src)

print(f"\nالنتيجة: {len(OK)} ✔   {len(BAD)} ✘")
sys.exit(1 if BAD else 0)
