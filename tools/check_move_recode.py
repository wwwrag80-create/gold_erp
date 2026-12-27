# -*- coding: utf-8 -*-
"""5.12.114 — نقل الحساب في الدليل يرقّم كوده من نفسه، وأعيرة حساب الذهب في
السندات.

طلب المستخدم: «عندما أنقل أي حساب في شاشة دليل الحسابات إلى حساب آخر يتم إعادة
ترقيم الكود تحت الحساب تلقائياً» · «في سندات القبض والصرف يظهر في لوحة الذهب
تحت الحساب العيارات 18 و21 و22 و24 التي في الحساب المختار … لأي حساب يكون له
عياراته مثل صندوق الكسر».

    python3 tools/check_move_recode.py
"""
import datetime
import json
import os
import pathlib
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
os.environ["JADEITE_DATA_DIR"] = tempfile.mkdtemp(prefix="mv_")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import main  # noqa: E402

for _l, f in main.prepare_steps():
    f()
from PyQt5 import QtWidgets  # noqa: E402

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
from database.database import db  # noqa: E402
from models import (closing, coa, customer_board as cb, entities,  # noqa: E402
                    entity_types, fiscal, journal, opening_stock, vouchers)
from models import accounts as acts  # noqa: E402
from models.accounts import acc_id  # noqa: E402
from services import gold_math, manager_web as mweb  # noqa: E402
from services.accounting_engine import account_balance  # noqa: E402

D = datetime.date.today().isoformat()
OK, BAD = [], []


def check(name, cond, info=""):
    (OK if cond else BAD).append(name)
    print(("  ✔ " if cond else "  ✘ ") + name + ("" if cond else f"  [{info}]"))


def code(c, aid):
    return c.execute("SELECT code FROM accounts WHERE id=?",
                     (aid,)).fetchone()[0]


def ent(c, name, kind="customer"):
    e = entities.add_entity(c, name, kind, username="t")
    e = e if isinstance(e, int) else e["id"]
    return e, c.execute("SELECT account_id FROM entities WHERE id=?",
                        (e,)).fetchone()[0]


def move(c, aid, to):
    return coa.move_account(c, aid, to, "t", recode=True)


def G(w, k):
    return {"kind": "gold", "weight": w, "karat": k}


def C(a):
    return {"kind": "cash", "amount": a}


print("── 1) الكود يتبع مكانه")
with db() as c:
    K = [ent(c, f"عميل {i}") for i in range(1, 5)]
    root = acc_id(c, "1600")
    grp = coa.add_sub_account(c, root, "عملاء الرميزان", "t")["id"]
    vouchers.create_voucher(c, "payment", D, "t", entity_id=K[1][0],
                            rows=[C(500), G(4, 21)])
    b0 = account_balance(c, K[1][1])
    want = coa.move_preview(c, K[1][1], grp)[0]
    r = move(c, K[1][1], grp)
    gc = code(c, grp)
    check("عميلٌ نُقل تحت مجموعة: كوده من كودها", r["code"] == gc + "01"
          and code(c, K[1][1]) == gc + "01", (gc, r["code"]))
    check("وهو ما عُرض قبل النقل", want == r["code"], (want, r["code"]))
    check("ورصيده وحركته كما هي", account_balance(c, K[1][1]) == b0, b0)
    r = move(c, K[2][1], grp)
    check("والذي يليه بعده", r["code"] == gc + "02", r["code"])
    old = code(c, K[3][1])
    r = move(c, K[1][1], root)
    check("وعودته إلى «العملاء»: بعد آخر عميل (1604 ← 1605)",
          r["code"] == str(int(old) + 1), (old, r["code"]))
    n = ent(c, "عميل جديد بعد النقل")[1]
    check("والعميل الجديد يكمل التسلسل نفسه",
          code(c, n) == str(int(old) + 2), code(c, n))

