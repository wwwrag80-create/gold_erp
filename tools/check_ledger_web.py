# -*- coding: utf-8 -*-
"""رابط المدير: «أرصدة الحسابات» داخل الصناديق — كشاشة البرنامج (5.12.96).

    python3 tools/check_ledger_web.py

طلب صاحب النظام: «في رابط المدير في الصناديق إذا كان هناك حسابُ جهةٍ مثلاً
العملاء أو الشركاء أو الموردين أو جهات أخرى، عند النقر على حسابهم يفتح لي
جدول أرصدة الجهات مثل شاشة أرصدة الحسابات المساعدة، يبيّن كل الحسابات التي
توجد بهذا الحساب الأساسي».

يمرّ على `models_web.handle` مباشرةً (بلا متصفح) ويقارن كل سطرٍ ورقمٍ بجدول
شاشة البرنامج الحقيقية (`ui.subledger_screen.SubLedgerScreen`) نفسها.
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
T = tempfile.mkdtemp(prefix="ledger_web_")
os.environ["GOLD_ERP_DATA_DIR"] = T
os.environ["JADEITE_DATA_DIR"] = T
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import config  # noqa: E402

config.DB_PATH = pathlib.Path(T) / "t.db"
import main  # noqa: E402

for _l, f in main.prepare_steps():
    f()
from PyQt5 import QtWidgets  # noqa: E402

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
from database.database import db  # noqa: E402
from models import coa, entities, party_groups  # noqa: E402
from models.accounts import acc_id  # noqa: E402
from models.entities import add_entity  # noqa: E402
from services import ledger_web, manager_web as mweb  # noqa: E402
from services import models_web as mw  # noqa: E402
from services.accounting_engine import post_entry  # noqa: E402
from ui.subledger_screen import SubLedgerScreen  # noqa: E402

OK, BAD = [], []


def check(name, cond, info=""):
    (OK if cond else BAD).append(name)
    print(("  ✔ " if cond else "  ✘ ") + name + ("" if cond else f"  [{info}]"))


DAY = datetime.date.today().isoformat()
XSS = "محل <img src=x onerror=1>"


def give(c, acc, gold=0.0, cash=0.0):
    """رصيدٌ للحساب مقابل الأرصدة الافتتاحية والصندوق — موجبه مدين."""
    lines = []
    for a, s in ((acc, 1), (None, -1)):
        for v, d, k, box in ((gold, "gold_debit", "gold_credit", "3900"),
                             (cash, "cash_debit", "cash_credit", "1400")):
            v = v * s
            if v:
                lines.append({"account_id": a or acc_id(c, box),
                              d if v > 0 else k: abs(v)})
    post_entry(c, DAY, "رصيد", lines, source_table="manual", username="t")


with db() as c:
    E = {}
    for k, nm, typ, g, m, kw in (
            ("A", "محل الياسمين", "customer", 120.5, 900, {"phone": "0501112223"}),
            ("B", XSS, "customer", -14.25, 0, {}),
            ("Z", "عميل بلا رصيد", "customer", 0, 0, {}),
            ("S", "مورد الأحجار", "supplier", 0, -3500,
             {"vat_number": "311111111111113"}),
            ("P", "أحمد", "partner", -30, -1200, {"share_percent": 60}),
            ("Q", "سعد", "partner", 5, 0, {"share_percent": 40}),
            ("O", "أمانة ورثة", "other", 44, -10, {}),
            ("M", "موظف الإدارة", "employee", 0, 300, {"basic_salary": 4000}),
            ("W", "عامل الجلي", "worker", 0, 150, {"basic_salary": 2000})):
        E[k] = add_entity(c, nm, typ, username="t", **kw)
        r = entities.get_entity(c, E[k])
        if g or m:
            give(c, r["account_id"], g, m)
        if typ == "partner":
            give(c, r["capital_account_id"], -100, -50000)
        if typ in ("employee", "worker"):
            give(c, r["capital_account_id"], 0, -700)
    # مجموعة عملاءٍ داخل حساب العملاء: عميلان فيها
    GID = party_groups.create_group(c, "عملاء الرميزان", "t")
    GID = GID["id"] if isinstance(GID, dict) else GID
    for i, (nm, g) in enumerate((("فرع العليا", 10), ("فرع الملز", -3))):
        x = add_entity(c, nm, "customer", username="t", group_id=GID)
        give(c, entities.get_entity(c, x)["account_id"], g, 100 * (i + 1))
    CODE = {k: c.execute("SELECT code FROM accounts WHERE id=?", (
        entities.ledger_root(c, k),)).fetchone()[0]
        for k in ("customer", "supplier", "other")}
    GCODE = c.execute("SELECT code FROM accounts WHERE id=?",
                      (GID,)).fetchone()[0]
    CODE.update(partner="3100", employee="2200", worker="2250")
    TOK = mw.ensure_token(c)
    mw.set_enabled(c, True)
    SECRET = mw._get(c, mw.K_SECRET)
    mweb._set(c, mweb.K_BOXES, json.dumps([
        {"id": "b9", "name": "حسابات الجهات", "codes": [
            CODE["customer"], CODE["supplier"], "3100", CODE["other"],
            "1950", "2200", "2250", "1400"]},
        {"id": "b8", "name": "مجموعة", "codes": [GCODE, "3120"]}]))
BASE = "/m/" + TOK
AID = {}
with db(readonly=True) as c:
    for r in c.execute("SELECT id, code FROM accounts"):
        AID[r["code"]] = r["id"]


def get(path, query=None, cookie=""):
    r = mw.handle("GET", [TOK] + [p for p in path.split("/") if p],
                  query or {}, {"Cookie": cookie} if cookie else {}, None)
    b = r["body"]
    return r["code"], (b.decode("utf-8", "replace")
                       if isinstance(b, bytes) else b)


def text(x):
    return " ".join(_html.unescape(re.sub(r"<[^>]+>", " ", x)).split())


def rows(h):
    """[(الاسم، [الأرقام بحالاتها]…)] من صفحة الرابط + صفّ الإجمالي."""
    t = h[h.index('id="lgt"'):]
    t = t[:t.index("</table>")]
    out, tot = [], None
    for tr in re.findall(r"<tr[^>]*>.*?</tr>", t, re.S):
        nums = [tuple(text(x).rsplit(" ", 1)) for x in re.findall(
            r'<td class="n [^>]*>(.*?)</td>', tr, re.S)]
        if "data-s=" in tr:
            nm = re.search(r"<b>(.*?)</b>", tr, re.S).group(1)
            out.append((_html.unescape(nm), nums))
        elif 'class="tot"' in tr:
            tot = nums
    return out, tot


SCR = SubLedgerScreen({"id": 1, "username": "t", "role": "admin"})
SCR.hide_zero.setChecked(False)
SCR.dims.setCurrentIndex(0)


def desk(key, branch=False):
    """[(الاسم، أرقام الجدول)] من شاشة البرنامج الحقيقية."""
    SCR.by_branch.setChecked(branch)
    SCR.open_key(key)
    SCR.refresh()
    t = SCR.table
    out = []
    for r in range(t.rowCount()):
        cells = [t.item(r, c_).text() if t.item(r, c_) else ""
                 for c_ in range(t.columnCount() - 1)]
        out.append(cells)
    return out


print("── 1) لوحة الصناديق: الحساب الرئيسي يفتح جدوله")
c_, H = get("boxes", {"b": "b9"})
c_, HD = get("boxes", {"b": "b9", "v": "det"})
for k in ("customer", "supplier", "partner", "other", "employee", "worker"):
    u = _html.escape(f"{BASE}/boxes?b=b9&l={CODE[k]}")
    check(f"حساب {CODE[k]} ({entities.TYPE_LABELS.get(k, k)}): النقر على اسمه"
          " يفتح جدول حساباته — تقريراً وتفصيلاً",
          f'class="acn" href="{u}"' in H and f'class="acn" href="{u}"' in HD
          and H.count(u) == 2, H.count(u))
with db(readonly=True) as c:
    u = f"{BASE}/stmt?acc={acc_id(c, '1400')}"
check("والصندوق نفسه (بلا حساباتٍ تحته) يفتح كشفه كما كان",
      f'class="acn" href="{u}"' in H and "l=1400" not in H)
check("وزرّ «كشف» والحذف باقيان لكل حساب", H.count('data-del="') == 8
      and H.count("/stmt?acc=") == 9, (H.count('data-del="'),
                                       H.count("/stmt?acc=")))
c_, B0 = get("boxes")
check("واللوحة تفتح بلا اختيارٍ كما كانت", c_ == 200 and "حسابات الجهات" in B0)

print("── 2) الأرقام: سطراً سطراً كشاشة البرنامج")
for k in ("customer", "supplier", "other"):
    c_, h = get("boxes", {"b": "b9", "l": CODE[k]})
    web, tot = rows(h)
    prog = desk(k)
    check(f"{entities.TYPE_LABELS[k]}: الأسماء والأرصدة والحالات كما في"
          f" البرنامج ({len(prog)})",
          c_ == 200 and len(prog) >= 1 and [
              [n, x[0][0], x[0][1], x[1][0], x[1][1]] for n, x in web]
          == [[p[0], *p[2:6]] for p in prog], (web, prog))
    with db(readonly=True) as c:
        sm, _d = entities.subledger_summary(c, k)
    check("  وإجماليها = بطاقات الشاشة", (tot[0][0], tot[1][0])
          == (SCR.c_gold.value_lbl.text(), SCR.c_cash.value_lbl.text())
          == (mweb._w(sm["total_gold"]), mweb._m(sm["total_cash"])),
          (tot, sm))
c_, h = get("boxes", {"b": "b9", "l": "3100"})
web, tot = rows(h)
prog = desk("partner")
check("الشركاء: الجاري ورأس المال ذهباً ونقداً كما في البرنامج",
      [[n, *[y[0] for y in x]] for n, x in web]
      == [[p[0], *p[2:6]] for p in prog] and len(web) == 2, (web, prog))
check("  ولكل شريكٍ كشفُ جاريه وكشفُ رأس ماله", h.count(">رأس المال</a>") == 2
      and "جاري<br><small>الذهب" in h)
for k, code in (("employee", "2200"), ("worker", "2250"),
                ("employee", "1950")):
    c_, h = get("boxes", {"b": "b9", "l": code})
    web, tot = rows(h)
    check(f"{code}: السلف والمستحقات لكل {entities.TYPE_LABELS[k]}"
          " (نقداً وحده)", len(web) == 1 and web[0][1] == [
              ("300.00" if k == "employee" else "150.00", "مدين"),
              ("-700.00", "دائن")] and "سلف<br><small>النقد" in h
          and "الذهب (" not in h[h.index('id="lgt"'):], web)

print("── 3) الفروع والمسار والرجوع")
c_, h = get("boxes", {"b": "b9", "l": CODE["customer"]})
check("العملاء: زرّا «كل الحسابات» و«بالفروع» (فيها مجموعة)",
      "📁 بالفروع" in h and f"l={CODE['customer']}&amp;br=1" in h)
check("  والاسم بلا فروعٍ ولا رمزٍ يُنفَّذ (نصٌّ مهرَّب)",
      "<img src=x" not in h and "&lt;img src=x" in h)
c_, hb = get("boxes", {"b": "b9", "l": CODE["customer"], "br": "1"})
web, tb = rows(hb)
prog = desk("customer", True)
check("«بالفروع»: كل مجموعةٍ سطرٌ برصيدها المجمّع كما في البرنامج",
      [[n, x[0][0], x[0][1], x[1][0], x[1][1]] for n, x in web]
      == [[p[0], *p[2:6]] for p in prog] and tb == rows(h)[1], (web, prog))
go = _html.escape(f"{BASE}/boxes?b=b9&l={GCODE}&up={CODE['customer']}")
check("  و«فتح الفرع» يفتح حساباته", go in hb)
c_, hg = get("boxes", {"b": "b9", "l": GCODE, "up": CODE["customer"]})
web, _t = rows(hg)
check("  الفرع: حساباه بأرصدتهما، والرجوع إلى الفروع", [n for n, _x in web]
      == ["فرع العليا", "فرع الملز"] and _html.escape(
          f"{BASE}/boxes?b=b9&l={CODE['customer']}&br=1") in hg, web)
check("  والمسار من الجذر حتى الحساب", "المسار:" in hg
      and "عملاء الرميزان" in hg.split("المسار:")[1][:400])
c_, hx = get("boxes", {"b": "b8", "l": GCODE})
check("ومجموعةٌ أُضيفت للقسم مباشرةً تُفتح كذلك وترجع إليه", rows(hx)[0] == web
      and f'id="lgb" href="{BASE}/boxes?b=b8"' in hx)
check("حسابٌ غير موجود: رسالةٌ لا خطأ", "غير موجود" in get(
    "boxes", {"b": "b9", "l": "999999"})[1])
c_, h1 = get("boxes", {"b": "b9", "l": "1400"})
check("وحساب حركةٍ كُتب رقمه في الرابط: بلا خطأ", c_ == 200
      and "لا حسابات تحت" in h1)

print("── 4) البحث والعرض والطباعة")
check("في الصفحة: البحث والعرض وإخفاء الصفرية والترتيب", all(
    f'id="{i}"' in h for i in ("lgq", "lgd", "lgz", "lgs", "lgp", "lgkn")))
c_, d = get(f"doc/balances/{AID[CODE['customer']]}")
check("«طباعة»: ورقة أرصدة الحسابات نفسها", c_ == 200
      and "كشف الأرصدة المجمعة" in d and "محل الياسمين" in d
      and "عميل بلا رصيد" in d and "فرع العليا" in d)
c_, d = get(f"doc/balances/{AID[CODE['customer']]}",
            {"z": "1", "show": "gold"})
check("  وبما اختير في الصفحة: الصفرية مخفية والذهب وحده",
      "عميل بلا رصيد" not in d and "الأجور (ريال)" not in d
      and "محل الياسمين" in d)
c_, d = get(f"doc/balances/{AID[CODE['customer']]}", {"q": "الياسمين"})
check("  وبالبحث", "محل الياسمين" in d and "فرع العليا" not in d)
c_, d = get(f"doc/balances/{AID['3100']}")
check("  والشركاء: جاريهم ورأس مالهم في الورقة", c_ == 200 and "أحمد" in d
      and "رأس المال" in d and mweb._m(50000) in d)
check("  ورقمٌ لا حساب له: غير موجودة", get("doc/balances/999999")[0] == 404)

print("── 5) القفل والحفظ على الجوال")
with db(readonly=True) as c:
    L = {p["u"]: p["f"] for p in mweb.offline_list(c, BASE)}
want = [f"{BASE}/boxes?b=b9&l={CODE[k]}" for k in CODE] + [
    f"{BASE}/boxes?b=b9&l={CODE['customer']}&br=1",
    f"{BASE}/boxes?b=b9&l={GCODE}&up={CODE['customer']}",
    f"{BASE}/boxes?b=b8&l={GCODE}",
    f"{BASE}/doc/balances/{AID[CODE['customer']]}"]
check("جداول الأقسام وفروعها وورقتها محفوظةٌ على الجوال",
      all(u in L and L[u] for u in want), [u for u in want if u not in L])
check("  والحسابات بلا فروعٍ لا صفحة لها",
      f"{BASE}/boxes?b=b9&l=1400" not in L)
with db() as c:
    give(c, entities.get_entity(c, E["S"])["account_id"], 0, -25)
with db(readonly=True) as c:
    L2 = {p["u"]: p["f"] for p in mweb.offline_list(c, BASE)}
us, uo = (f"{BASE}/boxes?b=b9&l={CODE[k]}" for k in ("supplier", "other"))
check("  وحركة موردٍ تحدّث جدول الموردين وحده", L[us] != L2[us]
      and L[uo] == L2[uo])
with db() as c:
    mweb.set_ops_pin(c, "4821")
    mweb._set(c, mweb.K_LOCKED, json.dumps(["boxes"]))
    pin = mw._get(c, mweb.K_OPS_PIN).strip()
ck = (f"{mweb.OPS_COOKIE}="
      + mweb._ops_cookie_value(mw._csrf(TOK, SECRET), pin))
PG = [("boxes", {"b": "b9", "l": CODE["customer"]}),
      (f"doc/balances/{AID[CODE['customer']]}", None)]
check("«الصناديق» مقفلة: الجدول والورقة يطلبان الرمز", all(
    "الياسمين" not in b and 'type="password"' in b
    for _c, b in (get(*x) for x in PG)))
check("  وبعد الرمز يُفتحان", all("الياسمين" in get(*x, ck)[1] for x in PG))
with db(readonly=True) as c:
    L = {p["u"] for p in mweb.offline_list(c, BASE)}
    r = [mweb.offline_rule(c, p.split("/"), q) for p, q in PG]
    ru = [mweb.offline_rule(c, p.split("/"), q, True) for p, q in PG]
check("  ولا تُحفظ على جوالٍ لم يفتحها — وتُحفظ بقفلها على من فتحها",
      not any("&l=" in u or "doc/balances" in u for u in L)
      and r == [(False, "")] * 2 and ru == [(True, "boxes")] * 2, (r, ru))
with db() as c:
    mweb._set(c, mweb.K_LOCKED, json.dumps(["customers"]))
got = [get(*x)[1] for x in PG] + [get("boxes", {
    "b": "b9", "l": CODE["customer"], "br": "1"})[1], get("boxes", {
        "b": "b8", "l": GCODE})[1]]
check("لوحة العملاء وحدها مقفلة: جدول العملاء ومجموعاتهم خلف رمزها",
      all("الياسمين" not in b and "فرع العليا" not in b
          and 'type="password"' in b for b in got))
check("  والموردون والشركاء مفتوحون", "مورد الأحجار" in get(
    "boxes", {"b": "b9", "l": CODE["supplier"]})[1]
    and "أحمد" in get("boxes", {"b": "b9", "l": "3100"})[1])
with db(readonly=True) as c:
    L = {p["u"] for p in mweb.offline_list(c, BASE)}
    ru = [mweb.offline_rule(c, p.split("/"), q, True) for p, q in PG]
    r = [mweb.offline_rule(c, p.split("/"), q) for p, q in PG]
check("  وعلى الجوال كذلك", us in L and f"{BASE}/boxes?b=b9&l="
      f"{CODE['customer']}" not in L and r == [(False, "")] * 2
      and ru == [(True, "customers")] * 2, (r, ru))

print(f"\nالنتيجة: {len(OK)} ✔   {len(BAD)} ✘")
sys.stdout.flush()
os._exit(1 if BAD else 0)
