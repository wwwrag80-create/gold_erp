# -*- coding: utf-8 -*-
"""كل حسابٍ جديد يعمل من أول لحظة — بكل نوعه (5.12.128).

    python3 tools/check_new_accounts.py [factory|shop|customer]

طلب صاحب النظام: «افحص كل شيء، وخاصةً عند إنشاء حسابات بكل نوعه، والحساب
الجديد يشتغل بدون مشاكل». بلا نوعٍ تُجرَّب الثلاثة معاً (كلٌّ في عمليةٍ
مستقلة)، وفي كلٍّ منها **دفترٌ فارغ وصلاحيات نوعه** كما يدخل العميل أول يوم:

  * الدخول الأول: قاعدته وحده، وشاشات نوعه، والرئيسية بلا خطأ.
  * من شاشة «التكويد الموحّد» نفسها: جهةٌ من كل نوع (عميل · مورد · شريك ·
    موظف · عامل · أخرى · نوعان ينشئهما المستخدم) — واحدةٌ برصيد افتتاحي
    وواحدةٌ بلا رصيد.
  * وكلٌّ منها يظهر في الحال في البحث العلوي وكل قائمة، ويقبل سند قبضٍ
    وصرفٍ ذهباً ونقداً، وبيعاً ومرتجعاً وشراءً ومرتجعه — وكشفه يساوي ذلك.
  * من «دليل الحسابات»: حسابٌ جديد تحت كل حسابٍ في الشجرة، ويقبل الذهب
    والنقد قبضاً وصرفاً؛ وصندوقٌ وحساب ذهبٍ جديدان يُختاران في السند.
  * التعديل ونقل النوع والحذف، ثم الدفتر كله متوازنٌ بلا ملاحظة.
"""
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
KINDS = ("factory", "shop", "customer")
if len(sys.argv) < 2:
    ps = [subprocess.Popen([sys.executable, __file__, k],
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                           text=True, encoding="utf-8") for k in KINDS]
    rc = 0
    for p in ps:
        out = p.communicate()[0]
        print("\n".join(x for x in out.splitlines()
                        if "propagateSizeHints" not in x))
        rc |= p.returncode
    sys.exit(1 if rc else 0)
KIND = sys.argv[1]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
T = tempfile.mkdtemp(prefix=f"newacc_{KIND}_")
os.environ["GOLD_ERP_DATA_DIR"] = os.environ["JADEITE_DATA_DIR"] = T
import config  # noqa: E402
from PyQt5 import QtCore, QtGui, QtWidgets  # noqa: E402

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
import main  # noqa: E402

for _l, f in main.prepare_steps():
    f()
from database.database import db  # noqa: E402
from models import doc_check, entities, inventory, self_audit  # noqa: E402
from models.journal import statement  # noqa: E402
from services import (invoice_share, login_flow, plan, storage,  # noqa: E402
                      tenant_db)
import ui.coa_screen as cs  # noqa: E402
import ui.entities_screen as es  # noqa: E402
import ui.purchase_invoices_screen as pis  # noqa: E402
import ui.sales_screen as ss  # noqa: E402
import ui.vouchers_screen as vs  # noqa: E402
from services import print_manager as pm  # noqa: E402
from ui import entity_type_dialog as etd, kit, tax_trade_kit as ttk  # noqa: E402
from ui.widgets import common  # noqa: E402

OK, BAD = [], []


def check(name, cond, info=""):
    (OK if cond else BAD).append(name)
    print(("  ✔ " if cond else "  ✘ ") + name
          + ("" if cond else f"   ← {str(info)[:700]}"), flush=True)


# ══ ما يراه المستخدم من رسائل ══
E, SAID = [], []


def _msg(parent, text, title="", kind="info", buttons=(), **k):
    (E if kind in ("error", "warn", "warning") else SAID).append(str(text))
    keys = [b[0] for b in buttons]
    return next((x for x in ("post", "yes", "ok") if x in keys),
                keys[0] if keys else "ok")


kit.message = common.kit.message = _msg
pm.preview_document = lambda *a, **k: None
invoice_share.ensure_published = lambda *a, **k: None
for m in (cs, es, pis, ss, vs, etd, common):
    for n, v in (("ask", True), ("confirm_post", True)):
        if hasattr(m, n):
            setattr(m, n, lambda *a, _v=v, **k: _v)
    if hasattr(m, "info"):
        m.info = lambda p, t, *a, **k: SAID.append(str(t))
    if hasattr(m, "posted"):
        m.posted = lambda p, t, *a, **k: SAID.append(str(t))
    if hasattr(m, "err"):
        m.err = lambda w, e, *a, **k: E.append(str(e))
storage.start_backup_worker = lambda *a, **k: None


def r2(v):
    return round(float(v or 0), 2)


def pump(n=3):
    for _ in range(n):
        app.processEvents()


