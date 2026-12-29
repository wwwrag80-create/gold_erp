# -*- coding: utf-8 -*-
"""لوحة التحكم: كل حسابٍ له عيارات باسمه وتحته عياراته، وكل حسابٍ له
أرقام باركود باسمه وتحته أرقامه (5.12.129).

    python3 tools/check_dash_accounts.py [مجلد الصور]
"""
import datetime
import os
import pathlib
import re
import shutil
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
T = tempfile.mkdtemp(prefix="dash_acc_")
os.environ["GOLD_ERP_DATA_DIR"] = os.environ["JADEITE_DATA_DIR"] = T
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import main  # noqa: E402

for _l, f in main.prepare_steps():
    f()
from PyQt5 import QtCore, QtTest, QtWidgets  # noqa: E402

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
SHOTS = pathlib.Path(sys.argv[1]) if len(sys.argv) > 1 else None
from ui import theme  # noqa: E402

theme.apply(app)                      # مقاسات الشاشة كما يراها المستخدم
from database.database import db  # noqa: E402
from models import (coa, dash_panels as dp, entities,  # noqa: E402
                    inventory as inv, journal, stock_home, vouchers)
from models.accounts import acc_id  # noqa: E402
from services import print_manager as pm  # noqa: E402

OK, BAD = [], []


def check(name, cond, info=""):
    (OK if cond else BAD).append(name)
    print(("  ✔ " if cond else "  ✘ ") + name
          + ("" if cond else f"  [{str(info)[:500]}]"))


D = datetime.date.today().isoformat()
USER = {"username": "admin", "role": "admin", "id": 1}


def code_of(c, i):
    return c.execute("SELECT code FROM accounts WHERE id=?", (i,)).fetchone()[0]


with db() as c:
    grp = c.execute("SELECT id FROM accounts WHERE code='1020'").fetchone()[0]

    def new(name):
        r = coa.add_sub_account(c, grp, name, "admin")
        i = r["id"] if isinstance(r, dict) else r[0] if isinstance(
            r, (tuple, list)) else r
        return int(i)
    AMANA, DIAM, EMPTY = new("الأمانات"), new("ذهب الماس"), new("مخزن فارغ")
    A = entities.add_entity(c, "محل الياسمين", "customer", username="admin")
    CUST = c.execute("SELECT account_id FROM entities WHERE id=?",
                     (A,)).fetchone()[0]
    # الصندوق: 21 و18 — والأمانات: 21 و22 (وصُرف منها)
    vouchers.create_voucher(c, "receipt", D, "admin", entity_id=A, rows=[
        {"kind": "gold", "weight": 50, "karat": 21},
        {"kind": "gold", "weight": 10, "karat": 18}])
    vouchers.create_voucher(c, "receipt", D, "admin", entity_id=A, rows=[
        {"kind": "gold", "weight": 30, "karat": 21},
        {"kind": "gold", "weight": 8, "karat": 22}], gold_account_id=AMANA)
    vouchers.create_voucher(c, "payment", D, "admin", entity_id=A, rows=[
        {"kind": "gold", "weight": 5, "karat": 21}], gold_account_id=AMANA)
    # أطقمٌ في الذهب المشغول، وأخرى في حساب الماس، والرقم التجميعي
    inv.create_work_orders_batch(c, [
        {"wo_no": str(700 + i), "model_no": f"M{i % 3}", "gold": 10 + i,
         "small_stones": .5, "big_stones": 1, "wage_per_gram": 12}
        for i in range(5)], D, "admin")
    inv.create_work_orders_batch(c, [
        {"wo_no": str(900 + i), "model_no": "D1", "gold": 6,
         "small_stones": 0, "big_stones": 0, "wage_per_gram": 20}
        for i in range(3)], D, "admin", dest_account_id=DIAM)
    inv.create_work_orders_batch(c, [
        {"wo_no": "0010", "model_no": "", "gold": 60, "small_stones": 0,
         "big_stones": 0, "wage_per_gram": 3}], D, "admin")
    C_AM, C_DI, C_EM = (code_of(c, x) for x in (AMANA, DIAM, EMPTY))
    C_CU = code_of(c, CUST)

