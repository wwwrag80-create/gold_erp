# -*- coding: utf-8 -*-
"""كشف «ربحية الموديلات» من البرنامج ومن رابط المدير (5.12.92).

    python3 tools/check_model_profit_print.py

طلب صاحب النظام: «أبغا طباعة كشف ربح الموديل: يظهر القالب ربحية الموديلات
وجدول من 5 أعمدة مثل الواجهة بصورة لكن كبّر الصورة — الأعمدة: الصورة،
الموديل، العدد، المباع، وفي الخزنة. فقط كذا».

ومعه: رقم التشغيل بأرقامٍ عربية في كل شاشة تُدخله — هو نفسه لا طقمٌ ثانٍ.
"""
import datetime
import html as _html
import json
import os
import pathlib
import re
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
T = tempfile.mkdtemp(prefix="mp_print_")
os.environ["GOLD_ERP_DATA_DIR"] = T
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import config  # noqa: E402

config.DB_PATH = pathlib.Path(T) / "t.db"
from PyQt5 import QtWidgets  # noqa: E402

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
import main  # noqa: E402

for _l, f in main.prepare_steps():
    f()
from PIL import Image, ImageDraw  # noqa: E402

from database.database import db  # noqa: E402
from models import inventory as inv, invoices  # noqa: E402
from models import model_profit as mp, models_catalog as mc  # noqa: E402
from models import opening_stock as ops, operations, set_purchases  # noqa: E402
from models import tax_sales  # noqa: E402
from models.entities import add_entity  # noqa: E402
from services import browser_print as bp, manager_web as mweb  # noqa: E402
from services import models_web as mw, print_manager as pm  # noqa: E402

OK, BAD = [], []


def check(name, cond, info=""):
    (OK if cond else BAD).append(name)
    print(("  ✔ " if cond else "  ✘ ") + name + ("" if cond else f"  [{info}]"))


def day(n):
    return (datetime.date.today() - datetime.timedelta(days=n)).isoformat()


def ln(no, model, gold=10):
    return {"wo_no": no, "model_no": model, "gold": gold, "small_stones": 0,
            "big_stones": 0, "wage_per_gram": 9}


XSS = "<b>س&1"
with db() as c:
    for m, wh in (("MX7", (500, 400)), ("RG12", (200, 900))):
        im = Image.new("RGB", wh, "white")
        ImageDraw.Draw(im).ellipse((20, 20, wh[0] - 20, wh[1] - 20),
                                   outline="#c9a24a", width=20)
        im.save(T + "/x.png")
        mc.set_image(m, T + "/x.png")
    A = add_entity(c, "محل الياسمين", "customer", username="t")
    inv.create_work_orders_batch(c, [
        ln(str(700 + i), "MX7") for i in range(5)] + [
        ln(str(720 + i), "RG12") for i in range(3)] + [
        ln("730", XSS), ln("0010", "", 50)], day(120), "t")
    W = {r[1]: r[0] for r in c.execute("SELECT id, work_order_no FROM"
                                       " work_orders")}
    invoices.create_sale(c, A, [{"work_order_id": W[n]} for n in
                                ("700", "701", "720")], day(30), "t",
                         apply_vat=False)
    # خرج ورجع: قطعةٌ واحدة لا اثنتان
    invoices.create_sale_return(c, A, [{"work_order_id": W["701"]}], day(20),
                                "t", apply_vat=False)
    invoices.create_sale(c, A, [{"work_order_id": W["702"]},
                                {"work_order_id": W["0010"], "weight": 5}],
                         day(3), "t", apply_vat=False)
    TOK = mw.ensure_token(c)
    mw.set_enabled(c, True)
    SECRET = mw._get(c, mw.K_SECRET)
BASE = "/m/" + TOK
HEAD = ["الصورة", "الموديل", "العدد", "المباع", "في الخزنة"]


def text(x):
    return " ".join(_html.unescape(re.sub(r"<[^>]+>", " ", x)).split())