print(f"══ حسابٌ جديد من نوع «{plan.TYPE_LABEL[KIND]}» ══")
TID = f"F-NEW-{KIND.upper()}"
plan.set_current({"type": KIND, "screens": plan.pack_screens(
    plan.PRESETS[KIND], plan.preset_subs(KIND))})
USER = login_flow._after_auth({"id": 7, "username": f"new_{KIND}",
                               "full_name": "حسابٌ جديد", "role": "factory",
                               "tenant_id": TID, "is_super": False},
                              f"new_{KIND}")
from ui.main_window import MainWindow  # noqa: E402

W = MainWindow(USER)
W.resize(1366, 768)
W.show()
pump()
check("الدخول الأول: قاعدته هو في مجلده وحده",
      TID in str(config.DB_PATH) and pathlib.Path(config.DB_PATH).exists()
      and tenant_db.active_tenant() == TID, config.DB_PATH)
names = {it.text(0).strip() for it in W._items.values()
         if it is not None and not it.isHidden()}
want = set(plan.PRESETS[KIND])
seen = {n for n in plan.ALL_SCREENS
        if any(n == x or x.endswith(n) for x in names)}
check("وفي قائمته شاشات نوعه كلها ولا غيرها", seen == want,
      (sorted(want - seen), sorted(seen - want)))
check("ولا أثر فيها لشاشة المدير العام",
      not any("الحسابات والإيقاف" in n for n in names), names)
with db(readonly=True) as c:
    check("ودفتره فارغ متوازن: شجرةٌ كاملة بلا قيدٍ ولا مستند",
          c.execute("SELECT COUNT(*) FROM accounts").fetchone()[0] > 100
          and c.execute("SELECT COUNT(*) FROM journal_entries"
                        ).fetchone()[0] == 0)


def scr(lazy):
    return getattr(lazy, "ensure", lambda: lazy)()


EN, VO, SA, PU, CO = (scr(getattr(W, n)) for n in (
    "entities_screen", "vouchers_screen", "sales_screen",
    "purchase_inv_screen", "coa_screen"))
check("شاشات التكويد والسندات والمبيعات والمشتريات والدليل تُبنى له",
      not any(isinstance(x, QtWidgets.QLabel) for x in (EN, VO, SA, PU, CO)),
      [x.text() for x in (EN, VO, SA, PU, CO)
       if isinstance(x, QtWidgets.QLabel)])

# ══ 1) جهةٌ من كل نوع من الشاشة نفسها ══
print("── جهات التعامل: كل نوع من شاشة «التكويد الموحّد»")
NEW = {}


def _new_type(self):
    self.plural.setText(NEW["plural"])
    self.label.setText(NEW["label"])
    self.side[NEW["side"]].setChecked(True)
    self.save()
    return self.result()


etd.NewEntityTypeDialog.exec_ = _new_type
for plural, label, side in (("مكاتب الصيانة", "مكتب صيانة", "asset"),
                            ("شركات الشحن", "شركة شحن", "liability")):
    NEW.update(plural=plural, label=label, side=side)
    E.clear()
    EN.b_new_type.click()
    check(f"نوعٌ جديد «{plural}» يُنشأ ويُختار في الحال",
          not E and EN.etype.currentText() in (plural, label)
          and entities.TYPE_LABELS[EN.etype.currentData()] == label,
          (E, EN.etype.currentText()))
TYPES = [EN.etype.itemData(i) for i in range(EN.etype.count())]
check("قائمة الأنواع: الستة وما أنشأه", len(TYPES) == 8, TYPES)
ROOTS = {"customer": "1600", "supplier": "2300", "partner": "3120",
         "employee": "1950", "worker": "1950", "other": "1650"}
PARTY = {}                      # (النوع، بافتتاحي؟) ← صفّ الجهة
for t in TYPES:
    lbl = entities.TYPE_LABELS[t]
    for opening in (False, True):
        E.clear()
        SAID.clear()
        EN.etype.setCurrentIndex(EN.etype.findData(t))
        name = f"{lbl} {'السابق' if opening else 'الجديد'}"
        EN.name.setText(name)
        EN.phone.setText("0500000000")
        if t == "supplier":
            EN.vat.setText("300000000000003")
        if t == "partner":
            EN.share.setValue(25)
        if t in ("employee", "worker"):
            EN.salary.setValue(3000)
        if opening:
            EN.open_cash.setValue(1000)
            EN.open_gold.setValue(20)
        EN.save()
        pump(1)
        with db(readonly=True) as c:
            row = c.execute(
                "SELECT e.*, a.code acode, a.is_postable post, a.is_active"
                " act, p.code pcode FROM entities e JOIN accounts a ON"
                " a.id=e.account_id JOIN accounts p ON p.id=a.parent_id"
                " WHERE e.name=? AND e.entity_type=? AND e.is_deleted=0",
                (name, t)).fetchone()
            root = ROOTS.get(t) or c.execute(
                "SELECT a.code FROM entity_types x JOIN accounts a ON"
                " a.id=x.account_id WHERE x.code=?", (t,)).fetchone()[0]
            bal = entities.balances(c, row["id"]) if row else None
            cap = entities.capital_balance(c, row["id"]) if row else None
        PARTY[t, opening] = row
        good = (row is not None and not E and row["pcode"] == root
                and row["post"] and row["act"] and SAID)
        if opening and good:
            if t == "partner":           # رأس ماله دائن · وجاريه صفر
                good = (r2(cap[0]), r2(cap[1])) in (
                    (-20.0, -1000.0), (20.0, 1000.0)) \
                    and tuple(map(r2, bal)) == (0.0, 0.0)
            else:
                good = sorted(map(r2, bal)) == [20.0, 1000.0]
        elif good:
            good = tuple(map(r2, bal)) == (0.0, 0.0)
        check(f"{lbl}{' برصيد افتتاحي' if opening else ''}: حُفظ وحسابه تحت"
              f" {root}", good, (E, dict(row) if row else None, bal, cap))
        check(f"  والخانات فُرّغت للاسم التالي",
              not EN.name.text() and not EN.open_cash.value()
              and not EN.salary.value() and not EN.vat.text())
