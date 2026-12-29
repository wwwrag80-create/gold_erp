"""رابط المدير على سنة البرنامج نفسه — ينتقل معه في لحظته (5.12.95).

    python3 tools/check_link_year.py

الحال كما يقع عند صاحب النظام: اليوم في سنةٍ (Y) وينتقل بالبرنامج إلى السنة
التالية (Y+1) **قبل** أن يأتي يومها. فالرابط:

* يبقى على Y ما دام البرنامج عليها — ولو بُدئت Y+1 ولم يُنتقل إليها.
* وينتقل لحظة الانتقال: لوحة العملاء والكشف والصناديق والموديلات والربح
  بأرقام السنة الجديدة، كالبرنامج، بلا شريط «للاطلاع» ولا صفحةٍ فارغة.
* ويُسجَّل منه في السنة الجديدة — ويرجع مع البرنامج إن رجع.
* ورمزه وأقفاله تتبعه، ومن كتب عمليةً قبل الانتقال لا تُرحَّل على حسابٍ آخر.
* وعلى شاشة الدخول وبعد إعادة التشغيل: آخر سنةٍ كان عليها البرنامج.
"""
import datetime
import json
import os
import pathlib
import re
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
T = tempfile.mkdtemp(prefix="link_year_")
os.environ["JADEITE_DATA_DIR"] = T
os.environ["GOLD_ERP_DATA_DIR"] = T
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import main  # noqa: E402
from PyQt5 import QtGui, QtWidgets  # noqa: E402

from database.database import db  # noqa: E402
from models import customer_board as cb, inventory as inv  # noqa: E402
from models import invoices, models_catalog as mc  # noqa: E402
from models import opening_stock as ops, vouchers  # noqa: E402
from models.entities import add_entity  # noqa: E402
from services import login_flow, manager_web as mwb  # noqa: E402
from services import models_web as mw, photo_server, tenant_db  # noqa: E402
from services import work_year, year_db  # noqa: E402

OK, BAD = [], []


def check(name, cond, info=""):
    (OK if cond else BAD).append(name)
    print(("  ✔ " if cond else "  ✘ ") + name
          + ("" if cond else f"  [{str(info)[:700]}]"))


tenant_db.set_active_tenant("factory-LY-1")
for _l, f in main.prepare_steps():
    f()
login_flow.bootstrap_tenant_db()
app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
Y = datetime.date.today().year
NEW = Y + 1
TODAY = datetime.date.today().isoformat()
# بيانات أول يناير — ولا تُؤرَّخ في الغد حين يُشغَّل الفحص في أوله
E2, E3, E4 = (min(f"{Y}-01-0{k}", TODAY) for k in (2, 3, 4))
D1 = f"{NEW}-01-01"
USER = {"id": 1, "username": "t", "role": "admin", "full_name": "م",
        "role_local": "accountant"}


def set_row(no, model, gold):
    return {"wo_no": no, "model_no": model, "gold": gold, "small_stones": 0,
            "big_stones": 0, "wage_per_gram": 10}


def acc_of(c, eid):
    return c.execute("SELECT a.id, a.code FROM entities e JOIN accounts a ON"
                     " a.id=e.account_id WHERE e.id=?", (eid,)).fetchone()


for _m, _c in (("LY1", "#c94"), ("LY2", "#79c")):
    im = QtGui.QImage(200, 140, QtGui.QImage.Format_RGB32)
    im.fill(QtGui.QColor(_c))
    im.save(T + "/p.png")
    mc.set_image(_m, T + "/p.png")
with db() as c:
    work_year.set_year(c, "t", Y)
    A = add_entity(c, "عميل السنتين", "customer", username="t")
    B = add_entity(c, "عميل القديمة", "customer", username="t")
    A_ACC, A_CODE = acc_of(c, A)
    inv.create_work_orders_batch(
        c, [set_row(str(700 + i), f"LY{1 + i % 2}", 10 + i) for i in range(6)],
        E2, "t")
    W = {r[1]: r[0] for r in c.execute(
        "SELECT id, work_order_no FROM work_orders")}
    invoices.create_sale(c, A, [{"work_order_id": W["700"]}], E3,
                         "t", apply_vat=False)
    invoices.create_sale(c, B, [{"work_order_id": W["701"]}], E3,
                         "t", apply_vat=False)
    vouchers.create_voucher(c, "receipt", E4, "t", entity_id=A,
                            rows=[{"kind": "cash", "amount": 1111}])
    TOK = mw.ensure_token(c)
    mw.set_enabled(c, True)
    mw.set_mode(c, "lan")
