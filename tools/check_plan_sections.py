# -*- coding: utf-8 -*-
"""قسمٌ واحد من الشاشة بدل الشاشة كلها — في خطة الحساب (5.12.143).

    python3 tools/check_plan_sections.py [مجلد_الصور]

طلب صاحب النظام: «عند إضافة حساب أقدر أحدد له قسم من الشاشة … إذا كانت شاشة
وفيها أقسام أبغى أحدد قسم واحد منها بدل أقسامها والشاشة».

يفتح كل شاشةٍ فيها أقسام بكل قسمٍ منها **وحده**: لا يظهر غيره، ويفتح بلا خطأ،
ويحمل بند القائمة اسمه. وأن الخطط المحفوظة من قبل لا يتغيّر فيها شيء."""
import datetime
import os
import pathlib
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
T = tempfile.mkdtemp(prefix="plansec_")
os.environ["JADEITE_DATA_DIR"] = T
os.environ["GOLD_ERP_DATA_DIR"] = T
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
OUT = sys.argv[1] if len(sys.argv) > 1 else ""

import main  # noqa: E402

for _l, f in main.prepare_steps():
    f()
from PyQt5 import QtCore, QtWidgets  # noqa: E402

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
app.setStyle("Fusion")
from ui import styles  # noqa: E402

styles.apply(app)
from database.database import db  # noqa: E402
from models import (entities, fixing, inventory, invoices, purchases,  # noqa: E402
                    vouchers)
from services import plan  # noqa: E402
import ui.main_window as mw  # noqa: E402
import ui.widgets.common as uc  # noqa: E402
from ui.plan_dialog import PlanDialog  # noqa: E402
from ui.widgets.common import TitledSections  # noqa: E402

OK, BAD, ERR, INFO = [], [], [], []
# كل رسالة خطأ في أي شاشة تُجمع هنا — لا نافذة تنتظر من يغلقها
_real_err = uc.err
for _m in list(sys.modules.values()):
    if getattr(_m, "err", None) is _real_err:
        _m.err = lambda _p, e, *a, **k: ERR.append(str(e))
uc.err = lambda _p, e, *a, **k: ERR.append(str(e))
mw.info = lambda *a, **k: INFO.append(a[1] if len(a) > 1 else "")
KEY = plan.sub_key
SALES, BUYS = "مبيعات/مرتجعات", "المشتريات/مرتجع المشتريات"
VCH, FIX, SUPPLY = "سندات قبض/صرف", "التسكيرات", "الوارد من التصنيع"
TAXS, TAXP = "المبيعات الضريبية", "المشتريات الضريبية"
SUM = "ملخص قسم التصنيع"
ON, OFF = QtCore.Qt.Checked, QtCore.Qt.Unchecked


def check(name, cond, info=""):
    (OK if cond else BAD).append(name)
    print(("  ✔ " if cond else "  ✘ ") + name + ("" if cond else f"  [{info}]"),
          flush=True)


def window(p, sup=False):
    plan.set_current(None if sup else p)
    return mw.MainWindow({"username": "u", "full_name": "محل",
                          "role": "factory", "role_local": "accountant",
                          "tenant_id": "", "is_super": sup})


def item(win, key):
    return next(i for i, _p in win._iter_nav()
                if i.data(0, mw.NAV_KEY_ROLE) == key)


def only(parent, *labels, type_=plan.FACTORY):
    """خطةٌ فيها من الشاشة هذه الأقسام وحدها — كما تُحفظ وتُقرأ."""
    return plan.normalize({"type": type_, "screens": plan.pack_screens(
        [parent], [], inner=[KEY(parent, x) for x in labels], kind_=type_)})


def groups(scr):
    """مجموعتا التبويبات العليا في الشاشة."""
    out = []
    for t in scr.findChildren(QtWidgets.QTabWidget) + \
            scr.findChildren(TitledSections):
        p, inside = t.parentWidget(), False
        while p is not None and p is not scr:
            inside |= isinstance(p, (QtWidgets.QTabWidget, TitledSections))
            p = p.parentWidget()
        if not inside:
            out.append(t)
    return out


def shown(tabs):
    return [i for i in range(tabs.count()) if tabs.isTabVisible(i)]


