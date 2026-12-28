# -*- coding: utf-8 -*-
"""Enter = حفظ في نافذة الحساب الجديد · وEnter والأسهم في الشاشتين
الضريبيتين من اسم الحساب إلى آخر خانة، تقدّماً ورجوعاً (5.12.102).

    python3 tools/check_tax_nav.py

طلب صاحب النظام: «في إضافة حساب أسوي إنتر يدخل لي في خانة نوع الجهة، مفترض
يسوي موافق» و«في شاشة المبيعات الضريبية والمشتريات الضريبية إنتر والأسهم
يتنقل بين الخانات كامل سواء خانات الإدخال أو اسم الحساب … للأمام والخلف».
يُفحص بضغطات مفاتيح حقيقية (`QTest`) لا بنداء الدوال.
"""
import os
import pathlib
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
T = tempfile.mkdtemp(prefix="taxnav_")
os.environ["JADEITE_DATA_DIR"] = T
os.environ["GOLD_ERP_DATA_DIR"] = T
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import main  # noqa: E402

for _l, f in main.prepare_steps():
    f()
from PyQt5 import QtCore, QtWidgets  # noqa: E402
from PyQt5.QtTest import QTest  # noqa: E402

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
from database.database import db  # noqa: E402
from models.entities import add_entity  # noqa: E402
import ui.entity_type_dialog as etd  # noqa: E402
import ui.purchases_screen as ps  # noqa: E402
import ui.tax_sales_screen as tss  # noqa: E402
import ui.tax_sets_sales as tsets  # noqa: E402
import ui.tax_purchases_screen as tps  # noqa: E402

OK, BAD, MSGS = [], [], []


def check(name, cond, info=""):
    (OK if cond else BAD).append(name)
    print(("  ✔ " if cond else "  ✘ ") + name + ("" if cond else f"  [{info}]"))


for mod in (tss, tsets, tps, ps):
    if hasattr(mod, "err"):
        mod.err = lambda _w, m, *a, **k: MSGS.append(f"ERR {m}")
K = QtCore.Qt
U = {"id": 1, "username": "admin", "full_name": "م", "role": "admin",
     "role_local": "accountant"}


def press(key):
    w = app.focusWidget()
    QTest.keyClick(w, key)
    app.processEvents()


# ════ ① نافذة «حساب جديد» ════
print("① Enter في نافذة الحساب الجديد = حفظ")
opened = []
etd.new_entity_type = lambda *a, **k: opened.append(1)
for cls, args, name in ((tss.NewCustomerDialog, ("t",), "مؤسسة الاختبار"),
                        (ps.NewSupplierDialog, ("t",), "مورد الاختبار")):
    d = cls(None, *args)
    d.show()
    QTest.qWaitForWindowActive(d)
    app.processEvents()
    check(f"{cls.__name__}: المؤشر في «الاسم» عند الفتح",
          d.focusWidget() is d.name, type(d.focusWidget()).__name__)
    d.name.setText(name)
    if cls is ps.NewSupplierDialog:
        d.vat.setText("300000000000003")
    QTest.keyClick(d.name, K.Key_Return)
    app.processEvents()
    new = getattr(d, "customer_id", None) or getattr(d, "supplier_id", None)
    check(f"{cls.__name__}: Enter يحفظ الحساب ويغلق النافذة",
          bool(new) and not d.isVisible() and not opened,
          (new, opened, MSGS[-1:]))
    with db(readonly=True) as c:
        r = c.execute("SELECT name FROM entities WHERE id=?",
                      (new or 0,)).fetchone()
    check(f"{cls.__name__}: والاسم محفوظ", r and r["name"] == name, r)

d = tss.NewCustomerDialog(None, "t")
d.show()
QTest.qWaitForWindowActive(d)
for w, lbl in ((d.phone, "الجوال"), (d.vat, "الرقم الضريبي"),
               (d.address, "العنوان"), (d.proof_no, "رقم الإثبات"),
               (d.type, "نوع الجهة")):
    d.name.clear()
    w.setFocus()
    MSGS.clear()
    QTest.keyClick(w, K.Key_Return)
    app.processEvents()
    check(f"Enter من «{lbl}» = حفظ أيضاً (لا «+ نوع جديد»)",
          not opened and MSGS == ["ERR أدخل الاسم"], (opened, MSGS))
