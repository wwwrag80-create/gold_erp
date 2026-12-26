# -*- coding: utf-8 -*-
"""الأرصدة الافتتاحية المخزنية: الرقم ببياناته المعروفة، وقالب طباعتها (5.12.90).

    python3 tools/check_opening_docs.py

طلب صاحب النظام: «إذا انتقلت إلى السنة الجديدة وأطقم الخزنة موجودةٌ في السنة
السابقة يظهر لي استردادها، وإذا لم تكن موجودةً أسجّل أرقامها فتظهر مباشرةً
ببياناتها المعروفة وأوزانها وأرقام موديلاتها، ثم تُرحَّل فتظهر في دليل
الموديلات … وأبغا قالباً خاصاً بالراصدة المخزنية لكل عملية ولكل حساب».
"""
import datetime
import html as _html
import os
import pathlib
import re
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
T = tempfile.mkdtemp(prefix="opening_docs_")
os.environ["JADEITE_DATA_DIR"] = T
os.environ["GOLD_ERP_DATA_DIR"] = T
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import main  # noqa: E402
from PyQt5 import QtCore, QtWidgets  # noqa: E402

from database.database import db  # noqa: E402
from models import inventory as inv, invoices, stock_aging as sa  # noqa: E402
from models import models_catalog as mc  # noqa: E402
from models import opening_docs as od, opening_stock as ops  # noqa: E402
from models.entities import add_entity  # noqa: E402
from services import browser_print, login_flow, tenant_db  # noqa: E402
from services import work_year, year_db  # noqa: E402

OK, BAD = [], []


def check(name, cond, info=""):
    (OK if cond else BAD).append(name)
    print(("  ✔ " if cond else "  ✘ ") + name + ("" if cond else f"  [{info}]"))


tenant_db.set_active_tenant("factory-D-9090")
for _l, f in main.prepare_steps():
    f()
login_flow.bootstrap_tenant_db()
app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
Y = datetime.date.today().year - 1


def ln(no, model, gold, small=0, big=0):
    return {"wo_no": no, "model_no": model, "gold": gold,
            "small_stones": small, "big_stones": big, "wage_per_gram": 7,
            "discount_rate": .5}


def wid(c, no):
    return inv.get_wo_by_no(c, no)["id"]


def new_year(y):
    year_db.start_fresh_year(y, "t")
    year_db.activate(y)
    login_flow.bootstrap_tenant_db()
    with db() as c:
        work_year.set_year(c, "t", y)
        c.execute("DELETE FROM app_settings WHERE key LIKE 'desk_guard%'")


# ── السنة السابقة: 101 باقٍ في الخزنة، 102 بِيع، 103 حُذف قبل الانتقال،
#    104 حُذف ثم أُعيد إدخاله بوزنٍ آخر (القائم هو المعتمد)
with db() as c:
    WHO = add_entity(c, "محل النور", "customer", username="t")
    inv.create_work_orders_batch(c, [
        ln("101", "K7", 10, .4, 1), ln("102", "K7", 12), ln("103", "Z9", 20),
        ln("104", "Z9", 30), ln("7", "Q", 9)], f"{Y}-02-01", "t")
    invoices.create_sale(c, WHO, [{"work_order_id": wid(c, "102")}],
                         f"{Y}-06-01", "t", apply_vat=False)
    for n in ("103", "104"):
        inv.adjust_or_delete_wo(c, wid(c, n), "t", delete=True,
                                adjust_date=f"{Y}-12-20")
    inv.create_work_orders_batch(c, [ln("104", "Z9", 33)], f"{Y}-12-21", "t")
new_year(Y + 1)

print("── 1) كتابة الرقم تُظهر بياناته المعروفة — بقي أو بِيع أو أُخرج")
with db(readonly=True) as c:
    I = {n: ops.wo_info(c, n) for n in ("101", "102", "103", "104", "999")}
check("الاستيراد من السنة السابقة: ما بقي في خزنتها وحده",
      sorted(r["work_order_no"] for r in year_db.prev_in_stock())
      == ["101", "104", "7"], [r["work_order_no"]
                               for r in year_db.prev_in_stock()])
check("الباقي في الخزنة: موديله ووزنه", I["101"]["state"] == "prev"
      and I["101"]["row"]["model_no"] == "K7"
      and I["101"]["row"]["gold_weight"] == 10)
check("والمباع كذلك", I["102"]["state"] == "prev"
      and I["102"]["row"]["gold_weight"] == 12)
check("والمحذوف من الخزنة قبل الانتقال كذلك: موديله ووزنه وأجره",
      I["103"]["state"] == "prev" and I["103"]["row"]["model_no"] == "Z9"
      and I["103"]["row"]["gold_weight"] == 20
      and I["103"]["row"]["wage_per_gram"] == 7
      and I["103"]["row"]["is_deleted"] == 1, I["103"])