E.clear()
EN.etype.setCurrentIndex(EN.etype.findData("customer"))
EN.name.setText("عميل الجديد")
EN.save()
check("والاسم المكرّر يُرفض برسالةٍ واضحة بلا حسابٍ زائد",
      len(E) == 1 and "نفس الاسم" in E[0], E)
EN.name.clear()

print("── وتظهر في الحال في كل مكان")
W._load_quick_index()
LE = W.quick.lineEdit()


def suggested(text):
    LE.clearFocus()
    LE.clear()
    QtWidgets.QApplication.sendEvent(
        LE, QtGui.QFocusEvent(QtCore.QEvent.FocusIn))
    for ch in text:
        QtWidgets.QApplication.sendEvent(LE, QtGui.QKeyEvent(
            QtCore.QEvent.KeyPress, 0, QtCore.Qt.NoModifier, ch))
    p = W.quick._proxy
    return [p.index(i, 0).data() for i in range(p.rowCount())]


miss = [r["name"] for r in PARTY.values()
        if not any(r["name"] in str(s) for s in suggested(r["name"]))]
check("البحث العلوي", not miss, miss)
for s in (VO, SA, PU, EN):
    s.refresh()
pump()
miss = [r["name"] for r in PARTY.values()
        if VO.account_combo.findData(r["account_id"]) < 0]
check("حساب السندات", not miss, miss)
for lb, s in (("المبيعات", SA), ("المشتريات", PU)):
    miss = [r["name"] for r in PARTY.values()
            if s.customer.findData(r["id"]) < 0]
    check(f"قائمة {lb}", not miss, miss)
EN.f_type.setCurrentIndex(0)
EN.f_search.clear()
EN.refresh()
with db(readonly=True) as c:
    listed = {e["name"] for g in [entities.directory(c)] for e in g}
check("دليل الجهات", {r["name"] for r in PARTY.values()} <= listed,
      {r["name"] for r in PARTY.values()} - listed)


# ══ 2) سندات · بيع · شراء على كلٍّ منها ══
def voucher(kind, acc_id, gold=0.0, cash=0.0, box=None, gacc=None):
    """سندٌ كما يكتبه المستخدم — يعيد ما ظهر من خطأ."""
    E.clear()
    SAID.clear()
    VO.kind.setCurrentIndex(VO.kind.findData(kind))
    VO.account_combo.setCurrentIndex(VO.account_combo.findData(acc_id))
    if gacc:
        VO.g_acc.setCurrentIndex(VO.g_acc.findData(gacc))
    if box:
        VO.c_target.setCurrentIndex(VO.c_target.findData(box))
    if gold:
        VO.g_weight.setValue(gold)
        VO.add_gold_row()
    if cash:
        VO.c_amount.setValue(cash)
        VO.add_cash_row()
    VO.save()
    pump(1)
    return list(E) or ([] if SAID else ["لا رسالة"])


def last(acc_id):
    with db(readonly=True) as c:
        rows = [r for r in statement(c, acc_id) if r.get("eid")]
        return (r2(rows[-1]["gbal"]), r2(rows[-1]["cbal"]),
                len(rows)) if rows else (0.0, 0.0, 0)


print("── سند قبضٍ وصرفٍ (ذهبٌ ونقد) على كل جهة")
for (t, opening), row in PARTY.items():
    a = row["account_id"]
    g0, c0, n0 = last(a)
    bad = voucher("payment", a, 5, 700)
    g1, c1, n1 = last(a)
    bad += voucher("receipt", a, 2, 300)
    g2, c2, n2 = last(a)
    with db(readonly=True) as c:
        k = entities.get_entity(c, row["id"])
        cap = entities.capital_balance(c, row["id"])
    check(f"{row['name']}: صرفٌ وقبضٌ يظهران في كشفه",
          not bad and c1 - c0 == 700 and c2 - c1 == -300
          and g1 > g0 and g2 < g1 and n2 - n0 >= 2,
          (bad, (g0, c0, n0), (g1, c1, n1), (g2, c2, n2), cap))