def real(win, key):
    s = win.screens[win._index_of(key)]
    s.ensure()
    return s.real


print("① كل شاشةٍ فيها أقسام معروضةٌ أقسامها للاختيار")
w = window(None)
bare = []
for i, key in w._screen_keys.items():
    if key not in plan.ALL_SCREENS:
        continue
    scr = real(w, key)
    if groups(scr) and key not in plan.INNER and key not in plan.SUB_SCREENS:
        bare.append(key)
check("لا شاشة بتبويباتٍ في داخلها خارج قائمة الأقسام", bare == [], bare)
check("وكل شاشةٍ في القائمة لها أكثر من قسم بلا تكرار",
      all(len(v) > 1 and len(set(v)) == len(v) and k in plan.ALL_SCREENS
          for k, v in plan.INNER.items()))
for key in plan.INNER:
    tabs = groups(real(w, key))
    if key in (SALES, BUYS):
        n = 2                     # نوعا الفاتورة في تبويبٍ واحد
    elif key == FIX:
        n = 2
    elif key in (VCH, "تقارير المبيعات والإنتاج"):
        continue
    else:
        n = len(plan.INNER[key])
    if not (tabs and tabs[0].count() == n and len(shown(tabs[0])) == n):
        check(f"«{key}» بلا خطة: كل أقسامها", False,
              [(t.count(), shown(t)) for t in tabs])
check("وبلا خطة تظهر أقسام الشاشات كلها كما كانت", not BAD, BAD)
sc = real(w, SALES)
check("والمبيعات بنوعيها وزرّ التعليق", sc.kind.count() == 2
      and not sc.btn_hold.isHidden())
w.close()

print("② كل قسمٍ وحده: لا يظهر غيره، ويفتح بلا خطأ، والقائمة باسمه")
COMBO = {SALES: {"فاتورة مبيعات": "sale", "مرتجع مبيعات": "sale_return"},
         BUYS: {"فاتورة مشتريات": "sale_return", "مرتجع مشتريات": "sale"},
         VCH: {"سند قبض": "receipt", "سند صرف": "payment"}}
for key, labels in plan.INNER.items():
    bad = []
    for n, label in enumerate(labels):
        if plan.NEEDS.get(KEY(key, label)):
            continue                       # لا يعمل وحده — ⑤
        p = only(key, label)
        ERR.clear()
        w = window(p)
        it = item(w, key)
        scr = real(w, key)
        scr.refresh()
        name = plan.ALONE_NAMES.get(KEY(key, label), label)
        if it.text(0) != name or it.isHidden() or it.childCount():
            bad.append((label, "القائمة", it.text(0), it.childCount()))
        tabs = groups(scr)
        if key in COMBO:
            if [scr.kind.itemData(i) for i in range(scr.kind.count())] \
                    != [COMBO[key][label]]:
                bad.append((label, "نوع العملية"))
            if key != VCH and (shown(scr.tabs) != [0]
                               or not scr.btn_hold.isHidden()
                               or not scr.tabs.tabBar().isHidden()):
                bad.append((label, "المعلّقات ظاهرة"))
        elif key == FIX:
            if shown(scr.sections) != [0 if n == 0 else 1] or (
                    n and shown(scr.buy_tabs) != [n - 1]):
                bad.append((label, shown(scr.sections), shown(scr.buy_tabs)))
        elif key == "تقارير المبيعات والإنتاج":
            if scr.stack.currentIndex() != n or not all(
                    b.isHidden() for b in scr.buttons):
                bad.append((label, scr.stack.currentIndex()))
        else:
            t = tabs[0]
            if shown(t) != [n] or t.currentIndex() != n \
                    or not t.tabBar().isHidden():
                bad.append((label, shown(t), t.currentIndex()))
        # والنقر على بندها يفتحها هي لا غيرها
        w._nav_now(it)
        app.processEvents()
        if w._current_row != w._index_of(key):
            bad.append((label, "لم تُفتح"))
        if ERR:
            bad.append((label, "خطأ", list(ERR)))
        w.close()
    check(f"«{key}» — {len(labels)} أقسام", not bad, bad)

