"""الأرصدة الافتتاحية للذهب والمخزون (5.11) — الجهة ثم الطريقة.

    python3 tools/check_opening_stock.py

* الجهة: أي حسابٍ في الدليل — ونوعه يحدّد ما يُدخل (نقد فقط · ذهب فقط).
* وزن وأجور: مدينٌ أو دائن — والطرف الموازن الأرصدة الافتتاحية (3900).
* عيارات: تُحوَّل إلى المكافئ.
* أرقام الباركود: بياناته المحفوظة من السنة السابقة تظهر تلقائياً، والطقم يدخل
  الذهب المشغول متاحاً للبيع، و0010 · 00010 تتكرّر وتدخل النواعم.
* والدفعة كلها في قيدٍ واحد معاملةً واحدة: خطأٌ في سطرٍ ← لا يُرحَّل شيء.
"""
import datetime
import os
import pathlib
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
T = tempfile.mkdtemp(prefix="opening_stock_")
os.environ["JADEITE_DATA_DIR"] = T
os.environ["GOLD_ERP_DATA_DIR"] = T
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import main  # noqa: E402
from PyQt5 import QtWidgets  # noqa: E402

from database.database import db  # noqa: E402
from models import inventory, opening_stock as ops  # noqa: E402
from models.accounts import acc_id  # noqa: E402
from models.entities import add_entity  # noqa: E402
from services import login_flow, tenant_db, work_year, year_db  # noqa: E402

OK, BAD = [], []


def check(name, cond, info=""):
    (OK if cond else BAD).append(name)
    print(("  ✔ " if cond else "  ✘ ") + name + ("" if cond else f"  [{info}]"))


tenant_db.set_active_tenant("factory-O-4444")
for _l, f in main.prepare_steps():
    f()
login_flow.bootstrap_tenant_db()
Y = datetime.date.today().year
D0 = datetime.date.today().isoformat()
with db() as c:
    CUST = add_entity(c, "عميل الافتتاحي", "customer", username="t")
    SUP = add_entity(c, "مصنع الافتتاحي", "supplier", vat_number="300000000000003",
                     username="t")
    inventory.create_work_orders_batch(c, [
        {"wo_no": "55001", "model_no": "MX7", "gold": 20, "small_stones": 1,
         "big_stones": 2, "wage_per_gram": 9, "discount_rate": 0.5}], D0, "t")
year_db.start_fresh_year(Y + 1, "t")
year_db.activate(Y + 1)
login_flow.bootstrap_tenant_db()
with db() as c:
    work_year.set_year(c, "t", Y + 1)
    CUST_ACC = c.execute("SELECT a.code FROM entities e JOIN accounts a"
                         " ON a.id=e.account_id WHERE e.id=?", (CUST,)).fetchone()[0]
    SUP_ACC = c.execute("SELECT a.code FROM entities e JOIN accounts a"
                        " ON a.id=e.account_id WHERE e.id=?", (SUP,)).fetchone()[0]
    CASH_ONLY = c.execute("SELECT code FROM accounts WHERE is_postable=1 AND"
                          " is_active=1 AND balance_type='cash' ORDER BY code"
                          " LIMIT 1").fetchone()
    CASH_ONLY = CASH_ONLY[0] if CASH_ONLY else None

print("── 1) بيانات الباركود")
with db(readonly=True) as c:
    r = ops.wo_info(c, "55001")
    check("من السنة السابقة: الموديل والأوزان والأجر",
          r["state"] == "prev" and r["row"]["model_no"] == "MX7"
          and abs(r["row"]["gold_weight"] - 20) < 1e-6
          and abs(r["row"]["big_stones"] - 2) < 1e-6
          and abs(r["row"]["wage_per_gram"] - 9) < 1e-6
          and r["year"] == Y, r)
    check("0010 و00010 تجميعيان", ops.wo_info(c, "0010")["state"] == "bulk"
          and ops.wo_info(c, "00010")["state"] == "bulk")
    check("ورقمٌ لا وجود له: جديد", ops.wo_info(c, "99999")["state"] == "new")