def sheet(h):
    """(العنوان، الرؤوس، الصفوف، ما بعد الجدول) من صفحة الكشف."""
    t = h[h.index('class="items mprofit"'):]
    t, after = t[:t.index("</table>")], t[t.index("</table>"):]
    rows = [[text(td) for td in re.findall(r"<t[dh][^>]*>(.*?)</t[dh]>", tr,
                                           re.S)]
            for tr in re.findall(r"<tr[^>]*>(.*?)</tr>", t, re.S)]
    title = text(re.search(r'class="titlebar".*?</table>', h, re.S).group(0)
                 .split(">", 1)[1])
    return title, rows[0], rows[1:], text(re.sub(
        r"<script.*?</script>", "", after, flags=re.S))


def want(rows):
    out = [["—" if not mc.image_for(r["model"]) else "", r["model"],
            *(("بالوزن", "—", "—") if r["by_weight"] else
              (f"{r['pieces']:,}", f"{r['outside']:,}", f"{r['count']:,}"))]
           for r in rows]
    t = mp.totals(rows)
    return out + ([["", "الإجمالي", f"{t['pieces']:,}", f"{t['outside']:,}",
                    f"{t['count']:,}"]] if len(rows) > 1 else [])


print("── 1) من شاشة «ربحية الموديل»")
from ui.reports.model_profit_screen import ModelProfitScreen  # noqa: E402

SEEN = {}
pm.preview_document = lambda parent, t, i, **kw: SEEN.update(t=t, kw=kw)
scr = ModelProfitScreen({"username": "t", "role": "admin"})
scr.resize(1300, 800)
scr.show()
btn = [b for b in scr.findChildren(QtWidgets.QAbstractButton)
       if "معاينة وطباعة" in b.text()]
check("زرّ «معاينة وطباعة» في الشاشة", len(btn) == 1)
btn[0].click()                       # بلا «إعداد التقرير» قبله
check("يُعدّ التقرير وحده ثم يُطبع", SEEN.get("t") == "model_profit"
      and len(SEEN["kw"]["rows"]) == len(scr.rows) == 4, SEEN)
H = bp.build_page("model_profit", 0, auto_print=False, viewer=True,
                  **SEEN["kw"])
title, head, rows, after = sheet(H)
check("العنوان «ربحية الموديلات» وحده", title == "ربحية الموديلات", title)
check("خمسة أعمدة فقط: الصورة · الموديل · العدد · المباع · في الخزنة",
      head == HEAD and all(len(r) == 5 for r in rows), head)
check("بأرقام الشاشة وترتيبها، والإجمالي", rows == want(scr.rows), rows)
mx = next(r for r in rows if r[1] == "MX7")
check("ما خرج ورجع قطعةٌ واحدة: 5 = 2 مباع + 3 في الخزنة",
      mx[2:] == ["5", "2", "3"], mx)
check("ولا نصّ تحت الجدول", after == "", after[:80])
imgs = re.findall(r"<img src=\"(data:image/[^\"]+)\"",
                  H[H.index("items mprofit"):])
mm = re.search(r"table\.mprofit img \{ height: (\d+)mm", H)
check("الصورة كبيرة على الورق (36 مم) لكل موديلٍ له صورة", len(imgs) == 2
      and mm and int(mm.group(1)) >= 30, (len(imgs), mm and mm.group(1)))
check("ورأس الجدول يتكرّر في كل صفحة", "<thead>" in H)
check("واسمٌ فيه رموزٌ يُطبع كما هو", XSS in [r[1] for r in rows]
      and XSS not in H)

print("── 2) كما يُرى: بحث الجدول وفرزه وتاريخه")
from ui.widgets import table_search, table_tools  # noqa: E402

bar = table_search.bar_for(scr.table)
bar.open_bar()
bar.edit.setText("rg")
bar.apply("rg")
app.processEvents()
btn[0].click()
check("البحث في الجدول: يُطبع ما ظهر وحده",
      [r["model"] for r in SEEN["kw"]["rows"]] == ["RG12"],
      [r["model"] for r in SEEN["kw"]["rows"]])