print("── 2) مجموعةٌ بما تحتها")
with db() as c:
    top = coa.add_sub_account(c, acc_id(c, "1030"), "تجار السوق", "t")["id"]
    kid = coa.add_sub_account(c, top, "تاجر أول", "t")["id"]
    sub = coa.add_sub_account(c, top, "تجار جدة", "t")["id"]
    deep = coa.add_sub_account(c, sub, "تاجر جدة", "t")["id"]
    # نُقل من قبل بكوده القديم (بلا ترقيم)
    odd = coa.add_sub_account(c, acc_id(c, "2010"), "تاجر قديم", "t")["id"]
    coa.move_account(c, odd, top, "t")
    r = move(c, top, grp)
    g = r["code"]
    got = {x: code(c, x) for x in (kid, sub, deep, odd)}
    check("المجموعة وكل ما تحتها بكودٍ من كودها",
          g.startswith(gc) and got[kid] == g + "01" and got[sub] == g + "02"
          and got[deep] == g + "0201", (g, got))
    check("وما كان تحتها بكودٍ غريب أخذ كوداً منها", got[odd] == g + "03", got)
    dup = c.execute("SELECT code FROM accounts GROUP BY code HAVING"
                    " COUNT(*)>1").fetchall()
    check("ولا كود مكرر", not dup, [d[0] for d in dup])

print("── 3) ما يقرؤه النظام بكوده يبقى")
with db() as c:
    x = acc_id(c, "5830")
    r = move(c, x, acc_id(c, "5050"))
    check("حسابٌ من حسابات البرنامج يُنقل بكوده بلا رفض",
          r["code"] == "5830" and r["kept"] and "بقي الكود" in r["message"], r)
    own = coa.add_sub_account(c, acc_id(c, "5830"), "حسابي", "t")["id"]
    r = move(c, own, acc_id(c, "5050"))
    check("وما أضفته تحته يُرقَّم", r["code"].startswith("5050"), r["code"])

print("── 4) الصناديق والبنوك وما حُفظ بالكود")
with db() as c:
    cash = acts.create_pay_account(c, "صندوق المعرض", "cash", "t")
    bank = acts.create_pay_account(c, "بنك الراجحي", "bank", "t")
    cc, bc = code(c, cash), code(c, bank)
    v = vouchers.create_voucher(c, "receipt", D, "t", entity_id=K[0][0],
                                rows=[C(700)], cash_account_code=bc)
    fiscal.set_setting(c, "mw_boxes", json.dumps(
        [{"id": "b1", "name": "البنوك", "codes": ["1500", bc]}],
        ensure_ascii=False), "t")
    fiscal.set_setting(c, "sale_source_account", bc, "t")
    boxes = coa.add_sub_account(c, acc_id(c, "1010"), "نقدية الفروع", "t")["id"]
    r1 = move(c, bank, boxes)
    r2 = move(c, cash, boxes)
    check("البنك يُرقَّم تحت مجموعته", r1["code"] == code(c, boxes) + "01",
          r1["code"])
    check("والصندوق يبقى 14xx فيُكتب «نقداً» لا «بنكي»", r2["code"] == cc
          and acts.resolve_pay(c, None, cash)[0] == "cash", (r2["code"], cc))
    row = c.execute("SELECT * FROM vouchers WHERE id=?",
                    (v["id"],)).fetchone()
    check("السند القديم يتبع كود بنكه الجديد",
          row["cash_account_code"] == r1["code"], row["cash_account_code"])
    vouchers.update_voucher(c, v["id"], "t", entity_id=K[0][0],
                            rows=[C(750)])
    check("ويُعدَّل فيبقى على البنك نفسه",
          account_balance(c, bank)[1] == 750.0, account_balance(c, bank))
    check("وصناديق رابط المدير وآخر اختيارٍ في الشاشات تتبعه",
          json.loads(fiscal.get_setting(c, "mw_boxes", ""))[0]["codes"]
          == ["1500", r1["code"]]
          and fiscal.get_setting(c, "sale_source_account", "") == r1["code"],
          (fiscal.get_setting(c, "mw_boxes", ""),
           fiscal.get_setting(c, "sale_source_account", "")))
    vault = coa.add_sub_account(c, acc_id(c, "1020"), "خزنة المعرض", "t")
    vg = coa.add_sub_account(c, acc_id(c, "1020"), "خزائن الفروع", "t")["id"]
    r = move(c, vault["id"], vg)
    check("وطقمٌ من سنةٍ سابقة يجد حسابه باسمه بعد تغيّر كوده",
          opening_stock.home_for(c, vault["code"], "خزنة المعرض")[0]
          == r["code"], (vault["code"], r["code"]))