mw.register()
srv = photo_server._bind(0)
threading.Thread(target=srv.serve_forever, daemon=True).start()
ROOT_URL = f"http://localhost:{srv.server_address[1]}/{mw.PREFIX}/"


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


OPENER = urllib.request.build_opener(_NoRedirect)
COOKIE = {"v": ""}


def req(path="", data=None, tok=None):
    """(الحالة، النصّ، الترويسات) — عبر الخادم الحقيقي كما يطلب الجوال."""
    body = None if data is None else json.dumps(data).encode()
    r = urllib.request.Request(ROOT_URL + (tok or TOK) + path, body)
    if COOKIE["v"]:
        r.add_header("Cookie", COOKIE["v"])
    try:
        with OPENER.open(r, timeout=60) as x:
            return x.status, x.read().decode("utf-8", "replace"), x.headers
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", "replace"), e.headers


def attr(h, k):
    m = re.search(rf'data-{k}="([^"]*)"', h)
    return m[1] if m else None


def pill(h):
    m = re.search(r'class="yr(?:pill|now)[^>]*>📅 سنة (\d+)', h)
    return m and int(m[1])


NO = [0]


def post(path, data, page):
    """إرسالٌ من صفحةٍ مفتوحة `page` — بهويّتها كما يرسلها الجوال."""
    NO[0] += 1
    d = dict(data, csrf=attr(page, "csrf"), db=attr(page, "db"))
    d.setdefault("nonce", f"link-year-{NO[0]:05d}")
    return json.loads(req(path, d)[1])


class _Main(QtWidgets.QWidget):
    """زرّ «📅» الحقيقي في النافذة — بلا بناء بقية النافذة."""
    from ui.main_window import MainWindow as _MW
    _switch_year = _MW._switch_year
    user = USER

    def _release_screens(self):
        pass

    _refresh_year_button = _rebuild_screens = _release_screens


WIN = _Main()


def move(y):
    WIN._switch_year(y)
    if work_year.year() != y:
        raise SystemExit(f"لم ينتقل البرنامج إلى {y}")


def board_prog():
    """شاشة «إحصائية العملاء» في البرنامج كما تفتح: منذ البداية حتى اليوم."""
    with db(readonly=True) as c:
        r = cb.board(c, None, work_year.ref_date().isoformat())
    return {x["name"]: (round(x["gold"]["remaining"], 2),
                        round(x["cash"]["remaining"], 2)) for x in r["rows"]}


def board_link(side):
    h = req(f"/?tab=customers&side={side}")[1]
    return h, {re.sub(r"<[^>]+>", "", m[0]).strip(): m[1] for m in
               re.findall(r"<tr[^>]*data-s[^>]*>.*?<td[^>]*>(.*?)</td>(.*?)"
                          r"</tr>", h, re.S)}


PAGES = [("الرئيسية", ""), ("دليل الموديلات", "/?tab=guide"),
         ("الوارد بتاريخ", "/?tab=received"),
         ("العملاء ذهب", "/?tab=customers&side=gold"),
         ("العملاء نقد", "/?tab=customers&side=cash"),
         ("أعمار الديون", "/?tab=customers&side=aging"),
         ("الأرباح والخسائر", "/?tab=pnl"),
         ("الأرباح: الشهر", "/?tab=pnl&per=month"),
         ("كشف حساب", "/stmt"), ("كشف العميل", f"/stmt?acc={A_ACC}"),
         ("كشف العميل: هذا الشهر", f"/stmt?acc={A_ACC}&per=month"),
         ("كشف العميل: هذه السنة", f"/stmt?acc={A_ACC}&per=year"),
         ("الحركة", "/moves"), ("الحركة: هذه السنة", "/moves?per=year"),
         ("الصناديق", "/boxes"), ("التحليل", f"/analytics?c={A}"),
         ("أعمار الموديلات", "/ages"), ("ربحية الموديل", "/ages?s=profit"),
         ("حركة الطقم", "/sets?by=no&q=702"), ("العمليات", "/ops"),
         ("بيع", "/ops/sale"), ("سند قبض", "/ops/receipt"),
         ("قيد", "/ops/journal"), ("توريد", "/ops/supply"),
         ("المبيعات الضريبية", "/taxs"), ("المشتريات الضريبية", "/taxp")]


