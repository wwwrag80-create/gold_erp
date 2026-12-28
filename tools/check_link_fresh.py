# -*- coding: utf-8 -*-
"""رابط المدير يعرض آخر ما في الجهاز — في كل صفحةٍ وكل خانة (5.12.122).

    python3 tools/check_link_fresh.py

كل نوعٍ من العمليات والتعديلات والحذف يُنفَّذ، وبعد **كل واحدةٍ** تُرسم كل صفحةٍ
يحفظها الجوال: ما تغيّر نصّه يجب أن تكون بصمته تغيّرت — وإلا عرضه الجوال قديماً.
ومعه: لا يفوت حفظٌ بصمةَ القاعدة، ولا تحمل صفحةٌ بصمةَ ما لم تقرأه، و«كما هي»
لا تُقال إلا لصفحةٍ لم يتغيّر فيها شيء.
"""
import datetime
import json
import os
import pathlib
import re
import sys
import tempfile
import time
from urllib.parse import parse_qsl, unquote, urlsplit

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tools")]
os.chdir(ROOT)
T = tempfile.mkdtemp(prefix="link_fresh_")
os.environ["GOLD_ERP_DATA_DIR"] = os.environ["JADEITE_DATA_DIR"] = T
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import config  # noqa: E402

config.DB_PATH = pathlib.Path(T) / "t.db"
import main  # noqa: E402

for _l, f in main.prepare_steps():
    f()
from PyQt5 import QtGui, QtWidgets  # noqa: E402

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
import full_seed  # noqa: E402
from database.database import db  # noqa: E402
from models import coa, doc_delete, entities, inventory  # noqa: E402
from models import models_catalog as mc, vouchers  # noqa: E402
from services import link_fp, manager_web as mweb  # noqa: E402
from services import models_web as mw  # noqa: E402

ok_n = bad_n = 0


def check(name, cond, info=""):
    global ok_n, bad_n
    if cond:
        ok_n += 1
        print("  ✔", name)
    else:
        bad_n += 1
        print("  ✘", name, f"[{str(info)[:600]}]" if info != "" else "")


with db() as c:
    TOK = mw.ensure_token(c)
    mw.set_enabled(c, True)
    mw.set_mode(c, "lan")
    mweb.set_ops_enabled(c, True)
BASE = f"/{mw.PREFIX}/{TOK}"
D = datetime.date.today()
_V = re.compile(r' data-(ver|csrf|h)="[^"]*"')


def photo(name, rgb):
    im = QtGui.QImage(48, 48, QtGui.QImage.Format_RGB32)
    im.fill(QtGui.QColor(*rgb))
    im.save(name, "PNG")


photo(str(mc.images_dir() / "M1.png"), (200, 160, 60))


def raw(u, headers=None):
    s = urlsplit(u)
    ps = [unquote(x) for x in s.path.split("/") if x][1:]
    return mw.handle("GET", ps, dict(parse_qsl(s.query)), headers or {}, b"")


def text(u):
    b = raw(u)["body"]
    b = b if isinstance(b, str) else b.decode("utf-8", "replace")
    return link_fp.CLOCK.sub("", _V.sub("", b))


# نماذج التسجيل تحمل أرصدة الصناديق كلها: تُطلب من الجهاز دائماً (لا من
# بصمتها) وتُحفظ للجهاز المطفأ بمهلتها — فلا تُفحص بصمتها على الأرصدة
def exact(p):
    return p.get("f") and not p.get("img") and not p.get("s") \
        and "/ops/" not in p["u"]


SEEN = {}                     # الرابط ← (بصمته، نصّه حين رُسم بها)
MISS, TOTAL, KINDS = [], [0, 0], []


def sweep(name):
    """بعد عملية: كل صفحةٍ ببصمةٍ لم تتغيّر يجب ألا يكون نصّها تغيّر."""
    with db(readonly=True) as c_:
        L = [p for p in mweb.offline_list(c_, BASE) if exact(p)]
    n = 0
    for p in L:
        u, now = p["u"], text(p["u"])
        old = SEEN.get(u)
        if old and old[1] != now:
            n += 1
            if old[0] == p["f"]:
                a, b = old[1], now
                i = next((i for i, (x, y) in enumerate(zip(a, b))
                          if x != y), 0)
                MISS.append((name, u[len(BASE):], a[max(0, i - 50):i + 30],
                             b[max(0, i - 10):i + 30]))
        SEEN[u] = (p["f"], now)
    TOTAL[0] += n
    TOTAL[1] += len(L)
    KINDS.append((name, n))