one = sheet(bp.build_page("model_profit", 0, auto_print=False,
                          **SEEN["kw"]))[2]
check("والرقم التجميعي رصيدٌ «بالوزن» لا قطع",
      ["—", "ايطاليات", "بالوزن", "—", "—"] in rows, rows)
check("وموديلٌ واحد بلا سطر إجمالي", len(one) == 1, one)
bar.edit.setText("")
bar.apply("")
bar.close_bar()
table_tools.attach_sorter(scr.table).sort_by(4)
btn[0].click()
shown = [scr.table.item(i, 1).text() for i in range(scr.table.rowCount())]
check("والفرز بعمود «المخزون»: بترتيبه على الورق",
      [r["model"] for r in SEEN["kw"]["rows"]]
      == [m for m in shown if m != "الإجمالي"]
      and shown != [r["model"] for r in scr.rows] + ["الإجمالي"], shown)
from PyQt5 import QtCore  # noqa: E402

scr.d_to.setDate(QtCore.QDate.fromString(day(10), "yyyy-MM-dd"))
scr.load()
btn[0].click()
t2, _h, r2, _a = sheet(bp.build_page("model_profit", 0, auto_print=False,
                                     **SEEN["kw"]))
check("حتى تاريخٍ سابق: بأرقام يومه، ويُذكر التاريخ في العنوان",
      t2 == f"ربحية الموديلات — حتى {day(10)}"
      and next(r for r in r2 if r[1] == "MX7")[2:] == ["5", "1", "4"],
      (t2, r2))
check("والمعاينة الاحتياطية داخل البرنامج تعمل كذلك",
      "ربحية الموديلات" in pm.build_html("model_profit", 0))

print("── 3) من رابط المدير")


def get(path, query=None, cookie=""):
    r = mw.handle("GET", [TOK] + [p for p in path.split("/") if p],
                  query or {}, {"Cookie": cookie} if cookie else {}, None)
    b = r["body"]
    return r["code"], (b.decode("utf-8", "replace")
                       if isinstance(b, bytes) else b)


_c, page = get("ages", {"s": "profit"})
href = re.search(r'id="pr"[^>]*href="([^"]+)"', page)
check("زرّ «معاينة وطباعة» في قسم الربحية",
      href and href.group(1) == BASE + "/doc/model_profit/0", href)
code, D = get("doc/model_profit/0")
with db(readonly=True) as c:
    ALL = mp.by_stock(c, day(400), day(0))
t3, h3, r3, a3 = sheet(D)
check("الكشف نفسه: عنوانه وأعمدته وأرقامه وبلا نصوص", code == 200
      and (t3, h3, a3) == ("ربحية الموديلات", HEAD, "")
      and r3 == want(ALL), r3)
pics = re.findall(r'<img src="([^"]+)"', D[D.index("items mprofit"):])
ok = [mw.handle("GET", [x for x in p.split("?")[0].split("/") if x][1:],
                {}, {}, None)["code"] for p in map(_html.unescape, pics)]
check("وصوره بروابطها (صفحةٌ خفيفة) وتُفتح", len(pics) == 2
      and all(p.startswith(BASE + "/img/") for p in pics) and ok == [200, 200],
      (pics, ok))
_c, D2 = get("doc/model_profit/0", {"q": "mx"})
check("ببحث الصفحة", [r[1] for r in sheet(D2)[2]] == ["MX7"])
_c, D3 = get("doc/model_profit/0", {"so": "4u"})
n = [int(r[4]) for r in sheet(D3)[2][:-1] if r[4] != "—"]
_c, D4 = get("doc/model_profit/0", {"so": "1d"})
nm = [r[1] for r in sheet(D4)[2][:-1]]
check("وبفرزها (رقمٌ أو اسم)", n == sorted(n) and len(n) == 3
      and nm.index("RG12") < nm.index("MX7"), (n, nm))