print("── 5) الشاشة")
import ui.coa_screen as cs  # noqa: E402

SAID, ERRS = [], []
cs.info = lambda _p, m, *a, **k: SAID.append(m)
cs.err = lambda _p, e: ERRS.append(str(e))
USER = {"username": "admin", "role": "admin", "id": 1}
with db(readonly=True) as c:
    acc = coa.get_account(c, K[0][1])
    dlg = cs.MoveAccountDialog(None, acc, coa.move_targets(c, K[0][1]),
                               coa.get_account(c, acc["parent_id"]))
    nxt = coa.move_preview(c, K[0][1], grp)[0]
dlg.combo.setCurrentIndex(dlg.combo.findData(grp))
check("النافذة تعرض الكود الجديد قبل النقل بلا خيارٍ يُؤشَّر عليه",
      nxt in dlg.new_code.text() and acc["code"] in dlg.new_code.text()
      and not dlg.findChildren(QtWidgets.QCheckBox), dlg.new_code.text())


class _Dlg(cs.MoveAccountDialog):
    def exec_(self):
        self.combo.setCurrentIndex(self.combo.findData(grp))
        return QtWidgets.QDialog.Accepted


cs.MoveAccountDialog = _Dlg
s = cs.CoaScreen(USER)
s.move(K[0][1])
with db(readonly=True) as c:
    check("والنقل من الشاشة يرقّمه", code(c, K[0][1]) == nxt and not ERRS
          and SAID and nxt in SAID[-1], (code(c, K[0][1]), ERRS, SAID))

print("── 6) جهةٌ جديدة من التكويد الموحّد في «المبيعات والسداد»")
with db() as c:
    ty = entity_types.create(c, "مكاتب الصيانة", "مكتب صيانة", "asset",
                             username="t")
    M1, M1a = ent(c, "مكتب الأمل", ty)
    M2, M2a = ent(c, "مكتب النور", ty)
with db(readonly=True) as c:
    check("تظهر باسمها وتحتها حساباتها — قبل أي حركة",
          (ty, "مكاتب الصيانة") in cb.party_types(c)
          and [m["name"] for m in cb.shown_members(c, ty)]
          == ["مكتب الأمل", "مكتب النور"],
          cb.party_types(c))
with db() as c:
    r = move(c, K[2][1], entity_types.get(ty)["account_id"])
    check("وعميلٌ نُقل إليها في الدليل يصير منها بكودٍ من كودها",
          r["code"] == entity_types.get(ty)["parent_code"] + "03"
          and "عميل 3" in [m["name"] for m in cb.shown_members(c, ty)],
          r["code"])