print("── بيعٌ ومرتجعه وشراءٌ ومرتجعه على كل جهة")
with db() as c:
    inventory.create_work_orders_batch(
        c, [{"wo_no": str(n), "model_no": "M1", "gold": 10,
             "small_stones": 0, "big_stones": 0, "wage_per_gram": 5}
            for n in range(7001, 7041)], "2026-01-01", USER["username"])
NO = iter(range(7001, 7041))
PNO = iter(range(8101, 8141))


def invoice(s, kind, party, no, w=0):
    E.clear()
    SAID.clear()
    s.refresh()
    s.clear_items()
    s.kind.setCurrentIndex(s.kind.findData(kind))
    s.customer.setCurrentIndex(s.customer.findData(party))
    if s.vat_check.isChecked():
        s.vat_check.setChecked(False)
    s.barcode.setText(str(no))
    s._wo_lookup()
    if w:
        s.line_gold.setValue(w)
        s.line_reg.setValue(w)
    s.line_wage.setValue(5)
    s.add_item()
    s.save()
    pump(1)
    return list(E)


for (t, opening), row in PARTY.items():
    if opening:
        continue
    a, p = row["account_id"], row["id"]
    g0, c0, _n = last(a)
    no, pn = next(NO), next(PNO)
    steps = []
    for s, kind, num, w in ((SA, "sale", no, 0), (SA, "sale_return", no, 0),
                            (PU, "sale_return", pn, 10),
                            (PU, "sale", pn, 10)):
        bad = invoice(s, kind, p, num, w)
        steps.append((bad, last(a)))
    v = [x[1] for x in steps]
    check(f"{row['name']}: الأربع تُرحَّل وتعود به إلى رصيده",
          not any(x[0] for x in steps)
          and r2(v[0][0] - g0) == 10 and r2(v[0][1] - c0) == 50
          and v[1][:2] == (g0, c0) and r2(v[2][0] - g0) == -10
          and v[3][:2] == (g0, c0), ((g0, c0), steps))

# ══ 2ب) والحساب الجديد من شاشات الفواتير نفسها («+ جديد») ══
print("── «+ جديد» من خانة الحساب في الفواتير: كل نوعٍ يُحفظ ويُختار فيها")
from ui.purchases_screen import NewSupplierDialog  # noqa: E402
from ui.tax_sales_screen import NewCustomerDialog  # noqa: E402
import ui.purchases_screen as ps_  # noqa: E402
import ui.tax_sales_screen as tss  # noqa: E402

for m in (ps_, tss):
    m.err = lambda w, e, *a, **k: E.append(str(e))


def _fill_new(self):
    if NEW.get("t") and hasattr(self, "type"):
        self.type.setCurrentIndex(self.type.findData(NEW["t"]))
    self.name.setText(NEW["name"])
    self.vat.setText(NEW.get("vat", ""))
    self.save()
    return self.result()


NewCustomerDialog.exec_ = NewSupplierDialog.exec_ = _fill_new
TS, TP = (scr(getattr(W, n)) for n in (
    "tax_sales_screen", "tax_purchases_screen"))
PC = ps_.PurchasesScreen(USER)
tabs = [("المبيعات", SA, SA.new_customer, lambda: SA.customer),
        ("المشتريات", PU, PU.new_customer, lambda: PU.customer)]
inv = TS._lazy.get(0)
tabs += [("المبيعات الضريبية", inv, inv.new_customer, lambda: inv.customer)]
for w in [TP] + TP.findChildren(QtWidgets.QWidget):
    if hasattr(w, "new_supplier") and hasattr(w, "supplier"):
        tabs.append(("المشتريات الضريبية", w, w.new_supplier,
                     lambda w=w: w.supplier))
        break
trade = [t for t in TYPES if t in entities.trade_types()]
for label, s, press, box in tabs:
    bad = []
    for t in trade:
        NEW.clear()
        NEW.update(t=t, name=f"{entities.TYPE_LABELS[t]} من {label}",
                   vat="300000000000003")
        E.clear()
        press()
        with db(readonly=True) as c:
            e = c.execute("SELECT * FROM entities WHERE name=? AND"
                          " entity_type=? AND is_deleted=0",
                          (NEW["name"], t)).fetchone()
        if E or e is None or box().currentData() != e["id"]:
            bad.append((t, E[:1], box().currentText()))
    check(f"{label}: {len(trade)} أنواع تُحفظ ويُختار حسابها في الحال",
          not bad, bad)
check("وشاشات المبيعات والمشتريات الأربع كلها جُرّبت", len(tabs) == 4,
      [x[0] for x in tabs])