_c, D5 = get("doc/model_profit/0", {"d2": day(10), "so": "zz", "q": ""})
check("وحتى تاريخٍ سابق كالبرنامج", sheet(D5)[2] and sheet(D5)[0] == t2
      and sorted(sheet(D5)[2]) == sorted(r2), sheet(D5)[2])
with db(readonly=True) as c:
    L = {p["u"] for p in mweb.offline_list(c, BASE)}
check("ويُحفظ على جوال المدير", BASE + "/doc/model_profit/0" in L)
with db() as c:
    mweb._set(c, mweb.K_OPS_PIN, "4821")
    mweb._set(c, mweb.K_LOCKED, json.dumps(["ages"]))
_c, lk = get("doc/model_profit/0")
with db(readonly=True) as c:
    L = {p["u"] for p in mweb.offline_list(c, BASE)}
    off = mweb.offline_ok(c, ["doc", "model_profit", "0"])
    pin = mw._get(c, mweb.K_OPS_PIN).strip()
check("واللوحة مقفلةٌ برمز: الكشف خلفه، ولا يُحفظ على الجوال",
      "MX7" not in lk and 'type="password"' in lk and not off
      and not any("model_profit" in u for u in L))
ck = (f"{mweb.OPS_COOKIE}="
      + mweb._ops_cookie_value(mw._csrf(TOK, SECRET), pin))
check("وبعد الرمز يُفتح", "MX7" in get("doc/model_profit/0", None, ck)[1])

print("── 4) الرقم بأرقامٍ عربية هو نفسه في كل شاشةٍ تُدخله")


def tr(fn):
    try:
        with db() as c:
            fn(c)
        return ""
    except ValueError as e:
        return str(e)


def nos():
    with db(readonly=True) as c:
        return [r[0] for r in c.execute(
            "SELECT work_order_no FROM work_orders WHERE is_deleted=0"
            " ORDER BY +id")]


with db() as c:
    SUP = add_entity(c, "مصنع التوريد", "supplier", username="t",
                     vat_number="300000000000003")


def buy(no):
    return lambda c: set_purchases.create_purchase(
        c, SUP, day(0), "S-" + no, [{
            "wo_no": no, "model_no": "MX7", "pieces": 1, "registered": 10,
            "standing": 10, "wage": 5, "karat": 18}], "t")


before = nos()
e1, e2 = tr(buy("٧٠٣")), tr(lambda c: inv.create_work_orders_batch(
    c, [ln("٧٠٣", "MX7")], day(0), "t"))
check("مشترياتٌ أو توريدٌ برقمٍ موجود: يُرفض ولا يدخل ثانيةً",
      "703" in e1 and "703" in e2 and nos() == before, (e1, e2))
e3 = tr(buy("٨٠٣"))
check("والجديد يُحفظ بأرقامٍ إنجليزية", not e3 and nos() == before + ["803"],
      (e3, nos()[-2:]))
e4 = tr(buy("٠٠٠١٠"))
e5 = tr(lambda c: ops.post(c, [], [dict(ln("٠٠١٠", None, 3))], day(0), "t"))
check("و«٠٠٠١٠» و«٠٠١٠» هما الرصيدان التجميعيان لا رصيدٌ ثالث",
      not e4 and not e5 and nos() == before + ["803", "00010"],
      (e4, e5, nos()[-3:]))
e6 = tr(lambda c: inv.create_work_orders_batch(c, [ln("٠٠٠١", "MX7")],
                                               day(0), "t"))
check("والرقم القديم 0001 محجوزٌ بأي كتابة", "0001" in e6, e6)
with db(readonly=True) as c:
    wo = operations.check_item_addable(c, "٧٠٣", "sale")
e7 = tr(lambda c: tax_sales.find_rep_item(c, A, "٧٠٣"))
check("وإضافته لفاتورةٍ أو بحثه عند المندوب يجدانه",
      wo["work_order_no"] == "703" and "غير مسجّل" not in e7, e7)

print(f"\nالنتيجة: {len(OK)} ✔   {len(BAD)} ✘")
sys.exit(1 if BAD else 0)