check("العيارات إلى المكافئ: 21×18 + 24×6 = 21 + 8",
      abs(ops.karat_eq18({21: 18, 24: 6}) - 29.0) < 1e-6,
      ops.karat_eq18({21: 18, 24: 6}))

print("── 2) الشاشة: الجهة ثم الطريقة")
app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
import ui.opening_stock_screen as S  # noqa: E402
S.ask = lambda *a, **k: True
S.info = lambda *a, **k: None
# 5.12.90: بعد الترحيل تُعرض المعاينة والطباعة بقالب العملية
POSTED = []
S.posted = lambda _p, m, t=None, i=None, **k: POSTED.append((t, i, k))
ERRS = []
S.err = lambda _p, e: ERRS.append(str(e))
w = S.OpeningStockScreen({"username": "t"})
w.refresh()
codes = [w.party.itemData(i) for i in range(w.party.count())]
with db(readonly=True) as c:
    n_post = c.execute("SELECT COUNT(*) FROM accounts WHERE is_postable=1"
                       " AND is_active=1").fetchone()[0]
check("الجهة: كل حسابات الدليل القابلة للحركة",
      CUST_ACC in codes and SUP_ACC in codes and "1200" in codes
      and len([x for x in codes if x]) == n_post, (len(codes), n_post))


def pick(code):
    i = next(i for i in range(w.party.count()) if w.party.itemData(i) == code)
    w.party.setCurrentIndex(i)


w.set_method(S.M_WEIGHT)
w.add_weight()
check("بلا جهة: «اختر الجهة أولاً»", ERRS and "الجهة" in ERRS[-1], ERRS)
pick("1200")
check("الذهب المشغول ← أرقام الباركود تلقائياً", w.pages.currentIndex() == S.M_WO)
w.method_btns[S.M_WEIGHT].click()
check("ويُختار غيرها بلا ارتداد", w.pages.currentIndex() == S.M_WEIGHT)
if CASH_ONLY:
    pick(CASH_ONLY)
    check("حسابٌ نقدي: الذهب والعيارات مغلقة",
          not w.w_gold.isEnabled() and not w.method_btns[S.M_KARAT].isEnabled()
          and w.w_wage.isEnabled())

print("── 3) وزن وأجور · عيارات")
pick(CUST_ACC)
w.set_method(S.M_WEIGHT)
w.w_gold.setValue(100)
w.w_wage.setValue(5000)
w.w_side.deb.setChecked(True)
w.add_weight()
pick(SUP_ACC)
w.w_gold.setValue(40)
w.w_wage.setValue(1200)
w.w_side.cre.setChecked(True)
w.add_weight()
pick(SUP_ACC)
w.set_method(S.M_KARAT)
w.k_spins[21].setValue(18)
w.k_spins[24].setValue(6)
w.k_side.cre.setChecked(True)
w.add_karat()
check("ثلاثة أسطر جهات", len(w.lines) == 3, w.lines)
check("العميل مدين ذهباً وأجوراً", w.lines[0]["gold"] == 100 and w.lines[0]["cash"] == 5000,
      w.lines[0])
check("المصنع دائن ذهباً وأجوراً", w.lines[1]["gold"] == -40 and w.lines[1]["cash"] == -1200,
      w.lines[1])
check("والعيارات دائنة بالمكافئ", abs(w.lines[2]["gold"] + 29) < 1e-6
      and "عيار 21" in w.lines[2]["detail"], w.lines[2])

print("── 4) أرقام الباركود")
w.set_method(S.M_WO)
check("الجهة مفتوحة في أرقام الباركود: أي حسابٍ يقبل الذهب (5.12.86)",
      w.party.isEnabled() and w.party.currentData() == "1200",
      w.party.currentData())
pick("1200")
w.o_no.setText("55001")
w.lookup_wo()
check("كتابة الرقم تُظهر بياناته", w.o_model.text() == "MX7"
      and abs(w.o_gold.value() - 20) < 1e-6 and abs(w.o_big.value() - 2) < 1e-6
      and abs(w.o_wage.value() - 9) < 1e-6 and "المحفوظة" in w.o_state.text(),
      (w.o_model.text(), w.o_gold.value(), w.o_state.text()))