print("③ قسمان من الشاشة: يظهران وحدهما ويبقى اسمها")
p = only(TAXS, "السجل", "الفواتير العادية")
w = window(p)
scr = real(w, TAXS)
check("القسمان وحدهما، والأول منهما مفتوح",
      shown(scr.tabs) == [2, 3] and scr.tabs.currentIndex() == 2
      and not scr.tabs.tabBar().isHidden(), shown(scr.tabs))
check("واسم الشاشة كما هو", item(w, TAXS).text(0) == TAXS)
w.close()

print("④ الخطط المحفوظة من قبل لا يتغيّر فيها شيء")
for name, scr_list in (
        ("قائمةٌ قديمة", ["كشف حساب", SALES, TAXS, VCH, FIX]),
        ("بالضبط بلا أقسام", ["كشف حساب", SALES, TAXS, VCH, FIX,
                              plan.STRICT]),
        ("كل الشاشات", [])):
    q = plan.normalize({"plan_type": "factory", "screens": scr_list})
    check(f"{name}: كل قسمٍ في شاشاتها ظاهر وأسماؤها كما هي",
          all(plan.inner_sections(k, q) == v for k, v in plan.INNER.items())
          and not any(plan.menu_name(k, q) for k in plan.ALL_SCREENS))
new = plan.INNER[SALES]
try:
    plan.INNER[SALES] = new + ("قسمٌ يُضاف غداً",)
    check("وقسمٌ يُضاف في تحديثٍ قادم يظهر لمن له الشاشة كلها",
          "قسمٌ يُضاف غداً" in plan.inner_sections(SALES, plan.normalize(
              {"type": "shop", "screens": [SALES, plan.STRICT]}))
          and "قسمٌ يُضاف غداً" not in plan.inner_sections(
              SALES, only(SALES, "فاتورة مبيعات")))
finally:
    plan.INNER[SALES] = new
raw = plan.pack_screens(plan.ALL_SCREENS, plan.ALL_SUBS,
                        inner=plan.ALL_INNER)
check("الكل بأقسامه يُحفظ «الكل»", raw == [])
raw = plan.pack_screens([SALES, VCH], [], inner=[
    k for k in plan.ALL_INNER if k.startswith(SALES)]
    + [KEY(VCH, "سند قبض")])
check("والشاشة بأقسامها كلها تُحفظ باسمها وحده",
      raw == [SALES, VCH, KEY(VCH, "سند قبض"), plan.STRICT], raw)
a = only(VCH, "سند قبض")
b = plan.normalize({"type": "factory", "screens": plan.with_cloud(a, False)})
c_ = plan.normalize({"type": "factory", "screens": plan.with_cloud(b, True)})
check("وتبديل النسخة السحابية لا يمسّ الأقسام المختارة",
      plan.inner_sections(VCH, b) == plan.inner_sections(VCH, c_)
      == ("سند قبض",) and b["no_cloud"] and not c_["no_cloud"])
check("وعدد الشاشات بلا الأقسام", plan.count_screens(a["screens"]) == 1)
shop = plan.normalize({"type": plan.SHOP, "screens": []})
check("«فواتير المندوب» للنظام الشامل وحده",
      "فواتير المندوب" not in plan.inner_sections(TAXS, shop)
      and "فواتير المندوب" not in plan.inner_names(TAXS, plan.CUSTOMER)
      and "فواتير المندوب" in plan.inner_sections(TAXS, {}))

print("⑤ قسمٌ لا يعمل وحده، وقسمٌ مستقل بلا شاشته")
check("المعلّقات تحتاج فاتورةً تُكمَّل فيها",
      plan.fit_needs(SALES, ("المعلّقات",)) == ()
      and plan.fit_needs(SALES, ("مرتجع مبيعات", "المعلّقات"))
      == ("مرتجع مبيعات", "المعلّقات"))
p = plan.normalize({"type": "shop", "screens": plan.pack_screens(
    [SUPPLY], [KEY(SUPPLY, SUM)], inner=[], kind_="shop")})
check("«ملخص قسم التصنيع» وحده: بلا شاشة الوارد",
      not plan.allows(p, SUPPLY) and plan.allows(p, SUM)
      and plan.count_screens(p["screens"]) == 1, p["screens"])