def pages(y, tag, named=True):
    """كل لوحات الرابط: تفتح، وعلى سنة البرنامج واسمُها في رأسها، بلا شريط
    «للاطلاع». `named`: للمصنع سنةٌ مستقلة (وإلا لا تُكتب السنة)."""
    bad = []
    for name, p in PAGES:
        code, h, hd = req(p)
        if code != 200 or "Traceback" in h or 'class="yrban"' in h \
                or (attr(h, "db") or tag) != tag \
                or pill(h) != (y if named else None):
            bad.append((name, code, attr(h, "db"), pill(h),
                        'class="yrban"' in h))
    check(f"كل لوحات الرابط ({len(PAGES)}) تفتح على سنة {y}", not bad, bad)


print(f"── 1) البرنامج على {Y}")
h0 = req("")[1]
OLD_PAGE = req("/ops/receipt")[1]
check(f"الرابط على {Y}", year_db.link_year() is None and attr(h0, "db") == "main")
pages(Y, "main", named=False)
_h, G0 = board_link("cash")
check("ولوحة العملاء بعميليها", any("عميل السنتين" in k for k in G0)
      and any("عميل القديمة" in k for k in G0), G0)

print(f"── 2) بُدئت {NEW} ولم ينتقل البرنامج إليها بعد")
year_db.start_fresh_year(NEW, "t")
h = req("")[1]
check(f"الرابط ما زال على {Y} كالبرنامج", attr(h, "db") == "main"
      and pill(h) == Y, (attr(h, "db"), pill(h)))

print(f"── 3) انتقل البرنامج إلى {NEW} (واليوم {TODAY})")
V0 = json.loads(req("/ver")[1])["v"]
got = {}


def waiter():
    t = time.monotonic()
    got["v"] = json.loads(req(f"/ver?w={V0}")[1])["v"]
    got["t"] = time.monotonic() - t


th = threading.Thread(target=waiter)
th.start()
time.sleep(0.6)
move(NEW)
t1 = time.monotonic()
th.join(20)
check("وصفحةٌ مفتوحة على الجوال تعلم في لحظتها فتتجدّد وحدها",
      got.get("v") not in (None, V0) and time.monotonic() - t1 < 3, got)
h = req("")[1]
check(f"الرابط انتقل معه في اللحظة نفسها: «سنة {NEW}»",
      attr(h, "db") == str(NEW) and pill(h) == NEW, (attr(h, "db"), pill(h)))
pages(NEW, str(NEW))
check("لوحة العملاء: لا حركة من السنة السابقة قبل إدخال الأرصدة",
      all(v == (0, 0) for v in board_prog().values())
      and "1,111" not in board_link("cash")[0], board_prog())
g = req("/?tab=guide")[1]
check("ودليل الموديلات بموديلاته وصورها كما كان",
      "الموديل LY1" in g and "الموديل LY2" in g and g.count("/img/LY") >= 2)

print("── 4) الأرصدة الافتتاحية من البرنامج تظهر في الرابط فوراً")
with db() as c:
    ops.post(c, [{"code": A_CODE, "gold": 77.5, "cash": 3210.0,
                  "desc": "رصيد"}],
             [dict(set_row("702", "LY1", 12), code="1200")], D1, "t")
P = board_prog()
hc, _r = board_link("cash")
hg, _r = board_link("gold")
check("في شاشة البرنامج", any(v == (77.5, 3210.0) for v in P.values()), P)
check("وفي لوحة العملاء في الرابط بالأرقام نفسها",
      "3,210.00" in hc and "77.50" in hg and "1,111" not in hc,
      ("3,210.00" in hc, "77.50" in hg))
_heads = [re.sub(r"<[^>]+>", "", x) for x in
          re.findall(r"<th[^>]*>(.*?)</th>", hc + hg, re.S)]
_rem = re.findall(r'<td class="rem[^"]*">(?:<[^>]+>)*([\d,.]+)', hc)
check("ولا عمود «رصيد سابق» فيها — ورصيد أول المدة داخل «الباقي»",
      "الباقي" in _heads and not any("سابق" in x for x in _heads)
      and "3,210.00" in _rem, (_heads, _rem))
