# -*- coding: utf-8 -*-
"""الانتقال إلى سنةٍ جديدة وأرصدتها الافتتاحية: بلا خطأٍ ولا تكرار (5.12.91).

    python3 tools/check_new_year_opening.py

طلب صاحب النظام: «تأكّد أن الانتقال إلى سنةٍ جديدة لا يكون فيه أخطاء أو
تكرارات أو فشل في أي شيء، وركّز على الأرصدة الافتتاحية».

سنةٌ كاملة بحركتها (بيع · بيع جزء · مرتجع · 0010 · حسابٌ آخر) ← سنةٌ جديدة ←
استيراد الخزنة وترحيلها ← البيع منها، ثم ما كان يفسد: رقمٌ بأرقامٍ عربية،
ترحيلٌ مرتين، انقطاعٌ أثناء البدء، وسجلّ سنواتٍ تالف أو مشغول.
"""
import datetime
import json
import os
import pathlib
import sqlite3
import sys
import tempfile
import time

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
T = tempfile.mkdtemp(prefix="new_year_")
os.environ["JADEITE_DATA_DIR"] = T
os.environ["GOLD_ERP_DATA_DIR"] = T
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import main  # noqa: E402
from PyQt5 import QtCore, QtWidgets  # noqa: E402

from database.database import db  # noqa: E402
from models import inventory as inv, invoices, opening_docs as od  # noqa: E402
from models import opening_stock as ops  # noqa: E402
from models.entities import add_entity  # noqa: E402
from services import login_flow, tenant_db, work_year, year_db  # noqa: E402

OK, BAD = [], []


def check(name, cond, info=""):
    (OK if cond else BAD).append(name)
    print(("  ✔ " if cond else "  ✘ ") + name + ("" if cond else f"  [{info}]"))


tenant_db.set_active_tenant("factory-Y-7070")
for _l, f in main.prepare_steps():
    f()
login_flow.bootstrap_tenant_db()
app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
Y = datetime.date.today().year - 1
N = 1500


def ln(no, model, gold, small=0.0, big=0.0):
    return {"wo_no": no, "model_no": model, "gold": gold,
            "small_stones": small, "big_stones": big, "wage_per_gram": 7,
            "discount_rate": .5}


def wid(c, no):
    return inv.get_wo_by_no(c, no)["id"]


def bal(c, code):
    r = c.execute(
        "SELECT ROUND(SUM(l.gold_debit-l.gold_credit),3),"
        " ROUND(SUM(l.cash_debit-l.cash_credit),2) FROM journal_lines l"
        " JOIN journal_entries e ON e.id=l.entry_id AND e.is_deleted=0"
        " JOIN accounts a ON a.id=l.account_id WHERE a.code=?",
        (code,)).fetchone()
    return (r[0] or 0.0, r[1] or 0.0)


def trial(c):
    return tuple(round(v or 0, 2) for v in c.execute(
        "SELECT SUM(l.gold_debit-l.gold_credit), SUM(l.cash_debit-"
        "l.cash_credit) FROM journal_lines l JOIN journal_entries e ON"
        " e.id=l.entry_id AND e.is_deleted=0").fetchone())


def new_year(y):
    year_db.start_fresh_year(y, "t", start=f"{y}-01-01")
    year_db.activate(y)
    login_flow.bootstrap_tenant_db()
    with db() as c:
        work_year.set_year(c, "t", y)