check("وإن حُذف ثم أُعيد: القائم هو المعتمد لا المحذوف",
      I["104"]["row"]["gold_weight"] == 33
      and not I["104"]["row"]["is_deleted"], I["104"])
check("ورقمٌ لا وجود له: جديد", I["999"]["state"] == "new", I["999"])

import ui.opening_stock_screen as S  # noqa: E402
import ui.opening_docs_dialog as DLG  # noqa: E402

ERRS, POSTED, PRINTED = [], [], []
S.ask = lambda *a, **k: True
S.info = lambda *a, **k: None
S.err = lambda _p, e: ERRS.append(str(e))
DLG.err = lambda _p, e: ERRS.append(str(e))
S.posted = lambda _p, m, t=None, i=None, editing=False, **k: POSTED.append(
    (m, t, i, k))
s = S.OpeningStockScreen({"username": "t"})
s.refresh()
s.set_method(S.M_WO)


def type_no(no):
    s.o_no.setText(no)
    s.lookup_wo()
    got = (s.o_model.text(), s.o_gold.value(), s.o_state.text())
    s.add_wo()
    return got


g = type_no("103")
check("الشاشة: كتابة رقم المحذوف تملأ الموديل والوزن وتقول إنه أُخرج",
      g[0] == "Z9" and abs(g[1] - 20) < 1e-6 and "أُخرج من الخزنة" in g[2], g)
g = type_no("102")
check("ورقم المباع تقول «كان مباعاً»", g[0] == "K7" and "مباع" in g[2], g)
type_no("101")
s.o_no.setText("0010")
s.lookup_wo()
s.o_gold.setValue(40)
s.add_wo()

print("── 2) الترحيل: إلى الخزنة ودليل الموديلات، ويُعرض طباعة العملية")
with db(readonly=True) as c:
    CODE = c.execute("SELECT a.code, a.id FROM entities e JOIN accounts a ON"
                     " a.id=e.account_id WHERE e.name='محل النور'").fetchone()
s.lines.append({"code": CODE[0], "name": "محل النور", "gold": 25,
                "cash": 300, "desc": "رصيد افتتاحي"})
s.date.setDate(QtCore.QDate(Y + 1, 1, 1))
try:
    s.post()
except Exception as e:                           # noqa: BLE001
    ERRS.append(repr(e))
check("رُحّلت بلا خطأ وخلت الدفعة", not ERRS and not s.wos and not s.lines,
      ERRS)
with db(readonly=True) as c:
    F = mc.full_catalog(c)
    where = {i["wo"]: (m, k) for m, v in F.items()
             for k in ("in_stock", "sold") for i in v[k]}
    stock = {r[0] for r in c.execute(
        "SELECT work_order_no FROM work_orders WHERE is_deleted=0 AND"
        " status='in_stock' AND COALESCE(is_bulk,0)=0")}
    R = sa.report(c)
check("تدخل الخزنة", stock == {"101", "102", "103"}, stock)
check("وتظهر في دليل الموديلات تحت موديلها",
      where.get("101") == ("K7", "in_stock")
      and where.get("102") == ("K7", "in_stock")
      and where.get("103") == ("Z9", "in_stock"), where)
check("ولا يُعدّ أيٌّ منها مرتين", sum(
    1 for v in F.values() for k in ("in_stock", "sold") for i in v[k]
    if i["wo"] in ("101", "102", "103")) == 3)
AG = {x["wo_no"]: x for m in R["in_models"] for x in m["rows"]}
check("والباقي في الخزنة يكمل عمره من تاريخه القديم",
      AG["101"]["in_date"] == f"{Y}-02-01", AG["101"])
check("بعد الترحيل: تُعرض المعاينة والطباعة بقالب العملية، والدفعة كلها معاً",
      len(POSTED) == 1 and POSTED[0][1] == "opening_entry" and POSTED[0][2]
      and len(POSTED[0][3]["entries"]) == 2, POSTED)

print("── 3) العمليات والحسابات")
IDS = POSTED[0][3]["entries"] if POSTED else [0, 0]
with db() as c:
    # بيعٌ بطقمٍ أُدخل مباشرةً من شاشة المبيعات وقيدٌ عادي: ليسا رصيداً
    inv.create_work_orders_batch(c, [ln("301", "NEW", 5)], f"{Y + 1}-01-05",
                                 "t")
    ops.post(c, [], [ln("0010", "", 15)], f"{Y + 1}-01-02", "t")
    ST = c.execute("SELECT id FROM accounts WHERE code='1200'").fetchone()[0]