print("── 1) العيارات: كل حسابٍ له عيارات")
with db(readonly=True) as c:
    G = dp.karat_groups(c, ["1310"], [])
    by = {g["code"]: {r["karat"]: r["actual"] for r in g["rows"]} for g in G}
    check("الصندوق أولاً ثم الأمانات — ولا حسابَ بلا عيارات",
          [g["code"] for g in G] == ["1310", C_AM], [g["code"] for g in G])
    check("عيارات الصندوق كما في لوحته: 21=50 · 18=10",
          by["1310"][21] == 50 and by["1310"][18] == 10
          and by["1310"] == {r["karat"]: r["actual"]
                             for r in dp.scrap_rows(c)}, by)
    check("وعيارات الأمانات: 21=25 (بعد الصرف) · 22=8",
          by[C_AM][21] == 25 and by[C_AM][22] == 8 and by[C_AM][18] == 0, by)
    from services.accounting_engine import account_balance
    check("ومكافئها رصيدُ الحساب في الدفتر",
          abs(G[1]["eq18"] - account_balance(c, AMANA)[0]) < 0.01,
          (G[1]["eq18"], account_balance(c, AMANA)[0]))
    g2 = dp.karat_groups(c, ["1310", C_CU, C_EM], [C_AM])
    check("يُضاف أي حسابٍ من الدليل (عميلٌ أو فارغ) ويُخفى ما أُزيل",
          [g["code"] for g in g2] == ["1310", C_CU, C_EM],
          [g["code"] for g in g2])
    k = {r["karat"]: r["actual"] for r in g2[1]["rows"]}
    check("والعميل بعياراته: 21 = −75 (50 و30 قُبضت، و5 صُرفت)",
          k[21] == -75 and k[22] == -8, k)

print("── 2) أرقام الباركود: كل حسابٍ له أرقام")
with db(readonly=True) as c:
    S = dp.stock_groups(c)
    want = {"1200": 5, "1210": 1, C_DI: 3}
    got = {g["code"]: g["totals"]["count"] for g in S}
    check("كل حسابٍ بعدد أرقامه، والذهب المشغول أولاً", got == want
          and S[0]["code"] == "1200", got)
    flat = [r for g in S for r in g["rows"]]
    check("المجموع كما في القائمة الواحدة: لا يزيد رقمٌ ولا ينقص",
          sorted(r["id"] for r in flat)
          == sorted(r["id"] for r in dp.stock_rows(c))
          and dp.stock_totals(flat) == dp.stock_totals(dp.stock_rows(c)))
    for g in S:
        if g["code"] in ("1200", "1210", C_DI):
            aid = c.execute("SELECT id FROM accounts WHERE code=?",
                            (g["code"],)).fetchone()[0]
            check(f"وزن {g['code']} = رصيده في الدفتر", abs(
                g["totals"]["reg"] - account_balance(c, aid)[0]) < 0.02,
                (g["totals"]["reg"], account_balance(c, aid)[0]))
    f1 = dp.stock_groups(c, "90")
    check("والبحث يُبقي حسابَ ما وُجد وحده", [g["code"] for g in f1]
          == [C_DI], [g["code"] for g in f1])

print("── 3) «عام»: الرقم التجميعي تحت الحساب الذي فيه وزنه")
from models import fiscal  # noqa: E402

with db() as c:
    fiscal.set_setting(c, stock_home.BULK_MODE_KEY, stock_home.GENERAL)
    inv.create_work_orders_batch(c, [
        {"wo_no": "0010", "model_no": "", "gold": 15, "small_stones": 0,
         "big_stones": 0, "wage_per_gram": 3}], D, "admin",
        dest_account_id=DIAM)
with db(readonly=True) as c:
    S2 = dp.stock_groups(c)
    at = {g["code"]: [r["reg"] for r in g["rows"] if r["bulk"]] for g in S2}
    whole = [r for r in dp.stock_rows(c) if r["bulk"]]
    check("15 منه في حساب الماس والباقي في الذهب المشغول",
          at.get(C_DI) == [15] and at.get("1200") == [60]
          and "1210" not in at, at)
    check("ومجموع الجزأين رصيدُ الرقم", abs(sum(
        x for v in at.values() for x in v) - whole[0]["reg"]) < 0.01,
        (at, whole))
with db() as c:
    fiscal.set_setting(c, stock_home.BULK_MODE_KEY, stock_home.SPLIT)