# ══ سنة Y: 1500 طقمٍ في حسابين، وبيعٌ كامل وجزء ومرتجع، و0010 ══
with db() as c:
    WHO = add_entity(c, "محل النور", "customer", username="t")
    WHO_CODE = c.execute("SELECT a.code FROM entities e JOIN accounts a ON"
                         " a.id=e.account_id WHERE e.id=?",
                         (WHO,)).fetchone()[0]
    c.execute("INSERT INTO accounts(code,name,type,parent_id,is_postable,"
              "is_active,balance_type) SELECT '1295','معرض الرياض',type,"
              "parent_id,1,1,'both' FROM accounts WHERE code='1200'")
    ROOM = c.execute("SELECT id FROM accounts WHERE code='1295'").fetchone()[0]
    for k in range(0, N, 500):
        inv.create_work_orders_batch(c, [
            ln(str(1000 + i), f"K{i % 30}", 10 + i % 7, .4, 1)
            for i in range(k, k + 500)], f"{Y}-02-01", "t",
            dest_account_id=ROOM if k == 1000 else None)
    inv.create_work_orders_batch(c, [ln("0010", "", 80)], f"{Y}-02-02", "t")
    invoices.create_sale(c, WHO, [{"work_order_id": wid(c, "1000")},
                                  {"work_order_id": wid(c, "1001"),
                                   "weight": 4},
                                  {"work_order_id": wid(c, "1002")}],
                         f"{Y}-06-01", "t", apply_vat=False)
    invoices.create_sale_return(c, WHO, [{"work_order_id": wid(c, "1002")}],
                                f"{Y}-07-01", "t", apply_vat=False)
with db(readonly=True) as c:
    OLD = {k: bal(c, k) for k in ("1200", "1295", "1210", WHO_CODE)}
    LEFT = {r[0]: round(r[1], 3) for r in c.execute(
        "SELECT work_order_no, COALESCE(remaining_weight, registered_weight)"
        " FROM work_orders WHERE is_deleted=0 AND status='in_stock' AND"
        " COALESCE(is_bulk,0)=0")}
MAIN = pathlib.Path(str(year_db.main_db_path()))


def dump(p):
    c = sqlite3.connect(f"file:{p}?mode=ro", uri=True)
    try:
        return hash("\n".join(c.iterdump()))
    finally:
        c.close()


H0 = dump(MAIN)

print("── 1) الانقطاع أثناء بدء السنة: لا تعلق السنة ولا يضيع شيء")
_save = year_db._save


def _cut(_reg):
    raise OSError("انقطعت الكهرباء")


year_db._save = _cut
try:
    year_db.start_fresh_year(Y + 1, "t")
    cut = False
except OSError:
    cut = True
year_db._save = _save
check("انقطع بين إنشاء القاعدة وتسجيلها: السنة ليست في القائمة", cut
      and year_db.fresh_years() == [] and year_db.year_db_path(Y + 1).exists())
try:
    new_year(Y + 1)
    e1 = ""
except Exception as e:                           # noqa: BLE001
    e1 = repr(e)
check("وبدؤها ثانيةً ينجح (كان يُرفض: «مستقلةٌ من قبل»)", not e1
      and year_db.fresh_years() == [Y + 1]
      and tenant_db.active_year() == Y + 1, e1)
check("والسنة السابقة لم تُمسّ حرفاً", dump(MAIN) == H0)

print("── 2) سجلّ السنوات: تلفُه أو انشغاله لا يُخفي سنة")
REG = year_db._reg_path()
good = REG.read_text(encoding="utf-8")
REG.write_text("", encoding="utf-8")
year_db._LAST.clear()                    # كأن البرنامج فُتح الآن
check("ملفٌّ تالف: يُقرأ من نسخته", year_db.fresh_years() == [Y + 1])
year_db.set_user_year("other", Y)
R = json.loads(REG.read_text(encoding="utf-8"))
check("وأول حفظٍ بعده يُصلحه ولا يمحو السنوات", R["fresh"] == [Y + 1]
      and R["work"].get("other") == Y and R["starts"], R)
REG.write_text("{", encoding="utf-8")
year_db._bak_path().write_text("", encoding="utf-8")
year_db._LAST.clear()
check("وتلفا معاً: السنوات من قواعدها", year_db.fresh_years() == [Y + 1])
year_db._save(json.loads(good))
_rt, HELD = pathlib.Path.read_text, [0]


def _held(self, *a, **k):
    if HELD[0] > 0 and self.name == REG.name:
        HELD[0] -= 1
        raise PermissionError(13, "in use")
    return _rt(self, *a, **k)