with db(readonly=True) as c:
    O = od.operations(c)
    ACC = {a["code"]: a for a in od.accounts_summary(c)}
    mine = od.operations(c, account_id=CODE[1])
    sup = c.execute("SELECT e.id FROM journal_entries e JOIN wo_batch_lines l"
                    " ON l.entry_id=e.id WHERE l.wo_no='301'").fetchone()
    not_op = od.is_operation(c, sup[0]) if sup else None
check("ثلاث عمليات: الحسابات · أرقام الباركود · دفعة 0010 — والتوريد العادي"
      " ليس منها", len(O) == 3 and not_op is False
      and [len(o["sets"]) for o in O] == [0, 4, 1], [
          (o["no"], o["label"], len(o["sets"])) for o in O])
check("والطرف الموازن 3900 لا يظهر رصيداً لأحد", "3900" not in {
    x["code"] for o in O for x in o["lines"]})
check("عمليات الحساب الواحد: أسطره هو وحدها", len(mine) == 1
      and mine[0]["lines"][0]["gold_debit"] == 25
      and mine[0]["lines"][0]["cash_debit"] == 300
      and len(mine[0]["lines"]) == 1, mine)
reg = inv.gold_math.registered_weight
W3 = round(reg(10, .4, 1, .5) + 12 + 20, 3)
check("الذهب المشغول: ثلاثة أطقم بوزنها المقيد", ACC["1200"]["sets"] == 3
      and abs(ACC["1200"]["gold"] - W3) < 1e-6, (ACC["1200"], W3))

print("── 4) القوالب")


def page(kind, did, **kw):
    h = browser_print.build_page(kind, did, auto_print=False, viewer=False,
                                 **kw)
    return " ".join(_html.unescape(re.sub(
        r"<[^>]+>", " ", re.sub(r"(?s)<(style|script).*?</\1>", " ", h)
    )).split())


sets_eid = next(o["eid"] for o in O if len(o["sets"]) == 4)
bulk_eid = next(o["eid"] for o in O if len(o["sets"]) == 1)
acc_eid = next(o["eid"] for o in O if not o["sets"])
p1 = page("opening_entry", sets_eid)
check("ورقة العملية: «أرصدة افتتاحية» واسم الحساب وجدول أطقمها",
      "أرصدة افتتاحية" in p1 and "الذهب المشغول" in p1
      and all(x in p1 for x in ("101", "102", "103", "K7", "Z9", "0010")),
      p1[:400])
TXT = ("ملاحظات", "التوقيع", "الطرف الموازن", "3900", "سجّلها",
       "تاريخ الطباعة", "عدد الأطقم", "عدد العمليات", "عدد الحسابات",
       "الرصيد", "الصافي", "السنة")


def simple(p):
    """5.12.91: «بدون نصوص أو توضيحات» — العنوان مرةً، ولا شيء من هذه."""
    return p.count("أرصدة افتتاحية") >= 1 and not [x for x in TXT if x in p]
p2 = page("opening_entry", acc_eid)
check("وعملية الحسابات: الحساب ورصيده ذهباً ونقداً", "محل النور" in p2
      and "25.00" in p2 and "300.00" in p2 and "101" not in p2, p2[:400])
p3 = page("opening_entry", IDS[0], entries=IDS)
check("والدفعة المرحّلة معاً في ورقةٍ واحدة: كل حسابٍ باسمه وعمليته",
      "محل النور" in p3 and "101" in p3 and p3.count("العملية ") >= 2
      and p3.count("الحساب ") >= 2, p3[:300])
p4 = page("opening_account", ST)
check("وورقة الحساب: كل عملياته وأطقمه", "101" in p4 and "103" in p4
      and "محل النور" not in p4, p4[:400])
p5 = page("opening_account", 0)
check("وكل الحسابات: سطرٌ لكل حساب", all(
    a["name"] in p5 for a in ACC.values()), p5[:400])
p6 = page("opening_entry", bulk_eid)
check("ودفعة 0010 وحدها بوزن دفعتها هي", "15.00" in p6 and "40.00" not in p6,
      p6[:400])
with db(readonly=True) as c:
    w10 = c.execute("SELECT id FROM work_orders WHERE work_order_no='0010'"
                    ).fetchone()[0]
p7 = page("work_orders", w10, entry_id=bulk_eid)
check("وفتحها من الكشوف بقيدها يعطي ورقتها لا دفعةً أخرى", "15.00" in p7
      and "40.00" not in p7 and "أرصدة افتتاحية" in p7, p7[:300])
with db(readonly=True) as c:
    w301 = wid(c, "301")