ha = req("/?tab=customers&side=aging")[1]
check("وأعمار الديون", "عميل السنتين" in ha and "3,210" in ha)
for nm, q in (("كل الحركة", "&per=all"), ("هذا الشهر", "&per=month"),
              ("هذه السنة", "&per=year"), ("اليوم", "&per=today")):
    hs = req(f"/stmt?acc={A_ACC}{q}")[1]
    check(f"كشف العميل «{nm}»: رصيد السنة الجديدة وحده",
          "3,210.00" in hs and "1,111" not in hs and 'class="yrban"' not in hs)
hs = req(f"/stmt?acc={A_ACC}&from={Y}-01-01&to={Y}-12-31")[1]
check(f"وبتاريخ {Y}: كشفه القديم للاطلاع، والرجوع إلى {NEW}",
      "1,111" in hs and "3,210.00" not in hs and "للاطلاع فقط" in hs
      and f"العودة إلى سنة {NEW}" in hs)
L = json.loads(req("/offline/list")[1])
F = [x["f"] for x in L["pages"] if "/stmt?acc=" in x["u"]]
check(f"ونسخة الجوال المحفوظة تعرف أنها من {NEW} (فيُجدَّد كل ما حُفظ قبلها)",
      L["v"].endswith(f".{NEW}") and F
      and all(f"@{NEW}|" in f for f in F),
      (L["v"], F[:2]))
hh = req("/sets?by=no&q=700")[1]
check("وحركة الطقم في السنة السابقة مرةً واحدة — لا تتكرّر",
      hh.count("حركة الطقم في") == 1 and hh.count("S-00001") >= 1,
      hh.count("حركة الطقم في"))

print("── 5) التسجيل من الرابط في السنة الجديدة")
page = req("/ops/receipt")[1]
day = re.search(r'id="date" type="date" value="([^"]+)"', page)[1]
check("تاريخ النموذج من أيام السنة الجديدة — كشاشة البرنامج",
      day == work_year.ref_date().isoformat() == D1, day)
check("والصفحة لا تبدّله إلى تاريخ الجوال", attr(page, "today") == "",
      attr(page, "today"))
RC = {"party": A, "date": day, "rows": [{"kind": "cash", "amount": 210}]}
r = post("/api/post/receipt", RC, page)
with db(readonly=True) as c:
    n_new = c.execute("SELECT COUNT(*) FROM vouchers").fetchone()[0]
n_old = year_db.read_other(year_db.main_db_path(),
                           "SELECT COUNT(*) n FROM vouchers")[0]["n"]
check(f"سند قبضٍ سُجّل في {NEW} — و{Y} كما هي", r.get("ok") and n_new == 1
      and n_old == 1, (r, n_new, n_old))
check("ورآه البرنامج في لوحة عملائه",
      any(v == (77.5, 3000.0) for v in board_prog().values()), board_prog())
r = post("/api/post/receipt", dict(RC, date=TODAY), page)
check(f"وتاريخٌ من {Y} يُرفض برسالةٍ تدلّ على سنته",
      not r.get("ok") and f"سنة {NEW} تبدأ" in r.get("error", ""), r)
TX = {"party": A, "subtype": "simplified", "pricing": "wage",
      "src": "free", "date": TODAY,
      "lines": [{"no": "X1", "weight": 5, "karat": 18, "rate": 10}]}
with db(readonly=True) as c:
    from models.tax_free import TAX_STOCK
    TX["stock"], TX["pay"] = (c.execute(
        "SELECT id FROM accounts WHERE code=?", (k,)).fetchone()[0]
        for k in (TAX_STOCK, "1400"))
with db() as c:
    from models import tax_free
    tax_free.ensure_accounts(c)
r = post("/tax/post/tax_sale", TX, page)
check("والفاتورة الضريبية بتاريخ اليوم وحده: لا تُسجَّل في سنةٍ لم يأتِ يومها",
      not r.get("ok") and f"سنة {NEW} تبدأ" in r.get("error", ""), r)

print("── 6) صفحةٌ فُتحت قبل الانتقال")
r = post("/api/delete", {"eid": 1}, OLD_PAGE)
check("لا يُحذف منها ولا يُعدَّل", not r.get("ok")
      and "حدّث الصفحة" in r.get("error", ""), r)
