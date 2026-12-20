"""حساب الذهب في سندات القبض والصرف (5.12.81).

    python3 tools/check_voucher_gold_account.py

* ذهب السند يُرحَّل إلى صندوق الكسر افتراضاً — بحركة عياره كما كان.
* ويُختار حساب ذهبٍ آخر (الأمانات مثلاً، أو حسابٌ جديد من «+ إضافة»):
  يدخله الذهب بمكافئه، ولكل سطرٍ وزنه الفعلي وعياره — وصناديق الكسر
  وعياراتها لا تتأثر.
* رصيد الحساب بعياراته تحت الخانة، والصرف منه يُنقصه.
* التعديل يُبقي حساب السند، ونقله بين الصندوق والحساب الآخر يعكس أثره.
* الذهب المشغول وايطالي/نواعم وحسابات الجهات لا تصلح حساب ذهبٍ للسند.
* فحص اتّساق المستندات وحارس المخزون يقبلانه، والحذف يُخرجه من الرصيد.
"""
import datetime
import os
import pathlib
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
os.environ["JADEITE_DATA_DIR"] = tempfile.mkdtemp(prefix="vgold_")
os.environ["JADEITE_STOCK_GUARD"] = "on"
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import main  # noqa: E402

for _l, f in main.prepare_steps():
    f()
from PyQt5 import QtWidgets  # noqa: E402

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
from database.database import db  # noqa: E402
from models import coa, doc_check, doc_delete, entities, vouchers  # noqa: E402
from models.accounts import GOLD_GROUP, SCRAP_BOX, acc_id  # noqa: E402
from models.inventory import scrap_actuals  # noqa: E402
from services import gold_math  # noqa: E402
from services.accounting_engine import account_balance  # noqa: E402

OK, BAD = [], []


def check(name, cond, info=""):
    (OK if cond else BAD).append(name)
    print(("  ✔ " if cond else "  ✘ ") + name + ("" if cond else f"  [{info}]"))


D = datetime.date.today().isoformat()
G = lambda w, k: {"kind": "gold", "weight": w, "karat": k}  # noqa: E731


def moves(c, vid):
    return c.execute("SELECT COUNT(*) FROM scrap_moves WHERE ref_table="
                     "'vouchers' AND ref_id=? AND is_deleted=0",
                     (vid,)).fetchone()[0]


def near(a, b):
    return abs(float(a) - float(b)) < 0.006


with db() as c:
    CUST = entities.add_entity(c, "عميل الأمانات", "customer", username="t")
    SCRAP = acc_id(c, SCRAP_BOX)
    AMANA = coa.add_sub_account(c, acc_id(c, GOLD_GROUP), "الأمانات", "t",
                                measurement="gold")["id"]

# ══ 1) الافتراضي: صندوق الكسر كما كان ══
print("── 1) صندوق الكسر افتراضاً")
with db() as c:
    s0 = scrap_actuals(c)
    r1 = vouchers.create_voucher(c, "receipt", D, "t", entity_id=CUST,
                                 rows=[G(10, 21)])
    v1 = c.execute("SELECT * FROM vouchers WHERE id=?", (r1["id"],)).fetchone()
    s1 = scrap_actuals(c)
    g_scrap, _ = account_balance(c, SCRAP)
    p1 = doc_check.voucher_problems(c, r1["id"])
check("بلا اختيار: الذهب في صندوق الكسر وحركة عياره",
      v1["gold_account_id"] is None and moves(c, r1["id"]) == 1
      and near(s1[21] - s0[21], 10)
      and near(g_scrap, gold_math.to_base_karat(10, 21)), (s0, s1, g_scrap))
check("وفحص الاتّساق سليم", p1 == [], p1)

# ══ 2) حساب الأمانات: الصندوق لا يتأثر ══
print("── 2) حسابٌ آخر (الأمانات)")
with db() as c:
    r2 = vouchers.create_voucher(c, "receipt", D, "t", entity_id=CUST,
                                 rows=[G(5, 21), G(3, 18)],
                                 gold_account_id=AMANA)
    v2 = c.execute("SELECT * FROM vouchers WHERE id=?", (r2["id"],)).fetchone()
    s2 = scrap_actuals(c)
    g_scrap2, _ = account_balance(c, SCRAP)
    g_am, _ = account_balance(c, AMANA)
    kb = vouchers.karat_balances(c, AMANA)
    p2 = doc_check.voucher_problems(c, r2["id"])
    lines = c.execute(
        "SELECT a.code, l.gold_debit, l.line_desc FROM journal_lines l"
        " JOIN accounts a ON a.id=l.account_id WHERE l.entry_id=?"
        " AND l.gold_debit>0", (r2["entry_id"],)).fetchall()