w.add_wo()
w.o_no.setText("55001")
w.lookup_wo()
w.add_wo()
check("ولا يتكرّر الرقم العادي", len(w.wos) == 1 and "مضاف" in ERRS[-1], ERRS[-1:])
for no, g in (("0010", 5), ("0010", 7), ("00010", 3)):
    w.o_no.setText(no)
    w.lookup_wo()
    w.o_gold.setValue(g)
    w.add_wo()
check("و0010 · 00010 يتكرّران", len(w.wos) == 4, [x["wo_no"] for x in w.wos])
w.o_no.setText("66001")
w.lookup_wo()
check("رقمٌ جديد: يُطلب إدخال بياناته", "جديد" in w.o_state.text())
w.o_model.setText("MN1")
w.o_gold.setValue(8)
w.add_wo()
w.render()
check("الدفعة: 3 جهات + 5 أرقام", w.grid.rowCount() == 8, w.grid.rowCount())

print("── 5) الترحيل")
with db(readonly=True) as c:
    je0 = c.execute("SELECT COUNT(*) FROM journal_entries").fetchone()[0]
w.post()
check("رُحّلت بلا خطأ", not w.lines and not w.wos, ERRS[-1:])
check("وتُعرض طباعة العملية بقيودها كلها", len(POSTED) == 1
      and POSTED[0][0] == "opening_entry" and POSTED[0][1]
      and len(POSTED[0][2]["entries"]) == 2, POSTED)


def bal(c, code):
    r = c.execute("SELECT COALESCE(SUM(gold_debit-gold_credit),0) g,"
                  " COALESCE(SUM(cash_debit-cash_credit),0) m FROM journal_lines l"
                  " JOIN journal_entries e ON e.id=l.entry_id AND e.is_deleted=0"
                  " WHERE l.account_id=?", (acc_id(c, code),)).fetchone()
    return round(r["g"], 3), round(r["m"], 2)


with db(readonly=True) as c:
    check("قيدان: أرصدة الجهات · أرقام الباركود",
          c.execute("SELECT COUNT(*) FROM journal_entries").fetchone()[0] == je0 + 2)
    check("العميل: +100 ذهب · +5000 أجور", bal(c, CUST_ACC) == (100, 5000), bal(c, CUST_ACC))
    check("المصنع: −(40+29) ذهب · −1200 أجور", bal(c, SUP_ACC) == (-69, -1200),
          bal(c, SUP_ACC))
    reg = inventory.gold_math.registered_weight(20, 1, 2, 0.5) + 8
    check("الذهب المشغول: الطقمان بوزنهما المقيد", abs(bal(c, "1200")[0] - reg) < 1e-3,
          (bal(c, "1200"), reg))
    from models import stock_home
    ita = stock_home.italian_account(c)
    it = c.execute("SELECT COALESCE(SUM(gold_debit-gold_credit),0) FROM journal_lines"
                   " WHERE account_id=?", (ita,)).fetchone()[0]
    check("النواعم: 5 + 7 + 3", abs(it - 15) < 1e-6, it)
    tot = c.execute("SELECT ROUND(SUM(gold_debit-gold_credit),3),"
                    " ROUND(SUM(cash_debit-cash_credit),2) FROM journal_lines").fetchone()
    check("القيود متوازنة ذهباً ونقداً", abs(tot[0]) < 1e-6 and abs(tot[1]) < 1e-6, tuple(tot))
    wo = c.execute("SELECT * FROM work_orders WHERE work_order_no='55001'").fetchone()
    check("الطقم 55001 في المخزن متاحاً للبيع، بموديله",
          wo and wo["status"] == "in_stock" and wo["model_no"] == "MX7"
          and abs(wo["wage_per_gram"] - 9) < 1e-6)
    b = c.execute("SELECT registered_weight FROM work_orders WHERE work_order_no='0010'"
                  ).fetchone()
    check("والرقم التجميعي 0010 رصيده 12", b and abs(b[0] - 12) < 1e-6, b and b[0])
with db(readonly=True) as c:
    check("بعد الترحيل: 55001 «مسجّلٌ في هذه السنة»",
          ops.wo_info(c, "55001")["state"] == "used")