pathlib.Path.read_text = _held
_rep = os.replace


def _busy(a, b):
    if str(b).endswith(REG.name):
        raise PermissionError(13, "in use")
    return _rep(a, b)


HELD[0], os.replace = 99, _busy
t0 = time.perf_counter()
seen = year_db.fresh_years()
year_db.set_user_year("t", Y + 1)
sec = time.perf_counter() - t0
HELD[0], os.replace = 0, _rep
pathlib.Path.read_text = _rt
R = json.loads(REG.read_text(encoding="utf-8"))
check("ومشغولٌ الآن (ويندوز): السنوات ظاهرة، ويُحفظ فيه ولا تُمحى، وبلا"
      " انتظار", seen == [Y + 1] and R["fresh"] == [Y + 1]
      and R["work"]["t"] == Y + 1 and R["starts"] and sec < 0.5
      and not list(REG.parent.glob("*.tmp")), (seen, R, sec))

print(f"── 3) استيراد خزنة {Y} وترحيلها ({N} طقم)")
import ui.opening_balances_screen as B  # noqa: E402
import ui.opening_stock_screen as S  # noqa: E402

ERRS, INFO, ASKED, POSTED = [], [], [], []
for m in (S, B):
    m.err = lambda _p, e: ERRS.append(str(e))
    m.ask = lambda _p, t, *a: ASKED.append(t) or True
    m.posted = lambda *a, **k: POSTED.append((a, k))
S.info = lambda _p, t, *a: INFO.append(t)
s = S.OpeningStockScreen({"username": "t"})
s.refresh()
check("التاريخ يبدأ بأول السنة الجديدة لا بيوم الإدخال",
      s.date.date().toString("yyyy-MM-dd") == f"{Y + 1}-01-01")
t0 = time.perf_counter()
s.import_prev_stock()
sec = time.perf_counter() - t0
check(f"كل ما في الخزنة وحده، وبلا انتظار ({sec:.2f} ث)", not ERRS
      and {w["wo_no"] for w in s.wos} == set(LEFT) and sec < 3,
      (len(s.wos), len(LEFT), sec, ERRS))
reg = {w["wo_no"]: s._wo_reg(w) for w in s.wos}
check("طقمٌ بِيع جزءٌ منه: بوزنه الباقي لا كاملاً",
      abs(reg["1001"] - LEFT["1001"]) < 0.002
      and "1 بِيع جزءٌ منه" in INFO[-1], (reg.get("1001"), LEFT["1001"]))
check("ويُذكَّر برصيد 0010 لأنه وزنٌ لا أطقم", "0010: 80.00" in INFO[-1],
      INFO[-1])
s.import_prev_stock()
check("والضغط مرةً ثانية لا يكرّر", len(s.wos) == len(LEFT))
ASKED.clear()
s.post()
check("رُحّلت، والسؤال بلا تنبيه تكرار", not ERRS and not s.wos
      and "تكرار" not in ASKED[-1], (ERRS, ASKED))
with db(readonly=True) as c:
    NEW = {k: bal(c, k) for k in ("1200", "1295")}
    n = c.execute("SELECT COUNT(*), COUNT(DISTINCT work_order_no) FROM"
                  " work_orders WHERE is_deleted=0 AND"
                  " COALESCE(is_bulk,0)=0").fetchone()
    tb = trial(c)
check("رصيد كل حسابٍ أول الجديدة = آخر السابقة", all(
    abs(NEW[k][0] - OLD[k][0]) < 0.01 for k in NEW), (NEW, OLD))
check("وكل رقمٍ مرةً واحدة", n[0] == n[1] == len(LEFT), tuple(n))
check("والقيود متوازنة", tb == (0.0, 0.0), tb)
s.import_prev_stock()
check("والاستيراد بعد الترحيل: «أُدخلت من قبل» ولا سطر", not s.wos
      and "أُدخلت من قبل" in INFO[-1], (len(s.wos), INFO[-1]))