eq2 = gold_math.to_base_karat(5, 21) + gold_math.to_base_karat(3, 18)
check("الذهب في حساب الأمانات بمكافئه",
      v2["gold_account_id"] == AMANA and near(g_am, eq2), (g_am, eq2))
check("وصناديق الكسر وعياراتها لم تتأثر",
      s2 == s1 and near(g_scrap2, g_scrap) and moves(c, r2["id"]) == 0,
      (s1, s2))
check("ولكل سطرٍ في القيد وزنه الفعلي وعياره",
      len(lines) == 2 and all("وزن فعلي" in x["line_desc"] for x in lines)
      and any("عيار 21" in x["line_desc"] for x in lines)
      and any("عيار 18" in x["line_desc"] for x in lines), [dict(x) for x in lines])
check("رصيد الأمانات بعياراته (21: 5 · 18: 3)",
      near(kb.get(21, 0), 5) and near(kb.get(18, 0), 3), kb)
check("وفحص الاتّساق سليم", p2 == [], p2)

with db() as c:
    r3 = vouchers.create_voucher(c, "payment", D, "t", entity_id=CUST,
                                 rows=[G(2, 21)], gold_account_id=AMANA)
    kb3 = vouchers.karat_balances(c, AMANA)
    p3 = doc_check.voucher_problems(c, r3["id"])
check("سند صرفٍ من الأمانات يُنقص عياره (21: 3)",
      near(kb3.get(21, 0), 3) and near(kb3.get(18, 0), 3) and p3 == [],
      (kb3, p3))

# ══ 3) التعديل ══
print("── 3) التعديل في مكانه")
with db() as c:
    vouchers.update_voucher(c, r2["id"], "t", entity_id=CUST,
                            rows=[G(6, 21), G(3, 18)])
    v = c.execute("SELECT * FROM vouchers WHERE id=?", (r2["id"],)).fetchone()
    kb4 = vouchers.karat_balances(c, AMANA)
    s4 = scrap_actuals(c)
    p4 = doc_check.voucher_problems(c, r2["id"])
check("تعديلٌ بلا ذكر الحساب يُبقيه في الأمانات (21: 4)",
      v["gold_account_id"] == AMANA and near(kb4.get(21, 0), 4)
      and s4 == s1 and p4 == [], (kb4, s4, p4))
with db() as c:
    vouchers.update_voucher(c, r2["id"], "t", entity_id=CUST,
                            rows=[G(6, 21), G(3, 18)],
                            gold_account_id=SCRAP)
    v = c.execute("SELECT * FROM vouchers WHERE id=?", (r2["id"],)).fetchone()
    s5 = scrap_actuals(c)
    kb5 = vouchers.karat_balances(c, AMANA)
    p5 = doc_check.voucher_problems(c, r2["id"])
check("نقله إلى صندوق الكسر: يدخل الصندوق بعياراته ويخرج من الأمانات",
      v["gold_account_id"] is None and near(s5[21] - s1[21], 6)
      and near(s5[18] - s1[18], 3) and near(kb5.get(21, 0), -2)
      and p5 == [], (s5, kb5, p5))
with db() as c:
    vouchers.update_voucher(c, r2["id"], "t", entity_id=CUST,
                            rows=[G(6, 21), G(3, 18)],
                            gold_account_id=AMANA)
    s6 = scrap_actuals(c)
    p6 = doc_check.voucher_problems(c, r2["id"])
check("وإعادته إلى الأمانات تعكس أثره في الصندوق تماماً",
      all(near(s6[k], s1[k]) for k in s1) and p6 == [], (s1, s6, p6))

# ══ 4) ما لا يصلح ══
print("── 4) حساباتٌ لا تصلح")
for code, why in (("1200", "الذهب المشغول"), ("1210", "ايطالي/نواعم")):
    try:
        with db() as c:
            vouchers.create_voucher(c, "receipt", D, "t", entity_id=CUST,
                                    rows=[G(1, 21)],
                                    gold_account_id=acc_id(c, code))
        bad = False
    except ValueError:
        bad = True
    check(f"{why} ({code}) لا يُرحَّل إليه ذهب سند", bad)
try:
    with db() as c:
        cust_acc = entities.get_entity(c, CUST)["account_id"]
        vouchers.create_voucher(c, "receipt", D, "t", entity_id=CUST,
                                rows=[G(1, 21)], gold_account_id=cust_acc)
    bad = False
except ValueError:
    bad = True
check("ولا حساب جهة", bad)
with db(readonly=True) as c:
    codes = [r["code"] for r in vouchers.gold_accounts(c)]
