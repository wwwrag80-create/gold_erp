# -*- coding: utf-8 -*-
"""رابط المدير: لوحة «أعمار وربحية الموديل» — كشاشتي البرنامج (5.12.90).

5.12.91: «فقط الجدول أبغاه ظاهراً» — بلا بطاقات ولا خلاصة ولا نصوص تحته، وبلا
«ما لم يُبَع بعد».

    python3 tools/check_ages_web.py

طلب صاحب النظام: «أظهر لوحة باسم أعمار وربحية الموديل في رابط المدير وعند
دخوله يظهر قسمان: أعمار وقسم ربح، مثل البرنامج بكل ميزاته بتفاصيله … أسفل
«المزيد» قبل لوحة حركة الطقم».

يمرّ على `models_web.handle` مباشرةً (بلا متصفح) ويقارن كل رقمٍ في الصفحة
بأرقام البرنامج نفسه (`stock_aging` · `model_profit`).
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
T = tempfile.mkdtemp(prefix="ages_web_")
os.environ["GOLD_ERP_DATA_DIR"] = T
import config  # noqa: E402

config.DB_PATH = pathlib.Path(T) / "t.db"
import main  # noqa: E402

for _l, f in main.prepare_steps():
    f()
from database.database import db  # noqa: E402
from models import inventory, invoices, model_profit as mp  # noqa: E402
from models import model_years as my, stock_aging as sa  # noqa: E402
from models.entities import add_entity  # noqa: E402
from services import karat_view as kv, manager_web as mweb  # noqa: E402
from services import models_web as mw, numfmt as nf  # noqa: E402

OK, BAD = [], []


def check(name, cond, info=""):
    (OK if cond else BAD).append(name)
    print(("  ✔ " if cond else "  ✘ ") + name + ("" if cond else f"  [{info}]"))


def day(n):
    return (datetime.date.today() - datetime.timedelta(days=n)).isoformat()


def ln(no, model, gold, wage=9):
    return {"wo_no": no, "model_no": model, "gold": gold, "small_stones": .4,
            "big_stones": .6, "wage_per_gram": wage}


XSS = "</script><img src=x>"
with db() as c:
    A = add_entity(c, "محل الياسمين", "customer", username="t")
    inventory.create_work_orders_batch(c, [
        ln("701", "MX7", 10), ln("702", "MX7", 12), ln("703", "RG12", 20),
        ln("704", XSS, 8)], day(120), "t")
    inventory.create_work_orders_batch(c, [
        ln("705", "MX7", 11), ln("0010", "", 50)], day(20), "t")
    W = {r[1]: r[0] for r in c.execute(
        "SELECT id, work_order_no FROM work_orders")}
    invoices.create_sale(c, A, [{"work_order_id": W["702"]}], day(30), "t",
                         apply_vat=False)
    TOK = mw.ensure_token(c)
    mw.set_enabled(c, True)
    SECRET = mw._get(c, mw.K_SECRET)
BASE = "/m/" + TOK


def get(path, query=None, cookie=""):
    r = mw.handle("GET", [TOK] + [p for p in path.split("/") if p],
                  query or {}, {"Cookie": cookie} if cookie else {}, None)
    b = r["body"]
    return r["code"], (b.decode("utf-8", "replace")
                       if isinstance(b, bytes) else b)


def data(h):
    m = re.search(r'<script type="application/json" id="adata">(.*?)</script>',
                  h, re.S)
    return json.loads(m.group(1)) if m else {}


def text(x):
    return " ".join(_html.unescape(re.sub(r"<[^>]+>", " ", x)).split())


def table(h, pane):
    """[[خلية…]…] — صفوف جدول القسم بنصوصها كما تظهر."""
    i = h.index(f'class="panel pane" data-pane="{pane}"')
    j = h.find('class="panel pane"', i + 20)
    seg = h[i:j if j > 0 else h.index("</table>", i)]
    return [[text(td) for td in re.findall(r"<t[dh][^>]*>(.*?)</t[dh]>", tr,
                                           re.S)]
            for tr in re.findall(r"<tr[^>]*>(.*?)</tr>", seg, re.S)]


def w(v):
    return nf.f2(kv.g(v))


def only_table(h):
    """ما يظهر في القسم: لا بطاقات ولا خلاصة ولا نصّ بعد آخر جدول."""
    b = h[h.index('class="seg2"'):]
    b = b[:b.index('id="adata"')]
    tail = b[b.rindex("</table>"):].split('<div id="ages"')[0]
    return ('class="kpi' not in b and 'class="note"' not in b
            and "say" not in re.findall(r'class="([^"]*)"', b)
            and text(tail.split("<script")[0]) == "")


print("── 1) اللوحة ومكانها")
_c, home = get("")
more = home.index('id="more"')
check("في «المزيد» قبل «حركة الطقم» مباشرةً",
      more < home.index("<b>أعمار وربحية الموديل</b>")
      < home.index("<b>حركة الطقم</b>")
      and home[home.index("<b>أعمار وربحية الموديل</b>"):
               home.index("<b>حركة الطقم</b>")].count('class="tile') == 1)
nav = home[home.index('class="mnav"'):home.index("</nav>")]
check("وفي شريط الأقسام أعلى الصفحة قبلها كذلك",
      0 < nav.index("أعمار وربحية الموديل") < nav.index("حركة الطقم"))
code, h = get("ages")
check("تُفتح على قسم الأعمار — والقسمان أعلاها", code == 200
      and '<a class="on" href="' + BASE + '/ages">' in h
      and "أعمار الموديلات" in h and "ربحية الموديلات" in h
      and BASE + "/ages?s=profit" in h, code)

print("── 2) قسم الأعمار = شاشة البرنامج")
with db(readonly=True) as c:
    R = sa.report(c)
t = table(h, "in")
want = [["", m["model"], str(m["count"]), str(m["oldest"]), str(m["newest"]),
         w(m["weight"])] for m in R["in_models"]]
got = [["", *r[1:6]] for r in t[1:1 + len(want)]]
check("في الخزنة: صفٌّ لكل موديل — العدد · أكثر وأقل عمر · الوزن",
      len(want) == 3 and got == want, (got, want))
bulk = next((r for r in t if r[2] == "بالوزن"), None)
check("والرقم التجميعي 0010 بالوزن لا بالقطع", bulk
      and bulk[5] == w(R["bulk"]["weight"]) and bulk[3] == "—", bulk)
check("وصف الإجمالي", t[-1][1] == "الإجمالي"
      and t[-1][2] == str(R["total"]["count"])
      and t[-1][5] == w(R["total"]["weight"]), t[-1])
to = table(h, "out")
check("في الخارج: 702 عند العميل من آخر خروج", to[1][1:4] == ["MX7", "1", "30"],
      to[1:])
check("الجدول وحده: لا بطاقات ولا خلاصة ولا نصوص تحته", only_table(h)
      and not any(k in h[:h.index('id="adata"')] for k in (
          "فوق ٩٠ يوماً", "متوسط المكث", "أقدم قطعة"))
      and not any(text(_html.escape(x)) in text(h[:h.index('id="adata"')])
                  for x in sa.verdict(R, w, nf.f2)))
check("ولا نصّ أسفل جدول «التفاصيل»", "اضغط رقم التشغيل" not in h)
D = data(h)
mx = next(m for m in D["in"] if m["m"] == "MX7")
check("«التفاصيل»: أرقام تشغيل الموديل بأعمارها ومن أين دخلت وتاريخها ووزنها",
      sorted((r[0], r[1], r[3]) for r in mx["r"])
      == [("701", "120", day(120)), ("705", "20", day(20))]
      and all(r[2] and r[4] and r[5] for r in mx["r"]), mx)
check("وفي الخارج: عند من", D["out"][0]["r"][0][2] == "محل الياسمين",
      D["out"][0])
check("ورقم التشغيل يفتح «حركة الطقم»", D["sets"] == BASE + "/sets"
      and get("sets", {"by": "no", "q": "701"})[0] == 200)
check("نسخ الخلاصة: نصّ البرنامج نفسه", D["copy"] == sa.summary_text(
      R, w, nf.f2, kv.unit()) and "MX7: 2 طقم" in D["copy"], D.get("copy"))
check("اختيار الموديلات: قائمة البرنامج بأعدادها (في الخزنة والخارج)",
      ["MX7", 3] in D["names"] and ["RG12", 1] in D["names"], D["names"])
code, h2 = get("ages", {"m": json.dumps(["MX7"]), "d": day(25)})
t2 = table(h2, "in")
check("حتى تاريخٍ سابق وموديلٍ مختار: 701 وحده بعمره يومها (95)",
      t2[1][1:5] == ["MX7", "1", "95", "95"] and len(t2) == 3
      and f'value="{day(25)}"' in h2 and "↺ الكل" in h2, t2)
check("ورابط الطباعة يحمل التاريخ والموديلات نفسها",
      f"/doc/stock_aging/0?d={day(25)}" in h2 and "%5B%22MX7%22%5D" in h2)
code, p = get("doc/stock_aging/0", {"m": json.dumps(["MX7"]), "d": day(25)})
check("المعاينة والطباعة بقالب البرنامج بأرقام التشغيل", code == 200
      and "أعمار الموديلات" in p and "701" in p and "705" not in p
      and "RG12" not in p, code)
bad = [get("ages", q)[0] for q in ({"m": "[[1],{"}, {"m": "7"}, {"d": "xx"},
                                   {"m": json.dumps([{"a": 1}])})]
check("ومدخلٌ غير صالح لا يكسر الصفحة", bad == [200] * 4, bad)
check("واسم موديلٍ فيه وسوم لا يُنفَّذ في الصفحة",
      "<img src=x>" not in h and XSS in [m["m"] for m in D["in"]])

print("── 3) قسم الربحية = شاشة البرنامج")
code, h = get("ages", {"s": "profit"})
with db(readonly=True) as c:
    d1 = my.first_day(c)
    P = mp.by_stock(c, d1, day(0))
TT = mp.totals(P)
t = table(h, "in")


def prow(r):
    n = (["بالوزن", "—", "—"] if r.get("by_weight") else
         [f'{r["pieces"]:,}', f'{r["outside"]:,}', f'{r["count"]:,}'])
    return n + [w(r["net_weight"]), w(r["small_stones"]), w(r["big_stones"])]


check("العدد · المباع (في الخارج) · المخزون · الوزن · الفصوص · الأحجار",
      code == 200 and [r[1:] for r in t[1:-1]]
      == [[r["model"], *prow(r)] for r in P] and len(P) >= 3,
      (t[1:-1], [[r["model"], *prow(r)] for r in P]))
mx = next(r for r in t if r[1] == "MX7")
check("MX7: العدد 3 = 1 مباع + 2 في المخزون", mx[2:5] == ["3", "1", "2"], mx)
check("والإجمالي", t[-1][2:] == prow(TT), (t[-1], prow(TT)))
check("الجدول وحده: لا بطاقات ولا نصوص ولا «ما لم يُبَع بعد»",
      only_table(h) and h.count('class="panel pane"') == 1
      and not any(k in h for k in (
          "يُبَع بعد", "موديلات بِيع منها", "صافي الأجور",
          "متوسط أجرة الجرام", "الأكثر مبيعاً")))
check("وبحث الموديل باقٍ فوقه بلا تبويبات", 'id="mq"' in h
      and 'data-pane="out"' not in h and "sub .chip').length" in h)
check("يفتح على كل الفترات من أول حركة", f'name="d1" value="{d1}"' in h
      and f'value="{day(0)}"' in h)
cp = data(h)["copy"].split("\n")
check("نسخ الجدول: أعمدته وصفٌّ لكل موديل", cp[0].split("\t")[:4] == [
    "رقم الموديل", "العدد", "المباع (في الخارج)", "المخزون (الموجود حالياً)"]
    and len(cp) == len(P) + 1, cp)
code, h3 = get("ages", {"s": "profit", "d1": day(10), "d2": day(0)})
with db(readonly=True) as c:
    P3 = mp.by_stock(c, day(10), day(0))
check("من/إلى: جدول الفترة وحدها", code == 200
      and f'value="{day(10)}"' in h3 and [r[1:] for r in table(h3, "in")[1:-1]]
      == [[r["model"], *prow(r)] for r in P3])

print("── 4) القفل والحفظ على الجوال")
check("ضمن اللوحات التي يقفلها المدير بالرمز",
      dict(mweb.lockable()).get("ages") == "أعمار وربحية الموديل")
with db(readonly=True) as c:
    L = {p["u"] for p in mweb.offline_list(c, BASE)}
check("وتُحفظ على جوال المدير بقسميها", {
    BASE + "/ages", BASE + "/ages?s=profit"} <= L)
with db() as c:
    mweb.set_ops_pin(c, "4821") if hasattr(mweb, "set_ops_pin") else \
        mweb._set(c, mweb.K_OPS_PIN, "4821")
    mweb._set(c, mweb.K_LOCKED, json.dumps(["ages"]))
codes = [get(p, q) for p, q in (("ages", None), ("ages", {"s": "profit"}),
                                ("doc/stock_aging/0", None))]
check("مقفلة بالرمز: القسمان والورقة تطلب الرمز ولا تعرض رقماً",
      all("MX7" not in b and "701" not in b for _c, b in codes)
      and all('type="password"' in b for _c, b in codes),
      [(c_, "MX7" in b) for c_, b in codes])
with db(readonly=True) as c:
    L = {p["u"] for p in mweb.offline_list(c, BASE)}
    r1 = mweb.offline_ok(c, ["doc", "stock_aging", "0"])
    r2 = mweb.offline_ok(c, ["ages"])
    pin = mw._get(c, mweb.K_OPS_PIN).strip()
check("ولا تُحفظ على جوالٍ لم يفتحها", not r1 and not r2
      and not any("/ages" in u or "stock_aging" in u for u in L))
ck = (f"{mweb.OPS_COOKIE}="
      + mweb._ops_cookie_value(mw._csrf(TOK, SECRET), pin))
check("وبعد إدخال الرمز تُفتح", "MX7" in get("ages", None, ck)[1]
      and "701" in get("doc/stock_aging/0", None, ck)[1])

print(f"\nالنتيجة: {len(OK)} ✔   {len(BAD)} ✘")
sys.exit(1 if BAD else 0)