print("── 6) كلّه أو لا شيء")
with db(readonly=True) as c:
    je1 = c.execute("SELECT COUNT(*) FROM journal_entries").fetchone()[0]
try:
    with db() as c:
        ops.post(c, [{"code": CUST_ACC, "gold": 5, "cash": 0, "desc": "x"}],
                 [{"wo_no": "55001", "gold": 3, "small_stones": 0, "big_stones": 0}],
                 D0, "t")
    failed = False
except Exception:
    failed = True
with db(readonly=True) as c:
    je2 = c.execute("SELECT COUNT(*) FROM journal_entries").fetchone()[0]
check("رقمٌ مكرّر يُلغي الدفعة كلها", failed and je2 == je1, (failed, je1, je2))

print("── 7) أرقام الباركود لأي حسابٍ أنشأه صاحب النظام (5.12.86)")
from models import accounts as _ac  # noqa: E402
from models import invoices as inv  # noqa: E402
with db() as c:
    grp = c.execute("SELECT id FROM accounts WHERE code='1020'").fetchone()[0]
    c.execute("INSERT INTO accounts(code,name,type,parent_id,is_postable,"
              "is_active,balance_type) VALUES('1295','ذهب المعرض','asset',?,1,1,"
              "'both')", (grp,))
    exp = c.execute("SELECT parent_id FROM accounts WHERE code='3900'"
                    ).fetchone()[0]
    c.execute("INSERT INTO accounts(code,name,type,parent_id,is_postable,"
              "is_active,balance_type) VALUES('3995','بضاعة أمانة','equity',?,1,"
              "1,'gold')", (exp,))
    g1200 = bal(c, "1200")[0]
ERRS.clear()
w.refresh()
w.set_method(S.M_WO)


def add(no, gold, code, model="MZ"):
    pick(code)
    w.o_no.setText(no)
    w.lookup_wo()
    w.o_model.setText(model)
    w.o_gold.setValue(gold)
    w.add_wo()


add("77001", 10, "1295")
check("اختيار حسابٍ أنشأته لا يُرجعك إلى الذهب المشغول",
      w.pages.currentIndex() == S.M_WO and w.party.currentData() == "1295"
      and "ذهب المعرض" in w.party_hint.text(), w.party_hint.text())
add("77002", 6, "1295")
add("77003", 4, "3995")
add("77004", 3, "1200")
add("0010", 2, "1295")
w.render()
seen = [w.grid.item(r, 0).text() for r in range(w.grid.rowCount())]
check("والدفعة تُظهر حساب كل رقم", seen == ["ذهب المعرض", "ذهب المعرض",
      "بضاعة أمانة", seen[3], "النواعم"]
      and seen[3].startswith("الذهب المشغول"), seen)
check("بلا أخطاء", not ERRS, ERRS)
for bad, word in (("3900", "الموازن"), ("1310", "الكسر"), ("1210", "الايطالي")):
    add("77099", 1, bad)
    check(f"والحساب {bad} يُرفض بسببه", len(w.wos) == 5 and ERRS
          and word in ERRS[-1], (len(w.wos), ERRS[-1:]))
ERRS.clear()
w.o_no.clear()
w.post()
check("رُحّلت", not w.wos and not ERRS, ERRS)
with db(readonly=True) as c:
    check("كل حسابٍ فيه وزن أطقمه", bal(c, "1295")[0] == 16
          and bal(c, "3995")[0] == 4
          and abs(bal(c, "1200")[0] - g1200 - 3) < 1e-6,
          (bal(c, "1295"), bal(c, "3995"), bal(c, "1200"), g1200))
    homes = {r[0]: r[1] for r in c.execute(
        "SELECT w.work_order_no, a.code FROM work_orders w JOIN accounts a ON"
        " a.id=w.stock_account_id WHERE w.work_order_no LIKE '7700%'")}
    check("وبيت كل طقمٍ حسابُه", homes == {"77001": "1295", "77002": "1295",
          "77003": "3995", "77004": "1200"}, homes)
    check("والحسابان في قائمة المخازن عند تعديل الدفعة",
          {"1295", "3995"} <= {r["code"] for r in inventory.dest_accounts(c)})