NEW.clear()
NEW.update(name="مورد نقدي", vat="300000000000003")
E.clear()
PC.new_supplier()
check("المشتريات النقدية: «+ مورد» يُحفظ", not E and any(
    "مورد نقدي" in cb.currentText()
    for cb in PC.findChildren(QtWidgets.QComboBox)), E)

# ══ 2ج) كشفه وتقاريره ورابط المدير والرواتب ══
print("── كشف الحساب ورابط المدير والرواتب")
GL = scr(W.gl_screen)
import ui.general_ledger_screen as gls  # noqa: E402

gls.err = lambda w, e, *a, **k: E.append(str(e))
with db() as c:
    ALL = [dict(r) for r in c.execute(
        "SELECT e.name, e.entity_type t, a.id aid, a.code, a.name an"
        " FROM entities e JOIN accounts a ON a.id IN (e.account_id,"
        " e.capital_account_id) WHERE e.is_deleted=0 AND"
        " e.entity_type<>'internal' ORDER BY e.id")]
    from services import manager_web as mweb, models_web as mw  # noqa: E402

    TOK = mw.ensure_token(c)
    mw.set_enabled(c, True)
    mw.set_mode(c, "lan")
bad = []
for r in ALL:
    E.clear()
    GL.open_for_code(r["code"])
    if E or GL.account.currentData() != r["code"]:
        bad.append((r["an"], E[:1], GL.account.currentText()))
check(f"كشف حساب {len(ALL)} حساباً جديداً يُفتح", not bad, bad[:4])


def page(what, **q):
    r = mw.handle("GET", [TOK] + what.split("/"),
                  {k: str(v) for k, v in q.items()}, {}, b"")
    b = r["body"]
    b = b if isinstance(b, str) else b.decode("utf-8", "replace")
    return r.get("code", r.get("status", 200)), re.sub(
        r"<script.*?</script>", "", b, flags=re.S)


bad = []
for r in ALL:
    code, b = page("stmt", acc=r["aid"])
    if code != 200 or r["name"] not in b or "تعذّر" in b:
        bad.append((r["an"], code, b[:160]))
check("وكلها في رابط المدير بكشوفها", not bad, bad[:3])
with db(readonly=True) as c:
    miss = [r["name"] for r in PARTY.values() if not any(
        x.get("id") == r["id"] for x in mweb.api(
            c, ["party"], {"q": r["name"]}))]
check("وتُكتب في عمليات الرابط وتُقترح أسماؤها", not miss, miss)
from models import payroll  # noqa: E402

was = {t: last(PARTY[t, False]["account_id"])[1] for t in ("employee",)}
with db() as c:
    got = payroll.run_accrual(c, "2026-01", USER["username"],
                              entry_date="2026-01-31")
    names = {e["name"] for e in payroll.list_employees(c, active_only=True)}
check("الموظف والعامل الجديدان في الرواتب، وراتب الموظف يُستحقّ له",
      {"موظف الجديد", "عامل الجديد"} <= names and r2(last(
          PARTY["employee", False]["account_id"])[1] - was["employee"])
      == -3000, (got, names, was))

# ══ 3) دليل الحسابات: حسابٌ جديد تحت كل حساب ══
print("── دليل الحسابات: حسابٌ فرعي جديد تحت كل حسابٍ في الشجرة")


def _add_sub(self):
    self.name.setText(NEW["name"])
    return QtWidgets.QDialog.Accepted


cs.AddSubDialog.exec_ = _add_sub
with db(readonly=True) as c:
    PAR = [dict(r) for r in c.execute(
        "SELECT id, code, name, type, nature, is_active FROM accounts"
        " WHERE is_active=1 AND id NOT IN (SELECT account_id FROM entities"
        " WHERE account_id IS NOT NULL UNION SELECT capital_account_id FROM"
        " entities WHERE capital_account_id IS NOT NULL) ORDER BY code")]
MADE, bad = [], []
for p in PAR:
    NEW["name"] = f"فرعٌ جديد {p['code']}"
    E.clear()
    CO.add_sub(p["id"])
    with db(readonly=True) as c:
        a = c.execute("SELECT * FROM accounts WHERE name=?",
                      (NEW["name"],)).fetchone()
    if E or a is None or a["parent_id"] != p["id"] \
            or a["type"] != p["type"] or a["nature"] != p["nature"] \
            or not a["is_postable"] or a["balance_type"] != "both":
        bad.append((p["code"], E[:1], a and tuple(a)))
    else:
        MADE.append(dict(a))
check(f"{len(PAR)} حساباً تحت كل حساب: يُنشأ ويرث نوعه وطبيعته ويقبل"
      " الذهب والنقد", not bad and len(MADE) == len(PAR), bad[:4])
VO.refresh()
SA.refresh()
miss = [a["code"] for a in MADE if VO.account_combo.findData(a["id"]) < 0]
check("وتظهر كلها في قائمة السندات فوراً", not miss, miss[:20])
miss = [a["code"] for a in MADE[:3] + MADE[-3:]
        if not any(a["name"] in str(x) for x in suggested(a["name"]))]