w = window(p)
it = item(w, SUPPLY)
w._nav_now(it)
app.processEvents()
check("وبنده في القائمة باسمه ويفتحه هو",
      it.text(0) == SUM and not it.isHidden() and not it.childCount()
      and w._current_row == w._sub_screens[SUM], it.text(0))
w.switch(w._index_of(SUPPLY))
check("وشاشة الوارد نفسها لا تُفتح له", w._current_row
      == w._sub_screens[SUM] and INFO and "غير مفعّلة" in INFO[-1], INFO)
w.close()

print("⑥ نافذة الحساب: التحديد")
d = PlanDialog(None, "حساب جديد")
d.show()
d._check(())
sale, ret, held = (d._inner[KEY(SALES, x)] for x in plan.INNER[SALES])
par = d._items[SALES]
sale.setCheckState(ON)
check("تحديد قسمٍ يحدد شاشته وحده دون بقية أقسامها",
      par.checkState() == ON and ret.checkState() == OFF
      and held.checkState() == OFF)
v = d.values()["screens"]
check("ويُحفظ وحده", v[:2] == [SALES, KEY(SALES, "فاتورة مبيعات")], v)
sale.setCheckState(OFF)
check("وإزالة آخر قسمٍ تزيل الشاشة", par.checkState() == OFF)
held.setCheckState(ON)
check("وتحديد المعلّقات يحدد معها الفاتورة", sale.checkState() == ON)
sale.setCheckState(OFF)
check("وإزالة الفاتورة تزيل المعلّقات والشاشة",
      held.checkState() == OFF and par.checkState() == OFF)
par.setCheckState(ON)
check("وتحديد الشاشة يحدد أقسامها كلها ويعرضها",
      all(x.checkState() == ON for x in (sale, ret, held))
      and not sale.isHidden() and "3 أقسام" in par.text(), par.text())
ret.setCheckState(OFF)
check("ويُقال كم اختير منها", "المختار 2 من 3" in par.text(), par.text())
d._item_clicked(par)
d._item_clicked(par)
check("والنقر على اسمها يطوي أقسامها ويعرضها", not sale.isHidden())
d._item_clicked(par)
check("  (مطوية)", sale.isHidden() and held.isHidden())
d._subs[KEY(SUPPLY, SUM)].setCheckState(ON)
check("و«ملخص قسم التصنيع» وحده يُحفظ بلا شاشة الوارد",
      KEY(SUPPLY, SUM) in d.values()["screens"]
      and SUPPLY not in d.values()["screens"], d.values()["screens"])
rep = d._inner[KEY(TAXS, "فواتير المندوب")]
d.b_open.click()
d.b_open.click()
d.kind.setCurrentIndex(d.kind.findData(plan.SHOP))
if not d._opened:
    d.b_open.click()
check("«فواتير المندوب» لا تُعرض للمحل", rep.isHidden()
      and "4 أقسام" in d._items[TAXS].text(), d._items[TAXS].text())
d._check(plan.ALL_SCREENS, plan.ALL_SUBS)
check("وتحديد الكل يبقى «الكل» في كل نوع", all(
    d.kind.setCurrentIndex(d.kind.findData(k)) or d._check(
        plan.ALL_SCREENS, plan.ALL_SUBS) or plan.normalize(
        d.values())["screens"] == [] for k, _n in plan.TYPES))
picks = {KEY(VCH, "سند قبض"), KEY(FIX, "تسكير نقد"), KEY(FIX, "مبيعات تسكير"),
         KEY(SUPPLY, "توريد دفعة")}
saved = {"plan_type": "shop", "max_devices": 1, "screens": plan.pack_screens(
    ["كشف حساب", VCH, FIX, SUPPLY], [], inner=picks, kind_="shop")}
d2 = PlanDialog(None, "تعديل", current=saved)
check("ونافذة التعديل تعرض ما حُفظ وتفتح أقسامه", set(d2.checked_inner())
      == picks and {VCH, FIX, SUPPLY} == d2._opened
      and d2.values()["screens"] == saved["screens"], d2.values())
if OUT:
    d2.resize(660, 900)
    app.processEvents()
    d2.grab().save(f"{OUT}/plan_sections.png")