print("── 4) الشاشة")
from ui.dashboard_screen import DashboardScreen  # noqa: E402
import ui.dashboard_screen as ds  # noqa: E402

errs, opened = [], []
ds.err = lambda _w, e: errs.append(str(e))
ds.ask = lambda *_a, **_k: True
d = DashboardScreen(USER, on_drill_code=lambda x: opened.append(("acc", x)))
d._open_scrap_karat = lambda k: opened.append(("karat", k))
d.resize(1180, 760)
d.show()
i_scrap = next(i for i, p in enumerate(d.panels) if p.get("kind") == "scrap")
i_stock = next(i for i, p in enumerate(d.panels) if p.get("kind") == "stock")


def col(n=0):
    return [d.table.item(i, n).text() if d.table.item(i, n) else ""
            for i in range(d.table.rowCount())]


def shot(name):
    if SHOTS:
        SHOTS.mkdir(parents=True, exist_ok=True)
        QtTest.QTest.qWait(150)      # توزيع الأعمدة بعد 40 جزءاً من الثانية
        d.grab().save(str(SHOTS / f"{name}.png"))


def at_row(text):
    return next(i for i, x in enumerate(col()) if text in x)


d.select(i_scrap)
names = col()
check("اسم الحساب ثم عياراته الأربعة، لكل حساب",
      names[0].startswith("1310") and names[1:5] == [
          "عيار 18", "عيار 21", "عيار 22", "عيار 24"]
      and names[5].startswith(C_AM) and "الأمانات" in names[5]
      and names[6:10] == names[1:5] and "إجمالي" in names[10], names)
check("وإجمالي كل حسابٍ بجوار اسمه: 60 و33", col(1)[0].startswith("60")
      and col(1)[5].startswith("33"), col(1))
check("قائمة اختيار الحساب ظاهرة بالحسابين", d.acc_pick.isVisible()
      and d.acc_pick.count() == 3, d.acc_pick.count())
shot("scrap_all")
ix = d.table.model().index
d._click_row(ix(2, 0))
d._click_row(ix(7, 0))
d._click_row(ix(0, 0))
check("نقرةٌ على عيار الصندوق تفتح كشفه — وعلى غيره لا شيء",
      opened == [("karat", 21)], opened)
opened.clear()
d.table.setCurrentCell(7, 0)
d._drill_row()
d.table.setCurrentCell(5, 0)
d._drill_row()
check("ونقرتان على حسابٍ آخر تفتحان كشف حسابه",
      opened == [("acc", C_AM)] * 2, opened)
d.acc_pick.setCurrentIndex(d.acc_pick.findData(C_AM))
check("اختيار «الأمانات» يعرضها وحدها", col()[0].startswith(C_AM)
      and len(col()) == 6 and col()[-1] == "الإجمالي", col())
check("واسمها بعرض الجدول", d.table.columnSpan(0, 0) == 3)
html = pm.build_html("dash_panel", 0, title="صندوق الكسر", kind="scrap",
                     codes=["1310"], hidden=[], only=C_AM)
check("والطباعة كالشاشة: الحساب المختار وحده",
      "الأمانات" in html and "1310" not in html)
d.acc_pick.setCurrentIndex(0)
html = pm.build_html("dash_panel", 0, title="صندوق الكسر", kind="scrap",
                     codes=["1310"], hidden=[])
check("وطباعة الكل: الحسابان بإجماليّهما", "الأمانات" in html
      and "1310" in html and "إجمالي الحسابات" in re.sub("<[^>]+>", "", html))
d.table.setCurrentCell(5, 0)
d.del_account()
check("«حذف الحساب المحدد» يزيله من اللوحة ويُحفظ", not errs
      and not any(C_AM in x for x in col())
      and dp.load_panels()[i_scrap]["hidden"] == [C_AM], (errs, col()))
d.table.setCurrentCell(0, 0)
d.del_account()
check("والصندوق نفسه لا يُزال", len(errs) == 1 and col()[0].startswith(
    "1310"), errs)
errs.clear()
check("ومع حسابٍ واحد لا قائمة اختيار", not d.acc_pick.isVisible())