check("القائمة: صندوق الكسر أولاً، والأمانات فيها، وبلا 1200 و1210",
      codes[:1] == [SCRAP_BOX] and "1200" not in codes and "1210" not in codes
      and any(r["id"] == AMANA for r in vouchers.gold_accounts(c)), codes)

# ══ 5) الحذف ══
with db() as c:
    eid = r3["entry_id"]
    doc_delete.delete(c, eid, "t", "تجربة")
    kb7 = vouchers.karat_balances(c, AMANA)
check("حذف سند الصرف يُخرجه من رصيد الأمانات (21: 6)",
      near(kb7.get(21, 0), 6), kb7)

# ══ 6) الشاشة ══
print("── 6) شاشة السندات")
import ui.vouchers_screen as vs  # noqa: E402
ERRS, POSTED = [], []
vs.err = lambda _p, e: ERRS.append(str(e))
vs.confirm_post = lambda *a, **k: True
vs.posted = lambda _p, msg, *a, **k: POSTED.append(msg)
vs.info = lambda *a, **k: None
USER = {"username": "t", "role": "admin"}
w = vs.VouchersScreen(USER)
w.refresh()
items = [w.g_acc.itemData(i) for i in range(w.g_acc.count())]
check("خانة «حساب الذهب» على صندوق الكسر افتراضاً، والأمانات في القائمة",
      w.g_acc.currentData() == SCRAP and AMANA in items, items)
check("وتحتها رصيده بعياراته",
      "عيار 21" in w.g_acc_bal.text(), w.g_acc_bal.text())
NEWID = []


def _fake_new(_p, _u=""):
    with db() as c:
        NEWID.append(coa.add_sub_account(c, acc_id(c, GOLD_GROUP),
                                         "مخزن المعرض", "t",
                                         measurement="gold")["id"])
    return NEWID[-1]


vs.new_gold_account = _fake_new
w._new_gold_account()
check("«+ إضافة» يُنشئ حساب ذهبٍ جديداً ويختاره",
      NEWID and w.g_acc.currentData() == NEWID[0], w.g_acc.currentData())
w.g_acc.setCurrentIndex(w.g_acc.findData(AMANA))
i = w.account_combo.findData(entities.get_entity(
    db(readonly=True).__enter__(), CUST)["account_id"])
w.account_combo.setCurrentIndex(i)
w.g_weight.setValue(4)
w.g_karat.setCurrentIndex(w.g_karat.findData(21))
w.add_gold_row()
st = w.draft_state()
check("المسوّدة تحفظ حساب الذهب", st and st.get("gold_account_id") == AMANA,
      st)
w.save()
with db(readonly=True) as c:
    last = c.execute("SELECT * FROM vouchers ORDER BY id DESC LIMIT 1"
                     ).fetchone()
    kb8 = vouchers.karat_balances(c, AMANA)
check("الترحيل من الشاشة إلى الأمانات",
      not ERRS and POSTED and last["gold_account_id"] == AMANA
      and near(kb8.get(21, 0), 10), (ERRS, POSTED, kb8))
check("والخانة تبقى على الأمانات للسند التالي، ورصيدها محدَّث",
      w.g_acc.currentData() == AMANA and "عيار 21: 10.00" in w.g_acc_bal.text(),
      w.g_acc_bal.text())
w.load_document(r1["id"])
check("فتح سندٍ رُحِّل إلى صندوق الكسر للتعديل يختار الصندوق",
      w.g_acc.currentData() == SCRAP and not ERRS, (w.g_acc.currentData(),
                                                     ERRS))
w.end_edit()
w.load_document(last["id"])
check("وفتح سند الأمانات يختار الأمانات", w.g_acc.currentData() == AMANA)
w.end_edit()

# ══ 7) العكس بمستندٍ جديد ══
print("── 7) عكس السند")
from models import reversal  # noqa: E402
with db() as c:
    s9 = scrap_actuals(c)
    reversal.reverse(c, last["entry_id"], "t")
    nv = c.execute("SELECT * FROM vouchers ORDER BY id DESC LIMIT 1"
                   ).fetchone()
    kb9 = vouchers.karat_balances(c, AMANA)
    s10 = scrap_actuals(c)
    p9 = doc_check.voucher_problems(c, nv["id"])
check("عكس سند الأمانات يبقى في الأمانات ولا يمسّ صناديق الكسر",
      nv["gold_account_id"] == AMANA and near(kb9.get(21, 0), 6)
      and s10 == s9 and moves(c, nv["id"]) == 0 and p9 == [],
      (dict(nv), kb9, s9, s10, p9))

print(f"\nالنتيجة: {len(OK)} ✔   {len(BAD)} ✘")
sys.exit(1 if BAD else 0)