print("── 1) كل نوعٍ من العمليات: ما تغيّر على الصفحة تغيّرت بصمتها")
t0 = time.time()
LAST = [0]


def around(name, fn):
    r = fn()
    if name.startswith(("worker", "partner", "employee")):
        return r
    sweep(name)
    return r


with db() as c:
    ids = full_seed.seed(c, n_wo=14, around=around)
sweep("كل ما سبق")
check(f"{len(KINDS)} عملية من كل نوع: لا صفحةٌ تغيّرت وبقيت بصمتها "
      f"({TOTAL[0]} تغيّراً في {TOTAL[1]} رسمة)",
      not MISS and TOTAL[0] > 200 and len(KINDS) > 35,
      (len(MISS), MISS[:3]))
print(f"     ({time.time() - t0:.0f} ث)")


print("── 2) التعديل والحذف وتغيير الأسماء")


def one(q, *a):
    with db(readonly=True) as c_:
        r = c_.execute(q, a).fetchone()
        return r[0] if r else None


def write(fn):
    with db() as c_:
        return fn(c_)


A, B = ids["A"], ids["B"]
V = one("SELECT id FROM vouchers WHERE is_deleted=0 AND customer_id=?"
        " AND kind='receipt' ORDER BY id LIMIT 1", A)
WO = one("SELECT id FROM work_orders WHERE status='in_stock' AND is_deleted=0"
         " AND COALESCE(is_bulk,0)=0 ORDER BY id DESC LIMIT 1")


def edit_v(**k):
    def run():
        with db(readonly=True) as c_:
            v = dict(c_.execute("SELECT * FROM vouchers WHERE id=?",
                                (V,)).fetchone())
        write(lambda c_: vouchers.update_voucher(
            c_, V, "t", kind="receipt", entity_id=k.get("who", A),
            rows=k.get("rows", [{"kind": "cash", "amount": 77}]),
            notes=k.get("notes", v["notes"]),
            voucher_date=k.get("d", v["voucher_date"])))
    return run


def new_rec():
    global V
    V = write(lambda c_: vouchers.create_voucher(
        c_, "receipt", D.isoformat(), "t", entity_id=A,
        rows=[{"kind": "cash", "amount": 77}], notes="دفعة"))
    V = V["id"] if isinstance(V, dict) else V


def pic():
    p = os.path.join(T, "n.png")
    photo(p, (10, 20, 60))
    mc.set_image("M1", p)


def del_v():
    e = one("SELECT entry_id FROM vouchers WHERE id=?", V)
    doc_delete.delete_document(e, "t")


MISS.clear()
N0 = TOTAL[0]
STEPS = (
    ("سند قبض جديد", new_rec),
    ("تعديل بيانه وحده", edit_v(notes="بيانٌ آخر")),
    ("تعديل تاريخه وحده", edit_v(
        notes="بيانٌ آخر", d=(D - datetime.timedelta(days=3)).isoformat())),
    ("نقله إلى عميلٍ آخر بالمبلغ نفسه", edit_v(notes="بيانٌ آخر", who=B)),
    ("مبلغان بدل مبلغ — والمجموع كما هو", edit_v(
        who=B, rows=[{"kind": "cash", "amount": 70},
                     {"kind": "cash", "amount": 7}])),
    ("حذف السند", del_v),
    ("اسم عميلٍ وجوّاله", lambda: write(lambda c_: entities.update_entity(
        c_, A, "t", name="محل الياسمين الجديد", phone="0555000111"))),
    ("اسم الصندوق", lambda: write(lambda c_: coa.rename_account(
        c_, one("SELECT id FROM accounts WHERE code='1400'"),
        "الصندوق الكبير", "t"))),
    ("حسابٌ جديد بلا حركة", lambda: write(lambda c_: coa.add_sub_account(
        c_, one("SELECT parent_id FROM accounts WHERE code='1400'"),
        "صندوق الفرع", "t", measurement="cash"))),
    ("وزن طقمٍ وارد", lambda: write(lambda c_: inventory.edit_supply_item(
        c_, WO, 9.5, .1, .1, "t"))),
    ("باركود طقم", lambda: write(lambda c_: inventory.rename_work_order(
        c_, WO, "Z-77", "t"))),
    ("رقم موديل", lambda: write(lambda c_: mc.rename_model(
        c_, one("SELECT model_no FROM work_orders WHERE id=?", WO),
        "MZ9", "t"))),
    ("صورة موديل", pic),
)
for nm, fn in STEPS:
    v_a = mw.data_version()
    fn()
    if mw.data_version() == v_a:
        MISS.append((nm, "بصمة القاعدة لم تتغيّر"))
    sweep(nm)