d.reject()

# ════ ② الشاشتان الضريبيتان ════
with db() as c:
    CUS = add_entity(c, "شركة النخبة", "customer", username="t")
    SUP = add_entity(c, "مورد الذهب", "supplier", username="t",
                     vat_number="300000000000003")


def walk(scr, start, key, n=30):
    """الخانات التي يمرّ بها المؤشر بالمفتاح حتى يعود أو يقف."""
    start.setFocus()
    app.processEvents()
    out = [start]
    for _ in range(n):
        press(key)
        w = app.focusWidget()
        w = own(scr, w)
        if w is None or w is out[-1] or w in out:
            break
        out.append(w)
    return out


def own(scr, w):
    """الخانة نفسها ولو كان المؤشر في حقل كتابتها الداخلي."""
    names = {id(v): v for v in fields(scr)}
    while w is not None:
        if id(w) in names:
            return w
        w = w.parentWidget()
    return None


FIELDS = {
    "sale": ["customer", "w_name", "w_phone", "date", "mode", "acc", "disc",
             "e_total", "notes", "e_wo", "e_pieces", "e_reg", "e_karat", "e_gp",
             "e_rate", "e_net"],
    "buy": ["supplier", "sup_inv", "date", "mode", "dest", "disc",
            "e_total", "notes",
            "e_wo", "e_pieces", "e_reg", "e_karat", "e_gp", "e_rate",
            "e_net"]}


def fields(scr):
    k = "sale" if hasattr(scr, "customer") else "buy"
    return [scr.pricing.mode if n == "mode" else getattr(scr, n)
            for n in FIELDS[k]]


def names(scr, ws):
    k = "sale" if hasattr(scr, "customer") else "buy"
    fs = fields(scr)
    return [FIELDS[k][next(i for i, f in enumerate(fs) if f is w)]
            for w in ws]


def shown(scr):
    return [f for f in fields(scr) if f.isVisible() and f.isEnabled()]


def drive(title, screen, party):
    scr = screen.inv_tab
    screen.resize(1366, 900)
    screen.show()
    QTest.qWaitForWindowActive(screen)
    app.processEvents()
    first = fields(scr)[0]
    print(title)
    for kind in ("tax", "plain"):
        scr.vat_kind.set_plain(kind == "plain")
        app.processEvents()
        first.setCurrentIndex(first.findData(party))
        app.processEvents()
        want = names(scr, shown(scr))
        scr.e_wo.setText("X1")           # إلزاميّ في الضريبية لـEnter
        got = names(scr, walk(scr, first, K.Key_Return))
        check(f"{kind}: Enter من الحساب حتى آخر خانة", got == want,
              (got, want))
        scr.e_wo.setText("X1")
        got = names(scr, walk(scr, first, K.Key_Left))
        check(f"{kind}: السهم الأيسر يتقدّم في كل الخانات", got == want,
              (got, want))
        got = names(scr, walk(scr, scr.e_net, K.Key_Right))
        check(f"{kind}: السهم الأيمن يرجع حتى اسم الحساب",
              got == want[::-1], (got, want[::-1]))
        # تاريخ فاتورة البيع الضريبية مقفلٌ على اليوم، وتاريخ فاتورة
        # المورد يُكتب دائماً
        check(f"{kind}: التاريخ المقفل يُتخطّى والمفتوح يُزار",
              ("date" in want) == (kind == "plain" or party == SUP), want)
    # 5.12.118: «تلقائية» — الإجمالي مكان الخصم، وآخر خانةٍ «الأجر/جم»
    scr.vat_kind.set_plain(False)
    scr.pricing.mode.setCurrentIndex(scr.pricing.mode.findData("auto"))
    app.processEvents()
    want = names(scr, shown(scr))
    scr.e_wo.setText("X1")
    got = names(scr, walk(scr, first, K.Key_Return))
    check("تلقائية: Enter يمرّ على الإجمالي وسعر الجرام حتى «الأجر/جم»",
          got == want and "e_total" in got and "disc" not in got
          and got[-2:] == ["e_gp", "e_rate"], (got, want))
    scr.e_total.setText("2300")
    scr._total_edited("2300")
    scr.e_gp.setValue(150)
    scr.e_reg.setValue(10)
    scr.e_rate.setFocus()
    app.processEvents()
    press(K.Key_Return)
    check("تلقائية: Enter في «الأجر/جم» يضيف السطر ويعود إلى الباركود",
          len(scr.items) == 1 and own(scr, app.focusWidget()) is scr.e_wo
          and scr.totals.text(scr.totals.c_total) == "2,300.00",
          (len(scr.items), MSGS[-1:]))
    scr.clear()
    scr.pricing.mode.setCurrentIndex(scr.pricing.mode.findData("wage"))
    app.processEvents()
    # Enter في آخر خانة يضيف السطر ويعود للباركود
    scr.vat_kind.set_plain(False)
    scr.items = []
    MSGS.clear()
    scr.e_wo.setText("R-9")
    scr.e_reg.setFocus()
    scr.e_reg.setValue(10)
    scr.e_rate.setValue(12)
    scr.e_net.setFocus()
    app.processEvents()
    press(K.Key_Return)
    check("Enter في «شامل الضريبة» يضيف السطر ويعود إلى الباركود",
          len(scr.items) == 1 and own(scr, app.focusWidget()) is scr.e_wo,
          (len(scr.items), MSGS[-1:]))
    screen.hide()