print("⑦ مستندٌ من قسمٍ غير مختار لا يُفتح للتعديل — ويُقال لماذا")
D = datetime.date.today().isoformat()
with db() as c:
    s_ = entities.add_entity(c, "مورد", "supplier", username="t",
                             vat_number="300000000000003")
    cu = entities.add_entity(c, "عميل", "customer", username="t")
    wo = inventory.create_return_stub(c, "9001", 10, 0, 0, .5, 12, "t")["id"]
    cart = [{"work_order_id": wo, "wage_override": 12}]
    buy = invoices.create_purchase(c, s_, cart, D, "t", apply_vat=False)["id"]
    inv = invoices.create_sale(c, cu, cart, D, "t", apply_vat=False)["id"]
    back = invoices.create_sale_return(c, cu, cart, D, "t", apply_vat=False)["id"]
    pay = vouchers.create_voucher(c, "payment", D, "t", entity_id=s_, rows=[
        {"kind": "cash", "amount": 5}])["id"]
    fx = fixing.create_fixing(c, cu, 5, 300, D, "t", kind="sell", karat=18,
                              orig_weight=5)["id"]
    cash = purchases.create_purchase(c, "expense", s_, "", 100, 0, D, "t",
                                     tax_treatment="exempt")["id"]


def refused(p, key, fn, doc):
    ERR.clear()
    w_ = window(p)
    try:
        getattr(real(w_, key), fn)(doc)
    except ValueError as e:
        ERR.append(str(e))
    w_.close()
    return any("غير مفعّل" in x for x in ERR), list(ERR)


for name, p, key, fn, doc in (
        ("مرتجع مبيعات", only(SALES, "فاتورة مبيعات"), SALES, "load_invoice",
         back),
        ("فاتورة مشتريات", only(BUYS, "مرتجع مشتريات"), BUYS, "load_invoice",
         buy),
        ("سند صرف", only(VCH, "سند قبض"), VCH, "load_document", pay),
        ("مبيعات تسكير", only(FIX, "تسكير نقد"), FIX, "load_document", fx),
        ("مشتريات نقدية", only(TAXP, "السجل"), TAXP, "load_document", cash)):
    ok, got = refused(p, key, fn, doc)
    check(f"«{name}»", ok, got)
ERR.clear()
w = window(only(SALES, "مرتجع مبيعات"))
scr = real(w, SALES)
scr.refresh()
scr.load_invoice(back)
check("ومستند القسم المختار يُفتح كالمعتاد", scr.editing_id == back
      and not ERR, ERR)
w.close()

print("⑧ أسماء القائمة وترتيبها المحفوظ")
p = only(VCH, "سند قبض")
w = window(p)
w._save_nav_layout()
txt = w._nav_layout_path().read_text(encoding="utf-8")
check("اسم القسم لا يُحفظ تسميةً", VCH in txt and "\"سند قبض\"" not in txt)
item(w, VCH).setText(0, "قبض المحل")
w._save_nav_layout()
w.close()
w = window(p)
check("واسمٌ وضعه المستخدم يبقى", item(w, VCH).text(0) == "قبض المحل")
item(w, VCH).setText(0, "سند قبض")
w._save_nav_layout()
w.close()
w = window(None)
check("ولو أُعطي الشاشة كلها بعدُ عاد اسمها", item(w, VCH).text(0) == VCH,
      item(w, VCH).text(0))
w.close()
w = window(p, sup=True)
check("والمدير العام بلا قيود", item(w, SALES).text(0) == SALES
      and real(w, SALES).kind.count() == 2)
w.close()
from ui.widgets import shortcuts  # noqa: E402

plan.set_current(only(VCH, "سند صرف"))
own = QtWidgets.QWidget()
check("ولا زرّ اختصارٍ لقسمٍ أو شاشةٍ خارج الخطة",
      shortcuts.buttons(own, shortcuts.SALES) == []
      and len(shortcuts.buttons(own, shortcuts.PURCHASES)) == 1)
plan.set_current(None)
check("وبلا خطة كل الاختصارات", len(shortcuts.buttons(
    own, shortcuts.SALES)) == len(shortcuts.SALES))

print(f"\n{len(OK)} ✔   {len(BAD)} ✘")
for n in BAD:
    print("   ✘", n)
sys.stdout.flush()
os._exit(1 if BAD else 0)