check(f"{len(STEPS)} تعديلاً لا يغيّر أكثرُها المجموع: كلٌّ يصل صفحاته "
      f"({TOTAL[0] - N0} تغيّراً)", not MISS and TOTAL[0] - N0 > 60, MISS[:4])
nochg = [n for n, k in KINDS[-len(STEPS):] if not k
         and n not in ("حسابٌ جديد بلا حركة", "صورة موديل")]
check("وكل تعديلٍ منها ظهر على صفحةٍ واحدةٍ على الأقل", not nochg, nochg)


rd = raw(f"{BASE}/doc/vouchers/{V}")
check("ورقة السند المحذوف: «حُذف هذا المستند» لا ورقته القديمة",
      rd["code"] == 404 and "حُذف هذا المستند" in rd["body"], rd["code"])


with db() as c:
    from services.accounting_engine import post_entry  # noqa: E402
    a_ = one("SELECT account_id FROM entities WHERE id=?", A)
    b_ = one("SELECT account_id FROM entities WHERE id=?", B)
    E1 = post_entry(c, D.isoformat(), "يومية", [
        {"account_id": a_, "cash_debit": 9}, {"account_id": b_,
                                             "cash_credit": 9}],
        username="t")
    E1 = E1["id"] if isinstance(E1, dict) else E1
    c.execute("UPDATE journal_entries SET is_deleted=1 WHERE id=?", (E1,))
    E2 = post_entry(c, D.isoformat(), "يومية معدّلة", [
        {"account_id": a_, "cash_debit": 8}, {"account_id": b_,
                                             "cash_credit": 8}],
        username="t")
    E2 = E2["id"] if isinstance(E2, dict) else E2
    from models import doc_edits  # noqa: E402
    doc_edits.record(c, "manual", E1, "t", (0, 9), (0, 8), entry_id=E1,
                     new_entry_id=E2, kind="repost")
rd = raw(f"{BASE}/doc/manual/{E1}")
check("وقيدٌ عُدّل فصار بقيدٍ جديد: رابطه القديم يفتح الجديد",
      rd["code"] == 302 and rd["headers"].get("Location", "").endswith(
          f"/doc/manual/{E2}"), (rd["code"], rd["headers"].get("Location")))


print("── 3) بصمة القاعدة: لا يفوتها حفظ")
import sqlite3  # noqa: E402

k = sqlite3.connect(str(config.DB_PATH), isolation_level=None)
wal = str(config.DB_PATH) + "-wal"
k.execute("PRAGMA wal_checkpoint(RESTART)")
k.execute("UPDATE vouchers SET notes=notes||'1' WHERE id=?", (V,))
st, vs = os.stat(wal), []
vs.append(mw.data_version())
for i in range(3):
    k.execute("PRAGMA wal_checkpoint(RESTART)")
    k.execute("UPDATE vouchers SET notes=? WHERE id=?", (f"ب{i}", V))
    # ويندوز: تاريخ ملفٍّ مفتوحٍ قد لا يتغيّر، وحجمُه ثابتٌ بعد أن يمتلئ
    if os.stat(wal).st_size >= st.st_size:
        with open(wal, "r+b") as fh:
            fh.truncate(max(st.st_size, os.stat(wal).st_size))
    for p_ in (wal, str(config.DB_PATH)):
        os.utime(p_, ns=(st.st_atime_ns, st.st_mtime_ns))
    vs.append(mw.data_version())