print("── 4) لا يدخل الطقم مرتين بأي كتابةٍ لرقمه")
s._select_party("1200")
s.set_method(S.M_WO)


def add(no, gold=5):
    ERRS.clear()
    s.o_no.setText(no)
    s.lookup_wo()
    s.o_gold.setValue(gold)
    s.add_wo()
    return ERRS[-1] if ERRS else ""


bad = [x for x in ("1005", " 1005 ", "١٠٠٥", "۱۰۰۵")
       if "مسجّلٌ في هذه السنة" not in add(x)]
check("1005 و«١٠٠٥» و« 1005 » رقمٌ واحد — تُرفض كلها", not bad and not s.wos,
      (bad, s.wos))
check("و«٠٠١٠» هو 0010 نفسه", add("٠٠١٠", 80) == "" and s.wos[-1]["bulk"]
      and s.wos[-1]["wo_no"] == "0010", s.wos)
try:
    with db() as c:
        inv.opening_stock_batch(c, [ln("١٠٠٦", "K", 5)], f"{Y + 1}-01-01", "t")
    r1 = "دخل"
except ValueError as e:
    r1 = str(e)
try:
    with db() as c:
        inv.create_work_orders_batch(c, [ln("١٠٠٧", "K", 5)],
                                     f"{Y + 1}-01-02", "t")
    r2 = "دخل"
except ValueError as e:
    r2 = str(e)
check("والتوريد والترحيل نفسهما يرفضانه", "مستخدم" in r1 and "مستخدم" in r2,
      (r1, r2))
with db(readonly=True) as c:
    check("والبيع بـ«١٠٠٥» يجد الطقم 1005",
          inv.get_wo_by_no(c, "١٠٠٥")["work_order_no"] == "1005")

print("── 5) الرصيد نفسه مرتين: لا يمرّ صامتاً")
ASKED.clear()
s.post()                                 # 0010 أول مرة
first = ASKED[-1]
add("0010", 80)
s.post()
check("0010 مرةً ثانية: يُنبَّه في سؤال الترحيل نفسه", "تكرار" not in first
      and "0010 له رصيد افتتاحي مرحّل من قبل: 80.00" in ASKED[-1], ASKED)


def party(gold, cash, code=WHO_CODE, name="محل النور"):
    s.lines.append({"code": code, "name": name, "method": "وزن وأجور",
                    "detail": "—", "gold": gold, "cash": cash,
                    "desc": "رصيد افتتاحي"})


party(*OLD[WHO_CODE])
s.post()
one = ASKED[-1]
party(*OLD[WHO_CODE])
s.post()
check("والعميل: أول مرة بلا تنبيه، والثانية تقول رصيده المرحّل",
      "تكرار" not in one and "محل النور» له رصيد افتتاحي" in ASKED[-1],
      (one, ASKED[-1]))
party(3, 0)
party(3, 0)
s.lines[0]["code"] = s.lines[1]["code"] = "1100"
ASKED.clear()
s.post()
check("وسطران متطابقان في الدفعة نفسها", "مكرّر في هذه الدفعة" in ASKED[-1],
      ASKED[-1])
ASKED.clear()
s.lines, s.wos = [], []
party(500, 0, "1295", "معرض الرياض")
s.post()
check("ووزن الخزنة مباشرةً فوق أطقمها", "معرض الرياض» له رصيد" in ASKED[-1],
      ASKED[-1])
b = B.OpeningBalancesScreen({"username": "t"})
b.refresh()
b.rows = [{"code": WHO_CODE, "name": "محل النور", "cash": 10, "gold": 0,
           "desc": ""}]
ASKED.clear()
b.save()
check("وشاشة «أرصدة أول المدة» تنبّه كذلك وتبدأ بأول السنة",
      "محل النور» له رصيد" in ASKED[-1] and not ERRS
      and b.date.date().toString("yyyy-MM-dd") == f"{Y + 1}-01-01",
      (ASKED, ERRS))