p8 = page("work_orders", w301)
check("وكلها بسيطة: لا ملاحظات ولا توقيع ولا توضيحات ولا مربع بيانات",
      all(simple(p) for p in (p1, p2, p3, p4, p5, p6, p7)),
      [[x for x in TXT if x in p] for p in (p1, p2, p3, p4, p5, p6, p7)])
check("والعمود الذي لا شيء فيه لا يظهر", "دائن" not in p2 and "البيان" not in p2
      and "الأحجار" not in p6 and "الأحجار" in p1, (p2[-200:], p6[-200:]))
check("والتوريد العادي يبقى بقالب سند التوريد", "أرصدة افتتاحية" not in p8
      and "301" in p8, p8[:200])
from services import print_manager as pm  # noqa: E402
check("ونسخة الطباعة بلا متصفح تُبنى كذلك",
      "101" in pm.build_html("opening_entry", sets_eid)
      and "محل النور" in pm.build_html("opening_account", CODE[1]))

print("── 5) شاشة «العمليات المرحّلة»")
pm.preview_document = lambda _p, k, i, *a, **kw: PRINTED.append((k, i))
d = DLG.OpeningDocsDialog(None)
check("كل العمليات وصف الإجمالي", d.table.rowCount() == 4
      and d.table.item(3, 0).text() == "الإجمالي", d.table.rowCount())
check("والأخيرة مختارةٌ عند الفتح — تُطبع بنقرةٍ واحدة",
      d.table.currentRow() == 2, d.table.currentRow())
d.table.setCurrentCell(1, 0)
d.b_op.click()
d.print_account()
d.account.setCurrentIndex(d.account.findData(CODE[1]))
check("والتصفية بحساب: عملياته وحده", d.table.rowCount() == 2
      and d.table.item(0, 5).text() == "25.00", d.table.rowCount())
d.b_acc.click()
check("طباعة العملية المحددة · كل الحسابات · الحساب المختار", PRINTED == [
    ("opening_entry", d.ops[1]["eid"]), ("opening_account", 0),
    ("opening_account", CODE[1])], PRINTED)

import ui.opening_balances_screen as B  # noqa: E402
B.ask, B.err = S.ask, S.err
B.posted = S.posted
b = B.OpeningBalancesScreen({"username": "t"})
b.refresh()
POSTED.clear()
b.account.setCurrentIndex(next(i for i in range(b.account.count())
                               if b.account.itemData(i) == CODE[0]))
b.gold.setValue(11)
b.add_row()
b.save()
b.account.setCurrentIndex(next(i for i in range(b.account.count())
                               if b.account.itemData(i) == "1200"))
b.wo_rows = [{"wo_no": "104", "reg": 33.0}]
b.save_wo()
with db(readonly=True) as c:
    good = [t == "opening_entry" and od.is_operation(c, i)
            for _m, t, i, _k in POSTED]
check("وشاشة «تهيئة أرصدة أول المدة» تعرض طباعة العملية بالقالب نفسه",
      good == [True, True] and not ERRS, (POSTED, ERRS))
check("وورقتها تُبنى بأرقامها", "11.00" in page("opening_entry", POSTED[0][2])
      and "104" in page("opening_entry", POSTED[1][2]) if len(POSTED) == 2
      else False)

print("── 6) رابط المدير")
from services import manager_web as mweb, models_web as mw  # noqa: E402
with db() as c:
    TOK = mw.ensure_token(c)
    mw.set_enabled(c, True)


def get(path, q=None):
    r = mw.handle("GET", [TOK] + path.split("/"), q or {}, {}, None)
    b = r["body"]
    return r["code"], b.decode("utf-8", "replace") if isinstance(b, bytes) \
        else b


code, h = get(f"doc/opening_entry/{sets_eid}")
check("المستند يُفتح بقالبه من الرابط", code == 200
      and "أرصدة افتتاحية" in h and "103" in h, code)
code, h = get(f"doc/work_orders/{w10}", {"e": str(bulk_eid)})
check("ودفعة 0010 بقيدها", code == 200 and "15.00" in h and "40.00" not in h,
      code)
B = f"/m/{TOK}"
check("وأزرار الكشف تشير إليهما", mweb._doc_href(B, "opening_entry", 1, acc_eid)
      == f"{B}/doc/opening_entry/{acc_eid}"
      and mweb._doc_href(B, "work_orders", w10, bulk_eid)
      == f"{B}/doc/work_orders/{w10}?e={bulk_eid}")
code, _h = get("doc/opening_entry/999999")
check("ورقمٌ لا وجود له لا يُسقط الرابط", code in (200, 404), code)

print(f"\nالنتيجة: {len(OK)} ✔   {len(BAD)} ✘")
sys.exit(1 if BAD else 0)