check("ثلاث عمليات حفظٍ والملف بحجمه وتاريخه: البصمة تتغيّر مع كلٍّ",
      len(set(vs)) == 4, vs)
v_a = mw.data_version()
for _ in range(3):
    text(BASE)
    with db(readonly=True) as c:
        c.execute("SELECT COUNT(*) FROM journal_lines").fetchone()
check("والقراءة وحدها لا تغيّرها (لا تُعاد صفحةٌ بلا سبب)",
      mw.data_version() == v_a)
k.close()


print("── 4) حُفظ شيءٌ أثناء رسم الصفحة: لا تحمل بصمة ما لم تقرأه")
_nav = mweb.nav_html


def slow_nav(*a, **k_):
    # الأرقام قُرئت، والبرنامج يحفظ الآن قبل أن تكتمل الصفحة
    c_ = sqlite3.connect(str(config.DB_PATH))
    c_.execute("UPDATE vouchers SET notes='أثناء الرسم' WHERE id=?", (V,))
    c_.commit()
    c_.close()
    return _nav(*a, **k_)


v_a = mw.data_version()
mweb.nav_html = slow_nav
try:
    r = raw(f"{BASE}/stmt")
finally:
    mweb.nav_html = _nav
pv = re.search(r'data-ver="([^"]+)"', r["body"]).group(1)
check("بصمة الصفحة ما كان قبل القراءة — فتعلم أن بعدها جديداً وتتجدّد",
      pv == v_a == r["headers"]["X-MW-V"] and pv != mw.data_version(),
      (pv, v_a, mw.data_version()))


print("── 5) «أأنا كما أنا؟»: يردّ الجهاز بلا نصٍّ إن لم يتغيّر شيء")
u = f"{BASE}/stmt?acc=" + str(one(
    "SELECT account_id FROM entities WHERE id=?", A))
r1 = raw(u)
h1 = r1["headers"]["X-MW-H"]
r2 = raw(u, {"X-MW-H": h1})
check("الصفحة نفسها: «كما هي» بلا نصّ، ومعها وقتها وبصمتها الآن",
      r2["headers"].get("X-MW-Same") == "1" and not r2["body"]
      and f'data-h="{h1}"' in r1["body"] and r2["headers"]["X-MW-T"]
      and r2["headers"]["X-MW-V"] == mw.data_version())
write(lambda c_: vouchers.create_voucher(
    c_, "receipt", D.isoformat(), "t", entity_id=A,
    rows=[{"kind": "cash", "amount": 3}], notes="قبض"))
r3 = raw(u, {"X-MW-H": h1})
check("وبعد حركةٍ على الحساب: الصفحة الجديدة كاملةً ببصمةٍ أخرى",
      "X-MW-Same" not in r3["headers"] and r3["headers"]["X-MW-H"] != h1
      and len(r3["body"]) > 1000)
ub = f"{BASE}/stmt?acc=" + str(one(
    "SELECT id FROM accounts WHERE code='5830'"))
hb = raw(ub)["headers"]["X-MW-H"]
pk = json.loads(mw.handle("POST", [TOK, "offline", "pack"], {}, {}, json.dumps(
    {"u": [u, ub], "h": {u: h1, ub: hb}}).encode())["body"])["p"]
check("والحزمة كذلك: ما تغيّر بنصّه، وما لم يتغيّر «304» بلا تنزيل",
      pk[0]["s"] == 200 and len(pk[0]["b"]) > 1000 and pk[1]["s"] == 304
      and "b" not in pk[1] and pk[1]["h"]["X-MW-V"], [x["s"] for x in pk])
pk = json.loads(mw.handle("POST", [TOK, "offline", "pack"], {}, {}, json.dumps(
    {"u": [u]}).encode())["body"])["p"]
check("وجوالٌ لم يتحدّث عامله بعد: الحزمة كما كانت", pk[0]["s"] == 200)


print("── 6) كل كشفٍ يُفتح من الرابط محفوظٌ برابطه نفسه")
with db(readonly=True) as c:
    L = mweb.offline_list(c, BASE)
have = {p["u"] for p in L}
import html as _html  # noqa: E402