r = post("/api/post/receipt", dict(RC, rows=[{"kind": "cash", "amount": 5}]),
         OLD_PAGE)
check("وعمليةٌ كُتبت فيها لعميلٍ هو نفسه في السنتين تُسجَّل", r.get("ok"), r)
with db() as c:
    N1 = add_entity(c, "عميلٌ جديد في الجديدة", "customer", username="t")
move(Y)
with db() as c:
    O1 = add_entity(c, "عميلٌ آخر في السابقة", "customer", username="t")
OLD2 = req("/ops/receipt")[1]
move(NEW)
check("(العميلان المختلفان أخذا الرقم نفسه في السنتين)", N1 == O1, (N1, O1))
r = post("/api/post/receipt", dict(RC, party=O1), OLD2)
check("ولعميلٍ رقمُه لغيره في السنة الأخرى: تُرفض ولا تُسجَّل على غيره",
      not r.get("ok") and "عميلٌ آخر في السابقة" in r.get("error", ""), r)

print(f"── 7) رجع البرنامج إلى {Y}، ثم عاد")
NEWP = req("/ops/receipt")[1]
move(Y)
h = req("")[1]
check(f"رجع الرابط معه إلى {Y}", pill(h) == Y and attr(h, "db") == "main",
      (pill(h), attr(h, "db")))
pages(Y, "main")
hc, _r = board_link("cash")
check(f"ولوحة العملاء بأرقام {Y}", "3,210.00" not in hc and "عميل القديمة" in hc)
page = req("/ops/receipt")[1]
r = post("/api/post/receipt", dict(RC, date=TODAY, nonce="lost-reply-0001"),
         page)
check(f"والتسجيل منه في {Y}", r.get("ok"), r)
move(NEW)
mwb._nonces.clear()                       # أُعيد تشغيل الجهاز بعدها
r2 = post("/api/post/receipt", dict(RC, date=TODAY, nonce="lost-reply-0001"),
          page)
check("وعمليةٌ سُجّلت وانقطع ردّها قبل الانتقال: تُعاد بردّها لا بالرفض",
      r2.get("ok") and r2.get("again") and r2.get("no") == r.get("no"), r2)

err0, boot = [], login_flow.bootstrap_tenant_db


def _boom():
    raise RuntimeError("تعذّر الفتح")


import ui.main_window as _mwn  # noqa: E402
_mwn.err, _e0 = (lambda _p, e: err0.append(str(e))), _mwn.err
login_flow.bootstrap_tenant_db = _boom
WIN._switch_year(Y)
login_flow.bootstrap_tenant_db, _mwn.err = boot, _e0
check(f"وتعذّر فتح {Y}: يبقى البرنامج والرابط على {NEW} معاً",
      err0 and tenant_db.active_year() == NEW == work_year.year()
      == year_db.link_year(), (err0, tenant_db.active_year()))

print("── 8) رمز الرابط وأقفاله تتبعه بين السنتين")
with db() as c:
    TOK2 = mw.reset_token(c, "t") if hasattr(mw, "reset_token") else None
    if TOK2 is None:
        TOK2 = "z" * 24
        mw._set(c, mw.K_TOKEN, TOK2)
    mwb._set(c, mwb.K_BOXES, "[]")
TOK2 = TOK2 if isinstance(TOK2, str) else None
with db(readonly=True) as c:
    TOK2 = mw._get(c, mw.K_TOKEN)
code_new = req("", tok=TOK2)[0]
tenant_db.clear_active_tenant()
tenant_db.set_active_tenant("factory-LY-2")          # دخل مصنعٌ آخر على الجهاز
code, h, hd = req("", tok=TOK2)
check(f"ومصنعٌ آخر مفتوحٌ على الجهاز: الرابط يجد مصنعه وسنته ({NEW})",
      code == 200 and attr(h, "db") == str(NEW) and not hd.get("X-MW-Gone"),
      (code, attr(h, "db"), hd.get("X-MW-Gone")))