S.ask = lambda _p, t, *a: False
party(1, 1)
with db(readonly=True) as c:
    k0 = len(od.operations(c))
s.post()
with db(readonly=True) as c:
    k1 = len(od.operations(c))
check("ومن قال «لا»: لا يُرحَّل شيء وتبقى الدفعة أمامه", k0 == k1
      and len(s.lines) == 1, (k0, k1))
S.ask = lambda _p, t, *a: True
s.lines = []

print("── 6) دفعةٌ فيها خطأ: كلها أو لا شيء")
with db(readonly=True) as c:
    before = (bal(c, "1200"), c.execute(
        "SELECT COUNT(*) FROM work_orders").fetchone()[0])
try:
    with db() as c:
        ops.post(c, [{"code": WHO_CODE, "gold": 5, "cash": 0}],
                 [ln("9001", "K", 5), ln("1005", "K", 5)], f"{Y + 1}-01-01",
                 "t")
    r3 = "دخلت"
except ValueError as e:
    r3 = str(e)
with db(readonly=True) as c:
    after = (bal(c, "1200"), c.execute(
        "SELECT COUNT(*) FROM work_orders").fetchone()[0])
check("رقمٌ مكرّر في آخرها يُلغيها كلها", "مستخدم" in r3 and before == after,
      (r3, before, after))
s.date.setDate(QtCore.QDate(Y, 12, 31))
party(5, 5)
ERRS.clear()
s.post()
check("وتاريخٌ من السنة السابقة يُرفض برسالةٍ وتبقى الدفعة",
      ERRS and str(Y + 1) in ERRS[-1] and len(s.lines) == 1, ERRS)
s.lines = []

print("── 7) العمل بعد الانتقال")
with db() as c:
    sale = invoices.create_sale(c, WHO, [
        {"work_order_id": wid(c, "1001")}, {"work_order_id": wid(c, "1300")}],
        f"{Y + 1}-02-01", "t", apply_vat=False)
    sold = c.execute("SELECT work_order_no, status FROM work_orders WHERE"
                     " work_order_no IN ('1001','1300')").fetchall()
    tb = trial(c)
check("تُباع الأطقم المستوردة، ومنها ما بقي من المباع جزؤه",
      all(r[1] == "sold" for r in sold) and tb == (0.0, 0.0), (sold, tb))
s.import_prev_stock()
check("والمباع في الجديدة لا يعود بالاستيراد", not s.wos, len(s.wos))
check("والسنة السابقة ما زالت كما هي", dump(MAIN) == H0)
new_year(Y + 2)
with db(readonly=True) as c:
    r = {x["work_order_no"] for x in ops.prev_stock(c)}
    clean = c.execute("SELECT COUNT(*) FROM journal_entries").fetchone()[0]
check(f"وسنة {Y + 2} بعدها: خزنتها ما بقي في {Y + 1} وحده", clean == 0
      and r == set(LEFT) - {"1001", "1300"}, (clean, len(r), len(LEFT)))
try:
    year_db.start_fresh_year(Y + 2, "t")
    r4 = "بُدئت"
except ValueError as e:
    r4 = str(e)
check("ولا تُبدأ سنةٌ مرتين", "مستقلةٌ من قبل" in r4
      and year_db.fresh_years() == [Y + 1, Y + 2], r4)
year_db._save({"fresh": [Y + 2], "work": {}})
try:
    year_db.start_fresh_year(Y + 1, "t")
    r5 = "بُدئت"
except ValueError as e:
    r5 = str(e)
check("وسنةٌ فيها عملٌ سقطت من القائمة تعود إليها ولا تُفرَّغ",
      "أُعيدت إلى القائمة" in r5 and year_db.fresh_years() == [Y + 1, Y + 2]
      and year_db._has_moves(year_db.year_db_path(Y + 1)), r5)

print(f"\nالنتيجة: {len(OK)} ✔   {len(BAD)} ✘")
sys.exit(1 if BAD else 0)