print("── 7) أعيرة حساب الذهب في السندات")
with db() as c:
    A = coa.add_sub_account(c, acc_id(c, "1020"), "الأمانات", "t")
    eq = round(gold_math.to_base_karat(10, 21)
               + gold_math.to_base_karat(5, 24), 3)
    closing.create_opening_entry(c, [
        {"code": A["code"], "gold": eq, "cash": 0,
         "desc": closing.OPENING_KARATS_PREFIX
         + "عيار 21: 10.00 · عيار 24: 5.00", "karats": {21: 10, 24: 5}}],
        D, "t", "")

    def same(want):
        kb = vouchers.karat_balances(c, A["id"])
        tot = sum(gold_math.to_base_karat(w, k) for k, w in kb.items())
        return (all(abs(kb[k] - w) < 0.006 for k, w in want.items())
                and abs(tot - account_balance(c, A["id"])[0]) < 0.011, kb)
    ok, kb = same({18: 0, 21: 10, 22: 0, 24: 5})
    check("رصيده الافتتاحي بعياراته، والأربعة كلها حاضرة", ok, kb)
    vouchers.create_voucher(c, "receipt", D, "t", entity_id=K[0][0],
                            rows=[G(7, 22), G(3, 18)],
                            gold_account_id=A["id"])
    ok, kb = same({18: 3, 21: 10, 22: 7, 24: 5})
    check("وسندٌ هو حساب ذهبه", ok, kb)
    s0 = vouchers.karat_balances(c)
    vouchers.create_voucher(c, "payment", D, "t", account_id=A["id"],
                            rows=[G(2, 21)])
    ok, kb = same({18: 3, 21: 12, 22: 7, 24: 5})
    check("وسندٌ هو طرفه: ما خرج من الكسر دخله بعياره", ok
          and abs(s0[21] - vouchers.karat_balances(c)[21] - 2) < 0.001, kb)
    e18 = gold_math.to_base_karat(6, 24)
    journal.manual_entry(c, D, "تحويل", [
        {"account_id": A["id"], "gold_credit": e18},
        {"account_id": acc_id(c, "1100"), "gold_debit": e18}], "t", karat=24)
    ok, kb = same({18: 3, 21: 12, 22: 7, 24: -1})
    check("والقيد اليدوي بعياره", ok, kb)
import ui.vouchers_screen as vs  # noqa: E402

w = vs.VouchersScreen(USER)
w.refresh()
w.g_acc.setCurrentIndex(w.g_acc.findData(A["id"]))
txt = {k: lb.text() for k, lb in w.g_kt.items()}
check("الشاشة: الأعيرة الأربعة تحت حساب الذهب المختار",
      list(txt) == [18, 21, 22, 24] and txt[21].endswith("12.00")
      and txt[22].endswith("7.00") and txt[18].endswith("3.00"), txt)
w.g_acc.setCurrentIndex(0)
check("وتتغيّر مع الحساب، والصفر ظاهرٌ لا مخفي",
      w.g_kt[22].text().endswith("0.00") and w.g_kt[21].text() != txt[21],
      {k: lb.text() for k, lb in w.g_kt.items()})
print("── 8) نقد الحساب المختار بإشارته")
with db() as c:
    vouchers.create_voucher(c, "payment", D, "t", entity_id=K[0][0],
                            rows=[C(300)], cash_account_code=code(c, cash))
w.refresh()


def cash_text(cd):
    w.c_target.setCurrentIndex(w.c_target.findData(cd))
    return w.c_acc_bal.text(), w.c_acc_bal.property("has")


with db(readonly=True) as c:
    cc, bc = code(c, cash), code(c, bank)
    bal = mweb._box_balances(c, [cc, bc])
t1, t2 = cash_text(bc), cash_text(cc)
check("الموجب بإشارة +", "+750.00" in t1[0] and t1[1] == "yes", t1)
check("والسالب بإشارة − وبالأحمر", "-300.00" in t2[0] and t2[1] == "neg", t2)
w.c_amount.setValue(1000)
w.add_cash_row()
w.account_combo.setCurrentIndex(w.account_combo.findData(K[0][1]))
vs.confirm_post = lambda *a, **k: True
vs.posted = lambda *a, **k: None
vs.err = lambda _p, e: ERRS.append(str(e))
w.save()
check("ويتحدّث بعد ترحيل السند", "+700.00" in w.c_acc_bal.text() and not ERRS,
      (w.c_acc_bal.text(), ERRS))
check("ورابط المدير مثله", bal == {bc: 750.0, cc: -300.0}, bal)
with db(readonly=True) as c:
    v = next(x for x in mweb._voucher_gold(c) if x["id"] == A["id"])
    check("ورابط المدير مثلها", [k for k, _w in v["ks"]] == [18, 21, 22, 24]
          and dict(v["ks"])[21] == "12.00", v)

print(f"\nنجح {len(OK)} · فشل {len(BAD)}")
sys.exit(1 if BAD else 0)