with db() as c:
    ids = {r["work_order_no"]: r["id"] for r in c.execute(
        "SELECT id, work_order_no FROM work_orders WHERE work_order_no IN"
        " ('77001','77003')")}
    s = inv.create_sale(c, CUST, [
        {"work_order_id": ids["77001"], "wage_per_gram": 10},
        {"work_order_id": ids["77003"], "wage_per_gram": 10}],
        w.date.date().toString("yyyy-MM-dd"), "t", apply_vat=False)
with db(readonly=True) as c:
    check("والبيع يُخرج كل طقمٍ من حسابه هو", bal(c, "1295")[0] == 6
          and bal(c, "3995")[0] == 0
          and abs(bal(c, "1200")[0] - g1200 - 3) < 1e-6,
          (bal(c, "1295"), bal(c, "3995"), bal(c, "1200")))
    from models import stock_guard as sg
    wk = sg.worked(c)
    check("والذهب المشغول ما زال مطابقاً لخزنته", abs(wk["diff"]) < 1e-6, wk)
    e = c.execute("SELECT w.entry_id FROM work_orders w WHERE"
                  " work_order_no='77002'").fetchone()[0]
    rows = [dict(r) for r in c.execute(
        "SELECT * FROM wo_batch_lines WHERE entry_id=? ORDER BY seq", (e,))]
with db() as c:
    inventory.update_supply_batch(c, e, [
        {"line_id": r["id"], "wo_no": r["wo_no"], "model_no": r["model_no"],
         "gold": 7 if r["wo_no"] == "77002" else r["gold"],
         "small_stones": 0, "big_stones": 0,
         "discount_rate": r["discount_rate"],
         "wage_per_gram": r["wage_per_gram"]} for r in rows],
        w.date.date().toString("yyyy-MM-dd"), "t")
with db(readonly=True) as c:
    check("وتعديل وزن رقمٍ في دفعته يُعدّل حسابه هو", bal(c, "1295")[0] == 7,
          (bal(c, "1295"), bal(c, "1200")))
from models import stocktake as _st  # noqa: E402
with db(readonly=True) as c:
    b0 = (bal(c, "1295")[0], bal(c, "1200")[0])
    live = [r[0] for r in c.execute(
        "SELECT work_order_no FROM work_orders WHERE is_deleted=0 AND"
        " status='in_stock' AND work_order_no<>'77002'")]
with db() as c:
    _st.create_itemized_reconcile(c, live, w.date.date().toString(
        "yyyy-MM-dd"), "t")
with db(readonly=True) as c:
    b1 = (bal(c, "1295")[0], bal(c, "1200")[0])
    check("وعجز الجرد يخرج من حساب الطقم المفقود لا من الذهب المشغول",
          b1 == (b0[0] - 7, b0[1]), (b0, b1))
from services import year_db as _yd  # noqa: E402
_real = _yd.prev_in_stock
_yd.prev_in_stock = lambda: [
    {"work_order_no": f"7800{k}", "model_no": "MP", "gold_weight": 5,
     "small_stones": 0, "big_stones": 0, "discount_rate": 0.5,
     "wage_per_gram": 7, "home_code": hc}
    for k, hc in enumerate(("1295", "", "9999", "1310"), 1)]
w.import_prev_stock()
_yd.prev_in_stock = _real
check("واستيراد خزنة السنة السابقة يُعيد كل طقمٍ إلى حسابه نفسه",
      [x["code"] for x in w.wos] == ["1295", "1200", "1200", "1200"],
      [x["code"] for x in w.wos])
w.wos.clear()
import ui.opening_balances_screen as B  # noqa: E402
b = B.OpeningBalancesScreen({"username": "t"})
b.refresh()
for code, want in (("1295", True), ("1200", True), ("3900", False)):
    i = next(i for i in range(b.account.count())
             if b.account.itemData(i) == code)
    b.account.setCurrentIndex(i)
    check(f"شاشة «تهيئة أول المدة»: قسم أرقام الباركود للحساب {code}: "
          + ("يظهر" if want else "لا يظهر"),
          b.wo_box.isVisibleTo(b) is want)

print(f"\nالنتيجة: {len(OK)} ✔   {len(BAD)} ✘")
sys.exit(1 if BAD else 0)