drive("② المبيعات الضريبية", tss.TaxSalesScreen(U), CUS)
s = tss.TaxSalesScreen(U)
s.show()
i = s.inv_tab
i.b_simple.setChecked(True)
from ui.tax_sets_sales import WALKIN  # noqa: E402
i.customer.setCurrentIndex(i.customer.findData(WALKIN))
app.processEvents()
if i.walkin_box.isVisible():
    got = names(i, walk(i, i.customer, K.Key_Return))
    check("العميل النقدي: يمرّ على اسمه وجواله", got[:3] ==
          ["customer", "w_name", "w_phone"], got)
s.hide()
drive("③ المشتريات الضريبية", tps.TaxPurchasesScreen(U), SUP)

print("④ شاشات المرتجع")
for S, tab, first in ((tss.TaxSalesScreen, "cn_tab", "inv"),
                      (tps.TaxPurchasesScreen, "ret_tab", "doc")):
    scr = S(U)
    w = getattr(scr, tab)
    w.kind.set_plain(False)
    w = w.tax
    scr.tabs.setCurrentIndex(1)
    scr.show()
    QTest.qWaitForWindowActive(scr)
    app.processEvents()
    a = getattr(w, first)
    a.setFocus()
    press(K.Key_Return)
    f = app.focusWidget()
    if w.date.isEnabled():
        check(f"{S.__name__}: Enter من الفاتورة إلى التاريخ",
              f is w.date or f is w.date.lineEdit(), f)
        press(K.Key_Return)
        f = app.focusWidget()
    check(f"{S.__name__}: Enter ثم إلى السبب",
          f is w.reason or f is w.reason.lineEdit(), f)
    press(K.Key_Right)
    if w.date.isEnabled():
        press(K.Key_Right)
    f = app.focusWidget()
    check(f"{S.__name__}: والسهم يرجع إلى الفاتورة",
          f is a or f is a.lineEdit(), f)
    from ui import tax_trade_kit as tk  # noqa: E402
    sp = [tk.wspin() for _ in range(3)]
    sp[1].setEnabled(False)
    for x in sp:
        w.layout().addWidget(x)
        x.show()
    w._spins = sp
    tk.spin_nav(w, sp, back=w.reason)
    w.reason.setFocus()
    app.processEvents()
    press(K.Key_Return)
    ok1 = sp[0].hasFocus() or app.focusWidget() is sp[0].lineEdit()
    press(K.Key_Return)
    ok2 = sp[2].hasFocus() or app.focusWidget() is sp[2].lineEdit()
    press(K.Key_Right)
    press(K.Key_Right)
    f = app.focusWidget()
    check(f"{S.__name__}: السبب ← أوزان الأسطر ← ورجوعاً إلى السبب",
          ok1 and ok2 and (f is w.reason or f is w.reason.lineEdit()),
          (ok1, ok2, f))
    scr.hide()

print(f"\n{len(OK)} ✔   {len(BAD)} ✘")
sys.exit(1 if BAD else 0)