tenant_db.clear_active_tenant()
tenant_db.set_active_tenant("factory-LY-1")
year_db.activate(NEW)
move(Y)
code, h, hd = req("", tok=TOK2)
check(f"غُيّر الرابط في {NEW} ثم فُتحت {Y}: الجوال يعمل ولا يقال «أُلغي»",
      code_new == code == 200 and hd.get("X-MW-Gone") is None and pill(h) == Y,
      (code_new, code, hd.get("X-MW-Gone")))
c_old, _b, hd = req("", tok=TOK)
check("والرابط القديم ملغى في السنتين", c_old == 404, c_old)
with db() as c:
    mw.set_pin(c, "4826")
move(NEW)
check("ورمز الدخول الذي وُضع في إحداهما يُطلب في الأخرى",
      'name="pin"' in req("", tok=TOK2)[1])
with db() as c:
    mw.set_pin(c, "")
TOK = TOK2

print("── 9) شاشة الدخول وإعادة التشغيل")
tenant_db.clear_active_tenant()                     # خرج المستخدم
h = req("")[1]
check(f"خرج المستخدم: الرابط على آخر سنةٍ للبرنامج ({NEW})",
      attr(h, "db") == str(NEW), attr(h, "db"))
year_db._OPEN.clear()                               # أُعيد تشغيل الجهاز
h = req("")[1]
check("وأُعيد تشغيل الجهاز ولم يدخل أحد: كذلك", attr(h, "db") == str(NEW),
      attr(h, "db"))


def login(user):
    """ما بعد التحقق من الحساب (`login_flow._after_auth`)."""
    from services import cloud_auth, storage
    keep = (cloud_auth.apply_pending_profile, storage.start_backup_worker)
    cloud_auth.apply_pending_profile = lambda *a, **k: None
    storage.start_backup_worker = lambda *a, **k: None
    try:
        login_flow._after_auth({"tenant_id": "factory-LY-1"}, user)
    finally:
        cloud_auth.apply_pending_profile, storage.start_backup_worker = keep
    with db(readonly=True) as c:
        work_year.load(c, user)


login("t")
check(f"دخل المستخدم: البرنامج والرابط على {NEW}",
      tenant_db.active_year() == NEW == year_db.link_year() == work_year.year())
tenant_db.clear_active_tenant()
login("موظفٌ جديد")
check("ومن لم يختر سنةً من قبل يدخل على سنة البرنامج — لا على الأولى",
      tenant_db.active_year() == NEW == year_db.link_year() == work_year.year(),
      (tenant_db.active_year(), year_db.link_year(), work_year.year()))
reg = year_db.registry()
del reg["open"]
year_db._save(reg)
year_db._OPEN.clear()
check("وأول تشغيلٍ بعد التحديث وقبل الدخول: بتاريخ اليوم كما كان",
      year_db.link_year() is None, year_db.link_year())
year_db.follow_program()

print("── 10) «اليوم» داخل السنة — بتاريخ بدايتها")


def on(day, fn):
    class _D(datetime.date):
        @classmethod
        def today(cls):
            return datetime.date.fromisoformat(day)
    keep = datetime.date
    datetime.date = _D
    try:
        return fn()
    finally:
        datetime.date = keep


def both(day):
    return tuple(on(day, f).isoformat() for f in
                 (year_db.ref_today, work_year.ref_date))


year_db.set_year_start(NEW, f"{NEW}-01-05")
res = [both(TODAY), both(f"{NEW}-01-03"), both(f"{NEW}-01-05"),
       both(f"{NEW}-03-09")]
check(f"في {NEW} (بدايتها 5 يناير): أولها قبل بدايتها، ثم اليوم نفسه",
      res == [(f"{NEW}-01-05",) * 2] * 3 + [(f"{NEW}-03-09",) * 2], res)
an = on(f"{NEW}-03-09", mwb._an_default_from)
check("وتحليل العميل لا يبدأ من تاريخٍ في السنة السابقة",
      an == f"{NEW}-01-05", an)
move(Y)
res = [both(TODAY), both(f"{NEW}-01-03"), both(f"{NEW}-02-01")]
check(f"وفي {Y}: اليوم، ثم آخر أيامها بعد أن بدأت {NEW}",
      res == [(TODAY,) * 2, (f"{NEW}-01-03",) * 2, (f"{NEW}-01-04",) * 2], res)

print(f"\nالنتيجة: {len(OK)} ✔   {len(BAD)} ✘")
sys.stdout.flush()
os._exit(1 if BAD else 0)