check("وفي البحث العلوي", not miss, miss)
bad, seen_t = [], {}
for a in MADE:                    # من كل نوعٍ وتجميعيٍّ علوي: اثنان
    key = (a["type"], a["code"][:2])
    if seen_t.get(key, 0) >= 1:
        continue
    seen_t[key] = seen_t.get(key, 0) + 1
    e1 = voucher("payment", a["id"], 5, 700)
    m1 = last(a["id"])
    e2 = voucher("receipt", a["id"], 5, 700)
    m2 = last(a["id"])
    if e1 or e2 or m1[1] != 700 or m1[0] <= 0 or m2[:2] != (0.0, 0.0):
        bad.append((a["code"], a["name"], e1, e2, m1, m2))
check(f"وصرفٌ وقبضٌ ذهباً ونقداً على {sum(seen_t.values())} منها من كل"
      " مجموعةٍ ونوع", not bad, bad[:4])

print("── صندوقٌ وبنكٌ وحساب ذهبٍ جديد من زرّ «+ إضافة» في السند نفسه")


def _named(self):
    self.name.setText(NEW["name"])
    if hasattr(self, "b_bank"):
        (self.b_bank if NEW["bank"] else self.b_cash).setChecked(True)
    self._save()
    return self.result()


ttk.NewPayAccountDialog.exec_ = vs.NewGoldAccountDialog.exec_ = _named
cus = PARTY["customer", False]
for name, bank in (("صندوق الفرع الثاني", False), ("بنك الفرع", True)):
    NEW.update(name=name, bank=bank)
    E.clear()
    VO._new_cash_target()
    shown = VO.c_target.currentText()
    bad = E[:] + voucher("receipt", cus["account_id"], 0, 900,
                         box=VO.c_target.currentData())
    with db(readonly=True) as c:
        bid = c.execute("SELECT id FROM accounts WHERE name=?",
                        (name,)).fetchone()
    check(f"«{name}» يُضاف ويُختار ويُقبض فيه 900", not bad and name in shown
          and bid and last(bid[0])[1] == 900, (bad, shown))
NEW.update(name="الأمانات")
E.clear()
VO._new_gold_account()
gid, shown = VO.g_acc.currentData(), VO.g_acc.currentText()
bad = E[:] + voucher("receipt", cus["account_id"], 4, 0, gacc=gid)
check("«الأمانات» يُضاف ويُختار ويدخله الذهب", not bad and "الأمانات" in shown
      and last(gid)[0] > 0, (bad, shown, last(gid) if gid else None))

# ══ 4) تعديل · نقل نوع · حذف ══
print("── التعديل ونقل النوع والحذف")


def visible(name):
    """أين يظهر حسابٌ بهذا الاسم الآن: الدليل · السندات · البحث العلوي."""
    VO.refresh()
    CO.refresh()                  # كما تُفتح الشاشة — بلا إجبار
    m, tree, todo = CO.tree.model(), 0, [QtCore.QModelIndex()]
    while todo:
        up = todo.pop()
        for i in range(m.rowCount(up)):
            tree += any(name in str(m.index(i, k, up).data() or "")
                        for k in range(m.columnCount(up)))
            todo.append(m.index(i, 0, up))
    return (tree, sum(name in VO.account_combo.itemText(i)
                      for i in range(VO.account_combo.count())),
            sum(name in str(x) for x in suggested(name)))


def pick(eid):
    EN.f_type.setCurrentIndex(0)
    EN.refresh()
    for r in range(EN.table.rowCount()):
        EN.table.setCurrentCell(r, 0)
        if EN._current_id() == eid:
            return True
    return False


EDIT = {}
es.EntityEditDialog.exec_ = lambda self: QtWidgets.QDialog.Accepted
_vals = es.EntityEditDialog.values
es.EntityEditDialog.values = lambda self: dict(_vals(self), **EDIT)
for t in TYPES:
    row = PARTY[t, True]
    b0 = last(row["account_id"])[:2]
    EDIT.clear()
    EDIT["name"] = row["name"] + " المعدّل"
    E.clear()
    got = pick(row["id"])
    EN.edit_selected()
    with db(readonly=True) as c:
        e = entities.get_entity(c, row["id"])
        an = c.execute("SELECT name FROM accounts WHERE id=?",
                       (e["account_id"],)).fetchone()[0]
    check(f"تعديل اسم «{row['name']}» يتبعه حسابه ورصيده ثابت",
          got and not E and e["name"] == EDIT["name"] and e["name"] in an
          and last(e["account_id"])[:2] == b0
          and set(visible(e["name"])) == {2 if e["capital_account_id"] else 1},
          (got, E, an, visible(e["name"])))