def fill_add():
    dlg = app.activeModalWidget()
    cb = next(w for w in dlg.findChildren(QtWidgets.QComboBox)
              if w.count() > 5)
    seen.append([cb.itemData(i) for i in range(cb.count())])
    cb.setCurrentIndex(cb.findData(C_AM))
    dlg.accept()


seen = []
QtCore.QTimer.singleShot(150, fill_add)
d.add_account()
check("«إضافة حساب للجدول» تعيده", not errs and any(C_AM in x for x in col())
      and dp.load_panels()[i_scrap]["hidden"] == []
      and C_AM in dp.load_panels()[i_scrap]["accounts"], (errs, col()))
check("وتعرض الحسابات التي تقبل الحركة وحدها", seen and "1020" not in seen[0]
      and C_CU in seen[0])
with db() as c:
    dp.rename_codes({C_AM: "9999"})
check("وتغيّر رمز الحساب في الدليل يتبعه في اللوحة",
      "9999" in dp.load_panels()[i_scrap]["accounts"])
dp.rename_codes({"9999": C_AM})

d.select(i_stock)
names = col()
i12, i10, iD = at_row("1200 — "), at_row("1210 — "), at_row(f"{C_DI} — ")
check("كل حسابٍ باسمه وعدد أرقامه ثم أرقامه", "5 باركود" in names[i12]
      and "3 باركود" in names[iD] and names[iD + 1:iD + 4] == [
          "900", "901", "902"] and "0010" in names[i10 + 1], names)
check("والإجمالي آخرَ الجدول، والعنوان بعددها كلها",
      names[-1] == "الإجمالي" and "9 باركود" in d.tbl_title.text(),
      d.tbl_title.text())
shot("stock_all")
d.table.setCurrentCell(iD, 0)
opened.clear()
d._drill_row()
check("نقرتان على اسم الحساب تفتحان كشفه", opened == [("acc", C_DI)], opened)
d.delete_stock_item()
check("وزرّ حذف الطقم لا يعمل على اسم الحساب", len(errs) == 1, errs)
errs.clear()
d.acc_pick.setCurrentIndex(d.acc_pick.findData(C_DI))
check("اختيار حسابٍ يعرض أرقامه وحدها", len(col()) == 5
      and col()[0].startswith(C_DI), col())
html = pm.build_html("dash_panel", 0, title="أرقام", kind="stock", only=C_DI)
check("وطباعته كذلك", ">900" in html and ">700" not in html)
d.stock_search.setText("700")
d._search_timer.stop()
d.refresh()
check("بحثٌ لا نتيجة له في الحساب المختار: جدولٌ فارغ لا حسابٌ آخر",
      col() == ["الإجمالي"], col())
d.acc_pick.setCurrentIndex(0)
check("وفي كل الحسابات يظهر تحت حسابه", col()[0].startswith("1200")
      and col()[1] == "700", col())
d.stock_search.setText("")
d._search_timer.stop()
d.refresh()
html = pm.build_html("dash_panel", 0, title="أرقام", kind="stock")
txt = re.sub("<[^>]+>", " ", html)
check("طباعة الكل: أسماء الحسابات وأرقامها", all(
    x in txt for x in (C_DI, "1200", "1210", "900", "700", "0010")))
i_box = next(i for i, p in enumerate(d.panels)
             if (p.get("kind") or "accounts") == "accounts")
d.select(i_box)
check("واللوحات العادية كما كانت: بلا قائمة حساباتٍ ولا أسماءٍ مدموجة",
      not d.acc_pick.isVisible() and d.table.columnSpan(0, 0) == 1
      and not errs, errs)

print("── 5) لا سحبَ جانبياً")
wide = []
for w, h in ((1000, 620), (1180, 760), (1500, 900)):
    d.resize(w, h)
    for i in (i_scrap, i_stock):
        d.select(i)
        QtTest.QTest.qWait(150)
        if d.table.horizontalScrollBar().maximum() > 0 or d.width() > w:
            wide.append((w, i, d.table.horizontalScrollBar().maximum(),
                         d.width()))
check("اللوحتان تتّسعان لكل مقاس بلا تمددٍ ولا سحب", not wide, wide)

shutil.rmtree(T, ignore_errors=True)
print(f"\n{'✅' if not BAD else '❌'} {len(OK)} ناجح · {len(BAD)} فشل")
sys.stdout.flush()
os._exit(1 if BAD else 0)