lost = set()
for p in L:
    if p.get("img") or "/offline/" in p["u"] or "/doc/" in p["u"]:
        continue
    for x in re.findall(r'(?:href|data-href)="([^"]+)"', raw(p["u"])["body"]):
        x = _html.unescape(x).split("#")[0]
        if x.startswith(BASE + "/stmt?") and "per=" not in x \
                and x not in have:
            lost.add(x[len(BASE):])
check("روابط الكشوف في كل الصفحات (الصناديق · الجهات · الأرصدة) كلها محفوظة",
      not lost, sorted(lost)[:5])
idle = one("SELECT a.id FROM accounts a WHERE a.is_postable=1 AND a.is_active=1"
           " AND NOT EXISTS (SELECT 1 FROM journal_lines l WHERE"
           " l.account_id=a.id) LIMIT 1")
check("وحسابٌ لم يتحرّك بعد له كشفه كذلك",
      f"{BASE}/stmt?acc={idle}" in have, idle)


print("── 7) بيانات الأطقم للجوال: ما تغيّر وحده يُحسب — والنتيجة كاملةً")
calls = [0]
_wi = mweb.wo_info


def counted(*a, **k_):
    calls[0] += 1
    return _wi(*a, **k_)


mweb.wo_info = counted
try:
    with db(readonly=True) as c:
        mweb.offline_wo(c)
        n_all, calls[0] = calls[0], 0
        mweb.offline_wo(c)
        n_none, calls[0] = calls[0], 0
    from models import invoices  # noqa: E402

    write(lambda c_: invoices.create_sale(
        c_, B, [{"work_order_id": WO}], D.isoformat(), "t", apply_vat=False))
    with db(readonly=True) as c:
        inc = mweb.offline_wo(c)
        n_one, calls[0] = calls[0], 0
        mweb._WO_KEEP.clear()
        full = mweb.offline_wo(c)
finally:
    mweb.wo_info = _wi
check("بلا جديد: لا يُحسب شيء، وبعد بيع طقمٍ: دفعته وحدها",
      n_all > 20 and n_none == 0 and 0 < n_one < n_all, (n_all, n_none, n_one))
check("والناتج كالحساب الكامل حرفاً بحرف",
      json.dumps(inc, sort_keys=True) == json.dumps(full, sort_keys=True))


print("── 8) كل صفحةٍ تتجدّد وحدها وهي مفتوحة")


def live(path):
    m = re.search(r'data-live="(\d)"', raw(BASE + path)["body"])
    return m and m.group(1)


L1 = {p: live(p) for p in (
    "", "?tab=guide", "?tab=received", "?tab=customers", "?tab=pnl", "/boxes",
    "/moves", "/stmt", "/ages", "/analytics", "/sets", "/taxs?tab=reg",
    "/taxp?tab=reg")}
check("اللوحات والكشوف والدليل وسجلّا الفواتير الضريبية",
      set(L1.values()) == {"1"}, L1)
L2 = {p: live(p) for p in ("/ops/sale", "/ops/receipt", "/taxs?tab=inv",
                           "/taxp?tab=inv")}
check("ونماذج التسجيل ما لم يلمسها المستخدم (فلا يضيع ما يكتبه)",
      set(L2.values()) == {"2"} and "form?tch||dlg()" in mweb.LIVE_JS, L2)
dv = one("SELECT entry_id FROM vouchers WHERE is_deleted=0 ORDER BY id DESC"
         " LIMIT 1")
du = next(p["u"] for p in L if "/doc/vouchers/" in p["u"])
rd = raw(du)
check("وورقة المستند (فاتورة · سند) كذلك",
      mweb.DOC_JS.strip()[-60:] in rd["body"] and 'data-h="' in rd["body"]
      and "connect-src 'self'" in rd["headers"]["Content-Security-Policy"])

check("وصفحةٌ واحدة تنتظر الجديد عند الجهاز وتُخبر الباقي — المتصفح يفتح ستّ"
      " وصلاتٍ فقط، فلا تقف صفحةٌ سابعة",
      "mwBus(base)" in mweb.LIVE_JS and "mwBus(B)" in mweb.DOC_JS
      and "BroadcastChannel" in mweb.BUS_JS)

print(f"\n{ok_n} ✔ · {bad_n} ✘")
os._exit(1 if bad_n else 0)