row = PARTY["customer", True]
b0 = last(row["account_id"])[:2]
moved = []
for t in [x for x in TYPES if x != "partner"] + ["customer"]:
    EDIT.clear()
    EDIT["type"] = t
    if t in ("employee", "worker"):
        EDIT["salary"] = 3000
    if t == "supplier":
        EDIT["vat"] = "300000000000003"
    E.clear()
    pick(row["id"])
    EN.edit_selected()
    with db(readonly=True) as c:
        e = entities.get_entity(c, row["id"])
    if E or e["entity_type"] != t or last(e["account_id"])[:2] != b0:
        moved.append((t, E[:1], e["entity_type"], last(e["account_id"])))
check("جهةٌ تُنقل بين كل الأنواع وترجع — ورصيدها كما هو", not moved, moved)
E.clear()
got = pick(PARTY["customer", False]["id"])
EN.delete_selected()
check("جهةٌ لها حركة لا تُحذف — برسالةٍ واضحة", got and len(E) == 1, E)


bad = []
for t in TYPES:
    EN.etype.setCurrentIndex(EN.etype.findData(t))
    EN.name.setText(f"للحذف {entities.TYPE_LABELS[t]}")
    if t in ("customer", "x_1"):
        EN.open_cash.setValue(400)
    EN.vat.setText("300000000000003")
    EN.salary.setValue(3000)
    E.clear()
    EN.save()
    with db(readonly=True) as c:
        e = c.execute("SELECT * FROM entities WHERE name=? AND is_deleted=0",
                      (f"للحذف {entities.TYPE_LABELS[t]}",)).fetchone()
    if e is None or not pick(e["id"]):
        bad.append((t, "لم تُحفظ", E[:1]))
        continue
    was = visible(e["name"])
    EN.delete_selected()
    with db(readonly=True) as c:
        left = c.execute("SELECT COUNT(*) FROM entities WHERE id=? AND"
                         " is_deleted=0", (e["id"],)).fetchone()[0]
    now = visible(e["name"])
    if E or left or min(was) < 1 or max(now) > 0:
        bad.append((t, E[:1], left, was, now))
        continue
    EN.etype.setCurrentIndex(EN.etype.findData(t))      # ثم تُنشأ من جديد
    EN.name.setText(e["name"])
    EN.vat.setText("300000000000003")
    EN.salary.setValue(3000)
    EN.save()
    with db(readonly=True) as c:
        e2 = c.execute("SELECT * FROM entities WHERE name=? AND"
                       " is_deleted=0", (e["name"],)).fetchone()
        n = c.execute("SELECT COUNT(*) FROM accounts WHERE name LIKE ?",
                      (f"%{e['name']}%",)).fetchone()[0]
        b = e2 and tuple(map(r2, entities.balances(c, e2["id"])))
    if E or e2 is None or e2["account_id"] != e["account_id"] \
            or visible(e["name"]) != was or b != (0.0, 0.0) \
            or n != (2 if e["capital_account_id"] else 1) \
            or voucher("payment", e2["account_id"], 1, 50):
        bad.append((t, "بعد إعادة إنشائها", E[:1], n, b, visible(e["name"])))
check("وجهةٌ بلا حركة من كل نوعٍ تُحذف فتختفي من الدليل والسندات والبحث"
      " — وتُنشأ من جديد بحسابٍ واحد لا اثنين", not bad, bad)

EN.etype.setCurrentIndex(EN.etype.findData("customer"))
EN.name.setText("عميل المستعاد")
EN.save()
with db(readonly=True) as c:
    e = c.execute("SELECT * FROM entities WHERE name='عميل المستعاد'"
                  ).fetchone()
VO.refresh()
bad = voucher("payment", e["account_id"], 0, 250)
from models import doc_delete, doc_restore  # noqa: E402

with db() as c:
    eid = c.execute("SELECT MAX(id) FROM journal_entries").fetchone()[0]
    doc_delete.delete(c, eid, USER["username"], "تجربة")
E.clear()
pick(e["id"])
EN.delete_selected()
gone = visible("عميل المستعاد")
with db() as c:
    doc_restore.restore(c, eid, USER["username"])
check("سندٌ محذوف استُعيد بعد حذف صاحبه: يعود صاحبه بحسابه ورصيده",
      not bad and not E and gone == (0, 0, 0)
      and min(visible("عميل المستعاد")) == 1
      and last(e["account_id"])[1] == 250, (bad, E, gone))
EN.etype.setCurrentIndex(EN.etype.findData("other"))
EN.name.setText("جهة قديمة")
EN.open_cash.setValue(90)
EN.save()
with db() as c:                 # كما كانت الإصدارات السابقة تترك حسابها
    e = c.execute("SELECT * FROM entities WHERE name='جهة قديمة'").fetchone()
    entities.delete_entity(c, e["id"], "t")
    c.execute("UPDATE accounts SET is_active=1 WHERE id=?",
              (e["account_id"],))
E.clear()
CO.delete(e["account_id"])
check("وما بقي من حسابٍ لجهةٍ حُذفت في إصدارٍ سابق يُحذف من الدليل بلا خطأ",
      not E and visible("جهة قديمة") == (0, 0, 0), E)

from models import coa  # noqa: E402

EN.etype.setCurrentIndex(EN.etype.findData("customer"))
for _ in range(2):                     # أُنشئت فحُذفت فأُنشئت من جديد
    E.clear()
    EN.name.setText("عميل يعود")
    EN.save()
    with db(readonly=True) as c:
        e = c.execute("SELECT * FROM entities WHERE name='عميل يعود' AND"
                      " is_deleted=0").fetchone()
        n = c.execute("SELECT COUNT(*) FROM entities WHERE"
                      " name='عميل يعود'").fetchone()[0]
    if n == 1:
        pick(e["id"])
        EN.delete_selected()
with db() as c:
    coa.rename_account(c, e["account_id"], "عميل: عميل باسمٍ جديد", "t")
    e2 = c.execute("SELECT name FROM entities WHERE id=?",
                   (e["id"],)).fetchone()["name"]
check("واسم من حُذف ثم أُنشئ يُعدَّل من الدليل فيتبعه في كل الشاشات",
      n == 2 and not E and e2 == "عميل باسمٍ جديد"
      and visible("عميل يعود") == (0, 0, 0)
      and min(visible("عميل باسمٍ جديد")) == 1, (n, E, e2))
with db() as c:
    par = c.execute("SELECT parent_id p, name FROM accounts WHERE id=?",
                    (e["account_id"],)).fetchone()
    entities.delete_entity(c, e["id"], "t")
    try:
        a = coa.add_sub_account(c, par["p"], par["name"], "t")
    except ValueError as ex:
        a = {"id": str(ex)}
check("وإضافة حسابٍ من الدليل باسم من حُذف تنجح — لا «يوجد حساب بنفس"
      " الاسم» وهو لا يُرى", a["id"] == e["account_id"]
      and CO is not None, a)

# ══ 5) الدفتر كله ══
print("── الدفتر بعد ذلك كله")
with db(readonly=True) as c:
    un = c.execute(
        "SELECT e.id FROM journal_entries e JOIN journal_lines l ON"
        " l.entry_id=e.id WHERE e.is_deleted=0 GROUP BY e.id HAVING"
        " ABS(SUM(l.cash_debit-l.cash_credit))>0.005 OR"
        " ABS(SUM(l.gold_debit-l.gold_credit))>0.0005").fetchall()
    mis = doc_check.mismatches(c)
    aud = [x[1:3] for x in self_audit.scan(c) if x[0] == self_audit.ERROR]
    n = c.execute("SELECT COUNT(*) FROM journal_entries WHERE is_deleted=0"
                  ).fetchone()[0]
check(f"{n} قيداً كلها متوازنة", n > 60 and not un, un)
check("وكل مستندٍ يطابق قيده", not mis, mis[:3])
check("والمدقّق المحاسبي بلا خطأ", not aud, aud[:4])

print("── الخروج ثم الدخول من جديد: كل شيء كما هو")
with db(readonly=True) as c:
    B0 = c.execute("SELECT ROUND(SUM(cash_debit),2), ROUND(SUM(gold_debit),3)"
                   ", COUNT(*) FROM journal_lines").fetchone()[:]
W.close = lambda *a: True
W.hide()
tenant_db.clear_active_tenant()
other = login_flow._after_auth({"id": 8, "username": "other",
                                "role": "factory", "tenant_id": "F-OTHER",
                                "is_super": False}, "other")
with db(readonly=True) as c:
    clean = (c.execute("SELECT COUNT(*) FROM journal_entries").fetchone()[0],
             c.execute("SELECT COUNT(*) FROM entities WHERE entity_type"
                       "<>'internal'").fetchone()[0],
             c.execute("SELECT COUNT(*) FROM entity_types").fetchone()[0])
check("حسابٌ آخر على الجهاز نفسه لا يرى منه شيئاً", clean == (0, 0, 0), clean)
check("ولا أنواعَه التي أنشأها", len(entities.all_types()) == 6,
      entities.all_types())
login_flow._after_auth({"id": 7, "username": f"new_{KIND}", "role": "factory",
                        "tenant_id": TID, "is_super": False}, f"new_{KIND}")
with db(readonly=True) as c:
    B1 = c.execute("SELECT ROUND(SUM(cash_debit),2), ROUND(SUM(gold_debit),3)"
                   ", COUNT(*) FROM journal_lines").fetchone()[:]
check("وعند عودته أرقامه وأنواعه كما تركها", tuple(B0) == tuple(B1)
      and len(entities.all_types()) == 8, (tuple(B0), tuple(B1)))

print(f"\nالنتيجة «{plan.TYPE_LABEL[KIND]}»: {len(OK)} ✔   {len(BAD)} ✘")
for b in BAD:
    print("   ✘", b)
sys.stdout.flush()
shutil.rmtree(T, ignore_errors=True)
os._exit(1 if BAD else 0)
